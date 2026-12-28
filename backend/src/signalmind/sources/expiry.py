"""Delete what a source's terms do not let us keep."""

from sqlalchemy import CursorResult, delete, func, update
from sqlalchemy.ext.asyncio import AsyncEngine

from signalmind.db import system_session
from signalmind.sources.tables import Item, ItemVersion, SourcePolicy

# The job runs every hour. Starting early leaves time to repair a worker that has stopped.
HOURS_EARLY = 12


async def delete_expired_content(engine: AsyncEngine) -> int:
    """Honour `keep_days`, counted from when we stored something. Returns how much was deleted.

    Items that no model may process go completely, with the video entries of past briefs that
    show them. Others lose their text and keep the rows that claims cite.
    """
    expired_before = func.now() - func.make_interval(0, 0, 0, SourcePolicy.keep_days, -HOURS_EARLY)
    async with system_session(engine) as session:
        items = await session.execute(
            delete(Item).where(
                Item.source_id == SourcePolicy.source_id,
                ~SourcePolicy.model_may_process,
                Item.created_at < expired_before,
            )
        )
        texts = await session.execute(
            update(ItemVersion)
            .where(
                ItemVersion.item_id == Item.id,
                Item.source_id == SourcePolicy.source_id,
                ItemVersion.body.is_not(None),
                ItemVersion.created_at < expired_before,
            )
            .values(body=None)
        )
    return sum(result.rowcount for result in (items, texts) if isinstance(result, CursorResult))
