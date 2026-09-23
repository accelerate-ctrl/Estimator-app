"""Flow F13 — catalogue release synchronisation.

The job runs on its own connection under the synchronisation role; these tests
drive it inside one rolled-back transaction with staged content parsed once
from the real files and tampered per test, so the apply/stale logic is
exercised without inventing source data or mutating the seeded database.
"""
import copy
from pathlib import Path

import psycopg
import pytest
from psycopg.rows import dict_row

from app import config
from app.jobs import catalogue_staging, sync_catalogue

SOURCES = Path(__file__).resolve().parent.parent.parent / "handoff" / "sources"
IDRES_L2 = "P4C1.4.2"
IDRES_L3 = "L3-SF-DATA-CLOUD"


@pytest.fixture(scope="module")
def staged_base():
    return catalogue_staging.stage(SOURCES)


@pytest.fixture
def sync_conn():
    con = psycopg.connect(config.conninfo(), row_factory=dict_row)
    con.execute("SET ROLE estimator_sync")
    try:
        yield con
    finally:
        con.rollback()
        con.close()


def _release_count(conn):
    return conn.execute("SELECT count(*) AS n FROM capref.capability_release").fetchone()["n"]


def test_same_files_produce_zero_changes(sync_conn, staged_base):
    for attempt in (1, 2):  # re-running the job on the same files stays a no-op
        result = sync_catalogue.run_capability_sync(
            sync_conn, "test", SOURCES, staged=copy.deepcopy(staged_base))
        assert result["status"] == "APPLIED" and result["unchanged"] is True
        assert _release_count(sync_conn) == 1
    runs = sync_conn.execute(
        "SELECT status FROM capref.capability_sync_run ORDER BY sync_run_id").fetchall()
    assert [r["status"] for r in runs] == ["APPLIED", "APPLIED"]  # every run recorded


def test_new_release_applies_whole_carries_bridges_and_marks_stale(sync_conn, staged_base):
    conn = sync_conn
    # simulate the reviewed state (platform bridges first, then group rows)
    conn.execute("UPDATE mapping.platform_l3_link SET mapping_status='APPROVED', reviewed_by='rev', reviewed_at=now()")
    conn.execute("UPDATE mapping.group_l4_link SET mapping_status='APPROVED', reviewed_by='rev', reviewed_at=now()")
    # a saved estimate line that must not move
    conn.execute("RESET ROLE")
    conn.execute("INSERT INTO auth.app_user VALUES ('sync-t@zennify.com','sync-t@zennify.com','T')")
    conn.execute("INSERT INTO estimate.estimate (estimate_id, estimate_name, owner_user_id) VALUES ('00000000-0000-0000-0000-0000000000aa','sync test','sync-t@zennify.com')")
    conn.execute("INSERT INTO estimate.estimate_revision (revision_id, estimate_id, revision_no, capability_release_id, created_by) VALUES ('00000000-0000-0000-0000-0000000000ab','00000000-0000-0000-0000-0000000000aa',1,1,'sync-t@zennify.com')")
    conn.execute("""
        INSERT INTO estimate.estimate_line (revision_id, line_no, line_kind, si_id, snap_platform, snap_group,
          snap_template_name, snap_role, snap_level_1_hours, snap_level_2_hours, snap_level_3_hours, selected_complexity, quantity)
        SELECT '00000000-0000-0000-0000-0000000000ab', 1, 'GSIM', si_id, platform_name, group_name, template_name,
               role_name, level_1_hours, level_2_hours, level_3_hours, 2, 3
          FROM gsim.scope_item WHERE si_id = 'SI-DC-037'
    """)
    conn.execute("SET ROLE estimator_sync")

    staged = copy.deepcopy(staged_base)
    # v7.2: the Identity Resolution witness feature is gone and the L2 is renamed
    removed_l4 = {row[0] for row in staged.l4 if row[1] == IDRES_L2 and row[2] == IDRES_L3}
    staged.l4 = [row for row in staged.l4 if row[0] not in removed_l4]
    staged.l2 = [(r[0], "Renamed Identity Sub-capability", *r[2:]) if r[0] == IDRES_L2 else r for r in staged.l2]
    staged.files = {name: "resynthesised-" + sha for name, sha in staged.files.items()}

    result = sync_catalogue.run_capability_sync(conn, "test", SOURCES, staged=staged, release_label="v7.2")
    assert result["status"] == "APPLIED"
    new_rel = result["release_id"]

    current = conn.execute("SELECT release_id, release_label FROM capref.capability_release WHERE is_current").fetchone()
    assert current == {"release_id": new_rel, "release_label": "v7.2"}
    assert _release_count(conn) == 2  # the old release is retained

    impact = result["impact"]
    assert any(r["sub_cap_id"] == IDRES_L2 for r in impact["l2"]["renamed"])  # PRD-AC-010: rename reported
    assert impact["l4"]["removed"]["count"] == len(removed_l4)

    # the Identity Resolution group rows lost their target: STALE on the old release, not carried
    stale = conn.execute(
        "SELECT mapping_status FROM mapping.group_l4_link WHERE platform_name='Data Cloud' AND group_name='Identity Resolution' AND release_id = 1"
    ).fetchall()
    assert stale and all(r["mapping_status"] == "STALE" for r in stale)
    assert conn.execute(
        "SELECT 1 FROM mapping.group_l4_link WHERE group_name='Identity Resolution' AND release_id = %s", (new_rel,)
    ).fetchone() is None
    assert conn.execute(
        "SELECT 1 FROM dq.v_pending_review WHERE kind='GROUP_L4' AND subject='Data Cloud / Identity Resolution' AND mapping_status='STALE'"
    ).fetchone()  # back in the reviewer's queue

    # reviewed rows whose targets survive are carried with their decision
    carried = conn.execute(
        "SELECT mapping_status, origin, reviewed_by FROM mapping.platform_l3_link WHERE platform_name='Data Cloud' AND l3_id=%s AND release_id=%s",
        (IDRES_L3, new_rel),
    ).fetchone()
    assert carried == {"mapping_status": "APPROVED", "origin": "SYNC", "reviewed_by": "rev"}
    assert result["impact"]["bridges"]["group"]["carried"] > 0

    # a carried row's old-release copy is retired, so the queue holds one
    # actionable copy per row (STALE rows remain for re-review)
    old_copy = conn.execute(
        "SELECT mapping_status FROM mapping.platform_l3_link WHERE platform_name='Data Cloud' AND l3_id=%s AND release_id=1",
        (IDRES_L3,),
    ).fetchone()
    assert old_copy == {"mapping_status": "RETIRED"}
    assert conn.execute(
        "SELECT count(*) AS n FROM dq.v_pending_review WHERE kind='PLATFORM_L3'"
    ).fetchone()["n"] == 0  # everything was approved and carried; nothing doubles

    # estimates do not move: the snapshot is untouched and the revision keeps release 1
    line = conn.execute(
        "SELECT snap_level_2_hours, snap_template_name FROM estimate.estimate_line WHERE revision_id='00000000-0000-0000-0000-0000000000ab'"
    ).fetchone()
    assert line["snap_level_2_hours"] == 16
    rev = conn.execute(
        "SELECT capability_release_id FROM estimate.estimate_revision WHERE revision_id='00000000-0000-0000-0000-0000000000ab'"
    ).fetchone()
    assert rev["capability_release_id"] == 1

    # under the new current release the item has no linkage until re-review
    trace = conn.execute("SELECT sub_cap_ids, release_id FROM mapping.v_scope_item_trace WHERE si_id='SI-DC-037'").fetchone()
    assert trace["release_id"] == new_rel and trace["sub_cap_ids"] is None


def test_validation_failure_applies_nothing(sync_conn, staged_base):
    staged = copy.deepcopy(staged_base)
    first = staged.l2[0]
    staged.l2[0] = (*first[:7], None, *first[8:])  # blank cached status cell
    staged.files = {name: "tampered-" + sha for name, sha in staged.files.items()}
    result = sync_catalogue.run_capability_sync(sync_conn, "test", SOURCES, staged=staged, release_label="v7.9")
    assert result["status"] == "FAILED"
    assert _release_count(sync_conn) == 1  # nothing applied
    issue = sync_conn.execute(
        "SELECT severity, entity FROM capref.capability_sync_issue WHERE sync_run_id = %s AND severity='ERROR' LIMIT 1",
        (result["sync_run_id"],),
    ).fetchone()
    assert issue == {"severity": "ERROR", "entity": "missing cached status"}


def test_changed_content_with_unchanged_label_is_refused(sync_conn, staged_base):
    staged = copy.deepcopy(staged_base)
    staged.l2 = [(r[0], "Silently different", *r[2:]) if r[0] == IDRES_L2 else r for r in staged.l2]
    staged.files = {name: "drifted-" + sha for name, sha in staged.files.items()}
    result = sync_catalogue.run_capability_sync(sync_conn, "test", SOURCES, staged=staged)  # label stays v7.1
    assert result["status"] == "FAILED"
    assert "label" in result["error"]
    assert _release_count(sync_conn) == 1


def test_offering_sync_reports_drift_without_applying(sync_conn, staged_base):
    result = sync_catalogue.run_offering_sync(sync_conn, "test", SOURCES)
    assert result["status"] == "APPLIED"
    assert result["report"]["offerings"]["added"]["count"] == 0
    drift = [i for i in result["report"]["issues"] if i[1] == "offering drift"]
    assert drift  # the Pillar 3 / Pillar 4 editions differ from canonical P1 and are reported
    assert _release_count(sync_conn) == 1


def test_a_release_does_not_revoke_reviewed_decisions(sync_conn, staged_base):
    """Three release-scoped reviewed tables were neither carried nor staled.

    A release therefore revoked a steward's APPROVED commercial offering
    exception without telling anyone (the item's offerings silently changed and
    offering_exceptions_pending stayed 0), wiped the Group confirmations behind
    the Overview's groups_confirmed, and stranded a candidate's own L4 binding
    at a dead release — after which publication wrote linkage at that dead
    release, nothing reached the review queue, and the item quietly inherited
    the whole Group bridge instead of the narrowing that was proposed
    (PLAN.md §25).
    """
    conn = sync_conn
    old_rel = conn.execute("SELECT release_id FROM capref.capability_release WHERE is_current").fetchone()["release_id"]
    offering = conn.execute(
        "SELECT offering_id FROM offref.productised_offering WHERE release_id = %s ORDER BY offering_id LIMIT 1",
        (old_rel,)).fetchone()["offering_id"]

    conn.execute("RESET ROLE")
    conn.execute(
        """INSERT INTO mapping.scope_item_offering_exception
             (si_id, release_id, offering_id, exception_type, rationale, mapping_status, proposed_by, reviewed_by, reviewed_at)
           VALUES ('SI-DC-037', %s, %s, 'EXCLUDE', 'sold separately', 'APPROVED', 'rev', 'rev', now())""",
        (old_rel, offering))
    conn.execute(
        """INSERT INTO mapping.group_review (platform_name, group_name, release_id, verdict, reviewed_by)
           SELECT platform_name, group_name, %s, 'CONFIRMED', 'rev'
             FROM gsim.scope_item WHERE si_id = 'SI-DC-037'""", (old_rel,))
    candidate_id = conn.execute(
        """INSERT INTO govern.scope_item_candidate
             (platform_name, group_name, template_name, description, role_name,
              level_1_hours, level_2_hours, level_3_hours, status, created_by)
           VALUES ('Data Cloud', 'Data Cloud Setup', 'Carried Binding Widget', 'a candidate whose narrowing must survive',
                   'Consultant', 1, 2, 3, 'SUBMITTED', 'rev')
           RETURNING candidate_id""").fetchone()["candidate_id"]
    surviving_l4 = conn.execute(
        "SELECT l4_key FROM capref.l4_feature WHERE release_id = %s ORDER BY l4_key LIMIT 1", (old_rel,)
    ).fetchone()["l4_key"]
    conn.execute("INSERT INTO govern.candidate_l4_binding (candidate_id, release_id, l4_key) VALUES (%s, %s, %s)",
                 (candidate_id, old_rel, surviving_l4))
    conn.execute("SET ROLE estimator_sync")

    staged = copy.deepcopy(staged_base)
    staged.files = {name: "resynthesised-" + sha for name, sha in staged.files.items()}
    result = sync_catalogue.run_capability_sync(conn, "test", SOURCES, staged=staged, release_label="v7.3")
    assert result["status"] == "APPLIED"
    new_rel = result["release_id"]

    exception = conn.execute(
        """SELECT mapping_status FROM mapping.scope_item_offering_exception
            WHERE si_id = 'SI-DC-037' AND release_id = %s AND offering_id = %s""", (new_rel, offering)).fetchone()
    assert exception is not None, "the steward's approved offering exception was abandoned at the old release"
    assert exception["mapping_status"] == "APPROVED", "the decision was carried but not the decision itself"

    confirmed = conn.execute(
        "SELECT count(*) AS n FROM mapping.group_review WHERE release_id = %s", (new_rel,)).fetchone()["n"]
    assert confirmed >= 1, "Group confirmations did not survive the release"

    binding = conn.execute(
        "SELECT release_id FROM govern.candidate_l4_binding WHERE candidate_id = %s", (candidate_id,)).fetchone()
    assert binding["release_id"] == new_rel, (
        "the candidate's narrowing was left at the dead release, so publishing it would write "
        "linkage nothing can review")

    assert result["impact"]["bridges"]["offering_exception"]["carried"] >= 1
    assert result["impact"]["bridges"]["group_review"]["carried"] >= 1
    assert result["impact"]["bridges"]["candidate_bindings"]["migrated"] >= 1


def test_a_release_does_not_strand_an_undecidable_offering_exception(sync_conn, staged_base):
    """A PROPOSED exception, which the earlier test could not see.

    Carrying the row forward without retiring the old one left TWO pending rows
    where there had been one — and v_console_overview.offering_exceptions_pending
    counts across all releases while offering_review.decide_exception only
    decides rows at the current release, so the old one was permanently pending
    and permanently undecidable. Every release added another (PLAN.md §25.6).
    """
    conn = sync_conn
    old_rel = conn.execute("SELECT release_id FROM capref.capability_release WHERE is_current").fetchone()["release_id"]
    offering = conn.execute(
        "SELECT offering_id FROM offref.productised_offering WHERE release_id = %s ORDER BY offering_id LIMIT 1",
        (old_rel,)).fetchone()["offering_id"]

    conn.execute("RESET ROLE")
    conn.execute(
        """INSERT INTO mapping.scope_item_offering_exception
             (si_id, release_id, offering_id, exception_type, rationale, mapping_status, proposed_by)
           VALUES ('SI-DC-037', %s, %s, 'EXCLUDE', 'not yet decided', 'PROPOSED', 'rev')""",
        (old_rel, offering))
    conn.execute("SET ROLE estimator_sync")
    before = conn.execute(
        "SELECT offering_exceptions_pending AS n FROM mapping.v_console_overview").fetchone()["n"]

    staged = copy.deepcopy(staged_base)
    staged.files = {name: "resynthesised-" + sha for name, sha in staged.files.items()}
    result = sync_catalogue.run_capability_sync(conn, "test", SOURCES, staged=staged, release_label="v7.4")
    assert result["status"] == "APPLIED"
    new_rel = result["release_id"]

    after = conn.execute(
        "SELECT offering_exceptions_pending AS n FROM mapping.v_console_overview").fetchone()["n"]
    assert after == before, (
        f"the queue grew from {before} to {after}: the old-release row is still pending and "
        "nothing at the current release can decide it")

    rows = conn.execute(
        """SELECT release_id, mapping_status FROM mapping.scope_item_offering_exception
            WHERE si_id = 'SI-DC-037' AND offering_id = %s ORDER BY release_id""", (offering,)).fetchall()
    by_release = {r["release_id"]: r["mapping_status"] for r in rows}
    assert by_release[new_rel] == "PROPOSED", "the decision to make was not carried forward"
    assert by_release[old_rel] == "RETIRED", "the old-release row was left asking for a decision"
