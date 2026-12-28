import logging
import time
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware

from signalmind.accounts import (
    TokenVerifier,
    account_router,
    projects_router,
    published_keys,
)
from signalmind.api import health
from signalmind.api.limits import BodyLimit
from signalmind.briefs import links_router
from signalmind.briefs import router as briefs_router
from signalmind.db import create_engine
from signalmind.delivery import email_router, review_router
from signalmind.privacy import privacy_router
from signalmind.quality import quality_router
from signalmind.settings import Settings

logger = logging.getLogger(__name__)


def create_app(settings: Settings) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        app.state.engine = create_engine(settings.database_url)
        yield
        await app.state.engine.dispose()

    app = FastAPI(title="SignalMind API", lifespan=lifespan)
    app.state.settings = settings
    auth_url = settings.auth_url.rstrip("/")
    app.state.token_verifier = TokenVerifier(
        issuer=auth_url,
        fetch_keys=published_keys(settings.auth_keys_url or f"{auth_url}/.well-known/jwks.json"),
    )
    app.state.version = settings.render_git_commit
    app.add_middleware(BodyLimit)
    app.middleware("http")(log_request)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[settings.web_origin],
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # Each module that serves HTTP exports a router; include it here.
    app.include_router(health.router)
    app.include_router(account_router)
    app.include_router(privacy_router)
    app.include_router(projects_router)
    app.include_router(review_router)
    app.include_router(email_router)
    app.include_router(quality_router)
    app.include_router(briefs_router)
    app.include_router(links_router)
    return app


async def log_request(
    request: Request, call_next: Callable[[Request], Awaitable[Response]]
) -> Response:
    """Log each request without its query string, which can hold private values."""
    started = time.perf_counter()
    status = 500
    try:
        response = await call_next(request)
        status = response.status_code
        return response
    finally:
        # The hosting service asks this every few seconds, which would bury the rest.
        level = logging.DEBUG if request.url.path == health.LIVE_PATH else logging.INFO
        logger.log(
            level,
            "request",
            extra={
                "method": request.method,
                "path": request.url.path,
                "status": status,
                "duration_ms": round((time.perf_counter() - started) * 1000, 1),
            },
        )
