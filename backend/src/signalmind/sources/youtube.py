"""New videos of a YouTube channel: title, channel and link, through YouTube's API.

YouTube's rules set these items apart. They hold no description or transcript, no model reads
them, they are never merged with other sources or ranked, and they are deleted within 30 days.
"""

import re
from collections.abc import Collection
from datetime import UTC, date, datetime, timedelta
from urllib.parse import unquote, urlencode, urlsplit
from uuid import UUID

from pydantic import BaseModel, Field, SecretStr, ValidationError
from sqlalchemy import select

from signalmind.db import SystemSession
from signalmind.jobs import JobFailure
from signalmind.sources.cleaning import one_line
from signalmind.sources.connectors import Batch, FoundItem
from signalmind.sources.fetch import Fetcher, Page, SiteRefused
from signalmind.sources.tables import AccessMethod, Source, SourcePolicy

API = "https://www.googleapis.com/youtube/v3"
CHANNEL = re.compile(r"/channel/(UC[\w-]{22})", re.ASCII)
HANDLE = re.compile(r"/(@[\w.·-]{3,30})")
VIDEO_ID = re.compile(r"[\w-]{11}", re.ASCII)

# A poll costs 2 units of the 10,000 a day that Google gives, so this is enough for about
# 1,200 channels.
POLL_MINUTES = 6 * 60
PAGE_SIZE = 50
MOST_PAGES = 4
# Well under `KEEP_DAYS`, so that a video is not found again after it was deleted.
NEW_FOR = timedelta(days=14)

TERMS = "https://developers.google.com/youtube/terms/developer-policies"
KEEP_DAYS = 30
CHECKED_ON = date(2026, 12, 28)


class RelatedPlaylists(BaseModel):
    uploads: str = ""


class ChannelDetails(BaseModel):
    related: RelatedPlaylists = Field(alias="relatedPlaylists")


class Channel(BaseModel):
    details: ChannelDetails = Field(alias="contentDetails")


class Channels(BaseModel):
    items: list[Channel] = []


class Snippet(BaseModel):
    title: str = ""
    channel: str = Field("", alias="channelTitle")


class VideoDetails(BaseModel):
    video_id: str = Field(alias="videoId")
    # Missing if the video was deleted or made private
    published_at: datetime | None = Field(None, alias="videoPublishedAt")


class Status(BaseModel):
    privacy: str = Field("", alias="privacyStatus")


class Upload(BaseModel):
    snippet: Snippet
    details: VideoDetails = Field(alias="contentDetails")
    status: Status


class Uploads(BaseModel):
    items: list[Upload] = []
    next_page: str | None = Field(None, alias="nextPageToken")


class YouTubeConnector:
    access_method: AccessMethod = "api"

    def __init__(self, fetcher: Fetcher, key: SecretStr) -> None:
        self._fetcher = fetcher
        # In a header, because addresses end up in logs.
        self._headers = {"X-Goog-Api-Key": key.get_secret_value()}

    async def fetch(self, source: Source) -> Batch:
        playlist = await self._uploads_playlist(source.url)
        oldest = datetime.now(UTC) - NEW_FOR
        items: list[FoundItem] = []
        page_token: str | None = None
        for _ in range(MOST_PAGES):
            query: dict[str, str | int] = {
                "part": "snippet,contentDetails,status",
                "playlistId": playlist,
                "maxResults": PAGE_SIZE,
                **({"pageToken": page_token} if page_token else {}),
            }
            try:
                page = await self._get("playlistItems", query)
            except SiteRefused as refused:
                if refused.status == 404:  # How it answers for a channel without any video
                    break
                raise
            uploads = _read(Uploads, page)
            new = [
                upload
                for upload in uploads.items
                if upload.details.published_at and upload.details.published_at >= oldest
            ]
            items += [
                _read_upload(upload)
                for upload in new
                if upload.status.privacy == "public" and VIDEO_ID.fullmatch(upload.details.video_id)
            ]
            page_token = uploads.next_page
            if not new or not page_token:  # Newest first, so the rest is older still
                break
        return Batch(items, {})

    async def _uploads_playlist(self, url: str) -> str:
        """Asked for on every poll, because the answer may not be kept for more than 30 days."""
        channel = _channel(url)
        if channel is None:
            raise JobFailure("The address is not a YouTube channel", retry=False)
        page = await self._get("channels", {"part": "contentDetails", **channel})
        channels = _read(Channels, page).items
        if not channels or not channels[0].details.related.uploads:
            raise JobFailure("YouTube has no such channel", retry=False)
        return channels[0].details.related.uploads

    async def _get(self, what: str, query: dict[str, str | int]) -> Page:
        try:
            page = await self._fetcher.get(
                f"{API}/{what}?{urlencode(query)}", {}, headers=self._headers
            )
        except SiteRefused as refused:
            # Both come with status 403, like a key that does not work.
            if b'"quotaExceeded"' in refused.body:
                raise JobFailure("YouTube's daily limit is used up", retry=False) from None
            if b'"rateLimitExceeded"' in refused.body:
                raise JobFailure("YouTube asks us to slow down") from None
            raise
        assert page is not None  # noqa: S101 - only a saved position can give None
        return page


def _channel(url: str) -> dict[str, str] | None:
    """How to ask YouTube for the channel at this address."""
    parts = urlsplit(url)
    if (parts.scheme, parts.netloc, parts.query) != ("https", "www.youtube.com", ""):
        return None
    if channel := CHANNEL.fullmatch(parts.path):
        return {"id": channel[1]}
    if handle := HANDLE.fullmatch(unquote(parts.path)):
        return {"forHandle": handle[1]}
    return None


def _read[T: BaseModel](expected: type[T], page: Page) -> T:
    try:
        return expected.model_validate_json(page.body)
    except ValidationError:
        raise JobFailure("YouTube's answer did not have the expected form") from None


def _read_upload(upload: Upload) -> FoundItem:
    channel = one_line(upload.snippet.channel)
    return FoundItem(
        external_id=upload.details.video_id,
        url=f"https://www.youtube.com/watch?v={upload.details.video_id}",
        title=one_line(upload.snippet.title) or "Untitled",
        authors=[channel] if channel else (),
        published_at=upload.details.published_at,
    )


async def allow_channels(session: SystemSession, followed: Collection[UUID]) -> None:
    """Switch on the channels that users added and still follow.

    A blog's terms must be read one by one. Every channel comes under the same terms, those of
    YouTube's API, so a new one needs no review. One that somebody switched off stays off.
    """
    waiting = await session.scalars(
        select(Source)
        .outerjoin(SourcePolicy, SourcePolicy.source_id == Source.id)
        .where(Source.kind == "youtube", SourcePolicy.source_id.is_(None))
        .where(Source.id.in_(followed))
        .with_for_update(of=Source, skip_locked=True)
    )
    for source in waiting:
        if _channel(source.url) is None:
            continue
        session.add(
            SourcePolicy(
                source_id=source.id,
                access_method="api",
                may_store="metadata_only",
                keep_days=KEEP_DAYS,
                model_may_process=False,
                attribution=f"{source.name} on YouTube",
                terms_url=TERMS,
                checked_on=CHECKED_ON,
            )
        )
        source.poll_minutes = POLL_MINUTES
        source.enabled = True
