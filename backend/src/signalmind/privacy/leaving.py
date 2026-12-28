"""Delete an account and everything about its person."""

import logging
from collections.abc import Sequence
from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import column, func, select
from sqlalchemy.ext.asyncio import AsyncEngine

from signalmind.db import APP_SCHEMA, system_session

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class Deleted:
    found: bool
    # The email service's IDs of recent emails, which it keeps for a while. See docs/privacy.md.
    email_ids: Sequence[str]


async def delete_account(engine: AsyncEngine, user_id: UUID) -> Deleted:
    """Safe to repeat. What must stay is only totals: spending without the workspace's ID."""
    async with system_session(engine) as session:
        answer = (
            getattr(func, APP_SCHEMA)
            .delete_account(user_id)
            .table_valued(column("had_account"), column("email_ids"))
        )
        found, email_ids = (await session.execute(select(answer))).one()
    # After a backup is restored, this line says whose account must be deleted again. The ID is
    # random and leads nowhere once the account has gone.
    logger.info(
        "account deleted", extra={"user_id": user_id, "found": found, "email_ids": email_ids}
    )
    return Deleted(found, email_ids)
