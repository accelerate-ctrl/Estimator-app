"""The insight jobs: nightly statistics, pattern-change detection, and the
dataset snapshot (TRD-INT-020..023, TRD-INT-050/052/053, TRD-INT-014)."""
import hashlib
import os
from pathlib import Path

import psycopg
import pytest
from psycopg.rows import dict_row

from app import config
from app.jobs import dataset_snapshot, insight_stats


@pytest.fixture
def jobs_conn(tmp_path):
    con = psycopg.connect(config.conninfo(), row_factory=dict_row)
    try:
        yield con
    finally:
        con.rollback()
        con.close()


def _seed_estimates(conn):
    conn.execute("INSERT INTO auth.app_user VALUES ('ia@zennify.com','ia@zennify.com'), ('ib@zennify.com','ib@zennify.com')")
    for n, owner in ((1, "ia@zennify.com"), (2, "ia@zennify.com"), (3, "ib@zennify.com")):
        conn.execute(
            "INSERT INTO estimate.estimate (estimate_id, estimate_name, owner_user_id) VALUES (%s, %s, %s)",
            (f"00000000-0000-0000-0000-00000000010{n}", f"insight {n}", owner),
        )
        conn.execute(
            "INSERT INTO estimate.estimate_revision (revision_id, estimate_id, revision_no, capability_release_id, rule_version, created_by) "
            "VALUES (%s, %s, 1, 1, 'v1-hours-only', %s)",
            (f"00000000-0000-0000-0000-00000000020{n}", f"00000000-0000-0000-0000-00000000010{n}", owner),
        )
        # SI-DC-037 in every revision, overridden upward each time; SI-DC-038 alongside
        conn.execute(
            """
            INSERT INTO estimate.estimate_line (revision_id, line_no, line_kind, si_id, snap_platform, snap_group,
              snap_template_name, snap_role, snap_level_1_hours, snap_level_2_hours, snap_level_3_hours,
              selected_complexity, quantity, adjusted_hours, adjustment_reason)
            SELECT %s, 1, 'GSIM', si_id, platform_name, group_name, template_name, role_name,
                   level_1_hours, level_2_hours, level_3_hours, 2, 1, 60, 'consistently underestimated'
              FROM gsim.scope_item WHERE si_id = 'SI-DC-037'
            """,
            (f"00000000-0000-0000-0000-00000000020{n}",),
        )
        conn.execute(
            """
            INSERT INTO estimate.estimate_line (revision_id, line_no, line_kind, si_id, snap_platform, snap_group,
              snap_template_name, snap_role, snap_level_1_hours, snap_level_2_hours, snap_level_3_hours,
              selected_complexity, quantity)
            SELECT %s, 2, 'GSIM', si_id, platform_name, group_name, template_name, role_name,
                   level_1_hours, level_2_hours, level_3_hours, 3, 2
              FROM gsim.scope_item WHERE si_id = 'SI-DC-038'
            """,
            (f"00000000-0000-0000-0000-00000000020{n}",),
        )


def test_usage_stats_cooccurrence_and_drift(jobs_conn):
    _seed_estimates(jobs_conn)
    jobs_conn.execute("SET ROLE estimator_sync")
    result = insight_stats.run_insight_stats(jobs_conn)
    assert result["usage_stats_all"] >= 2

    stats = jobs_conn.execute(
        "SELECT * FROM insight.scope_item_usage_stats WHERE si_id = 'SI-DC-037' AND window_days = 0"
    ).fetchone()
    assert stats["estimates_using"] == 3 and stats["distinct_owners"] == 2
    assert stats["override_rate"] == 1
    assert stats["hours_drift_flag"] is True  # three overrides, all upward
    trend = jobs_conn.execute(
        "SELECT evidence FROM insight.pattern_change WHERE si_id = 'SI-DC-037' AND change_type = 'OVERRIDE_TREND' AND status = 'OPEN'"
    ).fetchone()
    assert trend and trend["evidence"]["up"] == 3  # flagged for the Steward with evidence

    pair = jobs_conn.execute(
        "SELECT revisions_together, lift FROM insight.scope_item_cooccurrence WHERE si_id_a = 'SI-DC-037' AND si_id_b = 'SI-DC-038' AND window_days = 0"
    ).fetchone()
    assert pair["revisions_together"] == 3 and float(pair["lift"]) == pytest.approx(1.0)


def test_gsim_hours_change_produces_a_pattern_record(jobs_conn):
    _seed_estimates(jobs_conn)
    jobs_conn.execute("UPDATE gsim.scope_item SET level_2_hours = 20 WHERE si_id = 'SI-DC-037'")
    jobs_conn.execute("SET ROLE estimator_sync")
    insight_stats.run_insight_stats(jobs_conn)
    change = jobs_conn.execute(
        "SELECT evidence FROM insight.pattern_change WHERE si_id = 'SI-DC-037' AND change_type = 'GSIM_HOURS_CHANGED' AND status = 'OPEN'"
    ).fetchone()
    assert change is not None  # TRD-INT-053
    assert change["evidence"]["current_hours"][1] == "20.00"
    # re-running does not duplicate the open record
    insight_stats.run_insight_stats(jobs_conn)
    count = jobs_conn.execute(
        "SELECT count(*) AS n FROM insight.pattern_change WHERE si_id = 'SI-DC-037' AND change_type = 'GSIM_HOURS_CHANGED'"
    ).fetchone()["n"]
    assert count == 1


def test_dataset_snapshot_registers_a_checksummed_extract(jobs_conn, tmp_path, monkeypatch):
    monkeypatch.setenv("ESTIMATOR_STORAGE_DIR", str(tmp_path))
    _seed_estimates(jobs_conn)
    jobs_conn.execute("SET ROLE estimator_sync")

    with pytest.raises(RuntimeError, match="only Production forms the dataset"):
        dataset_snapshot.run_dataset_snapshot(jobs_conn, "test")  # TRD-INT-014

    result = dataset_snapshot.run_dataset_snapshot(jobs_conn, "test", allow_nonprod=True)
    assert result["rows"] == 6
    payload = Path(result["storage_uri"].removeprefix("file://")).read_bytes()
    assert hashlib.sha256(payload).hexdigest() == result["checksum"]  # TRD-INT-052
    assert b"ia@zennify.com" not in payload  # pseudonymised (TRD-INT-040)
    assert b"consistently underestimated" not in payload  # free-text reasons stay out
    assert b'"has_reason": true' in payload or b'"has_reason":true' in payload

    again = dataset_snapshot.run_dataset_snapshot(jobs_conn, "test", allow_nonprod=True)
    assert again["checksum"] == result["checksum"]  # same data, same checksum

    register = jobs_conn.execute(
        "SELECT row_count, pseudonymised, capability_release_id FROM insight.dataset_snapshot ORDER BY snapshot_id DESC LIMIT 1"
    ).fetchone()
    assert register == {"row_count": 6, "pseudonymised": True, "capability_release_id": 1}
