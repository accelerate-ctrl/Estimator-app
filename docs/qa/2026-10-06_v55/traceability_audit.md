# Traceability audit — both rails, every published Scope Item (2026-10-07 20:06 UTC)

Produced by `qa/offering_map/traceability_audit.py` (read only; the approved state is simulated inside a rolled-back transaction, approving exactly what `infra/scripts/approve_seeded_bridges.sh` approves plus every offering decision). The reviewed decision in `offering.scope_item_mapping` is the mapping of record: the Scope Item's link to a Productised Offering through its offering capability or data product (PLAN.md §37). The Capability Catalogue is reached through the reviewed Platform and Group bridges; where its own sub-capability derivation (`mapping.v_scope_item_offering`) reaches other offerings or none, the catalogue bridges are the steward's worklist to align to the decision, never the other way round; a GAP is an IP signal. `offering.v_rail_agreement` prints the alignment per item; this report is that view, counted.

## Result

**All hard gates pass.**

| Gate | As found | Approved (simulated) |
|---|---|---|
| G1 capability chain has no dangling reference | pass | pass |
| G2 every crosswalk row resolves to a current catalogue offering | pass | pass |
| G3 every Data Modernization decision names a data product | pass | pass |
| G4 no decision or link on an unpublished item; no link without a decision | pass | pass |
| G5 integrity views empty | pass | pass |
| G6 one agreement row per published item, verdicts in the named set | pass | pass |
| G9 the overview's catalogue-to-align count equals v_dq_catalogue_to_align | pass | pass |
| G10 every library line has a frozen resolution; none names a retired gap cluster | pass | pass |
| G7 every approved productised decision has a primary trace row (offering, capability, catalogue twin) | — | pass |
| G8 every published item reaches a capability or carries an approved classification | — | pass |

## The capability rail (Scope Item → Platform/Group bridges → L1–L4)

| Figure | As found | Approved |
|---|---|---|
| published Scope Items | 387 | 387 |
| items reaching a sub-capability | 0 | 360 |
| approved capability classifications | {} | {"SERVICE_ACTIVITY": 27} |
| items with neither | 387 | 0 |
| Platform bridges by status | {"PROPOSED": 61} | {"PROPOSED": 14, "APPROVED": 47} |
| Platform bridges the catalogue cannot verify (stay PROPOSED for a person) | 14 | 14 |
| Group bridges by status | {"PROPOSED": 191} | {"APPROVED": 191} |
| dangling L1 / L2 / L3 / Platform-name references | {"l1": 0, "l2": 0, "l3": 0, "platform_name": 0} | {"l1": 0, "l2": 0, "l3": 0, "platform_name": 0} |

## The offering rail (Scope Item → decision → offering · data product · capability → catalogue offering)

| Figure | As found | Approved |
|---|---|---|
| decisions by review state / status | {"PROPOSED/DELIVERY_SERVICE": 35, "PROPOSED/ENABLING": 70, "PROPOSED/GAP": 25, "PROPOSED/PRODUCTISED": 257} | {"APPROVED/DELIVERY_SERVICE": 35, "APPROVED/ENABLING": 70, "APPROVED/GAP": 25, "APPROVED/PRODUCTISED": 257} |
| worklist (published, no decision) | 0 | 0 |
| targets not estimable (no item delivers them) | 70 | 23 |
| delivery-service two-list disagreement (offering only / capability only) | {"offering_only": 12, "capability_only": 4} | {"offering_only": 12, "capability_only": 4} |

## The mapping of record beside the catalogue (`offering.v_rail_agreement`)

A PRODUCTISED decision is ALIGNED when the catalogue's derivation reaches the decided offering's catalogue twin for the item, CATALOGUE_TO_ALIGN when it reaches other offerings only, and CATALOGUE_UNMAPPED when the item reaches no catalogue offering at all (a service-activity item has no capability, so no derivation); the last two are the catalogue steward's worklist and never a doubt about the decision. A GAP decision is an IP signal, whatever the catalogue reaches for its items. ENABLING and DELIVERY_SERVICE rows are NOT_APPLICABLE: they are not a claim about a built capability.

| Verdict | As found | Approved (all) | Approved (approved rows) |
|---|---|---|---|
| ALIGNED | 0 | 240 | 240 |
| CATALOGUE_TO_ALIGN | 0 | 8 | 8 |
| CATALOGUE_UNMAPPED | 257 | 9 | 9 |
| GAP | 25 | 25 | 25 |
| NOT_APPLICABLE | 105 | 105 | 105 |
| NO_DECISION | 0 | 0 | 0 |

The catalogue derivation's first pick is an alphabetical tie-break among equally overlapping offerings for 96 items in the approved state (pairs by basis/alignment: `{"CATALOGUE_L2/ALIGNED": 331, "CATALOGUE_L2/MULTIPLE_CANDIDATES": 246, "CATALOGUE_L2/PARTIALLY_ALIGNED": 217, "CATALOGUE_L3/PLATFORM_DECLARED": 303}`). It is printed for the record and is never the offering of an item or an estimate line.

### Catalogue bridges to align, by decided offering (approved state)

| Decided offering | Catalogue twin | Items | What the catalogue reaches today |
|---|---|---|---|
| OFF-FSCP | OFF-FSC-PLATFORM | 4 | OFF-AGENTIC-WORKFORCE, OFF-DAO, OFF-DATA-MOD, OFF-DIGITAL-LENDING, OFF-PERSONALIZED-ENGAGEMENT, OFF-SF-OPT |
| OFF-CCM | OFF-CONTACT-CENTER | 2 | OFF-AGENTIC-WORKFORCE, OFF-DAO, OFF-DIGITAL-LENDING |
| OFF-DAO | OFF-DAO | 1 | OFF-DATA-MOD, OFF-SF-OPT |
| OFF-DMOD | OFF-DATA-MOD | 1 | OFF-PERSONALIZED-ENGAGEMENT |

## The gap register (`offering.v_gap_register`)

Every gap is an IP signal: work delivered that no productised offering covers. What the catalogue reaches for its items is the steward's note.

| Cluster | Candidate offering | Active | Items | Catalogue reaches | Named like a catalogue offering | Estimates | Lines | Hours |
|---|---|---|---|---|---|---|---|---|
| GC-FBK | Customer Feedback & Voice of Customer | True | 11 | OFF-CONTACT-CENTER, OFF-DAO, OFF-DATA-MOD |  | 0 | 0 | 0 |
| GC-SEC | Platform Security, Privacy & Audit (Shield) | True | 5 |  |  | 0 | 0 | 0 |
| GC-SALES | Sales Productivity & Prospecting (Sales Engagement) | True | 4 |  |  | 0 | 0 | 0 |
| GC-WLTH | Wealth Planning (Goals & Financial Plans) | True | 4 | OFF-DAO, OFF-DATA-MOD, OFF-FSC-PLATFORM |  | 0 | 0 | 0 |
| GC-INS | Insurance Distribution & Policy Management (FSC Insurance) | True | 1 | OFF-DAO, OFF-DATA-MOD, OFF-FSC-PLATFORM |  | 0 | 0 | 0 |
| GC-INT | API & Integration Platform (Integration Factory) | True | 0 |  | OFF-API-INTEG | 0 | 0 | 0 |

## Catalogue offering coverage (`offering.v_catalogue_offering_coverage`, approved state)

| Catalogue offering | Contract offering | Items reached | First pick | Items decided | First pick productised elsewhere | …enabling | …delivery service | …gap |
|---|---|---|---|---|---|---|---|---|
| OFF-API-INTEG API & Integration Platform (Integration Factory) | — not in the contract | 9 | 0 | 0 | 0 | 0 | 0 | 0 |
| OFF-FRAUD-COMP Fraud & Compliance Solution | — not in the contract | 30 | 0 | 0 | 0 | 0 | 0 | 0 |
| OFF-LOYALTY Customer Loyalty & Retention | — not in the contract | 22 | 0 | 0 | 0 | 0 | 0 | 0 |
| OFF-MMS Modern Managed Services | — not in the contract | 19 | 0 | 0 | 0 | 0 | 0 | 0 |
| OFF-PMI Post-Merger Integration Solution | — not in the contract | 30 | 0 | 0 | 0 | 0 | 0 | 0 |
| OFF-PERSONALIZED-ENGAGEMENT Personalized Customer Engagement | OFF-PCE | 176 | 107 | 85 | 1 | 19 | 6 | 0 |
| OFF-DAO Digital Account Opening & Onboarding | OFF-DAO | 123 | 70 | 21 | 35 | 10 | 0 | 5 |
| OFF-DATA-MOD Data Modernization & AI Platform | OFF-DMOD | 187 | 55 | 45 | 3 | 2 | 0 | 10 |
| OFF-AGENTIC-WORKFORCE Agentic Workforce | OFF-AGW | 130 | 34 | 20 | 8 | 10 | 1 | 0 |
| OFF-CONTACT-CENTER Omnichannel Contact Center Modernization | OFF-CCM | 88 | 29 | 26 | 1 | 2 | 1 | 1 |
| OFF-FSC-PLATFORM Financial Services Customer Platform | OFF-FSCP | 193 | 21 | 53 | 0 | 8 | 0 | 0 |
| OFF-SF-OPT Salesforce Platform Optimization & Governance | OFF-SPOG | 34 | 11 | 4 | 2 | 3 | 3 | 0 |
| OFF-DIGITAL-LENDING Digital Lending Platform | OFF-DLP | 56 | 2 | 3 | 0 | 0 | 0 | 0 |

## The catalogue aligned to the offerings (`offering.v_scope_item_alignment`, approved state, before any alignment is written)

Per offering of record: how many items address sub-capabilities the twin's catalogue matrix lists (accuracy), and how the catalogue reaches the offering (matrix, approved inclusion, not yet). `qa/offering_map/alignment_report.py` runs the alignment and writes the per-item evaluation.

| Offering | Items | Supported | Partial | Unsupported | No sub-cap | Accuracy % | Matrix | Inclusion | Not reached |
|---|---|---|---|---|---|---|---|---|---|
| OFF-PCE | 98 | 93 | 3 | 2 | 0 | 94.9 | 91 | 0 | 7 |
| OFF-DMOD | 58 | 57 | 1 | 0 | 0 | 98.3 | 53 | 0 | 5 |
| OFF-FSCP | 57 | 52 | 0 | 5 | 0 | 91.2 | 45 | 0 | 12 |
| OFF-DAO | 37 | 34 | 1 | 2 | 0 | 91.9 | 23 | 0 | 14 |
| OFF-CCM | 28 | 27 | 0 | 1 | 0 | 96.4 | 22 | 0 | 6 |
| OFF-AGW | 20 | 16 | 0 | 1 | 3 | 80.0 | 15 | 0 | 5 |
| OFF-DLP | 7 | 6 | 0 | 1 | 0 | 85.7 | 3 | 0 | 4 |
| OFF-SPOG | 5 | 3 | 0 | 0 | 2 | 60.0 | 3 | 0 | 2 |

accuracy × reach: `{"NO_SUB_CAPABILITY/NONE": 4, "PARTIAL/MATRIX": 5, "SUPPORTED/MATRIX": 221, "SUPPORTED/NONE": 17, "UNSUPPORTED/NONE": 10}`

## Estimates (as found)

`{"estimates": 0, "lines": 0, "library_lines": 0, "resolutions": 0, "by_method": {}}`

## The catalogue steward's worklist: items to align or to bridge (approved state)

| Scope Item | Platform | Decided | Twin | Catalogue reaches | Catalogue first pick | Tie-break |
|---|---|---|---|---|---|---|
| SI-AGF-010 | Agentforce | OFF-AGW | OFF-AGENTIC-WORKFORCE |  |  |  |
| SI-AGF-011 | Agentforce | OFF-AGW | OFF-AGENTIC-WORKFORCE |  |  |  |
| SI-AGF-014 | Agentforce | OFF-AGW | OFF-AGENTIC-WORKFORCE |  |  |  |
| SI-CHM-003 | Change Management | OFF-SPOG | OFF-SF-OPT |  |  |  |
| SI-DC-025 | Data Cloud | OFF-DMOD | OFF-DATA-MOD | OFF-PERSONALIZED-ENGAGEMENT | OFF-PERSONALIZED-ENGAGEMENT |  |
| SI-FSC-009 | Financial Services Cloud | OFF-CCM | OFF-CONTACT-CENTER | OFF-AGENTIC-WORKFORCE | OFF-AGENTIC-WORKFORCE |  |
| SI-FSC-041 | Financial Services Cloud | OFF-DAO | OFF-DAO | OFF-DATA-MOD, OFF-SF-OPT | OFF-SF-OPT |  |
| SI-FSC-046 | Financial Services Cloud | OFF-FSCP | OFF-FSC-PLATFORM | OFF-AGENTIC-WORKFORCE, OFF-PERSONALIZED-ENGAGEMENT | OFF-AGENTIC-WORKFORCE | yes |
| SI-FSC-047 | Financial Services Cloud | OFF-FSCP | OFF-FSC-PLATFORM | OFF-DATA-MOD, OFF-PERSONALIZED-ENGAGEMENT | OFF-DATA-MOD | yes |
| SI-FSC-104 | Financial Services Cloud | OFF-FSCP | OFF-FSC-PLATFORM |  |  |  |
| SI-FSC-105 | Financial Services Cloud | OFF-FSCP | OFF-FSC-PLATFORM |  |  |  |
| SI-FSC-113 | Financial Services Cloud | OFF-FSCP | OFF-FSC-PLATFORM | OFF-DAO, OFF-DIGITAL-LENDING | OFF-DAO | yes |
| SI-FSC-117 | Financial Services Cloud | OFF-CCM | OFF-CONTACT-CENTER | OFF-DAO, OFF-DIGITAL-LENDING | OFF-DAO | yes |
| SI-MC-005 | Marketing Cloud | OFF-PCE | OFF-PERSONALIZED-ENGAGEMENT |  |  |  |
| SI-MCN-022 | Marketing Cloud Next | OFF-PCE | OFF-PERSONALIZED-ENGAGEMENT |  |  |  |
| SI-MS-002 | MuleSoft | OFF-FSCP | OFF-FSC-PLATFORM | OFF-SF-OPT | OFF-SF-OPT |  |
| SI-MS-011 | MuleSoft | OFF-AGW | OFF-AGENTIC-WORKFORCE |  |  |  |
