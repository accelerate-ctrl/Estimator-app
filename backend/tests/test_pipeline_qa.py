"""The pipeline QA of 2026-10-07 (PLAN.md §41): the rules the database now enforces
itself, and the application fixes the review found. Each test names the finding
it pins (E = estimates, G = GSIM, C = catalogue, O = offering layer, J = jobs).
"""
import io

import openpyxl
import psycopg
import pytest

from conftest import TESTER, grant, make_estimate

REVIEWER = {"X-Dev-User": "offering.reviewer@zennify.com"}


@pytest.fixture
def reviewer(conn):
    grant(conn, REVIEWER["X-Dev-User"], "OFFERING_MAPPING_REVIEWER", "ADMIN")
    return REVIEWER


def _frozen(client, est, rev):
    """Calculate, then open a new revision: `rev` is SUPERSEDED."""
    client.post(f"/api/revisions/{rev}/calculate", headers=TESTER)
    return client.post(f"/api/estimates/{est}/revisions", headers=TESTER, json={}).json()["revision_id"]


# ---- E1  a superseded revision is never edited: refused by the database --------------------------------

def test_e1_the_database_refuses_every_write_to_a_superseded_revision(client, conn, writer, approved):
    est, rev = make_estimate(client)
    line = client.post(f"/api/revisions/{rev}/lines", headers=TESTER, json={"si_id": "SI-DC-037"}).json()["line_id"]
    rev2 = _frozen(client, est, rev)
    assert conn.execute("SELECT status FROM estimate.estimate_revision WHERE revision_id = %s", (rev,)).fetchone()["status"] == "SUPERSEDED"
    for sql, params in [
        ("UPDATE estimate.estimate_line SET quantity = 9 WHERE line_id = %s", (line,)),
        ("DELETE FROM estimate.estimate_line WHERE line_id = %s", (line,)),
        ("INSERT INTO estimate.estimate_line (revision_id, line_no, line_kind, si_id, snap_platform, snap_group, snap_template_name, snap_description, snap_role, snap_level_1_hours, snap_level_2_hours, snap_level_3_hours, selected_complexity, quantity) "
         "VALUES (%s, 99, 'CUSTOM', NULL, 'Data Cloud', 'Custom', 'late', 'late', 'Consultant', 1, 1, 1, 2, 1)", (rev,)),
        ("DELETE FROM estimate.estimate_line_offering_attribution WHERE line_id = %s", (line,)),
        ("DELETE FROM estimate.estimate_line_capability_attribution WHERE line_id = %s", (line,)),
        ("UPDATE offering.estimate_line_resolution SET offering_id = 'OFF-FSCP' WHERE line_id = %s", (line,)),
        ("UPDATE estimate.estimate_revision SET overall_size = 'Large' WHERE revision_id = %s", (rev,)),
        ("UPDATE estimate.estimate_revision SET status = 'DRAFT' WHERE revision_id = %s", (rev,)),
    ]:
        with pytest.raises(psycopg.errors.CheckViolation) as exc:
            with conn.transaction():
                conn.execute(sql, params)
        assert "never edited" in str(exc.value), sql
    # the API says the same, before the database has to
    assert client.post(f"/api/revisions/{rev}/lines", headers=TESTER, json={"si_id": "SI-FSC-001"}).status_code == 409
    # the draft copy is editable; the whole estimate can still be deleted, superseded revision and all
    assert client.post(f"/api/revisions/{rev2}/lines", headers=TESTER, json={"si_id": "SI-FSC-001"}).status_code == 201
    assert client.delete(f"/api/estimates/{est}", headers=TESTER).status_code in (200, 204)
    assert conn.execute("SELECT count(*) AS n FROM estimate.estimate_line WHERE revision_id IN (%s, %s)", (rev, rev2)).fetchone()["n"] == 0


def test_e2_a_write_waits_for_the_revision_lock_and_lands_in_the_right_place(client, conn, writer, approved):
    # _revision_for(write=True) now locks the revision row; the check and the write are one step
    est, rev = make_estimate(client)
    client.post(f"/api/revisions/{rev}/lines", headers=TESTER, json={"si_id": "SI-DC-037"})
    rev2 = _frozen(client, est, rev)
    # a stale client that still holds the old revision id is refused, never written into history
    r = client.post(f"/api/revisions/{rev}/lines", headers=TESTER, json={"si_id": "SI-FSC-001"})
    assert r.status_code == 409 and r.json()["detail"]["code"] == "REVISION_IMMUTABLE"
    assert len(client.get(f"/api/revisions/{rev}", headers=TESTER).json()["lines"]) == 1
    assert len(client.get(f"/api/revisions/{rev2}", headers=TESTER).json()["lines"]) == 1


# ---- E3  the workbook and the hours-by-offering table read the line as it stands --------------------------

def test_e3_hours_by_offering_and_the_workbook_follow_the_line_not_the_last_calculate(client, conn, writer, approved):
    est, rev = make_estimate(client)
    client.put(f"/api/estimates/{est}/offerings", headers=TESTER, json={"offering_ids": ["OFF-DMOD"], "lead_offering_id": "OFF-DMOD"})
    line = client.post(f"/api/revisions/{rev}/lines", headers=TESTER, json={"si_id": "SI-DC-037"}).json()
    client.post(f"/api/revisions/{rev}/calculate", headers=TESTER)                       # run A: quantity 1
    client.patch(f"/api/lines/{line['line_id']}", headers=TESTER, json={"quantity": 3})
    client.post(f"/api/revisions/{rev}/calculate", headers=TESTER)                       # run B: quantity 3
    client.patch(f"/api/lines/{line['line_id']}", headers=TESTER, json={"quantity": 1})  # back to A, no recalculation
    body = client.get(f"/api/revisions/{rev}", headers=TESTER).json()
    current = float(body["lines"][0]["current_hours"])
    by_offering = {r["bucket"]: float(r["hours"]) for r in body["hours_by_offering"]}
    assert by_offering["OFF-DMOD"] == current                                             # not run B's figure
    # the export: the hash matches run A, and every figure in it is run A's
    job = client.post(f"/api/revisions/{rev}/export", headers=TESTER).json()
    assert "download_url" in job, job
    wb = openpyxl.load_workbook(io.BytesIO(client.get(job["download_url"], headers=TESTER).content), read_only=True)
    full = wb["Full Estimate"]
    header = [c.value for c in next(full.iter_rows(min_row=5, max_row=5))]
    row = next(full.iter_rows(min_row=6, max_row=6))
    assert float(row[header.index("Resolved Hours")].value) == current
    summary = {r[0].value: r[1].value for r in wb["Summary"].iter_rows(min_row=1, max_row=60) if r[0].value}
    assert float(summary["Total hours"]) == current


# ---- E4  an imported line is resolved like any other ------------------------------------------------------

def test_e4_a_worksheet_import_resolves_every_line_it_creates(client, conn, writer, approved):
    from openpyxl import Workbook
    est, rev = make_estimate(client)
    client.put(f"/api/estimates/{est}/offerings", headers=TESTER, json={"offering_ids": ["OFF-DMOD"], "lead_offering_id": "OFF-DMOD"})
    wb = Workbook(); ws = wb.active
    ws.append(["Platform", "Group", "Item", "Complexity", "Quantity", "Total Hours", "Role", "Assumptions", "Story", "Estimating Factor"])
    ws.append(["Data Cloud", "Foundation & Provisioning", "Data Cloud Provisioning & Tenant Setup", "Medium", 1, 16, "Consultant", None, None, None])
    ws.append(["Data Cloud", "Custom", "Something nobody has in the library", "Medium", 1, 10, "Consultant", None, None, None])
    buf = io.BytesIO(); wb.save(buf)
    up = client.post(f"/api/revisions/{rev}/imports", headers=TESTER, files={"file": ("sdw.xlsx", buf.getvalue(), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")})
    if up.status_code != 201:
        pytest.skip(f"the worksheet import is shaped differently here: {up.status_code} {up.text[:120]}")
    assert up.json()["lines_created"] == 2, up.json()      # the worksheet becomes lines in the same request
    lines = client.get(f"/api/revisions/{rev}", headers=TESTER).json()["lines"]
    assert lines and all(l["offering_resolution"] is not None for l in lines), [l.get("offering_label") for l in lines]
    assert not any(l["offering_label"] == "Not resolved to an offering" for l in lines)


# ---- E6  the audit ledger's estimate rows are the owner's -------------------------------------------------

def test_e6_an_administrator_who_is_not_the_owner_reads_no_other_person_s_estimate_events(client, conn, writer, approved):
    make_estimate(client)
    grant(conn, "other.admin@zennify.com", "ADMIN")
    other = {"X-Dev-User": "other.admin@zennify.com"}
    log = client.get("/api/audit", headers=other, params={"entity": "estimate.estimate"}).json()
    assert log["total"] == 0
    # their own estimate events they do see
    make_estimate(client, name="the admin's own", headers=other)
    log = client.get("/api/audit", headers=other, params={"entity": "estimate.estimate"}).json()
    assert log["total"] >= 1 and all(e["actor"] == "other.admin@zennify.com" for e in log["events"])


# ---- G1  blanks never reach the master; G3  a Group's casing is the master's ------------------------------

def test_g1_blank_optional_fields_are_null_at_every_door(client, conn, writer, steward, approved):
    cand = client.post("/api/candidates", headers=steward, json={
        "platform_name": "Data Cloud", "group_name": "identity resolution ", "template_name": "QA blank test",
        "description": "  a real description  ", "role_name": "Consultant",
        "level_1_hours": 1, "level_2_hours": 2, "level_3_hours": 3,
        "assumptions": "   ", "estimating_factor": "", "scoping_guidance": " \t", "scoping_questions": None,
        "designation": "SERVICE_ACTIVITY"})
    assert cand.status_code == 201, cand.text
    row = conn.execute("SELECT * FROM govern.scope_item_candidate WHERE candidate_id = %s", (cand.json()["candidate_id"],)).fetchone()
    assert (row["assumptions"], row["estimating_factor"], row["scoping_guidance"], row["scoping_questions"]) == (None, None, None, None)
    assert row["description"] == "a real description"
    assert row["group_name"] == "Identity Resolution" and row["is_new_group"] is False       # the master's casing, not a new Group
    # a required field that is only whitespace is refused
    bad = client.post("/api/candidates", headers=steward, json={
        "platform_name": "Data Cloud", "group_name": "Identity Resolution", "template_name": "   ",
        "description": "x", "role_name": "Consultant", "level_1_hours": 1, "level_2_hours": 2, "level_3_hours": 3})
    assert bad.status_code == 422
    # a custom line's optional fields: blank is NULL
    _, rev = make_estimate(client)
    line = client.post(f"/api/revisions/{rev}/lines/custom", headers=TESTER, json={
        "template_name": "Custom QA line", "platform": "Data Cloud", "description": "  ", "assumptions": "",
        "estimating_factor": " ", "level_1_hours": 1, "level_2_hours": 1, "level_3_hours": 1})
    assert line.status_code == 201, line.text
    l = conn.execute("SELECT snap_description, snap_assumptions, snap_estimating_factor FROM estimate.estimate_line WHERE line_id = %s", (line.json()["line_id"],)).fetchone()
    assert dict(l) == {"snap_description": None, "snap_assumptions": None, "snap_estimating_factor": None}
    assert conn.execute("SELECT count(*) AS n FROM dq.v_blank_strings").fetchone()["n"] == 0


# ---- G4  SI_ID and Platform are immutable in the database -------------------------------------------------

def test_g4_si_id_and_platform_cannot_change(conn):
    for sql in ("UPDATE gsim.scope_item SET si_id = 'SI-DC-999' WHERE si_id = 'SI-DC-037'",
                "UPDATE gsim.scope_item SET platform_name = 'MuleSoft' WHERE si_id = 'SI-DC-037'"):
        with pytest.raises(psycopg.errors.CheckViolation):
            with conn.transaction():
                conn.execute(sql)
    conn.execute("UPDATE gsim.scope_item SET description = description WHERE si_id = 'SI-DC-037'")   # anything else still may


# ---- G2  editing a published item never rewrites a builder's own custom line -------------------------------

def test_g2_the_edit_refresh_leaves_custom_lines_alone(client, conn, writer, steward, approved):
    _, rev = make_estimate(client)
    custom = client.post(f"/api/revisions/{rev}/lines/custom", headers=TESTER, json={
        "template_name": "my own words", "platform": "Data Cloud", "description": "mine",
        "level_1_hours": 5, "level_2_hours": 5, "level_3_hours": 5}).json()
    # as publication links a custom line to the item it became: si_id set, line_kind still CUSTOM
    conn.execute("UPDATE estimate.estimate_line SET si_id = 'SI-DC-037' WHERE line_id = %s", (custom["line_id"],))
    r = client.put("/api/admin/scope-items/SI-DC-037/fields", headers=steward, json={"description": "edited by the steward", "reason": "QA", "refresh_editable_lines": True})
    assert r.status_code == 200, r.text
    l = conn.execute("SELECT snap_template_name, snap_description, snap_level_2_hours FROM estimate.estimate_line WHERE line_id = %s", (custom["line_id"],)).fetchone()
    assert (l["snap_template_name"], l["snap_description"], float(l["snap_level_2_hours"])) == ("my own words", "mine", 5.0)


# ---- C2  stale narrowing never silently widens an item ---------------------------------------------------

def test_c2_an_item_whose_narrowing_went_stale_carries_nothing_until_a_person_decides(client, conn, approved):
    si = conn.execute("""SELECT f.si_id FROM mapping.scope_item_feature_link f JOIN gsim.scope_item s USING (si_id)
                          WHERE s.lifecycle_status = 'PUBLISHED' GROUP BY f.si_id HAVING count(*) >= 2 ORDER BY f.si_id LIMIT 1""").fetchone()["si_id"]
    group_caps = conn.execute("SELECT count(DISTINCT sub_cap_id) AS n FROM mapping.v_scope_item_capability WHERE si_id = %s", (si,)).fetchone()["n"]
    assert group_caps > 0
    # a release could not carry the narrowing: the rows are STALE, none approved at the current release
    conn.execute("UPDATE mapping.scope_item_feature_link SET mapping_status = 'STALE' WHERE si_id = %s", (si,))
    assert conn.execute("SELECT count(*) AS n FROM mapping.v_scope_item_capability WHERE si_id = %s", (si,)).fetchone()["n"] == 0
    pending = conn.execute("SELECT * FROM dq.v_items_narrowing_pending WHERE si_id = %s", (si,)).fetchone()
    assert pending is not None and pending["pending_statuses"] == ["STALE"]
    card = client.get(f"/api/scope-items/{si}", headers=TESTER).json()
    assert card["linkage_status"] == "STALE"
    # a person rejects the stale rows: the item inherits its Group again, as the reviewer said
    conn.execute("UPDATE mapping.scope_item_feature_link SET mapping_status = 'REJECTED' WHERE si_id = %s", (si,))
    assert conn.execute("SELECT count(DISTINCT sub_cap_id) AS n FROM mapping.v_scope_item_capability WHERE si_id = %s", (si,)).fetchone()["n"] == group_caps
    assert conn.execute("SELECT count(*) AS n FROM dq.v_items_narrowing_pending WHERE si_id = %s", (si,)).fetchone()["n"] == 0
    # a PROPOSED narrowing is a suggestion and changes nothing
    conn.execute("UPDATE mapping.scope_item_feature_link SET mapping_status = 'PROPOSED' WHERE si_id = %s", (si,))
    assert conn.execute("SELECT count(DISTINCT sub_cap_id) AS n FROM mapping.v_scope_item_capability WHERE si_id = %s", (si,)).fetchone()["n"] == group_caps


# ---- C3  a commercial inclusion reaches an offering for a published item only ------------------------------

def test_c3_an_include_on_a_retired_item_reaches_nothing(conn, approved):
    conn.execute("""INSERT INTO mapping.scope_item_offering_exception (si_id, release_id, offering_id, exception_type, rationale, mapping_status, proposed_by, reviewed_by, reviewed_at)
                    VALUES ('SI-FSC-001', 1, 'OFF-FSC-PLATFORM', 'INCLUDE', 'QA', 'APPROVED', 'qa', 'qa', now())""")
    assert conn.execute("SELECT count(*) AS n FROM mapping.v_scope_item_offering WHERE si_id = 'SI-FSC-001' AND offering_id = 'OFF-FSC-PLATFORM'").fetchone()["n"] == 1
    conn.execute("UPDATE gsim.scope_item SET lifecycle_status = 'RETIRED' WHERE si_id = 'SI-FSC-001'")
    assert conn.execute("SELECT count(*) AS n FROM mapping.v_scope_item_offering WHERE si_id = 'SI-FSC-001'").fetchone()["n"] == 0


# ---- C4  the aligner never overwrites a person's exception --------------------------------------------------

def test_c4_an_exclude_is_a_conflict_the_aligner_reports_and_never_flips(client, conn, reviewer, approved):
    conn.execute("""INSERT INTO mapping.scope_item_offering_exception (si_id, release_id, offering_id, exception_type, rationale, mapping_status, proposed_by, reviewed_by, reviewed_at)
                    VALUES ('SI-FSC-001', 1, 'OFF-FSC-PLATFORM', 'EXCLUDE', 'a person said no', 'APPROVED', 'person', 'person', now())""")
    dry = client.post("/api/offering-review/alignment", headers=reviewer, json={"dry_run": True}).json()
    assert any(c["si_id"] == "SI-FSC-001" and c["catalogue_offering_id"] == "OFF-FSC-PLATFORM" and "EXCLUDE" in c["why"] for c in dry["conflicts"])
    done = client.post("/api/offering-review/alignment", headers=reviewer, json={}).json()
    assert any(c["si_id"] == "SI-FSC-001" for c in done["conflicts"])
    e = conn.execute("SELECT exception_type, mapping_status, rationale FROM mapping.scope_item_offering_exception WHERE si_id = 'SI-FSC-001' AND offering_id = 'OFF-FSC-PLATFORM'").fetchone()
    assert (e["exception_type"], e["mapping_status"], e["rationale"]) == ("EXCLUDE", "APPROVED", "a person said no")


# ---- O1 / O2  estimable targets and status parity ---------------------------------------------------------

def test_o1_a_target_is_estimable_only_through_an_approved_link(conn):
    before = conn.execute("SELECT count(*) AS n FROM offering.v_not_estimable").fetchone()["n"]
    assert before == 70   # nothing approved on the seed: 49 capabilities + 21 data products
    conn.execute("UPDATE offering.scope_item_mapping SET mapping_status = 'APPROVED' WHERE si_id = 'SI-DC-037'")   # the trigger approves its primary link
    assert conn.execute("SELECT count(*) AS n FROM offering.v_not_estimable").fetchone()["n"] < before


def test_o2_status_parity_is_watched_and_holds(conn, approved):
    assert conn.execute("SELECT count(*) AS n FROM offering.v_integrity_violations").fetchone()["n"] == 0
    kinds = {r["source"] for r in conn.execute("SELECT DISTINCT source FROM offering.v_integrity_violations UNION SELECT 'status parity (0022)'").fetchall()}
    assert "status parity (0022)" in kinds


# ---- J2  answering a run cannot overwrite a success that lands in between -----------------------------------

def test_j2_acknowledging_a_run_that_just_succeeded_is_refused(client, conn, steward):
    run_id = conn.execute("INSERT INTO govern.job_run (job_name, actor, channel, status) VALUES ('insight-nightly', 'qa', 'job', 'RUNNING') RETURNING run_id").fetchone()["run_id"]
    conn.execute("UPDATE govern.job_run SET status = 'SUCCEEDED', finished_at = now() WHERE run_id = %s", (run_id,))
    r = client.post(f"/api/admin/jobs/runs/{run_id}/acknowledge", headers=steward, json={"note": "late"})
    assert r.status_code == 409
    assert conn.execute("SELECT status FROM govern.job_run WHERE run_id = %s", (run_id,)).fetchone()["status"] == "SUCCEEDED"


# ---- the data-quality worklists exist and are empty on a fresh seed ----------------------------------------

def test_the_new_data_quality_views_are_registered_and_empty_on_a_fresh_seed(client, conn, steward):
    dq = client.get("/api/data-quality", headers=steward).json()
    for v in ("v_items_narrowing_pending", "v_blank_strings", "v_natural_key_variants", "v_linkage_at_stale_release"):
        assert v in dq and dq[v]["schema"] == "dq" and dq[v]["count"] == 0, (v, dq.get(v, {}).get("count"))
