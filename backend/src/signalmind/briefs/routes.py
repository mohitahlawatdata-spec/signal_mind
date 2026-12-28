"""The brief pages: reading briefs and events, and saying what was useful."""

from datetime import date
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, ConfigDict

from signalmind.accounts import OwnWorkspace, SignedIn
from signalmind.briefs import feedback, matches, reading
from signalmind.briefs.tables import Rating

router = APIRouter(tags=["briefs"])

NO_BRIEF = "There is no such brief."
NOT_SHOWN = "This is not in any of your briefs."


@router.get("/briefs")
async def list_briefs(
    user: SignedIn, session: OwnWorkspace, before: date | None = None
) -> reading.PastBriefs:
    """Finished briefs, newest first. For the next page, pass the last date as `before`."""
    return await reading.list_past_briefs(session, user.member_id, before)


@router.get("/briefs/latest")
async def read_latest_brief(user: SignedIn, session: OwnWorkspace) -> reading.BriefPage | None:
    return await reading.read_latest_brief(session, user.member_id)


@router.get("/briefs/{brief_id}")
async def read_brief(brief_id: UUID, user: SignedIn, session: OwnWorkspace) -> reading.BriefPage:
    brief = await reading.read_brief(session, user.member_id, brief_id)
    if brief is None:
        raise HTTPException(404, NO_BRIEF)
    return brief


@router.get("/events")
async def search_events(
    user: SignedIn,
    session: OwnWorkspace,
    # PostgreSQL text cannot hold a NUL character.
    q: Annotated[str, Query(max_length=200, pattern=r"^[^\x00]*$")] = "",
    topic: Annotated[str | None, Query(max_length=60, pattern=r"^[^\x00]*$")] = None,
    source: UUID | None = None,
    project: UUID | None = None,
    since: date | None = None,
    until: date | None = None,
    saved: bool = False,
    page: Annotated[int, Query(ge=1, le=1000)] = 1,
) -> reading.SearchResults:
    """Search the events in this person's own briefs."""
    return await reading.search_events(
        session,
        user.member_id,
        words=q,
        topic=topic,
        source_id=source,
        project_id=project,
        since=since,
        until=until,
        saved=saved,
        page=page,
    )


@router.get("/events/filters")
async def read_filters(user: SignedIn, session: OwnWorkspace) -> reading.Filters:
    return await reading.read_filters(session, user.member_id)


@router.get("/events/{event_id}")
async def read_event(event_id: UUID, user: SignedIn, session: OwnWorkspace) -> reading.EventPage:
    event = await reading.read_event(session, user.member_id, event_id)
    if event is None:
        raise HTTPException(404, NOT_SHOWN)
    return event


@router.post("/events/{event_id}/opened", status_code=204)
async def open_event(event_id: UUID, user: SignedIn, session: OwnWorkspace) -> None:
    """Its new project matches become "seen"."""
    if not await matches.mark_opened(session, user.member_id, event_id):
        raise HTTPException(404, NOT_SHOWN)


@router.put("/visits/today", status_code=204)
async def visit(user: SignedIn, session: OwnWorkspace) -> None:
    """The web app calls this when someone opens a brief or an event."""
    await feedback.record_visit(session, user.member_id)


class RatingIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    rating: Rating
    brief_item_id: UUID | None = None


@router.put("/events/{event_id}/rating", status_code=204)
async def rate(event_id: UUID, new: RatingIn, user: SignedIn, session: OwnWorkspace) -> None:
    if not await feedback.rate_event(
        session, user.member_id, event_id, new.rating, "web", new.brief_item_id
    ):
        raise HTTPException(404, NOT_SHOWN)


@router.delete("/events/{event_id}/rating", status_code=204)
async def clear_rating(event_id: UUID, user: SignedIn, session: OwnWorkspace) -> None:
    await feedback.clear_rating(session, user.member_id, event_id)


@router.put("/events/{event_id}/saved", status_code=204)
async def save(event_id: UUID, user: SignedIn, session: OwnWorkspace) -> None:
    if not await feedback.save_event(session, user.member_id, event_id):
        raise HTTPException(404, NOT_SHOWN)


@router.delete("/events/{event_id}/saved", status_code=204)
async def unsave(event_id: UUID, user: SignedIn, session: OwnWorkspace) -> None:
    await feedback.unsave_event(session, user.member_id, event_id)


class StatusIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: matches.Decision


@router.put("/recommendations/{recommendation_id}/status", status_code=204)
async def set_status(
    recommendation_id: UUID, new: StatusIn, user: SignedIn, session: OwnWorkspace
) -> None:
    if not await matches.decide(session, user.member_id, recommendation_id, new.status):
        raise HTTPException(404, NOT_SHOWN)


@router.get("/projects/{project_id}/matches")
async def list_project_matches(
    project_id: UUID, user: SignedIn, session: OwnWorkspace
) -> list[reading.ProjectMatch]:
    found = await reading.list_project_matches(session, user.member_id, project_id)
    if found is None:
        raise HTTPException(404, "There is no such project.")
    return found
