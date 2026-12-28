"""Check a database that was just restored from a backup. It changes nothing.

    DATABASE_URL=<the restored database> python -m signalmind.restore_check
    DATABASE_URL=<the restored database> python -m signalmind.restore_check <the original>

It compares the structure with this version of the code, and proves that the app's roles are still
kept out of private data. It prints how many rows each table has. With the
original's address it also compares the rows. docs/restore.md has the whole drill.
"""

import sys
from collections.abc import Iterator
from pathlib import Path

import psycopg
from alembic.config import Config
from alembic.script import ScriptDirectory
from psycopg import sql

from signalmind.db import APP_SCHEMA, SYSTEM_ROLE, WORKSPACE_ROLE
from signalmind.jobs.app import JOBS_SCHEMA
from signalmind.privacy.export import private_tables
from signalmind.settings import get_settings
from signalmind.tables import METADATA

_ALEMBIC = Path(__file__).parents[2] / "alembic.ini"
Rows = dict[str, tuple[int, str]]


def newest_migration() -> str | None:
    return ScriptDirectory.from_config(Config(_ALEMBIC)).get_current_head()


def count_rows(connection: psycopg.Connection) -> Rows:
    """For each table, how many rows it has and a fingerprint of all of them."""
    names = [(APP_SCHEMA, table.name) for table in METADATA.sorted_tables]
    names.append((JOBS_SCHEMA, "procrastinate_jobs"))
    if _exists(connection, "auth.users"):
        names.append(("auth", "users"))
    found: Rows = {}
    for schema, name in names:
        for count, fingerprint in connection.execute(
            sql.SQL(
                "SELECT count(*), coalesce(md5(string_agg(md5(t::text), '' ORDER BY md5(t::text))),"
                " '') FROM {} t"
            ).format(sql.Identifier(schema, name))
        ):
            found[f"{schema}.{name}"] = (count, fingerprint)
    return found


def find_problems(connection: psycopg.Connection) -> Iterator[str]:
    version = connection.execute("SELECT version_num FROM signalmind.alembic_version").fetchone()
    if version != (newest_migration(),):
        yield f"The migrations are at {version}, and this code expects {newest_migration()}."
    for (table,) in connection.execute(
        "SELECT relname FROM pg_class WHERE relnamespace = 'signalmind'::regnamespace"
        " AND relkind = 'r' AND NOT relrowsecurity AND relname <> 'alembic_version'"
    ).fetchall():
        yield f"{table} has no row-level security."
    # Neither role may see a private row without choosing a workspace first.
    for role in (WORKSPACE_ROLE, SYSTEM_ROLE):
        for table in (one.name for one in private_tables()):
            try:
                with connection.transaction(force_rollback=True):
                    connection.execute(sql.SQL("SET LOCAL ROLE {}").format(sql.Identifier(role)))
                    seen = connection.execute(
                        sql.SQL("SELECT EXISTS (SELECT FROM {})").format(
                            sql.Identifier(APP_SCHEMA, table)
                        )
                    ).fetchone()
            except psycopg.errors.InsufficientPrivilege:
                continue
            operations = role == SYSTEM_ROLE and table in ("job_run", "usage_record")
            if seen == (True,) and not operations:
                yield f"{role} can read {table} without a workspace."
    if _exists(connection, "auth.users"):
        lost = connection.execute(
            "SELECT count(*) FROM signalmind.member"
            " WHERE user_id NOT IN (SELECT id FROM auth.users)"
            " AND email NOT LIKE '%@example.com'"  # Sample people never sign in.
        ).fetchone()
        if lost and lost[0]:
            yield f"{lost[0]} members have no sign-in record."


def _exists(connection: psycopg.Connection, table: str) -> bool:
    return connection.execute("SELECT to_regclass(%s) IS NOT NULL", [table]).fetchone() == (True,)


def check(restored: str, original: str | None = None) -> tuple[Rows, list[str]]:
    with psycopg.connect(restored) as connection:
        rows, problems = count_rows(connection), list(find_problems(connection))
    if original:
        with psycopg.connect(original) as connection:
            before = count_rows(connection)
        problems += [
            f"{table} differs: {before.get(table, (0,))[0]} rows before, {rows[table][0]} now."
            for table in rows
            if rows[table] != before.get(table)
        ]
    return rows, problems


def main() -> None:
    original = sys.argv[1] if len(sys.argv) > 1 else None
    rows, problems = check(str(get_settings().database_url), original)
    for table, (count, _) in rows.items():
        sys.stdout.write(f"{count:>9}  {table}\n")
    if problems:
        sys.exit("\n".join(["", "Problems:", *problems]))
    sys.stdout.write("\nNo problems found.\n")


if __name__ == "__main__":
    main()
