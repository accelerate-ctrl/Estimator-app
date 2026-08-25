#!/usr/bin/env python3
"""Verify every source file against handoff/sources/SHA256SUMS.txt.

Hard gate (CLAUDE.md): a missing file or a checksum mismatch stops the pipeline.
"""
import hashlib
import sys
from pathlib import Path

SOURCES = Path(__file__).resolve().parent.parent / "handoff" / "sources"


def main() -> int:
    sums = SOURCES / "SHA256SUMS.txt"
    if not sums.exists():
        print(f"ABORT: {sums} is missing", file=sys.stderr)
        return 1

    failures = []
    checked = 0
    for line in sums.read_text().splitlines():
        line = line.strip()
        if not line:
            continue
        expected, _, name = line.partition("  ")
        path = SOURCES / name.strip()
        if not path.exists():
            failures.append(f"MISSING  {name}")
            continue
        actual = hashlib.sha256(path.read_bytes()).hexdigest()
        if actual != expected:
            failures.append(f"MISMATCH {name}: expected {expected}, got {actual}")
        else:
            checked += 1
            print(f"OK  {name}")

    if failures:
        print("ABORT: source verification failed — stopping as required:", file=sys.stderr)
        for f in failures:
            print(f"  {f}", file=sys.stderr)
        return 1

    print(f"all {checked} source checksums verified")
    return 0


if __name__ == "__main__":
    sys.exit(main())
