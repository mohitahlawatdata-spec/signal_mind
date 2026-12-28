"""Sources that a user adds by address."""

import re
from ipaddress import ip_address
from typing import Literal
from urllib.parse import urlsplit, urlunsplit

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert

from signalmind.db import SystemSession
from signalmind.sources.tables import Source

UserSourceKind = Literal["feed", "github_releases", "youtube"]

MAX_LENGTH = 2000
_HOST = re.compile(r"([a-z0-9]([a-z0-9-]*[a-z0-9])?\.)+[a-z][a-z0-9-]*[a-z0-9]")
_NOT_PUBLIC = (".localhost", ".local", ".internal", ".lan", ".home", ".arpa", ".test", ".invalid")
_REPOSITORY = re.compile(r"/([a-z0-9][a-z0-9-]*)/([a-z0-9._-]+?)(\.git)?(/.*)?")
_CHANNEL_ID = re.compile(r"/channel/(UC[A-Za-z0-9_-]{22})(/.*)?")
_HANDLE = re.compile(r"/(@[\w.·-]{3,30})(/.*)?")


class BadAddress(ValueError):
    """The address cannot be used. The message is written for the person who typed it."""


async def add_user_source(session: SystemSession, kind: UserSourceKind, address: str) -> Source:
    """The source at this address, created if nobody added it before.

    A new one is off and has no policy, so it is not fetched until someone has read its terms.
    Its name comes from the address alone: someone who adds the same one later sees that name.
    """
    name, url = tidy_address(kind, address)
    await session.execute(
        insert(Source).values(kind=kind, name=name, url=url).on_conflict_do_nothing()
    )
    return (
        await session.scalars(select(Source).where(Source.kind == kind, Source.url == url))
    ).one()


def tidy_address(kind: UserSourceKind, address: str) -> tuple[str, str]:
    """A name and one standard form of the address, so one source is stored once.

    This reads the text only. Whatever fetches the address must still check where its host
    name leads, on every request and redirect.
    """
    address = address.strip()
    if kind == "youtube" and address.startswith("@"):
        address = f"https://www.youtube.com/{address}"
    elif kind == "github_releases" and re.fullmatch(r"[\w-]+/[\w.-]+", address):
        address = f"https://github.com/{address}"
    elif "://" not in address:
        address = f"https://{address}"

    if len(address) > MAX_LENGTH or re.search(r"[\s\x00-\x1f\x7f\\]", address):
        raise BadAddress("That does not look like a web address.")
    try:
        parts = urlsplit(address)
        host, port = (parts.hostname or "").rstrip("."), parts.port
        host = host.encode("idna").decode("ascii") if not host.isascii() else host
    except ValueError:  # Includes a bad port and a host name that cannot be encoded
        raise BadAddress("That does not look like a web address.") from None
    if parts.scheme.lower() not in ("http", "https"):
        raise BadAddress("The address must start with https:// or http://.")
    if "@" in parts.netloc:
        raise BadAddress("Remove the user name and password from the address.")
    if port not in (None, 80, 443) or not _is_public_name(host):
        raise BadAddress("That address is not on the public web.")

    if kind == "github_releases":
        repository = _REPOSITORY.fullmatch(parts.path.lower().rstrip("/"))
        if host.removeprefix("www.") != "github.com" or not repository:
            raise BadAddress("Give a repository, like github.com/owner/name.")
        name = f"{repository[1]}/{repository[2]}"
        return name, f"https://github.com/{name}"

    if kind == "youtube":
        channel, handle = _CHANNEL_ID.fullmatch(parts.path), _HANDLE.fullmatch(parts.path.lower())
        if host.removeprefix("www.").removeprefix("m.") != "youtube.com" or not (channel or handle):
            raise BadAddress("Give a channel, like youtube.com/@name.")
        if channel:
            return f"YouTube channel {channel[1]}", f"https://www.youtube.com/channel/{channel[1]}"
        assert handle  # noqa: S101 - for the type checker: one of the two matched
        return handle[1], f"https://www.youtube.com/{handle[1]}"

    scheme = parts.scheme.lower()
    netloc = host if port in (None, 80 if scheme == "http" else 443) else f"{host}:{port}"
    url = urlunsplit((scheme, netloc, parts.path or "/", parts.query, ""))
    # Only the host: the rest can hold a private key.
    return host.removeprefix("www."), url


def _is_public_name(host: str) -> bool:
    try:
        ip_address(host)
    except ValueError:
        return bool(_HOST.fullmatch(host)) and not host.endswith(_NOT_PUBLIC)
    return False  # Feeds have names. A bare IP address is a mistake or an attack.
