"""Only an invited person with a genuine token gets in."""

import json
import re
import time
from typing import Any

import jwt
import psycopg
import pytest
from cryptography.hazmat.primitives.asymmetric import ec
from pydantic import PostgresDsn
from sqlalchemy.ext.asyncio import AsyncEngine

from signalmind.accounts import invite, remove_invite
from signalmind.accounts.auth import BadToken, KeysUnavailable, TokenVerifier
from signalmind.db import system_session

from .signed_in import ISSUER, SignInService, Site

AN_ID = "7f3f1c1e-0000-4000-8000-000000000000"
# These two are only for the reviewer, as tests/test_review.py and test_quality_pages.py check.
REVIEW_ROUTES = [
    ("GET", "/reviews"),
    ("PUT", f"/reviews/{AN_ID}/{AN_ID}"),
    ("PUT", f"/reviews/{AN_ID}/{AN_ID}/items/{AN_ID}"),
    ("DELETE", f"/reviews/{AN_ID}/{AN_ID}/items/{AN_ID}"),
]
QUALITY_ROUTES = [
    ("GET", "/quality/weeks"),
    ("GET", "/quality/claims"),
    ("POST", "/quality/claims"),
    ("PUT", f"/quality/claims/{AN_ID}"),
]
ROUTES = [
    ("GET", "/account"),
    ("PATCH", "/account"),
    ("PUT", "/account/emails"),
    ("POST", "/account/finish-onboarding"),
    ("GET", "/account/export"),
    ("DELETE", "/account"),
    ("PUT", "/visits/today"),
    ("GET", "/account/sources"),
    ("POST", "/account/sources"),
    ("PUT", "/account/sources/7f3f1c1e-0000-4000-8000-000000000000"),
    ("DELETE", "/account/sources/7f3f1c1e-0000-4000-8000-000000000000"),
    ("GET", "/projects"),
    ("POST", "/projects"),
    ("GET", "/projects/7f3f1c1e-0000-4000-8000-000000000000"),
    ("PUT", "/projects/7f3f1c1e-0000-4000-8000-000000000000"),
    ("DELETE", "/projects/7f3f1c1e-0000-4000-8000-000000000000"),
    *REVIEW_ROUTES,
    *QUALITY_ROUTES,
    ("GET", "/projects/7f3f1c1e-0000-4000-8000-000000000000/matches"),
    ("GET", "/briefs"),
    ("GET", "/briefs/latest"),
    ("GET", "/briefs/7f3f1c1e-0000-4000-8000-000000000000"),
    ("GET", "/events"),
    ("GET", "/events/filters"),
    ("GET", "/events/7f3f1c1e-0000-4000-8000-000000000000"),
    ("POST", "/events/7f3f1c1e-0000-4000-8000-000000000000/opened"),
    ("PUT", "/events/7f3f1c1e-0000-4000-8000-000000000000/rating"),
    ("DELETE", "/events/7f3f1c1e-0000-4000-8000-000000000000/rating"),
    ("PUT", "/events/7f3f1c1e-0000-4000-8000-000000000000/saved"),
    ("DELETE", "/events/7f3f1c1e-0000-4000-8000-000000000000/saved"),
    ("PUT", "/recommendations/7f3f1c1e-0000-4000-8000-000000000000/status"),
    ("GET", "/links"),
    ("POST", "/links"),
    ("DELETE", "/links/7f3f1c1e-0000-4000-8000-000000000000"),
]
OPEN = {
    # Pages that say nothing about anyone
    ("GET", "/health"),
    ("GET", "/health/live"),
    ("GET", "/topics"),
    # Links in emails, which carry their own proof, and Resend's signed reports. They are
    # tested in tests/test_email_links.py and tests/test_receipts.py.
    ("POST", "/email/item"),
    ("POST", "/email/rate"),
    ("POST", "/email/switch"),
    ("POST", "/email/unsubscribe"),
    ("GET", "/email/unsubscribe"),
    ("POST", "/email/reports"),
}


def test_every_route_needs_a_signed_in_person(site: Site) -> None:
    paths = site.client.get("/openapi.json").json()["paths"]
    documented = {(method.upper(), path) for path, item in paths.items() for method in item}
    tested = {
        (method, path.replace("7f3f1c1e-0000-4000-8000-000000000000", "ID"))
        for method, path in ROUTES
    }
    plain = {(method, re.sub(r"\{\w+\}", "ID", path)) for method, path in documented - OPEN}
    assert plain == tested, "add the new route to ROUTES, or to OPEN if it is public"
    for method, path in ROUTES:
        assert site.client.request(method, path).status_code == 401, path


async def test_an_invited_person_gets_in_whatever_the_case(site: Site) -> None:
    await site.invite("  Asha@Example.com ")
    account = site.person("ASHA@example.com").ok("GET", "/account")
    assert (account["email"], account["onboarded"]) == ("asha@example.com", False)


async def test_an_uninvited_person_is_refused_everywhere(site: Site, engine: AsyncEngine) -> None:
    stranger = site.person("stranger@example.com")
    for method, path in ROUTES:
        response = stranger.call(method, path)
        assert response.status_code == 403, path
        assert "invite list" in response.json()["detail"]
    # Not even an empty workspace is left behind.
    with psycopg.connect(str(site.settings.database_url)) as connection:
        assert connection.execute("SELECT count(*) FROM signalmind.workspace").fetchone() == (0,)


async def test_removing_an_invite_shuts_someone_out_at_once(
    site: Site, engine: AsyncEngine
) -> None:
    asha = await site.invited("asha@example.com")
    asha.ok("GET", "/account")
    async with system_session(engine) as session:
        assert await remove_invite(session, "asha@example.com")
        assert not await remove_invite(session, "asha@example.com")
    assert asha.call("GET", "/account").status_code == 403


@pytest.mark.parametrize(
    "changes",
    [
        {"exp": int(time.time()) - 60},
        {"exp": None},
        {"iss": "https://other.example.com/auth/v1"},
        {"aud": "anon"},
        {"sub": "not-an-id"},
        {"email": None},
        {"email": ""},
        # A password shows nothing about who reads the mailbox.
        {"amr": [{"method": "password"}]},
        {"amr": None},
        {"amr": "otp"},
    ],
)
async def test_a_token_that_does_not_prove_the_address_is_refused(
    changes: dict[str, Any],
) -> None:
    service = SignInService()
    with pytest.raises(BadToken):
        await service.verifier().verify(service.token("asha@example.com", **changes))


async def test_a_forged_token_is_refused() -> None:
    service = SignInService()
    claims = service.claims("asha@example.com")
    header = {"kid": service.key_id}
    forged = [
        "",
        "not.a.token",
        jwt.encode(claims, ec.generate_private_key(ec.SECP256R1()), "ES256", headers=header),
        jwt.encode(claims, "", "none", headers=header),
        # Signed with a shared secret, naming the public key
        jwt.encode(claims, "s" * 64, "HS256", headers=header),
        jwt.encode(claims, service.private_key, "ES256"),
        jwt.encode(claims, service.private_key, "ES256", headers={"kid": "invented"}),
    ]
    verifier = service.verifier()
    assert (await verifier.verify(service.token("asha@example.com"))).email == "asha@example.com"
    for token in forged:
        with pytest.raises(BadToken):
            await verifier.verify(token)
    assert service.fetches == 1, "invented key IDs must not each cause a request"


async def test_a_new_signing_key_is_picked_up(monkeypatch: pytest.MonkeyPatch) -> None:
    service = SignInService()
    verifier = service.verifier()
    old = service.token("asha@example.com")
    await verifier.verify(old)

    service.private_key, service.key_id = ec.generate_private_key(ec.SECP256R1()), "key-2"
    monkeypatch.setattr("signalmind.accounts.auth.RETRY_KEYS_SECONDS", -1)
    await verifier.verify(service.token("asha@example.com"))
    with pytest.raises(BadToken):
        await verifier.verify(old)


async def test_an_unreachable_sign_in_service_is_not_the_callers_fault(site: Site) -> None:
    def fail() -> jwt.PyJWKSet:
        raise jwt.PyJWKClientConnectionError("down")

    token = site.service.token("asha@example.com")
    with pytest.raises(KeysUnavailable):
        await TokenVerifier(ISSUER, fail).verify(token)

    app: Any = site.client.app
    app.state.token_verifier = TokenVerifier(ISSUER, fail)
    # 401 would make the web app sign people out.
    assert site.person("asha@example.com").call("GET", "/account").status_code == 503


async def test_supabase_refuses_to_create_an_uninvited_user(
    database: PostgresDsn, engine: AsyncEngine
) -> None:
    async with system_session(engine) as session:
        await invite(session, "asha@example.com")
    answers = {}
    with psycopg.connect(str(database)) as connection:
        for email in ("Asha@Example.com", "stranger@example.com", None):
            event = json.dumps({"user": {"email": email}})
            row = connection.execute("SELECT signalmind.refuse_uninvited(%s)", [event]).fetchone()
            assert row
            answers[email] = row[0]
    assert answers["Asha@Example.com"] == {}
    assert answers["stranger@example.com"]["error"]["http_code"] == 403
    assert answers[None]["error"]["http_code"] == 403
