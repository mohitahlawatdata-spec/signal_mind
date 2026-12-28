from alembic import context
from sqlalchemy import create_engine, text

from signalmind.db import APP_SCHEMA, sqlalchemy_url
from signalmind.settings import get_settings

if context.is_offline_mode():
    raise SystemExit("Offline migrations are not supported; run against a database.")

# Tests pass their own database; everything else uses DATABASE_URL.
database_url = context.config.attributes.get("database_url") or get_settings().database_url
engine = create_engine(sqlalchemy_url(database_url))

with engine.begin() as connection:
    # Alembic's own version table lives in this schema, so it must exist first.
    connection.execute(text(f"CREATE SCHEMA IF NOT EXISTS {APP_SCHEMA}"))
    context.configure(connection=connection, version_table_schema=APP_SCHEMA)
    with context.begin_transaction():
        context.run_migrations()

engine.dispose()
