"""Operations: claims that a person checks by hand. No workspace can read them."""

from datetime import datetime
from typing import Any, Literal

from sqlalchemy import CheckConstraint, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from signalmind.db import Record, one_of

ClaimVerdict = Literal["supported", "not_supported", "unsure"]


class ClaimCheck(Record):
    """One claim of a random sample, and what a person found.

    The claim is a copy, because rewriting an event replaces its claims.
    """

    __tablename__ = "claim_check"
    __table_args__ = (
        one_of("verdict", ClaimVerdict),
        CheckConstraint("(verdict IS NULL) = (checked_at IS NULL)", name="checked"),
        UniqueConstraint("sample", "position"),
    )

    sample: Mapped[str]  # Where and when the sample was taken
    position: Mapped[int]
    event_title: Mapped[str]
    statement: Mapped[str]
    uncertainty: Mapped[str | None]
    # The quotes that should support it: quote, source, title and url
    quotes: Mapped[list[dict[str, Any]]] = mapped_column(JSONB)
    verdict: Mapped[ClaimVerdict | None] = mapped_column(Text)
    checked_at: Mapped[datetime | None]
