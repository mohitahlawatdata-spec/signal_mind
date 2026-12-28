"""What Resend reports after sending: delivered, bounced or marked as spam."""

import base64
import binascii
import hashlib
import hmac
import logging
import time
from collections.abc import Mapping
from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ValidationError
from sqlalchemy.ext.asyncio import AsyncEngine

from signalmind.accounts import stop_emails
from signalmind.briefs import Brief
from signalmind.db import workspace_session
from signalmind.delivery.tables import Delivery, DeliveryStatus

logger = logging.getLogger(__name__)

OLDEST_SECONDS = 300

STATUSES: dict[str, DeliveryStatus] = {
    "email.sent": "sent",
    "email.delivered": "delivered",
    "email.bounced": "bounced",
    # Resend refused to try, because the address bounced or complained before.
    "email.suppressed": "bounced",
    "email.complained": "complained",
    "email.failed": "failed",
}
# Reports can arrive twice and in any order, so a status only ever moves up this list.
ORDER: list[DeliveryStatus] = [
    "pending",
    "sending",
    "sent",
    "failed",
    "delivered",
    "bounced",
    "complained",
]


class BadSignature(Exception):
    """The report did not come from Resend, or is an old one sent again."""


class _Tags(BaseModel):
    workspace: UUID
    delivery: UUID


class _Data(BaseModel):
    email_id: str
    tags: _Tags


class Report(BaseModel):
    type: str
    created_at: datetime
    data: _Data


def check_signature(secret: str, headers: Mapping[str, str], body: bytes) -> None:
    """The signing scheme of Svix, which Resend uses: https://docs.svix.com/receiving/verifying-payloads/how-manual"""
    sent_at = headers.get("svix-timestamp", "")
    try:
        key = base64.b64decode(secret.removeprefix("whsec_"), validate=True)
        age = abs(time.time() - int(sent_at))
    except (binascii.Error, ValueError):
        raise BadSignature from None
    signed = f"{headers.get('svix-id', '')}.{sent_at}.".encode() + body
    expected = base64.b64encode(hmac.new(key, signed, hashlib.sha256).digest())
    given = [
        signature.encode()
        for version, _, signature in (
            entry.partition(",") for entry in headers.get("svix-signature", "").split(" ")
        )
        if version == "v1"
    ]
    if age > OLDEST_SECONDS or not any(hmac.compare_digest(expected, one) for one in given):
        raise BadSignature


async def record_report(engine: AsyncEngine, body: bytes) -> None:
    """Record it, and stop emailing an address that bounced or complained."""
    try:
        report = Report.model_validate_json(body)
    except ValidationError:
        return  # About another email of ours, such as a sign-in link
    status = STATUSES.get(report.type)
    if status is None:
        return
    async with workspace_session(engine, report.data.tags.workspace) as session:
        delivery = await session.get(Delivery, report.data.tags.delivery, with_for_update=True)
        if delivery is None or delivery.provider_message_id not in (None, report.data.email_id):
            return
        delivery.provider_message_id = report.data.email_id
        if ORDER.index(status) > ORDER.index(delivery.status):
            delivery.status = status
            delivery.failure_reason = "Resend could not send it" if status == "failed" else None
            if delivery.sent_at is None and status != "failed":
                delivery.sent_at = report.created_at
        if status in ("bounced", "complained"):
            brief = await session.get_one(Brief, delivery.brief_id)
            await stop_emails(session, brief.member_id, delivery.recipient, status)
    if status == "failed":
        logger.error("email failed", extra={"delivery_id": report.data.tags.delivery})
    elif status in ("bounced", "complained"):
        logger.warning("emails stopped", extra={"reason": status})
