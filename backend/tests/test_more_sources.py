"""arXiv, Hugging Face and YouTube: paging, limits, errors, and what is kept.

The recorded answers follow each site's documentation, with invented words. arXiv's also has the
shape of answers that arXiv really gave.
"""

import json
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx2
import pytest
from pydantic import SecretStr

from signalmind.jobs import JobFailure
from signalmind.sources import Batch, FoundItem, Source
from signalmind.sources.arxiv import ArxivConnector, arxiv_url
from signalmind.sources.fetch import Fetcher
from signalmind.sources.hugging_face import (
    TRENDING_MODELS,
    TRENDING_PAPERS,
    HuggingFaceConnector,
)
from signalmind.sources.youtube import YouTubeConnector

RECORDED = Path(__file__).parent / "recorded"
NOW = datetime.now(UTC)


class Web:
    """Gives the prepared answers in turn, and remembers what was asked."""

    def __init__(self, *answers: httpx2.Response) -> None:
        self.answers = list(answers)
        self.asked: list[httpx2.Request] = []

    def __call__(self, request: httpx2.Request) -> httpx2.Response:
        self.asked.append(request)
        return self.answers.pop(0)

    def query(self, number: int) -> dict[str, str]:
        return dict(self.asked[number].url.params)


def ok(body: Any, **headers: str) -> httpx2.Response:
    content = body if isinstance(body, bytes) else json.dumps(body).encode()
    return httpx2.Response(200, content=content, headers=headers)


# arXiv

PAPERS_URL = arxiv_url("cs.LG", "LLM inference", "speculative decoding")


def arxiv_page(total: int, *numbers: int) -> httpx2.Response:
    entries = "".join(
        f"<entry><id>http://arxiv.org/abs/2612.{number:05}v1</id><title>Paper {number}</title>"
        "<summary>Text</summary><published>2026-12-26T18:30:00Z</published></entry>"
        for number in numbers
    )
    return ok(
        '<feed xmlns="http://www.w3.org/2005/Atom"'
        ' xmlns:opensearch="http://a9.com/-/spec/opensearch/1.1/">'
        f"<opensearch:totalResults>{total}</opensearch:totalResults>{entries}</feed>".encode()
    )


async def poll_arxiv(
    web: Web,
    url: str = PAPERS_URL,
    last: datetime | None = None,
    sleep: Callable[[float], Any] | None = None,
) -> Batch:
    async def no_wait(seconds: float) -> None:
        pass

    async with Fetcher(httpx2.MockTransport(web)) as fetcher:
        connector = ArxivConnector(fetcher, sleep or no_wait)
        return await connector.fetch(Source(url=url, position={}, last_succeeded_at=last))


async def test_arxiv_gives_the_abstract_and_a_link_without_a_version() -> None:
    web = Web(ok((RECORDED / "arxiv.xml").read_bytes()))
    batch = await poll_arxiv(web)
    assert batch.items[0] == FoundItem(
        external_id="2612.01234",
        url="https://arxiv.org/abs/2612.01234",
        title="Sharing Prompt Openings Across Requests with $p < 0.05$",
        authors=["Dee Example", "Sam Example"],
        published_at=datetime(2026, 12, 26, 18, 30, tzinfo=UTC),
        summary="We reuse work across requests & measure it."
        " The median response time falls by 31% if n < 8.",
    )
    assert batch.items[0].content("full_text")[0] == "summary_only"
    assert len(batch.items) == 2

    assert web.asked[0].url.host == "export.arxiv.org"
    search = web.query(0)["search_query"]
    assert search.startswith(
        'cat:cs.LG AND (ti:"LLM inference" OR abs:"LLM inference"'
        ' OR ti:"speculative decoding" OR abs:"speculative decoding") AND submittedDate:['
    )


async def test_arxiv_waits_three_seconds_before_every_request() -> None:
    web = Web(arxiv_page(230, *range(100)), arxiv_page(230, *range(100, 200)), arxiv_page(230, 200))
    steps: list[tuple[float, int]] = []

    async def sleep(seconds: float) -> None:
        steps.append((seconds, len(web.asked)))

    batch = await poll_arxiv(web, sleep=sleep)
    assert steps == [(3, 0), (3, 1), (3, 2)]
    assert [web.query(number)["start"] for number in range(3)] == ["0", "100", "200"]
    assert len(batch.items) == 201


async def test_a_very_broad_arxiv_search_stops_at_the_newest_papers() -> None:
    web = Web(*(arxiv_page(9000, number) for number in range(5)))
    assert len((await poll_arxiv(web)).items) == 5
    assert web.answers == []


@pytest.mark.parametrize(
    ("last_poll", "days"),
    [(None, 7), (timedelta(days=1), 8), (timedelta(days=10), 17), (timedelta(days=90), 30)],
)
async def test_arxiv_looks_back_over_papers_that_appear_late(
    last_poll: timedelta | None, days: int
) -> None:
    web = Web(arxiv_page(0))
    batch = await poll_arxiv(web, last=NOW - last_poll if last_poll else None)
    assert batch.items == []
    since = web.query(0)["search_query"].rpartition("[")[2].split(" TO ")[0]
    found = NOW - datetime.strptime(since, "%Y%m%d%H%M").replace(tzinfo=UTC)
    assert abs(found - timedelta(days=days)) < timedelta(minutes=3)


@pytest.mark.parametrize(
    ("answer", "message", "retry"),
    [
        (arxiv_page(230), "empty page", True),
        (ok(b"<html>Busy</html>"), "not a list of papers", True),
        (httpx2.Response(503, headers={"Retry-After": "60"}), "status 503", True),
        (httpx2.Response(400), "status 400", False),
    ],
)
async def test_arxiv_failures(answer: httpx2.Response, message: str, retry: bool) -> None:
    with pytest.raises(JobFailure, match=message) as failure:
        await poll_arxiv(Web(answer))
    assert failure.value.retry is retry


@pytest.mark.parametrize(
    "url",
    [
        "https://arxiv.org/list/cs.LG/recent",
        "https://arxiv.org.evil.example/list/cs.LG/recent?keywords=a",
        "https://arxiv.org/list/cs.LG/new?keywords=a",
        arxiv_url("cs.LG", 'a" OR all:"b'),
        arxiv_url("cs.LG", "a", ""),
    ],
)
async def test_only_a_category_with_plain_keywords_reaches_arxiv(url: str) -> None:
    with pytest.raises(JobFailure, match="not an arXiv category"):
        await poll_arxiv(Web(), url=url)


# Hugging Face


async def poll_hugging_face(web: Web, url: str) -> list[FoundItem]:
    async with Fetcher(httpx2.MockTransport(web)) as fetcher:
        batch = await HuggingFaceConnector(fetcher).fetch(Source(url=url, position={}))
    return list(batch.items)


async def test_trending_models_hold_the_listed_facts_and_no_counts() -> None:
    web = Web(ok((RECORDED / "hugging_face_models.json").read_bytes()))
    model, bare = await poll_hugging_face(web, TRENDING_MODELS)
    assert model == FoundItem(
        external_id="northwind/lark-4-mini",
        url="https://huggingface.co/northwind/lark-4-mini",
        title="northwind/lark-4-mini",
        authors=["northwind"],
        published_at=datetime(2026, 12, 20, 10, tzinfo=UTC),
        summary="Task: text-generation\nLibrary: transformers\nLicence: apache-2.0\n"
        "Based on: northwind/lark-4\nAccess: on request",
    )
    assert bare.content("summary_only") == ("metadata_only", None)
    assert web.query(0)["sort"] == "trendingScore"


async def test_trending_models_stop_after_two_pages() -> None:
    def page(name: str) -> httpx2.Response:
        following = "https://huggingface.co/api/models?cursor=abc"
        return ok([{"id": f"northwind/{name}"}], Link=f'<{following}>; rel="next"')

    web = Web(page("a"), page("b"), page("c"))
    items = await poll_hugging_face(web, TRENDING_MODELS)
    assert [item.title for item in items] == ["northwind/a", "northwind/b"]
    assert web.query(1) == {"cursor": "abc"}


async def test_the_next_page_must_be_on_hugging_face() -> None:
    web = Web(ok([], Link='<https://evil.example/api/models?x>; rel="next"'))
    with pytest.raises(JobFailure, match="somewhere else"):
        await poll_hugging_face(web, TRENDING_MODELS)
    assert len(web.asked) == 1


async def test_a_trending_paper_has_the_same_address_as_on_arxiv() -> None:
    web = Web(ok((RECORDED / "hugging_face_papers.json").read_bytes()))
    [paper] = await poll_hugging_face(web, TRENDING_PAPERS)
    assert paper == FoundItem(
        external_id="2612.01234",
        url="https://arxiv.org/abs/2612.01234",
        title="Sharing Prompt Openings Across Requests",
        authors=["Dee Example", "Sam Example"],
        published_at=datetime(2026, 12, 26, 18, 30, tzinfo=UTC),
        summary="We reuse work across requests. The median response time falls by 31%.",
    )


async def test_trending_papers_are_read_page_by_page() -> None:
    full = [{"title": "T", "paper": {"id": f"2612.{number:05}"}} for number in range(50)]
    web = Web(ok(full), ok(full[:1]))
    assert len(await poll_hugging_face(web, TRENDING_PAPERS)) == 51
    assert [web.query(number)["p"] for number in range(2)] == ["0", "1"]


async def test_hugging_face_says_when_to_come_back() -> None:
    busy = httpx2.Response(429, headers={"RateLimit": '"api";r=0;t=240'})
    with pytest.raises(JobFailure) as failure:
        await poll_hugging_face(Web(busy), TRENDING_MODELS)
    assert (failure.value.retry, failure.value.retry_after) == (True, timedelta(minutes=4))


async def test_other_hugging_face_answers_and_addresses_are_failures() -> None:
    with pytest.raises(JobFailure, match="expected form"):
        await poll_hugging_face(Web(ok({"error": "x"})), TRENDING_PAPERS)
    with pytest.raises(JobFailure, match="not a Hugging Face list"):
        await poll_hugging_face(Web(), "https://huggingface.co/northwind")


# YouTube

CHANNEL_URL = "https://www.youtube.com/@builds"
CHANNEL = {"items": [{"contentDetails": {"relatedPlaylists": {"likes": "", "uploads": "UUx"}}}]}


def upload(video_id: str, days_old: int | None = 1, privacy: str = "public") -> dict[str, Any]:
    details = {"videoId": video_id}
    if days_old is not None:
        details["videoPublishedAt"] = (NOW - timedelta(days=days_old)).isoformat()
    return {
        "kind": "youtube#playlistItem",
        "snippet": {
            "title": f" Video {video_id}",
            "description": "Not to be kept",
            "channelTitle": "Build With Dee",
        },
        "contentDetails": details,
        "status": {"privacyStatus": privacy},
    }


async def poll_youtube(web: Web, url: str = CHANNEL_URL) -> list[FoundItem]:
    async with Fetcher(httpx2.MockTransport(web)) as fetcher:
        connector = YouTubeConnector(fetcher, SecretStr("k3y"))
        batch = await connector.fetch(Source(url=url, position={}))
    assert batch.position == {}  # Nothing from YouTube is kept outside the items
    return list(batch.items)


async def test_youtube_gives_title_channel_and_link_and_nothing_else() -> None:
    web = Web(ok(CHANNEL), ok({"items": [upload("aaaaaaaaaaa")]}))
    [video] = await poll_youtube(web)
    assert video.published_at
    assert video == FoundItem(
        external_id="aaaaaaaaaaa",
        url="https://www.youtube.com/watch?v=aaaaaaaaaaa",
        title="Video aaaaaaaaaaa",
        authors=["Build With Dee"],
        published_at=video.published_at,
    )
    assert video.content("full_text") == ("metadata_only", None)
    assert web.query(0) == {"part": "contentDetails", "forHandle": "@builds"}
    assert web.query(1)["playlistId"] == "UUx"
    assert all(request.headers["X-Goog-Api-Key"] == "k3y" for request in web.asked)
    assert not any("k3y" in str(request.url) for request in web.asked)


async def test_youtube_pages_until_the_videos_are_no_longer_new() -> None:
    web = Web(
        ok(CHANNEL),
        ok({"items": [upload("aaaaaaaaaaa")], "nextPageToken": "p2"}),
        ok({"items": [upload("bbbbbbbbbbb"), upload("ccccccccccc", 15)], "nextPageToken": "p3"}),
        ok({"items": [upload("ddddddddddd", 16)], "nextPageToken": "p4"}),
    )
    assert [item.external_id for item in await poll_youtube(web)] == ["aaaaaaaaaaa", "bbbbbbbbbbb"]
    assert web.query(2)["pageToken"] == "p2"
    assert web.answers == []


async def test_youtube_stops_after_four_pages() -> None:
    pages = [ok({"items": [upload("aaaaaaaaaaa")], "nextPageToken": "p"}) for _ in range(5)]
    web = Web(ok(CHANNEL), *pages)
    await poll_youtube(web)
    assert len(web.asked) == 5


async def test_private_and_deleted_videos_are_left_out() -> None:
    hidden = [upload("aaaaaaaaaaa", privacy="unlisted"), upload("bbbbbbbbbbb", None, "private")]
    assert await poll_youtube(Web(ok(CHANNEL), ok({"items": hidden}))) == []


async def test_a_channel_can_be_given_by_its_id_and_have_no_videos() -> None:
    channel_id = "UCabcdefghijklmnopqrstUV"
    web = Web(ok(CHANNEL), httpx2.Response(404))
    assert await poll_youtube(web, f"https://www.youtube.com/channel/{channel_id}") == []
    assert web.query(0)["id"] == channel_id


def google_error(status: int, reason: str) -> httpx2.Response:
    error = {"code": status, "message": "x", "errors": [{"reason": reason}]}
    return httpx2.Response(status, json={"error": error})


@pytest.mark.parametrize(
    ("answer", "message", "retry"),
    [
        (google_error(403, "quotaExceeded"), "daily limit is used up", False),
        (google_error(403, "rateLimitExceeded"), "slow down", True),
        (google_error(400, "badRequest"), "status 400", False),
        (google_error(500, "backendError"), "status 500", True),
        (ok({"kind": "youtube#channelListResponse"}), "no such channel", False),
        (ok([1]), "expected form", True),
    ],
)
async def test_youtube_failures(answer: httpx2.Response, message: str, retry: bool) -> None:
    with pytest.raises(JobFailure, match=message) as failure:
        await poll_youtube(Web(answer))
    assert failure.value.retry is retry


@pytest.mark.parametrize(
    "url",
    [
        "https://www.youtube.com/watch?v=aaaaaaaaaaa",
        "https://www.youtube.com/@builds?x=1",
        "https://www.youtube.com.evil.example/@builds",
        "https://www.youtube.com/channel/short",
    ],
)
async def test_only_a_channel_reaches_youtube(url: str) -> None:
    with pytest.raises(JobFailure, match="not a YouTube channel"):
        await poll_youtube(Web(), url)
