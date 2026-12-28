"""Make a job wait, instead of fail, while a spending cap is reached."""

from datetime import UTC, datetime, timedelta

from procrastinate import BaseRetryStrategy, RetryDecision
from procrastinate.jobs import Job

from signalmind.llm.errors import CapReached

# A paused job looks again this often, so raising a cap takes effect without a restart.
_LOOK_AGAIN = timedelta(hours=1)


class PauseAtCap(BaseRetryStrategy):
    """A job's `retry` option: `retry=PauseAtCap(otherwise=...)`.

    `CapReached` puts the job back in the queue until there is room again. Any other error
    goes to `otherwise`, or fails the job if there is none. A pause counts as one of the
    job's attempts, so a strategy with few attempts may see them used up after a long pause.
    """

    def __init__(self, otherwise: BaseRetryStrategy | None = None) -> None:
        self._otherwise = otherwise

    def get_retry_decision(self, *, exception: BaseException, job: Job) -> RetryDecision | None:
        if isinstance(exception, CapReached):
            return RetryDecision(retry_at=min(exception.resume_at, datetime.now(UTC) + _LOOK_AGAIN))
        if self._otherwise is None:
            return None
        return self._otherwise.get_retry_decision(exception=exception, job=job)
