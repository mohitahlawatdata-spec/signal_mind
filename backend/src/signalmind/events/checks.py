"""Checks on words that need no model: quotes, numbers, versions and web addresses."""

import re

_SHORTEST_QUOTE = 8

_NUMBER = re.compile(r"\d+(?:[.,]\d+)*")
_THOUSANDS = re.compile(r"\d{1,3}(?:,\d{3})+(?:\.\d+)?")
_ADDRESS = re.compile(r"https?:|www\.|\]\(|\b[\w-]+\.(?:com|net|org|io|ai|dev|co)\b", re.IGNORECASE)

_PRE_RELEASE = r"(?:[-_.]?(?:alpha|beta|preview|post|dev|rc|a|b)[-_.]?\d*)?"
_VERSION = re.compile(
    # 2.4.1, v2.4.1 or 2.4.1rc1, but not $1.50, 3.5x or 31.5%
    rf"(?<![\w.$€£])v?(\d+(?:\.\d+)+{_PRE_RELEASE})(?![\w%]|\.\d)"
    # v4
    rf"|(?<![\w.])v(\d+{_PRE_RELEASE})(?![\w%.]|\.\d)"
    # The 4 in Lark 4 or Lark-4, and the 4o in Lark-4o
    r"|(?<=[A-Za-z][ -])(\d{1,3}[a-z]?)(?![\w%]|[.,]\d)",
    re.IGNORECASE,
)


def find_quote(text: str, quote: str) -> slice | None:
    """Where the quote stands in the text, or None if it is not there.

    Only the spacing may differ. The quote must be whole words, because "supported on Windows"
    is also part of "unsupported on Windows", and "5%" of "1.5%".
    """
    words = quote.split()
    if len(words) < 2 or len(quote.strip()) < _SHORTEST_QUOTE:
        return None
    pattern = r"\s+".join(re.escape(word) for word in words)
    for match in re.finditer(pattern, text):
        found = match[0]
        before, after = text[: match.start()][-2:], text[match.end() :][:2]
        if found[0].isalnum() and re.search(r"\w$", before):
            continue
        if found[0].isdigit() and re.search(r"[-−.,~<>]$", before):  # noqa: RUF001
            continue
        if found[-1].isalnum() and re.match(r"\w", after):
            continue
        if found[-1].isdigit() and re.match(r"%|[.,]\d", after):
            continue
        return slice(match.start(), match.end())
    return None


def numbers(text: str) -> set[str]:
    """Every number written in digits. 1,200 and 1200 are the same one."""
    return {
        found.replace(",", "") if _THOUSANDS.fullmatch(found) else found
        for found in _NUMBER.findall(text)
    }


def has_address(text: str) -> bool:
    """A link in text that a model wrote could only have come from a source, or from nowhere."""
    return bool(_ADDRESS.search(text))


def versions(title: str) -> set[str]:
    """The version numbers in a title. 4, 4.0 and v4.0.0 are the same one."""
    return {
        re.sub(r"[-_.]?([a-z]+)[-_.]?", r"\1", re.sub(r"(\.0)+(?=$|[^\d.])", "", found.lower()))
        for groups in _VERSION.findall(title)
        for found in groups
        if found
    }


def versions_differ(title: str, other: str) -> bool:
    """Both titles name versions, and none is in both."""
    mine, theirs = versions(title), versions(other)
    return bool(mine and theirs and not mine & theirs)
