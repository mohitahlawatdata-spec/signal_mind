import procrastinate
import psycopg
from pydantic import PostgresDsn

from signalmind.tracing import trace_job

JOBS_SCHEMA = "jobs"

# Each module that has jobs defines a `procrastinate.Blueprint` in its own
# `tasks.py`. Add it here under the module's name to have the worker run it.
BLUEPRINTS: dict[str, procrastinate.Blueprint] = {}


async def _use_jobs_schema(connection: psycopg.AsyncConnection) -> None:
    await connection.execute(f"SET search_path TO {JOBS_SCHEMA}")
    await connection.commit()


def create_jobs_app(database_url: PostgresDsn) -> procrastinate.App:
    app = procrastinate.App(
        connector=procrastinate.PsycopgConnector(
            conninfo=str(database_url), configure=_use_jobs_schema
        ),
        worker_defaults={"worker_middleware": [trace_job]},
    )
    for namespace, blueprint in BLUEPRINTS.items():
        app.add_tasks_from(blueprint, namespace=namespace)
    return app
