"""Access → Platforms: the GTM platform registry and the GSIM aliases (PLAN.md §32.4, §33; schema offering).

  GET  /admin/platforms          the 21 canonical platforms, each offering's stack, the alias rows,
                                 and the GSIM Platforms not yet registered
  POST /admin/platforms/aliases  register one GSIM Platform against one canonical platform

One alias row is what makes links valid for every offering whose stack has
that platform (offering.offering_tech_stack is a view over registry × alias,
never a loaded table). A row is registered once and never deleted or
rewritten from a screen; the first Scope Item on a newly registered Platform
still goes to a person until a routing rule and a new-item case exist for it.
"""
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from ..db import get_db
from ..events import record_audit
from ..identity import GOVERNED, User, require_roles

router = APIRouter(tags=["admin"])


class AliasBody(BaseModel):
    gsim_platform: str = Field(min_length=1)
    platform_id: str = Field(min_length=1)
    note: str | None = None


@router.get("/admin/platforms")
def registry(db=Depends(get_db), user: User = Depends(require_roles(*GOVERNED))):
    platforms = db.execute(
        """
        SELECT p.platform_id, p.platform_name, p.in_gsim, p.source_version,
               (SELECT array_agg(s.offering_id ORDER BY s.offering_id) FROM offering.offering_platform_stack s WHERE s.platform_id = p.platform_id) AS offering_ids,
               (SELECT array_agg(a.gsim_platform ORDER BY a.gsim_platform) FROM offering.platform_alias a WHERE a.platform_id = p.platform_id) AS gsim_platforms
          FROM offering.platform_registry p ORDER BY p.platform_name
        """
    ).fetchall()
    stacks = db.execute(
        """
        SELECT o.offering_id, o.offering_id AS gtm_offering_id, o.offering_name,
               (SELECT array_agg(p.platform_name ORDER BY p.platform_name) FROM offering.offering_platform_stack s JOIN offering.platform_registry p ON p.platform_id = s.platform_id
                 WHERE s.offering_id = o.offering_id) AS platforms,
               (SELECT array_agg(t.gsim_platform ORDER BY t.gsim_platform) FROM offering.offering_tech_stack t WHERE t.offering_id = o.offering_id) AS gsim_platforms
          FROM offering.offering o WHERE o.offering_level = 'OFFERING' ORDER BY o.offering_name
        """
    ).fetchall()
    aliases = db.execute(
        """
        SELECT a.gsim_platform, a.platform_id, p.platform_name, a.registered_by, a.registered_at, a.source_version
          FROM offering.platform_alias a JOIN offering.platform_registry p ON p.platform_id = a.platform_id
         ORDER BY a.gsim_platform, a.platform_id
        """
    ).fetchall()
    unregistered = db.execute(
        """
        SELECT g.platform_name,
               (SELECT count(*) FROM gsim.scope_item s WHERE s.platform_name = g.platform_name AND s.lifecycle_status = 'PUBLISHED') AS published_items
          FROM gsim.platform g
         WHERE g.platform_name NOT IN ('Change Management', 'Data Migration')
           AND NOT EXISTS (SELECT 1 FROM offering.platform_alias a WHERE a.gsim_platform = g.platform_name)
         ORDER BY g.platform_name
        """
    ).fetchall()
    pairs = db.execute("SELECT count(*) AS n FROM offering.offering_tech_stack").fetchone()["n"]
    guard = db.execute("SELECT count(*) AS n FROM offering.v_platform_guard").fetchone()["n"]
    return {"platforms": platforms, "offering_stacks": stacks, "aliases": aliases, "unregistered_gsim_platforms": unregistered,
            "tech_stack_pairs": pairs, "platform_guard_pairs": guard, "practice_labels": ["Change Management", "Data Migration"]}


@router.post("/admin/platforms/aliases", status_code=201)
def register_alias(body: AliasBody, db=Depends(get_db), user: User = Depends(require_roles(*GOVERNED))):
    gsim = body.gsim_platform.strip()
    pid = body.platform_id.strip().upper()
    if db.execute("SELECT 1 FROM gsim.platform WHERE platform_name = %s", (gsim,)).fetchone() is None:
        raise HTTPException(status_code=422, detail={"code": "UNKNOWN_GSIM_PLATFORM", "rule": f"{gsim} is not a Platform of the Global Scope Item Master."})
    if db.execute("SELECT 1 FROM offering.platform_registry WHERE platform_id = %s", (pid,)).fetchone() is None:
        raise HTTPException(status_code=422, detail={"code": "UNKNOWN_GTM_PLATFORM", "rule": f"{pid} is not one of the canonical GTM platforms in the registry."})
    if db.execute("SELECT 1 FROM offering.platform_alias WHERE gsim_platform = %s AND platform_id = %s", (gsim, pid)).fetchone():
        raise HTTPException(status_code=409, detail={"code": "ALIAS_EXISTS", "rule": f"{gsim} is already registered against {pid}."})
    before = {r["offering_id"] for r in db.execute("SELECT offering_id FROM offering.offering_tech_stack WHERE gsim_platform = %s", (gsim,)).fetchall()}
    db.execute(
        "INSERT INTO offering.platform_alias (gsim_platform, platform_id, registered_by, source_version) VALUES (%s, %s, %s, %s)",
        (gsim, pid, user.user_id, f"registered by {user.user_id}"))
    after = {r["offering_id"] for r in db.execute("SELECT offering_id FROM offering.offering_tech_stack WHERE gsim_platform = %s", (gsim,)).fetchall()}
    unlocked = sorted(after - before)
    record_audit(db, user.user_id, "PLATFORM_ALIAS_REGISTERED", "offering.platform_alias", f"{gsim}:{pid}",
                 {"gsim_platform": gsim, "platform_id": pid, "offerings_unlocked": unlocked, "note": (body.note or "").strip() or None})
    return {"gsim_platform": gsim, "platform_id": pid, "offerings_now_valid": sorted(after), "offerings_unlocked": unlocked,
            "note": "The first Scope Item on this Platform still goes to a person until a routing rule and a new-item case exist for it."}
