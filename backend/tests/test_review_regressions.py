"""Regression tests for the Phase 2 code-review findings."""
from conftest import TESTER, grant, make_estimate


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


def test_changed_override_needs_its_own_reason(client, writer):
    _, rev = make_estimate(client)
    line = client.post(f"/api/revisions/{rev}/lines", headers=TESTER, json={"si_id": "SI-DC-037"}).json()
    client.patch(f"/api/lines/{line['line_id']}", headers=TESTER,
                 json={"adjusted_hours": 40, "adjustment_reason": "client waived discovery"})
    r = client.patch(f"/api/lines/{line['line_id']}", headers=TESTER, json={"adjusted_hours": 80})
    assert r.status_code == 422  # the old reason is not inherited by a new value
    assert r.json()["detail"]["code"] == "OVERRIDE_NEEDS_REASON"
    updated = client.patch(f"/api/lines/{line['line_id']}", headers=TESTER,
                           json={"adjustment_reason": "corrected wording"}).json()
    assert updated["adjustment_reason"] == "corrected wording"  # reason-only edit works
    assert updated["adjusted_hours"] == 40
    cleared = client.patch(f"/api/lines/{line['line_id']}", headers=TESTER, json={"clear_override": True}).json()
    assert cleared["adjusted_hours"] is None and cleared["adjustment_reason"] is None


def test_export_refuses_a_stale_calculation(client, writer):
    _, rev = make_estimate(client)
    client.post(f"/api/revisions/{rev}/lines", headers=TESTER, json={"si_id": "SI-DC-037", "quantity": 3})
    client.post(f"/api/revisions/{rev}/calculate", headers=TESTER)
    line_id = client.get(f"/api/revisions/{rev}", headers=TESTER).json()["lines"][0]["line_id"]
    client.patch(f"/api/lines/{line_id}", headers=TESTER, json={"quantity": 5})
    r = client.post(f"/api/revisions/{rev}/export", headers=TESTER)
    assert r.status_code == 409
    assert r.json()["detail"]["code"] == "CALCULATION_STALE"
    client.post(f"/api/revisions/{rev}/calculate", headers=TESTER)
    assert client.post(f"/api/revisions/{rev}/export", headers=TESTER).json()["status"] == "DONE"


def test_approving_an_archived_estimate_is_refused(client, writer, approver):
    est, rev = make_estimate(client)
    client.post(f"/api/revisions/{rev}/lines", headers=TESTER, json={"si_id": "SI-DC-037"})
    client.post(f"/api/revisions/{rev}/submit", headers=TESTER)
    client.post(f"/api/estimates/{est}/archive", headers=TESTER)
    r = client.post(f"/api/revisions/{rev}/approve", headers=approver)
    assert r.status_code == 409
    assert r.json()["detail"]["code"] == "ESTIMATE_ARCHIVED"
    assert client.get(f"/api/estimates/{est}", headers=TESTER).json()["status"] == "ARCHIVED"