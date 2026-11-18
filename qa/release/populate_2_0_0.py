"""Populate the rehearsal database as release 2.0.0 leaves one: synthetic estimates made through the
2.0.0 API (its own code), calculated on the rule set that release seeded (`v2.0.0`: the list of Solution
Architect scope labels, no `ratioRoles.bands`).

    python qa/release/populate_2_0_0.py <worktree of release 2.0.0> <output json>

Run with PGDATABASE pointing at the rehearsal database. Every estimate is synthetic; the one library
item used (SI-MC-003, a Solution Architect item of the master) is read from the database, not typed.
"""
import json
import os
import sys

sys.path.insert(0, os.path.join(sys.argv[1], "backend"))
from fastapi.testclient import TestClient  # noqa: E402
from app.main import create_app  # noqa: E402

OWNERS = [{"X-Dev-User": f"release.estimator{i}@zennify.com"} for i in (1, 2)]
J = {"Content-Type": "application/json"}
MEDIUM = {"overall_complexity": "Medium", "risk_level": "Medium", "new_logo": False, "delivery_location": "Onshore"}
out = {}

with TestClient(create_app()) as c:
    def custom(rev, owner, name, platform, role, hours):
        r = c.post(f"/api/revisions/{rev}/lines/custom", headers={**owner, **J}, json={
            "template_name": name, "platform": platform, "role": role, "level_1_hours": hours, "level_2_hours": hours, "level_3_hours": hours,
            "selected_complexity": 2, "quantity": 1, "estimating_factor": "Fixed Estimate"})
        assert r.status_code == 201, r.text
        return r.json()

    def make(name, owner, lines, settings=MEDIUM, calculate=True, library=()):
        e = c.post("/api/estimates", headers={**owner, **J}, json={"estimate_name": name, "client_name": "Synthetic client"})
        assert e.status_code == 201, e.text
        e = e.json()
        rev = e["revisions"][0]["revision_id"]
        made = [custom(rev, owner, *line) for line in lines]
        for si in library:
            r = c.post(f"/api/revisions/{rev}/lines", headers={**owner, **J}, json={"si_id": si})
            assert r.status_code == 201, r.text
            made.append(r.json())
        r = c.put(f"/api/revisions/{rev}/settings", headers={**owner, **J}, json=settings)
        assert r.status_code == 200, r.text
        if calculate:
            r = c.post(f"/api/revisions/{rev}/calculate", headers=owner)
            assert r.status_code == 200, r.text
        out[name] = {"estimate_id": e["estimate_id"], "revision_id": rev, "owner": owner["X-Dev-User"]}
        return e["estimate_id"], rev, made

    FSC, MC = "Financial Services Cloud", "Marketing Cloud"
    # the worked estimate: two build lanes
    make("Release synthetic: worked", OWNERS[0], [("Synthetic development work", FSC, "Developer", 320), ("Synthetic configuration work", FSC, "Consultant", 160)])
    # scope lines with the role Solution Architect, one custom and one of the library: under 2.0.0 they staff a row (decision D12)
    make("Release synthetic: architect lines", OWNERS[1], [("Synthetic development work", MC, "Developer", 160), ("Synthetic architecture", MC, "Solution Architect", 400)],
         library=("SI-MC-003",))
    # an adjusted library line, with its reason (2.0.0 requires one)
    _e, rev, lines = make("Release synthetic: adjusted", OWNERS[0], [("Synthetic development work", FSC, "Developer", 200)], library=("SI-MC-003",), calculate=False)
    r = c.patch(f"/api/lines/{lines[-1]['line_id']}", headers={**OWNERS[0], **J}, json={"adjusted_hours": 12, "adjustment_reason": "synthetic reason"})
    assert r.status_code == 200, r.text
    assert c.post(f"/api/revisions/{rev}/calculate", headers=OWNERS[0]).status_code == 200
    # a frozen revision: revision 1 calculated, revision 2 opened (1 is superseded) and calculated
    est, _rev1, _ = make("Release synthetic: revised", OWNERS[1], [("Synthetic development work", FSC, "Developer", 400)])
    r = c.post(f"/api/estimates/{est}/revisions", headers=OWNERS[1])
    assert r.status_code == 201, r.text
    rev2 = r.json()["revision_id"]
    assert c.post(f"/api/revisions/{rev2}/calculate", headers=OWNERS[1]).status_code == 200
    out["Release synthetic: revised"]["revision_2"] = rev2
    # Change Management hours only: 2.0.0 prices it; the gates of 2.1.0 do not (no build hours)
    make("Release synthetic: no build hours", OWNERS[0], [("Synthetic change work", "Change Management", "Change Management Consultant", 60)])
    # archived, and never calculated
    est, _, _ = make("Release synthetic: archived", OWNERS[1], [("Synthetic development work", FSC, "Developer", 100)])
    assert c.post(f"/api/estimates/{est}/archive", headers=OWNERS[1]).status_code == 200
    make("Release synthetic: never calculated", OWNERS[0], [("Synthetic development work", FSC, "Developer", 100)], calculate=False)

json.dump(out, open(sys.argv[2], "w"), indent=1)
print(json.dumps({name: v["revision_id"] for name, v in out.items()}, indent=1))
