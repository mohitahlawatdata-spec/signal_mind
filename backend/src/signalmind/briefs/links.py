"""Links that a person adds by hand, for pages that no source covers. We never open them."""

import re
from typing import Annotated
from urllib.parse import urlsplit
from uuid import UUID

from fastapi import APIRouter, HTTPException
from pydantic import AfterValidator, BaseModel, ConfigDict, Field, StringConstraints
from sqlalchemy import delete, func, select

from signalmind.accounts import OwnWorkspace, SignedIn
from signalmind.briefs.tables import SavedItem

router = APIRouter(prefix="/links", tags=["links"])

MAX_LINKS = 500
NO_NUL = r"^[^\x00]*$"  # PostgreSQL text cannot hold a NUL character.


def _web_address(address: str) -> str:
    if "://" not in address:
        address = f"https://{address}"
    try:
        parts = urlsplit(address)
        parts.port  # noqa: B018 - reading it raises if it is not a number
    except ValueError:
        raise ValueError("this is not a web address") from None
    if (
        parts.scheme not in ("http", "https")
        or "." not in (parts.hostname or "")
        or re.search(r"[\s\x00-\x1f\x7f]", address)
    ):
        raise ValueError("this is not a web address")
    return address


class LinkIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    address: Annotated[
        str,
        StringConstraints(strip_whitespace=True, min_length=1, max_length=2000),
        AfterValidator(_web_address),
    ]
    title: Annotated[
        str,
        StringConstraints(strip_whitespace=True, min_length=1, max_length=300, pattern=NO_NUL),
    ]
    note: (
        Annotated[
            str,
            StringConstraints(strip_whitespace=True, max_length=2000, pattern=NO_NUL),
            AfterValidator(lambda text: text or None),
        ]
        | None
    ) = None


class LinkOut(BaseModel):
    id: UUID
    url: str = Field(serialization_alias="address")
    title: str
    note: str | None


@router.get("")
async def list_links(user: SignedIn, session: OwnWorkspace) -> list[LinkOut]:
    links = await session.scalars(
        select(SavedItem)
        .where(SavedItem.member_id == user.member_id, SavedItem.url.is_not(None))
        .order_by(SavedItem.created_at.desc(), SavedItem.id)
    )
    return [LinkOut.model_validate(link, from_attributes=True) for link in links]


@router.post("", status_code=201)
async def add_link(new: LinkIn, user: SignedIn, session: OwnWorkspace) -> LinkOut:
    count = await session.scalar(
        select(func.count())
        .select_from(SavedItem)
        .where(SavedItem.member_id == user.member_id, SavedItem.url.is_not(None))
    )
    if (count or 0) >= MAX_LINKS:
        raise HTTPException(409, f"You can keep {MAX_LINKS} links. Remove one first.")
    link = SavedItem(member_id=user.member_id, url=new.address, title=new.title, note=new.note)
    session.add(link)
    await session.flush()
    return LinkOut.model_validate(link, from_attributes=True)


@router.delete("/{link_id}", status_code=204)
async def remove_link(link_id: UUID, user: SignedIn, session: OwnWorkspace) -> None:
    await session.execute(
        delete(SavedItem).where(
            SavedItem.id == link_id,
            SavedItem.member_id == user.member_id,
            SavedItem.url.is_not(None),
        )
    )
