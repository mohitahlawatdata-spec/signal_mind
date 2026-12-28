"""What the tables and their few functions promise, apart from isolation."""

import subprocess
import sys
import uuid
from datetime import date

import psycopg
import pytest
from psycopg import sql
from pydantic import PostgresDsn
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncEngine

from signalmind.accounts import (
    Member,
    Profile,
    ensure_personal_workspace,
    find_workspace_ids,
    list_workspace_ids,
)
from signalmind.db import create_engine, system_session, workspace_session
from signalmind.events import ClaimEvidence
from signalmind.sample_data import load_sample_data
from signalmind.sources import Item, ItemVersion, Source, SourcePolicy, list_fetchable_sources
from signalmind.tables import METADATA


async def test_signing_up_gives_one_workspace_however_often_it_runs(engine: AsyncEngine) -> None:
    user_id = uuid.uuid4()
    async with system_session(engine) as session:
        first = await ensure_personal_workspace(session, user_id, "old@example.com")
    async with workspace_session(engine, first) as own:
        (await own.scalars(select(Member))).one().email_status = "bounced"
        (await own.scalars(select(Profile))).one().brief_hour = 6

    async with system_session(engine) as session:
        assert await ensure_personal_workspace(session, user_id, "new@example.com") == first
        assert await find_workspace_ids(session, user_id) == [first]
        assert await find_workspace_ids(session, uuid.uuid4()) == []
        other = await ensure_personal_workspace(session, uuid.uuid4(), "b@example.com")
        assert set(await list_workspace_ids(session)) == {first, other}

    async with workspace_session(engine, first) as own:
        member = (await own.scalars(select(Member))).one()
        assert (member.email, member.email_status, member.role) == (
            "new@example.com",
            "ok",
            "owner",
        )
        assert (await own.scalars(select(Profile))).one().brief_hour == 6


async def test_a_source_with_no_policy_cannot_be_fetched_or_stored(engine: AsyncEngine) -> None:
    async with system_session(engine) as session:
        source = Source(kind="feed", name="Blog", url="https://example.com/feed", enabled=True)
        session.add(source)
        await session.flush()
        assert await list_fetchable_sources(session) == []

    item = {"external_id": "1", "url": "https://x.example", "clean_url": "https://x.example"}
    with pytest.raises(IntegrityError, match="fk_item_source_id"):
        async with system_session(engine) as session:
            session.add(Item(source_id=source.id, title="Post", **item))

    async with system_session(engine) as session:
        session.add(
            SourcePolicy(
                source_id=source.id,
                access_method="feed",
                may_store="full_text",
                model_may_process=True,
                attribution="Blog",
                terms_url="https://example.com/terms",
                checked_on=date(2026, 12, 28),
            )
        )
        await session.flush()
        assert [found.name for found, _ in await list_fetchable_sources(session)] == ["Blog"]
        (await session.get_one(Source, source.id)).enabled = False
        await session.flush()
        assert await list_fetchable_sources(session) == []


@pytest.mark.parametrize(
    ("url", "accepted"),
    [
        ("https://example.com/feed", True),
        ("https://video.example/@dee", True),
        ("https://user:secret@example.com/feed", False),
        ("https://user:secret@example.com", False),
        ("file:///etc/passwd", False),
    ],
)
async def test_a_source_address_holds_no_password(
    engine: AsyncEngine, url: str, accepted: bool
) -> None:
    async def add() -> None:
        async with system_session(engine) as session:
            session.add(Source(kind="feed", name="Feed", url=url))

    if accepted:
        await add()
    else:
        with pytest.raises(IntegrityError, match="ck_source_url"):
            await add()


def test_a_process_that_imports_one_module_still_knows_every_table() -> None:
    # A fresh process, because the tests themselves have imported everything.
    code = """
from signalmind.db import Base, create_engine
create_engine("postgresql://nobody@localhost/nothing")
Base.metadata.sorted_tables
"""
    subprocess.run([sys.executable, "-W", "error", "-c", code], check=True)  # noqa: S603


async def test_loading_sample_data_twice_changes_nothing(database: PostgresDsn) -> None:
    def rows() -> dict[str, int]:
        with psycopg.connect(str(database)) as connection:
            return {
                table.name: connection.execute(
                    sql.SQL("SELECT 1 FROM signalmind.{}").format(sql.Identifier(table.name))
                ).rowcount
                for table in METADATA.sorted_tables
            }

    engine = create_engine(database)
    try:
        first = await load_sample_data(engine)
        before = rows()
        assert all(before.values()), before
        assert before["brief"] == 2
        assert await load_sample_data(engine) == first
        assert rows() == before
    finally:
        await engine.dispose()


async def test_every_sample_quote_is_in_the_text_it_cites(engine: AsyncEngine) -> None:
    await load_sample_data(engine)
    async with system_session(engine) as session:
        rows = await session.execute(
            select(ClaimEvidence.quote, ItemVersion.body).join(
                ItemVersion, ItemVersion.id == ClaimEvidence.item_version_id
            )
        )
        for quote, body in rows:
            assert body is not None
            assert quote in body
