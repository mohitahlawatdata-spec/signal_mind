"""Choosing what goes into one member's brief.

Every event is scored in code. The best ones are then judged against the member's projects, scored
again with the matches, and at most five are kept. An event must be about a topic that the member
follows or match a project, and reach the lowest score in the settings. Otherwise it is left out,
so a quiet day gives a short brief, or none.
"""

import logging
from collections import Counter, defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from uuid import UUID

from sqlalchemy import delete, func, or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncEngine

from signalmind.accounts import (
    BriefFrequency,
    Profile,
    Project,
    ProjectComponent,
    SourceSubscription,
    TopicPreference,
)
from signalmind.briefs.components import Component
from signalmind.briefs.matching import (
    EventFacts,
    Match,
    ProjectFacts,
    Reader,
    Verdict,
    found_in,
    judge_events,
)
from signalmind.briefs.ranking import (
    Parts,
    RatedEvent,
    evidence_quality,
    novelty,
    past_ratings,
    topic_fit,
    total,
    usual_impact,
    weights,
)
from signalmind.briefs.tables import Brief, BriefItem, Feedback, Recommendation
from signalmind.db import WorkspaceSession, workspace_session
from signalmind.events import TOPICS, Claim, Event, EventItem
from signalmind.jobs import JobFailure
from signalmind.llm import Gateway
from signalmind.settings import Settings
from signalmind.sources import Item, Source, SourceKind

logger = logging.getLogger(__name__)

MOST_ITEMS = 5
MOST_VIDEOS = 10
# One busy repository must not fill a brief.
_MOST_FROM_ONE_REPOSITORY = 2
_MOST_JUDGED = 10
_MINUTES_FOR_EACH = 2
_LAST_CHANCE = timedelta(minutes=30)
_WINDOW: Mapping[BriefFrequency, timedelta] = {
    "daily": timedelta(days=7),
    "weekly": timedelta(days=14),
}
_REMEMBER_RATINGS_FOR = timedelta(days=180)
_LIKED = 0.65
# What a component's name in an event counts for until the model has judged it
_NAMED = {"named": 0.7, "mentioned": 0.4}
_VENDOR_ONLY = "Only its makers' own statements support this."


@dataclass(frozen=True)
class _Shown:
    revision: int
    on: date


@dataclass(frozen=True)
class _Candidate:
    event: Event
    facts: EventFacts
    parts: Parts
    limits: str | None
    changed_since: date | None  # The date of the brief that had it before it changed
    repository: UUID | None  # Set if everything about it comes from one repository
    verdict: Verdict | None = None

    @property
    def match(self) -> Match | None:
        return self.verdict.matches[0] if self.verdict and self.verdict.matches else None


@dataclass(frozen=True)
class _Member:
    reader: Reader
    most_items: int
    window: timedelta
    topics: frozenset[str]
    sources: frozenset[UUID]
    rated: Sequence[RatedEvent]
    disliked: frozenset[UUID]
    shown: Mapping[UUID, _Shown]


async def compose_brief(
    engine: AsyncEngine,
    gateway: Gateway | None,
    settings: Settings,
    workspace_id: UUID,
    member_id: UUID,
    *,
    send_at: datetime,
    job_run_id: UUID,
    last_try: bool,
    as_of: datetime | None = None,
) -> Sequence[BriefItem]:
    """The items of a member's next brief, best first and then new videos. Often fewer than five.

    `delivery` calls this ahead of time, and saves the items with their brief and position. The
    project matches they refer to are saved here, and running this again replaces them. Without a
    gateway, projects are matched by name alone. Raises a `ModelError` if waiting could give a
    better brief in time, unless this is the `last_try`.

    With `as_of`, it is the brief that the events known now would have given at that moment. That
    is for measuring quality on past news.
    """
    now = as_of or datetime.now(UTC)
    async with workspace_session(engine, workspace_id) as session:
        member = await _load_member(session, member_id, now)
        found = await _load_candidates(session, member, now)
        videos = await _new_videos(session, member_id, member, now)

    weight, lowest = weights(settings), settings.rank_minimum_score

    def ranked(candidates: Sequence[_Candidate]) -> list[_Candidate]:
        # The last two keep the order the same on every run.
        return sorted(
            candidates,
            key=lambda one: (
                -total(one.parts, weight),
                -one.event.happened_at.timestamp(),
                one.event.id,
            ),
        )

    def qualifies(one: _Candidate) -> bool:
        fits = bool(member.topics & set(one.event.topics)) or one.parts.project_match > 0
        return fits and total(one.parts, weight) >= lowest

    # Finding a component's name is only a hint, so it must not crowd out news on their topics.
    unmatched = [replace(one, parts=replace(one.parts, project_match=0.0)) for one in found]
    on_topic = _choose([one for one in ranked(unmatched) if qualifies(one)], member.most_items)
    shortlist = {one.event.id: one for one in on_topic}
    if member.reader.projects:
        # The last of these do not qualify yet, but a project may still make them matter.
        for one in sorted(ranked(found), key=lambda one: not qualifies(one)):
            if len(shortlist) < _MOST_JUDGED:
                shortlist.setdefault(one.event.id, one)
    verdicts = await judge_events(
        gateway,
        member.reader,
        {event_id: one.facts for event_id, one in shortlist.items()},
        workspace_id=workspace_id,
        # Closer to its time than this, a brief without a model is better than none.
        wait_until=None if last_try else send_at - _LAST_CHANCE,
        job_run_id=job_run_id,
    )
    judged = [_with_verdict(one, verdicts[event_id]) for event_id, one in shortlist.items()]
    chosen = _choose([one for one in ranked(judged) if qualifies(one)], member.most_items)

    async with workspace_session(engine, workspace_id) as session:
        matches = await _save_matches(session, chosen)
    logger.info(
        "brief composed",
        extra={
            "job_run_id": job_run_id,
            "events_found": len(found),
            "events_judged": sum(verdict.judged for verdict in verdicts.values()),
            "events_chosen": len(chosen),
            "videos": len(videos),
        },
    )
    return [
        *(_item(one, member, weight, matches.get(one.event.id)) for one in chosen),
        *(BriefItem(title=video.title, video_item_id=video.id) for video in videos),
    ]


# What is read


async def _load_member(session: WorkspaceSession, member_id: UUID, now: datetime) -> _Member:
    profile = (await session.scalars(select(Profile).where(Profile.member_id == member_id))).one()
    topics = await session.scalars(
        select(TopicPreference.topic).where(TopicPreference.member_id == member_id)
    )
    sources = await session.scalars(
        select(SourceSubscription.source_id).where(SourceSubscription.member_id == member_id)
    )
    components = defaultdict(list)
    for row in await session.scalars(
        select(ProjectComponent).order_by(func.lower(ProjectComponent.name), ProjectComponent.id)
    ):
        components[row.project_id].append(Component(row.id, row.name, row.version))
    projects = [
        ProjectFacts(
            project.id,
            project.name,
            project.goal,
            project.constraints,
            project.environment,
            components[project.id],
        )
        for project in await session.scalars(
            select(Project)
            .where(Project.archived_at.is_(None))
            .order_by(Project.created_at, Project.id)
        )
    ]
    ratings = (
        await session.execute(
            select(Feedback.rating, Event)
            .join(Event, Event.id == Feedback.event_id)
            .where(
                Feedback.member_id == member_id,
                Feedback.updated_at > now - _REMEMBER_RATINGS_FOR,
            )
        )
    ).all()
    shown: dict[UUID, _Shown] = {}
    # A brief that is still in review has been seen by nobody yet, and may change.
    for event_id, revision, on in await session.execute(
        select(BriefItem.event_id, BriefItem.event_revision, Brief.brief_date)
        .join(Brief, Brief.id == BriefItem.brief_id)
        .where(
            Brief.member_id == member_id,
            Brief.status == "ready",
            Brief.send_at <= now,
        )
        .order_by(Brief.brief_date)
    ):
        if event_id and revision:
            shown[event_id] = _Shown(revision, on)
    return _Member(
        reader=Reader(profile.job_role, profile.skill_level, projects),
        most_items=min(MOST_ITEMS, -(-profile.minutes_per_brief // _MINUTES_FOR_EACH)),
        window=_WINDOW[profile.brief_frequency],
        topics=frozenset(topics),
        sources=frozenset(sources),
        rated=[
            RatedEvent(
                rating, frozenset(event.topics), frozenset(map(str.casefold, event.entities))
            )
            for rating, event in ratings
        ],
        disliked=frozenset(event.id for rating, event in ratings if rating == "not_relevant"),
        shown=shown,
    )


async def _load_candidates(
    session: WorkspaceSession, member: _Member, now: datetime
) -> list[_Candidate]:
    """Recent events that this member has not been shown, or not since they changed."""
    since = now - member.window
    events = [
        event
        for event in await session.scalars(
            select(Event).where(
                Event.happened_at <= now,
                or_(
                    Event.happened_at > since,
                    (Event.revision > 1) & (Event.updated_at > since),
                ),
            )
        )
        if event.id not in member.disliked
        and (event.id not in member.shown or event.revision > member.shown[event.id].revision)
    ]
    ids = [event.id for event in events]
    claims = defaultdict(list)
    for claim in await session.scalars(
        select(Claim).where(Claim.event_id.in_(ids)).order_by(Claim.position)
    ):
        claims[claim.event_id].append(claim)
    sources = defaultdict(set)
    for event_id, source_id, kind in await session.execute(
        select(EventItem.event_id, Source.id, Source.kind)
        .join(Item, Item.id == EventItem.item_id)
        .join(Source, Source.id == Item.source_id)
        .where(EventItem.event_id.in_(ids))
    ):
        sources[event_id].add((source_id, kind))
    return [_candidate(event, claims[event.id], sources[event.id], member, now) for event in events]


def _candidate(
    event: Event,
    claims: Sequence[Claim],
    sources: set[tuple[UUID, SourceKind]],
    member: _Member,
    now: datetime,
) -> _Candidate:
    independent = any(claim.basis == "independent_evidence" for claim in claims)
    limits = [event.evidence_limits, None if independent else _VENDOR_ONLY]
    facts = EventFacts(
        title=event.title,
        change_type=event.change_type,
        entities=event.entities,
        what_changed=event.what_changed,
        who_it_affects=event.who_it_affects,
        claims=[
            {
                "statement": claim.statement,
                "said_by": "someone independent"
                if claim.basis == "independent_evidence"
                else "its makers",
                "uncertainty": claim.uncertainty,
            }
            for claim in claims
        ],
        evidence_limits=event.evidence_limits,
    )
    names = found_in(facts, member.reader.projects).values()
    parts = Parts(
        topic_fit=topic_fit(
            event.topics,
            member.topics,
            trusted=any(source_id in member.sources for source_id, _ in sources),
        ),
        project_match=max((_NAMED[found] for found in names), default=0.0),
        impact=usual_impact(event.change_type),
        novelty=novelty(
            event.updated_at if event.revision > 1 else event.happened_at, now, member.window
        ),
        evidence=evidence_quality(independent=independent, summary_only=event.summary_only),
        ratings=past_ratings(event.topics, event.entities, member.rated),
    )
    before = member.shown.get(event.id)
    repositories = [source_id for source_id, kind in sources if kind == "github_releases"]
    return _Candidate(
        event=event,
        facts=facts,
        parts=parts,
        limits=" ".join(limit for limit in limits if limit) or None,
        changed_since=before.on if before else None,
        repository=repositories[0] if len(sources) == len(repositories) == 1 else None,
    )


async def _new_videos(
    session: WorkspaceSession, member_id: UUID, member: _Member, now: datetime
) -> Sequence[Item]:
    """Newest first, from channels the member follows. No score, no model and no words of ours."""
    when = func.coalesce(Item.published_at, Item.created_at)
    shown = (
        select(BriefItem.video_item_id)
        .join(Brief, Brief.id == BriefItem.brief_id)
        .where(
            Brief.member_id == member_id,
            Brief.status == "ready",
            Brief.send_at <= now,
            BriefItem.video_item_id.is_not(None),
        )
    )
    return (
        await session.scalars(
            select(Item)
            .join(Source, Source.id == Item.source_id)
            .where(
                Source.kind == "youtube",
                Source.id.in_(member.sources),
                when > now - member.window,
                Item.id.not_in(shown),
            )
            .order_by(when.desc(), Item.id)
            .limit(MOST_VIDEOS)
        )
    ).all()


# What is chosen


def _with_verdict(one: _Candidate, verdict: Verdict) -> _Candidate:
    best = verdict.matches[0] if verdict.matches else None
    parts = replace(
        one.parts,
        project_match=best.relevance if best else 0.0,
        impact=max(one.parts.impact, best.effect if best else 0.0),
    )
    return replace(one, parts=parts, verdict=verdict)


def _choose(in_order: Sequence[_Candidate], most: int) -> list[_Candidate]:
    chosen: list[_Candidate] = []
    from_each: Counter[UUID] = Counter()
    for one in in_order:
        if one.repository:
            if from_each[one.repository] >= _MOST_FROM_ONE_REPOSITORY:
                continue
            from_each[one.repository] += 1
        chosen.append(one)
    return chosen[:most]


# What is said


def _item(
    one: _Candidate, member: _Member, weight: Parts, recommendation_id: UUID | None
) -> BriefItem:
    assert one.verdict  # noqa: S101  # Only judged events are chosen.
    return BriefItem(
        title=one.event.title,
        event_id=one.event.id,
        event_revision=one.event.revision,
        summary=one.event.what_changed,
        reason=_reason(one, member),
        next_step=one.verdict.next_step,
        evidence_limits=one.limits,
        score=_decimal(total(one.parts, weight)),
        score_parts={
            **{name: round(value, 3) for name, value in vars(one.parts).items()},
            "weights": vars(weight),
        },
        recommendation_id=recommendation_id,
    )


def _reason(one: _Candidate, member: _Member) -> str:
    said = []
    if one.changed_since:
        said.append(f"This has changed since your brief of {one.changed_since:%-d %B}.")
    if one.match:
        said.append(one.match.reason)
    else:
        shared = [
            topic.name
            for topic in TOPICS
            if topic.key in member.topics and topic.key in one.event.topics
        ]
        said.append(
            f"You follow {shared[0]}."
            if len(shared) == 1
            else f"You follow these topics: {', '.join(shared)}."
        )
        if one.parts.ratings >= _LIKED:
            said.append("You rated similar news as relevant.")
    return " ".join(said)


async def _save_matches(
    session: WorkspaceSession, chosen: Sequence[_Candidate]
) -> dict[UUID, UUID]:
    """Save each chosen event's matches. Returns the ID of the best one, by event.

    A decision that was already made about a match stays, even when its words change.
    """
    matches = [
        (one.event.id, match) for one in chosen if one.verdict for match in one.verdict.matches
    ]
    projects = {match.project_id for _, match in matches}
    components = {match.component_id for _, match in matches if match.component_id}
    # Locked, so that neither can be deleted before the matches are saved.
    still_there = set(
        await session.scalars(
            select(Project.id)
            .where(Project.id.in_(projects))
            .with_for_update(key_share=True, read=True)
        )
    ) | set(
        await session.scalars(
            select(ProjectComponent.id)
            .where(ProjectComponent.id.in_(components))
            .with_for_update(key_share=True, read=True)
        )
    )
    if still_there != projects | components:
        raise JobFailure("A project changed while its brief was being built")

    best: dict[UUID, UUID] = {}
    kept = []
    for event_id, match in matches:
        words = {
            "component_id": match.component_id,
            "reason": match.reason,
            "likely_impact": match.likely_impact,
            "uncertainty": match.uncertainty,
            "relevance": _decimal(match.relevance),
        }
        match_id = (
            await session.execute(
                insert(Recommendation)
                .values(project_id=match.project_id, event_id=event_id, **words)
                .on_conflict_do_update(
                    index_elements=["workspace_id", "project_id", "event_id"],
                    set_=words | {"updated_at": func.now()},
                )
                .returning(Recommendation.id)
            )
        ).scalar_one()
        best.setdefault(event_id, match_id)
        kept.append(match_id)
    # An earlier run may have found a match that this one did not.
    await session.execute(
        delete(Recommendation).where(
            Recommendation.event_id.in_(
                [one.event.id for one in chosen if one.verdict and one.verdict.judged]
            ),
            Recommendation.id.not_in(kept),
            Recommendation.status == "new",
        )
    )
    return best


def _decimal(value: float) -> Decimal:
    return Decimal(str(round(value, 3)))
