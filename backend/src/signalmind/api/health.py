import logging
from typing import Literal

from fastapi import APIRouter, Request, Response
from pydantic import BaseModel
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncEngine

from signalmind.db import system_session
from signalmind.jobs import is_worker_running

logger = logging.getLogger(__name__)
router = APIRouter()

LIVE_PATH = "/health/live"


class Health(BaseModel):
    status: Literal["ok", "error"]
    database: Literal["ok", "unreachable"]
    worker: Literal["ok", "stopped", "unknown"]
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
    except SQLAlchemyError as error:
        logger.error("database unreachable", extra={"error": type(error).__name__})
        response.status_code = 503
        return Health(status="error", database="unreachable", worker="unknown", version=version)
    if not worker_running:
        # A warning, because the uptime check raises the alert.
        logger.warning("no worker is running")
        response.status_code = 503
        return Health(status="error", database="ok", worker="stopped", version=version)
    return Health(status="ok", database="ok", worker="ok", version=version)


@router.get(LIVE_PATH)
async def live() -> dict[str, str]:
    """Whether this process answers. The hosting service restarts the API if it does not."""
    return {"status": "ok"}
