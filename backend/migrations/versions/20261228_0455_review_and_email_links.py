"""review and email links: approval of a brief, and the secret in the links of an email"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "7a4d2c90e815"
down_revision: str | None = "5c1e7f03ba96"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def set_brief_statuses(*statuses: str) -> None:
    op.drop_constraint(op.f("ck_brief_status"), "brief", schema="signalmind", type_="check")
    values = ", ".join(f"'{status}'" for status in statuses)
    op.create_check_constraint(
        op.f("ck_brief_status"), "brief", f"status IN ({values})", schema="signalmind"
    )


def upgrade() -> None:
    set_brief_statuses("draft", "in_review", "ready", "expired", "skipped")
    op.add_column(
        "brief",
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        schema="signalmind",
    )
    op.add_column(
        "brief", sa.Column("reviewer_told", sa.Text(), nullable=True), schema="signalmind"
    )
    op.add_column(
        "delivery",
        sa.Column(
            "link_secret",
            sa.Text(),
            server_default=sa.text(
                "replace(gen_random_uuid()::text || gen_random_uuid()::text, '-', '')"
            ),
            nullable=False,
        ),
        schema="signalmind",
    )


def downgrade() -> None:
    op.drop_column("delivery", "link_secret", schema="signalmind")
    op.drop_column("brief", "reviewer_told", schema="signalmind")
    op.drop_column("brief", "approved_at", schema="signalmind")
    op.execute("UPDATE signalmind.brief SET status = 'expired' WHERE status = 'skipped'")
    set_brief_statuses("draft", "in_review", "ready", "expired")
