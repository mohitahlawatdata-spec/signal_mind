"""A model that answers from a script, for tests and for work without an API key."""

from collections.abc import AsyncIterator, Callable, Mapping

from pydantic import BaseModel

from signalmind.llm.catalog import TaskName, Usage
from signalmind.llm.errors import ModelError, Unavailable
from signalmind.llm.model import ModelReply, ModelRequest

Scripted = BaseModel | ModelReply | ModelError


class StandInModel:
    """Give each task an answer, or a function from the request to an answer.

    An answer is an object in the task's output format, a `ModelReply` to control the exact
    text, or an error to raise. `requests` holds everything that was sent.
    """

    def __init__(
        self, answers: Mapping[TaskName, Scripted | Callable[[ModelRequest], Scripted]]
    ) -> None:
        self.answers = dict(answers)
        self.requests: list[ModelRequest] = []
        self.batches: dict[str, dict[str, ModelRequest]] = {}
        self.cancelled: set[str] = set()
        # Set to False to act like a batch that is still running.
        self.batches_end = True

    async def send(self, request: ModelRequest) -> ModelReply:
        self.requests.append(request)
        answer = self._answer(request)
        if isinstance(answer, ModelError):
            raise answer
        return answer

    async def start_batch(self, requests: Mapping[str, ModelRequest]) -> str:
        batch_id = f"batch_{len(self.batches) + 1}"
        self.batches[batch_id] = dict(requests)
        return batch_id

    async def batch_ended(self, batch_id: str) -> bool:
        return self.batches_end

    async def batch_replies(
        self, batch_id: str
    ) -> AsyncIterator[tuple[str, ModelReply | ModelError]]:
        for id_, request in self.batches[batch_id].items():
            if batch_id in self.cancelled:
                yield id_, Unavailable("batch request canceled")
            else:
                yield id_, self._answer(request)

    async def cancel_batch(self, batch_id: str) -> None:
        self.cancelled.add(batch_id)

    def _answer(self, request: ModelRequest) -> ModelReply | ModelError:
        answer = self.answers[request.task]
        if callable(answer):
            answer = answer(request)
        if isinstance(answer, BaseModel):
            text = answer.model_dump_json()
            # Roughly how many tokens the same text would be
            usage = Usage(input=len(request.system + request.user) // 4, output=len(text) // 4)
            return ModelReply(text, usage=usage)
        return answer
