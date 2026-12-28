"""Database access through SQLAlchemy, and the boundary between workspaces.

There are two ways in, and each runs as a database role with only the rights it needs:

- `workspace_session` sees the private rows of one workspace, and can read shared content.
- `system_session` writes shared content and operations records, and cannot read private tables.

PostgreSQL enforces both with row-level security, so a query that forgets its workspace
filter still returns only that workspace's rows. A connection opened any other way starts
as the workspace role with no workspace chosen, and sees no private rows.
"""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import datetime
from importlib import import_module
from typing import Any, get_args
from uuid import UUID

from pydantic import PostgresDsn
from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    MetaData,
    Text,
    event,
    func,
    text,
)
from sqlalchemy.engine import URL, make_url
from sqlalchemy.engine.interfaces import DBAPIConnection
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, create_async_engine
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

# Application tables live in this schema and queue tables in `jobs`. Nothing goes
# in `public`, which Supabase can expose to browsers.
APP_SCHEMA = "signalmind"

# Created by the data model migration. Neither can log in; connections switch to them.
WORKSPACE_ROLE = "signalmind_workspace"
SYSTEM_ROLE = "signalmind_system"


def sqlalchemy_url(database_url: PostgresDsn) -> URL:
    """The same address, with the driver named the way SQLAlchemy needs."""
    return make_url(str(database_url)).set(drivername="postgresql+psycopg")


def create_engine(database_url: PostgresDsn) -> AsyncEngine:
    # A row that refers to a table in a module nobody imported could not be written.
    import_module("signalmind.tables")
    engine = create_async_engine(
        sqlalchemy_url(database_url),
        pool_pre_ping=True,
        # The staging database allows 15 connections in all, and a deploy runs the old and new
        # versions side by side. An idle API and worker keep at most 2 + (2 + 3) between them.
        pool_size=2,
        max_overflow=3,
        connect_args={
            "connect_timeout": 5,
            # A pooler can hand over a connection on which the same statement names are taken.
            "prepare_threshold": None,
        },
        # Errors would otherwise carry source text and private values into the logs.
        hide_parameters=True,
    )
    event.listen(engine.sync_engine, "connect", _start_with_least_rights)
    return engine


def _start_with_least_rights(connection: DBAPIConnection, _record: object) -> None:
    # The login role skips row-level security: it owns the tables, and on Supabase it
    # also has BYPASSRLS. So no connection is handed out while still using it.
    cursor = connection.cursor()
    cursor.execute(f"SET ROLE {WORKSPACE_ROLE}")
    cursor.close()
    connection.commit()


class WorkspaceSession(AsyncSession):
    """A transaction limited to one workspace. Get one from `workspace_session`."""

    workspace_id: UUID


class SystemSession(AsyncSession):
    """A transaction with no access to private tables. Get one from `system_session`."""


@asynccontextmanager
async def workspace_session(
    engine: AsyncEngine, workspace_id: UUID
) -> AsyncIterator[WorkspaceSession]:
    """One transaction in one workspace. It commits at the end, or rolls back on an error."""
    async with WorkspaceSession(engine, expire_on_commit=False) as session, session.begin():
        session.workspace_id = workspace_id
        # `true` ends the setting with the transaction, so a pooled connection never
        # carries one workspace over to the next request.
        await session.execute(
            text("SELECT set_config('signalmind.workspace_id', :id, true)"),
            {"id": str(workspace_id)},
        )
        yield session


@asynccontextmanager
async def system_session(engine: AsyncEngine) -> AsyncIterator[SystemSession]:
    """One transaction on shared data. It commits at the end, or rolls back on an error."""
    async with SystemSession(engine, expire_on_commit=False) as session, session.begin():
        await session.execute(text(f"SET LOCAL ROLE {SYSTEM_ROLE}"))
        yield session


class Base(DeclarativeBase):
    """Every table. Adding one also needs a migration, with row-level security."""

    metadata = MetaData(
        schema=APP_SCHEMA,
        naming_convention={
            "pk": "pk_%(table_name)s",
            "fk": "fk_%(table_name)s_%(column_0_N_name)s",
            "uq": "uq_%(table_name)s_%(column_0_N_name)s",
            "ix": "ix_%(table_name)s_%(column_0_N_name)s",
            "ck": "ck_%(table_name)s_%(constraint_name)s",
        },
    )
    type_annotation_map = {str: Text, datetime: DateTime(timezone=True)}  # noqa: RUF012


class Record(Base):
    """What every table with its own ID has."""

    __abstract__ = True

    id: Mapped[UUID] = mapped_column(primary_key=True, server_default=func.gen_random_uuid())
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())


class PrivateRecord(Record):
    """A row that belongs to one workspace and is deleted with it."""

    __abstract__ = True

    workspace_id: Mapped[UUID] = mapped_column(
        ForeignKey("workspace.id", ondelete="CASCADE"),
        # Filled in from the session, so callers need not pass it.
        server_default=text(f"{APP_SCHEMA}.current_workspace_id()"),
    )


def same_workspace(column: str, table: str, *, on_delete: str = "CASCADE") -> ForeignKeyConstraint:
    """A reference to another private table that cannot point into another workspace.

    PostgreSQL checks references without row-level security, so a plain foreign key would
    accept another workspace's ID.
    """
    return ForeignKeyConstraint(
        ["workspace_id", column], [f"{table}.workspace_id", f"{table}.id"], ondelete=on_delete
    )


def one_of(column: str, choices: Any) -> CheckConstraint:
    """Limit a text column to the values of a `Literal`."""
    values = ", ".join(f"'{value}'" for value in get_args(choices))
    return CheckConstraint(f"{column} IN ({values})", name=column)
