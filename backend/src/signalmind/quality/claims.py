"""A random sample of claims, for a person to compare with their quotes."""

from collections import defaultdict
from collections.abc import Sequence
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncEngine

from signalmind.db import SystemSession, system_session
from signalmind.events import Claim, ClaimEvidence, Event
from signalmind.quality.tables import ClaimCheck, ClaimVerdict
from signalmind.sources import Item, ItemVersion, Source, SourcePolicy

SAMPLE_SIZE = 100


class Quote(BaseModel):
    quote: str
    source: str
    title: str
    url: str


class SampledClaim(BaseModel):
    id: UUID
    event_title: str
    statement: str
    uncertainty: str | None
    quotes: list[Quote]
    verdict: ClaimVerdict | None


class Sample(BaseModel):
    name: str
    made_at: datetime
    claims: list[SampledClaim]


class SampleResult(BaseModel):
    name: str
    size: int
    checked: int
    supported: int


async def draw_claims(engine: AsyncEngine, size: int = SAMPLE_SIZE) -> list[dict[str, Any]]:
    """Claims picked at random from everything that this database holds, each with its quotes."""
    async with system_session(engine) as session:
        # A copy would outlive a source whose text must be deleted after some days.
        must_go = (
            select(ClaimEvidence.claim_id)
            .join(ItemVersion, ItemVersion.id == ClaimEvidence.item_version_id)
            .join(Item, Item.id == ItemVersion.item_id)
            .join(SourcePolicy, SourcePolicy.source_id == Item.source_id)
            .where(SourcePolicy.keep_days.is_not(None))
        )
        rows = (
            await session.execute(
                select(Claim, Event.title)
                .join(Event, Event.id == Claim.event_id)
                .where(Claim.id.not_in(must_go))
                .order_by(func.random())
                .limit(size)
            )
        ).all()
        quotes = defaultdict(list)
        for claim_id, quote, source, title, url in await session.execute(
            select(
                ClaimEvidence.claim_id,
                ClaimEvidence.quote,
                Source.name,
                ItemVersion.title,
                Item.url,
            )
            .join(ItemVersion, ItemVersion.id == ClaimEvidence.item_version_id)
            .join(Item, Item.id == ItemVersion.item_id)
            .join(Source, Source.id == Item.source_id)
            .where(
                ClaimEvidence.claim_id.in_([claim.id for claim, _ in rows]),
                ClaimEvidence.stance == "supports",
            )
            .order_by(ClaimEvidence.id)
        ):
            quotes[claim_id].append(
                Quote(quote=quote, source=source, title=title, url=url).model_dump()
            )
    return [
        {
            "event_title": event_title,
            "statement": claim.statement,
            "uncertainty": claim.uncertainty,
            "quotes": quotes[claim.id],
        }
        for claim, event_title in rows
    ]


async def add_sample(engine: AsyncEngine, name: str, claims: Sequence[dict[str, Any]]) -> None:
    async with system_session(engine) as session:
        session.add_all(
            ClaimCheck(sample=name, position=position, **claim)
            for position, claim in enumerate(claims, start=1)
        )


async def latest_sample(engine: AsyncEngine) -> Sample | None:
    async with system_session(engine) as session:
        name = await _latest_name(session)
        rows = (
            await session.scalars(
                select(ClaimCheck).where(ClaimCheck.sample == name).order_by(ClaimCheck.position)
            )
        ).all()
    if name is None:
        return None
    return Sample(
        name=name,
        made_at=rows[0].created_at,
        claims=[SampledClaim.model_validate(row, from_attributes=True) for row in rows],
    )


async def latest_result(session: SystemSession) -> SampleResult | None:
    """How the newest sample stands. "Unsure" is not "supported": a reader would doubt it too."""
    name = await _latest_name(session)
    if name is None:
        return None
    size, checked, supported = (
        await session.execute(
            select(
                func.count(),
                func.count(ClaimCheck.verdict),
                func.count().filter(ClaimCheck.verdict == "supported"),
            ).where(ClaimCheck.sample == name)
        )
    ).one()
    return SampleResult(name=name, size=size, checked=checked, supported=supported)


async def check_claim(engine: AsyncEngine, claim_id: UUID, verdict: ClaimVerdict) -> bool:
    async with system_session(engine) as session:
        claim = await session.get(ClaimCheck, claim_id)
        if claim is None:
            return False
        claim.verdict, claim.checked_at = verdict, datetime.now(UTC)
    return True


async def _latest_name(session: SystemSession) -> str | None:
    name: str | None = await session.scalar(
        select(ClaimCheck.sample).order_by(ClaimCheck.created_at.desc()).limit(1)
    )
    return name
