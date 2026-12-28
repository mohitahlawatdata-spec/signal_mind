"""Whether we may email a member. Only "ok" allows it."""

from typing import Literal
from uuid import UUID

from sqlalchemy import select

from signalmind.accounts.tables import EmailStatus, Member
from signalmind.db import WorkspaceSession


async def _locked(session: WorkspaceSession, member_id: UUID) -> Member:
    query = select(Member).where(Member.id == member_id).with_for_update()
    return (await session.scalars(query.execution_options(populate_existing=True))).one()


async def switch_emails(session: WorkspaceSession, member_id: UUID, *, on: bool) -> EmailStatus:
    """Do what the member asked, and return the result.

    It never undoes a bounce or a complaint: sending again would harm delivery to everyone.
    """
    member = await _locked(session, member_id)
    if on and member.email_status == "unsubscribed":
        member.email_status = "ok"
    elif not on and member.email_status == "ok":
        member.email_status = "unsubscribed"
    return member.email_status


async def stop_emails(
    session: WorkspaceSession,
    member_id: UUID,
    address: str,
    why: Literal["bounced", "complained"],
) -> None:
    """Send nothing more to this address. A newer address of the member is not affected."""
    member = await _locked(session, member_id)
    if member.email == address and member.email_status != "complained":
        member.email_status = why
