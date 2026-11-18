"""QA probe for package P12 (the role chosen on an estimate line). Copy into backend/tests/ beside qa_probe_p10b.py and run:

    QA_OUT=<dir> pytest -q -s tests/qa_probe_p12.py          (PGDATABASE=estimator_qa)

Everything is rolled back by the conn fixture. The expected figures are hand-worked cases H11, H12, H13 of
handoff_v2/qa/refined/hand_worked.md (hand_worked_cases.json), never the code under test.
The request field that carries the role is taken from QA_ROLE_FIELD (default "role", as the builder's work in progress
names it); the stored column is estimate.estimate_line.chosen_role (migration 0028).
"""
import json, os
from pathlib import Path
from conftest import TESTER, make_estimate
from refined_estimates import add_line, calculate
from test_v2_api import MARGIN_VIEWER, margin_viewer  # noqa
from qa_probe_p10b import compare

REPO = Path(__file__).resolve().parents[2]
HAND = {c["id"]: c for c in json.loads((REPO / "handoff_v2/qa/refined/hand_worked_cases.json").read_text())}
FIELD = os.environ.get("QA_ROLE_FIELD", "role")
OUT = Path(os.environ.get("QA_OUT", "/tmp")); OUT.mkdir(parents=True, exist_ok=True)
MC = "Marketing Cloud"
DEAL = {"complexity": "Medium", "risk": "Medium", "new_logo": False, "location": "Onshore"}
RESULTS = []


def say(ok, what, detail=""):
    RESULTS.append((ok, what)); print(f"  {'PASS' if ok else 'FAIL'}  {what}" + (f"  [{str(detail)[:300]}]" if detail and not ok else ""))


def item_checksum(conn, si):
    return conn.execute("SELECT md5(row_to_json(s)::text) AS h FROM gsim.scope_item s WHERE si_id = %s", (si,)).fetchone()["h"]


def table_checksum(conn):
    return conn.execute("SELECT md5(string_agg(row_to_json(s)::text, '|' ORDER BY si_id)) AS h FROM gsim.scope_item s").fetchone()["h"]


def snapshot(conn, line_id):
    r = conn.execute("SELECT * FROM estimate.estimate_line WHERE line_id = %s", (line_id,)).fetchone()
    return {k: str(v) for k, v in r.items() if k.startswith("snap_")}


def line_of(client, rev, line_no, who=TESTER):
    return next(l for l in client.get(f"/api/revisions/{rev}", headers=who).json()["lines"] if l["line_no"] == line_no)


def events(conn, line_id):
    return [(e["event_type"], e["after_value"]) for e in conn.execute(
        "SELECT event_type, after_value FROM insight.estimate_event WHERE line_id = %s ORDER BY event_id", (line_id,)).fetchall()]


def against(client, rev, case_id, who):
    c = calculate(client, rev, headers=who, settings=DEAL)
    if c.status_code != 200:
        return [f"calculate {c.status_code} {c.text[:200]}"], None
    j = client.get(f"/api/revisions/{rev}", headers=who).json()
    return compare(j["full_estimate"], HAND[case_id]["expected"]), j


def export(client, rev, who, name):
    x = client.post(f"/api/revisions/{rev}/export", headers=who)
    if x.status_code == 201:
        (OUT / f"{name}.xlsx").write_bytes(client.get(x.json()["download_url"], headers=who).content)
    return x.status_code


def library_sa(conn):
    return conn.execute("SELECT si_id, template_name, role_name FROM gsim.scope_item WHERE role_name = 'Solution Architect' AND platform_name = %s ORDER BY si_id LIMIT 1", (MC,)).fetchone()


def test_p12(client, conn, writer, margin_viewer):
    item = library_sa(conn); si = item["si_id"]
    h_item, h_table = item_checksum(conn, si), table_checksum(conn)
    upd0 = conn.execute("SELECT max(updated_at) AS t FROM gsim.scope_item").fetchone()["t"]
    print(f"\nlibrary item {si} ({item['template_name']}), role {item['role_name']}; request field {FIELD!r}")
    print("estimate_line columns:", [r["column_name"] for r in conn.execute(
        "SELECT column_name FROM information_schema.columns WHERE table_schema='estimate' AND table_name='estimate_line' AND column_name LIKE '%%role%%'").fetchall()])

    # path 1: the role chosen when the line is added (H11)
    est, rev = make_estimate(client, name="P12 H11", headers=MARGIN_VIEWER)
    add_line(client, rev, "Synthetic development work", "Developer", 160, platform=MC, headers=MARGIN_VIEWER)
    r = client.post(f"/api/revisions/{rev}/lines", headers=MARGIN_VIEWER, json={"si_id": si, "selected_complexity": 2, "quantity": 1, FIELD: "Developer"})
    say(r.status_code == 201, "add a library line with a chosen role", r.text)
    bad_add = client.post(f"/api/revisions/{rev}/lines", headers=MARGIN_VIEWER, json={"si_id": si, FIELD: "Architect"})
    say(bad_add.status_code == 422 and "ROLE_NOT_OFFERED" in bad_add.text, "a line added with a role outside the choices is refused 422 ROLE_NOT_OFFERED", bad_add.text[:160])
    say(conn.execute("SELECT count(*) AS n FROM estimate.estimate_line WHERE revision_id = %s", (rev,)).fetchone()["n"] == 2, "the refused add wrote no line")
    lib = r.json(); lid = lib["line_id"]
    print("   line as returned:", {k: v for k, v in lib.items() if "role" in k})
    snap0 = snapshot(conn, lid)
    r = client.patch(f"/api/lines/{lid}", headers=MARGIN_VIEWER, json={"adjusted_hours": 400})          # no reason: optional
    say(r.status_code == 200, "adjust the library line to 400 h without a reason", r.text)
    st = conn.execute("SELECT chosen_role, snap_role FROM estimate.estimate_line WHERE line_id = %s", (lid,)).fetchone()
    say((st["chosen_role"], st["snap_role"]) == ("Developer", "Solution Architect"), "stored: chosen_role Developer, snapshot role Solution Architect", st)
    say(line_of(client, rev, 2, MARGIN_VIEWER).get("role_used") == "Developer", "the payload's role_used is Developer", line_of(client, rev, 2, MARGIN_VIEWER))
    d, j = against(client, rev, "H11", MARGIN_VIEWER)
    say(not d, "H11: the engine equals the hand-worked case (rows, totals, margins, checks, line trace)", d)
    if j:
        say(all(c["ok"] for c in j["checks"] if c["code"] == "UNMAPPED_ROLE"), "H11: no UNMAPPED_ROLE")
        say(not any(g for g in j["gates"] if not g["ok"]), "H11: every gate passes", [g for g in j["gates"] if not g["ok"]])
        desc = json.dumps(j["full_estimate"].get("description"), default=str)
        say("scope_not_counted" not in desc, "H11: the description has no 'scope hours not in the estimate' entry")
        json.dump(j, open(OUT / "H11_mv.json", "w"), default=str)
    for who, tag in ((MARGIN_VIEWER, "mv"),):
        x = client.post(f"/api/revisions/{rev}/export", headers=who)
        say(x.status_code == 201, f"export as {tag}", x.text)
        if x.status_code == 201:
            (OUT / f"H11_{tag}.xlsx").write_bytes(client.get(x.json()["download_url"], headers=who).content)

    # path 2: the role changed later (H12), path 3: back to the library role (H13), by name and by null
    r = client.patch(f"/api/lines/{lid}", headers=MARGIN_VIEWER, json={FIELD: "Consultant"})
    say(r.status_code == 200, "change the chosen role later to Consultant", r.text)
    d, _ = against(client, rev, "H12", MARGIN_VIEWER); say(not d, "H12: the engine equals the hand-worked case", d)
    say(export(client, rev, MARGIN_VIEWER, "H12_mv") == 201, "export H12 as mv")
    n_ev = len(events(conn, lid))
    r = client.patch(f"/api/lines/{lid}", headers=MARGIN_VIEWER, json={FIELD: "Consultant"})
    say(r.status_code == 200 and len(events(conn, lid)) == n_ev, "the same role again writes no event", events(conn, lid)[n_ev:])
    r = client.patch(f"/api/lines/{lid}", headers=MARGIN_VIEWER, json={FIELD: "Solution Architect"})
    st = conn.execute("SELECT chosen_role FROM estimate.estimate_line WHERE line_id = %s", (lid,)).fetchone()["chosen_role"]
    say(r.status_code == 200 and st is None, "back to the library role by its name: chosen_role NULL", (r.status_code, st, r.text[:200]))
    d, j = against(client, rev, "H13", MARGIN_VIEWER); say(not d, "H13: the engine equals the hand-worked case (= H7: 940 h, 219,550)", d)
    say(export(client, rev, MARGIN_VIEWER, "H13_mv") == 201, "export H13 as mv")
    if j:
        say(any(c["code"] == "UNMAPPED_ROLE" and not c["ok"] for c in j["checks"]), "H13: UNMAPPED_ROLE raised for the 400 h")
    client.patch(f"/api/lines/{lid}", headers=MARGIN_VIEWER, json={FIELD: "Developer"})
    r = client.patch(f"/api/lines/{lid}", headers=MARGIN_VIEWER, json={FIELD: None})
    st = conn.execute("SELECT chosen_role FROM estimate.estimate_line WHERE line_id = %s", (lid,)).fetchone()["chosen_role"]
    print(f"   {FIELD}: null in a PATCH -> {r.status_code}, chosen_role {st!r} (null may mean 'not sent'; the library role by name is the revert)")
    print("   events of the line:", [(t, json.dumps(a, default=str)[:120]) for t, a in events(conn, lid)])
    say(any(t == "LINE_ROLE_CHOSEN" for t, _ in events(conn, lid)), "every role change is logged (LINE_ROLE_CHOSEN)")

    # refusals
    for bad in ("Wizard", "Architect", "Solution Architect (D12 off)", ""):
        r = client.patch(f"/api/lines/{lid}", headers=MARGIN_VIEWER, json={FIELD: bad})
        code = (r.json().get("detail") or {}).get("code") if r.status_code >= 400 and isinstance(r.json().get("detail"), dict) else None
        say(r.status_code == 422 and code == "ROLE_NOT_OFFERED", f"a role outside the choices is refused 422 ROLE_NOT_OFFERED: {bad!r}", (r.status_code, r.text[:160]))
    other = make_estimate(client, name="P12 other owner")  # another estimator's line
    r = client.patch(f"/api/lines/{lid}", headers=TESTER, json={FIELD: "Developer"})
    say(r.status_code in (403, 404), "another estimator cannot choose the role", (r.status_code, r.text[:120]))

    # revision copy carries it; the frozen revision refuses it
    client.patch(f"/api/lines/{lid}", headers=MARGIN_VIEWER, json={FIELD: "Developer"})
    cp = client.post(f"/api/estimates/{est}/revisions", headers=MARGIN_VIEWER).json(); rev2 = cp.get("revision_id") or cp["revisions"][-1]["revision_id"]
    l2 = conn.execute("SELECT line_id, chosen_role FROM estimate.estimate_line WHERE revision_id = %s AND line_no = 2", (rev2,)).fetchone()
    say(l2 and l2["chosen_role"] == "Developer", "a new revision's copy carries the chosen role", l2)
    r = client.patch(f"/api/lines/{lid}", headers=MARGIN_VIEWER, json={FIELD: "Consultant"})
    st = conn.execute("SELECT chosen_role FROM estimate.estimate_line WHERE line_id = %s", (lid,)).fetchone()["chosen_role"]
    say(r.status_code == 409 and st == "Developer", "the superseded (frozen) revision refuses a role change with 409", (r.status_code, st, r.text[:160]))
    r = client.post(f"/api/revisions/{rev}/lines", headers=MARGIN_VIEWER, json={"si_id": si, FIELD: "Developer"})
    say(r.status_code == 409, "the frozen revision refuses a new line with a role", (r.status_code, r.text[:120]))
    d, _ = against(client, rev2, "H11", MARGIN_VIEWER); say(not d, "the copy calculates to H11", d)

    # the library and the snapshot are untouched
    say(item_checksum(conn, si) == h_item and table_checksum(conn) == h_table, "gsim.scope_item: the item and the whole table are byte for byte as before")
    say(snapshot(conn, lid) == snap0, "the line's snapshot columns are unchanged", {k: (v, snapshot(conn, lid)[k]) for k, v in snap0.items() if snapshot(conn, lid)[k] != v})
    say(conn.execute("SELECT max(updated_at) AS t FROM gsim.scope_item").fetchone()["t"] == upd0, "no scope item's updated_at moved")

    # a custom line: its role is edited directly; what does the chosen role do there?
    est3, rev3 = make_estimate(client, name="P12 custom", headers=MARGIN_VIEWER)
    c = add_line(client, rev3, "Synthetic architecture", "Solution Architect", 60, platform=MC, headers=MARGIN_VIEWER)
    r = client.patch(f"/api/lines/{c['line_id']}", headers=MARGIN_VIEWER, json={FIELD: "Developer"})
    st = conn.execute("SELECT snap_role, chosen_role FROM estimate.estimate_line WHERE line_id = %s", (c["line_id"],)).fetchone()
    print(f"   custom line, {FIELD}=Developer -> {r.status_code}, snap_role {st['snap_role']!r}, chosen_role {st['chosen_role']!r}")

    # the plain estimator's view and export of the same H11 shape
    est4, rev4 = make_estimate(client, name="P12 H11 plain")
    add_line(client, rev4, "Synthetic development work", "Developer", 160, platform=MC)
    r = client.post(f"/api/revisions/{rev4}/lines", headers=TESTER, json={"si_id": si, "selected_complexity": 2, "quantity": 1, FIELD: "Developer"})
    client.patch(f"/api/lines/{r.json()['line_id']}", headers=TESTER, json={"adjusted_hours": 400})
    c = calculate(client, rev4, settings=DEAL); j = client.get(f"/api/revisions/{rev4}", headers=TESTER).json()
    t = j["full_estimate"]["totals"]
    say((t["staffed_hours"], t["revenue"], t.get("cost")) == (2435, 554075, None), "plain estimator: H11's 2,435 h and 554,075, no cost", t)
    x = client.post(f"/api/revisions/{rev4}/export", headers=TESTER)
    if x.status_code == 201:
        (OUT / "H11_plain.xlsx").write_bytes(client.get(x.json()["download_url"], headers=TESTER).content)
    json.dump(j, open(OUT / "H11_plain.json", "w"), default=str)

    print(f"\nP12 probe: {sum(ok for ok, _ in RESULTS)} of {len(RESULTS)} passed")
    for ok, what in RESULTS:
        if not ok: print("  FAILED:", what)
