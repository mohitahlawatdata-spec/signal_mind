"""Fetch an address that may have been typed by a user, without trusting it or its answer.

Every connection, including after a redirect, goes only to a public internet address that was
checked a moment before. Time, size and the number of redirects are limited.
"""

import asyncio
import re
import socket
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from email.utils import parsedate_to_datetime
from ipaddress import IPv4Address, IPv6Address, IPv6Network, ip_address
from types import TracebackType
from typing import Any, Self

import httpx2

from signalmind.jobs import JobFailure

MOST_BYTES = 5 * 1024 * 1024
MOST_SECONDS = 30
MOST_REDIRECTS = 5
USER_AGENT = "SignalMind/0.1"

# IPv6 addresses that stand for an IPv4 address on networks that translate between the two.
NAT64 = IPv6Network("64:ff9b::/96")
# May work if tried again: timeouts, too many requests and server errors.
PASSING_STATUSES = {408, 425, 429}

Resolve = Callable[[str, int], Awaitable[list[str]]]


class UnsafeUrl(JobFailure):
    """An address we refuse to fetch. The message can be shown to whoever typed it."""

    def __init__(self, message: str) -> None:
        super().__init__(message, retry=False)


class SiteRefused(JobFailure):
    """The site answered, but not with what we asked for."""

    def __init__(self, status: int, body: bytes, *, retry: bool, retry_after: timedelta | None):
        super().__init__(
            f"The site answered with status {status}", retry=retry, retry_after=retry_after
        )
        self.status = status
        self.body = body  # Untrusted, so never put it in a message


@dataclass(frozen=True)
class Page:
    body: bytes
    content_type: str
    url: str  # After redirects
    position: dict[str, Any]  # What to send next time, to be told "nothing new"
    next_url: str | None = None  # From the Link header, when the answer is one page of several


def is_public(address: str) -> bool:
    """Whether an IP address is on the public internet, not on a private or special network."""
    ip = ip_address(address.partition("%")[0])
    if isinstance(ip, IPv6Address):
        inner = ip.ipv4_mapped or ip.sixtofour
        if inner is None and ip in NAT64:
            inner = IPv4Address(int(ip) & 0xFFFFFFFF)
        if inner is not None:
            return is_public(str(inner))
    return ip.is_global and not ip.is_multicast and not ip.is_reserved


async def resolve(host: str, port: int) -> list[str]:
    try:
        found = await asyncio.get_running_loop().getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except UnicodeError:
        raise UnsafeUrl("This address is not valid") from None
    except socket.gaierror:
        raise JobFailure("The site's name could not be found") from None
    # IPv4 first, because some hosts cannot send over IPv6.
    found.sort(key=lambda entry: entry[0] != socket.AF_INET)
    return list(dict.fromkeys(str(entry[4][0]) for entry in found))


async def _public_addresses(url: httpx2.URL, resolve: Resolve) -> list[str]:
    if url.scheme not in ("http", "https"):
        raise UnsafeUrl("The address must start with https:// or http://")
    if url.userinfo:
        raise UnsafeUrl("The address must not contain a name or password")
    if url.port not in (None, 80, 443):
        raise UnsafeUrl("The address must not use a special port")
    if not url.host:
        raise UnsafeUrl("The address has no site name")
    addresses = await resolve(url.raw_host.decode("ascii"), url.port or 443)
    # One private address among public ones is a sign of an attack, so all must be public.
    if not addresses or not all(is_public(address) for address in addresses):
        raise UnsafeUrl("The address is not on the public internet")
    return addresses


async def check_public_url(url: str, *, resolve: Resolve = resolve) -> None:
    """Raise `UnsafeUrl`, with a message for the user, unless the collector could fetch this.

    It does not replace the check made on every fetch: a name can point elsewhere tomorrow.
    """
    try:
        async with asyncio.timeout(5):
            await _public_addresses(httpx2.URL(url), resolve)
    except httpx2.InvalidURL:
        raise UnsafeUrl("This address is not valid") from None
    except TimeoutError:
        raise UnsafeUrl("The site's name could not be found") from None
    except UnsafeUrl:
        raise
    except JobFailure as failure:
        raise UnsafeUrl(str(failure)) from None


class PublicOnlyTransport(httpx2.AsyncBaseTransport):
    """Looks up the site's name, checks the result, and connects to exactly that address.

    Checking the name and then letting the HTTP client look it up again would leave a gap in
    which the answer can change. Redirects pass through here too.
    """

    def __init__(self, inner: httpx2.AsyncBaseTransport, resolve: Resolve = resolve) -> None:
        self._inner = inner
        self._resolve = resolve

    async def handle_async_request(self, request: httpx2.Request) -> httpx2.Response:
        addresses = await _public_addresses(request.url, self._resolve)
        for last, address in enumerate(addresses, start=1 - len(addresses)):
            pinned = httpx2.Request(
                request.method,
                request.url.copy_with(host=address),
                headers=request.headers,  # Includes the Host header with the real name
                stream=request.stream,
                # The certificate must be for the name, not for the address.
                extensions={
                    **request.extensions,
                    "sni_hostname": request.url.raw_host.decode("ascii"),
                },
            )
            try:
                return await self._inner.handle_async_request(pinned)
            except (httpx2.ConnectError, httpx2.ConnectTimeout):
                if last == 0:
                    raise
        raise AssertionError("There is always at least one address")

    async def aclose(self) -> None:
        await self._inner.aclose()


def _public_transport() -> httpx2.AsyncBaseTransport:
    # No connection is kept for reuse: two sites can share an address, and the second must
    # not get a connection whose certificate was checked for the first.
    limits = httpx2.Limits(max_connections=20, max_keepalive_connections=0)
    return PublicOnlyTransport(httpx2.AsyncHTTPTransport(limits=limits))


class Fetcher:
    """Use as `async with Fetcher() as fetcher`. Tests pass a transport with recorded answers."""

    def __init__(self, transport: httpx2.AsyncBaseTransport | None = None) -> None:
        self._client = httpx2.AsyncClient(
            transport=transport or _public_transport(),
            follow_redirects=True,
            max_redirects=MOST_REDIRECTS,
            timeout=httpx2.Timeout(15, connect=5),
            headers={"User-Agent": USER_AGENT},
            trust_env=False,  # No proxy or saved password from the environment
        )

    async def __aenter__(self) -> Self:
        await self._client.__aenter__()
        return self

    async def __aexit__(
        self,
        kind: type[BaseException] | None,
        error: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        await self._client.__aexit__(kind, error, traceback)

    async def get(
        self, url: str, position: Mapping[str, Any], *, headers: Mapping[str, str] | None = None
    ) -> Page | None:
        """The page, or None if it has not changed since `position` was saved.

        Raises `JobFailure`. Its message never contains the address, which can be private.
        """
        conditions = {
            header: str(position[key])
            for key, header in (
                ("etag", "If-None-Match"),
                ("last_modified", "If-Modified-Since"),
            )
            if position.get(key)
        }
        try:
            # The client's own limits are per read, so a slow trickle could last for ever.
            async with (
                asyncio.timeout(MOST_SECONDS),
                self._client.stream(
                    "GET", url, headers={**(headers or {}), **conditions}
                ) as answer,
            ):
                if answer.status_code == 304 and conditions:
                    return None
                body = bytearray()
                async for part in answer.aiter_bytes():
                    body += part
                    if len(body) > MOST_BYTES:
                        raise JobFailure("The answer is too large", retry=False)
                if answer.status_code != 200:
                    raise _failure(answer, bytes(body))
        except (TimeoutError, httpx2.TimeoutException):
            raise JobFailure("The site took too long to answer") from None
        except httpx2.TooManyRedirects:
            raise JobFailure("The site redirects too many times", retry=False) from None
        except httpx2.InvalidURL:
            raise UnsafeUrl("This address is not valid") from None
        except httpx2.HTTPError as error:
            raise JobFailure(f"The connection failed ({type(error).__name__})") from None

        saved = {
            "etag": answer.headers.get("ETag"),
            "last_modified": answer.headers.get("Last-Modified"),
        }
        return Page(
            body=bytes(body),
            content_type=answer.headers.get("Content-Type", ""),
            url=str(answer.url),
            position={key: value for key, value in saved.items() if value},
            next_url=answer.links.get("next", {}).get("url"),
        )


def _failure(answer: httpx2.Response, body: bytes) -> SiteRefused:
    status = answer.status_code
    wait = _requested_wait(answer.headers)
    return SiteRefused(
        status,
        body,
        # GitHub says 403, with a time to come back, when its request limit is reached.
        retry=status >= 500 or status in PASSING_STATUSES or (status == 403 and wait is not None),
        retry_after=wait,
    )


def _requested_wait(headers: httpx2.Headers) -> timedelta | None:
    """How long the site asks us to stay away, from the standard header or the site's own."""
    now = datetime.now(UTC)
    asked = headers.get("Retry-After", "").strip()
    try:
        if re.fullmatch(r"\d{1,9}", asked):
            return timedelta(seconds=int(asked))
        if asked:
            return max(parsedate_to_datetime(asked).astimezone(UTC) - now, timedelta())
        # Hugging Face: `RateLimit: "api";r=0;t=55`, with the seconds until the limit resets
        if limit := re.search(r";\s*r=0\s*;\s*t=(\d{1,9})", headers.get("RateLimit", "")):
            return timedelta(seconds=int(limit[1]))
        if headers.get("X-RateLimit-Remaining") == "0":
            reset = datetime.fromtimestamp(int(headers.get("X-RateLimit-Reset", "")), UTC)
            return max(reset - now, timedelta())
    except (ValueError, OverflowError, OSError):
        pass
    return None
