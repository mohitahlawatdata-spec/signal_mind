"""RSS and Atom feeds."""

import asyncio
import io
import re
import time
from calendar import timegm
from collections.abc import Mapping
from datetime import UTC, datetime
from typing import Any

import feedparser

from signalmind.jobs import JobFailure
from signalmind.sources.cleaning import html_to_text, is_web_address, one_line, tidy
from signalmind.sources.connectors import Batch, FoundItem
from signalmind.sources.fetch import Fetcher, Page
from signalmind.sources.tables import AccessMethod, Source

# WordPress adds this to the end of every post in its feeds.
WORDPRESS_ENDING = re.compile(r"\s*The post .{1,300} appeared first on .{1,200}\.?\s*$")
# How a text ends when the feed cuts it short.
CUT_SHORT = re.compile(
    r"(\u2026|\.\.\.|(read|see|learn) more|continue reading.{0,300}|read the (full|rest).{0,300})"
    r"[\s\])>\u00bb\u2192.]*$",
    re.IGNORECASE,
)


class FeedConnector:
    access_method: AccessMethod = "feed"

    def __init__(self, fetcher: Fetcher) -> None:
        self._fetcher = fetcher

    async def fetch(self, source: Source) -> Batch:
        page = await self._fetcher.get(source.url, source.position)
        if page is None:
            return Batch((), source.position)
        # In a thread, because a large feed takes long enough to hold up other jobs.
        return Batch(await asyncio.to_thread(read_feed, page), page.position)


def read_feed(page: Page) -> list[FoundItem]:
    # Always a stream: given plain bytes or text, feedparser would try them as a file or URL.
    feed = feedparser.parse(
        io.BytesIO(page.body),
        response_headers={"content-type": page.content_type, "content-location": page.url},
    )
    if not feed.version:
        raise JobFailure("The address does not lead to a feed")
    items = [item for entry in feed.entries if (item := _read_entry(entry))]
    if feed.entries and not items:
        raise JobFailure("No entry in the feed has a link", retry=False)
    return items


def _read_entry(entry: Mapping[str, Any]) -> FoundItem | None:
    link = str(entry.get("link", "")).strip()
    if not is_web_address(link):
        return None  # Without a link we could not show where it came from

    content = max((_plain(part) for part in entry.get("content", ())), key=len, default="")
    summary = entry_text(entry, "summary_detail")
    # Some feeds put an excerpt where the full text belongs. If in doubt it is a summary.
    complete = len(content) > len(summary) or (content and not entry.get("summary_detail"))
    if content and (not complete or CUT_SHORT.search(content)):
        summary = max(content, summary, key=len)
        content = ""

    title = one_line(entry_text(entry, "title_detail"))
    return FoundItem(
        external_id=tidy(str(entry.get("id") or link)),
        url=link,
        title=title or "Untitled",
        authors=entry_names(entry),
        published_at=entry_date(entry),
        full_text=content or None,
        summary=summary or None,
    )


def entry_text(entry: Mapping[str, Any], part: str) -> str:
    return _plain(entry[part]) if entry.get(part) else ""


def _plain(detail: Mapping[str, Any]) -> str:
    value = str(detail.get("value") or "")
    text = tidy(value) if detail.get("type") == "text/plain" else html_to_text(value)
    return WORDPRESS_ENDING.sub("", text)


def entry_names(entry: Mapping[str, Any]) -> list[str]:
    written = str(entry.get("author") or "")
    names = [
        one_line(str(author.get("name") or ""))
        for author in entry.get("authors", ())
        # Given only an email address, feedparser takes the end of it for a name.
        if f"{author.get('email')}{author.get('name')}" not in written
    ]
    # We have no use for an email address in place of a name.
    return list(dict.fromkeys(name for name in names if name and "@" not in name))


def entry_date(entry: Mapping[str, Any]) -> datetime | None:
    parsed: time.struct_time | None = entry.get("published_parsed") or entry.get("updated_parsed")
    try:
        return datetime.fromtimestamp(timegm(parsed), UTC) if parsed else None
    except (ValueError, OverflowError, OSError):
        return None
