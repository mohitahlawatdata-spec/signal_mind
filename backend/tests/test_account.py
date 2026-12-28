from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

import pytest
from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncEngine

from signalmind.accounts import Profile, next_brief_at
from signalmind.db import system_session
from signalmind.sources import BadAddress, Source, SourcePolicy, UserSourceKind
from signalmind.sources.addresses import tidy_address

from .signed_in import Site

ANSWERS = {
    "job_role": "AI engineer",
    "skill_level": "advanced",
    "minutes_per_brief": 5,
    "time_zone": "Asia/Kolkata",
    "brief_frequency": "daily",
    "brief_hour": 7,
    "brief_weekday": 1,
    "topics": ["models", "agents"],
}


async def test_onboarding_from_first_visit_to_first_brief(site: Site) -> None:
    asha = await site.invited("asha@example.com")
    assert asha.ok("GET", "/account")["next_brief_at"] is None
    assert asha.call("POST", "/account/finish-onboarding").status_code == 409

    # Each step saves on its own, so stopping halfway loses nothing.
    asha.ok("PATCH", "/account", {"job_role": " AI engineer ", "skill_level": "advanced"})
    asha.ok("PATCH", "/account", {"topics": ["models", "agents", "models"]})
    asha.ok(
        "PATCH", "/account", {k: v for k, v in ANSWERS.items() if k not in ("job_role", "topics")}
    )
    account = asha.ok("POST", "/account/finish-onboarding")
    assert account["onboarded"]
    assert {key: account[key] for key in ANSWERS} == ANSWERS | {"topics": ["agents", "models"]}
    # 07:00 in India is 01:30 UTC.
    assert account["next_brief_at"].endswith("T01:30:00Z")
    assert asha.ok("GET", "/account") == account


async def test_a_changed_setting_applies_to_the_next_brief(site: Site) -> None:
    asha = await site.invited("asha@example.com")
    asha.ok("PATCH", "/account", ANSWERS)
    asha.ok("POST", "/account/finish-onboarding")
    changed = asha.ok(
        "PATCH",
        "/account",
        {"brief_hour": 18, "brief_frequency": "weekly", "brief_weekday": 5, "topics": ["data"]},
    )
    moment = datetime.fromisoformat(changed["next_brief_at"])
    assert (moment.isoweekday(), moment.hour, moment.minute) == (5, 12, 30)
    assert changed["topics"] == ["data"]
    assert changed["job_role"] == "AI engineer"


@pytest.mark.parametrize(
    "change",
    [
        {"job_role": "  "},
        {"job_role": "a\x00b"},
        {"job_role": None},
        {"skill_level": "wizard"},
        {"minutes_per_brief": 0},
        {"time_zone": "Mars/Olympus"},
        {"time_zone": "../../etc/passwd"},
        {"brief_hour": 24},
        {"brief_weekday": 0},
        {"topics": []},
        {"topics": ["gardening"]},
        {"email": "other@example.com"},
        {"onboarded_at": "2026-01-01T00:00:00Z"},
    ],
)
async def test_a_bad_setting_is_refused(site: Site, change: dict[str, Any]) -> None:
    asha = await site.invited("asha@example.com")
    before = asha.ok("GET", "/account")
    assert asha.call("PATCH", "/account", change).status_code == 422
    assert asha.ok("GET", "/account") == before


async def test_browsers_older_time_zone_names_work(site: Site) -> None:
    """Chrome calls Asia/Kolkata "Asia/Calcutta", which some systems no longer list."""
    asha = await site.invited("asha@example.com")
    asha.ok("PATCH", "/account", ANSWERS | {"time_zone": "Asia/Calcutta"})
    account = asha.ok("POST", "/account/finish-onboarding")
    assert account["next_brief_at"].endswith("T01:30:00Z")


@pytest.mark.parametrize(
    ("settings", "after", "expected"),
    [
        # The hour has passed, is still ahead, or is exactly now.
        ({"brief_hour": 8}, "2027-01-04T09:00+00:00", "2027-01-05T08:00+00:00"),
        ({"brief_hour": 8}, "2027-01-04T07:59+00:00", "2027-01-04T08:00+00:00"),
        ({"brief_hour": 8}, "2027-01-04T08:00+00:00", "2027-01-05T08:00+00:00"),
        # Their date is already tomorrow.
        (
            {"time_zone": "Asia/Kolkata", "brief_hour": 1},
            "2027-01-04T19:00+00:00",
            "2027-01-04T19:30+00:00",
        ),
        # Weekly on Monday, asked just after this Monday's.
        (
            {"brief_frequency": "weekly", "brief_weekday": 1, "brief_hour": 8},
            "2027-01-04T08:30+00:00",
            "2027-01-11T08:00+00:00",
        ),
        # 08:00 in New York moves an hour in UTC when the clocks change on 14 March 2027.
        (
            {"time_zone": "America/New_York", "brief_hour": 8},
            "2027-03-13T14:00+00:00",
            "2027-03-14T12:00+00:00",
        ),
        # 02:00 does not exist that day, so 03:00.
        (
            {"time_zone": "America/New_York", "brief_hour": 2},
            "2027-03-13T14:00+00:00",
            "2027-03-14T07:00+00:00",
        ),
        # 01:00 happens twice on 7 November 2027. After the first, the next is tomorrow's.
        (
            {"time_zone": "America/New_York", "brief_hour": 1},
            "2027-11-07T05:00+00:00",
            "2027-11-08T06:00+00:00",
        ),
    ],
)
def test_next_brief_time(settings: dict[str, Any], after: str, expected: str) -> None:
    defaults = {"time_zone": "UTC", "brief_frequency": "daily", "brief_hour": 8, "brief_weekday": 1}
    moment = next_brief_at(Profile(**(defaults | settings)), datetime.fromisoformat(after))
    assert moment == datetime.fromisoformat(expected)
    assert moment.tzinfo is UTC


async def test_follow_and_remove_sources(site: Site, engine: AsyncEngine) -> None:
    async with system_session(engine) as session:
        reviewed = Source(kind="feed", name="Reviewed", url="https://a.example/feed", enabled=True)
        session.add(reviewed)
        await session.flush()
        session.add(
            SourcePolicy(
                source_id=reviewed.id,
                access_method="feed",
                may_store="full_text",
                model_may_process=True,
                attribution="A",
                terms_url="https://a.example/terms",
                checked_on=datetime.now(UTC).date(),
            )
        )
    asha = await site.invited("asha@example.com")
    ben = await site.invited("ben@example.com")

    [offered] = asha.ok("GET", "/account/sources")
    assert (offered["name"], offered["followed"], offered["status"]) == (
        "Reviewed",
        False,
        "collecting",
    )
    for _ in range(2):
        asha.ok("PUT", f"/account/sources/{offered['id']}")
        asha.ok(
            "POST", "/account/sources", {"kind": "feed", "address": "b.example.com/feed?key=1#x"}
        )
    added, followed = asha.ok("GET", "/account/sources")
    assert followed["followed"]
    assert (added["name"], added["url"], added["status"]) == (
        "b.example.com",
        "https://b.example.com/feed?key=1",
        "in_review",
    )

    # An address that someone added can be private: Ben neither sees it nor can follow its ID.
    assert [source["name"] for source in ben.ok("GET", "/account/sources")] == ["Reviewed"]
    assert ben.call("PUT", f"/account/sources/{added['id']}").status_code == 404
    assert ben.call("PUT", f"/account/sources/{uuid4()}").status_code == 404
    ben.ok("DELETE", f"/account/sources/{added['id']}")
    assert len(asha.ok("GET", "/account/sources")) == 2

    # What the person added starts switched off, so nothing is fetched before a review.
    async with system_session(engine) as session:
        source = await session.get_one(Source, added["id"])
        assert not source.enabled
        await session.execute(update(Source).values(enabled=False))
    assert {s["status"] for s in asha.ok("GET", "/account/sources")} == {"off", "in_review"}

    for source_id in (added["id"], offered["id"]):
        asha.ok("DELETE", f"/account/sources/{source_id}")
    assert asha.ok("GET", "/account/sources") == []


async def test_following_stops_at_the_limit(site: Site, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("signalmind.accounts.routes.MAX_SOURCES", 1)
    asha = await site.invited("asha@example.com")
    one, two = ({"kind": "github_releases", "address": f"owner/{name}"} for name in "ab")
    asha.ok("POST", "/account/sources", one)
    assert asha.call("POST", "/account/sources", two).status_code == 409
    asha.ok("POST", "/account/sources", one)


async def test_a_bad_address_gets_a_reason(site: Site) -> None:
    asha = await site.invited("asha@example.com")
    response = asha.call("POST", "/account/sources", {"kind": "feed", "address": "http://10.0.0.1"})
    assert response.status_code == 422
    assert response.json()["detail"] == "That address is not on the public web."
    arxiv = {"kind": "arxiv", "address": "https://arxiv.org"}
    assert asha.call("POST", "/account/sources", arxiv).status_code == 422


@pytest.mark.parametrize(
    ("kind", "address", "name", "url"),
    [
        ("feed", " Example.com ", "example.com", "https://example.com/"),
        (
            "feed",
            "HTTP://WWW.Example.com:80/A?b=C#d",
            "example.com",
            "http://www.example.com/A?b=C",
        ),
        ("feed", "https://bücher.example/rss", "xn--bcher-kva.example", None),
        (
            "github_releases",
            "OpenAI/Whisper",
            "openai/whisper",
            "https://github.com/openai/whisper",
        ),
        (
            "github_releases",
            "https://www.github.com/a/b.js.git",
            "a/b.js",
            "https://github.com/a/b.js",
        ),
        ("github_releases", "github.com/a/b/releases/", "a/b", "https://github.com/a/b"),
        ("youtube", "@SomeOne", "@someone", "https://www.youtube.com/@someone"),
        (
            "youtube",
            "https://m.youtube.com/@SomeOne/videos",
            "@someone",
            "https://www.youtube.com/@someone",
        ),
        (
            "youtube",
            "youtube.com/channel/UCabcdefghijklmnopqrstUV",
            "YouTube channel UCabcdefghijklmnopqrstUV",
            "https://www.youtube.com/channel/UCabcdefghijklmnopqrstUV",
        ),
    ],
)
def test_one_source_has_one_address(
    kind: UserSourceKind, address: str, name: str, url: str | None
) -> None:
    tidy = tidy_address(kind, address)
    assert tidy[0] == name
    if url:
        assert tidy[1] == url
    assert tidy_address(kind, tidy[1]) == tidy


@pytest.mark.parametrize(
    ("kind", "address"),
    [
        ("feed", "ftp://example.com/feed"),
        ("feed", "file:///etc/passwd"),
        ("feed", "javascript:alert(1)"),
        ("feed", "https://user:pass@example.com/feed"),
        ("feed", "http://localhost/feed"),
        ("feed", "http://db/feed"),
        ("feed", "http://127.0.0.1/feed"),
        ("feed", "http://169.254.169.254/latest/meta-data"),
        ("feed", "http://[::1]/feed"),
        ("feed", "http://2130706433/"),
        ("feed", "http://printer.local/feed"),
        ("feed", "https://example.com:5432/feed"),
        ("feed", "https://example.com:99999/feed"),
        ("feed", "https://example.com/a b"),
        ("feed", "https://" + "a" * 2000 + ".com"),
        ("feed", "https://a..example.com"),
        ("github_releases", "https://github.com/only-owner"),
        ("github_releases", "https://github.com.example.com/a/b"),
        ("youtube", "https://youtube.com/watch?v=abc"),
        ("youtube", "https://example.com/@someone"),
    ],
)
def test_an_unusable_address_is_refused(kind: UserSourceKind, address: str) -> None:
    with pytest.raises(BadAddress):
        tidy_address(kind, address)
