"""Papers in one arXiv category that mention any of some keywords, through arXiv's API.

Only what arXiv offers for reuse is read: title, authors, abstract and link. Never the paper.
"""

import asyncio
import io
import logging
import re
from collections.abc import Awaitable, Callable, Mapping
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import parse_qs, urlencode, urlsplit

import feedparser

from signalmind.jobs import JobFailure
from signalmind.sources.cleaning import one_line
from signalmind.sources.connectors import Batch, FoundItem
from signalmind.sources.feeds import entry_date, entry_names, entry_text
from signalmind.sources.fetch import Fetcher, Page
from signalmind.sources.tables import AccessMethod, Source

logger = logging.getLogger(__name__)

CATEGORY = re.compile(r"/list/([a-z-]+(?:\.[A-Za-z-]+)?)/recent", re.ASCII)
KEYWORD = re.compile(r"\w[\w .-]*")
PAPER = re.compile(r"https?://arxiv\.org/abs/([\w.-]+(?:/\w+)?)", re.ASCII)

# https://info.arxiv.org/help/api/tou.html: at most one request every three seconds, one at a
# time, for everything we run together. `tasks.py` lets only one arXiv poll run at once.
SECONDS_BETWEEN_REQUESTS = 3
# arXiv asks that the same search is not repeated more often, because it changes once a day.
POLL_MINUTES = 24 * 60

PAGE_SIZE = 100
# Of a search that finds more, the newest count. Better keywords are the cure.
MOST_PAPERS = 500
# Papers appear days after they were submitted, and later still over a weekend or if a
# moderator looks at them. So each poll looks back over days that were searched before.
LOOK_BACK = timedelta(days=7)
LONGEST_LOOK_BACK = timedelta(days=30)


def arxiv_url(category: str, *keywords: str) -> str:
    """The address of a source. It opens the category's page; arXiv ignores the keywords there."""
    return f"https://arxiv.org/list/{category}/recent?{urlencode({'keywords': ','.join(keywords)})}"


class ArxivConnector:
    access_method: AccessMethod = "api"

    def __init__(
        self, fetcher: Fetcher, sleep: Callable[[float], Awaitable[None]] = asyncio.sleep
    ) -> None:
        self._fetcher = fetcher
        self._sleep = sleep

    async def fetch(self, source: Source) -> Batch:
        search = _search(source, datetime.now(UTC))
        items: list[FoundItem] = []
        start, total = 0, 1
        while start < total:
            # Before the first one too: another arXiv poll may have ended a moment ago.
            await self._sleep(SECONDS_BETWEEN_REQUESTS)
            query = {
                "search_query": search,
                "start": start,
                "max_results": PAGE_SIZE,
                "sortBy": "submittedDate",
                "sortOrder": "descending",
            }
            page = await self._fetcher.get(
                f"https://export.arxiv.org/api/query?{urlencode(query)}", {}
            )
            assert page is not None  # noqa: S101 - only a saved position can give None
            found, total = await asyncio.to_thread(_read_page, page)
            if total > MOST_PAPERS:
                logger.warning(
                    "arXiv search is too broad", extra={"source_id": str(source.id), "found": total}
                )
                total = MOST_PAPERS
            if not found and start < total:
                raise JobFailure("arXiv sent an empty page")  # It does so when it is busy
            items += found
            start += PAGE_SIZE
        return Batch(items, {})


def _search(source: Source, now: datetime) -> str:
    parts = urlsplit(source.url)
    category = CATEGORY.fullmatch(parts.path)
    keywords = [
        keyword.strip() for keyword in parse_qs(parts.query).get("keywords", [""])[0].split(",")
    ]
    if (
        (parts.scheme, parts.netloc) != ("https", "arxiv.org")
        or not category
        or not all(KEYWORD.fullmatch(keyword) for keyword in keywords)
    ):
        raise JobFailure("The address is not an arXiv category with keywords", retry=False)

    # Longer after an outage, so that nothing is missed
    since = max((source.last_succeeded_at or now) - LOOK_BACK, now - LONGEST_LOOK_BACK)
    mentions = " OR ".join(f'ti:"{keyword}" OR abs:"{keyword}"' for keyword in keywords)
    return (
        f"cat:{category[1]} AND ({mentions})"
        f" AND submittedDate:[{since:%Y%m%d%H%M} TO {now:%Y%m%d%H%M}]"
    )


def _read_page(page: Page) -> tuple[list[FoundItem], int]:
    """The papers on one page, and how many the whole search finds."""
    feed = feedparser.parse(
        io.BytesIO(page.body), response_headers={"content-type": page.content_type}
    )
    total = str(feed.feed.get("opensearch_totalresults", ""))
    if not total.isdecimal():
        raise JobFailure("arXiv's answer was not a list of papers")
    if any("/api/errors" in str(entry.get("id", "")) for entry in feed.entries):
        raise JobFailure("arXiv did not understand the search", retry=False)
    return [item for entry in feed.entries if (item := _read_paper(entry))], int(total)


def _read_paper(entry: Mapping[str, Any]) -> FoundItem | None:
    match = PAPER.fullmatch(str(entry.get("id", "")))
    title = one_line(entry_text(entry, "title_detail"))
    if not match or not title:
        return None
    # Without its version, so that a revised paper is an edit and not a new item.
    paper_id = re.sub(r"v\d+$", "", match[1])
    return FoundItem(
        external_id=paper_id,
        url=paper_url(paper_id),
        title=title,
        authors=entry_names(entry),
        published_at=entry_date(entry),
        summary=one_line(entry_text(entry, "summary_detail")) or None,
    )


def paper_url(paper_id: str) -> str:
    return f"https://arxiv.org/abs/{paper_id}"
