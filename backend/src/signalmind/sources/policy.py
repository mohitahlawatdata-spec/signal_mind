from collections.abc import Sequence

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
