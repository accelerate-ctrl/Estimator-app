# How well does the capability catalogue identify the offering being built? (2026-10-07 19:01 UTC)

PLAN.md §45. Read only; the seeded state approved as `infra/scripts/approve_seeded_bridges.sh` plus Offering Mapping
Review approve it, inside a rolled-back transaction. The offering mapping of record (`offering.scope_item_mapping`,
APPROVED) is the truth the catalogue is measured against, as the owner decided (§37).

## 1. The two offering lists

The capability catalogue names 13 offerings; the productised offerings database names 8,
and the crosswalk pairs each productised offering with one catalogue twin. The five catalogue offerings without a
productised counterpart still carry matrix rows, so the derivation reaches them for items of record:

| Catalogue offering | Contracted | Productised twin | Matrix rows | Items of record it reaches |
|---|---|---|---|---|
| OFF-AGENTIC-WORKFORCE Agentic Workforce | yes | OFF-AGW | 96 | 119 |
| OFF-CONTACT-CENTER Omnichannel Contact Center Modernization | yes | OFF-CCM | 55 | 58 |
| OFF-DAO Digital Account Opening & Onboarding | yes | OFF-DAO | 46 | 23 |
| OFF-DATA-MOD Data Modernization & AI Platform | yes | OFF-DMOD | 124 | 106 |
| OFF-DIGITAL-LENDING Digital Lending Platform | yes | OFF-DLP | 38 | 26 |
| OFF-FSC-PLATFORM Financial Services Customer Platform | yes | OFF-FSCP | 73 | 97 |
| OFF-PERSONALIZED-ENGAGEMENT Personalized Customer Engagement | yes | OFF-PCE | 48 | 79 |
| OFF-SF-OPT Salesforce Platform Optimization & Governance | yes | OFF-SPOG | 59 | 10 |
| OFF-API-INTEG API & Integration Platform (Integration Factory) | no | — | 47 | 94 |
| OFF-FRAUD-COMP Fraud & Compliance Solution | no | — | 111 | 29 |
| OFF-LOYALTY Customer Loyalty & Retention | no | — | 26 | 9 |
| OFF-MMS Modern Managed Services | no | — | 106 | 18 |
| OFF-PMI Post-Merger Integration Solution | no | — | 25 | 85 |

## 2. How specific the matrix is

854 active rows over 458 sub-capabilities. A sub-capability listed under several offerings
cannot, on its own, say which offering is being built:

| Offerings a sub-capability maps to | Sub-capabilities |
|---|---|
| 1 | 231 |
| 2 | 128 |
| 3 | 63 |
| 4 | 21 |
| 5 | 7 |
| 6 | 2 |
| 7 | 3 |
| 8 | 2 |
| 10 | 1 |

31 sub-capabilities that items of record deliver appear in no offering's matrix at all.

| Catalogue offerings an item of record reaches | Items |
|---|---|
| 1 | 68 |
| 2 | 79 |
| 3 | 52 |
| 4 | 9 |
| 6 | 3 |
| 7 | 14 |
| 9 | 3 |
| 10 | 2 |

## 3. Identification: does the catalogue name the offering of record?

Over the 257 productised items of record (253 with a sub-capability):

| Method | Correct | % |
|---|---|---|
| the catalogue reaches the offering of record at all (ALIGNED) | 120 | 46.7 % |
| top-1 by raw overlap, all 13 catalogue offerings | 68 | 26.5 % |
| top-1 by raw overlap, the 8 contracted only | 72 | 28.0 % |
| top-1 specificity-weighted, the 8 contracted only | 72 | 28.0 % |

Per offering of record (specificity-weighted, contracted):

| Offering of record | Items | Reached | Named top-1 | % |
|---|---|---|---|---|
| Personalized Customer Engagement | 85 | 37 | 4 | 4.7 % |
| Financial Services Customer Platform | 53 | 3 | 1 | 1.9 % |
| Data Modernization | 45 | 35 | 30 | 66.7 % |
| Contact Center Modernization | 26 | 24 | 22 | 84.6 % |
| Digital Account Opening & Onboarding | 21 | 1 | 1 | 4.8 % |
| Agentic Workforce | 20 | 16 | 11 | 55.0 % |
| Salesforce Platform Optimization & Governance | 4 | 1 | 1 | 25.0 % |
| Digital Lending Platform | 3 | 3 | 2 | 66.7 % |

## 4. What the catalogue names instead

| Offering of record | Catalogue names | Items |
|---|---|---|
| Personalized Customer Engagement | OFF-AGENTIC-WORKFORCE | 38 |
| Personalized Customer Engagement | OFF-DATA-MOD | 21 |
| Digital Account Opening & Onboarding | OFF-CONTACT-CENTER | 11 |
| Personalized Customer Engagement | OFF-FSC-PLATFORM | 9 |
| Data Modernization | OFF-AGENTIC-WORKFORCE | 6 |
| Financial Services Customer Platform | OFF-AGENTIC-WORKFORCE | 6 |
| Digital Account Opening & Onboarding | OFF-DATA-MOD | 5 |
| Agentic Workforce | OFF-DATA-MOD | 4 |
| Financial Services Customer Platform | OFF-DAO | 4 |
| Personalized Customer Engagement | OFF-SF-OPT | 4 |
| Contact Center Modernization | OFF-AGENTIC-WORKFORCE | 3 |
| Digital Account Opening & Onboarding | OFF-DIGITAL-LENDING | 2 |
| Agentic Workforce | OFF-CONTACT-CENTER | 1 |
| Contact Center Modernization | OFF-DIGITAL-LENDING | 1 |
| Digital Lending Platform | OFF-DATA-MOD | 1 |

The pull of the five catalogue offerings that are not productised:

| Catalogue offering | Items of record it reaches |
|---|---|
| OFF-PMI Post-Merger Integration Solution | 67 |
| OFF-API-INTEG API & Integration Platform (Integration Factory) | 60 |
| OFF-FRAUD-COMP Fraud & Compliance Solution | 21 |
| OFF-LOYALTY Customer Loyalty & Retention | 9 |
| OFF-MMS Modern Managed Services | 8 |

## 5. The matrix gaps — the amendment list

66 (offering, sub-capability) pairs that items of record deliver and the twin's matrix does not list;
45 of them are supported by two or more items. The full list, with the supporting items, is
`matrix_amendments_proposed.csv` beside this report.

| Catalogue twin | Gap rows | Item hits | Rows with ≥ 2 items |
|---|---|---|---|
| OFF-AGENTIC-WORKFORCE | 3 | 6 | 1 |
| OFF-CONTACT-CENTER | 2 | 2 | 0 |
| OFF-DAO | 7 | 25 | 5 |
| OFF-DATA-MOD | 12 | 37 | 10 |
| OFF-FSC-PLATFORM | 14 | 54 | 7 |
| OFF-PERSONALIZED-ENGAGEMENT | 27 | 121 | 21 |
| OFF-SF-OPT | 1 | 3 | 1 |

Items the catalogue reaches no offering for (27):

- SI-AGF-010 (Agentic Workforce): no sub-capability
- SI-AGF-011 (Agentic Workforce): no sub-capability
- SI-AGF-014 (Agentic Workforce): no sub-capability
- SI-DC-011 (Data Modernization): P4C2.6.3 Semantic Layer & Metrics Platform
- SI-DC-014 (Data Modernization): P4C1.5.5 Cross-Domain Data Sharing Enablement
- SI-DC-015 (Data Modernization): P4C1.5.5 Cross-Domain Data Sharing Enablement
- SI-DC-023 (Data Modernization): P2C4.1.3 External Data Integration; P4C1.3.3 Real-Time (Zero-Copy) Integration
- SI-DC-025 (Data Modernization): P2C4.1.2 Behavioral Data Capture
- SI-DC-029 (Data Modernization): P4C1.8.3 Data Segregation & Security Controls
- SI-DC-041 (Data Modernization): P4C2.6.3 Semantic Layer & Metrics Platform
- SI-FSC-045 (Financial Services Customer Platform): P2C1.4.3 Lead Scoring & Qualification
- SI-FSC-101 (Financial Services Customer Platform): P2C1.4.3 Lead Scoring & Qualification; P2C1.4.4 Lead Routing
- SI-FSC-102 (Financial Services Customer Platform): P2C1.4.3 Lead Scoring & Qualification; P2C1.4.4 Lead Routing
- SI-FSC-103 (Financial Services Customer Platform): P2C1.4.3 Lead Scoring & Qualification; P2C1.4.4 Lead Routing
- SI-FSC-104 (Financial Services Customer Platform): P2C1.8.5 Referral Program Management
- SI-FSC-105 (Financial Services Customer Platform): P2C1.4.1 Lead Capture Forms
- SI-FSC-119 (Financial Services Customer Platform): P2C1.4.8 Sales Process & Opportunity Configuration
- SI-FSC-120 (Financial Services Customer Platform): P2C1.4.8 Sales Process & Opportunity Configuration
- SI-FSC-121 (Financial Services Customer Platform): P2C1.4.8 Sales Process & Opportunity Configuration
- SI-MC-005 (Personalized Customer Engagement): P2C1.2.1 Website Quality; P2C1.4.1 Lead Capture Forms
- SI-MCN-013 (Personalized Customer Engagement): P2C1.2.5 Email Marketing; P2C1.2.6 SMS & Mobile Marketing
- SI-MCN-014 (Personalized Customer Engagement): P2C1.2.5 Email Marketing; P2C1.2.6 SMS & Mobile Marketing
- SI-MCN-015 (Personalized Customer Engagement): P2C1.2.5 Email Marketing; P2C1.2.6 SMS & Mobile Marketing
- SI-MCN-022 (Personalized Customer Engagement): P2C1.6.3 A/B Testing
- SI-PERS-006 (Personalized Customer Engagement): P2C4.1.2 Behavioral Data Capture
- SI-PERS-007 (Personalized Customer Engagement): P2C4.1.2 Behavioral Data Capture
- SI-CHM-003 (Salesforce Platform Optimization & Governance): no sub-capability

## 6. What adopting the amendments would do (simulated)

| Scenario | Rows added | Reaches the offering of record | Top-1 raw | Top-1 weighted |
|---|---|---|---|---|
| today | 0 | 120 (46.7 %) | 72 (28.0 %) | 72 (28.0 %) |
| adopt rows with ≥ 2 supporting items | 45 | 240 (93.4 %) | 152 (59.1 %) | 152 (59.1 %) |
| adopt every gap row | 66 | 253 (98.4 %) | 158 (61.5 %) | 158 (61.5 %) |

Per offering after adopting the ≥ 2 rows (specificity-weighted, contracted):

| Offering of record | Items | Named top-1 | % |
|---|---|---|---|
| Personalized Customer Engagement | 85 | 52 | 61.2 % |
| Financial Services Customer Platform | 53 | 10 | 18.9 % |
| Data Modernization | 45 | 40 | 88.9 % |
| Contact Center Modernization | 26 | 22 | 84.6 % |
| Digital Account Opening & Onboarding | 21 | 9 | 42.9 % |
| Agentic Workforce | 20 | 15 | 75.0 % |
| Salesforce Platform Optimization & Governance | 4 | 3 | 75.0 % |
| Digital Lending Platform | 3 | 1 | 33.3 % |

Confusion that remains after adopting the ≥ 2 rows:

| Offering of record | Catalogue names | Items |
|---|---|---|
| Financial Services Customer Platform | OFF-DAO | 33 |
| Personalized Customer Engagement | OFF-AGENTIC-WORKFORCE | 23 |
| Digital Account Opening & Onboarding | OFF-CONTACT-CENTER | 10 |
| Financial Services Customer Platform | OFF-AGENTIC-WORKFORCE | 6 |
| Personalized Customer Engagement | OFF-DATA-MOD | 5 |
| Data Modernization | OFF-AGENTIC-WORKFORCE | 4 |
| Contact Center Modernization | OFF-AGENTIC-WORKFORCE | 3 |
| Personalized Customer Engagement | OFF-FSC-PLATFORM | 3 |
| Agentic Workforce | OFF-CONTACT-CENTER | 1 |
| Contact Center Modernization | OFF-DAO | 1 |
| Digital Account Opening & Onboarding | OFF-DATA-MOD | 1 |
| Digital Account Opening & Onboarding | OFF-AGENTIC-WORKFORCE | 1 |

## 7. One more lever: the item's Platform against the offering's tech stack

Every productised offering declares the GSIM Platforms it is built on (`offering.offering_tech_stack`, 31 rows);
256 of 257 items of record sit on a Platform their offering declares. The catalogue's derivation does not
use this. Ranking the contracted candidates stack-first, then by specificity-weighted overlap:

| Scenario | Named top-1 | % |
|---|---|---|
| today's matrix, stack-first | 106 | 41.2 % |
| with the ≥ 2 amendments, stack-first | 198 | 77.0 % |

What remains confused after both:

| Offering of record | Catalogue names | Items |
|---|---|---|
| Financial Services Customer Platform | OFF-DAO | 33 |
| Data Modernization | OFF-AGENTIC-WORKFORCE | 4 |
| Financial Services Customer Platform | OFF-AGENTIC-WORKFORCE | 3 |
| Personalized Customer Engagement | OFF-DATA-MOD | 2 |
| Agentic Workforce | OFF-CONTACT-CENTER | 1 |
| Data Modernization | OFF-PERSONALIZED-ENGAGEMENT | 1 |
| Contact Center Modernization | OFF-AGENTIC-WORKFORCE | 1 |
| Digital Account Opening & Onboarding | OFF-SF-OPT | 1 |

The one large residue is Financial Services Customer Platform items the catalogue names Digital Account Opening:
both offerings are built on the FSC platform and the DAO matrix lists the account, household and onboarding
sub-capabilities these items deliver. Only the matrix (or an explicit exclusion) can separate them; that is a
catalogue-steward decision, and the amendment list carries the rows involved.
