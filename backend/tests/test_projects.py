from typing import Any
from uuid import uuid4

import psycopg
import pytest

from .signed_in import Site

PROJECT = {
    "name": "Answer checker",
    "goal": "Mark handwritten answers in ten seconds.",
    "constraints": "Hindi and English",
    "environment": "One server",
    "components": [{"name": "Lark", "version": "3"}, {"name": "PostgreSQL", "version": None}],
}


async def test_describe_change_and_delete_a_project(site: Site) -> None:
    asha = await site.invited("asha@example.com")
    created = asha.ok("POST", "/projects", PROJECT)
    assert created == PROJECT | {"id": created["id"]}
    path = f"/projects/{created['id']}"
    assert asha.ok("GET", path) == created

    def component_ids() -> dict[str, Any]:
        with psycopg.connect(str(site.settings.database_url)) as connection:
            return dict(
                connection.execute("SELECT name, id FROM signalmind.project_component").fetchall()
            )

    before = component_ids()
    change = PROJECT | {
        "constraints": "  ",
        "components": [{"name": "Redis", "version": ""}, {"name": "lark", "version": "4"}],
    }
    changed = asha.ok("PUT", path, change)
    assert changed["constraints"] is None
    assert changed["components"] == [
        {"name": "lark", "version": "4"},
        {"name": "Redis", "version": None},
    ]
    # Past matches refer to a component by ID, so one that stays keeps it.
    assert component_ids()["lark"] == before["Lark"]
    assert asha.ok("GET", "/projects") == [changed]

    asha.ok("DELETE", path)
    assert asha.ok("GET", "/projects") == []
    assert asha.call("GET", path).status_code == 404
    assert component_ids() == {}


async def test_another_person_cannot_reach_a_project(site: Site) -> None:
    asha = await site.invited("asha@example.com")
    ben = await site.invited("ben@example.com")
    created = asha.ok("POST", "/projects", PROJECT)
    for path in (f"/projects/{created['id']}", f"/projects/{uuid4()}"):
        # Someone else's project looks the same as one that does not exist.
        assert ben.call("GET", path).status_code == 404
        assert ben.call("PUT", path, PROJECT | {"name": "Mine"}).status_code == 404
        assert ben.call("DELETE", path).status_code == 404
    assert ben.ok("GET", "/projects") == []
    assert asha.ok("GET", "/projects") == [created]


@pytest.mark.parametrize(
    "change",
    [
        {"name": " "},
        {"goal": ""},
        {"goal": "x" * 2001},
        {"goal": "a\x00b"},
        {"components": [{"name": "Lark"}, {"name": "LARK", "version": "4"}]},
        {"components": [{"name": "", "version": "4"}]},
        {"workspace_id": str(uuid4())},
    ],
)
async def test_a_bad_project_is_refused(site: Site, change: dict[str, Any]) -> None:
    asha = await site.invited("asha@example.com")
    assert asha.call("POST", "/projects", PROJECT | change).status_code == 422
    assert asha.ok("GET", "/projects") == []


async def test_projects_stop_at_the_limit(site: Site, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("signalmind.accounts.projects.MAX_PROJECTS", 1)
    asha = await site.invited("asha@example.com")
    asha.ok("POST", "/projects", PROJECT)
    assert asha.call("POST", "/projects", PROJECT).status_code == 409
