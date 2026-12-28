"""The reviewer's side: see held briefs, change or drop items, and approve.

These functions reach other people's workspaces, so only routes that take a `Reviewer` call them.
"""

from datetime import UTC, datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import exists, select
from sqlalchemy.ext.asyncio import AsyncEngine

from signalmind.accounts import Member, Profile, list_workspace_ids
from signalmind.briefs import Brief, BriefItem, BriefStatus, Recommendation
from signalmind.db import WorkspaceSession, system_session, workspace_session
from signalmind.delivery.content import ContentItem, load_content
from signalmind.delivery.tables import Delivery

Decision = Literal["approve", "hold", "skip"]


class CannotReview(Exception):
    """The brief is gone, sent or past its time. The message is for the reviewer."""


class HeldBrief(BaseModel):
    id: UUID
    workspace_id: UUID
    reader: str
    job_role: str | None
    status: BriefStatus
    send_at: datetime
    time_zone: str
    items: list[ContentItem]


class ItemChange(BaseModel):
    title: str
    summary: str
    reason: str
    next_step: str
    evidence_limits: str | None
    # Only for an item that matches a project
    likely_impact: str | None
    uncertainty: str | None


async def list_held(engine: AsyncEngine) -> list[HeldBrief]:
    """Every brief that waits for approval or was approved and is not due yet, soonest first."""
    async with system_session(engine) as system:
        workspace_ids = await list_workspace_ids(system)
    found: list[HeldBrief] = []
    for workspace_id in workspace_ids:
        async with workspace_session(engine, workspace_id) as session:
            rows = await session.execute(
                select(Brief, Member.email, Profile)
                .join(Member, Member.id == Brief.member_id)
                .join(Profile, Profile.member_id == Member.id)
                .where(
                    Member.email_status == "ok",
                    Brief.status.in_(("in_review", "ready")),
                    Brief.send_at > datetime.now(UTC),
                )
            )
            for brief, email, profile in rows.all():
                content = await load_content(session, brief)
                found.append(
                    HeldBrief(
                        id=brief.id,
                        workspace_id=workspace_id,
                        reader=email,
                        job_role=profile.job_role,
                        status=brief.status,
                        send_at=brief.send_at,
                        time_zone=profile.time_zone,
                        items=content.items,
                    )
                )
    return sorted(found, key=lambda brief: (brief.send_at, brief.reader))


async def _open(session: WorkspaceSession, brief_id: UUID, *expected: BriefStatus) -> Brief:
    brief = await session.get(Brief, brief_id, with_for_update=True)
    if brief is None:
        raise CannotReview("This brief no longer exists. Its reader may have changed their times.")
    if brief.send_at <= datetime.now(UTC):
        raise CannotReview("The time to review this brief has passed.")
    if brief.status not in expected or await session.scalar(
        select(exists().where(Delivery.brief_id == brief_id))
    ):
        raise CannotReview("This brief has changed since you opened it. Load the page again.")
    return brief


async def decide(session: WorkspaceSession, brief_id: UUID, decision: Decision) -> None:
    if decision == "hold":  # Takes back an approval
        brief = await _open(session, brief_id, "ready")
        brief.status, brief.approved_at = "in_review", None
        # They know about it, so there is nothing new to tell.
        brief.reviewer_told = "in_review"
    elif decision == "skip":
        brief = await _open(session, brief_id, "in_review", "ready")
        brief.status, brief.approved_at = "skipped", None
    else:
        brief = await _open(session, brief_id, "in_review")
        if not await session.scalar(select(exists().where(BriefItem.brief_id == brief_id))):
            raise CannotReview("Nothing is left in this brief. Choose not to send it.")
        brief.status, brief.approved_at = "ready", datetime.now(UTC)


async def _item(session: WorkspaceSession, brief_id: UUID, item_id: UUID) -> BriefItem:
    await _open(session, brief_id, "in_review")
    item = await session.get(BriefItem, item_id)
    if item is None or item.brief_id != brief_id:
        raise CannotReview("This item is no longer in the brief.")
    return item


async def change_item(
    session: WorkspaceSession, brief_id: UUID, item_id: UUID, change: ItemChange
) -> None:
    """Change what this reader is told. The event itself, which others share, stays as it is."""
    item = await _item(session, brief_id, item_id)
    if item.event_id is None:
        raise CannotReview("A video is only a link. You can drop it, but not change it.")
    item.title = change.title
    item.summary = change.summary
    item.reason = change.reason
    item.next_step = change.next_step
    item.evidence_limits = change.evidence_limits
    if item.recommendation_id and change.likely_impact and change.uncertainty:
        match = await session.get_one(Recommendation, item.recommendation_id)
        match.likely_impact = change.likely_impact
        match.uncertainty = change.uncertainty


async def drop_item(session: WorkspaceSession, brief_id: UUID, item_id: UUID) -> None:
    await session.delete(await _item(session, brief_id, item_id))
