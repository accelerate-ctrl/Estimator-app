"""Reference reads: the current catalogue release for the header badge."""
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
