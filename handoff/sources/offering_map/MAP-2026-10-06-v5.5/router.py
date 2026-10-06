"""Deterministic offering router: first matching rule (by priority) decides the primary offering for a scope item."""
import re, pandas as pd
from pathlib import Path
RULES = pd.read_csv(Path(__file__).parent / "data" / "routing_rules.csv").fillna("").sort_values("priority")
def route(platform, group, template):
    for r in RULES.itertuples():
        if not re.search(r.platform_regex, platform or ""): continue
        if r.group_regex and not re.search(r.group_regex, group or "", re.I): continue
        if r.template_regex and not re.search(r.template_regex, template or "", re.I): continue
        return r.offering_id, r.rule_id
    return None, "NO_RULE"
