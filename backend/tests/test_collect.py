"""Polling sources with a real database and queue."""

import asyncio
from collections.abc import AsyncIterator, Awaitable, Callable, Mapping
from contextlib import asynccontextmanager
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from uuid import UUID

import pytest
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncEngine

from signalmind.db import system_session
from signalmind.jobs import JobFailure, JobRun, create_jobs_app, list_dead_jobs, run_worker
from signalmind.settings import Settings
from signalmind.sources import (
    Batch,
    Connector,
    ContentLevel,
    FoundItem,
    Item,
    ItemVersion,
    Source,
    SourceKind,
    SourcePolicy,
    add_starter_sources,
    tasks,
)
from signalmind.sources.collect import Collected, collect, count_failure, is_due
from signalmind.sources.starter import STARTER_SOURCES

NOW = datetime.now(UTC)
POST = FoundItem(
    external_id="1",
    url="https://blog.example/1?utm_source=rss",
    title="Lark 4",
    published_at=NOW - timedelta(days=1),
    full_text="It costs 40% less.",
    summary="A new model.",
)


class Site:
    """Stands in for a connector and what the sites behind it say."""

    access_method = "feed"

    def __init__(self) -> None:
        self.items: list[FoundItem] = [POST]
        self.before_answer: Callable[[Source], Awaitable[None]] | None = None
        self.polls: list[str] = []

    async def fetch(self, source: Source) -> Batch:
        self.polls.append(source.name)
        if self.before_answer:
            await self.before_answer(source)
        return Batch(self.items, {"etag": str(len(self.polls))})


def connectors(site: Site) -> Mapping[SourceKind, Connector]:
    return {"feed": site}  # type: ignore[dict-item]  # A literal type that mypy widens


async def add_source(
    engine: AsyncEngine, name: str = "blog", may_store: ContentLevel = "full_text"
) -> UUID:
    async with system_session(engine) as session:
        source = Source(kind="feed", name=name, url=f"https://{name}.example/feed", enabled=True)
        session.add(source)
        await session.flush()
        session.add(
            SourcePolicy(
                source_id=source.id,
                access_method="feed",
                may_store=may_store,
                model_may_process=True,
                attribution=name,
                terms_url="https://blog.example/terms",
                checked_on=date(2026, 12, 28),
            )
        )
    return source.id


async def versions(engine: AsyncEngine) -> list[tuple[int, str, str | None]]:
    async with system_session(engine) as session:
        rows = await session.scalars(select(ItemVersion).order_by(ItemVersion.number))
        return [(row.number, row.title, row.body) for row in rows]


async def test_the_same_poll_twice_adds_nothing(engine: AsyncEngine) -> None:
    source_id, site = await add_source(engine), Site()
    assert await collect(engine, connectors(site), source_id) == Collected(new_items=1)
    assert await collect(engine, connectors(site), source_id) == Collected()

    assert await versions(engine) == [(1, "Lark 4", "It costs 40% less.")]
    async with system_session(engine) as session:
        item = (await session.scalars(select(Item))).one()
        source = await session.get_one(Source, source_id)
    assert item.clean_url == "https://blog.example/1"
    assert source.position == {"etag": "2"}
    assert source.last_succeeded_at is not None


async def test_an_edited_post_creates_a_version_and_keeps_the_old_one(engine: AsyncEngine) -> None:
    source_id, site = await add_source(engine), Site()
    await collect(engine, connectors(site), source_id)

    def edit(title: str, text: str) -> None:
        # An edit still counts when the post has become too old to be added.
        old = NOW - timedelta(days=90)
        site.items = [
            FoundItem("1", "https://blog.example/1", title, full_text=text, published_at=old)
        ]

    edit("Lark 4", "It costs 35% less.")
    assert await collect(engine, connectors(site), source_id) == Collected(new_versions=1)
    edit("Lark 4", "It costs  35%\nless.")  # Only the spacing
    assert await collect(engine, connectors(site), source_id) == Collected()
    edit("Lark 4", "It costs 40% less.")  # Back to the first text
    assert await collect(engine, connectors(site), source_id) == Collected(new_versions=1)

    assert await versions(engine) == [
        (1, "Lark 4", "It costs 40% less."),
        (2, "Lark 4", "It costs 35% less."),
        (3, "Lark 4", "It costs 40% less."),
    ]


@pytest.mark.parametrize(
    ("may_store", "level", "body"),
    [
        ("full_text", "full_text", "It costs 40% less."),
        ("summary_only", "summary_only", "A new model."),
        ("metadata_only", "metadata_only", None),
    ],
)
async def test_no_more_is_stored_than_the_policy_allows(
    engine: AsyncEngine, may_store: ContentLevel, level: str, body: str | None
) -> None:
    source_id = await add_source(engine, may_store=may_store)
    await collect(engine, connectors(Site()), source_id)
    async with system_session(engine) as session:
        version = (await session.scalars(select(ItemVersion))).one()
    assert (version.content_level, version.body) == (level, body)


async def test_old_and_repeated_items_are_not_added(engine: AsyncEngine) -> None:
    source_id, site = await add_source(engine), Site()
    site.items = [
        POST,
        FoundItem("1", "https://blog.example/1", "An older entry for the same post"),
        FoundItem("2", "https://x.example/2", "Old", published_at=NOW - timedelta(days=31)),
        FoundItem("3", "https://x.example/3", "Future", published_at=NOW + timedelta(days=9)),
        FoundItem("4", "https://x.example/4", "No date"),
    ]
    await collect(engine, connectors(site), source_id)
    async with system_session(engine) as session:
        items = (await session.scalars(select(Item).order_by(Item.external_id))).all()
    assert [item.title for item in items] == ["Lark 4", "Future", "No date"]
    assert items[1].published_at and items[1].published_at <= datetime.now(UTC)


async def test_a_source_switched_off_while_the_site_answers_stores_nothing(
    engine: AsyncEngine,
) -> None:
    source_id, site = await add_source(engine), Site()

    async def switch_off(source: Source) -> None:
        async with system_session(engine) as session:
            await session.execute(update(Source).values(enabled=False))

    site.before_answer = switch_off
    assert await collect(engine, connectors(site), source_id) is None
    assert await collect(engine, connectors(site), source_id) is None
    assert site.polls == ["blog"]
    assert await versions(engine) == []


async def test_a_policy_for_another_way_of_access_stops_the_poll(engine: AsyncEngine) -> None:
    source_id, site = await add_source(engine), Site()
    async with system_session(engine) as session:
        await session.execute(update(SourcePolicy).values(access_method="api"))
    with pytest.raises(JobFailure, match="does not allow"):
        await collect(engine, connectors(site), source_id)
    assert site.polls == []


async def test_a_poll_that_was_queued_twice_reaches_the_site_once(engine: AsyncEngine) -> None:
    source_id, site = await add_source(engine), Site()
    assert await collect(engine, connectors(site), source_id, only_if_due=True)
    assert await collect(engine, connectors(site), source_id, only_if_due=True) is None
    assert site.polls == ["blog"]


def test_a_failing_source_is_polled_less_often_but_at_least_daily() -> None:
    def pause(failures: int, minutes: int = 60) -> timedelta:
        source = Source(poll_minutes=minutes, last_polled_at=NOW, failures_in_a_row=failures)
        hours = next(
            hours for hours in range(1, 200) if is_due(source, NOW + timedelta(hours=hours))
        )
        return timedelta(hours=hours)

    assert is_due(Source(last_polled_at=None), NOW)
    assert [pause(failures).total_seconds() / 3600 for failures in (0, 1, 2, 9)] == [1, 2, 4, 24]
    assert pause(9, minutes=7 * 24 * 60) == timedelta(days=7)


# With the queue


@pytest.fixture
def site(monkeypatch: pytest.MonkeyPatch) -> Site:
    site = Site()

    @asynccontextmanager
    async def open_connectors(settings: Settings) -> AsyncIterator[Mapping[SourceKind, Connector]]:
        yield connectors(site)

    monkeypatch.setattr(tasks, "open_connectors", open_connectors)
    return site


@pytest.fixture
def collecting(settings: Settings) -> Settings:
    return settings.model_copy(update={"collect_sources": True})


async def schedule_and_run(settings: Settings) -> None:
    app = create_jobs_app(settings.database_url)
    async with app.open_async():
        await app.configure_task(
            "sources:schedule_polls", queueing_lock="schedule_polls"
        ).defer_async(timestamp=0)
    async with asyncio.timeout(30):
        await run_worker(settings, wait=False)  # Queues the polls
        await run_worker(settings, wait=False)  # Runs any that the first one left


async def test_the_worker_polls_what_is_due_and_nothing_else(
    collecting: Settings, engine: AsyncEngine, site: Site
) -> None:
    await add_source(engine)
    await schedule_and_run(collecting)
    await schedule_and_run(collecting)  # Not due again yet
    assert site.polls == ["blog"]
    async with system_session(engine) as session:
        # The hourly jobs can come along by themselves.
        hourly = ("sources:delete_expired", "sources:delete_unfollowed", "alarms:check")
        runs = (await session.scalars(select(JobRun).where(JobRun.task.not_in(hourly)))).all()
    assert {(run.task, run.status) for run in runs} == {("sources:poll_source", "succeeded")}
    assert all(run.finished_at for run in runs)


async def test_nothing_is_polled_unless_collecting_is_switched_on(
    settings: Settings, engine: AsyncEngine, site: Site
) -> None:
    await add_source(engine)
    await schedule_and_run(settings)
    assert site.polls == []


async def test_slow_and_failing_sources_do_not_delay_the_others(
    collecting: Settings, engine: AsyncEngine, site: Site
) -> None:
    for name in ("broken", "good-1", "good-2", "slow"):
        await add_source(engine, name)

    async def stored() -> int:
        async with system_session(engine) as session:
            return await session.scalar(select(func.count()).select_from(Item)) or 0

    async def answer(source: Source) -> None:
        if source.name == "broken":
            raise JobFailure("The site answered with status 500")
        if source.name == "slow":
            # Answers only once the good ones are stored, so waiting in line would hang here.
            while await stored() < 2:  # noqa: ASYNC110  # The change is in the database
                await asyncio.sleep(0.05)

    site.before_answer = answer
    await schedule_and_run(collecting)
    assert await stored() == 3

    async with system_session(engine) as session:
        failed = (await session.scalars(select(JobRun).where(JobRun.status == "failed"))).one()
        broken = await session.get_one(Source, failed.source_id)
    assert failed.failure_reason == "The site answered with status 500"
    # It waits for its next try, so it does not count as given up on.
    assert (broken.name, broken.failures_in_a_row) == ("broken", 0)


async def test_a_source_that_is_gone_goes_straight_to_the_dead_job_list(
    collecting: Settings, engine: AsyncEngine, site: Site
) -> None:
    source_id = await add_source(engine)

    async def gone(source: Source) -> None:
        raise JobFailure("The site answered with status 404", retry=False)

    site.before_answer = gone
    await schedule_and_run(collecting)

    app = create_jobs_app(collecting.database_url)
    async with app.open_async(), system_session(engine) as session:
        [dead] = await list_dead_jobs(app, session)
        assert (await session.get_one(Source, source_id)).failures_in_a_row == 1
    assert dead.arguments == {"source_id": str(source_id)}
    assert dead.reason == "The site answered with status 404"

    site.before_answer = None
    await count_failure(engine, source_id)
    await collect(engine, connectors(site), source_id)
    async with system_session(engine) as session:
        assert (await session.get_one(Source, source_id)).failures_in_a_row == 0


# Starter sources


async def test_starter_sources_are_added_once_and_stay_off_if_switched_off(
    engine: AsyncEngine,
) -> None:
    first = STARTER_SOURCES[0]
    async with system_session(engine) as session:
        # A user added this one before it was a starter source.
        session.add(Source(kind=first.kind, name="mine", url=first.url))
    await add_starter_sources(engine)
    async with system_session(engine) as session:
        found = (await session.scalars(select(Source))).all()
        assert sorted(source.url for source in found) == sorted(s.url for s in STARTER_SOURCES)
        assert all(source.enabled for source in found)
        await session.execute(update(Source).where(Source.url == first.url).values(enabled=False))

    await add_starter_sources(engine)
    async with system_session(engine) as session:
        off = (await session.scalars(select(Source).where(~Source.enabled))).all()
        assert [source.name for source in off] == [first.name]


def test_every_starter_source_has_its_row_in_the_rights_table() -> None:
    document = (Path(__file__).parents[2] / "docs" / "source-rights.md").read_text()
    collected, _, _ = document.partition("## Channels that users add")
    rows = [
        [cell.strip() for cell in line.strip("| \n").split("|")]
        for line in collected.splitlines()
        if line.startswith("| [")
    ]
    how = {
        "github_releases": ("GitHub API", "Full release notes", "GitHub"),
        "arxiv": ("arXiv API", "Title, authors and abstract", "arXiv"),
        "hugging_face": ("Hugging Face API", "The listing", "Hugging Face"),
    }
    assert {row[0]: row[1:] for row in rows} == {
        f"[{source.name}]({source.url})": [
            how[source.kind][0],
            how[source.kind][1],
            "No limit",
            "Yes",
            source.attribution,
            f"[{how[source.kind][2]}]({source.terms_url})",
            f"{source.checked_on}",
        ]
        for source in STARTER_SOURCES
    }
    assert {source.may_store for source in STARTER_SOURCES if source.kind != "github_releases"} == {
        "summary_only"
    }
