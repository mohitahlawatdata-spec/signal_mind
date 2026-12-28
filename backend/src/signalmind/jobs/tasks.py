"""Housekeeping for the queue itself."""

import logging
from datetime import UTC, datetime

import procrastinate
from procrastinate.jobs import Status
from sqlalchemy import update

from signalmind.db import system_session
from signalmind.jobs.runs import resources
from signalmind.jobs.tables import JobRun
from signalmind.jobs.worker import STALLED_SECONDS

logger = logging.getLogger(__name__)
blueprint = procrastinate.Blueprint()

# A job that keeps bringing the worker down must not do so for ever.
MOST_ATTEMPTS = 6


@blueprint.periodic(cron="* * * * *")
@blueprint.task(
    name="recover_stalled_jobs", pass_context=True, queueing_lock="recover_stalled_jobs"
)
async def recover_stalled_jobs(context: procrastinate.JobContext, timestamp: int) -> None:
    """Put back jobs whose worker died. Otherwise they would hold their lock for ever."""
    manager = context.app.job_manager
    for job in await manager.get_stalled_jobs(seconds_since_heartbeat=STALLED_SECONDS):
        async with system_session(resources(context).engine) as session:
            await session.execute(
                update(JobRun)
                .where(JobRun.queue_job_id == job.id, JobRun.status == "running")
                .values(
                    status="failed",
                    failure_reason="The worker died during the job",
                    finished_at=datetime.now(UTC),
                )
            )
        gave_up = job.attempts >= MOST_ATTEMPTS
        if gave_up:
            await manager.finish_job(job, Status.FAILED, delete_job=False)
        else:
            await manager.retry_job(job)
        logger.log(
            logging.ERROR if gave_up else logging.WARNING,
            "job given up because its worker kept dying" if gave_up else "stalled job recovered",
            extra={"job_id": job.id, "task": job.task_name, "attempts": job.attempts},
        )
