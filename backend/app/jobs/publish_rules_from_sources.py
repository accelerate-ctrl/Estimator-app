"""The rules come from the code at deploy (PLAN.md §53.9 answer 14; release 2.1.1).

The owner: "The rules were supposed to be in the code not adjustable within the admin console. ... the rules are in
the engine not in the app." On every deploy the gate job's `seed/load_estimating_rules.py` builds the rule set from the
checksummed sources (the Estimating Rule Model workbook and shared_role_bands.json) and hands it here. When the active
rule set does not satisfy the current parameter model, this publishes the next version from those sources, through
the same functions the Admin Console's publish uses: the draft is validated, the publish is one transaction, the
published version is never edited, every open revision that passes the gates is recalculated, frozen revisions are
untouched, and the publish summary and the audit rows are written as for a publish from the console.

    publish_from_sources(conn, source_params) -> {"action": "published" | "none", ...}

Nothing is written when the active version equals the sources, or when it already satisfies the model (an
Administrator's published set is left alone). It runs as the database user it is given: in the gate job that is the
gate job's own user, which owns the schema, as `repair_line_resolutions` already writes estimate data there; no
`SET ROLE` is needed. It commits nothing itself: the caller's transaction is the publish's.
"""
from __future__ import annotations

from fastapi import HTTPException

from .. import channel, rule_params
from ..identity import User
from ..modules import estimating_admin

ACTOR = "deploy:rules-from-sources"


def _note(version: str) -> str:
    return f"rules of release {version.lstrip('v')}, from the checksummed sources"


def publish_from_sources(conn, source_params: dict, *, actor: str = ACTOR) -> dict:
    active = conn.execute("SELECT rule_version, params FROM estimate.calculation_rule_version WHERE is_active").fetchone()
    if active is None:
        return {"action": "none", "reason": "no rule set is active"}
    if active["params"] == source_params:
        return {"action": "none", "reason": f"the active rule set {active['rule_version']} is the rules of the sources", "version": active["rule_version"]}
    problem = rule_params.publishing_problem(active["params"])
    if problem is None:
        return {"action": "none", "version": active["rule_version"],
                "reason": f"the active rule set {active['rule_version']} satisfies the current parameter model; it is left as published"}
    channel.set_channel("job")
    user = User(user_id=actor, email=actor, display_name="the deploy (rules from the sources)", roles={"ADMIN"})
    replaced = estimating_admin._rules_draft(conn, lock=True)
    try:
        # the one draft a rule set may have: made from the sources, or an existing one replaced by them (and said so)
        estimating_admin._save_rules_draft(conn, user, estimating_admin.RulesDraft(params=source_params, description="Rules from the checksummed sources"),
                                           create_only=replaced is None)
        version = rule_params.next_version(active["rule_version"])
        result = estimating_admin._publish_rules(conn, user, _note(version), preview=False)
    except HTTPException as e:                                  # the sources do not make a valid rule set: the deploy stops
        raise SystemExit(f"ABORT: the rules from the sources cannot be published over {active['rule_version']}: {e.detail}") from e
    return {"action": "published", "version": result["version"], "previous": result["previous"], "why": problem,
            "recalculated": result["recalculated"], "skipped_gates": result["skipped_gates"],
            "skipped_frozen": result["impact"]["skipped_frozen"], "skipped_empty": result["impact"]["skipped_empty"],
            "draft_replaced": replaced["rule_version"] if replaced else None}


def line_for_the_log(outcome: dict) -> str:
    if outcome["action"] != "published":
        return f"rule set: nothing to publish ({outcome['reason']})"
    said = (f"rule set {outcome['version']} published from the sources: {outcome['recalculated']} open revisions recalculated, "
            f"{outcome['skipped_gates']} skipped by the gates ({outcome['skipped_frozen']} frozen and {outcome['skipped_empty']} empty left as they are; "
            f"previous {outcome['previous']}: {outcome['why']})")
    if outcome["draft_replaced"]:
        said += f"; the draft {outcome['draft_replaced']} was replaced by the rules of the sources"
    return said
