"""What a run on the labelled set came to, in numbers. No database and no model here."""

from collections import Counter, defaultdict
from collections.abc import Sequence, Set
from dataclasses import dataclass
from datetime import timedelta
from decimal import Decimal
from typing import Literal

from signalmind.events import SAME_EVENT_WITHIN, versions_differ
from signalmind.quality.labelled import LabelledItem, LabelledSet, count_repeats

Better = Literal["higher", "lower"]


@dataclass(frozen=True)
class SortedItem:
    """A labelled item, and where the run put it."""

    item: LabelledItem
    is_release: bool
    outcome: Literal["kept", "duplicate", "dropped"]
    story: str | None
    # The items that it was compared with and found not to be the same as
    kept_apart_from: Set[str]


@dataclass(frozen=True)
class ShownItem:
    reader: str
    # The labelled events in the story that was shown. More than one is a wrong merge.
    events: Set[str]


@dataclass(frozen=True)
class RunFacts:
    items: Sequence[SortedItem]
    shown: Sequence[ShownItem]
    briefs: int
    claims_proposed: int
    claims_kept: int
    unusable_answers: int
    shared_cost_usd: Decimal
    ranking_cost_usd: Decimal


@dataclass(frozen=True)
class Measure:
    key: str
    name: str
    count: float
    out_of: int | None  # None if it is not a share of something
    better: Better = "higher"
    target: float | None = None
    unit: Literal["share", "count", "usd"] = "share"

    @property
    def value(self) -> float | None:
        if self.out_of is None:
            return self.count
        return self.count / self.out_of if self.out_of else None

    @property
    def met(self) -> bool | None:
        if self.target is None or self.value is None:
            return None
        return self.value >= self.target if self.better == "higher" else self.value <= self.target


def score(facts: RunFacts, labelled: LabelledSet) -> list[Measure]:
    news = [one for one in facts.items if not one.item.off_topic]
    off_topic = [one for one in facts.items if one.item.off_topic]
    stories = _stories(facts.items)
    relevant_shown = [one for one in facts.shown if one.events <= labelled.relevant[one.reader]]
    wanted = {(reader, event) for reader, events in labelled.relevant.items() for event in events}
    found = {(one.reader, event) for one in relevant_shown for event in one.events} & wanted
    return [
        Measure(
            "duplicate_reduction",
            "Duplicate reduction",
            _merged(news),
            labelled.repeats,
            target=0.7,
        ),
        Measure(
            "wrong_merges",
            "Wrong merges",
            sum(len(events) - 1 for events in stories.values()),
            None,
            better="lower",
            unit="count",
        ),
        Measure(
            "news_dropped",
            "News dropped by mistake",
            sum(one.outcome == "dropped" for one in news),
            len(news),
            better="lower",
        ),
        Measure(
            "noise_dropped",
            "Posts that are not news, dropped",
            sum(one.outcome == "dropped" for one in off_topic),
            len(off_topic),
        ),
        Measure(
            "relevance",
            "Relevance of items shown",
            len(relevant_shown),
            len(facts.shown),
            target=0.8,
        ),
        *(
            Measure(
                f"relevance_{reader.key}",
                f"  for the {reader.key} reader",
                sum(one.reader == reader.key for one in relevant_shown),
                sum(one.reader == reader.key for one in facts.shown),
            )
            for reader in labelled.readers
        ),
        Measure("relevant_found", "Relevant events that were shown", len(found), len(wanted)),
        Measure(
            "claims_kept",
            "Proposed claims that passed our checks",
            facts.claims_kept,
            facts.claims_proposed,
        ),
        Measure(
            "ranking_cost",
            "Cost of ranking one brief",
            float(facts.ranking_cost_usd / facts.briefs) if facts.briefs else 0,
            None,
            better="lower",
            unit="usd",
        ),
        Measure(
            "brief_cost",
            f"Cost per brief, with news shared by {len(labelled.readers)} readers",
            float((facts.ranking_cost_usd + facts.shared_cost_usd) / facts.briefs)
            if facts.briefs
            else 0,
            None,
            better="lower",
            unit="usd",
        ),
    ]


def score_code_alone(facts: RunFacts, labelled: LabelledSet) -> list[Measure]:
    """What a rehearsal can honestly say: how far the code goes, whatever a model answers."""
    news = [one for one in facts.items if not one.item.off_topic]
    copies = [one for one in news if one.outcome == "duplicate"]
    return [
        Measure(
            "copies_found",
            "Repeats that need no model, as exact copies",
            len(copies),
            labelled.repeats,
        ),
        Measure(
            "most_merged",
            "Repeats merged if every answer about a pair is right",
            _merged(news),
            labelled.repeats,
        ),
    ]


def why_apart(items: Sequence[SortedItem]) -> Counter[str]:
    """Why repeats did not join the story that they belong to, by the first cause that applies."""
    by_event: defaultdict[str, dict[str, list[SortedItem]]] = defaultdict(dict)
    causes: Counter[str] = Counter()
    for one in items:
        if one.item.off_topic:
            continue
        if one.story is None:
            causes["dropped as not news"] += 1
            continue
        by_event[one.item.event].setdefault(one.story, []).append(one)
    for stories in by_event.values():
        earlier: list[SortedItem] = []
        # Oldest first, as the run met them. The first story of an event is where the others belong.
        for members in stories.values():
            if earlier:
                causes[_cause(members[0], earlier)] += 1
            earlier += members
    return causes


def _cause(one: SortedItem, earlier: Sequence[SortedItem]) -> str:
    if one.kept_apart_from & {other.item.id for other in earlier}:
        return "compared, and the answer was not 'same'"
    near = [
        other
        for other in earlier
        if one.item.published_at - other.item.published_at <= SAME_EVENT_WITHIN
    ]
    if not near:
        return f"more than {SAME_EVENT_WITHIN // timedelta(days=1)} days apart"
    if all(
        (one.is_release and other.is_release) or versions_differ(one.item.title, other.item.title)
        for other in near
    ):
        return "two releases, or two versions in the titles"
    return "never compared, because the search did not find them"


def _stories(items: Sequence[SortedItem]) -> dict[str, set[str]]:
    """The labelled events in each story."""
    stories: defaultdict[str, set[str]] = defaultdict(set)
    for one in items:
        if one.story and not one.item.off_topic:
            stories[one.story].add(one.item.event)
    return stories


def _merged(news: Sequence[SortedItem]) -> int:
    """Items that share a story with an earlier item about the same event.

    Counted for each event by itself, so that a wrong merge earns nothing here.
    """
    where: defaultdict[str, list[str]] = defaultdict(list)
    for one in news:
        if one.story:
            where[one.item.event].append(one.story)
    return sum(count_repeats(stories) for stories in where.values())
