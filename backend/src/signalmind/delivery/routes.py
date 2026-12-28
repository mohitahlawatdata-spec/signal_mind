"""The review page's calls, and the links in emails, which work without signing in."""

from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import RedirectResponse
from pydantic import AfterValidator, BaseModel, ConfigDict, StringConstraints
from sqlalchemy import select

from signalmind.accounts import Database, EmailStatus, Reviewer, switch_emails
from signalmind.briefs import Brief, BriefItem, Feedback, Rating, rate_event
from signalmind.db import workspace_session
from signalmind.delivery import review
from signalmind.delivery.links import LinkKey
from signalmind.delivery.receipts import BadSignature, check_signature, record_report

review_router = APIRouter(prefix="/reviews", tags=["review"])
email_router = APIRouter(prefix="/email", tags=["email"])

MOST_REPORT_BYTES = 256 * 1024


@review_router.get("")
async def read_reviews(engine: Database, reviewer: Reviewer) -> list[review.HeldBrief]:
    return await review.list_held(engine)


class NewDecision(BaseModel):
    model_config = ConfigDict(extra="forbid")

    decision: review.Decision


@review_router.put("/{workspace_id}/{brief_id}", status_code=204)
async def decide(
    workspace_id: UUID, brief_id: UUID, new: NewDecision, engine: Database, reviewer: Reviewer
) -> None:
    try:
        async with workspace_session(engine, workspace_id) as session:
            await review.decide(session, brief_id, new.decision)
    except review.CannotReview as error:
        raise HTTPException(409, str(error)) from None


# PostgreSQL text cannot hold a NUL character.
Line = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=2000, pattern=r"^[^\x00]*$"),
]
OptionalLine = Annotated[
    Annotated[str, StringConstraints(strip_whitespace=True, max_length=2000, pattern=r"^[^\x00]*$")]
    | None,
    AfterValidator(lambda text: text or None),
]


class EditedItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: Line
    summary: Line
    reason: Line
    next_step: Line
    evidence_limits: OptionalLine = None
    likely_impact: OptionalLine = None
    uncertainty: OptionalLine = None


@review_router.put("/{workspace_id}/{brief_id}/items/{item_id}", status_code=204)
async def change_item(
    workspace_id: UUID,
    brief_id: UUID,
    item_id: UUID,
    edited: EditedItem,
    engine: Database,
    reviewer: Reviewer,
) -> None:
    try:
        async with workspace_session(engine, workspace_id) as session:
            change = review.ItemChange(**edited.model_dump())
            await review.change_item(session, brief_id, item_id, change)
    except review.CannotReview as error:
        raise HTTPException(409, str(error)) from None


@review_router.delete("/{workspace_id}/{brief_id}/items/{item_id}", status_code=204)
async def drop_item(
    workspace_id: UUID, brief_id: UUID, item_id: UUID, engine: Database, reviewer: Reviewer
) -> None:
    try:
        async with workspace_session(engine, workspace_id) as session:
            await review.drop_item(session, brief_id, item_id)
    except review.CannotReview as error:
        raise HTTPException(409, str(error)) from None


BAD_LINK = HTTPException(404, "This link does not work. Open it from the email again.")


def _parse(key: str) -> LinkKey:
    link = LinkKey.parse(key)
    if link is None:
        raise BAD_LINK
    return link


class ItemLink(BaseModel):
    model_config = ConfigDict(extra="forbid")

    key: str
    item_id: UUID


class ItemRating(ItemLink):
    rating: Literal["relevant", "not_relevant"]


class RatedItem(BaseModel):
    title: str
    rating: Rating | None


# These are POST requests even where they only read, because an address is often logged and
# the key must not be.
@email_router.post("/item")
async def read_item(link: ItemLink, engine: Database) -> RatedItem:
    """What a rating link is about, and how it is rated so far."""
    key = _parse(link.key)
    async with workspace_session(engine, key.workspace_id) as session:
        delivery = await key.open(session)
        item = await session.get(BriefItem, link.item_id) if delivery else None
        if delivery is None or item is None or item.brief_id != delivery.brief_id:
            raise BAD_LINK
        brief = await session.get_one(Brief, delivery.brief_id)
        rating = await session.scalar(
            select(Feedback.rating).where(
                Feedback.member_id == brief.member_id, Feedback.event_id == item.event_id
            )
        )
        return RatedItem(title=item.title, rating=rating)


@email_router.post("/rate", status_code=204)
async def rate(new: ItemRating, engine: Database) -> None:
    key = _parse(new.key)
    async with workspace_session(engine, key.workspace_id) as session:
        delivery = await key.open(session)
        item = await session.get(BriefItem, new.item_id) if delivery else None
        if delivery is None or item is None or item.brief_id != delivery.brief_id:
            raise BAD_LINK
        brief = await session.get_one(Brief, delivery.brief_id)
        if item.event_id is None or not await rate_event(
            session, brief.member_id, item.event_id, new.rating, "email", item.id
        ):
            raise BAD_LINK


class EmailLink(BaseModel):
    model_config = ConfigDict(extra="forbid")

    key: str
    on: bool


class EmailsNow(BaseModel):
    status: EmailStatus


async def _switch(engine: Database, key: LinkKey, *, on: bool) -> EmailStatus:
    async with workspace_session(engine, key.workspace_id) as session:
        delivery = await key.open(session)
        if delivery is None:
            raise BAD_LINK
        brief = await session.get_one(Brief, delivery.brief_id)
        return await switch_emails(session, brief.member_id, on=on)


@email_router.post("/switch")
async def switch(link: EmailLink, engine: Database) -> EmailsNow:
    """The unsubscribe page: stop the emails, or start them again after a change of mind."""
    return EmailsNow(status=await _switch(engine, _parse(link.key), on=link.on))


@email_router.post("/unsubscribe", status_code=204)
async def unsubscribe_from_mail_app(key: str, engine: Database) -> None:
    """The mail app's own unsubscribe button, as in RFC 8058."""
    await _switch(engine, _parse(key), on=False)


@email_router.get("/unsubscribe")
async def open_unsubscribe_page(key: str, request: Request) -> RedirectResponse:
    """For a mail app that opens the address instead. Opening a link must not change anything."""
    web = request.app.state.settings.web_origin
    return RedirectResponse(f"{web}/email/unsubscribe/#key={_parse(key)}", 303)


@email_router.post("/reports", status_code=204)
async def receive_report(request: Request, engine: Database) -> None:
    """Resend calls this when an email is delivered, bounces or is marked as spam."""
    secret = request.app.state.settings.resend_webhook_secret
    if secret is None:
        raise HTTPException(503, "RESEND_WEBHOOK_SECRET is not set.")
    body = bytearray()
    async for part in request.stream():
        body += part
        if len(body) > MOST_REPORT_BYTES:
            raise HTTPException(413, "This is too large for a report.")
    try:
        check_signature(secret.get_secret_value(), request.headers, bytes(body))
    except BadSignature:
        raise HTTPException(401, "The signature is not valid.") from None
    await record_report(engine, bytes(body))
