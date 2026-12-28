"""The job that turns collected items into events."""

import logging
from datetime import timedelta

import procrastinate
from sqlalchemy.ext.asyncio import AsyncEngine

from signalmind.db import system_session
from signalmind.events.asking import Asker
from signalmind.events.grouping import group_items, select_ungrouped
from signalmind.events.materials import MaterialQuery
from signalmind.events.sorting import select_unsorted, sort_new_items
from signalmind.events.writing import find_unwritten, write_events
from signalmind.jobs import GrowingRetry, recorded_run, resources
from signalmind.llm import PauseAtCap, create_gateway

logger = logging.getLogger(__name__)
blueprint = procrastinate.Blueprint()

RETRY = PauseAtCap(
    otherwise=GrowingRetry([timedelta(minutes=1), timedelta(minutes=5), timedelta(minutes=25)])
)


# `lock` lets one run at a time, because two could each begin a story about the same event.
@blueprint.periodic(cron="*/10 * * * *")
@blueprint.task(
    name="make_events",
    pass_context=True,
    lock="events:make_events",
    queueing_lock="events:make_events",
    retry=RETRY,
)
async def make_events(context: procrastinate.JobContext, timestamp: int) -> None:
    """Sort, group and write up what is new. Each step saves as it goes, so a repeat is cheap."""
    settings, engine = resources(context).settings, resources(context).engine
    if not await is_work_waiting(engine):
        return
    if settings.anthropic_api_key is None:
        logger.info("items are waiting for ANTHROPIC_API_KEY to be set")
        return
    async with recorded_run(context) as run_id:
        asker = Asker(create_gateway(settings, engine), run_id)
        await sort_new_items(engine, asker)
        await group_items(engine, asker)
        await write_events(engine, asker)


async def clear_backlog(engine: AsyncEngine, asker: Asker) -> None:
    """Turn everything collected into events at once, for a set that will not grow.

    Each story is written once, after every item has found its story.
    """
    while await _any_left(engine, select_unsorted()):
        await sort_new_items(engine, asker)
    await group_items(engine, asker)
    while await _any_unwritten(engine):
        await write_events(engine, asker)


async def is_work_waiting(engine: AsyncEngine) -> bool:
    return (
        await _any_left(engine, select_unsorted())
        or await _any_left(engine, select_ungrouped())
        or await _any_unwritten(engine)
    )


async def _any_left(engine: AsyncEngine, query: MaterialQuery) -> bool:
    async with system_session(engine) as session:
        return (await session.execute(query.limit(1))).first() is not None


async def _any_unwritten(engine: AsyncEngine) -> bool:
    async with system_session(engine) as session:
        return bool(await find_unwritten(session))
