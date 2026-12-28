"""Step three: write up each story, and keep only what its sources can be shown to say.

The writing model proposes, and nothing it says is taken on trust:

1. A quote must stand, word for word, in the part of the source that the model was given.
2. Every number in a claim must be in its quotes, or in the titles of the sources it cites.
3. The small model, shown each quote where it stands, must agree that it supports the claim.

A claim left without a supporting quote is dropped. The title and summary have no quotes, so they
are checked against the claims that remain, and replaced by the sources' own words if they fail.
"""

import json
import logging
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Annotated, Literal
from uuid import UUID

from pydantic import Field
from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncEngine

from signalmind.db import SystemSession, system_session
from signalmind.events.asking import Asker, all_of
from signalmind.events.checks import find_quote, has_address, numbers
from signalmind.events.materials import (
    Material,
    distinct_texts,
    load_materials,
    select_materials,
)
from signalmind.events.tables import (
    ChangeType,
    Claim,
    ClaimBasis,
    ClaimEvidence,
    Event,
    EventItem,
    EvidenceStance,
    ItemReview,
    Story,
    WritingOutcome,
)
from signalmind.events.topics import TOPIC_KEYS
from signalmind.llm import Answer, ModelError
from signalmind.sources import ItemVersion, SourceKind

logger = logging.getLogger(__name__)

MOST_STORIES = 20
_STORIES_AT_ONCE = 3
# A story whose text has not changed is not tried more often than this.
_MOST_TRIES = 2
# Edits to older items are not followed.
_FOLLOW_EDITS_FOR = timedelta(days=60)

_MOST_SOURCES = 8
_CHARACTERS_FOR_EACH = 60_000
_CHARACTERS_FOR_ALL = 120_000
# Shown on each side of a quote, so that a "not" before it is seen
_CONTEXT = 600

# Release notes, papers and model pages are written by the people whose work they describe. Only
# in a feed can someone report on another's work.
_CAN_BE_INDEPENDENT: frozenset[SourceKind] = frozenset(("feed",))

_NOBODY_SAID = "The sources do not say who is affected."


class ProposedQuote(Answer):
    source: int
    quote: str = Field(max_length=2_000)
    stance: EvidenceStance


class ProposedClaim(Answer):
    statement: str = Field(max_length=800)
    basis: ClaimBasis
    certainty: Literal["stated_as_fact", "planned", "early_or_estimated"]
    quotes: list[ProposedQuote] = Field(max_length=10)


class ProposedEvent(Answer):
    title: str = Field(max_length=250)
    what_changed: str = Field(max_length=1_500)
    who_it_affects: str = Field(max_length=600)
    change_type: ChangeType
    topics: list[Annotated[str, Field(json_schema_extra={"enum": sorted(TOPIC_KEYS)})]]
    entities: list[Annotated[str, Field(max_length=200)]] = Field(max_length=30)
    claims: list[ProposedClaim] = Field(max_length=15)
    materially_changed: bool


class Support(Answer):
    verdict: Literal["supports", "contradicts", "neither", "unsure"]
    speaker: Literal["independent", "vendor", "unsure"]
    reason: str = Field(max_length=500)


@dataclass(frozen=True)
class Shown:
    """A source as the writing model sees it."""

    material: Material
    text: str = field(repr=False)

    @property
    def is_cut(self) -> bool:
        return len(self.text) < len(self.material.body)


@dataclass(frozen=True)
class Evidence:
    material: Material
    quote: str = field(repr=False)
    stance: EvidenceStance
    independent: bool


@dataclass(frozen=True)
class CheckedClaim:
    statement: str = field(repr=False)
    basis: ClaimBasis
    uncertainty: str | None
    evidence: Sequence[Evidence]


async def find_unwritten(session: SystemSession) -> list[UUID]:
    """Stories that were never written, or whose sources have changed since. Newest first."""
    fingerprints = func.array_agg(ItemVersion.fingerprint.distinct())
    newest = func.max(ItemVersion.created_at)
    rows = await session.execute(
        select_materials()
        .join(Story, Story.id == ItemReview.story_id)
        .with_only_columns(
            Story.id, Story.read_fingerprints, Story.outcome, Story.tries, fingerprints
        )
        .order_by(None)
        .group_by(Story.id)
        .having(newest > datetime.now(UTC) - _FOLLOW_EDITS_FOR)
        .order_by(newest.desc(), Story.id)
    )
    return [
        story_id
        for story_id, read, outcome, tries, now in rows
        if sorted(now) != sorted(read) or (outcome != "written" and tries < _MOST_TRIES)
    ]


async def write_events(engine: AsyncEngine, asker: Asker) -> None:
    async with system_session(engine) as session:
        story_ids = (await find_unwritten(session))[:MOST_STORIES]
    failures: list[Exception] = []
    for start in range(0, len(story_ids), _STORIES_AT_ONCE):
        try:
            await all_of(
                write_event(engine, asker, story_id)
                for story_id in story_ids[start : start + _STORIES_AT_ONCE]
            )
        except ModelError:
            raise  # A cap or an outage, which the next story would meet as well
        except Exception as error:  # One story that breaks must not hold up the rest
            failures.append(error)
    if failures:
        raise failures[0]


async def write_event(engine: AsyncEngine, asker: Asker, story_id: UUID) -> WritingOutcome:
    async with system_session(engine) as session:
        materials = await load_materials(
            session, select_materials().where(ItemReview.story_id == story_id)
        )
        previous = await _describe_event(session, story_id)
    if not materials:
        return "no_claims"  # Their sources' policies changed a moment ago.
    texts = distinct_texts(materials)
    sources = _choose_text(texts)

    proposed = await asker.ask("event_writing", ProposedEvent, _sections(sources, previous))
    claims: list[CheckedClaim] = []
    if proposed:
        checked = await all_of(_check_claim(asker, claim, sources) for claim in proposed.claims)
        claims = [claim for claim in checked if claim]
        logger.info(
            "story checked",
            extra={
                "story_id": story_id,
                "claims_proposed": len(proposed.claims),
                "claims_kept": len(claims),
            },
        )
    if not proposed or not claims:
        outcome: WritingOutcome = "no_claims" if proposed else "no_answer"
        async with system_session(engine) as session:
            await _record_try(session, story_id, texts, outcome)
        return outcome

    words = await _check_words(asker, proposed, claims, sources)
    async with system_session(engine) as session:
        await _record_try(session, story_id, texts, "written")
        await _save_event(
            session, story_id, proposed, words, claims, sources, _limits(sources, len(texts))
        )
        await session.execute(
            insert(EventItem)
            .values([{"event_id": story_id, "item_id": item.item_id} for item in materials])
            .on_conflict_do_nothing()
        )
    return "written"


# What the model is given


def _choose_text(materials: Sequence[Material]) -> list[Shown]:
    left = _CHARACTERS_FOR_ALL
    shown = []
    for material in materials[:_MOST_SOURCES]:
        text = material.body[: min(left, _CHARACTERS_FOR_EACH)]
        left -= len(text)
        shown.append(Shown(material, text))
    return shown


def _sections(sources: Sequence[Shown], previous: str | None) -> dict[str, str]:
    sections = {}
    for number, source in enumerate(sources, start=1):
        cut = "\nOnly the first part of the text is given." if source.is_cut else ""
        sections[f"source_{number}_about"] = source.material.about() + cut
        sections[f"source_{number}_text"] = source.text
    if previous:
        sections["previous"] = previous
    return sections


async def _describe_event(session: SystemSession, event_id: UUID) -> str | None:
    event = await session.get(Event, event_id)
    if event is None:
        return None
    statements = await session.scalars(
        select(Claim.statement).where(Claim.event_id == event_id).order_by(Claim.position)
    )
    return json.dumps(
        {
            "title": event.title,
            "what_changed": event.what_changed,
            "claims": list(statements),
        },
        ensure_ascii=False,
    )


# The checks


async def _check_claim(
    asker: Asker, claim: ProposedClaim, sources: Sequence[Shown]
) -> CheckedClaim | None:
    if not claim.statement.strip() or has_address(claim.statement):
        return None
    located: dict[tuple[UUID, str], tuple[Material, str, EvidenceStance]] = {}
    for proposed in claim.quotes:
        if not 1 <= proposed.source <= len(sources):
            continue
        source = sources[proposed.source - 1]
        for text in (source.text, source.material.title):
            if place := find_quote(text, proposed.quote):
                located.setdefault(
                    # The source's own characters, not the model's
                    (source.material.version_id, text[place]),
                    (source.material, _around(text, place), proposed.stance),
                )
                break
    if not any(stance == "supports" for _, _, stance in located.values()):
        return None

    async def check(
        quote: str, material: Material, context: str, stance: EvidenceStance
    ) -> Evidence | None:
        support = await _ask_support(
            asker, claim.statement, quote, f"{material.about()}\n\n{context}"
        )
        if support is None or support.verdict not in ("supports", "contradicts"):
            return None
        if stance == "contradicts" and support.verdict == "supports":
            return None  # The two models disagree, so it shows nothing.
        return Evidence(
            material,
            quote,
            support.verdict,
            independent=support.speaker == "independent" and material.kind in _CAN_BE_INDEPENDENT,
        )

    answers = await all_of(
        check(quote, material, context, stance)
        for (_, quote), (material, context, stance) in located.items()
    )
    evidence = [answer for answer in answers if answer]
    supports = [one for one in evidence if one.stance == "supports"]
    # A contradiction is between sources, so a page cannot contradict itself.
    pages = {one.material.clean_url for one in supports}
    contradicts = [
        one
        for one in evidence
        if one.stance == "contradicts" and one.material.clean_url not in pages
    ]
    cited = [text for one in supports for text in (one.quote, one.material.title)]
    if not supports or not numbers(claim.statement) <= numbers("\n".join(cited)):
        return None
    independent = claim.basis == "independent_evidence" and any(one.independent for one in supports)
    return CheckedClaim(
        statement=" ".join(claim.statement.split()),
        basis="independent_evidence" if independent else "vendor_statement",
        uncertainty=_uncertainty(claim, supports, contradicts),
        evidence=[*supports, *contradicts],
    )


def _around(text: str, place: slice) -> str:
    start, end = place.start, place.stop
    before = "[...] " if start > _CONTEXT else ""
    after = " [...]" if end + _CONTEXT < len(text) else ""
    return before + text[max(0, start - _CONTEXT) : end + _CONTEXT] + after


async def _ask_support(asker: Asker, statement: str, evidence: str, context: str) -> Support | None:
    return await asker.ask(
        "claim_support",
        Support,
        {"statement": statement, "evidence": evidence, "context": context},
    )


def _uncertainty(
    claim: ProposedClaim, supports: Sequence[Evidence], contradicts: Sequence[Evidence]
) -> str | None:
    """Written here and not by the model, because no quote could back it."""
    notes = []
    if contradicts:
        notes.append("Another source disagrees.")
    if claim.certainty == "planned":
        notes.append("This is planned, and has not happened yet.")
    if claim.certainty == "early_or_estimated":
        notes.append("The source calls this early or an estimate.")
    levels = {one.material.level for one in supports}
    if levels == {"metadata_only"}:
        notes.append("Only the title was read.")
    elif "full_text" not in levels:
        notes.append("Only a summary was read.")
    return " ".join(notes) or None


@dataclass(frozen=True)
class _Words:
    title: str
    what_changed: str
    who_it_affects: str


async def _check_words(
    asker: Asker, proposed: ProposedEvent, claims: Sequence[CheckedClaim], sources: Sequence[Shown]
) -> _Words:
    cited = {one.material.item_id: one.material for claim in claims for one in claim.evidence}
    evidence = "\n\n".join(
        "\n".join(
            [
                claim.statement,
                *(f"Quote that {one.stance} this: {one.quote}" for one in claim.evidence),
                *([claim.uncertainty] if claim.uncertainty else []),
            ]
        )
        for claim in claims
    )
    context = "\n\n".join(material.about() for material in cited.values())
    known = numbers("\n".join([evidence, *(material.title for material in cited.values())]))

    async def holds(text: str) -> bool:
        if not text.strip() or has_address(text) or not numbers(text) <= known:
            return False
        support = await _ask_support(asker, text, evidence, context)
        return support is not None and support.verdict == "supports"

    title, what, who = (
        " ".join(text.split())
        for text in (proposed.title, proposed.what_changed, proposed.who_it_affects)
    )
    summary_holds, who_holds = await all_of([holds(f"{title}\n{what}"), holds(who)])
    if not summary_holds:
        title = next(iter(cited.values())).title
        if has_address(title):
            title = claims[0].statement
        what = " ".join(_sentence(claim.statement) for claim in claims[:3])
    return _Words(title, what, who if who_holds else _NOBODY_SAID)


def _sentence(text: str) -> str:
    return text if text.endswith((".", "!", "?")) else f"{text}."


# What is stored


async def _record_try(
    session: SystemSession,
    story_id: UUID,
    texts: Sequence[Material],
    outcome: WritingOutcome,
) -> None:
    story = await session.get_one(Story, story_id, with_for_update=True)
    read = sorted(material.fingerprint for material in texts)
    story.tries = story.tries + 1 if story.read_fingerprints == read else 1
    story.read_fingerprints = read
    story.outcome = outcome


async def _save_event(
    session: SystemSession,
    event_id: UUID,
    proposed: ProposedEvent,
    words: _Words,
    claims: Sequence[CheckedClaim],
    sources: Sequence[Shown],
    evidence_limits: str | None,
) -> None:
    text = "\n".join(f"{shown.material.title}\n{shown.text}" for shown in sources).casefold()
    values = {
        "title": words.title,
        "what_changed": words.what_changed,
        "who_it_affects": words.who_it_affects,
        "change_type": proposed.change_type,
        "topics": sorted(TOPIC_KEYS & set(proposed.topics)),
        "entities": [
            name
            for name in dict.fromkeys(" ".join(name.split()) for name in proposed.entities)
            if len(name) > 1 and name.casefold() in text and not has_address(name)
        ],
        "happened_at": min(shown.material.happened_at for shown in sources),
        "summary_only": all(shown.material.level != "full_text" for shown in sources),
        "evidence_limits": evidence_limits,
    }
    event = await session.get(Event, event_id)
    if event is None:
        session.add(Event(id=event_id, **values))
    else:
        old_quotes = set(
            await session.scalars(
                select(ClaimEvidence.quote).join(Claim).where(Claim.event_id == event_id)
            )
        )
        new_quotes = {one.quote for claim in claims for one in claim.evidence}
        # New wording alone is not news, so a change must also show in what the sources say.
        if proposed.materially_changed and new_quotes - old_quotes:
            event.revision += 1
        for name, value in values.items():
            setattr(event, name, value)
        await session.execute(delete(Claim).where(Claim.event_id == event_id))
    await session.flush()

    for position, claim in enumerate(claims, start=1):
        row = Claim(
            event_id=event_id,
            position=position,
            statement=claim.statement,
            basis=claim.basis,
            uncertainty=claim.uncertainty,
        )
        session.add(row)
        await session.flush()
        session.add_all(
            ClaimEvidence(
                claim_id=row.id,
                item_version_id=one.material.version_id,
                quote=one.quote,
                stance=one.stance,
            )
            for one in claim.evidence
        )


def _limits(sources: Sequence[Shown], texts: int) -> str | None:
    levels = {shown.material.level for shown in sources}
    if levels == {"metadata_only"}:
        return "Only the title was available."
    if "full_text" not in levels:
        return "Only a summary was available, not the full text."
    if any(shown.is_cut for shown in sources):
        return "Only the first part of a long text was read."
    if len(sources) < texts:
        return f"Only {len(sources)} of its {texts} sources were read."
    return None
