"""The version 2 seed (seed/load_estimating_rules.py): SEED-001..004 of handoff_v2/docs/13 §4.

The seed has run on the gate database before the suite; these tests read what it left and
re-run it. Running it a second time must change nothing (SEED-003); a tampered source must be
refused by verify_sources.py before the loader is reached.
"""
import hashlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
EXPECTED = json.loads((REPO / "handoff_v2" / "tests" / "v2_seed_expected.json").read_text())
SOURCES = REPO / "handoff" / "sources"


def _env():
    return {**os.environ, "DATABASE_URL": ""}


def _run(script, *args, env=None):
    return subprocess.run([sys.executable, str(REPO / "seed" / script), *args], capture_output=True, text=True,
                          env=env or _env(), cwd=str(REPO))


def test_seed_001_params_and_rates_equal_the_expected_file(conn):
    row = conn.execute("SELECT params FROM estimate.calculation_rule_version WHERE rule_version = 'v2.0.0'").fetchone()
    assert row is not None, "v2.0.0 is not seeded"
    assert row["params"] == EXPECTED["params"]
    rates = {r["staffing_role"]: {"bill": float(r["bill_rate"]), "cost": float(r["cost_rate"])}
             for r in conn.execute("SELECT staffing_role, bill_rate, cost_rate FROM estimate.rate_card_rate "
                                   "WHERE rate_card_version = 'PSA-2026-10-16'").fetchall()}
    assert len(rates) == 34
    assert rates == EXPECTED["rates"]


def test_seed_002_only_v2_is_active_and_the_v1_rows_are_untouched(conn):
    rows = {r["rule_version"]: r for r in conn.execute(
        "SELECT rule_version, is_active, state, params, source_sha256 FROM estimate.calculation_rule_version").fetchall()}
    assert set(rows) == {"v0-prototype", "v1-hours-only", "v2.0.0"}
    assert rows["v2.0.0"]["is_active"] and rows["v2.0.0"]["state"] == "PUBLISHED"
    assert rows["v2.0.0"]["source_sha256"] == hashlib.sha256((SOURCES / "estimating" / "Estimating_Rule_Model.xlsx").read_bytes()).hexdigest()
    assert not rows["v1-hours-only"]["is_active"] and rows["v1-hours-only"]["state"] == "PUBLISHED" and rows["v1-hours-only"]["params"] is None
    assert not rows["v0-prototype"]["is_active"] and rows["v0-prototype"]["params"] is None
    cards = conn.execute("SELECT rate_card_version, is_active, effective_from FROM estimate.rate_card_version").fetchall()
    assert [(c["rate_card_version"], c["is_active"], str(c["effective_from"])) for c in cards] == [("PSA-2026-10-16", True, "2026-10-16")]


def test_seed_003_a_second_run_changes_nothing_and_a_tampered_source_is_refused(conn, tmp_path):
    before = conn.execute(
        "SELECT (SELECT to_jsonb(r) FROM estimate.calculation_rule_version r WHERE rule_version='v2.0.0') AS rules, "
        "(SELECT jsonb_agg(to_jsonb(x) ORDER BY staffing_role) FROM estimate.rate_card_rate x) AS rates, "
        "(SELECT jsonb_agg(to_jsonb(v) ORDER BY rate_card_version) FROM estimate.rate_card_version v) AS cards").fetchone()
    second = _run("load_estimating_rules.py")
    assert second.returncode == 0, second.stderr
    assert "already loaded" in second.stdout
    after = conn.execute(
        "SELECT (SELECT to_jsonb(r) FROM estimate.calculation_rule_version r WHERE rule_version='v2.0.0') AS rules, "
        "(SELECT jsonb_agg(to_jsonb(x) ORDER BY staffing_role) FROM estimate.rate_card_rate x) AS rates, "
        "(SELECT jsonb_agg(to_jsonb(v) ORDER BY rate_card_version) FROM estimate.rate_card_version v) AS cards").fetchone()
    assert before == after

    # a tampered copy of the sources fails the checksum gate before any loader runs
    fake = tmp_path / "handoff" / "sources"
    shutil.copytree(SOURCES, fake)
    (fake / "estimating" / "Rate_Card-2026-10-16.xlsx").write_bytes(b"tampered")
    verify = subprocess.run([sys.executable, "-c",
                             "import runpy, sys; sys.argv=['verify_sources.py']; "
                             f"import seed.verify_sources as v; v.SOURCES = __import__('pathlib').Path({str(fake)!r}); sys.exit(v.main())"],
                            capture_output=True, text=True, cwd=str(REPO))
    assert verify.returncode == 1
    assert "MISMATCH estimating/Rate_Card-2026-10-16.xlsx" in verify.stderr


def test_seed_004_every_staffed_and_lane_role_has_a_rate(conn):
    params = conn.execute("SELECT params FROM estimate.calculation_rule_version WHERE rule_version = 'v2.0.0'").fetchone()["params"]
    priced = {r["staffing_role"] for r in conn.execute(
        "SELECT staffing_role FROM estimate.rate_card_rate WHERE rate_card_version = 'PSA-2026-10-16'").fetchall()}
    needed = set()
    for role in params["staffing"]["roleNames"].values():
        needed.add(params["staffing"]["pricedAs"].get(role, role))
    for lanes in params["locationMap"].values():
        needed.update(lanes.values())
    assert needed <= priced, needed - priced
    assert "Business Analyst Consultant" not in priced   # priced as Consultant (decision RC), never added to the card


def test_seed_005_the_shared_role_bands_come_from_their_checksummed_source(conn):
    """PLAN.md §52.3, §53.4 P2, §53.9 point 3: `ratioRoles.bands` is not in the workbook; its source
    is a checksummed file beside it, and the seeded rule set records that file and its checksum."""
    path = SOURCES / "estimating" / "shared_role_bands.json"
    source = json.loads(path.read_text())
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    listed = dict(reversed(line.split("  ", 1)) for line in (SOURCES / "SHA256SUMS.txt").read_text().splitlines() if line.strip())
    assert listed["estimating/shared_role_bands.json"] == digest
    assert source["parameter"] == "ratioRoles.bands" and "PLAN.md section 52.3" in source["decision"]["recorded_in"]
    row = conn.execute("SELECT params, change_note, source_file FROM estimate.calculation_rule_version WHERE rule_version = 'v2.0.0'").fetchone()
    assert row["params"]["ratioRoles"]["bands"] == source["bands"] == EXPECTED["params"]["ratioRoles"]["bands"]
    assert "shared_role_bands.json" in row["change_note"] and digest in row["change_note"]
    assert row["source_file"] == "Estimating_Rule_Model.xlsx"       # the idempotence key is still the workbook's checksum


# ---- the loader says when the stored rule set and the bands file differ (QA review R4) -------------
def _loader():
    import importlib.util
    spec = importlib.util.spec_from_file_location("load_estimating_rules", REPO / "seed" / "load_estimating_rules.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_seed_006_the_loader_is_silent_when_the_active_rule_set_carries_the_files_bands(conn):
    loader = _loader()
    assert loader.bands_warning(("v2.0.0", [10, 20, 40]), [10, 20, 40]) is None
    assert loader.bands_warning(("v2.0.0", [10.0, 20.0, 40.0]), [10, 20, 40]) is None     # jsonb may hand back floats
    assert loader.bands_warning(None, [10, 20, 40]) is None                               # no active rule set: nothing to compare
    second = _run("load_estimating_rules.py")                                             # the seeded gate database
    assert second.returncode == 0 and "WARNING" not in second.stdout and "WARNING" not in second.stderr


@pytest.mark.parametrize("stored", [None, [], "10,20,40"])
def test_seed_006_the_loader_warns_when_the_active_rule_set_has_no_bands(stored):
    warning = _loader().bands_warning(("v2.0.5", stored), [10, 20, 40])
    assert warning.startswith("WARNING: the active rule set v2.0.5 has no ratioRoles.bands")
    assert "shared_role_bands.json holds [10, 20, 40]" in warning
    assert "Nothing was rewritten" in warning and "Admin Console" in warning and "Publish" in warning


def test_seed_006_the_loader_warns_when_the_file_differs_from_the_stored_bands():
    warning = _loader().bands_warning(("v2.1.0", [10, 20, 40]), [10, 20, 30])
    assert warning.startswith("WARNING: the active rule set v2.1.0 holds ratioRoles.bands [10, 20, 40]")
    assert "shared_role_bands.json holds [10, 20, 30]" in warning and "The database keeps [10, 20, 40]" in warning
    assert "Nothing was rewritten" in warning and "Admin Console" in warning


def test_seed_006_the_loader_reads_the_active_bands_from_the_database_and_rewrites_nothing():
    """On a database whose active rule set predates the bands (simulated in a transaction that is rolled
    back): the loader's own reader finds no bands, the warning names the version, and the rule sets
    are exactly as they were."""
    loader = _loader()
    con = loader.connect()
    try:
        cur = con.cursor()
        assert loader.active_bands(con) == ("v2.0.0", [10, 20, 40])
        cur.execute("SELECT rule_version, params FROM estimate.calculation_rule_version ORDER BY rule_version")
        before = cur.fetchall()
        earlier = json.loads(json.dumps(EXPECTED["params"]))
        del earlier["ratioRoles"]["bands"]
        cur.execute("UPDATE estimate.calculation_rule_version SET is_active = false WHERE is_active")
        cur.execute("""INSERT INTO estimate.calculation_rule_version
                         (rule_version, description, is_active, state, params, created_by, published_by, published_at, change_note)
                       VALUES ('v2.0.5', 'published before the bands', true, 'PUBLISHED', %s, 'test', 'test', now(), 'before the bands')""",
                    (json.dumps(earlier),))
        active = loader.active_bands(con)
        assert active == ("v2.0.5", None)
        warning = loader.bands_warning(active, loader.read_shared_role_bands())
        assert "v2.0.5 has no ratioRoles.bands" in warning and "[10, 20, 40]" in warning
        # the loader's own write path leaves both rule sets untouched: v2.0.0 is "already loaded"
        assert loader.load_rule_set(con, EXPECTED["params"], loader.sha256(loader.WORKBOOK), loader.sha256(loader.SHARED_ROLE_BANDS)) == "already loaded"
        cur.execute("SELECT rule_version, params FROM estimate.calculation_rule_version WHERE rule_version <> 'v2.0.5' ORDER BY rule_version")
        assert cur.fetchall() == before
    finally:
        con.rollback()
        con.close()
