"""The linkage the catalogue card prints is the database's own, for every item.

PLAN.md §47 put two facts on the face of every Scope Item card — the primary
productised offering and the sub-capability aligned with it — and the rest in
the Details & mapping pane. These tests walk every published item in the
simulated-approval state and hold the card, the pane, the rails and the
workbook to the views of record:

- the card's offering is offering.v_scope_item_offering_decision, and where it
  is productised it is the same offering the rail view marks primary and the
  Offering rail lists the item under;
- the card's sub-capabilities are mapping.v_scope_item_capability for the
  current release, named by capref.l2_subcapability, and the aligned one is in
  the primary offering's effective matrix wherever any of the item's is;
- the pane's rows are the same rows the card summarises;
- the database's own integrity gates are empty;
- the workbook prints sub-capability names, never identifiers.
"""
from io import BytesIO

from openpyxl import load_workbook

from conftest import TESTER


def _all_items(client):
    out, offset = [], 0
    while True:
        page = client.get(f"/api/scope-items?limit=50&offset={offset}", headers=TESTER).json()
        out.extend(page["items"])
        offset += 50
        if offset >= page["total"]:
            return out


def test_every_card_prints_the_mapping_of_record(client, conn, approved):
    items = _all_items(client)
    assert len(items) == conn.execute("SELECT count(*) AS n FROM gsim.scope_item WHERE lifecycle_status = 'PUBLISHED'").fetchone()["n"]

    decisions = {r["si_id"]: r for r in conn.execute(
        "SELECT si_id, link_status, offering_id, offering_name, data_product_offering_id, data_product_offering_name, "
        "       capability_name, catalogue_offering_id, mapping_status FROM offering.v_scope_item_offering_decision").fetchall()}
    primaries = {r["si_id"]: r for r in conn.execute(
        "SELECT si_id, offering_id, offering_name FROM offering.v_rail WHERE is_primary").fetchall()}
    caps = {}
    for r in conn.execute(
        """
        SELECT c.si_id, c.sub_cap_id, c.sub_cap_name, l2.sub_cap_name AS catalogue_name, cardinality(c.evidence_features) AS evidence
          FROM mapping.v_scope_item_capability c
          JOIN capref.capability_release r ON r.release_id = c.release_id AND r.is_current
          JOIN capref.l2_subcapability l2 ON l2.release_id = c.release_id AND l2.sub_cap_id = c.sub_cap_id
        """).fetchall():
        caps.setdefault(r["si_id"], []).append(r)
    matrix = {}
    for r in conn.execute(
        "SELECT m.offering_id, m.sub_cap_id FROM mapping.v_offering_matrix m "
        "JOIN capref.capability_release r ON r.release_id = m.release_id AND r.is_current").fetchall():
        matrix.setdefault(r["offering_id"], set()).add(r["sub_cap_id"])

    problems = []
    for it in items:
        si = it["si_id"]
        d = decisions.get(si)
        # the offering tile
        if d is None or d["link_status"] is None:
            if it["offering_link_status"] is not None:
                problems.append(f"{si}: card says {it['offering_link_status']} with no decision row")
            continue
        if it["offering_link_status"] != d["link_status"] or it["decision_offering_name"] != d["offering_name"]:
            problems.append(f"{si}: card offering {it['offering_link_status']}/{it['decision_offering_name']} "
                            f"vs decision {d['link_status']}/{d['offering_name']}")
        if it["decision_data_product_offering_name"] != d["data_product_offering_name"]:
            problems.append(f"{si}: card data product {it['decision_data_product_offering_name']} vs {d['data_product_offering_name']}")
        if d["link_status"] == "PRODUCTISED":
            p = primaries.get(si)
            if p is None or p["offering_id"] != d["offering_id"]:
                problems.append(f"{si}: decision {d['offering_id']} but the rail's primary is {p and p['offering_id']}")
            if it["primary_offering_id"] != d["offering_id"] or (it["offering_ids"] or [None])[0] != d["offering_id"]:
                problems.append(f"{si}: list payload primary {it['primary_offering_id']} / {it['offering_ids']} vs decision {d['offering_id']}")
            if d["mapping_status"] != "APPROVED":
                problems.append(f"{si}: productised decision not approved in the approved state ({d['mapping_status']})")
        # the sub-capability tile
        rows = caps.get(si, [])
        names = sorted({r["sub_cap_name"] for r in rows})
        if sorted(it["sub_cap_names"] or []) != names:
            problems.append(f"{si}: card sub-capabilities {it['sub_cap_names']} vs view {names}")
        for r in rows:
            if r["sub_cap_name"] != r["catalogue_name"]:
                problems.append(f"{si}: {r['sub_cap_id']} named {r['sub_cap_name']!r}, catalogue says {r['catalogue_name']!r}")
        if rows:
            ids = {r["sub_cap_id"] for r in rows}
            if it["aligned_sub_cap_id"] not in ids:
                problems.append(f"{si}: aligned {it['aligned_sub_cap_id']} is not one of the item's {sorted(ids)}")
            in_matrix = ids & matrix.get(d["catalogue_offering_id"], set()) if d["catalogue_offering_id"] else set()
            if in_matrix and it["aligned_sub_cap_id"] not in in_matrix:
                problems.append(f"{si}: aligned {it['aligned_sub_cap_id']} but the primary offering's matrix lists {sorted(in_matrix)}")
            if not in_matrix:
                # a sub-capability reached through several L3 platforms has a row per platform;
                # the card ranks by the row with the most evidence
                best = max(r["evidence"] for r in rows)
                got = max(r["evidence"] for r in rows if r["sub_cap_id"] == it["aligned_sub_cap_id"])
                if got != best:
                    detail = sorted((r["sub_cap_id"], r["evidence"]) for r in rows)
                    problems.append(f"{si}: aligned {it['aligned_sub_cap_id']} has {got} features, another has {best}; "
                                    f"decision {d['link_status']} {d['offering_id']} catalogue {d['catalogue_offering_id']}; rows {detail}")
            if it["aligned_sub_cap_name"] != next(r["sub_cap_name"] for r in rows if r["sub_cap_id"] == it["aligned_sub_cap_id"]):
                problems.append(f"{si}: aligned name {it['aligned_sub_cap_name']} does not match its id")
        else:
            if it["aligned_sub_cap_id"] is not None or it["sub_cap_names"] is not None:
                problems.append(f"{si}: no capability rows but the card names {it['sub_cap_names']} / {it['aligned_sub_cap_id']}")
    assert not problems, "\n".join(problems)


def test_the_rails_find_every_item_its_card_places(client, conn, approved):
    """An item whose card names an offering is listed under that offering on the
    Offering rail; one whose card names a sub-capability is listed under it on
    the Capability rail. The rails and the card read the same approved rows."""
    items = _all_items(client)
    by_offering, by_l2 = {}, {}
    for it in items:
        if it["offering_link_status"] == "PRODUCTISED":
            by_offering.setdefault(it["decision_offering_id"], set()).add(it["si_id"])
        if it["aligned_sub_cap_id"]:
            by_l2.setdefault(it["aligned_sub_cap_id"], set()).add(it["si_id"])
    assert by_offering and by_l2
    problems = []
    for offering_id, expected in by_offering.items():
        listed, offset = set(), 0
        while True:
            page = client.get(f"/api/scope-items?offering={offering_id}&limit=50&offset={offset}", headers=TESTER).json()
            listed |= {i["si_id"] for i in page["items"]}
            offset += 50
            if offset >= page["total"]:
                break
        missing = expected - listed
        if missing:
            problems.append(f"offering {offering_id}: {len(missing)} card(s) name it but the rail omits them, e.g. {sorted(missing)[:5]}")
    for l2, expected in by_l2.items():
        listed, offset = set(), 0
        while True:
            page = client.get(f"/api/scope-items?l2={l2}&limit=50&offset={offset}", headers=TESTER).json()
            listed |= {i["si_id"] for i in page["items"]}
            offset += 50
            if offset >= page["total"]:
                break
        missing = expected - listed
        if missing:
            problems.append(f"sub-capability {l2}: {len(missing)} card(s) name it but the rail omits them, e.g. {sorted(missing)[:5]}")
    assert not problems, "\n".join(problems)


def test_the_pane_lists_what_the_card_summarises(client, conn, approved):
    """Details & mapping: the offerings endpoint's primary is the card's offering
    and the capabilities endpoint's rows are the card's sub-capabilities, for
    every item that has any."""
    items = _all_items(client)
    problems = []
    for it in items:
        si = it["si_id"]
        offs = client.get(f"/api/scope-items/{si}/offerings", headers=TESTER).json()
        caps = client.get(f"/api/scope-items/{si}/capabilities", headers=TESTER).json()
        if it["offering_link_status"] == "PRODUCTISED":
            if not offs["offerings"] or not offs["offerings"][0]["is_primary"] or offs["offerings"][0]["offering_id"] != it["decision_offering_id"]:
                problems.append(f"{si}: pane offerings {[(o['offering_id'], o['is_primary']) for o in offs['offerings']]} vs card {it['decision_offering_id']}")
            if offs["decision"]["offering_name"] != it["decision_offering_name"]:
                problems.append(f"{si}: pane decision {offs['decision']['offering_name']} vs card {it['decision_offering_name']}")
        pane_ids = {c["sub_cap_id"] for c in caps["capabilities"]}
        if pane_ids != set(it["sub_cap_ids"] or []):
            problems.append(f"{si}: pane sub-capabilities {sorted(pane_ids)} vs card {it['sub_cap_ids']}")
        for c in caps["capabilities"]:
            if not c["evidence_features"] or not c["l3_platform_name"] or not c["l1_name"]:
                problems.append(f"{si}: pane row {c['sub_cap_id']} missing its trace ({c['l3_platform_name']}, {c['evidence_features']})")
    assert not problems, "\n".join(problems)


def test_the_database_gates_are_empty_in_the_approved_state(conn, approved):
    for view in ("offering.v_integrity_violations", "offering.v_relationship_violations", "offering.v_line_sync_violations"):
        rows = conn.execute(f"SELECT * FROM {view} LIMIT 5").fetchall()
        assert rows == [], f"{view}: {rows}"
    # every productised decision names an offering the registry has, with a crosswalk to the catalogue
    orphans = conn.execute(
        """
        SELECT m.si_id, m.offering_id FROM offering.scope_item_mapping m
         WHERE m.status = 'PRODUCTISED' AND (m.offering_id IS NULL
            OR NOT EXISTS (SELECT 1 FROM offering.offering o WHERE o.offering_id = m.offering_id))
        """).fetchall()
    assert orphans == []
    # a productised decision names an offering whose GTM tech stack holds the item's Platform
    off_stack = conn.execute("SELECT * FROM offering.v_dq_off_stack LIMIT 5").fetchall()
    assert off_stack == [], off_stack
    # the catalogue steward's worklists are reported, not asserted: they are the
    # catalogue's agreement with the mapping of record, which is reviewed, not computed
    for view in ("offering.v_dq_alignment_unsupported", "offering.v_dq_catalogue_to_align", "dq.v_items_without_capability",
                 "offering.v_delivery_service_disagreement"):
        print(view, conn.execute(f"SELECT count(*) AS n FROM {view}").fetchone()["n"])


def test_the_workbook_prints_sub_capability_names_for_every_line(client, conn, approved, writer):
    """Five items from different platforms, each with approved capability rows:
    the Sub-capabilities cell carries the names the pane shows, no identifiers."""
    picks = conn.execute(
        """
        SELECT DISTINCT ON (s.platform_name) s.si_id
          FROM gsim.scope_item s
          JOIN mapping.v_scope_item_capability c ON c.si_id = s.si_id
          JOIN capref.capability_release r ON r.release_id = c.release_id AND r.is_current
         WHERE s.lifecycle_status = 'PUBLISHED'
         ORDER BY s.platform_name, s.si_id LIMIT 5
        """).fetchall()
    assert len(picks) >= 3
    est = client.post("/api/estimates", json={"estimate_name": "Names in the workbook", "client_name": "QA"}, headers=writer).json()
    rev = est["revisions"][0]["revision_id"]
    for p in picks:
        r = client.post(f"/api/revisions/{rev}/lines", json={"si_id": p["si_id"], "quantity": 1, "selected_complexity": 2}, headers=writer)
        assert r.status_code == 201, r.text
    job = client.post(f"/api/revisions/{rev}/export", headers=writer).json()
    body = client.get(job["download_url"], headers=writer)
    assert body.status_code == 200
    wb = load_workbook(BytesIO(body.content), read_only=True)
    ws = wb["Lines"] if "Lines" in wb.sheetnames else wb[wb.sheetnames[0]]
    rows = list(ws.iter_rows(values_only=True))
    # the sheet opens with the estimate's title block; the column header row is the one naming SI_ID
    head_at = next(i for i, r in enumerate(rows) if "SI_ID" in [str(c) for c in r])
    header = [str(h) for h in rows[head_at]]
    assert "Sub-capabilities" in header, header
    col = header.index("Sub-capabilities")
    si_col = header.index("SI_ID")
    rows = rows[head_at:]
    expected = {}
    for p in picks:
        names = [c["sub_cap_name"] for c in client.get(f"/api/scope-items/{p['si_id']}/capabilities", headers=TESTER).json()["capabilities"]]
        expected[p["si_id"]] = names
    seen = 0
    for row in rows[1:]:
        if row[si_col] in expected:
            seen += 1
            cell = row[col] or ""
            for name in expected[row[si_col]]:
                assert name in cell, (row[si_col], cell, name)
            assert "P4C" not in cell and "P1C" not in cell, cell
    assert seen == len(picks)
