"""Only the reviewer sees other people's briefs, and what they decide is what is sent."""

from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from signalmind.api import create_app
from signalmind.briefs import Brief, Recommendation
from signalmind.db import workspace_session
from signalmind.events import Event
from signalmind.sample_data import load_sample_data, sample_id

from .delivering import REVIEWER, Post, story
from .signed_in import Person, Site
from .test_sign_in import REVIEW_ROUTES


@pytest.fixture
def site(post: Post) -> Iterator[Site]:
    app = create_app(post.settings)
    with TestClient(app) as client:
        yield Site(app, client, post.settings)


@pytest.fixture
async def reviewer(site: Site) -> Person:
    return await site.invited(REVIEWER)


async def held(post: Post) -> None:
    """Asha's brief, built two hours before it is due"""
    post.now = datetime(2027, 1, 5, 6, tzinfo=UTC)
    await post.reader("asha@example.com", brief_hour=8, job_role="AI engineer")
    await post.tick()


def path(brief: dict[str, Any]) -> str:
    return f"/reviews/{brief['workspace_id']}/{brief['id']}"


async def test_only_the_reviewer_gets_in(post: Post, site: Site, reviewer: Person) -> None:
    await held(post)
    [brief] = reviewer.ok("GET", "/reviews")
    reader = await site.invited("asha@example.com")
    item = brief["items"][0]["id"]
    attempts = [
        ("GET", "/reviews", None),
        ("PUT", path(brief), {"decision": "approve"}),
        ("DELETE", f"{path(brief)}/items/{item}", None),
        *((method, route, None) for method, route in REVIEW_ROUTES),
    ]
    for method, route, body in attempts:
        # Not even the brief's own reader
        assert reader.call(method, route, body).status_code == 403, route
    assert reviewer.ok("GET", "/reviews") == [brief]
    assert reviewer.ok("GET", "/account")["reviewer"] is True
    assert reader.ok("GET", "/account")["reviewer"] is False


async def test_nobody_is_the_reviewer_when_none_is_set(post: Post) -> None:
    app = create_app(post.settings.model_copy(update={"reviewer_email": None}))
    with TestClient(app) as client:
        person = await Site(app, client, post.settings).invited(REVIEWER)
        assert person.call("GET", "/reviews").status_code == 403


async def test_edit_drop_approve_and_send(post: Post, reviewer: Person) -> None:
    await held(post)
    [brief] = reviewer.ok("GET", "/reviews")
    assert (brief["reader"], brief["job_role"], brief["status"]) == (
        "asha@example.com",
        "AI engineer",
        "in_review",
    )
    first, second = brief["items"]
    edited = {"title": "Clearer title", "summary": "S", "reason": "R", "next_step": "N"}
    reviewer.ok("PUT", f"{path(brief)}/items/{first['id']}", edited | {"evidence_limits": " "})
    reviewer.ok("DELETE", f"{path(brief)}/items/{second['id']}")
    reviewer.ok("PUT", path(brief), {"decision": "approve"})
    [approved] = reviewer.ok("GET", "/reviews")
    assert approved["status"] == "ready"
    assert [(item["title"], item["evidence_limits"]) for item in approved["items"]] == [
        ("Clearer title", None)
    ]

    await post.later(hours=2)
    [email] = post.resend.to("asha@example.com")
    assert email["subject"] == "Clearer title"
    assert "Second story" not in email["text"]
    # The event is shared with other readers and stays as it was.
    async with workspace_session(post.engine, brief["workspace_id"]) as session:
        event = await session.get_one(Event, sample_id("event lark-4"))
        assert event.title != "Clearer title"
    assert reviewer.ok("GET", "/reviews") == []


async def test_an_approval_can_be_taken_back(post: Post, reviewer: Person) -> None:
    await held(post)
    [brief] = reviewer.ok("GET", "/reviews")
    reviewer.ok("PUT", path(brief), {"decision": "approve"})
    # An approved brief cannot change under the approval.
    item = f"{path(brief)}/items/{brief['items'][0]['id']}"
    assert reviewer.call("DELETE", item).status_code == 409
    reviewer.ok("PUT", path(brief), {"decision": "hold"})
    reviewer.ok("DELETE", item)
    await post.later(hours=2)
    assert post.resend.to("asha@example.com") == []


async def test_not_sending_is_not_a_missed_brief(
    post: Post, reviewer: Person, caplog: pytest.LogCaptureFixture
) -> None:
    await held(post)
    [brief] = reviewer.ok("GET", "/reviews")
    for item in brief["items"]:
        reviewer.ok("DELETE", f"{path(brief)}/items/{item['id']}")
    answer = reviewer.call("PUT", path(brief), {"decision": "approve"})
    assert (answer.status_code, "Nothing is left" in answer.text) == (409, True)
    reviewer.ok("PUT", path(brief), {"decision": "skip"})
    assert reviewer.ok("GET", "/reviews") == []
    await post.later(hours=2)
    assert post.resend.to("asha@example.com") == []
    assert "missed" not in caplog.text


async def test_approving_too_late_is_refused(post: Post, reviewer: Person) -> None:
    await held(post)
    [brief] = reviewer.ok("GET", "/reviews")
    post.now += timedelta(hours=2)  # The worker has not looked yet
    answer = reviewer.call("PUT", path(brief), {"decision": "approve"})
    assert (answer.status_code, answer.json()["detail"]) == (
        409,
        "The time to review this brief has passed.",
    )
    await post.tick()
    assert post.resend.to("asha@example.com") == []


async def test_the_reviewer_sees_the_evidence_and_can_correct_a_project_match(
    post: Post, reviewer: Person
) -> None:
    workspaces = await load_sample_data(post.engine)
    async with workspace_session(post.engine, workspaces["asha"]) as session:
        match = (await session.scalars(select(Recommendation))).one()
    item = story("Lark 4 is out")
    item.recommendation_id = match.id

    async with workspace_session(post.engine, workspaces["asha"]) as session:
        waiting = select(Brief.id).where(Brief.status == "in_review")
        item.brief_id, item.position = (await session.scalars(waiting)).one(), 2
        session.add(item)
    briefs = {brief["reader"]: brief for brief in reviewer.ok("GET", "/reviews")}
    shown = briefs["asha@example.com"]["items"][1]
    assert shown["match"]["component"] == "Lark 3"
    assert {source["attribution"] for source in shown["sources"]} == {
        "Northwind Labs",
        "The Model Review",
    }
    stances = [quote["stance"] for claim in shown["claims"] for quote in claim["quotes"]]
    assert stances == ["supports", "supports", "supports", "contradicts"]

    text = {"title": "T", "summary": "S", "reason": "R", "next_step": "N"}
    better = {"likely_impact": "Less than it seems.", "uncertainty": "Untested."}
    where = f"{path(briefs['asha@example.com'])}/items/{shown['id']}"
    assert reviewer.call("PUT", where, text | {"title": "  "}).status_code == 422
    reviewer.ok("PUT", where, text | better)
    briefs = {brief["reader"]: brief for brief in reviewer.ok("GET", "/reviews")}
    assert briefs["asha@example.com"]["items"][1]["match"]["likely_impact"] == "Less than it seems."
    # A brief is only reached through its own workspace.
    other = briefs["ben@example.com"]
    crossed = f"/reviews/{other['workspace_id']}/{briefs['asha@example.com']['id']}"
    assert reviewer.call("PUT", crossed, {"decision": "approve"}).status_code == 409


async def test_emails_can_be_switched_in_settings(post: Post, site: Site) -> None:
    asha = await site.invited("asha@example.com")
    assert asha.ok("GET", "/account")["email_status"] == "ok"
    assert asha.ok("PUT", "/account/emails", {"on": False})["email_status"] == "unsubscribed"
    assert asha.ok("PUT", "/account/emails", {"on": True})["email_status"] == "ok"
    ben = await site.invited("ben@example.com")
    assert ben.ok("GET", "/account")["email_status"] == "ok"
