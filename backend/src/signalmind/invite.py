"""Manage the invite list.

python -m signalmind.invite                       # list everyone
python -m signalmind.invite someone@example.com   # let someone in
python -m signalmind.invite --remove someone@example.com
"""

import argparse
import asyncio
import re
import sys

from signalmind.accounts import invite, list_invites, remove_invite
from signalmind.db import create_engine, system_session
from signalmind.settings import get_settings


async def main(emails: list[str], *, remove: bool) -> None:
    for email in emails:
        if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
            sys.exit(f"Not an email address: {email}")
    engine = create_engine(get_settings().database_url)
    try:
        async with system_session(engine) as session:
            for email in emails:
                if not remove:
                    await invite(session, email)
                elif not await remove_invite(session, email):
                    sys.exit(f"Not on the invite list: {email}")
            invited = await list_invites(session)
    finally:
        await engine.dispose()
    sys.stdout.write(
        "\n".join(["Invited:", *invited]) + "\n" if invited else "Nobody is invited.\n"
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(prog="python -m signalmind.invite")
    parser.add_argument("emails", nargs="*", metavar="email")
    parser.add_argument("--remove", action="store_true", help="shut these people out")
    arguments = parser.parse_args()
    asyncio.run(main(arguments.emails, remove=arguments.remove))
