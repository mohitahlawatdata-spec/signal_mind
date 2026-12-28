"""Prepare a local database for the real Supabase Auth server that Docker Compose runs.

    python -m signalmind.local_auth <file for the signing key>

It makes the login and schema that every Supabase database already has, and a signing key of
this machine's own, so that none is kept in the repository. Running it again changes nothing.
"""

import json
import sys
import uuid
from pathlib import Path

import jwt
import psycopg
from cryptography.hazmat.primitives.asymmetric import ec
from psycopg import sql

from signalmind.sample_data import LOCAL_HOSTS
from signalmind.settings import get_settings

ROLE = "supabase_auth_admin"


def prepare_database(database_url: str) -> None:
    with psycopg.connect(database_url) as connection:
        role = sql.Identifier(ROLE)
        found = connection.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", [ROLE])
        if not found.fetchone():
            connection.execute(
                sql.SQL("CREATE ROLE {} LOGIN NOINHERIT PASSWORD 'signalmind'").format(role)
            )
            connection.execute(sql.SQL("ALTER ROLE {} SET search_path = auth").format(role))
        # The sign-in server's own migrations grant rights to this role, which Supabase has.
        found = connection.execute("SELECT 1 FROM pg_roles WHERE rolname = 'postgres'")
        if not found.fetchone():
            connection.execute("CREATE ROLE postgres NOLOGIN")
        connection.execute(
            sql.SQL("CREATE SCHEMA IF NOT EXISTS auth AUTHORIZATION {}").format(role)
        )


def write_signing_key(file: Path) -> None:
    if file.exists():
        return
    key = jwt.algorithms.ECAlgorithm.to_jwk(ec.generate_private_key(ec.SECP256R1()), as_dict=True)
    key |= {"kid": str(uuid.uuid4()), "alg": "ES256", "key_ops": ["sign", "verify"]}
    # The server insists on a shared secret too. No token signed with it is accepted here.
    lines = [f"GOTRUE_JWT_KEYS='{json.dumps([key])}'", f"GOTRUE_JWT_SECRET={uuid.uuid4().hex * 2}"]
    file.write_text("\n".join(lines) + "\n")


def main() -> None:
    database_url = get_settings().database_url
    if any(host["host"] not in LOCAL_HOSTS for host in database_url.hosts()):
        sys.exit("This is only for a database on this machine. Supabase has its own sign-in.")
    prepare_database(str(database_url))
    write_signing_key(Path(sys.argv[1]))


if __name__ == "__main__":
    main()
