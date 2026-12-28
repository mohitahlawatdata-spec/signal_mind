import psycopg
from alembic import command
from alembic.script import ScriptDirectory
from pydantic import PostgresDsn

from .conftest import alembic_config


def schemas_with_tables(database_url: PostgresDsn) -> set[str]:
    with psycopg.connect(str(database_url)) as connection:
        rows = connection.execute(
            "SELECT DISTINCT schemaname FROM pg_tables"
            " WHERE schemaname NOT IN ('pg_catalog', 'information_schema')"
        ).fetchall()
    return {row[0] for row in rows}


def test_migrations_run_up_down_and_up_again(empty_database: PostgresDsn) -> None:
    config = alembic_config(empty_database)

    command.upgrade(config, "head")
    # Nothing in `public`: Supabase can expose that schema to browsers.
    assert schemas_with_tables(empty_database) == {"signalmind", "jobs"}

    command.downgrade(config, "base")
    assert schemas_with_tables(empty_database) == {"signalmind"}  # Alembic's version table

    command.upgrade(config, "head")


def test_migrations_form_one_line(empty_database: PostgresDsn) -> None:
    """Two pull requests can each add a migration to the same parent. The second to
    merge must point its `down_revision` at the first."""
    script = ScriptDirectory.from_config(alembic_config(empty_database))
    assert len(script.get_heads()) == 1


def test_the_tables_in_the_code_match_the_migrations(database: PostgresDsn) -> None:
    command.check(alembic_config(database))
