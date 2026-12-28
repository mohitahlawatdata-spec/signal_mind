"""Wording, saving and comparing the results of `python -m signalmind.quality`.

A rehearsal prints no quality score at all, not even with a warning beside it, because a number
without its warning is what gets copied into a message.
"""

from collections import Counter
from collections.abc import Mapping, Sequence
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from typing import Literal

from pydantic import BaseModel

from signalmind.quality.scores import Better, Measure

Kind = Literal["real", "rehearsal"]
_UNITS = {"count": "{:.0f}", "usd": "${:.4f}"}
_WIDTH = 52
_BACKEND = Path(__file__).parents[3]
RESULTS = _BACKEND / "quality_results"


class Score(BaseModel):
    key: str
    name: str
    count: float
    out_of: int | None
    value: float | None
    better: Better
    target: float | None
    met: bool | None
    unit: Literal["share", "count", "usd"]


class Made(BaseModel):
    """What the scores depend on. Two results differ because of what differs here."""

    labels: str
    code: str
    models: dict[str, str]
    prompts: dict[str, str]
    ranking: dict[str, float]


class Result(BaseModel):
    kind: Kind
    at: datetime
    made_with: Made
    scores: list[Score]
    repeats_kept_apart: dict[str, int]
    briefs: int
    items_shown: int
    unusable_answers: int
    whole_cost_usd: Decimal
    paid_usd: Decimal


def as_scores(measures: Sequence[Measure]) -> list[Score]:
    return [Score(**vars(measure), value=measure.value, met=measure.met) for measure in measures]


def save(result: Result, directory: Path) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"{result.kind}-{result.at:%Y%m%dT%H%M%SZ}.json"
    path.write_text(result.model_dump_json(indent=2) + "\n", encoding="utf-8")
    return path


def load_last(directory: Path, kind: Kind) -> Result | None:
    """The newest result of this kind. A rehearsal is never compared with a real run."""
    paths = sorted(directory.glob(f"{kind}-*.json"))
    return Result.model_validate_json(paths[-1].read_text(encoding="utf-8")) if paths else None


def report(result: Result, before: Result | None) -> str:
    parts = [_rehearsal(result) if result.kind == "rehearsal" else _real(result)]
    if before:
        parts.append(compare(before, result))
    return "\n\n".join(parts) + "\n"


def _real(result: Result) -> str:
    lines = [f"QUALITY ON THE LABELLED SET, {result.at:%-d %B %Y %H:%M} UTC", ""]
    lines += map(_line, result.scores)
    lines += [
        "",
        _apart(result.repeats_kept_apart),
        "",
        f"{result.briefs} briefs showed {result.items_shown} items. Relevance here follows our own"
        " labels, not readers' ratings.",
        "Traceable claims: a person has to check them. A sample from this run waits on the Quality"
        " page.",
        f"{result.unusable_answers} model calls gave no answer that we could use.",
        f"At full price this run costs ${result.whole_cost_usd:.2f}."
        f" It paid ${result.paid_usd:.2f}, and took the other answers from earlier runs.",
        "",
        _prompts(result.made_with),
    ]
    return "\n".join(lines)


def _rehearsal(result: Result) -> str:
    return "\n".join(
        [
            "REHEARSAL: NO MODEL WAS ASKED. THIS IS NOT A QUALITY REPORT.",
            "",
            "A stand-in gave the right answers straight from the labels. That proves that the",
            "command works from start to end, and nothing about how good a brief is.",
            "",
            *(
                f"{name:<{_WIDTH}}not measured"
                for name in (
                    "Duplicate reduction",
                    "Wrong merges",
                    "Relevance of items shown",
                    "Traceable claims",
                    "Cost per brief",
                )
            ),
            "",
            "What the code allows, whatever a model answers:",
            *map(_line, result.scores),
            "",
            _apart(result.repeats_kept_apart),
            "",
            "For real scores, set ANTHROPIC_API_KEY and run: make quality SPEND_UP_TO=25",
        ]
    )


def _apart(causes: Mapping[str, int]) -> str:
    if not causes:
        return "Every repeat was merged."
    lines = [f"  {count:>4}  {cause}" for cause, count in Counter(causes).most_common()]
    return "\n".join(["Repeats that were not merged, and why:", *lines])


def _prompts(made: Made) -> str:
    return "\n".join(
        ["Prompts:", *(f"  {task:<16}{version}" for task, version in made.prompts.items())]
    )


def _line(score: Score) -> str:
    text = f"{score.name:<{_WIDTH}}{_value(score):>8}"
    if score.out_of is not None:
        text += f"   {score.count:.0f} of {score.out_of}"
    if score.target is not None:
        verdict = {True: "met", False: "missed", None: "no data"}[score.met]
        text += f"   target {score.target:.0%}, {verdict}"
    return text


def _value(score: Score) -> str:
    if score.value is None:
        return "no data"
    return f"{score.value:.1%}" if score.unit == "share" else _UNITS[score.unit].format(score.value)


def compare(before: Result, after: Result) -> str:
    """What was changed since the last run, and what that did to each score."""
    head = f"COMPARED WITH {before.at:%-d %B %Y %H:%M} UTC"
    old, new = before.made_with, after.made_with
    if old.labels != new.labels:
        return f"{head}\nThe labels have changed since, so the scores cannot be compared."
    changes = [
        *_changed("prompt", old.prompts, new.prompts),
        *_changed("model", old.models, new.models),
        *_changed("setting", old.ranking, new.ranking),
    ]
    if old.code != new.code:
        changes.append("the code of events or briefs")
    lines = [head, "Changed: " + ("; ".join(changes) or "nothing"), ""]
    earlier = {score.key: score for score in before.scores}
    for score in after.scores:
        was = earlier.get(score.key)
        if was and was.value is not None and score.value is not None and was.value != score.value:
            up = score.value > was.value
            verdict = "better" if up == (score.better == "higher") else "worse"
            lines.append(f"{score.name:<{_WIDTH}}{_value(was):>8} -> {_value(score)}   {verdict}")
    if len(lines) == 3:
        lines.append("No score changed.")
    return "\n".join(lines)


def _changed(kind: str, old: Mapping[str, object], new: Mapping[str, object]) -> list[str]:
    return [
        f"{kind} {key} from {old.get(key)} to {value}"
        for key, value in new.items()
        if old.get(key) != value
    ]
