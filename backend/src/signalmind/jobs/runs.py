"""What a running job can use, and the record of each run."""

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from uuid import UUID

from procrastinate import JobContext
from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncEngine

from signalmind.db import system_session
from signalmind.jobs.retries import JobFailure
from signalmind.jobs.tables import JobRun
from signalmind.settings import Settings


@dataclass(frozen=True)
class WorkerResources:
    """What the worker opens once and shares between jobs."""

    settings: Settings
    engine: AsyncEngine


def resources(context: JobContext) -> WorkerResources:
    """For a task defined with `pass_context=True`."""
    found: WorkerResources = context.additional_context["resources"]
    return found


@asynccontextmanager
async def recorded_run(
    context: JobContext, *, source_id: UUID | None = None
) -> AsyncIterator[UUID]:
    """Record the job in `job_run`, with the reason if it fails. Gives the run's ID."""
    engine = resources(context).engine
    async with system_session(engine) as session:
        run = JobRun(queue_job_id=context.job.id, task=context.job.task_name, source_id=source_id)
        session.add(run)
    try:
        yield run.id
    except BaseException as error:
        await _finish(engine, run.id, reason=_reason(error))
        raise
    await _finish(engine, run.id)


def _reason(error: BaseException) -> str:
    if isinstance(error, JobFailure):
        return str(error)
    if isinstance(error, asyncio.CancelledError):
        return "The worker stopped before the job ended"
    # The message of an unexpected error could hold anything, so only its type is kept.
    return f"Unexpected {type(error).__name__}"


async def _finish(engine: AsyncEngine, run_id: UUID, reason: str | None = None) -> None:
    async with system_session(engine) as session:
        await session.execute(
            update(JobRun)
            .where(JobRun.id == run_id)
            .values(
                status="failed" if reason else "succeeded",
                failure_reason=reason,
                finished_at=datetime.now(UTC),
            )
        )
