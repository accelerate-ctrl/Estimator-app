# Traceability audit — both rails, every published Scope Item (2026-10-07 17:00 UTC)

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
| ALIGNED | 0 | 120 | 120 |
| CATALOGUE_TO_ALIGN | 0 | 110 | 110 |
| CATALOGUE_UNMAPPED | 257 | 27 | 27 |
| GAP | 25 | 25 | 25 |
| NOT_APPLICABLE | 105 | 105 | 105 |
| NO_DECISION | 0 | 0 | 0 |

The catalogue derivation's first pick is an alphabetical tie-break among equally overlapping offerings for 152 items in the approved state (pairs by basis/alignment: `{"CATALOGUE_L2/ALIGNED": 137, "CATALOGUE_L2/MULTIPLE_CANDIDATES": 447, "CATALOGUE_L2/PARTIALLY_ALIGNED": 169, "CATALOGUE_L3/PLATFORM_DECLARED": 443}`). It is printed for the record and is never the offering of an item or an estimate line.

### Catalogue bridges to align, by decided offering (approved state)

| Decided offering | Catalogue twin | Items | What the catalogue reaches today |
|---|---|---|---|
| OFF-FSCP | OFF-FSC-PLATFORM | 41 | OFF-AGENTIC-WORKFORCE, OFF-API-INTEG, OFF-DAO, OFF-DATA-MOD, OFF-DIGITAL-LENDING, OFF-MMS, OFF-PMI, OFF-SF-OPT |
| OFF-PCE | OFF-PERSONALIZED-ENGAGEMENT | 41 | OFF-AGENTIC-WORKFORCE, OFF-API-INTEG, OFF-DATA-MOD, OFF-FSC-PLATFORM, OFF-PMI, OFF-SF-OPT |
| OFF-DAO | OFF-DAO | 20 | OFF-AGENTIC-WORKFORCE, OFF-API-INTEG, OFF-CONTACT-CENTER, OFF-DATA-MOD, OFF-DIGITAL-LENDING, OFF-FRAUD-COMP, OFF-PERSONALIZED-ENGAGEMENT, OFF-PMI, OFF-SF-OPT |
| OFF-DMOD | OFF-DATA-MOD | 3 | OFF-AGENTIC-WORKFORCE, OFF-API-INTEG, OFF-PMI |
| OFF-CCM | OFF-CONTACT-CENTER | 2 | OFF-AGENTIC-WORKFORCE, OFF-DIGITAL-LENDING |
| OFF-SPOG | OFF-SF-OPT | 2 | OFF-API-INTEG |
| OFF-AGW | OFF-AGENTIC-WORKFORCE | 1 | OFF-API-INTEG |

## The gap register (`offering.v_gap_register`)

Every gap is an IP signal: work delivered that no productised offering covers. What the catalogue reaches for its items is the steward's note.

| Cluster | Candidate offering | Active | Items | Catalogue reaches | Named like a catalogue offering | Estimates | Lines | Hours |
|---|---|---|---|---|---|---|---|---|
| GC-FBK | Customer Feedback & Voice of Customer | True | 11 | OFF-CONTACT-CENTER, OFF-DATA-MOD |  | 0 | 0 | 0 |
| GC-SEC | Platform Security, Privacy & Audit (Shield) | True | 5 | OFF-FRAUD-COMP, OFF-MMS |  | 0 | 0 | 0 |
| GC-SALES | Sales Productivity & Prospecting (Sales Engagement) | True | 4 |  |  | 0 | 0 | 0 |
| GC-WLTH | Wealth Planning (Goals & Financial Plans) | True | 4 | OFF-API-INTEG, OFF-PMI |  | 0 | 0 | 0 |
| GC-INS | Insurance Distribution & Policy Management (FSC Insurance) | True | 1 | OFF-API-INTEG, OFF-PMI |  | 0 | 0 | 0 |
| GC-INT | API & Integration Platform (Integration Factory) | True | 0 |  | OFF-API-INTEG | 0 | 0 | 0 |

## Catalogue offering coverage (`offering.v_catalogue_offering_coverage`, approved state)

| Catalogue offering | Contract offering | Items reached | First pick | Items decided | First pick productised elsewhere | …enabling | …delivery service | …gap |
|---|---|---|---|---|---|---|---|---|
| OFF-API-INTEG API & Integration Platform (Integration Factory) | — not in the contract | 98 | 84 | 0 | 54 | 19 | 6 | 5 |
| OFF-FRAUD-COMP Fraud & Compliance Solution | — not in the contract | 73 | 6 | 0 | 1 | 2 | 0 | 3 |
| OFF-PMI Post-Merger Integration Solution | — not in the contract | 129 | 6 | 0 | 3 | 3 | 0 | 0 |
| OFF-MMS Modern Managed Services | — not in the contract | 38 | 1 | 0 | 0 | 1 | 0 | 0 |
| OFF-LOYALTY Customer Loyalty & Retention | — not in the contract | 50 | 0 | 0 | 0 | 0 | 0 | 0 |
| OFF-AGENTIC-WORKFORCE Agentic Workforce | OFF-AGW | 143 | 86 | 20 | 54 | 19 | 2 | 0 |
| OFF-DATA-MOD Data Modernization & AI Platform | OFF-DMOD | 130 | 74 | 45 | 31 | 4 | 0 | 10 |
| OFF-CONTACT-CENTER Omnichannel Contact Center Modernization | OFF-CCM | 102 | 40 | 26 | 11 | 5 | 1 | 1 |
| OFF-DIGITAL-LENDING Digital Lending Platform | OFF-DLP | 70 | 9 | 3 | 4 | 3 | 0 | 0 |
| OFF-PERSONALIZED-ENGAGEMENT Personalized Customer Engagement | OFF-PCE | 124 | 4 | 85 | 0 | 0 | 1 | 0 |
| OFF-SF-OPT Salesforce Platform Optimization & Governance | OFF-SPOG | 30 | 4 | 4 | 4 | 0 | 0 | 0 |
| OFF-DAO Digital Account Opening & Onboarding | OFF-DAO | 68 | 1 | 21 | 0 | 0 | 0 | 0 |
| OFF-FSC-PLATFORM Financial Services Customer Platform | OFF-FSCP | 141 | 0 | 53 | 0 | 0 | 0 | 0 |

## The catalogue aligned to the offerings (`offering.v_scope_item_alignment`, approved state, before any alignment is written)

Per offering of record: how many items address sub-capabilities the twin's catalogue matrix lists (accuracy), and how the catalogue reaches the offering (matrix, approved inclusion, not yet). `qa/offering_map/alignment_report.py` runs the alignment and writes the per-item evaluation.

| Offering | Items | Supported | Partial | Unsupported | No sub-cap | Accuracy % | Matrix | Inclusion | Not reached |
|---|---|---|---|---|---|---|---|---|---|
| OFF-PCE | 98 | 19 | 28 | 51 | 0 | 19.4 | 40 | 0 | 58 |
| OFF-DMOD | 58 | 29 | 19 | 10 | 0 | 50.0 | 37 | 0 | 21 |
| OFF-FSCP | 57 | 9 | 0 | 48 | 0 | 15.8 | 4 | 0 | 53 |
| OFF-DAO | 37 | 15 | 0 | 22 | 0 | 40.5 | 1 | 0 | 36 |
| OFF-CCM | 28 | 26 | 0 | 2 | 0 | 92.9 | 22 | 0 | 6 |
| OFF-AGW | 20 | 16 | 0 | 1 | 3 | 80.0 | 15 | 0 | 5 |
| OFF-DLP | 7 | 6 | 0 | 1 | 0 | 85.7 | 2 | 0 | 5 |
| OFF-SPOG | 5 | 0 | 1 | 2 | 2 | 0.0 | 1 | 0 | 4 |

accuracy × reach: `{"NO_SUB_CAPABILITY/NONE": 4, "PARTIAL/MATRIX": 46, "PARTIAL/NONE": 1, "SUPPORTED/MATRIX": 63, "SUPPORTED/NONE": 20, "UNSUPPORTED/NONE": 123}`

## Estimates (as found)

`{"estimates": 0, "lines": 0, "library_lines": 0, "resolutions": 0, "by_method": {}}`

## The catalogue steward's worklist: items to align or to bridge (approved state)

| Scope Item | Platform | Decided | Twin | Catalogue reaches | Catalogue first pick | Tie-break |
|---|---|---|---|---|---|---|
| SI-AGF-010 | Agentforce | OFF-AGW | OFF-AGENTIC-WORKFORCE |  |  |  |
| SI-AGF-011 | Agentforce | OFF-AGW | OFF-AGENTIC-WORKFORCE |  |  |  |
| SI-AGF-014 | Agentforce | OFF-AGW | OFF-AGENTIC-WORKFORCE |  |  |  |
| SI-CHM-003 | Change Management | OFF-SPOG | OFF-SF-OPT |  |  |  |
| SI-DC-006 | Data Cloud | OFF-PCE | OFF-PERSONALIZED-ENGAGEMENT | OFF-DATA-MOD | OFF-DATA-MOD |  |
| SI-DC-008 | Data Cloud | OFF-PCE | OFF-PERSONALIZED-ENGAGEMENT | OFF-DATA-MOD | OFF-DATA-MOD |  |
| SI-DC-011 | Data Cloud | OFF-DMOD | OFF-DATA-MOD |  |  |  |
| SI-DC-012 | Data Cloud | OFF-DMOD | OFF-DATA-MOD | OFF-API-INTEG, OFF-PMI | OFF-API-INTEG | yes |
| SI-DC-013 | Data Cloud | OFF-DMOD | OFF-DATA-MOD | OFF-API-INTEG, OFF-PMI | OFF-API-INTEG | yes |
| SI-DC-014 | Data Cloud | OFF-DMOD | OFF-DATA-MOD |  |  |  |
| SI-DC-015 | Data Cloud | OFF-DMOD | OFF-DATA-MOD |  |  |  |
| SI-DC-023 | Data Cloud | OFF-DMOD | OFF-DATA-MOD |  |  |  |
| SI-DC-025 | Data Cloud | OFF-DMOD | OFF-DATA-MOD |  |  |  |
| SI-DC-029 | Data Cloud | OFF-DMOD | OFF-DATA-MOD |  |  |  |
| SI-DC-041 | Data Cloud | OFF-DMOD | OFF-DATA-MOD |  |  |  |
| SI-DC-042 | Data Cloud | OFF-DMOD | OFF-DATA-MOD | OFF-AGENTIC-WORKFORCE | OFF-AGENTIC-WORKFORCE |  |
| SI-EXP-001 | Experience Cloud | OFF-DAO | OFF-DAO | OFF-AGENTIC-WORKFORCE, OFF-CONTACT-CENTER, OFF-PERSONALIZED-ENGAGEMENT | OFF-AGENTIC-WORKFORCE | yes |
| SI-EXP-002 | Experience Cloud | OFF-DAO | OFF-DAO | OFF-CONTACT-CENTER | OFF-CONTACT-CENTER |  |
| SI-EXP-004 | Experience Cloud | OFF-DAO | OFF-DAO | OFF-CONTACT-CENTER | OFF-CONTACT-CENTER |  |
| SI-EXP-006 | Experience Cloud | OFF-DAO | OFF-DAO | OFF-CONTACT-CENTER | OFF-CONTACT-CENTER |  |
| SI-EXP-007 | Experience Cloud | OFF-DAO | OFF-DAO | OFF-CONTACT-CENTER | OFF-CONTACT-CENTER |  |
| SI-EXP-008 | Experience Cloud | OFF-DAO | OFF-DAO | OFF-CONTACT-CENTER | OFF-CONTACT-CENTER |  |
| SI-EXP-009 | Experience Cloud | OFF-DAO | OFF-DAO | OFF-CONTACT-CENTER | OFF-CONTACT-CENTER |  |
| SI-EXP-010 | Experience Cloud | OFF-DAO | OFF-DAO | OFF-CONTACT-CENTER | OFF-CONTACT-CENTER |  |
| SI-EXP-012 | Experience Cloud | OFF-DAO | OFF-DAO | OFF-CONTACT-CENTER | OFF-CONTACT-CENTER |  |
| SI-EXP-013 | Experience Cloud | OFF-DAO | OFF-DAO | OFF-CONTACT-CENTER | OFF-CONTACT-CENTER |  |
| SI-EXP-015 | Experience Cloud | OFF-DAO | OFF-DAO | OFF-CONTACT-CENTER | OFF-CONTACT-CENTER |  |
| SI-FSC-001 | Financial Services Cloud | OFF-FSCP | OFF-FSC-PLATFORM | OFF-API-INTEG, OFF-PMI | OFF-API-INTEG | yes |
| SI-FSC-002 | Financial Services Cloud | OFF-FSCP | OFF-FSC-PLATFORM | OFF-API-INTEG, OFF-PMI | OFF-API-INTEG | yes |
| SI-FSC-003 | Financial Services Cloud | OFF-FSCP | OFF-FSC-PLATFORM | OFF-API-INTEG, OFF-PMI | OFF-API-INTEG | yes |
| SI-FSC-004 | Financial Services Cloud | OFF-FSCP | OFF-FSC-PLATFORM | OFF-API-INTEG, OFF-PMI | OFF-API-INTEG | yes |
| SI-FSC-005 | Financial Services Cloud | OFF-FSCP | OFF-FSC-PLATFORM | OFF-AGENTIC-WORKFORCE, OFF-MMS | OFF-AGENTIC-WORKFORCE | yes |
| SI-FSC-006 | Financial Services Cloud | OFF-FSCP | OFF-FSC-PLATFORM | OFF-AGENTIC-WORKFORCE, OFF-MMS | OFF-AGENTIC-WORKFORCE | yes |
| SI-FSC-009 | Financial Services Cloud | OFF-CCM | OFF-CONTACT-CENTER | OFF-AGENTIC-WORKFORCE | OFF-AGENTIC-WORKFORCE |  |
| SI-FSC-038 | Financial Services Cloud | OFF-FSCP | OFF-FSC-PLATFORM | OFF-AGENTIC-WORKFORCE, OFF-MMS | OFF-AGENTIC-WORKFORCE | yes |
| SI-FSC-039 | Financial Services Cloud | OFF-FSCP | OFF-FSC-PLATFORM | OFF-API-INTEG, OFF-PMI | OFF-API-INTEG | yes |
| SI-FSC-041 | Financial Services Cloud | OFF-DAO | OFF-DAO | OFF-DATA-MOD, OFF-FRAUD-COMP, OFF-SF-OPT | OFF-DATA-MOD | yes |
| SI-FSC-045 | Financial Services Cloud | OFF-FSCP | OFF-FSC-PLATFORM |  |  |  |
| SI-FSC-046 | Financial Services Cloud | OFF-FSCP | OFF-FSC-PLATFORM | OFF-AGENTIC-WORKFORCE | OFF-AGENTIC-WORKFORCE |  |
| SI-FSC-047 | Financial Services Cloud | OFF-FSCP | OFF-FSC-PLATFORM | OFF-DATA-MOD | OFF-DATA-MOD |  |
| SI-FSC-055 | Financial Services Cloud | OFF-FSCP | OFF-FSC-PLATFORM | OFF-API-INTEG, OFF-PMI | OFF-API-INTEG | yes |
| SI-FSC-056 | Financial Services Cloud | OFF-FSCP | OFF-FSC-PLATFORM | OFF-API-INTEG, OFF-PMI | OFF-API-INTEG | yes |
| SI-FSC-057 | Financial Services Cloud | OFF-FSCP | OFF-FSC-PLATFORM | OFF-API-INTEG, OFF-PMI | OFF-API-INTEG | yes |
| SI-FSC-058 | Financial Services Cloud | OFF-FSCP | OFF-FSC-PLATFORM | OFF-API-INTEG, OFF-PMI | OFF-API-INTEG | yes |
| SI-FSC-059 | Financial Services Cloud | OFF-FSCP | OFF-FSC-PLATFORM | OFF-API-INTEG, OFF-PMI | OFF-API-INTEG | yes |
| SI-FSC-062 | Financial Services Cloud | OFF-FSCP | OFF-FSC-PLATFORM | OFF-API-INTEG, OFF-PMI | OFF-API-INTEG | yes |
| SI-FSC-063 | Financial Services Cloud | OFF-FSCP | OFF-FSC-PLATFORM | OFF-API-INTEG, OFF-PMI | OFF-API-INTEG | yes |
| SI-FSC-065 | Financial Services Cloud | OFF-FSCP | OFF-FSC-PLATFORM | OFF-API-INTEG, OFF-PMI | OFF-API-INTEG | yes |
| SI-FSC-066 | Financial Services Cloud | OFF-FSCP | OFF-FSC-PLATFORM | OFF-API-INTEG, OFF-PMI | OFF-API-INTEG | yes |
| SI-FSC-067 | Financial Services Cloud | OFF-FSCP | OFF-FSC-PLATFORM | OFF-API-INTEG, OFF-PMI | OFF-API-INTEG | yes |
| SI-FSC-068 | Financial Services Cloud | OFF-FSCP | OFF-FSC-PLATFORM | OFF-API-INTEG, OFF-PMI | OFF-API-INTEG | yes |
| SI-FSC-069 | Financial Services Cloud | OFF-FSCP | OFF-FSC-PLATFORM | OFF-API-INTEG, OFF-PMI | OFF-API-INTEG | yes |
| SI-FSC-070 | Financial Services Cloud | OFF-FSCP | OFF-FSC-PLATFORM | OFF-API-INTEG, OFF-PMI | OFF-API-INTEG | yes |
| SI-FSC-073 | Financial Services Cloud | OFF-FSCP | OFF-FSC-PLATFORM | OFF-API-INTEG, OFF-PMI | OFF-API-INTEG | yes |
| SI-FSC-076 | Financial Services Cloud | OFF-FSCP | OFF-FSC-PLATFORM | OFF-API-INTEG, OFF-PMI | OFF-API-INTEG | yes |
| SI-FSC-077 | Financial Services Cloud | OFF-DAO | OFF-DAO | OFF-API-INTEG, OFF-PMI | OFF-API-INTEG | yes |
| SI-FSC-078 | Financial Services Cloud | OFF-DAO | OFF-DAO | OFF-API-INTEG, OFF-PMI | OFF-API-INTEG | yes |
| SI-FSC-079 | Financial Services Cloud | OFF-FSCP | OFF-FSC-PLATFORM | OFF-API-INTEG, OFF-PMI | OFF-API-INTEG | yes |
| SI-FSC-080 | Financial Services Cloud | OFF-FSCP | OFF-FSC-PLATFORM | OFF-API-INTEG, OFF-PMI | OFF-API-INTEG | yes |
| SI-FSC-081 | Financial Services Cloud | OFF-FSCP | OFF-FSC-PLATFORM | OFF-API-INTEG, OFF-PMI | OFF-API-INTEG | yes |
| SI-FSC-082 | Financial Services Cloud | OFF-FSCP | OFF-FSC-PLATFORM | OFF-API-INTEG, OFF-PMI | OFF-API-INTEG | yes |
| SI-FSC-083 | Financial Services Cloud | OFF-FSCP | OFF-FSC-PLATFORM | OFF-API-INTEG, OFF-PMI | OFF-API-INTEG | yes |
| SI-FSC-084 | Financial Services Cloud | OFF-FSCP | OFF-FSC-PLATFORM | OFF-API-INTEG, OFF-PMI | OFF-API-INTEG | yes |
| SI-FSC-085 | Financial Services Cloud | OFF-FSCP | OFF-FSC-PLATFORM | OFF-API-INTEG, OFF-PMI | OFF-API-INTEG | yes |
| SI-FSC-086 | Financial Services Cloud | OFF-FSCP | OFF-FSC-PLATFORM | OFF-API-INTEG, OFF-PMI | OFF-API-INTEG | yes |
| SI-FSC-101 | Financial Services Cloud | OFF-FSCP | OFF-FSC-PLATFORM |  |  |  |
| SI-FSC-102 | Financial Services Cloud | OFF-FSCP | OFF-FSC-PLATFORM |  |  |  |
| SI-FSC-103 | Financial Services Cloud | OFF-FSCP | OFF-FSC-PLATFORM |  |  |  |
| SI-FSC-104 | Financial Services Cloud | OFF-FSCP | OFF-FSC-PLATFORM |  |  |  |
| SI-FSC-105 | Financial Services Cloud | OFF-FSCP | OFF-FSC-PLATFORM |  |  |  |
| SI-FSC-113 | Financial Services Cloud | OFF-FSCP | OFF-FSC-PLATFORM | OFF-DIGITAL-LENDING | OFF-DIGITAL-LENDING |  |
| SI-FSC-115 | Financial Services Cloud | OFF-DAO | OFF-DAO | OFF-DIGITAL-LENDING | OFF-DIGITAL-LENDING |  |
| SI-FSC-116 | Financial Services Cloud | OFF-DAO | OFF-DAO | OFF-DIGITAL-LENDING | OFF-DIGITAL-LENDING |  |
| SI-FSC-117 | Financial Services Cloud | OFF-CCM | OFF-CONTACT-CENTER | OFF-DIGITAL-LENDING | OFF-DIGITAL-LENDING |  |
| SI-FSC-119 | Financial Services Cloud | OFF-FSCP | OFF-FSC-PLATFORM |  |  |  |
| SI-FSC-120 | Financial Services Cloud | OFF-FSCP | OFF-FSC-PLATFORM |  |  |  |
| SI-FSC-121 | Financial Services Cloud | OFF-FSCP | OFF-FSC-PLATFORM |  |  |  |
| SI-FSC-137 | Financial Services Cloud | OFF-FSCP | OFF-FSC-PLATFORM | OFF-PMI | OFF-PMI |  |
| SI-FSC-138 | Financial Services Cloud | OFF-FSCP | OFF-FSC-PLATFORM | OFF-PMI | OFF-PMI |  |
| SI-MC-003 | Marketing Cloud | OFF-PCE | OFF-PERSONALIZED-ENGAGEMENT | OFF-AGENTIC-WORKFORCE | OFF-AGENTIC-WORKFORCE |  |
| SI-MC-005 | Marketing Cloud | OFF-PCE | OFF-PERSONALIZED-ENGAGEMENT |  |  |  |
| SI-MC-006 | Marketing Cloud | OFF-PCE | OFF-PERSONALIZED-ENGAGEMENT | OFF-SF-OPT | OFF-SF-OPT |  |
| SI-MC-007 | Marketing Cloud | OFF-PCE | OFF-PERSONALIZED-ENGAGEMENT | OFF-API-INTEG, OFF-PMI | OFF-API-INTEG | yes |
| SI-MC-029 | Marketing Cloud | OFF-PCE | OFF-PERSONALIZED-ENGAGEMENT | OFF-DATA-MOD | OFF-DATA-MOD |  |
| SI-MC-031 | Marketing Cloud | OFF-PCE | OFF-PERSONALIZED-ENGAGEMENT | OFF-DATA-MOD | OFF-DATA-MOD |  |
| SI-MC-032 | Marketing Cloud | OFF-PCE | OFF-PERSONALIZED-ENGAGEMENT | OFF-DATA-MOD | OFF-DATA-MOD |  |
| SI-MC-033 | Marketing Cloud | OFF-PCE | OFF-PERSONALIZED-ENGAGEMENT | OFF-DATA-MOD | OFF-DATA-MOD |  |
| SI-MC-034 | Marketing Cloud | OFF-PCE | OFF-PERSONALIZED-ENGAGEMENT | OFF-DATA-MOD | OFF-DATA-MOD |  |
| SI-MC-035 | Marketing Cloud | OFF-PCE | OFF-PERSONALIZED-ENGAGEMENT | OFF-DATA-MOD | OFF-DATA-MOD |  |
| SI-MC-036 | Marketing Cloud | OFF-PCE | OFF-PERSONALIZED-ENGAGEMENT | OFF-DATA-MOD | OFF-DATA-MOD |  |
| SI-MC-037 | Marketing Cloud | OFF-PCE | OFF-PERSONALIZED-ENGAGEMENT | OFF-DATA-MOD | OFF-DATA-MOD |  |
| SI-MC-038 | Marketing Cloud | OFF-PCE | OFF-PERSONALIZED-ENGAGEMENT | OFF-DATA-MOD | OFF-DATA-MOD |  |
| SI-MC-039 | Marketing Cloud | OFF-PCE | OFF-PERSONALIZED-ENGAGEMENT | OFF-DATA-MOD | OFF-DATA-MOD |  |
| SI-MC-040 | Marketing Cloud | OFF-PCE | OFF-PERSONALIZED-ENGAGEMENT | OFF-DATA-MOD | OFF-DATA-MOD |  |
| SI-MCN-001 | Marketing Cloud Next | OFF-PCE | OFF-PERSONALIZED-ENGAGEMENT | OFF-AGENTIC-WORKFORCE | OFF-AGENTIC-WORKFORCE |  |
| SI-MCN-002 | Marketing Cloud Next | OFF-PCE | OFF-PERSONALIZED-ENGAGEMENT | OFF-DATA-MOD | OFF-DATA-MOD |  |
| SI-MCN-003 | Marketing Cloud Next | OFF-PCE | OFF-PERSONALIZED-ENGAGEMENT | OFF-AGENTIC-WORKFORCE, OFF-DATA-MOD | OFF-AGENTIC-WORKFORCE | yes |
| SI-MCN-004 | Marketing Cloud Next | OFF-PCE | OFF-PERSONALIZED-ENGAGEMENT | OFF-AGENTIC-WORKFORCE, OFF-DATA-MOD | OFF-AGENTIC-WORKFORCE | yes |
| SI-MCN-005 | Marketing Cloud Next | OFF-PCE | OFF-PERSONALIZED-ENGAGEMENT | OFF-DATA-MOD | OFF-DATA-MOD |  |
| SI-MCN-006 | Marketing Cloud Next | OFF-PCE | OFF-PERSONALIZED-ENGAGEMENT | OFF-DATA-MOD | OFF-DATA-MOD |  |
| SI-MCN-007 | Marketing Cloud Next | OFF-PCE | OFF-PERSONALIZED-ENGAGEMENT | OFF-DATA-MOD | OFF-DATA-MOD |  |
| SI-MCN-008 | Marketing Cloud Next | OFF-PCE | OFF-PERSONALIZED-ENGAGEMENT | OFF-AGENTIC-WORKFORCE | OFF-AGENTIC-WORKFORCE |  |
| SI-MCN-009 | Marketing Cloud Next | OFF-PCE | OFF-PERSONALIZED-ENGAGEMENT | OFF-AGENTIC-WORKFORCE | OFF-AGENTIC-WORKFORCE |  |
| SI-MCN-010 | Marketing Cloud Next | OFF-PCE | OFF-PERSONALIZED-ENGAGEMENT | OFF-AGENTIC-WORKFORCE | OFF-AGENTIC-WORKFORCE |  |
| SI-MCN-011 | Marketing Cloud Next | OFF-PCE | OFF-PERSONALIZED-ENGAGEMENT | OFF-SF-OPT | OFF-SF-OPT |  |
| SI-MCN-013 | Marketing Cloud Next | OFF-PCE | OFF-PERSONALIZED-ENGAGEMENT |  |  |  |
| SI-MCN-014 | Marketing Cloud Next | OFF-PCE | OFF-PERSONALIZED-ENGAGEMENT |  |  |  |
| SI-MCN-015 | Marketing Cloud Next | OFF-PCE | OFF-PERSONALIZED-ENGAGEMENT |  |  |  |
| SI-MCN-017 | Marketing Cloud Next | OFF-PCE | OFF-PERSONALIZED-ENGAGEMENT | OFF-AGENTIC-WORKFORCE, OFF-SF-OPT | OFF-SF-OPT |  |
| SI-MCN-018 | Marketing Cloud Next | OFF-PCE | OFF-PERSONALIZED-ENGAGEMENT | OFF-AGENTIC-WORKFORCE, OFF-SF-OPT | OFF-SF-OPT |  |
| SI-MCN-020 | Marketing Cloud Next | OFF-PCE | OFF-PERSONALIZED-ENGAGEMENT | OFF-API-INTEG, OFF-PMI | OFF-API-INTEG | yes |
| SI-MCN-021 | Marketing Cloud Next | OFF-PCE | OFF-PERSONALIZED-ENGAGEMENT | OFF-DATA-MOD | OFF-DATA-MOD |  |
| SI-MCN-022 | Marketing Cloud Next | OFF-PCE | OFF-PERSONALIZED-ENGAGEMENT |  |  |  |
| SI-MS-002 | MuleSoft | OFF-FSCP | OFF-FSC-PLATFORM | OFF-API-INTEG, OFF-PMI, OFF-SF-OPT | OFF-API-INTEG |  |
| SI-MS-006 | MuleSoft | OFF-FSCP | OFF-FSC-PLATFORM | OFF-API-INTEG, OFF-DAO, OFF-DATA-MOD, OFF-PMI | OFF-API-INTEG | yes |
| SI-MS-008 | MuleSoft | OFF-FSCP | OFF-FSC-PLATFORM | OFF-API-INTEG, OFF-DAO, OFF-DATA-MOD, OFF-PMI | OFF-API-INTEG | yes |
| SI-MS-009 | MuleSoft | OFF-FSCP | OFF-FSC-PLATFORM | OFF-API-INTEG, OFF-DAO, OFF-DATA-MOD, OFF-PMI | OFF-API-INTEG | yes |
| SI-MS-010 | MuleSoft | OFF-FSCP | OFF-FSC-PLATFORM | OFF-API-INTEG, OFF-DAO, OFF-DATA-MOD, OFF-PMI | OFF-API-INTEG | yes |
| SI-MS-011 | MuleSoft | OFF-AGW | OFF-AGENTIC-WORKFORCE | OFF-API-INTEG | OFF-API-INTEG |  |
| SI-MS-017 | MuleSoft | OFF-SPOG | OFF-SF-OPT | OFF-API-INTEG | OFF-API-INTEG |  |
| SI-MS-018 | MuleSoft | OFF-SPOG | OFF-SF-OPT | OFF-API-INTEG | OFF-API-INTEG |  |
| SI-MS-023 | MuleSoft | OFF-DAO | OFF-DAO | OFF-AGENTIC-WORKFORCE, OFF-CONTACT-CENTER, OFF-DATA-MOD | OFF-DATA-MOD |  |
| SI-MS-024 | MuleSoft | OFF-DAO | OFF-DAO | OFF-AGENTIC-WORKFORCE, OFF-CONTACT-CENTER, OFF-DATA-MOD | OFF-DATA-MOD |  |
| SI-MS-025 | MuleSoft | OFF-DAO | OFF-DAO | OFF-AGENTIC-WORKFORCE, OFF-CONTACT-CENTER, OFF-DATA-MOD | OFF-DATA-MOD |  |
| SI-MS-026 | MuleSoft | OFF-DAO | OFF-DAO | OFF-AGENTIC-WORKFORCE, OFF-CONTACT-CENTER, OFF-DATA-MOD | OFF-DATA-MOD |  |
| SI-PERS-001 | Salesforce Personalization | OFF-PCE | OFF-PERSONALIZED-ENGAGEMENT | OFF-AGENTIC-WORKFORCE | OFF-AGENTIC-WORKFORCE |  |
| SI-PERS-002 | Salesforce Personalization | OFF-PCE | OFF-PERSONALIZED-ENGAGEMENT | OFF-AGENTIC-WORKFORCE | OFF-AGENTIC-WORKFORCE |  |
| SI-PERS-003 | Salesforce Personalization | OFF-PCE | OFF-PERSONALIZED-ENGAGEMENT | OFF-AGENTIC-WORKFORCE | OFF-AGENTIC-WORKFORCE |  |
| SI-PERS-004 | Salesforce Personalization | OFF-PCE | OFF-PERSONALIZED-ENGAGEMENT | OFF-AGENTIC-WORKFORCE | OFF-AGENTIC-WORKFORCE |  |
| SI-PERS-006 | Salesforce Personalization | OFF-PCE | OFF-PERSONALIZED-ENGAGEMENT |  |  |  |
| SI-PERS-007 | Salesforce Personalization | OFF-PCE | OFF-PERSONALIZED-ENGAGEMENT |  |  |  |
| SI-PERS-008 | Salesforce Personalization | OFF-PCE | OFF-PERSONALIZED-ENGAGEMENT | OFF-AGENTIC-WORKFORCE, OFF-FSC-PLATFORM | OFF-AGENTIC-WORKFORCE | yes |
| SI-PERS-011 | Salesforce Personalization | OFF-PCE | OFF-PERSONALIZED-ENGAGEMENT | OFF-AGENTIC-WORKFORCE | OFF-AGENTIC-WORKFORCE |  |
| SI-PERS-012 | Salesforce Personalization | OFF-PCE | OFF-PERSONALIZED-ENGAGEMENT | OFF-AGENTIC-WORKFORCE | OFF-AGENTIC-WORKFORCE |  |
| SI-PERS-013 | Salesforce Personalization | OFF-PCE | OFF-PERSONALIZED-ENGAGEMENT | OFF-AGENTIC-WORKFORCE | OFF-AGENTIC-WORKFORCE |  |
| SI-PERS-014 | Salesforce Personalization | OFF-PCE | OFF-PERSONALIZED-ENGAGEMENT | OFF-AGENTIC-WORKFORCE | OFF-AGENTIC-WORKFORCE |  |
| SI-PERS-015 | Salesforce Personalization | OFF-PCE | OFF-PERSONALIZED-ENGAGEMENT | OFF-AGENTIC-WORKFORCE | OFF-AGENTIC-WORKFORCE |  |
