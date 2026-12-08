"""Event and audit writers.

Every estimate change appends an insight.estimate_event (append-only for the
application role — TRD-INT-004) and every mutation an audit.audit_event
(TRD-API-002), in the same transaction as the change itself.
"""
from psycopg.types.json import Jsonb

from . import channel


def record_event(db, actor, event_type, estimate_id, revision_id=None, line_id=None,
                 si_id=None, before=None, after=None):
    db.execute(
        """
        INSERT INTO insight.estimate_event
          (actor_user_id, estimate_id, revision_id, line_id, event_type, si_id, before_value, after_value)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
        """,
        (actor, estimate_id, revision_id, line_id, event_type, si_id,
         Jsonb(before) if before is not None else None,
         Jsonb(after) if after is not None else None),
    )


def record_audit(db, actor, action, entity, entity_id, detail=None):
    # every row says which way it came in — browser, connector or job — so the
    # ledger can answer whether a decision was made on a screen or through
    # Claude (PLAN.md §19.3); the actor is the person either way
    payload = {**(detail or {}), "channel": channel.current()}
    if channel.client():                       # which client of the connector said it was writing (app/channel.py)
        payload["client"] = channel.client()
    db.execute(
        "INSERT INTO audit.audit_event (actor, action, entity, entity_id, detail) VALUES (%s, %s, %s, %s, %s)",
        (actor, action, entity, str(entity_id), Jsonb(payload)),
    )
