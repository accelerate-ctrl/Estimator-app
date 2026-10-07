# How well does the capability catalogue identify the offering being built? (2026-10-07 21:56 UTC)

PLAN.md §45. Read only; the seeded state approved as `infra/scripts/approve_seeded_bridges.sh` plus Offering Mapping
Review approve it, inside a rolled-back transaction. The offering mapping of record (`offering.scope_item_mapping`,
APPROVED) is the truth the catalogue is measured against, as the owner decided (§37).

## 0. What the database derives today

`mapping.v_scope_item_offering_derived` is the view the offering rail, the alignment verdicts and the Data Quality
panel read. Since 0024 (§45) it ranks the eight contracted offerings only, by the item's Platform against the
offering's tech stack first, then by specificity-weighted overlap with the effective matrix (`mapping.v_offering_matrix`:
the catalogue's rows plus the approved amendments). A tie at the top is reported as MULTIPLE_CANDIDATES, never
broken alphabetically. Primary candidate against the offering of record:

| Offering of record | Items | Named correctly | Tied | Named another | Not reached | Named % |
|---|---|---|---|---|---|---|
| Personalized Customer Engagement | 85 | 83 | 2 | 0 | 0 | 97.6 % |
| Financial Services Customer Platform | 53 | 17 | 36 | 0 | 0 | 32.1 % |
| Data Modernization | 45 | 31 | 14 | 0 | 0 | 68.9 % |
| Contact Center Modernization | 26 | 20 | 6 | 0 | 0 | 76.9 % |
| Digital Account Opening & Onboarding | 21 | 12 | 9 | 0 | 0 | 57.1 % |
| Agentic Workforce | 20 | 4 | 13 | 0 | 3 | 20.0 % |
| Salesforce Platform Optimization & Governance | 4 | 0 | 3 | 0 | 1 | 0.0 % |
| Digital Lending Platform | 3 | 2 | 1 | 0 | 0 | 66.7 % |
| **all** | 257 | 169 | 84 | 0 | 4 | 65.8 % |

What the derivation names instead, or leaves tied:

| Offering of record | Catalogue names | Status | Items |
|---|---|---|---|
| Financial Services Customer Platform | OFF-DAO + OFF-FSC-PLATFORM | MULTIPLE_CANDIDATES | 28 |
| Data Modernization | OFF-DATA-MOD + OFF-PERSONALIZED-ENGAGEMENT | MULTIPLE_CANDIDATES | 9 |
| Contact Center Modernization | OFF-CONTACT-CENTER + OFF-FSC-PLATFORM | MULTIPLE_CANDIDATES | 5 |
| Agentic Workforce | OFF-AGENTIC-WORKFORCE + OFF-DATA-MOD | MULTIPLE_CANDIDATES | 4 |
| Digital Account Opening & Onboarding | OFF-DAO + OFF-DATA-MOD | MULTIPLE_CANDIDATES | 4 |
| Financial Services Customer Platform | OFF-DAO + OFF-DATA-MOD + OFF-FSC-PLATFORM | MULTIPLE_CANDIDATES | 4 |
| Data Modernization | OFF-AGENTIC-WORKFORCE + OFF-DAO + OFF-DATA-MOD + OFF-FSC-PLATFORM + OFF-PERSONALIZED-ENGAGEMENT | MULTIPLE_CANDIDATES | 4 |
| Agentic Workforce | OFF-AGENTIC-WORKFORCE + OFF-CONTACT-CENTER + OFF-FSC-PLATFORM + OFF-PERSONALIZED-ENGAGEMENT | MULTIPLE_CANDIDATES | 3 |
| Salesforce Platform Optimization & Governance | OFF-FSC-PLATFORM + OFF-SF-OPT | MULTIPLE_CANDIDATES | 3 |
| Agentic Workforce | OFF-AGENTIC-WORKFORCE + OFF-CONTACT-CENTER + OFF-DIGITAL-LENDING + OFF-FSC-PLATFORM + OFF-PERSONALIZED-ENGAGEMENT | MULTIPLE_CANDIDATES | 3 |
| Digital Account Opening & Onboarding | OFF-CONTACT-CENTER + OFF-DAO + OFF-DIGITAL-LENDING + OFF-FSC-PLATFORM | MULTIPLE_CANDIDATES | 2 |
| Digital Account Opening & Onboarding | OFF-DAO + OFF-FSC-PLATFORM | MULTIPLE_CANDIDATES | 2 |

Amendments on file (`mapping.offering_matrix_amendment`):

| Status | Action | Rows |
|---|---|---|
| APPROVED | ADD | 66 |

## 1. The two offering lists

The capability catalogue names 13 offerings; the productised offerings database names 8,
and the crosswalk pairs each productised offering with one catalogue twin. The five catalogue offerings without a
productised counterpart carry matrix rows in the source workbook; since 0024 the effective matrix carries the eight
contracted offerings only (effective rows = catalogue rows + approved additions − approved removals):

| Catalogue offering | Contracted | Productised twin | Catalogue rows | Effective rows | Items of record the raw rows reach |
|---|---|---|---|---|---|
| OFF-AGENTIC-WORKFORCE Agentic Workforce | yes | OFF-AGW | 96 | 99 | 119 |
| OFF-CONTACT-CENTER Omnichannel Contact Center Modernization | yes | OFF-CCM | 55 | 57 | 58 |
| OFF-DAO Digital Account Opening & Onboarding | yes | OFF-DAO | 46 | 53 | 23 |
| OFF-DATA-MOD Data Modernization & AI Platform | yes | OFF-DMOD | 124 | 136 | 106 |
| OFF-DIGITAL-LENDING Digital Lending Platform | yes | OFF-DLP | 38 | 38 | 26 |
| OFF-FSC-PLATFORM Financial Services Customer Platform | yes | OFF-FSCP | 73 | 87 | 97 |
| OFF-PERSONALIZED-ENGAGEMENT Personalized Customer Engagement | yes | OFF-PCE | 48 | 75 | 79 |
| OFF-SF-OPT Salesforce Platform Optimization & Governance | yes | OFF-SPOG | 59 | 60 | 10 |
| OFF-API-INTEG API & Integration Platform (Integration Factory) | no | — | 47 | 0 | 94 |
| OFF-FRAUD-COMP Fraud & Compliance Solution | no | — | 111 | 0 | 29 |
| OFF-LOYALTY Customer Loyalty & Retention | no | — | 26 | 0 | 9 |
| OFF-MMS Modern Managed Services | no | — | 106 | 0 | 18 |
| OFF-PMI Post-Merger Integration Solution | no | — | 25 | 0 | 85 |

## 2. How specific the matrix is

Effective matrix: 605 rows over 397 sub-capabilities (the raw catalogue: 854 active rows over
458 sub-capabilities across all thirteen offerings). A sub-capability listed under several offerings
cannot, on its own, say which offering is being built:

| Offerings a sub-capability maps to | Sub-capabilities |
|---|---|
| 1 | 253 |
| 2 | 101 |
| 3 | 31 |
| 4 | 5 |
| 5 | 6 |
| 7 | 1 |

9 sub-capabilities that items of record deliver appear in no offering's matrix at all.

| Catalogue offerings an item of record reaches | Items |
|---|---|
| 1 | 25 |
| 2 | 93 |
| 3 | 94 |
| 4 | 18 |
| 5 | 18 |
| 6 | 3 |
| 7 | 2 |

## 3. Identification: does the catalogue name the offering of record?

Over the 257 productised items of record (253 with a sub-capability):

| Method | Correct | % |
|---|---|---|
| the raw catalogue reaches the offering of record at all | 120 | 46.7 % |
| the effective matrix reaches the offering of record at all | 253 | 98.4 % |
| top-1 by raw overlap, raw catalogue, all 13 offerings (the derivation before 0024) | 68 | 26.5 % |
| top-1 by raw overlap, effective matrix, the 8 contracted only | 158 | 61.5 % |
| top-1 specificity-weighted, effective matrix, the 8 contracted only | 158 | 61.5 % |

(Ties broken alphabetically in this table; section 0 reports them as ties, as the database does.)

Per offering of record (specificity-weighted, contracted):

| Offering of record | Items | Reached | Named top-1 | % |
|---|---|---|---|---|
| Personalized Customer Engagement | 85 | 85 | 54 | 63.5 % |
| Financial Services Customer Platform | 53 | 53 | 13 | 24.5 % |
| Data Modernization | 45 | 45 | 41 | 91.1 % |
| Contact Center Modernization | 26 | 26 | 23 | 88.5 % |
| Digital Account Opening & Onboarding | 21 | 21 | 9 | 42.9 % |
| Agentic Workforce | 20 | 17 | 17 | 85.0 % |
| Salesforce Platform Optimization & Governance | 4 | 3 | 0 | 0.0 % |
| Digital Lending Platform | 3 | 3 | 1 | 33.3 % |

## 4. What the catalogue names instead

| Offering of record | Catalogue names | Items |
|---|---|---|
| Financial Services Customer Platform | OFF-DAO | 32 |
| Personalized Customer Engagement | OFF-AGENTIC-WORKFORCE | 23 |
| Digital Account Opening & Onboarding | OFF-CONTACT-CENTER | 12 |
| Personalized Customer Engagement | OFF-DATA-MOD | 7 |
| Financial Services Customer Platform | OFF-AGENTIC-WORKFORCE | 6 |
| Data Modernization | OFF-AGENTIC-WORKFORCE | 4 |
| Contact Center Modernization | OFF-AGENTIC-WORKFORCE | 3 |
| Salesforce Platform Optimization & Governance | OFF-FSC-PLATFORM | 3 |
| Financial Services Customer Platform | OFF-DATA-MOD | 1 |
| Digital Lending Platform | OFF-DATA-MOD | 1 |
| Digital Lending Platform | OFF-CONTACT-CENTER | 1 |
| Financial Services Customer Platform | OFF-CONTACT-CENTER | 1 |
| Personalized Customer Engagement | OFF-FSC-PLATFORM | 1 |

The pull of the five catalogue offerings that are not productised:

| Catalogue offering | Items of record it reaches |
|---|---|

## 5. The matrix gaps — the amendment list

0 (offering, sub-capability) pairs that items of record deliver and the twin's effective matrix does not
list; 0 of them are supported by two or more items. The full list, with the supporting items, is
`matrix_amendments_proposed.csv` beside this report. All 66 rows of the 2026-10-07 analysis are approved by the owner
(the 45 with two or more items with the analysis, the 21 single-item rows on the owner's instruction, v1.35.0) and are in
the effective matrix; a row listed here is a gap that has appeared since.

| Catalogue twin | Gap rows | Item hits | Rows with ≥ 2 items |
|---|---|---|---|

Items the catalogue reaches no offering for (4):

- SI-AGF-010 (Agentic Workforce): no sub-capability
- SI-AGF-011 (Agentic Workforce): no sub-capability
- SI-AGF-014 (Agentic Workforce): no sub-capability
- SI-CHM-003 (Salesforce Platform Optimization & Governance): no sub-capability

## 6. What adopting the amendments would do (simulated)

| Scenario | Rows added | Reaches the offering of record | Top-1 raw | Top-1 weighted |
|---|---|---|---|---|
| today | 0 | 253 (98.4 %) | 158 (61.5 %) | 158 (61.5 %) |
| adopt rows with ≥ 2 supporting items | 0 | 253 (98.4 %) | 158 (61.5 %) | 158 (61.5 %) |
| adopt every gap row | 0 | 253 (98.4 %) | 158 (61.5 %) | 158 (61.5 %) |

Per offering after adopting the ≥ 2 rows (specificity-weighted, contracted):

| Offering of record | Items | Named top-1 | % |
|---|---|---|---|
| Personalized Customer Engagement | 85 | 54 | 63.5 % |
| Financial Services Customer Platform | 53 | 13 | 24.5 % |
| Data Modernization | 45 | 41 | 91.1 % |
| Contact Center Modernization | 26 | 23 | 88.5 % |
| Digital Account Opening & Onboarding | 21 | 9 | 42.9 % |
| Agentic Workforce | 20 | 17 | 85.0 % |
| Salesforce Platform Optimization & Governance | 4 | 0 | 0.0 % |
| Digital Lending Platform | 3 | 1 | 33.3 % |

Confusion that remains after adopting the ≥ 2 rows:

| Offering of record | Catalogue names | Items |
|---|---|---|
| Financial Services Customer Platform | OFF-DAO | 32 |
| Personalized Customer Engagement | OFF-AGENTIC-WORKFORCE | 23 |
| Digital Account Opening & Onboarding | OFF-CONTACT-CENTER | 12 |
| Personalized Customer Engagement | OFF-DATA-MOD | 7 |
| Financial Services Customer Platform | OFF-AGENTIC-WORKFORCE | 6 |
| Data Modernization | OFF-AGENTIC-WORKFORCE | 4 |
| Contact Center Modernization | OFF-AGENTIC-WORKFORCE | 3 |
| Salesforce Platform Optimization & Governance | OFF-FSC-PLATFORM | 3 |
| Financial Services Customer Platform | OFF-DATA-MOD | 1 |
| Digital Lending Platform | OFF-DATA-MOD | 1 |
| Digital Lending Platform | OFF-CONTACT-CENTER | 1 |
| Financial Services Customer Platform | OFF-CONTACT-CENTER | 1 |

## 7. One more lever: the item's Platform against the offering's tech stack

Every productised offering declares the GSIM Platforms it is built on (`offering.offering_tech_stack`, 31 rows);
256 of 257 items of record sit on a Platform their offering declares. Since 0024 the derivation ranks
stack-first, then by specificity-weighted overlap (alphabetical tie-break in this table only):

| Scenario | Named top-1 | % |
|---|---|---|
| raw catalogue, stack-first | 106 | 41.2 % |
| today's effective matrix, stack-first | 206 | 80.2 % |
| with the ≥ 2 amendments, stack-first | 206 | 80.2 % |

What remains confused after both:

| Offering of record | Catalogue names | Items |
|---|---|---|
| Financial Services Customer Platform | OFF-DAO | 32 |
| Data Modernization | OFF-AGENTIC-WORKFORCE | 4 |
| Salesforce Platform Optimization & Governance | OFF-FSC-PLATFORM | 3 |
| Personalized Customer Engagement | OFF-DATA-MOD | 2 |
| Digital Account Opening & Onboarding | OFF-CONTACT-CENTER | 2 |
| Financial Services Customer Platform | OFF-AGENTIC-WORKFORCE | 2 |
| Digital Lending Platform | OFF-CONTACT-CENTER | 1 |
| Financial Services Customer Platform | OFF-CONTACT-CENTER | 1 |

The one large residue is Financial Services Customer Platform items that tie with Digital Account Opening:
both offerings are built on the FSC platform and the DAO matrix lists the account, household and onboarding
sub-capabilities these items deliver. The database reports these as MULTIPLE_CANDIDATES (section 0) rather than
picking one; only the matrix (or an explicit REMOVE amendment) can separate them, and that is a catalogue-steward
decision. The offering mapping of record, not this derivation, is what estimate lines follow.
