"""Shared content: sources, what we may do with each, and what they published."""

from datetime import date, datetime
from typing import Any, Literal
from uuid import UUID

from sqlalchemy import CheckConstraint, ForeignKey, Index, Text, UniqueConstraint, func, text
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import Mapped, mapped_column

from signalmind.db import Base, Record, one_of

SourceKind = Literal["feed", "github_releases", "arxiv", "hugging_face", "youtube"]
AccessMethod = Literal["feed", "api"]
ContentLevel = Literal["full_text", "summary_only", "metadata_only"]


class Source(Record):
    """Somewhere items come from. It is fetched only if it is enabled and has a policy.

    Users can add sources. Until a source has a policy, only its subscribers can see it.
    """

    __tablename__ = "source"
    __table_args__ = (
        one_of("kind", SourceKind),
        # A name and password in an address would be readable by every subscriber.
        CheckConstraint("url ~ '^https?://[^/@]+(/|$)'", name="url"),
        CheckConstraint("poll_minutes > 0", name="poll_minutes"),
        UniqueConstraint("kind", "url"),
    )

    kind: Mapped[SourceKind] = mapped_column(Text)
    name: Mapped[str]
    url: Mapped[str]
    enabled: Mapped[bool] = mapped_column(server_default=text("false"))
    poll_minutes: Mapped[int] = mapped_column(server_default=text("60"))
    # Where the last poll stopped: ETag, Last-Modified, page or whatever the connector needs.
    position: Mapped[dict[str, Any]] = mapped_column(JSONB, server_default=text("'{}'"))
    last_polled_at: Mapped[datetime | None]
    last_succeeded_at: Mapped[datetime | None]
    failures_in_a_row: Mapped[int] = mapped_column(server_default=text("0"))


class SourcePolicy(Base):
    """What a source's terms allow, as in docs/source-rights.md."""

    __tablename__ = "source_policy"
    __table_args__ = (
        one_of("access_method", AccessMethod),
        one_of("may_store", ContentLevel),
        CheckConstraint("keep_days > 0", name="keep_days"),
    )

    source_id: Mapped[UUID] = mapped_column(
        ForeignKey("source.id", ondelete="CASCADE"), primary_key=True
    )
    access_method: Mapped[AccessMethod] = mapped_column(Text)
    may_store: Mapped[ContentLevel] = mapped_column(Text)
    # Refresh or delete stored content after this many days. Empty means no limit.
    keep_days: Mapped[int | None]
    # If false, its items also stay out of events: no merging, claims or ranking.
    model_may_process: Mapped[bool]
    attribution: Mapped[str]
    terms_url: Mapped[str]
    checked_on: Mapped[date]


class Item(Record):
    """One post, release, paper or video. Its text is in `item_version`."""

    __tablename__ = "item"
    __table_args__ = (UniqueConstraint("source_id", "external_id"),)

    # Points at the policy, not the source, so nothing can be stored without one.
    source_id: Mapped[UUID] = mapped_column(ForeignKey("source_policy.source_id"))
    external_id: Mapped[str]  # The source's own ID for it
    url: Mapped[str]
    clean_url: Mapped[str] = mapped_column(index=True)  # Without tracking parts
    title: Mapped[str]
    authors: Mapped[list[str]] = mapped_column(ARRAY(Text), server_default=text("'{}'"))
    published_at: Mapped[datetime | None] = mapped_column(index=True)
    last_seen_at: Mapped[datetime] = mapped_column(server_default=func.now())


class ItemVersion(Record):
    """An item's content as fetched. An edit adds a version, so quotes keep their source."""

    __tablename__ = "item_version"
    __table_args__ = (
        one_of("content_level", ContentLevel),
        CheckConstraint("content_level <> 'metadata_only' OR body IS NULL", name="body"),
        CheckConstraint("number > 0", name="number"),
        UniqueConstraint("item_id", "number"),
        Index(None, "fingerprint"),
    )

    item_id: Mapped[UUID] = mapped_column(ForeignKey("item.id", ondelete="CASCADE"))
    number: Mapped[int]
    title: Mapped[str]
    content_level: Mapped[ContentLevel] = mapped_column(Text)
    # Untrusted text. To honour keep_days, empty this and keep the row that claims cite.
    body: Mapped[str | None]
    fingerprint: Mapped[str]
