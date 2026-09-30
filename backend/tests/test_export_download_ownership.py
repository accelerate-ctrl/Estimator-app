"""A download link proves where it came from, not who may use it.

download_export verified the signed token and that the caller was signed in,
and never checked that the caller owned the estimate behind the export. The
link is a query-string capability with a ten-minute life, so anyone who came
across one — a chat paste, browser history on a shared machine, a proxy log —
could take another person's whole workbook while /api/estimates/{id} refused
them 403 (PLAN.md §25).
"""
from conftest import TESTER, grant, make_estimate

OTHER = {"X-Dev-User": "someone.else@zennify.com"}


def _exported(client, conn):
    _, rev = make_estimate(client)
    client.post(f"/api/revisions/{rev}/lines", headers=TESTER,
                json={"si_id": "SI-DC-037", "quantity": 1})
    client.post(f"/api/revisions/{rev}/calculate", headers=TESTER)
    r = client.post(f"/api/revisions/{rev}/export", headers=TESTER)
    assert r.status_code in (200, 201), r.text
    return r.json()["download_url"]


def test_the_owner_can_download_their_own_export(client, conn, writer):
    url = _exported(client, conn)
    assert client.get(url, headers=TESTER).status_code == 200


def test_another_signed_in_person_cannot_use_the_link(client, conn, writer):
    url = _exported(client, conn)
    grant(conn, "someone.else@zennify.com")          # signed in, no roles
    r = client.get(url, headers=OTHER)
    assert r.status_code == 403, (
        "a valid link let a different account download someone else's workbook")


def test_an_administrator_who_is_not_the_owner_cannot_use_the_link(client, conn, writer, steward):
    """Until v1.23.0 an Administrator could, because an Administrator could read
    anyone's estimate (PLAN.md §19.7). §28 narrowed that to the workspace owner,
    and the export follows the estimate rather than inventing its own rule."""
    url = _exported(client, conn)
    r = client.get(url, headers=steward)
    assert r.status_code == 403 and r.json()["detail"]["code"] == "FORBIDDEN"


def test_the_workspace_owner_may_download_it(client, conn, writer, monkeypatch):
    """The owner reads everyone's estimates in the Admin Console and re-mints
    their export links there (Files → Exports), so the link must work for them."""
    monkeypatch.setenv("ESTIMATOR_OWNER_EMAIL", "owner@zennify.com")
    url = _exported(client, conn)
    assert client.get(url, headers={"X-Dev-User": "owner@zennify.com"}).status_code == 200


def test_an_expired_or_forged_token_is_still_refused(client, conn, writer):
    url = _exported(client, conn)
    assert client.get(url.split("?")[0] + "?token=forged").status_code in (401, 403)
