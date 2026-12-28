"""invite list: who may sign in, and the check that sign-in makes before creating a user"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "5c1e7f03ba96"
down_revision: str | None = "3b6e2a91c4d7"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

SYSTEM_ROLE = "signalmind_system"

# Supabase Auth calls this before it creates a user or sends them anything. It is switched on
# in Supabase under Authentication > Hooks > Before User Created. A refusal reaches the
# sign-in page as an error with this message.
REFUSE_UNINVITED = """
CREATE FUNCTION signalmind.refuse_uninvited(event jsonb) RETURNS jsonb
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = signalmind, pg_temp
AS $$
    SELECT CASE
        WHEN EXISTS (
            SELECT FROM invite WHERE email = lower(btrim(event -> 'user' ->> 'email'))
        ) THEN '{}'::jsonb
        ELSE jsonb_build_object('error', jsonb_build_object(
            'http_code', 403, 'message', 'This address is not on the invite list.'
        ))
    END
$$
"""

# Supabase's own login for its sign-in service. A database without that service lacks it.
FOR_AUTH_SERVICE = """
DO $$
BEGIN
    IF EXISTS (SELECT FROM pg_roles WHERE rolname = 'supabase_auth_admin') THEN
        {statements}
    END IF;
END
$$
"""


def upgrade() -> None:
    op.create_table(
        "invite",
        sa.Column("email", sa.Text(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("email = lower(btrim(email))", name=op.f("ck_invite_email")),
        sa.PrimaryKeyConstraint("email", name=op.f("pk_invite")),
        schema="signalmind",
    )
    # The workspace role gets nothing: who else is invited is nobody's business.
    op.execute("ALTER TABLE signalmind.invite ENABLE ROW LEVEL SECURITY")
    op.execute(f"GRANT SELECT, INSERT, DELETE ON signalmind.invite TO {SYSTEM_ROLE}")
    op.execute(
        f"CREATE POLICY system_all ON signalmind.invite TO {SYSTEM_ROLE}"
        " USING (true) WITH CHECK (true)"
    )

    op.execute(REFUSE_UNINVITED)
    op.execute("REVOKE ALL ON FUNCTION signalmind.refuse_uninvited(jsonb) FROM PUBLIC")
    op.execute(
        FOR_AUTH_SERVICE.format(
            statements="""
        GRANT USAGE ON SCHEMA signalmind TO supabase_auth_admin;
        GRANT EXECUTE ON FUNCTION signalmind.refuse_uninvited(jsonb) TO supabase_auth_admin;"""
        )
    )


def downgrade() -> None:
    op.execute("DROP FUNCTION signalmind.refuse_uninvited(jsonb)")
    op.execute(
        FOR_AUTH_SERVICE.format(
            statements="REVOKE USAGE ON SCHEMA signalmind FROM supabase_auth_admin;"
        )
    )
    op.drop_table("invite", schema="signalmind")
