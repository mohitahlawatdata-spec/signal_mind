"""Scores and name matching, which need no database and no model."""

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest

from signalmind.briefs.components import Component
from signalmind.briefs.ranking import (
    Parts,
    RatedEvent,
    novelty,
    past_ratings,
    topic_fit,
    total,
    weights,
)
from signalmind.settings import Settings


def component(name: str, version: str | None = None) -> Component:
    return Component(uuid4(), name, version)


@pytest.mark.parametrize(
    ("name", "text", "found"),
    [
        ("Relay SDK", "Relay SDK 2.4.1 is out", True),
        ("relay-sdk", "Relay SDK 2.4.1 is out", True),
        ("PostgreSQL", "postgresql 17.3 fixes a bug", True),
        ("Lark 3", "Northwind releases Lark 4", True),  # Another version of the same thing
        ("Next.js", "Next.js 16.1", True),
        ("C++", "A C++ client", True),
        # Another product
        ("langchain", "langchain-openai 1.2", False),
        ("chain", "langchain 1.2", False),
        ("Relay", "Relayed messages", False),
        # Short names are also ordinary words.
        ("Go", "Go 1.26 is faster", True),
        ("Go", "Where to go next", False),
    ],
)
def test_a_component_is_found_by_its_whole_name(name: str, text: str, found: bool) -> None:
    assert component(name).is_in(text) is found


@pytest.mark.parametrize(
    ("name", "version", "title", "has_it"),
    [
        ("Relay SDK", "2.3", "Relay SDK 2.4.1 stops writing tokens to logs", False),
        ("Relay SDK", "2.4.1", "Relay SDK 2.4.1 stops writing tokens to logs", True),
        ("Relay SDK", "3.0", "Relay SDK v2.4.1 for older projects", True),
        ("Relay SDK", "2.4", "Relay SDK 2.4.1", False),
        ("Relay SDK", None, "Relay SDK 2.4.1", False),
        ("Lark 3", None, "Lark 4 replaces Lark 3", False),
        ("Lark", "4.0", "Lark 4 is out", False),  # "4" could be any 4.x
        ("PostgreSQL", "17", "Relay SDK 2.4.1 works with PostgreSQL", False),
        ("Lark", "latest", "Lark 4", False),
        ("Relay SDK", "2.4.1", "Relay SDK 2.4.1rc1", False),  # Not a plain number, so not judged
    ],
)
def test_a_release_that_the_project_already_has(
    name: str, version: str | None, title: str, has_it: bool
) -> None:
    assert component(name, version).has_release(title) is has_it


def test_similar_events_that_were_liked_count_for_later_ones() -> None:
    agents, speech = frozenset({"agents"}), frozenset({"speech"})
    assert past_ratings(agents, [], []) == 0.5
    liked = RatedEvent("relevant", agents, frozenset())
    disliked = RatedEvent("not_relevant", agents, frozenset({"lark 4"}))
    assert 0.5 < past_ratings(agents, [], [liked]) < past_ratings(agents, [], [liked] * 4) < 1
    assert 0 < past_ratings(agents, [], [disliked]) < 0.5
    assert past_ratings(speech, [], [disliked]) == 0.5  # Nothing in common
    assert past_ratings(speech, ["Lark 4"], [disliked]) < 0.5


def test_topic_fit() -> None:
    assert topic_fit(["agents"], ["speech"], trusted=False) == 0
    one_of_two = topic_fit(["agents", "speech"], ["speech"], trusted=False)
    assert one_of_two < topic_fit(["speech"], ["speech"], trusted=False) == 1
    assert one_of_two < topic_fit(["agents", "speech"], ["speech"], trusted=True) <= 1


def test_news_gets_old() -> None:
    now, week = datetime.now(UTC), timedelta(days=7)
    assert novelty(now + timedelta(hours=1), now, week) == 1
    assert novelty(now - timedelta(days=3.5), now, week) == 0.5
    assert novelty(now - timedelta(days=30), now, week) == 0


def test_only_the_relative_size_of_weights_counts() -> None:
    parts = Parts(1, 0, 0.5, 0.2, 0.6, 0.5)
    one, ten = Parts(1, 1, 1, 1, 1, 1), Parts(10, 10, 10, 10, 10, 10)
    assert total(parts, one) == pytest.approx(total(parts, ten))
    assert total(Parts(1, 1, 1, 1, 1, 1), Parts(0.25, 0.25, 0.2, 0.1, 0.1, 0.1)) == pytest.approx(1)


def test_weights_come_from_the_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("RANK_WEIGHT_NOVELTY", "0.7")
    assert weights(Settings(database_url="postgresql://localhost/x")).novelty == 0.7
    for part in vars(Parts(0, 0, 0, 0, 0, 0)):
        monkeypatch.setenv(f"RANK_WEIGHT_{part.upper()}", "0")
    with pytest.raises(ValueError, match="RANK_WEIGHT"):
        Settings(database_url="postgresql://localhost/x")
