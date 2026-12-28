"""visits: the days on which a member opened something, to see whether people come back"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "e2b9406fd17c"
down_revision: str | None = "5c1d7e93ab20"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "visit",
        sa.Column("member_id", sa.Uuid(), nullable=False),
        sa.Column("day", sa.Date(), nullable=False),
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
        sa.ForeignKeyConstraint(
            ["workspace_id", "member_id"],
            ["signalmind.member.workspace_id", "signalmind.member.id"],
            name=op.f("fk_visit_workspace_id_member_id"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["signalmind.workspace.id"],
            name=op.f("fk_visit_workspace_id"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_visit")),
        sa.UniqueConstraint(
            "workspace_id", "member_id", "day", name=op.f("uq_visit_workspace_id_member_id_day")
        ),
        schema="signalmind",
    )
    op.execute("ALTER TABLE signalmind.visit ENABLE ROW LEVEL SECURITY")
    op.execute("GRANT SELECT, INSERT, UPDATE, DELETE ON signalmind.visit TO signalmind_workspace")
    op.execute("""
        CREATE POLICY workspace_own ON signalmind.visit TO signalmind_workspace
        USING (workspace_id = signalmind.current_workspace_id())
        WITH CHECK (workspace_id = signalmind.current_workspace_id())
    """)


def downgrade() -> None:
    op.drop_table("visit", schema="signalmind")
