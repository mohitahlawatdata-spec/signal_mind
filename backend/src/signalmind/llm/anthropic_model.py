"""Claude, through the official Anthropic SDK."""

import logging
from collections.abc import AsyncIterator, Iterator, Mapping
from contextlib import contextmanager

import anthropic
import httpx2
from anthropic.types import Message
from anthropic.types.message_create_params import MessageCreateParamsNonStreaming
from anthropic.types.messages.batch_create_params import Request

from signalmind.llm.catalog import Usage
from signalmind.llm.errors import ModelError, Rejected, TimedOut, Unavailable
from signalmind.llm.model import ModelReply, ModelRequest, Stop

# Any other reason means that the answer cannot be trusted to match the format.
_STOPS: dict[str | None, Stop] = {
    "end_turn": "done",
    "refusal": "refused",
    "max_tokens": "cut_off",
    "model_context_window_exceeded": "cut_off",
}


class AnthropicModel:
    def __init__(self, api_key: str, http_client: httpx2.AsyncClient | None = None) -> None:
        # At DEBUG the SDK logs whole requests, which hold source text and private details.
        logging.getLogger("anthropic").setLevel(logging.INFO)
        self._client = anthropic.AsyncAnthropic(
            api_key=api_key,
            http_client=http_client,
            # The gateway repeats calls itself, so that each attempt is counted and capped.
            max_retries=0,
            # Set here so that an environment variable cannot add prompts to traces.
            open_telemetry={"traces": {"content_mode": "metadata_only"}},
        )

    async def send(self, request: ModelRequest) -> ModelReply:
        with _named_errors():
            message = await self._client.messages.create(
                **_params(request), timeout=request.timeout_seconds
            )
        return _reply(message)

    async def start_batch(self, requests: Mapping[str, ModelRequest]) -> str:
        with _named_errors():
            batch = await self._client.messages.batches.create(
                requests=[
                    Request(custom_id=id_, params=_params(request))
                    for id_, request in requests.items()
                ]
            )
        return batch.id

    async def batch_ended(self, batch_id: str) -> bool:
        with _named_errors():
            batch = await self._client.messages.batches.retrieve(batch_id)
        return batch.processing_status == "ended"

    async def batch_replies(
        self, batch_id: str
    ) -> AsyncIterator[tuple[str, ModelReply | ModelError]]:
        with _named_errors():
            async for entry in await self._client.messages.batches.results(batch_id):
                if entry.result.type == "succeeded":
                    yield entry.custom_id, _reply(entry.result.message)
                else:  # errored, canceled or expired, none of which is charged
                    yield entry.custom_id, Unavailable(f"batch request {entry.result.type}")

    async def cancel_batch(self, batch_id: str) -> None:
        with _named_errors():
            await self._client.messages.batches.cancel(batch_id)


def _params(request: ModelRequest) -> MessageCreateParamsNonStreaming:
    # No tools, so text in a source has nothing to act with.
    return {
        "model": request.model,
        "max_tokens": request.max_tokens,
        "system": request.system,
        "messages": [{"role": "user", "content": request.user}],
        "output_config": {
            "effort": request.effort,
            "format": {"type": "json_schema", "schema": request.schema},
        },
    }


def _reply(message: Message) -> ModelReply:
    usage = message.usage
    stop: Stop = "bad_format"
    if message.stop_reason in _STOPS:
        stop = _STOPS[message.stop_reason]
    return ModelReply(
        # Thinking blocks can come first. The last text block holds the answer.
        text=next((b.text for b in reversed(message.content) if b.type == "text"), ""),
        stop=stop,
        usage=Usage(
            input=usage.input_tokens,
            output=usage.output_tokens,
            cache_read=usage.cache_read_input_tokens or 0,
            cache_write=usage.cache_creation_input_tokens or 0,
        ),
    )


@contextmanager
def _named_errors() -> Iterator[None]:
    # `from None` and our own wording, because the provider's message can repeat the request.
    try:
        yield
    except anthropic.APITimeoutError:
        raise TimedOut("no answer in time") from None
    except anthropic.APIConnectionError:
        raise Unavailable("could not connect") from None
    except anthropic.APIStatusError as error:
        about = f"HTTP {error.status_code}, request {error.request_id}"
        if error.status_code in (408, 409, 429) or error.status_code >= 500:
            raise Unavailable(about, _retry_after(error)) from None
        raise Rejected(about) from None
    except anthropic.APIError as error:
        raise Rejected(type(error).__name__) from None


def _retry_after(error: anthropic.APIStatusError) -> float | None:
    try:
        return float(error.response.headers["retry-after"])
    except (KeyError, ValueError):
        return None
