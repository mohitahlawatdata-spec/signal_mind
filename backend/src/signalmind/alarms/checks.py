"""What counts as a problem."""

from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncEngine

from signalmind.accounts import list_workspace_ids
from signalmind.db import system_session, workspace_session
from signalmind.delivery import Delivery
from signalmind.jobs import DeadJob
from signalmind.llm import UsageRecord
from signalmind.settings import Settings

FAILED_WITHIN = timedelta(hours=24)
# Early enough to raise a cap before calls stop
SPENT = Decimal("0.8")
EMAIL_DAYS = timedelta(days=7)
# Resend may stop an account at 4% bounces or 0.08% complaints. At our size one complaint is more.
MOST_BOUNCED = 0.04


@dataclass(frozen=True)
class Alarm:
    message: str
    # Counts and amounts only: these leave our systems.
    facts: dict[str, object] = field(default_factory=dict)


async def find_alarms(
    engine: AsyncEngine, settings: Settings, dead: Sequence[DeadJob], now: datetime
) -> list[Alarm]:
    return [
        *_failed_jobs(dead, now),
        *await _spending(engine, settings, now),
        *await _emails(engine, now),
    ]


def _failed_jobs(dead: Sequence[DeadJob], now: datetime) -> list[Alarm]:
    recent = Counter(
        job.task for job in dead if job.failed_at and job.failed_at > now - FAILED_WITHIN
    )
    return [Alarm("jobs failed for good", {"tasks": dict(recent)})] if recent else []


async def _spending(engine: AsyncEngine, settings: Settings, now: datetime) -> list[Alarm]:
    # Days and months are in UTC, as for the caps.
    today = now.replace(hour=0, minute=0, second=0, microsecond=0)
    alarms = []
    async with system_session(engine) as session:
        for period, since, cap in (
            ("day", today, settings.llm_daily_cap_usd),
            ("month", today.replace(day=1), settings.llm_monthly_cap_usd),
        ):
            spent = await session.scalar(
                select(func.sum(UsageRecord.cost_usd)).where(UsageRecord.created_at >= since)
            ) or Decimal(0)
            if spent and spent >= SPENT * cap:
                alarms.append(
                    Alarm(
                        f"most of the {period}'s model budget is spent",
                        {"spent_usd": spent, "cap_usd": cap},
                    )
                )
    return alarms


async def _emails(engine: AsyncEngine, now: datetime) -> list[Alarm]:
    counts: Counter[str] = Counter()
    async with system_session(engine) as system:
        workspace_ids = await list_workspace_ids(system)
    for workspace_id in workspace_ids:
        async with workspace_session(engine, workspace_id) as session:
            for status, count in await session.execute(
                select(Delivery.status, func.count())
                .where(Delivery.sent_at > now - EMAIL_DAYS)
                .group_by(Delivery.status)
            ):
                counts[status] += count
    sent, bounced = counts.total(), counts["bounced"]
    alarms = []
    if sent and bounced / sent >= MOST_BOUNCED:
        alarms.append(Alarm("too many emails bounced", {"bounced": bounced, "sent": sent}))
    if complained := counts["complained"]:
        alarms.append(
            Alarm("an email was marked as spam", {"complained": complained, "sent": sent})
        )
    return alarms
