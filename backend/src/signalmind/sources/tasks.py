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
from signalmind.sources.arxiv import ArxivConnector
from signalmind.sources.collect import collect, count_failure, is_due
from signalmind.sources.connectors import Connector
from signalmind.sources.expiry import delete_expired_content
from signalmind.sources.feeds import FeedConnector
from signalmind.sources.fetch import Fetcher
from signalmind.sources.following import delete_unfollowed_sources, followed_source_ids
from signalmind.sources.github import GitHubReleasesConnector
from signalmind.sources.hugging_face import HuggingFaceConnector
from signalmind.sources.policy import list_fetchable_sources
from signalmind.sources.tables import SourceKind
from signalmind.sources.youtube import YouTubeConnector, allow_channels

logger = logging.getLogger(__name__)
blueprint = procrastinate.Blueprint()

POLL_RETRY = GrowingRetry([timedelta(minutes=1), timedelta(minutes=5), timedelta(minutes=25)])

# arXiv allows one connection at a time for everything we run, so its sources share a lock.
SHARED_LOCKS: Mapping[SourceKind, str] = {"arxiv": "site:arxiv"}


@asynccontextmanager
async def open_connectors(settings: Settings) -> AsyncIterator[Mapping[SourceKind, Connector]]:
    """A connector for each kind of source that can be polled."""
    async with Fetcher() as fetcher:
        connectors: dict[SourceKind, Connector] = {
            "feed": FeedConnector(fetcher),
            "github_releases": GitHubReleasesConnector(fetcher, settings.github_token),
            "arxiv": ArxivConnector(fetcher),
            "hugging_face": HuggingFaceConnector(fetcher),
        }
        if settings.youtube_api_key:
            connectors["youtube"] = YouTubeConnector(fetcher, settings.youtube_api_key)
        yield connectors


@blueprint.periodic(cron="* * * * *")
@blueprint.task(name="schedule_polls", pass_context=True, queueing_lock="schedule_polls")
async def schedule_polls(context: procrastinate.JobContext, timestamp: int) -> None:
    """Queue a poll for each source whose time has come."""
    settings = resources(context).settings
    if not settings.collect_sources:
        return
    async with open_connectors(settings) as connectors:
        kinds = connectors.keys()
    async with system_session(resources(context).engine) as session:
        followed = await followed_source_ids(session)
        if "youtube" in kinds:
            await allow_channels(session, followed)
        sources = [source for source, _ in await list_fetchable_sources(session)]
    now = datetime.now(UTC)
    for source in sources:
        if source.kind not in kinds or not is_due(source, now):
            continue
        if source.kind == "youtube" and source.id not in followed:
            continue  # Each poll of a channel uses up a part of the day's quota.
        # `lock` lets one poll of a source run at a time, `queueing_lock` lets one wait. With
        # "mutex", a poll that waits for its next try does not hold up others with its lock.
        own = f"source:{source.id}"
        poll = context.app.configure_task(
            "sources:poll_source",
            lock=SHARED_LOCKS.get(source.kind, own),
            lock_mode="mutex",
            queueing_lock=own,
        )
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


@blueprint.periodic(cron="7 * * * *")
@blueprint.task(name="delete_expired", pass_context=True, queueing_lock="delete_expired")
async def delete_expired(context: procrastinate.JobContext, timestamp: int) -> None:
    """Runs even if collecting is off: what we stored before must still go in time."""
    async with recorded_run(context):
        deleted = await delete_expired_content(resources(context).engine)
    if deleted:
        logger.info("expired content deleted", extra={"rows": deleted})


@blueprint.periodic(cron="17 * * * *")
@blueprint.task(name="delete_unfollowed", pass_context=True, queueing_lock="delete_unfollowed")
async def delete_unfollowed(context: procrastinate.JobContext, timestamp: int) -> None:
    async with recorded_run(context), system_session(resources(context).engine) as session:
        deleted = await delete_unfollowed_sources(session)
    if deleted:
        logger.info("sources that nobody follows deleted", extra={"rows": deleted})
