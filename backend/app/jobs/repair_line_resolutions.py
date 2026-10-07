"""Every editable revision's library lines follow the offering mapping of record (PLAN.md §42).

A line's offering is resolved when the line is added. Until v1.32.1 nothing
re-resolved it when the decision it depended on was approved in bulk, replaced
by the loader, or approved after the line existed — so a line added before its
item's decision was approved stayed "Not resolved to an offering" in every later
revision, and the workbook printed that. The database gate runs this after the
offering loader on every deploy: every DRAFT / CALCULATED revision is
re-resolved (overrides kept) and its attribution refreshed. Superseded revisions
are history and are not touched (0022 would refuse it).

    python -m app.jobs.repair_line_resolutions

Runs as whatever DATABASE_URL / PG* name — the gate's administrator — and
prints what moved.
"""
from __future__ import annotations

import json
import sys

import psycopg
from psycopg.rows import dict_row

from .. import config
from ..offering_link import resolver


def main() -> int:
    with psycopg.connect(config.conninfo(), row_factory=dict_row) as conn:
        result = resolver.repair_editable_revisions(conn)
        conn.commit()
    print(json.dumps({"job": "repair-line-resolutions", **result}, default=str, indent=1))
    if result["library_lines_unresolved_after"]:
        # a library line still unresolved in an editable revision means its item has no
        # approved decision — the worklist's business, not a failure of this step
        print(f"{result['library_lines_unresolved_after']} library line(s) in editable revisions still await an approved decision", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
