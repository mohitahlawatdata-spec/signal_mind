"""The emails themselves, in HTML and plain text.

Titles and summaries come from outside, so everything is escaped, and an address that is not a
web address does not become a link.
"""

from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date, datetime
from html import escape
from urllib.parse import urlsplit
from uuid import UUID
from zoneinfo import ZoneInfo

from signalmind.delivery.content import BriefContent, ContentItem
from signalmind.delivery.links import LinkKey

PRODUCT = "SignalMind"

_INK, _QUIET, _LINE, _ACTION = "#14201b", "#53625a", "#d3dcd7", "#0c5a44"
_FONT = "font-family:Helvetica,Arial,sans-serif"


@dataclass(frozen=True)
class Message:
    to: str
    subject: str
    html: str
    text: str
    headers: dict[str, str] = field(default_factory=dict)
    # Come back with every event about this email
    tags: dict[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class Links:
    """Where the links of one email lead.

    In a web page's address the key comes after the `#`, which browsers never send to a server.
    """

    web: str
    api: str
    key: LinkKey

    def rate(self, item_id: UUID, rating: str) -> str:
        return f"{self.web}/email/rate/#key={self.key}&item={item_id}&rating={rating}"

    @property
    def unsubscribe(self) -> str:
        return f"{self.web}/email/unsubscribe/#key={self.key}"

    @property
    def one_click(self) -> str:
        """For the button that mail apps show themselves. They post to it, as in RFC 8058."""
        return f"{self.api}/email/unsubscribe?key={self.key}"


def brief_message(to: str, content: BriefContent, links: Links) -> Message:
    first = (content.ranked or content.videos)[0]
    more = len(content.items) - 1
    subject = f"{_one_line(first.title)}{f' and {more} more' if more else ''}"
    return Message(
        to=to,
        subject=subject,
        html=_brief_html(content, links),
        text=_brief_text(content, links),
        headers={
            "List-Unsubscribe": f"<{links.one_click}>",
            "List-Unsubscribe-Post": "List-Unsubscribe=One-Click",
        },
        tags={
            "workspace": str(links.key.workspace_id),
            "delivery": str(links.key.delivery_id),
        },
    )


def day_name(day: date) -> str:
    return f"{day:%A} {day.day} {day:%B}"


def _one_line(value: str) -> str:
    return " ".join(value.split())


def _is_web(url: str) -> bool:
    try:
        return urlsplit(url).scheme in ("http", "https")
    except ValueError:
        return False


def _notes(item: ContentItem) -> list[tuple[str, str]]:
    """The labelled lines under an item's summary."""
    notes = [("Why you", item.reason)]
    if match := item.match:
        affected = f"{match.project} ({match.component})" if match.component else match.project
        notes += [
            (f"For {affected}", match.likely_impact),
            ("Not certain", match.uncertainty),
        ]
    notes += [("Next step", item.next_step), ("Evidence", item.evidence_limits)]
    return [(label, value) for label, value in notes if value]


# YouTube's API terms ask for these wherever its videos are listed.
_YOUTUBE_LINKS = (
    ("YouTube's terms", "https://www.youtube.com/t/terms"),
    ("Google's privacy policy", "https://policies.google.com/privacy"),
)
_WHY_THIS_EMAIL = f"You get this because you set up a brief at {PRODUCT}."


def _brief_text(content: BriefContent, links: Links) -> str:
    parts = [f"{PRODUCT}\n{day_name(content.brief_date)}"]
    for number, item in enumerate(content.ranked, start=1):
        lines = [f"{number}. {_one_line(item.title)}", "", item.summary or ""]
        for label, value in _notes(item):
            lines += ["", f"{label}: {value}"]
        if item.sources:
            lines += ["", "Sources:"]
            lines += [f"- {_one_line(s.title)} ({s.attribution}): {s.url}" for s in item.sources]
        lines += [
            "",
            f"Relevant: {links.rate(item.id, 'relevant')}",
            f"Not relevant: {links.rate(item.id, 'not_relevant')}",
        ]
        parts.append("\n".join(lines))
    if content.videos:
        parts.append(
            "\n".join(
                ["New videos on YouTube", ""]
                + [
                    f"- {_one_line(item.title)} ({s.attribution}): {s.url}"
                    for item in content.videos
                    for s in item.sources
                ]
                + ["", *(f"{label}: {url}" for label, url in _YOUTUBE_LINKS)]
            )
        )
    parts.append(
        f"--\n{_WHY_THIS_EMAIL}\nChange the time or topics: {links.web}/settings/\n"
        f"Unsubscribe: {links.unsubscribe}\nPrivacy: {links.web}/privacy/"
    )
    return "\n\n\n".join(parts) + "\n"


def _anchor(url: str, label: str, style: str = "") -> str:
    if not _is_web(url):
        return escape(label)
    return f'<a href="{escape(url)}" style="color:{_ACTION};{style}">{escape(label)}</a>'


def _paragraph(inner: str, style: str = "") -> str:
    return f'<p style="margin:0 0 12px;{style}">{inner}</p>'


def _rate_button(url: str, label: str) -> str:
    return _anchor(
        url,
        label,
        f"display:inline-block;margin:0 8px 8px 0;padding:10px 16px;border:1px solid {_ACTION};"
        "border-radius:6px;text-decoration:none;font-weight:bold",
    )


def _item_html(item: ContentItem, links: Links) -> str:
    title = escape(_one_line(item.title))
    parts = [
        f'<h2 style="margin:0 0 12px;font-size:20px;line-height:1.3">{title}</h2>',
        _paragraph(escape(item.summary or "")),
    ]
    parts += [
        _paragraph(f"<strong>{escape(label)}:</strong> {escape(value)}")
        for label, value in _notes(item)
    ]
    if item.sources:
        sources = "<br>".join(
            f"{_anchor(s.url, _one_line(s.title))}, {escape(s.attribution)}" for s in item.sources
        )
        parts.append(_paragraph(f"<strong>Sources</strong><br>{sources}", "font-size:14px"))
    parts.append(
        '<p style="margin:16px 0 0">'
        + _rate_button(links.rate(item.id, "relevant"), "Relevant")
        + _rate_button(links.rate(item.id, "not_relevant"), "Not relevant")
        + "</p>"
    )
    return "".join(parts)


def _brief_html(content: BriefContent, links: Links) -> str:
    sections = [_item_html(item, links) for item in content.ranked]
    if content.videos:
        videos = "<br>".join(
            f"{_anchor(s.url, _one_line(item.title))}, {escape(s.attribution)}"
            for item in content.videos
            for s in item.sources
        )
        terms = " · ".join(_anchor(url, label) for label, url in _YOUTUBE_LINKS)
        sections.append(
            '<h2 style="margin:0 0 12px;font-size:16px">New videos on YouTube</h2>'
            f"{_paragraph(videos)}{_paragraph(terms, 'font-size:14px')}"
        )
    footer = (
        f"{_WHY_THIS_EMAIL}<br>"
        f"{_anchor(f'{links.web}/settings/', 'Change the time or topics')} · "
        f"{_anchor(links.unsubscribe, 'Unsubscribe')} · "
        f"{_anchor(f'{links.web}/privacy/', 'Privacy')}"
    )
    return _page(day_name(content.brief_date), sections, footer)


def _page(heading: str, sections: Sequence[str], footer: str) -> str:
    divided = "".join(
        f'<div style="padding:24px 0;border-top:1px solid {_LINE}">{section}</div>'
        for section in sections
    )
    return (
        '<!doctype html><html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width">'
        f"<title>{PRODUCT}</title></head>"
        f'<body style="margin:0;padding:24px 12px;background:#f3f6f4;color:{_INK};'
        f'font-size:16px;line-height:1.5;{_FONT}">'
        '<div style="max-width:600px;margin:0 auto;padding:24px;background:#ffffff;'
        'border-radius:8px;overflow-wrap:anywhere">'
        f'<p style="margin:0;font-weight:bold">{PRODUCT}</p>'
        f'<p style="margin:0 0 24px;color:{_QUIET}">{escape(heading)}</p>'
        f"{divided}"
        f'<p style="margin:0;padding-top:24px;border-top:1px solid {_LINE};color:{_QUIET};'
        f'font-size:14px">{footer}</p>'
        "</div></body></html>"
    )


@dataclass(frozen=True)
class Held:
    """A brief that the reviewer should hear about."""

    brief_id: UUID
    reader: str
    send_at: datetime
    missed: bool


def reviewer_message(to: str, briefs: Sequence[Held], time_zone: str, web: str) -> Message:
    """Says which briefs wait or were missed, and nothing of what they contain."""
    zone = ZoneInfo(time_zone)

    def row(brief: Held) -> str:
        at = brief.send_at.astimezone(zone)
        return f"{brief.reader}: {day_name(at.date())}, {at:%H:%M}"

    waiting = sorted((b for b in briefs if not b.missed), key=lambda b: (b.send_at, b.reader))
    missed = sorted((b for b in briefs if b.missed), key=lambda b: (b.send_at, b.reader))
    subjects, blocks = [], []
    if missed:
        subjects.append(f"{_count(len(missed))} not sent")
        blocks.append(
            (
                "Not sent, because they were not ready and approved in time:",
                [row(brief) for brief in missed],
            )
        )
    if waiting:
        subjects.append(f"{_count(len(waiting))} to review")
        blocks.append(
            ("Waiting for your approval. Each is sent only if you approve it by:",
             [row(brief) for brief in waiting])
        )  # fmt: skip
    url = f"{web}/review/"
    zone_note = f"Times are in {time_zone}."
    text = "\n\n".join(
        [f"{lead}\n" + "\n".join(f"- {line}" for line in rows) for lead, rows in blocks]
        + [zone_note, f"Review: {url}"]
    )
    sections = [
        _paragraph(escape(lead)) + _paragraph("<br>".join(escape(line) for line in rows))
        for lead, rows in blocks
    ]
    sections.append(_rate_button(url, "Open the review page"))
    return Message(
        to=to,
        subject=" and ".join(subjects),
        html=_page("Briefs to review", sections, escape(zone_note)),
        text=text + "\n",
    )


def _count(number: int) -> str:
    return f"{number} brief{'' if number == 1 else 's'}"
