"""The hourly check."""

import logging
from datetime import UTC, datetime

import procrastinate

from signalmind.alarms.checks import find_alarms
from signalmind.db import system_session
from signalmind.jobs import list_dead_jobs, resources

logger = logging.getLogger(__name__)
blueprint = procrastinate.Blueprint()


@blueprint.periodic(cron="27 * * * *")
@blueprint.task(name="check", pass_context=True, queueing_lock="check_alarms")
async def check(context: procrastinate.JobContext, timestamp: int) -> None:
    settings, engine = resources(context).settings, resources(context).engine
    async with system_session(engine) as session:
        dead = await list_dead_jobs(context.app, session)
    for alarm in await find_alarms(engine, settings, dead, datetime.now(UTC)):
        logger.error(alarm.message, extra=alarm.facts)
