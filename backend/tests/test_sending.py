"""One email for each brief, whatever goes wrong on the way."""

import asyncio
import json
import logging
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

import httpx2
import pytest
from sqlalchemy import update

from signalmind.db import system_session
from signalmind.delivery import Delivery, mailer, message, send
from signalmind.jobs import list_dead_jobs, retry_dead_job

from .delivering import Post


async def due(post: Post) -> UUID:
    """A reader whose brief is built and due now."""
    post.now = datetime(2027, 1, 5, 6, tzinfo=UTC)
    asha = await post.reader("asha@example.com", brief_hour=8)
    await post.tick()
    post.now += timedelta(hours=2)
    return asha


class WorkerKilled(BaseException):
    """Ends the job the way a dying process would: no handler for errors sees it."""


@pytest.mark.parametrize("moment", ["before", "after"])
async def test_a_crash_in_the_middle_of_sending_never_gives_a_second_email(
    unreviewed: Post, monkeypatch: pytest.MonkeyPatch, moment: str
) -> None:
    post = unreviewed
    asha = await due(post)
    [brief] = await post.briefs(asha)

    async def die(*_: Any, **__: Any) -> None:
        raise WorkerKilled

    async with post.mailer() as resend:
        with monkeypatch.context() as patch:
            # Resend has the email, and the process dies before our database knows; or it
            # dies just before the email is handed over.
            if moment == "after":
                patch.setattr(send, "_record_sent", die)
            else:
                patch.setattr(resend, "send", die)
            with pytest.raises(WorkerKilled):
                await send.send_brief(post.engine, resend, post.settings, asha, brief.id)
    assert (await post.delivery(asha)).status == "sending"
    assert len(post.resend.inbox) == (1 if moment == "after" else 0)

    # The next worker finds the brief unfinished and offers the same email again.
    await post.later(minutes=3)
    await post.later(minutes=1)
    [email] = post.resend.inbox
    assert len({request.headers["Idempotency-Key"] for request in post.resend.requests}) == 1
    delivery = await post.delivery(asha)
    assert (delivery.status, delivery.provider_message_id) == ("sent", email["id"])


async def test_two_workers_at_once_send_one_email(unreviewed: Post) -> None:
    post = unreviewed
    asha = await due(post)
    [brief] = await post.briefs(asha)
    async with post.mailer() as resend:
        await asyncio.gather(
            *(send.send_brief(post.engine, resend, post.settings, asha, brief.id) for _ in "abc")
        )
    assert len(post.resend.inbox) == 1


@pytest.mark.parametrize(
    "problem",
    [
        httpx2.ReadTimeout("slow"),
        httpx2.ConnectError("down"),
        httpx2.Response(500, json={"name": "application_error"}),
        httpx2.Response(429, json={"name": "rate_limit_exceeded"}),
        httpx2.Response(409, json={"name": "concurrent_idempotent_requests"}),
    ],
)
async def test_a_passing_problem_is_tried_again(
    unreviewed: Post, problem: httpx2.Response | Exception
) -> None:
    post = unreviewed
    asha = await due(post)
    post.resend.answers = [problem]
    await post.tick()
    assert post.resend.inbox == []
    await post.later(minutes=1)  # The retry is waiting, and is not queued twice.
    assert len(post.resend.requests) == 1
    await post.retry_now()
    assert len(post.resend.inbox) == 1
    assert (await post.delivery(asha)).status == "sent"


async def test_a_lost_answer_does_not_give_a_second_email(unreviewed: Post) -> None:
    post = unreviewed
    asha = await due(post)
    post.resend.after_accepting = httpx2.ReadTimeout("lost")
    await post.tick()
    await post.retry_now()
    assert (len(post.resend.requests), len(post.resend.inbox)) == (2, 1)
    assert (await post.delivery(asha)).provider_message_id == post.resend.inbox[0]["id"]


async def test_a_new_layout_between_two_tries_does_not_give_a_second_email(
    unreviewed: Post, monkeypatch: pytest.MonkeyPatch
) -> None:
    post = unreviewed
    asha = await due(post)
    post.resend.after_accepting = httpx2.ReadTimeout("lost")
    await post.tick()
    monkeypatch.setattr("signalmind.delivery.message.PRODUCT", "Another name")
    await post.retry_now()
    assert len(post.resend.inbox) == 1
    delivery = await post.delivery(asha)
    assert (delivery.status, delivery.provider_message_id) == ("sent", None)


async def test_a_refusal_is_not_repeated_and_can_be_retried_by_hand(
    unreviewed: Post, caplog: pytest.LogCaptureFixture
) -> None:
    post = unreviewed
    asha = await due(post)
    post.resend.answers = [
        httpx2.Response(403, json={"name": "validation_error", "message": "asha@example.com"})
    ]
    await post.tick()
    await post.later(minutes=5)
    assert len(post.resend.requests) == 1
    delivery = await post.delivery(asha)
    assert (delivery.status, delivery.failure_reason) == (
        "failed",
        "Resend answered with status 403 (validation_error)",
    )
    ours = [r for r in caplog.records if r.name.startswith("signalmind.")]
    assert "brief not sent" in [r.getMessage() for r in ours if r.levelno == logging.ERROR]
    # What Resend wrote can hold an address, so it is not repeated.
    assert not [r for r in ours if "asha@example.com" in json.dumps(vars(r), default=str)]

    async with system_session(post.engine) as session:
        [dead] = await list_dead_jobs(post.app, session)
    assert await retry_dead_job(post.app, dead.id)
    await post.work()
    assert len(post.resend.inbox) == 1
    assert (await post.delivery(asha)).status == "sent"


async def test_a_brief_is_not_sent_hours_late(unreviewed: Post) -> None:
    """The worker was down. It also keeps every retry within Resend's memory of a key."""
    post = unreviewed
    asha = await due(post)
    post.now += timedelta(hours=6, minutes=1)
    await post.tick()
    await post.later(minutes=1)
    assert post.resend.requests == []
    assert (await post.delivery(asha)).status == "failed"
    assert send.MOST_LATE < timedelta(hours=24)


async def test_a_retry_goes_to_the_address_of_the_first_try(unreviewed: Post) -> None:
    post = unreviewed
    asha = await due(post)
    post.resend.answers = [httpx2.ReadTimeout("slow")]
    await post.tick()
    async with post.inside(asha) as session:
        await session.execute(update(Delivery).values(recipient="first@example.com"))
    await post.retry_now()
    assert [email["to"] for email in post.resend.inbox] == [["first@example.com"]]


async def test_what_resend_is_given(unreviewed: Post) -> None:
    post = unreviewed
    post.titles = ("<script>alert(1)</script>\nBcc: all@example.com",)
    asha = await due(post)
    await post.tick()
    [email] = post.resend.inbox
    delivery = await post.delivery(asha)
    [request] = post.resend.requests
    assert request.headers["Authorization"] == "Bearer re_test"
    assert request.headers["Idempotency-Key"] == str(delivery.id)
    assert email["from"] == "SignalMind <brief@mail.example.org>"
    assert "\n" not in email["subject"]
    assert "<script>" not in email["html"]
    assert email["tags"] == [
        {"name": "workspace", "value": str(asha)},
        {"name": "delivery", "value": str(delivery.id)},
    ]
    key = f"{asha.hex}.{delivery.id.hex}.{delivery.link_secret}"
    assert email["headers"] == {
        "List-Unsubscribe": f"<http://localhost:8000/email/unsubscribe?key={key}>",
        "List-Unsubscribe-Post": "List-Unsubscribe=One-Click",
    }
    for body in (email["html"].replace("&amp;", "&"), email["text"]):
        assert "https://northwind.example/lark-post" in body
        assert f"http://localhost:3000/email/unsubscribe/#key={key}" in body
        for rating in ("relevant", "not_relevant"):
            assert f"/email/rate/#key={key}&item=" in body
            assert f"&rating={rating}" in body


async def test_the_test_inbox_wins_over_a_real_key(
    unreviewed: Post,
) -> None:
    asked: list[httpx2.Request] = []

    async def inbox(request: httpx2.Request) -> httpx2.Response:
        asked.append(request)
        return httpx2.Response(200, json={"ID": "abc"})

    settings = unreviewed.settings.model_copy(update={"email_inbox_url": "http://mail:8025"})
    async with mailer.open_mailer(settings, httpx2.MockTransport(inbox)) as opened:
        sent = await opened.send(message.Message("a@example.com", "Hi", "<p>Hi", "Hi"), "key")
    assert sent == "abc"
    assert [str(request.url) for request in asked] == ["http://mail:8025/api/v1/send"]
