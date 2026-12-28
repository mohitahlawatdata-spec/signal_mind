"""The only way that items reach this module's steps, so that every step obeys source policies."""

from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import datetime
from uuid import UUID

from sqlalchemy import Select, func, select

from signalmind.db import SystemSession
from signalmind.events.tables import ItemReview
from signalmind.sources import ContentLevel, Item, ItemVersion, Source, SourceKind, SourcePolicy


@dataclass(frozen=True)
class Material:
    """The newest version of an item that a model may read."""

    item_id: UUID
    version_id: UUID
    source_id: UUID
    kind: SourceKind
    publisher: str
    url: str
    clean_url: str
    happened_at: datetime
    level: ContentLevel
    fingerprint: str
    title: str = field(repr=False)
    body: str = field(repr=False)  # Empty if only the title is known

    def about(self) -> str:
        """What a model is told about the item, apart from its text."""
        level = {
            "full_text": "full text",
            "summary_only": "a summary or abstract, not the full text",
            "metadata_only": "the title only",
        }[self.level]
        return (
            f"Publisher: {self.publisher}\nKind of source: {self.kind}\nTitle: {self.title}\n"
            f"Published: {self.happened_at:%Y-%m-%d}\nWhat we have: {level}"
        )


HAPPENED_AT = func.coalesce(Item.published_at, Item.created_at)
# The same order on every run, whatever IDs the rows were given
IN_ORDER = (HAPPENED_AT, Source.url, Item.external_id)

MaterialQuery = Select[Item, ItemVersion, Source]


def select_materials() -> MaterialQuery:
    """Items that a model may process, with their newest version. Add conditions to it."""
    newest = (
        select(func.max(ItemVersion.number))
        .where(ItemVersion.item_id == Item.id)
        .correlate(Item)
        .scalar_subquery()
    )
    return (
        select(Item, ItemVersion, Source)
        .join(ItemVersion, (ItemVersion.item_id == Item.id) & (ItemVersion.number == newest))
        .join(Source, Source.id == Item.source_id)
        .join(SourcePolicy, SourcePolicy.source_id == Source.id)
        .outerjoin(ItemReview, ItemReview.item_id == Item.id)
        # YouTube's terms rule this out, so its policy says no. Asked twice, in case one is wrong.
        .where(SourcePolicy.model_may_process, Source.kind != "youtube")
        .order_by(*IN_ORDER)
    )


async def load_materials(session: SystemSession, query: MaterialQuery) -> Sequence[Material]:
    return [
        Material(
            item_id=item.id,
            version_id=version.id,
            source_id=source.id,
            kind=source.kind,
            publisher=source.name,
            url=item.url,
            clean_url=item.clean_url,
            happened_at=item.published_at or item.created_at,
            level=version.content_level if version.body else "metadata_only",
            fingerprint=version.fingerprint,
            title=version.title,
            body=version.body or "",
        )
        for item, version, source in await session.execute(query)
    ]


def distinct_texts(materials: Sequence[Material]) -> list[Material]:
    """Without the copies: the first of each text."""
    first: dict[str, Material] = {}
    for material in materials:
        first.setdefault(material.fingerprint, material)
    return list(first.values())
