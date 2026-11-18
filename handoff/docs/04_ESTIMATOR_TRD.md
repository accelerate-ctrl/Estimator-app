# Estimator Technical Requirements Document

## 1. Purpose

This document states the technical requirements for the Zennify Estimator, version 1, so that the application can be built, deployed and operated in a way that keeps the Global Scope Item Master accurate, keeps the linkage to the Capability Catalogue and Productised Offerings consistent, and keeps every estimate reproducible. It is aligned with the Estimator Backend Schema (document 1), the Application Flows (document 6), the Product Requirements Document (document 3) and the UI/UX Brief (document 2). Requirement identifiers use the prefix TRD.

## 2. System context

The Estimator is a single web application with one PostgreSQL database. It consumes two external sources through files: the GSIM workbook and the four Pillar workbooks of the Capability Catalogue release. It writes to neither source. Users are Zennify staff authenticated through Google Workspace. The application exposes a web interface and an internal API used by that interface; no external system calls the API in version 1.

| Interface | Direction | Content |
|---|---|---|
| GSIM workbook (xlsx) | Inbound, file | 387 Scope Items, 13 fields |
| Capability Catalogue, four Pillar workbooks (xlsx) | Inbound, file | L1 to L4, Offerings, Offering-to-L2 mapping, alias history |
| Scope Definition Worksheet (xlsx) | Inbound, user upload | Rows matched to Scope Items |
| Excel export (xlsx) | Outbound, user download | Estimate lines and hours |
| Google Workspace via Identity-Aware Proxy | Inbound | User identity and group membership |

## 3. Architecture requirements

| ID | Requirement |
|---|---|
| TRD-ARC-001 | The application is a modular monolith with these modules: authentication and authorisation; GSIM catalogue; capability reference synchronisation; capability linkage (bridges, item feature links, classifications); offering synchronisation; offering linkage (derived membership, exceptions); estimate management; effort resolution; calculation engine seam; import; export; custom Scope Item governance; data quality; audit. |
| TRD-ARC-002 | All modules share one PostgreSQL database with the ten schemas defined in document 1. No module owns a separate datastore. |
| TRD-ARC-003 | The calculation engine is exposed as one deterministic operation that receives a validated input snapshot, a rule version and a rate-card version, and never reads mutable reference data during a run. |
| TRD-ARC-004 | Business rules listed in document 1 section 14.2 are enforced by the database (constraints, triggers and functions); application code must not be the only enforcement point. |
| TRD-ARC-005 | The interface is served by the same Cloud Run service as the API; there is no separate front-end deployment in version 1. |
| TRD-ARC-006 | Synchronisation and export run as Cloud Run jobs, not as request handlers, so that long transactions do not block users. |
| TRD-ARC-007 | Pub/Sub, message queues and event streaming are not used in version 1. |

## 4. Data requirements

| ID | Requirement |
|---|---|
| TRD-DAT-001 | The GSIM table holds exactly the 13 source fields plus technical metadata. Adding a capability, level, feature or offering column to it is prohibited and tested. |
| TRD-DAT-002 | `SI_ID` is the primary key and the reference key. The composite of Platform, Group and Template is enforced unique. |
| TRD-DAT-003 | Hours are stored as decimals with two places; the load rejects negative values and values that break the Level 1 to Level 3 ordering. |
| TRD-DAT-004 | Blank source fields are stored as null. No process, including any AI-assisted process, may populate a blank business field. |
| TRD-DAT-005 | Every load of a source file records its name, version, SHA-256 checksum, row count and status; a load with an unexpected checksum requires explicit confirmation. |
| TRD-DAT-006 | The Capability Catalogue is stored as a versioned projection of L1, L2, L3 and L4 with the catalogue's own identifiers; L1 uses the derived key from the sub-capability code prefix until the catalogue provides an identifier. |
| TRD-DAT-007 | L4 rows carry a technical key (content hash plus ordinal) because the source has no feature identifier; L4 is never used as a filter, a gate or a foreign-key requirement for publication. |
| TRD-DAT-008 | The offering projection uses the Pillar 1 edition as canonical and stores every code and name from every file as an alias with its source file. |
| TRD-DAT-009 | Linkage is stored only in the two bridge tables, the item feature link table, the classification table and the offering exception table; L2, L1, L3 justification and offerings are derived views. |
| TRD-DAT-010 | Every estimate line stores a snapshot of all 13 source fields and frozen capability and offering attribution taken when the line was added. |
| TRD-DAT-011 | A superseded revision and its lines are immutable. |
| TRD-DAT-012 | The prototype's embedded Scope Item copy is never used as a seed; its item-to-feature and offering mapping is loaded as PROPOSED rows for approval. |

## 5. Linkage requirements

| ID | Requirement |
|---|---|
| TRD-LNK-001 | A Group-to-L4 row is accepted only if the feature row's L3 platform is bridged to the Group's Platform; it may be approved only after that Platform bridge is approved. |
| TRD-LNK-002 | An item feature row is accepted only if it references a row of the item's own Group bridge; it may be approved only after that Group row is approved. |
| TRD-LNK-003 | The item capability view returns, for each item, the distinct active L2 sub-capabilities on its effective feature rows, with the L1 roll-up, the L3 platform and the feature names. |
| TRD-LNK-004 | The derived offering view returns every offering mapped to any of the item's L2s (many-to-many) with overlap and alignment status, ordered by highest overlap then offering code; the first carries a display marker as in the prototype. |
| TRD-LNK-005 | The effective offering view applies approved include and exclude exceptions. |
| TRD-LNK-006 | The three filter functions return distinct identifiers over the same published set; the capability and offering filters read only approved rows. |
| TRD-LNK-007 | Publication of a candidate inherits the Group's approved rows without writing per-item rows; where the Group has none, a proposed NO_CAPABILITY_LINK classification is created. |
| TRD-LNK-008 | A new catalogue release marks bridge rows whose target no longer exists as STALE; it never deletes or overwrites reviewed rows. |

## 6. API requirements

The interface calls an internal REST API. Every endpoint defines its permission, request and response, validation, idempotency, conflict behaviour, audit behaviour and safe error messages in the OpenAPI specification delivered with the implementation.

| Area | Endpoints |
|---|---|
| Scope Items | List and search Scope Items with the three filters; get one Scope Item with its trace; get its capabilities; get its offerings |
| Capabilities | List L1; list L2 under an L1; list Scope Items for an L2 |
| Offerings | List offerings; list Scope Items for an offering |
| Estimates | Create, list and get estimates; create a revision; add, change and remove lines; validate, calculate, submit, approve and export a revision |
| Imports | Create an import from a worksheet; get its preview; confirm it |
| Candidates | Create, get, update, submit, approve and publish a Scope Item candidate |
| Administration | List, propose, approve and reject Platform and Group bridge rows and item feature rows; list, propose, approve and reject offering exceptions and classifications; start capability and offering synchronisation; get a synchronisation run; get data-quality results |

| ID | Requirement |
|---|---|
| TRD-API-001 | Every mutating endpoint is idempotent through a client-supplied idempotency key or a natural key; repeating a request does not create duplicates. |
| TRD-API-002 | Every mutating endpoint writes an audit event with actor, action, entity and identifier. |
| TRD-API-003 | Every endpoint enforces the permission matrix in document 1 section 12.1; a denied request returns a safe error without revealing data. |
| TRD-API-004 | Conflicts (for example a duplicate composite key, an approval of a row whose prerequisite is not approved) return a specific conflict error naming the rule, not a generic failure. |
| TRD-API-005 | List endpoints return distinct identifiers and total counts computed by the database functions, never by the interface. |

## 7. Calculation requirements (version 1)

| ID | Requirement |
|---|---|
| TRD-CAL-001 | Rule version "v1-hours-only" is active. It resolves each line's hours as adjusted hours if present, otherwise tier hours multiplied by quantity, and aggregates hours by role and by platform. |
| TRD-CAL-002 | Rule version "v0-prototype" is stored as documentation of the prototype's engine and is not executable in version 1. |
| TRD-CAL-003 | A calculation run records the rule version, the rate-card version (null in version 1), a hash of the validated input, warnings and errors; re-running the same input produces the same result and the same hash. |
| TRD-CAL-004 | Validation warns on lines with a blank Estimating Factor, custom lines and overrides; a run is blocked only when a confirmed calculation rule requires a missing value. |
| TRD-CAL-005 | Result columns for weeks, sprints, phases, allocated hours, revenue, cost and margin exist and remain null until version 2. |
| TRD-CAL-006 | The prototype's defects DEF-01 (role pricing) and DEF-02 (Estimating Factor ignored) are recorded and are not reproduced or silently fixed in version 1. |

## 8. Import and export requirements

| ID | Requirement |
|---|---|
| TRD-IMP-001 | The importer locates the sheet whose name contains "scope" (or the first sheet) and the header row containing "Platform" within the first 20 rows, as the prototype does. |
| TRD-IMP-002 | Matching is by Platform and template name first, then by name alone, with the method recorded per row; a leading "new" marker is stripped before matching. |
| TRD-IMP-003 | Hours that differ from the master value for the selected tier and quantity are flagged as an override for the user to confirm with a reason. |
| TRD-IMP-004 | Nothing is written to the revision until the user confirms the preview. |
| TRD-EXP-001 | Export produces a workbook with a Full Estimate sheet (lines, tier, quantity, resolved hours, attribution) and a reserved Phases sheet; the file is stored in the exports bucket and served through a signed, expiring link. |

## 9. Security requirements

| ID | Requirement |
|---|---|
| TRD-SEC-001 | Access is only through Identity-Aware Proxy with Google Workspace; the application never manages passwords. |
| TRD-SEC-002 | Only members of the Estimator Workspace group can reach the application; roles are assigned in the application by an Administrator. |
| TRD-SEC-003 | The database has no public IP; connections use private IP and IAM database authentication. |
| TRD-SEC-004 | The application role cannot write to the catalogue or offering schemas; only the synchronisation job's role can. |
| TRD-SEC-005 | Secrets are stored in Secret Manager and never in code, images or plain environment variables. |
| TRD-SEC-006 | Cost and margin data, when present in version 2, are visible only to the Margin Viewer and Administrator roles. |
| TRD-SEC-007 | Audit events are append-only for application roles. |

## 10. Performance and capacity

| ID | Requirement |
|---|---|
| TRD-PRF-001 | Catalogue filtering and card rendering respond within one second for the full dataset (387 items, 12,201 feature rows). |
| TRD-PRF-002 | A calculation run for a revision of up to 300 lines completes within five seconds. |
| TRD-PRF-003 | A catalogue synchronisation completes within ten minutes and holds its lock no longer than the transaction needs. |
| TRD-PRF-004 | Sizing: Cloud SQL zonal one vCPU and 3.75 GB for Development and Staging; regional two vCPUs and 7.5 GB for Production; 20 GB SSD with automatic increase. Expected concurrent users are fewer than fifty. |

## 11. Reliability and operations

| ID | Requirement |
|---|---|
| TRD-OPS-001 | Automated daily backups with 14 retained, point-in-time recovery for 7 days, deletion protection enabled. |
| TRD-OPS-002 | A monthly restore test into a scratch instance runs the acceptance tests; the full pass list is the criterion. |
| TRD-OPS-003 | Four environments (Local, Development, Staging, Production) with separate projects, databases, secrets, service accounts and buckets. |
| TRD-OPS-004 | Schema and seeds are applied only through ordered migration files; seeds are generated from the source files and never hand-edited. |
| TRD-OPS-005 | Structured logs carry the actor and the estimate and Scope Item identifiers; alerts exist for failed synchronisation runs and failed logins. |
| TRD-OPS-006 | Container images are built by Cloud Build from tagged commits and promoted by tag between environments. |

## 12. Testing requirements

| ID | Requirement |
|---|---|
| TRD-TST-001 | GSIM integrity: 387 rows, unique and well-formed identifiers, unique composite key, exact Platform and Role vocabularies, hour rules, preservation of blanks and text, no unexpected columns. |
| TRD-TST-002 | Catalogue integrity: valid release and file checksums, valid L1, L2, L3 identifiers, every L4 row on a valid L2-L3 pair, no name-based joins, no L4 dependency in filters. |
| TRD-TST-003 | Offering integrity: every alias resolves to one offering; every offering link comes from the catalogue; membership is derived and exceptions are explicit. |
| TRD-TST-004 | Linkage integrity: the three structural rejections (unbridged L3, item widening, approval before prerequisite), the one acceptance (an hours override without a reason is saved; amended 2026-11-18, PLAN.md §52.11: this was the fourth rejection until a reason became optional) and the convergence checks (every item's L3 bridged to its Platform, offering filter equal to item trace, distinct counts). |
| TRD-TST-005 | Estimate integrity: snapshot on add, identical reopen, revision immutability, calculation reproducibility by input hash, override reason enforcement, custom-line behaviour. |
| TRD-TST-006 | Publication: a candidate under a bridged Group inherits linkage in one transaction; under an unbridged Group it receives a proposed NO_CAPABILITY_LINK classification. |
| TRD-TST-007 | The tests in `database/validation.sql` must pass on every environment before the interface is connected. |

## 13. Technology choices

| Component | Choice |
|---|---|
| Database | Cloud SQL for PostgreSQL 16 |
| Runtime | Cloud Run (service for API and interface; jobs for synchronisation and export) |
| Identity | Google Workspace through Identity-Aware Proxy |
| Secrets, images, build | Secret Manager, Artifact Registry, Cloud Build |
| Storage | Cloud Storage buckets for sources, uploads and exports |
| Scheduling | Cloud Scheduler |
| Observability | Cloud Logging, Cloud Monitoring, Alerting |
| Interface | Single-page application in the same repository, using the prototype's design tokens (document 2) |

## 14. Version 2 attachment points

The rate card tables, the calculation result columns for timeline and financials, the role and phase allocation tables and the Margin Viewer role exist in version 1 and are empty or dormant. Version 2 adds the timeline and staffing rules (documented from the prototype as rule version 0 with its defects), the rate card content from the business owner, and the financial panel of the results screen. No schema change is required for those additions.

## 15. Traceability

Each requirement in this document maps to a table, view or function in document 1, to a flow in document 6, to a functional requirement in document 3 and to a screen in document 2. The requirements traceability matrix is delivered with the implementation specification.
