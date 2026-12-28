"""Choosing what goes into a brief."""

from collections.abc import Sequence
from datetime import date, datetime
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncEngine

from signalmind.briefs.tables import BriefItem


async def compose_brief(
    engine: AsyncEngine,
    workspace_id: UUID,
    member_id: UUID,
    *,
    brief_date: date,
    send_at: datetime,
    job_run_id: UUID,
) -> Sequence[BriefItem]:
    """The items of a member's brief, best first, without `brief_id` or `position`.

    `delivery` calls this once a day for each member, ahead of time, and again after a failure.
    An empty answer means that no brief is sent that day. Ranking is not built yet, so for now
    the answer is always empty.
    """
    return []
