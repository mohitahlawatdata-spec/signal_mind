"""The spending caps, and the record of every call.

A call's highest possible cost is recorded before it is sent, and replaced with the real cost
afterwards. So calls running at the same time cannot pass a cap together, and a crash leaves
spending counted too high rather than too low.
"""

import logging
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import cast
from uuid import UUID, uuid4

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncEngine

from signalmind.db import SystemSession, system_session
from signalmind.llm.catalog import TaskName, Usage, cost_usd
from signalmind.llm.errors import CapName, CapReached
from signalmind.llm.tables import CallOutcome, UsageRecord
from signalmind.settings import ModelId, Settings

logger = logging.getLogger(__name__)

# Any fixed number: it names the lock that makes cap checks take turns.
_LOCK = 7_401_265_001


@dataclass(frozen=True)
class Reservation:
    task: TaskName
    model: ModelId
    prompt_version: str
    highest_cost: Decimal
    workspace_id: UUID | None
    job_run_id: UUID | None
    batch_key: str | None = None


@dataclass(frozen=True)
class BatchedCall:
    id: UUID
    key: str | None
    model: ModelId


class Spending:
    def __init__(self, engine: AsyncEngine, settings: Settings) -> None:
        self._engine = engine
        self._settings = settings
        self._alerted: set[tuple[CapName, UUID | None, datetime]] = set()

    async def reserve(self, calls: Sequence[Reservation]) -> list[UUID]:
        """Record the calls as pending, or raise `CapReached` and record none of them."""
        records = [
            UsageRecord(
                id=uuid4(),
                task=call.task,
                model=call.model,
                prompt_version=call.prompt_version,
                outcome="pending",
                batch=call.batch_key is not None,
                batch_key=call.batch_key,
                input_tokens=0,
                output_tokens=0,
                cost_usd=call.highest_cost,
                workspace_id=call.workspace_id,
                job_run_id=call.job_run_id,
            )
            for call in calls
        ]
        async with system_session(self._engine) as session:
            await session.execute(select(func.pg_advisory_xact_lock(_LOCK)))
            await self._check_caps(session, calls)
            session.add_all(records)
        return [record.id for record in records]

    async def settle(
        self, id_: UUID, outcome: CallOutcome, model: ModelId, usage: Usage, *, batch: bool
    ) -> Decimal:
        """Replace the highest cost with the real one."""
        cost = cost_usd(model, usage, batch=batch)
        async with system_session(self._engine) as session:
            await session.execute(
                update(UsageRecord)
                .where(UsageRecord.id == id_)
                .values(
                    outcome=outcome,
                    input_tokens=usage.input,
                    output_tokens=usage.output,
                    cache_read_tokens=usage.cache_read,
                    cache_write_tokens=usage.cache_write,
                    cost_usd=cost,
                )
            )
        return cost

    async def keep_highest_cost(self, ids: Sequence[UUID], outcome: CallOutcome) -> None:
        """For calls that may have been charged without telling us how much."""
        async with system_session(self._engine) as session:
            await session.execute(
                update(UsageRecord).where(UsageRecord.id.in_(ids)).values(outcome=outcome)
            )

    async def set_batch(self, ids: Sequence[UUID], batch_id: str) -> None:
        async with system_session(self._engine) as session:
            await session.execute(
                update(UsageRecord).where(UsageRecord.id.in_(ids)).values(batch_id=batch_id)
            )

    async def batched_calls(self, batch_id: str) -> list[BatchedCall]:
        async with system_session(self._engine) as session:
            rows = await session.execute(
                select(UsageRecord.id, UsageRecord.batch_key, UsageRecord.model).where(
                    UsageRecord.batch_id == batch_id
                )
            )
            return [BatchedCall(id_, key, cast(ModelId, model)) for id_, key, model in rows]

    async def unsettled_batches(self) -> list[str]:
        async with system_session(self._engine) as session:
            rows = await session.scalars(
                select(UsageRecord.batch_id)
                .where(UsageRecord.outcome == "pending", UsageRecord.batch_id.is_not(None))
                .distinct()
            )
            return [batch_id for batch_id in rows if batch_id is not None]

    async def _check_caps(self, session: SystemSession, calls: Sequence[Reservation]) -> None:
        # Days and months are in UTC.
        today = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
        month = today.replace(day=1)
        next_month = (month + timedelta(days=32)).replace(day=1)
        spent = func.sum(UsageRecord.cost_usd)
        everyone = (
            await session.execute(
                select(spent, spent.filter(UsageRecord.created_at >= today)).where(
                    UsageRecord.created_at >= month
                )
            )
        ).one()

        cost = sum((call.highest_cost for call in calls), Decimal())
        limits = self._settings
        self._check(
            "monthly", limits.llm_monthly_cap_usd, everyone[0] or Decimal(), cost, month, next_month
        )
        self._check(
            "daily",
            limits.llm_daily_cap_usd,
            everyone[1] or Decimal(),
            cost,
            today,
            today + timedelta(days=1),
        )

        cost_by_workspace: defaultdict[UUID, Decimal] = defaultdict(Decimal)
        for call in calls:
            if call.workspace_id:
                cost_by_workspace[call.workspace_id] += call.highest_cost
        for workspace_id, workspace_cost in cost_by_workspace.items():
            workspace_spent = await session.scalar(
                select(spent).where(
                    UsageRecord.created_at >= month, UsageRecord.workspace_id == workspace_id
                )
            )
            self._check(
                "workspace_monthly",
                limits.llm_workspace_monthly_cap_usd,
                workspace_spent or Decimal(),
                workspace_cost,
                month,
                next_month,
                workspace_id,
            )

    def _check(
        self,
        cap: CapName,
        limit: Decimal,
        spent: Decimal,
        cost: Decimal,
        since: datetime,
        resume_at: datetime,
        workspace_id: UUID | None = None,
    ) -> None:
        if spent + cost <= limit:
            return
        # An ERROR line is what raises an alert. One for each cap and period is enough,
        # since every paused job comes through here again.
        first = (cap, workspace_id, since) not in self._alerted
        self._alerted.add((cap, workspace_id, since))
        logger.log(
            logging.ERROR if first else logging.INFO,
            "spending cap reached",
            extra={
                "cap": cap,
                "limit_usd": limit,
                "spent_usd": spent,
                "call_usd": cost,
                "workspace_id": workspace_id,
                "resume_at": resume_at,
            },
        )
        raise CapReached(cap, limit, resume_at)
