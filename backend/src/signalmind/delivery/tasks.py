"""Jobs that build briefs ahead of their time, tell the reviewer, and send."""

import hashlib
import logging
from datetime import UTC, date, datetime, timedelta
from uuid import UUID

import procrastinate
from procrastinate.exceptions import AlreadyEnqueued

from signalmind.accounts import list_workspace_ids
from signalmind.briefs import compose_brief
from signalmind.db import system_session, workspace_session
from signalmind.delivery import plan as planning
from signalmind.delivery.mailer import can_send, open_mailer
from signalmind.delivery.message import Held, reviewer_message
from signalmind.delivery.send import give_up
from signalmind.delivery.send import send_brief as send_once
from signalmind.jobs import GrowingRetry, JobFailure, recorded_run, resources
from signalmind.llm import PauseAtCap, create_gateway

logger = logging.getLogger(__name__)
blueprint = procrastinate.Blueprint()


def _minutes(*delays: int) -> GrowingRetry:
    return GrowingRetry([timedelta(minutes=delay) for delay in delays])


BUILD_RETRY = PauseAtCap(otherwise=_minutes(1, 5, 15, 60))
SEND_RETRY = _minutes(1, 2, 5, 10, 20, 40)
TELL_RETRY = _minutes(1, 5, 15, 60)


async def _enqueue(
    context: procrastinate.JobContext, task: str, about: str, priority: int = 0, **arguments: str
) -> None:
    # `lock` lets one of them run at a time, `queueing_lock` lets one wait.
    lock = f"{task}:{about}"
    job = context.app.configure_task(
        f"delivery:{task}", lock=lock, queueing_lock=lock, priority=priority
    )
    try:
        await job.defer_async(**arguments)
    except AlreadyEnqueued:
        pass  # It is waiting for its turn, or for its next try


@blueprint.periodic(cron="* * * * *")
@blueprint.task(name="run_briefs", pass_context=True, queueing_lock="run_briefs", lock="run_briefs")
async def run_briefs(context: procrastinate.JobContext, timestamp: int) -> None:
    """Every minute: queue what is due, and close briefs that missed their time."""
    settings, engine = resources(context).settings, resources(context).engine
    if not can_send(settings):
        return
    async with system_session(engine) as system:
        workspace_ids = await list_workspace_ids(system)
    plans: list[planning.Plan] = []
    for workspace_id in workspace_ids:
        try:
            async with workspace_session(engine, workspace_id) as session:
                found = await planning.plan(session, settings, datetime.now(UTC))
        except Exception as error:
            # One broken workspace must not stop everyone's briefs.
            logger.error(
                "briefs could not be planned",
                extra={"workspace_id": workspace_id, "error": type(error).__name__},
            )
            continue
        plans.append(found)
        workspace = str(workspace_id)
        for wanted in found.build:
            await _enqueue(
                context,
                "build_brief",
                f"{wanted.member_id}:{wanted.brief_date}",
                workspace_id=workspace,
                member_id=str(wanted.member_id),
                brief_date=wanted.brief_date.isoformat(),
                send_at=wanted.send_at.isoformat(),
            )
        for brief_id in found.send:
            await _enqueue(
                context,
                "send_brief",
                str(brief_id),
                priority=10,  # Ahead of briefs that are being built for later
                workspace_id=workspace,
                brief_id=str(brief_id),
            )

    if missed := sum(found.missed for found in plans):
        # An error, so that it raises an alert even when email itself is the problem.
        logger.error("briefs missed their time", extra={"briefs": missed})
    # Briefs for the same hour are built together, and one email about all of them is enough.
    waiting = any(found.tell_waiting for found in plans)
    building = any(found.building for found in plans)
    missed_news = any(found.tell_missed for found in plans)
    if settings.reviewer_email and (missed_news or (waiting and not building)):
        await _enqueue(context, "tell_reviewer", "all")


@blueprint.task(name="build_brief", pass_context=True, retry=BUILD_RETRY)
async def build_brief(
    context: procrastinate.JobContext,
    workspace_id: str,
    member_id: str,
    brief_date: str,
    send_at: str,
) -> None:
    settings, engine = resources(context).settings, resources(context).engine
    workspace, member, day = UUID(workspace_id), UUID(member_id), date.fromisoformat(brief_date)
    async with recorded_run(context) as run_id:
        wanted = planning.ToBuild(member, day, datetime.fromisoformat(send_at))
        async with workspace_session(engine, workspace) as session:
            brief_id = await planning.start_brief(session, wanted)
        if brief_id is None:
            return
        failure = JobFailure("any")
        items = await compose_brief(
            engine,
            create_gateway(settings, engine) if settings.anthropic_api_key else None,
            settings,
            workspace,
            member,
            send_at=wanted.send_at,
            job_run_id=run_id,
            last_try=BUILD_RETRY.get_retry_decision(exception=failure, job=context.job) is None,
        )
        async with workspace_session(engine, workspace) as session:
            await planning.finish_brief(session, brief_id, items, review=settings.review_briefs)


@blueprint.task(name="send_brief", pass_context=True, retry=SEND_RETRY)
async def send_brief(context: procrastinate.JobContext, workspace_id: str, brief_id: str) -> None:
    settings, engine = resources(context).settings, resources(context).engine
    workspace, brief = UUID(workspace_id), UUID(brief_id)
    async with recorded_run(context):
        try:
            async with open_mailer(settings) as mailer:
                sent = await send_once(engine, mailer, settings, workspace, brief)
        except Exception as error:
            if SEND_RETRY.get_retry_decision(exception=error, job=context.job) is None:
                known = isinstance(error, JobFailure)
                reason = str(error) if known else f"Unexpected {type(error).__name__}"
                await give_up(engine, workspace, brief, reason)
                logger.error("brief not sent", extra={"brief_id": brief_id, "reason": reason})
            raise
    if sent:
        logger.info("brief sent", extra={"brief_id": brief_id})


@blueprint.task(name="tell_reviewer", pass_context=True, retry=TELL_RETRY)
async def tell_reviewer(context: procrastinate.JobContext) -> None:
    """Email the reviewer about briefs that wait or were missed, once for each."""
    settings, engine = resources(context).settings, resources(context).engine
    if settings.reviewer_email is None:
        return
    async with recorded_run(context):
        held: dict[UUID, list[Held]] = {}
        time_zone = "UTC"
        async with system_session(engine) as system:
            workspace_ids = await list_workspace_ids(system)
        for workspace_id in workspace_ids:
            async with workspace_session(engine, workspace_id) as session:
                if found := await planning.untold(session):
                    held[workspace_id] = found
                zone = await planning.reviewer_time_zone(session, settings.reviewer_email)
                time_zone = zone or time_zone
        if not held:
            return
        briefs = [brief for found in held.values() for brief in found]
        about = sorted(f"{brief.brief_id} {brief.missed}" for brief in briefs)
        key = "review-" + hashlib.sha256("\n".join(about).encode()).hexdigest()
        message = reviewer_message(settings.reviewer_email, briefs, time_zone, settings.web_origin)
        async with open_mailer(settings) as mailer:
            await mailer.send(message, key)
        for workspace_id, found in held.items():
            async with workspace_session(engine, workspace_id) as session:
                await planning.mark_told(session, found)
