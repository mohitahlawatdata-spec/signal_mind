"""Checks of the whole product that raise an alert before a reader notices.

Once an hour `check` looks at failed jobs, model spending, and bounced and complained-about emails.
Each problem is one ERROR line, which `alerts.py` turns into an email, at most one a day for each.
`docs/alerts.md` says what to do about each. The queue's delay is in the health report instead,
because a worker that is stuck cannot report that it is stuck.
"""

from signalmind.alarms.checks import Alarm, find_alarms

__all__ = ["Alarm", "find_alarms"]
