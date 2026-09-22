"""Dataset snapshot: a versioned, immutable, pseudonymised extract of the
training view (TRD-INT-011..014).

Writes one JSONL file per run to the datasets storage area, records its row
count, checksum, the GSIM snapshot and catalogue release in force in
insight.dataset_snapshot, and audits the export. The view is already
pseudonymised (owner hashed, no client name, reasons as flags only —
TRD-INT-040). Only Production forms the dataset (TRD-INT-014): outside a
production environment the job refuses unless explicitly allowed for testing.
BigQuery loading is version 2; the register and files are version 1.
"""
import hashlib
import json
import sys

from psycopg.types.json import Jsonb

from .. import config, storage

EXPORTED_COLUMNS = (
    "line_id", "revision_id", "estimate_id", "revision_no", "revision_status", "owner_hash",
    "has_client", "revision_created_at", "line_kind", "si_id", "snap_platform", "snap_group",
    "snap_template_name", "snap_role", "snap_estimating_factor", "snap_level_1_hours",
    "snap_level_2_hours", "snap_level_3_hours", "selected_complexity", "quantity",
    "overridden", "has_reason", "resolved_hours", "overall_complexity", "overall_size",
    "risk_level", "new_logo", "delivery_location", "capability_release_id", "rule_version",
    "sub_cap_ids", "offering_ids", "lines_in_revision", "outcome", "delivered_hours",
)  # note: adjusted_hours and the free-text reason stay out of exports (TRD-INT-040)


def run_dataset_snapshot(conn, actor: str, allow_nonprod: bool = False) -> dict:
    if config.env() != "production" and not allow_nonprod:
        raise RuntimeError("only Production forms the dataset (TRD-INT-014); refusing to export from " + config.env())

    rows = conn.execute(
        f"SELECT {', '.join(EXPORTED_COLUMNS)} FROM insight.v_training_line ORDER BY revision_created_at, line_id"  # noqa: S608 — fixed column list
    ).fetchall()
    payload = "\n".join(json.dumps(row, sort_keys=True, default=str) for row in rows).encode()
    checksum = hashlib.sha256(payload).hexdigest()

    gsim_snapshot = conn.execute(
        "SELECT max(source_snapshot_id) AS id FROM gsim.source_snapshot WHERE load_status = 'APPLIED'"
    ).fetchone()["id"]
    release = conn.execute(
        "SELECT release_id FROM capref.capability_release WHERE is_current"
    ).fetchone()["release_id"]

    uri = storage.save(payload, "datasets", "training-lines.jsonl")
    row = conn.execute(
        """
        INSERT INTO insight.dataset_snapshot
          (taken_by, scope, filter_note, row_count, gsim_snapshot_id, capability_release_id,
           storage_uri, checksum, pseudonymised)
        VALUES (%s, 'LINES', 'all saved lines', %s, %s, %s, %s, %s, true)
        RETURNING snapshot_id, taken_at
        """,
        (actor, len(rows), gsim_snapshot, release, uri, checksum),
    ).fetchone()
    conn.execute(
        "INSERT INTO audit.audit_event (actor, action, entity, entity_id, detail) VALUES (%s, 'DATASET_SNAPSHOT', 'insight.dataset_snapshot', %s, %s)",
        (actor, str(row["snapshot_id"]), Jsonb({"rows": len(rows), "checksum": checksum, "uri": uri})),
    )
    return {"snapshot_id": row["snapshot_id"], "rows": len(rows), "checksum": checksum, "storage_uri": uri}


def main() -> int:
    import psycopg
    from psycopg.rows import dict_row

    from . import _register as register

    allow_nonprod = "--allow-nonprod" in sys.argv
    # Settled before a run is opened, for the reason in console.run_job: a
    # refusal recorded as a FAILED run is a failure the console can never clear,
    # because this job can only ever succeed in Production.
    if config.env() != "production" and not allow_nonprod:
        print(f"refusing: only Production forms the dataset (TRD-INT-014); this is {config.env()}", file=sys.stderr)
        return 2

    with psycopg.connect(config.conninfo(), row_factory=dict_row) as conn:
        conn.execute("SET ROLE estimator_sync")
        conn.commit()
        with register.recorded(conn, "dataset-snapshot", "job:dataset-snapshot") as run:
            result = run_dataset_snapshot(conn, "job:dataset-snapshot", allow_nonprod=allow_nonprod)
            run["summary"] = result
    print(json.dumps(result, default=str, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
