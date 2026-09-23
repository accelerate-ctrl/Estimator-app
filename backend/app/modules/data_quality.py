"""Data-quality screen: the ten dq views, with counts, for owner routing.

Navigation access is GSIM Steward and above (UI brief §4); blanks are
reported, never filled.
"""
from fastapi import APIRouter, Depends, HTTPException, Query

from ..db import get_db
from ..identity import GOVERNED, require_roles

router = APIRouter(tags=["data-quality"])

DQ_VIEWS = [
    "v_blank_estimating_factor",
    "v_si_prefix_platform_mismatch",
    "v_platforms_without_l3",
    "v_groups_without_l4",
    "v_items_without_capability",
    "v_items_without_offering",
    "v_classification_overrides_bridge",
    "v_pending_review",
    "v_l4_duplicate_triples",
    "v_failed_sync_runs",
]

ROW_CAP = 1000


@router.get("/data-quality")
def data_quality(view: str | None = None, limit: int = Query(50, ge=1, le=500), offset: int = Query(0, ge=0),
                 db=Depends(get_db), user=Depends(require_roles(*GOVERNED))):
    """Every view with its count and a first page of `limit` rows; or, with `view=`,
    one view paged — the console's table pages the database, not the browser
    (PLAN.md §19.3). A view name outside the fixed list is refused."""
    if view is not None:
        if view not in DQ_VIEWS:
            raise HTTPException(status_code=404, detail={"code": "UNKNOWN_VIEW", "rule": "No such data quality view."})
        count = db.execute(f"SELECT count(*) AS n FROM dq.{view}").fetchone()["n"]  # noqa: S608 — fixed identifier list
        rows = db.execute(f"SELECT * FROM dq.{view} LIMIT %s OFFSET %s", (limit, offset)).fetchall()  # noqa: S608
        return {"view": view, "total": count, "limit": limit, "offset": offset, "rows": rows}
    # `limit` is honoured here as well as in the single-view branch above. It
    # used to be ignored for the all-views answer, which ran LIMIT {ROW_CAP} —
    # a thousand rows — across ten views, so a request for one row per view
    # could return ten thousand. The MCP tool that wraps this advertises "Rows
    # per view" and "a first page of each", and the contract test cannot catch
    # a parameter the route accepts and discards: it checks only that a tool
    # never declares a field the route REJECTS (PLAN.md §25).
    result = {}
    for name in DQ_VIEWS:
        rows = db.execute(f"SELECT * FROM dq.{name} LIMIT %s", (min(limit, ROW_CAP),)).fetchall()  # noqa: S608 — fixed identifier list
        count = db.execute(f"SELECT count(*) AS n FROM dq.{name}").fetchone()["n"]  # noqa: S608
        result[name] = {"count": count, "rows": rows}
    return result
