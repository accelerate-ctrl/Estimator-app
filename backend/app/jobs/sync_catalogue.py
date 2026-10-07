"""Catalogue release synchronisation (flow F13, TRD-LNK-008).

Stages the four Pillar files, validates them, produces the impact report and —
when the files actually changed — applies the new release in ONE transaction
(the caller owns the transaction; nothing here commits): reference rows
inserted for the new release, the current-release flag flipped, reviewed
bridge rows carried forward to the new release where their target still
exists (origin SYNC, review provenance preserved) and marked STALE on the old
release where it does not. Reviewed rows are never deleted or overwritten;
estimates are untouched — lines keep their snapshots and each revision
records the release in force.

Identical files (checksum-identical to the current release's recorded source
files) produce a recorded run and zero changes.
"""
import json
import sys

from psycopg.types.json import Jsonb

from . import catalogue_staging as staging


def _sample(values, cap=50):
    values = sorted(values)
    return {"count": len(values), "sample": values[:cap]}


def _impact(conn, rel, staged: staging.Staged) -> dict:
    cur_l2 = {r["sub_cap_id"]: r["sub_cap_name"] for r in conn.execute(
        "SELECT sub_cap_id, sub_cap_name FROM capref.l2_subcapability WHERE release_id = %s", (rel,)).fetchall()}
    new_l2 = {row[0]: row[1] for row in staged.l2}
    cur_l3 = {r["l3_id"]: r["platform_name"] for r in conn.execute(
        "SELECT l3_id, platform_name FROM capref.l3_platform WHERE release_id = %s", (rel,)).fetchall()}
    new_l3 = {row[0]: row[2] for row in staged.l3}
    cur_l4 = {r["l4_key"] for r in conn.execute(
        "SELECT l4_key FROM capref.l4_feature WHERE release_id = %s", (rel,)).fetchall()}
    new_l4 = {row[0] for row in staged.l4}
    cur_alias = {(r["prior_sub_cap_id"], r["sub_cap_id"]) for r in conn.execute(
        "SELECT prior_sub_cap_id, sub_cap_id FROM capref.l2_alias WHERE release_id = %s", (rel,)).fetchall()}
    new_alias = {(row[1], row[0]) for row in staged.l2_alias}
    cur_off = {r["offering_id"] for r in conn.execute(
        "SELECT offering_id FROM offref.productised_offering WHERE release_id = %s", (rel,)).fetchall()}
    new_off = {row[0] for row in staged.offerings}
    cur_off_l2 = {(r["offering_id"], r["sub_cap_id"]) for r in conn.execute(
        "SELECT offering_id, sub_cap_id FROM offref.offering_l2_link WHERE release_id = %s", (rel,)).fetchall()}
    new_off_l2 = {(row[0], row[1]) for row in staged.offering_l2}

    return {
        "l2": {"added": _sample(set(new_l2) - set(cur_l2)), "removed": _sample(set(cur_l2) - set(new_l2)),
               "renamed": [{"sub_cap_id": k, "from": cur_l2[k], "to": new_l2[k]}
                           for k in sorted(set(cur_l2) & set(new_l2)) if str(cur_l2[k]) != str(new_l2[k])][:50]},
        "l3": {"added": _sample(set(new_l3) - set(cur_l3)), "removed": _sample(set(cur_l3) - set(new_l3)),
               "renamed": [{"l3_id": k, "from": cur_l3[k], "to": new_l3[k]}
                           for k in sorted(set(cur_l3) & set(new_l3)) if str(cur_l3[k]) != str(new_l3[k])][:50]},
        "l4": {"added": _sample(new_l4 - cur_l4), "removed": _sample(cur_l4 - new_l4)},
        "l2_aliases": {"added": len(new_alias - cur_alias), "removed": len(cur_alias - new_alias)},
        "offerings": {"added": _sample(new_off - cur_off), "removed": _sample(cur_off - new_off)},
        "offering_l2_links": {"added": len(new_off_l2 - cur_off_l2), "removed": len(cur_off_l2 - new_off_l2)},
    }


def _record_issues(conn, run_id, issues):
    for severity, entity, reference, detail in issues:
        conn.execute(
            "INSERT INTO capref.capability_sync_issue (sync_run_id, severity, entity, reference, detail) VALUES (%s, %s, %s, %s, %s)",
            (run_id, severity, entity, reference, detail),
        )


def _apply_reference_rows(conn, new_rel, staged: staging.Staged):
    for title, checksum in staged.files.items():
        conn.execute("INSERT INTO capref.release_source_file VALUES (%s, %s, %s, %s)",
                     (new_rel, title, checksum, title.split(" Comprehensive")[0]))
    for row in staged.l1:
        conn.execute("INSERT INTO capref.l1_capability VALUES (%s, %s, %s, %s, %s, %s)", (new_rel, *row))
    for row in staged.l2:
        conn.execute("INSERT INTO capref.l2_subcapability VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
                     (new_rel, *row))
    for row in staged.l2_alias:
        conn.execute("INSERT INTO capref.l2_alias VALUES (%s, %s, %s, %s) ON CONFLICT DO NOTHING", (new_rel, *row))
    for row in staged.l3:
        conn.execute("INSERT INTO capref.l3_platform VALUES (%s, %s, %s, %s, %s, %s, %s, %s)", (new_rel, *row))
    for row in staged.l3_variants:
        conn.execute("INSERT INTO capref.l3_platform_variant VALUES (%s, %s, %s, %s, %s)", (new_rel, *row))
    for row in staged.l2_l3:
        conn.execute("INSERT INTO capref.l2_l3_link VALUES (%s, %s, %s)", (new_rel, *row))
    with conn.cursor() as cur:
        cur.executemany(
            "INSERT INTO capref.l4_feature VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
            [(new_rel, *row) for row in staged.l4],
        )
    for row in staged.offerings:
        conn.execute("INSERT INTO offref.productised_offering VALUES (%s, " + ", ".join(["%s"] * 18) + ")",
                     (new_rel, *row))
    for row in staged.offering_aliases:
        conn.execute("INSERT INTO offref.offering_alias VALUES (%s, %s, %s, %s, %s)", (new_rel, *row))
    for row in staged.offering_l2:
        conn.execute("INSERT INTO offref.offering_l2_link VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)",
                     (new_rel, *row))
    # the platform-declared path (0003): only for offerings this release carries
    offering_ids = {row[0] for row in staged.offerings}
    for off, l3, src in staged.offering_l3:
        if off in offering_ids:
            conn.execute("INSERT INTO offref.offering_l3_link VALUES (%s, %s, %s, %s) ON CONFLICT DO NOTHING", (new_rel, off, l3, src))


def _carry_bridges(conn, old_rel, new_rel) -> dict:
    """Carry reviewed rows whose target exists in the new release; mark the
    old-release row STALE where it does not. Order matters: platform bridges
    first (the group trigger checks them), then group rows, then item rows."""
    carried = conn.execute(
        """
        INSERT INTO mapping.platform_l3_link
          (platform_name, release_id, l3_id, mapping_status, origin, rationale, proposed_by, proposed_at, reviewed_by, reviewed_at)
        SELECT b.platform_name, %(new)s, b.l3_id, b.mapping_status, 'SYNC', b.rationale, b.proposed_by, b.proposed_at, b.reviewed_by, b.reviewed_at
          FROM mapping.platform_l3_link b
         WHERE b.release_id = %(old)s AND b.mapping_status IN ('PROPOSED','IN_REVIEW','APPROVED')
           AND EXISTS (SELECT 1 FROM capref.l3_platform n WHERE n.release_id = %(new)s AND n.l3_id = b.l3_id)
        RETURNING 1
        """,
        {"old": old_rel, "new": new_rel},
    ).fetchall()
    stale_platform = conn.execute(
        """
        UPDATE mapping.platform_l3_link b SET mapping_status = 'STALE'
         WHERE b.release_id = %(old)s AND b.mapping_status IN ('PROPOSED','IN_REVIEW','APPROVED')
           AND NOT EXISTS (SELECT 1 FROM capref.l3_platform n WHERE n.release_id = %(new)s AND n.l3_id = b.l3_id)
        RETURNING 1
        """,
        {"old": old_rel, "new": new_rel},
    ).fetchall()
    carried_group = conn.execute(
        """
        INSERT INTO mapping.group_l4_link
          (platform_name, group_name, release_id, l4_key, mapping_status, origin, evidence, proposed_by, proposed_at, reviewed_by, reviewed_at)
        SELECT b.platform_name, b.group_name, %(new)s, b.l4_key, b.mapping_status, 'SYNC', b.evidence, b.proposed_by, b.proposed_at, b.reviewed_by, b.reviewed_at
          FROM mapping.group_l4_link b
          JOIN capref.l4_feature old_l4 ON old_l4.release_id = %(old)s AND old_l4.l4_key = b.l4_key
         WHERE b.release_id = %(old)s AND b.mapping_status IN ('PROPOSED','IN_REVIEW','APPROVED')
           AND EXISTS (SELECT 1 FROM capref.l4_feature n WHERE n.release_id = %(new)s AND n.l4_key = b.l4_key)
           AND EXISTS (SELECT 1 FROM mapping.platform_l3_link p
                        WHERE p.platform_name = b.platform_name AND p.release_id = %(new)s AND p.l3_id = old_l4.l3_id)
        RETURNING 1
        """,
        {"old": old_rel, "new": new_rel},
    ).fetchall()
    stale_group = conn.execute(
        """
        UPDATE mapping.group_l4_link b SET mapping_status = 'STALE'
         WHERE b.release_id = %(old)s AND b.mapping_status IN ('PROPOSED','IN_REVIEW','APPROVED')
           AND NOT EXISTS (SELECT 1 FROM mapping.group_l4_link n
                            WHERE n.release_id = %(new)s AND n.platform_name = b.platform_name
                              AND n.group_name = b.group_name AND n.l4_key = b.l4_key)
        RETURNING 1
        """,
        {"old": old_rel, "new": new_rel},
    ).fetchall()
    carried_item = conn.execute(
        """
        INSERT INTO mapping.scope_item_feature_link
          (si_id, release_id, l4_key, mapping_status, origin, rationale, proposed_by, proposed_at, reviewed_by, reviewed_at)
        SELECT f.si_id, %(new)s, f.l4_key, f.mapping_status, 'SYNC', f.rationale, f.proposed_by, f.proposed_at, f.reviewed_by, f.reviewed_at
          FROM mapping.scope_item_feature_link f
          JOIN gsim.scope_item s ON s.si_id = f.si_id
         WHERE f.release_id = %(old)s AND f.mapping_status IN ('PROPOSED','IN_REVIEW','APPROVED')
           AND EXISTS (SELECT 1 FROM mapping.group_l4_link n
                        WHERE n.release_id = %(new)s AND n.platform_name = s.platform_name
                          AND n.group_name = s.group_name AND n.l4_key = f.l4_key)
        RETURNING 1
        """,
        {"old": old_rel, "new": new_rel},
    ).fetchall()
    stale_item = conn.execute(
        """
        UPDATE mapping.scope_item_feature_link f SET mapping_status = 'STALE'
         WHERE f.release_id = %(old)s AND f.mapping_status IN ('PROPOSED','IN_REVIEW','APPROVED')
           AND NOT EXISTS (SELECT 1 FROM mapping.scope_item_feature_link n
                            WHERE n.release_id = %(new)s AND n.si_id = f.si_id AND n.l4_key = f.l4_key)
        RETURNING 1
        """,
        {"old": old_rel, "new": new_rel},
    ).fetchall()
    # the carried rows' old-release copies are done: retire them so the review
    # THREE MORE RELEASE-SCOPED, REVIEWED TABLES. These were neither carried nor
    # staled nor reported, so a release quietly revoked decisions people had
    # made and nothing asked anyone to make them again (PLAN.md §25):
    #
    #   scope_item_offering_exception — a steward's APPROVED commercial
    #     INCLUDE/EXCLUDE. mapping.v_scope_item_offering joins it by release_id,
    #     so the moment a release applied, an excluded offering silently
    #     reappeared on the item and an included one silently vanished. The row
    #     stayed at the old release still marked APPROVED, so
    #     offering_exceptions_pending read 0 and nothing surfaced it.
    #   group_review — the Group confirmations behind
    #     v_console_overview.groups_confirmed, which dropped to 0 with no STALE
    #     trail to explain it.
    #   candidate_l4_binding — the proposer's own narrowing. Its sibling
    #     candidate_group_l4_proposal is re-pointed just above "so publication
    #     inserts actionable rows"; leaving this one behind meant
    #     govern.publish_candidate wrote scope_item_feature_link at the DEAD
    #     release, the item fell back to inheriting the whole Group bridge
    #     (wider than proposed), nothing reached the review queue at the current
    #     release, and NO_CAPABILITY_LINK was not raised because v_bound > 0.
    carried_exception = conn.execute(
        """
        INSERT INTO mapping.scope_item_offering_exception
          (si_id, release_id, offering_id, exception_type, set_primary, rationale,
           mapping_status, proposed_by, proposed_at, reviewed_by, reviewed_at)
        SELECT e.si_id, %(new)s, e.offering_id, e.exception_type, e.set_primary, e.rationale,
               e.mapping_status, e.proposed_by, e.proposed_at, e.reviewed_by, e.reviewed_at
          FROM mapping.scope_item_offering_exception e
         WHERE e.release_id = %(old)s AND e.mapping_status IN ('PROPOSED','IN_REVIEW','APPROVED')
           AND EXISTS (SELECT 1 FROM offref.productised_offering n
                        WHERE n.release_id = %(new)s AND n.offering_id = e.offering_id)
        -- named, so only the re-run case is absorbed; a bare DO NOTHING would
        -- swallow any unique or exclusion violation, real ones included
        ON CONFLICT (si_id, release_id, offering_id) DO NOTHING
        RETURNING 1
        """,
        {"old": old_rel, "new": new_rel},
    ).fetchall()
    stale_exception = conn.execute(
        """
        UPDATE mapping.scope_item_offering_exception e SET mapping_status = 'STALE'
         WHERE e.release_id = %(old)s AND e.mapping_status IN ('PROPOSED','IN_REVIEW','APPROVED')
           AND NOT EXISTS (SELECT 1 FROM offref.productised_offering n
                            WHERE n.release_id = %(new)s AND n.offering_id = e.offering_id)
        RETURNING 1
        """,
        {"old": old_rel, "new": new_rel},
    ).fetchall()

    carried_review = conn.execute(
        """
        INSERT INTO mapping.group_review
          (platform_name, group_name, release_id, verdict, note, reviewed_by, reviewed_at)
        SELECT r.platform_name, r.group_name, %(new)s, r.verdict, r.note, r.reviewed_by, r.reviewed_at
          FROM mapping.group_review r
         WHERE r.release_id = %(old)s
           AND EXISTS (SELECT 1 FROM gsim.scope_item_group g
                        WHERE g.platform_name = r.platform_name AND g.group_name = r.group_name)
        ON CONFLICT (platform_name, group_name, release_id) DO NOTHING
        RETURNING 1
        """,
        {"old": old_rel, "new": new_rel},
    ).fetchall()

    migrated_binding = conn.execute(
        """
        UPDATE govern.candidate_l4_binding b SET release_id = %(new)s
          FROM govern.scope_item_candidate c
         WHERE c.candidate_id = b.candidate_id AND c.status <> 'PUBLISHED' AND b.release_id = %(old)s
           AND EXISTS (SELECT 1 FROM capref.l4_feature n WHERE n.release_id = %(new)s AND n.l4_key = b.l4_key)
        RETURNING 1
        """,
        {"old": old_rel, "new": new_rel},
    ).fetchall()
    orphaned_binding = conn.execute(
        """
        DELETE FROM govern.candidate_l4_binding b
         USING govern.scope_item_candidate c
         WHERE c.candidate_id = b.candidate_id AND c.status <> 'PUBLISHED' AND b.release_id = %(old)s
        RETURNING b.candidate_id, b.l4_key
        """,
        {"old": old_rel},
    ).fetchall()
    for row in orphaned_binding:
        conn.execute(
            "INSERT INTO audit.audit_event (actor, action, entity, entity_id, detail) VALUES ('job:catalogue-sync', 'DROP_ORPHANED_CANDIDATE_BINDING', 'govern.candidate_l4_binding', %s, %s::jsonb || jsonb_build_object('channel', 'job'))",
            (str(row["candidate_id"]), Jsonb({"l4_key": row["l4_key"], "reason": "target absent in the new release"})),
        )


    # queue holds one actionable copy per row (STALE rows stay — they need
    # re-review; nothing is deleted)
    retired = 0
    # scope_item_offering_exception is in this sweep because it is now carried:
    # without it the copy at the new release joined a row left PROPOSED at the
    # old one, and v_console_overview.offering_exceptions_pending counts across
    # ALL releases while offering_review.decide_exception only decides rows at
    # the current one — so every release added another undecidable row to the
    # Overview's "awaiting a decision" (PLAN.md §25.6).
    for table in ("mapping.platform_l3_link", "mapping.group_l4_link", "mapping.scope_item_feature_link",
                  "mapping.scope_item_offering_exception"):
        retired += len(conn.execute(
            f"UPDATE {table} SET mapping_status = 'RETIRED' WHERE release_id = %(old)s AND mapping_status IN ('PROPOSED','IN_REVIEW','APPROVED') RETURNING 1",  # noqa: S608 — fixed identifiers
            {"old": old_rel},
        ).fetchall())

    # candidate group-bridge proposals are pre-decision working data: re-point
    # the ones whose target survives at the new release so publication inserts
    # actionable rows; drop (and audit) the ones whose target vanished
    migrated = conn.execute(
        """
        UPDATE govern.candidate_group_l4_proposal p SET release_id = %(new)s
          FROM govern.scope_item_candidate c
         WHERE c.candidate_id = p.candidate_id AND c.status <> 'PUBLISHED' AND p.release_id = %(old)s
           AND EXISTS (SELECT 1 FROM capref.l4_feature n WHERE n.release_id = %(new)s AND n.l4_key = p.l4_key)
        RETURNING 1
        """,
        {"old": old_rel, "new": new_rel},
    ).fetchall()
    orphaned = conn.execute(
        """
        DELETE FROM govern.candidate_group_l4_proposal p
         USING govern.scope_item_candidate c
         WHERE c.candidate_id = p.candidate_id AND c.status <> 'PUBLISHED' AND p.release_id = %(old)s
        RETURNING p.candidate_id, p.l4_key
        """,
        {"old": old_rel},
    ).fetchall()
    for row in orphaned:
        conn.execute(
            "INSERT INTO audit.audit_event (actor, action, entity, entity_id, detail) VALUES ('job:catalogue-sync', 'DROP_ORPHANED_GROUP_PROPOSAL', 'govern.candidate_group_l4_proposal', %s, %s::jsonb || jsonb_build_object('channel', 'job'))",
            (str(row["candidate_id"]), Jsonb({"l4_key": row["l4_key"], "reason": "target absent in the new release"})),
        )

    return {
        "platform": {"carried": len(carried), "stale": len(stale_platform)},
        "group": {"carried": len(carried_group), "stale": len(stale_group)},
        "item": {"carried": len(carried_item), "stale": len(stale_item)},
        "offering_exception": {"carried": len(carried_exception), "stale": len(stale_exception)},
        "group_review": {"carried": len(carried_review)},
        "retired_old_release_rows": retired,
        "candidate_proposals": {"migrated": len(migrated), "dropped": len(orphaned)},
        "candidate_bindings": {"migrated": len(migrated_binding), "dropped": len(orphaned_binding)},
    }


def run_capability_sync(conn, actor: str, sources_dir, staged: staging.Staged | None = None,
                        release_label: str | None = None) -> dict:
    """The whole run on the caller's transaction. `staged`/`release_label` are
    injectable for tests; production always stages from the files."""
    # Stage first, then open the run row: a row that exists describes work that
    # really began.
    #
    # THIS DOES NOT FIX WHAT §25 CLAIMED IT FIXED, and the claim is corrected
    # here rather than left standing. Everything in this function runs on the
    # caller's single transaction and register.recorded rolls it back on any
    # exception — so a staging failure left NO capability_sync_run row before
    # the reorder and leaves none after it. The observable outcome is identical,
    # and the Reference Synchronisation screen is still empty after a bad
    # upload, which is why Sync.tsx still says "it may have failed before it
    # could write anything".
    #
    # Actually fixing it means writing the STAGED row on a connection of its
    # own, the way register.recorded_alongside does for the spreadsheet import,
    # so it survives the rollback. That is a real change to how a sync reports
    # itself and is left for a decision rather than smuggled in here
    # (PLAN.md §25.6).
    if staged is None:
        staged = staging.stage(sources_dir)
    run = conn.execute(
        "INSERT INTO capref.capability_sync_run (started_by, status) VALUES (%s, 'STAGED') RETURNING sync_run_id",
        (actor,),
    ).fetchone()
    run_id = run["sync_run_id"]

    if release_label:
        staged.release_label = release_label
    issues = staging.validate(staged)
    _record_issues(conn, run_id, issues)
    errors = [i for i in issues if i[0] == "ERROR"]
    if errors:
        conn.execute(
            "UPDATE capref.capability_sync_run SET status = 'FAILED', finished_at = now(), impact_report = %s WHERE sync_run_id = %s",
            (Jsonb({"errors": len(errors), "first": errors[:20]}), run_id),
        )
        return {"sync_run_id": run_id, "status": "FAILED", "errors": len(errors)}

    current = conn.execute(
        "SELECT release_id, release_label FROM capref.capability_release WHERE is_current"
    ).fetchone()
    current_files = {r["file_name"]: r["sha256"] for r in conn.execute(
        "SELECT file_name, sha256 FROM capref.release_source_file WHERE release_id = %s", (current["release_id"],)
    ).fetchall()}

    if current_files == staged.files:  # exact per-file comparison, keyed by title
        impact = {"unchanged": True, "release_id": current["release_id"], "release_label": current["release_label"]}
        conn.execute(
            "UPDATE capref.capability_sync_run SET status = 'APPLIED', release_id = %s, finished_at = now(), impact_report = %s WHERE sync_run_id = %s",
            (current["release_id"], Jsonb(impact), run_id),
        )
        conn.execute(
            "INSERT INTO offref.offering_sync_run (release_id, started_by, status, finished_at, impact_report) VALUES (%s, %s, 'APPLIED', now(), %s)",
            (current["release_id"], actor, Jsonb(impact)),
        )
        return {"sync_run_id": run_id, "status": "APPLIED", "unchanged": True, "impact": impact}

    if staged.release_label == current["release_label"]:
        conn.execute(
            "UPDATE capref.capability_sync_run SET status = 'FAILED', finished_at = now(), impact_report = %s WHERE sync_run_id = %s",
            (Jsonb({"error": "content changed but the release label did not"}), run_id),
        )
        return {"sync_run_id": run_id, "status": "FAILED",
                "error": f"the files changed but still carry label {staged.release_label}; a new release needs a new label"}

    impact = _impact(conn, current["release_id"], staged)
    new_rel = conn.execute(
        "INSERT INTO capref.capability_release (release_label, loaded_by, is_current) VALUES (%s, %s, false) RETURNING release_id",
        (staged.release_label, actor),
    ).fetchone()["release_id"]
    _apply_reference_rows(conn, new_rel, staged)
    conn.execute("UPDATE capref.capability_release SET is_current = false WHERE release_id = %s", (current["release_id"],))
    conn.execute("UPDATE capref.capability_release SET is_current = true WHERE release_id = %s", (new_rel,))
    impact["bridges"] = _carry_bridges(conn, current["release_id"], new_rel)
    impact["from_release"] = current["release_label"]
    impact["to_release"] = staged.release_label

    conn.execute(
        "UPDATE capref.capability_sync_run SET status = 'APPLIED', release_id = %s, finished_at = now(), impact_report = %s WHERE sync_run_id = %s",
        (new_rel, Jsonb(impact), run_id),
    )
    conn.execute(
        "INSERT INTO offref.offering_sync_run (release_id, started_by, status, finished_at, impact_report) VALUES (%s, %s, 'APPLIED', now(), %s)",
        (new_rel, actor, Jsonb({k: impact[k] for k in ("offerings", "offering_l2_links")})),
    )
    conn.execute(
        "INSERT INTO audit.audit_event (actor, action, entity, entity_id, detail) VALUES (%s, 'APPLY_CATALOGUE_RELEASE', 'capref.capability_release', %s, %s::jsonb || jsonb_build_object('channel', 'job'))",
        (actor, str(new_rel), Jsonb({"label": staged.release_label, "bridges": impact["bridges"]})),
    )
    return {"sync_run_id": run_id, "status": "APPLIED", "release_id": new_rel, "impact": impact}


def run_offering_sync(conn, actor: str, sources_dir) -> dict:
    """Offering-only synchronisation: validates the offering tabs of the four
    files against the current release and reports drift. Offering rows are
    versioned by capability release, so content changes apply through the
    capability synchronisation; this run is the drift/validation report."""
    staged = staging.stage(sources_dir)
    issues = [i for i in staging.validate(staged) if i[1].startswith("offering")]
    current = conn.execute("SELECT release_id FROM capref.capability_release WHERE is_current").fetchone()
    impact = _impact(conn, current["release_id"], staged)
    report = {"issues": [list(i) for i in issues][:100],
              "offerings": impact["offerings"], "offering_l2_links": impact["offering_l2_links"]}
    status = "FAILED" if any(i[0] == "ERROR" for i in issues) else "APPLIED"
    run = conn.execute(
        "INSERT INTO offref.offering_sync_run (release_id, started_by, status, finished_at, impact_report) VALUES (%s, %s, %s, now(), %s) RETURNING sync_run_id",
        (current["release_id"], actor, status, Jsonb(report)),
    ).fetchone()
    return {"sync_run_id": run["sync_run_id"], "status": status, "report": report}


def main() -> int:
    from ._signals import stop_on_sigterm
    stop_on_sigterm()
    import psycopg
    from psycopg.rows import dict_row

    from .. import config

    from . import _register as register

    sources = sys.argv[1] if len(sys.argv) > 1 else "handoff/sources"
    with psycopg.connect(config.conninfo(), row_factory=dict_row) as conn:
        conn.execute("SET ROLE estimator_sync")
        conn.commit()
        # the register row beside capref.capability_sync_run: one shape for the
        # console across all three jobs; a validation failure is a FAILED run here too
        with register.recorded(conn, "catalogue-sync", "job:catalogue-sync") as run:
            result = run_capability_sync(conn, "job:catalogue-sync", sources)
            conn.commit()
            # The offering drift report as well: offering rows are versioned by
            # capability release, so this is a report rather than a change, and the
            # Reference Synchronisation screen's second button runs this same job.
            offering = None
            if result["status"] != "FAILED":
                offering = run_offering_sync(conn, "job:catalogue-sync", sources)
                conn.commit()
            run["summary"] = {"capability": {k: v for k, v in result.items() if k != "report"},
                              "sync_run_id": result.get("sync_run_id"), "offering_status": (offering or {}).get("status")}
            if result["status"] == "FAILED":
                raise RuntimeError(f"catalogue sync run {result.get('sync_run_id')} FAILED validation")
    print(json.dumps({"capability": result, "offering": offering}, default=str, indent=1))
    # identical files record an APPLIED run with an "unchanged" impact, so only
    # a validation failure is a failed execution (and raises the alert): that
    # case leaves through the RuntimeError above, a FAILED register row and a
    # non-zero exit
    return 0


if __name__ == "__main__":
    sys.exit(main())
