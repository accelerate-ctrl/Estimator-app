"""The offering vocabulary is one table on both sides (PLAN.md §31.2.8 e).

backend/app/offering_link/labels.py and frontend/src/components/common.tsx
(decisionLabel / resolutionLabel) print the same words for the same decision.
The TypeScript is not executed here; the test asserts that every phrase the
Python side produces appears verbatim in the TypeScript source, so a wording
change on one side fails until the other follows.
"""
from pathlib import Path

from app.offering_link import labels

COMMON_TSX = Path(__file__).resolve().parents[2] / "frontend" / "src" / "components" / "common.tsx"


def test_decision_labels():
    d = {"link_status": "PRODUCTISED", "mapping_status": "APPROVED", "offering_name": "Contact Center Modernization",
         "capability_name": "Agent Desktop", "capability_confirmed": True, "auto_unconfirmed": False}
    assert labels.decision_label(d) == "Productised · Contact Center Modernization · Agent Desktop"
    assert labels.decision_label({**d, "auto_unconfirmed": True}).endswith("(auto, unconfirmed)")
    assert labels.decision_label({**d, "capability_confirmed": False}).endswith("(capability to confirm)")
    assert labels.decision_label({**d, "mapping_status": "PROPOSED"}) == "Offering decision awaiting review · suggested Contact Center Modernization · Agent Desktop"
    # three fields apart: a Data Modernization decision names its data product and its one capability
    dm = {"link_status": "PRODUCTISED", "mapping_status": "APPROVED", "gtm_offering_id": "OFF-DMOD", "offering_name": "Data Modernization",
          "data_product_offering_name": "Customer 360 Golden Record", "capability_name": "Data Modernization", "capability_confirmed": True}
    # the capability of a Data Modernization decision IS Data Modernization: printed once, not twice
    assert labels.decision_label(dm) == "Productised · Data Modernization · Customer 360 Golden Record"
    assert labels.decision_label({**dm, "capability_confirmed": False}).endswith("(data product to confirm)")
    assert labels.decision_label({**dm, "mapping_status": "PROPOSED"}) == "Offering decision awaiting review · suggested Data Modernization · Customer 360 Golden Record"
    other = {**dm, "offering_name": "Data Modernization", "capability_name": "Other"}
    assert labels.decision_label(other) == "Productised · Data Modernization · Customer 360 Golden Record · Other"
    assert labels.decision_label({**d, "mapping_status": "REJECTED"}) == "Offering decision rejected · awaiting a replacement"
    assert labels.decision_label({"link_status": "GAP", "mapping_status": "APPROVED", "gap_candidate_offering": "Change Management & Adoption"}) \
        == "Offering gap (IP signal): Change Management & Adoption"
    assert labels.decision_label({"link_status": "ENABLING", "mapping_status": "APPROVED", "enables_offering_names": ["A", "B"]}) == "Enabling · set-up for A, B"
    assert labels.decision_label({"link_status": "ENABLING", "mapping_status": "APPROVED"}) == "Enabling · set-up for the offerings it serves"
    assert labels.decision_label(None) == "No offering decision yet"


def test_resolution_labels():
    assert labels.resolution_label(None, "CUSTOM") == "Custom · not in the library · no offering"
    assert labels.resolution_label({"method": "NEW_ROW"}, "GSIM") == "Not resolved to an offering"
    r = {"method": "HEADER_MATCH", "offering_name": "Contact Center Modernization", "capability_name": "Agent Desktop"}
    assert labels.resolution_label(r) == "Contact Center Modernization · Agent Desktop"
    assert labels.resolution_label({**r, "method": "OFF_HEADER_CAPABILITY"}).endswith("— not among this deal's offerings")
    assert labels.resolution_label({**r, "method": "OVERRIDE", "override_reason": "why"}) == 'Overridden to Contact Center Modernization · Agent Desktop — "why"'
    assert labels.resolution_label({"method": "NOT_PRODUCTISED", "gap_candidate_offering": "X"}) == "Offering gap (IP signal): X"
    assert labels.resolution_label({"method": "ENABLING", "offering_name": "Data Modernization"}) == "Enabling · set-up for Data Modernization"
    assert labels.resolution_label({"method": "ENABLING"}) == "Enabling · platform set-up"
    assert labels.resolution_label({"method": "OF_RECORD", "offering_name": "Agentic Workforce", "capability_name": "Agent Analytics & Performance"}) == "Agentic Workforce · Agent Analytics & Performance"
    assert labels.resolution_label({"method": "DELIVERY_SERVICE", "service_type": "CHANGE_MANAGEMENT"}) == "Delivery service · Change management"
    assert labels.resolution_label({**r, "from_current_record": True}).endswith("(current mapping of record; this revision was frozen before the decision was approved)")
    dm = {"method": "HEADER_MATCH", "offering_name": "Data Modernization", "data_product_offering_name": "Campaign Performance Analytics", "capability_name": "Data Modernization"}
    assert labels.resolution_label(dm) == "Data Modernization · Campaign Performance Analytics"


def test_the_typescript_prints_the_same_phrases():
    tsx = COMMON_TSX.read_text(encoding="utf-8")
    for phrase in (
        "Custom · not in the library · no offering", "Not resolved to an offering", "not among this deal's offerings",
        "Offering decision awaiting review · suggested", "Offering decision rejected · awaiting a replacement",
        "Offering gap (IP signal):", "Enabling · set-up for", "the offerings it serves", "(auto, unconfirmed)",
        "(capability to confirm)", "(data product to confirm)", "No offering decision yet", "Enabling · platform set-up", "Overridden to", "current mapping of record",
    ):
        assert phrase in tsx, phrase
