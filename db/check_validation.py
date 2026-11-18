#!/usr/bin/env python3
"""Assert that a captured run of handoff/database/validation.sql passed completely.

psql exits non-zero on SQL errors (ON_ERROR_STOP), so this checker guards the
things an exit code cannot: a `pass` column printing `f`, a FAIL notice from the
structural-rejection block, a missing expected rejection, a missing expected
acceptance, and the convergence metrics drifting from the verified facts
(FACTS_REGISTER.json).

Section B check 4 was reversed on 2026-11-18 (PLAN.md §52.11, the product owner: "An hours
adjustment without a reason is accepted"): it no longer proves a rejection. It prints
ACCEPTED(4) when an estimate line with adjusted hours and no reason is saved, and a FAIL
notice when the database refuses it. So three rejections are expected, and one acceptance.
"""
import re
import sys
from pathlib import Path

EXPECTED_REJECTIONS = 3  # PASS(1)..PASS(3) notices from section B
EXPECTED_ACCEPTANCES = (4,)  # ACCEPTED(4): an hours override without a reason is saved (PLAN.md §52.11)
# the v2 schema proofs (db/tests/v2_schema_tests.sql, PLAN.md §49): V2PASS(1)..V2PASS(13)
EXPECTED_V2_REJECTIONS = 14

# metric label (verbatim from validation.sql) -> exact expected value
#
# The 375s became 360s in v1.4.0, and that is a correction rather than a
# regression. The 27 items the discovery evidence marks svc=1 are delivery and
# service activities; the seed filed them under NO_CAPABILITY_LINK, a code the
# suppression built in migration 0004 does not read, so 15 of them inherited
# their Group's whole bridge - seven carrying nine sub-capabilities across five
# or six L1 capabilities, and 86 Productised Offering rows between them. They now
# carry SERVICE_ACTIVITY, the views drop them as they were always meant to, and
# every one of these figures moves by exactly that population:
#
#   360 items with a capability + 27 delivery/service = 387. Nothing unexplained.
#   1,518 - 1,432 = 86, the spurious offering rows, 8.2 each across the 15.
#   1.75 -> 1.60 average sub-capabilities: the mean stops being inflated by
#          items that were never capabilities.
#
# Migration 0009 (Stage F, S13) closes the other half of the same defect: an
# approved NO_CAPABILITY_LINK now excludes an item exactly as SERVICE_ACTIVITY
# does, so a classification of either kind governs inheritance. On the seeded
# data every such row is already SERVICE_ACTIVITY, and the figures do not move.
#
# Migration 0024 (PLAN.md §45, v1.34.0) re-states mapping.v_scope_item_offering_derived
# over the effective matrix: the eight productised offerings only (the five catalogue
# offerings nobody sells leave the derivation) plus the owner's 45 approved matrix
# amendments. Section C's offering figures move with it and nothing else does:
#   1,432 -> 1,293 offering rows: the uncontracted offerings' rows leave, the
#            amendments' rows arrive;
#   315 -> 329 items reached through the sub-capability matrix (the amendments);
#   45 -> 31 items reached only through the Platform declaration (fourteen of them
#            now reached through the matrix as well).
#   360 items with an offering, 360 with a capability: unchanged.
#
# v1.35.0 (PLAN.md §46): the owner approved the 21 single-item amendments too, so
# the effective matrix carries all 66: 1,293 -> 1,316 offering rows, 329 -> 340
# items reached through the matrix, 31 -> 20 only through the Platform declaration.
EXPECTED_METRICS = {
    "groups bridged": "69",
    "items with capability (inherited from Group)": "360",
    "items with >=1 offering": "360",
    "offering rows (many-to-many, item x offering)": "1316",
    # C2: the item's own narrowing, approved - per-item accuracy
    "items with capability when items are narrowed": "360",
    "average sub-capabilities per item when narrowed": "1.60",
    "groups whose items carry different sub-capability sets": "29",
    "items with an offering when narrowed": "360",
    "items with a capability but no offering": "0",
    "items reached through the sub-capability matrix": "340",
    "items reached only through the offering platform declaration": "20",
    "items without capability and unclassified (need NO_CAPABILITY_LINK review)": "0",
    "groups still without a bridge": "3",
}


def section_b_problems(text: str) -> list[str]:
    """Section B of validation.sql: the three structural rejections fired, none failed to fire,
    and the one acceptance (check 4, an hours override without a reason) was accepted."""
    problems = []
    if "FAIL:" in text:
        problems.append("a check of section B did not behave as required (FAIL notice present): "
                        "a structural rejection did not fire, or the override without a reason was refused")
    fired = {int(m.group(1)) for m in re.finditer(r"(?<![A-Z0-9])PASS\((\d)\)", text)}
    if fired != set(range(1, EXPECTED_REJECTIONS + 1)):
        problems.append(
            f"expected the {EXPECTED_REJECTIONS} structural rejections PASS(1)..PASS({EXPECTED_REJECTIONS}), saw PASS notices {sorted(fired)}"
        )
    accepted = {int(m.group(1)) for m in re.finditer(r"(?<![A-Za-z0-9_])ACCEPTED\((\d)\)", text)}
    if accepted != set(EXPECTED_ACCEPTANCES):
        problems.append(
            f"expected the acceptance notices {sorted(EXPECTED_ACCEPTANCES)} (an hours override without a reason is saved), "
            f"saw ACCEPTED notices {sorted(accepted)}"
        )
    return problems


def check_v2(text: str) -> list[str]:
    """The v2 schema proofs: no SQL error, no check row false or NULL, exactly 13 V2PASS notices
    (document 13 SCH-001/002). The convergence metrics and the publication test belong to
    validation.sql and are not expected here."""
    problems = []
    errors = [line.strip() for line in text.splitlines() if "ERROR:" in line]
    if errors:
        problems.append("psql reported errors:\n    " + "\n    ".join(errors))
    false_rows = [line.strip() for line in text.splitlines() if re.search(r"\|\s*f\s*$", line) and "|" in line]
    if false_rows:
        problems.append("check rows reported false:\n    " + "\n    ".join(false_rows))
    unknown_rows = [line.strip() for line in text.splitlines()
                    if re.search(r"\S\s*\|\s*$", line) and not line.lstrip().startswith("-")]
    if unknown_rows:
        problems.append("check rows answered NULL:\n    " + "\n    ".join(unknown_rows))
    fired = {int(m.group(1)) for m in re.finditer(r"V2PASS\((\d+)\)", text)}
    if fired != set(range(1, EXPECTED_V2_REJECTIONS + 1)):
        problems.append(f"expected V2PASS(1..{EXPECTED_V2_REJECTIONS}), saw {sorted(fired)}")
    return problems


def main() -> int:
    args = [a for a in sys.argv[1:] if a != "--v2"]
    if len(args) != 1:
        print("usage: check_validation.py [--v2] <captured psql output>", file=sys.stderr)
        return 2
    text = Path(args[0]).read_text(encoding="utf-8", errors="replace")
    if "--v2" in sys.argv[1:]:
        problems = check_v2(text)
        if problems:
            print("v2 schema tests FAILED the gate:", file=sys.stderr)
            for p in problems:
                print(f"  - {p}", file=sys.stderr)
            return 1
        print(f"v2 schema tests passed: all checks true, {EXPECTED_V2_REJECTIONS} rejections fired")
        return 0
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

    # 1b. AND NOT ONE OF THEM MAY BE UNKNOWN. A three-valued check has three
    # answers and psql prints NULL as an empty column, which matched neither the
    # "| f" pattern above nor anything else — so a check that stopped being
    # ABLE to answer passed the gate in silence.
    #
    # That is not hypothetical. Migration 0014 keyed insight.v_training_line's
    # owner_hash with a pepper this script's own transaction does not set, so
    # `length(owner_hash) = 64` became NULL, the whole AND became NULL, and the
    # row printed blank. The gate said PASSED while the guarantee it exists to
    # prove had been withdrawn (PLAN.md §25.5). A check that cannot answer is a
    # failed check.
    unknown_rows = [
        line.strip()
        for line in text.splitlines()
        if re.search(r"\S\s*\|\s*$", line) and not line.lstrip().startswith("-")
    ]
    if unknown_rows:
        problems.append(
            "check rows answered NULL rather than true or false — the check could not be "
            "evaluated, which is a failure, not a pass:\n    " + "\n    ".join(unknown_rows))

    problems.extend(section_b_problems(text))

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

    print(f"validation gate passed: all checks true, {EXPECTED_REJECTIONS} rejections fired, "
          f"{len(EXPECTED_ACCEPTANCES)} acceptance accepted, metrics match the facts register")
    return 0


if __name__ == "__main__":
    sys.exit(main())
