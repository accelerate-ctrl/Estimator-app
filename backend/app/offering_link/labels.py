"""The words every screen prints for an offering decision (PLAN.md §31.2.8 e, §32.4).

One vocabulary, so a word means one thing on the catalogue card, the trace
panel, Scope Item Maintenance, the Candidates drawer, the estimate line and
the connector. The frontend has the same table in components/common.tsx
(offeringLabel); the two are kept in step by test_offering_labels.py.
"""
from __future__ import annotations


def decision_label(d: dict | None) -> str:
    """For a Scope Item's decision row (mapping.v_scope_item_offering_decision shape)."""
    if d is None or d.get("link_status") is None:
        return "No offering decision yet"
    state = d.get("mapping_status")
    if state in ("PROPOSED", "IN_REVIEW"):
        if d["link_status"] == "PRODUCTISED":
            return f"Offering decision awaiting review · suggested {d.get('offering_name') or d.get('gtm_offering_id')}"
        if d["link_status"] == "GAP":
            return f"Offering decision awaiting review · suggested not productised ({d.get('gap_candidate_offering') or d.get('gap_cluster_id')})"
        if d["link_status"] == "DELIVERY_SERVICE":
            return f"Offering decision awaiting review · suggested delivery service ({_service_words(d.get('service_type'))})"
        return "Offering decision awaiting review · suggested enabling"
    if state == "REJECTED":
        return "Offering decision rejected · awaiting a replacement"
    if d["link_status"] == "PRODUCTISED":
        text = f"Productised · {d.get('offering_name') or d.get('gtm_offering_id')} · {d.get('capability_name') or d.get('capability_id')}"
        if d.get("capability_confirmed") is False:
            text += " (capability to confirm)"
        elif d.get("auto_unconfirmed"):
            text += " (auto, unconfirmed)"
        return text
    if d["link_status"] == "GAP":
        return f"Not productised · gap: {d.get('gap_candidate_offering') or d.get('gap_cluster_id')}"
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
    off = r.get("offering_name") or r.get("gtm_offering_id")
    cap = r.get("capability_name") or r.get("capability_id")
    if m == "OVERRIDE":
        return f"Overridden to {off} · {cap} — \"{r.get('override_reason', '')}\""
    if m == "HEADER_MATCH":
        return f"{off} · {cap}"
    if m == "OFF_HEADER_CAPABILITY":
        return f"{off} · {cap} — not among this deal's offerings"
    if m == "NOT_PRODUCTISED":
        return f"Not productised · gap: {r.get('gap_candidate_offering') or r.get('gap_cluster_id')}"
    if m == "HEADER_ENABLING":
        return f"{off} · shared foundation this item enables"
    if m == "DELIVERY_SERVICE":
        words = _service_words(r.get("service_type"))
        return f"Delivery service · {words} · under {off}" if off else f"Delivery service · {words} · unallocated (no lead offering)"
    if m == "ENABLING":
        return f"Enabling · set-up for {off}" if off else "Enabling · no lead offering set on this deal"
    return m


def _service_words(service_type: str | None) -> str:
    """TRAINING -> Training, CHANGE_MANAGEMENT -> Change management."""
    if not service_type:
        return "service"
    return service_type.replace("_", " ").capitalize()


UNALLOCATED_LABEL = "Unallocated (no lead offering)"
DELIVERY_SERVICES_LABEL = "Delivery services"
