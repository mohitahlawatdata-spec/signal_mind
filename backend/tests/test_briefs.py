"""What the brief pages show, and to whom."""

from collections.abc import AsyncIterator
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any
from uuid import UUID, uuid4

import pytest
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncEngine

from signalmind.accounts import Member
from signalmind.briefs import Brief, BriefItem, Recommendation, rate_event
from signalmind.briefs.reading import openable
from signalmind.db import system_session, workspace_session
from signalmind.events import Event
from signalmind.sample_data import (
    ASHA,
    BEN,
    give_sample_briefs,
    load_sample_data,
    sample_id,
)

from .signed_in import Person, Site

LARK = str(sample_id("event lark-4"))
RELAY = str(sample_id("event relay-fix"))
PAPER = str(sample_id("event cache-paper"))
LONG_AGO = date(2026, 3, 2)


@dataclass
class World:
    """The API, with both sample people signed in."""

    engine: AsyncEngine
    workspaces: dict[str, UUID]
    asha: Person
    ben: Person

    async def add_brief(
        self, who: str, day: date, *events: str, status: str = "ready", wait: int = -1
    ) -> str:
        """A brief due `wait` hours from now."""
        async with workspace_session(self.engine, self.workspaces[who]) as session:
            brief = Brief(
                member_id=(await session.scalars(select(Member.id))).one(),
                brief_date=day,
                send_at=datetime.now(UTC) + timedelta(hours=wait),
                status=status,
            )
            session.add(brief)
            await session.flush()
            session.add_all(
                BriefItem(
                    brief_id=brief.id,
                    position=position,
                    title=f"Earlier words, part {position}",
                    event_id=UUID(event),
                    event_revision=1,
                    summary="A summary",
                    reason="A reason",
                    next_step="A step",
                    score=Decimal("0.5"),
                )
                for position, event in enumerate(events, start=1)
            )
            return str(brief.id)


@pytest.fixture
async def world(site: Site, engine: AsyncEngine) -> AsyncIterator[World]:
    workspaces = await load_sample_data(engine)

    def sign_in(email: str, user_id: UUID) -> Person:
        return Person(site.client, site.service.token(email, sub=str(user_id)))

    yield World(
        engine,
        workspaces,
        sign_in(ASHA.email, ASHA.user_id),
        sign_in(BEN.email, BEN.user_id),
    )


def found(person: Person, query: str = "") -> list[str]:
    return [result["event_id"] for result in person.ok("GET", f"/events?{query}")["results"]]


async def test_a_brief_says_what_changed_why_from_where_and_what_next(world: World) -> None:
    brief = world.asha.ok("GET", "/briefs/latest")
    first, second = brief["entries"]
    assert first["title"] == "Northwind releases Lark 4 at a lower price"
    assert first["summary"] and first["reason"] and first["next_step"]
    assert [(s["source"], s["content_level"]) for s in first["sources"]] == [
        ("The Model Review", "full_text"),
        ("Northwind Labs blog", "full_text"),
    ]
    assert first["disputed_claims"] == 1
    assert (first["rating"], first["saved"], first["changed_since"]) == ("relevant", True, False)
    [match] = first["matches"]
    assert (match["project"], match["component"]) == ("Exam answer checker", "Lark 3")
    assert match["likely_impact"] and match["uncertainty"]
    assert (second["event_id"], second["summary_only"], second["matches"]) == (PAPER, True, [])
    # A video is a link in a list of its own.
    assert [(v["title"], v["channel"]) for v in brief["videos"]] == [
        ("I rebuilt my app on Lark 4", "Build With Dee")
    ]
    assert world.asha.ok("GET", f"/briefs/{brief['id']}") == brief


async def test_an_event_page_has_every_source_quote_label_and_contradiction(world: World) -> None:
    event = world.asha.ok("GET", f"/events/{LARK}")
    price, quality = event["claims"]
    assert (price["basis"], quality["basis"]) == ("independent_evidence", "vendor_statement")
    assert [(q["source"], q["stance"]) for q in quality["quotes"]] == [
        ("Northwind Labs blog", "supports"),
        ("The Model Review", "contradicts"),
    ]
    assert quality["quotes"][1]["quote"] == "It scored below Lark 3 on long documents"
    assert quality["uncertainty"]
    assert len(event["sources"]) == 2
    assert event["reason"] == ASHA.picks[0][1]


async def test_each_person_sees_only_their_own_briefs_and_events(world: World) -> None:
    ashas = world.asha.ok("GET", "/briefs/latest")
    match = ashas["entries"][0]["matches"][0]
    before = world.asha.ok("GET", f"/events/{LARK}")
    for method, path, body in [
        ("GET", f"/briefs/{ashas['id']}", None),
        ("GET", f"/projects/{match['project_id']}/matches", None),
        ("PUT", f"/recommendations/{match['id']}/status", {"status": "ignored"}),
        # An event is shared, but Ben was never shown this one.
        ("GET", f"/events/{PAPER}", None),
        ("POST", f"/events/{PAPER}/opened", None),
        ("PUT", f"/events/{PAPER}/saved", None),
        ("PUT", f"/events/{PAPER}/rating", {"rating": "relevant"}),
    ]:
        assert world.ben.call(method, path, body).status_code == 404, path

    # Both were shown this one. What Ben does with it stays his.
    bens = world.ben.ok("GET", f"/events/{LARK}")
    assert (bens["rating"], bens["saved"], bens["matches"]) == (None, False, [])
    world.ben.ok("PUT", f"/events/{LARK}/rating", {"rating": "not_relevant"})
    world.ben.ok("DELETE", f"/events/{LARK}/rating")
    world.ben.ok("DELETE", f"/events/{LARK}/saved")
    assert world.asha.ok("GET", f"/events/{LARK}") == before


async def test_search_stays_inside_a_persons_own_briefs(world: World) -> None:
    assert found(world.asha) == [LARK, PAPER]
    assert found(world.ben) == [RELAY, LARK]
    assert found(world.ben, "q=prompt") == []
    project = world.asha.ok("GET", "/briefs/latest")["entries"][0]["matches"][0]["project_id"]
    assert found(world.asha, f"project={project}") == [LARK]
    assert found(world.ben, f"project={project}") == []
    filters = world.ben.ok("GET", "/events/filters")
    assert [choice["name"] for choice in filters["projects"]] == ["Support assistant"]
    assert "Sample papers" not in [choice["name"] for choice in filters["sources"]]


async def test_search_by_words_and_filters(world: World) -> None:
    def ids(query: str) -> list[str]:
        return found(world.asha, query)

    assert ids("q=lark") == [LARK]
    assert ids("q=reuse+opening") == [PAPER]  # Another form of the same words
    assert ids("q=LARK+4+pri") == [LARK]  # As typed so far
    assert ids("q=100%25") == ids("q=_") == ids("q=%22%27)(") == []
    assert ids("topic=inference") == [PAPER]
    assert ids(f"source={sample_id('source review')}") == [LARK]
    assert ids("saved=true") == [LARK]
    assert ids("saved=true&topic=inference") == []

    await world.add_brief("asha", LONG_AGO, PAPER, RELAY)
    assert ids("until=2026-03-02") == [PAPER, RELAY]
    assert ids("since=2026-03-03") == [LARK, PAPER]
    assert ids("") == [LARK, PAPER, RELAY]  # Once each, under the latest brief
    for bad in ("q=%00", "since=yesterday", "page=0", "source=1"):
        assert world.asha.call("GET", f"/events?{bad}").status_code == 422, bad


async def test_results_and_past_briefs_come_in_pages(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("signalmind.briefs.reading.RESULTS_PER_PAGE", 1)
    monkeypatch.setattr("signalmind.briefs.reading.BRIEFS_PER_PAGE", 1)
    pages = [world.asha.ok("GET", f"/events?page={page}") for page in (1, 2)]
    assert [(p["results"][0]["event_id"], p["more"]) for p in pages] == [
        (LARK, True),
        (PAPER, False),
    ]
    await world.add_brief("asha", LONG_AGO, RELAY)
    newest = world.asha.ok("GET", "/briefs")
    assert newest["more"]
    older = world.asha.ok("GET", f"/briefs?before={newest['briefs'][0]['brief_date']}")
    assert [b["titles"] for b in older["briefs"]] == [["Earlier words, part 1"]]
    assert not older["more"]


@pytest.mark.parametrize(
    ("status", "wait"), [("draft", -1), ("in_review", -1), ("expired", -1), ("ready", 1)]
)
async def test_a_brief_shows_only_when_it_is_approved_and_due(
    world: World, status: str, wait: int
) -> None:
    before = world.asha.ok("GET", "/briefs")
    brief_id = await world.add_brief("asha", date(2027, 12, 1), RELAY, status=status, wait=wait)
    assert world.asha.ok("GET", "/briefs") == before
    assert world.asha.ok("GET", "/briefs/latest")["id"] != brief_id
    assert world.asha.call("GET", f"/briefs/{brief_id}").status_code == 404
    assert world.asha.call("GET", f"/events/{RELAY}").status_code == 404
    assert RELAY not in found(world.asha)


async def test_someone_with_no_briefs_gets_empty_pages(site: Site, engine: AsyncEngine) -> None:
    await load_sample_data(engine)
    new = await site.invited("new@example.com")
    assert new.ok("GET", "/briefs/latest") is None
    assert new.ok("GET", "/briefs") == {"briefs": [], "more": False}
    assert new.ok("GET", "/events") == {"results": [], "more": False}
    assert new.ok("GET", "/events/filters") == {"topics": [], "sources": [], "projects": []}


async def test_ratings_from_email_and_web_land_in_one_place(world: World) -> None:
    async with workspace_session(world.engine, world.workspaces["asha"]) as session:
        member_id = (await session.scalars(select(Member.id))).one()
        assert await rate_event(session, member_id, UUID(LARK), "not_relevant", "email")
    entry = world.asha.ok("GET", "/briefs/latest")["entries"][0]
    assert entry["rating"] == "not_relevant"

    rating = {"rating": "skipped", "brief_item_id": entry["id"]}
    world.asha.ok("PUT", f"/events/{LARK}/rating", rating)
    assert world.asha.ok("GET", f"/events/{LARK}")["rating"] == "skipped"
    world.asha.ok("DELETE", f"/events/{LARK}/rating")
    assert world.asha.ok("GET", f"/events/{LARK}")["rating"] is None


async def test_save_and_unsave(world: World) -> None:
    for _ in range(2):
        world.asha.ok("PUT", f"/events/{PAPER}/saved")
        assert found(world.asha, "saved=true") == [LARK, PAPER]
    world.asha.ok("DELETE", f"/events/{PAPER}/saved")
    assert found(world.asha, "saved=true") == [LARK]


async def test_a_match_keeps_the_history_of_its_decisions(world: World) -> None:
    async with workspace_session(world.engine, world.workspaces["asha"]) as session:
        await session.execute(update(Recommendation).values(status="new"))
    match = world.asha.ok("GET", f"/events/{LARK}")["matches"][0]
    path = f"/recommendations/{match['id']}/status"

    world.asha.ok("POST", f"/events/{LARK}/opened")
    for status in ("accepted", "accepted", "ignored"):
        world.asha.ok("PUT", path, {"status": status})
    world.asha.ok("POST", f"/events/{LARK}/opened")  # Does not undo a decision

    [listed] = world.asha.ok("GET", f"/projects/{match['project_id']}/matches")
    assert (listed["event_id"], listed["status"]) == (LARK, "ignored")
    # The first is from the sample data.
    assert [change["status"] for change in listed["history"]] == [
        "investigating",
        "seen",
        "accepted",
        "ignored",
    ]
    for bad in ("new", "done"):
        assert world.asha.call("PUT", path, {"status": bad}).status_code == 422
    assert world.asha.call("GET", f"/projects/{uuid4()}/matches").status_code == 404


async def test_a_past_brief_keeps_its_words_and_says_that_the_event_changed(world: World) -> None:
    async with system_session(world.engine) as session:
        event = await session.get_one(Event, UUID(LARK))
        event.title, event.revision = "Lark 4 withdrawn", 2
    entry = world.asha.ok("GET", "/briefs/latest")["entries"][0]
    assert entry["title"] == "Northwind releases Lark 4 at a lower price"
    assert entry["changed_since"]
    assert world.asha.ok("GET", f"/events/{LARK}")["title"] == "Lark 4 withdrawn"


@pytest.mark.parametrize(
    ("url", "result"),
    [
        ("https://example.com/a", "https://example.com/a"),
        ("javascript:alert(1)", None),
        ("data:text/html,x", None),
        ("http://[bad", None),
    ],
)
def test_only_web_addresses_become_links(url: str, result: Any) -> None:
    assert openable(url) == result


async def test_a_signed_in_person_can_be_given_the_sample_briefs(
    site: Site, engine: AsyncEngine
) -> None:
    await load_sample_data(engine)
    assert not await give_sample_briefs(engine, "new@example.com")
    new = await site.invited("new@example.com")
    # A topic that the sample also follows
    new.ok("PATCH", "/account", {"job_role": "Engineer", "topics": ["models"]})
    for _ in range(2):
        assert await give_sample_briefs(engine, "New@Example.com")
    assert len(new.ok("GET", "/briefs/latest")["entries"]) == 2
