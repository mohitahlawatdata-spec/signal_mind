"""Export or delete someone's data when they ask us to.

python -m signalmind.privacy export someone@example.com > their-data.json
python -m signalmind.privacy delete someone@example.com
python -m signalmind.privacy delete-id 1b9d…        after a restore: the user ID from the logs
"""

import argparse
import asyncio
import json
import sys
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncEngine

from signalmind.accounts import Member, list_workspace_ids
from signalmind.db import create_engine, system_session, workspace_session
from signalmind.privacy import delete_account, export_account
from signalmind.settings import get_settings


async def _find(engine: AsyncEngine, email: str) -> tuple[UUID, UUID]:
    """The user's ID and their workspace's."""
    async with system_session(engine) as system:
        workspace_ids = await list_workspace_ids(system)
    for workspace_id in workspace_ids:
        async with workspace_session(engine, workspace_id) as session:
            user_id = await session.scalar(
                select(Member.user_id).where(Member.email == email.strip().lower())
            )
        if user_id:
            return user_id, workspace_id
    sys.exit(f"Nobody has signed in with {email}. An invite alone: signalmind.invite --remove")


async def _delete(engine: AsyncEngine, user_id: UUID) -> None:
    deleted = await delete_account(engine, user_id)
    sys.stdout.write("Deleted.\n" if deleted.found else "There was no such account.\n")
    if deleted.email_ids:
        sys.stdout.write("Emails that Resend may still hold, for docs/privacy.md:\n")
        sys.stdout.write("\n".join(deleted.email_ids) + "\n")


async def main(command: str, who: str) -> None:
    settings = get_settings()
    engine = create_engine(settings.database_url)
    try:
        if command == "delete-id":
            await _delete(engine, UUID(who))
            return
        user_id, workspace_id = await _find(engine, who)
        if command == "export":
            data = await export_account(engine, workspace_id)
            sys.stdout.write(json.dumps(data, default=str, indent=2, ensure_ascii=False) + "\n")
        elif who.strip().lower() == settings.reviewer_email:
            sys.exit("They review everyone's briefs. Change REVIEWER_EMAIL first.")
        elif (
            await asyncio.to_thread(input, f"Type {who} again to delete everything about them: ")
            != who
        ):
            sys.exit("Nothing was deleted.")
        else:
            await _delete(engine, user_id)
    finally:
        await engine.dispose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(prog="python -m signalmind.privacy")
    parser.add_argument("command", choices=["export", "delete", "delete-id"])
    parser.add_argument("who", metavar="email or ID")
    arguments = parser.parse_args()
    asyncio.run(main(arguments.command, arguments.who))
