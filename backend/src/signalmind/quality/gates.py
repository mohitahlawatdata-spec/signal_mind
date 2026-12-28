"""The five targets from the plan. The pilot is good enough once all of them hold for two weeks.

A gate is judged only on enough results. Until then it says so: a share of a few is no answer.
"""

from collections.abc import Sequence
from typing import Literal

from pydantic import BaseModel

from signalmind.quality.claims import SAMPLE_SIZE, SampleResult
from signalmind.quality.report import Result

GATE_WEEKS = 2
FEWEST_RATINGS = 100

GateKey = Literal["relevance", "duplicates", "claims", "retention", "on_time"]


class Share(BaseModel):
    count: int
    out_of: int


class Gate(BaseModel):
    key: GateKey
    target: float
    # What was counted, one after the other: a week each, or one result for the whole
    results: list[Share]
    state: Literal["met", "missed", "not_measured"]
    # Only for duplicates: how many different events were merged by mistake
    wrong_merges: int | None = None


def quality_gates(
    *,
    relevant: Sequence[Share],
    came_back: Sequence[Share],
    on_time: Sequence[Share],
    claims: SampleResult | None,
    labelled: Result | None,
) -> list[Gate]:
    """The first three have one share for each of the last full weeks."""
    both = Share(count=sum(s.count for s in relevant), out_of=sum(s.out_of for s in relevant))
    checked = Share(count=claims.supported, out_of=claims.checked) if claims else None
    scores = {score.key: score for score in labelled.scores} if labelled else {}
    merged, wrong = scores.get("duplicate_reduction"), scores.get("wrong_merges")
    return [
        _gate("relevance", 0.8, [both], enough=both.out_of >= FEWEST_RATINGS),
        _gate(
            "duplicates",
            0.7,
            [Share(count=int(merged.count), out_of=merged.out_of or 0)] if merged else [],
            wrong_merges=int(wrong.count) if wrong else None,
        ),
        _gate(
            "claims",
            0.95,
            [checked] if checked else [],
            # Half a sample would favour whatever was checked first.
            enough=bool(claims and claims.checked == claims.size >= SAMPLE_SIZE),
        ),
        _gate("retention", 0.5, came_back, enough=len(came_back) == GATE_WEEKS),
        _gate("on_time", 0.95, on_time, enough=len(on_time) == GATE_WEEKS),
    ]


def _gate(
    key: GateKey,
    target: float,
    results: Sequence[Share],
    *,
    enough: bool = True,
    wrong_merges: int | None = None,
) -> Gate:
    state: Literal["met", "missed", "not_measured"] = "not_measured"
    if enough and results and all(share.out_of for share in results):
        met = all(share.count >= target * share.out_of for share in results)
        state = "met" if met else "missed"
    return Gate(
        key=key,
        target=target,
        results=[share for share in results if share.out_of],
        state=state,
        wrong_merges=wrong_merges,
    )
