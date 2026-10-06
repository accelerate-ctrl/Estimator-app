"""One offering decision per estimate line (PLAN.md §31.2.8 f; §32.4; contract AC-16..19).

Precedence: OVERRIDE > HEADER_MATCH > HEADER_ENABLING > OFF_HEADER_CAPABILITY
> DELIVERY_SERVICE > NOT_PRODUCTISED > ENABLING > NEW_ROW. The resolution is
written when the line is added and recomputed only while its revision is
editable; a frozen revision's resolutions, like its attribution, never move.

  OVERRIDE                the builder named a capability for this deal, with a reason
  HEADER_MATCH            the item delivers a capability of one of the deal's offerings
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

The lead offering is optional (D-M2). Without one, a lead-attributed line
(ENABLING, DELIVERY_SERVICE) goes to the UNALLOCATED bucket so the hours still
sum to the scope total; `bucket` says which of the four columns a line's hours
land in. Every line records `also_serves`: every other offering the item has
a DELIVERS link to — shown on the line, never adding hours.
"""
from __future__ import annotations

RANK = {"H": 1, "M": 2, "L": 3}

BUCKET_OFFERING, BUCKET_UNALLOCATED, BUCKET_NOT_PRODUCTISED, BUCKET_NONE = "OFFERING", "UNALLOCATED", "NOT_PRODUCTISED", "NONE"
LEAD_ATTRIBUTED = ("ENABLING", "DELIVERY_SERVICE")
EDITABLE_REVISION_STATUSES = ("DRAFT", "CALCULATED")   # the same tuple estimates.py holds


def header_offerings(db, estimate_id) -> tuple[set[str], str | None]:
    rows = db.execute(
        "SELECT gtm_offering_id, is_lead FROM estimate.estimate_offering WHERE estimate_id = %s", (estimate_id,)
    ).fetchall()
    lead = next((r["gtm_offering_id"] for r in rows if r["is_lead"]), None)
    return {r["gtm_offering_id"] for r in rows}, lead


def _decision(db, si_id: str) -> dict | None:
    return db.execute(
        """
        SELECT l.link_status, l.gtm_offering_id, l.capability_id, l.gap_cluster_id, l.service_type, l.confidence
          FROM mapping.scope_item_offering_link l
         WHERE l.si_id = %s AND l.mapping_status = 'APPROVED'
        """,
        (si_id,),
    ).fetchone()


def _secondary(db, si_id: str, link_type: str) -> list[dict]:
    return db.execute(
        """
        SELECT gtm_offering_id AS offering_id, capability_id, confidence
          FROM mapping.scope_item_offering_link_secondary
         WHERE si_id = %s AND link_type = %s AND mapping_status = 'APPROVED'
         ORDER BY gtm_offering_id, capability_id
        """,
        (si_id, link_type),
    ).fetchall()


def _delivers(db, si_id: str, decision: dict) -> list[dict]:
    rows = [{"offering_id": decision["gtm_offering_id"], "capability_id": decision["capability_id"],
             "is_primary": True, "confidence": decision["confidence"]}]
    rows += [{**x, "is_primary": False} for x in _secondary(db, si_id, "DELIVERS")]
    return rows


def also_serves(db, si_id: str | None, chosen: str | None) -> list[str]:
    """Every other offering the item builds a capability for (its approved
    DELIVERS links). Recorded on the line; never adds hours."""
    if not si_id:
        return []
    rows = db.execute(
        "SELECT DISTINCT gtm_offering_id FROM mapping.v_scope_item_offering_membership WHERE si_id = %s AND link_type = 'DELIVERS'",
        (si_id,),
    ).fetchall()
    return sorted({r["gtm_offering_id"] for r in rows} - {chosen})


class UnknownCapability(ValueError):
    """The override names a capability_id that is not in offref.gtm_offering_capability."""


def _row(method, offering_id=None, capability_id=None, gap_cluster_id=None, service_type=None, override_reason=None, bucket=None) -> dict:
    if bucket is None:
        bucket = BUCKET_OFFERING if offering_id else (BUCKET_NOT_PRODUCTISED if method == "NOT_PRODUCTISED" else BUCKET_NONE)
    return {"method": method, "gtm_offering_id": offering_id, "capability_id": capability_id, "gap_cluster_id": gap_cluster_id,
            "service_type": service_type, "override_reason": override_reason, "bucket": bucket}


def resolve(db, si_id: str | None, headers: set[str], lead: str | None,
            override_capability_id: str | None = None, override_reason: str | None = None) -> dict:
    """The decision for one line, as a dict ready to store. Raises ValueError
    for an override without a reason (the API's OVERRIDE_NEEDS_REASON) and
    UnknownCapability for an override naming no capability (UNKNOWN_CAPABILITY)."""
    out = _resolve(db, si_id, headers, lead, override_capability_id, override_reason)
    out["also_serves"] = also_serves(db, si_id, out["gtm_offering_id"])
    return out


def _lead_bucket(lead: str | None) -> tuple[str | None, str]:
    return (lead, BUCKET_OFFERING) if lead else (None, BUCKET_UNALLOCATED)


def _resolve(db, si_id, headers, lead, override_capability_id, override_reason) -> dict:
    if override_capability_id:
        if not (override_reason or "").strip():
            raise ValueError("override requires a reason")
        cap = db.execute(
            "SELECT gtm_offering_id FROM offref.gtm_offering_capability WHERE capability_id = %s", (override_capability_id,)
        ).fetchone()
        if cap is None:
            raise UnknownCapability(f"{override_capability_id} is not a capability of any of the eight productised offerings.")
        return _row("OVERRIDE", cap["gtm_offering_id"], override_capability_id, override_reason=override_reason.strip())
    decision = _decision(db, si_id) if si_id else None
    if decision is None:
        return _row("NEW_ROW")
    if decision["link_status"] == "PRODUCTISED":
        d = _delivers(db, si_id, decision)
        if not any(r["offering_id"] in headers for r in d):
            enables = sorted({x["offering_id"] for x in _secondary(db, si_id, "ENABLES")} & headers)
            if enables:
                # a shared foundation on an estimate led by another offering it enables
                return _row("HEADER_ENABLING", lead if lead in enables else enables[0])
        d.sort(key=lambda r: (0 if r["offering_id"] in headers else 1, 0 if r["is_primary"] else 1, RANK[r["confidence"]]))
        best = d[0]
        method = "HEADER_MATCH" if best["offering_id"] in headers else "OFF_HEADER_CAPABILITY"
        return _row(method, best["offering_id"], best["capability_id"])
    if decision["link_status"] == "DELIVERY_SERVICE":
        off, bucket = _lead_bucket(lead)
        return _row("DELIVERY_SERVICE", off, service_type=decision["service_type"], bucket=bucket)
    if decision["link_status"] == "GAP":
        return _row("NOT_PRODUCTISED", gap_cluster_id=decision["gap_cluster_id"])
    off, bucket = _lead_bucket(lead)
    return _row("ENABLING", off, bucket=bucket)


def write(db, line_id, resolution: dict) -> dict:
    """Upsert the line's resolution, freezing the display names with it."""
    return db.execute(
        """
        INSERT INTO estimate.estimate_line_offering_resolution
          (line_id, method, gtm_offering_id, offering_name, capability_id, capability_name, gap_cluster_id,
           service_type, also_serves, bucket, override_reason, resolved_at)
        SELECT %(line)s, %(method)s, %(off)s, o.offering_name, %(cap)s, c.capability_name, %(gap)s,
               %(svc)s, %(also)s::text[], %(bucket)s, %(reason)s, now()
          FROM (SELECT 1) one
          LEFT JOIN offref.gtm_offering o ON o.gtm_offering_id = %(off)s
          LEFT JOIN offref.gtm_offering_capability c ON c.capability_id = %(cap)s
        ON CONFLICT (line_id) DO UPDATE
           SET method = EXCLUDED.method, gtm_offering_id = EXCLUDED.gtm_offering_id, offering_name = EXCLUDED.offering_name,
               capability_id = EXCLUDED.capability_id, capability_name = EXCLUDED.capability_name,
               gap_cluster_id = EXCLUDED.gap_cluster_id, service_type = EXCLUDED.service_type,
               also_serves = EXCLUDED.also_serves, bucket = EXCLUDED.bucket,
               override_reason = EXCLUDED.override_reason, resolved_at = now()
        RETURNING *
        """,
        {"line": line_id, "method": resolution["method"], "off": resolution["gtm_offering_id"],
         "cap": resolution["capability_id"], "gap": resolution["gap_cluster_id"], "svc": resolution.get("service_type"),
         "also": list(resolution.get("also_serves") or []), "bucket": resolution.get("bucket") or BUCKET_NONE,
         "reason": resolution["override_reason"]},
    ).fetchone()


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
          LEFT JOIN estimate.estimate_line_offering_resolution r ON r.line_id = l.line_id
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
                 LEFT JOIN estimate.estimate_line_offering_resolution x ON x.line_id = l.line_id
                WHERE l.revision_id = %s AND l.si_id = %s""", (rev["revision_id"], si_id)).fetchall():
            if line["method"] == "OVERRIDE":
                continue
            write(db, line["line_id"], resolve(db, si_id, headers, lead))
            n += 1
    return n
