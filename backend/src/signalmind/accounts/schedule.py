from datetime import UTC, datetime, time, timedelta
from zoneinfo import ZoneInfo

from signalmind.accounts.tables import Profile


def next_brief_at(profile: Profile, after: datetime) -> datetime:
    """The first moment after `after` when this person's settings ask for a brief, in UTC.

    Work it out from the saved profile each time and store no schedule, so that a changed
    setting applies to the very next brief. An hour that the clocks skip moves to the hour
    after it, and an hour that happens twice counts the first time only.
    """
    zone = ZoneInfo(profile.time_zone)
    today = after.astimezone(zone).date()
    for days in range(9):  # A weekly brief whose hour has passed is 7 days away.
        date = today + timedelta(days=days)
        if profile.brief_frequency == "weekly" and date.isoweekday() != profile.brief_weekday:
            continue
        moment = datetime.combine(date, time(profile.brief_hour), zone).astimezone(UTC)
        if moment > after:
            return moment
    raise AssertionError("every week has a day that matches")
