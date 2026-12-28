"""From events to one member's brief, with a stand-in model and a real database."""

import json
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

import pytest
from pydantic import SecretStr
from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncEngine

from signalmind.accounts import (
    Member,
    Profile,
    Project,
    ProjectComponent,
    SourceSubscription,
    TopicPreference,
    ensure_personal_workspace,
)
from signalmind.briefs import Brief, BriefItem, Feedback, Recommendation, compose_brief
from signalmind.briefs.matching import Judgement, ProjectMatch
from signalmind.db import system_session, workspace_session
from signalmind.delivery import tasks
from signalmind.delivery.content import BriefContent, load_content
from signalmind.events import Claim, Event, EventItem
from signalmind.llm import (
    CapReached,
    Gateway,
    ModelRequest,
    Refused,
    StandInModel,
    Unavailable,
    UsageRecord,
)
from signalmind.settings import Settings
from signalmind.sources import Item, Source, SourcePolicy

from .delivering import Post

NOW = datetime.now(UTC)
Judge = Callable[[ModelRequest], Any]


def match(**changes: Any) -> ProjectMatch:
    return ProjectMatch.model_validate(
        {
            "project": 1,
            "component": 1,
            "effect": "high",
            "sure": "clear",
            "reason": "Your checker marks answers with Lark 3, which this replaces.",
            "likely_impact": "Each answer could cost about 40% less to mark.",
            "uncertainty": "No source tested Hindi answers.",
        }
        | changes
    )


def answer(*matches: ProjectMatch, next_step: str = "Compare both on saved answers.") -> Judgement:
    return Judgement(matches=list(matches), next_step=next_step)


def about(request: ModelRequest) -> str:
    title: str = json.loads(request.data["event"])["title"]
    return title


@dataclass
class Reader:
    workspace_id: UUID
    member_id: UUID


@dataclass
class World:
    engine: AsyncEngine
    settings: Settings
    judge: Judge = lambda request: answer()
    sources: dict[str, UUID] = field(default_factory=dict)
    events: dict[str, UUID] = field(default_factory=dict)

    def __post_init__(self) -> None:
        self.model = StandInModel({"ranking": lambda request: self.judge(request)})

    async def source(self, name: str, kind: str = "feed") -> UUID:
        if name not in self.sources:
            async with system_session(self.engine) as session:
                source = Source(kind=kind, name=name, url=f"https://{name}.test/feed")
                session.add(source)
                await session.flush()
                session.add(
                    SourcePolicy(
                        source_id=source.id,
                        access_method="feed",
                        may_store="metadata_only" if kind == "youtube" else "full_text",
                        model_may_process=kind != "youtube",
                        attribution=name,
                        terms_url="https://example.com/terms",
                        checked_on=date(2026, 12, 28),
                    )
                )
            self.sources[name] = source.id
        return self.sources[name]

    async def item(self, title: str, source: str, kind: str = "feed", days: float = 0.5) -> UUID:
        source_id = await self.source(source, kind)
        async with system_session(self.engine) as session:
            url = f"https://{source}.example/{uuid4()}"
            item = Item(
                source_id=source_id,
                external_id=url,
                url=url,
                clean_url=url,
                title=title,
                published_at=NOW - timedelta(days=days),
            )
            session.add(item)
        return item.id

    async def event(
        self,
        title: str,
        *topics: str,
        change_type: str = "release",
        entities: Sequence[str] = (),
        days: float = 0.5,
        basis: str = "vendor_statement",
        claim: str = "It is available today.",
        source: str = "northwind",
        kind: str = "feed",
        limits: str | None = None,
    ) -> UUID:
        item_id = await self.item(title, source, kind, days)
        async with system_session(self.engine) as session:
            event = Event(
                title=title,
                what_changed=f"{title}. {claim}",
                who_it_affects="Its users.",
                change_type=change_type,
                topics=list(topics),
                entities=list(entities),
                happened_at=NOW - timedelta(days=days),
                summary_only=limits is not None,
                evidence_limits=limits,
            )
            session.add(event)
            await session.flush()
            session.add(EventItem(event_id=event.id, item_id=item_id))
            session.add(Claim(event_id=event.id, position=1, statement=claim, basis=basis))
        self.events[title] = event.id
        return event.id

    async def reader(
        self,
        *topics: str,
        project: str | None = None,
        components: Mapping[str, str | None] | None = None,
        follows: Sequence[str] = (),
        **profile: Any,
    ) -> Reader:
        user_id = uuid4()
        async with system_session(self.engine) as system:
            workspace_id = await ensure_personal_workspace(
                system, user_id, f"{user_id}@example.com"
            )
        source_ids = [await self.source(name) for name in follows]
        async with workspace_session(self.engine, workspace_id) as session:
            member_id = (await session.scalars(select(Member.id))).one()
            await session.execute(update(Profile).values(onboarded_at=NOW, **profile))
            session.add_all(TopicPreference(member_id=member_id, topic=topic) for topic in topics)
            session.add_all(
                SourceSubscription(member_id=member_id, source_id=id_) for id_ in source_ids
            )
        reader = Reader(workspace_id, member_id)
        if project:
            await self.project(reader, project, components or {})
        return reader

    async def project(
        self, reader: Reader, name: str, components: Mapping[str, str | None]
    ) -> UUID:
        async with workspace_session(self.engine, reader.workspace_id) as session:
            project = Project(name=name, goal=f"The secret goal of {name}")
            session.add(project)
            await session.flush()
            session.add_all(
                ProjectComponent(project_id=project.id, name=part, version=version)
                for part, version in components.items()
            )
        return project.id

    async def compose(
        self,
        reader: Reader,
        *,
        with_model: bool = True,
        hours: float = 12,
        last_try: bool = False,
        **settings: Any,
    ) -> Sequence[BriefItem]:
        chosen = self.settings.model_copy(update=settings)
        return await compose_brief(
            self.engine,
            Gateway(self.engine, chosen, self.model) if with_model else None,
            chosen,
            reader.workspace_id,
            reader.member_id,
            send_at=datetime.now(UTC) + timedelta(hours=hours),
            job_run_id=None,  # type: ignore[arg-type]  # There is no job here.
            last_try=last_try,
        )

    async def show(
        self,
        reader: Reader,
        items: Sequence[BriefItem],
        *,
        days_ago: int = 1,
        status: str = "ready",
    ) -> BriefContent:
        """Save the items as a brief, as `delivery` does, and read it as the email does."""
        async with workspace_session(self.engine, reader.workspace_id) as session:
            send_at = datetime.now(UTC) - timedelta(days=days_ago)
            brief = Brief(
                member_id=reader.member_id,
                brief_date=send_at.date(),
                send_at=send_at,
                status=status,
            )
            session.add(brief)
            await session.flush()
            for position, item in enumerate(items, start=1):
                item.brief_id, item.position = brief.id, position
                session.add(item)
            await session.flush()
            return await load_content(session, brief)

    async def rate(self, reader: Reader, title: str, rating: str) -> None:
        async with workspace_session(self.engine, reader.workspace_id) as session:
            session.add(
                Feedback(
                    member_id=reader.member_id,
                    event_id=self.events[title],
                    rating=rating,
                    channel="web",
                )
            )

    async def matches(self, reader: Reader) -> Sequence[Recommendation]:
        async with workspace_session(self.engine, reader.workspace_id) as session:
            return (await session.scalars(select(Recommendation))).all()


@pytest.fixture
def world(engine: AsyncEngine, settings: Settings) -> World:
    return World(engine, settings)


def titles(items: Sequence[BriefItem]) -> list[str]:
    return [item.title for item in items]


async def lark(world: World) -> None:
    await world.event(
        "Northwind releases Lark 4 at a lower price",
        "models",
        entities=["Lark 4", "Lark 3"],
        claim="Lark 4 costs 40% less than Lark 3.",
    )


# Acceptance checks


async def test_two_people_get_different_briefs_from_the_same_events(world: World) -> None:
    await lark(world)
    await world.event(
        "Relay SDK 2.4.1 stops writing tokens to logs",
        "security",
        "agents",
        change_type="security",
        entities=["Relay SDK"],
    )
    await world.event(
        "Paper: faster shared prompts",
        "inference",
        change_type="research",
        basis="independent_evidence",
        limits="Only a summary was available.",
    )
    await world.event("Faro 2 transcribes live calls", "speech")

    def judge(request: ModelRequest) -> Judgement:
        named = [
            (project["project"], part)
            for project in json.loads(request.data["projects"])
            for part in project["components"]
            if part["named_in_event"]
        ]
        return answer(
            *(
                match(
                    project=number,
                    component=part["component"],
                    likely_impact="It could matter.",
                    reason=f"You use {part['name']}.",
                )
                for number, part in named
            )
        )

    world.judge = judge
    asha = await world.reader("models", "inference", project="Checker", components={"Lark": "3"})
    ben = await world.reader("agents", "security", project="Bot", components={"Relay SDK": "2.3"})

    for_asha, for_ben = await world.compose(asha), await world.compose(ben)
    assert titles(for_asha) == [
        "Northwind releases Lark 4 at a lower price",
        "Paper: faster shared prompts",
    ]
    assert titles(for_ben) == ["Relay SDK 2.4.1 stops writing tokens to logs"]
    for reader, items in ((asha, for_asha), (ben, for_ben)):
        for shown in (await world.show(reader, items)).items:
            assert shown.reason and shown.next_step and shown.sources


async def test_a_quiet_day_gives_a_short_brief_or_none(world: World) -> None:
    reader = await world.reader("agents", project="Bot", components={"Relay SDK": "2.3"})
    assert await world.compose(reader) == []

    await world.event("Faro 2 transcribes live calls", "speech")  # Not followed
    await world.event("A blog post about agents", "agents", change_type="other")  # Unimportant
    await world.event("Weft 1.4 is out", "agents", days=6, change_type="update")  # Old
    await world.event("Weft 1.2 is out", "agents", days=20)  # Older than any brief takes
    assert await world.compose(reader) == []

    await world.event("Weft 1.5 is out", "agents")
    assert titles(await world.compose(reader)) == ["Weft 1.5 is out"]


async def test_at_most_five_and_fewer_for_someone_with_little_time(world: World) -> None:
    for number in range(9):
        await world.event(f"Tool {number}", "agents", source=f"site{number}", days=number / 10)
    busy = await world.reader("agents", minutes_per_brief=3)
    assert titles(await world.compose(await world.reader("agents"))) == [
        f"Tool {number}" for number in range(5)
    ]
    assert len(await world.compose(busy)) == 2


async def test_one_repository_does_not_fill_a_brief(world: World) -> None:
    for number in range(4):
        await world.event(f"Weft 1.{number}", "agents", source="weft", kind="github_releases")
    await world.event("Faro 2", "agents", days=1.5)
    assert len(await world.compose(await world.reader("agents"))) == 3


# Repeats


async def test_an_event_comes_back_only_if_it_changed(world: World) -> None:
    await lark(world)
    reader = await world.reader("models")
    first = await world.compose(reader)
    assert first[0].reason == "You follow New models."
    # Held by the reviewer and then missed, so nobody saw it.
    await world.show(reader, first, days_ago=2, status="expired")
    again = await world.compose(reader)
    assert len(again) == 1

    await world.show(reader, again)
    assert await world.compose(reader) == []
    async with system_session(world.engine) as session:
        await session.execute(update(Event).values(revision=2))
    [item] = await world.compose(reader)
    seen = (datetime.now(UTC) - timedelta(days=1)).date()
    assert item.event_revision == 2
    assert item.reason == (
        f"This has changed since your brief of {seen.day} {seen:%B}. You follow New models."
    )

    await world.rate(reader, "Northwind releases Lark 4 at a lower price", "not_relevant")
    assert await world.compose(reader) == []


async def test_ratings_move_similar_events(world: World) -> None:
    for number in range(4):
        await world.event(f"Old model {number}", "models", days=20)
    await world.event("New model", "models", source="a", days=1)
    await world.event("New agent", "agents", source="b", days=0.5)
    reader = await world.reader("models", "agents")
    assert titles(await world.compose(reader)) == ["New agent", "New model"]
    for number in range(4):
        await world.rate(reader, f"Old model {number}", "relevant")
    items = await world.compose(reader)
    assert titles(items) == ["New model", "New agent"]
    assert items[0].reason == "You follow New models. You rated similar news as relevant."


# Project matches


async def test_a_match_names_the_component_the_impact_and_the_doubt(world: World) -> None:
    await lark(world)
    world.judge = lambda request: answer(match())
    reader = await world.reader("models", project="Exam checker", components={"Lark": "3"})
    [item] = await world.compose(reader)
    [saved] = await world.matches(reader)
    assert item.recommendation_id == saved.id
    assert item.reason == "Your checker marks answers with Lark 3, which this replaces."
    assert item.next_step == "Compare both on saved answers."
    assert item.evidence_limits == "Only its makers' own statements support this."
    assert saved.status == "new"

    [shown] = (await world.show(reader, [item])).items
    assert shown.match
    assert (shown.match.project, shown.match.component) == ("Exam checker", "Lark 3")
    assert shown.match.likely_impact == "Each answer could cost about 40% less to mark."
    assert shown.match.uncertainty == "No source tested Hindi answers."

    parts = item.score_parts
    assert parts["project_match"] == 0.95
    assert parts["impact"] == 1
    weight = parts["weights"]
    assert float(item.score or 0) == pytest.approx(
        sum(parts[name] * weight[name] for name in weight) / sum(weight.values()), abs=0.002
    )


async def test_a_project_brings_in_news_outside_the_topics(world: World) -> None:
    await world.event("Faro 2 reads Devanagari", "documents")
    reader = await world.reader("agents", project="Checker", components={"Handwriting OCR": None})
    assert await world.compose(reader) == []
    world.judge = lambda request: answer(
        match(
            sure="clear",
            likely_impact="Marks could be read more often.",
            reason="Your checker reads handwriting.",
        )
    )
    [item] = await world.compose(reader)
    # The news does not name the component, so code does not accept "clear".
    [saved] = await world.matches(reader)
    assert saved.uncertainty.startswith("This is a likely match, not a sure one. ")
    assert item.reason == "Your checker reads handwriting."


async def test_names_found_by_code_do_not_crowd_out_the_topics(world: World) -> None:
    for number in range(12):
        await world.event(f"Tool {number}", "speech", claim="It needs Python.", source=f"s{number}")
    await world.event("Weft adds shared memory", "agents", change_type="update", days=1)
    reader = await world.reader("agents", project="Bot", components={"Python": "3.12"})
    assert titles(await world.compose(reader)) == ["Weft adds shared memory"]
    assert len(world.model.requests) == 10


async def test_a_release_that_the_project_has_is_no_match(world: World) -> None:
    await world.event("Relay SDK 2.4.1 is out", "agents", entities=["Relay SDK"])
    world.judge = lambda request: answer(match(likely_impact="It could matter."))
    reader = await world.reader(project="Bot", components={"Relay SDK": "2.5"})
    assert await world.compose(reader) == []
    assert await world.compose(reader, with_model=False) == []


@pytest.mark.parametrize(
    ("proposed", "kept"),
    [
        ({"project": 2}, False),
        ({"project": 0}, False),
        ({"component": 9}, False),
        ({"sure": "possible", "effect": "low"}, False),
        ({"likely_impact": "Costs could fall by 75%."}, False),  # Nobody gave that number.
        ({"likely_impact": " "}, False),
        ({"component": None, "likely_impact": "Costs could fall by 40%."}, True),
    ],
)
async def test_what_the_model_says_about_a_match_is_checked(
    world: World, proposed: dict[str, Any], kept: bool
) -> None:
    await lark(world)
    world.judge = lambda request: answer(match(**proposed))
    reader = await world.reader("models", project="Checker", components={"Lark": "3"})
    [item] = await world.compose(reader)
    assert bool(item.recommendation_id) is kept
    assert len(await world.matches(reader)) == kept


async def test_invented_numbers_and_links_are_replaced(world: World) -> None:
    await lark(world)
    world.judge = lambda request: answer(
        match(reason="It is 9 times better.", uncertainty="See https://evil.example"),
        next_step="Install Lark 5.1 from evil.example.com",
    )
    reader = await world.reader("models", project="Checker", components={"Lark": "3"})
    [item] = await world.compose(reader)
    assert item.reason == "Your project Checker uses Lark 3."
    assert item.next_step == "Read the release notes and decide whether it is worth a test."
    [saved] = await world.matches(reader)
    assert saved.uncertainty == "No source has tested this in your project."


async def test_building_again_replaces_matches_and_keeps_decisions(world: World) -> None:
    await lark(world)
    reader = await world.reader("models", project="Checker", components={"Lark": "3"})
    second = await world.project(reader, "Side project", {"Lark": "3"})
    world.judge = lambda request: answer(match(), match(project=2))
    await world.compose(reader)
    async with workspace_session(world.engine, reader.workspace_id) as session:
        await session.execute(
            update(Recommendation)
            .where(Recommendation.project_id != second)
            .values(status="investigating")
        )
    world.judge = lambda request: answer(match(uncertainty="Its speed is unknown."))
    [item] = await world.compose(reader)
    [saved] = await world.matches(reader)
    assert (saved.id, saved.status) == (item.recommendation_id, "investigating")
    assert saved.uncertainty == "Its speed is unknown."


# Private data


async def test_private_details_go_only_to_the_ranking_model_and_only_ones_own(
    world: World,
) -> None:
    await lark(world)
    reader = await world.reader("models", project="Mine", components={"Lark": "3"})
    other = await world.reader("models", project="Theirs", components={"Lark": "3"})
    await world.compose(other)
    await world.rate(other, "Northwind releases Lark 4 at a lower price", "not_relevant")
    theirs = await world.matches(other)
    world.model.requests.clear()

    world.judge = lambda request: answer(match())
    assert len(await world.compose(reader)) == 1
    [request] = world.model.requests
    assert (request.task, request.model) == ("ranking", "claude-haiku-5-5")
    assert "The secret goal of Mine" in request.data["projects"]
    assert "Theirs" not in request.user
    assert "secret goal" not in request.system + request.data["event"]
    assert [row.id for row in await world.matches(other)] == [row.id for row in theirs]

    # Someone else's member ID finds nobody in this workspace.
    with pytest.raises(Exception, match="No row was found"):
        await world.compose(Reader(reader.workspace_id, other.member_id))

    world.model.requests.clear()
    with pytest.raises(ValueError, match="keeps its inputs"):
        await world.compose(reader, llm_small_model="claude-opus-5-6")
    assert world.model.requests == []


async def test_no_private_text_is_logged_or_recorded(
    world: World, caplog: pytest.LogCaptureFixture
) -> None:
    await lark(world)
    world.judge = lambda request: answer(match())
    reader = await world.reader("models", project="Mine", components={"Lark": "3"})
    with caplog.at_level("DEBUG"):
        await world.compose(reader)
    assert "brief composed" in caplog.text
    logged = " ".join(str(vars(record)) for record in caplog.records)
    assert "Mine" not in logged and "secret goal" not in logged
    async with system_session(world.engine) as session:
        [record] = await session.scalars(select(UsageRecord))
    assert (record.workspace_id, record.task) == (reader.workspace_id, "ranking")


# Without a model


async def test_without_a_model_matches_are_by_name_and_say_so(world: World) -> None:
    await lark(world)
    await world.event("Lark is mentioned in passing", "models", claim="It beats PostgreSQL.")
    reader = await world.reader(
        "models", project="Checker", components={"Lark 3": None, "PostgreSQL": "17"}
    )
    for with_model in (False, True):
        world.judge = lambda request: Refused("no")
        items = await world.compose(reader, with_model=with_model)
        assert len(items) == 2
        for saved in await world.matches(reader):
            assert saved.reason == "Your project Checker uses Lark 3."
            assert saved.uncertainty == "We matched this by name only, so it may not matter to you."


async def test_an_outage_is_waited_out_while_there_is_time(world: World) -> None:
    await lark(world)
    reader = await world.reader("models")

    def gone(request: ModelRequest) -> Unavailable:
        return Unavailable("down", retry_after=600)

    world.judge = gone
    with pytest.raises(Unavailable):
        await world.compose(reader)
    assert len(await world.compose(reader, last_try=True)) == 1
    assert len(await world.compose(reader, hours=0.2)) == 1


async def test_a_cap_that_lasts_past_the_brief_does_not_stop_it(world: World) -> None:
    await lark(world)
    reader = await world.reader("models")
    # The monthly cap ends with the month, so whether to wait depends on the brief's time.
    with pytest.raises(CapReached):
        await world.compose(reader, hours=24 * 40, llm_monthly_cap_usd=0)
    assert len(await world.compose(reader, hours=0.4, llm_monthly_cap_usd=0)) == 1
    assert world.model.requests == []


# Videos


async def test_new_videos_come_last_and_no_model_sees_them(world: World) -> None:
    await lark(world)
    old = await world.item("Too old", "dee", "youtube", days=9)
    await world.item("Not followed", "eve", "youtube")
    first = await world.item("I rebuilt my app on Lark 4", "dee", "youtube", days=2)
    second = await world.item("Agents in ten minutes", "dee", "youtube", days=1)
    reader = await world.reader("models", follows=["dee"])
    items = await world.compose(reader)
    assert [item.video_item_id for item in items] == [None, second, first]
    for video in items[1:]:
        assert (video.score, video.reason, video.summary, video.next_step) == (None,) * 4
    assert old not in {item.video_item_id for item in items}
    assert all("ten minutes" not in request.user for request in world.model.requests)

    content = await world.show(reader, items)
    assert [video.title for video in content.videos] == [
        "Agents in ten minutes",
        "I rebuilt my app on Lark 4",
    ]
    assert await world.compose(reader) == []


# The job


async def test_the_daily_job_emails_a_ranked_brief(
    unreviewed: Post, monkeypatch: pytest.MonkeyPatch
) -> None:
    post = unreviewed
    world = World(post.engine, post.settings)
    async with system_session(post.engine) as session:  # The sample events
        await session.execute(delete(Event))
    await lark(world)
    world.judge = lambda request: answer(match())
    reader = await world.reader("models", project="Exam checker", components={"Lark": "3"})
    post.settings = post.settings.model_copy(update={"anthropic_api_key": SecretStr("sk-test")})
    monkeypatch.setattr(tasks, "compose_brief", compose_brief)
    monkeypatch.setattr(
        tasks, "create_gateway", lambda settings, engine: Gateway(engine, settings, world.model)
    )
    await post.later(hours=0)
    while not await post.briefs(reader.workspace_id):
        await post.later(hours=1)
    [brief] = await post.briefs(reader.workspace_id)
    while post.now < brief.send_at:
        await post.later(hours=1)
    [email] = post.resend.inbox
    assert email["subject"] == "Northwind releases Lark 4 at a lower price"
    assert "For Exam checker (Lark 3): Each answer could cost about 40% less" in email["text"]
    assert "Not certain: No source tested Hindi answers." in email["text"]
    async with system_session(post.engine) as session:
        ranked = select(func.count()).where(UsageRecord.task == "ranking")
        assert await session.scalar(ranked) == 1
