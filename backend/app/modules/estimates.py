"""Estimate management: estimates, revisions, lines, settings, lifecycle.

Adding a line copies all 13 source fields into the snap_* columns and freezes
capability and offering attribution in the same transaction; lines are read
from snapshots, never from the GSIM (document 01 §10.2). A change to a saved
estimate happens through a new revision; the previous one becomes SUPERSEDED
and is never edited. Every change appends an insight event and an audit event.
"""
from decimal import Decimal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, StrictBool, field_validator

from ..db import current_release_id, get_db
from ..events import record_audit, record_event
from ..identity import User, current_user
from ..offering_link import resolver
from ..offering_link.labels import resolution_label
from ..snapshot import SETTINGS_FIELDS, adjustment_rows, timeline_rows, input_hash, input_snapshot, line_rows
from .. import rule_params
from ..engine.normalise import key as engine_key
from . import full_estimate, gates, not_counted
from ..line_name import hours_blank, name_in_effect, not_scope
from ..line_role import role_in_effect

router = APIRouter(tags=["estimates"])

# A line's Productised Offering bucket, as the Results screen prints it (PLAN.md §43) and as a
# calculation run stores it (estimate.line_allocation.category, handoff_v2/docs/10 §4.7): ONE
# fragment, on the alias `r` = offering.estimate_line_resolution, so the two can never drift.
OFFERING_BUCKET_SQL = """CASE WHEN r.offering_id IS NOT NULL AND r.method IN ('OF_RECORD','OVERRIDE','HEADER_MATCH','OFF_HEADER_CAPABILITY','HEADER_ENABLING') THEN r.offering_id
                      WHEN r.method = 'ENABLING' THEN 'ENABLING'
                      WHEN r.method = 'DELIVERY_SERVICE' THEN 'DELIVERY_SERVICES'
                      WHEN r.method = 'NOT_PRODUCTISED' THEN 'NOT_PRODUCTISED'
                      ELSE 'NOT_RESOLVED' END"""
OFFERING_BUCKET_LABEL_SQL = """CASE WHEN r.offering_id IS NOT NULL AND r.method IN ('OF_RECORD','OVERRIDE','HEADER_MATCH','OFF_HEADER_CAPABILITY','HEADER_ENABLING') THEN r.offering_name
                      WHEN r.method = 'ENABLING' THEN 'Enabling (platform set-up)'
                      WHEN r.method = 'DELIVERY_SERVICE' THEN 'Delivery services'
                      WHEN r.method = 'NOT_PRODUCTISED' THEN 'Offering gap (IP signal)'
                      ELSE 'Not resolved to an offering' END"""

# Building estimates is what the application is for, so it is what signing in
# buys. The Identity-Aware Proxy has already established a @zennify.com account
# by the time a request arrives; nothing further is asked of it here. ADMIN is
# the one role that adds anything, and it adds the admin console, not this.
#
# AN ESTIMATE IS SEEN BY THE PERSON WHO BUILT IT, AND NOBODY ELSE HERE. Until
# v1.23.0 an Administrator could also read anyone's — through My estimates
# ("All estimates"), by opening its address, or by exporting it. The product
# owner narrowed that (2026-09-30, PLAN.md §28): everyone's estimates are the
# WORKSPACE OWNER's to read, and only in the Admin Console, which reads them
# through its own endpoints (console.admin_estimate). Nothing in this module
# serves another person's estimate to anyone.
EDITABLE_REVISION_STATUSES = ("DRAFT", "CALCULATED")

LINE_COLUMNS = """
  line_id, revision_id, line_no, line_kind, si_id,
  snap_platform, snap_group, snap_template_name, snap_description, snap_assumptions,
  snap_estimating_factor, snap_role, snap_level_1_hours, snap_level_2_hours, snap_level_3_hours,
  snap_scoping_guidance, snap_scoping_questions, snap_source_row_hash,
  selected_complexity, quantity, deal_assumptions, adjusted_hours, adjustment_reason,
  resolved_hours, story_name, to_confirm, chosen_role
"""


class EstimateCreate(BaseModel):
    estimate_name: str = Field(min_length=1)
    client_name: str | None = None
    estimate_id: UUID | None = None  # client-supplied idempotency key


class SettingsUpdate(BaseModel):
    """The five deal settings. Every field is optional and only what is sent
    is written: the workspace's Project settings modal used to post whatever it
    held, and on a never-saved estimate it held nothing — five missing fields,
    a 422, and Proceed went nowhere (PLAN.md §19.1, D1)."""
    overall_complexity: str | None = Field(None, pattern="^(Low|Medium|High)$")
    overall_size: str | None = Field(None, pattern="^(Small|Medium|Large)$")
    risk_level: str | None = Field(None, pattern="^(Low|Medium|High)$")
    new_logo: bool | None = None
    delivery_location: str | None = Field(None, pattern="^(Onshore|Nearshore|Offshore)$")
    # the saved "Include contingency" tick (PLAN.md §52.7): not a deal setting. It changes what is shown,
    # not what is calculated, so it is not part of the input hash and makes no run stale.
    include_contingency: StrictBool | None = None


class GsimLineCreate(BaseModel):
    si_id: str
    selected_complexity: int = Field(2, ge=1, le=3)
    quantity: Decimal = Field(Decimal(1), gt=0)
    deal_assumptions: str | None = None
    story_name: str | None = None
    line_id: UUID | None = None  # idempotency key
    # the role this library line counts as on this estimate, chosen upfront (PLAN.md §53.9 answer 12): one of the rule
    # set's four scope roles, or the library's own; omitted, the library's. The library item itself is never changed.
    role: str | None = None


class CustomLineCreate(BaseModel):
    """A custom line may be saved incomplete and completed afterwards (PLAN.md §52.5): no role is
    chosen for the estimator (there is no default), and a line with no role, no hours, no platform
    or a placeholder name is saved and reports what it lacks (`missing`); gate G1 keeps the
    estimate from being priced until it is complete."""
    template_name: str = ""
    platform: str = ""
    group: str = "Custom"
    description: str | None = None
    assumptions: str | None = None
    estimating_factor: str | None = None
    role: str | None = None
    level_1_hours: Decimal = Field(Decimal(0), ge=0)
    level_2_hours: Decimal = Field(Decimal(0), ge=0)
    level_3_hours: Decimal = Field(Decimal(0), ge=0)
    selected_complexity: int = Field(2, ge=1, le=3)
    quantity: Decimal = Field(Decimal(1), gt=0)
    story_name: str | None = None
    line_id: UUID | None = None
    # optional, so the scout has guidance to read and promotion carries it (PLAN.md §31.3, D-A5); blank stays NULL
    scoping_guidance: str | None = None
    scoping_questions: str | None = None

    @field_validator("description", "assumptions", "estimating_factor", "scoping_guidance", "scoping_questions", mode="before")
    @classmethod
    def _optional_text(cls, v):
        # a blank or whitespace-only optional field is NULL, never '': these lines feed
        # promotion and the scout, and '' used to pass every IS NOT NULL on the way to
        # the master (QA 2026-10-07, PLAN.md §41 G1)
        if isinstance(v, str):
            v = v.strip()
            return v or None
        return v

    @field_validator("template_name", "platform", "group", "role", mode="before")
    @classmethod
    def _trimmed(cls, v):
        return v.strip() if isinstance(v, str) else v


class LineUpdate(BaseModel):
    selected_complexity: int | None = Field(None, ge=1, le=3)
    quantity: Decimal | None = Field(None, gt=0)
    deal_assumptions: str | None = None
    adjusted_hours: Decimal | None = Field(None, ge=0)
    adjustment_reason: str | None = None
    story_name: str | None = None
    clear_override: bool = False
    # the fields of a CUSTOM line that are its own (PLAN.md §52.5): how an incomplete custom line, an
    # imported row among them, is completed. A library line's snapshot is the library's and is refused.
    template_name: str | None = None
    platform: str | None = None
    role: str | None = None
    level_1_hours: Decimal | None = Field(None, ge=0)
    level_2_hours: Decimal | None = Field(None, ge=0)
    level_3_hours: Decimal | None = Field(None, ge=0)
    # the offering decision for this line on this deal (PLAN.md §31.2.8 f):
    # a capability of one of the eight offerings, with the reason — the same
    # rule as an hours override. clear_offering_override returns the line to
    # the resolver's answer.
    override_capability_id: str | None = None
    override_reason: str | None = None
    clear_offering_override: bool = False


# ---------------- access helpers ----------------

def basis_problem(db, run: dict | None) -> str | None:
    """Why the full estimate of `run` was produced under rules that are no longer the rules, whatever the name of its rule
    set, or None (release 2.1.0, PLAN.md §52.4, §52.11; QA review of P10b, U1). Two signs, both read from what is stored:
      - the run's own rule set is one no estimate is calculated on any more (`rule_params.publishing_problem`);
      - the run has no fact record: it was made by a release before 2.1.0, which stored none.
    Nothing is written for it; a publish recalculates the revision."""
    if not run or run.get("total_weeks") is None:
        return None
    row = db.execute(
        """SELECT (c.fact_record IS NOT NULL) AS has_facts, v.params
             FROM estimate.calculation_run r
             LEFT JOIN estimate.calculation_result c ON c.run_id = r.run_id
             LEFT JOIN estimate.calculation_rule_version v ON v.rule_version = r.rule_version
            WHERE r.run_id = %s""", (run["run_id"],)).fetchone()
    if row is None:
        return None
    problem = rule_params.publishing_problem(row["params"]) if row["params"] is not None else None
    if problem:
        return f"on the rule set {run['rule_version']}, which was published before the rules now in force ({problem})"
    if not row["has_facts"]:
        return "by an earlier release of the application, before the rules now in force"
    return None


def withdrawal_of(rev: dict, run: dict, gate_results: list | None, active_rules: str | None, active_card: str | None,
                  basis: str | None = None) -> dict | None:
    """Why the full estimate of `run` is not served for this revision, or None when it is served. ONE
    RULE for the revision payload, My Estimates and the export (PLAN.md §52.4, §52.11; the
    coordinator's rulings on P5), and nothing stored is updated or deleted for it:

      - a frozen revision (not DRAFT or CALCULATED) keeps the figures it was calculated on;
      - an open revision that fails a gate as it stands shows no full estimate: GATES_FAILED, with
        the gate list that says what must be completed;
      - an open revision whose run was made on a rule set or rate card that is no longer the active
        one shows none either: RULES_SUPERSEDED. A publish recalculates every open revision that
        passes the gates, so what is left on other versions could not be priced on them;
      - an open revision whose run was produced under rules that are no longer the rules (`basis`, the
        answer of `basis_problem`) shows none either, under the same code, whatever its versions are
        called: after an upgrade the old rule set keeps its name until a new one is published.
    """
    if rev["status"] not in EDITABLE_REVISION_STATUSES:
        return None
    if gate_results is not None and not gates.all_pass(gate_results):
        return {"code": "GATES_FAILED",
                "text": "This estimate has no timeline, staffing plan or price until the points listed are completed: "
                        + ", ".join(gates.failing(gate_results)) + ".",
                "gates": gate_results, "run_id": run["run_id"]}
    if run["rule_version"] != active_rules or run["rate_card_version"] != active_card:
        return {"code": "RULES_SUPERSEDED",
                "text": f"The full estimate of this revision was calculated on rules {run['rule_version']} and rate card "
                        f"{run['rate_card_version']}, which are no longer in force (now {active_rules} and {active_card}). "
                        "It is withdrawn until the estimate is calculated again.",
                "run_id": run["run_id"], "rule_version": run["rule_version"], "rate_card_version": run["rate_card_version"]}
    if basis:
        return {"code": "RULES_SUPERSEDED",
                "text": f"The full estimate of this revision was calculated {basis}. It is withdrawn until the estimate is "
                        "calculated again on a rule set published for the rules now in force.",
                "run_id": run["run_id"], "rule_version": run["rule_version"], "rate_card_version": run["rate_card_version"]}
    return None


def _staffing_adjustments(db, revision_id, fe: dict | None) -> list[dict]:
    rule = {(a["row_key"], a["week_no"]): a["rule_hours"] for a in ((fe or {}).get("adjustments") or {}).get("applied", [])}
    return [{**a, "rule_hours": rule.get((a["row_key"], a["week_no"]))} for a in db.execute(
        "SELECT row_key, week_no, hours, adjusted_by, adjusted_at FROM estimate.staffing_adjustment WHERE revision_id = %s ORDER BY row_key, week_no",
        (revision_id,)).fetchall()]


def _timeline_adjustments(db, revision_id) -> list[dict]:
    """The revision's timeline adjustments (PLAN.md §72): each adjusted phase's whole difference from the calculated
    timeline, in the order of the phases. `delta_sprints` is Build's; it is null on every other phase."""
    from . import timeline_adjustments
    return [{**a, "delta_sprints": a["delta_sprints"] if a["phase"] == timeline_adjustments.BUILD else None}
            for a in timeline_adjustments.rows_of(db, revision_id)]


def _with_missing(line: dict, db=None) -> dict:
    """The line with `missing`: the fields it still lacks before gate G1 passes (PLAN.md §52.5), the
    Level or quantity nobody has chosen for an imported line among them (read when `db` is given)."""
    unconfirmed = gates.to_confirm(db, line_id=line["line_id"]).get(line["line_id"], []) if db is not None else (line.get("to_confirm") or [])
    return {**line, "missing": gates.missing_of(line, unconfirmed), "role_used": role_in_effect(line),
            "name_used": name_in_effect(line), "not_scope": not_scope(line)}


def _calculation_stale(db, revision_id) -> bool:
    """Whether the revision has been calculated and no stored run describes it as it stands now: the same
    comparison of input hashes the revision payload makes."""
    rev = db.execute("SELECT * FROM estimate.estimate_revision WHERE revision_id = %s", (revision_id,)).fetchone()
    current = input_hash(input_snapshot(rev, line_rows(db, revision_id), adjustment_rows(db, revision_id), timeline_rows(db, revision_id)))
    runs = db.execute("SELECT count(*) AS n, coalesce(bool_or(input_hash = %s), false) AS current FROM estimate.calculation_run WHERE revision_id = %s",
                      (current, revision_id)).fetchone()
    return bool(runs["n"]) and not runs["current"]


def _written(db, line: dict, *, confirm: bool = False) -> dict:
    """A line as a write answers with it (PLAN.md §63, D3).

    `resolved_hours` is what the LAST CALCULATION wrote on the line. The route used to hand it back
    untouched, so a line whose hours had just been changed to 45 answered 60, and a caller that
    read the answer showed the figure from before the change. The answer now carries two things
    that are true the moment the write lands:

      current_hours      what the line contributes now, from estimate.line_resolved_hours, the one
                         function the calculation and the revision payload already use;
      calculation_stale  whether the revision's stored calculation no longer describes it, by the
                         same input hash get_revision compares.

    and `resolved_hours` is null while the calculation is stale: a figure from a run that no longer
    describes the line is not served as the line's. A write that changed nothing leaves the
    calculation current, and then the run's figure is still the line's and is returned."""
    out = _with_missing(line, db if confirm else None)
    revision_id = line["revision_id"]
    out["current_hours"] = db.execute(
        "SELECT estimate.line_resolved_hours(l) AS h FROM estimate.estimate_line l WHERE l.line_id = %s", (line["line_id"],)).fetchone()["h"]
    out["calculation_stale"] = _calculation_stale(db, revision_id)
    if out["calculation_stale"]:
        out["resolved_hours"] = None
    return out


def offered_roles(db, library_role: str) -> list[str]:
    """The roles a library line may count as on an estimate (PLAN.md §53.9 answer 12): the active rule set's four scope
    roles, in its spelling, and the library's own role for the line. Without an active rule set, the library's roles."""
    params = db.execute("SELECT params FROM estimate.calculation_rule_version WHERE is_active").fetchone()
    if params and params["params"] and isinstance(params["params"].get("scopeRoleLabels"), dict):
        roles = not_counted.counted_roles(params["params"])
    else:
        roles = [r["role_name"] for r in db.execute("SELECT role_name FROM gsim.role ORDER BY role_name").fetchall()]
    return list(dict.fromkeys([*roles, library_role]))


def chosen_role_for(db, library_role: str, role: str) -> str | None:
    """The value of `chosen_role` for a library line asked to count as `role`: None for the library's own role, the
    offered role's spelling otherwise. Matched on the key of document 11 §3. Anything not offered is refused."""
    offered = offered_roles(db, library_role)
    match = next((r for r in offered if engine_key(r) == engine_key(role)), None)
    if match is None:
        raise HTTPException(status_code=422, detail={
            "code": "ROLE_NOT_OFFERED", "offered": offered,
            "rule": f"A library line counts as one of {', '.join(offered[:-1])} or its library role {library_role}; "
                    f"'{(role or '').strip()}' is not one of them. The library item itself is never changed."})
    return None if engine_key(match) == engine_key(library_role) else match


def library_role(db, role: str | None) -> str:
    """A role as the library spells it, matched on the key of document 11 §3 (case and spacing do not
    matter), or '' when none is chosen. A role that is not one of the library's is refused."""
    if role is None or not role.strip():
        return ""
    for row in db.execute("SELECT role_name FROM gsim.role ORDER BY role_name").fetchall():
        if engine_key(row["role_name"]) == engine_key(role):
            return row["role_name"]
    raise HTTPException(status_code=422, detail={"code": "UNKNOWN_ROLE", "rule": f"'{role.strip()}' is not one of the GSIM Roles."})


def _platform_must_be_the_librarys(db, platform: str) -> None:
    if platform and db.execute("SELECT 1 FROM gsim.platform WHERE platform_name = %s", (platform,)).fetchone() is None:
        raise HTTPException(status_code=422, detail={
            "code": "UNKNOWN_PLATFORM", "rule": f"'{platform}' is not one of the GSIM Platforms; adding a Platform is a governance decision."})


def _hours_must_rise(low, medium, high) -> None:
    if not (low <= medium <= high):
        raise HTTPException(status_code=422, detail={
            "code": "HOURS_NOT_MONOTONIC",
            "rule": "Complexity hours must rise: Low must not exceed Medium, which must not exceed High."})


def _estimate_for(db, user: User, estimate_id, write: bool = False):
    est = db.execute(
        "SELECT * FROM estimate.estimate WHERE estimate_id = %s", (estimate_id,)
    ).fetchone()
    if est is None:
        raise HTTPException(status_code=404, detail={"code": "ESTIMATE_NOT_FOUND", "rule": "No such estimate."})
    # AN ESTIMATE IS ITS OWNER'S, to read as well as to change. No role opens
    # someone else's here — not ADMIN, and not the workspace owner either: the
    # workspace owner reads everyone's in the Admin Console, never through the
    # workspace (product owner, PLAN.md §28, narrowing §19.7). One check for
    # read and write alike, so there is no second rule to drift.
    if est["owner_user_id"] != user.user_id:
        raise HTTPException(status_code=403, detail={
            "code": "FORBIDDEN", "rule": "An estimate is visible only to the person who built it."})
    if write and est["status"] == "ARCHIVED":
        raise HTTPException(status_code=409, detail={"code": "ESTIMATE_ARCHIVED", "rule": "An archived estimate is read-only."})
    return est


def _revision_for(db, user: User, revision_id, write: bool = False):
    # A WRITE LOCKS THE REVISION ROW FIRST. The status check below and the write
    # that follows it used to run with no lock, while create_revision copied the
    # lines and then marked the old revision SUPERSEDED: a write that passed the
    # check could land in the superseded revision after the copy, and was lost
    # from the new one. The row lock makes the check and the write one step, and
    # create_revision takes the same lock before copying (PLAN.md §41).
    rev = db.execute(
        "SELECT * FROM estimate.estimate_revision WHERE revision_id = %s" + (" FOR UPDATE" if write else ""), (revision_id,)
    ).fetchone()
    if rev is None:
        raise HTTPException(status_code=404, detail={"code": "REVISION_NOT_FOUND", "rule": "No such revision."})
    est = _estimate_for(db, user, rev["estimate_id"], write=write)
    if write and rev["status"] not in EDITABLE_REVISION_STATUSES:
        raise HTTPException(
            status_code=409,
            detail={"code": "REVISION_IMMUTABLE",
                    "rule": f"A {rev['status']} revision is never edited; create a new revision instead."},
        )
    return rev, est


def _active_rule(db) -> str:
    return db.execute(
        "SELECT rule_version FROM estimate.calculation_rule_version WHERE is_active"
    ).fetchone()["rule_version"]


def _next_line_no(db, revision_id) -> int:
    """The next line number on this revision, allocated under the revision's lock.

    A bare max()+1 is a check-then-act: two concurrent line adds read the same
    number and the second loses to UNIQUE (revision_id, line_no). Nothing was
    corrupted, but the loser's WHOLE REQUEST aborted with an opaque
    500 DATABASE_ERROR, because translate_db_error has no mapping for that
    constraint. Eight concurrent adds stored two and lost six. The worst case is
    an SDW import, which calls this once per worksheet row inside one long
    transaction, so a single concurrent add anywhere in the revision threw away
    a two-hundred-row upload (PLAN.md §25).

    Taking the revision's own row lock first serialises the allocation: the
    second caller waits, then reads a max that already includes the first
    caller's line. The lock is held to the end of the transaction, so an import
    takes it once and keeps it — which is what we want, since an import and a
    concurrent single add cannot sensibly interleave anyway."""
    db.execute("SELECT 1 FROM estimate.estimate_revision WHERE revision_id = %s FOR UPDATE", (revision_id,))
    return db.execute(
        "SELECT coalesce(max(line_no), 0) + 1 AS n FROM estimate.estimate_line WHERE revision_id = %s",
        (revision_id,),
    ).fetchone()["n"]


def _freeze_attribution(db, line_id, si_id):
    db.execute(
        """
        INSERT INTO estimate.estimate_line_capability_attribution
        SELECT %(line)s, c.release_id, c.l1_key, c.l1_name, c.sub_cap_id, c.sub_cap_name, c.l3_id
          FROM mapping.v_scope_item_capability c
          JOIN capref.capability_release r ON r.release_id = c.release_id AND r.is_current
         WHERE c.si_id = %(si)s
        """,
        {"line": line_id, "si": si_id},
    )
    # the offering attribution is the direct, reviewed decision (migration
    # 0016): the primary offering and the ones the item also delivers, frozen
    # with the release in force. release_id is kept for the row's lineage even
    # though the link does not move with a catalogue release.
    db.execute(
        """
        INSERT INTO estimate.estimate_line_offering_attribution
        SELECT %(line)s, r.release_id, o.offering_id, o.offering_name, o.is_primary, o.mapping_basis
          FROM offering.v_rail o
          CROSS JOIN capref.capability_release r
         WHERE r.is_current AND o.si_id = %(si)s
        """,
        {"line": line_id, "si": si_id},
    )


def _resolve(db, line, override_capability_id=None, override_reason=None):
    """One offering decision for the line, from the mapping of record (PLAN.md §43), frozen with it."""
    try:
        return resolver.resolve_line(db, line, override_capability_id, override_reason)
    except resolver.UnknownCapability as exc:
        raise HTTPException(status_code=422, detail={"code": "UNKNOWN_CAPABILITY", "rule": str(exc)}) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail={"code": "OVERRIDE_NEEDS_REASON", "rule": str(exc)}) from exc


def _revision_payload(db, rev, viewer: User | None = None):
    # current_hours is what the line says NOW, resolved by the same database
    # function the calculation uses; resolved_hours is what the last run wrote.
    # They differ the moment a tier, quantity or override changes after a run,
    # and the interface must show the line's own figure rather than a total it
    # no longer belongs to.
    lines = db.execute(
        f"""
        SELECT {LINE_COLUMNS}, estimate.line_resolved_hours(l) AS current_hours
          FROM estimate.estimate_line l WHERE revision_id = %s ORDER BY line_no
        """,
        (rev["revision_id"],),
    ).fetchall()
    # the frozen attribution for every line in two queries, not two per line:
    # a forty-line revision used to cost eighty round trips on every open
    ids = [line["line_id"] for line in lines]
    caps: dict = {}
    offs: dict = {}
    if ids:
        for a in db.execute(
            """SELECT line_id, release_id, l1_key, l1_name, sub_cap_id, sub_cap_name, l3_id
                 FROM estimate.estimate_line_capability_attribution
                WHERE line_id = ANY(%s) ORDER BY sub_cap_id, l3_id""",
            (ids,),
        ).fetchall():
            caps.setdefault(a.pop("line_id"), []).append(a)
        for a in db.execute(
            """SELECT line_id, release_id, offering_id, offering_name, is_primary, mapping_basis
                 FROM estimate.estimate_line_offering_attribution
                WHERE line_id = ANY(%s) ORDER BY is_primary DESC, offering_id""",
            (ids,),
        ).fetchall():
            offs.setdefault(a.pop("line_id"), []).append(a)
    resolutions: dict = {}
    if ids:
        for a in db.execute(
            f"""SELECT {resolver.RESOLUTION_COLUMNS} {resolver.RESOLUTION_FROM} WHERE r.line_id = ANY(%s)""",  # noqa: S608
            (ids,),
        ).fetchall():
            resolutions[a.pop("line_id")] = a
    # what the custom-scope scout knows about each custom line that is not yet
    # in the library (0017, PLAN.md §31.3.6): counts and the cluster's state, or
    # the library item it looks like — the quiet note on the line
    from .scout import line_hints
    hints = line_hints(db, [line for line in lines if line["line_kind"] == "CUSTOM" and line["si_id"] is None], rev["estimate_id"])
    # a line refreshed by an Administrator's edit of its item (0018, PLAN.md
    # §31.4) says so: the latest refresh event, its reason, and what moved
    refreshes: dict = {}
    if ids:
        for a in db.execute(
            """SELECT DISTINCT ON (line_id) line_id, occurred_at, actor_user_id, before_value, after_value
                 FROM insight.estimate_event
                WHERE estimate_id = %s AND line_id = ANY(%s) AND event_type = 'LINE_REFRESHED_FROM_LIBRARY'
                ORDER BY line_id, occurred_at DESC""",
            (rev["estimate_id"], ids),
        ).fetchall():
            after_v = a["after_value"] or {}
            refreshes[a["line_id"]] = {"at": a["occurred_at"], "by": a["actor_user_id"], "reason": after_v.get("reason"),
                                       "edit_id": after_v.get("edit_id"),
                                       "fields": sorted(k for k in after_v if k.startswith("snap_")),
                                       "before": a["before_value"]}
    # the catalogue's own candidates for each line's item (0024, PLAN.md §45): the productised
    # offerings the derivation reaches, with the ones tied at the top marked. Evidence beside the
    # line's offering of record — the owner, 2026-10-07: an item may sit under two offerings so
    # long as both are listed when the line is traced; the mapping of record stays the link
    candidates: dict = {}
    si_ids = sorted({line["si_id"] for line in lines if line["si_id"]})
    if si_ids:
        for c in db.execute(
            """SELECT d.si_id, x.offering_id, o.offering_name, d.offering_id AS catalogue_offering_id,
                      (d.alignment_status = 'MULTIPLE_CANDIDATES') AS tied, d.is_primary
                 FROM mapping.v_scope_item_offering_derived d
                 JOIN capref.capability_release r ON r.release_id = d.release_id AND r.is_current
                 JOIN offering.offering_catalogue_crosswalk x ON x.catalogue_offering_id = d.offering_id
                 JOIN offering.offering o ON o.offering_id = x.offering_id
                WHERE d.si_id = ANY(%s)
                ORDER BY d.si_id, d.is_primary DESC, tied DESC, d.offering_id""",
            (si_ids,),
        ).fetchall():
            candidates.setdefault(c.pop("si_id"), []).append(c)
    # a SUPERSEDED revision prints the mapping of record's answer where it stores none, marked (PLAN.md §42)
    from_record = False
    for line in lines:
        line["missing"] = gates.missing_of(line, line.get("to_confirm") or [])
        line["role_used"] = role_in_effect(line)
        # the name the line goes by, and whether it is scope at all (line_name.py; PLAN.md §53.9 answer 15)
        line["name_used"], line["not_scope"] = name_in_effect(line), not_scope(line)
        line["capability_attribution"] = caps.get(line["line_id"], [])
        line["offering_attribution"] = offs.get(line["line_id"], [])
        res = resolver.effective_resolution(db, line, resolutions.get(line["line_id"]), rev["status"])
        from_record = from_record or bool(res and res.get("from_current_record"))
        line["offering_resolution"] = res
        line["offering_label"] = resolution_label(res, line["line_kind"])
        line["catalogue_candidates"] = candidates.get(line["si_id"], []) if line["si_id"] else []
        line["catalogue_tied"] = [c["offering_id"] for c in line["catalogue_candidates"] if c["tied"]]
        line["scout"] = hints.get(line["line_id"])
        line["library_refresh"] = refreshes.get(line["line_id"])
    # Which run to show, and whether it still describes these lines — asked the
    # way the export asks it (by input hash, not by timestamp), so a screen and
    # a workbook can never disagree about whether a total is current.
    #
    # Ordering by run_at alone cannot answer it: run_at defaults to now(), which
    # is the transaction clock, so two runs in one transaction tie and "latest"
    # becomes arbitrary. Preferring the run whose hash matches the lines in hand
    # is both deterministic and the question actually being asked.
    current_hash = input_hash(input_snapshot(rev, lines, adjustment_rows(db, rev["revision_id"]), timeline_rows(db, rev["revision_id"])))
    run = db.execute(
        """
        SELECT r.run_id, r.rule_version, r.rate_card_version, r.triggered_by, r.input_hash, r.status, r.warnings, r.run_at,
               c.scope_hours, c.hours_by_role, c.hours_by_platform, c.total_weeks,
               (r.input_hash = %(hash)s) AS describes_current_lines
          FROM estimate.calculation_run r
          LEFT JOIN estimate.calculation_result c ON c.run_id = r.run_id
         WHERE r.revision_id = %(rev)s
         ORDER BY (r.input_hash = %(hash)s) DESC, r.run_at DESC
         LIMIT 1
        """,
        {"rev": rev["revision_id"], "hash": current_hash},
    ).fetchone()
    stale = bool(run) and not run["describes_current_lines"]
    # version 2 (handoff_v2/docs/09 §5.2): the full estimate of the run shown, or null for a revision
    # with no run or whose run is a version-1 hours-only run (TRD-V2-API-001); and whether the
    # revision's versions are still the active ones
    fe = (full_estimate.visible_to(full_estimate.from_run(db, run, stale=stale, include_contingency=rev["include_contingency"]), viewer)
          if run and run["total_weeks"] is not None else None)
    active = db.execute(
        "SELECT (SELECT rule_version FROM estimate.calculation_rule_version WHERE is_active) AS rules, "
        "(SELECT params FROM estimate.calculation_rule_version WHERE is_active) AS params, "
        "(SELECT params -> 'contingencyPct' FROM estimate.calculation_rule_version WHERE is_active) AS contingency_pct, "
        "(SELECT rate_card_version FROM estimate.rate_card_version WHERE is_active) AS card").fetchone()
    # THE GATES OF THE REVISION AS IT STANDS (PLAN.md §52.4), every one listed, so a screen can say what
    # must be completed. None when no rule set is active to judge the roles and platforms by.
    gate_results = gates.of_revision(db, rev["revision_id"], active["params"]) if active["params"] else None
    # A FULL ESTIMATE MADE ON A SUPERSEDED RULE SET OR RATE CARD IS WITHDRAWN FROM AN OPEN REVISION
    # (PLAN.md §52.4, §52.11). A publish recalculates every open revision that passes the gates, so
    # an open revision whose shown run is on other versions than the active ones is one that could
    # not be priced on them. Nothing stored is updated or deleted (run output is immutable): the run
    # stays as history and is simply not served. Decided by comparing the run's own rule version and
    # rate card with the active ones. A frozen revision keeps the figures it was calculated on.
    withdrawn = withdrawal_of(rev, run, gate_results, active["rules"], active["card"], basis_problem(db, run)) if fe is not None else None
    if withdrawn:
        fe = None
        # nothing of the withdrawn estimate is served: not its timeline, and not the size it derived
        run = {**run, "total_weeks": None}
        rev = {**rev, "overall_size": None}
    # only a calculated revision can be on older rules: a never-calculated one has no version yet (code review S-1)
    rules_outdated = run is not None and rev["rule_version"] != active["rules"]
    rate_card_outdated = run is not None and rev["rate_card_version"] is not None and rev["rate_card_version"] != active["card"]
    # Hours by resolved offering: the lines' own resolved_hours (what the last
    # run wrote) grouped by the frozen resolution, plus the three rows that
    # make the table sum to the scope total — enabling, not productised, not
    # resolved. Computed here, not stored: estimate.calculation_result keeps
    # the two columns the schema of record gives it.
    offerings = ([] if not run else
                 resolver.hours_by_offering_from_lines(lines) if from_record else _hours_by_offering(db, rev["revision_id"]))
    without_reason = sum(1 for l in lines if l["adjusted_hours"] is not None and not (l["adjustment_reason"] or "").strip())
    # no deal header since v1.33.0 (PLAN.md §43): the offering filter finds items, it declares nothing
    return {**rev, "lines": lines, "latest_run": run, "calculation_stale": stale,
            "full_estimate": fe, "full_estimate_withdrawn": withdrawn, "gates": gate_results,
            # the scope roles the rules count and why the others are left out, for the notices of the workspace (PLAN.md §53.9 answer 9)
            "scope_rules": not_counted.rules(active["params"]),
            # the checks of the full estimate, each OK or Check with one sentence: one list for the screen, the connector and the export
            "checks": (full_estimate.check_list(fe, lines, adjusted_without_reason=without_reason,
                                                versions_current=not rules_outdated and not rate_card_outdated) if fe else None),
            # the saved staffing adjustments, each with the rules' own figure for its cell where a served run knows it
            "staffing_adjustments": _staffing_adjustments(db, rev["revision_id"], fe),
            # the saved timeline adjustments (PLAN.md §72): empty when the timeline is the calculated one
            "timeline_adjustments": _timeline_adjustments(db, rev["revision_id"]),
            # decision D30: a reason for adjusted hours is optional; the lines that carry none are counted, never refused
            "adjusted_without_reason": without_reason,
            "rules_outdated": rules_outdated, "rate_card_outdated": rate_card_outdated,
            # gate G5's answer as a plain fact (PLAN.md §63, G1): a new revision SHOWS Medium, Medium, not a new logo
            # and Onshore because the columns are NOT NULL with defaults, and nobody has chosen them. They are chosen
            # when a calculation carries all four, which is what makes this true.
            "settings_chosen": gates.settings_were_chosen(db, rev["revision_id"]),
            "active_rule_version": active["rules"], "active_rate_card_version": active["card"],
            # document 12 §2: the settings modal's risk pills carry the contingency each sets, read from the active rules
            "rules_in_force": {"rule_version": active["rules"], "rate_card_version": active["card"], "contingency_pct": active["contingency_pct"] or {}},
            "hours_by_offering": offerings,
            "lines_refreshed_from_library": sum(1 for line in lines if line.get("library_refresh"))}


def _hours_by_offering(db, revision_id) -> list[dict]:
    """Hours by the line's Productised Offering of record (PLAN.md §43; §31.2.5).
    The offerings first; then the rows that make the column sum to the scope
    total: enabling (platform set-up), delivery services, not productised (the
    gap signal), not resolved (custom lines, or an item awaiting its decision).
    Hours only; version 1 resolves hours."""
    return db.execute(
        f"""
        WITH bucketed AS (
          SELECT {OFFERING_BUCKET_SQL} AS bucket,
                 {OFFERING_BUCKET_LABEL_SQL} AS label,
                 -- what the line says NOW, as the revision screen and the hash-matched export print it;
                 -- l.resolved_hours is what the LAST calculate wrote and lags an edit (PLAN.md §41 E3)
                 estimate.line_resolved_hours(l) AS resolved_hours
            FROM estimate.estimate_line l
            LEFT JOIN offering.estimate_line_resolution r ON r.line_id = l.line_id
           WHERE l.revision_id = %s
        )
        SELECT bucket, label, coalesce(sum(resolved_hours), 0) AS hours, count(*) AS lines
          FROM bucketed
         GROUP BY bucket, label
         ORDER BY CASE bucket WHEN 'ENABLING' THEN 1 WHEN 'DELIVERY_SERVICES' THEN 2
                              WHEN 'NOT_PRODUCTISED' THEN 3 WHEN 'NOT_RESOLVED' THEN 4 ELSE 0 END,
                  hours DESC, label
        """,  # noqa: S608 — fixed fragments
        (revision_id,),
    ).fetchall()


# ---------------- estimates ----------------

@router.post("/estimates", status_code=201)
def create_estimate(body: EstimateCreate, db=Depends(get_db), user: User = Depends(current_user)):
    if body.estimate_id:
        existing = db.execute(
            "SELECT estimate_id, owner_user_id FROM estimate.estimate WHERE estimate_id = %s",
            (body.estimate_id,),
        ).fetchone()
        if existing:  # idempotent retry
            if existing["owner_user_id"] != user.user_id:
                raise HTTPException(status_code=409, detail={"code": "ID_TAKEN", "rule": "This estimate id belongs to another owner."})
            return get_estimate(existing["estimate_id"], db, user)
    est = db.execute(
        """
        INSERT INTO estimate.estimate (estimate_id, estimate_name, client_name, owner_user_id)
        VALUES (coalesce(%s, gen_random_uuid()), %s, %s, %s) RETURNING *
        """,
        (body.estimate_id, body.estimate_name, body.client_name, user.user_id),
    ).fetchone()
    rev = db.execute(
        """
        INSERT INTO estimate.estimate_revision (estimate_id, revision_no, capability_release_id, rule_version, created_by)
        VALUES (%s, 1, %s, %s, %s) RETURNING *
        """,
        (est["estimate_id"], current_release_id(db), _active_rule(db), user.user_id),
    ).fetchone()
    record_event(db, user.user_id, "ESTIMATE_CREATED", est["estimate_id"],
                 after={"estimate_name": est["estimate_name"], "client_name": est["client_name"]})
    record_event(db, user.user_id, "REVISION_CREATED", est["estimate_id"], rev["revision_id"],
                 after={"revision_no": 1})
    record_audit(db, user.user_id, "CREATE_ESTIMATE", "estimate.estimate", est["estimate_id"],
                 {"name": est["estimate_name"]})
    return {**est, "revisions": [rev]}


@router.get("/estimates")
def list_estimates(scope: str = "mine", include_archived: bool = False,
                   db=Depends(get_db), user: User = Depends(current_user)):
    # MY ESTIMATES IS ALWAYS YOURS — for an Administrator and for the workspace
    # owner too. Everyone's estimates are listed in the Admin Console, to the
    # workspace owner alone (PLAN.md §28). `scope=all` is refused rather than
    # quietly answered with "mine", so a client that asks for everything is
    # told where everything is instead of being misled by a partial list.
    if scope != "mine":
        raise HTTPException(status_code=403, detail={
            "code": "FORBIDDEN",
            "rule": "This list is always your own estimates. Everyone's are read in the Admin Console, by the workspace owner."})
    rows = db.execute(
        """
        SELECT e.estimate_id, e.estimate_name, e.client_name, e.owner_user_id, e.status,
               e.created_at, e.updated_at,
               r.revision_id AS latest_revision_id, r.revision_no AS latest_revision_no,
               r.status AS latest_revision_status,
               r.rule_version, r.rate_card_version, r.capability_release_id, r.overall_complexity, r.overall_size,
               r.risk_level, r.new_logo, r.delivery_location,
               (SELECT c.scope_hours FROM estimate.calculation_run cr
                 JOIN estimate.calculation_result c ON c.run_id = cr.run_id
                WHERE cr.revision_id = r.revision_id ORDER BY cr.run_at DESC LIMIT 1) AS scope_hours,
               (SELECT c.revenue_with_contingency FROM estimate.calculation_run cr
                 JOIN estimate.calculation_result c ON c.run_id = cr.run_id
                WHERE cr.revision_id = r.revision_id ORDER BY cr.run_at DESC LIMIT 1) AS revenue_with_contingency,
               -- My Estimates shows the estimate as saved (PLAN.md §52.7): the tick, both revenues, and whether the plan is adjusted
               r.include_contingency,
               (EXISTS (SELECT 1 FROM estimate.staffing_adjustment sa WHERE sa.revision_id = r.revision_id)
                OR EXISTS (SELECT 1 FROM estimate.timeline_adjustment ta WHERE ta.revision_id = r.revision_id)) AS adjusted,
               EXISTS (SELECT 1 FROM estimate.calculation_run cr WHERE cr.revision_id = r.revision_id) AS has_run,
               -- document 12 §4: the latest revision calculated on rules or a card no longer active
               (EXISTS (SELECT 1 FROM estimate.calculation_run cr WHERE cr.revision_id = r.revision_id)
                AND (r.rule_version IS DISTINCT FROM (SELECT rule_version FROM estimate.calculation_rule_version WHERE is_active)
                     OR r.rate_card_version IS DISTINCT FROM (SELECT rate_card_version FROM estimate.rate_card_version WHERE is_active))) AS rules_outdated
          FROM estimate.estimate e
          JOIN LATERAL (SELECT * FROM estimate.estimate_revision x
                         WHERE x.estimate_id = e.estimate_id ORDER BY x.revision_no DESC LIMIT 1) r ON true
         WHERE e.owner_user_id = %(uid)s
           AND (%(archived)s OR e.status <> 'ARCHIVED')
           -- AN ESTIMATE WITH NO SAVED LINES IS NOT AN ESTIMATE.
           --
           -- Opening the workspace used to be enough to put a row on this list:
           -- the estimate was written the moment the button was pressed, so the
           -- list filled with names of things nobody had built. The rule the
           -- product owner set is the honest one — this list is estimates that
           -- have lines and were saved — and it is the same rule the workspace
           -- has always applied to its own contents: nothing counts until Save.
           --
           -- "Any revision", not the latest: a superseded revision's lines are
           -- still work that was done, and an estimate does not vanish from the
           -- list because its newest revision happens to be empty.
           AND EXISTS (SELECT 1
                         FROM estimate.estimate_revision xr
                         JOIN estimate.estimate_line xl ON xl.revision_id = xr.revision_id
                        WHERE xr.estimate_id = e.estimate_id)
         ORDER BY e.updated_at DESC
        """,
        {"uid": user.user_id, "archived": include_archived},
    ).fetchall()
    # the same question the workspace and the export ask: does a run describe
    # the lines as they stand? Asked by input hash, so the list never shows a
    # total its own lines contradict without saying so
    active_rules = db.execute("SELECT params FROM estimate.calculation_rule_version WHERE is_active").fetchone()
    active_params = active_rules["params"] if active_rules else None
    for row in rows:
        stale = False
        shown = None
        if row["has_run"]:
            current = input_hash(input_snapshot(row, line_rows(db, row["latest_revision_id"]), adjustment_rows(db, row["latest_revision_id"]), timeline_rows(db, row["latest_revision_id"])))
            stale = db.execute(
                "SELECT 1 FROM estimate.calculation_run WHERE revision_id = %s AND input_hash = %s LIMIT 1",
                (row["latest_revision_id"], current),
            ).fetchone() is None
            # the run the revision payload shows: the one that describes the lines and adjustments as they
            # stand, else the latest (run_at is the transaction clock, so "latest" alone can tie)
            shown = db.execute(
                """SELECT cr.run_id, cr.rule_version, c.scope_hours, c.revenue, c.contingency_pct, c.contingency, c.revenue_with_contingency, c.total_weeks,
                          c.allocated_hours AS staffed_hours
                     FROM estimate.calculation_run cr JOIN estimate.calculation_result c ON c.run_id = cr.run_id
                    WHERE cr.revision_id = %s ORDER BY (cr.input_hash = %s) DESC, cr.run_at DESC LIMIT 1""",
                (row["latest_revision_id"], current)).fetchone()
            if shown:
                row["scope_hours"], row["revenue_with_contingency"] = shown["scope_hours"], shown["revenue_with_contingency"]
        row["calculation_stale"] = stale
        # an open revision whose full estimate is on superseded rules or rates shows no price (PLAN.md §52.11):
        # the same rule as the revision payload's `full_estimate_withdrawn`
        open_revision = row["latest_revision_status"] in EDITABLE_REVISION_STATUSES
        # and an open revision that fails a gate as it stands is "scope to complete": no price either
        failing = gates.failing(gates.of_revision(db, row["latest_revision_id"], active_params)) if (open_revision and active_params) else []
        # G5 (the four adjusting factors) is asked when the estimator calculates, never while lines are designed
        # (PLAN.md §53.9 answer 17): the list does not report it
        row["to_complete"] = any(g != "G5" for g in failing)
        row["gates_failing"] = [g for g in failing if g != "G5"]
        # the same rule as the revision payload and the export (`withdrawal_of`): gates failing, or superseded versions
        row["full_estimate_withdrawn"] = open_revision and bool(row["has_run"]) and (
            bool(row["rules_outdated"]) or bool(failing) or basis_problem(db, shown) is not None)
        if row["full_estimate_withdrawn"]:
            row["revenue_with_contingency"] = None
        # the figure as saved: with contingency when the estimate was saved ticked, without when it was not
        figures = {} if (row["full_estimate_withdrawn"] or not shown) else shown
        for k in ("revenue", "contingency_pct", "contingency", "total_weeks", "staffed_hours"):
            row[k] = figures.get(k)
        row["price"] = (row["revenue_with_contingency"] if row["include_contingency"] else row["revenue"]) if figures else None
        for k in ("rule_version", "rate_card_version", "capability_release_id", "overall_complexity", "overall_size",
                  "risk_level", "new_logo", "delivery_location", "has_run"):
            row.pop(k, None)
    return {"estimates": rows}


@router.get("/estimates/{estimate_id}")
def get_estimate(estimate_id: UUID, db=Depends(get_db), user: User = Depends(current_user)):
    est = _estimate_for(db, user, estimate_id)
    revisions = db.execute(
        "SELECT * FROM estimate.estimate_revision WHERE estimate_id = %s ORDER BY revision_no",
        (estimate_id,),
    ).fetchall()
    return {**est, "revisions": revisions}


class EstimateHeader(BaseModel):
    """What the build bar edits: the estimate's own name and its client. The
    revisions, their lines and their snapshots are untouched by a rename."""
    estimate_name: str | None = None
    client_name: str | None = None


# The deal-offerings header (GET/PUT /estimates/{id}/offerings, offering.estimate_deal_offering)
# went out of use in v1.33.0 (PLAN.md §43): the offering filter finds Scope Items, it never
# declared what a deal is sold as. The table stays until a PLAN proposal drops it.


@router.patch("/estimates/{estimate_id}")
def rename_estimate(estimate_id: UUID, body: EstimateHeader,
                    db=Depends(get_db), user: User = Depends(current_user)):
    est = _estimate_for(db, user, estimate_id, write=True)
    name = (body.estimate_name if body.estimate_name is not None else est["estimate_name"]).strip()
    if not name:
        raise HTTPException(status_code=422, detail={
            "code": "ESTIMATE_NAME_REQUIRED", "rule": "Name the estimate — it is how you find it again."})
    client = body.client_name if body.client_name is not None else est["client_name"]
    client = (client or "").strip() or None
    updated = db.execute(
        "UPDATE estimate.estimate SET estimate_name = %s, client_name = %s, updated_at = now() WHERE estimate_id = %s RETURNING *",
        (name, client, estimate_id),
    ).fetchone()
    # the audit event only: insight.estimate_event is the estimation-function's
    # training signal and a rename carries none, so it stays out of the dataset
    record_audit(db, user.user_id, "RENAME_ESTIMATE", "estimate.estimate", estimate_id,
                 {"estimate_name": name, "client_name": client})
    return updated


@router.post("/estimates/{estimate_id}/archive")
def archive_estimate(estimate_id: UUID, db=Depends(get_db), user: User = Depends(current_user)):
    est = _estimate_for(db, user, estimate_id)
    if est["owner_user_id"] != user.user_id:
        raise HTTPException(status_code=403, detail={
            "code": "FORBIDDEN", "rule": "Only the person who built an estimate may archive it."})
    if est["status"] == "ARCHIVED":  # idempotent: archiving twice is one archive
        return {"estimate_id": estimate_id, "status": "ARCHIVED"}
    db.execute(
        "UPDATE estimate.estimate SET status = 'ARCHIVED', updated_at = now() WHERE estimate_id = %s",
        (estimate_id,),
    )
    record_event(db, user.user_id, "ARCHIVED", estimate_id, before={"status": est["status"]}, after={"status": "ARCHIVED"})
    record_audit(db, user.user_id, "ARCHIVE_ESTIMATE", "estimate.estimate", estimate_id)
    return {"estimate_id": estimate_id, "status": "ARCHIVED"}


# What makes an estimate un-deletable. Both are things outside the estimate that
# would be left pointing at nothing, and neither is the estimate's to erase — so
# the answer is to archive instead, exactly as with a used Scope Item.
_DELETION_BLOCKERS = (
    ("""
     SELECT 1 FROM govern.scope_item_candidate c
       JOIN estimate.estimate_line l ON l.line_id = c.origin_line_id
       JOIN estimate.estimate_revision r ON r.revision_id = l.revision_id
      WHERE r.estimate_id = %s LIMIT 1
     """,
     "A Scope Item was proposed for the shared library from a line in this estimate, "
     "so where it came from is on the record."),
    # v1 never writes an outcome — there is no endpoint for it — so this can only
    # bite later, which is exactly when it should. The collective store's tables
    # are insert-and-update for the application role and never delete; widening
    # that to remove one estimate would be the wrong trade.
    ("SELECT 1 FROM insight.estimate_outcome WHERE estimate_id = %s",
     "A commercial outcome has been recorded against this estimate, and the "
     "collective store learns from it."),
)


@router.delete("/estimates/{estimate_id}")
def delete_estimate(estimate_id: UUID, db=Depends(get_db), user: User = Depends(current_user)):
    """Remove an estimate outright — for the one saved by accident.

    Archiving is the reversible act: the estimate stays, read-only, and its
    revisions stay with it. This is the other one, and it is permanent, so it is
    the owner's alone (an Administrator may do it on their behalf) and it is
    refused when something outside the estimate would be left pointing at it.

    Two things deliberately survive. `insight.estimate_event` carries no foreign
    key to the estimate — the collective store is decoupled by design — so the
    journal of what was done keeps its rows and the pattern layer keeps its
    history. And `audit.audit_event` records the deletion itself, because the
    insight vocabulary has no event type for it and a permanent removal that
    left no trace would not be reviewable by the next person.
    """
    est = db.execute(
        "SELECT * FROM estimate.estimate WHERE estimate_id = %s FOR UPDATE", (estimate_id,)
    ).fetchone()
    if est is None:
        raise HTTPException(status_code=404, detail={"code": "ESTIMATE_NOT_FOUND", "rule": "No such estimate."})
    if est["owner_user_id"] != user.user_id:
        raise HTTPException(status_code=403, detail={
            "code": "FORBIDDEN", "rule": "Only the person who built an estimate may delete it."})

    for sql, why in _DELETION_BLOCKERS:
        if db.execute(sql, (estimate_id,)).fetchone():
            raise HTTPException(status_code=409, detail={
                "code": "ESTIMATE_STILL_REFERENCED",
                "rule": f"{why} Archive it instead — that keeps the estimate and its record, read-only."})

    revisions = [r["revision_id"] for r in db.execute(
        "SELECT revision_id FROM estimate.estimate_revision WHERE estimate_id = %s", (estimate_id,)
    ).fetchall()]
    lines = 0
    if revisions:
        lines = db.execute(
            "SELECT count(*) AS n FROM estimate.estimate_line WHERE revision_id = ANY(%s)", (revisions,)
        ).fetchone()["n"]
        # inwards from the leaves; the attribution, import rows and allocations
        # follow their parents by ON DELETE CASCADE
        db.execute("DELETE FROM estimate.export_job WHERE revision_id = ANY(%s)", (revisions,))
        db.execute(
            """
            DELETE FROM estimate.calculation_result WHERE run_id IN
              (SELECT run_id FROM estimate.calculation_run WHERE revision_id = ANY(%s))
            """,
            (revisions,),
        )
        db.execute("DELETE FROM estimate.calculation_run WHERE revision_id = ANY(%s)", (revisions,))
        db.execute("DELETE FROM estimate.import_job WHERE revision_id = ANY(%s)", (revisions,))
        # deleting the whole estimate is the one write that may touch a frozen
        # revision's lines (0022 trg_frozen_revision); the flag is transaction-local
        db.execute("SELECT set_config('estimate.allow_frozen_write', 'on', true)")
        db.execute("DELETE FROM estimate.estimate_line WHERE revision_id = ANY(%s)", (revisions,))
        db.execute("DELETE FROM estimate.estimate_revision WHERE estimate_id = %s", (estimate_id,))
    db.execute("DELETE FROM estimate.estimate WHERE estimate_id = %s", (estimate_id,))
    record_audit(db, user.user_id, "DELETE_ESTIMATE", "estimate.estimate", estimate_id,
                 {"estimate_name": est["estimate_name"], "client_name": est["client_name"],
                  "status": est["status"], "revisions": len(revisions), "lines": lines,
                  "owner": est["owner_user_id"]})
    return {"deleted": estimate_id, "revisions": len(revisions), "lines": lines}


# ---------------- revisions ----------------

@router.post("/estimates/{estimate_id}/revisions", status_code=201)
def create_revision(estimate_id: UUID, db=Depends(get_db), user: User = Depends(current_user)):
    _estimate_for(db, user, estimate_id, write=True)
    # THE PARENT IS LOCKED, NOT THE LATEST CHILD. `ORDER BY revision_no DESC
    # LIMIT 1 FOR UPDATE` locks whichever row it found — and under READ
    # COMMITTED a caller that waited on that lock re-checks the row's own WHERE
    # clause, not the ORDER BY ... LIMIT. So the second caller woke up holding
    # the now-superseded revision as `prev` and reused its revision_no:
    # UNIQUE (estimate_id, revision_no) saved the data and handed the caller a
    # 409 REVISION_NUMBER_TAKEN for a request that should simply have succeeded
    # (PLAN.md §25). Locking the estimate makes "which revision is latest" a
    # question only one caller can be asking at a time.
    db.execute("SELECT 1 FROM estimate.estimate WHERE estimate_id = %s FOR UPDATE", (estimate_id,))
    prev = db.execute(
        "SELECT * FROM estimate.estimate_revision WHERE estimate_id = %s ORDER BY revision_no DESC LIMIT 1 FOR UPDATE",
        (estimate_id,),
    ).fetchone()
    rev = db.execute(
        """
        INSERT INTO estimate.estimate_revision
          (estimate_id, revision_no, overall_complexity, overall_size, risk_level, new_logo, delivery_location, include_contingency,
           capability_release_id, rule_version, created_by)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING *
        """,
        # the new revision is the estimate as it was saved: the contingency tick comes with it (PLAN.md §52.7)
        (estimate_id, prev["revision_no"] + 1, prev["overall_complexity"], prev["overall_size"],
         prev["risk_level"], prev["new_logo"], prev["delivery_location"], prev["include_contingency"],
         current_release_id(db), _active_rule(db), user.user_id),
    ).fetchone()
    # carry the lines forward FROM THEIR SNAPSHOTS — never re-read from gsim
    old_lines = db.execute(
        f"SELECT {LINE_COLUMNS} FROM estimate.estimate_line WHERE revision_id = %s ORDER BY line_no",
        (prev["revision_id"],),
    ).fetchall()
    # and so do its staffing adjustments (PLAN.md §52.16): applied at the new revision's next calculation like
    # any other, one whose row or week the plan no longer has being dropped and reported then
    db.execute(
        """INSERT INTO estimate.staffing_adjustment (revision_id, row_key, week_no, hours, adjusted_by, adjusted_at)
           SELECT %s, row_key, week_no, hours, adjusted_by, adjusted_at FROM estimate.staffing_adjustment WHERE revision_id = %s""",
        (rev["revision_id"], prev["revision_id"]))
    # and its timeline adjustments (PLAN.md §72), applied at the new revision's next calculation the same way
    db.execute(
        """INSERT INTO estimate.timeline_adjustment (revision_id, phase_key, delta_weeks, delta_sprints, reason, adjusted_by, adjusted_at)
           SELECT %s, phase_key, delta_weeks, delta_sprints, reason, adjusted_by, adjusted_at FROM estimate.timeline_adjustment WHERE revision_id = %s""",
        (rev["revision_id"], prev["revision_id"]))
    for old in old_lines:
        new_line = db.execute(
            """
            INSERT INTO estimate.estimate_line
              (revision_id, line_no, line_kind, si_id,
               snap_platform, snap_group, snap_template_name, snap_description, snap_assumptions,
               snap_estimating_factor, snap_role, snap_level_1_hours, snap_level_2_hours, snap_level_3_hours,
               snap_scoping_guidance, snap_scoping_questions, snap_source_row_hash,
               selected_complexity, quantity, deal_assumptions, adjusted_hours, adjustment_reason, story_name, to_confirm, chosen_role)
            VALUES (%(rev)s, %(line_no)s, %(line_kind)s, %(si_id)s,
                    %(snap_platform)s, %(snap_group)s, %(snap_template_name)s, %(snap_description)s, %(snap_assumptions)s,
                    %(snap_estimating_factor)s, %(snap_role)s, %(snap_level_1_hours)s, %(snap_level_2_hours)s, %(snap_level_3_hours)s,
                    %(snap_scoping_guidance)s, %(snap_scoping_questions)s, %(snap_source_row_hash)s,
                    %(selected_complexity)s, %(quantity)s, %(deal_assumptions)s, %(adjusted_hours)s, %(adjustment_reason)s, %(story_name)s,
                    %(to_confirm)s,                 -- a Level or quantity nobody has chosen yet is still to be chosen on the copy
                    %(chosen_role)s)                -- and a role chosen on the estimate is still chosen
            RETURNING line_id
            """,
            {**old, "rev": rev["revision_id"]},
        ).fetchone()
        db.execute(
            """
            INSERT INTO estimate.estimate_line_capability_attribution
              (line_id, release_id, l1_key, l1_name, sub_cap_id, sub_cap_name, l3_id)
            SELECT %(new)s, release_id, l1_key, l1_name, sub_cap_id, sub_cap_name, l3_id
              FROM estimate.estimate_line_capability_attribution WHERE line_id = %(old)s
            """,
            {"new": new_line["line_id"], "old": old["line_id"]},
        )
        db.execute(
            """
            INSERT INTO estimate.estimate_line_offering_attribution
              (line_id, release_id, offering_id, offering_name, is_primary, mapping_basis)
            SELECT %(new)s, release_id, offering_id, offering_name, is_primary, mapping_basis
              FROM estimate.estimate_line_offering_attribution WHERE line_id = %(old)s
            """,
            {"new": new_line["line_id"], "old": old["line_id"]},
        )
        # the line's offering resolution is copied first (an OVERRIDE and its reason
        # survive), then the new revision — editable — is re-resolved against the
        # mapping of record below (PLAN.md §42): the 13-field snapshot and the hours
        # are never re-read; the offering a line's hours land under follows the record
        db.execute(
            """
            INSERT INTO offering.estimate_line_resolution
              (line_id, method, offering_id, offering_name, sub_offering_id, data_product_offering_name, capability_id, capability_name,
               gap_cluster_id, service_type, also_serves, bucket, override_reason, resolved_at)
            SELECT %(new)s, method, offering_id, offering_name, sub_offering_id, data_product_offering_name, capability_id, capability_name,
                   gap_cluster_id, service_type, also_serves, bucket, override_reason, resolved_at
              FROM offering.estimate_line_resolution WHERE line_id = %(old)s
            """,
            {"new": new_line["line_id"], "old": old["line_id"]},
        )
    # the new revision follows the mapping of record (PLAN.md §42): a line whose item's
    # decision was approved, replaced or re-linked since the previous revision resolves
    # to it now; the builder's overrides are kept; the attribution follows too
    resolver.resolve_revision(db, rev["revision_id"])
    resolver.refresh_attribution(db, rev["revision_id"])
    resolver.refresh_capability_attribution(db, rev["revision_id"])
    if prev["status"] not in ("SUPERSEDED",):
        db.execute(
            "UPDATE estimate.estimate_revision SET status = 'SUPERSEDED' WHERE revision_id = %s",
            (prev["revision_id"],),
        )
    db.execute("UPDATE estimate.estimate SET status = 'DRAFT', updated_at = now() WHERE estimate_id = %s", (estimate_id,))
    record_event(db, user.user_id, "REVISION_CREATED", estimate_id, rev["revision_id"],
                 after={"revision_no": rev["revision_no"], "supersedes": prev["revision_no"]})
    record_audit(db, user.user_id, "CREATE_REVISION", "estimate.estimate_revision", rev["revision_id"],
                 {"revision_no": rev["revision_no"]})
    return _revision_payload(db, rev)


@router.get("/revisions/{revision_id}")
def get_revision(revision_id: UUID, db=Depends(get_db), user: User = Depends(current_user)):
    rev, _ = _revision_for(db, user, revision_id)
    return _revision_payload(db, rev, user)


@router.put("/revisions/{revision_id}/settings")
def update_settings(revision_id: UUID, body: SettingsUpdate,
                    db=Depends(get_db), user: User = Depends(current_user)):
    rev, _ = _revision_for(db, user, revision_id, write=True)
    sent = body.model_dump(exclude_none=True)
    tick = sent.pop("include_contingency", None)
    if tick is not None and tick != rev["include_contingency"]:
        db.execute("UPDATE estimate.estimate_revision SET include_contingency = %s WHERE revision_id = %s", (tick, revision_id))
        record_audit(db, user.user_id, "SET_INCLUDE_CONTINGENCY", "estimate.estimate_revision", revision_id, {"include_contingency": tick})
    # SIZE IS DERIVED (decision B3, TRD-V2-ARC-004): `calculate` writes overall_size from the
    # build hours. The field stays on the model so an invalid value is still refused as VALIDATION
    # naming the field; a valid one is refused here, after the owner and status checks, so the
    # refusal order is 403 → 409 → 422 (PLAN.md §49.4, refinement 1).
    if "overall_size" in sent:
        raise HTTPException(status_code=422, detail={
            "code": "SIZE_IS_DERIVED",
            "rule": "Overall size is derived from the build hours when the estimate is calculated; it is not a setting."})
    before = {k: rev[k] for k in SETTINGS_FIELDS}
    after = {**before, **sent}
    changed = {k: v for k, v in sent.items() if before[k] != v}
    if changed:
        sets = ", ".join(f"{col} = %({col})s" for col in changed)  # fixed column names from SETTINGS_FIELDS
        db.execute(
            f"UPDATE estimate.estimate_revision SET {sets} WHERE revision_id = %(rev)s",  # noqa: S608
            {**changed, "rev": revision_id},
        )
    if changed:
        record_event(db, user.user_id, "SETTINGS_CHANGED", rev["estimate_id"], revision_id,
                     before={k: before[k] for k in changed}, after=changed)
        record_audit(db, user.user_id, "UPDATE_SETTINGS", "estimate.estimate_revision", revision_id, changed)
    return {"revision_id": revision_id, **after, "include_contingency": rev["include_contingency"] if tick is None else tick}


class TrySettings(BaseModel):
    """The four deal settings Try changes may vary (decision ADM: Try changes changes deal settings only).
    A setting left out is the revision's own, so a caller can vary one setting without restating the
    other three (the screen always sends all four)."""
    complexity: str | None = Field(None, pattern="^(Low|Medium|High)$")
    risk: str | None = Field(None, pattern="^(Low|Medium|High)$")
    new_logo: bool | None = None
    location: str | None = Field(None, pattern="^(Onshore|Nearshore|Offshore)$")


@router.post("/revisions/{revision_id}/try")
def try_settings(revision_id: UUID, body: TrySettings, db=Depends(get_db), user: User = Depends(current_user)):
    """Try changes (TRD-V2-API-003): the engine on the revision's lines as they stand, with these deal
    settings, beside the calculated estimate. Nothing is written and nothing is recorded; applying
    it is the ordinary PUT settings followed by calculate. Owner only; a frozen revision may be
    tried too, since this reads."""
    from . import calculation
    rev, _ = _revision_for(db, user, revision_id)
    lines = calculation.engine_lines(db, revision_id, column="current")
    if not lines:
        raise HTTPException(status_code=409, detail={"code": "NO_LINES", "rule": "This revision has no lines; add scope before trying settings."})
    s = {"complexity": body.complexity if body.complexity is not None else rev["overall_complexity"],
         "risk": body.risk if body.risk is not None else rev["risk_level"],
         "new_logo": body.new_logo if body.new_logo is not None else rev["new_logo"],
         "location": body.location if body.location is not None else rev["delivery_location"]}
    tried_deal = {"complexity": s["complexity"], "risk": s["risk"], "newLogo": s["new_logo"], "location": s["location"]}
    # the gates first: a scope that fails one gets no timeline, staffing plan or price (PLAN.md §52.4).
    # Try changes is offered once the revision has a run, which is also what meets G5.
    rules, _card = calculation.require_active_versions(db)
    gate_results = gates.of_revision(db, revision_id, rules["params"])
    if not gates.all_pass(gate_results):
        raise calculation.gates_failed(gate_results)
    result, rules, card = calculation.dry_run(db, rev, lines=lines, deal=tried_deal)
    tried = full_estimate.from_engine(result, rule_version=rules["rule_version"], rate_card_version=card["rate_card_version"],
                                      settings=s, params=rules["params"], adjustments=result.adjustments,
                                      checks=[{"code": c.code, "text": c.text, "lines": [str(i) for i in c.lines]} for c in result.checks]
                                      + result.adjustment_checks,
                                      include_contingency=rev["include_contingency"])
    current = _revision_payload(db, rev, user)["full_estimate"]
    tried = full_estimate.visible_to(tried, user)
    return {"revision_id": revision_id, "current": current, "tried": tried, "delta": full_estimate.delta(current, tried)}


class ClearLines(BaseModel):
    confirm: bool = False


@router.post("/revisions/{revision_id}/lines/clear")
def clear_lines(revision_id: UUID, body: ClearLines, db=Depends(get_db), user: User = Depends(current_user)):
    """Clear all (TRD-V2-API-004, decision UI): every line of an editable revision goes at once, after
    the confirmation the screen asks for. The attribution and the resolution rows follow each line
    by ON DELETE CASCADE, as in remove_line; stored runs are untouched, so the revision reads as
    stale. One LINE_REMOVED event per line, one CLEAR_LINES audit row."""
    rev, _ = _revision_for(db, user, revision_id, write=True)
    if not body.confirm:
        raise HTTPException(status_code=422, detail={"code": "CONFIRM_REQUIRED", "rule": "Removing every line must be confirmed."})
    lines = db.execute(
        "SELECT line_id, line_no, si_id, snap_template_name FROM estimate.estimate_line WHERE revision_id = %s ORDER BY line_no",
        (revision_id,)).fetchall()
    if not lines:
        raise HTTPException(status_code=409, detail={"code": "NOTHING_TO_CLEAR", "rule": "This revision has no lines to remove."})
    db.execute("DELETE FROM estimate.estimate_line WHERE revision_id = %s", (revision_id,))
    for line in lines:
        record_event(db, user.user_id, "LINE_REMOVED", rev["estimate_id"], revision_id, line["line_id"], line["si_id"],
                     before={"line_no": line["line_no"], "template_name": line["snap_template_name"]})
    record_audit(db, user.user_id, "CLEAR_LINES", "estimate.estimate_revision", revision_id,
                 {"revision_id": str(revision_id), "lines": len(lines)})
    return {"revision_id": revision_id, "removed": len(lines)}


# ---------------- lines ----------------

@router.post("/revisions/{revision_id}/lines", status_code=201)
def add_gsim_line(revision_id: UUID, body: GsimLineCreate,
                  db=Depends(get_db), user: User = Depends(current_user)):
    rev, _ = _revision_for(db, user, revision_id, write=True)
    if body.line_id:
        existing = db.execute(
            f"SELECT {LINE_COLUMNS} FROM estimate.estimate_line WHERE line_id = %s", (body.line_id,)
        ).fetchone()
        if existing:
            if existing["revision_id"] != revision_id:
                raise HTTPException(status_code=409, detail={
                    "code": "ID_TAKEN", "rule": "This line id belongs to another revision."})
            return _written(db, existing)  # idempotent retry on this revision
    line = db.execute(
        """
        INSERT INTO estimate.estimate_line
          (line_id, revision_id, line_no, line_kind, si_id,
           snap_platform, snap_group, snap_template_name, snap_description, snap_assumptions,
           snap_estimating_factor, snap_role, snap_level_1_hours, snap_level_2_hours, snap_level_3_hours,
           snap_scoping_guidance, snap_scoping_questions, snap_source_row_hash,
           selected_complexity, quantity, deal_assumptions, story_name)
        SELECT coalesce(%(line_id)s, gen_random_uuid()), %(rev)s, %(line_no)s, 'GSIM', s.si_id,
               s.platform_name, s.group_name, s.template_name, s.description, s.assumptions,
               s.estimating_factor, s.role_name, s.level_1_hours, s.level_2_hours, s.level_3_hours,
               s.scoping_guidance, s.scoping_questions, s.source_row_hash,
               %(tier)s, %(qty)s, %(assumptions)s, %(story)s
          FROM gsim.scope_item s
         WHERE s.si_id = %(si)s AND s.lifecycle_status = 'PUBLISHED'
        RETURNING *
        """,
        {"line_id": body.line_id, "rev": revision_id, "line_no": _next_line_no(db, revision_id),
         "si": body.si_id, "tier": body.selected_complexity, "qty": body.quantity,
         "assumptions": body.deal_assumptions, "story": body.story_name},
    ).fetchone()
    if line is None:
        raise HTTPException(status_code=404, detail={"code": "SCOPE_ITEM_NOT_FOUND", "rule": f"No published Scope Item {body.si_id}."})
    if body.role is not None:
        chosen = chosen_role_for(db, line["snap_role"], body.role)
        if chosen is not None:
            line = db.execute("UPDATE estimate.estimate_line SET chosen_role = %s WHERE line_id = %s RETURNING *", (chosen, line["line_id"])).fetchone()
    _freeze_attribution(db, line["line_id"], body.si_id)
    _resolve(db, line)
    record_event(db, user.user_id, "LINE_ADDED", rev["estimate_id"], revision_id, line["line_id"], body.si_id,
                 after={"si_id": body.si_id, "selected_complexity": body.selected_complexity, "quantity": str(body.quantity),
                        "role": role_in_effect(line), "library_role": line["snap_role"]})
    record_audit(db, user.user_id, "ADD_LINE", "estimate.estimate_line", line["line_id"],
                 {"si_id": body.si_id, "revision_id": str(revision_id)})
    return _written(db, line)


@router.post("/revisions/{revision_id}/lines/custom", status_code=201)
def add_custom_line(revision_id: UUID, body: CustomLineCreate,
                    db=Depends(get_db), user: User = Depends(current_user)):
    rev, _ = _revision_for(db, user, revision_id, write=True)
    _hours_must_rise(body.level_1_hours, body.level_2_hours, body.level_3_hours)
    # a custom line's role, when one is chosen, is one of the GSIM's six, in the library's spelling:
    # hours are totalled by role, and a line that names a role the master does not have would total
    # under a heading of its own and fail to promote later. None chosen is stored as '' (the column
    # is NOT NULL) and reported as missing.
    role = library_role(db, body.role)
    # and its Platform, when given, is one of the GSIM's: the form offers the picker, the connector
    # may type anything, and a line under a Platform the master does not have cannot be promoted
    # or scouted
    _platform_must_be_the_librarys(db, body.platform)
    if body.line_id:
        existing = db.execute(
            f"SELECT {LINE_COLUMNS} FROM estimate.estimate_line WHERE line_id = %s", (body.line_id,)
        ).fetchone()
        if existing:
            if existing["revision_id"] != revision_id:
                raise HTTPException(status_code=409, detail={
                    "code": "ID_TAKEN", "rule": "This line id belongs to another revision."})
            return _written(db, existing)  # idempotent retry on this revision
    line = db.execute(
        """
        INSERT INTO estimate.estimate_line
          (line_id, revision_id, line_no, line_kind, si_id,
           snap_platform, snap_group, snap_template_name, snap_description, snap_assumptions,
           snap_estimating_factor, snap_role, snap_level_1_hours, snap_level_2_hours, snap_level_3_hours,
           snap_scoping_guidance, snap_scoping_questions,
           selected_complexity, quantity, deal_assumptions, story_name)
        VALUES (coalesce(%(line_id)s, gen_random_uuid()), %(rev)s, %(line_no)s, 'CUSTOM', NULL,
                %(platform)s, %(group)s, %(template)s, %(description)s, %(assumptions)s,
                %(factor)s, %(role)s, %(h1)s, %(h2)s, %(h3)s,
                %(guidance)s, %(questions)s,
                %(tier)s, %(qty)s, %(assumptions)s, %(story)s)
        RETURNING *
        """,
        {"line_id": body.line_id, "rev": revision_id, "line_no": _next_line_no(db, revision_id),
         "platform": body.platform, "group": body.group, "template": body.template_name,
         "description": body.description, "assumptions": body.assumptions, "factor": body.estimating_factor,
         "role": role, "h1": body.level_1_hours, "h2": body.level_2_hours, "h3": body.level_3_hours,
         "guidance": (body.scoping_guidance or "").strip() or None, "questions": (body.scoping_questions or "").strip() or None,
         "tier": body.selected_complexity, "qty": body.quantity, "story": body.story_name},
    ).fetchone()
    _resolve(db, line)   # a custom line resolves NEW_ROW: not in the library, no offering
    record_event(db, user.user_id, "LINE_ADDED", rev["estimate_id"], revision_id, line["line_id"], None,
                 after={"line_kind": "CUSTOM", "template_name": body.template_name, "platform": body.platform})
    record_audit(db, user.user_id, "ADD_CUSTOM_LINE", "estimate.estimate_line", line["line_id"],
                 {"template_name": body.template_name})
    return _written(db, line)


@router.patch("/lines/{line_id}")
def update_line(line_id: UUID, body: LineUpdate,
                db=Depends(get_db), user: User = Depends(current_user)):
    line = db.execute(
        f"SELECT {LINE_COLUMNS} FROM estimate.estimate_line WHERE line_id = %s", (line_id,)
    ).fetchone()
    if line is None:
        raise HTTPException(status_code=404, detail={"code": "LINE_NOT_FOUND", "rule": "No such line."})
    rev, _ = _revision_for(db, user, line["revision_id"], write=True)

    # "clear the override" and "set it to 12" are two different requests, and
    # the code answered the first while the caller may have meant the second.
    # Say so rather than choose: neither reading is safe to guess at.
    if body.clear_override and body.adjusted_hours is not None:
        raise HTTPException(status_code=422, detail={
            "code": "OVERRIDE_AMBIGUOUS",
            "rule": "clear_override and adjusted_hours ask for opposite things. Send one of them."})

    updates, events = {}, []
    if body.selected_complexity is not None and body.selected_complexity != line["selected_complexity"]:
        updates["selected_complexity"] = body.selected_complexity
        events.append(("LINE_TIER_CHANGED", {"selected_complexity": line["selected_complexity"]},
                       {"selected_complexity": body.selected_complexity}))
    if body.quantity is not None and body.quantity != line["quantity"]:
        updates["quantity"] = body.quantity
        events.append(("LINE_QTY_CHANGED", {"quantity": str(line["quantity"])}, {"quantity": str(body.quantity)}))
    # an imported line whose worksheet row left the Level or the quantity blank (`to_confirm`, migration 0027):
    # naming the field here is the person choosing it, at any value, the one the column already holds included.
    # No change event is written for a value that did not change; clearing the adjusted hours chooses nothing.
    chosen = {f for f, given in (("level", body.selected_complexity), ("quantity", body.quantity)) if given is not None}
    if chosen & set(line["to_confirm"] or []):
        updates["to_confirm"] = [f for f in line["to_confirm"] if f not in chosen] or None
    if body.deal_assumptions is not None and body.deal_assumptions != line["deal_assumptions"]:
        updates["deal_assumptions"] = body.deal_assumptions
    if body.story_name is not None and body.story_name != line["story_name"]:
        updates["story_name"] = body.story_name
    if body.clear_override:
        updates["adjusted_hours"] = None
        updates["adjustment_reason"] = None
        events.append(("LINE_OVERRIDDEN",
                       {"adjusted_hours": str(line["adjusted_hours"]) if line["adjusted_hours"] is not None else None},
                       {"adjusted_hours": None}))
    elif body.adjusted_hours is not None:
        # A REASON IS OPTIONAL (decision D30, PLAN.md §52.5): the adjustment is accepted with or without
        # one. A new or changed override still never inherits the reason written for a different
        # value: it carries the reason sent with it, or none. A blank reason is no reason (NULL, never '').
        reason = (body.adjustment_reason or "").strip() or None
        updates["adjusted_hours"] = body.adjusted_hours
        updates["adjustment_reason"] = reason
        events.append(("LINE_OVERRIDDEN",
                       {"adjusted_hours": str(line["adjusted_hours"]) if line["adjusted_hours"] is not None else None},
                       {"adjusted_hours": str(body.adjusted_hours), "has_reason": reason is not None}))
    elif body.adjustment_reason is not None and line["adjusted_hours"] is not None \
            and (body.adjustment_reason.strip() or None) != line["adjustment_reason"]:
        updates["adjustment_reason"] = body.adjustment_reason.strip() or None      # added, changed or removed; the hours stand

    # a library line's role on this estimate (PLAN.md §53.9 answer 12): chosen here, never in the library. The snapshot
    # keeps the library's role; `chosen_role` holds another one, or nothing for the library's own. No reason is asked.
    if line["line_kind"] != "CUSTOM" and body.role is not None:
        chosen = chosen_role_for(db, line["snap_role"], body.role)
        if chosen != line["chosen_role"]:
            updates["chosen_role"] = chosen
            events.append(("LINE_ROLE_CHOSEN", {"role": role_in_effect(line), "library_role": line["snap_role"]},
                           {"role": chosen or line["snap_role"], "library_role": line["snap_role"]}))
    # the fields of a custom line that are its own
    own = {"snap_template_name": body.template_name, "snap_platform": body.platform,
           "snap_role": body.role if line["line_kind"] == "CUSTOM" else None,
           "snap_level_1_hours": body.level_1_hours, "snap_level_2_hours": body.level_2_hours, "snap_level_3_hours": body.level_3_hours}
    if any(v is not None for v in own.values()):
        if line["line_kind"] != "CUSTOM":
            raise HTTPException(status_code=422, detail={
                "code": "SNAPSHOT_IS_THE_LIBRARYS",
                "rule": "The name, platform and hours of a library line are the library's snapshot and are never rewritten; "
                        "choose the level, the quantity or the role it counts as on this estimate, or adjust the hours."})
        if body.role is not None:
            own["snap_role"] = library_role(db, body.role)
        if body.platform is not None:
            own["snap_platform"] = body.platform.strip()
            _platform_must_be_the_librarys(db, own["snap_platform"])
        if body.template_name is not None:
            own["snap_template_name"] = body.template_name.strip()
        hours = [own[f"snap_level_{n}_hours"] if own[f"snap_level_{n}_hours"] is not None else line[f"snap_level_{n}_hours"] for n in (1, 2, 3)]
        _hours_must_rise(*hours)
        updates.update({col: v for col, v in own.items() if v is not None and v != line[col]})
        # hours set on a line the worksheet gave none: the import's 0 for the blank cell is no longer the line's
        # (line_name.hours_blank; PLAN.md §53.9 answer 17)
        if any(own[f"snap_level_{n}_hours"] is not None for n in (1, 2, 3)) and hours_blank(line):
            updates.update({"adjusted_hours": None, "adjustment_reason": None})

    resolution_changed = False
    if body.clear_offering_override and body.override_capability_id:
        raise HTTPException(status_code=422, detail={
            "code": "OVERRIDE_AMBIGUOUS", "rule": "clear_offering_override and override_capability_id ask for opposite things. Send one of them."})
    if body.override_capability_id:
        _resolve(db, line, body.override_capability_id, body.override_reason)
        resolution_changed = True
        record_audit(db, user.user_id, "OVERRIDE_LINE_OFFERING", "estimate.estimate_line", line_id,
                     {"capability_id": body.override_capability_id, "reason": body.override_reason})
    elif body.clear_offering_override:
        _resolve(db, line)
        resolution_changed = True
        record_audit(db, user.user_id, "CLEAR_LINE_OFFERING_OVERRIDE", "estimate.estimate_line", line_id)
    if not updates:
        if resolution_changed:
            return _written(db, db.execute(f"SELECT {LINE_COLUMNS} FROM estimate.estimate_line WHERE line_id = %s", (line_id,)).fetchone(), confirm=True)
        return _written(db, line, confirm=True)
    sets = ", ".join(f"{col} = %({col})s" for col in updates)
    updated = db.execute(
        f"UPDATE estimate.estimate_line SET {sets} WHERE line_id = %(line_id)s RETURNING *",
        {**updates, "line_id": line_id},
    ).fetchone()
    for event_type, before, after in events:
        record_event(db, user.user_id, event_type, rev["estimate_id"], rev["revision_id"], line_id,
                     line["si_id"], before=before, after=after)
    record_audit(db, user.user_id, "UPDATE_LINE", "estimate.estimate_line", line_id,
                 {k: str(v) for k, v in updates.items()})
    return _written(db, updated, confirm=True)


@router.delete("/lines/{line_id}")
def remove_line(line_id: UUID, db=Depends(get_db), user: User = Depends(current_user)):
    line = db.execute(
        "SELECT line_id, revision_id, si_id, line_no, snap_template_name FROM estimate.estimate_line WHERE line_id = %s",
        (line_id,),
    ).fetchone()
    if line is None:
        raise HTTPException(status_code=404, detail={"code": "LINE_NOT_FOUND", "rule": "No such line."})
    rev, _ = _revision_for(db, user, line["revision_id"], write=True)
    db.execute("DELETE FROM estimate.estimate_line WHERE line_id = %s", (line_id,))  # attribution cascades
    record_event(db, user.user_id, "LINE_REMOVED", rev["estimate_id"], rev["revision_id"], line_id,
                 line["si_id"], before={"line_no": line["line_no"], "template_name": line["snap_template_name"]})
    record_audit(db, user.user_id, "REMOVE_LINE", "estimate.estimate_line", line_id)
    return {"removed": line_id}


# ---------------- several line changes in one request (PLAN.md §65) ----------------

class BatchLibraryLine(GsimLineCreate):
    """A library line to add, with the hours adjusted in the same step where they are."""
    adjusted_hours: Decimal | None = Field(None, ge=0)
    adjustment_reason: str | None = None


class BatchLineChange(LineUpdate):
    line_id: UUID


class LineBatch(BaseModel):
    """What to do to a revision's lines, applied in this order: remove, change, add library lines, add custom
    lines. Every list may be empty; together they hold at most 200 items."""
    remove: list[UUID] = Field(default_factory=list)
    update: list[BatchLineChange] = Field(default_factory=list)
    add: list[BatchLibraryLine] = Field(default_factory=list)
    add_custom: list[CustomLineCreate] = Field(default_factory=list)


BATCH_LIMIT = 200


def _brief(line: dict) -> dict:
    """A line as a batch answers with it: what identifies it and what it contributes now."""
    return {"line_id": line["line_id"], "line_no": line["line_no"], "si_id": line.get("si_id"), "name": line.get("name_used"),
            "platform": line.get("snap_platform"), "role": line.get("role_used"), "level": line.get("selected_complexity"),
            "quantity": line.get("quantity"), "hours": line.get("current_hours"),
            **({"adjusted_hours": line["adjusted_hours"]} if line.get("adjusted_hours") is not None else {}),
            **({"missing": line["missing"]} if line.get("missing") else {})}


@router.post("/revisions/{revision_id}/lines/batch")
def edit_lines(revision_id: UUID, body: LineBatch, db=Depends(get_db), user: User = Depends(current_user)):
    """Several changes to a revision's lines in one request, ALL OR NOTHING.

    Building an estimate through the connector was one call per line: thirty lines, thirty requests, thirty
    approvals. This route takes the lot. It has no rules of its own: each item is handed to the same function
    the single-line routes are (`add_gsim_line`, `add_custom_line`, `update_line`, `remove_line`), in this
    request's one transaction, so every refusal, every snapshot, every event and every audit row is exactly
    the one a single call would have produced. A refusal of any item refuses the request and nothing of it is
    kept; the refusal says which item (`item`: the list and the position in it). A line named in `update`
    or `remove` must be a line of this revision."""
    rev, _ = _revision_for(db, user, revision_id, write=True)
    count = len(body.remove) + len(body.update) + len(body.add) + len(body.add_custom)
    if count == 0:
        raise HTTPException(status_code=422, detail={"code": "NOTHING_TO_CHANGE", "rule": "Send at least one line to add, change or remove."})
    if count > BATCH_LIMIT:
        raise HTTPException(status_code=422, detail={
            "code": "TOO_MANY_CHANGES", "rule": f"One request changes at most {BATCH_LIMIT} lines; this one has {count}. Send them in parts."})

    def step(which: str, index: int, fn):
        try:
            return fn()
        except HTTPException as refused:
            detail = refused.detail if isinstance(refused.detail, dict) else {"code": "REFUSED", "rule": str(refused.detail)}
            raise HTTPException(status_code=refused.status_code, detail={
                **detail, "item": {"list": which, "index": index},
                "rule": f"{which}[{index}]: {detail.get('rule', '')} Nothing in this request was applied."}) from None

    def own(line_id) -> None:
        row = db.execute("SELECT revision_id FROM estimate.estimate_line WHERE line_id = %s", (line_id,)).fetchone()
        if row is None or row["revision_id"] != revision_id:
            raise HTTPException(status_code=404, detail={"code": "LINE_NOT_FOUND", "rule": f"No line {line_id} on this revision."})

    removed, updated, added = [], [], []
    for i, line_id in enumerate(body.remove):
        step("remove", i, lambda: (own(line_id), remove_line(line_id, db=db, user=user)))
        removed.append(line_id)
    for i, change in enumerate(body.update):
        fields = LineUpdate(**change.model_dump(exclude={"line_id"}))
        updated.append(_brief(step("update", i, lambda: (own(change.line_id), update_line(change.line_id, fields, db=db, user=user))[1])))
    for i, new in enumerate(body.add):
        def add_one(new=new):
            line = add_gsim_line(revision_id, GsimLineCreate(**new.model_dump(exclude={"adjusted_hours", "adjustment_reason"})), db=db, user=user)
            if new.adjusted_hours is not None:
                line = update_line(line["line_id"], LineUpdate(adjusted_hours=new.adjusted_hours, adjustment_reason=new.adjustment_reason), db=db, user=user)
            return line
        added.append(_brief(step("add", i, add_one)))
    for i, new in enumerate(body.add_custom):
        added.append(_brief(step("add_custom", i, lambda: add_custom_line(revision_id, new, db=db, user=user))))

    totals = db.execute(
        "SELECT count(*) AS lines, coalesce(sum(estimate.line_resolved_hours(l)), 0) AS hours FROM estimate.estimate_line l WHERE revision_id = %s",
        (revision_id,)).fetchone()
    return {"revision_id": revision_id, "added": added, "updated": updated, "removed": removed,
            "lines": totals["lines"], "line_hours": totals["hours"],
            "calculation_stale": _calculation_stale(db, revision_id),
            "next": "calculate_revision produces the timeline, staffing and price for these lines."}


# There is no sign-off step. An estimate belongs to the person who built it:
# they add lines, calculate, and export. Submit / Approve / Reject were gated on
# a role no account was ever granted, so the buttons did nothing — and a sign-off
# nobody performs is worse than none, because the interface implies one happened.
# estimate.estimate_revision keeps SUBMITTED / APPROVED / REJECTED in its CHECK
# (the schema of record does not change for this); version 1 simply never writes
# them, and a revision moves DRAFT -> CALCULATED and is superseded by the next.
