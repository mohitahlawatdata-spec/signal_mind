from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from signalmind.accounts.tables import Profile


def brief_time_on(profile: Profile, day: date) -> datetime | None:
    """When this person's settings ask for that day's brief, in UTC, or None if they do not.

    An hour that the clocks skip moves to the hour after it, and an hour that happens twice
    counts the first time only.
    """
    if profile.brief_frequency == "weekly" and day.isoweekday() != profile.brief_weekday:
        return None
    zone = ZoneInfo(profile.time_zone)
    return datetime.combine(day, time(profile.brief_hour), zone).astimezone(UTC)


def next_brief(profile: Profile, after: datetime) -> tuple[date, datetime]:
    """The day of the next brief after `after`, in this person's time zone, and its moment in UTC.

    Work it out from the saved profile each time and store no schedule, so that a changed
    setting applies to the very next brief.
    """
    today = after.astimezone(ZoneInfo(profile.time_zone)).date()
    for days in range(9):  # A weekly brief whose hour has passed is 7 days away.
        day = today + timedelta(days=days)
        moment = brief_time_on(profile, day)
        if moment and moment > after:
            return day, moment
    raise AssertionError("every week has a day that matches")


def next_brief_at(profile: Profile, after: datetime) -> datetime:
    """The first moment after `after` when this person's settings ask for a brief, in UTC."""
    return next_brief(profile, after)[1]
