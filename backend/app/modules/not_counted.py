"""Scope lines whose hours are in no calculation, and what the estimator is told about them
(PLAN.md §52.4 "Solution Architect and Architect on scope lines", §53.9 answer 9).

The files count four scope roles: the four `scopeRoleLabels` of the rule set. Any other role is
excluded from every calculation and raises UNMAPPED_ROLE, and that never stops the calculation. The
owner: "Follow the files but ensure to inform the person estimating of this decision and why and
the outcome so that they can change the roles."

This module is the one place the words are composed. Every role name and the percentage are read
from the rule set; nothing here names a role or a number of its own.
"""
from decimal import Decimal

from ..engine.normalise import key
from ..line_role import role_in_effect

LABEL_ORDER = ("developer", "consultant", "changeManagement", "dataArchitect")        # P36–P39


def counted_roles(params: dict) -> list[str]:
    return [params["scopeRoleLabels"][name] for name in LABEL_ORDER]


def is_counted(role: str | None, params: dict) -> bool:
    """A blank role is not a role yet (gate G1 asks for one); it is not 'not counted'."""
    return not key(role) or key(role) in {key(r) for r in counted_roles(params)}


def _listed(items, last="and") -> str:
    items = list(items)
    return items[0] if len(items) == 1 else f"{', '.join(items[:-1])} {last} {items[-1]}"


def _n(x) -> str:
    d = Decimal(str(x))
    return f"{d:,.0f}" if d == d.to_integral_value() else f"{d.normalize():,f}"


def _hours(x) -> str:
    return f"{_n(x)} {'hour' if Decimal(str(x)) == 1 else 'hours'}"


def why(roles: list[str]) -> str:
    """Why the hours are left out, in the rule set's own names: the reason that holds for every such role."""
    return f"The estimating rules count only {_listed(roles)} scope hours."


def why_architect(architect: str, pct) -> str:
    """What is added when a line left out carries the Solution Architect's own name: where that role does come from."""
    share = _n(Decimal(str(pct)) * 100)
    return f"A {architect} is staffed from the platform's build hours ({share} % of the weekly build load), not from scope lines."


def what_to_do(roles: list[str]) -> str:
    """The remedy: the role is chosen on the estimate's line, library line or custom (PLAN.md §53.9 answer 12)."""
    return f"If the work should be estimated, change the role on the line to {_listed(roles, 'or')}."


def rules(params: dict | None) -> dict | None:
    """What a screen needs to tell the estimator as the lines change: the roles that count, why the others do not, what is
    added for a line that names the Solution Architect (and the name it is matched on), and what to do."""
    if not params:
        return None
    roles = counted_roles(params)
    architect = params["staffing"]["roleNames"]["solutionArchitect"]
    return {"counted_roles": roles, "why": why(roles), "architect_role": architect,
            "why_architect": why_architect(architect, params["ratioRoles"]["solutionArchitectPct"]), "what_to_do": what_to_do(roles)}


def check(fe: dict, lines: list[dict]) -> dict:
    """The check UNMAPPED_ROLE of a full estimate: every line the run left out, with its role and hours, the total and why.
    Read from the run (its routes and the rule values it recorded), so it states what this estimate was calculated on."""
    left_out = [l for l in fe.get("lines") or [] if l["route"] == "excluded"]
    if not left_out:
        return {"code": "UNMAPPED_ROLE", "ok": True, "text": "The hours of every scope line are in the estimate."}
    role_of = {str(l["line_id"]): (role_in_effect(l) or "").strip() for l in lines}       # the role each line counts as
    total = sum((Decimal(str(l["scope_hours"])) for l in left_out), Decimal(0))
    named = [f"line {l['line_no']}" + (f" ({role_of[l['line_id']]}, {_hours(l['scope_hours'])})" if role_of.get(l["line_id"])
                                       else f" ({_hours(l['scope_hours'])})") for l in sorted(left_out, key=lambda l: l["line_no"])]
    text = (f"{_hours(total)} of scope {'are' if total != 1 else 'is'} not in the estimate: {_listed(named)}.")
    fact = next((e for e in (fe.get("fact_record") or {}).get("derived", []) if e["key"] == "scope_not_counted"), None)
    if fact:
        p = fact["params"]
        roles = [p[f"scopeRoleLabels.{name}"] for name in LABEL_ORDER]
        architect = p["staffing.roleNames.solutionArchitect"]
        text += " " + why(roles)
        if any(key(role_of.get(l["line_id"])) == key(architect) for l in left_out):          # said only where that role was left out
            text += " " + why_architect(architect, p["ratioRoles.solutionArchitectPct"])
        text += " " + what_to_do(roles)
    return {"code": "UNMAPPED_ROLE", "ok": False, "text": text}
