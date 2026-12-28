import logging
from datetime import timedelta
from typing import Literal

from fastapi import APIRouter, Request, Response
from pydantic import BaseModel
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncEngine

from signalmind.db import system_session
from signalmind.jobs import is_worker_running, queue_delay

logger = logging.getLogger(__name__)
router = APIRouter()

LIVE_PATH = "/health/live"
# Jobs normally start within seconds, and a brief should arrive within 30 minutes.
LATE_AFTER = timedelta(minutes=15)


class Health(BaseModel):
    status: Literal["ok", "error"]
    database: Literal["ok", "unreachable"]
    worker: Literal["ok", "stopped", "unknown"]
    # "late" if a job that could run has waited too long. A stopped worker makes it late too.
    queue: Literal["ok", "late", "unknown"]
    # The commit that is running, or null outside the hosting service.
    version: str | None


@router.get("/health", responses={503: {"model": Health}})
async def health(request: Request, response: Response) -> Health:
    """Whether the whole product works. The uptime check watches this."""
    engine: AsyncEngine = request.app.state.engine
    version: str | None = request.app.state.version
    try:
        async with system_session(engine) as session:
            worker_running = await is_worker_running(session)
            delay = await queue_delay(session)
    except SQLAlchemyError as error:
        logger.error("database unreachable", extra={"error": type(error).__name__})
        response.status_code = 503
        return Health(
            status="error",
            database="unreachable",
            worker="unknown",
            queue="unknown",
            version=version,
        )
    late = delay > LATE_AFTER
    # Warnings, because the uptime check raises the alert.
    if not worker_running:
        logger.warning("no worker is running")
    if late:
        logger.warning("the queue is late", extra={"delay_minutes": delay // timedelta(minutes=1)})
    healthy = worker_running and not late
    if not healthy:
        response.status_code = 503
    return Health(
        status="ok" if healthy else "error",
        database="ok",
        worker="ok" if worker_running else "stopped",
        queue="late" if late else "ok",
        version=version,
    )


@router.get(LIVE_PATH)
async def live() -> dict[str, str]:
    """Whether this process answers. The hosting service restarts the API if it does not."""
    return {"status": "ok"}
