"""Reference reads: the current catalogue release, and the governed vocabularies.

The role and estimating-factor vocabularies live in the database
(gsim.role, gsim.estimating_factor + gsim.estimating_factor_config) and every
form reads them from here. The alternative — a list typed into a component —
is exactly how the interface came to offer a role the database does not have
and to miss one it does (QA 2026-08-28, F3)."""
from fastapi import APIRouter, Depends

from ..db import current_release_id, get_db
from ..identity import current_user

router = APIRouter(tags=["reference"])


@router.get("/reference/release")
def current_release(db=Depends(get_db), user=Depends(current_user)):
    rel = current_release_id(db)
    release = db.execute(
        "SELECT release_id, release_label, loaded_at FROM capref.capability_release WHERE release_id = %s",
        (rel,),
    ).fetchone()
    files = db.execute(
        "SELECT file_name, sha256, file_scope FROM capref.release_source_file WHERE release_id = %s ORDER BY file_name",
        (rel,),
    ).fetchall()
    return {**release, "source_files": files}


@router.get("/reference/vocabulary")
def vocabulary(db=Depends(get_db), user=Depends(current_user)):
    """What the governed forms may say: roles, and the estimating factor's two
    behaviours with the known units. A unit not listed here is still allowed —
    publication adds it to the vocabulary (product owner decision 1,
    2026-08-28) — the list is for recognition, not restriction."""
    roles = [r["role_name"] for r in db.execute(
        "SELECT role_name FROM gsim.role ORDER BY role_name").fetchall()]
    units = [u["unit_label"] for u in db.execute(
        """
        SELECT unit_label FROM gsim.estimating_factor_config
         WHERE behaviour = 'PER_UNIT' AND unit_label IS NOT NULL
         ORDER BY unit_label
        """).fetchall()]
    return {"roles": roles, "fixed_factor": "Fixed Estimate", "units": units}
