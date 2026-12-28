"""The hourly check: what raises an alert, and what does not."""

import logging
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import UUID

import psycopg
import pytest
from pydantic import PostgresDsn
from sqlalchemy.ext.asyncio import AsyncEngine

from signalmind import alerts
from signalmind.alarms import find_alarms
from signalmind.db import system_session
from signalmind.jobs import DeadJob, WorkerResources, create_jobs_app
from signalmind.llm import UsageRecord
from signalmind.sample_data import load_sample_data
from signalmind.settings import Settings

NOW = datetime.now(UTC)


async def messages(
    engine: AsyncEngine, settings: Settings, *dead: DeadJob, now: datetime = NOW
) -> list[str]:
    return [alarm.message for alarm in await find_alarms(engine, settings, dead, now)]


def failed(hours_ago: float) -> DeadJob:
    at = NOW - timedelta(hours=hours_ago)
    return DeadJob(1, "sources:poll_source", {"source_id": "x"}, 3, "The site is down", at)


async def spend(engine: AsyncEngine, dollars: str, at: datetime) -> None:
    async with system_session(engine) as session:
        session.add(
            UsageRecord(
                task="triage",
                model="m",
                prompt_version="v",
                outcome="ok",
                input_tokens=1,
                output_tokens=1,
                cost_usd=Decimal(dollars),
                created_at=at,
            )
        )


async def test_a_quiet_day_raises_nothing(engine: AsyncEngine, settings: Settings) -> None:
    assert await messages(engine, settings) == []
    await load_sample_data(engine)
    assert await messages(engine, settings, failed(hours_ago=25)) == []


async def test_a_job_that_failed_today_is_named_without_its_arguments(
    engine: AsyncEngine, settings: Settings
) -> None:
    [alarm] = await find_alarms(engine, settings, [failed(1), failed(2)], NOW)
    assert alarm.facts == {"tasks": {"sources:poll_source": 2}}


async def test_spending_is_noticed_before_the_cap(engine: AsyncEngine, settings: Settings) -> None:
    now = datetime(2027, 1, 14, 12, tzinfo=UTC)
    await spend(engine, "7.99", now)
    assert await messages(engine, settings, now=now) == []
    await spend(engine, "0.01", now)
    assert await messages(engine, settings, now=now) == ["most of the day's model budget is spent"]
    await spend(engine, "52", now - timedelta(days=3))
    await spend(engine, "70", now - timedelta(days=20))  # Last month
    assert await messages(engine, settings, now=now + timedelta(days=1)) == [
        "most of the month's model budget is spent"
    ]


@pytest.mark.parametrize(
    ("statuses", "found"),
    [
        (["delivered"] * 25 + ["bounced"], []),
        (["delivered"] * 23 + ["bounced"], ["too many emails bounced"]),
        (["delivered"] * 25 + ["complained"], ["an email was marked as spam"]),
    ],
)
async def test_bounces_and_complaints(
    engine: AsyncEngine,
    settings: Settings,
    database: PostgresDsn,
    statuses: list[str],
    found: list[str],
) -> None:
    workspace_id = (await load_sample_data(engine))["asha"]
    send(database, workspace_id, statuses)
    assert await messages(engine, settings) == found
    assert await messages(engine, settings, now=NOW + timedelta(days=9)) == []


def send(database: PostgresDsn, workspace_id: UUID, statuses: list[str]) -> None:
    with psycopg.connect(str(database)) as connection:
        connection.execute("DELETE FROM signalmind.delivery")
        for day, status in enumerate(statuses):
            connection.execute(
                "WITH sent AS (INSERT INTO signalmind.brief"
                " (workspace_id, member_id, brief_date, send_at, status)"
                " SELECT workspace_id, id, date '2026-01-01' + %s, now(), 'ready'"
                " FROM signalmind.member WHERE workspace_id = %s RETURNING workspace_id, id)"
                " INSERT INTO signalmind.delivery"
                " (workspace_id, brief_id, channel, recipient, status, sent_at)"
                " SELECT workspace_id, id, 'email', 'x', %s, now() FROM sent",
                [day, workspace_id, status],
            )


async def test_the_hourly_job_logs_an_error_for_each(
    engine: AsyncEngine, settings: Settings, caplog: pytest.LogCaptureFixture
) -> None:
    settings.llm_daily_cap_usd = Decimal(1)
    await spend(engine, "1", datetime.now(UTC))
    app = create_jobs_app(settings.database_url)
    async with app.open_async():
        await app.configure_task("alarms:check").defer_async(timestamp=0)
        await app.run_worker_async(
            wait=False,
            install_signal_handlers=False,
            additional_context={"resources": WorkerResources(settings, engine)},
        )
    errors = [record for record in caplog.records if record.levelno == logging.ERROR]
    assert [record.message for record in errors] == ["most of the day's model budget is spent"]


def test_a_problem_that_goes_on_is_a_new_one_each_day() -> None:
    event = alerts.remove_private_text({"logger": "signalmind.x"}, {})
    assert event["fingerprint"] == ["{{ default }}", f"{datetime.now(UTC):%Y-%m-%d}"]
