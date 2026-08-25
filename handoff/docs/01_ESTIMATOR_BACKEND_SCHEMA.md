# Estimator Backend Schema

## 1. Purpose and scope

This document defines the backend of the Zennify Estimator application, version 1. The Global Scope Item Master (GSIM) is the product and the centre of the design; the Capability Catalogue and the Productised Offerings are reference data that the GSIM links to. The document describes the database that holds the GSIM, the catalogue and offering projections and the linkage between them; the rules the database enforces; the way estimates are stored so that they never silently change; how the database and its surrounding services are built on Google Cloud; and how each screen of the application reads from and writes to the database. The schema described here has been built and tested on PostgreSQL 16 against the actual source files, and every count quoted below was produced by that test.

Version 1 is the foundation release. It delivers the catalogue, the three filters (Platform, Capability, Productised Offering), estimate building with resolved hours, save and revise with full snapshots, Scope Definition Worksheet import, Excel export, custom Scope Items and their governed publication, catalogue synchronisation, permissions, audit and data quality. The timeline and staffing engine, the rate card and the financial outputs (revenue, cost, margin) are designed as a seam in this schema and delivered in version 2. Sales Play is reserved and not developed.

Engineering appendices delivered alongside this document: `database/schema.sql` (the executable definition), `database/validation.sql` (the acceptance tests), `database/ERD.mmd` (the full entity diagram) and `discovery/load_backend.py` (the reference seed loader that reads the real files).

## 2. Operating model

### 2.1 Three domains, one operational master

| Domain | Owner | Role in the database |
|---|---|---|
| Global Scope Item Master (GSIM) | Estimator owner / GSIM Steward | The operational master. 387 Scope Items, 13 source fields, `SI_ID` as the immutable key. The estimate engine runs only from this domain. |
| Capability Catalogue, release v7.1 | Capability Catalogue Owner | A read-only, versioned projection of levels L1 to L4. The Estimator never edits it. |
| Productised Offerings | Productised Offering Owner | A read-only projection taken from the catalogue's offering tabs. The Offering-to-L2 mapping in the catalogue is the only evidence used for offering linkage. |
| Linkage | Estimator | Two reviewed bridges. Everything else is derived and never hand-edited. |

### 2.2 The GSIM is a tree, and its composite key is the item's address in the catalogue

The three descriptive columns of a Scope Item are not independent attributes; together they locate the item within the Capability Catalogue hierarchy.

| Catalogue level | GSIM column | Meaning |
|---|---|---|
| L1 Capability | none | Derived roll-up |
| L2 Sub-capability | none | Derived from the L4 rows the item inherits |
| L3 Platform | Platform | The vendor platform (for example Data Cloud, Financial Services Cloud) |
| L4 Feature | Scope Item Group Name | The feature area within that platform |
| Leaf (no catalogue level) | Scope Item Template Name | The Scope Item itself |

The combination Platform + Scope Item Group Name + Scope Item Template Name is unique across all 387 items and is the business identity of a Scope Item. `SI_ID` is the immutable surrogate that survives renames and is the reference key used by every other table. Both are enforced as unique constraints. A Group name that occurs under two Platforms (for example "Financial Services Specific Configuration" under both Marketing Cloud Next and Salesforce Personalization) is two distinct L4 nodes, which is why Platform is part of the key.

Every catalogue L4 row already carries its own L2 and L3. Therefore, once a Platform is bridged to its catalogue L3 platforms and a Group is bridged to its catalogue L4 rows, every Scope Item under that Group inherits its L2 sub-capabilities, its L1 roll-up, its L3 justification and, through the catalogue's Offering-to-L2 mapping, its Productised Offerings. An item added later under the same Group inherits the same linkage the moment it is published. No capability or offering value is ever stored on the GSIM row.

### 2.3 Field classes

Every column in the schema is classified so that source data can never be confused with application data.

| Class | Meaning |
|---|---|
| SOURCE | Copied verbatim from a named column in a supplied source file |
| DERIVED | Computed deterministically from SOURCE values; never hand-edited |
| TECH | Application-generated technical metadata such as keys, hashes and timestamps |
| PROPOSED | A new application-owned business field that exists in no source |
| EXTREF | An identifier owned by an external system, stored as a reference |

## 3. Design principles enforced by the database

1. Source fidelity. The 13 GSIM fields are loaded exactly; the 13 blank Estimating Factors, 188 blank Assumptions, 109 blank Scoping Guidance and 239 blank Scoping Questions stay blank and are reported, never filled.
2. One master, one address. `SI_ID` is the reference key; the composite of Platform, Group and Template is the business identity and the catalogue address.
3. Two bridges, then derivation. People review the Platform-to-L3 bridge and the Group-to-L4 bridge. L2, L1, L3 justification and offerings are derived views and cannot drift.
4. Only approved rows drive production. Every bridge, item feature link, classification and exception carries a status; filters read APPROVED rows only.
5. Structural validity is enforced in the database. An L3 can only justify an L2 it addresses; a Group can only be bridged to L4 rows whose L3 belongs to its Platform; an item's own feature rows are always within its Group's bridge.
6. Estimates never move. Every estimate line copies all 13 source fields and freezes its capability and offering attribution; a later GSIM or bridge change never reprices or re-attributes a saved estimate.
7. The catalogue is versioned. Every release is loaded whole, compared with the previous one, and applied in one transaction; bridge rows that lose their target become STALE for review and are never deleted.

## 4. Schema overview

The database contains ten schemas. Counts are those produced by seeding from the real files.

| Schema | Content | Rows after seed |
|---|---|---|
| gsim | Platforms, Groups, Roles, Estimating Factors, Scope Items, source snapshots, key counters | 10, 72, 6, 149, 387 |
| capref | Capability release, L1, L2, L2 aliases, L3 and variants, L2-to-L3 relation, L4 features, sync runs | 136 L1 keys, 851 L2, 24 aliases, 143 L3, 5,358 L2-L3 pairs, 12,201 L4 |
| offref | Productised Offerings, aliases, Offering-to-L2 mapping, sync runs | 13, 52, 854 |
| mapping | Platform-to-L3 bridge, Group-to-L4 bridge, item feature links, classifications, offering exceptions, sales play, derived views and filter functions | 61, 191, 637, 27 (all PROPOSED) |
| estimate | Estimates, revisions, lines with snapshots, attribution snapshots, calculation runs and results, rule and rate-card versions, import and export jobs | Empty except two rule versions |
| govern | Scope Item candidates, group bridge proposals, reviews, publication events | Empty |
| auth | Application roles, users, role assignments | 8 roles |
| audit | Audit events | Empty |
| dq | Nine data-quality views | Not applicable |
| insight | Append-only estimate events, estimate outcomes, dataset snapshot register, Scope Item usage statistics, co-occurrence, pattern changes, model registry, suggestions and feedback, training view | Empty |

## 5. The gsim schema

### 5.1 The Scope Item table

The `scope_item` table holds exactly the 13 workbook fields plus technical metadata.

| Column | Source column | Class | Rule |
|---|---|---|---|
| si_id | SI_ID | SOURCE | Primary key. Pattern SI-{platform abbreviation}-{number}. Assigned once, never re-derived from text, never reused. |
| platform_name | Platform | SOURCE | Must be one of the 10 platform values |
| group_name | Scope Item Group Name | SOURCE | The Platform and Group together must exist in the group table |
| template_name | Scope Item Template Name | SOURCE | Required |
| description | Description | SOURCE | Required |
| assumptions | Assumptions | SOURCE | Optional; 188 legitimate blanks |
| estimating_factor | Estimating Factor | SOURCE | Optional; 13 legitimate blanks, reported on the data-quality screen and never filled |
| role_name | Role | SOURCE | Must be one of the 6 role values |
| level_1_hours, level_2_hours, level_3_hours | Level 1 Hours, Level 2 Hours, Level 3 Hours | SOURCE | Decimal with two places (three source values are non-integer), never negative, and Level 1 must not exceed Level 2, which must not exceed Level 3. These are complexity tiers, not catalogue levels; the interface labels them Low, Moderate and High Complexity while the database keeps the source names. |
| scoping_guidance, scoping_questions | Scoping Guidance, Scoping Questions | SOURCE | Optional; 109 and 239 legitimate blanks |
| source_snapshot_id, source_row_hash, created_at, updated_at | none | TECH | Lineage to the load that produced the row |
| lifecycle_status | none | PROPOSED | PUBLISHED or RETIRED. A retired key is never reused. |

The table carries a unique constraint on the composite of Platform, Group and Template, and a check that the three hour values are monotonic. It contains no capability, level, feature or offering column; the acceptance test asserts this.

### 5.2 Allowed-value tables

The Platform table holds the 10 source values with the abbreviation from the workbook's Key Definition sheet (AGF, CHM, DC, DMG, EXP, FSC, MC, MCN, MS, PERS). The Role table holds the 6 source values. The Scope Item Group table holds the 72 Platform-and-Group combinations, which are the L4 nodes of the GSIM tree. The Estimating Factor table holds the 149 distinct source strings exactly as written, of which "Fixed Estimate" is used by 184 items. These tables are populated only from distinct workbook values; adding a value is a governance decision, never a side-effect of a load.

### 5.3 Keys and snapshots

A per-platform key counter is initialised once from the supplied identifiers (for example Data Cloud at 57, Financial Services Cloud at 138) and advanced only by the key function under a row lock, so a new identifier is never produced by recounting the table. A source snapshot table records file name, version, SHA-256 checksum, row count, loader and status for every GSIM load. A refresh stages the file, validates all existing keys, compares by `SI_ID`, reports additions and changes, refuses unsafe deletion and applies changes in one transaction.

### 5.4 Estimating Factor configuration

An empty configuration table is provided for the version 2 engine, in which a business owner can classify each factor as fixed, per unit or per block, with a unit label and block size. The 149 free-text values are not parsed automatically. The prototype's engine multiplies tier hours by quantity regardless of the factor; this is recorded as defect DEF-02 for the owner's decision.

## 6. The capref schema: the Capability Catalogue projection

The catalogue is loaded from the four Pillar workbooks of release v7.1. Pillar and Category are not levels in the Estimator; they survive only as lineage attributes on L1, because the source has no L1 identifier and the only stable L1 identity is the prefix of the sub-capability code, which contains them.

| Table | Grain and key | Source | Facts and notes |
|---|---|---|---|
| capability_release | One row per release; exactly one is current | File titles and the Evidence Pack | The four file checksums are stored beside it |
| l1_capability | Release plus derived L1 key (for example P4C2.4) | Tab 2, columns L1_Capability and Category | 136 keys for 135 names; "Model Risk Management" is two distinct L1s. An explicit L1 identifier from the catalogue owner would retire the derived key; until then the derived key is stable. |
| l2_subcapability | Release plus Sub_Cap_ID (external reference) | Tab 2 | 851 rows. The status column is the catalogue's Zennify_Status input toggle, which is treated as authoritative. |
| l2_alias | Release, prior identifier, current identifier | Tab _R1_Source_Reference | 24 rename rows for 17 prior identifiers: a prior identifier may have been split into several current ones. |
| l3_platform and l3_platform_variant | Release plus L3_ID (external reference) | Tab 4 | 143 platforms defined by vendor and platform name. 56 identifiers appear in more than one file and 11 of them with different names; the canonical text comes from the first file and every variant is preserved. |
| l2_l3_link | Release, sub-capability, L3 | Tab 2, the column listing the L3 platforms addressing each sub-capability | 5,358 pairs; every sub-capability cites between 1 and 26 platforms. |
| l4_feature | Release plus a technical key | Tab 5 | 12,201 rows. The source has no feature identifier and the combination of sub-capability, platform and feature name is not unique (two duplicates), so the key is a content hash with an ordinal. Every feature row references a valid L2-L3 pair. L4 is a display and evidence level only. |
| capability_sync_run and capability_sync_issue | One per synchronisation | Not applicable | Impact report and issues by severity |

## 7. The offref schema: Productised Offerings

The offering tab exists in all four Pillar workbooks. Pillars 1 and 2 are identical; Pillar 3 differs only by marking Customer Loyalty and Retention inactive; Pillar 4 is a different edition with ten different codes, five different names and different status vocabulary and descriptive text. By decision D-01 the Pillar 1 edition is canonical and every code and name from every file is stored as an alias with its file as evidence.

| Table | Content |
|---|---|
| productised_offering | 13 offerings with all 16 columns of the offering tab: name, category, wrap-around flag, status, overview, industry challenge, outcomes, core capabilities, tiers, primary vendors, platforms used, target personas, reference, source evidence, source section and effective status |
| offering_alias | 52 rows, one per offering per file, each resolving to exactly one canonical offering |
| offering_l2_link | 854 Offering-to-L2 rows from Tab 12 with rationale, maturity lift and status. This is the only evidence used for offering linkage. 393 of the 851 sub-capabilities have no offering, so "no match" is an expected outcome for some Scope Items. |
| offering_sync_run | One per synchronisation |

## 8. The mapping schema: the two reviewed bridges

### 8.1 Platform-to-L3 bridge

The `platform_l3_link` table states which catalogue L3 platforms each GSIM Platform represents. It is seeded with 61 proposed rows for 8 platforms, taken from the prototype's crosswalk and verified against real L3 identifiers. Change Management and Data Migration have no L3 in release v7.1; by decision their twelve items are classified NO_CAPABILITY_LINK (section 8.4).

### 8.2 Group-to-L4 bridge

The `group_l4_link` table states which catalogue L4 feature rows each Scope Item Group covers. It is many-to-many: a Group covers several feature rows, and a feature row may serve several Groups. The bridge must be built by reviewers because GSIM group names and catalogue feature names are different vocabularies: only 5 of the 72 groups have an exact name match among the features of their platform. The bridge is seeded from the prototype, which mapped every item to its sub-capabilities, platform and witness feature: 575 item links resolve to 191 proposed rows covering 69 groups (532 links by exact feature name, 43 by every feature row of the same sub-capability and platform pair), and every row records which items provided that evidence. The three groups without rows are the two Change Management groups and Data Migration. The database enforces two rules through a trigger: the feature row's L3 must be bridged to the Group's Platform, and a Group row cannot be approved until that Platform bridge is approved.

### 8.3 Item feature links (a Scope Item maps many features)

The `scope_item_feature_link` table holds the many-to-many relationship between a Scope Item and catalogue feature rows, exactly as the prototype mapped it: each item links to one or more feature rows, each on a sub-capability and platform pair. By default an item inherits all of its Group's rows; when the item has its own approved rows they take precedence and give the accurate breakdown for that item. A trigger rejects any row that is not part of the item's own Group bridge, so an item's own set is always within its Group's set, and an item row cannot be approved before the Group row it depends on. The table is seeded with 637 proposed rows carrying the prototype's item-level mapping for 360 items.

### 8.4 Classifications and exceptions

The `scope_item_classification` table records explicit "no mapping" decisions so that absence is a reviewed state rather than a gap: NO_CAPABILITY_LINK in the capability domain, and NO_CURRENT_OFFERING, NOT_COMMERCIALLY_PACKAGED or COMMERCIAL_EXCEPTION in the offering domain. Twenty-seven items are seeded as proposed NO_CAPABILITY_LINK: the eleven Change Management items, the Data Migration item, and fifteen delivery activities (deployment, workshops, readouts, solution design) that the prototype also left unbound. The `scope_item_offering_exception` table is the only way commercial membership can deviate from the catalogue derivation: an owner may include or exclude an offering for an item, always with a rationale.

### 8.5 Sales Play

A `sales_play` table and an item-to-sales-play link table exist, are empty and carry the status NOT_DEVELOPED, so that the fourth rail of the catalogue has a home without any invented content.

### 8.6 Lifecycle common to all reviewed rows

Every reviewed row carries a status (PROPOSED, IN_REVIEW, APPROVED, REJECTED, STALE, RETIRED), an origin (PROTOTYPE, USER, INHERITED, SYNC, PUBLICATION), the proposer and the reviewer with timestamps. Only APPROVED rows feed any filter or view.

## 9. Derived linkage and the three filters

### 9.1 Derived views

| View | What it produces |
|---|---|
| Item features | For each published item, its effective L4 rows: the item's own approved rows if it has any, otherwise all approved rows of its Group. Each row states whether it was inherited from the Group or is the item's own mapping. |
| Item capability | For each item, the distinct L2 sub-capabilities on its feature rows, each with its L1 roll-up, its L3 platform as justification and the list of feature names as evidence. Only active sub-capabilities are included. The L3 is bridged to the item's Platform by construction. |
| Derived offerings | For each item, every offering that Tab 12 maps to any of its L2s (an offering spans many items and an item belongs to many offerings), with the overlapping sub-capabilities, the overlap count and an alignment status (aligned, partially aligned, multiple candidates). The first offering in display order carries a marker, as in the prototype: highest overlap first, then offering code. The marker is an ordering, not a decision. |
| Effective offerings | The derived offerings minus approved exclusions plus approved inclusions. |
| Item trace | One row per published item for the current release, holding the 13 source fields and the complete linkage: L1 keys, sub-capabilities, L3 platforms, feature rows, offerings in display order and both classifications. This is what catalogue cards, the trace panel and estimate lines read. |
| Group capability profile | The approved feature rows of a Group with the share of sibling items carrying them, used to suggest bridges for new Groups. |

### 9.2 The three filters

Each filter is a database function that returns distinct Scope Item identifiers over the same published set, so counts never double through the many-to-many fan-out.

| Filter | Path |
|---|---|
| Platform, optionally Group | Reads the GSIM columns directly |
| Capability | The user selects an L1 and narrows to an L2. The function returns the items whose feature rows carry that L2. Each returned item shows its L3 platform as the justification and its feature rows as evidence. |
| Productised Offering | The user selects an offering. The function returns every item whose L2s the catalogue maps to that offering; the same item appears under each offering it belongs to. Because the same item-capability view is used, an item shows the same sub-capabilities and the same offerings whichever filter was used to reach it. |
| Sales Play | Reserved |

### 9.3 Verified behaviour

With every proposed bridge approved in a test transaction that was then rolled back: every item's L3 justification was bridged to its own Platform; all items of a Group shared one L2 set until an item's own rows were approved; the offering filter returned exactly each item's own trace; the capability filter over all L1s returned every item with capability; the platform filter returned 387 distinct items; and no filter duplicated an identifier. Under that simulation 69 of 72 Groups were bridged, 375 items carried capability, 342 reached at least one offering through 1,188 item-to-offering pairs, and no item was left without either a capability or an approved classification.

## 10. The estimate schema

### 10.1 Estimates, revisions and settings

An estimate has one or more revisions. A revision carries a sequence number, a status (draft, calculated, submitted, approved, superseded, rejected), the deal settings taken from the prototype (overall complexity, overall size, risk level as reference only, new-logo flag, delivery location) and the catalogue release, calculation rule version and rate-card version in force when it was built. A superseded revision is never edited, and nothing in an estimate is ever deleted; archiving only hides it.

### 10.2 Estimate lines and snapshots

An estimate line copies all 13 GSIM fields into snapshot columns when the item is added, together with the `SI_ID`, so that the line is never re-read from the master. The line then holds its configuration: the selected complexity tier (1 to 3, corresponding to Level 1, 2 and 3 Hours), the quantity, an editable copy of the assumptions for the deal, an optional adjusted-hours value with a mandatory adjustment reason (a database check rejects an override without a reason), the resolved hours, and the story name carried from a Scope Definition Worksheet. Custom lines are of kind CUSTOM and have no `SI_ID` until published.

Two attribution tables freeze the line's capability trace (L1, L2, L3) and offering membership at the moment the line is added. A later change to a bridge never re-attributes a saved estimate.

### 10.3 The calculation seam

A calculation rule version table holds two entries: "v0-prototype", the prototype's engine documented verbatim as a reference and inactive, and "v1-hours-only", the active rule that resolves hours per line (adjusted hours if set, otherwise tier hours multiplied by quantity, exactly the prototype's line rule) and aggregates them by role and by platform. Rate-card version and rate tables exist and hold no rows in version 1; the prototype's rates are labelled as samples and are not seeded. Every calculation run records the rule and rate-card versions, a hash of its validated input for reproducibility, status, warnings and errors; the result table stores scope hours, hours by role and hours by platform in version 1, and has columns for weeks, sprints, phases, allocated hours, revenue, cost and margin that remain empty until version 2. Role and phase allocation tables are defined now so that the seam does not change later.

### 10.4 Estimate history and the collective dataset

Estimates are owned per user but stored in one collective store: the estimate schema holds every user's estimates in the same tables, and every line already carries its 13-field snapshot, tier, quantity, override, reason and frozen attribution, so each saved line is a self-describing training record. The insight schema adds what learning needs over time: an append-only event log of every estimate change, a reserved outcome per estimate, a register of versioned and pseudonymised dataset snapshots, nightly usage statistics and co-occurrence per Scope Item, a pattern-change queue that tells the GSIM Steward when master changes or estimator behaviour shift an item's pattern, and a model registry with suggestion and feedback tables for the intelligence layer. A training view exposes one row per line with the owner replaced by a stable hash and no client name. The insight schema reads the GSIM and never writes to it. Requirements and phasing are in document 7.

### 10.5 Import and export

An import job records the uploaded worksheet, its checksum, its storage location and the sheet parsed; each import row keeps the raw values and makes the matching explicit: platform and name, name only, or no match, with detection of hours that differ from the master. An export job records each Excel file written to storage, the revision and calculation run it came from.

## 11. The govern schema: publishing a custom Scope Item

A candidate holds the user-supplied values for the 13 GSIM fields (blanks stay blank and are never filled by the application), the estimate line it came from, a flag stating whether its Group is new, and the results of the duplicate-key and existing-identifier checks. When the Group is new, the candidate carries the proposed Group-to-L4 bridge rows. Reviews record each decision.

Publication is a single database transaction: the candidate must be approved and its composite key must not exist; the Group is created if new and its proposed bridge inserted; the next identifier is taken from the platform counter; the GSIM row is inserted; the item immediately inherits its Group's approved feature rows without any per-item rows being written; if the Group has no approved rows, a proposed NO_CAPABILITY_LINK classification is inserted so the gap is visible; the originating estimate line is linked to the new identifier while its snapshot is untouched; and a publication event and an audit event are written. This was tested live: a candidate under Data Cloud / Identity Resolution became SI-DC-058 and inherited L1 P4C1.4, L2 P4C1.4.2, L3 Salesforce Data Cloud and seven offerings with no mapping step. The test was rolled back.

## 12. Access, audit and data quality

### 12.1 Roles

Eight application roles are seeded: Estimator, GSIM Steward, Capability Mapping Reviewer, Offering Mapping Reviewer, Estimate Approver, Margin Viewer (dormant until version 2), Administrator and Auditor. Users are identified by their Zennify Google Workspace account; the database requires a zennify.com address, which is the prototype's rule made permanent.

| Permission | Roles |
|---|---|
| Read Scope Items and linkage | All roles |
| Create and edit estimates, create custom lines, submit candidates | Estimator, GSIM Steward, Administrator |
| Approve estimate revisions | Estimate Approver, Administrator |
| View cost and margin (version 2) | Margin Viewer, Administrator |
| Approve and publish GSIM candidates | GSIM Steward, Administrator |
| Propose and approve Platform and Group bridges and item feature rows | Capability Mapping Reviewer (approve), GSIM Steward (propose), Administrator |
| Approve offering exceptions and classifications | Offering Mapping Reviewer, Administrator |
| Run synchronisation, administer access | Administrator |
| View audit | Auditor, Administrator |

### 12.2 Audit

An audit event (actor, action, entity, identifier, detail) is written on every bridge decision, classification, exception, publication, synchronisation and estimate approval.

### 12.3 Data quality

Nine views feed the data-quality screen: the 13 blank Estimating Factors; identifier prefixes that no longer match their Platform (informational, because a corrected Platform keeps its identifier); Platforms without an L3 bridge; Groups without an L4 bridge; items without capability and without a classification; items without offering and without a classification; all rows pending review; the two duplicate L4 feature triples; and failed synchronisation runs.

## 13. Google Cloud build

### 13.1 Topology

Users sign in with their Zennify Google Workspace account through Identity-Aware Proxy, which fronts a Cloud Run service hosting the API and the web interface. The service connects over private IP to a Cloud SQL for PostgreSQL 16 instance that holds the single Estimator database with its ten schemas. Cloud Scheduler triggers Cloud Run jobs for catalogue and offering synchronisation. Three Cloud Storage buckets hold the immutable source files (the GSIM workbook and the four Pillar workbooks, versioned), uploaded Scope Definition Worksheets, and generated exports. Secret Manager holds credentials, Artifact Registry holds container images, Cloud Build produces them, and Cloud Logging, Monitoring and Alerting observe the whole. Pub/Sub is not used in version 1 because no requirement needs asynchronous messaging.

### 13.2 Environments

Four environments exist: Local, Development, Staging and Production. Development, Staging and Production are separate Google Cloud projects with their own database instance, secrets, service accounts, buckets and deployment approvals. Nothing is shared between them except the container image, which is promoted by tag.

### 13.3 Building the database in the Google Cloud Console

1. Create the project and enable the Cloud SQL Admin, Cloud Run, Secret Manager, Cloud Scheduler, Artifact Registry and Cloud Build APIs.
2. Create a VPC network for the Estimator with private services access, so that the database receives a private IP only.
3. Create a Cloud SQL for PostgreSQL 16 instance. For Development and Staging use a zonal instance with one vCPU and 3.75 GB memory; for Production use a regional (highly available) instance with two vCPUs and 7.5 GB memory. Use SSD storage of 20 GB with automatic increase; the seeded dataset is about 25 MB. Choose the region that matches Workspace tenancy; us-central1 is the default recommendation.
4. Under Connections, assign the private IP on the Estimator VPC and disable the public IP. Enable IAM database authentication.
5. Under Data protection, enable automated daily backups at 02:00 with 14 retained backups, enable point-in-time recovery with 7 days of transaction logs, and enable deletion protection.
6. Under Flags, set the minimum logged statement duration to 500 milliseconds, the maximum connections to 100, and enable pgAudit for data-definition and write statements.
7. Create the database named estimator. Create three database roles: the application role with data manipulation rights on all schemas except capref and offref, which it may only read; the migration role with definition rights; and the read-only role for auditors and reporting. Only the synchronisation job's role may write to capref and offref.
8. Apply the schema through the migration tool (section 14.1). Never apply it by hand.
9. Configure monitoring on CPU, storage, connections and, in Production, replication lag; create alerts for failed logins and for any synchronisation run whose status is FAILED.
10. Schedule a monthly restore test that restores the latest backup into a scratch instance and runs the acceptance tests; the full pass list is the acceptance criterion.

### 13.4 Cloud Run and access

The API service is built by Cloud Build from a tagged commit, stored in Artifact Registry and deployed to Cloud Run with a minimum of zero instances in Development and one in Production, and a concurrency of 80. Its service account may connect to Cloud SQL, read secrets and access the three buckets, and nothing else. Identity-Aware Proxy allows only the Workspace group of Estimator users. The service reads the identity asserted by the proxy, creates or updates the user record, and applies the user's roles. There are no passwords and no mock sign-in; the prototype's simulated Google login is replaced by real Workspace identity.

## 14. Backend operations that keep the application accurate

### 14.1 Migrations and seeds

Schema and data are applied as ordered migration files: the schema; the GSIM seed generated from the workbook and gated by its checksum; the catalogue seed generated from the four Pillar files; the offering seed; the proposed bridges generated from the prototype's evidence; and the rule versions. Seeds are regenerated by the reference loader, never hand-edited, and no seed contains an invented record.

### 14.2 Rules enforced in the database rather than in application code

The composite key; hour monotonicity and non-negativity; the mandatory reason for an hours override; the two bridge structure checks; the read-only nature of the catalogue and offering schemas for the application role; the single current release; and the locked key counter.

### 14.3 Synchronisation

A Cloud Run job, scheduled weekly and available on demand, reads the source files from the sources bucket, stages them, validates that every identifier is well formed, that every parent exists, that every effective-status cell holds a value (the status columns in the workbooks are formula-driven), and that the four copies of the offering tab agree, reporting any drift. It produces an impact report of added, removed and renamed L2, L3 and L4 entries and alias changes; applies the new release in one transaction; leaves the derived views to recompute themselves; marks any bridge row whose feature row or platform no longer exists as STALE for re-review without deleting it; records the run; and raises an alert on failure. Estimates do not move with a release: each line keeps its attribution snapshot and each revision records the release in force.

### 14.4 Connections and observability

The API uses a connection pool through the Cloud SQL connector and keeps transactions short; synchronisation runs in one transaction with a lock timeout. Logs are structured and carry the actor, estimate and Scope Item identifiers, and every mutation is also written to the audit table.

## 15. Alignment with the user interface

| Screen | Reads | Writes |
|---|---|---|
| Sign-in | Proxy identity, user roles | User record |
| My Estimates | Estimates, latest revision, scope hours of the latest run | None |
| Scope Catalogue, Platform rail | Platform filter, item trace, counts by Platform and Group | None |
| Scope Catalogue, Capability rail | L1 and L2 reference, capability filter, L3 justification and feature evidence | None |
| Scope Catalogue, Offering rail | Offering reference, offering filter, alignment status and display order | None |
| Scope Catalogue, Sales Play rail | Sales play table (empty, shown as reserved) | None |
| Scope Item card and trace panel | Item trace: the 13 source fields shown verbatim, and the linkage shown separately with status, release, basis and evidence | None |
| Estimate cart and line editor | Estimate lines, resolved hours, attribution snapshots | Lines, with attribution frozen on add |
| Settings | Revision deal settings | Revision |
| Calculate and results | Calculation run and result (hours by role and platform; version 2 panel disabled) | Run and result |
| Save, reopen, new revision | Revisions, lines, snapshots | New revision; prior revision superseded |
| Scope Definition Worksheet import | Import job and rows, Scope Items for matching | Import job and rows, then lines on confirmation |
| Excel export | Result and lines | Export job and file |
| Custom line and Add to GSIM | Candidate, group capability profile, data-quality checks | Candidate, proposals, review, publication |
| Capability Mapping Review | Pending review view, Platform and Group bridges, item feature rows, L4 features | Status transitions and audit |
| Offering Mapping Review | Derived offerings, exceptions | Exceptions, classifications |
| Data Quality | All data-quality views | None |
| Reference Synchronisation | Runs, issues, releases, file checksums | Job trigger |
| Audit | Audit events | None |

## 16. Verification record

The schema was executed on PostgreSQL 16.15 and seeded from the actual GSIM workbook and the four Pillar workbooks. The acceptance tests confirmed: 387 items with unique and well-formed identifiers and a unique composite key; 10 Platforms, 6 Roles, 72 Groups and 149 Estimating Factors; all blanks preserved (13, 188, 109, 239); hours monotonic and non-negative with the three non-integer values retained; no capability or offering column on the Scope Item table; key counters equal to the supplied maxima; 851 L2, 136 L1 keys for 135 names, 143 L3, 5,358 L2-L3 pairs, 12,201 L4 rows and 24 alias rows; 13 offerings, 52 aliases and 854 offering links; every bridge row PROPOSED (61 platform rows, 191 group rows, 637 item rows, 27 classifications) and nothing approved; derived views empty until approval; no filter depending on feature names or pillars; the estimate, governance, access and audit schemas present with eight roles and an empty rate card; and Sales Play reserved and empty. Four structural rejections fired as designed: an L4 row on a platform not bridged to the Group, an item widened beyond its Group, approval of a Group row before its Platform bridge, and an hours override without a reason. The convergence checks and the live publication test passed as described in sections 9.3 and 11.

## 17. Decisions applied and remaining steward work

All design questions raised during the analysis have been answered and applied; none remains open for the business.

| Topic | Decision applied |
|---|---|
| Change Management and Data Migration have no catalogue L3 | Their twelve items are classified NO_CAPABILITY_LINK and appear in no capability or offering filter |
| Offerings and Scope Items | Many-to-many, taken from the catalogue's Offering-to-L2 mapping through each item's sub-capabilities; no primary offering is decided, the marker is the prototype's display order |
| Scope Items and features | Many-to-many, taken from the prototype's item mapping; all 575 links resolve to catalogue rows (532 by feature name, 43 by sub-capability and platform pair) |
| Pillar 3 marks one offering inactive | Treated as file drift; the Pillar 1 edition is canonical and the drift is reported by synchronisation |
| L1 identifier | Derived from the sub-capability code; pillar and category are lineage attributes only |
| Prototype engine defects (role pricing, Estimating Factor ignored) | Recorded with the version 2 engine; not reproduced in version 1 |

Steward work after go-live is operational, not a design decision: approve the seeded Platform and Group bridges (61 and 191 rows), approve the 637 item feature rows and 27 classifications, and populate the Estimating Factor for the 13 items where the business knows the quantity driver.
