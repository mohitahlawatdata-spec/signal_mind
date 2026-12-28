"""Step one: set aside exact duplicates, and drop what has nothing to do with the product."""

from collections.abc import Sequence
from datetime import timedelta
from typing import Annotated
from urllib.parse import urlsplit

from pydantic import Field
from sqlalchemy import and_, func, or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncEngine

from signalmind.db import SystemSession, system_session
from signalmind.events.asking import Asker, all_of
from signalmind.events.checks import versions_differ
from signalmind.events.materials import (
    Material,
    MaterialQuery,
    load_materials,
    select_materials,
)
from signalmind.events.tables import ItemReview, ReviewOutcome
from signalmind.llm import Answer
from signalmind.sources import Item, ItemVersion, Source

# Coverage further apart than this is taken to be about different events. On the labelled set,
# 7 days kept 35 of 105 repeats apart whatever the model said, and 10 days none.
SAME_EVENT_WITHIN = timedelta(days=10)
MOST_ITEMS = 50
_TRIAGE_CHARACTERS = 4_000
# A shorter text, such as "Bug fixes", can be the same under two different releases.
_SHORTEST_SAME_TEXT = 200


class Triage(Answer):
    relevant: bool
    reason: str = Field(max_length=500)
    names: list[Annotated[str, Field(max_length=200)]] = Field(max_length=30)


def select_unsorted() -> MaterialQuery:
    return select_materials().where(
        Source.enabled,
        or_(
            ItemReview.item_id.is_(None),
            and_(
                ItemReview.outcome == "dropped",
                ItemReview.item_version_id != ItemVersion.id,
            ),
        ),
    )


async def sort_new_items(engine: AsyncEngine, asker: Asker) -> None:
    async with system_session(engine) as session:
        items = await load_materials(session, select_unsorted().limit(MOST_ITEMS))
        originals: dict[Material, Material] = {}
        firsts: list[Material] = []
        for item in items:
            if original := await _find_original(session, item, firsts):
                originals[item] = original
            else:
                firsts.append(item)

    await all_of(_triage(engine, asker, item) for item in firsts)
    for item, original in originals.items():
        await _save_duplicate(engine, asker, item, original)


def cannot_be_same(item: Material, other: Material) -> bool:
    """Two releases are two events, whatever a model says."""
    return (item.kind == other.kind == "github_releases") or versions_differ(
        item.title, other.title
    )


async def _find_original(
    session: SystemSession, item: Material, earlier: Sequence[Material]
) -> Material | None:
    """An item that was sorted before this one, or comes earlier in this run, and says the same."""
    sorted_already = await load_materials(
        session,
        select_materials()
        .where(
            Item.id != item.item_id,
            or_(
                and_(
                    ItemReview.outcome != "duplicate",
                    ItemVersion.fingerprint == item.fingerprint,
                ),
                and_(ItemReview.outcome == "kept", Item.clean_url == item.clean_url),
            ),
        )
        .limit(20),
    )
    for other in (*sorted_already, *earlier):
        if cannot_be_same(item, other):
            continue
        close = abs(item.happened_at - other.happened_at) <= SAME_EVENT_WITHIN
        same_text = item.fingerprint == other.fingerprint and len(item.body) >= _SHORTEST_SAME_TEXT
        if (close and same_text) or await _same_page(session, item, other):
            return other
    return None


async def _same_page(session: SystemSession, item: Material, other: Material) -> bool:
    """Two sources point at one page about one thing.

    One address can also be a home page or a list of changes, which says nothing about whether
    two posts are the same. Then a source uses it for several items, or adds a fragment.
    """
    if item.clean_url != other.clean_url or item.source_id == other.source_id:
        return False
    address, other_address = urlsplit(item.url), urlsplit(other.url)
    if not urlsplit(item.clean_url).path or address.fragment != other_address.fragment:
        return False
    counts = (
        select(func.count().label("uses"))
        .where(
            Item.clean_url == item.clean_url, Item.source_id.in_([item.source_id, other.source_id])
        )
        .group_by(Item.source_id)
        .subquery()
    )
    return bool(await session.scalar(select(func.max(counts.c.uses))) == 1)


async def _triage(engine: AsyncEngine, asker: Asker, item: Material) -> None:
    answer = await asker.ask(
        "triage", Triage, {"about": item.about(), "text": item.body[:_TRIAGE_CHARACTERS]}
    )
    if answer is None:
        # Dropping it could lose real news, and claims are checked later in any case.
        await _save(engine, item, "kept", "Kept, because the model gave no usable answer")
        return
    known = f"{item.publisher}\n{item.title}\n{item.body}".casefold()
    names = {" ".join(name.split()).casefold() for name in answer.names}
    await _save(
        engine,
        item,
        "kept" if answer.relevant else "dropped",
        answer.reason,
        names=sorted(name for name in names if len(name) > 1 and name in known),
    )


async def _save_duplicate(
    engine: AsyncEngine, asker: Asker, item: Material, original: Material
) -> None:
    async with system_session(engine) as session:
        review = await session.get_one(ItemReview, original.item_id)
    if review.outcome == "dropped" and item.fingerprint != original.fingerprint:
        await _triage(engine, asker, item)  # The same page, but this text may say more
    elif review.outcome == "dropped":
        await _save(engine, item, "dropped", review.reason)
    else:
        await _save(
            engine,
            item,
            "duplicate",
            "The same page or text as another item",
            names=review.names,
            duplicate_of=original.item_id,
        )


async def _save(
    engine: AsyncEngine,
    item: Material,
    outcome: ReviewOutcome,
    reason: str,
    **more: object,
) -> None:
    values = {
        "item_version_id": item.version_id,
        "outcome": outcome,
        "reason": reason,
        "reviewed_at": func.now(),
        **more,
    }
    async with system_session(engine) as session:
        await session.execute(
            insert(ItemReview)
            .values(item_id=item.item_id, **values)
            .on_conflict_do_update(index_elements=[ItemReview.item_id], set_=values)
        )
