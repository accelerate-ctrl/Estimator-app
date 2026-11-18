"""Regression tests for the Phase 2 code-review findings."""
from conftest import TESTER, grant, make_estimate, calculate


def test_line_idempotency_key_cannot_reach_another_revision(client, conn, writer):
    _, rev_a = make_estimate(client, name="A")
    line_a = client.post(f"/api/revisions/{rev_a}/lines", headers=TESTER, json={"si_id": "SI-DC-037"}).json()
    grant(conn, "other@zennify.com", "ESTIMATOR")
    other = {"X-Dev-User": "other@zennify.com"}
    body = client.post("/api/estimates", headers=other, json={"estimate_name": "B"}).json()
    rev_b = body["revisions"][0]["revision_id"]
    r = client.post(f"/api/revisions/{rev_b}/lines", headers=other,
                    json={"si_id": "SI-DC-038", "line_id": line_a["line_id"]})
    assert r.status_code == 409
    assert r.json()["detail"]["code"] == "ID_TAKEN"


def test_a_changed_override_never_inherits_the_reason_of_the_value_before(client, writer):
    _, rev = make_estimate(client)
    line = client.post(f"/api/revisions/{rev}/lines", headers=TESTER, json={"si_id": "SI-DC-037"}).json()
    client.patch(f"/api/lines/{line['line_id']}", headers=TESTER,
                 json={"adjusted_hours": 40, "adjustment_reason": "client waived discovery"})
    r = client.patch(f"/api/lines/{line['line_id']}", headers=TESTER, json={"adjusted_hours": 80})
    # a reason is optional now (decision D30, PLAN §52.5), so the new value is accepted; what this test has
    # always guarded still holds: the reason written for 40 hours is not carried onto 80
    assert r.status_code == 200 and r.json()["adjusted_hours"] == 80 and r.json()["adjustment_reason"] is None
    updated = client.patch(f"/api/lines/{line['line_id']}", headers=TESTER,
                           json={"adjustment_reason": "corrected wording"}).json()
    assert updated["adjustment_reason"] == "corrected wording"  # reason-only edit works
    assert updated["adjusted_hours"] == 80
    cleared = client.patch(f"/api/lines/{line['line_id']}", headers=TESTER, json={"clear_override": True}).json()
    assert cleared["adjusted_hours"] is None and cleared["adjustment_reason"] is None


def test_export_never_cites_a_stale_calculation(client, writer):
    _, rev = make_estimate(client)
    client.post(f"/api/revisions/{rev}/lines", headers=TESTER, json={"si_id": "SI-DC-037", "quantity": 3})
    calculate(client, rev, TESTER)
    line_id = client.get(f"/api/revisions/{rev}", headers=TESTER).json()["lines"][0]["line_id"]
    client.patch(f"/api/lines/{line_id}", headers=TESTER, json={"quantity": 5})
    # the run no longer describes the lines: the export prints the saved lines' working figures, marked, citing no run
    r = client.post(f"/api/revisions/{rev}/export", headers=TESTER)
    assert r.status_code == 201 and r.json()["calculated"] is False
    calculate(client, rev, TESTER)
    again = client.post(f"/api/revisions/{rev}/export", headers=TESTER).json()
    assert again["status"] == "DONE" and again["calculated"] is True


def test_an_archived_estimate_is_read_only(client, writer):
    est, rev = make_estimate(client)
    client.post(f"/api/revisions/{rev}/lines", headers=TESTER, json={"si_id": "SI-DC-037"})
    client.post(f"/api/estimates/{est}/archive", headers=TESTER)
    r = client.post(f"/api/revisions/{rev}/lines", headers=TESTER, json={"si_id": "SI-DC-038"})
    assert r.status_code == 409
    assert r.json()["detail"]["code"] == "ESTIMATE_ARCHIVED"
    assert client.get(f"/api/estimates/{est}", headers=TESTER).json()["status"] == "ARCHIVED"