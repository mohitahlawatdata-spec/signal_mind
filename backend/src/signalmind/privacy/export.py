"""Everything we store about a person, as one JSON document."""

from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from sqlalchemy import Table, select
from sqlalchemy.ext.asyncio import AsyncEngine

from signalmind.db import WorkspaceSession, workspace_session
from signalmind.events import Event
from signalmind.sources import Source
from signalmind.tables import METADATA

# Whoever has this can use the links of an old email. It is a key, not something about a person.
NOT_EXPORTED = {("delivery", "link_secret")}

ABOUT = (
    "Everything SignalMind stores in your own workspace. Your briefs and ratings refer to news"
    " that is shared by all readers; the titles of those are under 'events', and the sources you"
    " follow are under 'sources'. The sign-in service also keeps your email address and the times"
    " you signed in, and the email service keeps sent emails for up to 30 days."
)


def private_tables() -> list[Table]:
    return [
        table
        for table in METADATA.sorted_tables
        if table.name == "workspace" or "workspace_id" in table.columns
    ]


async def export_account(engine: AsyncEngine, workspace_id: UUID) -> dict[str, Any]:
    async with workspace_session(engine, workspace_id) as session:
        # Row-level security limits each of these to the one workspace.
        tables = {table.name: await _rows(session, table) for table in private_tables()}
        event_ids = _ids(tables, "event_id")
        source_ids = _ids(tables, "source_id")
        events = await session.execute(
            select(Event.id, Event.title, Event.happened_at)
            .where(Event.id.in_(event_ids))
            .order_by(Event.happened_at, Event.id)
        )
        sources = await session.execute(
            select(Source.id, Source.kind, Source.name, Source.url)
            .where(Source.id.in_(source_ids))
            .order_by(Source.name, Source.id)
        )
        return {
            "about": ABOUT,
            "exported_at": datetime.now(UTC),
            "tables": tables,
            "events": [row._asdict() for row in events],
            "sources": [row._asdict() for row in sources],
        }


async def _rows(session: WorkspaceSession, table: Table) -> list[dict[str, Any]]:
    columns = [column for column in table.columns if (table.name, column.name) not in NOT_EXPORTED]
    rows = await session.execute(select(*columns).order_by(table.c.created_at, table.c.id))
    return [dict(row) for row in rows.mappings()]


def _ids(tables: dict[str, list[dict[str, Any]]], column: str) -> set[UUID]:
    return {row[column] for rows in tables.values() for row in rows if row.get(column)}
