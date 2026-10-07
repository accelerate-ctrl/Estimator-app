#!/usr/bin/env python3
"""Apply db/migrations/*.sql in filename order, exactly once, each in one transaction.

The ledger is public.schema_migrations (filename, sha256, applied_at). A file that
was already applied must be byte-identical to what was applied then; any drift
aborts the run. Migration 0001 must be byte-identical to the schema of record
(handoff/database/schema.sql) — asserted here so no DDL rewrite can slip in.
"""
import hashlib
import os
import sys
from pathlib import Path

import psycopg2

REPO = Path(__file__).resolve().parent.parent
MIGRATIONS = Path(__file__).resolve().parent / "migrations"
SCHEMA_OF_RECORD = REPO / "handoff" / "database" / "schema.sql"

LEDGER_DDL = """
CREATE TABLE IF NOT EXISTS public.schema_migrations (
  filename   text PRIMARY KEY,
  sha256     text NOT NULL,
  applied_at timestamptz NOT NULL DEFAULT now()
)
"""


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def connect():
    dsn = os.environ.get("DATABASE_URL")
    if dsn:
        return psycopg2.connect(dsn)
    return psycopg2.connect(
        host=os.environ.get("PGHOST", "localhost"),
        port=os.environ.get("PGPORT", "5432"),
        dbname=os.environ.get("PGDATABASE", "estimator"),
        user=os.environ.get("PGUSER", "postgres"),
        password=os.environ.get("PGPASSWORD", "pg"),
    )


def main() -> int:
    files = sorted(p for p in MIGRATIONS.glob("*.sql"))
    # --through NNNN: stop after the migration with that prefix (the isolation
    # gate builds 0001–0014 first and snapshots before the offering layer).
    # The ledger rules are unchanged: what is applied is applied once, byte for byte.
    if "--through" in sys.argv[1:]:
        if sys.argv.index("--through") + 1 >= len(sys.argv):
            print("usage: migrate.py [--through NNNN]", file=sys.stderr)
            return 2
        through = sys.argv[sys.argv.index("--through") + 1]
        files = [p for p in files if p.name[:4] <= through]
    if not files:
        print("No migration files found", file=sys.stderr)
        return 1

    schema_migration = MIGRATIONS / "0001_schema.sql"
    if not schema_migration.exists():
        print("ABORT: db/migrations/0001_schema.sql is missing", file=sys.stderr)
        return 1
    if sha256(schema_migration) != sha256(SCHEMA_OF_RECORD):
        print(
            "ABORT: db/migrations/0001_schema.sql is not byte-identical to "
            "handoff/database/schema.sql (the schema of record). DDL must not be rewritten.",
            file=sys.stderr,
        )
        return 1

    con = connect()
    con.autocommit = False
    cur = con.cursor()
    cur.execute("SELECT pg_advisory_lock(hashtext('estimator_migrations'))")
    cur.execute(LEDGER_DDL)
    con.commit()

    cur.execute("SELECT filename, sha256 FROM public.schema_migrations")
    applied = dict(cur.fetchall())
    # THE LEDGER AND THE DIRECTORY MUST AGREE (QA 2026-10-07, PLAN.md §41 J5). An applied file
    # that is no longer on disk means history was rewritten; a new file that sorts before one
    # already applied would run out of order and silently change what "the schema" means.
    on_disk = {p.name for p in MIGRATIONS.glob("*.sql")}
    missing = sorted(name for name in applied if name not in on_disk)
    if missing:
        print(f"ABORT: applied migration(s) missing from db/migrations: {', '.join(missing)}", file=sys.stderr)
        con.rollback()
        return 1
    highest_applied = max(applied, default="")
    out_of_order = sorted(p.name for p in files if p.name not in applied and p.name < highest_applied)
    if out_of_order:
        print(f"ABORT: migration(s) sort before an applied one and would run out of order: {', '.join(out_of_order)}", file=sys.stderr)
        con.rollback()
        return 1

    ran = 0
    for path in files:
        digest = sha256(path)
        if path.name in applied:
            if applied[path.name] != digest:
                print(
                    f"ABORT: {path.name} changed after being applied "
                    f"(ledger {applied[path.name][:12]}…, file {digest[:12]}…)",
                    file=sys.stderr,
                )
                con.rollback()
                return 1
            continue
        sql = path.read_text(encoding="utf-8")
        try:
            cur.execute(sql)
            cur.execute(
                "INSERT INTO public.schema_migrations (filename, sha256) VALUES (%s, %s)",
                (path.name, digest),
            )
            con.commit()
            ran += 1
            print(f"applied {path.name} ({digest[:12]}…)")
        except Exception as exc:
            con.rollback()
            print(f"ABORT: {path.name} failed: {exc}", file=sys.stderr)
            return 1

    print(f"migrations complete: {ran} applied, {len(files) - ran} already in place")
    return 0


if __name__ == "__main__":
    sys.exit(main())
