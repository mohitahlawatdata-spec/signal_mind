"""What has to happen now for the briefs of one workspace. The worker asks every minute.

A brief goes from "draft" to "in_review" in review mode, and to "ready" once it is approved or if
there is no review. Only a "ready" brief is sent, and in review mode only an approved one.
"""

from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from uuid import UUID
from zoneinfo import ZoneInfo

from sqlalchemy import exists, or_, select, update
from sqlalchemy.dialects.postgresql import insert

from signalmind.accounts import Member, Profile, brief_time_on, next_brief
from signalmind.briefs import Brief, BriefItem
from signalmind.db import WorkspaceSession
from signalmind.delivery.message import Held
from signalmind.delivery.tables import Delivery
from signalmind.settings import Settings

_HAS_DELIVERY = exists().where(Delivery.brief_id == Brief.id)
_UNFINISHED = ("pending", "sending")


@dataclass(frozen=True)
class ToBuild:
    member_id: UUID
    brief_date: date
    send_at: datetime


@dataclass
class Plan:
    build: list[ToBuild] = field(default_factory=list)
    send: list[UUID] = field(default_factory=list)
    missed: int = 0  # Briefs whose time passed just now before they were ready
    building: bool = False
    tell_waiting: bool = False
    tell_missed: bool = False


async def plan(session: WorkspaceSession, settings: Settings, now: datetime) -> Plan:
    """Bring the workspace's briefs up to date with the clock and with changed settings."""
    result = Plan()
    readers = (
        await session.execute(
            select(Member.id, Profile)
            .join(Profile, Profile.member_id == Member.id)
            .where(Member.email_status == "ok", Profile.onboarded_at.is_not(None))
        )
    ).all()
    for member_id, profile in readers:
        await _follow_settings(session, member_id, profile, now)
        day, send_at = next_brief(profile, now)
        if send_at - now <= timedelta(hours=settings.brief_lead_hours) and not await session.scalar(
            select(exists().where(Brief.member_id == member_id, Brief.brief_date == day))
        ):
            result.build.append(ToBuild(member_id, day, send_at))

    if settings.review_briefs:
        # Built while there was no review, or by something that does not know about it
        await session.execute(
            update(Brief)
            .where(Brief.status == "ready", Brief.approved_at.is_(None), ~_HAS_DELIVERY)
            .values(status="in_review")
        )
    # A reader without email is not missing anything, so nobody is alerted.
    has_email = exists().where(Member.id == Brief.member_id, Member.email_status == "ok")
    too_late = (Brief.status.in_(("draft", "in_review")), Brief.send_at <= now)
    await session.execute(update(Brief).where(*too_late, ~has_email).values(status="skipped"))
    missed = await session.execute(
        update(Brief).where(*too_late).values(status="expired").returning(Brief.id)
    )
    result.missed = len(missed.all())

    result.send = list(
        await session.scalars(
            select(Brief.id)
            .outerjoin(Delivery, Delivery.brief_id == Brief.id)
            .where(
                Brief.status == "ready",
                Brief.send_at <= now,
                or_(Delivery.id.is_(None), Delivery.status.in_(_UNFINISHED)),
            )
        )
    )
    held = await untold(session)
    result.tell_waiting = any(not brief.missed for brief in held)
    result.tell_missed = any(brief.missed for brief in held)
    # Builds normally take minutes. One that takes longer should not hold up the news.
    result.building = bool(result.build) or bool(
        await session.scalar(
            select(
                exists().where(
                    Brief.status == "draft", Brief.created_at > now - timedelta(minutes=30)
                )
            )
        )
    )
    return result


async def _follow_settings(
    session: WorkspaceSession, member_id: UUID, profile: Profile, now: datetime
) -> None:
    """Move or remove briefs that are built but not due, after a change of settings."""
    briefs = await session.scalars(
        select(Brief)
        .where(
            Brief.member_id == member_id,
            Brief.status.in_(("draft", "in_review", "ready")),
            Brief.send_at > now,
            ~_HAS_DELIVERY,
        )
        .with_for_update()
    )
    for brief in briefs.all():
        send_at = brief_time_on(profile, brief.brief_date)
        if send_at is None:
            await session.delete(brief)
        elif send_at > now:
            brief.send_at = send_at
        # An hour that has passed already leaves the brief at its old time.
    await session.flush()


async def start_brief(session: WorkspaceSession, wanted: ToBuild) -> UUID | None:
    """The draft to fill, or None if that day's brief was built before, or its reader has left."""
    if await session.get(Member, wanted.member_id) is None:
        return None
    await session.execute(
        insert(Brief)
        .values(member_id=wanted.member_id, brief_date=wanted.brief_date, send_at=wanted.send_at)
        .on_conflict_do_nothing()
    )
    return await session.scalar(
        select(Brief.id).where(
            Brief.member_id == wanted.member_id,
            Brief.brief_date == wanted.brief_date,
            Brief.status == "draft",
        )
    )


async def finish_brief(
    session: WorkspaceSession, brief_id: UUID, items: Sequence[BriefItem], *, review: bool
) -> None:
    brief = await session.get(Brief, brief_id, with_for_update=True)
    if brief is None or brief.status != "draft":
        return  # Settings changed, its time passed, or another run finished it
    for position, item in enumerate(items, start=1):
        item.brief_id = brief_id
        item.position = position
        session.add(item)
    if not items:
        brief.status = "skipped"
    else:
        brief.status = "in_review" if review else "ready"


async def untold(session: WorkspaceSession) -> list[Held]:
    """Held and missed briefs that the reviewer has not been told about."""
    rows = await session.execute(
        select(Brief, Member.email)
        .join(Member, Member.id == Brief.member_id)
        .where(
            Member.email_status == "ok",
            Brief.status.in_(("in_review", "expired")),
            Brief.reviewer_told.is_distinct_from(Brief.status),
        )
    )
    return [
        Held(brief.id, email, brief.send_at, missed=brief.status == "expired")
        for brief, email in rows
    ]


async def mark_told(session: WorkspaceSession, held: Sequence[Held]) -> None:
    for brief in held:
        await session.execute(
            update(Brief)
            .where(Brief.id == brief.brief_id)
            .values(reviewer_told="expired" if brief.missed else "in_review")
        )


async def reviewer_time_zone(session: WorkspaceSession, address: str) -> str | None:
    """The reviewer's own time zone, if this is their workspace."""
    zone = await session.scalar(
        select(Profile.time_zone)
        .join(Member, Member.id == Profile.member_id)
        .where(Member.email == address)
    )
    return ZoneInfo(zone).key if zone else None
