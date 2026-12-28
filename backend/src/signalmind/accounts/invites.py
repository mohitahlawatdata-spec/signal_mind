"""The invite list: who may sign in. Sign-in checks it before it sends the first email, and
the API checks it on every request, so removing someone shuts them out at once."""

from collections.abc import Sequence

from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert

from signalmind.accounts.tables import Invite
from signalmind.db import SystemSession


def _tidy(email: str) -> str:
    return email.strip().lower()


async def is_invited(session: SystemSession, email: str) -> bool:
    return await session.get(Invite, _tidy(email)) is not None


async def invite(session: SystemSession, email: str) -> None:
    await session.execute(insert(Invite).values(email=_tidy(email)).on_conflict_do_nothing())


async def remove_invite(session: SystemSession, email: str) -> bool:
    """Shut someone out and keep their data. False if they were not on the list."""
    removed = await session.scalars(
        delete(Invite).where(Invite.email == _tidy(email)).returning(Invite.email)
    )
    return removed.first() is not None


async def list_invites(session: SystemSession) -> Sequence[str]:
    return (await session.scalars(select(Invite.email).order_by(Invite.email))).all()
