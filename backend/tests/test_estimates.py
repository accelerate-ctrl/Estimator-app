"""Estimate lifecycle: snapshots on add, frozen attribution, identical reopen,
revisions that supersede, the override rule, events, and the training view."""
from conftest import TESTER, grant, make_estimate, calculate


def test_create_estimate_creates_revision_1(client, writer):
    body = client.post(
        "/api/estimates", headers=TESTER, json={"estimate_name": "Acme rollout", "client_name": "Acme"}
    ).json()
    assert body["status"] == "DRAFT"
    (rev,) = body["revisions"]
    assert rev["revision_no"] == 1
    assert rev["rule_version"] == "v2.0.0"      # the active rule set (version 2, PLAN.md §49; handoff_v2/docs/13 §11)
    assert rev["capability_release_id"] == 1


def test_creating_an_estimate_needs_only_a_signed_in_zennify_account(client):
    """The `writer` fixture is deliberately absent: this account has never been
    granted anything. It still estimates, because that is what the application
    is for. What it must not do is reach the admin console — asserted below."""
    r = client.post("/api/estimates", headers=TESTER, json={"estimate_name": "x"})
    assert r.status_code == 201


def test_add_line_snapshots_and_freezes_attribution(client, conn, writer, approved):
    _, rev = make_estimate(client)
    line = client.post(
        f"/api/revisions/{rev}/lines", headers=TESTER,
        json={"si_id": "SI-DC-037", "selected_complexity": 2, "quantity": 3},
    ).json()
    assert line["snap_template_name"] == "Identity Resolution Ruleset - Accounts & Households"
    assert [line["snap_level_1_hours"], line["snap_level_2_hours"], line["snap_level_3_hours"]] == [8, 16, 40]
    assert line["snap_assumptions"] is None  # the blank stays blank in the snapshot

    got = client.get(f"/api/revisions/{rev}", headers=TESTER).json()
    (line_out,) = got["lines"]
    caps = line_out["capability_attribution"]
    assert [(c["sub_cap_id"], c["l1_key"], c["l3_id"]) for c in caps] == [("P4C1.4.2", "P4C1.4", "L3-SF-DATA-CLOUD")]
    assert caps[0]["l1_name"] == "Master & Reference Data Management"
    # the direct, reviewed decision (migration 0016): Data Modernization is the
    # primary, and the item also delivers an FSCP capability — two rows, where
    # the catalogue's derivation gave seven led by Agentic Workforce
    offs = line_out["offering_attribution"]
    assert [(o["offering_id"], o["is_primary"], o["mapping_basis"]) for o in offs] == [
        ("OFF-DMOD", True, "DIRECT_LINK"), ("OFF-FSCP", False, "DIRECT_LINK")]
    assert line_out["offering_resolution"]["method"] == "OF_RECORD"   # the mapping of record, whichever rail found the item (PLAN.md §43)
    assert line_out["offering_label"] == "Data Modernization · Customer 360 Golden Record"


def test_line_added_without_approval_freezes_empty_attribution(client, writer):
    _, rev = make_estimate(client)
    line = client.post(f"/api/revisions/{rev}/lines", headers=TESTER, json={"si_id": "SI-DC-037"}).json()
    got = client.get(f"/api/revisions/{rev}", headers=TESTER).json()
    assert got["lines"][0]["capability_attribution"] == []  # nothing approved, nothing attributed
    assert line["snap_source_row_hash"]


def test_reopen_is_identical_after_gsim_change(client, conn, writer):
    _, rev = make_estimate(client)
    client.post(f"/api/revisions/{rev}/lines", headers=TESTER, json={"si_id": "SI-DC-037", "quantity": 3})
    conn.execute(
        "UPDATE gsim.scope_item SET description = 'CHANGED UNDERNEATH', level_2_hours = 17 WHERE si_id = 'SI-DC-037'"
    )
    got = client.get(f"/api/revisions/{rev}", headers=TESTER).json()
    (line,) = got["lines"]
    assert line["snap_description"].startswith("Create Account-based")  # not re-read from gsim
    assert line["snap_level_2_hours"] == 16
    run = calculate(client, rev, TESTER).json()
    assert run["scope_hours"] == 48  # 16 x 3 from the snapshot, not 17


def test_an_override_is_accepted_without_a_reason_and_with_one(client, writer):
    """It used to be refused (OVERRIDE_NEEDS_REASON). Decision D30 (PLAN §52.5, the owner 2026-11-17 and
    2026-11-18): a reason for adjusted hours is optional, "an optional thing to do for record keeping"."""
    _, rev = make_estimate(client)
    line = client.post(f"/api/revisions/{rev}/lines", headers=TESTER, json={"si_id": "SI-DC-037"}).json()
    r = client.patch(f"/api/lines/{line['line_id']}", headers=TESTER, json={"adjusted_hours": 99})
    assert r.status_code == 200
    assert r.json()["adjusted_hours"] == 99 and r.json()["adjustment_reason"] is None
    ok = client.patch(
        f"/api/lines/{line['line_id']}", headers=TESTER,
        json={"adjusted_hours": 99, "adjustment_reason": "client capped the effort"},
    )
    assert ok.status_code == 200
    assert ok.json()["adjusted_hours"] == 99


def test_new_revision_supersedes_and_carries_snapshots(client, writer):
    est, rev1 = make_estimate(client)
    client.post(f"/api/revisions/{rev1}/lines", headers=TESTER, json={"si_id": "SI-DC-037", "quantity": 2})
    rev2 = client.post(f"/api/estimates/{est}/revisions", headers=TESTER).json()
    assert rev2["revision_no"] == 2
    assert len(rev2["lines"]) == 1
    assert rev2["lines"][0]["snap_level_2_hours"] == 16
    statuses = {r["revision_no"]: r["status"] for r in client.get(f"/api/estimates/{est}", headers=TESTER).json()["revisions"]}
    assert statuses == {1: "SUPERSEDED", 2: "DRAFT"}
    r = client.post(f"/api/revisions/{rev1}/lines", headers=TESTER, json={"si_id": "SI-DC-038"})
    assert r.status_code == 409
    assert r.json()["detail"]["code"] == "REVISION_IMMUTABLE"


def test_there_is_no_sign_off_step(client, writer):
    """Submit / Approve / Reject were gated on a role no account was granted, so
    the buttons did nothing. An estimate belongs to the person who built it."""
    est, rev = make_estimate(client)
    for path in (f"/api/revisions/{rev}/submit", f"/api/revisions/{rev}/approve", f"/api/revisions/{rev}/reject"):
        # the SPA fallback answers an unknown path, so a removed POST route is
        # 404 (no such path) or 405 (the fallback is a GET) — never a success
        assert client.post(path, headers=TESTER).status_code in (404, 405), f"{path} should no longer exist"


def test_estimates_are_owner_scoped(client, conn, writer):
    est, _ = make_estimate(client)
    grant(conn, "other@zennify.com")          # any signed-in Zennify account
    other = {"X-Dev-User": "other@zennify.com"}
    assert client.get(f"/api/estimates/{est}", headers=other).status_code == 403
    assert client.get("/api/estimates", headers=other).json()["estimates"] == []
    assert client.get("/api/estimates", headers=other, params={"scope": "all"}).status_code == 403


def test_every_change_appends_an_insight_event(client, conn, writer):
    est, rev = make_estimate(client)
    line = client.post(f"/api/revisions/{rev}/lines", headers=TESTER, json={"si_id": "SI-DC-037"}).json()
    client.patch(f"/api/lines/{line['line_id']}", headers=TESTER, json={"selected_complexity": 3, "quantity": 2})
    client.delete(f"/api/lines/{line['line_id']}", headers=TESTER)
    types = [r["event_type"] for r in conn.execute(
        "SELECT event_type FROM insight.estimate_event WHERE estimate_id = %s ORDER BY event_id", (est,)
    ).fetchall()]
    assert types == ["ESTIMATE_CREATED", "REVISION_CREATED", "LINE_ADDED",
                     "LINE_TIER_CHANGED", "LINE_QTY_CHANGED", "LINE_REMOVED"]


def test_one_saved_line_is_one_training_row(client, conn, writer):
    est, rev = make_estimate(client)
    client.post(f"/api/revisions/{rev}/lines", headers=TESTER,
                json={"si_id": "SI-DC-037", "selected_complexity": 2, "quantity": 3})
    # The view HMACs the owner with a per-deployment key, so a reader has to
    # supply one (migration 0014). Without it owner_hash is NULL by design —
    # visibly empty rather than quietly falling back to a digest anyone could
    # reverse against auth.app_user, which is what it used to be.
    conn.execute("SELECT set_config('estimator.dataset_pepper', 'a-test-key', true)")
    rows = conn.execute(
        "SELECT * FROM insight.v_training_line WHERE estimate_id = %s", (est,)
    ).fetchall()
    assert len(rows) == 1
    row = rows[0]
    assert row["resolved_hours"] == row["snap_level_2_hours"] * 3
    assert row["owner_hash"] != "tester@zennify.com" and len(row["owner_hash"]) == 64
    # not the bare digest of the address, which the staff list makes reversible
    bare = conn.execute(
        "SELECT encode(sha256(convert_to('tester@zennify.com','UTF8')),'hex') AS h").fetchone()["h"]
    assert row["owner_hash"] != bare
    assert "client_name" not in row and "owner_user_id" not in row


def test_signing_in_is_all_it_takes_to_estimate(client, conn):
    """The defect this replaces: WRITERS demanded ESTIMATOR, GSIM_STEWARD or
    ADMIN, and roles are granted by an Administrator — so a colleague who signed
    in for the first time held nothing and could not create an estimate, while
    an Administrator could. Building estimates is what the application is for."""
    grant(conn, "newcomer@zennify.com")            # authenticated, no roles at all
    who = {"X-Dev-User": "newcomer@zennify.com"}
    assert client.get("/api/me", headers=who).json()["roles"] == []

    est = client.post("/api/estimates", headers=who,
                      json={"estimate_name": "First estimate", "client_name": "A client"})
    assert est.status_code == 201
    rev = est.json()["revisions"][0]["revision_id"]

    assert client.post(f"/api/revisions/{rev}/lines", headers=who,
                       json={"si_id": "SI-DC-037", "quantity": 2}).status_code == 201
    assert calculate(client, rev, who).status_code == 200
    assert client.get(f"/api/revisions/{rev}", headers=who).json()["lines"][0]["si_id"] == "SI-DC-037"


def test_the_admin_console_is_still_closed_to_that_account(client, conn):
    grant(conn, "newcomer2@zennify.com")
    who = {"X-Dev-User": "newcomer2@zennify.com"}
    for path in ("/api/admin/users", "/api/mapping/pending", "/api/candidates",
                 "/api/admin/scope-items", "/api/audit", "/api/data-quality"):
        assert client.get(path, headers=who).status_code == 403, f"{path} must stay closed"


def test_a_quantity_may_be_fractional(client, writer):
    _, rev = make_estimate(client)
    line = client.post(f"/api/revisions/{rev}/lines", headers=TESTER,
                       json={"si_id": "SI-DC-037", "quantity": 1.5}).json()
    assert float(line["quantity"]) == 1.5
    patched = client.patch(f"/api/lines/{line['line_id']}", headers=TESTER, json={"quantity": 0.25})
    assert patched.status_code == 200 and float(patched.json()["quantity"]) == 0.25


# ---------------- deleting one saved by accident ----------------

def test_an_estimate_saved_by_accident_can_be_deleted(client, conn, writer):
    est, rev = make_estimate(client, name="Saved by accident")
    client.post(f"/api/revisions/{rev}/lines", headers=TESTER, json={"si_id": "SI-DC-037", "quantity": 2})
    calculate(client, rev, TESTER)
    client.post(f"/api/revisions/{rev}/export", headers=TESTER)

    gone = client.delete(f"/api/estimates/{est}", headers=TESTER)
    assert gone.status_code == 200
    assert gone.json()["revisions"] == 1 and gone.json()["lines"] == 1
    assert client.get(f"/api/estimates/{est}", headers=TESTER).status_code == 404
    assert all(e["estimate_id"] != str(est) for e in client.get("/api/estimates", headers=TESTER).json()["estimates"])

    # the journal is decoupled from the estimate by design, so what was done
    # stays on the record for the pattern layer even though the estimate is gone
    events = conn.execute(
        "SELECT count(*) AS n FROM insight.estimate_event WHERE estimate_id = %s", (est,)
    ).fetchone()["n"]
    assert events > 0
    audited = conn.execute(
        "SELECT detail FROM audit.audit_event WHERE action = 'DELETE_ESTIMATE' AND entity_id = %s", (str(est),)
    ).fetchone()
    assert audited["detail"]["estimate_name"] == "Saved by accident"


def test_only_the_person_who_built_it_may_delete_it(client, conn, writer):
    est, _ = make_estimate(client)
    grant(conn, "someone.else@zennify.com")
    r = client.delete(f"/api/estimates/{est}", headers={"X-Dev-User": "someone.else@zennify.com"})
    assert r.status_code == 403
    assert client.get(f"/api/estimates/{est}", headers=TESTER).status_code == 200


def test_deleting_an_estimate_a_candidate_came_from_is_refused(client, conn, writer):
    est, rev = make_estimate(client)
    line = client.post(
        f"/api/revisions/{rev}/lines/custom", headers=TESTER,
        json={"template_name": "Something bespoke", "platform": "Data Cloud", "group": "Custom",
              "description": "d", "role": "Consultant",
              "level_1_hours": 1, "level_2_hours": 2, "level_3_hours": 3},
    ).json()
    grant(conn, "tester@zennify.com", "GSIM_STEWARD", "ADMIN")   # the library is the admin layer's
    promoted = client.post(f"/api/lines/{line['line_id']}/promote", headers=TESTER, json={})
    assert promoted.status_code == 201, promoted.text

    r = client.delete(f"/api/estimates/{est}", headers=TESTER)
    assert r.status_code == 409
    assert r.json()["detail"]["code"] == "ESTIMATE_STILL_REFERENCED"
    # archiving is the way out, and it keeps the record
    assert client.post(f"/api/estimates/{est}/archive", headers=TESTER).json()["status"] == "ARCHIVED"


def test_an_archived_estimate_may_still_be_deleted(client, writer):
    est, _ = make_estimate(client)
    client.post(f"/api/estimates/{est}/archive", headers=TESTER)
    assert client.delete(f"/api/estimates/{est}", headers=TESTER).status_code == 200


# ---------------- an estimate with no saved lines is not an estimate ----------------
#
# The workspace writes an estimate the moment it opens, because the catalogue,
# the import and the line endpoints all need a revision to write against. The
# product owner's rule for the home list is the honest one: it holds estimates
# that have lines and were saved.

def test_the_list_holds_only_estimates_that_have_saved_lines(client, writer, approved):
    empty_id, _ = make_estimate(client, name="Opened and abandoned")
    built_id, built_rev = make_estimate(client, name="Actually built")
    client.post(
        f"/api/revisions/{built_rev}/lines", headers=TESTER,
        json={"si_id": "SI-DC-037", "selected_complexity": 2, "quantity": 1},
    )

    listed = client.get("/api/estimates", headers=TESTER).json()["estimates"]
    ids = {e["estimate_id"] for e in listed}
    assert built_id in ids, "an estimate with a saved line belongs on the list"
    assert empty_id not in ids, "an estimate opened and never built does not"

    # HIDDEN IS NOT DESTROYED, and the difference matters: creating another
    # estimate must never reach back and delete one whose workspace is still
    # open. An earlier draft of this reclaimed empties on every create, and this
    # assertion is what caught it — the abandoned estimate is still addressable
    # by whoever holds its id, so a Save in that tab still lands.
    assert client.get(f"/api/estimates/{empty_id}", headers=TESTER).status_code == 200


def test_leaving_an_untouched_estimate_deletes_it(client, writer, approved):
    """The one safe moment to take an empty estimate back is when the person
    walks out of it — an explicit act, on a workspace they have just left. The
    interface calls the ordinary delete, so ownership and the deletion blockers
    apply exactly as they do anywhere else."""
    empty_id, _ = make_estimate(client, name="Walked out of")
    assert client.delete(f"/api/estimates/{empty_id}", headers=TESTER).status_code == 200
    assert client.get(f"/api/estimates/{empty_id}", headers=TESTER).status_code == 404


def test_an_estimate_with_a_line_is_listed_again_after_the_line_is_saved(client, writer, approved):
    """The rule is about what is saved, not about the order things happened in:
    an estimate that was invisible while empty appears the moment it has scope."""
    est, rev = make_estimate(client, name="Filled in later")
    assert est not in {e["estimate_id"] for e in client.get("/api/estimates", headers=TESTER).json()["estimates"]}
    client.post(
        f"/api/revisions/{rev}/lines", headers=TESTER,
        json={"si_id": "SI-DC-037", "selected_complexity": 2, "quantity": 1},
    )
    assert est in {e["estimate_id"] for e in client.get("/api/estimates", headers=TESTER).json()["estimates"]}
