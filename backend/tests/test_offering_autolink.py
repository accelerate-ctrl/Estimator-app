"""AC-B05 / AC-B11 — linking a new Scope Item (contract AC-11..AC-15, and publication).

The linker reads its precedent from the APPROVED decisions (the `approved`
fixture simulates the owner's approval of the reference set) and the routing
rule decides the offering. The 30 hand-written new-item cases are the
contract's own acceptance cases; publication is where the linker runs for real.
"""
import csv
from pathlib import Path

import pytest

from app.offering_link import autolink
from conftest import make_estimate

SOURCE = Path(__file__).resolve().parents[2] / "handoff" / "sources" / "offering_map" / "MAP-2026-10-05-v2"


def _cases():
    with (SOURCE / "new_item_cases.csv").open(newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


@pytest.fixture
def linker(conn, approved):
    return autolink.AutoLinker.from_db(conn)


def test_ac11_the_thirty_new_items_get_their_expected_outcome(conn, linker):
    fails = []
    for c in _cases():
        o = linker.link(conn, c["platform"], c["group"], c["template"], c["description"])
        if c["expected_status"] == "REVIEW":
            ok = o.action == "REVIEW"
        else:
            ok = o.status == c["expected_status"] and (c["expected_status"] != "PRODUCTISED" or o.offering_id == c["expected_offering"])
        if not ok:
            fails.append((c["case_id"], c["expected_status"], c["expected_offering"], o.status, o.offering_id, o.action))
    assert not fails, fails


def test_ac12_a_forbidden_offering_is_never_returned(conn, linker):
    for c in _cases():
        o = linker.link(conn, c["platform"], c["group"], c["template"], c["description"])
        forbidden = [f for f in (c["forbidden_offerings"] or "").split("|") if f]
        assert o.offering_id not in forbidden, (c["case_id"], o.as_dict())


def test_ac13_an_unknown_platform_goes_to_review_with_no_offering(conn, linker):
    o = linker.link(conn, "Tableau", "Dashboards", "Executive Dashboard", "Build a Tableau dashboard")
    assert o.action == "REVIEW" and o.offering_id is None and o.status is None


def test_ac14_deterministic(conn, linker):
    c = _cases()[0]
    a = linker.link(conn, c["platform"], c["group"], c["template"], c["description"]).as_dict()
    b = linker.link(conn, c["platform"], c["group"], c["template"], c["description"]).as_dict()
    assert a == b


def test_ac15_output_contract(conn, linker):
    for c in _cases():
        o = linker.link(conn, c["platform"], c["group"], c["template"], c["description"]).as_dict()
        assert set(o) >= {"status", "offering_id", "capability_id", "gap_cluster_id", "rule_id", "confidence", "action", "reason"}
        assert 0.0 <= o["confidence"] <= 1.0
        assert o["action"] in {"AUTO_LINK", "AUTO_OFFERING_CONFIRM_CAPABILITY", "REVIEW"}
        if o["status"] == "PRODUCTISED" and o["action"] != "REVIEW":
            assert o["capability_id"].startswith(o["offering_id"] + ".")
        if o["status"] == "GAP":
            assert o["offering_id"] is None and o["gap_cluster_id"]


def test_the_worked_examples_in_the_plan(conn, linker):
    """PLAN.md §31.2.8 (d), as run here."""
    o = linker.link(conn, "Data Cloud", "Identity Resolution", "Member 360 Household Roll-up",
                    "Build a household roll-up of member accounts across cores with match rules on address and shared account ownership")
    assert (o.status, o.offering_id, o.capability_id, o.rule_id, o.action) == ("PRODUCTISED", "OFF-DMOD", "OFF-DMOD.D01", "R06", "AUTO_LINK")
    o = linker.link(conn, "Financial Services Cloud", "Salesforce Org Setup", "Permission Set Groups by Persona",
                    "Create permission set groups per user persona and assign them to users.")
    assert (o.status, o.offering_id, o.action) == ("ENABLING", None, "AUTO_LINK")
    o = linker.link(conn, "Financial Services Cloud", "Shield", "Shield Event Monitoring Dashboards",
                    "Configure Shield event monitoring and transaction security policies for login anomalies.")
    assert (o.status, o.gap_cluster_id, o.action) == ("GAP", "GC-SEC", "AUTO_LINK")
    o = linker.link(conn, "Financial Services Cloud", "Case Management", "Case Auto-Close Rules",
                    "Configure rules that close service cases automatically after customer inactivity and notify the customer.")
    assert (o.status, o.offering_id, o.rule_id, o.action) == ("PRODUCTISED", "OFF-CCM", "R07", "REVIEW")


def test_with_nothing_approved_the_linker_has_no_precedent_and_asks(conn):
    """Before the owner approves the reference, publication cannot place an
    item: the linker says so rather than guessing from an empty set."""
    linker = autolink.AutoLinker.from_db(conn)
    o = linker.link(conn, "Data Cloud", "Identity Resolution", "Member 360", "household roll-up")
    assert o.action == "REVIEW" and o.status is None and "Platform not in the linked library" in o.reason


# ---------------- publication writes the decision (AC-B11) ----------------

def _publish_custom(client, steward, rev, template, description, group="Identity Resolution", platform="Data Cloud"):
    custom = client.post(f"/api/revisions/{rev}/lines/custom", headers=steward, json={
        "template_name": template, "platform": platform, "group": group, "description": description,
        "role": "Consultant", "level_1_hours": 2, "level_2_hours": 4, "level_3_hours": 8}).json()
    candidate = client.post(f"/api/lines/{custom['line_id']}/promote", headers=steward, json={}).json()
    client.post(f"/api/candidates/{candidate['candidate_id']}/review", headers=steward, json={"decision": "APPROVE"})
    return client.post(f"/api/candidates/{candidate['candidate_id']}/publish", headers=steward).json()


def test_ac_b11_publication_auto_links_a_confident_item_for_a_person_to_confirm(client, conn, writer, steward, approved):
    _, rev = make_estimate(client, headers=steward)
    published = _publish_custom(client, steward, rev, "Member 360 Household Roll-up",
                                "Build a household roll-up of member accounts across cores with match rules on address and shared account ownership")
    link = published["offering_link"]
    assert link["written"] is True and link["action"] == "AUTO_LINK"
    assert (link["status"], link["offering_id"], link["rule_id"]) == ("PRODUCTISED", "OFF-DMOD", "R06")
    row = conn.execute("SELECT * FROM mapping.scope_item_offering_link WHERE si_id = %s", (published["si_id"],)).fetchone()
    assert row["mapping_status"] == "APPROVED" and row["origin"] == "AUTOLINK" and row["reviewed_by"] == "autolink"
    assert row["method"] == "AUTO_LINK" and row["capability_confirmed"] is True and row["rule_id"] == "R06"
    assert row["mapping_version"].startswith("AUTOLINK-v1@MAP-2026-10-05-v2")
    assert "nearest SI-DC-037" in row["rationale"]
    # on the rail at once, marked automatic; the Steward's queue sees it
    assert published["si_id"] in client.get("/api/offerings/OFF-DMOD/scope-items", headers=steward).json()["si_ids"]
    card = client.get(f"/api/scope-items/{published['si_id']}", headers=steward).json()
    assert card["offering_ids"] == ["OFF-DMOD"] and card["auto_unconfirmed"] is True
    unconfirmed = client.get("/api/offering-review/items", headers=steward, params={"state": "UNCONFIRMED"}).json()
    assert published["si_id"] in {i["si_id"] for i in unconfirmed["items"]}
    # audited, never silent
    audit = conn.execute("SELECT detail FROM audit.audit_event WHERE action = 'AUTOLINK_SCOPE_ITEM' AND entity_id = %s", (published["si_id"],)).fetchone()
    assert audit["detail"]["action"] == "AUTO_LINK" and audit["detail"]["offering_id"] == "OFF-DMOD"


def test_ac_b11_a_low_confidence_item_is_proposed_and_reaches_no_rail(client, conn, writer, steward, approved):
    _, rev = make_estimate(client, headers=steward)
    published = _publish_custom(client, steward, rev, "Case Auto-Close Rules",
                                "Configure rules that close service cases automatically after customer inactivity and notify the customer.",
                                group="Case Management", platform="Financial Services Cloud")
    link = published["offering_link"]
    assert link["action"] == "REVIEW" and link["written"] is True and link["mapping_status"] == "PROPOSED"
    assert link["offering_id"] == "OFF-CCM"   # the suggestion is pre-filled for the reviewer
    assert published["si_id"] not in client.get("/api/offerings/OFF-CCM/scope-items", headers=steward).json()["si_ids"]
    card = client.get(f"/api/scope-items/{published['si_id']}", headers=steward).json()
    assert card["offering_ids"] is None and card["offering_link_state"] == "PROPOSED"
    pending = client.get("/api/offering-review/items", headers=steward, params={"state": "PROPOSED"}).json()
    assert published["si_id"] in {i["si_id"] for i in pending["items"]}


def test_ac_b11_an_enabling_item_inherits_what_its_nearest_precedent_enables(client, conn, writer, steward, approved):
    _, rev = make_estimate(client, headers=steward)
    published = _publish_custom(client, steward, rev, "Permission Set Groups by Persona",
                                "Create permission set groups per user persona and assign them to users.",
                                group="Salesforce Org Setup", platform="Financial Services Cloud")
    assert published["offering_link"]["status"] == "ENABLING" and published["offering_link"]["action"] == "AUTO_LINK"
    enables = conn.execute(
        "SELECT gtm_offering_id FROM mapping.scope_item_offering_link_secondary WHERE si_id = %s AND link_type = 'ENABLES' ORDER BY 1",
        (published["si_id"],)).fetchall()
    assert enables, "an enabling item enables the offerings its precedent does"
    body = client.get(f"/api/scope-items/{published['si_id']}/offerings", headers=steward).json()
    assert body["offerings"] == [] and body["decision"]["link_status"] == "ENABLING"


def test_publication_never_overwrites_an_existing_decision(conn, approved):
    out = autolink.apply(conn, "SI-DC-037", "test")
    assert out == {"si_id": "SI-DC-037", "action": "ALREADY_LINKED", "written": False}
