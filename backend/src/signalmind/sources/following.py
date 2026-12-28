"""Which sources somebody follows. Who follows them stays private to each workspace."""

from uuid import UUID

from sqlalchemy import func, select

from signalmind.db import APP_SCHEMA, SystemSession

_functions = getattr(func, APP_SCHEMA)


async def followed_source_ids(session: SystemSession) -> set[UUID]:
    return set((await session.execute(select(_functions.followed_source_ids()))).scalars())


async def delete_unfollowed_sources(session: SystemSession) -> int:
    """Forget what users added and nobody follows: channels, and sources without a policy.

    An address that someone typed can be private, and each channel costs a part of YouTube's daily
    quota. A channel goes once its videos have expired.
    """
    deleted: int = (
        await session.execute(select(_functions.delete_unfollowed_sources()))
    ).scalar_one()
    return deleted
