"""stories: how items become events, and a check that every quote is in its source"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "a47e0d6c18f3"
down_revision: str | None = "5c2f7d90ab16"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

WORKSPACE_ROLE = "signalmind_workspace"
SYSTEM_ROLE = "signalmind_system"

# The code checks quotes too. This holds for any code that comes later. It looks only when a quote
# is written, since a source's stored text may have to be emptied after a time.
QUOTE_IS_IN_SOURCE = """
    CREATE FUNCTION signalmind.quote_is_in_source() RETURNS trigger
    LANGUAGE plpgsql SET search_path = '' AS $$
    BEGIN
        IF NOT EXISTS (
            SELECT FROM signalmind.item_version v
            WHERE v.id = NEW.item_version_id
            AND (strpos(v.title, NEW.quote) > 0 OR strpos(v.body, NEW.quote) > 0)
        ) THEN
            RAISE EXCEPTION 'The quote is not in the item version it cites'
                USING ERRCODE = 'check_violation';
        END IF;
        RETURN NEW;
    END
    $$
"""


def upgrade() -> None:
    op.add_column("event", sa.Column("evidence_limits", sa.Text()), schema="signalmind")
    op.create_table(
        "story",
        sa.Column(
            "read_fingerprints",
            postgresql.ARRAY(sa.Text()),
            server_default=sa.text("'{}'"),
            nullable=False,
        ),
        sa.Column("outcome", sa.Text(), nullable=True),
        sa.Column("tries", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "outcome IN ('written', 'no_claims', 'no_answer')", name=op.f("ck_story_outcome")
        ),
        sa.CheckConstraint("tries >= 0", name=op.f("ck_story_tries")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_story")),
        schema="signalmind",
    )
    op.create_table(
        "item_review",
        sa.Column("item_id", sa.Uuid(), nullable=False),
        sa.Column("item_version_id", sa.Uuid(), nullable=False),
        sa.Column("outcome", sa.Text(), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column(
            "names", postgresql.ARRAY(sa.Text()), server_default=sa.text("'{}'"), nullable=False
        ),
        sa.Column("duplicate_of", sa.Uuid(), nullable=True),
        sa.Column("story_id", sa.Uuid(), nullable=True),
        sa.Column(
            "reviewed_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "outcome IN ('kept', 'dropped', 'duplicate')", name=op.f("ck_item_review_outcome")
        ),
        sa.CheckConstraint(
            "outcome <> 'dropped' OR story_id IS NULL", name=op.f("ck_item_review_dropped")
        ),
        sa.ForeignKeyConstraint(
            ["item_id"],
            ["signalmind.item.id"],
            name=op.f("fk_item_review_item_id"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["item_version_id"],
            ["signalmind.item_version.id"],
            name=op.f("fk_item_review_item_version_id"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["duplicate_of"],
            ["signalmind.item.id"],
            name=op.f("fk_item_review_duplicate_of"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["story_id"], ["signalmind.story.id"], name=op.f("fk_item_review_story_id")
        ),
        sa.PrimaryKeyConstraint("item_id", name=op.f("pk_item_review")),
        schema="signalmind",
    )
    for column in ("item_version_id", "duplicate_of", "story_id"):
        op.create_index(
            op.f(f"ix_item_review_{column}"), "item_review", [column], schema="signalmind"
        )
    op.create_table(
        "item_comparison",
        sa.Column("item_id", sa.Uuid(), nullable=False),
        sa.Column("other_item_id", sa.Uuid(), nullable=False),
        sa.Column("verdict", sa.Text(), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "verdict IN ('same', 'different', 'unsure')", name=op.f("ck_item_comparison_verdict")
        ),
        sa.CheckConstraint("item_id < other_item_id", name=op.f("ck_item_comparison_order")),
        sa.ForeignKeyConstraint(
            ["item_id"],
            ["signalmind.item.id"],
            name=op.f("fk_item_comparison_item_id"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["other_item_id"],
            ["signalmind.item.id"],
            name=op.f("fk_item_comparison_other_item_id"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("item_id", "other_item_id", name=op.f("pk_item_comparison")),
        schema="signalmind",
    )
    op.create_index(
        op.f("ix_item_comparison_other_item_id"),
        "item_comparison",
        ["other_item_id"],
        schema="signalmind",
    )

    for table in ("story", "item_review", "item_comparison"):
        op.execute(f"ALTER TABLE signalmind.{table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"GRANT SELECT, INSERT, UPDATE, DELETE ON signalmind.{table} TO {SYSTEM_ROLE}")
        op.execute(
            f"CREATE POLICY system_all ON signalmind.{table} TO {SYSTEM_ROLE}"
            " USING (true) WITH CHECK (true)"
        )
        op.execute(f"GRANT SELECT ON signalmind.{table} TO {WORKSPACE_ROLE}")
        op.execute(
            f"CREATE POLICY workspace_read ON signalmind.{table} FOR SELECT"
            f" TO {WORKSPACE_ROLE} USING (true)"
        )

    op.execute(QUOTE_IS_IN_SOURCE)
    op.execute("""
        CREATE TRIGGER quote_is_in_source
        BEFORE INSERT OR UPDATE OF quote, item_version_id ON signalmind.claim_evidence
        FOR EACH ROW EXECUTE FUNCTION signalmind.quote_is_in_source()
    """)


def downgrade() -> None:
    op.execute("DROP TRIGGER quote_is_in_source ON signalmind.claim_evidence")
    op.execute("DROP FUNCTION signalmind.quote_is_in_source()")
    op.drop_table("item_comparison", schema="signalmind")
    op.drop_table("item_review", schema="signalmind")
    op.drop_table("story", schema="signalmind")
    op.drop_column("event", "evidence_limits", schema="signalmind")
