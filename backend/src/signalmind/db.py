"""Database access through SQLAlchemy."""

from pydantic import PostgresDsn
from sqlalchemy.engine import URL, make_url
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

# Application tables live in this schema and queue tables in `jobs`. Nothing goes
# in `public`, which Supabase can expose to browsers.
APP_SCHEMA = "signalmind"


def sqlalchemy_url(database_url: PostgresDsn) -> URL:
    """The same address, with the driver named the way SQLAlchemy needs."""
    return make_url(str(database_url)).set(drivername="postgresql+psycopg")


def create_engine(database_url: PostgresDsn) -> AsyncEngine:
    return create_async_engine(
        sqlalchemy_url(database_url),
        pool_pre_ping=True,
        connect_args={"connect_timeout": 5},
    )
