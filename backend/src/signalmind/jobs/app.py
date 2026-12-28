from copy import deepcopy
from importlib import import_module

import procrastinate
import psycopg
from pydantic import PostgresDsn

from signalmind.tracing import trace_job

JOBS_SCHEMA = "jobs"

# The modules that have jobs. Each has a `tasks.py` with a `procrastinate.Blueprint` named
# `blueprint`, and its jobs are named `<module>:<task>`. They are imported only when the app is
# made, because they import this package themselves.
MODULES_WITH_JOBS = ("jobs", "sources", "events", "delivery", "alarms")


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
        ),
        worker_defaults={"worker_middleware": [trace_job]},
    )
    for module in MODULES_WITH_JOBS:
        blueprint = import_module(f"signalmind.{module}.tasks").blueprint
        # A copy, because adding a blueprint renames its tasks, and there can be several apps.
        app.add_tasks_from(deepcopy(blueprint), namespace=module)
    return app
