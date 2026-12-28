"""A model that keeps its answers, for measuring quality again after a change.

Asking 300 items everything costs dollars. With the answers on disk, a changed prompt or weight
pays only for the calls that it changes.
"""

import hashlib
import json
from collections import Counter
from collections.abc import AsyncIterator, Mapping
from dataclasses import asdict
from decimal import Decimal
from pathlib import Path

from signalmind.llm.catalog import Usage, cost_usd
from signalmind.llm.errors import ModelError, Rejected, TimedOut
from signalmind.llm.model import Model, ModelReply, ModelRequest


class BudgetSpent(Rejected):
    """The next call could cost more than what is left. The answers so far are kept."""


class RememberingModel:
    """Asks `model` once for each question, and stops before it has spent more than `budget_usd`.

    The files hold what was answered, so use this only with data that may be written to disk, and
    never for real readers. A remembered answer reports the tokens that it used when it was new,
    so the costs in `usage_record` are what the work costs, and `paid_usd` is what this run paid.
    """

    def __init__(self, model: Model, directory: Path, budget_usd: Decimal) -> None:
        self._model = model
        self._directory = directory
        self._budget = budget_usd
        self._reserved = Decimal(0)
        self._asked: Counter[str] = Counter()
        self.paid_usd = Decimal(0)

    async def send(self, request: ModelRequest) -> ModelReply:
        path = self._path(request)
        if path.exists():
            saved = json.loads(path.read_text(encoding="utf-8"))
            return ModelReply(saved["text"], saved["stop"], Usage(**saved["usage"]))

        text = request.system + request.user + str(request.schema)
        most = cost_usd(
            request.model,
            Usage(input=len(text.encode()) + 1_000, output=request.max_tokens),
            batch=False,
        )
        if self.paid_usd + self._reserved + most > self._budget:
            raise BudgetSpent(f"the next call could pass the budget of ${self._budget}")
        self._reserved += most
        try:
            reply = await self._model.send(request)
        except TimedOut:
            self.paid_usd += most  # The provider may still charge for it.
            raise
        finally:
            self._reserved -= most
        self.paid_usd += cost_usd(request.model, reply.usage, batch=False)
        path.parent.mkdir(parents=True, exist_ok=True)
        unfinished = path.with_suffix(".part")
        unfinished.write_text(
            json.dumps({"text": reply.text, "stop": reply.stop, "usage": asdict(reply.usage)}),
            encoding="utf-8",
        )
        unfinished.rename(path)
        return reply

    def _path(self, request: ModelRequest) -> Path:
        # `user` is left out, because the IDs of its sections are new each time.
        question = json.dumps(
            [
                request.task,
                request.model,
                request.effort,
                request.max_tokens,
                request.system,
                request.schema,
                dict(request.data),
            ],
            sort_keys=True,
        )
        mark = hashlib.sha256(question.encode()).hexdigest()
        # Asking the same again in one run is a second try, and wants a second answer.
        self._asked[mark] += 1
        return self._directory / mark[:2] / f"{mark}-{self._asked[mark]}.json"

    async def start_batch(self, requests: Mapping[str, ModelRequest]) -> str:
        raise NotImplementedError("Batches are not remembered")

    async def batch_ended(self, batch_id: str) -> bool:
        raise NotImplementedError("Batches are not remembered")

    def batch_replies(self, batch_id: str) -> AsyncIterator[tuple[str, ModelReply | ModelError]]:
        raise NotImplementedError("Batches are not remembered")

    async def cancel_batch(self, batch_id: str) -> None:
        raise NotImplementedError("Batches are not remembered")
