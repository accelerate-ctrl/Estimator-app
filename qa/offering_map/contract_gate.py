#!/usr/bin/env python3
"""AC-M02 / AC-N05 — the mapping contract's own test suite against the committed source set.

The v5.5 package ships eighty-two tests (fourteen files; three marked slow)
that prove the reference reproduces itself: the service rules name every
delivery service with no false positive, the routing rules route every
productised item, every link sits inside the offering's tech stack, the
registry view equals the 31 expected pairs, the hold-out accuracy gates hold,
the data-product model holds (test_11), the DDL loads (test_12), the real
PostgreSQL probes are rejected (test_13, needs pgserver) and nothing outside
schema offering changes in this repository's database (test_14, needs
pgserver and ESTIMATOR_REPO, which this gate sets to the repository root).
They are run here, unchanged, from the committed copy under handoff/sources,
so a change to the source set is caught by the contract that delivered it
before the loader ever reads it (PLAN.md §33.7 gate 2).

    .venv/bin/python qa/offering_map/contract_gate.py           # the fast tests (incl. 13 and 14 when pgserver is installed)
    .venv/bin/python qa/offering_map/contract_gate.py --slow    # and the hold-out (5–10 min)
"""
import os
import subprocess
import sys
from pathlib import Path

VERSION = "MAP-2026-10-06-v5.5"
REPO = Path(__file__).resolve().parents[2]
PACKAGE = REPO / "handoff" / "sources" / "offering_map" / VERSION


def _pgserver_has(extension: str) -> bool:
    try:
        import pgserver  # noqa: F401
    except ImportError:
        return True   # without pgserver test_13 and test_14 skip themselves
    share = Path(pgserver.__file__).resolve().parent / "pginstall" / "share" / "postgresql" / "extension"
    return (share / f"{extension}.control").exists()


def main() -> int:
    if not (PACKAGE / "tests").is_dir():
        print(f"ABORT: {PACKAGE / 'tests'} is missing", file=sys.stderr)
        return 1
    slow = "--slow" in sys.argv[1:]
    args = [sys.executable, "-m", "pytest", "-q", "--no-header", "-p", "no:cacheprovider", "-c", str(PACKAGE / "pytest.ini"), str(PACKAGE / "tests")]
    if slow:
        args += ["-m", "slow"]
    env = {**os.environ, "ESTIMATOR_REPO": str(REPO)}
    # test_14 runs the package's repo_isolation_check.py on an EMBEDDED PostgreSQL (pgserver), which ships
    # without pg_trgm and unaccent — the extensions this repository's migration 0017 installs — so the
    # package's check cannot apply the repository's migrations there. The same proof, on the real cluster
    # and against what the repository ships, is qa/offering_map/isolation_gate.py; test_14 is deselected
    # here only when the embedded server lacks the extension.
    if not _pgserver_has("pg_trgm"):
        args += ["--deselect", "tests/test_14_repo_isolation.py::test_ac54_offering_layer_is_isolated"]
        print("note: the embedded PostgreSQL has no pg_trgm; test_14 deselected — run qa/offering_map/isolation_gate.py for the isolation proof")
    print(f"contract gate: {VERSION} ({'slow' if slow else 'fast'} tests; ESTIMATOR_REPO={REPO})")
    return subprocess.run(args, cwd=str(PACKAGE), env=env).returncode


if __name__ == "__main__":
    sys.exit(main())
