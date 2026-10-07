"""AC-C02..AC-C05 — editing a published Scope Item, and how far it reaches (PLAN.md §31.4, migration 0018)."""
import pytest

from conftest import TESTER, grant, make_estimate

ADMIN = {"X-Dev-User": "editor@zennify.com"}
SI = "SI-DC-037"


@pytest.fixture
def admin(conn):
    grant(conn, ADMIN["X-Dev-User"], "ADMIN")
    grant(conn, TESTER["X-Dev-User"])
    return ADMIN


def item(conn, si=SI):
    return conn.execute("SELECT * FROM gsim.scope_item WHERE si_id = %s", (si,)).fetchone()


def pointing(conn, editable: bool, si=SI) -> int:
    """Lines already pointing at the item in this database (other suites and
    the acceptance run leave some behind), so every count below is relative."""
    op = "IN" if editable else "NOT IN"
    return conn.execute(
        f"""SELECT count(*) AS n FROM estimate.estimate_line l JOIN estimate.estimate_revision r ON r.revision_id = l.revision_id
             WHERE l.si_id = %s AND r.status {op} ('DRAFT','CALCULATED')""", (si,)).fetchone()["n"]  # noqa: S608


def revisions_pointing(conn, si=SI) -> int:
    return conn.execute(
        """SELECT count(DISTINCT l.revision_id) AS n FROM estimate.estimate_line l JOIN estimate.estimate_revision r ON r.revision_id = l.revision_id
            WHERE l.si_id = %s AND r.status IN ('DRAFT','CALCULATED')""", (si,)).fetchone()["n"]


def test_ac_c02_an_edit_changes_the_row_moves_the_hash_and_is_recorded(client, conn, admin):
    before = item(conn)
    base_editable, base_frozen = pointing(conn, True), pointing(conn, False)
    r = client.put(f"/api/admin/scope-items/{SI}/fields", headers=admin, json={
        "description": "Identity resolution ruleset — re-based wording.", "level_2_hours": 20,
        "reason": "the business re-based the medium tier"})
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["changed_fields"] == ["description", "level_2_hours"]
    assert out["before"]["level_2_hours"] == str(before["level_2_hours"]) and out["after"]["level_2_hours"] == "20"
    after = item(conn)
    assert after["description"].startswith("Identity resolution ruleset") and float(after["level_2_hours"]) == 20
    assert after["source_row_hash"] != before["source_row_hash"] and after["updated_at"] > before["updated_at"]
    assert after["source_snapshot_id"] == before["source_snapshot_id"]        # lineage to the load is kept
    # the hash is the one publication would compute for this row
    recomputed = conn.execute(
        """SELECT encode(sha256(convert_to(concat_ws('|', si_id, platform_name, group_name, template_name, description, assumptions,
                  estimating_factor, role_name, level_1_hours, level_2_hours, level_3_hours, scoping_guidance, scoping_questions), 'UTF8')), 'hex') AS h
             FROM gsim.scope_item WHERE si_id = %s""", (SI,)).fetchone()["h"]
    assert after["source_row_hash"] == recomputed
    edit = conn.execute("SELECT * FROM govern.scope_item_edit WHERE si_id = %s", (SI,)).fetchone()
    assert edit["changed_fields"] == ["description", "level_2_hours"] and edit["reason"] == "the business re-based the medium tier"
    assert edit["before"]["level_2_hours"] == str(before["level_2_hours"]) and edit["after"]["description"].startswith("Identity")
    assert edit["edited_by"] == ADMIN["X-Dev-User"] and edit["lines_refreshed"] == base_editable and edit["lines_frozen_kept"] == base_frozen
    audit = conn.execute("SELECT detail FROM audit.audit_event WHERE action = 'EDIT_SCOPE_ITEM_FIELDS' AND entity_id = %s", (SI,)).fetchone()["detail"]
    assert audit["changed_fields"] == ["description", "level_2_hours"] and audit["edit_id"] == edit["edit_id"]
    # the detail carries the history
    detail = client.get(f"/api/admin/scope-items/{SI}", headers=admin).json()
    assert detail["edits"][0]["edit_id"] == edit["edit_id"] and float(detail["scope_item"]["level_2_hours"]) == 20
    # a blank stays blank: emptying Assumptions stores NULL (set one first, so there is something to empty)
    assert client.put(f"/api/admin/scope-items/{SI}/fields", headers=admin, json={"assumptions": "temporary assumption", "reason": "stated"}).status_code == 200
    r = client.put(f"/api/admin/scope-items/{SI}/fields", headers=admin, json={"assumptions": "   ", "reason": "the assumption no longer applies"})
    assert r.status_code == 200 and item(conn)["assumptions"] is None and r.json()["after"]["assumptions"] is None


def test_ac_c03_what_is_refused(client, conn, admin, writer):
    put = lambda body, headers=admin: client.put(f"/api/admin/scope-items/{SI}/fields", headers=headers, json=body)
    assert put({"description": "x"}).status_code == 422                                           # no reason
    assert put({"description": "x", "reason": "   "}).status_code == 422                          # a blank reason says nothing
    r = put({"platform_name": "Data Cloud", "reason": "move it"})
    assert r.status_code == 422 and r.json()["detail"]["code"] == "FIELD_NOT_EDITABLE" and "Group move" in r.json()["detail"]["rule"]
    r = put({"group_name": "Other", "reason": "move it"})
    assert r.status_code == 422 and r.json()["detail"]["code"] == "FIELD_NOT_EDITABLE"
    r = put({"level_1_hours": 50, "reason": "oops"})
    assert r.status_code == 422 and r.json()["detail"]["code"] == "HOURS_NOT_MONOTONIC"
    other = conn.execute("SELECT template_name FROM gsim.scope_item WHERE platform_name = 'Data Cloud' AND group_name = (SELECT group_name FROM gsim.scope_item WHERE si_id = %s) AND si_id <> %s LIMIT 1", (SI, SI)).fetchone()["template_name"]
    r = put({"template_name": other, "reason": "rename"})
    assert r.status_code == 409 and r.json()["detail"]["code"] == "NATURAL_KEY_TAKEN"
    r = put({"description": "", "reason": "clear it"})
    assert r.status_code == 422 and r.json()["detail"]["code"] == "FIELD_REQUIRED"
    r = put({"role_name": "Wizard", "reason": "x"})
    assert r.status_code == 422 and r.json()["detail"]["code"] == "UNKNOWN_ROLE"
    r = put({"description": item(conn)["description"], "reason": "same words"})
    assert r.status_code == 422 and r.json()["detail"]["code"] == "NO_CHANGE"
    assert put({"description": "y", "reason": "x"}, headers=TESTER).status_code == 403            # an Estimator
    assert item(conn)["source_row_hash"] == conn.execute("SELECT source_row_hash FROM gsim.scope_item WHERE si_id = %s", (SI,)).fetchone()["source_row_hash"]
    assert conn.execute("SELECT count(*) AS n FROM govern.scope_item_edit").fetchone()["n"] == 0


def _four_revisions(client, conn):
    """The item in a DRAFT, a CALCULATED, a SUBMITTED and a SUPERSEDED revision."""
    revs = {}
    est_d, rev_d = make_estimate(client, name="draft deal")
    client.post(f"/api/revisions/{rev_d}/lines", headers=TESTER, json={"si_id": SI, "quantity": 2, "selected_complexity": 3})
    revs["DRAFT"] = rev_d
    est_c, rev_c = make_estimate(client, name="calculated deal")
    line_c = client.post(f"/api/revisions/{rev_c}/lines", headers=TESTER, json={"si_id": SI}).json()
    client.patch(f"/api/lines/{line_c['line_id']}", headers=TESTER, json={"adjusted_hours": 99, "adjustment_reason": "deal-specific", "deal_assumptions": "kept"})
    client.post(f"/api/revisions/{rev_c}/calculate", headers=TESTER)
    revs["CALCULATED"] = rev_c
    est_s, rev_s = make_estimate(client, name="submitted deal")
    client.post(f"/api/revisions/{rev_s}/lines", headers=TESTER, json={"si_id": SI})
    client.post(f"/api/revisions/{rev_s}/calculate", headers=TESTER)
    conn.execute("UPDATE estimate.estimate_revision SET status = 'SUBMITTED', submitted_at = now() WHERE revision_id = %s", (rev_s,))
    revs["SUBMITTED"] = rev_s
    est_x, rev_x = make_estimate(client, name="superseded deal")
    client.post(f"/api/revisions/{rev_x}/lines", headers=TESTER, json={"si_id": SI})
    client.post(f"/api/revisions/{rev_x}/calculate", headers=TESTER)
    # everything above happens in one transaction, so every revision carries
    # the same created_at; in life a frozen revision is older than the one
    # being built, and the nightly's "most recent line" reads created_at. Done
    # BEFORE rev_x is superseded: 0022 refuses any later change to a superseded row.
    conn.execute("UPDATE estimate.estimate_revision SET created_at = created_at - interval '1 hour' WHERE revision_id = ANY(%s)",
                 ([rev_s, rev_x],))
    rev_x2 = client.post(f"/api/estimates/{est_x}/revisions", headers=TESTER, json={}).json()["revision_id"]
    revs["SUPERSEDED"] = rev_x
    revs["DRAFT_COPY"] = rev_x2
    return revs


def _lines(conn, rev):
    return conn.execute("SELECT * FROM estimate.estimate_line WHERE revision_id = %s ORDER BY line_no", (rev,)).fetchall()


def test_ac_c04_the_refresh_reaches_editable_lines_and_no_frozen_one(client, conn, admin, writer, approved):
    base_editable, base_frozen, base_revs = pointing(conn, True), pointing(conn, False), revisions_pointing(conn)
    revs = _four_revisions(client, conn)
    frozen_before = {k: _lines(conn, revs[k]) for k in ("SUBMITTED", "SUPERSEDED")}
    hashes_before = {k: conn.execute("SELECT input_hash FROM estimate.calculation_run WHERE revision_id = %s ORDER BY run_at DESC LIMIT 1", (revs[k],)).fetchone()["input_hash"]
                     for k in ("SUBMITTED", "SUPERSEDED", "CALCULATED")}
    calc_line_before = _lines(conn, revs["CALCULATED"])[0]
    high = float(item(conn)["level_3_hours"]) + 7            # a figure that differs whatever the master holds
    r = client.put(f"/api/admin/scope-items/{SI}/fields", headers=admin, json={
        "description": "Re-worded for the refresh test.", "level_3_hours": high, "scoping_guidance": "Confirm the match rules first.",
        "reason": "re-based high tier and clearer guidance"})
    assert r.status_code == 200, r.text
    out = r.json()
    # DRAFT, CALCULATED and the SUPERSEDED estimate's live copy: 3 lines in 3 editable revisions; SUBMITTED and SUPERSEDED kept
    assert (out["lines_refreshed"], out["revisions_refreshed"], out["lines_frozen_kept"]) == (base_editable + 3, base_revs + 3, base_frozen + 2)
    assert out["message"] == (f"{base_editable + 3} lines in {base_revs + 3} editable revisions refreshed; "
                              f"{base_frozen + 2} lines in frozen revisions keep their snapshot.")
    new_hash = item(conn)["source_row_hash"]
    for k in ("DRAFT", "CALCULATED", "DRAFT_COPY"):
        (ln,) = _lines(conn, revs[k])
        assert ln["snap_description"] == "Re-worded for the refresh test." and float(ln["snap_level_3_hours"]) == high
        assert ln["snap_scoping_guidance"] == "Confirm the match rules first." and ln["snap_source_row_hash"] == new_hash
    # the builder's own values are untouched
    calc_line = _lines(conn, revs["CALCULATED"])[0]
    for k in ("selected_complexity", "quantity", "adjusted_hours", "adjustment_reason", "deal_assumptions", "story_name"):
        assert calc_line[k] == calc_line_before[k], k
    assert float(calc_line["adjusted_hours"]) == 99
    draft_line = _lines(conn, revs["DRAFT"])[0]
    assert draft_line["selected_complexity"] == 3 and float(draft_line["quantity"]) == 2
    # the frozen revisions are byte-identical, hashes included
    for k in ("SUBMITTED", "SUPERSEDED"):
        assert _lines(conn, revs[k]) == frozen_before[k], k
        assert conn.execute("SELECT input_hash FROM estimate.calculation_run WHERE revision_id = %s ORDER BY run_at DESC LIMIT 1", (revs[k],)).fetchone()["input_hash"] == hashes_before[k]
    # one event per refreshed line, and none for a frozen one
    events = conn.execute(
        "SELECT revision_id, line_id, before_value, after_value FROM insight.estimate_event WHERE event_type = 'LINE_REFRESHED_FROM_LIBRARY' AND si_id = %s", (SI,)).fetchall()
    touched = {str(e["revision_id"]) for e in events}
    assert len(events) == base_editable + 3 and {revs["DRAFT"], revs["CALCULATED"], revs["DRAFT_COPY"]} <= touched
    assert not ({revs["SUBMITTED"], revs["SUPERSEDED"]} & touched)
    ev = next(e for e in events if str(e["revision_id"]) == revs["DRAFT"])
    assert ev["after_value"]["edit_id"] == out["edit_id"] and float(ev["after_value"]["snap_level_3_hours"]) == high
    assert "snap_level_3_hours" in ev["before_value"] and float(ev["before_value"]["snap_level_3_hours"]) != high
    # the workspace says so, on the line and in the header
    payload = client.get(f"/api/revisions/{revs['CALCULATED']}", headers=TESTER).json()
    assert payload["lines_refreshed_from_library"] == 1
    lr = payload["lines"][0]["library_refresh"]
    assert lr["reason"] == "re-based high tier and clearer guidance" and lr["edit_id"] == out["edit_id"] and "snap_level_3_hours" in lr["fields"]
    assert client.get(f"/api/revisions/{revs['SUBMITTED']}", headers=TESTER).json()["lines"][0]["library_refresh"] is None
    # and the CALCULATED revision's run no longer describes its lines (AC-C06, the hours half)
    assert payload["calculation_stale"] is True


def test_ac_c05_without_the_refresh_the_master_moves_alone_and_the_nightly_notices(client, conn, admin, writer, approved):
    base_editable = pointing(conn, True)
    revs = _four_revisions(client, conn)
    before = {k: _lines(conn, revs[k]) for k in revs}
    r = client.put(f"/api/admin/scope-items/{SI}/fields", headers=admin, json={
        "level_3_hours": 44, "reason": "re-based, lines to follow by hand", "refresh_editable_lines": False})
    assert r.status_code == 200 and r.json()["lines_refreshed"] == 0 and r.json()["message"].startswith("no estimate line was refreshed")
    assert float(item(conn)["level_3_hours"]) == 44
    for k in revs:
        assert _lines(conn, revs[k]) == before[k], k
    assert conn.execute("SELECT count(*) AS n FROM insight.estimate_event WHERE event_type = 'LINE_REFRESHED_FROM_LIBRARY'").fetchone()["n"] == 0
    # the nightly's existing path notices the drift (GSIM_HOURS_CHANGED) ...
    from app.jobs import insight_stats

    def nightly_notices():
        conn.execute("SET ROLE estimator_sync")      # the nightly's role; back to the app role after
        try:
            insight_stats.detect_master_changes(conn)
        finally:
            conn.execute("SET ROLE estimator_app")
    nightly_notices()
    assert conn.execute("SELECT count(*) AS n FROM insight.pattern_change WHERE si_id = %s AND change_type = 'GSIM_HOURS_CHANGED' AND status = 'OPEN'", (SI,)).fetchone()["n"] == 1
    # ... and does not raise for an item whose lines were refreshed with it
    conn.execute("DELETE FROM insight.pattern_change WHERE si_id = %s", (SI,))
    r = client.put(f"/api/admin/scope-items/{SI}/fields", headers=admin, json={"level_3_hours": 48, "reason": "re-based again, lines refreshed"})
    assert r.status_code == 200 and r.json()["lines_refreshed"] == base_editable + 3
    nightly_notices()
    # the latest line snapshot (an editable one) now equals the master; a frozen line is not "the most recent"
    assert conn.execute("SELECT count(*) AS n FROM insight.pattern_change WHERE si_id = %s AND change_type = 'GSIM_HOURS_CHANGED' AND status = 'OPEN'", (SI,)).fetchone()["n"] == 0


def test_ac_c06_a_text_only_edit_leaves_the_run_current_and_an_hours_edit_recalculates_to_the_new_figure(client, conn, admin, writer, approved):
    _, rev = make_estimate(client, name="calc deal")
    client.post(f"/api/revisions/{rev}/lines", headers=TESTER, json={"si_id": SI, "quantity": 3, "selected_complexity": 2})
    run = client.post(f"/api/revisions/{rev}/calculate", headers=TESTER).json()
    medium = float(item(conn)["level_2_hours"])
    assert float(run["scope_hours"]) == medium * 3
    r = client.put(f"/api/admin/scope-items/{SI}/fields", headers=admin, json={"description": "Words only.", "reason": "wording"})
    assert r.status_code == 200 and r.json()["lines_refreshed"] >= 1
    assert client.get(f"/api/revisions/{rev}", headers=TESTER).json()["calculation_stale"] is False
    r = client.put(f"/api/admin/scope-items/{SI}/fields", headers=admin, json={"level_2_hours": medium + 4, "level_3_hours": max(medium + 4, float(item(conn)["level_3_hours"])), "reason": "re-based"})
    assert r.status_code == 200, r.text
    payload = client.get(f"/api/revisions/{rev}", headers=TESTER).json()
    assert payload["calculation_stale"] is True and float(payload["lines"][0]["current_hours"]) == (medium + 4) * 3
    run2 = client.post(f"/api/revisions/{rev}/calculate", headers=TESTER).json()
    assert float(run2["scope_hours"]) == (medium + 4) * 3
    assert client.get(f"/api/revisions/{rev}", headers=TESTER).json()["calculation_stale"] is False


def test_a_refresh_carries_the_whole_snapshot_and_each_line_s_event_says_what_moved(client, conn, admin, writer, approved):
    _, rev = make_estimate(client, name="two-step deal")
    client.post(f"/api/revisions/{rev}/lines", headers=TESTER, json={"si_id": SI})
    # edit A without the refresh: the master's description moves, the line keeps its text
    r = client.put(f"/api/admin/scope-items/{SI}/fields", headers=admin, json={"description": "Step A wording.", "reason": "A", "refresh_editable_lines": False})
    assert r.status_code == 200
    # edit B with the refresh, changing only an hour: the line must now hold the
    # WHOLE current snapshot — description included — and a hash that certifies it
    high = float(item(conn)["level_3_hours"]) + 3
    r = client.put(f"/api/admin/scope-items/{SI}/fields", headers=admin, json={"level_3_hours": high, "reason": "B"})
    assert r.status_code == 200 and r.json()["changed_fields"] == ["level_3_hours"]
    (ln,) = _lines(conn, rev)
    assert ln["snap_description"] == "Step A wording." and float(ln["snap_level_3_hours"]) == high
    assert ln["snap_source_row_hash"] == item(conn)["source_row_hash"]
    ev = conn.execute(
        "SELECT before_value, after_value FROM insight.estimate_event WHERE line_id = %s AND event_type = 'LINE_REFRESHED_FROM_LIBRARY' ORDER BY occurred_at DESC LIMIT 1",
        (ln["line_id"],)).fetchone()
    assert set(ev["before_value"]) == {"snap_description", "snap_level_3_hours"}     # what moved on THIS line
    assert ev["after_value"]["snap_description"] == "Step A wording."
    assert sorted(client.get(f"/api/revisions/{rev}", headers=TESTER).json()["lines"][0]["library_refresh"]["fields"]) == ["snap_description", "snap_level_3_hours"]


def test_hours_are_taken_at_the_column_s_precision(client, conn, admin):
    r = client.put(f"/api/admin/scope-items/{SI}/fields", headers=admin, json={"level_3_hours": 16.005, "reason": "precise"})
    assert r.status_code == 422
    r = client.put(f"/api/admin/scope-items/{SI}/fields", headers=admin, json={"level_3_hours": 1000000, "reason": "huge"})
    assert r.status_code == 422
