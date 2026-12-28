"""What can go wrong with a model call, by name.

The messages hold no source text, private data or model output, so they are safe to log.
"""

from datetime import datetime
from decimal import Decimal
from typing import ClassVar, Literal

from signalmind.llm.tables import CallOutcome

CapName = Literal["daily", "monthly", "workspace_monthly"]


class ModelError(Exception):
    """A call that gave no usable answer."""

    outcome: ClassVar[CallOutcome] = "failed"
    # How often the gateway sends the same call before giving up
    attempts: ClassVar[int] = 1


class Refused(ModelError):
    """The provider's safety checks declined the request. Sending it again rarely helps."""

    outcome = "refused"


class BadFormat(ModelError):
    """The answer did not match the output format."""

    outcome = "bad_format"
    attempts = 2


class CutOff(ModelError):
    """The answer reached the length limit before it was complete."""

    outcome = "cut_off"


class TimedOut(ModelError):
    """No answer in time. The provider may still charge for it, so its full budget is counted."""

    outcome = "timed_out"


class Unavailable(ModelError):
    """The provider could not be reached, was overloaded, or limited our rate."""

    attempts = 3

    def __init__(self, message: str, retry_after: float | None = None) -> None:
        super().__init__(message)
        self.retry_after = retry_after


class Rejected(ModelError):
    """The provider did not accept the request: a wrong key, no credit, or a mistake in our code."""


class CapReached(ModelError):
    """The call was not sent, because it could have taken spending over a cap."""

    def __init__(self, cap: CapName, limit: Decimal, resume_at: datetime) -> None:
        super().__init__(f"{cap} spending cap of ${limit} reached")
        self.cap = cap
        self.limit = limit
        # When the cap starts again from zero
        self.resume_at = resume_at
