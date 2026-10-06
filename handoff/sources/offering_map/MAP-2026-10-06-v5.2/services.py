"""Deterministic delivery-service detector: first matching rule (by priority) decides. PRODUCTISED_SERVICE = GTM sells the activity."""
import re, pandas as pd
from pathlib import Path
RULES = pd.read_csv(Path(__file__).parent / "data" / "service_rules.csv").fillna("").sort_values("priority")
def detect_service(platform, group, template):
    for r in RULES.itertuples():
        if r.platform_regex and not re.search(r.platform_regex, platform or ""): continue
        if r.group_regex and not re.search(r.group_regex, group or "", re.I): continue
        if r.template_regex and not re.search(r.template_regex, template or "", re.I): continue
        if not (r.platform_regex or r.group_regex or r.template_regex): continue
        if r.exclude_regex and re.search(r.exclude_regex, template or "", re.I): continue
        return r.service_type, r.rule_id
    return None, None
