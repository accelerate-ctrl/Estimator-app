"""Compact answers for a conversation (PLAN.md §62).

A revision's answer is written for the application's screens: every line with its 13-field snapshot, the
staffing plan week by week, the record of each fact the engine used, and the full estimate described in
words. On a four-line estimate that is some 77 KB, and a conversation that reads it three times has spent
its room on text nobody asked for.

So the three tools that return a full estimate take `detail`. `full` is the application's own answer,
unchanged. `summary` is THE SAME ANSWER WITH PARTS LEFT OUT, never a second calculation: every figure in it
is read from the full payload the route returned, and nothing is rounded, renamed in meaning or derived
here. What is left out is named in `left_out`, with the way to read it.

Nothing here knows a rule or a rate. It only chooses fields.
"""
from __future__ import annotations

import os

SUMMARY, FULL = "summary", "full"
DETAIL = {"type": "string", "enum": [SUMMARY, FULL],
          "description": "How much to return. 'summary': settings, lines, totals, phases, one row per staffing "
                         "role, gates and checks, a few KB; use it in a conversation. 'full': the application's "
                         "whole record (line snapshots, hours by week, the fact record, the estimate described in "
                         "words), 60 KB or more even for a small estimate; only when one of those is needed."}

ITEMS_DETAIL = {"type": "string", "enum": [SUMMARY, FULL],
                "description": "How much to return. 'summary': one row per item (id, platform, group, name, role, the "
                               "three level hours, estimating factor, primary offering); use it in a conversation. "
                               "'full' (the default): every field of every item."}


def detail_spec(shape: str) -> dict:
    return ITEMS_DETAIL if shape == "items" else DETAIL


LEFT_OUT = {"line snapshots (description, assumptions, the three level hours, guidance, questions)": "get_scope_item, or detail='full'",
            "each line's offering, and its share of the staffed hours, the revenue and the cost": "detail='full'",
            "staffing hours week by week": "detail='full'",
            "why each figure is what it is, in words": "explain_revision",
            "the record of every fact the engine used": "detail='full'"}


def default_for(shape: str) -> str:
    """The library's default is always `full`: its summary is asked for by name. The estimate tools follow the setting."""
    return FULL if shape == "items" else default()


def default() -> str:
    """What a call that does not say gets. `full` until every published page asks for it by name: the
    artifact's screens read these tools and need the whole record. ESTIMATOR_MCP_DETAIL_DEFAULT=summary
    turns the default over without a release."""
    return SUMMARY if os.environ.get("ESTIMATOR_MCP_DETAIL_DEFAULT", FULL).strip().lower() == SUMMARY else FULL


def _keep(source: dict, names: tuple, rename: dict | None = None) -> dict:
    """The named fields that are there and say something (None, "" and [] are left out)."""
    out = {}
    for name in names:
        value = source.get(name)
        if value is None or value == "" or value == []:
            continue
        out[(rename or {}).get(name, name)] = value
    return out


# The lines as a table: one row of values per line under one list of column names, because fifty lines that each
# repeat fifteen field names are mostly field names. `more` holds what only some lines have.
_LINE_COLUMNS = ("line_no", "line_id", "si_id", "name", "platform", "role", "level", "quantity", "level_hours", "hours", "more")
_LINE_FROM = ("line_no", "line_id", "si_id", "name_used", "snap_platform", "role_used", "selected_complexity", "quantity")
_LINE_MORE = ("adjusted_hours", "adjustment_reason", "chosen_role", "deal_assumptions", "story_name", "to_confirm",
              "missing")
_LINE_NOTE = ("level is 1, 2 or 3 (Low, Medium, High); level_hours is that level's hours for one unit; hours is what the "
              "line contributes (level_hours times quantity, or adjusted_hours where more says so). si_id is null on a "
              "custom line. more: kind (CUSTOM), adjusted_hours, adjustment_reason, chosen_role, deal_assumptions, "
              "story_name, to_confirm, missing, not_scope. hours_by_offering has the offerings' totals.")


def _lines(lines: list | None) -> dict:
    rows = []
    for line in lines or []:
        more = _keep(line, _LINE_MORE)
        if line.get("line_kind") and line.get("line_kind") != "GSIM":
            more["kind"] = line["line_kind"]
        if line.get("not_scope"):
            more["not_scope"] = True
        # level_hours: the selected level's hours for ONE unit, from the line's own snapshot, whatever the
        # quantity or an adjustment. hours: what the line contributes now (`current_hours`, the database's
        # line_resolved_hours, which the calculation uses). They were once both read from figures that an
        # adjustment or a later edit moves, and an adjusted line showed its adjustment as the level's hours
        # (PLAN.md §63, D2).
        level = line.get("selected_complexity")
        level_hours = line.get(f"snap_level_{level}_hours") if level in (1, 2, 3) else None
        hours = line["current_hours"] if "current_hours" in line else line.get("resolved_hours")
        rows.append([line.get(name) for name in _LINE_FROM] + [level_hours, hours, more or None])
    return {"columns": list(_LINE_COLUMNS), "rows": rows, "reading": _LINE_NOTE}


def _by_number(lines: list | None) -> dict:
    return {str(line.get("line_id")): line.get("line_no") for line in lines or []}


def _checks(checks: list | None, numbers: dict) -> list:
    """Checks with the lines they name given by number (the table's line_no), not by a list of identifiers."""
    out = []
    for check in checks or []:
        kept = {k: v for k, v in check.items() if k != "lines" and v not in (None, "", [])}
        if check.get("lines"):
            kept["line_nos"] = sorted(n for n in (numbers.get(str(i)) for i in check["lines"]) if n is not None)
        out.append(kept)
    return out


_ROW = ("row_key", "explain_topic", "staffing_role", "priced_as", "platform_scope", "row_type", "headcount", "hours", "bill_rate",
        "revenue", "cost_rate", "cost")
_LANE = ("platform", "resource", "kind", "hours", "allocated", "variance", "weekly_load")
_PHASE = ("key", "label", "weeks", "start_week", "end_week", "calculated_weeks")
_ESTIMATE = ("run_id", "run_at", "rule_version", "rate_card_version", "stale", "settings", "derived", "explanations",
             "totals", "include_contingency", "sprints", "adjustments")


def estimate(full: dict | None, numbers: dict | None = None) -> dict | None:
    """A full estimate without its weeks, its per-line shares, its fact record and its description."""
    if not isinstance(full, dict):
        return full
    if numbers is None:
        numbers = _by_number(full.get("lines"))
    out = _keep(full, _ESTIMATE)
    out["phases"] = [_keep(p, _PHASE) for p in full.get("phases") or []]
    out["rows"] = [_keep(r, _ROW) for r in full.get("rows") or []]
    out["lanes"] = [_keep(ln, _LANE) for ln in full.get("lanes") or []]
    out["checks"] = _checks(full.get("checks"), numbers)
    return out


def _gates(gates: list | None, numbers: dict) -> list:
    out = []
    for gate in gates or []:
        kept = _keep(gate, ("id", "text", "problems")) | {"ok": bool(gate.get("ok")), "blocks": bool(gate.get("blocks"))}
        if gate.get("lines"):
            kept["line_nos"] = sorted(n for n in (numbers.get(str(i)) for i in gate["lines"]) if n is not None)
        out.append(kept)
    return out


def _marked(out: dict) -> dict:
    out["detail"] = SUMMARY
    out["left_out"] = LEFT_OUT
    return out


_REVISION = ("revision_id", "estimate_id", "revision_no", "status", "overall_complexity", "overall_size", "risk_level",
             "new_logo", "delivery_location", "rule_version", "rate_card_version", "include_contingency",
             "calculation_stale", "settings_chosen", "full_estimate_withdrawn", "rules_outdated", "rate_card_outdated",
             "active_rule_version", "active_rate_card_version", "adjusted_without_reason", "staffing_adjustments",
             "timeline_adjustments", "dropped_adjustments", "dropped_timeline_adjustments", "changed", "cleared",
             "hours_by_offering", "lines_refreshed_from_library", "submitted_at", "approved_by", "approved_at")


def revision(payload: dict) -> dict:
    out = _keep(payload, _REVISION)
    for flag in ("new_logo", "include_contingency", "calculation_stale", "settings_chosen", "rules_outdated", "rate_card_outdated"):
        if flag in payload:
            out[flag] = payload[flag]          # a false is an answer, not an absence
    numbers = _by_number(payload.get("lines"))
    out["lines"] = _lines(payload.get("lines"))
    run = payload.get("latest_run")
    if isinstance(run, dict):
        out["latest_run"] = _keep(run, ("run_id", "run_at", "status", "input_hash", "triggered_by"))
        if run.get("warnings"):
            out["latest_run"]["warnings"] = len(run["warnings"])        # each is among the checks below
    out["full_estimate"] = estimate(payload.get("full_estimate"), numbers)
    out["gates"] = _gates(payload.get("gates"), numbers)
    out["checks"] = _checks([c for c in payload.get("checks") or [] if not c.get("ok")], numbers)   # those that did not pass
    rules = payload.get("scope_rules")
    if isinstance(rules, dict):
        out["scope_rules"] = _keep(rules, ("counted_roles", "why", "architect_role", "why_architect"))
    return _marked(out)


_CALCULATION = ("run_id", "run_at", "rule_version", "rate_card_version", "input_hash", "status", "warnings",
                "scope_hours", "hours_by_role", "hours_by_platform", "adjusted_without_reason", "dropped_adjustments",
                "dropped_timeline_adjustments")


def calculation(payload: dict) -> dict:
    full = payload.get("full_estimate")
    numbers = _by_number(full.get("lines") if isinstance(full, dict) else None)
    out = _keep(payload, _CALCULATION)
    if payload.get("warnings"):
        out["warnings"] = _checks(payload["warnings"], numbers)
    out["full_estimate"] = estimate(full, numbers)
    out["gates"] = _gates(payload.get("gates"), numbers)
    return _marked(out)


def tried(payload: dict) -> dict:
    out = {"revision_id": payload.get("revision_id"), "current": estimate(payload.get("current")),
           "tried": estimate(payload.get("tried")), "delta": payload.get("delta")}
    return _marked(out)


def explanation(payload: dict, keys: list | None) -> dict:
    """The estimate described in words (the full estimate's `description`), by topic. Without `topics` the
    answer is the list of topics with each one's value; with them, the text and working of those asked for."""
    full = payload.get("full_estimate")
    out = {"revision_id": payload.get("revision_id")}
    if not isinstance(full, dict) or not full.get("description"):
        out["explanation"] = None
        out["why"] = "This revision has no calculated estimate to explain. calculate_revision produces one; get_revision lists the gates."
        return out
    out["run_id"] = full.get("run_id")
    entries = full["description"]
    if not keys:
        out["topics"] = [_keep(e, ("key", "group", "title", "value")) for e in entries]
        out["how"] = "Pass topics=[key, ...] for the text and the working of those topics."
        return out
    # a staffing row's key is accepted for the topic that explains it (PLAN.md §63, D4), read from what each
    # entry says it covers; a key that is neither a topic nor a covered row is reported as unknown
    known = {e.get("key") for e in entries}
    alias = {covered: e.get("key") for e in entries for covered in e.get("covers") or [] if covered not in known}
    asked = [str(k) for k in keys]
    wanted = {alias.get(k, k) for k in asked}
    found = [e for e in entries if e.get("key") in wanted]
    out["explanation"] = [_keep(e, ("key", "group", "title", "value", "text", "notes", "working")) for e in found]
    unknown = sorted(k for k in asked if alias.get(k, k) not in known)
    if unknown:
        out["unknown_topics"] = unknown
        out["topics"] = [e.get("key") for e in entries]
    return out


_ITEM_COLUMNS = ("si_id", "platform", "group", "name", "role", "low", "medium", "high", "estimating_factor", "primary_offering")
_ITEM_FROM = ("si_id", "platform_name", "group_name", "template_name", "role_name", "level_1_hours", "level_2_hours", "level_3_hours",
              "estimating_factor")
_ITEM_NOTE = ("low, medium and high are the hours of levels 1, 2 and 3 for one unit. estimating_factor says what the quantity "
              "counts; null means the library records none, and it is not to be guessed. primary_offering is the item's "
              "approved primary offering, or null. get_scope_item has an item's description, assumptions, guidance and questions.")


def items(payload: dict) -> dict:
    """A page of the library as a table (PLAN.md §63, D6): forty items in full are some 95 KB, mostly
    descriptions and assumptions a conversation reads only for the one or two items it settles on."""
    out = {k: v for k, v in payload.items() if k != "items"}
    rows = [[item.get(name) for name in _ITEM_FROM] + [item.get("primary_offering_name")] for item in payload.get("items") or []]
    out["items"] = {"columns": list(_ITEM_COLUMNS), "rows": rows, "reading": _ITEM_NOTE}
    out["detail"] = SUMMARY
    out["left_out"] = {"each item's description, assumptions, scoping guidance and questions, and its capability and offering mapping": "get_scope_item, or detail='full'"}
    return out


SHAPES = {"revision": revision, "calculation": calculation, "try": tried, "items": items}
