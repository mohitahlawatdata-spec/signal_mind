"""Jobs that keep the sources up to date."""

import logging
from collections.abc import AsyncIterator, Mapping
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from uuid import UUID

import procrastinate
from procrastinate.exceptions import AlreadyEnqueued

from signalmind.db import system_session
from signalmind.jobs import GrowingRetry, recorded_run, resources
from signalmind.settings import Settings
from signalmind.sources.collect import collect, count_failure, is_due
from signalmind.sources.connectors import Connector
from signalmind.sources.feeds import FeedConnector
from signalmind.sources.fetch import Fetcher
from signalmind.sources.github import GitHubReleasesConnector
from signalmind.sources.policy import list_fetchable_sources
from signalmind.sources.tables import SourceKind

logger = logging.getLogger(__name__)
blueprint = procrastinate.Blueprint()

POLL_RETRY = GrowingRetry([timedelta(minutes=1), timedelta(minutes=5), timedelta(minutes=25)])

# A source of another kind is not polled. A new connector is added here and in `open_connectors`.
KINDS: frozenset[SourceKind] = frozenset(("feed", "github_releases"))


@asynccontextmanager
async def open_connectors(settings: Settings) -> AsyncIterator[Mapping[SourceKind, Connector]]:
    async with Fetcher() as fetcher:
        yield {
            "feed": FeedConnector(fetcher),
            "github_releases": GitHubReleasesConnector(fetcher, settings.github_token),
        }


@blueprint.periodic(cron="* * * * *")
@blueprint.task(name="schedule_polls", pass_context=True, queueing_lock="schedule_polls")
async def schedule_polls(context: procrastinate.JobContext, timestamp: int) -> None:
    """Queue a poll for each source whose time has come."""
    if not resources(context).settings.collect_sources:
        return
    async with system_session(resources(context).engine) as session:
        sources = [source for source, _ in await list_fetchable_sources(session)]
    now = datetime.now(UTC)
    for source in sources:
        if source.kind not in KINDS or not is_due(source, now):
            continue
        # `lock` lets one poll of a source run at a time, `queueing_lock` lets one wait.
        lock = f"source:{source.id}"
        poll = context.app.configure_task("sources:poll_source", lock=lock, queueing_lock=lock)
        try:
            await poll.defer_async(source_id=str(source.id))
        except AlreadyEnqueued:
            pass  # It is waiting for its turn, or for its next try


@blueprint.task(name="poll_source", pass_context=True, retry=POLL_RETRY)
async def poll_source(context: procrastinate.JobContext, source_id: str) -> None:
    engine = resources(context).engine
    source = UUID(source_id)
    async with recorded_run(context, source_id=source):
        try:
            async with open_connectors(resources(context).settings) as connectors:
                first_try = context.job.attempts == 0
                collected = await collect(engine, connectors, source, only_if_due=first_try)
        except Exception as error:
            if POLL_RETRY.get_retry_decision(exception=error, job=context.job) is None:
                await count_failure(engine, source)
            raise
    if collected:
        logger.info(
            "source polled",
            extra={
                "source_id": source_id,
                "new_items": collected.new_items,
                "new_versions": collected.new_versions,
            },
        )
