"""Offering routing: the database decides (mapping.route_offering).

The rules live in mapping.offering_routing_rule in PostgreSQL's ARE dialect
and the function is STABLE SQL, so the trigger that validates a saved row and
the application that proposes one cannot disagree. `route_in_python` exists
for one reason: the parity test that proves the translated patterns behave as
the contract's Python patterns did, on every reference item and every
new-item case (PLAN.md §31.2.7 AC-B04).
"""
import re

NO_RULE = "NO_RULE"


def route(db, platform: str | None, group: str | None, template: str | None) -> tuple[str | None, str]:
    """(gtm_offering_id | None, rule_id | 'NO_RULE') for a Platform / Group / Template."""
    row = db.execute(
        "SELECT gtm_offering_id, rule_id FROM mapping.route_offering(%s, %s, %s)",
        (platform, group, template),
    ).fetchone()
    return row["gtm_offering_id"], row["rule_id"]


def load_rules(db) -> list[dict]:
    return db.execute(
        """SELECT rule_id, priority, platform_regex, group_regex, template_regex, gtm_offering_id
             FROM mapping.offering_routing_rule WHERE is_active ORDER BY priority"""
    ).fetchall()


def route_in_python(rules: list[dict], platform: str | None, group: str | None, template: str | None) -> tuple[str | None, str]:
    """The contract's router, verbatim in behaviour, over the stored rules with
    PostgreSQL's `\\y` read back as Python's `\\b`. Test-only parity oracle."""
    def py(pattern):
        return pattern.replace("\\y", "\\b") if pattern else pattern
    for r in rules:
        if not re.search(py(r["platform_regex"]), platform or ""):
            continue
        if r["group_regex"] and not re.search(py(r["group_regex"]), group or "", re.I):
            continue
        if r["template_regex"] and not re.search(py(r["template_regex"]), template or "", re.I):
            continue
        return r["gtm_offering_id"], r["rule_id"]
    return None, NO_RULE
