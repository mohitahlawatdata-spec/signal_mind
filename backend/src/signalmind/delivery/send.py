"""Send one brief, once.

The delivery row is written before the email is handed over, and its ID is the key that the
email service uses to ignore a repeat. So after a crash at any point the same email is offered
again under the same key, and the reader gets one.
"""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncEngine

from signalmind.accounts import Member
from signalmind.briefs import Brief
from signalmind.db import WorkspaceSession, workspace_session
from signalmind.delivery.content import load_content
from signalmind.delivery.links import LinkKey
from signalmind.delivery.mailer import Mailer
from signalmind.delivery.message import Links, Message, brief_message
from signalmind.delivery.tables import Delivery
from signalmind.jobs import JobFailure
from signalmind.settings import Settings

# A morning brief is no use at night. This must stay well below the 24 hours for which Resend
# remembers a key, because after that a repeat would be a second email.
MOST_LATE = timedelta(hours=6)


class TooLate(JobFailure):
    def __init__(self) -> None:
        super().__init__("The brief's time passed too long ago to send it", retry=False)


@dataclass(frozen=True)
class Outgoing:
    delivery_id: UUID
    message: Message


async def send_brief(
    engine: AsyncEngine, mailer: Mailer, settings: Settings, workspace_id: UUID, brief_id: UUID
) -> bool:
    """Whether an email was handed over. False means that there was nothing left to do."""
    async with workspace_session(engine, workspace_id) as session:
        outgoing = await _claim(session, settings, brief_id, datetime.now(UTC))
    if outgoing is None:
        return False
    provider_id = await mailer.send(outgoing.message, key=str(outgoing.delivery_id))
    async with workspace_session(engine, workspace_id) as session:
        await _record_sent(session, outgoing.delivery_id, provider_id)
    return True


async def _claim(
    session: WorkspaceSession, settings: Settings, brief_id: UUID, now: datetime
) -> Outgoing | None:
    brief = await session.get(Brief, brief_id, with_for_update=True)
    if brief is None or brief.status != "ready" or brief.send_at > now:
        return None
    if settings.review_briefs and brief.approved_at is None:
        return None
    delivery = (
        await session.scalars(
            select(Delivery)
            .where(Delivery.brief_id == brief_id, Delivery.channel == "email")
            .with_for_update()
        )
    ).one_or_none()
    # "failed" gets here only when a person retries the dead job.
    if delivery and (
        delivery.status not in ("pending", "sending", "failed") or delivery.provider_message_id
    ):
        return None
    member = await session.get_one(Member, brief.member_id)
    content = await load_content(session, brief)
    if member.email_status != "ok" or not content.items:
        if delivery is None:
            brief.status = "skipped"
        else:
            delivery.status = "failed"
            delivery.failure_reason = "Emails were switched off, or nothing was left to send"
        return None
    if now - brief.send_at > MOST_LATE:
        raise TooLate
    if delivery is None:
        delivery = Delivery(brief_id=brief_id, channel="email", recipient=member.email)
        session.add(delivery)
        await session.flush()
    delivery.status = "sending"
    links = Links(web=settings.web_origin, api=settings.api_url, key=LinkKey.of(delivery))
    # The address of the first try, or the repeated email would differ from it
    return Outgoing(delivery.id, brief_message(delivery.recipient, content, links))


async def _record_sent(
    session: WorkspaceSession, delivery_id: UUID, provider_id: str | None
) -> None:
    delivery = await session.get(Delivery, delivery_id, with_for_update=True)
    if delivery is None:
        return
    delivery.provider_message_id = delivery.provider_message_id or provider_id
    # Resend may have reported on it already.
    if delivery.status in ("pending", "sending", "failed"):
        delivery.status = "sent"
        delivery.failure_reason = None
        delivery.sent_at = datetime.now(UTC)


async def give_up(engine: AsyncEngine, workspace_id: UUID, brief_id: UUID, reason: str) -> None:
    """Record that a brief will not be tried again."""
    async with workspace_session(engine, workspace_id) as session:
        brief = await session.get(Brief, brief_id, with_for_update=True)
        if brief is None:
            return
        delivery = (
            await session.scalars(
                select(Delivery).where(Delivery.brief_id == brief_id).with_for_update()
            )
        ).one_or_none()
        if delivery is None:
            member = await session.get_one(Member, brief.member_id)
            delivery = Delivery(
                brief_id=brief_id, channel="email", recipient=member.email, status="pending"
            )
            session.add(delivery)
        if delivery.status in ("pending", "sending", "failed"):
            delivery.status = "failed"
            delivery.failure_reason = reason
