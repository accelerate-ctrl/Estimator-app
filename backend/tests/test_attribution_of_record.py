"""One offering per line (PLAN.md §40): the workbook prints the line's productised
offering of record on this deal and nothing beside it that could contradict it;
migration 0021 repairs attribution frozen from the catalogue's derivation before
v1.29.0 on live revisions only, and leaves a superseded revision as history.
"""
import io
import os

import openpyxl

from conftest import TESTER, make_estimate

MIGRATION = os.path.join(os.path.dirname(__file__), "..", "..", "db", "migrations", "0021_attribution_follows_the_mapping_of_record.sql")


def _attribution(conn, line_id):
    return [(r["offering_id"], r["is_primary"], r["mapping_basis"]) for r in conn.execute(
        "SELECT offering_id, is_primary, mapping_basis FROM estimate.estimate_line_offering_attribution WHERE line_id = %s ORDER BY is_primary DESC, offering_id",
        (line_id,)).fetchall()]


def _run_migration(conn):
    with open(MIGRATION, encoding="utf-8") as fh:
        conn.execute(fh.read())


def test_the_workbook_carries_one_offering_column_and_it_is_the_resolution(client, conn, writer, approved):
    est, rev = make_estimate(client)
    client.put(f"/api/estimates/{est}/offerings", headers=TESTER, json={"offering_ids": ["OFF-DMOD"], "lead_offering_id": "OFF-DMOD"})
    for si in ("SI-DC-037", "SI-FSC-001", "SI-FSC-087"):
        assert client.post(f"/api/revisions/{rev}/lines", headers=TESTER, json={"si_id": si}).status_code == 201
    assert client.post(f"/api/revisions/{rev}/calculate", headers=TESTER).status_code in (200, 201)
    lines = client.get(f"/api/revisions/{rev}", headers=TESTER).json()["lines"]
    job = client.post(f"/api/revisions/{rev}/export", headers=TESTER).json()
    assert "download_url" in job, job
    wb = openpyxl.load_workbook(io.BytesIO(client.get(job["download_url"], headers=TESTER).content), read_only=True)
    full = wb["Full Estimate"]
    header = [c.value for c in next(full.iter_rows(min_row=5, max_row=5))]
    # one OFFERING column (the resolution) — and, since v1.32.1, that offering's capability beside it (PLAN.md §42)
    assert header.count("Productised Offering") == 1 and sum(1 for h in header if h and "ffering" in h) == 2
    assert header[header.index("Productised Offering") + 1] == "Offering Capability"
    col = header.index("Productised Offering")
    cells = [row[col].value for row in full.iter_rows(min_row=6, max_row=5 + len(lines))]
    assert [c.split(" — ")[0].split(" · ")[0] for c in cells] == [line["offering_resolution"].get("offering_name") or "Offering gap (IP signal)" for line in lines[:2]] + ["Offering gap (IP signal): " + lines[2]["offering_resolution"]["gap_candidate_offering"]]
    assert cells[0].startswith("Data Modernization") and cells[1].endswith("not among this deal's offerings") and cells[2].startswith("Offering gap (IP signal)")


def test_migration_0021_repairs_attribution_frozen_from_the_catalogue_on_live_revisions_only(client, conn, writer, approved):
    est, rev = make_estimate(client)
    r = client.post(f"/api/revisions/{rev}/lines", headers=TESTER, json={"si_id": "SI-DC-037"})
    line = r.json()["line_id"]
    of_record = _attribution(conn, line)
    assert of_record == [("OFF-DMOD", True, "DIRECT_LINK"), ("OFF-FSCP", False, "DIRECT_LINK")]
    # as a line added before v1.29.0 stood: the catalogue's derivation, an alphabetical first pick
    conn.execute("DELETE FROM estimate.estimate_line_offering_attribution WHERE line_id = %s", (line,))
    conn.execute(
        """INSERT INTO estimate.estimate_line_offering_attribution VALUES
             (%(l)s, 1, 'OFF-AGENTIC-WORKFORCE', 'Agentic Workforce', true, 'CATALOGUE_L2'),
             (%(l)s, 1, 'OFF-API-INTEG', 'API & Integration Platform', false, 'CATALOGUE_L2')""", {"l": line})
    # a second line with nothing frozen (added before its decision was approved)
    r2 = client.post(f"/api/revisions/{rev}/lines", headers=TESTER, json={"si_id": "SI-FSC-001"})
    empty = r2.json()["line_id"]
    conn.execute("DELETE FROM estimate.estimate_line_offering_attribution WHERE line_id = %s", (empty,))
    # a new revision supersedes the first; since v1.32.1 it re-reads the attribution of record for its
    # library lines (PLAN.md §42) — so, to exercise the migration, the stale rows are put back on the copy
    rev2 = client.post(f"/api/estimates/{est}/revisions", headers=TESTER).json()["revision_id"]
    new_lines = {l["si_id"]: l["line_id"] for l in client.get(f"/api/revisions/{rev2}", headers=TESTER).json()["lines"]}
    assert _attribution(conn, new_lines["SI-DC-037"]) == of_record                 # the new revision follows the record
    conn.execute("DELETE FROM estimate.estimate_line_offering_attribution WHERE line_id = ANY(%s)", ([new_lines["SI-DC-037"], new_lines["SI-FSC-001"]],))
    conn.execute(
        """INSERT INTO estimate.estimate_line_offering_attribution VALUES
             (%(l)s, 1, 'OFF-AGENTIC-WORKFORCE', 'Agentic Workforce', true, 'CATALOGUE_L2'),
             (%(l)s, 1, 'OFF-API-INTEG', 'API & Integration Platform', false, 'CATALOGUE_L2')""", {"l": new_lines["SI-DC-037"]})
    assert conn.execute("SELECT status FROM estimate.estimate_revision WHERE revision_id = %s", (rev,)).fetchone()["status"] == "SUPERSEDED"

    _run_migration(conn)

    # the live revision follows the mapping of record; the empty one is filled from it
    assert _attribution(conn, new_lines["SI-DC-037"]) == of_record
    assert _attribution(conn, new_lines["SI-FSC-001"]) == [("OFF-FSCP", True, "DIRECT_LINK")]
    # the superseded revision is history and keeps what it froze
    assert _attribution(conn, line)[0] == ("OFF-AGENTIC-WORKFORCE", True, "CATALOGUE_L2")
    assert _attribution(conn, empty) == []
    # idempotent
    _run_migration(conn)
    assert _attribution(conn, new_lines["SI-DC-037"]) == of_record
