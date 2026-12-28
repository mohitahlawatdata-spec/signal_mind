"""Shared content: what happened, and the claims and quotes behind it."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from sqlalchemy import CheckConstraint, ForeignKey, Index, Text, UniqueConstraint, func, text
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import Mapped, mapped_column

from signalmind.db import Base, Record, one_of

ChangeType = Literal[
    "release", "update", "deprecation", "security", "pricing", "research", "policy", "other"
]
ClaimBasis = Literal["vendor_statement", "independent_evidence"]
EvidenceStance = Literal["supports", "contradicts"]


class Event(Record):
    """One development, however many items cover it."""

    __tablename__ = "event"
    __table_args__ = (
        one_of("change_type", ChangeType),
        CheckConstraint("revision > 0", name="revision"),
        Index(None, "topics", postgresql_using="gin"),
    )

    title: Mapped[str]
    what_changed: Mapped[str]
    who_it_affects: Mapped[str]
    change_type: Mapped[ChangeType] = mapped_column(Text)
    # Keys from topics.py
    topics: Mapped[list[str]] = mapped_column(ARRAY(Text), server_default=text("'{}'"))
    # Names of products, models, companies and people
    entities: Mapped[list[str]] = mapped_column(ARRAY(Text), server_default=text("'{}'"))
    happened_at: Mapped[datetime] = mapped_column(index=True)
    # True when no source gave its full text
    summary_only: Mapped[bool]
    # Goes up when the event materially changes, so a brief may show it again.
    revision: Mapped[int] = mapped_column(server_default=text("1"))
    updated_at: Mapped[datetime] = mapped_column(server_default=func.now(), onupdate=func.now())


class EventItem(Base):
    """An item that covers an event."""

    __tablename__ = "event_item"

    event_id: Mapped[UUID] = mapped_column(
        ForeignKey("event.id", ondelete="CASCADE"), primary_key=True
    )
    item_id: Mapped[UUID] = mapped_column(ForeignKey("item.id"), primary_key=True, index=True)


class Claim(Record):
    """One factual statement about an event."""

    __tablename__ = "claim"
    __table_args__ = (one_of("basis", ClaimBasis), UniqueConstraint("event_id", "position"))

    event_id: Mapped[UUID] = mapped_column(ForeignKey("event.id", ondelete="CASCADE"))
    position: Mapped[int]
    statement: Mapped[str]
    basis: Mapped[ClaimBasis] = mapped_column(Text)
    uncertainty: Mapped[str | None]


class ClaimEvidence(Record):
    """An exact quote, from one version of one item, for or against a claim."""

    __tablename__ = "claim_evidence"
    __table_args__ = (
        one_of("stance", EvidenceStance),
        CheckConstraint("btrim(quote) <> ''", name="quote"),
    )

    claim_id: Mapped[UUID] = mapped_column(ForeignKey("claim.id", ondelete="CASCADE"), index=True)
    # No cascade: a version that a claim cites cannot be deleted from under it.
    item_version_id: Mapped[UUID] = mapped_column(ForeignKey("item_version.id"), index=True)
    quote: Mapped[str]
    stance: Mapped[EvidenceStance] = mapped_column(Text, server_default=text("'supports'"))
