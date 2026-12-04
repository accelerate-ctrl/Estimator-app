"""The artifact prototype's store (PLAN.md §55, migration 0029): a person's documents, kept whole and
served to that person and nobody else."""
from conftest import TESTER

OTHER = {"X-Dev-User": "someone.else@zennify.com"}
DOC = {"id": "d1", "name": "Pilot", "lines": [{"id": "l1", "platform": "Data Cloud", "role": "Consultant", "levels": [8, 16, 24]}],
       "deal": {"complexity": "Low", "risk": "Low", "newLogo": False, "location": "Onshore"}}


def test_a_document_is_saved_whole_and_read_back(client):
    assert client.get("/api/prototype/estimates", headers=TESTER).json() == {"estimates": []}
    saved = client.put("/api/prototype/estimates/d1", json={"body": DOC}, headers=TESTER)
    assert saved.status_code == 200 and saved.json()["doc_id"] == "d1"
    rows = client.get("/api/prototype/estimates", headers=TESTER).json()["estimates"]
    assert [r["doc_id"] for r in rows] == ["d1"] and rows[0]["body"] == DOC


def test_saving_again_replaces_the_document(client):
    client.put("/api/prototype/estimates/d1", json={"body": DOC}, headers=TESTER)
    client.put("/api/prototype/estimates/d1", json={"body": {**DOC, "name": "Renamed", "lines": []}}, headers=TESTER)
    rows = client.get("/api/prototype/estimates", headers=TESTER).json()["estimates"]
    assert len(rows) == 1 and rows[0]["body"]["name"] == "Renamed" and rows[0]["body"]["lines"] == []


def test_a_document_is_its_owners_alone(client):
    client.put("/api/prototype/estimates/d1", json={"body": DOC}, headers=TESTER)
    assert client.get("/api/prototype/estimates", headers=OTHER).json() == {"estimates": []}
    # the same id under another person is another document, and deleting it leaves the first alone
    client.put("/api/prototype/estimates/d1", json={"body": {"id": "d1", "name": "Theirs"}}, headers=OTHER)
    assert client.delete("/api/prototype/estimates/d1", headers=OTHER).json()["deleted"] is True
    assert client.get("/api/prototype/estimates", headers=TESTER).json()["estimates"][0]["body"]["name"] == "Pilot"


def test_delete_is_idempotent(client):
    client.put("/api/prototype/estimates/d1", json={"body": DOC}, headers=TESTER)
    assert client.delete("/api/prototype/estimates/d1", headers=TESTER).json() == {"doc_id": "d1", "deleted": True}
    assert client.delete("/api/prototype/estimates/d1", headers=TESTER).json() == {"doc_id": "d1", "deleted": False}


def test_what_is_refused(client):
    assert client.put("/api/prototype/estimates/d1", json={"body": [1, 2]}, headers=TESTER).status_code == 422
    assert client.put("/api/prototype/estimates/" + "x" * 101, json={"body": DOC}, headers=TESTER).status_code == 422
    big = client.put("/api/prototype/estimates/d1", json={"body": {"blob": "x" * 1_000_001}}, headers=TESTER)
    assert big.status_code == 413 and big.json()["detail"]["code"] == "PROTOTYPE_TOO_LARGE"


def test_it_is_not_an_estimate_of_record(client):
    client.put("/api/prototype/estimates/d1", json={"body": DOC}, headers=TESTER)
    assert client.get("/api/estimates", headers=TESTER).json()["estimates"] == []
