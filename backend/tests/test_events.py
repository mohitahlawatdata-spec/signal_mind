"""From collected items to events, with a stand-in model and a real database.

`recorded/week.json` holds a week of invented items and what the model says about them, which
includes some invented quotes.
"""

import asyncio
import json
from collections.abc import Callable, Mapping, Sequence
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any
from uuid import UUID

import pytest
from procrastinate.jobs import Job
from procrastinate.periodic import PeriodicDeferrer
from pydantic import SecretStr
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncEngine

from signalmind.db import system_session
from signalmind.events import (
    Claim,
    ClaimEvidence,
    Event,
    EventItem,
    ItemComparison,
    ItemReview,
    Story,
    tasks,
)
from signalmind.events.asking import Asker
from signalmind.events.grouping import SameEventAnswer, group_items
from signalmind.events.sorting import Triage, sort_new_items
from signalmind.events.tasks import is_work_waiting
from signalmind.events.writing import (
    ProposedClaim,
    ProposedEvent,
    ProposedQuote,
    Support,
    write_events,
)
from signalmind.jobs import JobRun, create_jobs_app, run_worker
from signalmind.llm import Gateway, ModelRequest, Refused, StandInModel, TaskName, UsageRecord
from signalmind.settings import Settings
from signalmind.sources import Batch, FoundItem, Item, ItemVersion, Source, SourcePolicy
from signalmind.sources.collect import collect

NOW = datetime.now(UTC)
WEEK = json.loads((Path(__file__).parent / "recorded" / "week.json").read_text())
LONG = "Lark 4 handles longer documents and calls several tools at once. " * 5


class World:
    """Sources, the items they publish, and a model that answers from a script."""

    def __init__(self, engine: AsyncEngine, settings: Settings) -> None:
        self.engine = engine
        self.sources: dict[str, UUID] = {}
        self.published: dict[str, dict[str, FoundItem]] = {}
        # What the model says. Each can be replaced by a test.
        self.dropped: set[str] = set()
        self.names: dict[str, list[str]] = {}
        self.same: Callable[[str, str], str] = lambda first, second: "same"
        self.write: Callable[[Mapping[str, str]], ProposedEvent] = quote_everything
        self.support: Callable[[Mapping[str, str]], Support] = lambda data: agree()
        self.model = StandInModel(
            {
                "triage": lambda request: Triage(
                    relevant=title(request, "about") not in self.dropped,
                    reason="It says so",
                    names=self.names.get(title(request, "about"), []),
                ),
                "same_event": lambda request: SameEventAnswer.model_validate(
                    {
                        "verdict": self.same(
                            title(request, "first_about"), title(request, "second_about")
                        ),
                        "reason": "It says so",
                    }
                ),
                "event_writing": lambda request: self.write(request.data),
                "claim_support": lambda request: self.support(request.data),
            }
        )
        self.asker = Asker(Gateway(engine, settings, self.model))

    async def add_source(
        self,
        name: str,
        kind: str = "feed",
        url: str | None = None,
        may_store: str = "full_text",
        model_may_process: bool = True,
    ) -> None:
        async with system_session(self.engine) as session:
            source = Source(
                kind=kind, name=name, url=url or f"https://{name}.example/feed", enabled=True
            )
            session.add(source)
            await session.flush()
            session.add(
                SourcePolicy(
                    source_id=source.id,
                    access_method="feed",
                    may_store=may_store,
                    model_may_process=model_may_process,
                    attribution=name,
                    terms_url="https://example.com/terms",
                    checked_on=date(2026, 12, 28),
                )
            )
        self.sources[name] = source.id

    async def publish(
        self,
        source: str,
        title: str,
        text: str | None = None,
        *,
        id_: str | None = None,
        url: str | None = None,
        days_ago: float = 1,
        summary: bool = False,
    ) -> None:
        """Collect one item, or a new version of it."""
        if source not in self.sources:
            await self.add_source(source)
        id_ = id_ or title
        found = FoundItem(
            external_id=id_,
            url=url or f"https://{source}.example/{id_.replace(' ', '-')}",
            title=title,
            published_at=NOW - timedelta(days=days_ago),
            full_text=None if summary else text,
            summary=text,
        )
        site = _Site([found])
        async with system_session(self.engine) as session:
            kind = (await session.get_one(Source, self.sources[source])).kind
        await collect(
            self.engine,
            {kind: site},  # type: ignore[dict-item]  # A literal type that mypy widens
            self.sources[source],
        )

    async def run(self) -> None:
        await sort_new_items(self.engine, self.asker)
        await group_items(self.engine, self.asker)
        await write_events(self.engine, self.asker)

    def asked(self, task: TaskName) -> list[ModelRequest]:
        return [request for request in self.model.requests if request.task == task]

    async def stories(self) -> set[frozenset[str]]:
        """The titles in each story."""
        async with system_session(self.engine) as session:
            rows = await session.execute(
                select(func.array_agg(Item.title))
                .join(ItemReview, ItemReview.item_id == Item.id)
                .where(ItemReview.story_id.is_not(None))
                .group_by(ItemReview.story_id)
            )
            return {frozenset(titles) for (titles,) in rows}

    async def one_event(self) -> Event:
        async with system_session(self.engine) as session:
            return (await session.scalars(select(Event))).one()

    async def claims(self) -> list[tuple[Claim, list[ClaimEvidence]]]:
        async with system_session(self.engine) as session:
            return [
                (
                    claim,
                    list(
                        await session.scalars(
                            select(ClaimEvidence)
                            .where(ClaimEvidence.claim_id == claim.id)
                            .order_by(ClaimEvidence.stance.desc(), ClaimEvidence.quote)
                        )
                    ),
                )
                for claim in await session.scalars(
                    select(Claim).order_by(Claim.event_id, Claim.position)
                )
            ]


class _Site:
    access_method = "feed"

    def __init__(self, items: Sequence[FoundItem]) -> None:
        self.items = items

    async def fetch(self, source: Source) -> Batch:
        return Batch(self.items, {})


def title(request: ModelRequest, section: str) -> str:
    line = next(line for line in request.data[section].splitlines() if line.startswith("Title: "))
    return line.removeprefix("Title: ")


def agree(verdict: str = "supports", speaker: str = "vendor") -> Support:
    return Support.model_validate({"verdict": verdict, "speaker": speaker, "reason": "Because"})


def proposal(*claims: ProposedClaim, **changes: Any) -> ProposedEvent:
    values: dict[str, Any] = {
        "title": "Something happened",
        "what_changed": "Something is different.",
        "who_it_affects": "Its users.",
        "change_type": "release",
        "topics": ["models"],
        "entities": [],
        "claims": claims,
        "materially_changed": False,
    }
    return ProposedEvent(**values | changes)


def claim(
    statement: str, *quotes: tuple[int, str] | tuple[int, str, str], **changes: Any
) -> ProposedClaim:
    values: dict[str, Any] = {
        "statement": statement,
        "basis": "vendor_statement",
        "certainty": "stated_as_fact",
        "quotes": [
            ProposedQuote.model_validate(
                {"source": source, "quote": quote, "stance": stance[0] if stance else "supports"}
            )
            for source, quote, *stance in quotes
        ],
    }
    return ProposedClaim(**values | changes)


def quote_everything(data: Mapping[str, str]) -> ProposedEvent:
    """One claim for each source, quoting its first line or else its title."""
    sources = [name for name in data if name.endswith("_text")]
    firsts = [
        (data[name] or data[name.replace("text", "about")].split("Title: ")[1]).splitlines()[0]
        for name in sources
    ]
    return proposal(*(claim(first, (i, first)) for i, first in enumerate(firsts, start=1)))


@pytest.fixture
def world(engine: AsyncEngine, settings: Settings) -> World:
    return World(engine, settings)


# A recorded week


def play_week(world: World) -> None:
    """Make the model say what the recording says."""
    items = {item["title"]: item for item in WEEK["items"]}
    world.dropped = {item["title"] for item in WEEK["items"] if item["event"] is None}
    world.names = {item["title"]: item["names"] for item in WEEK["items"]}
    world.same = lambda first, second: (
        "same" if items[first]["event"] == items[second]["event"] else "different"
    )

    def write(data: Mapping[str, str]) -> ProposedEvent:
        sources = [data[f"source_{n}_about"] for n in range(1, 9) if f"source_{n}_about" in data]
        first = sources[0].split("Title: ")[1].splitlines()[0]
        recorded = WEEK["events"][items[first]["event"]]

        def number(quote: str) -> int:
            """The source that has the quote, or the first one if it was made up."""
            for n in range(1, len(sources) + 1):
                text = f"{data[f'source_{n}_about']} {data[f'source_{n}_text']}"
                if quote in " ".join(text.split()):
                    return n
            return 1

        return proposal(
            *(
                claim(
                    one["statement"],
                    *((number(quote), quote, stance) for quote, stance in one["quotes"]),
                    basis=one.get("basis", "vendor_statement"),
                    certainty=one.get("certainty", "stated_as_fact"),
                )
                for one in recorded["claims"]
            ),
            **{name: recorded[name] for name in ("title", "what_changed", "change_type", "topics")},
        )

    def support(data: Mapping[str, str]) -> Support:
        contradicts = "scored below" in data["evidence"] and "\n" not in data["evidence"]
        return agree(
            "contradicts" if contradicts else "supports",
            "independent" if "The Model Review" in data["context"] else "vendor",
        )

    world.write, world.support = write, support


async def publish_week(world: World, *, after: float = 0, until: float = 7) -> None:
    for source in WEEK["sources"]:
        if source["name"] not in world.sources:
            await world.add_source(
                source["name"],
                source["kind"],
                source["url"],
                source["may_store"],
                model_may_process=source["kind"] != "youtube",
            )
    for item in WEEK["items"]:
        if after <= item["days_ago"] < until:
            await world.publish(
                item["source"],
                item["title"],
                item["text"],
                id_=item["id"],
                url=item["url"],
                days_ago=item["days_ago"],
            )


async def everything(engine: AsyncEngine) -> dict[str, list[tuple[Any, ...]]]:
    """Every row that this module writes, with IDs and times."""
    async with system_session(engine) as session:
        return {
            table.__tablename__: sorted(
                (tuple(row) for row in await session.execute(select(*table.__table__.columns))),
                key=str,
            )
            for table in (Story, ItemReview, ItemComparison, Event, EventItem, Claim, ClaimEvidence)
        }


WEEK_STORIES = {
    frozenset({"Relay SDK v2.4.0"}),
    frozenset({"Relay SDK v2.4.1"}),
    frozenset({"Introducing Lark 4", "Lark 4, tested"}),
    frozenset({"Sharing prompt openings across requests"}),
    frozenset({"Lark Runtime v0.9.0"}),
    frozenset({"Lark Runtime v0.9.1"}),
    frozenset({"A change to Lark 4 prices"}),
}


async def test_a_recorded_week_gives_the_same_events_on_a_rerun(world: World) -> None:
    play_week(world)
    for day in range(6, -1, -1):
        await publish_week(world, after=day, until=day + 1)
        await world.run()

    assert await world.stories() == WEEK_STORIES
    before, calls = await everything(world.engine), len(world.model.requests)
    async with system_session(world.engine) as session:
        assert await session.scalar(select(func.count()).select_from(Event)) == len(WEEK_STORIES)

    # The same week arrives again.
    await publish_week(world)
    assert not await is_work_waiting(world.engine)
    await world.run()
    assert await everything(world.engine) == before
    assert len(world.model.requests) == calls


async def test_a_week_in_one_go_gives_the_same_groups_as_day_by_day(world: World) -> None:
    play_week(world)
    await publish_week(world)
    await world.run()
    assert await world.stories() == WEEK_STORIES


async def test_the_recorded_week_says_only_what_its_sources_say(world: World) -> None:
    play_week(world)
    await publish_week(world)
    await world.run()

    kept = await world.claims()
    invented = {"The bug exposed 9,000 customers of Relay SDK.", "v0.9.1 fixes memory leaks."}
    assert len(kept) == 9
    assert not {one.statement for one, _ in kept} & invented
    async with system_session(world.engine) as session:
        for _, evidence in kept:
            assert any(one.stance == "supports" for one in evidence)
            for one in evidence:
                version = await session.get_one(ItemVersion, one.item_version_id)
                assert one.quote in (version.body or "") or one.quote in version.title
        lark = (
            await session.scalars(select(Event).where(Event.title.contains("at a lower")))
        ).one()
        paper = (await session.scalars(select(Event).where(Event.title.contains("Paper")))).one()
        untold = (await session.scalars(select(Event).where(Event.title.contains("0.9.1")))).one()
        sources = await session.scalar(
            select(func.count()).select_from(EventItem).where(EventItem.event_id == lark.id)
        )

    assert sources == 3
    by_statement = {one.statement: (one, evidence) for one, evidence in kept}
    price, evidence = by_statement["Lark 4 costs less per token than Lark 3."]
    assert (price.basis, price.uncertainty, len(evidence)) == ("independent_evidence", None, 2)
    quality, evidence = by_statement["Lark 4 matches Lark 3 on quality."]
    assert quality.basis == "vendor_statement"
    assert quality.uncertainty == "Another source disagrees."
    assert [(one.stance, one.quote) for one in evidence] == [
        ("supports", "it matches Lark 3 on every benchmark we track"),
        ("contradicts", "It scored below Lark 3 on long documents"),
    ]
    planned, _ = by_statement[
        "Cached input for Lark 4 will cost twice as much from 1 February 2027."
    ]
    assert planned.uncertainty == "This is planned, and has not happened yet."
    # A paper's authors speak for themselves, whatever the writing model says.
    fell, _ = by_statement["Median response time fell by 31% in the authors' test."]
    assert (fell.basis, fell.uncertainty) == ("vendor_statement", "Only a summary was read.")

    assert (lark.summary_only, lark.evidence_limits) == (False, None)
    assert lark.topics == ["inference", "models"]
    assert paper.summary_only
    assert paper.evidence_limits == "Only a summary was available, not the full text."
    assert (untold.summary_only, untold.evidence_limits) == (True, "Only the title was available.")


async def test_no_video_reaches_a_model_or_an_event(world: World) -> None:
    play_week(world)
    await publish_week(world)
    # Even if someone gets its policy wrong
    await world.add_source("channel", "youtube", "https://video.example/@x", "metadata_only")
    await world.publish("channel", "Another video on Lark 4")
    await world.add_source("private", model_may_process=False)
    await world.publish("private", "Not for models", "Lark 4 " * 50)
    await world.run()

    sent = "\n".join(request.user for request in world.model.requests)
    assert "Lark 4" in sent
    for forbidden in ("I rebuilt my app", "Another video", "Not for models"):
        assert forbidden not in sent
    async with system_session(world.engine) as session:
        for table in (ItemReview, EventItem):
            rows = await session.scalars(
                select(Source.name)
                .join(Item, Item.source_id == Source.id)
                .join(table, table.item_id == Item.id)
            )
            assert not {"Build With Dee", "channel", "private"} & set(rows)


# Sorting


async def test_an_unrelated_item_is_dropped_with_a_reason_until_it_is_edited(world: World) -> None:
    world.dropped = {"Test post"}
    await world.publish("blog", "Test post", "Please ignore.", id_="1")
    await world.run()
    async with system_session(world.engine) as session:
        review = (await session.scalars(select(ItemReview))).one()
    assert (review.outcome, review.reason, review.story_id) == ("dropped", "It says so", None)
    await world.run()
    assert len(world.model.requests) == 1

    await world.publish("blog", "Lark 4 is out", "Lark 4 is available today.", id_="1")
    await world.run()
    assert await world.stories() == {frozenset({"Lark 4 is out"})}


async def test_an_item_that_the_model_cannot_sort_is_kept(world: World) -> None:
    world.model.answers["triage"] = Refused("declined")
    await world.publish("blog", "A security hole", "Lark 4 has a security hole.")
    await world.run()
    assert await world.stories() == {frozenset({"A security hole"})}


async def test_exact_duplicates_are_found_without_a_model(world: World) -> None:
    page = "https://blog.example/lark-4"
    await world.publish("blog", "Lark 4", LONG, url=page, days_ago=3)
    await world.publish("copy", "Lark 4", LONG, days_ago=2)
    await world.publish("links", "Lark 4", "Worth a read.", url=f"{page}?utm_source=x")
    await world.run()

    assert len(world.asked("triage")) == 1
    assert world.asked("same_event") == []
    assert len(await world.stories()) == 1
    async with system_session(world.engine) as session:
        outcomes = await session.scalars(select(ItemReview.outcome).order_by(ItemReview.outcome))
        assert list(outcomes) == ["duplicate", "duplicate", "kept"]
        assert await session.scalar(select(func.count()).select_from(EventItem)) == 3

    # A later copy joins the event without writing it again.
    written = len(world.asked("event_writing"))
    await world.publish("late", "Lark 4", LONG, days_ago=0.5)
    await world.run()
    assert len(world.asked("event_writing")) == written
    async with system_session(world.engine) as session:
        assert await session.scalar(select(func.count()).select_from(EventItem)) == 4


async def test_a_shared_address_or_a_short_text_does_not_make_a_duplicate(world: World) -> None:
    world.same = lambda first, second: "different"
    changes = "https://acme.example/changes"
    await world.publish("one", "Faster start", "Starts sooner.", url=changes, id_="a", days_ago=3)
    await world.publish("one", "Smaller files", "Takes less.", url=changes, id_="b", days_ago=3)
    await world.publish("two", "Smaller files", "It takes less.", url=changes, days_ago=2)
    await world.publish("three", "Weekly notes", "Bug fixes.", id_="a")
    await world.publish("three", "Weekly notes", "Bug fixes.", id_="b")
    await world.publish("four", "Home", "One.", url="https://acme.example/")
    await world.publish("five", "Home", "Two.", url="https://acme.example")
    await world.publish("six", "Part one", "One.", url="https://acme.example/all#1")
    await world.publish("seven", "Part two", "Two.", url="https://acme.example/all#2")
    await world.run()
    async with system_session(world.engine) as session:
        assert set(await session.scalars(select(ItemReview.outcome))) == {"kept"}
        assert await session.scalar(select(func.count()).select_from(Story)) == 9


# Grouping


async def test_two_releases_of_one_product_stay_separate_whatever_the_model_says(
    world: World,
) -> None:
    # The stand-in says "same" to every question.
    await world.add_source("Relay SDK", "github_releases", "https://github.com/relay/sdk")
    for version in ("v2.4.0", "v2.4.1", "v2.4.1rc1"):
        await world.publish("Relay SDK", f"Relay SDK {version}", LONG)
    # Two packages of one project, with one version number
    await world.publish("Relay SDK", "Relay SDK core==1.0.0", LONG)
    await world.publish("Relay SDK", "Relay SDK extras==1.0.0", LONG)
    await world.publish("blog", "Lark 4 is out", LONG)
    await world.publish("review", "Lark 4.1 is out", LONG)
    await world.run()
    assert world.asked("same_event") == []
    assert {len(story) for story in await world.stories()} == {1}
    assert len(await world.stories()) == 7


@pytest.mark.parametrize("verdict", ["unsure", "different", None])
async def test_only_a_clear_yes_merges_two_items(world: World, verdict: str | None) -> None:
    if verdict is None:
        world.model.answers["same_event"] = Refused("declined")
    else:
        world.same = lambda first, second: verdict
    await world.publish("blog", "Lark is out", "Lark is out today.", days_ago=2)
    await world.publish("review", "Lark tested", "We tried Lark.")
    await world.run()
    assert len(await world.stories()) == 2
    async with system_session(world.engine) as session:
        comparison = (await session.scalars(select(ItemComparison))).one()
    assert comparison.verdict == (verdict or "unsure")
    assert comparison.reason


async def test_an_item_joins_only_if_it_matches_everything_in_the_story(world: World) -> None:
    world.same = lambda first, second: (
        "unsure" if {first, second} == {"Lark arrives", "Lark reviewed"} else "same"
    )
    await world.publish("one", "Lark arrives", "Lark is out today.", days_ago=3)
    await world.publish("two", "Lark tested", "We tried Lark.", days_ago=2)
    await world.publish("three", "Lark reviewed", "Lark, after a week.", days_ago=1)
    await world.run()
    assert await world.stories() == {
        frozenset({"Lark arrives", "Lark tested"}),
        frozenset({"Lark reviewed"}),
    }


async def test_items_far_apart_in_time_or_subject_are_not_compared(world: World) -> None:
    await world.publish("one", "Lark arrives", "Lark is out today.", days_ago=20)
    await world.publish("two", "Lark tested", "We tried Lark.", days_ago=2)
    await world.publish("three", "Wren gets a price cut", "Cheaper from today.", days_ago=2)
    await world.run()
    assert world.asked("same_event") == []


async def test_shared_names_find_a_pair_that_shares_no_words(world: World) -> None:
    world.names = {"Lark arrives": ["Northwind", "Invented"], "Cheaper models": ["northwind"]}
    await world.publish("one", "Lark arrives", "By Northwind.", days_ago=2)
    await world.publish("two", "Cheaper models", "At Northwind.")
    await world.run()
    assert len(world.asked("same_event")) == 1
    async with system_session(world.engine) as session:
        names = await session.scalars(select(ItemReview.names))
        # A name that is not in the text is not kept.
        assert list(names) == [["northwind"]] * 2


# Claims


async def test_an_invented_quote_is_always_rejected(world: World) -> None:
    await world.publish("blog", "Lark 4", "Lark 4 is available today. It is not free.")
    await world.publish("other", "Wren 2", "Wren 2 is available today.")
    invented = [
        (1, "Lark 4 is the best model"),
        (1, "Lark 4 is available now"),
        (1, "Lark 4 is available today. It is free."),
        (2, "Lark 4 is available today."),  # No such source
        (0, "Lark 4 is available today."),
        (-1, "Lark 4 is available today."),
        (1, "Wren 2 is available today."),  # In another story's source
        (1, "Publisher: blog"),  # In what the model was told, not in the source
    ]
    world.write = lambda data: proposal(
        *(claim("Lark 4 is free.", quote) for quote in invented)
        if "Lark" in data["source_1_about"]
        else [claim("Wren 2 is free.", (1, "Wren 2 is free."))]
    )
    # Even with a checking model that agrees to everything
    await world.run()
    assert await world.claims() == []
    assert world.asked("claim_support") == []
    # Without a claim there is no event to show.
    async with system_session(world.engine) as session:
        assert (await session.scalars(select(Event))).all() == []
        assert set(await session.scalars(select(Story.outcome))) == {"no_claims"}

    # It is tried once more, and then left until a source changes.
    for _ in range(3):
        await world.run()
    assert len(world.asked("event_writing")) == 4


async def test_the_database_refuses_an_invented_quote_from_any_code(world: World) -> None:
    await world.publish("blog", "Lark 4", "Lark 4 is available today.")
    await world.run()
    [(_, [evidence])] = await world.claims()
    for quote in ("Lark 4 is free.", "lark 4 is available"):
        with pytest.raises(IntegrityError, match="not in the item version"):
            async with system_session(world.engine) as session:
                await session.execute(
                    update(ClaimEvidence).where(ClaimEvidence.id == evidence.id).values(quote=quote)
                )
    # A source's text may have to be deleted later. The quote stays.
    async with system_session(world.engine) as session:
        await session.execute(update(ItemVersion).values(body=None))
    assert len(await world.claims()) == 1


@pytest.mark.parametrize("verdict", ["neither", "unsure", "contradicts", None])
async def test_a_quote_must_also_support_its_claim(world: World, verdict: str | None) -> None:
    if verdict is None:
        world.model.answers["claim_support"] = Refused("declined")
    else:
        world.support = lambda data: agree(verdict)
    await world.publish("blog", "Lark 4", "Lark 4 is available today.")
    await world.run()
    assert await world.claims() == []


async def test_the_checking_model_sees_what_stands_around_the_quote(world: World) -> None:
    text = "It is a myth that Lark 4 runs offline."
    world.write = lambda data: proposal(claim("Lark 4 runs offline.", (1, "Lark 4 runs offline.")))
    await world.publish("blog", "Lark 4 myths", text)
    await world.run()
    [check, *_] = world.asked("claim_support")
    assert check.data["evidence"] == "Lark 4 runs offline."
    assert text in check.data["context"]


async def test_a_number_that_no_cited_source_gives_drops_the_claim(world: World) -> None:
    quote = (1, "It costs 40% less than before.")
    world.write = lambda data: proposal(
        claim("Lark 4 costs 40% less.", quote),
        claim("Lark 4 costs 45% less.", quote),
        claim("Lark 4 costs less. See https://acme.example", quote),
    )
    await world.publish("blog", "Lark 4", quote[1])
    await world.run()
    assert [one.statement for one, _ in await world.claims()] == ["Lark 4 costs 40% less."]


async def test_only_an_outside_report_counts_as_independent(world: World) -> None:
    text = "Relay halves the response time."
    world.write = lambda data: proposal(
        claim("Relay halves the response time.", (1, text), basis="independent_evidence")
    )
    world.support = lambda data: agree(speaker="independent")
    await world.add_source("Relay", "github_releases", "https://github.com/relay/relay")
    await world.publish("Relay", "Relay notes", text)
    await world.run()
    [(own, _)] = await world.claims()
    assert own.basis == "vendor_statement"

    await world.publish("review", "Speed test", text)
    world.same = lambda first, second: "different"
    await world.run()
    assert sorted(one.basis for one, _ in await world.claims()) == [
        "independent_evidence",
        "vendor_statement",
    ]


async def test_a_source_cannot_contradict_itself(world: World) -> None:
    world.write = lambda data: proposal(
        claim("Lark 4 is fast.", (1, "Lark 4 is fast."), (1, "Lark 4 is slow.", "contradicts"))
    )
    world.support = lambda data: agree(
        "contradicts" if data["evidence"] == "Lark 4 is slow." else "supports"
    )
    await world.publish("blog", "Lark 4", "Lark 4 is fast. Some say: Lark 4 is slow.")
    await world.run()
    [(one, evidence)] = await world.claims()
    assert (one.uncertainty, len(evidence)) == (None, 1)


async def test_a_summary_that_goes_beyond_the_claims_is_replaced(world: World) -> None:
    text = "Lark 4 is available today."
    await world.publish("blog", "Lark 4 is here", text)

    async def written(refuse: str | None = None, **words: str) -> Event:
        world.write = lambda data: proposal(claim(text, (1, text)), **words)
        world.support = lambda data: agree(
            "neither" if refuse and refuse in data["statement"] else "supports"
        )
        async with system_session(world.engine) as session:
            await session.execute(update(Story).values(read_fingerprints=[]))
        await world.run()
        return await world.one_event()

    good = {"title": "Lark 4 is out", "what_changed": "Lark 4 can be used now."}
    event = await written(**good)
    assert (event.title, event.what_changed) == ("Lark 4 is out", "Lark 4 can be used now.")
    assert event.who_it_affects == "Its users."

    for bad in (
        good | {"what_changed": "Lark 4 is out and 60% cheaper."},
        good | {"what_changed": "Lark 4 is out. Get it at lark.com"},
        good | {"title": " ", "what_changed": " "},
    ):
        event = await written(**bad)
        assert (event.title, event.what_changed) == ("Lark 4 is here", text)
    event = await written("Lark 4 can be used", **good)
    assert (event.title, event.what_changed) == ("Lark 4 is here", text)
    event = await written("Hospitals", **good, who_it_affects="Hospitals.")
    assert event.title == "Lark 4 is out"
    assert event.who_it_affects == "The sources do not say who is affected."


async def test_made_up_topics_and_names_are_left_out(world: World) -> None:
    world.write = lambda data: proposal(
        claim("Lark 4 is out.", (1, "Lark 4 is out.")),
        topics=["models", "gossip"],
        entities=["Lark 4", "Acme", "lark 4 "],
    )
    await world.publish("blog", "News", "Lark 4 is out.")
    await world.run()
    event = await world.one_event()
    assert (event.topics, event.entities) == (["models"], ["Lark 4", "lark 4"])


async def test_a_long_text_is_cut_and_says_so(world: World) -> None:
    text = "Lark 4 is out. " + "More. " * 20_000 + "Lark 3 is gone."
    world.write = lambda data: proposal(
        claim("Lark 4 is out.", (1, "Lark 4 is out.")),
        claim("Lark 3 is gone.", (1, "Lark 3 is gone.")),
    )
    await world.publish("blog", "News", text)
    await world.run()
    event = await world.one_event()
    assert not event.summary_only
    assert event.evidence_limits == "Only the first part of a long text was read."
    # It cannot have read the end, so a quote from there is a guess.
    assert [one.statement for one, _ in await world.claims()] == ["Lark 4 is out."]


# Changes


async def test_a_change_in_a_source_updates_the_event_in_place(world: World) -> None:
    material = {"value": False}

    def write(data: Mapping[str, str]) -> ProposedEvent:
        text = data["source_1_text"]
        return proposal(claim(text, (1, text)), materially_changed=material["value"])

    world.write = write
    await world.publish("blog", "Lark 4", "Lark 4 costs 40% less.", id_="1")
    await world.run()
    first = await world.one_event()
    assert "previous" not in world.asked("event_writing")[-1].data

    await world.publish("blog", "Lark 4", "Lark 4 costs 40% less now.", id_="1")
    await world.run()
    typo = await world.one_event()
    assert (typo.id, typo.revision) == (first.id, 1)
    assert "costs 40% less." in world.asked("event_writing")[-1].data["previous"]

    material["value"] = True
    await world.publish("blog", "Lark 4", "Lark 4 costs 20% less.", id_="1")
    await world.run()
    changed = await world.one_event()
    assert (changed.id, changed.revision) == (first.id, 2)
    [(one, [evidence])] = await world.claims()
    assert one.statement == evidence.quote == "Lark 4 costs 20% less."

    # "Changed", but with nothing new to show for it
    async with system_session(world.engine) as session:
        await session.execute(update(Story).values(read_fingerprints=[]))
    await world.run()
    assert (await world.one_event()).revision == 2


async def test_an_event_stays_when_a_later_try_fails(world: World) -> None:
    await world.publish("blog", "Lark 4", "Lark 4 is available today.", id_="1")
    await world.run()
    world.model.answers["event_writing"] = Refused("declined")
    await world.publish("blog", "Lark 4", "Lark 4 is available in Europe.", id_="1")
    await world.run()
    [(one, _)] = await world.claims()
    assert one.statement == "Lark 4 is available today."
    async with system_session(world.engine) as session:
        assert (await session.scalars(select(Story.outcome))).one() == "no_answer"


async def test_one_story_that_breaks_does_not_stop_the_others(world: World) -> None:
    def write(data: Mapping[str, str]) -> ProposedEvent:
        if "Broken" in data["source_1_about"]:
            raise RuntimeError
        return quote_everything(data)

    world.write = write
    world.same = lambda first, second: "different"
    for number in range(6):
        await world.publish("blog", f"News {'abcdef'[number]}", "Something is new today.")
    await world.publish("other", "Broken", "This one breaks.", days_ago=0.1)
    with pytest.raises(RuntimeError):
        await world.run()
    async with system_session(world.engine) as session:
        assert await session.scalar(select(func.count()).select_from(Event)) == 6


# The job


@pytest.fixture
def queue(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    """Jobs that use the stand-in model, and only the ones that a test queues."""

    async def nothing_is_scheduled(self: PeriodicDeferrer) -> None:
        pass

    monkeypatch.setattr(PeriodicDeferrer, "worker", nothing_is_scheduled)
    monkeypatch.setattr(
        tasks, "create_gateway", lambda settings, engine: Gateway(engine, settings, world.model)
    )


async def run_job(settings: Settings) -> list[Job]:
    """Run the job as the worker does, and return it if it waits for another try."""
    app = create_jobs_app(settings.database_url)
    async with app.open_async():
        await app.configure_task(
            "events:make_events", lock="events:make_events", queueing_lock="events:make_events"
        ).defer_async(timestamp=0)
        async with asyncio.timeout(30):
            await run_worker(settings, wait=False)
        return list(await app.job_manager.list_jobs_async(task="events:make_events"))


async def test_the_job_waits_for_a_key_and_at_a_cap(
    world: World, settings: Settings, queue: None
) -> None:
    await world.publish("blog", "Lark 4", "Lark 4 is available today.")

    # Without a key, the items wait.
    assert await run_job(settings) == []
    assert world.model.requests == []

    with_key = settings.model_copy(update={"anthropic_api_key": SecretStr("not-a-real-key")})
    [paused] = await run_job(with_key.model_copy(update={"llm_daily_cap_usd": Decimal(0)}))
    assert paused.status == "todo"
    assert paused.scheduled_at and paused.scheduled_at > datetime.now(UTC)
    assert world.model.requests == []


async def test_the_job_runs_from_the_queue(world: World, settings: Settings, queue: None) -> None:
    with_key = settings.model_copy(update={"anthropic_api_key": SecretStr("not-a-real-key")})
    await run_job(with_key)  # Nothing to do, so nothing to record
    async with system_session(world.engine) as session:
        assert (await session.scalars(select(JobRun))).all() == []

    await world.publish("blog", "Lark 4", "Lark 4 is available today.")
    assert await run_job(with_key) == []
    assert (await world.one_event()).id
    async with system_session(world.engine) as session:
        run = (await session.scalars(select(JobRun))).one()
        assert (run.task, run.status) == ("events:make_events", "succeeded")
        assert set(await session.scalars(select(UsageRecord.job_run_id))) == {run.id}
