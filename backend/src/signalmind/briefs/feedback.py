"""What a member did: opened, rated or saved. Email and web both record it here."""

from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import delete, exists, func, select
from sqlalchemy.dialects.postgresql import insert

from signalmind.briefs.tables import (
    Brief,
    BriefItem,
    Feedback,
    FeedbackChannel,
    Rating,
    SavedItem,
    Visit,
)
from signalmind.db import WorkspaceSession


async def was_shown(
    session: WorkspaceSession,
    member_id: UUID,
    event_id: UUID,
    brief_item_id: UUID | None = None,
) -> bool:
    """Whether a finished brief of this member had the event, in that very item if one is given."""
    query = (
        select(BriefItem.id)
        .join(Brief, Brief.id == BriefItem.brief_id)
        .where(
            Brief.member_id == member_id,
            Brief.status == "ready",
            BriefItem.event_id == event_id,
        )
    )
    if brief_item_id is not None:
        query = query.where(BriefItem.id == brief_item_id)
    return bool(await session.scalar(select(exists(query))))


async def rate_event(
    session: WorkspaceSession,
    member_id: UUID,
    event_id: UUID,
    rating: Rating,
    channel: FeedbackChannel,
    brief_item_id: UUID | None = None,
) -> bool:
    """Record a member's rating. The latest one replaces any other, wherever it came from.

    Returns False and records nothing if the event was not in a finished brief of theirs.
    """
    if not await was_shown(session, member_id, event_id, brief_item_id):
        return False
    latest = {"rating": rating, "channel": channel, "brief_item_id": brief_item_id}
    await session.execute(
        insert(Feedback)
        .values(member_id=member_id, event_id=event_id, **latest)
        .on_conflict_do_update(
            index_elements=["workspace_id", "member_id", "event_id"],
            set_=latest | {"updated_at": func.now()},
        )
    )
    return True


async def clear_rating(session: WorkspaceSession, member_id: UUID, event_id: UUID) -> None:
    await session.execute(
        delete(Feedback).where(Feedback.member_id == member_id, Feedback.event_id == event_id)
    )


async def save_event(session: WorkspaceSession, member_id: UUID, event_id: UUID) -> bool:
    """Keep an event to come back to. Returns False if it was not in a finished brief of theirs."""
    if not await was_shown(session, member_id, event_id):
        return False
    await session.execute(
        insert(SavedItem).values(member_id=member_id, event_id=event_id).on_conflict_do_nothing()
    )
    return True


async def unsave_event(session: WorkspaceSession, member_id: UUID, event_id: UUID) -> None:
    await session.execute(
        delete(SavedItem).where(SavedItem.member_id == member_id, SavedItem.event_id == event_id)
    )


async def record_visit(session: WorkspaceSession, member_id: UUID) -> None:
    await session.execute(
        insert(Visit)
        .values(member_id=member_id, day=datetime.now(UTC).date())
        .on_conflict_do_nothing()
    )
