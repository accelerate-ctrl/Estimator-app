"""Data-quality screen: the thirteen dq views, with counts, for owner routing.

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
    # the direct offering link (migration 0016): the catalogue's own
    # "items without offering" view stays in the database for validation.sql
    # and is no longer a quality signal — the decision is the link
    "v_items_without_offering_link",
    "v_offering_link_contradicts_catalogue",
    # the v5.2 re-base (migration 0019): a gap decision on a retired cluster,
    # a link outside the offering's GTM tech stack
    "v_offering_link_on_inactive_gap",
    "v_offering_link_off_stack",
    "v_classification_overrides_bridge",
    "v_pending_review",
    "v_l4_duplicate_triples",
    "v_failed_sync_runs",
]

ROW_CAP = 1000


@router.get("/data-quality")
def data_quality(view: str | None = None, limit: int = Query(50, ge=1, le=500), offset: int = Query(0, ge=0),
                 rows_per_view: int | None = Query(None, ge=1, le=ROW_CAP),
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
    # THE ALL-VIEWS BRANCH HAS ITS OWN KNOB, and that is not fussiness.
    #
    # It used to ignore `limit` entirely and run LIMIT {ROW_CAP} across ten
    # views, so the MCP tool — which advertises "Rows per view, default 20" and
    # "a first page of each" — could pull ten thousand rows in one call. The
    # first fix was to honour `limit` here. That was wrong in the other
    # direction: `limit` defaults to 50, "not supplied" is indistinguishable
    # from "50", and the Data Quality screen asks with no query string at all
    # and then pages CLIENT-side over what it got. So the screen silently lost
    # 95% of its rows — 50 of 916 pending-review rows, with the true count
    # printed beside it (PLAN.md §25.5).
    #
    # `limit` is the single-view page size. `rows_per_view` is how much of each
    # view the all-views answer carries, and it defaults to the cap rather than
    # to a page, because that is what this shape of the endpoint is for. The
    # connector passes it; the screen does not need to.
    per_view = rows_per_view if rows_per_view is not None else ROW_CAP
    result = {}
    for name in DQ_VIEWS:
        rows = db.execute(f"SELECT * FROM dq.{name} LIMIT %s", (per_view,)).fetchall()  # noqa: S608 — fixed identifier list
        count = db.execute(f"SELECT count(*) AS n FROM dq.{name}").fetchone()["n"]  # noqa: S608
        result[name] = {"count": count, "rows": rows}
    return result
