"""Fetching addresses that users type: what is refused, and how failures are reported."""

import asyncio
import gzip
from collections.abc import AsyncIterator, Callable
from datetime import timedelta

import httpx2
import pytest

from signalmind.jobs import JobFailure
from signalmind.sources import UnsafeUrl, check_public_url, fetch
from signalmind.sources.fetch import Fetcher, PublicOnlyTransport, is_public

PUBLIC = "93.184.215.14"
Answer = Callable[[httpx2.Request], httpx2.Response]


def fetcher(answer: Answer) -> Fetcher:
    return Fetcher(httpx2.MockTransport(answer))


@pytest.mark.parametrize(
    ("address", "expected"),
    [
        (PUBLIC, True),
        ("2606:2800:21f:cb07:6820:80da:af6b:8b2c", True),
        ("127.0.0.1", False),
        ("10.1.2.3", False),
        ("172.16.0.1", False),
        ("192.168.1.1", False),
        ("169.254.169.254", False),  # Cloud hosts keep credentials here
        ("100.64.0.1", False),
        ("0.0.0.0", False),  # noqa: S104
        ("224.0.0.1", False),
        ("255.255.255.255", False),
        ("::1", False),
        ("::", False),
        ("fe80::1%eth0", False),
        ("fd00::1", False),
        ("ff02::1", False),
        # Private IPv4 addresses inside IPv6 ones
        ("::ffff:127.0.0.1", False),
        ("::127.0.0.1", False),
        ("64:ff9b::a9fe:a9fe", False),
        ("2002:7f00:1::", False),
        (f"::ffff:{PUBLIC}", True),
    ],
)
def test_only_public_internet_addresses_count_as_public(address: str, expected: bool) -> None:
    assert is_public(address) is expected


def names(**addresses: list[str]) -> fetch.Resolve:
    async def resolve(host: str, port: int) -> list[str]:
        return addresses[host.partition(".")[0]]

    return resolve


@pytest.mark.parametrize(
    "url",
    [
        "file:///etc/passwd",
        "ftp://good.example/feed",
        "https://user:secret@good.example/feed",
        "https://good.example:8080/feed",
        "https://inside.example/feed",
        "https://mixed.example/feed",
        "https://",
        "good.example/feed",
        "https://good.example:abc/",
    ],
)
async def test_an_unsafe_address_is_refused_with_a_message_for_the_user(url: str) -> None:
    resolve = names(good=[PUBLIC], inside=["10.0.0.5"], mixed=[PUBLIC, "127.0.0.1"])
    with pytest.raises(UnsafeUrl) as refused:
        await check_public_url(url, resolve=resolve)
    assert "secret" not in str(refused.value)
    await check_public_url("https://good.example/feed", resolve=resolve)


@pytest.mark.parametrize("host", ["127.0.0.1", "[::1]", "localhost", "2130706433", "0x7f.1"])
async def test_every_spelling_of_this_machine_is_refused(host: str) -> None:
    with pytest.raises(UnsafeUrl):
        await check_public_url(f"http://{host}/")


async def test_it_connects_to_the_checked_address_under_the_real_name() -> None:
    seen: list[httpx2.Request] = []

    def answer(request: httpx2.Request) -> httpx2.Response:
        seen.append(request)
        if request.url.host == "2606:4700::1":
            raise httpx2.ConnectError("no route")
        return httpx2.Response(200, content=b"hello")

    resolve = names(blog=["2606:4700::1", PUBLIC])
    transport = PublicOnlyTransport(httpx2.MockTransport(answer), resolve)
    async with Fetcher(transport) as client:
        page = await client.get("https://blog.example/feed?a=1", {})

    assert page and (page.body, page.url) == (b"hello", "https://blog.example/feed?a=1")
    assert [str(request.url) for request in seen] == [
        "https://[2606:4700::1]/feed?a=1",
        f"https://{PUBLIC}/feed?a=1",
    ]
    assert seen[1].headers["Host"] == "blog.example"
    assert seen[1].extensions["sni_hostname"] == "blog.example"


async def test_a_redirect_to_a_private_address_is_refused() -> None:
    def answer(request: httpx2.Request) -> httpx2.Response:
        assert request.url.host == PUBLIC, "it connected to a private address"
        return httpx2.Response(302, headers={"Location": "http://inside.example/keys"})

    resolve = names(blog=[PUBLIC], inside=["169.254.169.254"])
    async with Fetcher(PublicOnlyTransport(httpx2.MockTransport(answer), resolve)) as client:
        with pytest.raises(UnsafeUrl, match="not on the public internet"):
            await client.get("https://blog.example/feed", {})


async def test_a_token_is_not_sent_on_to_another_site() -> None:
    def answer(request: httpx2.Request) -> httpx2.Response:
        if request.url.host == "api.example":
            return httpx2.Response(302, headers={"Location": "https://other.example/"})
        assert "Authorization" not in request.headers
        return httpx2.Response(200)

    async with fetcher(answer) as client:
        assert await client.get("https://api.example/", {}, headers={"Authorization": "Bearer x"})


async def test_the_saved_position_avoids_a_second_download() -> None:
    def answer(request: httpx2.Request) -> httpx2.Response:
        if request.headers.get("If-None-Match") == '"v1"':
            assert request.headers["If-Modified-Since"] == "Mon, 28 Dec 2026 04:00:00 GMT"
            return httpx2.Response(304)
        headers = {"ETag": '"v1"', "Last-Modified": "Mon, 28 Dec 2026 04:00:00 GMT"}
        return httpx2.Response(200, headers=headers, content=b"feed")

    async with fetcher(answer) as client:
        page = await client.get("https://blog.example/", {})
        assert page
        assert await client.get("https://blog.example/", page.position) is None


async def test_a_large_answer_is_cut_off_even_if_it_was_packed_small() -> None:
    packed = gzip.compress(bytes(fetch.MOST_BYTES + 1))
    assert len(packed) < 10_000

    async with fetcher(
        lambda _: httpx2.Response(200, headers={"Content-Encoding": "gzip"}, content=packed)
    ) as client:
        with pytest.raises(JobFailure, match="too large") as failure:
            await client.get("https://blog.example/", {})
    assert not failure.value.retry


async def test_a_site_that_sends_a_byte_at_a_time_runs_out_of_time(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(fetch, "MOST_SECONDS", 0.05)

    async def trickle() -> AsyncIterator[bytes]:
        while True:
            yield b"."
            await asyncio.sleep(0.01)

    async with fetcher(lambda _: httpx2.Response(200, content=trickle())) as client:
        with pytest.raises(JobFailure, match="too long") as failure:
            await client.get("https://blog.example/", {})
    assert failure.value.retry


@pytest.mark.parametrize(
    ("status", "headers", "retry", "wait"),
    [
        (404, {}, False, None),
        (401, {}, False, None),
        (403, {}, False, None),
        (500, {}, True, None),
        (503, {"Retry-After": "120"}, True, timedelta(minutes=2)),
        (429, {"Retry-After": "Fri, 01 Jan 2021 00:00:00 GMT"}, True, timedelta(0)),
        (429, {"Retry-After": "soon"}, True, None),
        (403, {"X-RateLimit-Remaining": "0", "X-RateLimit-Reset": "1"}, True, timedelta(0)),
        (429, {"RateLimit": '"api";r=0;t=55'}, True, timedelta(seconds=55)),
        (304, {}, False, None),  # It was not asked whether anything changed
    ],
)
async def test_a_failure_says_whether_to_try_again(
    status: int, headers: dict[str, str], retry: bool, wait: timedelta | None
) -> None:
    async with fetcher(lambda _: httpx2.Response(status, headers=headers)) as client:
        with pytest.raises(JobFailure) as failure:
            await client.get("https://blog.example/private-token", {})
    assert (failure.value.retry, failure.value.retry_after) == (retry, wait)
    assert str(failure.value) == f"The site answered with status {status}"


async def test_a_failure_never_names_the_address() -> None:
    def answer(request: httpx2.Request) -> httpx2.Response:
        raise httpx2.ConnectError(f"cannot reach {request.url}")

    async with fetcher(answer) as client:
        with pytest.raises(JobFailure) as failure:
            await client.get("https://blog.example/private-token", {})
    assert str(failure.value) == "The connection failed (ConnectError)"
    assert failure.value.__suppress_context__
