"""Ratings from email and from the web are one record."""

from collections.abc import AsyncIterator
from uuid import UUID, uuid4

import pytest
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncEngine

from signalmind.accounts import Member
from signalmind.briefs import Brief, BriefItem, Feedback, clear_rating, rate_event
from signalmind.db import workspace_session
from signalmind.sample_data import load_sample_data, sample_id

LARK = sample_id("event lark-4")
PAPER = sample_id("event cache-paper")  # Only Asha's brief has it.


@pytest.fixture
async def workspaces(engine: AsyncEngine) -> AsyncIterator[dict[str, UUID]]:
    yield await load_sample_data(engine)


async def test_the_latest_rating_wins_whichever_way_it_came(
    engine: AsyncEngine, workspaces: dict[str, UUID]
) -> None:
    async with workspace_session(engine, workspaces["asha"]) as session:
        member_id = (await session.scalars(select(Member.id))).one()
        item_id = await session.scalar(select(BriefItem.id).where(BriefItem.event_id == LARK))
        # The sample data already has a rating of this event from the web.
        assert await rate_event(session, member_id, LARK, "not_relevant", "email", item_id)
        rows = (await session.execute(select(Feedback.rating, Feedback.channel))).all()
        assert rows == [("not_relevant", "email")]
        assert await rate_event(session, member_id, LARK, "skipped", "web")
        rows = (await session.execute(select(Feedback.rating, Feedback.channel))).all()
        assert rows == [("skipped", "web")]
        await clear_rating(session, member_id, LARK)
        assert (await session.scalars(select(Feedback))).all() == []


async def test_only_what_a_finished_brief_showed_can_be_rated(
    engine: AsyncEngine, workspaces: dict[str, UUID]
) -> None:
    async with workspace_session(engine, workspaces["asha"]) as session:
        ashas_paper = await session.scalar(select(BriefItem.id).where(BriefItem.event_id == PAPER))
    async with workspace_session(engine, workspaces["ben"]) as session:
        member_id = (await session.scalars(select(Member.id))).one()
        assert not await rate_event(session, member_id, PAPER, "relevant", "email")
        assert not await rate_event(session, member_id, uuid4(), "relevant", "email")
        # Someone else's item, and an item about something else
        assert not await rate_event(session, member_id, PAPER, "relevant", "email", ashas_paper)
        assert not await rate_event(session, member_id, LARK, "relevant", "email", ashas_paper)
        await session.execute(update(Brief).values(status="in_review"))
        assert not await rate_event(session, member_id, LARK, "relevant", "email")
        rated = (await session.scalars(select(Feedback.event_id))).all()
        assert rated == [sample_id("event relay-fix")]  # From the sample data
