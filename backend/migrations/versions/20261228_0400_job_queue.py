"""job queue"""

from collections.abc import Sequence
from pathlib import Path

from alembic import op

revision: str = "8d1f0c5a7b32"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

SCHEMA_SQL = Path(__file__).parents[1] / "sql" / "procrastinate_3_12_0.sql"


def upgrade() -> None:
    op.execute("CREATE SCHEMA jobs")
    # Procrastinate's SQL names no schema, so point it at ours for this step only.
    op.execute("SET LOCAL search_path TO jobs")
    # The database driver reads a lone % as a placeholder, so each one is doubled.
    op.get_bind().exec_driver_sql(SCHEMA_SQL.read_text(encoding="utf-8").replace("%", "%%"))
    op.execute("SET LOCAL search_path TO DEFAULT")


def downgrade() -> None:
    op.execute("DROP SCHEMA jobs CASCADE")
