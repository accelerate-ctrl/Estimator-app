"""Reference reads: the current catalogue release for the header badge, and
the GSIM's own vocabularies — the roles and the platforms a line or a candidate
may carry — so the interface never keeps a copy of a list the database owns."""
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


@router.get("/reference/roles")
def gsim_roles(db=Depends(get_db), user=Depends(current_user)):
    """The six GSIM roles, from gsim.role. The forms used to carry their own
    list, which offered a role the master does not have and omitted one it does."""
    rows = db.execute("SELECT role_name FROM gsim.role ORDER BY role_name").fetchall()
    return {"roles": [r["role_name"] for r in rows]}
