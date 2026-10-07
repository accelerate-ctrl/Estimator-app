"""Data-quality screen: the dq views and the offering layer's own, with counts, for owner routing.

Navigation access is GSIM Steward and above (UI brief §4); blanks are
reported, never filled.
"""
from fastapi import APIRouter, Depends, HTTPException, Query

from ..db import get_db
from ..identity import GOVERNED, require_roles

router = APIRouter(tags=["data-quality"])

# view name -> schema. The offering layer (0015 + 0016, PLAN.md §33) keeps its
# quality views in schema offering; dq is the catalogue side's and is never
# touched by it. The names stay unique across the two schemas.
DQ_VIEWS = {
    "v_blank_estimating_factor": "dq",
    "v_si_prefix_platform_mismatch": "dq",
    "v_platforms_without_l3": "dq",
    "v_groups_without_l4": "dq",
    "v_items_without_capability": "dq",
    # the offering layer: a published item with no decision in any state (the
    # reviewer's worklist after a publication the linker could not place), an
    # approved productised decision the catalogue's own derivation does not
    # align with yet (the catalogue steward's worklist, PLAN.md §37), a gap
    # decision on a retired cluster, a link outside the offering's GTM tech
    # stack, and the two relationship views that must stay empty
    "v_dq_items_without_decision": "offering",
    "v_dq_catalogue_to_align": "offering",
    "v_dq_alignment_unsupported": "offering",
    "v_dq_on_inactive_gap": "offering",
    "v_dq_off_stack": "offering",
    "v_relationship_violations": "offering",
    "v_mapping_link_mismatch": "offering",
    "v_integrity_violations": "offering",
    "v_line_sync_violations": "offering",
    "v_lines_behind_the_master": "dq",
    "v_delivery_service_disagreement": "offering",
    "v_classification_overrides_bridge": "dq",
    # PLAN.md §45 (0024): amendments to the catalogue's offering matrix awaiting the
    # catalogue steward (ADD/REMOVE rows still PROPOSED)
    "v_offering_matrix_amendments_pending": "mapping",
    # QA 2026-10-07 (PLAN.md §41): narrowing a catalogue release left behind (no silent
    # inheritance), blank strings where NULL is the rule, natural keys that differ only by
    # case or spacing, and linkage rows approved at a release that is no longer current
    "v_items_narrowing_pending": "dq",
    "v_blank_strings": "dq",
    "v_natural_key_variants": "dq",
    "v_linkage_at_stale_release": "dq",
    "v_pending_review": "dq",
    "v_l4_duplicate_triples": "dq",
    "v_failed_sync_runs": "dq",
}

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
        schema = DQ_VIEWS[view]
        count = db.execute(f"SELECT count(*) AS n FROM {schema}.{view}").fetchone()["n"]  # noqa: S608 — fixed identifier list
        rows = db.execute(f"SELECT * FROM {schema}.{view} LIMIT %s OFFSET %s", (limit, offset)).fetchall()  # noqa: S608
        return {"view": view, "schema": schema, "total": count, "limit": limit, "offset": offset, "rows": rows}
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
    for name, schema in DQ_VIEWS.items():
        rows = db.execute(f"SELECT * FROM {schema}.{name} LIMIT %s", (per_view,)).fetchall()  # noqa: S608 — fixed identifier list
        count = db.execute(f"SELECT count(*) AS n FROM {schema}.{name}").fetchone()["n"]  # noqa: S608
        result[name] = {"count": count, "rows": rows, "schema": schema}
    return result
