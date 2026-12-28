"""Operations: what each model call used and cost."""

from decimal import Decimal
from typing import Literal
from uuid import UUID

from sqlalchemy import CheckConstraint, ForeignKey, Index, Numeric, Text, text
from sqlalchemy.orm import Mapped, mapped_column

from signalmind.db import Record, one_of

# "pending" is a call whose result is not known yet, counted at its highest possible cost.
CallOutcome = Literal["pending", "ok", "refused", "bad_format", "cut_off", "timed_out", "failed"]


class UsageRecord(Record):
    """One model call.

    The row outlives a deleted workspace, so that spending totals stay right. Never put
    private text in it.
    """

    __tablename__ = "usage_record"
    __table_args__ = (
        one_of("outcome", CallOutcome),
        CheckConstraint("cost_usd >= 0", name="cost_usd"),
        # For the spending caps
        Index(None, "created_at"),
        Index(None, "workspace_id", "created_at"),
    )

    job_run_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("job_run.id", ondelete="SET NULL"), index=True
    )
    # Empty when the work is shared by everyone
    workspace_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("workspace.id", ondelete="SET NULL")
    )
    task: Mapped[str]
    model: Mapped[str]
    prompt_version: Mapped[str]
    outcome: Mapped[CallOutcome] = mapped_column(Text)
    batch: Mapped[bool] = mapped_column(server_default=text("false"))
    # The provider's ID for the batch, and the caller's key for this call in it
    batch_id: Mapped[str | None] = mapped_column(index=True)
    batch_key: Mapped[str | None]
    input_tokens: Mapped[int]
    output_tokens: Mapped[int]
    cache_read_tokens: Mapped[int] = mapped_column(server_default=text("0"))
    cache_write_tokens: Mapped[int] = mapped_column(server_default=text("0"))
    cost_usd: Mapped[Decimal] = mapped_column(Numeric(12, 6))
