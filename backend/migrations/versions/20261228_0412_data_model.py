"""data model: every table, the two roles that use them, and row-level security"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "3b6e2a91c4d7"
down_revision: str | None = "8d1f0c5a7b32"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


WORKSPACE_ROLE = "signalmind_workspace"
SYSTEM_ROLE = "signalmind_system"

# Only the system role writes these. The workspace role reads them.
SHARED_TABLES = (
    "source",
    "source_policy",
    "item",
    "item_version",
    "event",
    "event_item",
    "claim",
    "claim_evidence",
)
# The system role has no rights here at all.
PRIVATE_TABLES = (
    "workspace",
    "member",
    "profile",
    "topic_preference",
    "source_subscription",
    "project",
    "project_component",
    "brief",
    "brief_item",
    "recommendation",
    "feedback",
    "saved_item",
    "delivery",
)
# The system role writes these. A workspace reads the rows about itself.
OPERATIONS_TABLES = ("job_run", "usage_record")

# The workspace chosen for this transaction, or NULL, which matches no row.
CURRENT_WORKSPACE_ID = """
CREATE FUNCTION signalmind.current_workspace_id() RETURNS uuid
LANGUAGE sql STABLE
RETURN nullif(current_setting('signalmind.workspace_id', true), '')::uuid
"""

# These three span workspaces, so they run with the table owner's rights, and only the
# system role may call them. The fixed search_path stops a caller swapping in other tables.
CROSS_WORKSPACE_FUNCTIONS = {
    "ensure_personal_workspace(uuid, text)": """
CREATE FUNCTION signalmind.ensure_personal_workspace(the_user_id uuid, the_email text)
RETURNS uuid
LANGUAGE plpgsql SECURITY DEFINER SET search_path = signalmind, pg_temp
AS $$
DECLARE
    the_workspace_id uuid;
BEGIN
    -- The update changes nothing. It makes RETURNING work when the row already exists.
    INSERT INTO workspace AS w (name, personal_user_id) VALUES ('Personal', the_user_id)
    ON CONFLICT (personal_user_id) DO UPDATE SET personal_user_id = w.personal_user_id
    RETURNING w.id INTO the_workspace_id;

    INSERT INTO member AS m (workspace_id, user_id, email, role)
    VALUES (the_workspace_id, the_user_id, the_email, 'owner')
    ON CONFLICT (workspace_id, user_id) DO UPDATE
        SET email = excluded.email, email_status = 'ok'  -- A new address has not bounced
        WHERE m.email <> excluded.email;

    INSERT INTO profile (workspace_id, member_id)
    SELECT m.workspace_id, m.id FROM member m
    WHERE m.workspace_id = the_workspace_id AND m.user_id = the_user_id
    ON CONFLICT (workspace_id, member_id) DO NOTHING;

    RETURN the_workspace_id;
END
$$
""",
    "workspace_ids_of_user(uuid)": """
CREATE FUNCTION signalmind.workspace_ids_of_user(the_user_id uuid) RETURNS SETOF uuid
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = signalmind, pg_temp
AS $$ SELECT workspace_id FROM member WHERE user_id = the_user_id ORDER BY created_at, id $$
""",
    "all_workspace_ids()": """
CREATE FUNCTION signalmind.all_workspace_ids() RETURNS SETOF uuid
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = signalmind, pg_temp
AS $$ SELECT id FROM workspace ORDER BY created_at, id $$
""",
}


def create_role(role: str) -> None:
    # Roles belong to the whole server, so another database may have made this one already.
    op.execute(f"""
        DO $$
        BEGIN
            IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = '{role}') THEN
                CREATE ROLE {role} NOLOGIN;
            END IF;
        EXCEPTION WHEN duplicate_object OR unique_violation THEN
            NULL;  -- Made by someone else a moment ago
        END
        $$
    """)
    # A login that is not a superuser, as on Supabase, must be allowed to switch to it.
    op.execute(f"""
        DO $$
        BEGIN
            IF NOT pg_has_role(current_user, '{role}', 'SET') THEN
                GRANT {role} TO CURRENT_USER WITH INHERIT FALSE, SET TRUE;
            END IF;
        END
        $$
    """)


def isolate() -> None:
    """Row-level security on every table. A table without a policy for a role shows it nothing."""
    op.execute(f"GRANT USAGE ON SCHEMA signalmind TO {WORKSPACE_ROLE}, {SYSTEM_ROLE}")
    for table in (*SHARED_TABLES, *PRIVATE_TABLES, *OPERATIONS_TABLES):
        op.execute(f"ALTER TABLE signalmind.{table} ENABLE ROW LEVEL SECURITY")

    for table in (*SHARED_TABLES, *OPERATIONS_TABLES):
        op.execute(f"GRANT SELECT, INSERT, UPDATE, DELETE ON signalmind.{table} TO {SYSTEM_ROLE}")
        op.execute(
            f"CREATE POLICY system_all ON signalmind.{table} TO {SYSTEM_ROLE}"
            " USING (true) WITH CHECK (true)"
        )
        op.execute(f"GRANT SELECT ON signalmind.{table} TO {WORKSPACE_ROLE}")

    for table in SHARED_TABLES:
        # A feed address that a user added can itself be private. Others see the source only
        # once someone has reviewed it and recorded a policy.
        visible = (
            "EXISTS (SELECT FROM signalmind.source_policy p WHERE p.source_id = source.id)"
            " OR EXISTS (SELECT FROM signalmind.source_subscription s"
            " WHERE s.source_id = source.id)"
            if table == "source"
            else "true"
        )
        op.execute(
            f"CREATE POLICY workspace_read ON signalmind.{table} FOR SELECT"
            f" TO {WORKSPACE_ROLE} USING ({visible})"
        )

    for table in OPERATIONS_TABLES:
        op.execute(
            f"CREATE POLICY workspace_read ON signalmind.{table} FOR SELECT"
            f" TO {WORKSPACE_ROLE} USING (workspace_id = signalmind.current_workspace_id())"
        )

    for table in PRIVATE_TABLES:
        column = "id" if table == "workspace" else "workspace_id"
        own = f"{column} = signalmind.current_workspace_id()"
        op.execute(
            f"CREATE POLICY workspace_own ON signalmind.{table} TO {WORKSPACE_ROLE}"
            f" USING ({own}) WITH CHECK ({own})"
        )
        rights = {
            # Who belongs to a workspace decides who can open it, so a session inside the
            # workspace cannot change that.
            "workspace": "SELECT, UPDATE (name), DELETE",
            "member": "SELECT, UPDATE (email_status)",
        }.get(table, "SELECT, INSERT, UPDATE, DELETE")
        op.execute(f"GRANT {rights} ON signalmind.{table} TO {WORKSPACE_ROLE}")


def upgrade() -> None:
    create_role(WORKSPACE_ROLE)
    create_role(SYSTEM_ROLE)
    op.execute(CURRENT_WORKSPACE_ID)
    create_tables()
    isolate()
    for signature, definition in CROSS_WORKSPACE_FUNCTIONS.items():
        op.execute(definition)
        op.execute(f"REVOKE ALL ON FUNCTION signalmind.{signature} FROM PUBLIC")
        op.execute(f"GRANT EXECUTE ON FUNCTION signalmind.{signature} TO {SYSTEM_ROLE}")


def downgrade() -> None:
    for signature in CROSS_WORKSPACE_FUNCTIONS:
        op.execute(f"DROP FUNCTION signalmind.{signature}")
    # This policy reads two other tables, which could not be dropped before it.
    op.execute("DROP POLICY workspace_read ON signalmind.source")
    drop_tables()
    op.execute("DROP FUNCTION signalmind.current_workspace_id()")
    # The two roles stay: they belong to the whole server, and other databases may use them.
    op.execute(f"REVOKE USAGE ON SCHEMA signalmind FROM {WORKSPACE_ROLE}, {SYSTEM_ROLE}")


def create_tables() -> None:
    op.create_table(
        "event",
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("what_changed", sa.Text(), nullable=False),
        sa.Column("who_it_affects", sa.Text(), nullable=False),
        sa.Column("change_type", sa.Text(), nullable=False),
        sa.Column(
            "topics", postgresql.ARRAY(sa.Text()), server_default=sa.text("'{}'"), nullable=False
        ),
        sa.Column(
            "entities", postgresql.ARRAY(sa.Text()), server_default=sa.text("'{}'"), nullable=False
        ),
        sa.Column("happened_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("summary_only", sa.Boolean(), nullable=False),
        sa.Column("revision", sa.Integer(), server_default=sa.text("1"), nullable=False),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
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
            "change_type IN ('release', 'update', 'deprecation', 'security', 'pricing', "
            "'research', 'policy', 'other')",
            name=op.f("ck_event_change_type"),
        ),
        sa.CheckConstraint("revision > 0", name=op.f("ck_event_revision")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_event")),
        schema="signalmind",
    )
    op.create_index(
        op.f("ix_event_happened_at"), "event", ["happened_at"], unique=False, schema="signalmind"
    )
    op.create_index(
        op.f("ix_event_topics"),
        "event",
        ["topics"],
        unique=False,
        schema="signalmind",
        postgresql_using="gin",
    )
    op.create_table(
        "source",
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("url", sa.Text(), nullable=False),
        sa.Column("enabled", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("poll_minutes", sa.Integer(), server_default=sa.text("60"), nullable=False),
        sa.Column(
            "position",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'"),
            nullable=False,
        ),
        sa.Column("last_polled_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_succeeded_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("failures_in_a_row", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "kind IN ('feed', 'github_releases', 'arxiv', 'hugging_face', 'youtube')",
            name=op.f("ck_source_kind"),
        ),
        sa.CheckConstraint("url ~ '^https?://[^/@]+(/|$)'", name=op.f("ck_source_url")),
        sa.CheckConstraint("poll_minutes > 0", name=op.f("ck_source_poll_minutes")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_source")),
        sa.UniqueConstraint("kind", "url", name=op.f("uq_source_kind_url")),
        schema="signalmind",
    )
    op.create_table(
        "workspace",
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("personal_user_id", sa.Uuid(), nullable=True),
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_workspace")),
        sa.UniqueConstraint("personal_user_id", name=op.f("uq_workspace_personal_user_id")),
        schema="signalmind",
    )
    op.create_table(
        "claim",
        sa.Column("event_id", sa.Uuid(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("statement", sa.Text(), nullable=False),
        sa.Column("basis", sa.Text(), nullable=False),
        sa.Column("uncertainty", sa.Text(), nullable=True),
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "basis IN ('vendor_statement', 'independent_evidence')", name=op.f("ck_claim_basis")
        ),
        sa.ForeignKeyConstraint(
            ["event_id"],
            ["signalmind.event.id"],
            name=op.f("fk_claim_event_id"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_claim")),
        sa.UniqueConstraint("event_id", "position", name=op.f("uq_claim_event_id_position")),
        schema="signalmind",
    )
    op.create_table(
        "member",
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("email", sa.Text(), nullable=False),
        sa.Column("email_status", sa.Text(), server_default=sa.text("'ok'"), nullable=False),
        sa.Column("role", sa.Text(), nullable=False),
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
            "email_status IN ('ok', 'bounced', 'complained', 'unsubscribed')",
            name=op.f("ck_member_email_status"),
        ),
        sa.CheckConstraint("role IN ('owner', 'member')", name=op.f("ck_member_role")),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["signalmind.workspace.id"],
            name=op.f("fk_member_workspace_id"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_member")),
        sa.UniqueConstraint("workspace_id", "id", name=op.f("uq_member_workspace_id_id")),
        sa.UniqueConstraint("workspace_id", "user_id", name=op.f("uq_member_workspace_id_user_id")),
        schema="signalmind",
    )
    op.create_index(
        op.f("ix_member_user_id"), "member", ["user_id"], unique=False, schema="signalmind"
    )
    op.create_table(
        "project",
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("goal", sa.Text(), nullable=False),
        sa.Column("constraints", sa.Text(), nullable=True),
        sa.Column("environment", sa.Text(), nullable=True),
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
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
            ["workspace_id"],
            ["signalmind.workspace.id"],
            name=op.f("fk_project_workspace_id"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_project")),
        sa.UniqueConstraint("workspace_id", "id", name=op.f("uq_project_workspace_id_id")),
        schema="signalmind",
    )
    op.create_table(
        "source_policy",
        sa.Column("source_id", sa.Uuid(), nullable=False),
        sa.Column("access_method", sa.Text(), nullable=False),
        sa.Column("may_store", sa.Text(), nullable=False),
        sa.Column("keep_days", sa.Integer(), nullable=True),
        sa.Column("model_may_process", sa.Boolean(), nullable=False),
        sa.Column("attribution", sa.Text(), nullable=False),
        sa.Column("terms_url", sa.Text(), nullable=False),
        sa.Column("checked_on", sa.Date(), nullable=False),
        sa.CheckConstraint(
            "access_method IN ('feed', 'api')", name=op.f("ck_source_policy_access_method")
        ),
        sa.CheckConstraint(
            "may_store IN ('full_text', 'summary_only', 'metadata_only')",
            name=op.f("ck_source_policy_may_store"),
        ),
        sa.CheckConstraint("keep_days > 0", name=op.f("ck_source_policy_keep_days")),
        sa.ForeignKeyConstraint(
            ["source_id"],
            ["signalmind.source.id"],
            name=op.f("fk_source_policy_source_id"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("source_id", name=op.f("pk_source_policy")),
        schema="signalmind",
    )
    op.create_table(
        "brief",
        sa.Column("member_id", sa.Uuid(), nullable=False),
        sa.Column("brief_date", sa.Date(), nullable=False),
        sa.Column("send_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("status", sa.Text(), server_default=sa.text("'draft'"), nullable=False),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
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
            "status IN ('draft', 'in_review', 'ready', 'expired')", name=op.f("ck_brief_status")
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id", "member_id"],
            ["signalmind.member.workspace_id", "signalmind.member.id"],
            name=op.f("fk_brief_workspace_id_member_id"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["signalmind.workspace.id"],
            name=op.f("fk_brief_workspace_id"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_brief")),
        sa.UniqueConstraint("workspace_id", "id", name=op.f("uq_brief_workspace_id_id")),
        sa.UniqueConstraint(
            "workspace_id",
            "member_id",
            "brief_date",
            name=op.f("uq_brief_workspace_id_member_id_brief_date"),
        ),
        schema="signalmind",
    )
    op.create_table(
        "item",
        sa.Column("source_id", sa.Uuid(), nullable=False),
        sa.Column("external_id", sa.Text(), nullable=False),
        sa.Column("url", sa.Text(), nullable=False),
        sa.Column("clean_url", sa.Text(), nullable=False),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column(
            "authors", postgresql.ARRAY(sa.Text()), server_default=sa.text("'{}'"), nullable=False
        ),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "last_seen_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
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
            ["source_id"], ["signalmind.source_policy.source_id"], name=op.f("fk_item_source_id")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_item")),
        sa.UniqueConstraint("source_id", "external_id", name=op.f("uq_item_source_id_external_id")),
        schema="signalmind",
    )
    op.create_index(
        op.f("ix_item_clean_url"), "item", ["clean_url"], unique=False, schema="signalmind"
    )
    op.create_index(
        op.f("ix_item_published_at"), "item", ["published_at"], unique=False, schema="signalmind"
    )
    op.create_table(
        "profile",
        sa.Column("member_id", sa.Uuid(), nullable=False),
        sa.Column("job_role", sa.Text(), nullable=True),
        sa.Column(
            "skill_level", sa.Text(), server_default=sa.text("'intermediate'"), nullable=False
        ),
        sa.Column("minutes_per_brief", sa.Integer(), server_default=sa.text("10"), nullable=False),
        sa.Column("time_zone", sa.Text(), server_default=sa.text("'UTC'"), nullable=False),
        sa.Column("brief_frequency", sa.Text(), server_default=sa.text("'daily'"), nullable=False),
        sa.Column("brief_hour", sa.Integer(), server_default=sa.text("8"), nullable=False),
        sa.Column("brief_weekday", sa.Integer(), server_default=sa.text("1"), nullable=False),
        sa.Column("onboarded_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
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
            "brief_frequency IN ('daily', 'weekly')", name=op.f("ck_profile_brief_frequency")
        ),
        sa.CheckConstraint(
            "skill_level IN ('beginner', 'intermediate', 'advanced')",
            name=op.f("ck_profile_skill_level"),
        ),
        sa.CheckConstraint("brief_hour BETWEEN 0 AND 23", name=op.f("ck_profile_brief_hour")),
        sa.CheckConstraint("brief_weekday BETWEEN 1 AND 7", name=op.f("ck_profile_brief_weekday")),
        sa.CheckConstraint("minutes_per_brief > 0", name=op.f("ck_profile_minutes_per_brief")),
        sa.ForeignKeyConstraint(
            ["workspace_id", "member_id"],
            ["signalmind.member.workspace_id", "signalmind.member.id"],
            name=op.f("fk_profile_workspace_id_member_id"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["signalmind.workspace.id"],
            name=op.f("fk_profile_workspace_id"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_profile")),
        sa.UniqueConstraint(
            "workspace_id", "member_id", name=op.f("uq_profile_workspace_id_member_id")
        ),
        schema="signalmind",
    )
    op.create_table(
        "project_component",
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("version", sa.Text(), nullable=True),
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
            ["workspace_id", "project_id"],
            ["signalmind.project.workspace_id", "signalmind.project.id"],
            name=op.f("fk_project_component_workspace_id_project_id"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["signalmind.workspace.id"],
            name=op.f("fk_project_component_workspace_id"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_project_component")),
        sa.UniqueConstraint(
            "workspace_id", "id", name=op.f("uq_project_component_workspace_id_id")
        ),
        sa.UniqueConstraint(
            "workspace_id",
            "project_id",
            "name",
            name=op.f("uq_project_component_workspace_id_project_id_name"),
        ),
        schema="signalmind",
    )
    op.create_table(
        "saved_item",
        sa.Column("member_id", sa.Uuid(), nullable=False),
        sa.Column("event_id", sa.Uuid(), nullable=True),
        sa.Column("url", sa.Text(), nullable=True),
        sa.Column("title", sa.Text(), nullable=True),
        sa.Column("note", sa.Text(), nullable=True),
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
        sa.CheckConstraint("url ~ '^https?://'", name=op.f("ck_saved_item_url")),
        sa.CheckConstraint(
            "(event_id IS NOT NULL AND url IS NULL AND title IS NULL) OR "
            "(event_id IS NULL AND url IS NOT NULL AND title IS NOT NULL)",
            name=op.f("ck_saved_item_event_or_link"),
        ),
        sa.ForeignKeyConstraint(
            ["event_id"], ["signalmind.event.id"], name=op.f("fk_saved_item_event_id")
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id", "member_id"],
            ["signalmind.member.workspace_id", "signalmind.member.id"],
            name=op.f("fk_saved_item_workspace_id_member_id"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["signalmind.workspace.id"],
            name=op.f("fk_saved_item_workspace_id"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_saved_item")),
        sa.UniqueConstraint(
            "workspace_id",
            "member_id",
            "event_id",
            name=op.f("uq_saved_item_workspace_id_member_id_event_id"),
        ),
        schema="signalmind",
    )
    op.create_index(
        op.f("ix_saved_item_event_id"),
        "saved_item",
        ["event_id"],
        unique=False,
        schema="signalmind",
    )
    op.create_table(
        "source_subscription",
        sa.Column("member_id", sa.Uuid(), nullable=False),
        sa.Column("source_id", sa.Uuid(), nullable=False),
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
            ["source_id"],
            ["signalmind.source.id"],
            name=op.f("fk_source_subscription_source_id"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id", "member_id"],
            ["signalmind.member.workspace_id", "signalmind.member.id"],
            name=op.f("fk_source_subscription_workspace_id_member_id"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["signalmind.workspace.id"],
            name=op.f("fk_source_subscription_workspace_id"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_source_subscription")),
        sa.UniqueConstraint(
            "workspace_id",
            "member_id",
            "source_id",
            name=op.f("uq_source_subscription_workspace_id_member_id_source_id"),
        ),
        schema="signalmind",
    )
    op.create_index(
        op.f("ix_source_subscription_source_id"),
        "source_subscription",
        ["source_id"],
        unique=False,
        schema="signalmind",
    )
    op.create_table(
        "topic_preference",
        sa.Column("member_id", sa.Uuid(), nullable=False),
        sa.Column("topic", sa.Text(), nullable=False),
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
            name=op.f("fk_topic_preference_workspace_id_member_id"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["signalmind.workspace.id"],
            name=op.f("fk_topic_preference_workspace_id"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_topic_preference")),
        sa.UniqueConstraint(
            "workspace_id",
            "member_id",
            "topic",
            name=op.f("uq_topic_preference_workspace_id_member_id_topic"),
        ),
        schema="signalmind",
    )
    op.create_table(
        "delivery",
        sa.Column("brief_id", sa.Uuid(), nullable=False),
        sa.Column("channel", sa.Text(), nullable=False),
        sa.Column("recipient", sa.Text(), nullable=False),
        sa.Column("status", sa.Text(), server_default=sa.text("'pending'"), nullable=False),
        sa.Column("provider_message_id", sa.Text(), nullable=True),
        sa.Column("failure_reason", sa.Text(), nullable=True),
        sa.Column("sent_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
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
        sa.CheckConstraint("channel IN ('email')", name=op.f("ck_delivery_channel")),
        sa.CheckConstraint(
            "status IN ('pending', 'sending', 'sent', 'delivered', 'bounced', "
            "'complained', 'failed')",
            name=op.f("ck_delivery_status"),
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id", "brief_id"],
            ["signalmind.brief.workspace_id", "signalmind.brief.id"],
            name=op.f("fk_delivery_workspace_id_brief_id"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["signalmind.workspace.id"],
            name=op.f("fk_delivery_workspace_id"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_delivery")),
        sa.UniqueConstraint("provider_message_id", name=op.f("uq_delivery_provider_message_id")),
        sa.UniqueConstraint(
            "workspace_id",
            "brief_id",
            "channel",
            name=op.f("uq_delivery_workspace_id_brief_id_channel"),
        ),
        schema="signalmind",
    )
    op.create_table(
        "event_item",
        sa.Column("event_id", sa.Uuid(), nullable=False),
        sa.Column("item_id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(
            ["event_id"],
            ["signalmind.event.id"],
            name=op.f("fk_event_item_event_id"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["item_id"], ["signalmind.item.id"], name=op.f("fk_event_item_item_id")
        ),
        sa.PrimaryKeyConstraint("event_id", "item_id", name=op.f("pk_event_item")),
        schema="signalmind",
    )
    op.create_index(
        op.f("ix_event_item_item_id"), "event_item", ["item_id"], unique=False, schema="signalmind"
    )
    op.create_table(
        "item_version",
        sa.Column("item_id", sa.Uuid(), nullable=False),
        sa.Column("number", sa.Integer(), nullable=False),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("content_level", sa.Text(), nullable=False),
        sa.Column("body", sa.Text(), nullable=True),
        sa.Column("fingerprint", sa.Text(), nullable=False),
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "content_level <> 'metadata_only' OR body IS NULL", name=op.f("ck_item_version_body")
        ),
        sa.CheckConstraint(
            "content_level IN ('full_text', 'summary_only', 'metadata_only')",
            name=op.f("ck_item_version_content_level"),
        ),
        sa.CheckConstraint("number > 0", name=op.f("ck_item_version_number")),
        sa.ForeignKeyConstraint(
            ["item_id"],
            ["signalmind.item.id"],
            name=op.f("fk_item_version_item_id"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_item_version")),
        sa.UniqueConstraint("item_id", "number", name=op.f("uq_item_version_item_id_number")),
        schema="signalmind",
    )
    op.create_index(
        op.f("ix_item_version_fingerprint"),
        "item_version",
        ["fingerprint"],
        unique=False,
        schema="signalmind",
    )
    op.create_table(
        "recommendation",
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("component_id", sa.Uuid(), nullable=True),
        sa.Column("event_id", sa.Uuid(), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("likely_impact", sa.Text(), nullable=False),
        sa.Column("uncertainty", sa.Text(), nullable=False),
        sa.Column("relevance", sa.Numeric(), nullable=False),
        sa.Column("status", sa.Text(), server_default=sa.text("'new'"), nullable=False),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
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
            name=op.f("ck_recommendation_status"),
        ),
        sa.ForeignKeyConstraint(
            ["event_id"], ["signalmind.event.id"], name=op.f("fk_recommendation_event_id")
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id", "component_id"],
            ["signalmind.project_component.workspace_id", "signalmind.project_component.id"],
            name=op.f("fk_recommendation_workspace_id_component_id"),
            ondelete="SET NULL (component_id)",
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id", "project_id"],
            ["signalmind.project.workspace_id", "signalmind.project.id"],
            name=op.f("fk_recommendation_workspace_id_project_id"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["signalmind.workspace.id"],
            name=op.f("fk_recommendation_workspace_id"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_recommendation")),
        sa.UniqueConstraint("workspace_id", "id", name=op.f("uq_recommendation_workspace_id_id")),
        sa.UniqueConstraint(
            "workspace_id",
            "project_id",
            "event_id",
            name=op.f("uq_recommendation_workspace_id_project_id_event_id"),
        ),
        schema="signalmind",
    )
    op.create_index(
        op.f("ix_recommendation_event_id"),
        "recommendation",
        ["event_id"],
        unique=False,
        schema="signalmind",
    )
    op.create_table(
        "brief_item",
        sa.Column("brief_id", sa.Uuid(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("event_id", sa.Uuid(), nullable=True),
        sa.Column("event_revision", sa.Integer(), nullable=True),
        sa.Column("summary", sa.Text(), nullable=True),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column("next_step", sa.Text(), nullable=True),
        sa.Column("evidence_limits", sa.Text(), nullable=True),
        sa.Column("score", sa.Numeric(), nullable=True),
        sa.Column(
            "score_parts",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'"),
            nullable=False,
        ),
        sa.Column("recommendation_id", sa.Uuid(), nullable=True),
        sa.Column("video_item_id", sa.Uuid(), nullable=True),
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
            "(event_id IS NOT NULL AND video_item_id IS NULL "
            "AND event_revision IS NOT NULL AND summary IS NOT NULL "
            "AND reason IS NOT NULL AND next_step IS NOT NULL AND score IS NOT NULL) OR "
            "(event_id IS NULL AND video_item_id IS NOT NULL AND score IS NULL)",
            name=op.f("ck_brief_item_event_or_video"),
        ),
        sa.ForeignKeyConstraint(
            ["event_id"], ["signalmind.event.id"], name=op.f("fk_brief_item_event_id")
        ),
        sa.ForeignKeyConstraint(
            ["video_item_id"],
            ["signalmind.item.id"],
            name=op.f("fk_brief_item_video_item_id"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id", "brief_id"],
            ["signalmind.brief.workspace_id", "signalmind.brief.id"],
            name=op.f("fk_brief_item_workspace_id_brief_id"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id", "recommendation_id"],
            ["signalmind.recommendation.workspace_id", "signalmind.recommendation.id"],
            name=op.f("fk_brief_item_workspace_id_recommendation_id"),
            ondelete="SET NULL (recommendation_id)",
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["signalmind.workspace.id"],
            name=op.f("fk_brief_item_workspace_id"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_brief_item")),
        sa.UniqueConstraint(
            "workspace_id",
            "brief_id",
            "position",
            name=op.f("uq_brief_item_workspace_id_brief_id_position"),
        ),
        sa.UniqueConstraint("workspace_id", "id", name=op.f("uq_brief_item_workspace_id_id")),
        schema="signalmind",
    )
    op.create_index(
        op.f("ix_brief_item_event_id"),
        "brief_item",
        ["event_id"],
        unique=False,
        schema="signalmind",
    )
    op.create_index(
        op.f("ix_brief_item_video_item_id"),
        "brief_item",
        ["video_item_id"],
        unique=False,
        schema="signalmind",
    )
    op.create_table(
        "claim_evidence",
        sa.Column("claim_id", sa.Uuid(), nullable=False),
        sa.Column("item_version_id", sa.Uuid(), nullable=False),
        sa.Column("quote", sa.Text(), nullable=False),
        sa.Column("stance", sa.Text(), server_default=sa.text("'supports'"), nullable=False),
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("btrim(quote) <> ''", name=op.f("ck_claim_evidence_quote")),
        sa.CheckConstraint(
            "stance IN ('supports', 'contradicts')", name=op.f("ck_claim_evidence_stance")
        ),
        sa.ForeignKeyConstraint(
            ["claim_id"],
            ["signalmind.claim.id"],
            name=op.f("fk_claim_evidence_claim_id"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["item_version_id"],
            ["signalmind.item_version.id"],
            name=op.f("fk_claim_evidence_item_version_id"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_claim_evidence")),
        schema="signalmind",
    )
    op.create_index(
        op.f("ix_claim_evidence_claim_id"),
        "claim_evidence",
        ["claim_id"],
        unique=False,
        schema="signalmind",
    )
    op.create_index(
        op.f("ix_claim_evidence_item_version_id"),
        "claim_evidence",
        ["item_version_id"],
        unique=False,
        schema="signalmind",
    )
    op.create_table(
        "job_run",
        sa.Column("queue_job_id", sa.BigInteger(), nullable=True),
        sa.Column("task", sa.Text(), nullable=False),
        sa.Column("status", sa.Text(), server_default=sa.text("'running'"), nullable=False),
        sa.Column("source_id", sa.Uuid(), nullable=True),
        sa.Column("item_version_id", sa.Uuid(), nullable=True),
        sa.Column("workspace_id", sa.Uuid(), nullable=True),
        sa.Column("model", sa.Text(), nullable=True),
        sa.Column("budget_usd", sa.Numeric(precision=12, scale=6), nullable=True),
        sa.Column("failure_reason", sa.Text(), nullable=True),
        sa.Column(
            "started_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "status IN ('running', 'succeeded', 'failed')", name=op.f("ck_job_run_status")
        ),
        sa.ForeignKeyConstraint(
            ["item_version_id"],
            ["signalmind.item_version.id"],
            name=op.f("fk_job_run_item_version_id"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["source_id"],
            ["signalmind.source.id"],
            name=op.f("fk_job_run_source_id"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["signalmind.workspace.id"],
            name=op.f("fk_job_run_workspace_id"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_job_run")),
        schema="signalmind",
    )
    op.create_index(
        op.f("ix_job_run_item_version_id"),
        "job_run",
        ["item_version_id"],
        unique=False,
        schema="signalmind",
    )
    op.create_index(
        op.f("ix_job_run_queue_job_id"),
        "job_run",
        ["queue_job_id"],
        unique=False,
        schema="signalmind",
    )
    op.create_index(
        op.f("ix_job_run_source_id"), "job_run", ["source_id"], unique=False, schema="signalmind"
    )
    op.create_index(
        op.f("ix_job_run_started_at"), "job_run", ["started_at"], unique=False, schema="signalmind"
    )
    op.create_index(
        op.f("ix_job_run_workspace_id"),
        "job_run",
        ["workspace_id"],
        unique=False,
        schema="signalmind",
    )
    op.create_table(
        "feedback",
        sa.Column("member_id", sa.Uuid(), nullable=False),
        sa.Column("event_id", sa.Uuid(), nullable=False),
        sa.Column("brief_item_id", sa.Uuid(), nullable=True),
        sa.Column("rating", sa.Text(), nullable=False),
        sa.Column("channel", sa.Text(), nullable=False),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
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
        sa.CheckConstraint("channel IN ('web', 'email')", name=op.f("ck_feedback_channel")),
        sa.CheckConstraint(
            "rating IN ('relevant', 'not_relevant', 'skipped')", name=op.f("ck_feedback_rating")
        ),
        sa.ForeignKeyConstraint(
            ["event_id"], ["signalmind.event.id"], name=op.f("fk_feedback_event_id")
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id", "brief_item_id"],
            ["signalmind.brief_item.workspace_id", "signalmind.brief_item.id"],
            name=op.f("fk_feedback_workspace_id_brief_item_id"),
            ondelete="SET NULL (brief_item_id)",
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id", "member_id"],
            ["signalmind.member.workspace_id", "signalmind.member.id"],
            name=op.f("fk_feedback_workspace_id_member_id"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["signalmind.workspace.id"],
            name=op.f("fk_feedback_workspace_id"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_feedback")),
        sa.UniqueConstraint(
            "workspace_id",
            "member_id",
            "event_id",
            name=op.f("uq_feedback_workspace_id_member_id_event_id"),
        ),
        schema="signalmind",
    )
    op.create_index(
        op.f("ix_feedback_event_id"), "feedback", ["event_id"], unique=False, schema="signalmind"
    )
    op.create_table(
        "usage_record",
        sa.Column("job_run_id", sa.Uuid(), nullable=True),
        sa.Column("workspace_id", sa.Uuid(), nullable=True),
        sa.Column("task", sa.Text(), nullable=False),
        sa.Column("model", sa.Text(), nullable=False),
        sa.Column("prompt_version", sa.Text(), nullable=False),
        sa.Column("outcome", sa.Text(), nullable=False),
        sa.Column("batch", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("input_tokens", sa.Integer(), nullable=False),
        sa.Column("output_tokens", sa.Integer(), nullable=False),
        sa.Column("cache_read_tokens", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("cache_write_tokens", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("cost_usd", sa.Numeric(precision=12, scale=6), nullable=False),
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "outcome IN ('ok', 'refused', 'bad_format', 'cut_off', 'timed_out', 'failed')",
            name=op.f("ck_usage_record_outcome"),
        ),
        sa.CheckConstraint("cost_usd >= 0", name=op.f("ck_usage_record_cost_usd")),
        sa.ForeignKeyConstraint(
            ["job_run_id"],
            ["signalmind.job_run.id"],
            name=op.f("fk_usage_record_job_run_id"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["signalmind.workspace.id"],
            name=op.f("fk_usage_record_workspace_id"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_usage_record")),
        schema="signalmind",
    )
    op.create_index(
        op.f("ix_usage_record_created_at"),
        "usage_record",
        ["created_at"],
        unique=False,
        schema="signalmind",
    )
    op.create_index(
        op.f("ix_usage_record_job_run_id"),
        "usage_record",
        ["job_run_id"],
        unique=False,
        schema="signalmind",
    )
    op.create_index(
        op.f("ix_usage_record_workspace_id_created_at"),
        "usage_record",
        ["workspace_id", "created_at"],
        unique=False,
        schema="signalmind",
    )


def drop_tables() -> None:
    op.drop_index(
        op.f("ix_usage_record_workspace_id_created_at"),
        table_name="usage_record",
        schema="signalmind",
    )
    op.drop_index(
        op.f("ix_usage_record_job_run_id"), table_name="usage_record", schema="signalmind"
    )
    op.drop_index(
        op.f("ix_usage_record_created_at"), table_name="usage_record", schema="signalmind"
    )
    op.drop_table("usage_record", schema="signalmind")
    op.drop_index(op.f("ix_feedback_event_id"), table_name="feedback", schema="signalmind")
    op.drop_table("feedback", schema="signalmind")
    op.drop_index(op.f("ix_job_run_workspace_id"), table_name="job_run", schema="signalmind")
    op.drop_index(op.f("ix_job_run_started_at"), table_name="job_run", schema="signalmind")
    op.drop_index(op.f("ix_job_run_source_id"), table_name="job_run", schema="signalmind")
    op.drop_index(op.f("ix_job_run_queue_job_id"), table_name="job_run", schema="signalmind")
    op.drop_index(op.f("ix_job_run_item_version_id"), table_name="job_run", schema="signalmind")
    op.drop_table("job_run", schema="signalmind")
    op.drop_index(
        op.f("ix_claim_evidence_item_version_id"), table_name="claim_evidence", schema="signalmind"
    )
    op.drop_index(
        op.f("ix_claim_evidence_claim_id"), table_name="claim_evidence", schema="signalmind"
    )
    op.drop_table("claim_evidence", schema="signalmind")
    op.drop_index(op.f("ix_brief_item_video_item_id"), table_name="brief_item", schema="signalmind")
    op.drop_index(op.f("ix_brief_item_event_id"), table_name="brief_item", schema="signalmind")
    op.drop_table("brief_item", schema="signalmind")
    op.drop_index(
        op.f("ix_recommendation_event_id"), table_name="recommendation", schema="signalmind"
    )
    op.drop_table("recommendation", schema="signalmind")
    op.drop_index(
        op.f("ix_item_version_fingerprint"), table_name="item_version", schema="signalmind"
    )
    op.drop_table("item_version", schema="signalmind")
    op.drop_index(op.f("ix_event_item_item_id"), table_name="event_item", schema="signalmind")
    op.drop_table("event_item", schema="signalmind")
    op.drop_table("delivery", schema="signalmind")
    op.drop_table("topic_preference", schema="signalmind")
    op.drop_index(
        op.f("ix_source_subscription_source_id"),
        table_name="source_subscription",
        schema="signalmind",
    )
    op.drop_table("source_subscription", schema="signalmind")
    op.drop_index(op.f("ix_saved_item_event_id"), table_name="saved_item", schema="signalmind")
    op.drop_table("saved_item", schema="signalmind")
    op.drop_table("project_component", schema="signalmind")
    op.drop_table("profile", schema="signalmind")
    op.drop_index(op.f("ix_item_published_at"), table_name="item", schema="signalmind")
    op.drop_index(op.f("ix_item_clean_url"), table_name="item", schema="signalmind")
    op.drop_table("item", schema="signalmind")
    op.drop_table("brief", schema="signalmind")
    op.drop_table("source_policy", schema="signalmind")
    op.drop_table("project", schema="signalmind")
    op.drop_index(op.f("ix_member_user_id"), table_name="member", schema="signalmind")
    op.drop_table("member", schema="signalmind")
    op.drop_table("claim", schema="signalmind")
    op.drop_table("workspace", schema="signalmind")
    op.drop_table("source", schema="signalmind")
    op.drop_index(
        op.f("ix_event_topics"), table_name="event", schema="signalmind", postgresql_using="gin"
    )
    op.drop_index(op.f("ix_event_happened_at"), table_name="event", schema="signalmind")
    op.drop_table("event", schema="signalmind")
