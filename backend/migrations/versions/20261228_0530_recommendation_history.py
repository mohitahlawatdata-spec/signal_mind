"""recommendation history: each decision about a project match"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "8d2f4a6b10ce"
down_revision: str | None = "c93b5f20d7a1"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

WORKSPACE_ROLE = "signalmind_workspace"


def upgrade() -> None:
    op.create_table(
        "recommendation_change",
        sa.Column("recommendation_id", sa.Uuid(), nullable=False),
        sa.Column("member_id", sa.Uuid(), nullable=True),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column(
            "workspace_id",
            sa.Uuid(),
            server_default=sa.text("signalmind.current_workspace_id()"),
            nullable=False,
        ),
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "status IN ('new', 'seen', 'ignored', 'investigating', 'accepted')",
            name=op.f("ck_recommendation_change_status"),
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["signalmind.workspace.id"],
            name=op.f("fk_recommendation_change_workspace_id"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id", "recommendation_id"],
            ["signalmind.recommendation.workspace_id", "signalmind.recommendation.id"],
            name=op.f("fk_recommendation_change_workspace_id_recommendation_id"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id", "member_id"],
            ["signalmind.member.workspace_id", "signalmind.member.id"],
            name=op.f("fk_recommendation_change_workspace_id_member_id"),
            ondelete="SET NULL (member_id)",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_recommendation_change")),
        schema="signalmind",
    )
    op.create_index(
        op.f("ix_recommendation_change_workspace_id_recommendation_id"),
        "recommendation_change",
        ["workspace_id", "recommendation_id"],
        schema="signalmind",
    )
    op.execute("ALTER TABLE signalmind.recommendation_change ENABLE ROW LEVEL SECURITY")
    own = "workspace_id = signalmind.current_workspace_id()"
    op.execute(
        f"CREATE POLICY workspace_own ON signalmind.recommendation_change TO {WORKSPACE_ROLE}"
        f" USING ({own}) WITH CHECK ({own})"
    )
    op.execute(
        "GRANT SELECT, INSERT, UPDATE, DELETE ON signalmind.recommendation_change"
        f" TO {WORKSPACE_ROLE}"
    )


def downgrade() -> None:
    op.drop_table("recommendation_change", schema="signalmind")
