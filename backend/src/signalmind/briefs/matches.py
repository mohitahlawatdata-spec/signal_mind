"""What a person decided about a change that may matter to a project."""

from typing import Literal
from uuid import UUID

from sqlalchemy import select

from signalmind.briefs.feedback import was_shown
from signalmind.briefs.tables import Recommendation, RecommendationChange
from signalmind.db import WorkspaceSession

Decision = Literal["seen", "ignored", "investigating", "accepted"]


async def decide(
    session: WorkspaceSession, member_id: UUID, recommendation_id: UUID, status: Decision
) -> bool:
    """Set a match's status and keep the change in its history. False if they cannot see it."""
    match = await session.get(Recommendation, recommendation_id, with_for_update=True)
    if match is None or not await was_shown(session, member_id, match.event_id):
        return False
    _change(session, member_id, match, status)
    return True


async def mark_opened(session: WorkspaceSession, member_id: UUID, event_id: UUID) -> bool:
    """Turn an event's new matches into seen ones. A decision already made stays."""
    if not await was_shown(session, member_id, event_id):
        return False
    for match in await session.scalars(
        select(Recommendation)
        .where(Recommendation.event_id == event_id, Recommendation.status == "new")
        .with_for_update()
    ):
        _change(session, member_id, match, "seen")
    return True


def _change(
    session: WorkspaceSession, member_id: UUID, match: Recommendation, status: Decision
) -> None:
    if match.status != status:
        match.status = status
        session.add(
            RecommendationChange(recommendation_id=match.id, member_id=member_id, status=status)
        )
