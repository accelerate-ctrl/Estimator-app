"""The custom-scope scout's reads and the one decision it leaves to a person
(PLAN.md §31.3, migration 0017).

The job (app/jobs/custom_scope_scout.py) writes the clusters; this module shows
them — the Watching list on Candidates, the evidence block in a scouted
candidate's drawer, the quiet note on a custom line in the workspace — and
lets an Administrator re-open a dismissed cluster so the next run may propose
it again (D-A3). Everything shown is counts, similarities, hours and keyed
pseudonyms: no estimate name, client or user id leaves the estimates
(PLAN.md §31.3.5).
"""
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel

from ..db import get_db
from ..events import record_audit
from ..identity import GOVERNED, User, require_roles

router = APIRouter(tags=["scout"])

ADMINS = GOVERNED
STATUSES = ("WATCHING", "PROPOSED", "PUBLISHED", "MATCHES_EXISTING", "BLOCKED_DUPLICATE", "DISMISSED")

CLUSTER_COLUMNS = """
  c.cluster_id, c.platform_name, c.group_name_norm, c.template_name_norm, c.status,
  c.estimates_count, c.owners_count, c.lines_count, c.estimates_since_dismissal,
  c.matched_si_id, c.candidate_id, c.evidence, c.first_seen_at, c.last_seen_at,
  c.decided_by, c.decided_at, c.decision_note,
  m.snap_template_name AS template_name, m.snap_group AS group_name, m.snap_description AS description,
  m.snap_role AS role_name, m.snap_estimating_factor AS estimating_factor,
  m.snap_scoping_guidance AS scoping_guidance, m.snap_scoping_questions AS scoping_questions,
  cand.status AS candidate_status, cand.published_si_id, cand.template_name AS candidate_template_name,
  si.template_name AS matched_template_name
"""
CLUSTER_FROM = """
  FROM govern.scout_cluster c
  LEFT JOIN estimate.estimate_line m ON m.line_id = c.medoid_line_id
  LEFT JOIN govern.scope_item_candidate cand ON cand.candidate_id = c.candidate_id
  LEFT JOIN gsim.scope_item si ON si.si_id = c.matched_si_id
"""


def _members(db, cluster_id) -> list[dict]:
    """The members as the queue may see them: pseudonym, similarity, state of
    the revision, hours — and no identifiers of the estimate or the line."""
    return db.execute(
        """
        SELECT l.owner_hash, l.similarity, l.diverges, r.status AS revision_status,
               e.snap_template_name AS template_name, e.snap_role AS role_name, e.snap_estimating_factor AS estimating_factor,
               e.snap_level_1_hours AS level_1_hours, e.snap_level_2_hours AS level_2_hours, e.snap_level_3_hours AS level_3_hours,
               e.quantity, e.selected_complexity, (e.si_id IS NOT NULL) AS linked,
               (e.line_id = c.medoid_line_id) AS is_medoid
          FROM govern.scout_cluster_line l
          JOIN govern.scout_cluster c ON c.cluster_id = l.cluster_id
          JOIN estimate.estimate_line e ON e.line_id = l.line_id
          JOIN estimate.estimate_revision r ON r.revision_id = e.revision_id
         WHERE l.cluster_id = %s
         ORDER BY is_medoid DESC, l.similarity DESC NULLS LAST, e.snap_template_name
        """,
        (cluster_id,),
    ).fetchall()


def cluster_payload(db, cluster_id) -> dict | None:
    row = db.execute(f"SELECT {CLUSTER_COLUMNS} {CLUSTER_FROM} WHERE c.cluster_id = %s", (cluster_id,)).fetchone()  # noqa: S608 — fixed fragments
    if row is None:
        return None
    return {**row, "members": _members(db, cluster_id)}


def line_hints(db, lines: list[dict], estimate_id) -> dict:
    """For each custom line not yet in the library: the cluster its key falls
    in, if any — how many OTHER estimates carry it, the cluster's state, the
    candidate's state, or the library item it matches."""
    if not lines:
        return {}
    ids = [line["line_id"] for line in lines]
    threshold = _key_similarity()
    rows = db.execute(
        """
        SELECT l.line_id, c.cluster_id, c.status, c.estimates_count, c.matched_si_id, si.template_name AS matched_template_name,
               c.candidate_id, cand.status AS candidate_status, cand.published_si_id,
               (SELECT count(DISTINCT x.estimate_id) FROM govern.scout_cluster_line x
                 WHERE x.cluster_id = c.cluster_id AND x.estimate_id <> %(est)s) AS other_estimates
          FROM estimate.estimate_line l
          JOIN govern.scout_cluster c
            ON c.platform_name = l.snap_platform
           AND c.group_name_norm = govern.scout_norm(l.snap_group)
           AND similarity(govern.scout_key(c.template_name_norm), govern.scout_key(l.snap_template_name)) >= %(sim)s
          LEFT JOIN govern.scope_item_candidate cand ON cand.candidate_id = c.candidate_id
          LEFT JOIN gsim.scope_item si ON si.si_id = c.matched_si_id
         WHERE l.line_id = ANY(%(ids)s)
         ORDER BY l.line_id, c.estimates_count DESC
        """,
        {"est": estimate_id, "sim": threshold, "ids": ids},
    ).fetchall()
    out: dict = {}
    for r in rows:
        # a line alone in a cluster that is only watching has nothing to say yet
        if r["other_estimates"] == 0 and r["status"] == "WATCHING":
            continue
        out.setdefault(r.pop("line_id"), r)   # the strongest cluster per line
    return out


def _key_similarity() -> float:
    from ..jobs.custom_scope_scout import settings
    return settings()["key_similarity"]


# ---------------- the reads ----------------

@router.get("/scout/clusters")
def list_clusters(status: str | None = Query(None, pattern="^(WATCHING|PROPOSED|PUBLISHED|MATCHES_EXISTING|BLOCKED_DUPLICATE|DISMISSED)$"),
                  platform: str | None = None,
                  limit: int = Query(50, ge=1, le=500), offset: int = Query(0, ge=0),
                  db=Depends(get_db), user: User = Depends(require_roles(*ADMINS))):
    """What the scout has noticed, by state: the clusters forming (WATCHING,
    with the reason each is not yet proposed), the ones proposed or published,
    the ones that match an existing item, and the dismissed."""
    where = "WHERE (%(s)s::text IS NULL OR c.status = %(s)s) AND (%(p)s::text IS NULL OR c.platform_name = %(p)s)"
    params = {"s": status, "p": platform, "limit": limit, "offset": offset}
    total = db.execute(f"SELECT count(*) AS n FROM govern.scout_cluster c {where}", params).fetchone()["n"]  # noqa: S608
    rows = db.execute(
        f"SELECT {CLUSTER_COLUMNS} {CLUSTER_FROM} {where} ORDER BY c.estimates_count DESC, c.last_seen_at DESC, c.cluster_id LIMIT %(limit)s OFFSET %(offset)s",  # noqa: S608
        params).fetchall()
    counts = {r["status"]: r["n"] for r in db.execute("SELECT status, count(*) AS n FROM govern.scout_cluster GROUP BY status").fetchall()}
    for s in STATUSES:
        counts.setdefault(s, 0)
    settings = _settings()
    return {"total": total, "limit": limit, "offset": offset, "clusters": rows, "counts": counts, "settings": settings}


def _settings() -> dict:
    from ..jobs.custom_scope_scout import settings
    return settings()


@router.get("/scout/clusters/{cluster_id}")
def get_cluster(cluster_id: UUID, db=Depends(get_db), user: User = Depends(require_roles(*ADMINS))):
    payload = cluster_payload(db, cluster_id)
    if payload is None:
        raise HTTPException(status_code=404, detail={"code": "CLUSTER_NOT_FOUND", "rule": "No such scout cluster."})
    return payload


class Reopen(BaseModel):
    note: str | None = None


@router.post("/scout/clusters/{cluster_id}/reopen")
def reopen_cluster(cluster_id: UUID, body: Reopen, db=Depends(get_db), user: User = Depends(require_roles(*ADMINS))):
    """A dismissed cluster goes back to WATCHING; the next run decides it
    afresh and may propose again. The rejected candidate stays rejected — the
    history is kept — and the cluster's link to it is cleared."""
    row = db.execute("SELECT status, candidate_id, estimates_count FROM govern.scout_cluster WHERE cluster_id = %s FOR UPDATE", (cluster_id,)).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail={"code": "CLUSTER_NOT_FOUND", "rule": "No such scout cluster."})
    if row["status"] != "DISMISSED":
        raise HTTPException(status_code=409, detail={
            "code": "CLUSTER_NOT_DISMISSED", "rule": f"Only a DISMISSED cluster is re-opened; this one is {row['status']}."})
    db.execute(
        """
        UPDATE govern.scout_cluster
           SET status = 'WATCHING', candidate_id = NULL, estimates_since_dismissal = 0,
               decided_by = %s, decided_at = now(), decision_note = %s,
               evidence = (evidence - 'estimates_at_dismissal') || jsonb_build_object('reopened_by', %s::text, 'reason', 're-opened by an Administrator; the next run decides it afresh')
         WHERE cluster_id = %s
        """,
        (user.user_id, body.note, user.user_id, cluster_id))
    record_audit(db, user.user_id, "SCOUT_CLUSTER_REOPEN", "govern.scout_cluster", cluster_id,
                 {"note": body.note, "previous_candidate_id": str(row["candidate_id"]) if row["candidate_id"] else None})
    return cluster_payload(db, cluster_id)
