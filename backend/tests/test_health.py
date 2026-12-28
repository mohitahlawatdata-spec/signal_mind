import asyncio
import json

import psycopg
import pytest
from fastapi.testclient import TestClient
from pydantic import PostgresDsn

from signalmind.api import create_app
from signalmind.api.limits import MOST_BYTES
from signalmind.jobs import create_jobs_app
from signalmind.logs import configure_logging
from signalmind.settings import Settings


def report_worker(settings: Settings, seconds_ago: int) -> None:
    """What the queue records for a worker that last reported this long ago."""
    with psycopg.connect(str(settings.database_url)) as connection:
        connection.execute(
            "INSERT INTO jobs.procrastinate_workers (last_heartbeat)"
            " VALUES (now() - make_interval(secs => %s))",
            [seconds_ago],
        )


def test_health_is_ok_when_the_database_and_worker_answer(settings: Settings) -> None:
    report_worker(settings, seconds_ago=10)
    settings.render_git_commit = "abc123"
    with TestClient(create_app(settings)) as client:
        response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "database": "ok",
        "worker": "ok",
        "queue": "ok",
        "version": "abc123",
    }


@pytest.mark.parametrize("seconds_ago", [None, 90], ids=["stopped", "silent"])
def test_health_is_503_without_a_running_worker(
    settings: Settings, seconds_ago: int | None
) -> None:
    if seconds_ago is not None:
        report_worker(settings, seconds_ago)
    with TestClient(create_app(settings)) as client:
        response = client.get("/health")
        live = client.get("/health/live")
    assert response.status_code == 503
    assert response.json()["database"] == "ok"
    assert response.json()["worker"] == "stopped"
    assert live.status_code == 200


@pytest.mark.parametrize(
    ("minutes", "lock", "late"),
    [
        (-20, None, True),
        (-10, None, False),
        (60, None, False),
        # Another job holds its lock, so it is waiting its turn.
        (-20, "taken", False),
    ],
)
def test_health_is_503_when_a_job_waits_too_long(
    settings: Settings, minutes: int, lock: str | None, late: bool
) -> None:
    report_worker(settings, seconds_ago=10)
    with psycopg.connect(str(settings.database_url)) as connection:
        connection.execute("SET search_path TO jobs")  # The queue's own triggers need it.
        connection.execute(
            "INSERT INTO jobs.procrastinate_jobs (queue_name, task_name, lock, status)"
            " VALUES ('default', 'busy', 'taken', 'doing')"
        )
        connection.execute(
            "INSERT INTO jobs.procrastinate_jobs (queue_name, task_name, lock, scheduled_at)"
            " VALUES ('default', 'waiting', %s, now() + make_interval(mins => %s))",
            [lock, minutes],
        )
    with TestClient(create_app(settings)) as client:
        response = client.get("/health")
    assert response.status_code == (503 if late else 200)
    assert response.json()["queue"] == ("late" if late else "ok")
    assert response.json()["worker"] == "ok"


async def test_health_follows_a_real_worker(settings: Settings) -> None:
    app = create_jobs_app(settings.database_url)
    with TestClient(create_app(settings)) as client:
        async with app.open_async():
            worker = asyncio.create_task(app.run_worker_async(install_signal_handlers=False))
            for _ in range(200):
                if client.get("/health").status_code == 200:
                    break
                await asyncio.sleep(0.05)
            assert client.get("/health").json()["worker"] == "ok"
            worker.cancel()
            await asyncio.wait([worker])
        assert client.get("/health").json()["worker"] == "stopped"


def test_health_is_503_when_the_database_is_down() -> None:
    settings = Settings(database_url=PostgresDsn("postgresql://nobody@127.0.0.1:1/none"))
    with TestClient(create_app(settings)) as client:
        response = client.get("/health")
        live = client.get("/health/live")
    assert response.status_code == 503
    assert response.json()["database"] == "unreachable"
    assert response.json()["worker"] == "unknown"
    # Restarting the API would not bring the database back.
    assert live.status_code == 200


def test_only_the_web_app_may_call_from_a_browser(settings: Settings) -> None:
    with TestClient(create_app(settings)) as client:
        ours = client.get("/health", headers={"Origin": settings.web_origin})
        other = client.get("/health", headers={"Origin": "https://example.com"})
    assert ours.headers["access-control-allow-origin"] == settings.web_origin
    assert "access-control-allow-origin" not in other.headers


def test_request_log_leaves_out_the_query_string(
    settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    configure_logging("INFO")
    with TestClient(create_app(settings)) as client:
        client.get("/health?token=private")
    output = capsys.readouterr().out
    entries = [json.loads(line) for line in output.splitlines()]
    request = next(entry for entry in entries if entry["message"] == "request")
    assert (request["method"], request["path"], request["status"]) == ("GET", "/health", 503)
    assert not any(
        "private" in str(entry) for entry in entries if entry["logger"].startswith("signalmind")
    )


def test_a_body_that_is_too_large_is_refused_before_anyone_is_checked(settings: Settings) -> None:
    with TestClient(create_app(settings)) as client:
        large = b"x" * (MOST_BYTES + 1)
        assert client.post("/email/rate", content=large).status_code == 413
        # In chunks, without saying the size
        assert client.post("/email/rate", content=iter([large[:-9], large[:99]])).status_code == 413
        assert client.post("/email/rate", content=b"{}").status_code == 422
