"""Questions to the model, a few at a time."""

import asyncio
from collections.abc import Awaitable, Iterable, Mapping
from uuid import UUID

from signalmind.llm import (
    Answer,
    BadFormat,
    Call,
    CapReached,
    CutOff,
    Gateway,
    Refused,
    TaskName,
    TimedOut,
)

# Each takes a database connection for a moment, to record what it costs.
_CALLS_AT_ONCE = 3


class Asker:
    def __init__(self, gateway: Gateway, job_run_id: UUID | None = None) -> None:
        self._gateway = gateway
        self._job_run_id = job_run_id
        self._limit = asyncio.Semaphore(_CALLS_AT_ONCE)

    async def ask[T: Answer](
        self, task: TaskName, output: type[T], data: Mapping[str, str]
    ) -> T | None:
        """The answer, or None if the model gave none that can be used.

        Each caller takes None as "unsure", since asking the same again would rarely help and
        always cost. A problem that will pass, such as a spending cap, is raised instead.
        """
        async with self._limit:
            try:
                return await self._gateway.run(
                    Call(task, output, data, job_run_id=self._job_run_id)
                )
            except (BadFormat, CutOff, Refused, TimedOut):
                return None


async def all_of[T](work: Iterable[Awaitable[T]]) -> list[T]:
    """Do everything, and only then raise the first error, so that one cannot stop the rest."""
    results = await asyncio.gather(*work, return_exceptions=True)
    errors = [result for result in results if isinstance(result, BaseException)]
    if errors:
        raise next((error for error in errors if isinstance(error, CapReached)), errors[0])
    return [result for result in results if not isinstance(result, BaseException)]
