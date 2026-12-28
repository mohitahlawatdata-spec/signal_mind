"""unprocessed items: refuse to put an item in an event if no model may process it"""

from collections.abc import Sequence

from alembic import op

revision: str = "a4c08e6d15f2"
down_revision: str | None = "8d2f4a6b10ce"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# YouTube's rules are the reason. Code that builds events must leave these items out; this
# makes a mistake there fail instead of breaking them. A check constraint cannot do it,
# because the answer is in another table.
REFUSE = """
CREATE FUNCTION signalmind.refuse_unprocessed_item() RETURNS trigger
LANGUAGE plpgsql SET search_path = signalmind, pg_temp
AS $$
DECLARE
    the_item_id uuid;
BEGIN
    IF TG_TABLE_NAME = 'event_item' THEN
        the_item_id := NEW.item_id;
    ELSE
        SELECT v.item_id INTO the_item_id FROM item_version v WHERE v.id = NEW.item_version_id;
    END IF;
    IF EXISTS (
        SELECT FROM item i JOIN source_policy p ON p.source_id = i.source_id
        WHERE i.id = the_item_id AND NOT p.model_may_process
    ) THEN
        RAISE EXCEPTION 'The source of this item does not allow it to be processed'
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END
$$
"""


def upgrade() -> None:
    op.execute(REFUSE)
    for table, column in (("event_item", "item_id"), ("claim_evidence", "item_version_id")):
        op.execute(
            f"CREATE TRIGGER refuse_unprocessed_item BEFORE INSERT OR UPDATE OF {column}"
            f" ON signalmind.{table} FOR EACH ROW"
            " EXECUTE FUNCTION signalmind.refuse_unprocessed_item()"
        )


def downgrade() -> None:
    for table in ("claim_evidence", "event_item"):
        op.execute(f"DROP TRIGGER refuse_unprocessed_item ON signalmind.{table}")
    op.execute("DROP FUNCTION signalmind.refuse_unprocessed_item()")
