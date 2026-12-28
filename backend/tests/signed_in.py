"""A stand-in for Supabase Auth: it signs tokens like the real ones, with keys of its own."""

import time
import uuid
from typing import Any

import jwt
from cryptography.hazmat.primitives.asymmetric import ec
from fastapi import FastAPI
from fastapi.testclient import TestClient
from httpx2 import Response

from signalmind.accounts import TokenVerifier, invite
from signalmind.db import create_engine, system_session
from signalmind.settings import Settings

ISSUER = "https://auth.example.com/auth/v1"


class SignInService:
    def __init__(self) -> None:
        self.private_key = ec.generate_private_key(ec.SECP256R1())
        self.key_id = "key-1"
        self.fetches = 0

    def published_keys(self) -> jwt.PyJWKSet:
        self.fetches += 1
        key = jwt.algorithms.ECAlgorithm.to_jwk(self.private_key.public_key(), as_dict=True)
        return jwt.PyJWKSet([key | {"kid": self.key_id, "alg": "ES256", "use": "sig"}])

    def claims(self, email: str) -> dict[str, Any]:
        now = int(time.time())
        return {
            "iss": ISSUER,
            "aud": "authenticated",
            "sub": str(uuid.uuid5(uuid.NAMESPACE_DNS, email.lower())),
            "email": email,
            "iat": now,
            "exp": now + 3600,
            "role": "authenticated",
            "amr": [{"method": "otp", "timestamp": now}],
        }

    def token(self, address: str, /, **changes: Any) -> str:
        claims = {k: v for k, v in (self.claims(address) | changes).items() if v is not None}
        return jwt.encode(claims, self.private_key, "ES256", headers={"kid": self.key_id})

    def verifier(self) -> TokenVerifier:
        return TokenVerifier(ISSUER, self.published_keys)


class Person:
    """Someone who signs in and calls the API."""

    def __init__(self, client: TestClient, token: str) -> None:
        self._client = client
        self._headers = {"Authorization": f"Bearer {token}"}

    def call(self, method: str, path: str, body: Any = None) -> Response:
        response: Response = self._client.request(method, path, headers=self._headers, json=body)
        return response

    def ok(self, method: str, path: str, body: Any = None) -> Any:
        response = self.call(method, path, body)
        assert response.is_success, response.text
        return response.json() if response.content else None


class Site:
    """The running API, its sign-in service and its invite list."""

    def __init__(self, app: FastAPI, client: TestClient, settings: Settings) -> None:
        self.service = SignInService()
        self.client = client
        self.settings = settings
        app.state.token_verifier = self.service.verifier()

    async def invite(self, email: str) -> None:
        engine = create_engine(self.settings.database_url)
        async with system_session(engine) as session:
            await invite(session, email)
        await engine.dispose()

    def person(self, email: str) -> Person:
        return Person(self.client, self.service.token(email))

    async def invited(self, email: str) -> Person:
        await self.invite(email)
        return self.person(email)
