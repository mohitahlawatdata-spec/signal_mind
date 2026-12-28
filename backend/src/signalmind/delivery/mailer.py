"""Hands an email to whoever sends it: Resend, or a test inbox on your own machine."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from email.utils import parseaddr
from typing import Any, Protocol

import httpx2

from signalmind.delivery.message import Message
from signalmind.jobs import JobFailure
from signalmind.settings import Settings

RESEND_URL = "https://api.resend.com/emails"
# May work if tried again. Resend's quota errors are 429 too.
PASSING_STATUSES = {408, 425, 429}


class Mailer(Protocol):
    async def send(self, message: Message, key: str) -> str | None:
        """Send it, once for each key, and return the sender's ID for it if it gave one.

        Raises `JobFailure`. After one that may be retried, nobody knows whether the email
        went out, so the next try must have the same key and message.
        """


class ResendMailer:
    """Resend ignores a repeated key for 24 hours, which is what stops a second email."""

    def __init__(self, client: httpx2.AsyncClient, api_key: str, sender: str) -> None:
        self._client = client
        self._api_key = api_key
        self._sender = sender

    async def send(self, message: Message, key: str) -> str | None:
        answer = await _post(
            self._client,
            RESEND_URL,
            {
                "from": self._sender,
                "to": [message.to],
                "subject": message.subject,
                "html": message.html,
                "text": message.text,
                "headers": message.headers,
                "tags": [{"name": name, "value": value} for name, value in message.tags.items()],
            },
            {"Authorization": f"Bearer {self._api_key}", "Idempotency-Key": key},
        )
        found = _json(answer)
        if answer.is_success:
            return str(found["id"]) if "id" in found else None
        name = found.get("name")
        if name == "invalid_idempotent_request":
            # The key was used for a message that differs, because a new version of the app
            # changed the layout between two tries. So the first one was accepted.
            return None
        status = answer.status_code
        raise JobFailure(
            f"Resend answered with status {status}" + (f" ({name})" if name in KNOWN else ""),
            retry=status >= 500
            or status in PASSING_STATUSES
            or name == "concurrent_idempotent_requests",
        )


# Error names that go into our records. Anything else could be free text.
KNOWN = {
    "concurrent_idempotent_requests",
    "daily_quota_exceeded",
    "invalid_permission",
    "missing_api_key",
    "missing_required_field",
    "monthly_quota_exceeded",
    "rate_limit_exceeded",
    "restricted_api_key",
    "suspended_api_key",
    "validation_error",
}


class InboxMailer:
    """Mailpit, which shows every email on a web page and delivers none.

    It does not know about keys, so only Resend stops a second email after a crash.
    """

    def __init__(self, client: httpx2.AsyncClient, url: str, sender: str) -> None:
        self._client = client
        self._url = url
        self._name, self._address = parseaddr(sender)

    async def send(self, message: Message, key: str) -> str | None:
        answer = await _post(
            self._client,
            f"{self._url}/api/v1/send",
            {
                "From": {"Name": self._name, "Email": self._address},
                "To": [{"Email": message.to}],
                "Subject": message.subject,
                "HTML": message.html,
                "Text": message.text,
                "Headers": message.headers,
            },
            {},
        )
        if not answer.is_success:
            raise JobFailure(f"The test inbox answered with status {answer.status_code}")
        found = _json(answer).get("ID")
        return str(found) if found else None


async def _post(
    client: httpx2.AsyncClient, url: str, body: dict[str, Any], headers: dict[str, str]
) -> httpx2.Response:
    try:
        return await client.post(url, json=body, headers=headers)
    except httpx2.HTTPError as error:
        raise JobFailure(
            f"The email service could not be reached ({type(error).__name__})"
        ) from None


def _json(answer: httpx2.Response) -> dict[str, Any]:
    try:
        found = answer.json()
    except ValueError:
        return {}
    return found if isinstance(found, dict) else {}


def can_send(settings: Settings) -> bool:
    return bool(settings.email_inbox_url or settings.resend_api_key)


@asynccontextmanager
async def open_mailer(
    settings: Settings, transport: httpx2.AsyncBaseTransport | None = None
) -> AsyncIterator[Mailer]:
    """The test inbox if there is one, so that a machine with both never sends real email."""
    async with httpx2.AsyncClient(
        transport=transport, timeout=httpx2.Timeout(30, connect=5), trust_env=False
    ) as client:
        if settings.email_inbox_url:
            yield InboxMailer(client, settings.email_inbox_url, settings.email_from)
        elif settings.resend_api_key:
            key = settings.resend_api_key.get_secret_value()
            yield ResendMailer(client, key, settings.email_from)
        else:
            raise JobFailure("No email service is set up", retry=False)
