"""Operations: what each background job did."""

from datetime import datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID

from sqlalchemy import BigInteger, ForeignKey, Numeric, Text, func, text
from sqlalchemy.orm import Mapped, mapped_column

from signalmind.db import Record, one_of

JobRunStatus = Literal["running", "succeeded", "failed"]


class JobRun(Record):
    """One run of a job. A retry is a new run with the same queue job ID.

    The row outlives a deleted workspace, so never put private text in it.
    """

    __tablename__ = "job_run"
    __table_args__ = (one_of("status", JobRunStatus),)

    # Not a foreign key: the queue may delete finished jobs.
    queue_job_id: Mapped[int | None] = mapped_column(BigInteger, index=True)
    task: Mapped[str]
    status: Mapped[JobRunStatus] = mapped_column(Text, server_default=text("'running'"))
    source_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("source.id", ondelete="SET NULL"), index=True
    )
    item_version_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("item_version.id", ondelete="SET NULL"), index=True
    )
    workspace_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("workspace.id", ondelete="SET NULL"), index=True
    )
    model: Mapped[str | None]
    budget_usd: Mapped[Decimal | None] = mapped_column(Numeric(12, 6))
    failure_reason: Mapped[str | None]
    started_at: Mapped[datetime] = mapped_column(server_default=func.now(), index=True)
    finished_at: Mapped[datetime | None]
