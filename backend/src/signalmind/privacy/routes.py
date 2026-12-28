"""Export and deletion from the Settings page."""

from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, HTTPException, Response
from pydantic import BaseModel, ConfigDict, Field

from signalmind.accounts import Database, SignedIn
from signalmind.privacy.export import export_account
from signalmind.privacy.leaving import delete_account

router = APIRouter(prefix="/account", tags=["account"])


@router.get("/export")
async def export(engine: Database, user: SignedIn, response: Response) -> dict[str, Any]:
    name = f"signalmind-{datetime.now(UTC):%Y-%m-%d}.json"
    response.headers["Content-Disposition"] = f'attachment; filename="{name}"'
    return await export_account(engine, user.workspace_id)


class Leaving(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # Typed by the person, so that one stray press cannot delete everything.
    email: str = Field(max_length=320)


@router.delete("", status_code=204)
async def leave(confirmed: Leaving, engine: Database, user: SignedIn) -> None:
    """Delete everything about this person. It cannot be undone."""
    if confirmed.email.strip().lower() != user.email:
        raise HTTPException(422, "That is not the address of this account.")
    if user.is_reviewer:
        # Every brief waits for this person. Without them none would go out.
        raise HTTPException(
            409, "You review everyone's briefs. Name another reviewer first, then delete this."
        )
    await delete_account(engine, user.user_id)
