"""The worker process."""

from signalmind.db import create_engine
from signalmind.jobs.app import create_jobs_app
from signalmind.jobs.runs import WorkerResources
from signalmind.settings import Settings

# Jobs that run at once, so that one slow job does not hold up the rest. Each uses one
# database connection at a time, on top of the queue's own. `events:make_events` uses up to six.
CONCURRENCY = 5

# After this long without a sign of life a worker counts as dead, and its jobs are put back.
STALLED_SECONDS = 120

# Hosts usually kill a process 30 seconds after asking it to stop.
SHUTDOWN_SECONDS = 20


async def run_worker(settings: Settings, *, wait: bool = True) -> None:
    """Run jobs until stopped or, if `wait` is false, until none is ready to run."""
    engine = create_engine(settings.database_url)
    app = create_jobs_app(settings.database_url)
    try:
        async with app.open_async():
            await app.run_worker_async(
                concurrency=CONCURRENCY,
                wait=wait,
                install_signal_handlers=wait,
                shutdown_graceful_timeout=SHUTDOWN_SECONDS,
                stalled_worker_timeout=STALLED_SECONDS,
                delete_jobs="successful",  # `job_run` keeps the history
                additional_context={"resources": WorkerResources(settings, engine)},
            )
    finally:
        await engine.dispose()
