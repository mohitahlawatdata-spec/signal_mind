"""How a job says that it failed, and when it is tried again."""

import asyncio
from collections.abc import Sequence
from datetime import UTC, datetime, timedelta

from procrastinate import BaseRetryStrategy, RetryDecision
from procrastinate.jobs import Job

# A site can ask us to wait. Beyond this, waiting would look the same as being stuck.
LONGEST_WAIT = timedelta(hours=2)


class JobFailure(Exception):
    """A failure we understand.

    The message is logged and stored in `job_run`, so it never contains an address, private
    data or source text.
    """

    def __init__(
        self, message: str, *, retry: bool = True, retry_after: timedelta | None = None
    ) -> None:
        super().__init__(message)
        self.retry = retry
        self.retry_after = retry_after


class GrowingRetry(BaseRetryStrategy):
    """Try again after each delay in turn, then leave the job on the dead-job list."""

    def __init__(self, delays: Sequence[timedelta]) -> None:
        self.delays = delays

    def get_retry_decision(self, *, exception: BaseException, job: Job) -> RetryDecision | None:
        if isinstance(exception, asyncio.CancelledError):
            return RetryDecision(retry_at=datetime.now(UTC))  # The worker is shutting down
        if isinstance(exception, JobFailure) and not exception.retry:
            return None
        if job.attempts >= len(self.delays):
            return None
        wait = self.delays[job.attempts]
        if isinstance(exception, JobFailure) and exception.retry_after:
            wait = max(wait, min(exception.retry_after, LONGEST_WAIT))
        return RetryDecision(retry_at=datetime.now(UTC) + wait)
