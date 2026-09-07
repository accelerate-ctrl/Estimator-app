"""The database explains itself from its own structures (2026-08-28).

The product owner's standing instruction: the prototype is a front-end
reference, never a data source or a rationale. These tests hold the database to
that — no mapping row may cite the prototype as its justification — and cover
the two decisions taken the same day: the estimating factor is classified
FIXED / PER_UNIT (decision 2), and publication grows the factor vocabulary
instead of dying on a foreign key (decision 1, option A).
"""
from conftest import TESTER, make_estimate


# ---------------- the factor classification (decision 2) ----------------

def test_every_factor_is_classified_fixed_or_per_unit(conn):
    rows = conn.execute(
        """
        SELECT count(*) AS total,
               count(*) FILTER (WHERE behaviour = 'FIXED') AS fixed,
               count(*) FILTER (WHERE behaviour = 'PER_UNIT') AS per_unit,
               count(*) FILTER (WHERE behaviour = 'PER_UNIT' AND unit_label IS DISTINCT FROM factor_text) AS bad_labels
          FROM gsim.estimating_factor_config
        """
    ).fetchone()
    factors = conn.execute("SELECT count(*) AS n FROM gsim.estimating_factor").fetchone()["n"]
    assert rows["total"] == factors, "every governed factor text carries a classification"
    assert rows["fixed"] == 1, "'Fixed Estimate' is the one FIXED behaviour"
    assert rows["per_unit"] == factors - 1
    assert rows["bad_labels"] == 0, "a per-unit factor's unit label is the factor text itself"


def test_the_vocabulary_endpoint_serves_the_database_lists(client):
    vocab = client.get("/api/reference/vocabulary", headers=TESTER).json()
    assert "Architect" in vocab["roles"], "the role the hardcoded lists omitted"
    assert "Data Migration Consultant" not in vocab["roles"], "the role the hardcoded lists invented"
    assert vocab["fixed_factor"] == "Fixed Estimate"
    assert "Record Types" in vocab["units"] and "Fixed Estimate" not in vocab["units"]


# ---------------- publication grows the vocabulary (decision 1A) ----------------

def _approved_candidate(client, steward, factor):
    candidate = client.post("/api/candidates", headers=steward, json={
        "platform_name": "Data Cloud", "group_name": "Identity Resolution",
        "template_name": f"Vocabulary growth ({factor})", "description": "decision 1A",
        "role_name": "Consultant", "level_1_hours": 1, "level_2_hours": 2, "level_3_hours": 3,
        "estimating_factor": factor,
    }).json()
    client.post(f"/api/candidates/{candidate['candidate_id']}/review", headers=steward,
                json={"decision": "APPROVE"})
    return candidate


def test_publishing_a_new_unit_grows_the_governed_vocabulary(client, conn, steward, approved):
    """The reproduced QA defect (F2): this exact call used to die on
    scope_item_estimating_factor_fkey. Now the vocabulary grows with the
    library, and the new unit is classified by the decision-2 rule."""
    before = conn.execute("SELECT count(*) AS n FROM gsim.estimating_factor").fetchone()["n"]
    candidate = _approved_candidate(client, steward, "# of QA Widgets")
    published = client.post(f"/api/candidates/{candidate['candidate_id']}/publish", headers=steward)
    assert published.status_code == 200, published.text
    si_id = published.json()["si_id"]

    assert conn.execute("SELECT count(*) AS n FROM gsim.estimating_factor").fetchone()["n"] == before + 1
    config = conn.execute(
        "SELECT behaviour, unit_label, reviewed_by FROM gsim.estimating_factor_config WHERE factor_text = %s",
        ("# of QA Widgets",),
    ).fetchone()
    assert config["behaviour"] == "PER_UNIT" and config["unit_label"] == "# of QA Widgets"
    item = conn.execute("SELECT estimating_factor FROM gsim.scope_item WHERE si_id = %s", (si_id,)).fetchone()
    assert item["estimating_factor"] == "# of QA Widgets"


def test_publishing_an_existing_factor_does_not_duplicate_it(client, conn, steward, approved):
    before = conn.execute("SELECT count(*) AS n FROM gsim.estimating_factor").fetchone()["n"]
    candidate = _approved_candidate(client, steward, "Fixed Estimate")
    assert client.post(f"/api/candidates/{candidate['candidate_id']}/publish", headers=steward).status_code == 200
    assert conn.execute("SELECT count(*) AS n FROM gsim.estimating_factor").fetchone()["n"] == before


# ---------------- no prototype-cited provenance ----------------

def test_no_mapping_row_cites_the_prototype_as_its_reason(conn):
    """The prototype shows how the application should look; it is never why a
    mapping exists. The rationale on every bridge, narrowing and classification
    row is computed from the GSIM and the catalogue themselves."""
    offenders = conn.execute(
        """
        SELECT (SELECT count(*) FROM mapping.platform_l3_link WHERE rationale ILIKE '%%prototype%%')
             + (SELECT count(*) FROM mapping.group_l4_link WHERE evidence ILIKE '%%prototype%%')
             + (SELECT count(*) FROM mapping.scope_item_feature_link WHERE rationale ILIKE '%%prototype%%')
             + (SELECT count(*) FROM mapping.scope_item_classification WHERE rationale ILIKE '%%prototype%%') AS n
        """
    ).fetchone()["n"]
    assert offenders == 0


def test_platform_bridges_carry_their_catalogue_grounding(conn):
    """Every bridge states what grounds it: the catalogue naming the platform,
    or the platform's own Groups using L4 features under the L3 — and the rows
    neither can support say plainly that they need review."""
    split = {r["grounding"]: r["n"] for r in conn.execute(
        "SELECT grounding, count(*) AS n FROM mapping.v_platform_bridge_verification GROUP BY 1"
    ).fetchall()}
    assert sum(split.values()) == 61
    assert split.get("NAME", 0) == 30 and split.get("STRUCTURE", 0) == 17 and split.get("UNVERIFIED", 0) == 14
    texts = conn.execute(
        """
        SELECT count(*) FILTER (WHERE rationale LIKE 'Catalogue:%%') AS name_texts,
               count(*) FILTER (WHERE rationale LIKE 'Catalogue structure:%%') AS structure_texts,
               count(*) FILTER (WHERE rationale LIKE 'Needs review:%%') AS review_texts
          FROM mapping.platform_l3_link
        """
    ).fetchone()
    assert (texts["name_texts"], texts["structure_texts"], texts["review_texts"]) == (30, 17, 14)


def test_an_approved_bridge_nothing_supports_returns_to_review(conn):
    """On the deployed database the seeded bridges are APPROVED; grounding must
    send the unverifiable ones back to a person without touching the grounded
    ones. Simulated here inside the rollback: approve one of each, re-run."""
    conn.execute(
        """
        UPDATE mapping.platform_l3_link SET mapping_status = 'APPROVED', reviewed_by = 'qa', reviewed_at = now()
         WHERE (platform_name, l3_id) IN (('Data Cloud', 'L3-TBL-NEXT'), ('Data Cloud', 'L3-SF-DC-CORE'))
        """
    )
    conn.execute("SELECT mapping.ground_provenance()")
    rows = {r["l3_id"]: r["mapping_status"] for r in conn.execute(
        "SELECT l3_id, mapping_status FROM mapping.platform_l3_link WHERE platform_name = 'Data Cloud' AND l3_id IN ('L3-TBL-NEXT', 'L3-SF-DC-CORE')"
    ).fetchall()}
    assert rows["L3-TBL-NEXT"] == "IN_REVIEW", "unverifiable: back to the review queue"
    assert rows["L3-SF-DC-CORE"] == "APPROVED", "name-grounded: untouched"


def test_a_persons_decision_survives_the_grounding(conn):
    """Migration 0010. The gate re-runs the grounding on every deploy, so the
    demotion has to tell a bulk seed approval from a steward's own decision. The
    audit ledger is the difference: Capability Mapping Review writes an event,
    the psql approval script writes none. A deploy asserts a rule about seeded
    data; it never overrules a person."""
    conn.execute(
        """
        UPDATE mapping.platform_l3_link SET mapping_status = 'APPROVED', reviewed_by = 'qa', reviewed_at = now()
         WHERE (platform_name, l3_id) IN (('Data Cloud', 'L3-TBL-NEXT'), ('Experience Cloud', 'L3-SF-IDENTITY'))
        """
    )
    # a steward looked at one of them and decided it stands, through the screen
    conn.execute(
        """
        INSERT INTO audit.audit_event (actor, action, entity, entity_id)
        VALUES ('steward@zennify.com', 'PLATFORM_LINK_APPROVE', 'mapping.platform_l3_link', 'Data Cloud/L3-TBL-NEXT')
        """
    )
    conn.execute("SELECT mapping.ground_provenance()")
    rows = {(r["platform_name"], r["l3_id"]): r["mapping_status"] for r in conn.execute(
        """
        SELECT platform_name, l3_id, mapping_status FROM mapping.platform_l3_link
         WHERE (platform_name, l3_id) IN (('Data Cloud', 'L3-TBL-NEXT'), ('Experience Cloud', 'L3-SF-IDENTITY'))
        """
    ).fetchall()}
    assert rows[("Data Cloud", "L3-TBL-NEXT")] == "APPROVED", "a person decided this: left alone"
    assert rows[("Experience Cloud", "L3-SF-IDENTITY")] == "IN_REVIEW", "no decision recorded: re-asserted"


def test_grounding_is_idempotent(conn):
    first = conn.execute("SELECT rationale FROM mapping.platform_l3_link ORDER BY platform_name, l3_id").fetchall()
    conn.execute("SELECT mapping.ground_provenance()")
    second = conn.execute("SELECT rationale FROM mapping.platform_l3_link ORDER BY platform_name, l3_id").fetchall()
    assert first == second


# ---------------- the custom line carries the mode (decision 2 in use) ----------------

def test_a_per_unit_custom_line_resolves_hours_times_quantity(client, conn, writer):
    _, rev = make_estimate(client)
    line = client.post(f"/api/revisions/{rev}/lines/custom", headers=TESTER, json={
        "template_name": "Per-unit custom", "platform": "Data Cloud", "group": "Custom",
        "description": "8 hours per record type", "role": "Consultant",
        "estimating_factor": "Record Types", "quantity": 3,
        "level_1_hours": 8, "level_2_hours": 8, "level_3_hours": 8,
    }).json()
    client.post(f"/api/revisions/{rev}/calculate", headers=TESTER)
    resolved = conn.execute(
        "SELECT resolved_hours, snap_estimating_factor FROM estimate.estimate_line WHERE line_id = %s",
        (line["line_id"],),
    ).fetchone()
    assert float(resolved["resolved_hours"]) == 24.0
    assert resolved["snap_estimating_factor"] == "Record Types"
