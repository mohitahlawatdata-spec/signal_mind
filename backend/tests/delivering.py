"""A stand-in for Resend, and a worker whose clock the tests can set."""

import json
from collections.abc import AsyncIterator, Callable, Sequence
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

import httpx2
import procrastinate
import psycopg
import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncEngine

from signalmind.accounts import Member, Profile, ensure_personal_workspace, invite
from signalmind.briefs import Brief, BriefItem
from signalmind.db import WorkspaceSession, system_session, workspace_session
from signalmind.delivery import Delivery, mailer
from signalmind.delivery.mailer import Mailer
from signalmind.jobs import WorkerResources, create_jobs_app
from signalmind.sample_data import load_sample_data, sample_id
from signalmind.settings import Settings

REVIEWER = "reviewer@example.com"
WEBHOOK_SECRET = "whsec_c2lnbmFsbWluZC10ZXN0LXNlY3JldA=="  # noqa: S105


class Resend:
    """Keeps what readers would get. Like the real one, it ignores a key it has seen, and
    refuses that key with another message."""

    def __init__(self) -> None:
        self.inbox: list[dict[str, Any]] = []
        self.requests: list[httpx2.Request] = []
        self.answers: list[httpx2.Response | Exception] = []  # Given first, before sending
        self.after_accepting: Exception | None = None  # The answer is lost on its way back
        self._keys: dict[str, tuple[bytes, str]] = {}

    async def __call__(self, request: httpx2.Request) -> httpx2.Response:
        self.requests.append(request)
        assert request.url == "https://api.resend.com/emails"
        if self.answers:
            answer = self.answers.pop(0)
            if isinstance(answer, Exception):
                raise answer
            return answer
        body = await request.aread()
        key = request.headers["Idempotency-Key"]
        if key in self._keys:
            seen, email_id = self._keys[key]
            if seen != body:
                return httpx2.Response(409, json={"name": "invalid_idempotent_request"})
            return httpx2.Response(200, json={"id": email_id})
        email_id = str(uuid4())
        self._keys[key] = (body, email_id)
        self.inbox.append(json.loads(body) | {"id": email_id})
        if self.after_accepting:
            error, self.after_accepting = self.after_accepting, None
            raise error
        return httpx2.Response(200, json={"id": email_id})

    def to(self, address: str) -> list[dict[str, Any]]:
        return [email for email in self.inbox if email["to"] == [address]]


@dataclass
class Post:
    """The delivery jobs, with readers, a stand-in Resend and a clock."""

    engine: AsyncEngine
    settings: Settings
    app: procrastinate.App
    resend: Resend
    monkeypatch: pytest.MonkeyPatch
    now: datetime = field(default_factory=lambda: datetime.now(UTC))
    # What the composer gives: item titles, or nothing on a quiet day
    titles: Sequence[str] = ("First story", "Second story")

    async def reader(self, email: str, **profile: Any) -> UUID:
        """Someone who finished onboarding. Returns their workspace."""
        async with system_session(self.engine) as system:
            await invite(system, email)
            workspace_id = await ensure_personal_workspace(system, uuid4(), email)
        async with workspace_session(self.engine, workspace_id) as session:
            found = (await session.scalars(select(Profile))).one()
            found.onboarded_at = self.now
            for name, value in profile.items():
                setattr(found, name, value)
        return workspace_id

    async def compose(
        self, _engine: AsyncEngine, _workspace: UUID, _member: UUID, **_: Any
    ) -> list[BriefItem]:
        return [story(title) for title in self.titles]

    async def tick(self) -> None:
        """What the worker does in one minute: plan, then run every job that is ready."""
        await self.app.configure_task("delivery:run_briefs").defer_async(timestamp=0)
        await self.work()

    async def work(self) -> None:
        await self.app.run_worker_async(
            wait=False,
            install_signal_handlers=False,
            additional_context={"resources": WorkerResources(self.settings, self.engine)},
        )

    async def later(self, **by: float) -> None:
        self.now += timedelta(**by)
        await self.tick()

    def mailer(self) -> AbstractAsyncContextManager[Mailer]:
        return mailer.open_mailer(self.settings, httpx2.MockTransport(self.resend))

    async def retry_now(self) -> None:
        """Skip the wait before the next try of failed jobs."""
        async with await psycopg.AsyncConnection.connect(
            str(self.settings.database_url)
        ) as connection:
            await connection.execute("UPDATE jobs.procrastinate_jobs SET scheduled_at = NULL")
        await self.work()

    @asynccontextmanager
    async def inside(self, workspace_id: UUID) -> AsyncIterator[WorkspaceSession]:
        async with workspace_session(self.engine, workspace_id) as session:
            yield session

    async def briefs(self, workspace_id: UUID) -> list[Brief]:
        async with self.inside(workspace_id) as session:
            return list(await session.scalars(select(Brief).order_by(Brief.brief_date)))

    async def delivery(self, workspace_id: UUID) -> Delivery:
        async with self.inside(workspace_id) as session:
            return (await session.scalars(select(Delivery))).one()

    async def email_status(self, workspace_id: UUID) -> str:
        async with self.inside(workspace_id) as session:
            return (await session.scalars(select(Member.email_status))).one()

    async def approve(self, workspace_id: UUID) -> None:
        async with self.inside(workspace_id) as session:
            for brief in await session.scalars(select(Brief).where(Brief.status == "in_review")):
                brief.status, brief.approved_at = "ready", self.now


def story(title: str) -> BriefItem:
    return BriefItem(
        title=title,
        event_id=sample_id("event lark-4"),
        event_revision=1,
        summary="What changed.",
        reason="Why it was picked.",
        next_step="What to try.",
        score=1,
    )


@asynccontextmanager
async def open_post(
    engine: AsyncEngine, database: Any, monkeypatch: pytest.MonkeyPatch, **settings: Any
) -> AsyncIterator[Post]:
    chosen: dict[str, Any] = {
        "resend_api_key": "re_test",
        "resend_webhook_secret": WEBHOOK_SECRET,
        "email_from": "SignalMind <brief@mail.example.org>",
        "reviewer_email": REVIEWER,
    } | settings
    config = Settings(database_url=database, **chosen)
    app = create_jobs_app(config.database_url)
    resend = Resend()
    async with app.open_async():
        post = Post(engine, config, app, resend, monkeypatch)
        set_clock(monkeypatch, lambda: post.now)
        monkeypatch.setattr("signalmind.delivery.tasks.open_mailer", lambda _: post.mailer())
        monkeypatch.setattr("signalmind.delivery.tasks.compose_brief", post.compose)
        await load_sample_data(engine)  # The event that stories are about
        # The sample people have briefs of their own, which would mix with those of the test.
        with psycopg.connect(str(database)) as connection:
            connection.execute("DELETE FROM signalmind.workspace")
        yield post


def set_clock(monkeypatch: pytest.MonkeyPatch, now: Callable[[], datetime]) -> None:
    class Clock(datetime):
        @classmethod
        def now(cls, tz: Any = None) -> datetime:  # type: ignore[override]
            return now()

    for module in ("tasks", "send", "review"):
        monkeypatch.setattr(f"signalmind.delivery.{module}.datetime", Clock)
