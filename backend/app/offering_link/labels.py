"""The words every screen prints for an offering decision (PLAN.md §31.2.8 e, §32.4, §33.4).

One vocabulary, so a word means one thing on the catalogue card, the trace
panel, Scope Item Maintenance, the Candidates drawer, the estimate line and
the connector. The frontend has the same table in components/common.tsx
(offeringLabel); the two are kept in step by test_offering_labels.py.

Three fields, printed apart (v5.5): the offering, the data-product offering
(Data Modernization only) and the capability. A Data Modernization decision
reads "Data Modernization · Customer 360 Data Product · Data Modernization";
every other offering reads "offering · capability".
"""
from __future__ import annotations

DMOD = "OFF-DMOD"


def _target_words(d: dict) -> str:
    """offering · [data product ·] capability, by name where the row carries one."""
    off = d.get("offering_name") or d.get("gtm_offering_id") or d.get("offering_id")
    dp = d.get("data_product_offering_name") or d.get("data_product_offering_id") or d.get("sub_offering_id")
    cap = d.get("capability_name") or d.get("capability_id")
    parts = [off]
    if dp:
        parts.append(dp)
    if cap and (not dp or cap != off):
        parts.append(cap)
    return " · ".join(str(p) for p in parts if p)


def decision_label(d: dict | None) -> str:
    """For a Scope Item's decision row (offering.v_scope_item_offering_decision shape)."""
    if d is None or d.get("link_status") is None:
        return "No offering decision yet"
    state = d.get("mapping_status")
    dmod = (d.get("gtm_offering_id") or d.get("offering_id")) == DMOD
    if state in ("PROPOSED", "IN_REVIEW"):
        if d["link_status"] == "PRODUCTISED":
            return f"Offering decision awaiting review · suggested {_target_words(d)}"
        if d["link_status"] == "GAP":
            return f"Offering decision awaiting review · suggested not productised ({d.get('gap_candidate_offering') or d.get('gap_cluster_id')})"
        if d["link_status"] == "DELIVERY_SERVICE":
            return f"Offering decision awaiting review · suggested delivery service ({_service_words(d.get('service_type'))})"
        return "Offering decision awaiting review · suggested enabling"
    if state == "REJECTED":
        return "Offering decision rejected · awaiting a replacement"
    if d["link_status"] == "PRODUCTISED":
        text = f"Productised · {_target_words(d)}"
        if d.get("capability_confirmed") is False:
            text += " (data product to confirm)" if dmod else " (capability to confirm)"
        elif d.get("auto_unconfirmed"):
            text += " (auto, unconfirmed)"
        return text
    if d["link_status"] == "GAP":
        return f"Offering gap (IP signal): {d.get('gap_candidate_offering') or d.get('gap_cluster_id')}"
    if d["link_status"] == "DELIVERY_SERVICE":
        text = f"Delivery service · {_service_words(d.get('service_type'))}"
        if d.get("auto_unconfirmed"):
            text += " (auto, unconfirmed)"
        return text
    enables = d.get("enables_offering_names") or d.get("enables_offering_ids") or []
    return "Enabling · set-up for " + (", ".join(enables) if enables else "the offerings it serves")


def resolution_label(r: dict | None, line_kind: str | None = None) -> str:
    """For an estimate line's resolution row."""
    if r is None or r.get("method") in (None, "NEW_ROW"):
        return "Custom · not in the library · no offering" if line_kind == "CUSTOM" else "Not resolved to an offering"
    m = r["method"]
    off = r.get("offering_name") or r.get("gtm_offering_id") or r.get("offering_id")
    target = _target_words(r)
    note = FROM_RECORD_NOTE if r.get("from_current_record") else ""
    if m == "OVERRIDE":
        return f"Overridden to {target} — \"{r.get('override_reason', '')}\"" + note
    if m in ("OF_RECORD", "HEADER_MATCH"):
        return target + note
    if m == "OFF_HEADER_CAPABILITY":          # history on superseded revisions (before v1.33.0)
        return f"{target} — not among this deal's offerings" + note
    if m == "NOT_PRODUCTISED":
        return f"Offering gap (IP signal): {r.get('gap_candidate_offering') or r.get('gap_cluster_id')}" + note
    if m == "HEADER_ENABLING":                # history on superseded revisions (before v1.33.0)
        return f"{off} · shared foundation this item enables" + note
    if m == "DELIVERY_SERVICE":
        words = _service_words(r.get("service_type"))
        return (f"Delivery service · {words} · under {off}" if off else f"Delivery service · {words}") + note
    if m == "ENABLING":
        return (f"Enabling · set-up for {off}" if off else "Enabling · platform set-up") + note
    return m


FROM_RECORD_NOTE = " (current mapping of record; this revision was frozen before the decision was approved)"


def with_record_note(text: str, r: dict | None) -> str:
    """A superseded revision printing an answer it does not store says so (PLAN.md §42)."""
    return text + FROM_RECORD_NOTE if r and r.get("from_current_record") else text


def resolution_offering_label(r: dict | None, line_kind: str | None = None) -> str:
    """The workbook's Productised Offering column: the offering (and data product) a line's
    hours land under, with the deal qualifier — the capability goes in its own column."""
    if r is None or r.get("method") in (None, "NEW_ROW"):
        return "Custom · not in the library · no offering" if line_kind == "CUSTOM" else "Not resolved to an offering"
    m = r["method"]
    off = r.get("offering_name") or r.get("gtm_offering_id") or r.get("offering_id")
    dp = r.get("data_product_offering_name") or r.get("data_product_offering_id") or r.get("sub_offering_id")
    head = f"{off} · {dp}" if dp else str(off)
    if m == "OVERRIDE":
        return with_record_note(f"{head} — overridden: \"{r.get('override_reason', '')}\"", r)
    if m in ("OF_RECORD", "HEADER_MATCH"):
        return with_record_note(head, r)
    if m == "OFF_HEADER_CAPABILITY":          # history on superseded revisions (before v1.33.0)
        return with_record_note(f"{head} — not among this deal's offerings", r)
    if m == "HEADER_ENABLING":
        return with_record_note(f"{off} — shared foundation this item enables", r)
    return with_record_note(resolution_label(r, line_kind), r)


def resolution_capability_label(r: dict | None) -> str | None:
    """The workbook's Offering Capability column: the capability of the productised offering
    the line resolves to (or the delivery-service type); blank where there is none."""
    if r is None or r.get("method") in (None, "NEW_ROW", "NOT_PRODUCTISED", "ENABLING", "HEADER_ENABLING"):
        return None
    if r["method"] == "DELIVERY_SERVICE":
        return _service_words(r.get("service_type")) if r.get("service_type") else None
    return r.get("capability_name") or r.get("capability_id")


def _service_words(service_type: str | None) -> str:
    """TRAINING -> Training, CHANGE_MANAGEMENT -> Change management."""
    if not service_type:
        return "service"
    return service_type.replace("_", " ").capitalize()


DELIVERY_SERVICES_LABEL = "Delivery services"
