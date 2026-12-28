"""Invented sources, events and briefs, for building pages before real ones exist.

Each of two people has a finished brief for today and one for tomorrow that waits for review.

    python -m signalmind.sample_data
    python -m signalmind.sample_data you@example.com

With an address it also gives that person the sample briefs. They must have signed in once.
Loading it again changes nothing. Sample events are shared content, so every user of the
database would see them; it therefore refuses a database that is not on this machine.
"""

import asyncio
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, time, timedelta
from decimal import Decimal
from uuid import UUID, uuid5
from zoneinfo import ZoneInfo

from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncEngine

from signalmind.accounts import (
    Member,
    Profile,
    Project,
    ProjectComponent,
    SourceSubscription,
    TopicPreference,
    ensure_personal_workspace,
    invite,
    list_workspace_ids,
)
from signalmind.briefs import (
    Brief,
    BriefItem,
    Feedback,
    Recommendation,
    RecommendationChange,
    SavedItem,
    Visit,
)
from signalmind.db import (
    SystemSession,
    WorkspaceSession,
    create_engine,
    system_session,
    workspace_session,
)
from signalmind.delivery import Delivery
from signalmind.events import (
    Claim,
    ClaimEvidence,
    Event,
    EventItem,
    ItemComparison,
    ItemReview,
    Story,
)
from signalmind.jobs import JobRun
from signalmind.llm import UsageRecord
from signalmind.quality import ClaimCheck
from signalmind.settings import get_settings
from signalmind.sources import Item, ItemVersion, Source, SourcePolicy

# "db" is PostgreSQL's name inside Docker Compose.
LOCAL_HOSTS = {"localhost", "127.0.0.1", "db"}


def sample_id(name: str) -> UUID:
    """The same ID on every load."""
    return uuid5(UUID("5f0c3a86-3f0e-4c43-9a53-0f6f4c6f7a11"), name)


@dataclass(frozen=True)
class Person:
    key: str
    email: str
    time_zone: str
    job_role: str
    topics: tuple[str, ...]
    project: str
    goal: str
    constraints: str
    components: tuple[tuple[str, str | None], ...]
    # Event, reason, next step, score; the first one matches the project's first component.
    picks: tuple[tuple[str, str, str, str], ...]
    likely_impact: str
    uncertainty: str
    # Event, reason, next step and score of the one item in tomorrow's brief
    tomorrow: tuple[str, str, str, str]

    @property
    def user_id(self) -> UUID:
        return sample_id(f"user {self.key}")


ASHA = Person(
    key="asha",
    email="asha@example.com",
    time_zone="Asia/Kolkata",
    job_role="AI engineer",
    topics=("models", "inference"),
    project="Exam answer checker",
    goal="Give students useful feedback on handwritten answers within ten seconds.",
    constraints="Must work in Hindi and English. Model spend under $200 a month.",
    components=(("Lark", "3"), ("PostgreSQL", "17")),
    picks=(
        (
            "lark-4",
            "Your project uses Lark 3, and this is its successor.",
            "Run 50 saved Hindi answers through both versions and compare the marks.",
            "0.91",
        ),
        (
            "cache-paper",
            "You follow inference, and response time is one of your project's goals.",
            "Read the abstract and check whether your prompts share a long opening.",
            "0.64",
        ),
    ),
    likely_impact="A lower cost per answer, if quality in Hindi holds.",
    uncertainty="No source tested Hindi, so the published scores may not carry over.",
    tomorrow=(
        "relay-fix",
        "It is a security fix in a library that many AI apps use.",
        "Search your lock files for Relay SDK, in case another package brings it in.",
        "0.52",
    ),
)
BEN = Person(
    key="ben",
    email="ben@example.com",
    time_zone="America/New_York",
    job_role="Startup founder",
    topics=("agents", "security"),
    project="Support assistant",
    goal="Answer common support questions without a person.",
    constraints="Customer messages must stay in the United States.",
    components=(("Relay SDK", "2.3"), ("Python", "3.12")),
    picks=(
        (
            "relay-fix",
            "Your project uses Relay SDK 2.3, which this release says is affected.",
            "Upgrade to 2.4.1 and rotate any tokens that were written to logs.",
            "0.95",
        ),
        (
            "lark-4",
            "It is the most widely covered model release this week.",
            "Skip it unless model cost is a problem for you today.",
            "0.47",
        ),
    ),
    likely_impact="Access tokens may already be in your logs.",
    uncertainty="The notes do not say which settings turn on the affected logging.",
    tomorrow=(
        "cache-paper",
        "Support questions often start with the same long instructions.",
        "Measure how much of each request is the same text.",
        "0.58",
    ),
)
PEOPLE = (ASHA, BEN)


async def load_sample_data(engine: AsyncEngine) -> dict[str, UUID]:
    """Load whatever is missing. Returns each sample person's workspace."""
    now = datetime.now(UTC)
    async with system_session(engine) as session:
        if await session.get(Source, sample_id("source northwind")) is None:
            await _add_sources(session, now)
            await _add_events(session, now)
            session.add(
                ClaimCheck(
                    sample="Sample data",
                    position=1,
                    event_title="Lark 4",
                    statement="Lark 4 is available today.",
                    quotes=[
                        {
                            "quote": "Lark 4 is available today",
                            "source": "Northwind",
                            "title": "Introducing Lark 4",
                            "url": "https://northwind.example/lark-4",
                        }
                    ],
                    verdict="supported",
                    checked_at=now,
                )
            )

    workspaces = {}
    for person in PEOPLE:
        async with system_session(engine) as session:
            await invite(session, person.email)
            workspace_id = await ensure_personal_workspace(session, person.user_id, person.email)
            run_id = sample_id(f"run {person.key}")
            if await session.get(JobRun, run_id) is None:
                await _add_operations(session, run_id, workspace_id)
        async with workspace_session(engine, workspace_id) as own:
            if (await own.scalars(select(Brief).limit(1))).first() is None:
                await _add_person(own, person, now)
        workspaces[person.key] = workspace_id
    return workspaces


async def give_sample_briefs(engine: AsyncEngine, email: str) -> bool:
    """Give a person who has signed in the first sample person's project and brief."""
    now = datetime.now(UTC)
    async with system_session(engine) as session:
        workspace_ids = await list_workspace_ids(session)
    for workspace_id in workspace_ids:
        async with workspace_session(engine, workspace_id) as own:
            if await own.scalar(select(Member.id).where(Member.email == email.strip().lower())):
                if await own.scalar(select(Brief.id).limit(1)) is None:
                    await _add_person(own, ASHA, now)
                return True
    return False


async def _add_sources(session: SystemSession, now: datetime) -> None:
    def source(key: str, kind: str, name: str, url: str) -> Source:
        # Never enabled: these addresses do not exist.
        return Source(id=sample_id(f"source {key}"), kind=kind, name=name, url=url)

    def policy(key: str, method: str, store: str, by: str, days: int | None = None) -> SourcePolicy:
        return SourcePolicy(
            source_id=sample_id(f"source {key}"),
            access_method=method,
            may_store=store,
            keep_days=days,
            model_may_process=days is None,
            attribution=by,
            terms_url="https://example.com/terms",
            checked_on=now.date(),
        )

    session.add_all(
        [
            source("northwind", "feed", "Northwind Labs blog", "https://northwind.example/feed"),
            source("review", "feed", "The Model Review", "https://review.example/feed"),
            source("relay", "github_releases", "Relay SDK", "https://github.example/relay/sdk"),
            source("papers", "arxiv", "Sample papers", "https://papers.example/inference"),
            source("channel", "youtube", "Build With Dee", "https://video.example/@dee"),
        ]
    )
    await session.flush()
    session.add_all(
        [
            policy("northwind", "feed", "full_text", "Northwind Labs"),
            policy("review", "feed", "full_text", "The Model Review"),
            policy("relay", "api", "full_text", "Relay SDK contributors"),
            policy("papers", "api", "summary_only", "The paper's authors"),
            policy("channel", "api", "metadata_only", "Build With Dee on YouTube", days=30),
        ]
    )
    await session.flush()

    # Item, source, title, content level, text
    items = [
        (
            "lark-post",
            "northwind",
            "Introducing Lark 4",
            "full_text",
            "Lark 4 is available today. It costs 40% less per token than Lark 3. In our tests it"
            " matches Lark 3 on every benchmark we track.",
        ),
        (
            "lark-review",
            "review",
            "Lark 4, tested",
            "full_text",
            "We ran 1,200 prompts through Lark 4. The bill was 38% lower than with Lark 3. It"
            " scored below Lark 3 on long documents, by four points.",
        ),
        (
            "relay-notes",
            "relay",
            "Relay SDK 2.4.1",
            "full_text",
            "Fixes a bug that wrote access tokens to debug logs. Versions 2.0 to 2.4.0 are"
            " affected. Upgrade and rotate your tokens.",
        ),
        (
            "cache-abstract",
            "papers",
            "Sharing prompt openings across requests",
            "summary_only",
            "We reuse work across requests that start with the same text. On our test workload the"
            " median response time falls by 31%.",
        ),
        ("dee-video", "channel", "I rebuilt my app on Lark 4", "metadata_only", None),
    ]
    for hours, (key, source_key, title, level, body) in enumerate(items, start=20):
        url = f"https://{source_key}.example/{key}"
        session.add(
            Item(
                id=sample_id(f"item {key}"),
                source_id=sample_id(f"source {source_key}"),
                external_id=key,
                url=f"{url}?utm_source=feed",
                clean_url=url,
                title=title,
                published_at=now - timedelta(hours=hours),
            )
        )
        await session.flush()
        session.add(
            ItemVersion(
                id=sample_id(f"version {key}"),
                item_id=sample_id(f"item {key}"),
                number=1,
                title=title,
                content_level=level,
                body=body,
                fingerprint=f"sample-{key}",
            )
        )
    await session.flush()


async def _add_events(session: SystemSession, now: datetime) -> None:
    session.add_all(
        [
            Event(
                id=sample_id("event lark-4"),
                title="Northwind releases Lark 4 at a lower price",
                what_changed="Lark 4 replaces Lark 3 and costs about 40% less per token.",
                who_it_affects="Teams that run Lark 3 in production.",
                change_type="release",
                topics=["models"],
                entities=["Lark 4", "Lark 3", "Northwind Labs"],
                happened_at=now - timedelta(hours=20),
                summary_only=False,
            ),
            Event(
                id=sample_id("event relay-fix"),
                title="Relay SDK 2.4.1 stops writing tokens to logs",
                what_changed="Versions 2.0 to 2.4.0 could write access tokens to debug logs.",
                who_it_affects="Anyone running Relay SDK 2.0 to 2.4.0.",
                change_type="security",
                topics=["agents", "security"],
                entities=["Relay SDK 2.4.1"],
                happened_at=now - timedelta(hours=22),
                summary_only=False,
            ),
            Event(
                id=sample_id("event cache-paper"),
                title="Paper: reusing shared prompt openings cuts response time",
                what_changed="The authors report a 31% lower median response time.",
                who_it_affects="Teams whose requests start with the same long text.",
                change_type="research",
                topics=["inference"],
                happened_at=now - timedelta(hours=23),
                summary_only=True,
                evidence_limits="Only a summary was available, not the full text.",
            ),
        ]
    )
    await session.flush()
    covered = [
        ("lark-4", "lark-post"),
        ("lark-4", "lark-review"),
        ("relay-fix", "relay-notes"),
        ("cache-paper", "cache-abstract"),
    ]
    session.add_all(
        EventItem(event_id=sample_id(f"event {event}"), item_id=sample_id(f"item {item}"))
        for event, item in covered
    )
    await _add_stories(session, covered)

    # Event, statement, basis, uncertainty, then each quote with its item and stance
    claims = [
        (
            "lark-4",
            "Lark 4 costs about 40% less than Lark 3.",
            "independent_evidence",
            None,
            [
                ("lark-post", "It costs 40% less per token than Lark 3.", "supports"),
                ("lark-review", "The bill was 38% lower than with Lark 3.", "supports"),
            ],
        ),
        (
            "lark-4",
            "Lark 4 matches Lark 3 on quality.",
            "vendor_statement",
            "An independent test found lower scores on long documents.",
            [
                ("lark-post", "it matches Lark 3 on every benchmark we track", "supports"),
                ("lark-review", "It scored below Lark 3 on long documents", "contradicts"),
            ],
        ),
        (
            "relay-fix",
            "Relay SDK 2.0 to 2.4.0 could write access tokens to debug logs.",
            "vendor_statement",
            None,
            [("relay-notes", "Versions 2.0 to 2.4.0 are affected.", "supports")],
        ),
        (
            "cache-paper",
            "Median response time fell by 31% in the authors' test.",
            "vendor_statement",
            "Only the abstract was read.",
            [("cache-abstract", "the median response time falls by 31%", "supports")],
        ),
    ]
    for position, (event, statement, basis, uncertainty, quotes) in enumerate(claims, start=1):
        claim_id = sample_id(f"claim {position}")
        session.add(
            Claim(
                id=claim_id,
                event_id=sample_id(f"event {event}"),
                position=position,
                statement=statement,
                basis=basis,
                uncertainty=uncertainty,
            )
        )
        await session.flush()
        session.add_all(
            ClaimEvidence(
                claim_id=claim_id,
                item_version_id=sample_id(f"version {item}"),
                quote=quote,
                stance=stance,
            )
            for item, quote, stance in quotes
        )


async def _add_stories(session: SystemSession, covered: Sequence[tuple[str, str]]) -> None:
    """How the sample items became the sample events."""
    session.add_all(
        Story(
            id=sample_id(f"event {event}"),
            read_fingerprints=sorted(f"sample-{item}" for other, item in covered if other == event),
            outcome="written",
            tries=1,
        )
        for event in dict.fromkeys(event for event, _ in covered)
    )
    await session.flush()
    session.add_all(
        ItemReview(
            item_id=sample_id(f"item {item}"),
            item_version_id=sample_id(f"version {item}"),
            outcome="kept",
            reason="It reports a change to software that people build with.",
            story_id=sample_id(f"event {event}"),
        )
        for event, item in covered
    )
    first, second = sorted((sample_id("item lark-post"), sample_id("item lark-review")))
    session.add(
        ItemComparison(
            item_id=first,
            other_item_id=second,
            verdict="same",
            reason="Both report the release of Lark 4.",
        )
    )


async def _add_operations(session: SystemSession, run_id: UUID, workspace_id: UUID) -> None:
    session.add(
        JobRun(
            id=run_id,
            task="sample",
            status="succeeded",
            workspace_id=workspace_id,
            model="sample-model",
            budget_usd=Decimal("0.05"),
            finished_at=datetime.now(UTC),
        )
    )
    await session.flush()
    session.add(
        UsageRecord(
            job_run_id=run_id,
            workspace_id=workspace_id,
            task="sample",
            model="sample-model",
            prompt_version="sample",
            outcome="ok",
            input_tokens=1200,
            output_tokens=150,
            cost_usd=Decimal("0.002"),
        )
    )


async def _add_person(session: WorkspaceSession, person: Person, now: datetime) -> None:
    member_id = (await session.execute(select(Member.id))).scalar_one()
    await session.execute(
        update(Profile).values(
            job_role=person.job_role, time_zone=person.time_zone, onboarded_at=now
        )
    )
    # Someone who signed in may have chosen some of these already.
    await session.execute(
        insert(TopicPreference)
        .values([{"member_id": member_id, "topic": topic} for topic in person.topics])
        .on_conflict_do_nothing()
    )
    await session.execute(
        insert(SourceSubscription)
        .values(
            [
                {"member_id": member_id, "source_id": source_id}
                for source_id in await session.scalars(select(Source.id))
            ]
        )
        .on_conflict_do_nothing()
    )
    project = Project(
        name=person.project,
        goal=person.goal,
        constraints=person.constraints,
        environment="One cloud region, deployed from GitHub",
    )
    session.add(project)
    await session.flush()
    components = [
        ProjectComponent(project_id=project.id, name=name, version=version)
        for name, version in person.components
    ]
    session.add_all(components)

    today = now.astimezone(ZoneInfo(person.time_zone)).date()
    brief = Brief(
        member_id=member_id,
        brief_date=today,
        # Early in the morning the hour is still to come, and the brief would not show yet.
        send_at=min(datetime.combine(today, time(8), ZoneInfo(person.time_zone)), now),
        status="ready",
    )
    session.add(brief)
    await session.flush()

    first_event_id = sample_id(f"event {person.picks[0][0]}")
    match = Recommendation(
        project_id=project.id,
        component_id=components[0].id,
        event_id=first_event_id,
        reason=person.picks[0][1],
        likely_impact=person.likely_impact,
        uncertainty=person.uncertainty,
        relevance=Decimal(person.picks[0][3]),
        status="investigating",
    )
    session.add(match)
    await session.flush()
    session.add(
        RecommendationChange(
            recommendation_id=match.id, member_id=member_id, status="investigating"
        )
    )

    items = [
        await _pick(session, brief, position, pick)
        for position, pick in enumerate(person.picks, start=1)
    ]
    items[0].recommendation_id = match.id
    video = await session.get_one(Item, sample_id("item dee-video"))
    items.append(
        BriefItem(
            brief_id=brief.id,
            position=len(items) + 1,
            title=video.title,
            video_item_id=video.id,
        )
    )
    session.add_all(items)
    await session.flush()

    tomorrow = today + timedelta(days=1)
    held = Brief(
        member_id=member_id,
        brief_date=tomorrow,
        send_at=datetime.combine(tomorrow, time(8), ZoneInfo(person.time_zone)),
        status="in_review",
    )
    session.add(held)
    await session.flush()
    session.add(await _pick(session, held, 1, person.tomorrow))

    session.add_all(
        [
            Feedback(
                member_id=member_id,
                event_id=first_event_id,
                brief_item_id=items[0].id,
                rating="relevant",
                channel="web",
            ),
            Visit(member_id=member_id, day=now.date()),
            SavedItem(member_id=member_id, event_id=first_event_id, note="Look at this on Monday"),
            SavedItem(
                member_id=member_id,
                url="https://example.com/guide",
                title="A guide I found",
                note="No feed covers this site",
            ),
            Delivery(
                brief_id=brief.id,
                channel="email",
                recipient=person.email,
                status="delivered",
                sent_at=now,
            ),
        ]
    )


async def _pick(
    session: WorkspaceSession, brief: Brief, position: int, pick: tuple[str, str, str, str]
) -> BriefItem:
    key, reason, next_step, score = pick
    event = await session.get_one(Event, sample_id(f"event {key}"))
    return BriefItem(
        brief_id=brief.id,
        position=position,
        title=event.title,
        event_id=event.id,
        event_revision=event.revision,
        summary=event.what_changed,
        reason=reason,
        next_step=next_step,
        evidence_limits="Only a summary was available." if event.summary_only else None,
        score=Decimal(score),
        score_parts={"topic_fit": float(score)},
    )


async def main() -> None:
    database_url = get_settings().database_url
    if any(host["host"] not in LOCAL_HOSTS for host in database_url.hosts()):
        sys.exit("Sample data is only for a database on this machine.")
    engine = create_engine(database_url)
    try:
        await load_sample_data(engine)
        for email in sys.argv[1:]:
            if not await give_sample_briefs(engine, email):
                sys.exit(f"{email} has not signed in yet. Sign in once, then run this again.")
    finally:
        await engine.dispose()
    sys.stdout.write("Sample data is loaded.\n")


if __name__ == "__main__":
    asyncio.run(main())
