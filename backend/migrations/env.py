from alembic import context
from sqlalchemy import create_engine, text

from signalmind.db import APP_SCHEMA, sqlalchemy_url
from signalmind.settings import get_settings
from signalmind.tables import METADATA

if context.is_offline_mode():
    raise SystemExit("Offline migrations are not supported; run against a database.")

# Tests pass their own database; everything else uses DATABASE_URL.
database_url = context.config.attributes.get("database_url") or get_settings().database_url
engine = create_engine(sqlalchemy_url(database_url))

# Any fixed number: it names the lock.
MIGRATION_LOCK = 7_446_625

with engine.begin() as connection:
    # Behind a pooler this may be a used connection, left in one of the app's roles.
    connection.execute(text("RESET ROLE"))
    # The API and the worker deploy at the same time and both migrate. The second one waits
    # here until the first has finished, and then finds nothing to do.
    connection.execute(text("SELECT pg_advisory_xact_lock(:lock)"), {"lock": MIGRATION_LOCK})
    # Alembic's own version table lives in this schema, so it must exist first.
    connection.execute(text(f"CREATE SCHEMA IF NOT EXISTS {APP_SCHEMA}"))
    # The local login is also named `signalmind`, so PostgreSQL would treat our schema as the
    # default one, and Alembic would then not match it with the tables in the code.
    connection.execute(text("SET search_path TO public"))
    connection.dialect.default_schema_name = "public"
    context.configure(
        connection=connection,
        version_table_schema=APP_SCHEMA,
        # For `alembic revision --autogenerate`, which looks at our tables only.
        target_metadata=METADATA,
        include_schemas=True,
        include_name=lambda name, kind, _parents: kind != "schema" or name == APP_SCHEMA,
    )
    with context.begin_transaction():
        context.run_migrations()

engine.dispose()
