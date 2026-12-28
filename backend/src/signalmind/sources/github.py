"""Releases of a public GitHub repository, through GitHub's API."""

import re
from datetime import datetime

from pydantic import BaseModel, SecretStr, TypeAdapter, ValidationError

from signalmind.jobs import JobFailure
from signalmind.sources.cleaning import one_line, tidy
from signalmind.sources.connectors import Batch, FoundItem
from signalmind.sources.fetch import Fetcher
from signalmind.sources.tables import AccessMethod, Source

REPOSITORY = re.compile(r"https://github\.com/([\w.-]+)/([\w.-]+)", re.ASCII)
API_VERSION = "2026-03-10"
# One page, newest first. Polled hourly, no repository publishes more than this in between.
PAGE_SIZE = 30


class Author(BaseModel):
    login: str


class Release(BaseModel):
    id: int
    html_url: str
    tag_name: str
    name: str | None = None
    body: str | None = None
    draft: bool = False
    prerelease: bool = False
    published_at: datetime | None = None
    author: Author | None = None


RELEASES = TypeAdapter(list[Release])


class GitHubReleasesConnector:
    access_method: AccessMethod = "api"

    def __init__(self, fetcher: Fetcher, token: SecretStr | None) -> None:
        self._fetcher = fetcher
        self._headers = {
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": API_VERSION,
        }
        if token:
            self._headers["Authorization"] = f"Bearer {token.get_secret_value()}"

    async def fetch(self, source: Source) -> Batch:
        match = REPOSITORY.fullmatch(source.url)
        if not match or {".", ".."} & set(match.groups()):
            raise JobFailure("The address is not a GitHub repository", retry=False)
        owner, repository = match.groups()
        page = await self._fetcher.get(
            f"https://api.github.com/repos/{owner}/{repository}/releases?per_page={PAGE_SIZE}",
            source.position,
            headers=self._headers,
        )
        if page is None:
            return Batch((), source.position)
        try:
            releases = RELEASES.validate_json(page.body)
        except ValidationError:
            raise JobFailure("GitHub's answer was not a list of releases") from None
        items = [
            _read_release(release, source.name, repository)
            for release in releases
            if not release.draft
        ]
        return Batch(items, page.position)


def _read_release(release: Release, source_name: str, repository: str) -> FoundItem:
    title = one_line(release.name or "") or release.tag_name
    # Many are called just "v1.2.3", which says nothing next to other sources.
    if not any(name.lower() in title.lower() for name in (source_name, repository)):
        title = f"{source_name} {title}"
    if release.prerelease:
        title = f"{title} (pre-release)"
    # Release tools leave notes to themselves in comments, which no reader of the page sees.
    notes = re.sub(r"<!--.*?(-->|$)", "", release.body or "", flags=re.DOTALL)
    return FoundItem(
        external_id=str(release.id),
        url=release.html_url,
        title=title,
        authors=[release.author.login] if release.author else (),
        published_at=release.published_at,
        full_text=tidy(notes) or None,
    )
