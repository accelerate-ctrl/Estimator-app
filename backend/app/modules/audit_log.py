"""Audit screen: a filterable log of every decision (UI brief §5.12)."""
from datetime import datetime

from fastapi import APIRouter, Depends, Query

from ..db import get_db
from ..identity import GOVERNED, is_owner, require_roles

router = APIRouter(tags=["audit"])


@router.get("/audit")
def audit_log(actor: str | None = None, action: str | None = None, entity: str | None = None,
              entity_id: str | None = None, channel: str | None = None,
              date_from: datetime | None = Query(None), date_to: datetime | None = Query(None),
              limit: int = Query(100, ge=1, le=1000), offset: int = Query(0, ge=0),
              db=Depends(get_db), user=Depends(require_roles(*GOVERNED))):
    params = {"actor": actor, "action": action, "entity": entity, "entity_id": entity_id, "channel": channel,
              "from": date_from, "to": date_to, "limit": limit, "offset": offset}
    # EVERYONE'S ESTIMATES ARE THE WORKSPACE OWNER'S TO READ, AND ONLY THEIRS (PLAN.md §28).
    # The ledger's estimate rows carry names, clients, line text and override reasons in
    # their detail, so an Administrator who is not the owner reads estimate events only
    # where they are the actor (QA 2026-10-07, PLAN.md §41 E6).
    params["me"] = user.user_id
    params["owner"] = is_owner(user.user_id)
    where = """
        (%(owner)s OR entity NOT LIKE 'estimate.%%' OR actor = %(me)s)
        AND (%(actor)s::text IS NULL OR actor = %(actor)s)
        AND (%(action)s::text IS NULL OR action = %(action)s)
        AND (%(entity)s::text IS NULL OR entity = %(entity)s)
        AND (%(entity_id)s::text IS NULL OR entity_id = %(entity_id)s)
        AND (%(channel)s::text IS NULL OR detail->>'channel' = %(channel)s)
        AND (%(from)s::timestamptz IS NULL OR occurred_at >= %(from)s)
        AND (%(to)s::timestamptz IS NULL OR occurred_at <= %(to)s)
    """
    total = db.execute(f"SELECT count(*) AS n FROM audit.audit_event WHERE {where}", params).fetchone()["n"]
    rows = db.execute(
        f"SELECT * FROM audit.audit_event WHERE {where} ORDER BY event_id DESC LIMIT %(limit)s OFFSET %(offset)s",
        params,
    ).fetchall()
    return {"total": total, "events": rows}
