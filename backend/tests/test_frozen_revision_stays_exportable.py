"""Publishing a Scope Item must not rewrite a revision that is never edited.

govern.publish_candidate links the custom line a candidate came from to the
Scope Item it became. That UPDATE carried no revision-status filter, so it
edited SUPERSEDED revisions — and si_id is part of the calculation input
snapshot, so the edit changed the revision's input hash. Export then refused
CALCULATION_STALE and recalculation refused REVISION_IMMUTABLE: the revision
could never be exported again, and it was a Steward's action that did it to an
estimator's saved work (PLAN.md §25.2, migration 0013).
"""
import pytest

from conftest import grant, make_estimate

# The line's builder. Promoting a custom line is its builder's (PLAN.md §28:
# an estimate is visible only to the person who built it) and needs the
# library role, so the builder here is an Administrator too — and a different
# person from the Steward who publishes, which is the case this file is about:
# someone else's action reaching an estimator's saved work.
AUTHOR = {"X-Dev-User": "author@zennify.com"}


@pytest.fixture
def author(conn):
    grant(conn, "author@zennify.com", "GSIM_STEWARD", "ADMIN")
    return AUTHOR


def _custom_line(client, rev, name="Frozen Provenance Widget"):
    return client.post(f"/api/revisions/{rev}/lines/custom", headers=AUTHOR, json={
        "template_name": name, "platform": "Data Cloud", "group": "Data Cloud Setup",
        "description": "proposed from a line that will be frozen",
        "role": "Consultant", "level_1_hours": 4, "level_2_hours": 8, "level_3_hours": 16,
    }).json()


def _publish(client, steward, line_id):
    candidate = client.post(f"/api/lines/{line_id}/promote", headers=AUTHOR, json={}).json()
    client.post(f"/api/candidates/{candidate['candidate_id']}/review", headers=steward,
                json={"decision": "APPROVE"})
    r = client.post(f"/api/candidates/{candidate['candidate_id']}/publish", headers=steward)
    assert r.status_code in (200, 201), r.text
    return r.json()


def test_a_superseded_revision_can_still_be_exported_after_publication(client, conn, author, steward, approved):
    estimate_id, rev = make_estimate(client, headers=AUTHOR)
    line = _custom_line(client, rev)
    client.post(f"/api/revisions/{rev}/calculate", headers=AUTHOR)
    before = client.post(f"/api/revisions/{rev}/export", headers=AUTHOR)
    assert before.status_code in (200, 201), before.text

    # a new revision supersedes the one holding the line
    client.post(f"/api/estimates/{estimate_id}/revisions", headers=AUTHOR, json={})
    status = conn.execute(
        "SELECT status FROM estimate.estimate_revision WHERE revision_id = %s", (rev,)).fetchone()["status"]
    assert status == "SUPERSEDED"

    _publish(client, steward, line["line_id"])

    after = client.post(f"/api/revisions/{rev}/export", headers=AUTHOR)
    assert after.status_code in (200, 201), (
        "publishing a Scope Item made a frozen revision permanently unexportable: "
        f"{after.status_code} {after.text}")


def test_the_frozen_line_is_left_alone(client, conn, author, steward, approved):
    estimate_id, rev = make_estimate(client, headers=AUTHOR)
    line = _custom_line(client, rev, "Untouched Frozen Line")
    client.post(f"/api/revisions/{rev}/calculate", headers=AUTHOR)
    client.post(f"/api/estimates/{estimate_id}/revisions", headers=AUTHOR, json={})

    published = _publish(client, steward, line["line_id"])
    si_id = conn.execute(
        "SELECT si_id FROM estimate.estimate_line WHERE line_id = %s", (line["line_id"],)).fetchone()["si_id"]
    assert si_id is None, "a revision that is never edited was edited"
    # the provenance is not lost: the candidate still records where it came from
    origin = conn.execute(
        "SELECT origin_line_id FROM govern.scope_item_candidate WHERE published_si_id = %s",
        (published["si_id"],)).fetchone()["origin_line_id"]
    assert str(origin) == line["line_id"]


def test_an_editable_revision_still_gets_its_back_link(client, conn, author, steward, approved):
    """The convenience is kept where it is safe: the line is still linked when
    its revision is one a person may still change."""
    _, rev = make_estimate(client, headers=AUTHOR)
    line = _custom_line(client, rev, "Still Editable Widget")
    published = _publish(client, steward, line["line_id"])
    si_id = conn.execute(
        "SELECT si_id FROM estimate.estimate_line WHERE line_id = %s", (line["line_id"],)).fetchone()["si_id"]
    assert si_id == published["si_id"]


def test_deleting_an_item_a_frozen_revision_names_is_refused(client, conn, author, steward, approved):
    """The same rule from the other side: releasing the reference would rewrite
    the frozen revision, so the item is retired rather than deleted."""
    estimate_id, rev = make_estimate(client, headers=AUTHOR)
    line = _custom_line(client, rev, "Frozen Then Deleted")
    published = _publish(client, steward, line["line_id"])
    # freeze the revision AFTER the link was made, so the item really is named by it
    conn.execute("UPDATE estimate.estimate_revision SET status='SUPERSEDED' WHERE revision_id = %s", (rev,))

    r = client.request("DELETE", f"/api/admin/scope-items/{published['si_id']}", headers=steward,
                       json={"reason": "no longer wanted", "confirm_si_id": published["si_id"]})
    assert r.status_code == 409, r.text
    kinds = [b["kind"] for b in r.json()["detail"]["blocking"]]
    assert "estimate_lines_custom_frozen" in kinds
