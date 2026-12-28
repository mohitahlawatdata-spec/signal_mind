"""A stand-in that answers from the labels, so that the command can be tried without a model.

It says nothing about how well a model does. It does show what the code allows: if a stand-in
that always knows which items are the same cannot get two of them merged, no model could.
"""

import json
from collections.abc import Mapping

from signalmind.briefs.matching import Judgement
from signalmind.events.grouping import SameEventAnswer
from signalmind.events.sorting import Triage
from signalmind.events.writing import ProposedClaim, ProposedEvent, ProposedQuote, Support
from signalmind.llm import Answer, ModelRequest, StandInModel
from signalmind.quality.labelled import LabelledItem, LabelledSet

_QUOTE_CHARACTERS = 300


def rehearsal_model(labelled: LabelledSet) -> StandInModel:
    by_title: dict[str, list[LabelledItem]] = {}
    for item in labelled.items:
        by_title.setdefault(item.title, []).append(item)

    def find(data: Mapping[str, str], section: str = "") -> LabelledItem:
        about = data[f"{section}about"]
        title = about.split("\nTitle: ", 1)[1].split("\nPublished: ", 1)[0]
        # Some titles are used twice, for two packages.
        start = data[f"{section}text"][:_QUOTE_CHARACTERS]
        return next(item for item in by_title[title] if item.text.startswith(start))

    def triage(request: ModelRequest) -> Answer:
        # No names, so the search for similar stories has only the words of the titles.
        return Triage(relevant=not find(request.data).off_topic, reason="From the label", names=[])

    def same_event(request: ModelRequest) -> Answer:
        same = find(request.data, "first_").event == find(request.data, "second_").event
        return SameEventAnswer(verdict="same" if same else "different", reason="From the label")

    def write(request: ModelRequest) -> Answer:
        first = find(request.data, "source_1_")
        quote = ProposedQuote(source=1, quote=first.title, stance="supports")
        return ProposedEvent(
            title=first.title,
            what_changed=first.title,
            who_it_affects="",
            change_type="other",
            topics=["security"],
            entities=[],
            claims=[
                ProposedClaim(
                    statement=first.title,
                    basis="vendor_statement",
                    certainty="stated_as_fact",
                    quotes=[quote],
                )
            ],
            materially_changed=False,
        )

    return StandInModel(
        {
            "triage": triage,
            "same_event": same_event,
            "event_writing": write,
            "claim_support": Support(verdict="supports", speaker="vendor", reason="Not checked"),
            "ranking": lambda request: Judgement(
                matches=[], next_step=json.loads(request.data["event"])["title"][:400]
            ),
        }
    )
