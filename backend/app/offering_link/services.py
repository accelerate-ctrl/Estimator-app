"""Delivery services, the platform registry and companion rules (PLAN.md §32.4).

Three questions the v5.2 contract answers BEFORE the model is consulted, each
a call to the database function that the validator trigger and the loader's
gates also run, so no two paths can disagree:

  detect_service      mapping.detect_service()     the first active service
                      rule, by priority, names a delivery-service type (or
                      PRODUCTISED_SERVICE: the GTM sells the activity, so the
                      item takes the productised path)
  platform_in_stack   mapping.platform_in_stack()  the item's GSIM Platform is
                      registered against a canonical platform in the offering's
                      GTM stack (Change Management and Data Migration are
                      practice labels and pass everywhere)
  propose_companions  mapping.propose_companions() secondary links to PROPOSE
                      (never to approve) for a new productised item

The `*_in_python` twins are the contract's Python, verbatim in behaviour, over
the stored rules with PostgreSQL's `\\y` read back as `\\b`; they exist for
the parity tests only (PLAN.md §32.6 AC-M01, AC-M11).
"""
from __future__ import annotations

import re

PRODUCTISED_SERVICE = "PRODUCTISED_SERVICE"
PRACTICE_PLATFORMS = ("Change Management", "Data Migration")


def detect_service(db, platform: str | None, group: str | None, template: str | None) -> tuple[str | None, str | None]:
    row = db.execute(
        "SELECT service_type, rule_id FROM mapping.detect_service(%s, %s, %s)", (platform, group, template)
    ).fetchone()
    return (row["service_type"], row["rule_id"]) if row else (None, None)


def platform_registered(db, platform: str | None) -> bool:
    """One alias row registers a GSIM Platform (PLAN.md §32.4): until then the
    linker sends every item on it to a person."""
    if platform in PRACTICE_PLATFORMS:
        return True
    row = db.execute("SELECT 1 FROM mapping.gsim_platform_alias WHERE gsim_platform = %s LIMIT 1", (platform,)).fetchone()
    return row is not None


def platform_in_stack(db, platform: str | None, offering_id: str | None) -> bool:
    if not offering_id:
        return False
    return db.execute("SELECT mapping.platform_in_stack(%s, %s) AS ok", (platform, offering_id)).fetchone()["ok"]


def propose_companions(db, primary_capability: str | None, platform: str | None, text: str | None) -> list[dict]:
    if not primary_capability:
        return []
    return [dict(r) for r in db.execute(
        "SELECT capability_id, gtm_offering_id, rule_id FROM mapping.propose_companions(%s, %s, %s)",
        (primary_capability, platform, text or ""),
    ).fetchall()]


def service_types(db) -> list[dict]:
    return db.execute("SELECT service_type, definition FROM offref.gtm_service_type ORDER BY service_type").fetchall()


# ---- parity oracles (test-only) --------------------------------------------------

def _py(pattern: str | None) -> str | None:
    return pattern.replace("\\y", "\\b") if pattern else pattern


def load_service_rules(db) -> list[dict]:
    return db.execute(
        """SELECT rule_id, priority, platform_regex, group_regex, template_regex, exclude_regex, service_type
             FROM mapping.offering_service_rule WHERE is_active ORDER BY priority"""
    ).fetchall()


def detect_in_python(rules: list[dict], platform, group, template) -> tuple[str | None, str | None]:
    """The contract's services.detect_service over the stored rules."""
    for r in rules:
        if r["platform_regex"] and not re.search(_py(r["platform_regex"]), platform or ""):
            continue
        if r["group_regex"] and not re.search(_py(r["group_regex"]), group or "", re.I):
            continue
        if r["template_regex"] and not re.search(_py(r["template_regex"]), template or "", re.I):
            continue
        if not (r["platform_regex"] or r["group_regex"] or r["template_regex"]):
            continue
        if r["exclude_regex"] and re.search(_py(r["exclude_regex"]), template or "", re.I):
            continue
        return r["service_type"], r["rule_id"]
    return None, None


def load_companion_rules(db) -> list[dict]:
    return db.execute(
        """SELECT c.rule_id, c.primary_capability, c.platform_regex, c.text_regex, c.companion_capability, k.gtm_offering_id
             FROM mapping.offering_companion_rule c JOIN offref.gtm_offering_capability k ON k.capability_id = c.companion_capability
            WHERE c.is_active ORDER BY c.rule_id"""
    ).fetchall()


def load_stack(db) -> set[tuple[str, str]]:
    return {(r["gtm_offering_id"], r["gsim_platform"]) for r in db.execute(
        "SELECT gtm_offering_id, gsim_platform FROM mapping.v_offering_tech_stack").fetchall()}


def in_stack_in_python(stack: set[tuple[str, str]], offering_id: str, platform: str) -> bool:
    return platform in PRACTICE_PLATFORMS or (offering_id, platform) in stack


def companions_in_python(rules: list[dict], stack: set[tuple[str, str]], primary_capability: str, platform: str, text: str) -> list[dict]:
    """The contract's autolink.propose_companions over the stored rules."""
    out = []
    for r in rules:
        pc = r["primary_capability"]
        if not (pc == primary_capability or (pc.endswith("*") and primary_capability.startswith(pc[:-1]))):
            continue
        if r["platform_regex"] and not re.search(_py(r["platform_regex"]), platform or ""):
            continue
        if r["text_regex"] and not re.search(_py(r["text_regex"]), text or "", re.I):
            continue
        if r["companion_capability"] != primary_capability and in_stack_in_python(stack, r["gtm_offering_id"], platform):
            out.append({"capability_id": r["companion_capability"], "gtm_offering_id": r["gtm_offering_id"], "rule_id": r["rule_id"]})
    return sorted(out, key=lambda d: d["rule_id"])
