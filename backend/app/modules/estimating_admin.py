"""Admin Console › Estimating: the rule set and the rate card, versioned, published, never edited
(handoff_v2/docs/09 §6, document 10 §4.1, §4.2, §6).

  GET    /admin/estimating/rules                    the active rule set, the open draft, the history
  POST   /admin/estimating/rules/draft              a draft copied from the active rule set (409 DRAFT_EXISTS)
  PUT    /admin/estimating/rules/draft              create or replace the draft's parameters (422 RULES_INVALID)
  DELETE /admin/estimating/rules/draft              discard it
  POST   /admin/estimating/rules/draft/impact       the impact of publishing it, computed by publishing it and rolling back
  POST   /admin/estimating/rules/draft/publish      publish it and recalculate every open revision, one transaction
  GET    /admin/estimating/rate-cards               the active card with its rates, the draft, the history
  POST   /admin/estimating/rate-cards/draft         a draft copied from the active card, or from `rates` (409 DRAFT_EXISTS)
  POST   /admin/estimating/rate-cards/draft/upload  a draft from the PSA export (.xlsx)
  PUT    /admin/estimating/rate-cards/draft         replace the draft's rates
  DELETE /admin/estimating/rate-cards/draft · POST …/draft/impact · POST …/draft/publish   as for rules
  GET    /admin/estimating/runs                     runs by version, and the open revisions on older versions

Everything here is the Administrator's (TRD-V2-ADM-001). Publishing is the sequence of document
10 §6 inside the request's one transaction: the draft is locked and validated, the open revisions
are locked in revision_id order, their impact is computed by the engine, the summary is written on
the draft before it leaves DRAFT, the version is activated, and every open revision is recalculated
through the same code calculate uses, with `triggered_by` naming the publication. The impact
preview is the same function run to the end inside a savepoint that is rolled back, so a preview
can never differ from the publication that follows it (TRD-V2-ADM-004). Frozen revisions keep the
versions they were calculated on (BR-V2-22).
"""
import hashlib
import io
import re
from datetime import date
from decimal import Decimal
from uuid import UUID

import openpyxl
from fastapi import APIRouter, Depends, HTTPException, UploadFile
from psycopg.types.json import Jsonb
from pydantic import BaseModel

from .. import rule_params
from ..db import get_db
from ..events import record_audit
from ..identity import GOVERNED, User, require_roles
from ..modules import calculation, full_estimate, gates

router = APIRouter(tags=["estimating-admin"], dependencies=[Depends(require_roles(*GOVERNED))])

RULE_COLUMNS = ("rule_version, description, is_active, state, params, based_on, source_file, source_sha256, created_by, created_at, "
                "published_by, published_at, change_note, publish_summary")
IMPACT_FIELDS = ("staffed_hours", "total_weeks", "revenue_with_contingency", "cost", "margin")
MAX_UPLOAD = 5 * 1024 * 1024


# ---------------- shared ----------------

def _refs(db) -> tuple[set[str], set[str]]:
    platforms = {r["platform_name"] for r in db.execute("SELECT platform_name FROM gsim.platform").fetchall()}
    roles = {r["role_name"] for r in db.execute("SELECT role_name FROM gsim.role").fetchall()}
    return platforms, roles


def _seeded_params(db) -> dict | None:
    row = db.execute("SELECT params FROM estimate.calculation_rule_version WHERE source_file IS NOT NULL AND params IS NOT NULL "
                     "ORDER BY created_at LIMIT 1").fetchone()
    return row["params"] if row else None


def _rules_row(db, version: str, lock: bool = False) -> dict | None:
    return db.execute(f"SELECT {RULE_COLUMNS} FROM estimate.calculation_rule_version WHERE rule_version = %s" + (" FOR UPDATE" if lock else ""),
                      (version,)).fetchone()


def _rules_draft(db, lock: bool = False) -> dict | None:
    return db.execute(f"SELECT {RULE_COLUMNS} FROM estimate.calculation_rule_version WHERE state = 'DRAFT'" + (" FOR UPDATE" if lock else "")).fetchone()


def _active_rules(db) -> dict:
    row = db.execute(f"SELECT {RULE_COLUMNS} FROM estimate.calculation_rule_version WHERE is_active").fetchone()
    if row is None:
        raise HTTPException(status_code=409, detail={"code": "NO_ACTIVE_RULES", "rule": "No rule set is active."})
    return row


def _card_row(db, version: str, lock: bool = False) -> dict | None:
    return db.execute("SELECT rate_card_version, description, effective_from, effective_to, is_active FROM estimate.rate_card_version "
                      "WHERE rate_card_version = %s" + (" FOR UPDATE" if lock else ""), (version,)).fetchone()


def _card_draft(db, lock: bool = False) -> dict | None:
    return db.execute("SELECT rate_card_version, description, effective_from, effective_to, is_active FROM estimate.rate_card_version "
                      "WHERE effective_from IS NULL" + (" FOR UPDATE" if lock else "")).fetchone()


def _active_card(db) -> dict:
    row = db.execute("SELECT rate_card_version, description, effective_from, effective_to, is_active FROM estimate.rate_card_version "
                     "WHERE is_active").fetchone()
    if row is None:
        raise HTTPException(status_code=409, detail={"code": "NO_ACTIVE_RATE_CARD", "rule": "No rate card is active."})
    return row


def _rates(db, version: str) -> list[dict]:
    return db.execute("SELECT staffing_role, bill_rate, cost_rate FROM estimate.rate_card_rate WHERE rate_card_version = %s ORDER BY staffing_role",
                      (version,)).fetchall()


def _rates_map(rows) -> dict:
    return {r["staffing_role"]: {"bill": r["bill_rate"], "cost": r["cost_rate"]} for r in rows}


def _used_roles(params: dict) -> dict[str, str]:
    """The roles the rules price, through pricedAs: role → why it is used."""
    priced = params["staffing"]["pricedAs"]
    used = {}
    for key, role in params["staffing"]["roleNames"].items():
        used[priced.get(role, role)] = f"staffed role ({key})"
    for loc, lanes in params["locationMap"].items():
        for lane_key, lane in lanes.items():
            used.setdefault(priced.get(lane, lane), f"{loc} {lane_key}")
    return used


def _rates_diff(before: list[dict], after: list[dict]) -> dict:
    a, b = _rates_map(before), _rates_map(after)
    return {
        "added": [{"staffing_role": r, **b[r]} for r in sorted(b.keys() - a.keys())],
        "removed": [{"staffing_role": r, **a[r]} for r in sorted(a.keys() - b.keys())],
        "changed": [{"staffing_role": r, "before": a[r], "after": b[r]} for r in sorted(a.keys() & b.keys()) if a[r] != b[r]],
    }


def _validate_rules(db, params: dict, card_version: str | None = None) -> list[dict]:
    """Document 10 §4.1 against the active card, or the card named (the co-published one)."""
    platforms, roles = _refs(db)
    # against the active card only: a publication recalculates with the active card, so a role only a
    # card draft prices would run with no rate (code review A-2); publish the card first
    card = card_version or _active_card(db)["rate_card_version"]
    rates = _rates_map(_rates(db, card))
    return rule_params.validate(params, rates=rates, gsim_platforms=platforms, gsim_roles=roles)


def _validate_card(db, rates: list[dict], params: dict | None = None) -> list[dict]:
    """Every staffed and lane role (through pricedAs) has a rate (TRD-V2-ADM-005)."""
    params = params or _active_rules(db)["params"]
    have = {r["staffing_role"] for r in rates}
    failures = []
    for role, why in sorted(_used_roles(params).items()):
        if role not in have:
            failures.append({"staffing_role": role, "text": f"{role!r} ({why}) has no rate on this card."})
    return failures


# ---------------- the open revisions and their impact ----------------

def open_revisions(db) -> list[dict]:
    """The revisions a publication recalculates (document 10 §6 step 2): DRAFT or CALCULATED, of a
    non-archived estimate, with a run and with lines, locked in revision_id order. A revision whose
    lines were all cleared keeps its run and is skipped (it has nothing to calculate)."""
    return db.execute(
        """
        SELECT r.*, e.estimate_name, e.client_name, e.owner_user_id
          FROM estimate.estimate_revision r
          JOIN estimate.estimate e ON e.estimate_id = r.estimate_id
         WHERE r.status IN ('DRAFT', 'CALCULATED') AND e.status <> 'ARCHIVED'
           AND EXISTS (SELECT 1 FROM estimate.calculation_run cr WHERE cr.revision_id = r.revision_id)
           AND EXISTS (SELECT 1 FROM estimate.estimate_line l WHERE l.revision_id = r.revision_id)
         ORDER BY r.revision_id
         FOR UPDATE OF r
        """).fetchall()


def skipped_counts(db) -> dict:
    frozen = db.execute(
        """SELECT count(*) AS n FROM estimate.estimate_revision r JOIN estimate.estimate e ON e.estimate_id = r.estimate_id
            WHERE (r.status NOT IN ('DRAFT', 'CALCULATED') OR e.status = 'ARCHIVED')
              AND EXISTS (SELECT 1 FROM estimate.calculation_run cr WHERE cr.revision_id = r.revision_id)""").fetchone()["n"]
    empty = db.execute(
        """SELECT count(*) AS n FROM estimate.estimate_revision r JOIN estimate.estimate e ON e.estimate_id = r.estimate_id
            WHERE r.status IN ('DRAFT', 'CALCULATED') AND e.status <> 'ARCHIVED'
              AND EXISTS (SELECT 1 FROM estimate.calculation_run cr WHERE cr.revision_id = r.revision_id)
              AND NOT EXISTS (SELECT 1 FROM estimate.estimate_line l WHERE l.revision_id = r.revision_id)""").fetchone()["n"]
    return {"skipped_frozen": frozen, "skipped_empty": empty}


def _before(db, revision_id) -> dict:
    row = db.execute(
        """SELECT cr.run_id, cr.rule_version, cr.rate_card_version, c.allocated_hours AS staffed_hours, c.total_weeks,
                  c.revenue_with_contingency, c.cost, c.margin
             FROM estimate.calculation_run cr JOIN estimate.calculation_result c ON c.run_id = cr.run_id
            WHERE cr.revision_id = %s ORDER BY cr.run_at DESC, cr.run_id DESC LIMIT 1""", (revision_id,)).fetchone()
    return {"run_id": row["run_id"], "rule_version": row["rule_version"], "rate_card_version": row["rate_card_version"],
            **{k: row[k] for k in IMPACT_FIELDS}}


def _after(result) -> dict:
    t = result.totals
    return {"staffed_hours": t["staffed_hours"], "total_weeks": result.derived["total_weeks"],
            "revenue_with_contingency": t["revenue_with_contingency"], "cost": t["cost"], "margin": full_estimate.q4(t["margin"])}


def _delta(before: dict, after: dict) -> dict:
    return {k: (Decimal(str(after[k])) - Decimal(str(before[k]))) if before.get(k) is not None and after.get(k) is not None else None
            for k in IMPACT_FIELDS}


def _sum(rows: list[dict], side: str) -> dict:
    out = {}
    for k in IMPACT_FIELDS:
        if k == "margin":
            continue
        out[k] = sum((Decimal(str(r[side][k])) for r in rows if r[side].get(k) is not None), Decimal(0))
    return out


def split_by_gates(db, revs: list[dict], rules: dict) -> tuple[list[dict], list[dict]]:
    """The open revisions a recalculation can price, and those it cannot (PLAN.md §52.4): a revision
    that fails a gate on the rules to be used is skipped, counted and listed, never priced."""
    passing, failures = [], []
    for rev in revs:
        results = gates.of_revision(db, rev["revision_id"], rules["params"])
        if gates.all_pass(results):
            passing.append(rev)
        else:
            failures.append({"revision_id": rev["revision_id"], "revision_no": rev["revision_no"], "estimate_id": rev["estimate_id"],
                             "estimate_name": rev["estimate_name"], "client_name": rev["client_name"], "owner": rev["owner_user_id"],
                             "failing": gates.failing(results), "gates": results})
    return passing, failures


def impact_of(db, revs: list[dict], rules: dict, card: dict) -> dict:
    """Step 3: the engine on each open revision's current lines with the versions to be published,
    beside its latest run (document 09 §6: owner names are shown to the Administrator here). A
    revision that fails a gate is not priced: it is counted and listed. The staffing adjustments
    are applied as Calculate applies them, and those the new plan has no cell for are listed."""
    revs, gate_failures = split_by_gates(db, revs, rules)
    rows, dropped = [], []
    for rev in revs:
        result, _, _ = calculation.dry_run(db, rev, rules=rules, card=card)
        dropped += [{"revision_id": rev["revision_id"], "estimate_name": rev["estimate_name"], "owner": rev["owner_user_id"],
                     "row_key": g["row_key"], "week_no": g["week_no"], "hours": g["hours"], "reason": g["reason"]}
                    for g in result.dropped_adjustments]
        before, after = _before(db, rev["revision_id"]), _after(result)
        rows.append({"estimate_id": rev["estimate_id"], "estimate_name": rev["estimate_name"], "client_name": rev["client_name"],
                     "owner": rev["owner_user_id"], "revision_id": rev["revision_id"], "revision_no": rev["revision_no"],
                     "status": rev["status"], "before": before, "after": after, "delta": _delta(before, after)})
    totals = {"before": _sum(rows, "before"), "after": _sum(rows, "after")}
    totals["delta"] = {k: totals["after"][k] - totals["before"][k] for k in totals["after"]}
    return {"open_revisions": len(rows), "revisions": rows, "totals": totals, **skipped_counts(db),
            "skipped_gates": len(gate_failures), "gate_failures": gate_failures, "dropped_adjustments": dropped}


def recalculate(db, revs: list[dict], actor: str, *, triggered_by: str, rules: dict, card: dict, reason: str | None = None) -> list[dict]:
    """Step 5: every open revision through the code calculate uses, one RECALCULATE_ON_PUBLISH audit
    row each. Shared with the one-off backfill (document 10 §6, BR-V2-43)."""
    done = []
    revs, _gate_failures = split_by_gates(db, revs, rules)          # the same split the impact made, on the same rules
    for rev in revs:
        out = calculation.perform_calculation(db, rev, actor, triggered_by=triggered_by, rules=rules, card=card)
        detail = {"revision_id": str(rev["revision_id"]), "estimate_id": str(rev["estimate_id"]), "run_id": str(out["run_id"]),
                  "rule_version": rules["rule_version"], "rate_card_version": card["rate_card_version"], "triggered_by": triggered_by}
        if reason:
            detail["reason"] = reason
        record_audit(db, actor, "RECALCULATE_ON_PUBLISH", "estimate.estimate_revision", rev["revision_id"], detail)
        done.append({"revision_id": rev["revision_id"], "run_id": out["run_id"],
                     "dropped_adjustments": [{"revision_id": rev["revision_id"], **g} for g in out["dropped_adjustments"]]})
    return done


def _summary(impact: dict) -> dict:
    """`publish_summary` (document 10 §4.1): counts, the revisions and the deltas, JSON-safe."""
    def plain(v):
        if isinstance(v, Decimal):
            return str(v)
        if isinstance(v, dict):
            return {k: plain(x) for k, x in v.items()}
        if isinstance(v, list):
            return [plain(x) for x in v]
        return str(v) if isinstance(v, UUID) else v
    return plain({"recalculated": impact["open_revisions"], "skipped_frozen": impact["skipped_frozen"], "skipped_empty": impact["skipped_empty"],
                  # PLAN.md §52.4, §52.16: the revisions a gate kept from being priced, and the adjustments the new plan dropped
                  "skipped_gates": impact["skipped_gates"],
                  "gate_failures": [{k: f[k] for k in ("revision_id", "estimate_id", "estimate_name", "owner", "failing")} for f in impact["gate_failures"]],
                  "dropped_adjustments": impact["dropped_adjustments"],
                  "revisions": [{k: r[k] for k in ("revision_id", "estimate_id", "owner", "before", "after", "delta")} for r in impact["revisions"]],
                  "deltas": impact["totals"]})


# ---------------- publishing (document 10 §6) ----------------

def _lock_active_versions(db) -> None:
    """Step 1, before the revisions are locked: the active rule set and the active card, in this
    fixed order, so two publications serialise and neither recalculates on a version the other
    is retiring (code review A-1)."""
    db.execute("SELECT rule_version FROM estimate.calculation_rule_version WHERE is_active FOR UPDATE")
    db.execute("SELECT rate_card_version FROM estimate.rate_card_version WHERE is_active FOR UPDATE")


def _publish_rules(db, user: User, change_note: str | None, preview: bool) -> dict:
    draft = _rules_draft(db, lock=True)                                                     # step 1
    if draft is None:
        raise HTTPException(status_code=404, detail={"code": "NO_DRAFT", "rule": "There is no rule-set draft to publish; edit the active rule set as a draft first."})
    _lock_active_versions(db)
    if not preview and not (change_note or "").strip():
        raise HTTPException(status_code=422, detail={"code": "CHANGE_NOTE_REQUIRED", "rule": "Publishing a rule set needs a change note saying what changed and why."})
    failures = _validate_rules(db, draft["params"])
    if failures:
        raise HTTPException(status_code=422, detail={"code": "RULES_INVALID", "rule": "The draft is not a valid rule set.", "failures": failures})
    warnings = rule_params.placeholder_warnings(_seeded_params(db), draft["params"], change_note)
    active = _active_rules(db)
    version = rule_params.next_version(active["rule_version"])
    card_row = _active_card(db)
    rules = {"rule_version": version, "params": draft["params"]}
    card = {"rate_card_version": card_row["rate_card_version"], "rates": _rates_map(_rates(db, card_row["rate_card_version"]))}
    revs = open_revisions(db)                                                               # step 2
    impact = impact_of(db, revs, rules, card)                                               # step 3
    db.execute("UPDATE estimate.calculation_rule_version SET publish_summary = %s WHERE rule_version = %s",   # step 4
               (Jsonb(_summary(impact)), draft["rule_version"]))
    if draft["rule_version"] != version:
        db.execute("UPDATE estimate.calculation_rule_version SET rule_version = %s WHERE rule_version = %s", (version, draft["rule_version"]))
    db.execute("UPDATE estimate.calculation_rule_version SET is_active = false WHERE is_active")
    db.execute("""UPDATE estimate.calculation_rule_version
                     SET state = 'PUBLISHED', is_active = true, published_by = %s, published_at = now(), change_note = %s
                   WHERE rule_version = %s""", (user.user_id, (change_note or "").strip() or None, version))
    recalculate(db, revs, user.user_id, triggered_by="RULE_PUBLISH", rules=rules, card=card)   # step 5
    record_audit(db, user.user_id, "PUBLISH_RULES", "estimate.calculation_rule_version", version,                # step 6
                 {"version": version, "based_on": draft["based_on"], "change_note": change_note, "recalculated": impact["open_revisions"],
                  "skipped_frozen": impact["skipped_frozen"], "skipped_empty": impact["skipped_empty"],
                  "skipped_gates": impact["skipped_gates"], "preview": preview})
    return {"version": version, "previous": active["rule_version"], "recalculated": impact["open_revisions"], "impact": impact,
            "skipped_gates": impact["skipped_gates"], "gate_failures": impact["gate_failures"], "dropped_adjustments": impact["dropped_adjustments"],
            "warnings": warnings, "diff": rule_params.diff(active["params"], draft["params"])}


def _publish_card(db, user: User, change_note: str | None, preview: bool) -> dict:
    draft = _card_draft(db, lock=True)                                                      # step 1
    if draft is None:
        raise HTTPException(status_code=404, detail={"code": "NO_DRAFT", "rule": "There is no rate-card draft to publish; upload an export or edit the active card first."})
    _lock_active_versions(db)
    if not preview and not (change_note or "").strip():
        raise HTTPException(status_code=422, detail={"code": "CHANGE_NOTE_REQUIRED", "rule": "Publishing a rate card needs a change note saying what changed and why."})
    rates_rows = _rates(db, draft["rate_card_version"])
    failures = _validate_card(db, rates_rows)
    if failures:
        raise HTTPException(status_code=422, detail={"code": "RATE_CARD_INVALID", "rule": "The draft does not price every role the rules staff.", "failures": failures})
    active = _active_card(db)
    rules_row = _active_rules(db)
    rules = {"rule_version": rules_row["rule_version"], "params": rules_row["params"]}
    card = {"rate_card_version": draft["rate_card_version"], "rates": _rates_map(rates_rows)}
    revs = open_revisions(db)                                                               # step 2
    impact = impact_of(db, revs, rules, card)                                               # step 3
    # step 4: the card has no summary column (S60 adds none); the summary is the PUBLISH_RATE_CARD audit row
    db.execute("UPDATE estimate.rate_card_version SET is_active = false, effective_to = greatest(effective_from, current_date - 1) WHERE is_active")
    db.execute("UPDATE estimate.rate_card_version SET effective_from = current_date, is_active = true WHERE rate_card_version = %s",
               (draft["rate_card_version"],))
    recalculate(db, revs, user.user_id, triggered_by="RATE_CARD_PUBLISH", rules=rules, card=card)   # step 5
    diff = _rates_diff(_rates(db, active["rate_card_version"]), rates_rows)
    record_audit(db, user.user_id, "PUBLISH_RATE_CARD", "estimate.rate_card_version", draft["rate_card_version"],              # step 6
                 {"version": draft["rate_card_version"], "previous": active["rate_card_version"], "change_note": change_note,
                  "recalculated": impact["open_revisions"], "skipped_frozen": impact["skipped_frozen"], "skipped_empty": impact["skipped_empty"],
                  "skipped_gates": impact["skipped_gates"],
                  "diff": _plain(diff), "publish_summary": _summary(impact), "preview": preview})
    return {"version": draft["rate_card_version"], "previous": active["rate_card_version"], "recalculated": impact["open_revisions"],
            "skipped_gates": impact["skipped_gates"], "gate_failures": impact["gate_failures"], "dropped_adjustments": impact["dropped_adjustments"],
            "impact": impact, "warnings": [], "diff": diff}


def _plain(v):
    if isinstance(v, Decimal):
        return str(v)
    if isinstance(v, dict):
        return {k: _plain(x) for k, x in v.items()}
    if isinstance(v, list):
        return [_plain(x) for x in v]
    return v


def _preview(db, fn, user: User, change_note: str | None) -> dict:
    """The publication run to its end inside a savepoint that is rolled back (TRD-V2-ADM-004)."""
    db.execute("SAVEPOINT impact_preview")
    try:
        out = fn(db, user, change_note, True)
    finally:
        db.execute("ROLLBACK TO SAVEPOINT impact_preview")
        db.execute("RELEASE SAVEPOINT impact_preview")
    return {**out, "preview": True}


# ---------------- rules ----------------

def _history_rules(db) -> list[dict]:
    rows = db.execute(f"SELECT {RULE_COLUMNS} FROM estimate.calculation_rule_version ORDER BY coalesce(published_at, created_at), rule_version").fetchall()
    by_version = {r["rule_version"]: r for r in rows}
    published = [r for r in rows if r["state"] != "DRAFT"]
    out = []
    for i, r in enumerate(published):
        previous = by_version.get(r["based_on"]) if r["based_on"] else (published[i - 1] if i else None)
        summary = r["publish_summary"] or {}
        out.append({**{k: r[k] for k in ("rule_version", "description", "is_active", "state", "based_on", "source_file", "created_by",
                                        "created_at", "published_by", "published_at", "change_note")},
                    "recalculated": summary.get("recalculated"), "skipped_frozen": summary.get("skipped_frozen"),
                    "diff": rule_params.diff(previous["params"] if previous and previous["params"] else None, r["params"]) if r["params"] else [],
                    "previous": previous["rule_version"] if previous else None})
    return list(reversed(out))


def _older_versions(db) -> list[dict]:
    """"Estimates on older rules" (TRD-V2-ADM-006): open revisions with a run and with lines whose
    versions are not the active ones — the revisions a publication recalculates (`open_revisions`),
    so the count is zero after every publish. A cleared revision (a run, no lines) cannot be
    calculated and is not counted; it picks up the active versions when lines return."""
    return db.execute(
        """
        SELECT r.revision_id, r.revision_no, r.status, r.rule_version, r.rate_card_version, e.estimate_id, e.estimate_name, e.owner_user_id AS owner
          FROM estimate.estimate_revision r JOIN estimate.estimate e ON e.estimate_id = r.estimate_id
         WHERE r.status IN ('DRAFT', 'CALCULATED') AND e.status <> 'ARCHIVED'
           AND EXISTS (SELECT 1 FROM estimate.calculation_run cr WHERE cr.revision_id = r.revision_id)
           AND EXISTS (SELECT 1 FROM estimate.estimate_line l WHERE l.revision_id = r.revision_id)
           AND (r.rule_version IS DISTINCT FROM (SELECT rule_version FROM estimate.calculation_rule_version WHERE is_active)
                OR r.rate_card_version IS DISTINCT FROM (SELECT rate_card_version FROM estimate.rate_card_version WHERE is_active))
         ORDER BY e.estimate_name, r.revision_no
        """).fetchall()


def _rules_payload(db) -> dict:
    active = _active_rules(db)
    draft = _rules_draft(db)
    seeded = _seeded_params(db)
    return {
        "active": {k: active[k] for k in ("rule_version", "description", "based_on", "source_file", "source_sha256", "created_by",
                                           "published_by", "published_at", "change_note", "params")},
        "draft": None if draft is None else {
            **{k: draft[k] for k in ("rule_version", "description", "based_on", "created_by", "created_at", "params")},
            "diff": rule_params.diff(active["params"], draft["params"]),
            "failures": _validate_rules(db, draft["params"]),
            "warnings": rule_params.placeholder_warnings(seeded, draft["params"], None)},
        "index": [{"id": pid, "path": path, "label": label, "group": group, "placeholder": pid in rule_params.PLACEHOLDERS,
                   "seeded": rule_params.flatten(seeded).get(path) if seeded else None}
                  for pid, path, label, group in rule_params.PARAMETER_INDEX],
        "blocks": [{"path": path, "label": label, "source": source} for path, label, source in rule_params.BLOCKS],
        "placeholders": list(rule_params.PLACEHOLDERS),
        "history": _history_rules(db),
        "estimates_on_older_rules": len(_older_versions(db)),
    }


@router.get("/admin/estimating/rules")
def get_rules(db=Depends(get_db)):
    return _rules_payload(db)


class RulesDraft(BaseModel):
    params: dict | None = None
    description: str | None = None


def _save_rules_draft(db, user: User, body: RulesDraft, create_only: bool) -> dict:
    active = _active_rules(db)
    draft = _rules_draft(db, lock=True)
    if draft is not None and create_only:
        raise HTTPException(status_code=409, detail={"code": "DRAFT_EXISTS", "rule": "There is already a rule-set draft; open it or discard it."})
    params = body.params if body.params is not None else (draft["params"] if draft else rule_params.without_retired(active["params"]))
    failures = _validate_rules(db, params)
    # "Edit as draft" with nothing changed is a copy of the active rule set, less any setting the rules no longer have
    # (`rule_params.RETIRED_PATHS`): the published set itself is never edited, the old setting simply does not travel on. When a rule has been
    # added since that set was published (`ratioRoles.bands`, PLAN.md §52.3), the copy is not yet
    # valid: it is still created, the payload lists what it lacks (`draft.failures`), and neither
    # a save nor a publish goes through until it is completed. Parameters that were given are
    # validated as always.
    copy_of_active = draft is None and body.params is None
    if failures and not copy_of_active:
        raise HTTPException(status_code=422, detail={"code": "RULES_INVALID", "rule": "The draft is not a valid rule set.", "failures": failures})
    description = (body.description or "").strip() or (draft["description"] if draft else f"Draft from {active['rule_version']}")
    if draft is None:
        version = rule_params.next_version(active["rule_version"])
        db.execute("""INSERT INTO estimate.calculation_rule_version
                        (rule_version, description, is_active, state, params, based_on, created_by)
                      VALUES (%s, %s, false, 'DRAFT', %s, %s, %s)""",
                   (version, description, Jsonb(params), active["rule_version"], user.user_id))
    else:
        version = draft["rule_version"]
        db.execute("UPDATE estimate.calculation_rule_version SET params = %s, description = %s WHERE rule_version = %s",
                   (Jsonb(params), description, version))
    record_audit(db, user.user_id, "SAVE_RULES_DRAFT", "estimate.calculation_rule_version", version,
                 {"based_on": active["rule_version"], "changed": [c["path"] for c in rule_params.diff(active["params"], params)]})
    return _rules_payload(db)


@router.post("/admin/estimating/rules/draft", status_code=201)
def create_rules_draft(body: RulesDraft | None = None, db=Depends(get_db), user: User = Depends(require_roles(*GOVERNED))):
    """Edit as draft: a copy of the active rule set (TRD-V2-ADM-002), or the parameters given."""
    return _save_rules_draft(db, user, body or RulesDraft(), create_only=True)


@router.put("/admin/estimating/rules/draft")
def save_rules_draft(body: RulesDraft, db=Depends(get_db), user: User = Depends(require_roles(*GOVERNED))):
    """Create or replace the single draft; validated on every save."""
    return _save_rules_draft(db, user, body, create_only=False)


@router.delete("/admin/estimating/rules/draft")
def discard_rules_draft(db=Depends(get_db), user: User = Depends(require_roles(*GOVERNED))):
    draft = _rules_draft(db, lock=True)
    if draft is None:
        raise HTTPException(status_code=404, detail={"code": "NO_DRAFT", "rule": "There is no rule-set draft."})
    db.execute("DELETE FROM estimate.calculation_rule_version WHERE rule_version = %s AND state = 'DRAFT'", (draft["rule_version"],))
    record_audit(db, user.user_id, "DISCARD_RULES_DRAFT", "estimate.calculation_rule_version", draft["rule_version"], {"based_on": draft["based_on"]})
    return {"discarded": draft["rule_version"]}


class PublishBody(BaseModel):
    change_note: str | None = None


@router.post("/admin/estimating/rules/draft/impact")
def rules_impact(body: PublishBody | None = None, db=Depends(get_db), user: User = Depends(require_roles(*GOVERNED))):
    return _preview(db, _publish_rules, user, (body or PublishBody()).change_note)


@router.post("/admin/estimating/rules/draft/publish")
def publish_rules(body: PublishBody, db=Depends(get_db), user: User = Depends(require_roles(*GOVERNED))):
    out = _publish_rules(db, user, body.change_note, False)
    return {**out, "preview": False, "estimates_on_older_rules": len(_older_versions(db))}


# ---------------- rate cards ----------------

def _card_payload(db) -> dict:
    active = _active_card(db)
    draft = _card_draft(db)
    params = _active_rules(db)["params"]
    used = _used_roles(params)
    active_rates = _rates(db, active["rate_card_version"])
    publishes = {r["entity_id"]: r for r in db.execute(
        "SELECT entity_id, actor, occurred_at, detail FROM audit.audit_event WHERE action = 'PUBLISH_RATE_CARD' "
        "AND NOT coalesce((detail->>'preview')::boolean, false) ORDER BY occurred_at").fetchall()}
    history = []
    for r in db.execute("SELECT rate_card_version, description, effective_from, effective_to, is_active FROM estimate.rate_card_version "
                        "WHERE effective_from IS NOT NULL ORDER BY effective_from DESC, rate_card_version DESC").fetchall():
        p = publishes.get(r["rate_card_version"])
        d = (p or {}).get("detail") or {}
        history.append({**r, "published_by": p["actor"] if p else None, "published_at": p["occurred_at"] if p else None,
                        "change_note": d.get("change_note"), "recalculated": d.get("recalculated"), "skipped_frozen": d.get("skipped_frozen"),
                        "diff": d.get("diff"), "previous": d.get("previous"), "rates": len(_rates(db, r["rate_card_version"]))})
    return {
        "active": {**active, "rates": [{**r, "used_by": used.get(r["staffing_role"])} for r in active_rates]},
        "used_roles": used,
        "draft": None if draft is None else {**draft, "rates": _rates(db, draft["rate_card_version"]),
                                              "diff": _rates_diff(active_rates, _rates(db, draft["rate_card_version"])),
                                              "failures": _validate_card(db, _rates(db, draft["rate_card_version"]))},
        "history": history,
        "estimates_on_older_rules": len(_older_versions(db)),
    }


@router.get("/admin/estimating/rate-cards")
def get_rate_cards(db=Depends(get_db)):
    return _card_payload(db)


class RateIn(BaseModel):
    staffing_role: str
    bill_rate: Decimal
    cost_rate: Decimal


class CardDraft(BaseModel):
    rates: list[RateIn] | None = None
    description: str | None = None


def _clean_rates(rates: list[dict]) -> list[dict]:
    """The rows as the table takes them: distinct roles, non-negative rates (RATE_CARD_INVALID)."""
    failures, seen, out = [], set(), []
    for r in rates:
        role = re.sub(r"\s+", " ", str(r["staffing_role"] or "")).strip()
        if not role:
            failures.append({"staffing_role": role, "text": "A row has no role name."})
            continue
        if role in seen:
            failures.append({"staffing_role": role, "text": f"{role!r} appears more than once; a card prices a role once."})
            continue
        seen.add(role)
        try:
            bill, cost = Decimal(str(r["bill_rate"])), Decimal(str(r["cost_rate"]))
        except Exception:
            failures.append({"staffing_role": role, "text": f"{role!r} has a rate that is not a number."})
            continue
        if bill < 0 or cost < 0:
            failures.append({"staffing_role": role, "text": f"{role!r} has a negative rate."})
            continue
        out.append({"staffing_role": role, "bill_rate": bill.quantize(Decimal("0.01")), "cost_rate": cost.quantize(Decimal("0.01"))})
    if failures:
        raise HTTPException(status_code=422, detail={"code": "RATE_CARD_INVALID", "rule": "The rates are not a valid rate card.", "failures": failures})
    return out


def _new_card_version(db) -> str:
    base = f"PSA-{date.today().isoformat()}"
    taken = {r["rate_card_version"] for r in db.execute("SELECT rate_card_version FROM estimate.rate_card_version").fetchall()}
    version, n = base, 1
    while version in taken:
        n += 1
        version = f"{base}-{n}"
    return version


def _write_card_draft(db, user: User, rates: list[dict], description: str, source: dict) -> dict:
    draft = _card_draft(db, lock=True)
    if draft is not None:
        raise HTTPException(status_code=409, detail={"code": "DRAFT_EXISTS", "rule": "There is already a rate-card draft; open it or discard it."})
    version = _new_card_version(db)
    db.execute("INSERT INTO estimate.rate_card_version (rate_card_version, description, effective_from, effective_to, is_active) "
               "VALUES (%s, %s, NULL, NULL, false)", (version, description))
    db.cursor().executemany("INSERT INTO estimate.rate_card_rate (rate_card_version, staffing_role, bill_rate, cost_rate) VALUES (%s, %s, %s, %s)",
                            [(version, r["staffing_role"], r["bill_rate"], r["cost_rate"]) for r in rates])
    record_audit(db, user.user_id, "SAVE_RATE_CARD_DRAFT", "estimate.rate_card_version", version, {"rates": len(rates), **source})
    return _card_payload(db)


@router.post("/admin/estimating/rate-cards/draft", status_code=201)
def create_card_draft(body: CardDraft | None = None, db=Depends(get_db), user: User = Depends(require_roles(*GOVERNED))):
    """Edit as draft: a copy of the active card, or the rates given (TRD-V2-ADM-005)."""
    body = body or CardDraft()
    active = _active_card(db)
    rates = _clean_rates([r.model_dump() for r in body.rates]) if body.rates is not None else \
        [{k: r[k] for k in ("staffing_role", "bill_rate", "cost_rate")} for r in _rates(db, active["rate_card_version"])]
    description = (body.description or "").strip() or f"Copy of {active['rate_card_version']} with edits"
    return _write_card_draft(db, user, rates, description, {"from": active["rate_card_version"]})


COLUMN_LABELS = {"role": "Resource Role", "bill_ccy": "Bill Rate Currency", "bill": "Bill Rate", "cost_ccy": "Cost Rate Currency", "cost": "Cost Rate"}


def parse_rate_card(content: bytes, file_name: str) -> list[dict]:
    """The PSA export as the loader reads it (seed/load_estimating_rules.py): the columns by
    header, every currency USD (RATE_CARD_CURRENCY), one row per role (RATE_CARD_INVALID)."""
    try:
        ws = openpyxl.load_workbook(io.BytesIO(content), read_only=True, data_only=True).worksheets[0]
    except Exception:
        raise HTTPException(status_code=422, detail={"code": "RATE_CARD_INVALID", "rule": f"{file_name} is not a workbook this application can read (.xlsx)."})
    rows = [list(r) for r in ws.iter_rows(values_only=True) if any(c is not None for c in r)]
    if not rows:
        raise HTTPException(status_code=422, detail={"code": "RATE_CARD_INVALID", "rule": "The workbook has no rows."})
    header = [str(h or "").strip() for h in rows[0]]
    col = {}
    for key, label in COLUMN_LABELS.items():
        matches = [i for i, h in enumerate(header) if h == label or h.startswith(label + ":")]
        if not matches:
            raise HTTPException(status_code=422, detail={"code": "RATE_CARD_INVALID", "rule": f"The export has no column {label!r}.", "columns": header})
        col[key] = matches[0]
    rates = []
    for r in rows[1:]:
        cell = lambda k: r[col[k]] if col[k] < len(r) else None  # noqa: E731
        if cell("role") is None and cell("bill") is None and cell("cost") is None:
            continue
        for ccy in (cell("bill_ccy"), cell("cost_ccy")):
            if str(ccy or "").strip().upper() != "USD":
                raise HTTPException(status_code=422, detail={
                    "code": "RATE_CARD_CURRENCY", "rule": f"{cell('role')!r} is priced in {ccy!r}; this rate card is in USD only.",
                    "staffing_role": cell("role"), "currency": ccy})
        rates.append({"staffing_role": cell("role"), "bill_rate": cell("bill"), "cost_rate": cell("cost")})
    return _clean_rates(rates)


@router.post("/admin/estimating/rate-cards/draft/upload", status_code=201)
async def upload_card_draft(file: UploadFile, db=Depends(get_db), user: User = Depends(require_roles(*GOVERNED))):
    """Upload new export: a draft from the PSA rate card export (TRD-V2-ADM-005)."""
    content = await file.read(MAX_UPLOAD + 1)
    if len(content) > MAX_UPLOAD:
        raise HTTPException(status_code=413, detail={"code": "FILE_TOO_LARGE", "rule": "The export is over 5 MB."})
    rates = parse_rate_card(content, file.filename or "upload.xlsx")
    digest = hashlib.sha256(content).hexdigest()
    description = f"Professional Services rate card export uploaded {date.today().isoformat()} ({file.filename}, sha256 {digest[:8]}…)"
    return _write_card_draft(db, user, rates, description, {"file_name": file.filename, "sha256": digest})


@router.put("/admin/estimating/rate-cards/draft")
def save_card_draft(body: CardDraft, db=Depends(get_db), user: User = Depends(require_roles(*GOVERNED))):
    draft = _card_draft(db, lock=True)
    if draft is None:
        raise HTTPException(status_code=404, detail={"code": "NO_DRAFT", "rule": "There is no rate-card draft; create one first."})
    if body.rates is not None:
        rates = _clean_rates([r.model_dump() for r in body.rates])
        db.execute("DELETE FROM estimate.rate_card_rate WHERE rate_card_version = %s", (draft["rate_card_version"],))
        db.cursor().executemany("INSERT INTO estimate.rate_card_rate (rate_card_version, staffing_role, bill_rate, cost_rate) VALUES (%s, %s, %s, %s)",
                                [(draft["rate_card_version"], r["staffing_role"], r["bill_rate"], r["cost_rate"]) for r in rates])
    if body.description and body.description.strip():
        db.execute("UPDATE estimate.rate_card_version SET description = %s WHERE rate_card_version = %s", (body.description.strip(), draft["rate_card_version"]))
    record_audit(db, user.user_id, "SAVE_RATE_CARD_DRAFT", "estimate.rate_card_version", draft["rate_card_version"],
                 {"rates": len(body.rates) if body.rates is not None else None})
    return _card_payload(db)


@router.delete("/admin/estimating/rate-cards/draft")
def discard_card_draft(db=Depends(get_db), user: User = Depends(require_roles(*GOVERNED))):
    draft = _card_draft(db, lock=True)
    if draft is None:
        raise HTTPException(status_code=404, detail={"code": "NO_DRAFT", "rule": "There is no rate-card draft."})
    db.execute("DELETE FROM estimate.rate_card_rate WHERE rate_card_version = %s", (draft["rate_card_version"],))
    db.execute("DELETE FROM estimate.rate_card_version WHERE rate_card_version = %s AND effective_from IS NULL", (draft["rate_card_version"],))
    record_audit(db, user.user_id, "DISCARD_RATE_CARD_DRAFT", "estimate.rate_card_version", draft["rate_card_version"], {})
    return {"discarded": draft["rate_card_version"]}


@router.post("/admin/estimating/rate-cards/draft/impact")
def card_impact(body: PublishBody | None = None, db=Depends(get_db), user: User = Depends(require_roles(*GOVERNED))):
    return _preview(db, _publish_card, user, (body or PublishBody()).change_note)


@router.post("/admin/estimating/rate-cards/draft/publish")
def publish_card(body: PublishBody, db=Depends(get_db), user: User = Depends(require_roles(*GOVERNED))):
    out = _publish_card(db, user, body.change_note, False)
    return {**out, "preview": False, "estimates_on_older_rules": len(_older_versions(db))}


# ---------------- runs ----------------

@router.get("/admin/estimating/runs")
def get_runs(db=Depends(get_db)):
    """Runs by rule version and rate card (TRD-V2-ADM-006), and the open revisions on older versions."""
    by_version = db.execute(
        """SELECT rule_version, rate_card_version, triggered_by, count(*) AS runs, min(run_at) AS first_run_at, max(run_at) AS last_run_at,
                  count(DISTINCT revision_id) AS revisions
             FROM estimate.calculation_run GROUP BY 1, 2, 3 ORDER BY max(run_at) DESC""").fetchall()
    older = _older_versions(db)
    active_rules = db.execute("SELECT rule_version FROM estimate.calculation_rule_version WHERE is_active").fetchone()
    active_card = db.execute("SELECT rate_card_version FROM estimate.rate_card_version WHERE is_active").fetchone()
    return {"active_rule_version": active_rules["rule_version"] if active_rules else None,
            "active_rate_card_version": active_card["rate_card_version"] if active_card else None,
            "by_version": by_version, "open_on_older_versions": older, "estimates_on_older_rules": len(older)}
