"""What happened: items about the same development, merged, with cited claims.

The `events:make_events` job does this for new and edited items, in three steps:

- `sorting` sets aside exact duplicates, and drops what has nothing to do with the product.
- `grouping` puts items about the same development into one `Story`. Unsure means apart.
- `writing` writes the story up as an `Event`, and keeps only claims that pass every check.

An `Event` appears only once it has a checked claim, so every row can be shown.
"""

from signalmind.events.checks import has_address, numbers
from signalmind.events.tables import (
    ChangeType,
    Claim,
    ClaimBasis,
    ClaimEvidence,
    Event,
    EventItem,
    EvidenceStance,
    ItemComparison,
    ItemReview,
    Story,
)
from signalmind.events.topics import TOPIC_KEYS, TOPICS, Topic

__all__ = [
    "TOPICS",
    "TOPIC_KEYS",
    "ChangeType",
    "Claim",
    "ClaimBasis",
    "ClaimEvidence",
    "Event",
    "EventItem",
    "EvidenceStance",
    "ItemComparison",
    "ItemReview",
    "Story",
    "Topic",
    "has_address",
    "numbers",
]
