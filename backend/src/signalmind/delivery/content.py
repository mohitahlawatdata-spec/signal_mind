"""Everything a brief says, gathered once for both the email and the review screen."""

from collections import defaultdict
from collections.abc import Iterable, Sequence
from datetime import date
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import select

from signalmind.accounts import Project, ProjectComponent
from signalmind.briefs import Brief, BriefItem, Recommendation
from signalmind.db import WorkspaceSession
from signalmind.events import Claim, ClaimBasis, ClaimEvidence, EventItem, EvidenceStance
from signalmind.sources import Item, ItemVersion, Source, SourcePolicy


class SourceLink(BaseModel):
    title: str
    url: str
    attribution: str


class Quote(BaseModel):
    text: str
    stance: EvidenceStance
    source: str


class ClaimShown(BaseModel):
    statement: str
    basis: ClaimBasis
    uncertainty: str | None
    quotes: list[Quote]


class ProjectMatch(BaseModel):
    project: str
    component: str | None
    likely_impact: str
    uncertainty: str


class ContentItem(BaseModel):
    id: UUID
    # A video is a link and nothing else: no summary, no reason and no rating.
    kind: str
    title: str
    summary: str | None
    reason: str | None
    next_step: str | None
    evidence_limits: str | None
    match: ProjectMatch | None
    sources: list[SourceLink]
    claims: list[ClaimShown]


class BriefContent(BaseModel):
    brief_date: date
    items: list[ContentItem]

    @property
    def ranked(self) -> list[ContentItem]:
        return [item for item in self.items if item.kind == "event"]

    @property
    def videos(self) -> list[ContentItem]:
        return [item for item in self.items if item.kind == "video"]


async def load_content(session: WorkspaceSession, brief: Brief) -> BriefContent:
    """The same rows always give the same content, so a repeated email is the same email."""
    items = (
        await session.scalars(
            select(BriefItem).where(BriefItem.brief_id == brief.id).order_by(BriefItem.position)
        )
    ).all()
    event_ids = [item.event_id for item in items if item.event_id]
    sources = await _event_sources(session, event_ids)
    claims = await _claims(session, event_ids)
    videos = await _videos(session, [item.video_item_id for item in items if item.video_item_id])
    matches = await _matches(
        session, [item.recommendation_id for item in items if item.recommendation_id]
    )
    return BriefContent(
        brief_date=brief.brief_date,
        items=[
            ContentItem(
                id=item.id,
                kind="event" if item.event_id else "video",
                title=item.title,
                summary=item.summary,
                reason=item.reason,
                next_step=item.next_step,
                evidence_limits=item.evidence_limits,
                match=matches.get(item.recommendation_id) if item.recommendation_id else None,
                sources=sources[item.event_id]
                if item.event_id
                else [videos[item.video_item_id]]
                if item.video_item_id in videos
                else [],
                claims=claims[item.event_id] if item.event_id else [],
            )
            for item in items
        ],
    )


async def _event_sources(
    session: WorkspaceSession, event_ids: Sequence[UUID]
) -> defaultdict[UUID, list[SourceLink]]:
    rows = await session.execute(
        select(EventItem.event_id, Item, SourcePolicy.attribution)
        .join(Item, Item.id == EventItem.item_id)
        .join(SourcePolicy, SourcePolicy.source_id == Item.source_id)
        .where(EventItem.event_id.in_(event_ids))
        .order_by(Item.published_at, Item.id)
    )
    found: defaultdict[UUID, list[SourceLink]] = defaultdict(list)
    for event_id, item, attribution in rows:
        found[event_id].append(_link(item, attribution))
    return found


async def _videos(session: WorkspaceSession, item_ids: Iterable[UUID]) -> dict[UUID, SourceLink]:
    rows = await session.execute(
        select(Item, SourcePolicy.attribution)
        .join(SourcePolicy, SourcePolicy.source_id == Item.source_id)
        .where(Item.id.in_(item_ids))
    )
    return {item.id: _link(item, attribution) for item, attribution in rows}


def _link(item: Item, attribution: str) -> SourceLink:
    return SourceLink(title=item.title, url=item.url, attribution=attribution)


async def _claims(
    session: WorkspaceSession, event_ids: Sequence[UUID]
) -> defaultdict[UUID, list[ClaimShown]]:
    rows = await session.execute(
        select(Claim, ClaimEvidence, Source.name)
        .outerjoin(ClaimEvidence, ClaimEvidence.claim_id == Claim.id)
        .outerjoin(ItemVersion, ItemVersion.id == ClaimEvidence.item_version_id)
        .outerjoin(Item, Item.id == ItemVersion.item_id)
        .outerjoin(Source, Source.id == Item.source_id)
        .where(Claim.event_id.in_(event_ids))
        .order_by(Claim.position, ClaimEvidence.stance.desc(), ClaimEvidence.id)
    )
    found: defaultdict[UUID, list[ClaimShown]] = defaultdict(list)
    shown: dict[UUID, ClaimShown] = {}
    for claim, evidence, source in rows:
        if claim.id not in shown:
            shown[claim.id] = ClaimShown(
                statement=claim.statement,
                basis=claim.basis,
                uncertainty=claim.uncertainty,
                quotes=[],
            )
            found[claim.event_id].append(shown[claim.id])
        if evidence:
            shown[claim.id].quotes.append(
                Quote(text=evidence.quote, stance=evidence.stance, source=source or "")
            )
    return found


async def _matches(session: WorkspaceSession, ids: Sequence[UUID]) -> dict[UUID, ProjectMatch]:
    rows = await session.execute(
        select(Recommendation, Project.name, ProjectComponent.name, ProjectComponent.version)
        .join(Project, Project.id == Recommendation.project_id)
        .outerjoin(ProjectComponent, ProjectComponent.id == Recommendation.component_id)
        .where(Recommendation.id.in_(ids))
    )
    return {
        match.id: ProjectMatch(
            project=project,
            component=" ".join(filter(None, (component, version))) or None,
            likely_impact=match.likely_impact,
            uncertainty=match.uncertainty,
        )
        for match, project, component, version in rows
    }
