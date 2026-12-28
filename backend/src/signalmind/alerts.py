"""Error alerts: each logged error, and each crash, becomes an email through Sentry.

To raise an alert, log at ERROR as usual. A handled problem that needs no person is a WARNING.

Alerts leave our systems, so they carry less than the logs do. An error's own message can
quote the data that caused it, such as a database row, so only its type and the lines of
code are sent. The full message is in the service's log at the same time.
"""

import logging
from datetime import UTC, datetime

import sentry_sdk
from sentry_sdk.integrations.atexit import AtexitIntegration
from sentry_sdk.integrations.dedupe import DedupeIntegration
from sentry_sdk.integrations.excepthook import ExcepthookIntegration
from sentry_sdk.integrations.logging import LoggingIntegration
from sentry_sdk.types import Event, Hint

from signalmind.settings import Settings


def configure_alerts(settings: Settings) -> None:
    """Does nothing without a SENTRY_DSN, which is the case on your machine and in tests."""
    if settings.sentry_dsn is None:
        return
    sentry_sdk.init(
        dsn=settings.sentry_dsn.get_secret_value(),
        environment=settings.environment,
        release=settings.render_git_commit,
        before_send=remove_private_text,
        # Only what is listed here. The defaults also record requests, queries and outgoing
        # calls, and add a header to every outgoing call.
        default_integrations=False,
        auto_enabling_integrations=False,
        integrations=[
            LoggingIntegration(level=None, event_level=logging.ERROR, breadcrumb_level=None),
            ExcepthookIntegration(),
            DedupeIntegration(),
            AtexitIntegration(),
        ],
        data_collection={"stack_frame_variables": False, "user_info": False},
    )


def remove_private_text(event: Event, _hint: Hint) -> Event:
    exceptions = event.get("exception", {}).get("values", [])
    for exception in exceptions:
        exception["value"] = "(see the service's log)"
    if exceptions or not event.get("logger", "").startswith("signalmind"):
        # Another library's log message can hold data: the job queue's has the job's arguments.
        event.pop("extra", None)
        event.pop("logentry", None)
    # Sentry emails about a problem when it is new. With the day in its name, one that goes on
    # or comes back is new again tomorrow, and not more often.
    event["fingerprint"] = ["{{ default }}", f"{datetime.now(UTC):%Y-%m-%d}"]
    return event
