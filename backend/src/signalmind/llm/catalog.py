"""What each task may use, and what each model costs."""

from dataclasses import dataclass
from decimal import ROUND_UP, Decimal
from typing import Literal

from signalmind.settings import ModelId

TaskName = Literal["triage", "same_event", "claim_support", "ranking", "event_writing"]
Effort = Literal["low", "medium", "high"]


@dataclass(frozen=True)
class Task:
    # Which of the two models in the settings does the work
    model: Literal["small", "writing"]
    effort: Effort
    # Thinking counts towards this, so it is well above the size of the answer.
    max_tokens: int
    timeout_seconds: float
    # Whether a user's own details may be sent
    private: bool = False


TASKS: dict[TaskName, Task] = {
    "triage": Task(model="small", effort="low", max_tokens=4_000, timeout_seconds=60),
    "same_event": Task(model="small", effort="medium", max_tokens=4_000, timeout_seconds=60),
    "claim_support": Task(model="small", effort="medium", max_tokens=4_000, timeout_seconds=60),
    "ranking": Task(
        model="small", effort="medium", max_tokens=6_000, timeout_seconds=90, private=True
    ),
    "event_writing": Task(model="writing", effort="medium", max_tokens=8_000, timeout_seconds=300),
}


@dataclass(frozen=True)
class Rates:
    """US dollars per million tokens."""

    input: Decimal
    output: Decimal
    cache_write: Decimal
    cache_read: Decimal


@dataclass(frozen=True)
class ModelFacts:
    rates: Rates
    # The provider must keep inputs for 30 days, so private data never goes to it.
    keeps_inputs: bool = False
    # Rates for a whole request whose prompt is longer than LONG_PROMPT_TOKENS
    long_prompt_rates: Rates | None = None


def _rates(input_: str, output: str, cache_write: str, cache_read: str) -> Rates:
    return Rates(Decimal(input_), Decimal(output), Decimal(cache_write), Decimal(cache_read))


# From https://platform.claude.com/docs/en/about-claude/pricing, checked 2026-12-28.
LONG_PROMPT_TOKENS = 100_000
BATCH_DISCOUNT = Decimal("0.5")
MODELS: dict[ModelId, ModelFacts] = {
    "claude-haiku-5-5": ModelFacts(
        _rates("0.10", "0.50", "0.125", "0.01"),
        long_prompt_rates=_rates("0.50", "2.50", "0.625", "0.05"),
    ),
    "claude-sonnet-5-6": ModelFacts(_rates("2", "10", "2.50", "0.10")),
    "claude-opus-5-6": ModelFacts(_rates("4", "20", "5", "0.20"), keeps_inputs=True),
}


@dataclass(frozen=True)
class Usage:
    """The tokens of one call. `input` leaves out the cached ones, as the provider reports it."""

    input: int = 0
    output: int = 0
    cache_read: int = 0
    cache_write: int = 0


def cost_usd(model: ModelId, usage: Usage, *, batch: bool) -> Decimal:
    facts = MODELS[model]
    rates = facts.rates
    prompt = usage.input + usage.cache_read + usage.cache_write
    if facts.long_prompt_rates and prompt > LONG_PROMPT_TOKENS:
        rates = facts.long_prompt_rates
    cost = (
        usage.input * rates.input
        + usage.output * rates.output
        + usage.cache_read * rates.cache_read
        + usage.cache_write * rates.cache_write
    ) / 1_000_000
    if batch:
        cost *= BATCH_DISCOUNT
    return cost.quantize(Decimal("0.000001"), rounding=ROUND_UP)
