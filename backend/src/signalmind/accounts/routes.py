"""What a signed-in person can see and change about their own account."""

from datetime import UTC, datetime
from typing import Annotated, Literal
from uuid import UUID
from zoneinfo import available_timezones

from fastapi import APIRouter, HTTPException
from pydantic import AfterValidator, BaseModel, ConfigDict, Field, StringConstraints
from sqlalchemy import delete, func, or_, select
from sqlalchemy.dialects.postgresql import insert

from signalmind.accounts.auth import CurrentUser, Database, OwnWorkspace, SignedIn
from signalmind.accounts.emails import switch_emails
from signalmind.accounts.schedule import next_brief_at
from signalmind.accounts.tables import (
    BriefFrequency,
    EmailStatus,
    Member,
    Profile,
    SkillLevel,
    SourceSubscription,
    TopicPreference,
)
from signalmind.db import WorkspaceSession, system_session, workspace_session
from signalmind.events import TOPIC_KEYS, TOPICS
from signalmind.sources import (
    BadAddress,
    Source,
    SourceKind,
    SourcePolicy,
    UserSourceKind,
    add_user_source,
)

router = APIRouter(tags=["account"])

MAX_SOURCES = 100
# PostgreSQL text cannot hold a NUL character.
NO_NUL = r"^[^\x00]*$"


def _known_time_zone(name: str) -> str:
    if name not in available_timezones():
        raise ValueError("not a time zone name like Asia/Kolkata")
    return name


def _known_topics(topics: list[str]) -> list[str]:
    if unknown := set(topics) - TOPIC_KEYS:
        raise ValueError(f"unknown topics: {', '.join(sorted(unknown))}")
    return sorted(set(topics))


class TopicOut(BaseModel):
    key: str
    name: str
    covers: str


@router.get("/topics")
async def topics() -> list[TopicOut]:
    return [TopicOut(**topic._asdict()) for topic in TOPICS]


class Account(BaseModel):
    email: str
    email_status: EmailStatus
    # May look at and approve other people's briefs
    reviewer: bool
    onboarded: bool
    job_role: str | None
    skill_level: SkillLevel
    minutes_per_brief: int
    time_zone: str
    brief_frequency: BriefFrequency
    brief_hour: int
    brief_weekday: int
    topics: list[str]
    # Empty until onboarding is finished, and while emails are off
    next_brief_at: datetime | None


class AccountChange(BaseModel):
    """The settings to change. Those left out stay as they are; the defaults are never used."""

    model_config = ConfigDict(extra="forbid")

    job_role: Annotated[
        str,
        StringConstraints(strip_whitespace=True, min_length=1, max_length=100, pattern=NO_NUL),
    ] = ""
    skill_level: SkillLevel = "intermediate"
    minutes_per_brief: Annotated[int, Field(ge=1, le=120)] = 10
    time_zone: Annotated[str, AfterValidator(_known_time_zone)] = "UTC"
    brief_frequency: BriefFrequency = "daily"
    brief_hour: Annotated[int, Field(ge=0, le=23)] = 8
    brief_weekday: Annotated[int, Field(ge=1, le=7)] = 1
    topics: Annotated[list[str], Field(min_length=1), AfterValidator(_known_topics)] = []


async def _account(session: WorkspaceSession, user: CurrentUser) -> Account:
    profile = (
        await session.scalars(select(Profile).where(Profile.member_id == user.member_id))
    ).one()
    email_status = (
        await session.scalars(select(Member.email_status).where(Member.id == user.member_id))
    ).one()
    followed = await session.scalars(
        select(TopicPreference.topic)
        .where(TopicPreference.member_id == user.member_id)
        .order_by(TopicPreference.topic)
    )
    return Account(
        email=user.email,
        email_status=email_status,
        reviewer=user.is_reviewer,
        onboarded=profile.onboarded_at is not None,
        job_role=profile.job_role,
        skill_level=profile.skill_level,
        minutes_per_brief=profile.minutes_per_brief,
        time_zone=profile.time_zone,
        brief_frequency=profile.brief_frequency,
        brief_hour=profile.brief_hour,
        brief_weekday=profile.brief_weekday,
        topics=list(followed),
        next_brief_at=(
            next_brief_at(profile, datetime.now(UTC))
            if profile.onboarded_at and email_status == "ok"
            else None
        ),
    )


@router.get("/account")
async def read_account(user: SignedIn, session: OwnWorkspace) -> Account:
    return await _account(session, user)


@router.patch("/account")
async def change_account(change: AccountChange, user: SignedIn, session: OwnWorkspace) -> Account:
    values = change.model_dump(exclude_unset=True)
    chosen = values.pop("topics", None)
    # Locking the profile makes two changes at once wait for each other.
    profile = (
        await session.scalars(
            select(Profile).where(Profile.member_id == user.member_id).with_for_update()
        )
    ).one()
    for name, value in values.items():
        setattr(profile, name, value)
    if chosen is not None:
        await session.execute(
            delete(TopicPreference).where(
                TopicPreference.member_id == user.member_id, TopicPreference.topic.not_in(chosen)
            )
        )
        await session.execute(
            insert(TopicPreference)
            .values([{"member_id": user.member_id, "topic": topic} for topic in chosen])
            .on_conflict_do_nothing()
        )
    await session.flush()
    return await _account(session, user)


class EmailSwitch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    on: bool


@router.put("/account/emails")
async def change_emails(change: EmailSwitch, user: SignedIn, session: OwnWorkspace) -> Account:
    """Stop the briefs, or start them again after stopping them."""
    status = await switch_emails(session, user.member_id, on=change.on)
    if change.on and status != "ok":
        raise HTTPException(409, "Your address refused our email. Sign in with another address.")
    return await _account(session, user)


@router.post("/account/finish-onboarding")
async def finish_onboarding(user: SignedIn, session: OwnWorkspace) -> Account:
    """Start the briefs. Sources and a project are optional, but a brief needs the rest."""
    account = await _account(session, user)
    if not account.job_role or not account.topics:
        raise HTTPException(409, "Choose your role and at least one topic first.")
    profile = (
        await session.scalars(select(Profile).where(Profile.member_id == user.member_id))
    ).one()
    profile.onboarded_at = profile.onboarded_at or datetime.now(UTC)
    await session.flush()
    return await _account(session, user)


class SourceOut(BaseModel):
    id: UUID
    kind: SourceKind
    name: str
    url: str
    followed: bool
    # "in_review" until someone has read the source's terms and written its policy
    status: Literal["collecting", "in_review", "off"]


class NewSource(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: UserSourceKind
    address: Annotated[str, Field(min_length=1, max_length=2000)]


@router.get("/account/sources")
async def read_sources(user: SignedIn, session: OwnWorkspace) -> list[SourceOut]:
    """The sources this person follows, and every source they could follow."""
    rows = await session.execute(
        select(Source, SourcePolicy.source_id, SourceSubscription.id)
        .outerjoin(SourcePolicy, SourcePolicy.source_id == Source.id)
        .outerjoin(
            SourceSubscription,
            (SourceSubscription.source_id == Source.id)
            & (SourceSubscription.member_id == user.member_id),
        )
        .where(
            or_(
                SourceSubscription.id.is_not(None),
                Source.enabled & SourcePolicy.source_id.is_not(None),
            )
        )
        .order_by(func.lower(Source.name), Source.id)
    )
    return [
        SourceOut(
            id=source.id,
            kind=source.kind,
            name=source.name,
            url=source.url,
            followed=subscription is not None,
            status=("collecting" if source.enabled else "off") if policy else "in_review",
        )
        for source, policy, subscription in rows
    ]


async def _follow(session: WorkspaceSession, user: CurrentUser, source_id: UUID) -> None:
    following = await session.scalar(
        select(func.count())
        .select_from(SourceSubscription)
        .where(
            SourceSubscription.member_id == user.member_id,
            SourceSubscription.source_id != source_id,
        )
    )
    if (following or 0) >= MAX_SOURCES:
        raise HTTPException(409, f"You can follow {MAX_SOURCES} sources. Remove one first.")
    await session.execute(
        insert(SourceSubscription)
        .values(member_id=user.member_id, source_id=source_id)
        .on_conflict_do_nothing()
    )


@router.post("/account/sources", status_code=204)
async def add_source(new: NewSource, engine: Database, user: SignedIn) -> None:
    """Follow a feed, repository or channel by its address."""
    # One session after the other, because requests that each hold one connection while they wait
    # for a second can all wait together. A source that is then not followed goes in a day.
    try:
        async with system_session(engine) as system:
            source = await add_user_source(system, new.kind, new.address)
    except BadAddress as error:
        raise HTTPException(422, str(error)) from None
    async with workspace_session(engine, user.workspace_id) as session:
        await _follow(session, user, source.id)


@router.put("/account/sources/{source_id}", status_code=204)
async def follow_source(source_id: UUID, user: SignedIn, session: OwnWorkspace) -> None:
    # Row-level security hides a source that is private to someone else.
    if await session.get(Source, source_id) is None:
        raise HTTPException(404, "There is no such source.")
    await _follow(session, user, source_id)


@router.delete("/account/sources/{source_id}", status_code=204)
async def unfollow_source(source_id: UUID, user: SignedIn, session: OwnWorkspace) -> None:
    await session.execute(
        delete(SourceSubscription).where(
            SourceSubscription.member_id == user.member_id,
            SourceSubscription.source_id == source_id,
        )
    )
