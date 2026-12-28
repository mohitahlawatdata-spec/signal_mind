"""The weekly report from live use.

It opens each workspace in turn, and keeps only times, ratings and totals. Nothing in the result
says who did what.
"""

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import UTC, datetime, time, timedelta
from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncEngine

from signalmind.accounts import list_workspace_ids
from signalmind.briefs import Brief, BriefItem, Feedback, Visit
from signalmind.db import WorkspaceSession, system_session, workspace_session
from signalmind.delivery import Delivery
from signalmind.events import Event
from signalmind.llm import UsageRecord
from signalmind.quality.claims import SampleResult, latest_result
from signalmind.quality.gates import GATE_WEEKS, Gate, Share, quality_gates
from signalmind.quality.report import RESULTS, load_last

WEEKS = 8
ON_TIME = timedelta(minutes=30)
_WEEK = timedelta(days=7)


class Week(BaseModel):
    starts_at: datetime
    # The current week is not over, so its numbers still change.
    is_over: bool
    readers: int  # People who were sent a brief
    relevant: Share  # Of the items they rated relevant or not relevant
    # Of the people who opened or rated something the week before. Reading only the email is not
    # recorded, so somebody who does just that does not count.
    came_back: Share
    on_time: Share  # Of the briefs that should have gone out
    summary_only: Share  # Of the news items sent
    model_cost_usd: Decimal
    cost_per_reader_usd: Decimal | None


class Report(BaseModel):
    weeks: list[Week]  # Newest first
    claims: SampleResult | None
    gates: list[Gate]


@dataclass
class _Counts:
    readers: set[UUID] = field(default_factory=set)
    active: set[UUID] = field(default_factory=set)
    rated: int = 0
    relevant: int = 0
    due: int = 0
    on_time: int = 0
    items: int = 0
    summary_only: int = 0
    cost: Decimal = Decimal(0)


async def weekly_report(engine: AsyncEngine, now: datetime, weeks: int = WEEKS) -> Report:
    this_week = _week_of(now)
    starts = [this_week - _WEEK * back for back in range(weeks)]
    # One week more, to know who was active before the first
    since = starts[-1] - _WEEK
    counts: defaultdict[datetime, _Counts] = defaultdict(_Counts)
    async with system_session(engine) as system:
        workspace_ids = await list_workspace_ids(system)
        day = func.date_trunc("day", UsageRecord.created_at, "UTC").label("day")
        for on, cost in await system.execute(
            select(day, func.sum(UsageRecord.cost_usd))
            .where(UsageRecord.created_at >= since)
            .group_by("day")
        ):
            counts[_week_of(on)].cost += cost
        claims = await latest_result(system)
    for workspace_id in workspace_ids:
        async with workspace_session(engine, workspace_id) as session:
            await _count_workspace(session, counts, since, now)
    found = [_week(counts, start, is_over=start + _WEEK <= now) for start in starts]
    full = [week for week in found if week.is_over][:GATE_WEEKS]
    return Report(
        weeks=found,
        claims=claims,
        gates=quality_gates(
            relevant=[week.relevant for week in full],
            came_back=[week.came_back for week in full],
            on_time=[week.on_time for week in full],
            claims=claims,
            labelled=load_last(RESULTS, "real"),
        ),
    )


def _week_of(moment: datetime) -> datetime:
    """The start of its week: Monday at midnight, in UTC."""
    day = moment.astimezone(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
    return day - timedelta(days=day.weekday())


async def _count_workspace(
    session: WorkspaceSession,
    counts: defaultdict[datetime, _Counts],
    since: datetime,
    now: datetime,
) -> None:
    for member_id, rating, at in await session.execute(
        select(Feedback.member_id, Feedback.rating, Feedback.updated_at).where(
            Feedback.updated_at >= since
        )
    ):
        week = counts[_week_of(at)]
        # Skipping an item gives no opinion of it, but it does show that they came.
        week.active.add(member_id)
        week.rated += rating != "skipped"
        week.relevant += rating == "relevant"

    for member_id, day in await session.execute(
        select(Visit.member_id, Visit.day).where(Visit.day >= since.date())
    ):
        counts[_week_of(datetime.combine(day, time(), UTC))].active.add(member_id)

    sent: dict[UUID, _Counts] = {}
    for brief, sent_at in await session.execute(
        select(Brief, Delivery.sent_at)
        .outerjoin(Delivery, Delivery.brief_id == Brief.id)
        # A skipped brief was not meant to go out. A brief may still be on time for half an hour.
        .where(Brief.send_at >= since, Brief.send_at <= now, Brief.status != "skipped")
    ):
        if sent_at is None and brief.send_at + ON_TIME > now:
            continue
        week = counts[_week_of(brief.send_at)]
        week.due += 1
        if sent_at:
            week.on_time += sent_at <= brief.send_at + ON_TIME
            week.readers.add(brief.member_id)
            sent[brief.id] = week
    for brief_id, summary_only in await session.execute(
        select(BriefItem.brief_id, Event.summary_only)
        .join(Event, Event.id == BriefItem.event_id)
        .where(BriefItem.brief_id.in_(sent))
    ):
        sent[brief_id].items += 1
        sent[brief_id].summary_only += summary_only


def _week(counts: defaultdict[datetime, _Counts], start: datetime, *, is_over: bool) -> Week:
    this, before = counts[start], counts[start - _WEEK]
    return Week(
        starts_at=start,
        is_over=is_over,
        readers=len(this.readers),
        relevant=Share(count=this.relevant, out_of=this.rated),
        came_back=Share(count=len(this.active & before.active), out_of=len(before.active)),
        on_time=Share(count=this.on_time, out_of=this.due),
        summary_only=Share(count=this.summary_only, out_of=this.items),
        model_cost_usd=this.cost,
        cost_per_reader_usd=this.cost / len(this.readers) if this.readers else None,
    )
