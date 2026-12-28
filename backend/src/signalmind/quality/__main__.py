"""Measure quality on the labelled set.

python -m signalmind.quality                    # a rehearsal: free, and without quality scores
python -m signalmind.quality --spend-up-to 25   # the real thing, for at most $25

`make quality` runs it from the top folder. It needs a PostgreSQL server on this machine, and
works in a database of its own there. Answers are kept, so a second run pays only for what has
changed. If the money runs out, run it again with more: it goes on from where it stopped.
"""

import argparse
import asyncio
import hashlib
import sys
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

from sqlalchemy.exc import ProgrammingError

from signalmind import briefs, events
from signalmind.db import create_engine
from signalmind.llm import (
    PROMPTS,
    AnthropicModel,
    BudgetSpent,
    ModelError,
    RememberingModel,
    prompt_versions,
)
from signalmind.quality.claims import add_sample, draw_claims, latest_sample
from signalmind.quality.labelled import load_labelled_set
from signalmind.quality.rehearsal import rehearsal_model
from signalmind.quality.report import Made, Result, as_scores, load_last, report, save
from signalmind.quality.run import run_labelled_set, scratch_engine
from signalmind.quality.scores import score, score_code_alone, why_apart
from signalmind.settings import Settings, get_settings

# "db" is PostgreSQL's name inside Docker Compose.
LOCAL_HOSTS = {"localhost", "127.0.0.1", "db"}
_BACKEND = Path(__file__).parents[3]
RESULTS = _BACKEND / "quality_results"
ANSWERS = _BACKEND / ".model_answers"


def _made_with(settings: Settings, labels: str, prompts: Path) -> Made:
    code = hashlib.sha256()
    for module in (events, briefs):
        for path in sorted(Path(str(module.__file__)).parent.glob("*.py")):
            code.update(path.read_bytes())
    return Made(
        labels=labels,
        code=code.hexdigest()[:8],
        models={"small": settings.llm_small_model, "writing": settings.llm_writing_model},
        prompts=prompt_versions(prompts),
        ranking={
            name: value for name, value in settings.model_dump().items() if name.startswith("rank_")
        },
    )


async def measure(
    settings: Settings, spend_up_to: Decimal | None = None, prompts: Path = PROMPTS
) -> str:
    labelled = load_labelled_set()
    started = datetime.now(UTC)
    paid = (
        RememberingModel(
            AnthropicModel(settings.anthropic_api_key.get_secret_value()), ANSWERS, spend_up_to
        )
        if spend_up_to is not None and settings.anthropic_api_key
        else None
    )
    app = create_engine(settings.database_url)
    try:
        if paid:
            # Better to fail now than after the money is spent
            try:
                await latest_sample(app)
            except ProgrammingError:
                sys.exit("The claims to check are saved in your database. Migrate it first.")
        async with scratch_engine(settings.database_url) as engine:
            facts = await run_labelled_set(
                engine,
                settings,
                labelled,
                paid or rehearsal_model(labelled),
                prompts=prompts,
                say=_say,
            )
            if paid:
                claims = await draw_claims(engine)
                await add_sample(app, f"Labelled set, {started:%-d %B %Y %H:%M:%S} UTC", claims)
    finally:
        await app.dispose()
    result = Result(
        kind="real" if paid else "rehearsal",
        at=started,
        made_with=_made_with(settings, labelled.version, prompts),
        scores=as_scores((score if paid else score_code_alone)(facts, labelled)),
        repeats_kept_apart=why_apart(facts.items),
        briefs=facts.briefs,
        items_shown=len(facts.shown),
        unusable_answers=facts.unusable_answers,
        whole_cost_usd=facts.shared_cost_usd + facts.ranking_cost_usd if paid else Decimal(0),
        paid_usd=paid.paid_usd if paid else Decimal(0),
    )
    before = load_last(RESULTS, result.kind)
    path = save(result, RESULTS)
    return f"{report(result, before)}\nSaved in {path}\n"


def _say(text: str) -> None:
    sys.stderr.write(f"{text}\n")


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m signalmind.quality")
    parser.add_argument(
        "--spend-up-to",
        type=Decimal,
        metavar="DOLLARS",
        help="ask the real models, and stop before spending more than this",
    )
    spend_up_to = parser.parse_args().spend_up_to
    settings = get_settings()
    if any(host["host"] not in LOCAL_HOSTS for host in settings.database_url.hosts()):
        sys.exit("This makes and drops a database, so it only uses a server on this machine.")
    if spend_up_to is not None and settings.anthropic_api_key is None:
        sys.exit("Set ANTHROPIC_API_KEY to ask the real models.")
    try:
        sys.stdout.write(asyncio.run(measure(settings, spend_up_to)))
    except BudgetSpent as error:
        sys.exit(f"Stopped: {error}. What was answered is kept, so run it again with more.")
    except ModelError as error:
        sys.exit(f"Stopped, because a model call failed: {type(error).__name__}: {error}")


if __name__ == "__main__":
    main()
