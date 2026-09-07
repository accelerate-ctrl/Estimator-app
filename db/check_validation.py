#!/usr/bin/env python3
"""Assert that a captured run of handoff/database/validation.sql passed completely.

psql exits non-zero on SQL errors (ON_ERROR_STOP), so this checker guards the
things an exit code cannot: a `pass` column printing `f`, a FAIL notice from the
structural-rejection block, a missing expected rejection, and the convergence
metrics drifting from the verified facts (FACTS_REGISTER.json).
"""
import re
import sys
from pathlib import Path

EXPECTED_REJECTIONS = 4  # PASS(1)..PASS(4) notices from section B

# metric label (verbatim from validation.sql) -> exact expected value
# Since migration 0007 an approved capability classification of either kind
# (NO_CAPABILITY_LINK as well as SERVICE_ACTIVITY) excludes the item from the
# derived views. The fifteen delivery activities the prototype left unbound no
# longer inherit their Group under the simulated approval, so 375 became 360 and
# the widest item fell from 9 sub-capabilities to 3 (PLAN.md §10.2, S13).
EXPECTED_METRICS = {
    "groups bridged": "69",
    "items with capability (inherited from Group)": "360",
    "items with >=1 offering": "360",
    "offering rows (many-to-many, item x offering)": "1432",
    # C2: the item's own narrowing, approved - per-item accuracy
    "items with capability when items are narrowed": "360",
    "average sub-capabilities per item when narrowed": "1.60",
    "groups whose items carry different sub-capability sets": "29",
    "items with an offering when narrowed": "360",
    "items with a capability but no offering": "0",
    "items reached through the sub-capability matrix": "315",
    "items reached only through the offering platform declaration": "45",
    "items without capability and unclassified (need NO_CAPABILITY_LINK review)": "0",
    "groups still without a bridge": "3",
}


def main() -> int:
    if len(sys.argv) != 2:
        print("usage: check_validation.py <captured psql output>", file=sys.stderr)
        return 2
    text = Path(sys.argv[1]).read_text(encoding="utf-8", errors="replace")
    problems = []

    # 0. no SQL errors anywhere (belt and braces beside pipefail + ON_ERROR_STOP)
    errors = [line.strip() for line in text.splitlines() if "ERROR:" in line]
    if errors:
        problems.append("psql reported errors:\n    " + "\n    ".join(errors))

    # 1. every boolean check row must be true (aligned output: "... | t")
    false_rows = [
        line.strip()
        for line in text.splitlines()
        if re.search(r"\|\s*f\s*$", line) and "|" in line
    ]
    if false_rows:
        problems.append("check rows reported false:\n    " + "\n    ".join(false_rows))

    # 2. structural rejections: all four fired, none failed to fire
    if "FAIL:" in text:
        problems.append("a structural rejection did NOT fire (FAIL notice present)")
    fired = {m.group(1) for m in re.finditer(r"PASS\((\d)\)", text)}
    if len(fired) != EXPECTED_REJECTIONS:
        problems.append(
            f"expected {EXPECTED_REJECTIONS} structural rejections, saw PASS notices {sorted(fired)}"
        )

    # 3. convergence metrics equal the verified facts
    for label, expected in EXPECTED_METRICS.items():
        m = re.search(re.escape(label) + r"\s*\|\s*(\S+)", text)
        if not m:
            problems.append(f"metric row missing: {label!r}")
        elif m.group(1) != expected:
            problems.append(f"metric {label!r}: expected {expected}, got {m.group(1)}")

    # 4. the publication test yielded the next Data Cloud identifier
    if not re.search(r"SI-DC-058.*\|\s*t\s*$", text, re.MULTILINE):
        problems.append("publication test did not confirm SI-DC-058")

    if problems:
        print("validation output FAILED the gate:", file=sys.stderr)
        for p in problems:
            print(f"  - {p}", file=sys.stderr)
        return 1

    print("validation gate passed: all checks true, 4 rejections fired, metrics match the facts register")
    return 0


if __name__ == "__main__":
    sys.exit(main())
