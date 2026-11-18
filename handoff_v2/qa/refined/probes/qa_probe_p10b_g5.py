"""QA probe P10b item 6: the four adjusting factors on the server (gate G5) on each way in."""
from conftest import TESTER, make_estimate
from refined_estimates import PLATFORM, SETTINGS, add_line, calculate
def test_g5(client, conn, writer):
    g = lambda r: [(x["id"], x["ok"]) for x in (r.json().get("detail") or {}).get("gates", []) if not x["ok"]]
    est, rev = make_estimate(client, name="G5"); add_line(client, rev, "Dev", "Developer", 200)
    r = client.post(f"/api/revisions/{rev}/calculate", headers=TESTER); print("\ncalculate, no body:", r.status_code, g(r))
    r = client.post(f"/api/revisions/{rev}/calculate", headers=TESTER, json={"complexity": "Medium"}); print("calculate, one of four:", r.status_code, g(r), r.text[:120])
    r = client.put(f"/api/revisions/{rev}/settings", headers=TESTER, json={"overall_complexity": "High", "risk_level": "Low", "new_logo": True, "delivery_location": "Offshore"}); print("PUT settings before any calculation:", r.status_code, r.text[:150])
    r = client.post(f"/api/revisions/{rev}/calculate", headers=TESTER); print("calculate, no body, after PUT settings:", r.status_code, g(r))
    r = client.post(f"/api/revisions/{rev}/try", headers=TESTER, json=SETTINGS); print("try (if the route exists):", r.status_code, r.text[:100])
    r = calculate(client, rev); print("calculate with the four:", r.status_code)
    copy = client.post(f"/api/estimates/{est}/revisions", headers=TESTER).json(); rev2 = copy.get("revision_id") or copy["revisions"][-1]["revision_id"]
    j = client.get(f"/api/revisions/{rev2}", headers=TESTER).json(); print("new revision: G5", [x["ok"] for x in j["gates"] if x["id"] == "G5"], "| full_estimate carried:", bool(j.get("full_estimate")))
    r = client.post(f"/api/revisions/{rev2}/calculate", headers=TESTER); print("new revision, calculate with no body:", r.status_code, g(r))
