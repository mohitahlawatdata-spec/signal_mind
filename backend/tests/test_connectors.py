"""Reading feeds and GitHub releases, and the cleaning they share.

The files in `recorded` have the shape of real answers, with invented words.
"""

from datetime import UTC, datetime
from pathlib import Path

import httpx2
import pytest
from pydantic import SecretStr

from signalmind.jobs import JobFailure
from signalmind.sources import FoundItem, Source
from signalmind.sources.cleaning import clean_url, fingerprint, html_to_text, tidy
from signalmind.sources.feeds import FeedConnector, read_feed
from signalmind.sources.fetch import Fetcher, Page
from signalmind.sources.github import GitHubReleasesConnector

RECORDED = Path(__file__).parent / "recorded"


def feed(body: bytes, content_type: str = "application/xml") -> list[FoundItem]:
    return read_feed(Page(body, content_type, "https://northwind.example/feed", {}))


def test_rss_items_are_marked_by_how_much_text_the_feed_gives() -> None:
    full, excerpt, short = feed((RECORDED / "wordpress.xml").read_bytes())

    assert full.external_id == "https://northwind.example/?p=41"
    assert full.title == "Introducing Lark 4 & Lark 4 Mini"
    assert full.authors == ["Dee Example"]
    assert full.published_at == datetime(2026, 12, 27, 4, 0, tzinfo=UTC)
    text = "Lark 4 is available today.\nIt costs 40% less.\n- Faster\n- Smaller"
    assert full.content("full_text") == ("full_text", text)
    assert full.content("summary_only")[0] == "summary_only"
    assert full.content("metadata_only") == ("metadata_only", None)

    assert excerpt.content("full_text") == (
        "summary_only",
        "We changed something, and here is a little more about it. Continue reading",
    )
    assert short.content("full_text") == ("summary_only", "One sentence about it.")
    assert (short.authors, short.published_at) == ([], None)


def test_atom_entries_are_read_with_their_relative_links() -> None:
    [entry] = feed((RECORDED / "atom.xml").read_bytes(), "application/atom+xml")
    assert entry == FoundItem(
        external_id="tag:review.example,2026:lark-4",
        url="https://review.example/lark-4-tested",
        title="Lark 4, tested",
        authors=["Sam Example"],
        published_at=datetime(2026, 12, 27, 8, tzinfo=UTC),
        full_text="We ran 1,200 prompts.\nThe bill was 38% lower.",
    )


def test_a_page_that_is_not_a_feed_is_a_failure_and_an_empty_feed_is_not() -> None:
    with pytest.raises(JobFailure, match="does not lead to a feed"):
        feed(b"<html><body>Down for maintenance</body></html>", "text/html")
    assert feed(b'<rss version="2.0"><channel><title>New</title></channel></rss>') == []


def test_a_feed_cannot_blow_up_or_read_our_files() -> None:
    nested = "".join(f'<!ENTITY e{n} "{f"&e{n - 1};" * 20}">' for n in range(1, 9))
    item = "<item><title>{}</title><link>https://x.example/1</link></item>"
    hostile = (
        f'<!DOCTYPE rss [<!ENTITY e0 "{"x" * 1000}">{nested}'
        '<!ENTITY file SYSTEM "file:///etc/passwd">]>'
        f'<rss version="2.0"><channel>{item.format("&e8;")}{item.format("&file;")}</channel></rss>'
    )
    read = feed(hostile.encode())
    assert len(str(read)) < 10_000
    assert "root:" not in str(read)


async def test_a_feed_is_not_read_again_until_it_changes() -> None:
    def answer(request: httpx2.Request) -> httpx2.Response:
        if request.headers.get("If-None-Match"):
            return httpx2.Response(304)
        body = (RECORDED / "atom.xml").read_bytes()
        return httpx2.Response(200, headers={"ETag": "W/1"}, content=body)

    source = Source(url="https://review.example/feed", position={})
    async with Fetcher(httpx2.MockTransport(answer)) as fetcher:
        connector = FeedConnector(fetcher)
        first = await connector.fetch(source)
        source.position = first.position
        second = await connector.fetch(source)
    assert (len(first.items), first.position) == (1, {"etag": "W/1"})
    assert (len(second.items), second.position) == (0, {"etag": "W/1"})


async def github(
    body: bytes, url: str = "https://github.com/relay/relay-sdk", token: str | None = None
) -> tuple[httpx2.Request, list[FoundItem]]:
    asked: list[httpx2.Request] = []

    def answer(request: httpx2.Request) -> httpx2.Response:
        asked.append(request)
        return httpx2.Response(200, content=body)

    async with Fetcher(httpx2.MockTransport(answer)) as fetcher:
        connector = GitHubReleasesConnector(fetcher, SecretStr(token) if token else None)
        batch = await connector.fetch(Source(name="Relay SDK", url=url, position={}))
    return asked[0], list(batch.items)


async def test_github_releases_leave_out_drafts_and_hidden_comments() -> None:
    request, items = await github((RECORDED / "releases.json").read_bytes(), token="t0ken")  # noqa: S106
    assert str(request.url) == ("https://api.github.com/repos/relay/relay-sdk/releases?per_page=30")
    assert request.headers["Authorization"] == "Bearer t0ken"

    candidate, release = items
    assert candidate.title == "Relay SDK v2.5.0-rc.1 (pre-release)"
    assert candidate.content("full_text") == ("metadata_only", None)
    assert release == FoundItem(
        external_id="9002",
        url="https://github.com/relay/relay-sdk/releases/tag/v2.4.1",
        title="Relay SDK 2.4.1",
        authors=["dee-example"],
        published_at=datetime(2026, 12, 26, 10, 5, tzinfo=UTC),
        full_text="## Fixes\n\n- Tokens are no longer written to logs",
    )


async def test_github_works_without_a_token() -> None:
    request, items = await github(b"[]")
    assert "Authorization" not in request.headers
    assert items == []


async def test_an_unexpected_answer_from_github_is_a_failure() -> None:
    with pytest.raises(JobFailure, match="not a list of releases"):
        await github(b'{"message": "hello"}')


@pytest.mark.parametrize(
    "url",
    [
        "https://github.com/relay",
        "https://github.com/relay/../user",
        "https://github.com/relay/sdk/issues",
        "https://github.com/relay/sdk?x=1",
        "https://github.com.evil.example/relay/sdk",
    ],
)
async def test_only_a_repository_address_reaches_github(url: str) -> None:
    with pytest.raises(JobFailure, match="not a GitHub repository"):
        await github(b"[]", url=url)


@pytest.mark.parametrize(
    ("url", "expected"),
    [
        ("HTTP://Blog.Example:80/Post/?utm_source=x&b=2&a=1#top", "https://blog.example/Post?a=1&b=2"),
        ("https://blog.example/", "https://blog.example"),
        ("https://blog.example:8443/p?fbclid=1&q=caf%C3%A9", "https://blog.example:8443/p?q=caf%C3%A9"),
        ("https://blog.example/p?utmost=1", "https://blog.example/p?utmost=1"),
    ],
)  # fmt: skip
def test_one_page_has_one_clean_address(url: str, expected: str) -> None:
    assert clean_url(url) == expected
    assert clean_url(expected) == expected


def test_text_is_cleaned_without_losing_words() -> None:
    assert html_to_text("a &lt;b&gt; <i>c</i>d<p>e\n f</p>") == "a <b> cd\ne f"
    assert tidy("a\x00b\u200bc\r\n\r\n\r\n\r\nd\ud800 ") == "abc\n\nd"
    assert fingerprint("T", "a  b\nc") == fingerprint("T", "a b c") != fingerprint("T", "a b")
