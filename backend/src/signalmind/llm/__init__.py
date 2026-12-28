"""The only code that calls a language model.

`create_gateway(settings, engine)` gives a `Gateway`. Describe the work as a `Call`: a task
name, the data to read and the `Answer` format to return. Then:

- `run` sends it now and returns the checked answer, or raises one of the errors below.
- `start_batch` and `collect_batch` do it at half price for work that can wait.

Every call is counted against the spending caps before it is sent. Do not hold a database
transaction open while calling. In tests, build a `Gateway` with a `StandInModel`.
`RememberingModel` keeps answers on disk, and is only for measuring quality on the labelled set.
"""

from signalmind.llm.anthropic_model import AnthropicModel
from signalmind.llm.catalog import Task, TaskName, Usage
from signalmind.llm.errors import (
    BadFormat,
    CapReached,
    CutOff,
    ModelError,
    Refused,
    Rejected,
    TimedOut,
    Unavailable,
)
from signalmind.llm.gateway import Answer, Call, Gateway, create_gateway
from signalmind.llm.model import Model, ModelReply, ModelRequest
from signalmind.llm.pause import PauseAtCap
from signalmind.llm.prompts import PROMPTS, prompt_versions
from signalmind.llm.remembering import BudgetSpent, RememberingModel
from signalmind.llm.stand_in import StandInModel
from signalmind.llm.tables import CallOutcome, UsageRecord

__all__ = [
    "PROMPTS",
    "Answer",
    "AnthropicModel",
    "BadFormat",
    "BudgetSpent",
    "Call",
    "CallOutcome",
    "CapReached",
    "CutOff",
    "Gateway",
    "Model",
    "ModelError",
    "ModelReply",
    "ModelRequest",
    "PauseAtCap",
    "Refused",
    "Rejected",
    "RememberingModel",
    "StandInModel",
    "Task",
    "TaskName",
    "TimedOut",
    "Unavailable",
    "Usage",
    "UsageRecord",
    "create_gateway",
    "prompt_versions",
]
