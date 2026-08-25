"""GSIM catalogue reads: filters, cards, search, trace."""
from conftest import TESTER


def test_all_published_items_are_387(client):
    r = client.get("/api/scope-items?limit=1", headers=TESTER)
    assert r.status_code == 200
    assert r.json()["total"] == 387


def test_platform_rail_returns_the_identity_resolution_group(client):
    r = client.get(
        "/api/scope-items", headers=TESTER,
        params={"platform": "Data Cloud", "group": "Identity Resolution"},
    )
    body = r.json()
    ids = [i["si_id"] for i in body["items"]]
    assert body["total"] == 4
    assert ids == ["SI-DC-037", "SI-DC-038", "SI-DC-039", "SI-DC-040"]


def test_source_fields_are_verbatim_with_blanks(client):
    item = client.get("/api/scope-items/SI-DC-037", headers=TESTER).json()
    assert item["template_name"] == "Identity Resolution Ruleset - Accounts & Households"
    assert item["role_name"] == "Consultant"
    assert [item["level_1_hours"], item["level_2_hours"], item["level_3_hours"]] == [8, 16, 40]
    assert item["estimating_factor"] == "Fixed Estimate"
    assert item["assumptions"] is None  # legitimate blank stays blank


def test_two_rails_at_once_is_rejected(client):
    r = client.get("/api/scope-items", headers=TESTER, params={"platform": "Data Cloud", "l1": "P4C1.4"})
    assert r.status_code == 422
    assert r.json()["detail"]["code"] == "ONE_RAIL_AT_A_TIME"


def test_search_matches_template_name(client):
    r = client.get("/api/scope-items", headers=TESTER, params={"q": "Identity Resolution Ruleset"})
    ids = {i["si_id"] for i in r.json()["items"]}
    assert "SI-DC-037" in ids


def test_search_matches_scoping_questions(client):
    r = client.get(
        "/api/scope-items", headers=TESTER,
        params={"q": "Does FSC already maintain households"},
    )
    assert [i["si_id"] for i in r.json()["items"]] == ["SI-DC-037"]


def test_search_treats_like_wildcards_as_literals(client):
    # exactly two items contain a literal '%' in their searchable text; a bare
    # '%' must match those two, not all 387
    assert client.get("/api/scope-items", headers=TESTER, params={"q": "%"}).json()["total"] == 2
    assert client.get("/api/scope-items", headers=TESTER, params={"q": "___"}).json()["total"] == 0


def test_capability_rail_is_empty_before_approval(client):
    r = client.get("/api/scope-items", headers=TESTER, params={"l1": "P4C1.4"})
    assert r.json()["total"] == 0


def test_platform_rail_tree_counts_are_distinct_items(client):
    r = client.get("/api/scope-items/platforms", headers=TESTER)
    platforms = {p["platform_name"]: p for p in r.json()["platforms"]}
    assert len(platforms) == 10
    assert sum(p["item_count"] for p in platforms.values()) == 387
    groups = {g["group_name"]: g["item_count"] for g in platforms["Data Cloud"]["groups"]}
    assert groups["Identity Resolution"] == 4


def test_unknown_item_is_404(client):
    r = client.get("/api/scope-items/SI-XX-999", headers=TESTER)
    assert r.status_code == 404
