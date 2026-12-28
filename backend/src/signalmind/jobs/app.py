import procrastinate
import psycopg
from pydantic import PostgresDsn

JOBS_SCHEMA = "jobs"

# Each module that has jobs defines a `procrastinate.Blueprint` in its own
# `tasks.py`. Add it here under the module's name to have the worker run it.
BLUEPRINTS: dict[str, procrastinate.Blueprint] = {}


async def _use_jobs_schema(connection: psycopg.AsyncConnection) -> None:
    # Behind a pooler this may be a used connection, left in one of the app's roles.
    await connection.execute("RESET ROLE")
    await connection.execute(f"SET search_path TO {JOBS_SCHEMA}")
    await connection.commit()


def create_jobs_app(database_url: PostgresDsn) -> procrastinate.App:
    app = procrastinate.App(
        connector=procrastinate.PsycopgConnector(
            conninfo=str(database_url),
            configure=_use_jobs_schema,
            # Few, because the staging database allows 15 connections in all. See `create_engine`.
            min_size=1,
            max_size=3,
            kwargs={"prepare_threshold": None},
        )
    )
    for namespace, blueprint in BLUEPRINTS.items():
        app.add_tasks_from(blueprint, namespace=namespace)
    return app
