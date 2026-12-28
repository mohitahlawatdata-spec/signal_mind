"""worker health: let the API see when a worker last reported"""

from collections.abc import Sequence

from alembic import op

revision: str = "5c1d7e93ab20"
down_revision: str | None = "3b6e2a91c4d7"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # The app's roles cannot read the queue. This runs with the owner's rights and
    # gives away one number. It uses the database's clock, which also wrote the time.
    op.execute("""
        CREATE FUNCTION signalmind.seconds_since_worker_seen() RETURNS double precision
        LANGUAGE sql STABLE SECURITY DEFINER SET search_path = jobs, pg_temp
        AS $$ SELECT extract(epoch FROM now() - max(last_heartbeat)) FROM procrastinate_workers $$
    """)
    op.execute("REVOKE ALL ON FUNCTION signalmind.seconds_since_worker_seen() FROM PUBLIC")
    op.execute(
        "GRANT EXECUTE ON FUNCTION signalmind.seconds_since_worker_seen() TO signalmind_system"
    )


def downgrade() -> None:
    op.execute("DROP FUNCTION signalmind.seconds_since_worker_seen()")
