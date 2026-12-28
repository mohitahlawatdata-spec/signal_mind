"""The checks on quotes, numbers and versions that need no model."""

import pytest

from signalmind.events import TOPIC_KEYS
from signalmind.events.checks import (
    find_quote,
    has_address,
    numbers,
    versions,
    versions_differ,
)
from signalmind.llm.prompts import load_prompt

TEXT = (
    "Lark 4 is unsupported on Windows. It costs 1.40% less\n  than Lark 3, not -25% more.\n"
    "It is **not** faster. Version 2.4.1 fixes it, and 12,500 people asked."
)


@pytest.mark.parametrize(
    ("quote", "found"),
    [
        ("costs 1.40% less", "costs 1.40% less"),
        # Only the spacing may differ, and the source's own is kept.
        ("less than  Lark 3", "less\n  than Lark 3"),
        ("It is **not** faster.", "It is **not** faster."),
        ("It is not faster.", None),
        ("it costs 1.40% less", None),
        ("costs 1.4% less", None),
        ("It is faster.", None),
        ("It costs 1.40% less [...] It is **not** faster.", None),
        # Part of a word or a number can mean the opposite.
        ("supported on Windows", None),
        ("40% less than", None),
        ("25% more. It", None),
        ("Version 2.4", None),
        ("fixes it, and 12", None),
        ("2.4.1 fixes it", "2.4.1 fixes it"),
        # Too little to show anything
        ("Windows.", None),
        ("It is", None),
        ("", None),
    ],
)
def test_a_quote_must_stand_in_the_text_word_for_word(quote: str, found: str | None) -> None:
    place = find_quote(TEXT, quote)
    assert (TEXT[place] if place else None) == found


def test_the_place_found_is_the_one_with_whole_words() -> None:
    text = "It is unsupported on Linux. It is supported on Linux."
    place = find_quote(text, "supported on Linux")
    assert place and place.start == text.rindex("supported")


@pytest.mark.parametrize(
    ("title", "found"),
    [
        ("Relay SDK v2.4.1", {"2.4.1"}),
        ("langchain-core==1.2.0", {"1.2"}),
        ("Lark 4", {"4"}),
        ("Lark-4o and Lark 4.0", {"4o", "4"}),
        ("Lark v4.0.0-rc.1", {"4rc1"}),
        ("Lark v4.0.0rc1", {"4rc1"}),
        ("Runtime v10", {"10"}),
        ("Lark is 3.5x faster and 31.5% cheaper at $1.50", set()),
        ("We ran 1,200 prompts in 2026", set()),
        ("Introducing Lark", set()),
    ],
)
def test_versions_in_a_title(title: str, found: set[str]) -> None:
    assert versions(title) == found


def test_titles_differ_only_if_both_name_a_version() -> None:
    assert versions_differ("Relay SDK v2.4.0", "Relay SDK v2.4.1")
    assert versions_differ("Lark v4.0.0-rc.1", "Lark v4.0.0")
    assert not versions_differ("Lark 4", "Lark v4.0")
    assert not versions_differ("Lark 4", "Northwind has a new model")
    assert not versions_differ("Lark 4 against Lark 3", "Lark 4")


def test_numbers_and_addresses() -> None:
    assert numbers("38% of 1,200 with v2.4.1, 1,5") == {"38", "1200", "2.4.1", "1,5"}
    assert has_address("See https://acme.example")
    assert has_address("Buy it at acme.com today")
    assert has_address("[here](acme)")
    assert not has_address("Node.js 24 and Lark 4.1 are out. Now try them.")


def test_the_writing_prompt_explains_every_topic() -> None:
    prompt = load_prompt("event_writing").text
    assert [key for key in TOPIC_KEYS if f"  - {key}: " not in prompt] == []
