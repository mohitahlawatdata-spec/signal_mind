"""The check of a restored backup notices what is missing or open."""

import psycopg
from pydantic import PostgresDsn
from sqlalchemy.ext.asyncio import AsyncEngine

from signalmind.restore_check import check
from signalmind.sample_data import load_sample_data

from .conftest import new_database


async def test_a_good_copy_has_no_problems_and_a_bad_one_has(
    engine: AsyncEngine, database: PostgresDsn
) -> None:
    await load_sample_data(engine)
    await engine.dispose()  # A database in use cannot be copied.
    with new_database((database.path or "").removeprefix("/")) as copy:
        rows, problems = check(str(copy), str(database))
        assert problems == []
        assert rows["signalmind.brief"][0] == 4

        with psycopg.connect(str(copy)) as connection:
            connection.execute("DELETE FROM signalmind.feedback")
            connection.execute("UPDATE signalmind.project SET name = 'Another'")
            connection.execute("ALTER TABLE signalmind.brief DISABLE ROW LEVEL SECURITY")
            connection.execute("UPDATE signalmind.alembic_version SET version_num = 'old'")
        _, problems = check(str(copy), str(database))
    found = "\n".join(problems)
    for part in (
        "feedback differs: 2 rows before, 0 now",
        "project differs",
        "brief has no row-level security",
        "signalmind_workspace can read brief",
        "migrations are at ('old',)",
    ):
        assert part in found
