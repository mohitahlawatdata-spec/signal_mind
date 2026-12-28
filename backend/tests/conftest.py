import os
import uuid
from collections.abc import Iterator
from pathlib import Path

import psycopg
import pytest
from alembic import command
from alembic.config import Config
from psycopg import sql
from pydantic import PostgresDsn

from signalmind.settings import Settings

# A server where the tests may create and drop their own databases. The default is
# the one from `docker compose up -d --wait db`.
SERVER_URL = os.environ.get(
    "TEST_DATABASE_URL", "postgresql://signalmind:signalmind@localhost:5432/signalmind"
)


def alembic_config(database_url: PostgresDsn) -> Config:
    config = Config(Path(__file__).parents[1] / "alembic.ini")
    config.attributes["database_url"] = database_url
    return config


@pytest.fixture
def empty_database() -> Iterator[PostgresDsn]:
    """A new, empty database that is dropped afterwards."""
    name = f"signalmind_test_{uuid.uuid4().hex}"
    with psycopg.connect(SERVER_URL, autocommit=True, connect_timeout=5) as server:
        server.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
        try:
            yield PostgresDsn(str(SERVER_URL).rsplit("/", 1)[0] + f"/{name}")
        finally:
            server.execute(sql.SQL("DROP DATABASE {} WITH (FORCE)").format(sql.Identifier(name)))


@pytest.fixture
def database(empty_database: PostgresDsn) -> PostgresDsn:
    """A new database with every migration applied."""
    command.upgrade(alembic_config(empty_database), "head")
    return empty_database


@pytest.fixture
def settings(database: PostgresDsn) -> Settings:
    return Settings(database_url=database)
