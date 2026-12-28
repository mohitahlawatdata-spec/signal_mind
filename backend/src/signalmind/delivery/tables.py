"""Private data: each attempt to get a brief to its reader."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from sqlalchemy import Text, UniqueConstraint, func, text
from sqlalchemy.orm import Mapped, mapped_column

from signalmind.db import PrivateRecord, one_of, same_workspace

DeliveryChannel = Literal["email"]
DeliveryStatus = Literal[
    "pending", "sending", "sent", "delivered", "bounced", "complained", "failed"
]


class Delivery(PrivateRecord):
    """A brief sent through one channel. There is one row per brief and channel, however
    many times sending is tried, and its ID is the key that stops a second email."""

    __tablename__ = "delivery"
    __table_args__ = (
        same_workspace("brief_id", "brief"),
        one_of("channel", DeliveryChannel),
        one_of("status", DeliveryStatus),
        UniqueConstraint("workspace_id", "brief_id", "channel"),
    )

    brief_id: Mapped[UUID]
    channel: Mapped[DeliveryChannel] = mapped_column(Text)
    recipient: Mapped[str]
    status: Mapped[DeliveryStatus] = mapped_column(Text, server_default=text("'pending'"))
    provider_message_id: Mapped[str | None] = mapped_column(unique=True)
    failure_reason: Mapped[str | None]
    # Goes into the links of this email. It proves that whoever follows one got the email, and
    # lets them rate its items and switch emails off and on, and nothing else.
    link_secret: Mapped[str] = mapped_column(
        server_default=text("replace(gen_random_uuid()::text || gen_random_uuid()::text, '-', '')")
    )
    sent_at: Mapped[datetime | None]
    updated_at: Mapped[datetime] = mapped_column(server_default=func.now(), onupdate=func.now())
