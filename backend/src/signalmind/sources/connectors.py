"""What every connector does: turn a source and its last position into items in one shape."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Protocol

from signalmind.sources.tables import AccessMethod, ContentLevel, Source


@dataclass(frozen=True)
class FoundItem:
    """One item as the source gave it, in plain text. Nothing here is trusted."""

    external_id: str
    url: str
    title: str
    authors: Sequence[str] = ()
    published_at: datetime | None = None
    full_text: str | None = None
    summary: str | None = None

    def content(self, may_store: ContentLevel) -> tuple[ContentLevel, str | None]:
        """The most we have that the source's policy allows, and what to call it."""
        if may_store == "full_text" and self.full_text:
            return "full_text", self.full_text
        if may_store != "metadata_only" and self.summary:
            return "summary_only", self.summary
        return "metadata_only", None


@dataclass(frozen=True)
class Batch:
    items: Sequence[FoundItem]
    position: dict[str, Any]  # Saved with the items, and given back on the next poll


class Connector(Protocol):
    access_method: AccessMethod

    async def fetch(self, source: Source) -> Batch:
        """What is new since `source.position`. Raises `JobFailure` if the source cannot be read.

        It may return items that were returned before; storing them again changes nothing.
        """
        ...
