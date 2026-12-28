import logging
from collections.abc import Iterator
from typing import Any

import procrastinate
import pytest
import sentry_sdk
from pydantic import SecretStr
from sentry_sdk.envelope import Envelope
from sentry_sdk.transport import Transport
from sqlalchemy.ext.asyncio import AsyncEngine

from signalmind import alerts
from signalmind.jobs import WorkerResources, create_jobs_app
from signalmind.settings import Settings


@pytest.fixture
def sent(settings: Settings, monkeypatch: pytest.MonkeyPatch) -> Iterator[list[dict[str, Any]]]:
    """Alerts switched on, with a stand-in for the connection to Sentry."""
    events: list[dict[str, Any]] = []

    class Recorder(Transport):
        def capture_envelope(self, envelope: Envelope) -> None:
            events.extend(item.payload.json for item in envelope.items if item.payload.json)

    init = sentry_sdk.init
    monkeypatch.setattr(sentry_sdk, "init", lambda **options: init(**options, transport=Recorder()))
    settings.sentry_dsn = SecretStr("https://public@example.invalid/1")
    settings.environment = "staging"
    settings.render_git_commit = "abc123"
    alerts.configure_alerts(settings)
    yield events
    init()  # Off again


def test_an_error_raises_an_alert_and_a_warning_does_not(sent: list[dict[str, Any]]) -> None:
    logger = logging.getLogger("signalmind.example")
    logger.warning("not worth an email")
    logger.error("feed list is empty", extra={"source_id": 7})
    (event,) = sent
    assert event["logentry"]["message"] == "feed list is empty"
    assert event["extra"]["source_id"] == 7
    assert (event["environment"], event["release"]) == ("staging", "abc123")


async def test_a_failed_job_raises_an_alert_without_its_data(
    settings: Settings, engine: AsyncEngine, sent: list[dict[str, Any]]
) -> None:
    private = "-".join(["my", "word"])  # Joined here, as alerts do carry nearby lines of code.
    blueprint = procrastinate.Blueprint()

    @blueprint.task(name="fail")
    async def fail(word: str) -> None:
        raise ValueError(f"cannot use {word}")

    app = create_jobs_app(settings.database_url)
    app.add_tasks_from(blueprint, namespace="example")
    async with app.open_async():
        await app.configure_task("example:fail").defer_async(word=private)
        await app.run_worker_async(
            wait=False,
            install_signal_handlers=False,
            additional_context={"resources": WorkerResources(settings, engine)},
        )

    (event,) = sent
    assert event["exception"]["values"][-1]["type"] == "ValueError"
    assert "in_app" in str(event)  # The lines of code are there.
    assert private not in str(event)
