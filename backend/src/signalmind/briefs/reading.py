"""What the brief pages show.

Everything here starts from the items in the briefs that a member has received: approved, and past
the time they asked for it. Until then a reviewer can still take a brief back, so it, and an event
that was never in a brief, stay out of every page.
"""

from collections import defaultdict
from collections.abc import Collection, Sequence
from datetime import date, datetime
from typing import Any
from urllib.parse import urlsplit
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import ColumnElement, Select, and_, func, or_, select
from sqlalchemy.dialects.postgresql import distinct_on

from signalmind.accounts import Project, ProjectComponent
from signalmind.briefs.tables import (
    Brief,
    BriefItem,
    Feedback,
    Rating,
    Recommendation,
    RecommendationChange,
    RecommendationStatus,
    SavedItem,
)
from signalmind.db import WorkspaceSession
from signalmind.events import (
    TOPICS,
    ChangeType,
    Claim,
    ClaimBasis,
    ClaimEvidence,
    Event,
    EventItem,
    EvidenceStance,
)
from signalmind.sources import ContentLevel, Item, ItemVersion, Source, SourcePolicy

BRIEFS_PER_PAGE = 14
RESULTS_PER_PAGE = 20
TOPIC_NAMES = {topic.key: topic.name for topic in TOPICS}


class Coverage(BaseModel):
    """One item that covers an event, and how much of it we had."""

    source: str
    attribution: str
    title: str
    url: str | None
    published_at: datetime | None
    content_level: ContentLevel


class Match(BaseModel):
    id: UUID
    project_id: UUID
    project: str
    component: str | None
    reason: str
    likely_impact: str
    uncertainty: str
    status: RecommendationStatus


class About(BaseModel):
    """What is known about an event now, and what this member did with it."""

    event_id: UUID
    change_type: ChangeType
    topics: list[str]
    happened_at: datetime
    summary_only: bool
    sources: list[Coverage]
    # How many claims have a source that says otherwise
    disputed_claims: int
    matches: list[Match]
    rating: Rating | None
    saved: bool


class BriefEntry(About):
    """An event as this brief described it."""

    id: UUID
    title: str
    summary: str
    reason: str
    next_step: str
    evidence_limits: str | None
    # The event changed materially after this brief.
    changed_since: bool


class Video(BaseModel):
    id: UUID
    title: str
    channel: str
    url: str | None


class BriefPage(BaseModel):
    id: UUID
    brief_date: date
    entries: list[BriefEntry]
    videos: list[Video]


class PastBrief(BaseModel):
    id: UUID
    brief_date: date
    titles: list[str]


class PastBriefs(BaseModel):
    briefs: list[PastBrief]
    more: bool


class Quote(BaseModel):
    quote: str
    stance: EvidenceStance
    source: str
    title: str
    url: str | None


class ClaimOut(BaseModel):
    statement: str
    basis: ClaimBasis
    uncertainty: str | None
    quotes: list[Quote]


class EventPage(About):
    title: str
    what_changed: str
    who_it_affects: str
    claims: list[ClaimOut]
    # From the latest brief that had it
    brief_id: UUID
    brief_item_id: UUID
    brief_date: date
    reason: str
    next_step: str
    evidence_limits: str | None


class Found(About):
    title: str
    what_changed: str
    brief_id: UUID
    brief_date: date


class SearchResults(BaseModel):
    results: list[Found]
    more: bool


class Choice(BaseModel):
    value: str
    name: str


class Filters(BaseModel):
    """The filters that would find something."""

    topics: list[Choice]
    sources: list[Choice]
    projects: list[Choice]


class StatusChange(BaseModel):
    status: RecommendationStatus
    at: datetime


class ProjectMatch(Match):
    event_id: UUID
    title: str
    found_at: datetime
    # Oldest first
    history: list[StatusChange]


def openable(url: str) -> str | None:
    """Addresses come from feeds. One that is not a web page, like javascript:, is not a link."""
    try:
        return url if urlsplit(url).scheme in ("http", "https") else None
    except ValueError:
        return None


def received(member_id: UUID) -> ColumnElement[bool]:
    """The briefs that this member may see."""
    return and_(Brief.member_id == member_id, Brief.status == "ready", Brief.send_at <= func.now())


def received_briefs(member_id: UUID) -> Select[Any]:
    return select(Brief).where(received(member_id))


def shown_events(member_id: UUID) -> Select[Any]:
    """The IDs of every event in those briefs."""
    return (
        select(BriefItem.event_id)
        .join(Brief, Brief.id == BriefItem.brief_id)
        .where(
            received(member_id),
            BriefItem.event_id.is_not(None),
        )
    )


async def read_latest_brief(session: WorkspaceSession, member_id: UUID) -> BriefPage | None:
    brief = await session.scalar(
        received_briefs(member_id).order_by(Brief.brief_date.desc()).limit(1)
    )
    return await _brief_page(session, brief) if brief else None


async def read_brief(
    session: WorkspaceSession, member_id: UUID, brief_id: UUID
) -> BriefPage | None:
    brief = await session.scalar(received_briefs(member_id).where(Brief.id == brief_id))
    return await _brief_page(session, brief) if brief else None


async def _brief_page(session: WorkspaceSession, brief: Brief) -> BriefPage:
    items = (
        await session.scalars(
            select(BriefItem).where(BriefItem.brief_id == brief.id).order_by(BriefItem.position)
        )
    ).all()
    videos = await session.execute(
        select(BriefItem.id, BriefItem.title, Item.url, Source.name)
        .join(Item, Item.id == BriefItem.video_item_id)
        .join(Source, Source.id == Item.source_id)
        .where(BriefItem.brief_id == brief.id)
        .order_by(BriefItem.position)
    )
    events = [item.event_id for item in items if item.event_id]
    revisions = {
        event_id: revision
        for event_id, revision in await session.execute(
            select(Event.id, Event.revision).where(Event.id.in_(events))
        )
    }
    about = await _about(session, brief.member_id, events)
    return BriefPage(
        id=brief.id,
        brief_date=brief.brief_date,
        entries=[
            BriefEntry(
                **about[item.event_id].model_dump(),
                id=item.id,
                title=item.title,
                summary=item.summary or "",
                reason=item.reason or "",
                next_step=item.next_step or "",
                evidence_limits=item.evidence_limits,
                changed_since=revisions[item.event_id] > (item.event_revision or 0),
            )
            for item in items
            if item.event_id
        ],
        videos=[
            Video(id=id, title=title, channel=channel, url=openable(url))
            for id, title, url, channel in videos
        ],
    )


async def list_past_briefs(
    session: WorkspaceSession, member_id: UUID, before: date | None
) -> PastBriefs:
    query = received_briefs(member_id).order_by(Brief.brief_date.desc())
    if before:
        query = query.where(Brief.brief_date < before)
    found = (await session.scalars(query.limit(BRIEFS_PER_PAGE + 1))).all()
    briefs = found[:BRIEFS_PER_PAGE]
    titles = defaultdict(list)
    for brief_id, title in await session.execute(
        select(BriefItem.brief_id, BriefItem.title)
        .where(BriefItem.brief_id.in_([brief.id for brief in briefs]))
        .where(BriefItem.event_id.is_not(None))
        .order_by(BriefItem.position)
    ):
        titles[brief_id].append(title)
    return PastBriefs(
        briefs=[
            PastBrief(id=brief.id, brief_date=brief.brief_date, titles=titles[brief.id])
            for brief in briefs
        ],
        more=len(found) > len(briefs),
    )


async def read_event(
    session: WorkspaceSession, member_id: UUID, event_id: UUID
) -> EventPage | None:
    row = (
        await session.execute(
            select(Event, BriefItem, Brief.brief_date)
            .join(BriefItem, BriefItem.event_id == Event.id)
            .join(Brief, Brief.id == BriefItem.brief_id)
            .where(Event.id == event_id, received(member_id))
            .order_by(Brief.brief_date.desc())
            .limit(1)
        )
    ).first()
    if row is None:
        return None
    event, item, brief_date = row
    claims = (
        await session.scalars(
            select(Claim).where(Claim.event_id == event_id).order_by(Claim.position)
        )
    ).all()
    quotes = defaultdict(list)
    for evidence, version_title, url, source in await session.execute(
        select(ClaimEvidence, ItemVersion.title, Item.url, Source.name)
        .join(Claim, Claim.id == ClaimEvidence.claim_id)
        .join(ItemVersion, ItemVersion.id == ClaimEvidence.item_version_id)
        .join(Item, Item.id == ItemVersion.item_id)
        .join(Source, Source.id == Item.source_id)
        .where(Claim.event_id == event_id)
        # Support first
        .order_by(ClaimEvidence.stance.desc(), func.lower(Source.name), ClaimEvidence.id)
    ):
        quotes[evidence.claim_id].append(
            Quote(
                quote=evidence.quote,
                stance=evidence.stance,
                source=source,
                title=version_title,
                url=openable(url),
            )
        )
    about = (await _about(session, member_id, [event_id]))[event_id]
    return EventPage(
        **about.model_dump(),
        title=event.title,
        what_changed=event.what_changed,
        who_it_affects=event.who_it_affects,
        claims=[
            ClaimOut(
                statement=claim.statement,
                basis=claim.basis,
                uncertainty=claim.uncertainty,
                quotes=quotes[claim.id],
            )
            for claim in claims
        ],
        brief_id=item.brief_id,
        brief_item_id=item.id,
        brief_date=brief_date,
        reason=item.reason or "",
        next_step=item.next_step or "",
        evidence_limits=item.evidence_limits,
    )


async def search_events(
    session: WorkspaceSession,
    member_id: UUID,
    *,
    words: str,
    topic: str | None,
    source_id: UUID | None,
    project_id: UUID | None,
    since: date | None,
    until: date | None,
    saved: bool,
    page: int,
) -> SearchResults:
    """Find events in this member's own past briefs, newest first. The dates are brief dates."""
    # An event that changed can be in several briefs. Take the latest one inside the dates.
    showings = (
        select(
            BriefItem.event_id,
            BriefItem.brief_id,
            BriefItem.position,
            BriefItem.title,
            Brief.brief_date,
        )
        .join(Brief, Brief.id == BriefItem.brief_id)
        .where(
            received(member_id),
            BriefItem.event_id.is_not(None),
        )
        .ext(distinct_on(BriefItem.event_id))
        .order_by(BriefItem.event_id, Brief.brief_date.desc())
    )
    if since:
        showings = showings.where(Brief.brief_date >= since)
    if until:
        showings = showings.where(Brief.brief_date <= until)
    shown = showings.subquery()

    query = select(Event, shown.c.brief_id, shown.c.brief_date).join(
        shown, shown.c.event_id == Event.id
    )
    if parts := words.split():
        text = func.concat_ws(
            " ",
            shown.c.title,
            Event.title,
            Event.what_changed,
            Event.who_it_affects,
            func.array_to_string(Event.entities, " "),
        )
        # Whole words in any form ("release" finds "releases"), or the letters as typed ("2.4").
        query = query.where(
            or_(
                func.to_tsvector("english", text).op("@@")(
                    func.websearch_to_tsquery("english", words)
                ),
                and_(*(text.icontains(part, autoescape=True) for part in parts)),
            )
        )
    if topic:
        query = query.where(Event.topics.contains([topic]))
    if source_id:
        query = query.where(
            Event.id.in_(
                select(EventItem.event_id)
                .join(Item, Item.id == EventItem.item_id)
                .where(Item.source_id == source_id)
            )
        )
    if project_id:
        query = query.where(
            Event.id.in_(
                select(Recommendation.event_id).where(Recommendation.project_id == project_id)
            )
        )
    if saved:
        query = query.where(
            Event.id.in_(select(SavedItem.event_id).where(SavedItem.member_id == member_id))
        )
    rows = (
        await session.execute(
            query.order_by(shown.c.brief_date.desc(), shown.c.position, Event.id)
            .offset((page - 1) * RESULTS_PER_PAGE)
            .limit(RESULTS_PER_PAGE + 1)
        )
    ).all()
    about = await _about(session, member_id, [event.id for event, _, _ in rows])
    return SearchResults(
        results=[
            Found(
                **about[event.id].model_dump(),
                title=event.title,
                what_changed=event.what_changed,
                brief_id=brief_id,
                brief_date=brief_date,
            )
            for event, brief_id, brief_date in rows[:RESULTS_PER_PAGE]
        ],
        more=len(rows) > RESULTS_PER_PAGE,
    )


async def read_filters(session: WorkspaceSession, member_id: UUID) -> Filters:
    shown = shown_events(member_id)
    topics = set(
        await session.scalars(
            select(func.unnest(Event.topics)).where(Event.id.in_(shown)).distinct()
        )
    )
    sources = await session.execute(
        select(Source.id, Source.name)
        .where(
            Source.id.in_(
                select(Item.source_id)
                .join(EventItem, EventItem.item_id == Item.id)
                .where(EventItem.event_id.in_(shown))
            )
        )
        .order_by(func.lower(Source.name))
    )
    projects = await session.execute(
        select(Project.id, Project.name)
        .where(
            Project.id.in_(
                select(Recommendation.project_id).where(Recommendation.event_id.in_(shown))
            )
        )
        .order_by(func.lower(Project.name))
    )
    return Filters(
        topics=[
            Choice(value=topic.key, name=topic.name) for topic in TOPICS if topic.key in topics
        ],
        sources=[Choice(value=str(id), name=name) for id, name in sources],
        projects=[Choice(value=str(id), name=name) for id, name in projects],
    )


async def list_project_matches(
    session: WorkspaceSession, member_id: UUID, project_id: UUID
) -> list[ProjectMatch] | None:
    """The changes that a brief linked to a project, newest first. None if there is no project."""
    if await session.get(Project, project_id) is None:
        return None
    rows = (
        await session.execute(
            _matches()
            .add_columns(Event.title)
            .join(Event, Event.id == Recommendation.event_id)
            .where(
                Recommendation.project_id == project_id,
                Recommendation.event_id.in_(shown_events(member_id)),
            )
            .order_by(Recommendation.created_at.desc(), Recommendation.id)
        )
    ).all()
    history = defaultdict(list)
    for change in await session.scalars(
        select(RecommendationChange)
        .where(RecommendationChange.recommendation_id.in_([row[0].id for row in rows]))
        .order_by(RecommendationChange.created_at, RecommendationChange.id)
    ):
        history[change.recommendation_id].append(
            StatusChange(status=change.status, at=change.created_at)
        )
    return [
        ProjectMatch(
            **_match(match, project, component).model_dump(),
            event_id=match.event_id,
            title=title,
            found_at=match.created_at,
            history=history[match.id],
        )
        for match, project, component, title in rows
    ]


def _matches() -> Select[Recommendation, Project, ProjectComponent]:
    return (
        select(Recommendation, Project, ProjectComponent)
        .join(Project, Project.id == Recommendation.project_id)
        .outerjoin(ProjectComponent, ProjectComponent.id == Recommendation.component_id)
    )


def _match(match: Recommendation, project: Project, component: ProjectComponent | None) -> Match:
    return Match(
        id=match.id,
        project_id=project.id,
        project=project.name,
        component=(
            " ".join(part for part in (component.name, component.version) if part)
            if component
            else None
        ),
        reason=match.reason,
        likely_impact=match.likely_impact,
        uncertainty=match.uncertainty,
        status=match.status,
    )


async def _about(
    session: WorkspaceSession, member_id: UUID, event_ids: Collection[UUID]
) -> dict[UUID, About]:
    """Callers pass only events that this member was shown."""
    events: Sequence[Event] = (
        await session.scalars(select(Event).where(Event.id.in_(event_ids)))
    ).all()

    sources = defaultdict(list)
    newest = (
        select(ItemVersion.item_id, ItemVersion.content_level)
        .where(
            ItemVersion.item_id.in_(
                select(EventItem.item_id).where(EventItem.event_id.in_(event_ids))
            )
        )
        .ext(distinct_on(ItemVersion.item_id))
        .order_by(ItemVersion.item_id, ItemVersion.number.desc())
        .subquery()
    )
    for event_id, item, source, attribution, level in await session.execute(
        select(
            EventItem.event_id, Item, Source.name, SourcePolicy.attribution, newest.c.content_level
        )
        .join(Item, Item.id == EventItem.item_id)
        .join(Source, Source.id == Item.source_id)
        .join(SourcePolicy, SourcePolicy.source_id == Source.id)
        .outerjoin(newest, newest.c.item_id == Item.id)
        .where(EventItem.event_id.in_(event_ids))
        .order_by(Item.published_at, func.lower(Source.name), Item.id)
    ):
        sources[event_id].append(
            Coverage(
                source=source,
                attribution=attribution,
                title=item.title,
                url=openable(item.url),
                published_at=item.published_at,
                content_level=level or "metadata_only",
            )
        )

    disputed = {
        event_id: count
        for event_id, count in await session.execute(
            select(Claim.event_id, func.count(Claim.id.distinct()))
            .join(ClaimEvidence, ClaimEvidence.claim_id == Claim.id)
            .where(Claim.event_id.in_(event_ids), ClaimEvidence.stance == "contradicts")
            .group_by(Claim.event_id)
        )
    }
    matches = defaultdict(list)
    for match, project, component in await session.execute(
        _matches()
        .where(Recommendation.event_id.in_(event_ids))
        .order_by(Recommendation.relevance.desc(), Recommendation.id)
    ):
        matches[match.event_id].append(_match(match, project, component))
    ratings = {
        event_id: rating
        for event_id, rating in await session.execute(
            select(Feedback.event_id, Feedback.rating).where(
                Feedback.member_id == member_id, Feedback.event_id.in_(event_ids)
            )
        )
    }
    saved = set(
        await session.scalars(
            select(SavedItem.event_id).where(
                SavedItem.member_id == member_id, SavedItem.event_id.in_(event_ids)
            )
        )
    )
    return {
        event.id: About(
            event_id=event.id,
            change_type=event.change_type,
            topics=[TOPIC_NAMES[key] for key in event.topics if key in TOPIC_NAMES],
            happened_at=event.happened_at,
            summary_only=event.summary_only,
            sources=sources[event.id],
            disputed_claims=disputed.get(event.id, 0),
            matches=matches[event.id],
            rating=ratings.get(event.id),
            saved=event.id in saved,
        )
        for event in events
    }
