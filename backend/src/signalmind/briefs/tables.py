"""Private data: what each member was shown, and what they did with it."""

from datetime import date, datetime
from decimal import Decimal
from typing import Any, Literal
from uuid import UUID

from sqlalchemy import CheckConstraint, ForeignKey, Index, Text, UniqueConstraint, func, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from signalmind.db import PrivateRecord, one_of, same_workspace

BriefStatus = Literal["draft", "in_review", "ready", "expired", "skipped"]
RecommendationStatus = Literal["new", "seen", "ignored", "investigating", "accepted"]
Rating = Literal["relevant", "not_relevant", "skipped"]
FeedbackChannel = Literal["web", "email"]


class Brief(PrivateRecord):
    """One member's brief for one day. Only a "ready" brief may be sent."""

    __tablename__ = "brief"
    __table_args__ = (
        same_workspace("member_id", "member"),
        one_of("status", BriefStatus),
        UniqueConstraint("workspace_id", "id"),
        UniqueConstraint("workspace_id", "member_id", "brief_date"),
    )

    member_id: Mapped[UUID]
    brief_date: Mapped[date]  # In the member's time zone
    send_at: Mapped[datetime]
    # "draft" while it is being built. A held brief is "in_review" until approved, and "expired"
    # if that comes too late. "skipped" means that it is not sent on purpose: nothing qualified,
    # the reviewer said no, or the reader's emails are off.
    status: Mapped[BriefStatus] = mapped_column(Text, server_default=text("'draft'"))
    # When the reviewer approved it. In review mode nothing is sent without this.
    approved_at: Mapped[datetime | None]
    # The status that the reviewer was last emailed about
    reviewer_told: Mapped[str | None]
    updated_at: Mapped[datetime] = mapped_column(server_default=func.now(), onupdate=func.now())


class Recommendation(PrivateRecord):
    """An event that may matter to a project."""

    __tablename__ = "recommendation"
    __table_args__ = (
        same_workspace("project_id", "project"),
        same_workspace("component_id", "project_component", on_delete="SET NULL (component_id)"),
        one_of("status", RecommendationStatus),
        UniqueConstraint("workspace_id", "id"),
        UniqueConstraint("workspace_id", "project_id", "event_id"),
    )

    project_id: Mapped[UUID]
    component_id: Mapped[UUID | None]  # The affected part of the project
    event_id: Mapped[UUID] = mapped_column(ForeignKey("event.id"), index=True)
    reason: Mapped[str]
    likely_impact: Mapped[str]
    uncertainty: Mapped[str]
    relevance: Mapped[Decimal]  # A ranking signal, not a probability
    status: Mapped[RecommendationStatus] = mapped_column(Text, server_default=text("'new'"))
    updated_at: Mapped[datetime] = mapped_column(server_default=func.now(), onupdate=func.now())


class RecommendationChange(PrivateRecord):
    """One decision about a recommendation. Together they are its history."""

    __tablename__ = "recommendation_change"
    __table_args__ = (
        same_workspace("recommendation_id", "recommendation"),
        same_workspace("member_id", "member", on_delete="SET NULL (member_id)"),
        one_of("status", RecommendationStatus),
        Index(None, "workspace_id", "recommendation_id"),
    )

    recommendation_id: Mapped[UUID]
    member_id: Mapped[UUID | None]  # Who decided
    status: Mapped[RecommendationStatus] = mapped_column(Text)


class BriefItem(PrivateRecord):
    """One entry in a brief: a ranked event, or a link to a video, which is never ranked.

    The title and summary are copies, so a past brief still shows what was sent.
    """

    __tablename__ = "brief_item"
    __table_args__ = (
        same_workspace("brief_id", "brief"),
        same_workspace(
            "recommendation_id", "recommendation", on_delete="SET NULL (recommendation_id)"
        ),
        CheckConstraint(
            "(event_id IS NOT NULL AND video_item_id IS NULL AND event_revision IS NOT NULL"
            " AND summary IS NOT NULL AND reason IS NOT NULL AND next_step IS NOT NULL"
            " AND score IS NOT NULL)"
            " OR (event_id IS NULL AND video_item_id IS NOT NULL AND score IS NULL)",
            name="event_or_video",
        ),
        UniqueConstraint("workspace_id", "id"),
        UniqueConstraint("workspace_id", "brief_id", "position"),
    )

    brief_id: Mapped[UUID]
    position: Mapped[int]
    title: Mapped[str]
    event_id: Mapped[UUID | None] = mapped_column(ForeignKey("event.id"), index=True)
    event_revision: Mapped[int | None]
    summary: Mapped[str | None]
    reason: Mapped[str | None]
    next_step: Mapped[str | None]
    evidence_limits: Mapped[str | None]
    score: Mapped[Decimal | None]
    score_parts: Mapped[dict[str, Any]] = mapped_column(JSONB, server_default=text("'{}'"))
    recommendation_id: Mapped[UUID | None]
    # Goes when the video link must be deleted under its source's policy.
    video_item_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("item.id", ondelete="CASCADE"), index=True
    )


class Feedback(PrivateRecord):
    """A member's latest rating of an event, from email or web."""

    __tablename__ = "feedback"
    __table_args__ = (
        same_workspace("member_id", "member"),
        same_workspace("brief_item_id", "brief_item", on_delete="SET NULL (brief_item_id)"),
        one_of("rating", Rating),
        one_of("channel", FeedbackChannel),
        UniqueConstraint("workspace_id", "member_id", "event_id"),
    )

    member_id: Mapped[UUID]
    event_id: Mapped[UUID] = mapped_column(ForeignKey("event.id"), index=True)
    brief_item_id: Mapped[UUID | None]  # Where they rated it, if in a brief
    rating: Mapped[Rating] = mapped_column(Text)
    channel: Mapped[FeedbackChannel] = mapped_column(Text)
    updated_at: Mapped[datetime] = mapped_column(server_default=func.now(), onupdate=func.now())


class SavedItem(PrivateRecord):
    """An event that a member saved, or a link they added by hand."""

    __tablename__ = "saved_item"
    __table_args__ = (
        same_workspace("member_id", "member"),
        CheckConstraint(
            "(event_id IS NOT NULL AND url IS NULL AND title IS NULL)"
            " OR (event_id IS NULL AND url IS NOT NULL AND title IS NOT NULL)",
            name="event_or_link",
        ),
        CheckConstraint("url ~ '^https?://'", name="url"),
        UniqueConstraint("workspace_id", "member_id", "event_id"),
    )

    member_id: Mapped[UUID]
    event_id: Mapped[UUID | None] = mapped_column(ForeignKey("event.id"), index=True)
    url: Mapped[str | None]
    title: Mapped[str | None]
    note: Mapped[str | None]


class Visit(PrivateRecord):
    """A day, in UTC, on which a member opened a brief or an event in the web app. It is one row
    a day and says nothing of what they opened, because it only answers whether people come back."""

    __tablename__ = "visit"
    __table_args__ = (
        same_workspace("member_id", "member"),
        UniqueConstraint("workspace_id", "member_id", "day"),
    )

    member_id: Mapped[UUID]
    day: Mapped[date]
