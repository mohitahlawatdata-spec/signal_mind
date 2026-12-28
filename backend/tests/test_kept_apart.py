"""YouTube's rules: its items stay out of events and are gone within 30 days."""

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from uuid import UUID

import httpx2
import psycopg
import pytest
from pydantic import PostgresDsn, SecretStr
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncEngine

from signalmind.briefs import BriefItem
from signalmind.db import system_session, workspace_session
from signalmind.events import ClaimEvidence, EventItem
from signalmind.jobs import create_jobs_app, run_worker
from signalmind.sample_data import load_sample_data, sample_id
from signalmind.settings import Settings
from signalmind.sources import (
    Batch,
    Item,
    ItemVersion,
    Source,
    SourcePolicy,
    add_starter_sources,
    tasks,
)
from signalmind.sources.collect import collect
from signalmind.sources.expiry import delete_expired_content
from signalmind.sources.fetch import Fetcher
from signalmind.sources.youtube import YouTubeConnector, allow_channels

from .test_more_sources import CHANNEL, CHANNEL_URL, Web, ok, upload


async def add_channel(engine: AsyncEngine, url: str = CHANNEL_URL) -> UUID:
    """As when a user adds one, and the scheduler then sees it."""
    async with system_session(engine) as session:
        source = Source(kind="youtube", name=url.rpartition("/")[2], url=url)
        session.add(source)
    async with system_session(engine) as session:
        await allow_channels(session, [source.id])
    return source.id


async def collect_video(engine: AsyncEngine, source_id: UUID, title_from: str = "a" * 11) -> None:
    web = Web(ok(CHANNEL), ok({"items": [upload(title_from)]}))
    async with Fetcher(httpx2.MockTransport(web)) as fetcher:
        connector = YouTubeConnector(fetcher, SecretStr("k3y"))
        await collect(engine, {"youtube": connector}, source_id)


async def test_a_channel_that_a_user_adds_gets_youtubes_rules(engine: AsyncEngine) -> None:
    source_id = await add_channel(engine)
    strange = await add_channel(engine, "https://www.youtube.com/watch")
    async with system_session(engine) as session:
        policy = await session.get_one(SourcePolicy, source_id)
        assert (policy.may_store, policy.keep_days, policy.model_may_process) == (
            "metadata_only",
            30,
            False,
        )
        source = await session.get_one(Source, source_id)
        assert (source.enabled, source.poll_minutes) == (True, 360)
        assert await session.get(SourcePolicy, strange) is None
        source.enabled = False
    async with system_session(engine) as session:
        await allow_channels(session, [source_id])
    async with system_session(engine) as session:
        assert not (await session.get_one(Source, source_id)).enabled


async def test_youtube_items_never_reach_an_event_or_a_claim(engine: AsyncEngine) -> None:
    """Merging writes `event_item` and claims write `claim_evidence`, so neither can hold one.

    Ranking scores events only, and a brief's own table refuses a score on a video.
    """
    workspaces = await load_sample_data(engine)
    await collect_video(engine, await add_channel(engine))
    async with system_session(engine) as session:
        item = (await session.scalars(select(Item).where(Item.external_id == "a" * 11))).one()
        version = (
            await session.scalars(select(ItemVersion).where(ItemVersion.item_id == item.id))
        ).one()
    assert (version.content_level, version.body) == ("metadata_only", None)

    event_id, claim_id = sample_id("event lark-4"), sample_id("claim 1")
    refused = "does not allow it to be processed"
    with pytest.raises(IntegrityError, match=refused):
        async with system_session(engine) as session:
            session.add(EventItem(event_id=event_id, item_id=item.id))
    with pytest.raises(IntegrityError, match=refused):
        async with system_session(engine) as session:
            await session.execute(
                update(EventItem).where(EventItem.event_id == event_id).values(item_id=item.id)
            )
    with pytest.raises(IntegrityError, match=refused):
        async with system_session(engine) as session:
            session.add(
                ClaimEvidence(claim_id=claim_id, item_version_id=version.id, quote=version.title)
            )

    async with workspace_session(engine, workspaces["asha"]) as own:
        brief_id = (await own.scalars(select(BriefItem.brief_id).limit(1))).one()
    for rank in ({"score": 1}, {"event_id": event_id}):
        with pytest.raises(IntegrityError, match="event_or_video"):
            async with workspace_session(engine, workspaces["asha"]) as own:
                own.add(
                    BriefItem(
                        brief_id=brief_id, position=9, title="V", video_item_id=item.id, **rank
                    )
                )


# Cleanup


async def age(database: PostgresDsn, table: str, hours: int) -> None:
    """Pretend that everything in the table was stored this long ago."""
    async with await psycopg.AsyncConnection.connect(str(database)) as connection:
        await connection.execute(
            f"UPDATE signalmind.{table} SET created_at = now() - make_interval(hours => {hours})"  # noqa: S608
        )


async def count(engine: AsyncEngine, table: type[Item] | type[ItemVersion]) -> int:
    async with system_session(engine) as session:
        return await session.scalar(select(func.count()).select_from(table)) or 0


async def test_videos_are_deleted_before_30_days_are_over(
    engine: AsyncEngine, database: PostgresDsn
) -> None:
    source_id = await add_channel(engine)
    await collect_video(engine, source_id)
    await age(database, "item", hours=29 * 24)
    # Seeing it again does not extend its time: a brief may hold a copy of the first title.
    await collect_video(engine, source_id)
    assert await delete_expired_content(engine) == 0
    assert await count(engine, Item) == 1

    await age(database, "item", hours=30 * 24 - 11)
    assert await delete_expired_content(engine) == 1
    assert (await count(engine, Item), await count(engine, ItemVersion)) == (0, 0)


async def test_a_deleted_video_leaves_past_briefs_and_all_else_stays(
    engine: AsyncEngine, database: PostgresDsn
) -> None:
    workspaces = await load_sample_data(engine)
    before = await count(engine, Item)
    await age(database, "item", hours=31 * 24)
    await delete_expired_content(engine)
    assert await count(engine, Item) == before - 1  # The sample video
    for workspace_id in workspaces.values():
        async with workspace_session(engine, workspace_id) as own:
            entries = (await own.scalars(select(BriefItem))).all()
        assert entries
        assert all(entry.video_item_id is None for entry in entries)


async def test_text_that_claims_cite_is_emptied_and_its_row_stays(
    engine: AsyncEngine, database: PostgresDsn
) -> None:
    await load_sample_data(engine)
    version_id = sample_id("version lark-post")
    async with system_session(engine) as session:
        policy = await session.get_one(SourcePolicy, sample_id("source northwind"))
        policy.keep_days = 10
    await age(database, "item_version", hours=9 * 24)
    await delete_expired_content(engine)
    async with system_session(engine) as session:
        assert (await session.get_one(ItemVersion, version_id)).body

    await age(database, "item_version", hours=11 * 24)
    await delete_expired_content(engine)
    async with system_session(engine) as session:
        assert (await session.get_one(ItemVersion, version_id)).body is None
        # Other sources keep theirs.
        assert (await session.get_one(ItemVersion, sample_id("version relay-notes"))).body


# With the queue


async def run_jobs(settings: Settings, task: str) -> None:
    app = create_jobs_app(settings.database_url)
    async with app.open_async():
        await app.configure_task(task).defer_async(timestamp=0)
    async with asyncio.timeout(30):
        await run_worker(settings, wait=False)
        await run_worker(settings, wait=False)


async def test_the_cleanup_runs_even_if_collecting_is_off(
    settings: Settings, engine: AsyncEngine, database: PostgresDsn
) -> None:
    await collect_video(engine, await add_channel(engine))
    await age(database, "item", hours=31 * 24)
    assert not settings.collect_sources
    await run_jobs(settings, "sources:delete_expired")
    assert await count(engine, Item) == 0


async def test_arxiv_sources_are_polled_one_at_a_time(
    settings: Settings, engine: AsyncEngine, monkeypatch: pytest.MonkeyPatch
) -> None:
    running = most = 0
    polled: list[str] = []

    class Site:
        access_method = "api"

        async def fetch(self, source: Source) -> Batch:
            nonlocal running, most
            running += 1
            most = max(most, running)
            await asyncio.sleep(0.1)
            running -= 1
            polled.append(source.name)
            return Batch((), {})

    @asynccontextmanager
    async def open_connectors(settings: Settings) -> AsyncIterator[dict[str, Site]]:
        yield {"arxiv": Site()}

    monkeypatch.setattr(tasks, "open_connectors", open_connectors)
    await add_starter_sources(engine)
    await run_jobs(settings.model_copy(update={"collect_sources": True}), "sources:schedule_polls")
    # Without waiting, a worker stops at a lock. One turn can also go to a second poll of the same
    # source, which finds that it is not due.
    for _ in range(12):
        if len(polled) < 4:
            await run_worker(settings, wait=False)
    assert len(set(polled)) == 4
    assert most == 1


@pytest.mark.parametrize(("key", "allowed"), [(None, False), (SecretStr("k3y"), True)])
async def test_channels_wait_until_there_is_a_key(
    settings: Settings, engine: AsyncEngine, key: SecretStr | None, allowed: bool
) -> None:
    async with tasks.open_connectors(
        settings.model_copy(update={"youtube_api_key": key})
    ) as connectors:
        assert ("youtube" in connectors) is allowed
        assert {"feed", "github_releases", "arxiv", "hugging_face"} <= connectors.keys()
