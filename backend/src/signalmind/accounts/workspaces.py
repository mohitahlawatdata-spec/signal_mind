"""The few questions that span workspaces. Each is one narrow database function."""

from collections.abc import Sequence
from uuid import UUID

from sqlalchemy import func, select

from signalmind.db import APP_SCHEMA, SystemSession

_functions = getattr(func, APP_SCHEMA)


async def ensure_personal_workspace(session: SystemSession, user_id: UUID, email: str) -> UUID:
    """The user's own workspace, created with a member and a profile if it is missing.

    Safe to repeat. A new email address replaces the old one. Call this only with a user
    ID and address that sign-in has verified.
    """
    workspace_id: UUID = (
        await session.execute(select(_functions.ensure_personal_workspace(user_id, email)))
    ).scalar_one()
    return workspace_id


async def find_workspace_ids(session: SystemSession, user_id: UUID) -> Sequence[UUID]:
    """The workspaces that a user belongs to."""
    return (
        (await session.execute(select(_functions.workspace_ids_of_user(user_id)))).scalars().all()
    )


async def list_workspace_ids(session: SystemSession) -> Sequence[UUID]:
    """Every workspace, for scheduled work that then opens a session for each one."""
    rows = await session.execute(select(_functions.all_workspace_ids()))
    return rows.scalars().all()
