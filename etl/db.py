"""PostgreSQL connection helper.

Connection settings come from the standard libpq environment variables
(PGHOST, PGPORT, PGDATABASE, PGUSER, PGPASSWORD). A gitignored .env file at
the repo root is loaded first; variables already set in the shell win.

Run directly to check the connection:
    python etl/db.py
"""
from pathlib import Path

import psycopg
from dotenv import load_dotenv

REPO_ROOT = Path(__file__).resolve().parents[1]
load_dotenv(REPO_ROOT / ".env")


def connect(**kwargs):
    """Open a connection. libpq reads the PG* variables itself, so no
    settings (and no password) need to pass through this code."""
    return psycopg.connect(**kwargs)


if __name__ == "__main__":
    with connect() as conn:
        row = conn.execute(
            "SELECT current_database(), current_user, current_setting('server_version'), "
            "current_setting('server_encoding')"
        ).fetchone()
        print("Connected: database={} user={} server={} encoding={}".format(*row))
