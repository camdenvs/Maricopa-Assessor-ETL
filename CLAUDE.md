# Maricopa Property Data Pipeline

## Project goal
Portfolio project for database-focused software engineer roles. Load Maricopa County Assessor property and sales data into PostgreSQL (SQLite as a fallback), with a normalized schema, a Python ETL pipeline, automated validation, and indexed, measured queries.

## How we work (important)
I'm building this to demonstrate my own database skills, so I must be able to explain every table, constraint, and query.

- **I own the design decisions:** schema (tables, keys, constraints), data-quality rules (fix / reject / flag), validation criteria, and index choices. Don't propose a full schema or decide these rules unless I ask. Instead, review what I write and point out problems or tradeoffs.
- **You can draft:** loading scripts, pandas profiling code, test scaffolding, CLI/config plumbing, and README formatting.
- Briefly explain any non-obvious code you write, and why.
- Keep changes small and reviewable, one step at a time.
- Never invent numbers. Row counts, runtimes, and any metric in the README must come from actual runs.

## Structure
- `data/raw/` — downloaded source files (gitignored, never modified)
- `sql/` — schema, staging tables, transforms
- `etl/` — Python load and profiling scripts
- `tests/` — validation tests
- `README.md` — overview, schema diagram, data quality log, results

## Conventions
- Python 3 with pandas; psycopg for PostgreSQL (sqlite3 for the fallback)
- Raw files load into staging tables first; cleaning and transforms happen in SQL
- Rejected rows go to a rejects table with a reason, never silently dropped
- ETL must be rerunnable without creating duplicates
- Normalize parcel number formats before any joins
- Connection settings come from environment variables or a gitignored `.env`; never hardcode passwords
- No personal details (owner names, mailing addresses) in committed files or sample outputs

## Data quality log
Record findings in the README as: issue | where found | rows affected | decision (fix / reject / flag)
