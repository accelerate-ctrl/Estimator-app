"""VIS-001..004 of handoff_v2/docs/13 §9: cost, cost rates and the margin before contingency reach
only ADMIN and MARGIN_VIEWER, on every surface that carries a full estimate; the gross margin
reaches every estimator; an estimate stays its owner's. Analytics (VIS-003) is proven in
test_v2_analytics.py once Phase 7 adds the routes."""
from decimal import Decimal as D

from conftest import TESTER, grant, calculate
from test_mcp import bearer, rpc
from test_v2_api import MARGIN_VIEWER, build, margin_viewer  # noqa: F401 (fixture)

# cost and cost rates reach only ADMIN and MARGIN_VIEWER; the margin does not belong here any more: it is
# served to every estimator without contingency and with it (PLAN §52.7, CLAUDE.md as amended, REF-009)
COST_KEYS = {"cost", "cost_rate"}
TRIED = {"complexity": "High", "risk": "High", "new_logo": True, "location": "Offshore"}


def keys_of(obj, found=None):
    """Every key anywhere in a JSON payload."""
    found = set() if found is None else found
    if isinstance(obj, dict):
        for k, v in obj.items():
            found.add(k)
            keys_of(v, found)
    elif isinstance(obj, list):
        for v in obj:
            keys_of(v, found)
    return found


def _mcp_get_revision(client, email, rev):
    body = rpc(client, bearer(client, email=email), "tools/call", {"name": "get_revision", "arguments": {"revision_id": str(rev)}}).json()
    assert body["result"].get("isError") is not True, body
    return body["result"]["structuredContent"]


def test_vis_001_an_estimator_sees_no_cost_anywhere_but_keeps_the_gross_margin(client, conn, writer):
    est, rev = build(client, "G-LT01")
    calc = calculate(client, rev, TESTER).json()
    payload = client.get(f"/api/revisions/{rev}", headers=TESTER).json()
    tried = client.post(f"/api/revisions/{rev}/try", headers=TESTER, json=TRIED).json()
    connector = _mcp_get_revision(client, "tester@zennify.com", rev)
    for name, body in (("calculate", calc), ("get", payload), ("try", tried), ("connector", connector)):
        assert not (keys_of(body) & COST_KEYS), (name, keys_of(body) & COST_KEYS)
    fe = payload["full_estimate"]
    assert fe["totals"]["margin"] is not None and D(str(fe["totals"]["margin"])) == D("0.6247")
    # both margins for an estimator with no role: G-LT01's (416,400 − 164,110) ÷ 416,400 = 0.605884 without contingency (the independent file)
    assert D(str(fe["totals"]["margin_before_contingency"])) == D("0.6059")
    assert D(str(calc["full_estimate"]["totals"]["margin_before_contingency"])) == D("0.6059") and fe["include_contingency"] is False
    assert all("bill_rate" in r and "revenue" in r for r in fe["rows"])
    assert tried["tried"]["totals"]["margin"] is not None and "margin" in tried["delta"]["totals"]


def test_vis_002_a_margin_viewer_and_an_administrator_see_every_cost_field_equal_to_the_run(client, conn, writer, margin_viewer):
    grant(conn, "admin.viewer@zennify.com", "ADMIN", "ESTIMATOR")
    for who in (MARGIN_VIEWER, {"X-Dev-User": "admin.viewer@zennify.com"}):
        est, rev = build(client, "G-LT01", headers=who)
        run_id = calculate(client, rev, who).json()["run_id"]
        fe = client.get(f"/api/revisions/{rev}", headers=who).json()["full_estimate"]
        stored = conn.execute("SELECT cost, margin_before_contingency FROM estimate.calculation_result WHERE run_id = %s", (run_id,)).fetchone()
        assert D(str(fe["totals"]["cost"])) == stored["cost"] and D(str(fe["totals"]["margin_before_contingency"])) == stored["margin_before_contingency"]
        rows = {r["row_key"]: r for r in conn.execute("SELECT row_key, cost_rate, cost FROM estimate.staffing_row WHERE run_id = %s", (run_id,)).fetchall()}
        assert len(rows) == len(fe["rows"])
        for r in fe["rows"]:
            assert D(str(r["cost_rate"])) == rows[r["row_key"]]["cost_rate"] and D(str(r["cost"])) == rows[r["row_key"]]["cost"]
        lines = {l["line_id"]: l["cost"] for l in conn.execute("SELECT line_id::text AS line_id, cost FROM estimate.line_allocation WHERE run_id = %s", (run_id,)).fetchall()}
        assert all(D(str(l["cost"])) == lines[l["line_id"]] for l in fe["lines"])
        assert D(str(fe["totals"]["cost"])) == 164110
        connector = _mcp_get_revision(client, who["X-Dev-User"], rev)
        assert D(str(connector["full_estimate"]["totals"]["cost"])) == stored["cost"]


def test_vis_003_try_changes_and_the_calculate_response_follow_the_same_rule(client, conn, writer, margin_viewer):
    est, rev = build(client, "G-T02", headers=MARGIN_VIEWER)
    calc = calculate(client, rev, MARGIN_VIEWER).json()
    assert COST_KEYS <= keys_of(calc["full_estimate"])
    tried = client.post(f"/api/revisions/{rev}/try", headers=MARGIN_VIEWER, json=TRIED).json()
    assert COST_KEYS <= keys_of(tried["tried"]) and COST_KEYS <= keys_of(tried["current"])
    assert tried["delta"]["totals"]["cost"] is not None and tried["delta"]["totals"]["margin_before_contingency"] is not None
    # the same lines seen by their owner who is a plain estimator
    est2, rev2 = build(client, "G-T02")
    calc2 = calculate(client, rev2, TESTER).json()
    tried2 = client.post(f"/api/revisions/{rev2}/try", headers=TESTER, json=TRIED).json()
    assert not (keys_of(calc2) & COST_KEYS) and not (keys_of(tried2) & COST_KEYS)
    # the figures that both may see agree
    assert calc2["full_estimate"]["totals"]["revenue_with_contingency"] == calc["full_estimate"]["totals"]["revenue_with_contingency"]
    assert tried2["tried"]["totals"]["margin"] == tried["tried"]["totals"]["margin"]


def test_vis_004_an_estimate_stays_its_owners(client, conn, writer, margin_viewer):
    est, rev = build(client, "G-T02")
    calculate(client, rev, TESTER)
    # a margin viewer who does not own the estimate sees nothing of it, cost included
    assert client.get(f"/api/revisions/{rev}", headers=MARGIN_VIEWER).status_code == 403
    assert client.post(f"/api/revisions/{rev}/try", headers=MARGIN_VIEWER, json=TRIED).status_code == 403
    assert client.post(f"/api/revisions/{rev}/lines/clear", headers=MARGIN_VIEWER, json={"confirm": True}).status_code == 403
    assert client.post(f"/api/revisions/{rev}/export", headers=MARGIN_VIEWER).status_code == 403
    assert len(client.get(f"/api/revisions/{rev}", headers=TESTER).json()["lines"]) == 2
    assert all(e["estimate_id"] != est for e in client.get("/api/estimates", headers=MARGIN_VIEWER).json()["estimates"])
