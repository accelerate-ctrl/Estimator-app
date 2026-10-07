"""One offering decision per estimate line (PLAN.md §31.2.8 f; §32.4; §33.5; contract AC-16..19).

Precedence: OVERRIDE > HEADER_MATCH > HEADER_ENABLING > OFF_HEADER_CAPABILITY
> DELIVERY_SERVICE > NOT_PRODUCTISED > ENABLING > NEW_ROW. The resolution is
written when the line is added and recomputed only while its revision is
editable; a frozen revision's resolutions, like its attribution, never move.

  OVERRIDE                the builder named a target for this deal, with a reason — a
                          capability, or a Data Modernization data product
  HEADER_MATCH            the item delivers a target of one of the deal's offerings
                          (the primary first, then its secondary DELIVERS rows), ranked
                          header-first, primary-first, confidence H > M > L
  HEADER_ENABLING         the item delivers for offerings NOT on the deal but ENABLES one
                          that is — a shared foundation (the FSC financial-account model
                          on a deal led by Digital Lending); attributed to the lead when
                          the lead is among them, else the first enabled header offering
  OFF_HEADER_CAPABILITY   the item is productised but none of its offerings is on the
                          deal — the cross-offering signal; resolved to its primary
  DELIVERY_SERVICE        engagement work (training, testing, discovery, ...) under the
                          lead offering, with its service type; never a capability
  NOT_PRODUCTISED         a GAP item, with its cluster
  ENABLING                an ENABLING item, on the deal's lead offering
  NEW_ROW                 a custom line, or an item whose decision is not yet approved

The three fields are stored apart: offering, data-product offering (Data
Modernization only), capability. The lead offering is optional (D-M2).
Without one, a lead-attributed line (ENABLING, DELIVERY_SERVICE) goes to the
UNALLOCATED bucket so the hours still sum to the scope total; `bucket` says
which of the four columns a line's hours land in. Every line records
`also_serves`: every other offering the item has a DELIVERS link to — shown on
the line, never adding hours.
"""
from __future__ import annotations

RANK = {"H": 1, "M": 2, "L": 3}

BUCKET_OFFERING, BUCKET_UNALLOCATED, BUCKET_NOT_PRODUCTISED, BUCKET_NONE = "OFFERING", "UNALLOCATED", "NOT_PRODUCTISED", "NONE"
LEAD_ATTRIBUTED = ("ENABLING", "DELIVERY_SERVICE")
EDITABLE_REVISION_STATUSES = ("DRAFT", "CALCULATED")   # the same tuple estimates.py holds


def header_offerings(db, estimate_id) -> tuple[set[str], str | None]:
    rows = db.execute(
        "SELECT offering_id, is_lead FROM offering.estimate_deal_offering WHERE estimate_id = %s", (estimate_id,)
    ).fetchall()
    lead = next((r["offering_id"] for r in rows if r["is_lead"]), None)
    return {r["offering_id"] for r in rows}, lead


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


def resolve(db, si_id: str | None, headers: set[str], lead: str | None,
            override_capability_id: str | None = None, override_reason: str | None = None) -> dict:
    """The decision for one line, as a dict ready to store. Raises ValueError
    for an override without a reason (the API's OVERRIDE_NEEDS_REASON) and
    UnknownCapability for an override naming no target (UNKNOWN_CAPABILITY).
    `override_capability_id` is a target id: a capability, or a data product."""
    out = _resolve(db, si_id, headers, lead, override_capability_id, override_reason)
    out["also_serves"] = also_serves(db, si_id, out["offering_id"])
    return out


def _lead_bucket(lead: str | None) -> tuple[str | None, str]:
    return (lead, BUCKET_OFFERING) if lead else (None, BUCKET_UNALLOCATED)


def _resolve(db, si_id, headers, lead, override_target_id, override_reason) -> dict:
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
        d = _delivers(db, si_id, decision)
        if not any(r["offering_id"] in headers for r in d):
            enables = sorted({x["offering_id"] for x in _links(db, si_id, "ENABLES")} & headers)
            if enables:
                # a shared foundation on an estimate led by another offering it enables
                return _row("HEADER_ENABLING", lead if lead in enables else enables[0])
        d.sort(key=lambda r: (0 if r["offering_id"] in headers else 1, 0 if r["is_primary"] else 1, RANK[r["confidence"]]))
        best = d[0]
        method = "HEADER_MATCH" if best["offering_id"] in headers else "OFF_HEADER_CAPABILITY"
        return _row(method, best["offering_id"], best["capability_id"], sub_offering_id=best["sub_offering_id"])
    if decision["status"] == "DELIVERY_SERVICE":
        off, bucket = _lead_bucket(lead)
        return _row("DELIVERY_SERVICE", off, service_type=decision["service_type"], bucket=bucket)
    if decision["status"] == "GAP":
        return _row("NOT_PRODUCTISED", gap_cluster_id=decision["gap_cluster_id"])
    off, bucket = _lead_bucket(lead)
    return _row("ENABLING", off, bucket=bucket)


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


def resolve_line(db, line: dict, estimate_id, override_capability_id=None, override_reason=None) -> dict:
    headers, lead = header_offerings(db, estimate_id)
    res = resolve(db, line["si_id"], headers, lead, override_capability_id, override_reason)
    return write(db, line["line_id"], res)


def resolve_revision(db, revision_id, estimate_id, keep_overrides: bool = True) -> int:
    """Recompute every line of an EDITABLE revision — when the deal's offerings
    change. A line the builder overrode keeps its override."""
    headers, lead = header_offerings(db, estimate_id)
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
        write(db, line["line_id"], resolve(db, line["si_id"], headers, lead))
        n += 1
    return n


def resolve_editable_revisions_for_item(db, si_id: str) -> int:
    """After a decision for one item changes (a ledger row applied, a ruling),
    re-resolve its lines in EDITABLE revisions only; frozen ones keep theirs."""
    rows = db.execute(
        """
        SELECT DISTINCT r.revision_id, r.estimate_id
          FROM estimate.estimate_line l JOIN estimate.estimate_revision r ON r.revision_id = l.revision_id
         WHERE l.si_id = %s AND r.status = ANY(%s)
        """,
        (si_id, list(EDITABLE_REVISION_STATUSES)),
    ).fetchall()
    n = 0
    for rev in rows:
        headers, lead = header_offerings(db, rev["estimate_id"])
        for line in db.execute(
            """SELECT l.line_id, l.si_id, x.method FROM estimate.estimate_line l
                 LEFT JOIN offering.estimate_line_resolution x ON x.line_id = l.line_id
                WHERE l.revision_id = %s AND l.si_id = %s""", (rev["revision_id"], si_id)).fetchall():
            if line["method"] == "OVERRIDE":
                continue
            write(db, line["line_id"], resolve(db, si_id, headers, lead))
            n += 1
        # the attribution follows the decision too, in editable revisions only (PLAN.md §40, §41 E7):
        # a draft line's "also builds for" must not name the membership of a decision that is gone
        db.execute(
            """
            DELETE FROM estimate.estimate_line_offering_attribution a
             USING estimate.estimate_line l
             WHERE a.line_id = l.line_id AND l.revision_id = %s AND l.si_id = %s AND l.line_kind = 'GSIM'
            """, (rev["revision_id"], si_id))
        db.execute(
            """
            INSERT INTO estimate.estimate_line_offering_attribution (line_id, release_id, offering_id, offering_name, is_primary, mapping_basis)
            SELECT l.line_id, r.release_id, o.offering_id, o.offering_name, o.is_primary, o.mapping_basis
              FROM estimate.estimate_line l
              JOIN offering.v_rail o ON o.si_id = l.si_id
              CROSS JOIN capref.capability_release r
             WHERE r.is_current AND l.revision_id = %s AND l.si_id = %s AND l.line_kind = 'GSIM'
            """, (rev["revision_id"], si_id))
    return n
