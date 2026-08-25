# Estimator Product Requirements Document

## 1. Product vision

The Zennify Estimator turns a governed master of reusable Scope Items into fast, consistent, defensible estimates. Every estimate is built from the same 387 Scope Items, each traceable to the capability it delivers and to the Productised Offering it belongs to, so that scoping, selling and delivering describe the same work in the same words. Version 1 lays that foundation: the master, the catalogue linkage, the three ways of finding scope, and estimates that can be saved, revised, imported, exported and reproduced. Version 2 adds the timeline, staffing and financial engine on top of it without changing the foundation.

## 2. Problem statement

Today the Global Scope Item Master lives in a workbook and the prototype embeds a copy of it. The copy has drifted: 13 blank Estimating Factors were filled, 89 descriptions and 73 assumptions were truncated, and two fields were dropped. Capability and offering tags in the prototype are embedded in a script and cannot be reviewed, versioned or explained; they are good evidence and this design loads them as proposed mappings for approval. Custom items are written to a shared library with random keys and no review. Estimates are saved as opaque records with no revision history, and a change to the master silently changes what an old estimate would show. The Capability Catalogue and the Offerings are maintained by other owners and evolve; there is no controlled way to bring a new release in without breaking existing links.

## 3. Objectives

| ID | Objective | Measure |
|---|---|---|
| OBJ-01 | One accurate operational master | 387 items loaded exactly; zero invented or filled values; source checksum recorded |
| OBJ-02 | Linkage that is reviewed once and inherited everywhere | Every Scope Item in a bridged Group carries L2, L1, L3 justification and offerings with no per-item mapping |
| OBJ-03 | Three filters that agree | The same item shows the same sub-capabilities and offerings whichever rail found it; all counts are distinct |
| OBJ-04 | Reproducible estimates | Any saved revision reopens identically and recalculates to the same hours and input hash |
| OBJ-05 | Governed growth of the master | A custom item becomes a GSIM item only through review, receives the next identifier for its platform and inherits its Group's linkage |
| OBJ-06 | Controlled evolution of reference data | A catalogue release is applied whole, its impact reported, and affected bridges flagged, never overwritten |

## 4. Non-goals for version 1

The timeline, sprint and staffing engine; the rate card; revenue, cost and margin; Sales Play definitions; editing the Capability Catalogue or the Offerings from the Estimator; automatic (unreviewed) approval of any bridge; AI completion of blank business fields.

## 5. Personas

| Persona | Needs |
|---|---|
| Estimator | Find the right scope quickly by platform, capability or offering; configure tier, quantity and assumptions; save, revise, import and export |
| Consultant | Read Scope Item definitions, guidance and questions exactly as the master states them |
| Solution Architect | See why an item maps to a capability (the L3 justification and the L4 evidence) and which offering it belongs to |
| GSIM Steward | Own the master's content; review candidates; resolve blank fields and data-quality issues |
| Capability Catalogue Owner | Supply releases; answer L3 and L1 identifier questions; never have the catalogue altered by the Estimator |
| Productised Offering Owner | Decide primaries and exceptions; classify items that reach no offering |
| Mapping Reviewer (capability) | Approve Platform and Group bridges and item feature links with structural checks done by the system |
| Estimate Approver | Approve a submitted revision knowing its inputs are frozen |
| Margin Viewer | (Version 2) see cost and margin |
| Application Administrator | Run synchronisation, manage access, monitor health |
| Auditor | Read every decision with actor, time and rationale |

## 6. User journeys

1. An Estimator opens the catalogue, picks the Data Cloud platform and the Identity Resolution group, sees four items with their trace (L1 Master and Reference Data Management, L2 Identity Resolution and Unified Customer Profile, L3 Salesforce Data Cloud, seven offerings), adds them, sets tiers and quantities, calculates hours and saves revision 1.
2. The same Estimator later arrives from the Offering rail by picking Data Modernization and AI Platform and finds the same four items, showing the same trace.
3. A Solution Architect adds a custom line for work the master lacks, fills the 13 fields, leaves the Estimating Factor blank because it is unknown, and submits it as a candidate. The GSIM Steward approves it; it becomes SI-DC-058 and immediately carries the Identity Resolution group's linkage.
4. A Capability Mapping Reviewer works the queue: 191 proposed Group rows and 637 item feature rows from the prototype's mapping, approves the Data Cloud platform bridge first, then the groups and their items.
5. The Productised Offering Owner reviews items that reach no offering and classifies them, and records an exception where commercial membership must differ from the catalogue.
6. An Administrator loads catalogue release v7.2; the impact report lists renamed sub-capabilities; two Group rows become stale and return to the reviewer's queue; no estimate changes.

## 7. Functional requirements

### 7.1 Master and catalogue

| ID | Requirement |
|---|---|
| PRD-FR-001 | The system holds the 387 Scope Items with exactly their 13 source fields and displays them verbatim. |
| PRD-FR-002 | The system holds the Capability Catalogue release as L1, L2, L3 and L4 with the catalogue's identifiers and status. |
| PRD-FR-003 | The system holds the 13 Productised Offerings and their Offering-to-L2 mapping from the catalogue, with aliases for every edition. |
| PRD-FR-004 | The Scope Catalogue offers four rails: Platform (with Group), Capability (L1 then L2), Productised Offering, and Sales Play (reserved). |
| PRD-FR-005 | Every rail returns distinct Scope Items and shows the distinct count. |
| PRD-FR-006 | A Scope Item card shows the source fields separately from the linkage, and the linkage shows L1, L2, L3 justification, L4 evidence, offerings with alignment in display order, release, mapping status and basis (inherited from the Group or the item's own mapping). |
| PRD-FR-007 | Search matches template name, description, guidance and questions. |

### 7.2 Linkage governance

| ID | Requirement |
|---|---|
| PRD-FR-010 | Reviewers can propose, approve and reject Platform-to-L3 rows and Group-to-L4 rows; the system rejects structurally invalid rows and approvals whose prerequisite is not approved. |
| PRD-FR-011 | Reviewers can approve an item's own feature rows (a Scope Item maps many features); rows outside the item's Group bridge are rejected. |
| PRD-FR-012 | Items with no possible linkage can be classified NO_CAPABILITY_LINK; items with no offering can be classified NO_CURRENT_OFFERING or NOT_COMMERCIALLY_PACKAGED. |
| PRD-FR-013 | An offering spans many Scope Items and an item belongs to many offerings; the Offering Owner can record include or exclude exceptions with a rationale. |
| PRD-FR-014 | Only approved rows affect the Capability and Offering rails. |
| PRD-FR-015 | Prototype-generated links are shown as proposed evidence and never as approved facts. |

### 7.3 Estimates

| ID | Requirement |
|---|---|
| PRD-FR-020 | A user can create an estimate, add Scope Items and custom lines, and set per line the complexity tier, quantity, deal assumptions and an hours override with a reason. |
| PRD-FR-021 | The line displays GSIM or custom status, identifier, source values, tier, quantity, resolved hours, deal assumptions, override and reason, capability trace, offering attribution and validation warnings. |
| PRD-FR-022 | Revision settings hold overall complexity, overall size, risk level (reference only), new-logo flag and delivery location. |
| PRD-FR-023 | Calculate validates the revision, reports warnings, and produces hours by role and by platform with a recorded run. |
| PRD-FR-024 | Save stores a revision; reopening shows it identically; a change creates the next revision and supersedes the previous one. |
| PRD-FR-025 | Import of a Scope Definition Worksheet previews matches, overrides and custom lines before anything is written. |
| PRD-FR-026 | Export produces an Excel workbook of the calculated revision. |
| PRD-FR-027 | Submit and approve move a revision through draft, submitted and approved states; an approved revision is immutable. |

### 7.4 Custom Scope Items

| ID | Requirement |
|---|---|
| PRD-FR-030 | A custom line can be promoted to a candidate carrying the user's 13 values; blanks remain blank. |
| PRD-FR-031 | The system checks for a duplicate composite key and a possible existing identifier before review. |
| PRD-FR-032 | For a new Group the proposer can select the Group-to-L4 rows with suggestions from sibling groups. |
| PRD-FR-033 | The GSIM Steward can approve, return or reject a candidate; publication assigns the next identifier, creates the item and its inherited linkage in one transaction, links the originating line and writes an audit event. |

### 7.5 Reference synchronisation and data quality

| ID | Requirement |
|---|---|
| PRD-FR-040 | An Administrator can run catalogue and offering synchronisation; the system validates the files, shows an impact report, applies the release whole or not at all, and flags affected bridges as stale. |
| PRD-FR-041 | The Data Quality screen lists blank Estimating Factors, unbridged Platforms and Groups, items without capability or offering, pending reviews, stale rows, duplicate L4 triples and failed synchronisations, and routes each to its owner. |
| PRD-FR-042 | Every decision is recorded in an audit log visible to Auditors and Administrators. |

## 8. Non-functional requirements

| ID | Requirement |
|---|---|
| PRD-NFR-001 | Catalogue filtering and cards respond within one second. |
| PRD-NFR-002 | A calculation of up to 300 lines completes within five seconds. |
| PRD-NFR-003 | Access requires Zennify Google Workspace sign-in; roles are managed in the application. |
| PRD-NFR-004 | The database has daily backups, seven-day point-in-time recovery and a monthly restore test. |
| PRD-NFR-005 | All source loads and reviews are auditable with actor and time. |
| PRD-NFR-006 | The interface follows the prototype's information architecture and design tokens (document 2). |

## 9. Business rules

| ID | Rule |
|---|---|
| PRD-BR-001 | `SI_ID` is assigned once, never re-derived from text and never reused; a corrected Platform keeps its identifier. |
| PRD-BR-002 | Platform, Scope Item Group Name and Scope Item Template Name together are unique; they are the item's address in the catalogue (Platform is the L3 level, Group the L4 level). |
| PRD-BR-003 | Level 1, 2 and 3 Hours are complexity tiers; Level 1 never exceeds Level 2, which never exceeds Level 3. |
| PRD-BR-004 | Blank source fields stay blank; the 13 blank Estimating Factors are a business remediation item. |
| PRD-BR-005 | An item's L2 and L1 come from its Group's approved L4 rows; the L3 on those rows is the justification and must belong to the item's Platform. |
| PRD-BR-006 | An item's offerings come from its L2s through the catalogue's Offering-to-L2 mapping; the Offering Owner may add exceptions with a rationale. |
| PRD-BR-007 | Offerings on an item are shown in the prototype's order (highest overlap first, then code); the first is a display marker, not a decision. |
| PRD-BR-008 | An hours override requires a reason. |
| PRD-BR-009 | A saved revision is never edited; changes create a new revision. |
| PRD-BR-010 | A catalogue release never deletes reviewed linkage; it marks it stale. |

## 10. Acceptance criteria

| ID | Given, when, then |
|---|---|
| PRD-AC-001 | Given the GSIM workbook, when it is loaded, then 387 items exist with the 13 fields exact, 13 Estimating Factors blank, the composite key unique and the checksum recorded. |
| PRD-AC-002 | Given approved bridges for a Group, when a user filters by an L2 carried by those rows, then every item of that Group appears once, with its L3 justification and L4 evidence. |
| PRD-AC-003 | Given an item reached through the Offering rail, when its card is opened, then its sub-capabilities and offerings equal those shown when reached through the Capability rail. |
| PRD-AC-004 | Given a Group row whose L3 is not bridged to the Group's Platform, when a reviewer tries to approve it, then the system refuses and names the rule. |
| PRD-AC-005 | Given an item, when a reviewer tries to link it to a feature row outside its Group's bridge, then the system refuses. |
| PRD-AC-006 | Given a saved revision, when it is reopened, then every line shows the values it had when saved even if the master changed. |
| PRD-AC-007 | Given a line with adjusted hours and no reason, when the user saves, then the system refuses. |
| PRD-AC-008 | Given an approved candidate under a bridged Group, when it is published, then it receives the next identifier for its Platform and shows L1, L2, L3 and offerings with no mapping step. |
| PRD-AC-009 | Given an approved candidate under an unbridged Group, when it is published, then a proposed NO_CAPABILITY_LINK classification appears on the Data Quality screen. |
| PRD-AC-010 | Given a new catalogue release that renames a sub-capability, when synchronisation runs, then the impact report lists the rename, affected bridge rows become stale, and no estimate changes. |
| PRD-AC-011 | Given a user outside the Estimator Workspace group, when they open the application, then access is denied before the application loads. |

## 11. Success metrics

| Metric | Target at the end of version 1 |
|---|---|
| Groups with an approved bridge | 69 of 72 from the prototype's mapping; the other three are Change Management and Data Migration, classified NO_CAPABILITY_LINK |
| Items with capability or an approved classification | 100 percent |
| Items with an offering or an approved classification | 100 percent |
| Estimates that reopen identically | 100 percent |
| Invented or filled business values | 0 |

## 12. Dependencies

The GSIM workbook (Normalised 1) and its owner; the Capability Catalogue release v7.1 and its owner; the Productised Offering Owner; Google Workspace groups; Google Cloud project provisioning.

## 13. Risks

| Risk | Mitigation |
|---|---|
| Group vocabularies never fully reconcile with catalogue features | The bridge is many-to-many and reviewed; the prototype's mapping seeds 69 of 72 groups |
| A future release renames identifiers widely | Alias tables and stale flags preserve every reviewed decision |
| Reviewers approve item feature links inconsistently | Structural checks keep every item's rows within its Group's bridge and every decision is audited |
| Version 2 changes the schema | Rate, allocation and result columns exist now; version 2 fills them |

## 14. MVP boundary and delivery phases

| Phase | Content |
|---|---|
| Phase 1: Foundation | Database and seeds from the real files; sign-in; catalogue with four rails; Scope Item trace; data quality |
| Phase 2: Estimates | Lines, snapshots, calculation (hours), save and revise, import, export, submit and approve |
| Phase 3: Governance | Bridge review, item feature links, offering review, candidate publication, synchronisation |
| Version 2 | Timeline and staffing engine, rate card, financial results, Margin Viewer activation |
