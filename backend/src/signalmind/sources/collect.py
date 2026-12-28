"""Poll one source and store what changed."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.ext.asyncio import AsyncEngine

from signalmind.db import SystemSession, system_session
from signalmind.jobs import JobFailure
from signalmind.sources.cleaning import clean_url, fingerprint
from signalmind.sources.connectors import Connector, FoundItem
from signalmind.sources.policy import lock_fetchable_source
from signalmind.sources.tables import Item, ItemVersion, Source, SourceKind, SourcePolicy

# Many feeds list every post ever made. The product is about what is new, so older items are
# not added. An item we already have is still followed for edits.
OLDEST_NEW_ITEM = timedelta(days=30)

# A source that keeps failing is polled less and less often, but at least this often.
LONGEST_PAUSE = timedelta(days=1)


@dataclass(frozen=True)
class Collected:
    new_items: int = 0
    new_versions: int = 0  # Of items we already had


def is_due(source: Source, now: datetime) -> bool:
    if source.last_polled_at is None:
        return True
    pause = timedelta(minutes=source.poll_minutes)
    if source.failures_in_a_row:
        pause = max(pause, min(pause * 2 ** min(source.failures_in_a_row, 20), LONGEST_PAUSE))
    return source.last_polled_at + pause <= now


async def collect(
    engine: AsyncEngine,
    connectors: Mapping[SourceKind, Connector],
    source_id: UUID,
    *,
    only_if_due: bool = False,
) -> Collected | None:
    """Poll a source, or return None if it is not to be polled. Repeating it changes nothing.

    No transaction is open while the site answers, so a slow site holds up nobody else.
    """
    async with system_session(engine) as session:
        found = await lock_fetchable_source(session, source_id)
        if found is None:
            return None
        source, policy = found
        # Two schedulers can queue the same poll. The second finds that it is no longer due.
        if only_if_due and not is_due(source, datetime.now(UTC)):
            return None
        # Set first, so that the scheduler leaves the source alone while this runs.
        source.last_polled_at = datetime.now(UTC)

    connector = connectors.get(source.kind)
    if connector is None:
        raise JobFailure("There is no connector for this kind of source", retry=False)
    if connector.access_method != policy.access_method:
        raise JobFailure("The source's policy does not allow this way of access", retry=False)
    batch = await connector.fetch(source)

    async with system_session(engine) as session:
        # Read again: the source or its policy may have changed while the site answered.
        found = await lock_fetchable_source(session, source_id)
        if found is None:
            return None
        source, policy = found
        collected = await _store(session, policy, batch.items)
        # Saved together with the items, so a crash can never skip any.
        source.position = batch.position
        source.last_succeeded_at = datetime.now(UTC)
        source.failures_in_a_row = 0
    return collected


async def count_failure(engine: AsyncEngine, source_id: UUID) -> None:
    async with system_session(engine) as session:
        source = await session.get(Source, source_id, with_for_update=True)
        if source:
            source.failures_in_a_row += 1


async def _store(
    session: SystemSession, policy: SourcePolicy, found_items: Sequence[FoundItem]
) -> Collected:
    # If a feed lists an item twice, the first counts: feeds are newest first.
    found_by_id = {found.external_id: found for found in reversed(found_items)}
    known = {
        item.external_id: item
        for item in await session.scalars(
            select(Item).where(
                Item.source_id == policy.source_id, Item.external_id.in_(found_by_id)
            )
        )
    }
    latest = {
        version.item_id: version
        for version in await session.scalars(
            select(ItemVersion)
            .where(ItemVersion.item_id.in_([item.id for item in known.values()]))
            .ext(distinct_on(ItemVersion.item_id))
            .order_by(ItemVersion.item_id, ItemVersion.number.desc())
        )
    }

    now = datetime.now(UTC)
    new_items = new_versions = 0
    for external_id, found in found_by_id.items():
        item = known.get(external_id)
        if item is None:
            if found.published_at and found.published_at < now - OLDEST_NEW_ITEM:
                continue
            item = Item(source_id=policy.source_id, external_id=external_id)
            session.add(item)
            new_items += 1
        item.url = found.url
        item.clean_url = clean_url(found.url)
        item.title = found.title
        item.authors = list(found.authors)
        # A date in the future is a mistake or a trick to stay on top.
        item.published_at = min(found.published_at, now) if found.published_at else None
        item.last_seen_at = now
        await session.flush()

        level, body = found.content(policy.may_store)
        mark = fingerprint(found.title, body)
        previous = latest.get(item.id)
        if previous and previous.fingerprint == mark:
            continue
        session.add(
            ItemVersion(
                item_id=item.id,
                number=previous.number + 1 if previous else 1,
                title=found.title,
                content_level=level,
                body=body,
                fingerprint=mark,
            )
        )
        if previous:
            new_versions += 1
    return Collected(new_items, new_versions)
