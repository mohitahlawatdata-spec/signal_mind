"""leaving: delete an account, forget sources that nobody follows, and measure the queue's delay"""

from collections.abc import Sequence

from alembic import op

revision: str = "f7a3c81e5d09"
down_revision: str | None = "e2b9406fd17c"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# Each spans workspaces or schemas, so it runs with the owner's rights, and only the system role
# may call it.
FUNCTIONS = {
    # Everything about a person, in one transaction. Returns whether they had a workspace, and the
    # email service's IDs of the emails it may still hold.
    "delete_account(uuid)": """
CREATE FUNCTION signalmind.delete_account(
    the_user_id uuid, OUT had_account boolean, OUT email_ids text[]
)
LANGUAGE plpgsql SECURITY DEFINER SET search_path = signalmind, jobs, pg_temp
AS $$
DECLARE
    the_workspace_id uuid;
    addresses text[];
    sign_in_address text;
    own_sources uuid[];
BEGIN
    -- The lock makes a request that is signing the same person in wait, and then see that
    -- the invite has gone.
    SELECT id INTO the_workspace_id FROM workspace
    WHERE personal_user_id = the_user_id FOR UPDATE;
    had_account := the_workspace_id IS NOT NULL;

    SELECT coalesce(array_agg(lower(btrim(email))), '{}') INTO addresses
    FROM member WHERE user_id = the_user_id;

    SELECT coalesce(array_agg(provider_message_id ORDER BY sent_at), '{}') INTO email_ids
    FROM delivery
    WHERE workspace_id = the_workspace_id AND provider_message_id IS NOT NULL
        AND created_at > now() - interval '45 days';

    -- The address of a feed that only they follow and nobody has reviewed can itself be private.
    SELECT coalesce(array_agg(s.id), '{}') INTO own_sources
    FROM source s
    WHERE EXISTS (SELECT FROM source_subscription f
                  WHERE f.source_id = s.id AND f.workspace_id = the_workspace_id)
        AND NOT EXISTS (SELECT FROM source_policy p WHERE p.source_id = s.id);

    -- Supabase Auth's own record of them. A database without that service has no such tables.
    IF to_regclass('auth.users') IS NOT NULL THEN
        EXECUTE 'DELETE FROM auth.users WHERE id = $1 RETURNING lower(email)'
            INTO sign_in_address USING the_user_id;
        addresses := addresses || sign_in_address;
    END IF;
    IF to_regclass('auth.audit_log_entries') IS NOT NULL THEN
        EXECUTE 'DELETE FROM auth.audit_log_entries'
            ' WHERE payload ->> ''actor_id'' = $1 OR payload -> ''traits'' ->> ''user_id'' = $1'
            USING the_user_id::text;
    END IF;

    -- Without the invite, a token that is still valid cannot make a new workspace.
    DELETE FROM invite WHERE email = ANY (addresses);
    DELETE FROM workspace WHERE id = the_workspace_id;
    DELETE FROM member WHERE user_id = the_user_id;
    DELETE FROM source s WHERE s.id = ANY (own_sources)
        AND NOT EXISTS (SELECT FROM source_subscription f WHERE f.source_id = s.id);
    -- A job that is running right now finds nothing to do, and ends.
    DELETE FROM jobs.procrastinate_jobs
    WHERE args ->> 'workspace_id' = the_workspace_id::text AND status <> 'doing';
END
$$
""",
    "followed_source_ids()": """
CREATE FUNCTION signalmind.followed_source_ids() RETURNS SETOF uuid
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = signalmind, pg_temp
AS $$ SELECT DISTINCT source_id FROM source_subscription $$
""",
    # Not on its first day, because it is stored a moment before it is followed.
    "delete_unfollowed_sources()": """
CREATE FUNCTION signalmind.delete_unfollowed_sources() RETURNS bigint
LANGUAGE sql SECURITY DEFINER SET search_path = signalmind, pg_temp
AS $$
    WITH gone AS (
        DELETE FROM source s
        WHERE s.created_at < now() - interval '1 day'
            AND NOT EXISTS (SELECT FROM source_subscription f WHERE f.source_id = s.id)
            AND NOT EXISTS (SELECT FROM item i WHERE i.source_id = s.id)
            AND (s.kind = 'youtube'
                 OR NOT EXISTS (SELECT FROM source_policy p WHERE p.source_id = s.id))
        RETURNING 1
    )
    SELECT count(*) FROM gone
$$
""",
    # How long the job that has waited longest has been ready to run. A job that waits for its
    # lock is not late. 0 if nothing waits.
    "queue_delay_seconds()": """
CREATE FUNCTION signalmind.queue_delay_seconds() RETURNS double precision
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = jobs, pg_temp
AS $$
    SELECT coalesce(max(extract(epoch FROM now() - ready.since)), 0)
    FROM procrastinate_jobs j
    CROSS JOIN LATERAL (
        SELECT coalesce(j.scheduled_at, max(e.at)) AS since
        FROM procrastinate_events e WHERE e.job_id = j.id AND e.type IN ('deferred', 'retried')
    ) ready
    WHERE j.status = 'todo' AND ready.since <= now()
        AND NOT EXISTS (
            SELECT FROM procrastinate_jobs other
            WHERE other.lock = j.lock AND other.id <> j.id
                AND (other.status = 'doing' OR (other.status = 'todo' AND other.id < j.id))
        )
$$
""",
}


def upgrade() -> None:
    for signature, definition in FUNCTIONS.items():
        op.execute(definition)
        op.execute(f"REVOKE ALL ON FUNCTION signalmind.{signature} FROM PUBLIC")
        op.execute(f"GRANT EXECUTE ON FUNCTION signalmind.{signature} TO signalmind_system")


def downgrade() -> None:
    for signature in FUNCTIONS:
        op.execute(f"DROP FUNCTION signalmind.{signature}")
