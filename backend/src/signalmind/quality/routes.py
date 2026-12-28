"""What the reviewer sees: the weekly numbers, and claims to check."""

from datetime import UTC, datetime
from uuid import UUID

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from signalmind.accounts import Database, Reviewer
from signalmind.quality.claims import Sample, add_sample, check_claim, draw_claims, latest_sample
from signalmind.quality.tables import ClaimVerdict
from signalmind.quality.week import Report, weekly_report

router = APIRouter(prefix="/quality", tags=["quality"])


class Checked(BaseModel):
    verdict: ClaimVerdict


@router.get("/weeks")
async def read_weeks(engine: Database, _: Reviewer) -> Report:
    return await weekly_report(engine, datetime.now(UTC))


@router.get("/claims")
async def read_claims(engine: Database, _: Reviewer) -> Sample | None:
    """The newest sample, or nothing if none was taken yet."""
    return await latest_sample(engine)


@router.post("/claims", status_code=201)
async def sample_claims(engine: Database, _: Reviewer) -> Sample | None:
    """Take a new random sample from the events that readers can see now."""
    claims = await draw_claims(engine)
    if not claims:
        raise HTTPException(409, "There are no claims to check yet.")
    await add_sample(engine, f"Live events, {datetime.now(UTC):%-d %B %Y %H:%M:%S} UTC", claims)
    return await latest_sample(engine)


@router.put("/claims/{claim_id}", status_code=204)
async def save_check(claim_id: UUID, checked: Checked, engine: Database, _: Reviewer) -> None:
    if not await check_claim(engine, claim_id, checked.verdict):
        raise HTTPException(404, "This claim is not here any more.")
