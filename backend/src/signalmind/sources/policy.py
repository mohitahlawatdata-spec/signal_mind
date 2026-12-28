from collections.abc import Sequence
from uuid import UUID

from sqlalchemy import select

from signalmind.db import SystemSession
from signalmind.sources.tables import Source, SourcePolicy


async def list_fetchable_sources(
    session: SystemSession,
) -> Sequence[tuple[Source, SourcePolicy]]:
    """The sources that may be fetched, each with its rules. A source with no policy is not one."""
    rows = await session.execute(
        select(Source, SourcePolicy)
        .join(SourcePolicy, SourcePolicy.source_id == Source.id)
        .where(Source.enabled)
        .order_by(Source.name)
    )
    return [(source, policy) for source, policy in rows]


async def lock_fetchable_source(
    session: SystemSession, source_id: UUID
) -> tuple[Source, SourcePolicy] | None:
    """One source and its rules, held until the transaction ends. None if it may not be fetched."""
    row = (
        await session.execute(
            select(Source, SourcePolicy)
            .join(SourcePolicy, SourcePolicy.source_id == Source.id)
            .where(Source.enabled, Source.id == source_id)
            .with_for_update(of=Source)
        )
    ).one_or_none()
    return (row[0], row[1]) if row else None
