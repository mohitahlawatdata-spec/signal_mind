"""Private data: who a user is and what they work on."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from sqlalchemy import CheckConstraint, ForeignKey, Text, UniqueConstraint, func, text
from sqlalchemy.orm import Mapped, mapped_column

from signalmind.db import Base, PrivateRecord, Record, one_of, same_workspace

MemberRole = Literal["owner", "member"]
EmailStatus = Literal["ok", "bounced", "complained", "unsubscribed"]
SkillLevel = Literal["beginner", "intermediate", "advanced"]
BriefFrequency = Literal["daily", "weekly"]


class Invite(Base):
    """An address that may sign in, in lower case. Workspaces cannot see this list."""

    __tablename__ = "invite"
    __table_args__ = (CheckConstraint("email = lower(btrim(email))", name="email"),)

    email: Mapped[str] = mapped_column(primary_key=True)
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())


class Workspace(Record):
    """The boundary for private data. Everyone gets one of their own at sign-up."""

    __tablename__ = "workspace"

    name: Mapped[str]
    # Whose personal workspace this is. Empty for a team workspace.
    personal_user_id: Mapped[UUID | None] = mapped_column(unique=True)


class Member(PrivateRecord):
    """A person in a workspace."""

    __tablename__ = "member"
    __table_args__ = (
        one_of("role", MemberRole),
        one_of("email_status", EmailStatus),
        UniqueConstraint("workspace_id", "id"),
        UniqueConstraint("workspace_id", "user_id"),
    )

    user_id: Mapped[UUID] = mapped_column(index=True)  # The ID from Supabase Auth
    email: Mapped[str]
    # Send only when "ok".
    email_status: Mapped[EmailStatus] = mapped_column(Text, server_default=text("'ok'"))
    role: Mapped[MemberRole] = mapped_column(Text)


class Profile(PrivateRecord):
    """A member's answers from onboarding."""

    __tablename__ = "profile"
    __table_args__ = (
        same_workspace("member_id", "member"),
        one_of("skill_level", SkillLevel),
        one_of("brief_frequency", BriefFrequency),
        CheckConstraint("minutes_per_brief > 0", name="minutes_per_brief"),
        CheckConstraint("brief_hour BETWEEN 0 AND 23", name="brief_hour"),
        CheckConstraint("brief_weekday BETWEEN 1 AND 7", name="brief_weekday"),
        UniqueConstraint("workspace_id", "member_id"),
    )

    member_id: Mapped[UUID]
    job_role: Mapped[str | None]
    skill_level: Mapped[SkillLevel] = mapped_column(Text, server_default=text("'intermediate'"))
    minutes_per_brief: Mapped[int] = mapped_column(server_default=text("10"))
    time_zone: Mapped[str] = mapped_column(server_default=text("'UTC'"))  # Like Asia/Kolkata
    brief_frequency: Mapped[BriefFrequency] = mapped_column(Text, server_default=text("'daily'"))
    brief_hour: Mapped[int] = mapped_column(server_default=text("8"))  # In their time zone
    brief_weekday: Mapped[int] = mapped_column(server_default=text("1"))  # Weekly only; 1 is Monday
    # Empty until onboarding is finished. Build no briefs before that.
    onboarded_at: Mapped[datetime | None]
    updated_at: Mapped[datetime] = mapped_column(server_default=func.now(), onupdate=func.now())


class TopicPreference(PrivateRecord):
    """A topic that a member follows. It matches `event.topics`."""

    __tablename__ = "topic_preference"
    __table_args__ = (
        same_workspace("member_id", "member"),
        UniqueConstraint("workspace_id", "member_id", "topic"),
    )

    member_id: Mapped[UUID]
    topic: Mapped[str]


class SourceSubscription(PrivateRecord):
    """A source that a member follows."""

    __tablename__ = "source_subscription"
    __table_args__ = (
        same_workspace("member_id", "member"),
        UniqueConstraint("workspace_id", "member_id", "source_id"),
    )

    member_id: Mapped[UUID]
    source_id: Mapped[UUID] = mapped_column(ForeignKey("source.id", ondelete="CASCADE"), index=True)


class Project(PrivateRecord):
    """Something a workspace is building, described by hand."""

    __tablename__ = "project"
    __table_args__ = (UniqueConstraint("workspace_id", "id"),)

    name: Mapped[str]
    goal: Mapped[str]
    constraints: Mapped[str | None]
    environment: Mapped[str | None]
    archived_at: Mapped[datetime | None]
    updated_at: Mapped[datetime] = mapped_column(server_default=func.now(), onupdate=func.now())


class ProjectComponent(PrivateRecord):
    """A tool, model or library that a project uses."""

    __tablename__ = "project_component"
    __table_args__ = (
        same_workspace("project_id", "project"),
        UniqueConstraint("workspace_id", "id"),
        UniqueConstraint("workspace_id", "project_id", "name"),
    )

    project_id: Mapped[UUID]
    name: Mapped[str]
    version: Mapped[str | None]
