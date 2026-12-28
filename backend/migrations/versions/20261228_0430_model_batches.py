"""model batches: calls recorded before they finish, and which batch each belongs to"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "5c2f7d90ab16"
down_revision: str | None = "7a4d2c90e815"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

OUTCOMES = "'ok', 'refused', 'bad_format', 'cut_off', 'timed_out', 'failed'"


def set_outcomes(outcomes: str) -> None:
    name = op.f("ck_usage_record_outcome")
    op.drop_constraint(name, "usage_record", schema="signalmind")
    op.create_check_constraint(
        name, "usage_record", f"outcome IN ({outcomes})", schema="signalmind"
    )


def upgrade() -> None:
    set_outcomes(f"'pending', {OUTCOMES}")
    op.add_column("usage_record", sa.Column("batch_id", sa.Text()), schema="signalmind")
    op.add_column("usage_record", sa.Column("batch_key", sa.Text()), schema="signalmind")
    op.create_index(
        op.f("ix_usage_record_batch_id"), "usage_record", ["batch_id"], schema="signalmind"
    )


def downgrade() -> None:
    op.drop_index(op.f("ix_usage_record_batch_id"), "usage_record", schema="signalmind")
    op.drop_column("usage_record", "batch_key", schema="signalmind")
    op.drop_column("usage_record", "batch_id", schema="signalmind")
    op.execute("UPDATE signalmind.usage_record SET outcome = 'failed' WHERE outcome = 'pending'")
    set_outcomes(OUTCOMES)
