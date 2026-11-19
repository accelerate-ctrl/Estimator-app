"""The role of a library line, chosen on the estimate (PLAN.md §53.9 answer 12; migration 0028).

The owner, 2026-11-18: "The estimator cannot change the role in the library line but during the estimation
upfront it can. Do not replace the library items at all cost." The line keeps the library's snapshot; the role
it counts as is `chosen_role` when set, else the snapshot's. Through HTTP; synthetic estimates; the library item
is read from the database. The figures are checked against QA's independent calculation, which shares no code
with the engine (handoff_v2/qa/refined/independent_shared_roles.py).
"""
import hashlib
import json
from decimal import Decimal as D

import psycopg
import pytest
from conftest import TESTER, make_estimate
from refined_estimates import SETTINGS, add_line, calculate, raw_line
from refined_support import PARAMS, RATES

import independent_shared_roles as independent

MC = "Marketing Cloud"
ITEM = "SI-MC-003"                      # a library item whose role is Solution Architect: 4 / 8 / 16 hours
DEAL = {"complexity": "Medium", "risk": "Medium", "newLogo": False, "location": "Onshore"}
COUNTED = ["Developer", "Consultant", "Change Management Consultant", "Data Architect"]


def _library_hash(conn) -> str:
    rows = conn.execute("SELECT * FROM gsim.scope_item ORDER BY si_id").fetchall()
    return hashlib.sha256(json.dumps(rows, default=str, sort_keys=True).encode()).hexdigest()


def _item(conn):
    return conn.execute("SELECT si_id, platform_name, role_name, level_2_hours FROM gsim.scope_item WHERE si_id = %s", (ITEM,)).fetchone()


def _estimate(client, name):
    _est, rev = make_estimate(client, name=name)
    add_line(client, rev, "Synthetic development work", "Developer", 320, platform=MC)
    return rev


def _add_item(client, rev, **extra):
    r = client.post(f"/api/revisions/{rev}/lines", headers=TESTER, json={"si_id": ITEM, **extra})
    assert r.status_code == 201, r.text
    return r.json()


def _independent(hours_as_developer):
    lines = [{"id": "L1", "line_no": 1, "platform": MC, "role": "Developer", "hours": 320}]
    if hours_as_developer:
        lines.append({"id": "L2", "line_no": 2, "platform": MC, "role": "Developer", "hours": hours_as_developer})
    return independent.run(lines, DEAL, PARAMS, RATES)


def _same_totals(fe, want):
    t = fe["totals"]
    assert D(str(t["staffed_hours"])) == want["totals"]["staffedHours"]
    assert abs(D(str(t["revenue"])) - want["totals"]["revenue"]) <= D("0.01") * (len(fe["rows"]) + 1)
    assert fe["derived"]["total_weeks"] == want["derived"]["totalWeeks"]
    assert [(r["row_key"], [D(str(w)) for w in r["weekly_hours"]]) for r in fe["rows"]] == \
           [(r["key"], r["weeklyHours"]) for r in want["rows"]]


def test_migration_0028_adds_a_nullable_role_of_the_library_on_the_line(conn):
    col = conn.execute("""SELECT data_type, is_nullable FROM information_schema.columns
                           WHERE table_schema = 'estimate' AND table_name = 'estimate_line' AND column_name = 'chosen_role'""").fetchone()
    assert (col["data_type"], col["is_nullable"]) == ("text", "YES")
    fk = conn.execute("""SELECT confrelid::regclass::text AS target FROM pg_constraint
                          WHERE conname = 'line_chosen_role_fkey' AND conrelid = 'estimate.estimate_line'::regclass""").fetchone()
    assert fk["target"] == "gsim.role"
    vocabulary = conn.execute("""SELECT pg_get_constraintdef(oid) AS d FROM pg_constraint
                                  WHERE conrelid = 'insight.estimate_event'::regclass AND conname = 'estimate_event_event_type_check'""").fetchone()["d"]
    assert "LINE_ROLE_CHOSEN" in vocabulary


def test_the_role_chosen_upfront_puts_the_hours_in_the_build_and_the_library_is_untouched(client, conn, writer):
    """Added with the role Developer: its 8 hours (Medium) join the Marketing Cloud Developer lane, and the estimate equals
    the independent calculation of 320 + 8 Developer hours. The snapshot keeps the library's role; the library is unchanged."""
    item, before = _item(conn), _library_hash(conn)
    rev = _estimate(client, "chosen role: upfront")
    line = _add_item(client, rev, role="Developer")
    assert (line["snap_role"], line["chosen_role"], line["role_used"]) == (item["role_name"], "Developer", "Developer")
    assert line["role_used"] != line["snap_role"] and line["snap_role"] == "Solution Architect"
    r = calculate(client, rev, settings=SETTINGS)
    assert r.status_code == 200, r.text
    fe = r.json()["full_estimate"]
    assert fe["totals"]["build_hours"] == 320 + float(item["level_2_hours"])
    assert fe["lines"][1]["route"] == "lane:Marketing Cloud|developer" and fe["lines"][1]["staffed_hours"] > 0
    _same_totals(fe, _independent(float(item["level_2_hours"])))
    payload = client.get(f"/api/revisions/{rev}", headers=TESTER).json()
    assert payload["checks"][0] == {"code": "UNMAPPED_ROLE", "ok": True, "text": "The hours of every scope line are in the estimate."}
    added = conn.execute("SELECT after_value FROM insight.estimate_event WHERE line_id = %s AND event_type = 'LINE_ADDED'", (line["line_id"],)).fetchone()
    assert added["after_value"]["role"] == "Developer"
    assert _library_hash(conn) == before


def test_the_role_changed_later_and_back_to_the_library_role(client, conn, writer):
    """Added with the library's role: excluded, said so, the estimate equals 320 Developer hours alone. Changed to Developer:
    in the build lane. Back to the library's role: excluded again, the column NULL. Each change is an event; no reason is asked."""
    before = _library_hash(conn)
    rev = _estimate(client, "chosen role: later")
    line = _add_item(client, rev)
    assert (line["chosen_role"], line["role_used"]) == (None, "Solution Architect")
    fe = calculate(client, rev, settings=SETTINGS).json()["full_estimate"]
    assert fe["lines"][1]["route"] == "excluded"
    _same_totals(fe, _independent(0))
    check = client.get(f"/api/revisions/{rev}", headers=TESTER).json()["checks"][0]
    assert check["ok"] is False and "line 2 (Solution Architect, 8 hours)" in check["text"]
    assert check["text"].endswith("If the work should be estimated, change the role on the line to "
                                  "Developer, Consultant, Change Management Consultant or Data Architect.")

    changed = client.patch(f"/api/lines/{line['line_id']}", headers=TESTER, json={"role": "Developer"})
    assert changed.status_code == 200, changed.text
    assert (changed.json()["chosen_role"], changed.json()["role_used"], changed.json()["snap_role"]) == ("Developer", "Developer", "Solution Architect")
    payload = client.get(f"/api/revisions/{rev}", headers=TESTER).json()
    assert payload["calculation_stale"] is True                                   # the role is an input of the calculation
    fe = calculate(client, rev, settings=SETTINGS).json()["full_estimate"]
    assert fe["lines"][1]["route"] == "lane:Marketing Cloud|developer"
    _same_totals(fe, _independent(8))

    back = client.patch(f"/api/lines/{line['line_id']}", headers=TESTER, json={"role": "Solution Architect"})
    assert back.status_code == 200 and back.json()["chosen_role"] is None and back.json()["role_used"] == "Solution Architect"
    fe = calculate(client, rev, settings=SETTINGS).json()["full_estimate"]
    assert fe["lines"][1]["route"] == "excluded"
    _same_totals(fe, _independent(0))
    events = conn.execute("""SELECT before_value, after_value FROM insight.estimate_event
                              WHERE line_id = %s AND event_type = 'LINE_ROLE_CHOSEN' ORDER BY occurred_at, event_id""", (line["line_id"],)).fetchall()
    assert [(e["before_value"]["role"], e["after_value"]["role"]) for e in events] == [("Solution Architect", "Developer"), ("Developer", "Solution Architect")]
    assert all(e["after_value"]["library_role"] == "Solution Architect" for e in events)
    # the same role again writes nothing
    assert client.patch(f"/api/lines/{line['line_id']}", headers=TESTER, json={"role": "Solution Architect"}).status_code == 200
    assert conn.execute("SELECT count(*) AS n FROM insight.estimate_event WHERE line_id = %s AND event_type = 'LINE_ROLE_CHOSEN'",
                        (line["line_id"],)).fetchone()["n"] == 2
    assert _library_hash(conn) == before


def test_only_the_four_roles_of_the_rule_set_or_the_library_role_are_offered(client, conn, writer):
    rev = _estimate(client, "chosen role: refused")
    line = _add_item(client, rev)
    for role in ("Architect", "Tester", "Project Manager"):
        r = client.patch(f"/api/lines/{line['line_id']}", headers=TESTER, json={"role": role})
        assert r.status_code == 422 and r.json()["detail"]["code"] == "ROLE_NOT_OFFERED", (role, r.text)
        assert set(COUNTED) <= set(r.json()["detail"]["offered"]) and "Solution Architect" in r.json()["detail"]["offered"]
    r = client.post(f"/api/revisions/{rev}/lines", headers=TESTER, json={"si_id": ITEM, "role": "Tester"})
    assert r.status_code == 422 and r.json()["detail"]["code"] == "ROLE_NOT_OFFERED"
    # matched on the key, stored in the rule set's spelling
    assert client.patch(f"/api/lines/{line['line_id']}", headers=TESTER, json={"role": " developer "}).json()["chosen_role"] == "Developer"
    # the other fields of a library line's snapshot are still the library's
    r = client.patch(f"/api/lines/{line['line_id']}", headers=TESTER, json={"platform": "Data Cloud"})
    assert r.status_code == 422 and r.json()["detail"]["code"] == "SNAPSHOT_IS_THE_LIBRARYS"


def test_a_frozen_revision_refuses_the_change_and_a_new_revision_keeps_the_choice(client, conn, writer):
    est, rev = make_estimate(client, name="chosen role: revisions")
    add_line(client, rev, "Synthetic development work", "Developer", 320, platform=MC)
    line = _add_item(client, rev, role="Consultant")
    assert client.post(f"/api/estimates/{est}/revisions", headers=TESTER).status_code == 201
    r = client.patch(f"/api/lines/{line['line_id']}", headers=TESTER, json={"role": "Developer"})
    assert r.status_code == 409, r.text
    with pytest.raises(psycopg.errors.CheckViolation):
        with conn.transaction():
            conn.execute("UPDATE estimate.estimate_line SET chosen_role = 'Developer' WHERE line_id = %s", (line["line_id"],))
    new = client.get(f"/api/estimates/{est}", headers=TESTER).json()["revisions"][-1]["revision_id"]
    copied = conn.execute("SELECT snap_role, chosen_role FROM estimate.estimate_line WHERE revision_id = %s AND si_id = %s", (new, ITEM)).fetchone()
    assert (copied["snap_role"], copied["chosen_role"]) == ("Solution Architect", "Consultant")


def test_a_custom_line_has_no_chosen_role(client, conn, writer):
    _est, rev = make_estimate(client, name="chosen role: custom")
    raw_line(conn, rev, 1, role="Developer")
    line = conn.execute("SELECT line_id FROM estimate.estimate_line WHERE revision_id = %s", (rev,)).fetchone()
    with pytest.raises(psycopg.errors.CheckViolation):
        with conn.transaction():
            conn.execute("UPDATE estimate.estimate_line SET chosen_role = 'Consultant' WHERE line_id = %s", (line["line_id"],))


def test_a_plain_estimator_still_sees_no_cost(client, conn, writer):
    rev = _estimate(client, "chosen role: cost")
    _add_item(client, rev, role="Developer")
    fe = calculate(client, rev, settings=SETTINGS).json()["full_estimate"]
    payload = json.dumps(client.get(f"/api/revisions/{rev}", headers=TESTER).json())
    assert "cost_rate" not in payload and fe["totals"].get("cost") is None


def test_the_export_shows_the_library_role_and_the_role_used(client, conn, writer):
    import io
    import openpyxl
    rev = _estimate(client, "chosen role: export")
    _add_item(client, rev, role="Developer")
    assert calculate(client, rev, settings=SETTINGS).status_code == 200
    job = client.post(f"/api/revisions/{rev}/export", headers=TESTER).json()
    wb = openpyxl.load_workbook(io.BytesIO(client.get(job["download_url"], headers=TESTER).content))
    ws = wb["Full Estimate"]
    header = [c.value for c in ws[5]]
    row = [c.value for c in ws[7]]
    assert row[header.index("Role")] == "Solution Architect" and row[header.index("Role used")] == "Developer"
    # CHANGED 2026-11-19 (release 2.0.0's workbook, PLAN.md §53.9 answer 18): no Calc sheet reads the role any more; the
    # Summary's hours by role sum the role used
    column = openpyxl.utils.get_column_letter(header.index("Role used") + 1)
    by_role = next(r[1].value for r in wb["Summary"].iter_rows() if r[0].value == "Developer")
    assert by_role.startswith(f"=SUMIF('Full Estimate'!${column}$")
