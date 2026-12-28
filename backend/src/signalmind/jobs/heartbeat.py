"""Whether a worker is running and keeping up, for the health report."""

from datetime import timedelta

from sqlalchemy import func, select

from signalmind.db import APP_SCHEMA, SystemSession

# A worker reports every 10 seconds, and removes itself when it stops normally.
_SILENT_AFTER_SECONDS = 60


async def is_worker_running(session: SystemSession) -> bool:
    seconds: float | None = (
        await session.execute(select(getattr(func, APP_SCHEMA).seconds_since_worker_seen()))
    ).scalar_one()
    return seconds is not None and seconds < _SILENT_AFTER_SECONDS


async def queue_delay(session: SystemSession) -> timedelta:
    """How long the job that has waited longest could have been running already."""
    seconds: float = (
        await session.execute(select(getattr(func, APP_SCHEMA).queue_delay_seconds()))
    ).scalar_one()
    return timedelta(seconds=seconds)
