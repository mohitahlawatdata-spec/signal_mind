"""Resend's reports: only genuine ones count, and a bounce or complaint stops the emails."""

import base64
import hashlib
import hmac
import json
import time
from collections.abc import Iterator
from typing import Any
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from httpx2 import ReadTimeout, Response
from sqlalchemy import select

from signalmind.accounts import Member, ensure_personal_workspace
from signalmind.api import create_app
from signalmind.db import system_session

from .delivering import WEBHOOK_SECRET, Post
from .test_sending import due


@pytest.fixture
def client(unreviewed: Post) -> Iterator[TestClient]:
    with TestClient(create_app(unreviewed.settings)) as client:
        yield client


def sign(body: bytes, sent_at: int, secret: str = WEBHOOK_SECRET) -> dict[str, str]:
    key = base64.b64decode(secret.removeprefix("whsec_"))
    signed = f"msg_1.{sent_at}.".encode() + body
    signature = base64.b64encode(hmac.new(key, signed, hashlib.sha256).digest()).decode()
    return {
        "svix-id": "msg_1",
        "svix-timestamp": str(sent_at),
        "svix-signature": f"v1,b3RoZXI= v1,{signature}",
    }


def report(client: TestClient, kind: str, email: dict[str, Any], **tags: str) -> Response:
    body = json.dumps(
        {
            "type": f"email.{kind}",
            "created_at": "2027-01-05T08:00:05.000Z",
            "data": {
                "email_id": email["id"],
                "to": email["to"],
                "tags": {tag["name"]: tag["value"] for tag in email["tags"]} | tags,
            },
        }
    ).encode()
    response: Response = client.post(
        "/email/reports", content=body, headers=sign(body, int(time.time()))
    )
    return response


@pytest.mark.parametrize(
    ("reports", "status", "emails"),
    [
        (["sent", "delivered"], "delivered", "ok"),
        (["delivered", "sent", "delivered"], "delivered", "ok"),  # Out of order, and twice
        (["sent", "bounced"], "bounced", "bounced"),
        (["suppressed"], "bounced", "bounced"),
        (["delivered", "complained"], "complained", "complained"),
        (["complained", "delivered"], "complained", "complained"),
        (["complained", "bounced"], "complained", "complained"),
        (["failed"], "failed", "ok"),
        (["opened", "delivery_delayed"], "sent", "ok"),
    ],
)
async def test_reports_are_recorded(
    unreviewed: Post, client: TestClient, reports: list[str], status: str, emails: str
) -> None:
    post = unreviewed
    asha = await due(post)
    await post.tick()
    for kind in reports:
        assert report(client, kind, post.resend.inbox[0]).status_code == 204
    assert (await post.delivery(asha)).status == status
    assert await post.email_status(asha) == emails

    await post.later(hours=22)
    await post.later(hours=2)
    assert len(post.resend.inbox) == (2 if emails == "ok" else 1)


async def test_a_report_that_overtakes_our_own_record(unreviewed: Post, client: TestClient) -> None:
    """Resend can report on an email whose answer we never got."""
    post = unreviewed
    asha = await due(post)
    post.resend.after_accepting = ReadTimeout("lost")
    await post.tick()
    report(client, "delivered", post.resend.inbox[0])
    await post.retry_now()
    assert len(post.resend.requests) == 1
    delivery = await post.delivery(asha)
    assert (delivery.status, delivery.provider_message_id) == (
        "delivered",
        post.resend.inbox[0]["id"],
    )


async def test_a_bounce_does_not_stop_a_newer_address(unreviewed: Post, client: TestClient) -> None:
    post = unreviewed
    asha = await due(post)
    await post.tick()
    async with post.inside(asha) as session:
        user_id = (await session.scalars(select(Member.user_id))).one()
    async with system_session(post.engine) as system:
        await ensure_personal_workspace(system, user_id, "new@example.com")
    report(client, "bounced", post.resend.inbox[0])
    assert await post.email_status(asha) == "ok"


async def test_reports_that_are_not_about_a_brief_are_ignored(
    unreviewed: Post, client: TestClient
) -> None:
    post = unreviewed
    asha = await due(post)
    await post.tick()
    [email] = post.resend.inbox
    assert report(client, "bounced", email | {"tags": []}).status_code == 204
    assert report(client, "bounced", email, delivery=str(uuid4())).status_code == 204
    assert report(client, "bounced", email, workspace=str(uuid4())).status_code == 204
    assert report(client, "bounced", email | {"id": "another"}).status_code == 204
    assert (await post.delivery(asha)).status == "sent"


async def test_a_forged_or_old_report_is_refused(unreviewed: Post, client: TestClient) -> None:
    now = int(time.time())
    body = b'{"type": "email.bounced"}'
    good = sign(body, now)
    refused: list[tuple[bytes, dict[str, str]]] = [
        (body, {}),
        (body + b" ", good),
        (body, sign(body, now - 600)),
        (body, sign(body, now + 600)),
        (body, sign(body, now, "whsec_b3RoZXI=")),
        (body, good | {"svix-timestamp": "soon"}),
        (body, good | {"svix-signature": good["svix-signature"].replace("v1,", "v2,")}),
        (body, good | {"svix-id": "msg_2"}),
    ]
    for content, headers in refused:
        assert client.post("/email/reports", content=content, headers=headers).status_code == 401
    assert client.post("/email/reports", content=body, headers=good).status_code == 204
    assert client.post("/email/reports", content=b"x" * 300_000).status_code == 413


def test_without_a_secret_no_report_is_accepted(unreviewed: Post) -> None:
    settings = unreviewed.settings.model_copy(update={"resend_webhook_secret": None})
    with TestClient(create_app(settings)) as client:
        assert client.post("/email/reports", content=b"{}").status_code == 503
