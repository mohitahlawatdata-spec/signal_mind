"""How good the briefs are: a labelled set, claims checked by hand, and a weekly report.

- `labelled` loads the labelled set in `labelled/`, and `run` takes it through the real pipeline.
- `scores` turns the outcome into numbers, and `report` words, saves and compares them.
- `rehearsal` stands in for a model, so that the command runs without a key. Its scores say
  nothing about quality, and the report leaves them out.
- `claims` draws a random sample of claims, for a person to compare with their quotes.
- `gates` compares the results with the five targets that decide whether the pilot is good enough.
- `week` measures live use. It reads every workspace, and returns only totals.

`make quality` runs `python -m signalmind.quality`. The routes are for the reviewer only.
"""

from signalmind.quality.routes import router as quality_router
from signalmind.quality.tables import ClaimCheck, ClaimVerdict

__all__ = ["ClaimCheck", "ClaimVerdict", "quality_router"]
