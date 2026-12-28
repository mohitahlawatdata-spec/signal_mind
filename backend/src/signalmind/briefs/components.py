"""Finding a project's components in an event by name and version. No model is needed for this."""

import re
from dataclasses import dataclass
from functools import cached_property
from typing import Literal
from uuid import UUID

# "named" is in the event's title or among its names, "mentioned" is only in its other text.
Found = Literal["named", "mentioned"]

_VERSION_IN_NAME = re.compile(r"(?P<name>.*[^\W\d].*?)[\s_-]+v?(?P<version>\d+(?:\.\d+)*)")
_VERSION = re.compile(r"v?(\d+(?:\.\d+)*)")
# Shorter names, such as Go and R, are also ordinary words or letters.
_SHORTEST_ANY_CASE = 4


@dataclass(frozen=True)
class Component:
    id: UUID
    name: str
    version: str | None

    @property
    def label(self) -> str:
        return " ".join(part for part in (self.name, self.version) if part)

    @cached_property
    def _split(self) -> tuple[str, str | None]:
        """People also write the version in the name, as in "Lark 3"."""
        if not self.version and (match := _VERSION_IN_NAME.fullmatch(self.name.strip())):
            return match["name"], match["version"]
        return self.name.strip(), self.version

    @cached_property
    def _pattern(self) -> str:
        words = [re.escape(word) for word in re.split(r"[\s_-]+", self._split[0]) if word]
        # Whole names only: "relay" is not in "relay-cloud", which is another product.
        name = r"(?<![\w.])(?<!\w-)" + r"[\s_-]?".join(words) + r"(?!\w|-[A-Za-z])"
        return name if len(self._split[0]) < _SHORTEST_ANY_CASE else f"(?i:{name})"

    @cached_property
    def installed(self) -> tuple[int, ...] | None:
        """The version as numbers, or None if it is missing or is not only numbers."""
        match = _VERSION.fullmatch((self._split[1] or "").strip())
        return _numbers(match[1]) if match else None

    def is_in(self, text: str) -> bool:
        return bool(self._split[0] and re.search(self._pattern, text))

    def has_release(self, title: str) -> bool:
        """Whether the release in this title is one that the project already has, or is older."""
        if self.installed is None:
            return False
        after = r"[\s_@=:-]*v?(\d+(?:\.\d+)*)(?![\w]|\.\d|-\w)"
        released = [_numbers(found) for found in re.findall(self._pattern + after, title)]
        if not released:
            return False
        newest = max(released)
        # "17" may mean any 17.x, so the same single number says nothing.
        return self.installed > newest or (self.installed == newest and len(newest) > 1)


def _numbers(version: str) -> tuple[int, ...]:
    parts = [int(part) for part in version.split(".")]
    while len(parts) > 1 and parts[-1] == 0:
        parts.pop()
    return tuple(parts)
