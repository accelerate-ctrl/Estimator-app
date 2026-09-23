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
import logging
import sys

from psycopg.types.json import Jsonb

from .. import config, storage

log = logging.getLogger("estimator.jobs.dataset_snapshot")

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

    # THE PEPPER IS A PRECONDITION, NOT AN OPTION. insight.v_training_line
    # HMACs the owner's address with it (migration 0014); without it owner_hash
    # is NULL, and an export of nulls is not a pseudonymised export, it is a
    # broken one. Refusing here is how the NULL stays a backstop rather than
    # something that quietly ships.
    pepper = config.dataset_pepper()
    if not pepper:
        raise RuntimeError(
            "ESTIMATOR_DATASET_PEPPER is not set. The training export pseudonymises the owner "
            "with a keyed hash and cannot be formed without the key (TRD-INT-041, PLAN.md §25).")
    # set_config(..., is_local => true) rather than SET LOCAL, because SET does
    # not take a bind parameter and the key must never be interpolated into
    # SQL. `true` is what makes it transaction-scoped: the setting dies with
    # this transaction, so the key is not left behind for whatever runs next.
    conn.execute("SELECT set_config('estimator.dataset_pepper', %s, true)", (pepper,))

    rows = conn.execute(
        f"SELECT {', '.join(EXPORTED_COLUMNS)} FROM insight.v_training_line ORDER BY revision_created_at, line_id"  # noqa: S608 — fixed column list
    ).fetchall()
    if rows and all(r.get("owner_hash") is None for r in rows):
        raise RuntimeError("every owner_hash came back NULL: the pepper did not reach the view")
    payload = "\n".join(json.dumps(row, sort_keys=True, default=str) for row in rows).encode()
    checksum = hashlib.sha256(payload).hexdigest()

    gsim_snapshot = conn.execute(
        "SELECT max(source_snapshot_id) AS id FROM gsim.source_snapshot WHERE load_status = 'APPLIED'"
    ).fetchone()["id"]
    release = conn.execute(
        "SELECT release_id FROM capref.capability_release WHERE is_current"
    ).fetchone()["release_id"]

    # THE RECORD IS WRITTEN FIRST, AND THE FILE IS REMOVED IF THE RECORD DOES
    # NOT SURVIVE. The file used to be written before the row and the audit
    # event, and those two are on this transaction while the object is not — so
    # any failure after the write (the audit insert refused, an OOM, a Cloud Run
    # task timeout) rolled the rows back and left a pseudonymised export of
    # production estimate data in the datasets bucket with no snapshot row, no
    # recorded checksum and no audit event, indistinguishable from a legitimate
    # snapshot. The datasets bucket has no lifecycle rule, so it stayed there
    # for good (TRD-INT-042, PLAN.md §25).
    uri = storage.save(payload, "datasets", "training-lines.jsonl")
    try:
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
    except BaseException:
        # the rows are about to be rolled back; the object must not outlive them
        try:
            storage.delete(uri)
        except Exception:  # noqa: BLE001 — the original failure is the one that matters
            log.exception("could not remove the orphaned dataset export at %s — DELETE IT BY HAND: "
                          "it is a pseudonymised export with no snapshot row behind it", uri)
        raise
    return {"snapshot_id": row["snapshot_id"], "rows": len(rows), "checksum": checksum, "storage_uri": uri}


def main() -> int:
    from ._signals import stop_on_sigterm
    stop_on_sigterm()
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
