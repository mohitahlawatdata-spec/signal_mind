"""One way in for every model call: checked data out, and spending under the caps."""

import asyncio
import logging
import random
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime
from itertools import count
from pathlib import Path
from typing import Any
from uuid import UUID

import anthropic
from pydantic import BaseModel, ConfigDict, ValidationError
from sqlalchemy.ext.asyncio import AsyncEngine

from signalmind.llm.anthropic_model import AnthropicModel
from signalmind.llm.catalog import MODELS, TASKS, TaskName, Usage, cost_usd
from signalmind.llm.errors import (
    BadFormat,
    CutOff,
    ModelError,
    Refused,
    TimedOut,
    Unavailable,
)
from signalmind.llm.model import Model, ModelReply, ModelRequest
from signalmind.llm.prompts import PROMPTS, load_prompt, mark_as_data
from signalmind.llm.spending import Reservation, Spending
from signalmind.settings import Settings
from signalmind.tracing import traced

logger = logging.getLogger(__name__)

# A longer wait is left to the job queue, which does not hold a worker meanwhile.
_LONGEST_WAIT_SECONDS = 30
_CALLS_AT_ONCE = 5
# Room for what the provider adds around our text
_EXTRA_TOKENS = 1_000


class Answer(BaseModel):
    """The base of every output format, and of every object inside one.

    A field that is not in the format makes the whole answer invalid.
    """

    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)


@dataclass(frozen=True)
class Call[T: Answer]:
    task: TaskName
    output: type[T]
    # Text to work on, by section name. All of it is treated as untrusted.
    data: Mapping[str, str] = field(repr=False)
    # A user's own details, also by section name. Only some tasks and models accept them.
    private: Mapping[str, str] = field(default_factory=dict, repr=False)
    # Whose cap the call counts against. Leave empty for work that everyone shares.
    workspace_id: UUID | None = None
    job_run_id: UUID | None = None


@dataclass(frozen=True)
class _Prepared:
    request: ModelRequest
    prompt_version: str
    workspace_id: UUID | None
    job_run_id: UUID | None

    def reservation(self, batch_key: str | None = None) -> Reservation:
        request = self.request
        # A token is at least one byte, so this is more than the call can use.
        text = request.system + request.user + str(request.schema)
        most = Usage(input=len(text.encode()) + _EXTRA_TOKENS, output=request.max_tokens)
        return Reservation(
            task=request.task,
            model=request.model,
            prompt_version=self.prompt_version,
            highest_cost=cost_usd(request.model, most, batch=batch_key is not None),
            workspace_id=self.workspace_id,
            job_run_id=self.job_run_id,
            batch_key=batch_key,
        )


class Gateway:
    def __init__(
        self, engine: AsyncEngine, settings: Settings, model: Model, prompts: Path = PROMPTS
    ) -> None:
        self._settings = settings
        self._model = model
        self._prompts = prompts
        self._spending = Spending(engine, settings)

    async def run[T: Answer](self, call: Call[T]) -> T:
        """Send the call and return its checked answer, or raise a `ModelError`."""
        prepared = self._prepare(call)
        for attempt in count(1):
            try:
                return await self._send(prepared, call.output)
            except (Unavailable, BadFormat) as error:
                wait = 2**attempt * random.uniform(0.5, 1)  # noqa: S311
                if isinstance(error, Unavailable):
                    wait = max(wait, error.retry_after or 0)
                if attempt >= error.attempts or wait > _LONGEST_WAIT_SECONDS:
                    raise
            await asyncio.sleep(wait)
        raise AssertionError  # Not reached: count() has no end.

    async def start_batch[T: Answer](self, calls: Mapping[str, Call[T]]) -> str:
        """Send calls that can wait, at half price, and return the batch's ID to keep.

        The keys are yours, such as event IDs, and are stored: no private text in them. If a
        cap has no room for all of the calls, none is sent.
        """
        if not calls:
            raise ValueError("A batch needs at least one call")
        prepared = {key: self._prepare(call) for key, call in calls.items()}
        await self._settle_ended_batches()
        with traced("model batch start", {"signalmind.calls": len(calls)}):
            ids = await self._spending.reserve(
                [call.reservation(batch_key=key) for key, call in prepared.items()]
            )
            requests = [call.request for call in prepared.values()]
            try:
                batch_id = await self._model.start_batch(
                    {str(id_): request for id_, request in zip(ids, requests, strict=True)}
                )
            except TimedOut as error:
                await self._spending.keep_highest_cost(ids, error.outcome)
                raise
            except ModelError as error:
                for id_, request in zip(ids, requests, strict=True):
                    await self._spending.settle(
                        id_, error.outcome, request.model, Usage(), batch=True
                    )
                raise
            await self._spending.set_batch(ids, batch_id)
        return batch_id

    async def collect_batch[T: Answer](
        self, batch_id: str, calls: Mapping[str, Call[T]], *, finish_by: datetime
    ) -> dict[str, T | ModelError] | None:
        """The answer or error for each key, or None if the batch is still running.

        Pass the same calls as to `start_batch`. Once `finish_by` has passed, a running batch
        is cancelled and its calls are sent the normal way, so leave time for that before
        the real deadline. So is any call that the batch did not answer. A `CapReached` in
        the results means that this second sending was refused. It is safe to call this again
        after a crash.
        """
        prepared = {key: self._prepare(call) for key, call in calls.items()}
        with traced("model batch collect", {"signalmind.calls": len(calls)}):
            results: dict[str, T | ModelError] = {}
            try:
                if await self._model.batch_ended(batch_id):
                    results = await self._read_batch(batch_id, calls)
                elif datetime.now(UTC) < finish_by:
                    return None
                else:
                    logger.warning("batch was too slow", extra={"batch_id": batch_id})
                    await self._model.cancel_batch(batch_id)
            except ModelError:
                if datetime.now(UTC) < finish_by:
                    raise
                logger.warning("batch could not be read", extra={"batch_id": batch_id})

            limit = asyncio.Semaphore(_CALLS_AT_ONCE)

            async def run_now(key: str) -> None:
                async with limit:
                    try:
                        results[key] = await self.run(calls[key])
                    except ModelError as error:
                        results[key] = error

            async with asyncio.TaskGroup() as group:
                for key in prepared.keys() - results.keys():
                    group.create_task(run_now(key))
        return results

    async def _send[T: Answer](self, call: _Prepared, output: type[T]) -> T:
        request = call.request
        about = {
            "signalmind.task": request.task,
            "signalmind.prompt_version": call.prompt_version,
            "gen_ai.request.model": request.model,
        }
        with traced(f"model call {request.task}", about) as span:
            [id_] = await self._spending.reserve([call.reservation()])
            try:
                reply = await self._model.send(request)
            except TimedOut as error:
                await self._spending.keep_highest_cost([id_], error.outcome)
                raise
            except ModelError as error:
                await self._spending.settle(id_, error.outcome, request.model, Usage(), batch=False)
                raise
            result = _check(reply, output)
            outcome = result.outcome if isinstance(result, ModelError) else "ok"
            cost = await self._spending.settle(
                id_, outcome, request.model, reply.usage, batch=False
            )
            span.set_attributes(
                {
                    "gen_ai.usage.input_tokens": reply.usage.input,
                    "gen_ai.usage.output_tokens": reply.usage.output,
                    "signalmind.cost_usd": float(cost),
                    "signalmind.outcome": outcome,
                }
            )
            if isinstance(result, ModelError):
                raise result
            return result

    async def _read_batch[T: Answer](
        self, batch_id: str, calls: Mapping[str, Call[T]]
    ) -> dict[str, T | ModelError]:
        """Record what an ended batch cost, and return what need not be sent again."""
        results: dict[str, T | ModelError] = {}
        sent = {str(call.id): call for call in await self._spending.batched_calls(batch_id)}
        async for id_, reply in self._model.batch_replies(batch_id):
            if (record := sent.get(id_)) is None:
                continue
            result: T | ModelError | None
            if isinstance(reply, ModelError):
                result, usage = reply, Usage()
            elif record.key and (call := calls.get(record.key)):
                result, usage = _check(reply, call.output), reply.usage
            else:
                result, usage = _stopped_early(reply), reply.usage
            await self._spending.settle(
                record.id,
                result.outcome if isinstance(result, ModelError) else "ok",
                record.model,
                usage,
                batch=True,
            )
            if (
                record.key
                and result is not None
                and not isinstance(result, Unavailable | BadFormat)
            ):
                results[record.key] = result
        return results

    async def _settle_ended_batches(self) -> None:
        """Record the real cost of batches that were given up on, or never collected."""
        for batch_id in await self._spending.unsettled_batches():
            try:
                if await self._model.batch_ended(batch_id):
                    await self._read_batch(batch_id, {})
            except ModelError as error:
                logger.warning(
                    "batch cost is still unknown",
                    extra={"batch_id": batch_id, "error": type(error).__name__},
                )

    def _prepare(self, call: Call[Any]) -> _Prepared:
        task = TASKS[call.task]
        model = (
            self._settings.llm_small_model
            if task.model == "small"
            else self._settings.llm_writing_model
        )
        if call.private:
            if not task.private:
                raise ValueError(f"{call.task} may not be given private data")
            if MODELS[model].keeps_inputs:
                raise ValueError(f"{model} keeps its inputs, so it may not be given private data")
            if call.workspace_id is None:
                raise ValueError("A call with private data needs its workspace")
        if call.data.keys() & call.private.keys():
            raise ValueError("A section is in both data and private")
        prompt = load_prompt(call.task, self._prompts)
        data = {**call.data, **call.private}
        return _Prepared(
            request=ModelRequest(
                task=call.task,
                model=model,
                effort=task.effort,
                max_tokens=task.max_tokens,
                timeout_seconds=task.timeout_seconds,
                system=prompt.text,
                user=mark_as_data(data),
                schema=_schema(call.output),
                data=data,
            ),
            prompt_version=prompt.version,
            workspace_id=call.workspace_id,
            job_run_id=call.job_run_id,
        )


def create_gateway(settings: Settings, engine: AsyncEngine) -> Gateway:
    if settings.anthropic_api_key is None:
        raise RuntimeError("Set ANTHROPIC_API_KEY to use a model")
    return Gateway(engine, settings, AnthropicModel(settings.anthropic_api_key.get_secret_value()))


def _stopped_early(reply: ModelReply) -> ModelError | None:
    match reply.stop:
        case "refused":
            return Refused("the provider declined the request")
        case "cut_off":
            return CutOff("the answer was too long")
        case "bad_format":
            return BadFormat("the model did not produce the format")
        case "done":
            return None


def _check[T: Answer](reply: ModelReply, output: type[T]) -> T | ModelError:
    if stopped := _stopped_early(reply):
        return stopped
    try:
        return output.model_validate_json(reply.text)
    except ValidationError as error:
        # Only the kinds of problem: field names in an answer can be made up from source text.
        kinds = sorted({problem["type"] for problem in error.errors(include_input=False)})
        return BadFormat(f"the answer does not match the format: {', '.join(kinds)}")


def _schema(output: type[Answer]) -> dict[str, Any]:
    """The format in the form the provider accepts. Pydantic checks the limits it leaves out."""
    _require_closed_objects(output.model_json_schema())
    return anthropic.transform_schema(output)


def _require_closed_objects(node: object) -> None:
    # The provider returns an open object, such as a dict field, empty and without an error.
    if isinstance(node, dict):
        if node.get("type") == "object" and node.get("additionalProperties") is not False:
            raise TypeError("Every object in an output format must be an Answer, not a dict")
        for value in node.values():
            _require_closed_objects(value)
    elif isinstance(node, list):
        for value in node:
            _require_closed_objects(value)
