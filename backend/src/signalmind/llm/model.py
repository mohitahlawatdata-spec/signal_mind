"""What the gateway needs from a provider. Another provider is another class like these."""

from collections.abc import AsyncIterator, Mapping
from dataclasses import dataclass, field
from typing import Any, Literal, Protocol

from signalmind.llm.catalog import Effort, TaskName, Usage
from signalmind.llm.errors import ModelError
from signalmind.settings import ModelId

Stop = Literal["done", "refused", "cut_off", "bad_format"]


@dataclass(frozen=True)
class ModelRequest:
    task: TaskName
    model: ModelId
    effort: Effort
    max_tokens: int
    timeout_seconds: float
    # Left out of repr, so that logging a request never logs text.
    system: str = field(repr=False)
    user: str = field(repr=False)
    schema: dict[str, Any] = field(repr=False)
    # The sections inside `user`, for stand-in models
    data: Mapping[str, str] = field(repr=False)


@dataclass(frozen=True)
class ModelReply:
    text: str = field(repr=False)
    stop: Stop = "done"
    usage: Usage = field(default_factory=Usage)


class Model(Protocol):
    """Each method raises only `TimedOut`, `Unavailable` or `Rejected`."""

    async def send(self, request: ModelRequest) -> ModelReply: ...

    async def start_batch(self, requests: Mapping[str, ModelRequest]) -> str:
        """Start the requests, each under its own ID, and return the batch's ID."""
        ...

    async def batch_ended(self, batch_id: str) -> bool: ...

    def batch_replies(self, batch_id: str) -> AsyncIterator[tuple[str, ModelReply | ModelError]]:
        """What came back for each request ID, in any order, once the batch has ended."""
        ...

    async def cancel_batch(self, batch_id: str) -> None: ...
