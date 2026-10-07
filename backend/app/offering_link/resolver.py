"""One offering decision per estimate line, from the mapping of record alone (PLAN.md §43; §31.2.8 f; §33.5).

Precedence: OVERRIDE > OF_RECORD > DELIVERY_SERVICE > NOT_PRODUCTISED > ENABLING > NEW_ROW.

  OVERRIDE          the builder named a target for this line, with a reason — a capability,
                    or a Data Modernization data product; explicit, reasoned, visible
  OF_RECORD         the item's primary approved offering and capability (and data product)
  DELIVERY_SERVICE  engagement work (training, testing, discovery, ...), with its service
                    type; no offering, its own row in the hours table
  NOT_PRODUCTISED   a GAP item, with its cluster — the IP signal
  ENABLING          platform set-up, under no offering; its own row
  NEW_ROW           a custom line, or an item whose decision is not yet approved

Whichever rail found the Scope Item — Platform, Capability or Offering — the line
carries the same answer: there is no deal header, no lead offering and no
"not among this deal's offerings" (the header-dependent methods HEADER_MATCH /
HEADER_ENABLING / OFF_HEADER_CAPABILITY survive only as history on superseded
revisions, and the labels still print them). Every line records `also_serves`:
every other offering the item has a DELIVERS link to — shown, never adding hours.

The resolution is written when the line is added and FOLLOWS THE MAPPING OF
RECORD while its revision is editable (DRAFT / CALCULATED): a decision approved,
replaced or re-linked re-resolves the item's lines, a new revision re-resolves
what it carries forward, and `repair_editable_revisions` re-resolves every
editable revision on every deploy (§42). A SUPERSEDED revision's rows never
move; where one holds no answer and the record now has one, the screens and
the workbook print the current answer, marked, and write nothing.
offering.v_line_sync_violations (0023) asserts the invariant.
"""
from __future__ import annotations

RANK = {"H": 1, "M": 2, "L": 3}

BUCKET_OFFERING, BUCKET_UNALLOCATED, BUCKET_NOT_PRODUCTISED, BUCKET_NONE = "OFFERING", "UNALLOCATED", "NOT_PRODUCTISED", "NONE"
LEAD_ATTRIBUTED = ("ENABLING", "DELIVERY_SERVICE")
EDITABLE_REVISION_STATUSES = ("DRAFT", "CALCULATED")   # the same tuple estimates.py holds


def _decision(db, si_id: str) -> dict | None:
    return db.execute(
        """
        SELECT m.status, m.offering_id, m.sub_offering_id, m.capability_id, m.gap_cluster_id, m.service_type, m.confidence
          FROM offering.scope_item_mapping m
         WHERE m.si_id = %s AND m.mapping_status = 'APPROVED'
        """,
        (si_id,),
    ).fetchone()


def _links(db, si_id: str, link_type: str) -> list[dict]:
    """The item's APPROVED links of one kind that are not its primary."""
    return db.execute(
        """
        SELECT offering_id, sub_offering_id, capability_id, confidence
          FROM offering.scope_item_link
         WHERE si_id = %s AND link_type = %s AND mapping_status = 'APPROVED' AND NOT is_primary
         ORDER BY offering_id, sub_offering_id, capability_id
        """,
        (si_id, link_type),
    ).fetchall()


def _delivers(db, si_id: str, decision: dict) -> list[dict]:
    rows = [{"offering_id": decision["offering_id"], "sub_offering_id": decision["sub_offering_id"],
             "capability_id": decision["capability_id"], "is_primary": True, "confidence": decision["confidence"]}]
    rows += [{**x, "is_primary": False} for x in _links(db, si_id, "DELIVERS")]
    return rows


def also_serves(db, si_id: str | None, chosen: str | None) -> list[str]:
    """Every other offering the item builds a target for (its approved
    DELIVERS links). Recorded on the line; never adds hours."""
    if not si_id:
        return []
    rows = db.execute(
        "SELECT DISTINCT offering_id FROM offering.v_membership WHERE si_id = %s AND link_type = 'DELIVERS'",
        (si_id,),
    ).fetchall()
    return sorted({r["offering_id"] for r in rows} - {chosen})


class UnknownCapability(ValueError):
    """The override names a target that is neither a capability nor a data-product offering."""


def _row(method, offering_id=None, capability_id=None, gap_cluster_id=None, service_type=None, override_reason=None, bucket=None,
         sub_offering_id=None) -> dict:
    if bucket is None:
        bucket = BUCKET_OFFERING if offering_id else (BUCKET_NOT_PRODUCTISED if method == "NOT_PRODUCTISED" else BUCKET_NONE)
    return {"method": method, "offering_id": offering_id, "gtm_offering_id": offering_id, "sub_offering_id": sub_offering_id,
            "capability_id": capability_id, "gap_cluster_id": gap_cluster_id,
            "service_type": service_type, "override_reason": override_reason, "bucket": bucket}


def resolve(db, si_id: str | None, override_capability_id: str | None = None, override_reason: str | None = None) -> dict:
    """The decision for one line, as a dict ready to store. Raises ValueError
    for an override without a reason (the API's OVERRIDE_NEEDS_REASON) and
    UnknownCapability for an override naming no target (UNKNOWN_CAPABILITY).
    `override_capability_id` is a target id: a capability, or a data product."""
    out = _resolve(db, si_id, override_capability_id, override_reason)
    out["also_serves"] = also_serves(db, si_id, out["offering_id"])
    return out


def _resolve(db, si_id, override_target_id, override_reason) -> dict:
    if override_target_id:
        if not (override_reason or "").strip():
            raise ValueError("override requires a reason")
        tgt = db.execute(
            "SELECT offering_id, sub_offering_id, capability_id FROM offering.v_target WHERE target_id = %s", (override_target_id,)
        ).fetchone()
        if tgt is None:
            raise UnknownCapability(f"{override_target_id} is neither a capability of the eight productised offerings nor a Data Modernization data product.")
        return _row("OVERRIDE", tgt["offering_id"], tgt["capability_id"], override_reason=override_reason.strip(), sub_offering_id=tgt["sub_offering_id"])
    decision = _decision(db, si_id) if si_id else None
    if decision is None:
        return _row("NEW_ROW")
    if decision["status"] == "PRODUCTISED":
        # the primary of record: the decision row itself; the secondaries are also_serves
        return _row("OF_RECORD", decision["offering_id"], decision["capability_id"], sub_offering_id=decision["sub_offering_id"])
    if decision["status"] == "DELIVERY_SERVICE":
        return _row("DELIVERY_SERVICE", service_type=decision["service_type"], bucket=BUCKET_NONE)
    if decision["status"] == "GAP":
        return _row("NOT_PRODUCTISED", gap_cluster_id=decision["gap_cluster_id"])
    return _row("ENABLING", bucket=BUCKET_NONE)


RESOLUTION_COLUMNS = """r.line_id, r.method, r.offering_id, r.offering_id AS gtm_offering_id, r.offering_name,
       r.sub_offering_id, r.sub_offering_id AS data_product_offering_id, r.data_product_offering_name,
       r.capability_id, r.capability_name, r.gap_cluster_id, g.candidate_offering AS gap_candidate_offering,
       r.service_type, r.also_serves, r.bucket, r.override_reason, r.resolved_at"""
RESOLUTION_FROM = "FROM offering.estimate_line_resolution r LEFT JOIN offering.gap_cluster g ON g.gap_cluster_id = r.gap_cluster_id"


def write(db, line_id, resolution: dict) -> dict:
    """Upsert the line's resolution, freezing the display names with it."""
    db.execute(
        """
        INSERT INTO offering.estimate_line_resolution
          (line_id, method, offering_id, offering_name, sub_offering_id, data_product_offering_name, capability_id, capability_name,
           gap_cluster_id, service_type, also_serves, bucket, override_reason, resolved_at)
        SELECT %(line)s, %(method)s, %(off)s, o.offering_name, %(sub)s, so.offering_name, %(cap)s, c.capability_name, %(gap)s,
               %(svc)s, %(also)s::text[], %(bucket)s, %(reason)s, now()
          FROM (SELECT 1) one
          LEFT JOIN offering.offering o ON o.offering_id = %(off)s
          LEFT JOIN offering.offering so ON so.offering_id = %(sub)s
          LEFT JOIN offering.offering_capability c ON c.capability_id = %(cap)s
        ON CONFLICT (line_id) DO UPDATE
           SET method = EXCLUDED.method, offering_id = EXCLUDED.offering_id, offering_name = EXCLUDED.offering_name,
               sub_offering_id = EXCLUDED.sub_offering_id, data_product_offering_name = EXCLUDED.data_product_offering_name,
               capability_id = EXCLUDED.capability_id, capability_name = EXCLUDED.capability_name,
               gap_cluster_id = EXCLUDED.gap_cluster_id, service_type = EXCLUDED.service_type,
               also_serves = EXCLUDED.also_serves, bucket = EXCLUDED.bucket,
               override_reason = EXCLUDED.override_reason, resolved_at = now()
        """,
        {"line": line_id, "method": resolution["method"], "off": resolution["offering_id"], "sub": resolution.get("sub_offering_id"),
         "cap": resolution["capability_id"], "gap": resolution["gap_cluster_id"], "svc": resolution.get("service_type"),
         "also": list(resolution.get("also_serves") or []), "bucket": resolution.get("bucket") or BUCKET_NONE,
         "reason": resolution["override_reason"]},
    )
    return db.execute(f"SELECT {RESOLUTION_COLUMNS} {RESOLUTION_FROM} WHERE r.line_id = %s", (line_id,)).fetchone()  # noqa: S608


def resolve_line(db, line: dict, override_capability_id=None, override_reason=None) -> dict:
    return write(db, line["line_id"], resolve(db, line["si_id"], override_capability_id, override_reason))


def resolve_revision(db, revision_id, keep_overrides: bool = True) -> int:
    """Recompute every line of an EDITABLE revision against the mapping of
    record. A line the builder overrode keeps its override."""
    lines = db.execute(
        """
        SELECT l.line_id, l.si_id, r.method AS current_method, r.capability_id AS current_capability, r.override_reason
          FROM estimate.estimate_line l
          LEFT JOIN offering.estimate_line_resolution r ON r.line_id = l.line_id
         WHERE l.revision_id = %s ORDER BY l.line_no
        """,
        (revision_id,),
    ).fetchall()
    n = 0
    for line in lines:
        if keep_overrides and line["current_method"] == "OVERRIDE":
            continue
        write(db, line["line_id"], resolve(db, line["si_id"]))
        n += 1
    return n


def refresh_attribution(db, revision_id, si_id: str | None = None) -> None:
    """The frozen offering attribution of an EDITABLE revision's library lines
    follows the mapping of record (PLAN.md §40, §41 E7): the lines of one item,
    or every GSIM line of the revision. Never called for a frozen revision; 0022
    would refuse it anyway."""
    db.execute(
        """
        DELETE FROM estimate.estimate_line_offering_attribution a
         USING estimate.estimate_line l
         WHERE a.line_id = l.line_id AND l.revision_id = %(rev)s AND l.line_kind = 'GSIM'
           AND (%(si)s::text IS NULL OR l.si_id = %(si)s)
        """, {"rev": revision_id, "si": si_id})
    db.execute(
        """
        INSERT INTO estimate.estimate_line_offering_attribution (line_id, release_id, offering_id, offering_name, is_primary, mapping_basis)
        SELECT l.line_id, r.release_id, o.offering_id, o.offering_name, o.is_primary, o.mapping_basis
          FROM estimate.estimate_line l
          JOIN offering.v_rail o ON o.si_id = l.si_id
          CROSS JOIN capref.capability_release r
         WHERE r.is_current AND l.revision_id = %(rev)s AND l.line_kind = 'GSIM'
           AND (%(si)s::text IS NULL OR l.si_id = %(si)s)
        """, {"rev": revision_id, "si": si_id})


def refresh_capability_attribution(db, revision_id, si_id: str | None = None) -> None:
    """The frozen catalogue attribution (sub-capabilities) of an EDITABLE
    revision's library lines follows the capability rail (PLAN.md §43): the
    same view the line was frozen from when it was added."""
    db.execute(
        """
        DELETE FROM estimate.estimate_line_capability_attribution a
         USING estimate.estimate_line l
         WHERE a.line_id = l.line_id AND l.revision_id = %(rev)s AND l.line_kind = 'GSIM'
           AND (%(si)s::text IS NULL OR l.si_id = %(si)s)
        """, {"rev": revision_id, "si": si_id})
    db.execute(
        """
        INSERT INTO estimate.estimate_line_capability_attribution
        SELECT l.line_id, c.release_id, c.l1_key, c.l1_name, c.sub_cap_id, c.sub_cap_name, c.l3_id
          FROM estimate.estimate_line l
          JOIN mapping.v_scope_item_capability c ON c.si_id = l.si_id
          JOIN capref.capability_release r ON r.release_id = c.release_id AND r.is_current
         WHERE l.revision_id = %(rev)s AND l.line_kind = 'GSIM'
           AND (%(si)s::text IS NULL OR l.si_id = %(si)s)
        """, {"rev": revision_id, "si": si_id})


def catalogue_changed(db) -> int:
    """After a capability-catalogue decision (a Platform, Group or item bridge, a
    classification, a hand mapping): every editable revision's library lines
    re-freeze their sub-capabilities from the rail, so the Capability filter and
    the line never disagree (PLAN.md §43). Returns the revisions touched."""
    revs = db.execute(
        "SELECT revision_id FROM estimate.estimate_revision WHERE status = ANY(%s)", (list(EDITABLE_REVISION_STATUSES),)).fetchall()
    for rev in revs:
        refresh_capability_attribution(db, rev["revision_id"])
    return len(revs)


def repair_editable_revisions(db) -> dict:
    """Every EDITABLE revision's lines re-resolved against the mapping of record,
    overrides kept, attribution refreshed (PLAN.md §42). Run by the database
    gate on every deploy, after the offering loader: a decision the loader or a
    bulk approval changed reaches the lines without waiting for a header edit.
    Returns what moved, so the gate's log says so."""
    before = db.execute(
        """
        SELECT count(*) AS n
          FROM estimate.estimate_line l
          JOIN estimate.estimate_revision r ON r.revision_id = l.revision_id
          LEFT JOIN offering.estimate_line_resolution x ON x.line_id = l.line_id
         WHERE r.status = ANY(%s) AND l.line_kind = 'GSIM' AND (x.line_id IS NULL OR x.method = 'NEW_ROW')
        """, (list(EDITABLE_REVISION_STATUSES),)).fetchone()["n"]
    revs = db.execute(
        "SELECT revision_id FROM estimate.estimate_revision WHERE status = ANY(%s) ORDER BY created_at",
        (list(EDITABLE_REVISION_STATUSES),)).fetchall()
    lines = 0
    for rev in revs:
        lines += resolve_revision(db, rev["revision_id"])
        refresh_attribution(db, rev["revision_id"])
        refresh_capability_attribution(db, rev["revision_id"])
    after = db.execute(
        """
        SELECT count(*) AS n
          FROM estimate.estimate_line l
          JOIN estimate.estimate_revision r ON r.revision_id = l.revision_id
          LEFT JOIN offering.estimate_line_resolution x ON x.line_id = l.line_id
         WHERE r.status = ANY(%s) AND l.line_kind = 'GSIM' AND (x.line_id IS NULL OR x.method = 'NEW_ROW')
        """, (list(EDITABLE_REVISION_STATUSES),)).fetchone()["n"]
    sync = db.execute("SELECT count(*) AS n FROM offering.v_line_sync_violations").fetchone()["n"]
    return {"editable_revisions": len(revs), "lines_resolved": lines,
            "library_lines_unresolved_before": before, "library_lines_unresolved_after": after,
            "line_sync_violations_after": sync}


def describe(db, resolution: dict) -> dict:
    """A resolution dict with the display names the stored row would carry —
    for an answer that is printed, not written."""
    names = db.execute(
        """
        SELECT o.offering_name, so.offering_name AS data_product_offering_name, c.capability_name, g.candidate_offering AS gap_candidate_offering
          FROM (SELECT 1) one
          LEFT JOIN offering.offering o ON o.offering_id = %(off)s
          LEFT JOIN offering.offering so ON so.offering_id = %(sub)s
          LEFT JOIN offering.offering_capability c ON c.capability_id = %(cap)s
          LEFT JOIN offering.gap_cluster g ON g.gap_cluster_id = %(gap)s
        """,
        {"off": resolution.get("offering_id"), "sub": resolution.get("sub_offering_id"),
         "cap": resolution.get("capability_id"), "gap": resolution.get("gap_cluster_id")},
    ).fetchone()
    return {**resolution, **names, "data_product_offering_id": resolution.get("sub_offering_id"), "resolved_at": None}


def effective_resolution(db, line: dict, stored: dict | None, revision_status: str) -> dict | None:
    """What the screens and the workbook print for a line (PLAN.md §42).

    An editable revision prints its stored row: the repair and the decision
    paths keep it current. A SUPERSEDED revision's rows are history and never
    move — but where a library line holds no answer (no row, or NEW_ROW because
    its decision was not yet approved when the line was added) and the mapping
    of record now has one, printing "not resolved" would be false. The current
    answer is printed instead, marked `from_current_record`, and nothing is
    written."""
    if stored is not None and stored.get("method") not in (None, "NEW_ROW"):
        return stored
    if line.get("line_kind") != "GSIM" or not line.get("si_id") or revision_status in EDITABLE_REVISION_STATUSES:
        return stored
    current = resolve(db, line["si_id"])
    if current["method"] == "NEW_ROW":
        return stored
    return {**describe(db, current), "from_current_record": True}


def hours_by_offering_from_lines(lines: list[dict]) -> list[dict]:
    """The same table estimates._hours_by_offering computes in SQL, from lines
    whose `offering_resolution` has been passed through effective_resolution —
    used when a superseded revision prints answers it does not store."""
    from decimal import Decimal
    rows: dict = {}
    for line in lines:
        r = line.get("offering_resolution") or {}
        m = r.get("method")
        if m in ("OF_RECORD", "OVERRIDE", "HEADER_MATCH", "OFF_HEADER_CAPABILITY", "HEADER_ENABLING") and r.get("offering_id"):
            key, label = r["offering_id"], r.get("offering_name") or r["offering_id"]
        elif m == "ENABLING":
            key, label = "ENABLING", "Enabling (platform set-up)"
        elif m == "DELIVERY_SERVICE":
            key, label = "DELIVERY_SERVICES", "Delivery services"
        elif m == "NOT_PRODUCTISED":
            key, label = "NOT_PRODUCTISED", "Offering gap (IP signal)"
        else:
            key, label = "NOT_RESOLVED", "Not resolved to an offering"
        row = rows.setdefault(key, {"bucket": key, "label": label, "hours": Decimal(0), "lines": 0})
        hours = line.get("current_hours", line.get("resolved_hours"))
        row["hours"] += Decimal(str(hours)) if hours is not None else Decimal(0)
        row["lines"] += 1
    order = {"ENABLING": 1, "DELIVERY_SERVICES": 2, "NOT_PRODUCTISED": 3, "NOT_RESOLVED": 4}
    return sorted(rows.values(), key=lambda r: (order.get(r["bucket"], 0), -r["hours"], r["label"]))


def resolve_editable_revisions_for_item(db, si_id: str) -> int:
    """After a decision for one item changes (a ledger row applied, a ruling),
    re-resolve its lines in EDITABLE revisions only; frozen ones keep theirs."""
    rows = db.execute(
        """
        SELECT DISTINCT r.revision_id
          FROM estimate.estimate_line l JOIN estimate.estimate_revision r ON r.revision_id = l.revision_id
         WHERE l.si_id = %s AND r.status = ANY(%s)
        """,
        (si_id, list(EDITABLE_REVISION_STATUSES)),
    ).fetchall()
    n = 0
    for rev in rows:
        for line in db.execute(
            """SELECT l.line_id, l.si_id, x.method FROM estimate.estimate_line l
                 LEFT JOIN offering.estimate_line_resolution x ON x.line_id = l.line_id
                WHERE l.revision_id = %s AND l.si_id = %s""", (rev["revision_id"], si_id)).fetchall():
            if line["method"] == "OVERRIDE":
                continue
            write(db, line["line_id"], resolve(db, si_id))
            n += 1
        # the attribution follows the decision too, in editable revisions only (PLAN.md §40, §41 E7)
        refresh_attribution(db, rev["revision_id"], si_id)
    return n
