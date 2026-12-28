"""Take the labelled set through the real pipeline, in a database of its own.

Items become events and then briefs by the same code that serves readers. Only the clock differs:
a brief is made for each morning of the period, with `compose_brief(as_of=...)`. All items are
sorted before any brief is made, so a brief can already know of a report from a later day.
"""

import logging
import uuid
from collections import defaultdict
from collections.abc import AsyncIterator, Callable, Iterator, Mapping, Sequence
from contextlib import asynccontextmanager, contextmanager
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from pathlib import Path
from uuid import UUID, uuid4

import psycopg
from alembic import command
from alembic.config import Config
from psycopg import sql
from pydantic import PostgresDsn
from sqlalchemy import func, select, update
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import AsyncEngine

from signalmind.accounts import (
    Member,
    Profile,
    Project,
    ProjectComponent,
    TopicPreference,
    ensure_personal_workspace,
)
from signalmind.briefs import Brief, compose_brief
from signalmind.db import create_engine, system_session, workspace_session
from signalmind.events import Asker, EventItem, ItemComparison, ItemReview, clear_backlog
from signalmind.jobs import JobRun
from signalmind.llm import PROMPTS, Gateway, Model, UsageRecord
from signalmind.quality.labelled import LabelledSet, SampleReader
from signalmind.quality.scores import RunFacts, ShownItem, SortedItem
from signalmind.settings import Settings
from signalmind.sources import (
    Item,
    ItemVersion,
    Source,
    SourcePolicy,
    clean_url,
    fingerprint,
)

_BACKEND = Path(__file__).parents[3]
_NO_CAP = Decimal(1_000_000)
_BRIEF_TIME = time(8, tzinfo=UTC)

Say = Callable[[str], None]


@asynccontextmanager
async def scratch_engine(server: PostgresDsn) -> AsyncIterator[AsyncEngine]:
    """A new database with every table, on the same server, dropped at the end."""
    name = f"signalmind_quality_{uuid.uuid4().hex}"
    with psycopg.connect(str(server), autocommit=True, connect_timeout=5) as connection:
        connection.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
        engine = None
        try:
            url = make_url(str(server)).set(database=name)
            address = PostgresDsn(url.render_as_string(hide_password=False))
            config = Config(_BACKEND / "alembic.ini")
            config.attributes["database_url"] = address
            command.upgrade(config, "head")
            engine = create_engine(address)
            yield engine
        finally:
            if engine:
                await engine.dispose()
            connection.execute(
                sql.SQL("DROP DATABASE {} WITH (FORCE)").format(sql.Identifier(name))
            )


async def run_labelled_set(
    engine: AsyncEngine,
    settings: Settings,
    labelled: LabelledSet,
    model: Model,
    *,
    prompts: Path = PROMPTS,
    say: Say = lambda _: None,
) -> RunFacts:
    # Real readers' caps are not this run's. Its own budget is in the model it is given.
    settings = settings.model_copy(
        update={
            "llm_daily_cap_usd": _NO_CAP,
            "llm_monthly_cap_usd": _NO_CAP,
            "llm_workspace_monthly_cap_usd": _NO_CAP,
        }
    )
    gateway = Gateway(engine, settings, model, prompts)
    ids = await _add_items(engine, labelled)
    async with system_session(engine) as session:
        run = JobRun(task="quality")
        session.add(run)
    say(f"Sorting, grouping and writing up {len(ids)} items")
    with _counted_claims() as claims:
        await clear_backlog(engine, Asker(gateway, run.id))
    briefs = 0
    shown: list[tuple[str, UUID]] = []
    for reader in labelled.readers:
        say(f"Making the briefs of the {reader.key} reader")
        workspace_id, member_id = await _add_reader(engine, reader)
        for morning in _mornings(labelled):
            chosen = await _make_brief(
                engine, gateway, settings, workspace_id, member_id, morning, run.id
            )
            shown += [(reader.key, event_id) for event_id in chosen]
            briefs += 1
    return await _read_facts(engine, labelled, ids, briefs, shown, claims)


def _mornings(labelled: LabelledSet) -> Sequence[datetime]:
    """The morning after each day of the set."""
    first, last = labelled.items[0].published_at, labelled.items[-1].published_at
    days = (last.date() - first.date()).days + 1
    return [
        datetime.combine(first.date() + timedelta(days=day), _BRIEF_TIME)
        for day in range(1, days + 1)
    ]


# What goes in


async def _add_items(engine: AsyncEngine, labelled: LabelledSet) -> dict[UUID, str]:
    """The labelled items as if they had just been collected. Returns their labels' IDs."""
    ids: dict[UUID, str] = {}
    async with system_session(engine) as session:
        sources: dict[str, UUID] = {}
        for name in dict.fromkeys(item.source for item in labelled.items):
            slug = name.lower().replace(" ", "-")
            source = Source(
                kind="github_releases" if _is_release(name) else "feed",
                name=name,
                url=f"https://labelled.invalid/{slug}",
                enabled=True,
            )
            session.add(source)
            await session.flush()
            session.add(
                SourcePolicy(
                    source_id=source.id,
                    access_method="feed",
                    may_store="full_text",
                    model_may_process=True,
                    attribution=name,
                    terms_url=f"https://labelled.invalid/{slug}/licence",
                    checked_on=date(2026, 12, 28),
                )
            )
            sources[name] = source.id
        await session.flush()
        for one in labelled.items:
            item = Item(
                source_id=sources[one.source],
                external_id=one.id,
                url=one.url,
                clean_url=clean_url(one.url),
                title=one.title,
                published_at=one.published_at,
            )
            session.add(item)
            await session.flush()
            session.add(
                ItemVersion(
                    item_id=item.id,
                    number=1,
                    title=one.title,
                    content_level="full_text",
                    body=one.text,
                    fingerprint=fingerprint(one.title, one.text),
                )
            )
            ids[item.id] = one.id
    return ids


def _is_release(source: str) -> bool:
    return source.endswith(" SDK")


async def _add_reader(engine: AsyncEngine, reader: SampleReader) -> tuple[UUID, UUID]:
    async with system_session(engine) as system:
        workspace_id = await ensure_personal_workspace(system, uuid4(), f"{reader.key}@example.com")
    async with workspace_session(engine, workspace_id) as session:
        member_id = (await session.scalars(select(Member.id))).one()
        await session.execute(
            update(Profile).values(job_role=reader.job_role, onboarded_at=func.now())
        )
        session.add_all(
            TopicPreference(member_id=member_id, topic=topic) for topic in reader.topics
        )
        project = Project(
            name=reader.project.name,
            goal=reader.project.goal,
            constraints=reader.project.constraints,
            environment=reader.project.environment,
        )
        session.add(project)
        await session.flush()
        session.add_all(
            ProjectComponent(project_id=project.id, name=name, version=version)
            for name, version in reader.project.components
        )
    return workspace_id, member_id


async def _make_brief(
    engine: AsyncEngine,
    gateway: Gateway,
    settings: Settings,
    workspace_id: UUID,
    member_id: UUID,
    morning: datetime,
    job_run_id: UUID,
) -> list[UUID]:
    """Save one morning's brief as sent, so that the next one does not repeat it."""
    items = await compose_brief(
        engine,
        gateway,
        settings,
        workspace_id,
        member_id,
        # There is time to wait for a better answer, so a problem with the model stops the run.
        # Matching by name alone would give scores that say nothing about the prompts.
        send_at=datetime.now(UTC) + timedelta(days=365),
        job_run_id=job_run_id,
        last_try=False,
        as_of=morning,
    )
    async with workspace_session(engine, workspace_id) as session:
        brief = Brief(
            member_id=member_id, brief_date=morning.date(), send_at=morning, status="ready"
        )
        session.add(brief)
        await session.flush()
        for position, item in enumerate(items, start=1):
            item.brief_id, item.position = brief.id, position
        session.add_all(items)
        return [item.event_id for item in items if item.event_id]


# What comes out


@dataclass
class _Claims:
    proposed: int = 0
    kept: int = 0


@contextmanager
def _counted_claims() -> Iterator[_Claims]:
    """Claims that were dropped are stored nowhere, but `events` logs how many there were."""
    claims = _Claims()

    class Count(logging.Handler):
        def emit(self, record: logging.LogRecord) -> None:
            if record.getMessage() == "story checked":
                claims.proposed += getattr(record, "claims_proposed", 0)
                claims.kept += getattr(record, "claims_kept", 0)

    logger, handler = logging.getLogger("signalmind.events.writing"), Count()
    level = logger.level
    logger.addHandler(handler)
    logger.setLevel(logging.INFO)
    try:
        yield claims
    finally:
        logger.removeHandler(handler)
        logger.setLevel(level)


async def _read_facts(
    engine: AsyncEngine,
    labelled: LabelledSet,
    ids: Mapping[UUID, str],
    briefs: int,
    shown: Sequence[tuple[str, UUID]],
    claims: _Claims,
) -> RunFacts:
    async with system_session(engine) as session:
        reviews = {ids[row.item_id]: row for row in await session.scalars(select(ItemReview))}
        apart: defaultdict[str, set[str]] = defaultdict(set)
        for pair in await session.scalars(
            select(ItemComparison).where(ItemComparison.verdict != "same")
        ):
            one, other = ids[pair.item_id], ids[pair.other_item_id]
            apart[one].add(other)
            apart[other].add(one)
        labels = {item.id: item for item in labelled.items}
        events: defaultdict[UUID, set[str]] = defaultdict(set)
        for event_id, item_id in await session.execute(
            select(EventItem.event_id, EventItem.item_id)
        ):
            events[event_id].add(labels[ids[item_id]].event)
        is_ranking = UsageRecord.task == "ranking"
        ranking, shared, unusable = (
            await session.execute(
                select(
                    func.coalesce(func.sum(UsageRecord.cost_usd).filter(is_ranking), 0),
                    func.coalesce(func.sum(UsageRecord.cost_usd).filter(~is_ranking), 0),
                    func.count().filter(UsageRecord.outcome != "ok"),
                )
            )
        ).one()
    return RunFacts(
        items=[
            SortedItem(
                item=item,
                is_release=_is_release(item.source),
                outcome=reviews[item.id].outcome,
                story=str(story) if (story := reviews[item.id].story_id) else None,
                kept_apart_from=apart[item.id],
            )
            for item in labelled.items
        ],
        shown=[ShownItem(reader, frozenset(events[event_id])) for reader, event_id in shown],
        briefs=briefs,
        claims_proposed=claims.proposed,
        claims_kept=claims.kept,
        unusable_answers=unusable,
        shared_cost_usd=shared,
        ranking_cost_usd=ranking,
    )
