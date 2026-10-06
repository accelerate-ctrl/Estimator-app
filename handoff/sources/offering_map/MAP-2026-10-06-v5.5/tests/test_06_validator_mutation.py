"""AC-23..AC-24: the validator accepts every reference row and rejects wrong-offering edits."""
from validate import validate_mapping
def _si(data, sid): return data["scope_items"].set_index("si_id").loc[sid].to_dict()
def test_ac23_reference_mapping_is_valid(data):
    bad = []
    for r in data["mapping"].where(data["mapping"].notna(), None).to_dict("records"):
        v = validate_mapping(r, _si(data, r["si_id"]), data["capabilities"])
        if v: bad.append((r["si_id"], v))
    assert not bad, bad
def test_ac24_data_modernization_item_mapped_to_fsc_is_rejected(data):
    for sid in ["SI-DC-018", "SI-DC-038", "SI-DC-057", "SI-DC-035"]:
        v = validate_mapping(dict(status="PRODUCTISED", offering_id="OFF-FSCP", capability_id="OFF-FSCP.C01"), _si(data, sid), data["capabilities"])
        assert any("not allowed for platform" in x for x in v), (sid, v)
def test_ac24_cross_offering_edit_on_fsc_needs_reason(data):
    row = dict(status="PRODUCTISED", offering_id="OFF-CCM", capability_id="OFF-CCM.C02")
    assert validate_mapping(row, _si(data, "SI-FSC-069"), data["capabilities"])          # financial accounts -> CCM: rejected
    row["override_reason"] = "SME ruling 2026-10-06"
    assert not validate_mapping(row, _si(data, "SI-FSC-069"), data["capabilities"])      # allowed only with a recorded reason
def test_ac24_mismatched_capability_rejected(data):
    v = validate_mapping(dict(status="PRODUCTISED", offering_id="OFF-DMOD", capability_id="OFF-FSCP.C01"), _si(data, "SI-DC-018"), data["capabilities"])
    assert any("does not belong" in x for x in v)
