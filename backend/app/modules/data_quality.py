"""Data-quality screen: the nine dq views, with counts, for owner routing.

Navigation access is GSIM Steward and above (UI brief §4); blanks are
reported, never filled.
"""
from fastapi import APIRouter, Depends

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
def data_quality(db=Depends(get_db), user=Depends(require_roles(*GOVERNED))):
    result = {}
    for view in DQ_VIEWS:
        rows = db.execute(f"SELECT * FROM dq.{view} LIMIT {ROW_CAP}").fetchall()  # noqa: S608 — fixed identifier list
        count = db.execute(f"SELECT count(*) AS n FROM dq.{view}").fetchone()["n"]  # noqa: S608
        result[view] = {"count": count, "rows": rows}
    return result
