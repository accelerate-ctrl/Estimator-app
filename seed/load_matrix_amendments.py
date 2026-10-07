#!/usr/bin/env python3
"""Seed the governed amendments to the capability catalogue's offering matrix (PLAN.md §45).

Source: handoff/sources/catalogue_amendments/matrix_amendments_2026-10-07.csv (checksummed in
SHA256SUMS.txt). Each row is a change to offref.offering_l2_link that the catalogue loader
never writes: ADD lists a sub-capability under a catalogue offering, REMOVE withdraws one.
The rows were derived from the offering mapping of record and reviewed by the owner on
2026-10-07: the rows two or more Scope Items support arrive APPROVED with that review
recorded, the single-item rows arrive PROPOSED for the catalogue steward.

Idempotent. On (release, offering, sub-capability) a row that is still an untouched PROPOSED row
follows the source (so the owner's later approval of the single-item rows, 2026-10-07, reaches a
database that already holds them as proposed); a row a person has reviewed, approved or rejected
is never overwritten. Runs after the catalogue is loaded (the
rows reference the current release) and writes nothing outside mapping.offering_matrix_amendment.
"""
import csv
import json
import os
import sys
from pathlib import Path

import psycopg2
import psycopg2.extras as ex

REPO = Path(__file__).resolve().parent.parent
SOURCE = REPO / "handoff" / "sources" / "catalogue_amendments" / "matrix_amendments_2026-10-07.csv"


def connect():
    dsn = os.environ.get("DATABASE_URL")
    if dsn:
        return psycopg2.connect(dsn)
    return psycopg2.connect(
        host=os.environ.get("PGHOST", "localhost"), port=os.environ.get("PGPORT", "5432"),
        dbname=os.environ.get("PGDATABASE", "estimator"), user=os.environ.get("PGUSER", "postgres"),
        password=os.environ.get("PGPASSWORD", "pg"),
    )


def main() -> int:
    if not SOURCE.exists():
        print(f"ABORT: {SOURCE} is missing", file=sys.stderr)
        return 1
    with SOURCE.open(encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f))
    bad = [r for r in rows if r["action"] not in ("ADD", "REMOVE") or r["mapping_status"] not in ("APPROVED", "PROPOSED")
           or (r["mapping_status"] == "APPROVED" and not (r["reviewed_by"] and r["reviewed_on"]))]
    if bad:
        print(f"ABORT: {len(bad)} malformed amendment row(s): {bad[:3]}", file=sys.stderr)
        return 1
    conn = connect()
    try:
        cur = conn.cursor()
        cur.execute("SELECT release_id FROM capref.capability_release WHERE is_current")
        rel = cur.fetchone()
        if not rel:
            print("ABORT: no current catalogue release; load the catalogue first", file=sys.stderr)
            return 1
        release_id = rel[0]
        cur.execute("SELECT offering_id FROM offref.productised_offering WHERE release_id = %s", (release_id,))
        offerings = {r[0] for r in cur.fetchall()}
        cur.execute("SELECT sub_cap_id FROM capref.l2_subcapability WHERE release_id = %s", (release_id,))
        sub_caps = {r[0] for r in cur.fetchall()}
        unknown = [(r["catalogue_offering_id"], r["sub_cap_id"]) for r in rows
                   if r["catalogue_offering_id"] not in offerings or r["sub_cap_id"] not in sub_caps]
        if unknown:
            print(f"ABORT: {len(unknown)} amendment(s) name an offering or sub-capability the current release does not have: {unknown[:5]}", file=sys.stderr)
            return 1
        cur.execute("SELECT count(*) FROM mapping.offering_matrix_amendment WHERE release_id = %s", (release_id,))
        before = cur.fetchone()[0]
        ex.execute_values(cur, """
            INSERT INTO mapping.offering_matrix_amendment
                   (release_id, catalogue_offering_id, sub_cap_id, action, rationale, evidence_si_ids, mapping_status, proposed_by, reviewed_by, reviewed_at)
            VALUES %s
            ON CONFLICT (release_id, catalogue_offering_id, sub_cap_id) DO UPDATE
               SET mapping_status = EXCLUDED.mapping_status, reviewed_by = EXCLUDED.reviewed_by, reviewed_at = EXCLUDED.reviewed_at,
                   rationale = EXCLUDED.rationale, evidence_si_ids = EXCLUDED.evidence_si_ids
             WHERE mapping.offering_matrix_amendment.mapping_status = 'PROPOSED'
               AND mapping.offering_matrix_amendment.reviewed_by IS NULL""",
            [(release_id, r["catalogue_offering_id"], r["sub_cap_id"], r["action"], r["rationale"], r["evidence_si_ids"].split(),
              r["mapping_status"], r["proposed_by"], r["reviewed_by"] or None, (r["reviewed_on"] + " 00:00:00+00") if r["reviewed_on"] else None)
             for r in rows])
        cur.execute("SELECT mapping_status, count(*) FROM mapping.offering_matrix_amendment WHERE release_id = %s GROUP BY 1 ORDER BY 1", (release_id,))
        by_status = dict(cur.fetchall())
        cur.execute("SELECT source, count(*) FROM mapping.v_offering_matrix WHERE release_id = %s GROUP BY 1 ORDER BY 1", (release_id,))
        matrix = dict(cur.fetchall())
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
    print(json.dumps({"source": SOURCE.name, "rows_in_source": len(rows), "release_id": release_id,
                      "rows_before": before, "rows_after": sum(by_status.values()), "by_status": by_status,
                      "effective_matrix_by_source": matrix, "writes_outside_mapping_offering_matrix_amendment": 0}, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
