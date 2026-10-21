"""The console release (PLAN.md §19), stage B: the workspace defects the QA of
2026-09-15 reproduced, and the rule that an estimate is its owner's."""
from conftest import TESTER, grant, make_estimate


# ---- D1: Proceed from a never-saved estimate --------------------------------
# The Project settings modal on an unsaved workspace held nothing, posted
# nothing, and the endpoint required all five fields — so the calculation never
# ran and the interface read "Request failed (422)".

def test_settings_accept_a_partial_body_and_write_only_what_was_sent(client, conn, writer):
    est, rev = make_estimate(client)
    before = client.get(f"/api/revisions/{rev}", headers=TESTER).json()
    assert before["overall_size"] == "Medium" and before["delivery_location"] == "Onshore"

    # version 2 (handoff_v2/docs/13 §11): size is derived by the calculation, never set
    r = client.put(f"/api/revisions/{rev}/settings", headers=TESTER, json={"overall_size": "Large"})
    assert r.status_code == 422 and r.json()["detail"]["code"] == "SIZE_IS_DERIVED", r.text
    assert client.get(f"/api/revisions/{rev}", headers=TESTER).json()["overall_size"] == "Medium"

    r = client.put(f"/api/revisions/{rev}/settings", headers=TESTER, json={"delivery_location": "Offshore"})
    assert r.status_code == 200, r.text
    after = client.get(f"/api/revisions/{rev}", headers=TESTER).json()
    assert after["delivery_location"] == "Offshore"
    assert after["overall_complexity"] == "Medium"          # untouched, not blanked
    assert after["new_logo"] is False

    # the audit row names the one field that moved, and nothing else
    row = conn.execute(
        "SELECT detail FROM audit.audit_event WHERE action = 'UPDATE_SETTINGS' AND entity_id = %s ORDER BY event_id DESC LIMIT 1",
        (rev,),
    ).fetchone()
    assert {k: v for k, v in row["detail"].items() if k != "channel"} == {"delivery_location": "Offshore"}


def test_an_empty_settings_body_changes_nothing_and_records_nothing(client, conn, writer):
    est, rev = make_estimate(client)
    n = conn.execute("SELECT count(*) AS n FROM audit.audit_event WHERE action = 'UPDATE_SETTINGS'").fetchone()["n"]
    r = client.put(f"/api/revisions/{rev}/settings", headers=TESTER, json={})
    assert r.status_code == 200
    assert conn.execute("SELECT count(*) AS n FROM audit.audit_event WHERE action = 'UPDATE_SETTINGS'").fetchone()["n"] == n


def test_a_validation_error_is_a_rule_not_a_list(client, writer):
    est, rev = make_estimate(client)
    r = client.put(f"/api/revisions/{rev}/settings", headers=TESTER, json={"overall_size": "Enormous"})
    assert r.status_code == 422
    detail = r.json()["detail"]
    assert detail["code"] == "VALIDATION"
    assert "overall_size" in detail["rule"]
    assert detail["fields"][0]["field"] == "overall_size"


# ---- D2: the line editor writes everything it holds in one patch --------------

def test_one_patch_carries_tier_quantity_adjustment_and_assumptions(client, conn, writer):
    est, rev = make_estimate(client)
    line = client.post(f"/api/revisions/{rev}/lines", headers=TESTER, json={"si_id": "SI-DC-037"}).json()
    r = client.patch(f"/api/lines/{line['line_id']}", headers=TESTER, json={
        "selected_complexity": 3, "quantity": 2, "adjusted_hours": 99,
        "adjustment_reason": "capped on the call", "deal_assumptions": "two regions", "clear_override": False,
    })
    assert r.status_code == 200, r.text
    got = r.json()
    assert got["selected_complexity"] == 3 and float(got["quantity"]) == 2
    assert float(got["adjusted_hours"]) == 99 and got["deal_assumptions"] == "two regions"
    kinds = {e["event_type"] for e in conn.execute(
        "SELECT event_type FROM insight.estimate_event WHERE line_id = %s", (line["line_id"],)).fetchall()}
    assert {"LINE_TIER_CHANGED", "LINE_QTY_CHANGED", "LINE_OVERRIDDEN"} <= kinds
    # the line resolves to the adjustment before any calculation has run
    now = conn.execute(
        "SELECT estimate.line_resolved_hours(l) AS h FROM estimate.estimate_line l WHERE line_id = %s",
        (line["line_id"],)).fetchone()["h"]
    assert float(now) == 99


def test_an_empty_adjusted_box_on_an_adjusted_line_returns_to_the_library_figure(client, writer):
    est, rev = make_estimate(client)
    line = client.post(f"/api/revisions/{rev}/lines", headers=TESTER, json={"si_id": "SI-DC-037", "quantity": 3}).json()
    client.patch(f"/api/lines/{line['line_id']}", headers=TESTER,
                 json={"adjusted_hours": 7, "adjustment_reason": "one integration", "clear_override": False})
    r = client.patch(f"/api/lines/{line['line_id']}", headers=TESTER,
                     json={"clear_override": True, "adjusted_hours": None, "adjustment_reason": None})
    assert r.status_code == 200
    assert r.json()["adjusted_hours"] is None and r.json()["adjustment_reason"] is None
    payload = client.get(f"/api/revisions/{rev}", headers=TESTER).json()
    assert float(payload["lines"][0]["current_hours"]) == 48   # 16 × 3, the library figure again


# ---- An estimate is its owner's (product owner, §19.7, narrowed by §28) ---------
# §19.7 let an Administrator read anyone's estimate and change none. §28 took
# the read away too: an Administrator neither reads nor changes another
# person's estimate. (Everyone's are read by the workspace owner, in the Admin
# Console — test_estimate_visibility.py.)

def test_an_administrator_may_neither_read_nor_change_another_persons_estimate(client, conn, writer):
    est, rev = make_estimate(client)
    line = client.post(f"/api/revisions/{rev}/lines", headers=TESTER, json={"si_id": "SI-DC-037"}).json()
    grant(conn, "boss@zennify.com", "ADMIN")
    boss = {"X-Dev-User": "boss@zennify.com"}

    refused = [
        client.get(f"/api/estimates/{est}", headers=boss),
        client.get(f"/api/revisions/{rev}", headers=boss),
        client.get("/api/estimates", headers=boss, params={"scope": "all"}),
        client.patch(f"/api/estimates/{est}", headers=boss, json={"estimate_name": "renamed by admin"}),
        client.put(f"/api/revisions/{rev}/settings", headers=boss, json={"overall_size": "Large"}),
        client.post(f"/api/revisions/{rev}/lines", headers=boss, json={"si_id": "SI-DC-038"}),
        client.patch(f"/api/lines/{line['line_id']}", headers=boss, json={"quantity": 9}),
        client.delete(f"/api/lines/{line['line_id']}", headers=boss),
        client.post(f"/api/revisions/{rev}/calculate", headers=boss),
        client.post(f"/api/estimates/{est}/revisions", headers=boss),
        client.post(f"/api/estimates/{est}/archive", headers=boss),
        client.delete(f"/api/estimates/{est}", headers=boss),
    ]
    for r in refused:
        assert r.status_code == 403, (r.request.method, r.request.url, r.text)
        assert r.json()["detail"]["code"] == "FORBIDDEN"
    # and nothing moved
    still = client.get(f"/api/revisions/{rev}", headers=TESTER).json()
    assert len(still["lines"]) == 1 and float(still["lines"][0]["quantity"]) == 1
    assert client.get(f"/api/estimates/{est}", headers=TESTER).json()["estimate_name"] != "renamed by admin"
