"""render.yaml is only read when Render deploys, so its likely mistakes are caught here."""

from pathlib import Path
from typing import Any

import pytest
import yaml

from signalmind.settings import Settings

BLUEPRINT = yaml.safe_load((Path(__file__).parents[2] / "render.yaml").read_text())
SERVICES: dict[str, dict[str, Any]] = {
    service["name"]: service for service in BLUEPRINT["services"]
}
BACKEND = [name for name, service in SERVICES.items() if service["runtime"] == "docker"]
# Read by the hosting service and the PostgreSQL driver, not by our settings.
OTHER_VARIABLES = {"PORT", "PGSSLMODE"}


def variables(name: str) -> dict[str, dict[str, Any]]:
    return {variable["key"]: variable for variable in SERVICES[name]["envVars"]}


@pytest.mark.parametrize("name", BACKEND)
def test_the_backend_gets_settings_that_exist_and_all_that_it_requires(name: str) -> None:
    keys = variables(name).keys() - OTHER_VARIABLES
    known = {field.upper() for field in Settings.model_fields}
    required = {key.upper() for key, field in Settings.model_fields.items() if field.is_required()}
    assert keys <= known
    assert required <= keys


@pytest.mark.parametrize("name", BACKEND)
def test_no_secret_has_its_value_in_the_file(name: str) -> None:
    for key in ("DATABASE_URL", "SENTRY_DSN"):
        assert variables(name)[key] == {"key": key, "sync": False}


@pytest.mark.parametrize("name", BACKEND)
def test_migrations_run_before_each_deploy(name: str) -> None:
    assert SERVICES[name]["preDeployCommand"] == "alembic upgrade head"


def test_every_service_waits_for_the_checks_on_main() -> None:
    for service in SERVICES.values():
        assert (service["branch"], service["autoDeployTrigger"]) == ("main", "checksPass")


def test_the_setup_page_names_every_secret() -> None:
    page = (Path(__file__).parents[2] / "docs" / "staging.md").read_text()
    for name, field in Settings.model_fields.items():
        if "SecretStr" in str(field.annotation) or name == "database_url":
            assert f"| `{name.upper()}`" in page, name
