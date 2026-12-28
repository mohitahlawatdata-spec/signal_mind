import json

import pytest
from fastapi.testclient import TestClient
from pydantic import PostgresDsn

from signalmind.api import create_app
from signalmind.logs import configure_logging
from signalmind.settings import Settings


def test_health_is_ok_when_the_database_answers(settings: Settings) -> None:
    with TestClient(create_app(settings)) as client:
        response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "database": "ok"}


def test_health_is_503_when_the_database_is_down() -> None:
    settings = Settings(database_url=PostgresDsn("postgresql://nobody@127.0.0.1:1/none"))
    with TestClient(create_app(settings)) as client:
        response = client.get("/health")
    assert response.status_code == 503
    assert response.json() == {"status": "error", "database": "unreachable"}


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
    assert (request["method"], request["path"], request["status"]) == ("GET", "/health", 200)
    assert not any(
        "private" in str(entry) for entry in entries if entry["logger"].startswith("signalmind")
    )
