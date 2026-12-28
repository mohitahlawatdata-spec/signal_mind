import procrastinate
import pytest

from signalmind.jobs import app as jobs_app
from signalmind.settings import Settings


async def test_worker_runs_a_job_from_a_registered_blueprint(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen: list[str] = []
    blueprint = procrastinate.Blueprint()

    @blueprint.task(name="remember")
    async def remember(word: str) -> None:
        seen.append(word)

    monkeypatch.setitem(jobs_app.BLUEPRINTS, "example", blueprint)
    app = jobs_app.create_jobs_app(settings.database_url)
    async with app.open_async():
        await app.configure_task("example:remember").defer_async(word="hello")
        await app.run_worker_async(wait=False, install_signal_handlers=False)

    assert seen == ["hello"]
