"""One offering decision per estimate line (PLAN.md §31.2.8 f; contract AC-16..19).

Precedence: OVERRIDE > HEADER_MATCH > OFF_HEADER_CAPABILITY > NOT_PRODUCTISED
> ENABLING > NEW_ROW. The resolution is written when the line is added and
recomputed only while its revision is editable; a frozen revision's
resolutions, like its attribution, never move.

  OVERRIDE                the builder named a capability for this deal, with a reason
  HEADER_MATCH            the item delivers a capability of one of the deal's offerings
                          (the primary first, then its secondary DELIVERS rows), ranked
                          header-first, primary-first, confidence H > M > L
  OFF_HEADER_CAPABILITY   the item is productised but none of its offerings is on the
                          deal — the cross-offering signal; resolved to its primary
  NOT_PRODUCTISED         a GAP item, with its cluster
  ENABLING                an ENABLING item, on the deal's lead offering if one is set
  NEW_ROW                 a custom line, or an item whose decision is not yet approved
"""
from __future__ import annotations

RANK = {"H": 1, "M": 2, "L": 3}


def header_offerings(db, estimate_id) -> tuple[set[str], str | None]:
    rows = db.execute(
        "SELECT gtm_offering_id, is_lead FROM estimate.estimate_offering WHERE estimate_id = %s", (estimate_id,)
    ).fetchall()
    lead = next((r["gtm_offering_id"] for r in rows if r["is_lead"]), None)
    return {r["gtm_offering_id"] for r in rows}, lead


def _decision(db, si_id: str) -> dict | None:
    return db.execute(
        """
        SELECT l.link_status, l.gtm_offering_id, l.capability_id, l.gap_cluster_id, l.confidence
          FROM mapping.scope_item_offering_link l
         WHERE l.si_id = %s AND l.mapping_status = 'APPROVED'
        """,
        (si_id,),
    ).fetchone()


def _delivers(db, si_id: str, decision: dict) -> list[dict]:
    rows = [{"offering_id": decision["gtm_offering_id"], "capability_id": decision["capability_id"],
             "is_primary": True, "confidence": decision["confidence"]}]
    for x in db.execute(
        """
        SELECT gtm_offering_id AS offering_id, capability_id, confidence
          FROM mapping.scope_item_offering_link_secondary
         WHERE si_id = %s AND link_type = 'DELIVERS' AND mapping_status = 'APPROVED'
         ORDER BY gtm_offering_id, capability_id
        """,
        (si_id,),
    ).fetchall():
        rows.append({**x, "is_primary": False})
    return rows


class UnknownCapability(ValueError):
    """The override names a capability_id that is not in offref.gtm_offering_capability."""


def resolve(db, si_id: str | None, headers: set[str], lead: str | None,
            override_capability_id: str | None = None, override_reason: str | None = None) -> dict:
    """The decision for one line, as a dict ready to store. Raises ValueError
    for an override without a reason (the API's OVERRIDE_NEEDS_REASON) and
    UnknownCapability for an override naming no capability (UNKNOWN_CAPABILITY)."""
    if override_capability_id:
        if not (override_reason or "").strip():
            raise ValueError("override requires a reason")
        cap = db.execute(
            "SELECT gtm_offering_id FROM offref.gtm_offering_capability WHERE capability_id = %s", (override_capability_id,)
        ).fetchone()
        if cap is None:
            raise UnknownCapability(f"{override_capability_id} is not a capability of any of the eight productised offerings.")
        return {"method": "OVERRIDE", "gtm_offering_id": cap["gtm_offering_id"], "capability_id": override_capability_id,
                "gap_cluster_id": None, "override_reason": override_reason.strip()}
    decision = _decision(db, si_id) if si_id else None
    if decision is None:
        return {"method": "NEW_ROW", "gtm_offering_id": None, "capability_id": None, "gap_cluster_id": None, "override_reason": None}
    if decision["link_status"] == "PRODUCTISED":
        d = _delivers(db, si_id, decision)
        d.sort(key=lambda r: (0 if r["offering_id"] in headers else 1, 0 if r["is_primary"] else 1, RANK[r["confidence"]]))
        best = d[0]
        method = "HEADER_MATCH" if best["offering_id"] in headers else "OFF_HEADER_CAPABILITY"
        return {"method": method, "gtm_offering_id": best["offering_id"], "capability_id": best["capability_id"],
                "gap_cluster_id": None, "override_reason": None}
    if decision["link_status"] == "GAP":
        return {"method": "NOT_PRODUCTISED", "gtm_offering_id": None, "capability_id": None,
                "gap_cluster_id": decision["gap_cluster_id"], "override_reason": None}
    return {"method": "ENABLING", "gtm_offering_id": lead, "capability_id": None, "gap_cluster_id": None, "override_reason": None}


def write(db, line_id, resolution: dict) -> dict:
    """Upsert the line's resolution, freezing the display names with it."""
    return db.execute(
        """
        INSERT INTO estimate.estimate_line_offering_resolution
          (line_id, method, gtm_offering_id, offering_name, capability_id, capability_name, gap_cluster_id, override_reason, resolved_at)
        SELECT %(line)s, %(method)s, %(off)s, o.offering_name, %(cap)s, c.capability_name, %(gap)s, %(reason)s, now()
          FROM (SELECT 1) one
          LEFT JOIN offref.gtm_offering o ON o.gtm_offering_id = %(off)s
          LEFT JOIN offref.gtm_offering_capability c ON c.capability_id = %(cap)s
        ON CONFLICT (line_id) DO UPDATE
           SET method = EXCLUDED.method, gtm_offering_id = EXCLUDED.gtm_offering_id, offering_name = EXCLUDED.offering_name,
               capability_id = EXCLUDED.capability_id, capability_name = EXCLUDED.capability_name,
               gap_cluster_id = EXCLUDED.gap_cluster_id, override_reason = EXCLUDED.override_reason, resolved_at = now()
        RETURNING *
        """,
        {"line": line_id, "method": resolution["method"], "off": resolution["gtm_offering_id"],
         "cap": resolution["capability_id"], "gap": resolution["gap_cluster_id"], "reason": resolution["override_reason"]},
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
