"""Load the raw files into the staging tables, exactly as delivered.

Rerunnable: each run executes sql/staging.sql (drop and recreate) and loads
both files inside ONE transaction. Postgres DDL is transactional, so if
anything fails, the drop is rolled back too and the previous staging data is
left untouched. A run either fully replaces staging or changes nothing.

Values are loaded as parsed: no trimming, and empty fields stay '' (not NULL).
Columns are mapped by position, so staging column names need not match the
file headers; only the counts must agree.

Usage (from the repo root):
    python etl/load_staging.py
"""
import time

from psycopg import sql

from db import connect
from raw_files import FIELD_SEP, FILES, REPO_ROOT, iter_records

STAGING_DDL = REPO_ROOT / "sql" / "staging.sql"


def table_column_count(conn, table):
    return conn.execute(
        "SELECT count(*) FROM information_schema.columns "
        "WHERE table_schema = current_schema() AND table_name = %s",
        (table,),
    ).fetchone()[0]


def load_file(conn, spec):
    """Stream one file into its staging table with COPY. Returns rows loaded.

    COPY is Postgres' bulk-load path, far faster than row-by-row INSERTs.
    write_row() escapes each value for COPY's text format, so tabs, the
    embedded LF and backslashes in the data arrive unchanged.
    """
    table, path = spec["table"], spec["path"]
    ncols = table_column_count(conn, table)
    records = iter_records(path)
    _, header = next(records)
    if len(header.split(FIELD_SEP)) != ncols:
        raise ValueError(f"{path.name}: header has {len(header.split(FIELD_SEP))} fields, "
                         f"table {table} has {ncols} columns")

    rows = 0
    copy_sql = sql.SQL("COPY {} FROM STDIN").format(sql.Identifier(table))
    with conn.cursor() as cur, cur.copy(copy_sql) as copy:
        for line_no, rec in records:
            fields = rec.split(FIELD_SEP)
            if len(fields) != ncols:
                # A record that doesn't split into the right number of fields
                # can't be placed in staging at all: stop rather than guess.
                raise ValueError(f"{path.name} line {line_no:,}: {len(fields)} fields, expected {ncols}")
            copy.write_row(fields)
            rows += 1

    count_sql = sql.SQL("SELECT count(*) FROM {}").format(sql.Identifier(table))
    loaded = conn.execute(count_sql).fetchone()[0]
    if loaded != rows:
        raise RuntimeError(f"{table}: sent {rows:,} rows but table has {loaded:,}")
    return rows


def main():
    start = time.perf_counter()
    # Not autocommit: everything below is one transaction, committed when the
    # `with` block exits cleanly and rolled back if any exception escapes it.
    with connect(client_encoding="utf8") as conn:
        conn.execute(STAGING_DDL.read_text())
        for spec in FILES.values():
            t = time.perf_counter()
            rows = load_file(conn, spec)
            print(f"{spec['table']}: {rows:,} rows in {time.perf_counter() - t:.1f}s")
    print(f"Committed. Total time {time.perf_counter() - start:.1f}s")


if __name__ == "__main__":
    main()
