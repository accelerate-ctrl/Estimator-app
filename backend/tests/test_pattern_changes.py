"""The GSIM Steward's pattern-change queue (TRD-INT-023).

The nightly job has always detected these and written them with their evidence;
nothing read them, so the half of TRD-INT-023 that says "reviewed or dismissed by
the GSIM Steward" had no way to happen. These cover that half.
"""
import json

from conftest import TESTER, grant


def queue(conn, si_id="SI-DC-037", change_type="OVERRIDE_TREND", evidence=None):
    return conn.execute(
        "INSERT INTO insight.pattern_change (si_id, change_type, evidence) VALUES (%s, %s, %s) RETURNING change_id",
        (si_id, change_type, json.dumps(evidence or {"override_rate": "0.71", "median_ratio": "1.4"})),
    ).fetchone()["change_id"]


def test_the_queue_is_empty_until_the_job_finds_something(client, steward):
    body = client.get("/api/pattern-changes", headers=steward).json()
    assert body["open"] == 0 and body["changes"] == []


def test_a_queued_change_arrives_with_its_item_and_its_evidence(client, conn, steward):
    queue(conn)
    body = client.get("/api/pattern-changes", headers=steward).json()
    assert body["open"] == 1
    row = body["changes"][0]
    assert row["si_id"] == "SI-DC-037"
    assert row["template_name"] == "Identity Resolution Ruleset - Accounts & Households"
    assert row["platform_name"] == "Data Cloud"            # enough to act on without another screen
    assert row["level_2_hours"] is not None                # the master hours it is about
    assert row["evidence"]["override_rate"] == "0.71"      # the job's own figures, not a paraphrase
    assert "adjusting this item" in row["meaning"]        # and what it means, in the reviewer's language


def test_reviewing_a_change_records_who_and_when_and_is_audited(client, conn, steward):
    change_id = queue(conn)
    r = client.post(f"/api/pattern-changes/{change_id}/decision", headers=steward, json={"decision": "REVIEWED"})
    assert r.status_code == 200
    assert r.json()["status"] == "REVIEWED" and r.json()["reviewed_by"] == "steward@zennify.com"
    assert r.json()["reviewed_at"] is not None
    body = client.get("/api/pattern-changes", headers=steward).json()
    assert body["open"] == 0 and body["reviewed"] == 1
    assert conn.execute(
        "SELECT count(*) AS n FROM audit.audit_event WHERE action = 'PATTERN_CHANGE_REVIEWED'",
    ).fetchone()["n"] == 1


def test_dismissing_keeps_the_record_and_its_evidence(client, conn, steward):
    change_id = queue(conn)
    client.post(f"/api/pattern-changes/{change_id}/decision", headers=steward, json={"decision": "DISMISSED"})
    dismissed = client.get("/api/pattern-changes?status=DISMISSED", headers=steward).json()["changes"]
    assert len(dismissed) == 1
    assert dismissed[0]["evidence"]["override_rate"] == "0.71"   # nothing is thrown away


def test_a_decision_is_made_once(client, conn, steward):
    change_id = queue(conn)
    client.post(f"/api/pattern-changes/{change_id}/decision", headers=steward, json={"decision": "REVIEWED"})
    again = client.post(f"/api/pattern-changes/{change_id}/decision", headers=steward, json={"decision": "DISMISSED"})
    assert again.status_code == 409 and again.json()["detail"]["code"] == "ALREADY_DECIDED"


def test_an_unknown_change_is_404(client, steward):
    r = client.post("/api/pattern-changes/999999/decision", headers=steward, json={"decision": "REVIEWED"})
    assert r.status_code == 404 and r.json()["detail"]["code"] == "PATTERN_CHANGE_NOT_FOUND"


def test_an_unknown_status_filter_is_refused_rather_than_returning_nothing(client, steward):
    r = client.get("/api/pattern-changes?status=PENDING", headers=steward)
    assert r.status_code == 422 and r.json()["detail"]["code"] == "UNKNOWN_STATUS"


def test_every_change_type_the_job_can_record_has_a_meaning(client, conn, steward):
    """A queue nobody understands is a queue nobody uses: every value the schema
    admits must arrive with a sentence saying what to do about it."""
    admitted = conn.execute(
        """
        SELECT unnest(regexp_split_to_array(
                 substring(pg_get_constraintdef(oid) from 'ARRAY\\[(.*)\\]'), ', ')) AS v
          FROM pg_constraint WHERE conname = 'pattern_change_change_type_check'
        """
    ).fetchall()
    types = {r["v"].split("::")[0].strip("'") for r in admitted}
    meanings = client.get("/api/pattern-changes", headers=steward).json()["meanings"]
    assert types and types <= set(meanings), f"no meaning for {types - set(meanings)}"


def test_the_queue_is_the_administrator_s(client, writer, steward_only, conn):
    queue(conn)
    assert client.get("/api/pattern-changes", headers=TESTER).status_code == 403
    assert client.get("/api/pattern-changes", headers=steward_only).status_code == 403
    r = client.post("/api/pattern-changes/1/decision", headers=steward_only, json={"decision": "REVIEWED"})
    assert r.status_code == 403 and r.json()["detail"]["code"] == "FORBIDDEN"
