"""The links in an email work without signing in, and only for that email."""

from collections.abc import Iterator
from typing import Any
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from signalmind.api import create_app
from signalmind.briefs import BriefItem, Feedback
from signalmind.delivery.links import LinkKey

from .delivering import Post
from .test_sending import due


@pytest.fixture
def client(unreviewed: Post) -> Iterator[TestClient]:
    with TestClient(create_app(unreviewed.settings)) as client:
        yield client


async def sent(post: Post) -> tuple[UUID, str, str]:
    """A reader who got an email: their workspace, its key and its first item."""
    asha = await due(post)
    await post.tick()
    key = str(LinkKey.of(await post.delivery(asha)))
    async with post.inside(asha) as session:
        item = (await session.scalars(select(BriefItem).order_by(BriefItem.position))).first()
    assert item
    return asha, key, str(item.id)


async def ratings(post: Post, workspace_id: UUID) -> list[tuple[str, str, str]]:
    async with post.inside(workspace_id) as session:
        rows = await session.scalars(select(Feedback))
        return [(row.rating, row.channel, str(row.brief_item_id)) for row in rows]


async def test_rating_from_an_email(unreviewed: Post, client: TestClient) -> None:
    asha, key, item = await sent(unreviewed)
    link = {"key": key, "item_id": item}
    assert client.post("/email/item", json=link).json() == {"title": "First story", "rating": None}
    # Looking changes nothing, since mail scanners open links.
    assert await ratings(unreviewed, asha) == []
    for rating in ("relevant", "not_relevant"):
        assert client.post("/email/rate", json=link | {"rating": rating}).status_code == 204
        assert await ratings(unreviewed, asha) == [(rating, "email", item)]
        assert client.post("/email/item", json=link).json()["rating"] == rating


async def test_unsubscribing_and_changing_your_mind(unreviewed: Post, client: TestClient) -> None:
    post = unreviewed
    asha, key, _ = await sent(post)
    page = client.get(f"/email/unsubscribe?key={key}", follow_redirects=False)
    assert page.headers["location"] == f"http://localhost:3000/email/unsubscribe/#key={key}"
    assert await post.email_status(asha) == "ok"

    # What Gmail and Apple Mail send, from their own servers
    for _ in range(2):
        answer = client.post(
            f"/email/unsubscribe?key={key}", data={"List-Unsubscribe": "One-Click"}
        )
        assert answer.status_code == 204
        assert await post.email_status(asha) == "unsubscribed"
    await post.later(hours=22)
    await post.later(hours=2)
    assert len(post.resend.inbox) == 1

    for on, status in ((True, "ok"), (False, "unsubscribed"), (True, "ok")):
        answer = client.post("/email/switch", json={"key": key, "on": on})
        assert answer.json() == {"status": status}


async def test_a_wrong_key_opens_nothing(unreviewed: Post, client: TestClient) -> None:
    post = unreviewed
    asha, key, item = await sent(post)
    workspace, delivery, secret = key.split(".")
    ben = await post.reader("ben@example.com", brief_hour=8)
    wrong: list[str] = [
        "",
        "nonsense",
        f"{workspace}.{delivery}.{'0' * 64}",
        f"{workspace}.{delivery}.",
        f"{workspace}.{uuid4().hex}.{secret}",
        f"{ben.hex}.{delivery}.{secret}",
        f"{uuid4().hex}.{delivery}.{secret}",
    ]
    calls: list[tuple[str, dict[str, Any]]] = [
        ("/email/item", {"item_id": item}),
        ("/email/rate", {"item_id": item, "rating": "relevant"}),
        ("/email/switch", {"on": False}),
    ]
    for bad in wrong:
        for path, body in calls:
            assert client.post(path, json={"key": bad} | body).status_code == 404, (path, bad)
        assert client.post("/email/unsubscribe", params={"key": bad}).status_code == 404
    assert await post.email_status(asha) == "ok"
    assert await post.email_status(ben) == "ok"
    assert await ratings(post, asha) == []


async def test_a_key_works_only_for_the_items_of_its_own_email(
    unreviewed: Post, client: TestClient
) -> None:
    post = unreviewed
    asha, key, item = await sent(post)
    await post.later(hours=22)
    await post.later(hours=2)
    async with post.inside(asha) as session:
        items = {row.id: row.brief_id for row in await session.scalars(select(BriefItem))}
    next_day = next(other for other, brief in items.items() if brief != items[UUID(item)])
    body = {"key": key, "item_id": str(next_day), "rating": "relevant"}
    assert client.post("/email/rate", json=body).status_code == 404
    assert await ratings(post, asha) == []
