"""The dead-job list: jobs that failed for good and wait for a person."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

import procrastinate
from procrastinate.exceptions import ConnectorException, UniqueViolation
from sqlalchemy import select

from signalmind.db import SystemSession
from signalmind.jobs.tables import JobRun


@dataclass(frozen=True)
class DeadJob:
    id: int
    task: str
    arguments: dict[str, Any]
    attempts: int
    reason: str | None
    failed_at: datetime | None


async def list_dead_jobs(app: procrastinate.App, session: SystemSession) -> Sequence[DeadJob]:
    """Oldest first, each with the reason that its last run recorded."""
    jobs = [job for job in await app.job_manager.list_jobs_async(status="failed") if job.id]
    last_runs = await session.scalars(
        select(JobRun)
        .where(JobRun.queue_job_id.in_([job.id for job in jobs]))
        .order_by(JobRun.started_at)
    )
    runs = {run.queue_job_id: run for run in last_runs}
    return [
        DeadJob(
            id=job.id,
            task=job.task_name,
            arguments=dict(job.task_kwargs),
            attempts=job.attempts,
            reason=run.failure_reason if run else None,
            failed_at=run.finished_at if run else None,
        )
        for job in sorted(jobs, key=lambda job: job.id or 0)
        if job.id
        for run in [runs.get(job.id)]
    ]


async def retry_dead_job(app: procrastinate.App, job_id: int) -> bool:
    """Put a dead job back in the queue. False if it is not dead, or if its twin is waiting."""
    dead = await app.job_manager.list_jobs_async(id=job_id, status="failed")
    if not list(dead):
        return False
    try:
        await app.job_manager.retry_job_by_id_async(job_id, retry_at=datetime.now(UTC))
    except (UniqueViolation, ConnectorException):
        return False
    return True
