"""What is sent to Claude and how its replies are read, with recorded HTTP responses."""

import json
import logging
from collections.abc import Callable
from typing import Any

import httpx2
import pytest
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

from signalmind.llm import (
    Answer,
    ModelReply,
    ModelRequest,
    Rejected,
    TimedOut,
    Unavailable,
)
from signalmind.llm.anthropic_model import AnthropicModel
from signalmind.llm.catalog import Usage
from signalmind.llm.gateway import _schema

Handler = Callable[[httpx2.Request], httpx2.Response]


class Note(Answer):
    text: str


REQUEST = ModelRequest(
    task="triage",
    model="claude-haiku-5-5",
    effort="low",
    max_tokens=4000,
    timeout_seconds=60,
    system="INSTRUCTIONS",
    user="SOURCE-TEXT",
    schema=_schema(Note),
    data={},
)


def message(stop_reason: str = "end_turn", text: str = '{"text": "hi"}') -> dict[str, Any]:
    return {
        "id": "msg_1",
        "type": "message",
        "role": "assistant",
        "model": "claude-haiku-5-5",
        "content": [
            {"type": "thinking", "thinking": "", "signature": "x"},
            {"type": "text", "text": text},
        ],
        "stop_reason": stop_reason,
        "stop_sequence": None,
        "usage": {
            "input_tokens": 100,
            "output_tokens": 20,
            "cache_read_input_tokens": 30,
            "cache_creation_input_tokens": None,
        },
    }


def model_with(handler: Handler) -> AnthropicModel:
    client = httpx2.AsyncClient(transport=httpx2.MockTransport(handler))
    return AnthropicModel("test-key", client)


async def test_the_request_has_a_format_and_no_tools() -> None:
    sent: list[dict[str, Any]] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        sent.append(json.loads(request.content))
        return httpx2.Response(200, json=message())

    reply = await model_with(handler).send(REQUEST)

    assert reply == ModelReply('{"text": "hi"}', "done", Usage(100, 20, cache_read=30))
    assert sent == [
        {
            "model": "claude-haiku-5-5",
            "max_tokens": 4000,
            "system": "INSTRUCTIONS",
            "messages": [{"role": "user", "content": "SOURCE-TEXT"}],
            "output_config": {
                "effort": "low",
                "format": {
                    "type": "json_schema",
                    "schema": {
                        "type": "object",
                        "title": "Note",
                        "properties": {"text": {"type": "string", "title": "Text"}},
                        "required": ["text"],
                        "additionalProperties": False,
                    },
                },
            },
        }
    ]


@pytest.mark.parametrize(
    ("stop_reason", "stop"),
    [
        ("end_turn", "done"),
        ("refusal", "refused"),
        ("max_tokens", "cut_off"),
        ("model_context_window_exceeded", "cut_off"),
        ("schema_enforcement_failed", "bad_format"),
        ("a_reason_added_later", "bad_format"),
    ],
)
async def test_only_a_finished_answer_counts_as_done(stop_reason: str, stop: str) -> None:
    model = model_with(lambda _: httpx2.Response(200, json=message(stop_reason)))
    assert (await model.send(REQUEST)).stop == stop


@pytest.mark.parametrize(
    ("status", "error"),
    [(400, Rejected), (401, Rejected), (429, Unavailable), (500, Unavailable), (529, Unavailable)],
)
async def test_http_errors_are_named_and_sent_once(status: int, error: type[Exception]) -> None:
    calls = 0

    def handler(_: httpx2.Request) -> httpx2.Response:
        nonlocal calls
        calls += 1
        body = {"type": "error", "error": {"type": "x", "message": "about SOURCE-TEXT"}}
        return httpx2.Response(
            status, json=body, headers={"retry-after": "7", "request-id": "req_1"}
        )

    with pytest.raises(error) as raised:
        await model_with(handler).send(REQUEST)
    assert calls == 1  # The gateway repeats calls, so that each is counted.
    assert str(raised.value) == f"HTTP {status}, request req_1"
    if isinstance(raised.value, Unavailable):
        assert raised.value.retry_after == 7


@pytest.mark.parametrize(
    ("cause", "error"),
    [(httpx2.ReadTimeout("slow"), TimedOut), (httpx2.ConnectError("down"), Unavailable)],
)
async def test_network_errors_are_named(cause: Exception, error: type[Exception]) -> None:
    def handler(_: httpx2.Request) -> httpx2.Response:
        raise cause

    with pytest.raises(error):
        await model_with(handler).send(REQUEST)


async def test_requests_are_not_logged_even_at_debug(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.DEBUG)
    await model_with(lambda _: httpx2.Response(200, json=message())).send(REQUEST)
    assert "SOURCE-TEXT" not in caplog.text


async def test_the_sdk_adds_a_trace_without_the_text(
    monkeypatch: pytest.MonkeyPatch, spans: InMemorySpanExporter
) -> None:
    monkeypatch.setenv("ANTHROPIC_OPEN_TELEMETRY_TRACES_CONTENT_MODE", "content")
    await model_with(lambda _: httpx2.Response(200, json=message())).send(REQUEST)
    [span] = spans.get_finished_spans()
    assert span.name == "anthropic.messages.create"
    assert "SOURCE-TEXT" not in span.to_json()
    assert "INSTRUCTIONS" not in span.to_json()


async def test_a_batch_from_start_to_results() -> None:
    batch: dict[str, Any] = {
        "id": "msgbatch_1",
        "type": "message_batch",
        "processing_status": "in_progress",
        "request_counts": dict.fromkeys(
            ("processing", "succeeded", "errored", "canceled", "expired"), 0
        ),
        "created_at": "2026-12-28T00:00:00Z",
        "expires_at": "2026-12-29T00:00:00Z",
        "results_url": "https://api.anthropic.com/v1/messages/batches/msgbatch_1/results",
    }
    results = [
        {"custom_id": "b", "result": {"type": "expired"}},
        {"custom_id": "a", "result": {"type": "succeeded", "message": message()}},
    ]
    created: list[dict[str, Any]] = []
    paths: list[str] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        paths.append(f"{request.method} {request.url.path.removeprefix('/v1/messages/batches')}")
        if request.url.path.endswith("/results"):
            return httpx2.Response(200, text="\n".join(map(json.dumps, results)))
        if paths[-1] == "POST ":
            created.append(json.loads(request.content))
        return httpx2.Response(200, json=batch)

    model = model_with(handler)
    assert await model.start_batch({"a": REQUEST, "b": REQUEST}) == "msgbatch_1"
    assert [entry["custom_id"] for entry in created[0]["requests"]] == ["a", "b"]
    assert created[0]["requests"][0]["params"]["model"] == "claude-haiku-5-5"

    assert not await model.batch_ended("msgbatch_1")
    batch["processing_status"] = "ended"
    assert await model.batch_ended("msgbatch_1")

    replies = {id_: reply async for id_, reply in model.batch_replies("msgbatch_1")}
    assert replies["a"] == ModelReply('{"text": "hi"}', "done", Usage(100, 20, cache_read=30))
    assert isinstance(replies["b"], Unavailable)

    await model.cancel_batch("msgbatch_1")
    assert paths[-1] == "POST /msgbatch_1/cancel"
