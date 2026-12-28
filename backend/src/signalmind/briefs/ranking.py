"""How well an event fits one member, as a number from 0 to 1 with its parts.

A score orders one person's events. It is not a probability, and two people's scores cannot be
compared. The weights are settings, and every part is stored with the item it was for.
"""

from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta

from signalmind.briefs.tables import Rating
from signalmind.events import ChangeType
from signalmind.settings import Settings

# How much a kind of change usually matters to someone who uses the thing that changed
_IMPACT: Mapping[ChangeType, float] = {
    "security": 1.0,
    "deprecation": 0.9,
    "pricing": 0.8,
    "release": 0.7,
    "policy": 0.6,
    "update": 0.5,
    "research": 0.4,
    "other": 0.2,
}
_RATED: Mapping[Rating, float] = {"relevant": 1.0, "skipped": -0.5, "not_relevant": -1.0}
# Ratings count for little until there are a few of them.
_RATINGS_TO_TRUST = 2.0
_FOLLOWED_SOURCE = 0.15


@dataclass(frozen=True)
class Parts:
    """Each from 0 to 1."""

    topic_fit: float
    project_match: float
    impact: float
    novelty: float
    evidence: float
    ratings: float


@dataclass(frozen=True)
class RatedEvent:
    rating: Rating
    topics: frozenset[str]
    entities: frozenset[str]  # In lower case


def weights(settings: Settings) -> Parts:
    return Parts(
        topic_fit=settings.rank_weight_topic_fit,
        project_match=settings.rank_weight_project_match,
        impact=settings.rank_weight_impact,
        novelty=settings.rank_weight_novelty,
        evidence=settings.rank_weight_evidence,
        ratings=settings.rank_weight_ratings,
    )


def total(parts: Parts, weight: Parts) -> float:
    each = vars(weight)
    return sum(vars(parts)[name] * each[name] for name in each) / sum(each.values())


def topic_fit(topics: Collection[str], followed: Collection[str], *, trusted: bool) -> float:
    """`trusted` means that the member follows one of its sources."""
    shared = set(topics) & set(followed)
    fit = 0.7 + 0.3 * len(shared) / len(set(topics)) if shared else 0.0
    return min(1.0, fit + (_FOLLOWED_SOURCE if trusted else 0))


def usual_impact(change_type: ChangeType) -> float:
    return _IMPACT[change_type]


def novelty(news_at: datetime, now: datetime, window: timedelta) -> float:
    return min(1.0, max(0.0, 1 - (now - news_at) / window))


def evidence_quality(*, independent: bool, summary_only: bool) -> float:
    if independent:
        return 0.7 if summary_only else 1.0
    return 0.35 if summary_only else 0.6


def past_ratings(
    topics: Collection[str], entities: Collection[str], rated: Sequence[RatedEvent]
) -> float:
    """Above 0.5 if this member liked similar events, below if not. 0.5 if we cannot tell."""
    mine, names = set(topics), {name.casefold() for name in entities}
    felt = alike = 0.0
    for other in rated:
        every = mine | other.topics
        similar = len(mine & other.topics) / len(every) if every else 0.0
        if names & other.entities:
            similar += 0.5
        felt += _RATED[other.rating] * similar
        alike += similar
    return 0.5 + 0.5 * felt / (alike + _RATINGS_TO_TRUST)
