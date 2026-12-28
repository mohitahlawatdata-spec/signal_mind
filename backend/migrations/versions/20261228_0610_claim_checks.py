"""claim checks: random claims that a person compares with their quotes"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "c93b5f20d7a1"
down_revision: str | None = "a47e0d6c18f3"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

SYSTEM_ROLE = "signalmind_system"


def upgrade() -> None:
    op.create_table(
        "claim_check",
        sa.Column("sample", sa.Text(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("event_title", sa.Text(), nullable=False),
        sa.Column("statement", sa.Text(), nullable=False),
        sa.Column("uncertainty", sa.Text(), nullable=True),
        sa.Column("quotes", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("verdict", sa.Text(), nullable=True),
        sa.Column("checked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "verdict IN ('supported', 'not_supported', 'unsure')",
            name=op.f("ck_claim_check_verdict"),
        ),
        sa.CheckConstraint(
            "(verdict IS NULL) = (checked_at IS NULL)", name=op.f("ck_claim_check_checked")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_claim_check")),
        sa.UniqueConstraint("sample", "position", name=op.f("uq_claim_check_sample_position")),
        schema="signalmind",
    )
    # The workspace role gets nothing: these are our own checks, and only the reviewer sees them.
    op.execute("ALTER TABLE signalmind.claim_check ENABLE ROW LEVEL SECURITY")
    op.execute(f"GRANT SELECT, INSERT, UPDATE, DELETE ON signalmind.claim_check TO {SYSTEM_ROLE}")
    op.execute(
        f"CREATE POLICY system_all ON signalmind.claim_check TO {SYSTEM_ROLE}"
        " USING (true) WITH CHECK (true)"
    )


def downgrade() -> None:
    op.drop_table("claim_check", schema="signalmind")
