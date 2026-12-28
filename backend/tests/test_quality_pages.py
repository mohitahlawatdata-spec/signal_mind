"""What the reviewer sees: claims to check, and the weekly report from live use."""

from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any
from uuid import UUID

import pytest
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncEngine

from signalmind.accounts import Member, ensure_personal_workspace
from signalmind.briefs import Brief, BriefStatus, Feedback, Rating, Visit
from signalmind.db import system_session, workspace_session
from signalmind.delivery import Delivery
from signalmind.events import Claim, Event
from signalmind.llm import UsageRecord
from signalmind.quality.claims import SampleResult, draw_claims
from signalmind.quality.gates import Share, quality_gates
from signalmind.quality.week import Report, weekly_report
from signalmind.sample_data import load_sample_data, sample_id
from signalmind.sources import SourcePolicy

from .delivering import REVIEWER, story
from .signed_in import Person, Site
from .test_sign_in import AN_ID, QUALITY_ROUTES

NOW = datetime(2027, 1, 14, 12, tzinfo=UTC)  # A Thursday
THIS_WEEK = datetime(2027, 1, 11, tzinfo=UTC)


@pytest.fixture
async def reviewer(site: Site) -> Person:
    site.settings.reviewer_email = REVIEWER
    return await site.invited(REVIEWER)


async def test_only_the_reviewer_gets_in(site: Site, reviewer: Person) -> None:
    reader = await site.invited("asha@example.com")
    for method, route in QUALITY_ROUTES:
        assert reader.call(method, route, {"verdict": "supported"}).status_code == 403, route
    assert reviewer.call("GET", "/quality/weeks").status_code == 200


async def test_checking_a_sample_of_claims(
    site: Site, reviewer: Person, engine: AsyncEngine
) -> None:
    assert reviewer.ok("GET", "/quality/claims") is None
    nothing = reviewer.call("POST", "/quality/claims")
    assert (nothing.status_code, nothing.json()["detail"]) == (
        409,
        "There are no claims to check yet.",
    )
    await load_sample_data(engine)
    sample = reviewer.ok("POST", "/quality/claims")
    assert sample["name"].startswith("Live events, ") and len(sample["claims"]) > 1
    for claim in sample["claims"]:
        assert claim["verdict"] is None and claim["statement"]
        assert all(quote["quote"] and quote["url"] for quote in claim["quotes"])
    first, second = sample["claims"][:2]

    reviewer.ok("PUT", f"/quality/claims/{first['id']}", {"verdict": "supported"})
    reviewer.ok("PUT", f"/quality/claims/{second['id']}", {"verdict": "supported"})
    reviewer.ok("PUT", f"/quality/claims/{second['id']}", {"verdict": "unsure"})
    assert (
        reviewer.call("PUT", f"/quality/claims/{AN_ID}", {"verdict": "unsure"}).status_code == 404
    )
    saved = reviewer.ok("GET", "/quality/claims")["claims"]
    assert [claim["verdict"] for claim in saved[:2]] == ["supported", "unsure"]
    # Unsure is checked, and is not supported.
    result = reviewer.ok("GET", "/quality/weeks")["claims"]
    assert (result["size"], result["checked"], result["supported"]) == (len(saved), 2, 1)

    # Rewriting an event replaces its claims. The sample stays.
    async with system_session(engine) as session:
        await session.execute(delete(Claim))
    assert reviewer.ok("GET", "/quality/claims")["claims"] == saved


async def test_text_that_must_be_deleted_in_time_is_not_copied(engine: AsyncEngine) -> None:
    await load_sample_data(engine)
    assert len(await draw_claims(engine, 1)) == 1
    assert await draw_claims(engine)
    async with system_session(engine) as session:
        for policy in await session.scalars(select(SourcePolicy)):
            policy.keep_days = 30
    assert await draw_claims(engine) == []


# The weekly report


class Use:
    """Readers, and what they did."""

    def __init__(self, engine: AsyncEngine) -> None:
        self.engine = engine
        self.days = 0

    async def reader(self, number: int) -> UUID:
        async with system_session(self.engine) as system:
            return await ensure_personal_workspace(
                system, UUID(int=number), f"reader{number}@example.com"
            )

    async def brief(
        self,
        workspace_id: UUID,
        at: datetime,
        late: timedelta | None = timedelta(minutes=5),
        status: BriefStatus = "ready",
    ) -> None:
        self.days += 1
        async with workspace_session(self.engine, workspace_id) as session:
            member_id = (await session.scalars(select(Member.id))).one()
            brief = Brief(
                member_id=member_id,
                brief_date=date(2027, 1, 1) + timedelta(days=self.days),
                send_at=at,
                status=status,
            )
            session.add(brief)
            await session.flush()
            item = story("News")
            item.brief_id, item.position = brief.id, 1
            session.add(item)
            if late is not None:
                session.add(
                    Delivery(
                        brief_id=brief.id,
                        channel="email",
                        recipient="reader@example.com",
                        status="sent",
                        sent_at=at + late,
                    )
                )

    async def rate(self, workspace_id: UUID, event: UUID, rating: Rating, at: datetime) -> None:
        async with workspace_session(self.engine, workspace_id) as session:
            member_id = (await session.scalars(select(Member.id))).one()
            session.add(
                Feedback(
                    member_id=member_id, event_id=event, rating=rating, channel="web", updated_at=at
                )
            )

    async def report(self) -> Report:
        return await weekly_report(self.engine, NOW, weeks=3)


@pytest.fixture
async def use(engine: AsyncEngine) -> Use:
    await load_sample_data(engine)
    return Use(engine)


async def test_the_weekly_report_counts_live_use(use: Use, engine: AsyncEngine) -> None:
    async with system_session(engine) as session:
        events = list(await session.scalars(select(Event.id).order_by(Event.id)))
        (await session.get_one(Event, sample_id("event lark-4"))).summary_only = True
    last_week = THIS_WEEK - timedelta(days=5)
    one, two, three = [await use.reader(number) for number in (1, 2, 3)]
    await use.brief(one, last_week)
    await use.brief(two, last_week, late=timedelta(minutes=31))
    await use.brief(three, last_week, late=None, status="expired")
    await use.brief(three, last_week, late=None, status="skipped")  # Not meant to go out
    await use.brief(one, NOW - timedelta(minutes=10), late=None)  # Still has time
    await use.brief(one, NOW - timedelta(hours=1), late=None)  # Has not
    await use.rate(one, events[0], "relevant", last_week)
    await use.rate(one, events[1], "not_relevant", last_week)
    await use.rate(two, events[0], "skipped", last_week)
    await use.rate(one, events[2], "relevant", THIS_WEEK)
    async with system_session(engine) as session:
        session.add(
            UsageRecord(
                task="ranking",
                model="m",
                prompt_version="v",
                outcome="ok",
                input_tokens=1,
                output_tokens=1,
                cost_usd=Decimal("3"),
                created_at=THIS_WEEK - timedelta(seconds=1),
            )
        )

    now, before, _ = (await use.report()).weeks
    assert (now.starts_at, now.is_over) == (THIS_WEEK, False)
    assert (before.starts_at, before.is_over) == (THIS_WEEK - timedelta(days=7), True)
    assert before.readers == 2
    assert (before.relevant.count, before.relevant.out_of) == (1, 2)
    assert (before.on_time.count, before.on_time.out_of) == (1, 3)
    assert (before.summary_only.count, before.summary_only.out_of) == (2, 2)
    assert (before.model_cost_usd, before.cost_per_reader_usd) == (Decimal(3), Decimal("1.5"))
    # Reader two only skipped an item, which still counts as being there.
    assert (now.came_back.count, now.came_back.out_of) == (1, 2)
    assert (now.on_time.count, now.on_time.out_of) == (0, 1)
    assert now.readers == 0 and now.cost_per_reader_usd is None


async def test_opening_a_brief_counts_as_coming_back(use: Use) -> None:
    one, two = await use.reader(1), await use.reader(2)
    for workspace_id, days in ((one, (-4, 1)), (two, (-7,))):
        async with workspace_session(use.engine, workspace_id) as session:
            member_id = (await session.scalars(select(Member.id))).one()
            session.add_all(
                Visit(member_id=member_id, day=(THIS_WEEK + timedelta(days=day)).date())
                for day in days
            )
    came_back = (await use.report()).weeks[0].came_back
    assert (came_back.count, came_back.out_of) == (1, 2)


def shares(*pairs: tuple[int, int]) -> list[Share]:
    return [Share(count=count, out_of=out_of) for count, out_of in pairs]


def states(**given: Any) -> dict[str, str]:
    given = {"relevant": [], "came_back": [], "on_time": [], "claims": None} | given
    gates = quality_gates(labelled=None, **given)
    return {gate.key: gate.state for gate in gates}


def test_a_gate_without_enough_results_is_not_measured() -> None:
    assert set(states().values()) == {"not_measured"}
    few = states(
        relevant=shares((50, 50), (49, 49)),
        came_back=shares((5, 5)),  # One full week is not two
        on_time=shares((9, 9), (0, 0)),
        claims=SampleResult(name="Live", size=100, checked=99, supported=99),
    )
    assert set(few.values()) == {"not_measured"}


def test_a_gate_must_hold_in_both_weeks() -> None:
    result = states(
        relevant=shares((40, 50), (40, 50)),
        came_back=shares((9, 10), (4, 10)),
        on_time=shares((95, 100), (19, 20)),
        claims=SampleResult(name="Live", size=100, checked=100, supported=94),
    )
    assert result == {
        "relevance": "met",
        "duplicates": "not_measured",
        "claims": "missed",
        "retention": "missed",
        "on_time": "met",
    }


async def test_the_weekly_report_names_nobody(use: Use) -> None:
    text = (await use.report()).model_dump_json()
    assert "@" not in text and "Asha" not in text


async def test_the_report_of_an_unused_product_is_empty(engine: AsyncEngine) -> None:
    report = await weekly_report(engine, NOW, weeks=2)
    assert [week.relevant.out_of for week in report.weeks] == [0, 0]
    assert report.claims is None
    # No real run of the labelled set has been made either.
    assert {gate.state for gate in report.gates} == {"not_measured"}
