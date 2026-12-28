"""Step two: put items about the same development into one story.

Keeping two reports of one event apart costs a reader a few seconds. Merging two events hides
one of them and mixes up their facts. So every doubt keeps items apart: an item joins a story
only if it is the same event as each of the story's items.
"""

from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from uuid import UUID

from pydantic import Field
from sqlalchemy import Text, cast, func, or_, update
from sqlalchemy.dialects.postgresql import TSQUERY, insert
from sqlalchemy.ext.asyncio import AsyncEngine

from signalmind.db import SystemSession, system_session
from signalmind.events.asking import Asker
from signalmind.events.checks import versions
from signalmind.events.materials import (
    HAPPENED_AT,
    IN_ORDER,
    Material,
    MaterialQuery,
    distinct_texts,
    load_materials,
    select_materials,
)
from signalmind.events.sorting import SAME_EVENT_WITHIN, cannot_be_same
from signalmind.events.tables import (
    Event,
    EventItem,
    ItemComparison,
    ItemReview,
    SameEvent,
    Story,
)
from signalmind.llm import Answer
from signalmind.sources import Item, ItemVersion

_MOST_SIMILAR_ITEMS = 100
_MOST_STORIES = 6
# An item must match every one of a story's items, up to this many.
_MOST_COMPARISONS = 6
_CHARACTERS = 3_000


class SameEventAnswer(Answer):
    verdict: SameEvent
    reason: str = Field(max_length=500)


@dataclass(frozen=True)
class _Candidate:
    story_id: UUID
    items: Sequence[Material]


def select_ungrouped() -> MaterialQuery:
    # Duplicates come last, when the item that they repeat has its story.
    return (
        select_materials()
        .where(ItemReview.outcome != "dropped", ItemReview.story_id.is_(None))
        .order_by(None)
        .order_by(ItemReview.outcome == "duplicate", *IN_ORDER)
    )


async def group_items(engine: AsyncEngine, asker: Asker) -> None:
    """One item at a time, oldest first, since each can join a story that the last one began."""
    async with system_session(engine) as session:
        items = await load_materials(session, select_ungrouped())
    for item in items:
        async with system_session(engine) as session:
            review = await session.get_one(ItemReview, item.item_id)
            original = (
                await session.get(ItemReview, review.duplicate_of) if review.duplicate_of else None
            )
            story_id = original.story_id if original else None
            candidates = [] if story_id else await _find_candidates(session, item, review.names)
        for candidate in candidates:
            if await _same_as_all(engine, asker, item, candidate.items):
                story_id = candidate.story_id
                break
        await _join(engine, item, story_id)


async def _find_candidates(
    session: SystemSession, item: Material, names: Sequence[str]
) -> list[_Candidate]:
    """Recent stories that share names, versions or words with the item, the likeliest first."""
    # Any of the title's words will do, where `plainto_tsquery` would want all of them.
    words = cast(
        func.replace(cast(func.plainto_tsquery("english", item.title), Text), "&", "|"), TSQUERY
    )
    document = func.to_tsvector(
        "english", ItemVersion.title + " " + func.left(func.coalesce(ItemVersion.body, ""), 2_000)
    )
    likeness = func.ts_rank(document, words)
    rows = await session.execute(
        select_materials()
        .with_only_columns(ItemReview.story_id, ItemReview.names, ItemVersion.title, likeness)
        .where(
            Item.id != item.item_id,
            ItemReview.story_id.is_not(None),
            HAPPENED_AT.between(
                item.happened_at - SAME_EVENT_WITHIN, item.happened_at + SAME_EVENT_WITHIN
            ),
            or_(ItemReview.names.overlap(list(names)), document.op("@@")(words)),
        )
        .order_by(None)
        .order_by(likeness.desc(), *IN_ORDER)
        .limit(_MOST_SIMILAR_ITEMS)
    )
    scores: defaultdict[UUID, float] = defaultdict(float)
    for story_id, other_names, title, rank in rows:
        if story_id is None:
            continue
        shared = len(set(names) & set(other_names)) + len(versions(item.title) & versions(title))
        scores[story_id] = max(scores[story_id], shared + rank)

    found: list[_Candidate] = []
    for story_id in sorted(scores, key=lambda id_: scores[id_], reverse=True):
        members = await load_materials(
            session, select_materials().where(ItemReview.story_id == story_id)
        )
        if any(cannot_be_same(item, member) for member in members):
            continue
        # Copies of one text would only get the same answer again.
        found.append(_Candidate(story_id, distinct_texts(members)))
        if len(found) == _MOST_STORIES:
            break
    return found


async def _same_as_all(
    engine: AsyncEngine, asker: Asker, item: Material, others: Sequence[Material]
) -> bool:
    for other in others[:_MOST_COMPARISONS]:
        if await _compare(engine, asker, item, other) != "same":
            return False
    return bool(others)


async def _compare(engine: AsyncEngine, asker: Asker, item: Material, other: Material) -> SameEvent:
    pair = tuple(sorted((item.item_id, other.item_id)))
    async with system_session(engine) as session:
        if known := await session.get(ItemComparison, pair):
            return known.verdict
    answer = await asker.ask(
        "same_event",
        SameEventAnswer,
        {
            "first_about": other.about(),
            "first_text": other.body[:_CHARACTERS],
            "second_about": item.about(),
            "second_text": item.body[:_CHARACTERS],
        },
    ) or SameEventAnswer(verdict="unsure", reason="The model gave no usable answer")
    async with system_session(engine) as session:
        await session.execute(
            insert(ItemComparison)
            .values(
                item_id=pair[0],
                other_item_id=pair[1],
                verdict=answer.verdict,
                reason=answer.reason,
            )
            .on_conflict_do_nothing()
        )
    return answer.verdict


async def _join(engine: AsyncEngine, item: Material, story_id: UUID | None) -> None:
    async with system_session(engine) as session:
        if story_id is None:
            story = Story()
            session.add(story)
            await session.flush()
            story_id = story.id
        await session.execute(
            update(ItemReview).where(ItemReview.item_id == item.item_id).values(story_id=story_id)
        )
        # An exact copy adds nothing to write, but readers should still see that source.
        if await session.get(Event, story_id):
            await session.execute(
                insert(EventItem)
                .values(event_id=story_id, item_id=item.item_id)
                .on_conflict_do_nothing()
            )
