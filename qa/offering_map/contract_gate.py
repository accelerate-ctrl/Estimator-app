#!/usr/bin/env python3
"""AC-M02 — the mapping contract's own test suite against the committed source set.

The v5.2 package ships fifty tests (ten files; three marked slow) that prove
the reference reproduces itself: the service rules name every delivery
service with no false positive, the routing rules route every productised
item, every link sits inside the offering's tech stack, the registry view
equals the 31 expected pairs, the hold-out accuracy gates hold. They are run
here, unchanged, from the committed copy under handoff/sources, so a change
to the source set is caught by the contract that delivered it before the
loader ever reads it (PLAN.md §32.7 gate 2).

    .venv/bin/python qa/offering_map/contract_gate.py           # the fast tests
    .venv/bin/python qa/offering_map/contract_gate.py --slow    # and the hold-out (5–10 min)
"""
import subprocess
import sys
from pathlib import Path

VERSION = "MAP-2026-10-06-v5.2"
PACKAGE = Path(__file__).resolve().parents[2] / "handoff" / "sources" / "offering_map" / VERSION


def main() -> int:
    if not (PACKAGE / "tests").is_dir():
        print(f"ABORT: {PACKAGE / 'tests'} is missing", file=sys.stderr)
        return 1
    slow = "--slow" in sys.argv[1:]
    args = [sys.executable, "-m", "pytest", "-q", "--no-header", "-p", "no:cacheprovider", "-c", str(PACKAGE / "pytest.ini"), str(PACKAGE / "tests")]
    if slow:
        args += ["-m", "slow"]
    print(f"contract gate: {VERSION} ({'slow' if slow else 'fast'} tests)")
    return subprocess.run(args, cwd=str(PACKAGE)).returncode


if __name__ == "__main__":
    sys.exit(main())
