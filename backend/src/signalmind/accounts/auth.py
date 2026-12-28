"""Who is calling: checks the Supabase Auth token on every request.

A route that needs a signed-in person takes `user: SignedIn` or `session: OwnWorkspace`.
A route that reaches other people's briefs takes `reviewer: Reviewer`.
"""

import asyncio
import time
from collections.abc import AsyncIterator, Callable
from dataclasses import dataclass
from typing import Annotated, Any
from uuid import UUID

import jwt
from fastapi import Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncEngine

from signalmind.accounts.invites import is_invited
from signalmind.accounts.tables import Member
from signalmind.accounts.workspaces import ensure_personal_workspace
from signalmind.db import WorkspaceSession, system_session, workspace_session
from signalmind.settings import Settings

# Public-key algorithms only. With a shared secret, whoever can check a token can forge one.
ALGORITHMS = ["ES256", "RS256", "EdDSA"]
# Ways to sign in that prove the person reads that mailbox. A password proves nothing about it.
EMAIL_PROOFS = {"otp", "magiclink", "email/signup", "invite"}

KEEP_KEYS_SECONDS = 600
RETRY_KEYS_SECONDS = 10


class BadToken(Exception):
    """The token is missing, forged, expired or not from an emailed link or code."""


class KeysUnavailable(Exception):
    """The sign-in service did not give its public keys, so no token can be checked."""


@dataclass(frozen=True)
class Identity:
    user_id: UUID
    email: str


class TokenVerifier:
    """Checks tokens with the public keys that the sign-in service publishes."""

    def __init__(self, issuer: str, fetch_keys: Callable[[], jwt.PyJWKSet]) -> None:
        self._issuer = issuer
        self._fetch_keys = fetch_keys
        self._keys: dict[str, jwt.PyJWK] = {}
        self._fetched_at = self._tried_at = float("-inf")
        self._lock = asyncio.Lock()

    async def verify(self, token: str) -> Identity:
        try:
            key = await self._key(jwt.get_unverified_header(token).get("kid", ""))
            claims: dict[str, Any] = jwt.decode(
                token,
                key,
                algorithms=ALGORITHMS,
                audience="authenticated",
                issuer=self._issuer,
                leeway=10,
                options={"require": ["exp", "sub", "aud", "iss"]},
            )
            email = claims.get("email")
            proofs = {entry.get("method") for entry in claims.get("amr", [])}
            if not email or not isinstance(email, str) or not proofs & EMAIL_PROOFS:
                raise BadToken
            return Identity(user_id=UUID(claims["sub"]), email=email.strip().lower())
        except (jwt.PyJWTError, ValueError, TypeError, AttributeError) as error:
            raise BadToken from error

    async def _key(self, key_id: str) -> jwt.PyJWK:
        # Keys are fetched again after a while, so a withdrawn one stops working, and for an
        # unknown ID, since the service may have a new one. An unknown ID can also be
        # invented, so that happens at most once every few seconds.
        now = time.monotonic()
        if key_id not in self._keys or now - self._fetched_at > KEEP_KEYS_SECONDS:
            async with self._lock:
                if now - self._tried_at > RETRY_KEYS_SECONDS:
                    self._tried_at = now
                    try:
                        found = await asyncio.to_thread(self._fetch_keys)
                    except (jwt.PyJWTError, ValueError) as error:
                        if key_id not in self._keys:
                            raise KeysUnavailable from error
                    else:
                        self._keys = {key.key_id: key for key in found.keys if key.key_id}
                        self._fetched_at = now
        if not self._keys:
            raise KeysUnavailable
        if key_id not in self._keys:
            raise BadToken
        return self._keys[key_id]


def published_keys(url: str) -> Callable[[], jwt.PyJWKSet]:
    client = jwt.PyJWKClient(url, cache_jwk_set=False, timeout=5)
    return client.get_jwk_set


@dataclass(frozen=True)
class CurrentUser:
    """An invited person with a verified address, and their own workspace."""

    user_id: UUID
    email: str
    workspace_id: UUID
    member_id: UUID
    is_reviewer: bool


def database(request: Request) -> AsyncEngine:
    engine: AsyncEngine = request.app.state.engine
    return engine


Database = Annotated[AsyncEngine, Depends(database)]
_bearer = HTTPBearer(auto_error=False, description="A Supabase Auth access token")


async def _current_user(
    request: Request,
    engine: Database,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
) -> CurrentUser:
    verifier: TokenVerifier = request.app.state.token_verifier
    try:
        if credentials is None:
            raise BadToken
        identity = await verifier.verify(credentials.credentials)
    except BadToken:
        raise HTTPException(
            401, "Sign in to continue.", headers={"WWW-Authenticate": "Bearer"}
        ) from None
    except KeysUnavailable:
        raise HTTPException(503, "Sign-in is not available right now.") from None

    async with system_session(engine) as system:
        if not await is_invited(system, identity.email):
            raise HTTPException(403, "This address is not on the invite list.")
        workspace_id = await ensure_personal_workspace(system, identity.user_id, identity.email)
        # Deleting an account also removes the invite. If that happened just now, the line above
        # made a new workspace, and this error takes it back.
        if not await is_invited(system, identity.email):
            raise HTTPException(403, "This address is not on the invite list.")
    async with workspace_session(engine, workspace_id) as own:
        member_id = (
            await own.scalars(select(Member.id).where(Member.user_id == identity.user_id))
        ).one()
    # The address is proven by the token, so nobody becomes the reviewer by typing it in.
    settings: Settings = request.app.state.settings
    is_reviewer = identity.email == settings.reviewer_email
    return CurrentUser(identity.user_id, identity.email, workspace_id, member_id, is_reviewer)


SignedIn = Annotated[CurrentUser, Depends(_current_user)]


async def _reviewer(user: SignedIn) -> CurrentUser:
    if not user.is_reviewer:
        raise HTTPException(403, "Only the reviewer can open this.")
    return user


Reviewer = Annotated[CurrentUser, Depends(_reviewer)]


async def _own_workspace(engine: Database, user: SignedIn) -> AsyncIterator[WorkspaceSession]:
    async with workspace_session(engine, user.workspace_id) as session:
        yield session


# "function" commits before the answer is sent, so "saved" is never said too early.
OwnWorkspace = Annotated[WorkspaceSession, Depends(_own_workspace, scope="function")]
