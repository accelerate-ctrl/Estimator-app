"""Draft tests for packages P2 and P3 of PLAN.md section 53.5. They are NOT under backend/tests yet.

Run them where they are (no database is needed; only `app.engine` and `app.rule_params` are imported):

    cd handoff_v2/qa/refined/test_drafts
    ../../../../.venv/bin/python -m pytest -p no:cacheprovider -q

When they move to backend/tests, drop the two sys.path lines for `backend` (pytest already runs
there) and keep the one for handoff_v2/qa/refined, or copy `refined_support.py` beside them.
"""
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
REFINED = HERE.parent
REPO = REFINED.parents[2]
# REFINED_DRAFTS_APP points the drafts at another directory holding an `app` package. QA used it once,
# with a throwaway stand-in built on the independent calculation, to check that the drafts can pass.
for p in (os.environ.get("REFINED_DRAFTS_APP") or str(REPO / "backend"), str(REFINED), str(HERE)):
    if p not in sys.path:
        sys.path.insert(0, p)
