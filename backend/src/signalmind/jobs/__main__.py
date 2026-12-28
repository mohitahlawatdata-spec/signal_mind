"""Run the worker, or look after the dead-job list.

python -m signalmind.jobs             run the worker
python -m signalmind.jobs dead        list jobs that failed for good
python -m signalmind.jobs retry 42    try one of them again
"""

import argparse
import asyncio
import sys

from signalmind.alerts import configure_alerts
from signalmind.db import create_engine, system_session
from signalmind.jobs import create_jobs_app, list_dead_jobs, retry_dead_job, run_worker
from signalmind.logs import configure_logging
from signalmind.settings import Settings, get_settings
from signalmind.sources import add_starter_sources
from signalmind.tracing import configure_tracing


async def work(settings: Settings) -> None:
    configure_logging(settings.log_level)
    configure_alerts(settings)
    configure_tracing("signalmind-worker", settings.otel_exporter_otlp_endpoint)
    engine = create_engine(settings.database_url)
    try:
        await add_starter_sources(engine)
    finally:
        await engine.dispose()
    await run_worker(settings)


async def show_dead(settings: Settings) -> None:
    engine = create_engine(settings.database_url)
    app = create_jobs_app(settings.database_url)
    try:
        async with app.open_async(), system_session(engine) as session:
            jobs = await list_dead_jobs(app, session)
    finally:
        await engine.dispose()
    for job in jobs:
        when = f"{job.failed_at:%Y-%m-%d %H:%M} UTC" if job.failed_at else "unknown time"
        sys.stdout.write(f"{job.id}  {when}  {job.task}  {job.arguments}  {job.reason}\n")
    sys.stdout.write(f"{len(jobs)} dead jobs\n")


async def retry(settings: Settings, job_id: int) -> None:
    app = create_jobs_app(settings.database_url)
    async with app.open_async():
        if not await retry_dead_job(app, job_id):
            sys.exit("That job is not dead, or the same work is already waiting.")
    sys.stdout.write("It is back in the queue.\n")


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m signalmind.jobs")
    commands = parser.add_subparsers(dest="command")
    commands.add_parser("dead", help="list jobs that failed for good")
    commands.add_parser("retry", help="try a dead job again").add_argument("job_id", type=int)
    arguments = parser.parse_args()

    settings = get_settings()
    if arguments.command == "dead":
        asyncio.run(show_dead(settings))
    elif arguments.command == "retry":
        asyncio.run(retry(settings, arguments.job_id))
    else:
        asyncio.run(work(settings))


if __name__ == "__main__":
    main()
