"""The labelled set, its scores, and the command that measures them."""

import json
import shutil
from collections import Counter
from collections.abc import Sequence
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import psycopg
import pytest
from pydantic import SecretStr

from signalmind.briefs.matching import Judgement
from signalmind.events import TOPIC_KEYS
from signalmind.events.grouping import SameEventAnswer
from signalmind.llm import PROMPTS, BudgetSpent, ModelRequest, StandInModel
from signalmind.quality import __main__ as command
from signalmind.quality.labelled import (
    LABELLED,
    LabelledItem,
    LabelledSet,
    load_labelled_set,
)
from signalmind.quality.rehearsal import rehearsal_model
from signalmind.quality.scores import (
    Measure,
    RunFacts,
    ShownItem,
    SortedItem,
    score,
    score_code_alone,
    why_apart,
)
from signalmind.settings import Settings

START = datetime(2026, 10, 5, 12, tzinfo=UTC)
WHOLE_SET = load_labelled_set()


def small_set() -> LabelledSet:
    """Ten items about five events, each reported twice in the same few days."""
    pairs: dict[str, list[LabelledItem]] = {}
    for item in WHOLE_SET.items[:120]:
        pairs.setdefault(item.event, []).append(item)
    chosen = [
        item
        for items in [items for items in pairs.values() if len(items) == 2][:5]
        for item in items
    ]
    assert len(chosen) == 10
    items = sorted(chosen, key=lambda item: item.published_at)
    readers = WHOLE_SET.readers[:1]
    return replace(WHOLE_SET, items=items, readers=readers, version="small")


# The labelled set


def test_the_labelled_set_is_big_enough_and_whole() -> None:
    labels = json.loads((LABELLED / "labels.json").read_text())
    rules = json.loads((LABELLED / "rules.json").read_text())
    assert len(WHOLE_SET.items) >= 300
    assert labels["items"].keys() == {item.id for item in WHOLE_SET.items}
    events = {item.event for item in WHOLE_SET.items}
    for reader in WHOLE_SET.readers:
        assert set(reader.topics) <= TOPIC_KEYS
        assert WHOLE_SET.relevant[reader.key] and WHOLE_SET.relevant[reader.key] <= events
    used = {
        name
        for label in labels["items"].values()
        for name in (label.get("same_if", {}).get("rule"), label.get("off_topic"))
    } | {name for label in labels["relevant"].values() for name in label.values()}
    assert used - {None, True} == rules.keys()


def test_every_source_has_its_licence_beside_it() -> None:
    readme = (LABELLED / "README.md").read_text()
    counts = Counter(item.source for item in WHOLE_SET.items)
    for source, count in counts.items():
        [row] = [line for line in readme.splitlines() if line.startswith(f"| [{source}]")]
        assert f"| {count} |" in row and ("CC BY 4.0" in row or "(licences/" in row)
    assert f"{len(WHOLE_SET.items)} real items" in readme
    assert f"about {len({item.event for item in WHOLE_SET.news})} events" in readme
    assert f"so {WHOLE_SET.repeats} of them are repeats" in readme
    assert all(urlsplit(item.url).scheme == "https" for item in WHOLE_SET.items)


def test_changing_an_answer_changes_every_label_that_it_settles(tmp_path: Path) -> None:
    for path in LABELLED.glob("*.json*"):
        shutil.copy(path, tmp_path)
    rules = json.loads((tmp_path / "rules.json").read_text())
    rules["packages"]["answer"] = rules["community"]["answer"] = False
    rules["feature"]["answer"] = True
    (tmp_path / "rules.json").write_text(json.dumps(rules))
    changed = load_labelled_set(tmp_path)

    assert changed.version != WHOLE_SET.version
    assert changed.repeats < WHOLE_SET.repeats
    assert len(changed.news) == len(changed.items) > len(WHOLE_SET.news)
    assert changed.relevant["inference"] > WHOLE_SET.relevant["inference"]


# The scores


def sorted_item(
    id_: str, event: str, story: str | None, days: float = 0, **more: Any
) -> SortedItem:
    item = LabelledItem(
        id=id_,
        source="A",
        url="https://a.example",
        title=more.pop("title", id_),
        published_at=START + timedelta(days=days),
        text="",
        event=event,
        off_topic=more.pop("off_topic", False),
    )
    facts: dict[str, Any] = {
        "is_release": False,
        "outcome": "kept",
        "kept_apart_from": frozenset(),
    } | more
    return SortedItem(item=item, story=story, **facts)


def facts_of(items: Sequence[SortedItem], shown: Sequence[ShownItem] = ()) -> RunFacts:
    return RunFacts(
        items=items,
        shown=shown,
        briefs=4,
        claims_proposed=10,
        claims_kept=8,
        unusable_answers=0,
        shared_cost_usd=Decimal("0.6"),
        ranking_cost_usd=Decimal("0.2"),
    )


def labels_of(items: Sequence[SortedItem], **relevant: set[str]) -> LabelledSet:
    readers = [reader for reader in WHOLE_SET.readers if reader.key in relevant]
    return LabelledSet([one.item for one in items], readers, relevant, "test")


def by_key(measures: Sequence[Measure]) -> dict[str, Measure]:
    return {measure.key: measure for measure in measures}


def test_a_wrong_merge_is_counted_and_earns_nothing() -> None:
    items = [
        sorted_item("a1", "a", "s1"),
        sorted_item("a2", "a", "s1"),  # The only repeat that was merged
        sorted_item("b1", "b", "s1"),  # Merged into something else
        sorted_item("b2", "b", "s2"),
        sorted_item("c1", "c", None, outcome="dropped"),
        sorted_item("x", "x", None, outcome="dropped", off_topic=True),
        sorted_item("y", "y", "s3", off_topic=True),
    ]
    found = by_key(score(facts_of(items), labels_of(items, data=set())))
    assert (found["duplicate_reduction"].count, found["duplicate_reduction"].out_of) == (1, 2)
    assert found["duplicate_reduction"].met is False
    assert found["wrong_merges"].value == 1
    assert (found["news_dropped"].count, found["news_dropped"].out_of) == (1, 5)
    assert (found["noise_dropped"].count, found["noise_dropped"].out_of) == (1, 2)


def test_an_item_is_relevant_only_if_everything_in_it_is() -> None:
    items = [sorted_item(name, name, name) for name in ("a", "b", "c")]
    shown = [
        ShownItem("data", frozenset({"a"})),
        ShownItem("data", frozenset({"a", "b"})),
        ShownItem("agents", frozenset({"b"})),
    ]
    labelled = labels_of(items, data={"a", "c"}, agents={"b"})
    found = by_key(score(facts_of(items, shown), labelled))
    assert found["relevance"].value == pytest.approx(2 / 3)
    assert found["relevance_data"].value == 0.5
    assert (found["relevant_found"].count, found["relevant_found"].out_of) == (2, 3)
    assert found["ranking_cost"].value == pytest.approx(0.05)
    assert found["brief_cost"].value == pytest.approx(0.2)


def test_each_repeat_that_stays_apart_has_a_reason() -> None:
    items = [
        sorted_item("a1", "a", "s1"),
        sorted_item("a2", "a", "s2", days=11),
        sorted_item("b1", "b", "s3"),
        sorted_item("b2", "b", "s4", days=1, kept_apart_from=frozenset({"b1"})),
        sorted_item("c1", "c", "s5", title="Lark 3.1"),
        sorted_item("c2", "c", "s6", title="Lark 3.2"),
        sorted_item("d1", "d", "s7"),
        sorted_item("d2", "d", "s8", days=2),
        sorted_item("d3", "d", "s8", days=3),
    ]
    assert why_apart(items) == {
        "more than 10 days apart": 1,
        "compared, and the answer was not 'same'": 1,
        "two releases, or two versions in the titles": 1,
        "never compared, because the search did not find them": 1,
    }


# The command


class Provider:
    """Stands in for the real API. Its answers about pairs depend on the prompt it is given."""

    def __init__(self, labelled: LabelledSet) -> None:
        right = rehearsal_model(labelled)

        def same_event(request: ModelRequest) -> Any:
            if "When in doubt, say same" not in request.system:
                return SameEventAnswer(verdict="unsure", reason="Not sure")
            answer: Any = right.answers["same_event"]
            return answer(request)

        def ranking(request: ModelRequest) -> Any:
            return Judgement(matches=[], next_step="Read it.")

        self.model = StandInModel(right.answers | {"same_event": same_event, "ranking": ranking})

    def __call__(self, api_key: str) -> StandInModel:
        assert api_key == "sk-test"
        return self.model


@pytest.fixture
def small(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> LabelledSet:
    labelled = small_set()
    monkeypatch.setattr(command, "load_labelled_set", lambda: labelled)
    monkeypatch.setattr(command, "RESULTS", tmp_path / "results")
    monkeypatch.setattr(command, "ANSWERS", tmp_path / "answers")
    return labelled


async def test_a_rehearsal_cannot_be_mistaken_for_a_score(
    small: LabelledSet, settings: Settings, tmp_path: Path
) -> None:
    text = await command.measure(settings)
    assert text.startswith("REHEARSAL: NO MODEL WAS ASKED. THIS IS NOT A QUALITY REPORT.")
    for name in (
        "Duplicate reduction",
        "Wrong merges",
        "Relevance of items shown",
        "Traceable claims",
        "Cost per brief",
    ):
        [line] = [line for line in text.splitlines() if line.startswith(name)]
        assert line.removeprefix(name).strip() == "not measured"
    assert "target" not in text
    # Not in the saved file either
    [saved] = (tmp_path / "results").iterdir()
    scores = json.loads(saved.read_text())["scores"]
    assert {one["key"] for one in scores} == {"copies_found", "most_merged"}


async def test_changing_a_prompt_shows_the_difference_and_pays_only_for_that(
    small: LabelledSet, settings: Settings, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    provider = Provider(small)
    monkeypatch.setattr(command, "AnthropicModel", provider)
    settings = settings.model_copy(update={"anthropic_api_key": SecretStr("sk-test")})
    first = await command.measure(settings, Decimal(5))
    assert "REHEARSAL" not in first and "COMPARED" not in first
    asked = Counter(request.task for request in provider.model.requests)
    assert asked["triage"] and asked["ranking"]

    again = await command.measure(settings, Decimal(5))
    assert "Changed: nothing\n\nNo score changed." in again
    assert "It paid $0.00" in again
    assert Counter(request.task for request in provider.model.requests) == asked

    prompts = tmp_path / "prompts"
    shutil.copytree(PROMPTS, prompts)
    (prompts / "same_event.v2.md").write_text("When in doubt, say same.")
    provider.model.requests.clear()
    changed = await command.measure(settings, Decimal(5), prompts)
    comparison = changed.split("COMPARED WITH")[1]
    assert "Changed: prompt same_event from v1-" in comparison and " to v2-" in comparison
    [line] = [line for line in comparison.splitlines() if "Duplicate reduction" in line]
    assert "-> 100.0%   better" in line
    assert not any(request.task == "triage" for request in provider.model.requests)

    # Each real run leaves claims for a person to check, in the database of the app.
    with psycopg.connect(str(settings.database_url)) as connection:
        samples = connection.execute(
            "SELECT count(DISTINCT sample), count(*) FROM signalmind.claim_check"
        ).fetchone()
    assert samples and samples[1] >= samples[0] > 0


async def test_a_real_run_stops_before_it_passes_its_budget(
    small: LabelledSet, settings: Settings, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    provider = Provider(small)
    monkeypatch.setattr(command, "AnthropicModel", provider)
    settings = settings.model_copy(update={"anthropic_api_key": SecretStr("sk-test")})
    with pytest.raises(BudgetSpent):
        await command.measure(settings, Decimal("0.03"))
    assert not (tmp_path / "results").exists()
    asked = len(provider.model.requests)
    assert asked
    await command.measure(settings, Decimal(5))
    everything = Provider(small)
    monkeypatch.setattr(command, "AnthropicModel", everything)
    monkeypatch.setattr(command, "ANSWERS", command.ANSWERS.with_name("other"))
    await command.measure(settings, Decimal(5))
    # What was answered before the money ran out was not asked again.
    assert len(provider.model.requests) == len(everything.model.requests)


async def test_the_scratch_database_is_gone_afterwards(
    small: LabelledSet, settings: Settings
) -> None:
    before = scratch_databases(settings)
    await command.measure(settings)
    assert scratch_databases(settings) <= before


def scratch_databases(settings: Settings) -> set[str]:
    with psycopg.connect(str(settings.database_url)) as connection:
        rows = connection.execute(
            "SELECT datname FROM pg_database WHERE datname LIKE 'signalmind_quality_%'"
        ).fetchall()
    return {row[0] for row in rows}


def test_what_the_code_allows_is_worded_apart() -> None:
    items = [sorted_item("a1", "a", "s1"), sorted_item("a2", "a", "s1", outcome="duplicate")]
    found = by_key(score_code_alone(facts_of(items), labels_of(items)))
    assert found["copies_found"].value == found["most_merged"].value == 1
    assert found["most_merged"].met is None
