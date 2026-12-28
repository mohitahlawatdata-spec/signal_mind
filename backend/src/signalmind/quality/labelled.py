"""The labelled set, with each unclear label settled by its rule. See labelled/README.md."""

import hashlib
import json
from collections.abc import Iterable, Mapping, Sequence, Set
from dataclasses import dataclass, field
from datetime import datetime
from functools import cached_property
from pathlib import Path
from typing import Any

LABELLED = Path(__file__).parent / "labelled"


@dataclass(frozen=True)
class LabelledItem:
    id: str
    source: str
    url: str
    title: str
    published_at: datetime
    text: str = field(repr=False)
    event: str
    off_topic: bool


@dataclass(frozen=True)
class SampleProject:
    name: str
    goal: str
    constraints: str | None
    environment: str | None
    components: Sequence[tuple[str, str | None]]


@dataclass(frozen=True)
class SampleReader:
    key: str
    about: str
    job_role: str
    topics: Sequence[str]
    project: SampleProject


@dataclass(frozen=True)
class LabelledSet:
    items: Sequence[LabelledItem]  # Oldest first
    readers: Sequence[SampleReader]
    # The events that matter to each reader, by the reader's key
    relevant: Mapping[str, Set[str]]
    # Changes with any edit, so that results from different labels are never compared.
    version: str

    @cached_property
    def news(self) -> Sequence[LabelledItem]:
        return [item for item in self.items if not item.off_topic]

    @property
    def repeats(self) -> int:
        """Items that a perfect run would merge into another."""
        return count_repeats(item.event for item in self.news)


def count_repeats(events: Iterable[str]) -> int:
    all_of_them = list(events)
    return len(all_of_them) - len(set(all_of_them))


def load_labelled_set(directory: Path = LABELLED) -> LabelledSet:
    texts = {
        name: (directory / name).read_text(encoding="utf-8")
        for name in ("items.jsonl", "labels.json", "rules.json", "readers.json")
    }
    labels, rules, readers = (
        json.loads(texts[name]) for name in ("labels.json", "rules.json", "readers.json")
    )

    def holds(label: bool | str | None) -> bool:
        return bool(rules[label]["answer"]) if isinstance(label, str) else bool(label)

    def event_of(label: dict[str, Any]) -> str:
        same_if = label.get("same_if")
        event: str = same_if["event"] if same_if and holds(same_if["rule"]) else label["event"]
        return event

    # Two events can become one, which then matters to everyone that either mattered to.
    becomes = {label["event"]: event_of(label) for label in labels["items"].values()}
    relevant = {
        reader["key"]: frozenset(
            becomes[event]
            for event, label in labels["relevant"].items()
            if holds(label.get(reader["key"]))
        )
        for reader in readers
    }
    items = []
    # Not splitlines(), which would also cut at rarer characters inside a text
    for line in texts["items.jsonl"].strip().split("\n"):
        item = json.loads(line)
        label = labels["items"][item["id"]]
        items.append(
            LabelledItem(
                **item | {"published_at": datetime.fromisoformat(item["published_at"])},
                event=event_of(label),
                off_topic=holds(label.get("off_topic")),
            )
        )
    # The questions' wording is left out: only answers change a score.
    answers = json.dumps({key: rule["answer"] for key, rule in rules.items()})
    content = "\n".join([texts["items.jsonl"], texts["labels.json"], answers, json.dumps(readers)])
    return LabelledSet(
        items=sorted(items, key=lambda item: item.published_at),
        readers=[
            SampleReader(
                **reader
                | {
                    "project": SampleProject(
                        **reader["project"]
                        | {"components": [tuple(one) for one in reader["project"]["components"]]}
                    )
                }
            )
            for reader in readers
        ],
        relevant=relevant,
        version=hashlib.sha256(content.encode()).hexdigest()[:8],
    )
