"""Links that a person adds by hand."""

from typing import Any

import pytest

from .signed_in import Site

LINK = {"address": " example.com/guide?a=1#top ", "title": " A guide ", "note": " For Monday "}


async def test_a_link_keeps_its_title_address_and_note(site: Site) -> None:
    asha = await site.invited("asha@example.com")
    added = asha.ok("POST", "/links", LINK)
    assert added == {
        "id": added["id"],
        "address": "https://example.com/guide?a=1#top",
        "title": "A guide",
        "note": "For Monday",
    }
    second = asha.ok("POST", "/links", {"address": "http://b.example", "title": "B", "note": " "})
    assert second["note"] is None
    assert asha.ok("GET", "/links") == [second, added]

    asha.ok("DELETE", f"/links/{added['id']}")
    assert asha.ok("GET", "/links") == [second]


async def test_another_person_cannot_see_or_remove_a_link(site: Site) -> None:
    asha, ben = await site.invited("asha@example.com"), await site.invited("ben@example.com")
    added = asha.ok("POST", "/links", LINK)
    assert ben.ok("GET", "/links") == []
    ben.call("DELETE", f"/links/{added['id']}")
    assert asha.ok("GET", "/links") == [added]


@pytest.mark.parametrize(
    "change",
    [
        {"address": "javascript:alert(1)"},
        {"address": "javascript://example.com/%0aalert(1)"},
        {"address": "file:///etc/passwd"},
        {"address": "not an address"},
        {"address": "word"},
        {"address": "https://example.com:port/"},
        {"address": "https://[broken"},
        {"address": "https://example.com/" + "a" * 2000},
        {"title": " "},
        {"title": "a\x00b"},
        {"note": "a" * 2001},
        {"event_id": "7f3f1c1e-0000-4000-8000-000000000000"},
    ],
)
async def test_a_bad_link_is_refused(site: Site, change: dict[str, Any]) -> None:
    asha = await site.invited("asha@example.com")
    assert asha.call("POST", "/links", LINK | change).status_code == 422
    assert asha.ok("GET", "/links") == []
