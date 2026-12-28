"""When a brief is built, moved, held, missed and sent."""

import logging
from datetime import UTC, date, datetime, time, timedelta
from typing import Any

import pytest
from sqlalchemy import select, update

from signalmind.accounts import Member, Profile
from signalmind.briefs import Brief, BriefItem

from .delivering import REVIEWER, Post


def at(moment: str) -> datetime:
    return datetime.fromisoformat(moment).replace(tzinfo=UTC)


async def test_a_brief_is_built_ahead_and_sent_at_the_chosen_hour(unreviewed: Post) -> None:
    post = unreviewed
    post.now = at("2027-01-04T14:20")  # 19:50 in Kolkata, 12 hours and 10 minutes before 8:00
    asha = await post.reader("asha@example.com", time_zone="Asia/Kolkata", brief_hour=8)
    await post.tick()
    assert await post.briefs(asha) == []

    await post.later(minutes=10)
    [brief] = await post.briefs(asha)
    assert (brief.brief_date, brief.send_at, brief.status) == (
        date(2027, 1, 5),
        at("2027-01-05T02:30"),
        "ready",
    )
    await post.later(hours=11, minutes=59)
    assert post.resend.inbox == []
    await post.later(minutes=1)
    [email] = post.resend.inbox
    assert email["to"] == ["asha@example.com"]
    assert email["subject"] == "First story and 1 more"
    delivery = await post.delivery(asha)
    assert (delivery.status, delivery.provider_message_id) == ("sent", email["id"])
    assert delivery.sent_at == post.now

    for _ in range(3):
        await post.later(minutes=1)
    assert len(post.resend.requests) == 1


@pytest.mark.parametrize(
    ("time_zone", "hour", "start", "sent"),
    [
        # New York: 8:00 is 13:00 UTC in winter and 12:00 in summer. Clocks change on 14 March.
        ("America/New_York", 8, "2027-03-13T06:00", ["2027-03-13T13:00", "2027-03-14T12:00"]),
        # 2:00 does not exist that day, so it comes at 3:00.
        ("America/New_York", 2, "2027-03-13T00:00", ["2027-03-13T07:00", "2027-03-14T07:00"]),
        # 1:00 happens twice on 7 November, and the brief comes once.
        (
            "America/New_York",
            1,
            "2027-11-07T00:00",
            ["2027-11-07T05:00", "2027-11-08T06:00"],
        ),
    ],
)
async def test_clock_changes(
    unreviewed: Post, time_zone: str, hour: int, start: str, sent: list[str]
) -> None:
    post = unreviewed
    post.now = at(start)
    await post.reader("ben@example.com", time_zone=time_zone, brief_hour=hour)
    arrivals = []
    while post.now <= at(sent[-1]) + timedelta(hours=2):
        before = len(post.resend.inbox)
        await post.tick()
        arrivals += [post.now] * (len(post.resend.inbox) - before)
        post.now += timedelta(hours=1)
    assert arrivals == [at(moment) for moment in sent]


async def test_a_weekly_brief_comes_once_a_week(unreviewed: Post) -> None:
    post = unreviewed
    post.now = at("2027-01-05T00:00")  # A Tuesday
    await post.reader("w@example.com", brief_frequency="weekly", brief_weekday=3, brief_hour=8)
    arrivals = []
    while post.now < at("2027-01-14T00:00"):
        before = len(post.resend.inbox)
        await post.tick()
        arrivals += [post.now] * (len(post.resend.inbox) - before)
        post.now += timedelta(hours=8)
    assert arrivals == [at("2027-01-06T08:00"), at("2027-01-13T08:00")]


@pytest.mark.parametrize(
    ("change", "send_at"),
    [
        ({"brief_hour": 9}, "2027-01-05T09:00"),
        ({"brief_hour": 7}, "2027-01-05T07:00"),
        # Already past at the time of the change, so today's brief keeps its time.
        ({"brief_hour": 5}, "2027-01-05T08:00"),
        # No brief on that day any more
        ({"brief_frequency": "weekly", "brief_weekday": 5}, None),
    ],
)
async def test_a_changed_setting_moves_a_brief_that_is_built(
    post: Post, change: dict[str, Any], send_at: str | None
) -> None:
    post.now = at("2027-01-05T06:00")
    asha = await post.reader("asha@example.com", brief_hour=8)
    await post.tick()
    async with post.inside(asha) as session:
        await session.execute(update(Profile).values(**change))
    await post.tick()
    assert [brief.send_at for brief in await post.briefs(asha)] == (
        [at(send_at)] if send_at else []
    )


async def test_a_later_hour_after_todays_brief_does_not_bring_a_second(unreviewed: Post) -> None:
    post = unreviewed
    post.now = at("2027-01-05T06:00")
    asha = await post.reader("asha@example.com", brief_hour=8)
    await post.tick()
    await post.later(hours=2)
    async with post.inside(asha) as session:
        await session.execute(update(Profile).values(brief_hour=11))
    for _ in range(5):
        await post.later(hours=1)
    assert len(post.resend.inbox) == 1


async def test_review_holds_a_brief_until_it_is_approved(post: Post) -> None:
    post.now = at("2027-01-04T20:00")
    asha = await post.reader("asha@example.com", brief_hour=8)
    await post.tick()
    [brief] = await post.briefs(asha)
    assert brief.status == "in_review"
    await post.approve(asha)
    await post.later(hours=11, minutes=59)
    assert post.resend.to("asha@example.com") == []
    await post.later(minutes=1)
    assert len(post.resend.to("asha@example.com")) == 1


async def test_a_brief_nobody_approved_is_never_sent_and_raises_an_alert(
    post: Post, caplog: pytest.LogCaptureFixture
) -> None:
    post.now = at("2027-01-04T20:00")
    asha = await post.reader("asha@example.com", brief_hour=8)
    await post.tick()
    for _ in range(3):
        await post.later(hours=6)
    [brief] = await post.briefs(asha)
    assert brief.status == "expired"
    assert post.resend.to("asha@example.com") == []
    errors = [r.getMessage() for r in caplog.records if r.levelno == logging.ERROR]
    assert errors == ["briefs missed their time"]
    # The reviewer hears of it once as waiting and once as missed.
    subjects = [email["subject"] for email in post.resend.to(REVIEWER)]
    assert subjects == ["1 brief to review", "1 brief not sent"]

    # Approving it now changes nothing.
    async with post.inside(asha) as session:
        await session.execute(update(Brief).values(approved_at=post.now))
    await post.later(minutes=1)
    assert post.resend.to("asha@example.com") == []


async def test_review_also_catches_a_brief_that_was_ready_without_approval(post: Post) -> None:
    post.now = at("2027-01-05T06:00")
    asha = await post.reader("asha@example.com", brief_hour=8)
    await post.tick()
    # As if it had been built while review was off
    async with post.inside(asha) as session:
        await session.execute(update(Brief).values(status="ready"))
    await post.later(hours=2)
    assert [brief.status for brief in await post.briefs(asha)] == ["expired"]
    assert post.resend.to("asha@example.com") == []


async def test_the_reviewer_gets_one_email_about_all_waiting_briefs(post: Post) -> None:
    post.now = at("2027-01-04T21:00")
    await post.reader(REVIEWER, time_zone="Asia/Kolkata", brief_hour=23)
    await post.reader("asha@example.com", time_zone="Asia/Kolkata", brief_hour=8)
    await post.reader("ben@example.com", time_zone="Asia/Kolkata", brief_hour=9)
    for _ in range(3):
        await post.later(minutes=1)
    [email] = post.resend.to(REVIEWER)
    assert email["subject"] == "2 briefs to review"
    assert "asha@example.com: Tuesday 5 January, 08:00" in email["text"]
    assert "Asia/Kolkata" in email["text"]
    assert "http://localhost:3000/review/" in email["text"]
    assert "First story" not in email["text"] + email["html"]


async def test_a_quiet_day_sends_nothing(post: Post, caplog: pytest.LogCaptureFixture) -> None:
    post.titles = ()
    post.now = at("2027-01-05T06:00")
    asha = await post.reader("asha@example.com", brief_hour=8)
    await post.tick()
    await post.later(hours=2)
    assert [brief.status for brief in await post.briefs(asha)] == ["skipped"]
    assert post.resend.inbox == []
    assert not [r for r in caplog.records if r.levelno >= logging.ERROR]


async def test_a_failed_build_is_tried_again_without_a_second_brief(
    post: Post, monkeypatch: pytest.MonkeyPatch
) -> None:
    post.now = at("2027-01-05T06:00")
    asha = await post.reader("asha@example.com", brief_hour=8)

    async def fail(*_: Any, **__: Any) -> list[BriefItem]:
        raise ValueError

    with monkeypatch.context() as patch:
        patch.setattr("signalmind.delivery.tasks.compose_brief", fail)
        await post.tick()
        assert [brief.status for brief in await post.briefs(asha)] == ["draft"]
    await post.retry_now()
    assert [brief.status for brief in await post.briefs(asha)] == ["in_review"]
    async with post.inside(asha) as session:
        assert len((await session.scalars(select(BriefItem))).all()) == 2


@pytest.mark.parametrize("status", ["unsubscribed", "bounced", "complained"])
async def test_nothing_is_built_or_sent_once_emails_stopped(post: Post, status: str) -> None:
    post.now = at("2027-01-05T06:00")
    asha = await post.reader("asha@example.com", brief_hour=8)
    await post.tick()
    await post.approve(asha)
    async with post.inside(asha) as session:
        await session.execute(update(Member).values(email_status=status))
    await post.later(hours=2)
    await post.later(hours=22)
    assert [brief.status for brief in await post.briefs(asha)] == ["skipped"]
    assert post.resend.to("asha@example.com") == []


async def test_nothing_happens_before_onboarding_or_without_an_email_service(post: Post) -> None:
    post.now = at("2027-01-05T06:00")
    new = await post.reader("new@example.com", brief_hour=8, onboarded_at=None)
    await post.tick()
    assert await post.briefs(new) == []

    asha = await post.reader("asha@example.com", brief_hour=8)
    post.settings = post.settings.model_copy(update={"resend_api_key": None})
    await post.tick()
    assert await post.briefs(asha) == []


async def test_one_broken_workspace_does_not_stop_the_others(
    unreviewed: Post, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    post = unreviewed
    post.now = datetime.combine(date(2027, 1, 5), time(6), UTC)
    broken = await post.reader("broken@example.com", brief_hour=8)
    asha = await post.reader("asha@example.com", brief_hour=8)
    async with post.inside(broken) as session:
        await session.execute(update(Profile).values(time_zone="Nowhere/Land"))
    await post.tick()
    assert len(await post.briefs(asha)) == 1
    assert "briefs could not be planned" in caplog.text
