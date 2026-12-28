"""The queue: running jobs, trying again, and what happens to jobs that cannot finish."""

import asyncio
from collections.abc import AsyncIterator, Iterable
from copy import deepcopy
from datetime import UTC, datetime, timedelta

import procrastinate
import psycopg
import pytest
from procrastinate.jobs import Job
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncEngine

from signalmind.db import system_session
from signalmind.jobs import (
    GrowingRetry,
    JobFailure,
    JobRun,
    WorkerResources,
    create_jobs_app,
    list_dead_jobs,
    recorded_run,
    retry_dead_job,
)
from signalmind.settings import Settings

blueprint = procrastinate.Blueprint()
seen: list[str] = []


@blueprint.task(name="remember")
async def remember(word: str) -> None:
    seen.append(word)


@blueprint.task(name="fail", pass_context=True, retry=GrowingRetry([timedelta(0)]))
async def fail(context: procrastinate.JobContext, message: str) -> None:
    async with recorded_run(context):
        raise JobFailure(message) if message else ValueError("private words")


@pytest.fixture
async def app(settings: Settings) -> AsyncIterator[procrastinate.App]:
    seen.clear()
    app = create_jobs_app(settings.database_url)
    app.add_tasks_from(deepcopy(blueprint), namespace="example")
    async with app.open_async():
        yield app


async def run_ready_jobs(app: procrastinate.App, settings: Settings, engine: AsyncEngine) -> None:
    await app.run_worker_async(
        wait=False,
        install_signal_handlers=False,
        additional_context={"resources": WorkerResources(settings, engine)},
    )


async def test_worker_runs_a_job_from_a_registered_blueprint(
    app: procrastinate.App, settings: Settings, engine: AsyncEngine
) -> None:
    await app.configure_task("example:remember").defer_async(word="hello")
    await run_ready_jobs(app, settings, engine)
    assert seen == ["hello"]


@pytest.mark.parametrize(
    ("message", "reason"),
    [("The site is down", "The site is down"), ("", "Unexpected ValueError")],
)
async def test_a_job_that_keeps_failing_ends_on_the_dead_job_list(
    app: procrastinate.App, settings: Settings, engine: AsyncEngine, message: str, reason: str
) -> None:
    job_id = await app.configure_task("example:fail").defer_async(message=message)
    for _ in range(2):
        await run_ready_jobs(app, settings, engine)

    async with system_session(engine) as session:
        # The worker may also have run an hourly job.
        runs = await session.scalars(select(JobRun).where(JobRun.task == "example:fail"))
        assert [(run.status, run.failure_reason) for run in runs] == [("failed", reason)] * 2
        [dead] = await list_dead_jobs(app, session)
    assert (dead.id, dead.task, dead.reason) == (job_id, "example:fail", reason)

    assert await retry_dead_job(app, job_id)
    assert not await retry_dead_job(app, job_id)
    async with system_session(engine) as session:
        assert await list_dead_jobs(app, session) == []


def waits(retry: GrowingRetry, error: BaseException, attempts: Iterable[int]) -> list[int | None]:
    """Minutes until each next try, or None for no further try."""
    found: list[int | None] = []
    for attempt in attempts:
        job = Job(queue="q", lock=None, queueing_lock=None, task_name="t", attempts=attempt)
        decision = retry.get_retry_decision(exception=error, job=job)
        found.append(
            round((decision.retry_at - datetime.now(UTC)).total_seconds() / 60)
            if decision and decision.retry_at
            else None
        )
    return found


def test_delays_grow_and_a_site_can_ask_for_longer_but_not_for_ever() -> None:
    retry = GrowingRetry([timedelta(minutes=minutes) for minutes in (1, 5, 25)])
    assert waits(retry, ValueError(), range(4)) == [1, 5, 25, None]
    assert waits(retry, JobFailure("gone", retry=False), [0]) == [None]
    asked = JobFailure("busy", retry_after=timedelta(minutes=10))
    assert waits(retry, asked, range(4)) == [10, 10, 25, None]
    assert waits(retry, JobFailure("busy", retry_after=timedelta(days=999)), [0]) == [120]
    assert waits(retry, asyncio.CancelledError(), [3]) == [0]


@pytest.mark.parametrize(("attempts", "expected"), [(0, "todo"), (6, "failed")])
async def test_a_job_whose_worker_died_is_put_back_but_not_for_ever(
    app: procrastinate.App, settings: Settings, engine: AsyncEngine, attempts: int, expected: str
) -> None:
    job_id = await app.configure_task("example:remember").defer_async(word="again")
    # What a killed worker leaves behind: a job in progress that belongs to no worker.
    async with await psycopg.AsyncConnection.connect(str(settings.database_url)) as connection:
        await connection.execute("SET search_path TO jobs")
        await connection.execute(
            "UPDATE procrastinate_jobs SET status = 'doing', attempts = %s", [attempts]
        )
    async with system_session(engine) as session:
        session.add(JobRun(queue_job_id=job_id, task="example:remember"))

    recover = app.tasks["jobs:recover_stalled_jobs"]
    context = procrastinate.JobContext(
        app=app,
        job=Job(queue="q", lock=None, queueing_lock=None, task_name=recover.name),
        start_timestamp=0,
        abort_reason=lambda: None,
        additional_context={"resources": WorkerResources(settings, engine)},
    )
    await recover.func(context, timestamp=0)

    [job] = await app.job_manager.list_jobs_async(id=job_id)
    assert job.status == expected
    async with system_session(engine) as session:
        run = (await session.scalars(select(JobRun))).one()
        assert (run.status, run.failure_reason) == ("failed", "The worker died during the job")
