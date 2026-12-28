import os
import uuid
from collections.abc import AsyncIterator, Iterator
from contextlib import contextmanager
from pathlib import Path

import psycopg
import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from opentelemetry import trace
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from psycopg import sql
from pydantic import PostgresDsn
from sqlalchemy.ext.asyncio import AsyncEngine

from signalmind.api import create_app
from signalmind.db import create_engine
from signalmind.settings import Settings

from .delivering import Post, open_post
from .signed_in import Site

# A server where the tests may create and drop their own databases. The default is
# the one from `docker compose up -d --wait db`.
SERVER_URL = os.environ.get(
    "TEST_DATABASE_URL", "postgresql://signalmind:signalmind@localhost:5432/signalmind"
)


def alembic_config(database_url: PostgresDsn) -> Config:
    config = Config(Path(__file__).parents[1] / "alembic.ini")
    config.attributes["database_url"] = database_url
    return config


@contextmanager
def new_database(template: str = "template1") -> Iterator[PostgresDsn]:
    """A new copy of the template, dropped afterwards."""
    name = f"signalmind_test_{uuid.uuid4().hex}"
    with psycopg.connect(SERVER_URL, autocommit=True, connect_timeout=5) as server:
        server.execute(
            sql.SQL("CREATE DATABASE {} TEMPLATE {}").format(
                sql.Identifier(name), sql.Identifier(template)
            )
        )
        try:
            yield PostgresDsn(str(SERVER_URL).rsplit("/", 1)[0] + f"/{name}")
        finally:
            server.execute(sql.SQL("DROP DATABASE {} WITH (FORCE)").format(sql.Identifier(name)))


@pytest.fixture
def empty_database() -> Iterator[PostgresDsn]:
    with new_database() as url:
        yield url


@pytest.fixture(scope="session")
def migrated() -> Iterator[str]:
    """The name of a migrated database to copy, so that each test need not run every migration."""
    with new_database() as url:
        command.upgrade(alembic_config(url), "head")
        yield (url.path or "").removeprefix("/")


@pytest.fixture
def database(migrated: str) -> Iterator[PostgresDsn]:
    """A new database with every migration applied."""
    with new_database(migrated) as url:
        yield url


@pytest.fixture
def settings(database: PostgresDsn) -> Settings:
    return Settings(database_url=database)


@pytest.fixture
async def engine(database: PostgresDsn) -> AsyncIterator[AsyncEngine]:
    """The app's own engine, with its roles, on a new migrated database."""
    engine = create_engine(database)
    yield engine
    await engine.dispose()


@pytest.fixture
def spans(monkeypatch: pytest.MonkeyPatch) -> Iterator[InMemorySpanExporter]:
    """Every finished span, kept in memory."""
    exporter = InMemorySpanExporter()
    provider = TracerProvider()
    provider.add_span_processor(SimpleSpanProcessor(exporter))
    monkeypatch.setattr(trace, "get_tracer", provider.get_tracer)
    monkeypatch.setattr(trace, "get_tracer_provider", lambda: provider)
    yield exporter
    provider.shutdown()


@pytest.fixture
def site(settings: Settings) -> Iterator[Site]:
    """The API with a stand-in sign-in service."""
    app = create_app(settings)
    with TestClient(app) as client:
        yield Site(app, client, settings)


@pytest.fixture
async def post(
    engine: AsyncEngine, database: PostgresDsn, monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[Post]:
    """The delivery jobs with a stand-in Resend. Review is on, as in the pilot."""
    async with open_post(engine, database, monkeypatch) as post:
        yield post


@pytest.fixture
async def unreviewed(
    engine: AsyncEngine, database: PostgresDsn, monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[Post]:
    """The same without review, so that briefs go out by themselves."""
    async with open_post(engine, database, monkeypatch, review_briefs=False) as post:
        yield post
