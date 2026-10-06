"""AC-53: the DDL, seed load and every relationship probe pass on REAL PostgreSQL. Runs when pgserver + psycopg2 are installed."""
import subprocess, sys, pathlib, pytest
pytest.importorskip("pgserver"); pytest.importorskip("psycopg2")
def test_ac53_real_postgres():
    tool = pathlib.Path(__file__).resolve().parents[1] / "tools" / "pg_verify.py"
    r = subprocess.run([sys.executable, str(tool)], capture_output=True, text=True, timeout=900)
    out = r.stdout + r.stderr
    assert r.returncode == 0, out[-3000:]
    import re
    m = re.search(r"(\d+)/(\d+) bad relationships rejected", out)
    assert "v_mapping_link_mismatch: 0 | v_relationship_violations: 0" in out and m and m.group(1) == m.group(2) and int(m.group(1)) >= 20
    assert "ACCEPTED" not in out
