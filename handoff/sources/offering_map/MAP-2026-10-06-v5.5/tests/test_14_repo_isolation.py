"""AC-54: applying the offering layer changes nothing outside schema "offering" in the real Estimator database.
Runs when ESTIMATOR_REPO points at the Estimator repo and pgserver + psycopg2 are installed."""
import os, subprocess, sys, pathlib, pytest
pytest.importorskip("pgserver"); pytest.importorskip("psycopg2")
REPO = os.environ.get("ESTIMATOR_REPO")
@pytest.mark.skipif(not REPO, reason="set ESTIMATOR_REPO to the Estimator repo path to run the isolation check")
def test_ac54_offering_layer_is_isolated():
    tool = pathlib.Path(__file__).resolve().parents[1] / "tools" / "repo_isolation_check.py"
    r = subprocess.run([sys.executable, str(tool), REPO], capture_output=True, text=True, timeout=1800)
    assert r.returncode == 0 and "ISOLATION CONFIRMED" in r.stdout, (r.stdout + r.stderr)[-3000:]
