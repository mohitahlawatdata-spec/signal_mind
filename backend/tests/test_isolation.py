"""One workspace cannot reach another's private rows, whatever the query.

The tests find the private tables themselves and need sample rows in each, so a new private
table fails here until `sample_data.py` covers it.
"""

import uuid
from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from uuid import UUID

import psycopg
import pytest
from alembic import command
from psycopg import sql
from pydantic import PostgresDsn
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError, IntegrityError, ProgrammingError
from sqlalchemy.ext.asyncio import AsyncEngine

from signalmind.accounts import Member, ProjectComponent, SourceSubscription, Workspace, invite
from signalmind.db import (
    SYSTEM_ROLE,
    WORKSPACE_ROLE,
    create_engine,
    system_session,
    workspace_session,
)
from signalmind.sample_data import load_sample_data
from signalmind.sources import Source
from signalmind.tables import METADATA

from .conftest import SERVER_URL, alembic_config

OPERATIONS = {"job_run", "usage_record"}
# Each private table, with the column that names its workspace.
PRIVATE = {
    table.name: "id" if table.name == "workspace" else "workspace_id"
    for table in METADATA.sorted_tables
    if table.name == "workspace" or "workspace_id" in table.columns
}
# No workspace may read these at all.
HIDDEN = {"invite", "claim_check"}
SHARED = {table.name for table in METADATA.sorted_tables} - set(PRIVATE) - HIDDEN


@dataclass
class Loaded:
    """Two workspaces with a row in every private table."""

    engine: AsyncEngine
    database: PostgresDsn
    a: UUID
    b: UUID

    def rows_of_b(self) -> dict[str, list[str]]:
        """Every row of workspace B, read as the login role, which skips row-level security."""
        with psycopg.connect(str(self.database)) as connection:
            return {
                table: [
                    row[0]
                    for row in connection.execute(
                        sql.SQL(
                            "SELECT t::text FROM signalmind.{} t WHERE {} = %s ORDER BY 1"
                        ).format(sql.Identifier(table), sql.Identifier(column)),
                        [self.b],
                    )
                ]
                for table, column in PRIVATE.items()
            }


@asynccontextmanager
async def load(database: PostgresDsn) -> AsyncIterator[Loaded]:
    engine = create_engine(database)
    workspaces = await load_sample_data(engine)
    try:
        yield Loaded(engine, database, workspaces["asha"], workspaces["ben"])
    finally:
        await engine.dispose()


@pytest.fixture
def hosted_database(empty_database: PostgresDsn) -> Iterator[PostgresDsn]:
    """A migrated database whose login has the rights of Supabase's `postgres`: it is not a
    superuser, it can create roles, and it skips row-level security."""
    name = f"hosted_{uuid.uuid4().hex}"
    database = (empty_database.path or "").lstrip("/")
    with psycopg.connect(SERVER_URL, autocommit=True) as server:
        login = sql.Identifier(name)
        server.execute(
            sql.SQL("CREATE ROLE {} LOGIN CREATEROLE BYPASSRLS PASSWORD 'test'").format(login)
        )
        # What creating the two roles would give it, when another database made them first.
        for role in (WORKSPACE_ROLE, SYSTEM_ROLE):
            if server.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", [role]).fetchone():
                server.execute(
                    sql.SQL("GRANT {} TO {} WITH ADMIN TRUE, INHERIT FALSE, SET FALSE").format(
                        sql.Identifier(role), login
                    )
                )
        server.execute(
            sql.SQL("ALTER DATABASE {} OWNER TO {}").format(sql.Identifier(database), login)
        )
        host = empty_database.hosts()[0]
        url = PostgresDsn(f"postgresql://{name}:test@{host['host']}:{host['port']}/{database}")
        try:
            command.upgrade(alembic_config(url), "head")
            yield url
        finally:
            server.execute(
                sql.SQL("ALTER DATABASE {} OWNER TO CURRENT_USER").format(sql.Identifier(database))
            )
            with psycopg.connect(str(empty_database), autocommit=True) as connection:
                connection.execute(sql.SQL("REASSIGN OWNED BY {} TO CURRENT_USER").format(login))
                connection.execute(sql.SQL("DROP OWNED BY {}").format(login))
            server.execute(sql.SQL("DROP ROLE {}").format(login))


@pytest.fixture(params=["database", "hosted_database"])
async def loaded(request: pytest.FixtureRequest) -> AsyncIterator[Loaded]:
    """Each test runs with a superuser login, as in Docker, and with a Supabase-like one."""
    async with load(request.getfixturevalue(request.param)) as loaded:
        yield loaded


async def test_a_workspace_cannot_read_anothers_rows(loaded: Loaded) -> None:
    for table, rows in loaded.rows_of_b().items():
        assert rows, f"sample_data.py adds no row to {table}, so nothing was tested"
        column = PRIVATE[table]
        async with workspace_session(loaded.engine, loaded.a) as session:
            # No filter at all: only its own rows come back.
            seen = set(await session.scalars(text(f"SELECT {column} FROM signalmind.{table}")))
        assert seen == {loaded.a}, table


async def test_a_workspace_cannot_change_or_delete_anothers_rows(loaded: Loaded) -> None:
    before = loaded.rows_of_b()
    for table, column in PRIVATE.items():
        # Setting a column to itself needs the right to update it, which a few tables withhold.
        settable = {"workspace": "name", "member": "email_status"}.get(table, "created_at")
        for statement in (
            f"UPDATE signalmind.{table} SET {settable} = {settable} WHERE {column} = :b",
            f"DELETE FROM signalmind.{table} WHERE {column} = :b",
        ):
            try:
                async with workspace_session(loaded.engine, loaded.a) as session:
                    result = await session.execute(
                        text(f"{statement} RETURNING 1"), {"b": loaded.b}
                    )
                    assert result.all() == [], statement
            except ProgrammingError as error:
                assert "permission denied" in str(error), statement
                assert table in OPERATIONS | {"member"}, statement
    assert loaded.rows_of_b() == before


async def test_deleting_everything_leaves_the_other_workspace_whole(loaded: Loaded) -> None:
    before = loaded.rows_of_b()
    async with workspace_session(loaded.engine, loaded.a) as session:
        await session.execute(text("DELETE FROM signalmind.workspace"))
    assert loaded.rows_of_b() == before
    with psycopg.connect(str(loaded.database)) as connection:
        for table, column in PRIVATE.items():
            left = connection.execute(
                sql.SQL("SELECT count(*) FROM signalmind.{} WHERE {} = %s").format(
                    sql.Identifier(table), sql.Identifier(column)
                ),
                [loaded.a],
            ).fetchone()
            assert left == (0,), table
        # Spending totals must survive the deletion.
        assert connection.execute("SELECT count(*) FROM signalmind.usage_record").fetchone() == (2,)


async def test_a_workspace_cannot_put_rows_in_another(loaded: Loaded) -> None:
    before = loaded.rows_of_b()
    for table in PRIVATE:
        if table == "workspace":
            continue
        # Copy one of its own rows into B, and move one of its own rows to B.
        columns = [c.name for c in METADATA.tables[f"signalmind.{table}"].columns]
        copied = ", ".join(
            {"id": "gen_random_uuid()", "workspace_id": ":b"}.get(name, name) for name in columns
        )
        for statement in (
            f"INSERT INTO signalmind.{table} ({', '.join(columns)})"
            f" SELECT {copied} FROM signalmind.{table} LIMIT 1",
            f"UPDATE signalmind.{table} SET workspace_id = :b",
        ):
            with pytest.raises(ProgrammingError, match=r"row-level security|permission denied"):
                async with workspace_session(loaded.engine, loaded.a) as session:
                    await session.execute(text(statement), {"b": loaded.b})
    assert loaded.rows_of_b() == before


async def test_a_row_cannot_refer_to_another_workspaces_row(loaded: Loaded) -> None:
    """PostgreSQL checks references without row-level security, so the keys must refuse this."""
    with psycopg.connect(str(loaded.database)) as connection:
        project_of_b = connection.execute(
            "SELECT id FROM signalmind.project WHERE workspace_id = %s", [loaded.b]
        ).fetchone()
    assert project_of_b
    with pytest.raises(IntegrityError, match="fk_project_component"):
        async with workspace_session(loaded.engine, loaded.a) as session:
            session.add(ProjectComponent(project_id=project_of_b[0], name="Probe"))


def test_every_reference_between_private_tables_includes_the_workspace() -> None:
    for table in METADATA.sorted_tables:
        for key in table.foreign_key_constraints:
            target = key.referred_table.name
            if target in PRIVATE and target not in OPERATIONS | {"workspace"}:
                assert "workspace_id" in key.column_keys, f"{table.name} to {target}"


async def test_a_connection_with_no_workspace_sees_nothing_private(loaded: Loaded) -> None:
    for table in PRIVATE:
        async with loaded.engine.connect() as connection:
            count = await connection.scalar(text(f"SELECT count(*) FROM signalmind.{table}"))
        assert count == 0, table


async def test_a_pooled_connection_forgets_the_workspace(loaded: Loaded) -> None:
    count = text("SELECT count(*) FROM signalmind.project")
    async with workspace_session(loaded.engine, loaded.a) as session:
        first = await session.scalar(text("SELECT pg_backend_pid()"))
        assert await session.scalar(count) == 1
    with pytest.raises(RuntimeError):
        async with workspace_session(loaded.engine, loaded.a) as session:
            raise RuntimeError
    async with system_session(loaded.engine):
        pass
    async with loaded.engine.connect() as connection:
        assert await connection.scalar(text("SELECT pg_backend_pid()")) == first
        assert await connection.scalar(count) == 0
        assert await connection.scalar(text("SELECT current_user")) == WORKSPACE_ROLE


async def test_shared_work_cannot_touch_private_tables(loaded: Loaded) -> None:
    for table in PRIVATE.keys() - OPERATIONS:
        for statement in (
            f"SELECT 1 FROM signalmind.{table}",
            f"DELETE FROM signalmind.{table}",
        ):
            with pytest.raises(ProgrammingError, match="permission denied"):
                async with system_session(loaded.engine) as session:
                    await session.execute(text(statement))


async def test_a_workspace_can_read_shared_content_but_not_write_it(loaded: Loaded) -> None:
    for table in SHARED:
        async with workspace_session(loaded.engine, loaded.a) as session:
            assert await session.scalar(text(f"SELECT count(*) FROM signalmind.{table}")), table
        with pytest.raises(ProgrammingError, match="permission denied"):
            async with workspace_session(loaded.engine, loaded.a) as session:
                await session.execute(text(f"DELETE FROM signalmind.{table}"))


async def test_a_workspace_cannot_see_or_change_the_invites_or_claim_checks(
    loaded: Loaded,
) -> None:
    async with system_session(loaded.engine) as system:
        await invite(system, "someone@example.com")
    for statement in (
        "SELECT email FROM signalmind.invite",
        "INSERT INTO signalmind.invite (email) VALUES ('friend@example.com')",
        "DELETE FROM signalmind.invite",
        "SELECT signalmind.refuse_uninvited('{}')",
        "SELECT statement FROM signalmind.claim_check",
        "UPDATE signalmind.claim_check SET verdict = NULL",
        "DELETE FROM signalmind.claim_check",
    ):
        with pytest.raises(ProgrammingError, match="permission denied"):
            async with workspace_session(loaded.engine, loaded.a) as session:
                await session.execute(text(statement))


async def test_a_workspace_cannot_look_up_other_workspaces(loaded: Loaded) -> None:
    for call in (
        "all_workspace_ids()",
        "workspace_ids_of_user(gen_random_uuid())",
        "ensure_personal_workspace(gen_random_uuid(), 'x@example.com')",
    ):
        with pytest.raises(DBAPIError, match="permission denied"):
            async with workspace_session(loaded.engine, loaded.a) as session:
                await session.execute(text(f"SELECT signalmind.{call}"))


async def test_a_member_cannot_be_added_or_reassigned_from_inside(loaded: Loaded) -> None:
    async with workspace_session(loaded.engine, loaded.a) as session:
        workspace = await session.get_one(Workspace, loaded.a)
        workspace.name = "Renamed"
    with pytest.raises(ProgrammingError, match="permission denied"):
        async with workspace_session(loaded.engine, loaded.a) as session:
            session.add(Member(user_id=uuid.uuid4(), email="x@example.com", role="owner"))
    with pytest.raises(ProgrammingError, match="permission denied"):
        async with workspace_session(loaded.engine, loaded.a) as session:
            await session.execute(text("UPDATE signalmind.member SET user_id = gen_random_uuid()"))


async def test_a_source_nobody_has_reviewed_is_seen_only_by_its_subscribers(
    loaded: Loaded,
) -> None:
    async with system_session(loaded.engine) as system:
        source = Source(kind="feed", name="Private", url="https://example.com/feed?key=secret")
        system.add(source)
    async with workspace_session(loaded.engine, loaded.a) as session:
        member_id = await session.scalar(text("SELECT id FROM signalmind.member"))
        session.add(SourceSubscription(member_id=member_id, source_id=source.id))
    async with workspace_session(loaded.engine, loaded.a) as session:
        assert await session.get(Source, source.id)
    async with workspace_session(loaded.engine, loaded.b) as session:
        assert await session.get(Source, source.id) is None


async def test_every_table_has_row_level_security_and_neither_role_skips_it(
    loaded: Loaded,
) -> None:
    with psycopg.connect(str(loaded.database)) as connection:
        without = connection.execute(
            "SELECT relname FROM pg_class WHERE relnamespace = 'signalmind'::regnamespace"
            " AND relkind IN ('r', 'p') AND NOT relrowsecurity"
        ).fetchall()
        roles = connection.execute(
            "SELECT rolsuper, rolbypassrls, rolcanlogin FROM pg_roles WHERE rolname = ANY(%s)",
            [[WORKSPACE_ROLE, SYSTEM_ROLE]],
        ).fetchall()
    assert without == [("alembic_version",)]
    assert roles == [(False, False, False)] * 2
