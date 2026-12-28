"""Taking your data away, and leaving nothing behind."""

import json
import logging
import uuid
from datetime import UTC, date, datetime, timedelta
from typing import Any
from uuid import UUID

import psycopg
import pytest
from psycopg import sql
from pydantic import PostgresDsn
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncEngine

from signalmind.accounts import list_invites
from signalmind.db import create_engine, system_session, workspace_session
from signalmind.delivery.plan import ToBuild, start_brief
from signalmind.privacy import NOT_EXPORTED, __main__, delete_account, export_account
from signalmind.sample_data import ASHA, BEN, load_sample_data
from signalmind.settings import Settings
from signalmind.sources.following import delete_unfollowed_sources, followed_source_ids

from .signed_in import Person, Site
from .test_isolation import PRIVATE, Loaded, hosted_database, load, loaded

__all__ = ["hosted_database", "loaded"]


def as_owner(
    database: PostgresDsn, query: str | sql.Composed, *values: Any
) -> list[tuple[Any, ...]]:
    """Read or change anything, past row-level security."""
    with psycopg.connect(str(database)) as connection:
        connection.execute("SET search_path TO jobs")  # The queue's own triggers need it.
        cursor = connection.execute(query.encode() if isinstance(query, str) else query, values)
        return cursor.fetchall() if cursor.description else []


def give_auth_tables(database: PostgresDsn, user_id: UUID, email: str) -> None:
    """The parts of Supabase Auth's schema that deletion touches."""
    as_owner(database, "CREATE SCHEMA auth")
    as_owner(database, "CREATE TABLE auth.users (id uuid PRIMARY KEY, email text)")
    as_owner(database, "CREATE TABLE auth.audit_log_entries (id uuid, payload json)")
    for one, address in ((user_id, email), (BEN.user_id, BEN.email)):
        as_owner(database, "INSERT INTO auth.users VALUES (%s, %s)", one, address)
        for payload in (
            {"actor_id": str(one), "actor_username": address},
            {"actor_id": "service", "traits": {"user_id": str(one)}},
        ):
            as_owner(
                database,
                "INSERT INTO auth.audit_log_entries VALUES (gen_random_uuid(), %s)",
                json.dumps(payload),
            )


def everything(database: PostgresDsn) -> str:
    """Every row of every table, as text."""
    tables = as_owner(
        database,
        "SELECT table_schema, table_name FROM information_schema.tables"
        " WHERE table_schema IN ('signalmind', 'jobs', 'auth') AND table_type = 'BASE TABLE'",
    )
    return "\n".join(
        row[0]
        for schema, table in tables
        for row in as_owner(
            database,
            sql.SQL("SELECT t::text FROM {} t").format(sql.Identifier(schema, table)),
        )
    )


async def test_a_deleted_account_leaves_no_private_rows(loaded: Loaded) -> None:
    """Both as a superuser, as in Docker, and with the rights of Supabase's login."""
    database = loaded.database
    give_auth_tables(database, ASHA.user_id, ASHA.email)
    member_id = as_owner(
        database, "SELECT id FROM signalmind.member WHERE workspace_id = %s", loaded.a
    )[0][0]
    private_feed = "https://example.com/feed?key=for-asha"
    for url, workspaces in ((private_feed, [loaded.a]), ("https://both.example/", [None])):
        [(source_id,)] = as_owner(
            database,
            "INSERT INTO signalmind.source (kind, name, url) VALUES ('feed', 'x', %s) RETURNING id",
            url,
        )
        as_owner(
            database,
            "INSERT INTO signalmind.source_subscription (workspace_id, member_id, source_id)"
            " SELECT workspace_id, id, %s FROM signalmind.member"
            " WHERE workspace_id = coalesce(%s, workspace_id)",
            source_id,
            workspaces[0],
        )
    for status in ("todo", "failed"):
        for workspace_id in (loaded.a, loaded.b):
            as_owner(
                database,
                "INSERT INTO jobs.procrastinate_jobs (queue_name, task_name, args, status)"
                " VALUES ('default', 'x', %s, %s::jobs.procrastinate_job_status)",
                json.dumps({"workspace_id": str(workspace_id)}),
                status,
            )
    before = loaded.rows_of_b()
    spent = as_owner(database, "SELECT sum(cost_usd) FROM signalmind.usage_record")

    deleted = await delete_account(loaded.engine, ASHA.user_id)
    assert deleted.found

    for table, column in PRIVATE.items():
        query = sql.SQL("SELECT count(*) FROM {} WHERE {} = %s").format(
            sql.Identifier("signalmind", table), sql.Identifier(column)
        )
        left = as_owner(database, query, loaded.a)
        assert left == [(0,)], table
    kept = everything(database)
    for trace in (ASHA.email, str(ASHA.user_id), str(loaded.a), str(member_id), private_feed):
        assert trace not in kept
    # Nobody else lost anything, and what was spent still counts.
    assert loaded.rows_of_b() == before
    assert "https://both.example/" in kept and BEN.email in kept and str(BEN.user_id) in kept
    assert len(as_owner(database, "SELECT 1 FROM jobs.procrastinate_jobs")) == 2
    assert as_owner(database, "SELECT sum(cost_usd) FROM signalmind.usage_record") == spent

    assert not (await delete_account(loaded.engine, ASHA.user_id)).found


async def test_the_ids_of_recent_emails_are_kept_for_the_email_service(
    engine: AsyncEngine, database: PostgresDsn, caplog: pytest.LogCaptureFixture
) -> None:
    await load_sample_data(engine)
    as_owner(database, "UPDATE signalmind.delivery SET provider_message_id = recipient || ' id'")
    with caplog.at_level(logging.INFO):
        deleted = await delete_account(engine, ASHA.user_id)
    assert deleted.email_ids == [f"{ASHA.email} id"]
    [line] = [record for record in caplog.records if record.message == "account deleted"]
    assert vars(line)["user_id"] == ASHA.user_id


async def test_only_the_system_role_may_delete_or_look_across(loaded: Loaded) -> None:
    for call in (
        f"delete_account('{BEN.user_id}')",
        "followed_source_ids()",
        "delete_unfollowed_sources()",
        "queue_delay_seconds()",
    ):
        with pytest.raises(DBAPIError, match="permission denied"):
            async with workspace_session(loaded.engine, loaded.a) as session:
                await session.execute(text(f"SELECT signalmind.{call}"))


async def test_the_export_has_every_private_row_of_one_person(loaded: Loaded) -> None:
    data = await export_account(loaded.engine, loaded.a)
    assert data["tables"].keys() == PRIVATE.keys()
    with psycopg.connect(str(loaded.database)) as connection:
        for table, column in PRIVATE.items():
            query = sql.SQL("SELECT * FROM {} WHERE {} = %s").format(
                sql.Identifier("signalmind", table), sql.Identifier(column)
            )
            rows = connection.execute(query, [loaded.a])
            assert rows.description
            names = {one.name for one in rows.description}
            held = {column for of, column in NOT_EXPORTED if of == table}
            exported = data["tables"][table]
            assert len(exported) == rows.rowcount, table
            assert all(row.keys() == names - held for row in exported), table
    text_of_it = json.dumps(data, default=str)
    assert BEN.email not in text_of_it and str(loaded.b) not in text_of_it
    assert ASHA.goal in text_of_it
    assert "Northwind releases Lark 4 at a lower price" in {one["title"] for one in data["events"]}
    assert data["sources"]


async def test_someone_exports_and_then_deletes_their_account(
    site: Site, engine: AsyncEngine, database: PostgresDsn
) -> None:
    asha: Person = await site.invited("asha@example.com")
    asha.ok("POST", "/projects", {"name": "Secret plan", "goal": "Win", "components": []})
    response = asha.call("GET", "/account/export")
    assert "attachment" in response.headers["content-disposition"]
    assert response.json()["tables"]["project"][0]["name"] == "Secret plan"

    assert asha.call("DELETE", "/account", {"email": "ben@example.com"}).status_code == 422
    assert asha.ok("GET", "/projects")
    asha.ok("DELETE", "/account", {"email": " Asha@Example.com"})
    # The token is good for an hour more, but it opens nothing and makes nothing.
    assert asha.call("GET", "/account").status_code == 403
    assert as_owner(database, "SELECT 1 FROM signalmind.workspace") == []
    async with system_session(engine) as session:
        assert await list_invites(session) == []

    # A new invite starts afresh.
    again = await site.invited("asha@example.com")
    assert again.ok("GET", "/projects") == []


async def test_the_reviewer_cannot_leave_everyone_without_briefs(site: Site) -> None:
    site.settings.reviewer_email = "asha@example.com"
    asha = await site.invited("asha@example.com")
    assert asha.call("DELETE", "/account", {"email": "asha@example.com"}).status_code == 409
    assert asha.ok("GET", "/account")


async def test_a_job_for_someone_who_has_left_does_nothing(engine: AsyncEngine) -> None:
    async with workspace_session(engine, uuid.uuid4()) as session:
        wanted = ToBuild(uuid.uuid4(), date(2027, 1, 5), datetime.now(UTC))
        assert await start_brief(session, wanted) is None


async def test_sources_that_nobody_follows_are_forgotten(
    engine: AsyncEngine, database: PostgresDsn
) -> None:
    await load_sample_data(engine)
    old = datetime.now(UTC) - timedelta(days=2)
    for name, kind, created in (
        ("gone", "feed", old),
        ("channel", "youtube", old),
        ("new", "feed", datetime.now(UTC)),
        ("followed", "feed", old),
    ):
        as_owner(
            database,
            "INSERT INTO signalmind.source (kind, name, url, created_at) VALUES (%s, %s, %s, %s)",
            kind,
            name,
            f"https://{name}.example/",
            created,
        )
    as_owner(
        database,
        "INSERT INTO signalmind.source_subscription (workspace_id, member_id, source_id)"
        " SELECT m.workspace_id, m.id, s.id FROM signalmind.member m, signalmind.source s"
        " WHERE s.name = 'followed'",
    )
    # Reviewed sources stay, whoever follows them.
    as_owner(
        database,
        "DELETE FROM signalmind.source_subscription USING signalmind.source s"
        " WHERE s.id = source_id AND s.name = 'Relay SDK'",
    )
    names = "SELECT name FROM signalmind.source"
    before = {name for (name,) in as_owner(database, names)}
    async with system_session(engine) as session:
        assert len(await followed_source_ids(session)) == len(before) - 4
        assert await delete_unfollowed_sources(session) == 2
    assert before - {name for (name,) in as_owner(database, names)} == {"gone", "channel"}


async def test_the_command_for_someone_who_writes_to_us(
    settings: Settings,
    database: PostgresDsn,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    async with load(database):
        pass
    monkeypatch.setattr(__main__, "get_settings", lambda: settings)
    monkeypatch.setattr(__main__, "create_engine", create_engine)
    await __main__.main("export", "Asha@example.com")
    assert json.loads(capsys.readouterr().out)["tables"]["member"][0]["email"] == ASHA.email

    monkeypatch.setattr("builtins.input", lambda _: "no")
    with pytest.raises(SystemExit, match="Nothing was deleted"):
        await __main__.main("delete", ASHA.email)
    monkeypatch.setattr("builtins.input", lambda _: ASHA.email)
    await __main__.main("delete", ASHA.email)
    assert capsys.readouterr().out.startswith("Deleted.")
    with pytest.raises(SystemExit, match="Nobody has signed in"):
        await __main__.main("export", ASHA.email)
    await __main__.main("delete-id", str(BEN.user_id))
    assert as_owner(database, "SELECT 1 FROM signalmind.workspace") == []
