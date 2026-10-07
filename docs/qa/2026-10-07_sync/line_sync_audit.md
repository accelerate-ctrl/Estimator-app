# The stable link over every published Scope Item (2026-10-07 17:12 UTC)

PLAN.md §43. Every published Scope Item was found through each of the three rails with the application's
own search, added to three estimates (one per rail) through the application's own add-line endpoint, and
the three lines compared with each other, with the offering mapping of record, the offering rail, the
capability rail and the GSIM. Run inside one rolled-back transaction, decisions approved as Offering
Mapping Review approves them.

**Verdict: SYNC CONFIRMED**

| Figure | Value |
|---|---|
| published Scope Items | 387 |
| lines per estimate (three estimates) | 387 |
| found by the Platform rail | 387 |
| found by the Capability rail | 375 |
| found by the Offering rail | 257 |
| resolution methods | {"OF_RECORD": 257, "DELIVERY_SERVICE": 35, "ENABLING": 70, "NOT_PRODUCTISED": 25} |
| lines with also-serves offerings | 48 |
| offering.v_line_sync_violations (three revisions) | 0 |
| scope hours (one estimate) | 5943.0 |
| workbook rows | 387 |

## Lines by productised offering of record

| Offering | Lines |
|---|---|
| Personalized Customer Engagement | 85 |
| Financial Services Customer Platform | 53 |
| Data Modernization | 45 |
| Contact Center Modernization | 26 |
| Digital Account Opening & Onboarding | 21 |
| Agentic Workforce | 20 |
| Salesforce Platform Optimization & Governance | 4 |
| Digital Lending Platform | 3 |

## Hours by productised offering (workbook summary)

| Row | Hours |
|---|---|
| Personalized Customer Engagement | 1548 |
| Financial Services Customer Platform | 846 |
| Data Modernization | 560 |
| Contact Center Modernization | 372.5 |
| Digital Account Opening & Onboarding | 304 |
| Agentic Workforce | 303 |
| Salesforce Platform Optimization & Governance | 88 |
| Digital Lending Platform | 56 |
| Enabling (platform set-up) | 826.5 |
| Delivery services | 674 |
| Offering gap (IP signal) | 365 |

## Not listed by a rail (by design, see note)

an item is reachable by the Capability rail only where its catalogue linkage reaches a sub-capability, and by the Offering rail only where its approved decision is PRODUCTISED (enabling, delivery-service and gap items have no offering to be listed under): those counts below the total are the rails' design, not drift

- capability: 12 item(s) — SI-CHM-001, SI-CHM-002, SI-CHM-003, SI-CHM-004, SI-CHM-005, SI-CHM-006, SI-CHM-007, SI-CHM-008, SI-CHM-009, SI-CHM-010, SI-CHM-011, SI-DMG-001
- offering: 130 item(s) — SI-AGF-009, SI-AGF-016, SI-CHM-001, SI-CHM-002, SI-CHM-004, SI-CHM-005, SI-CHM-006, SI-CHM-007, SI-CHM-008, SI-CHM-009, SI-CHM-010, SI-CHM-011 …

## Findings

none — every line agrees with every rail and with the GSIM
