# Estimator Application Flows

## 1. Purpose

This document describes the fourteen flows of the Zennify Estimator, version 1. Each flow states its actors, the screens involved, the steps in order, the decisions taken, and the database objects read and written. The flows are consistent with the Estimator Backend Schema (document 1): every read and write named here exists in that schema, and every rule quoted here is enforced there. Flows that belong to version 2 (timeline, staffing, rates, financials) are not described; the calculation flow shows where version 2 attaches.

Vocabulary used throughout: Platform corresponds to catalogue level L3, Scope Item Group to level L4, and Scope Item Template to the Scope Item itself; L1 and L2 are derived from the Group's bridged L4 rows; L3 is the justification; Productised Offerings are derived from L2 through the catalogue's Offering-to-L2 mapping. Only APPROVED bridge rows feed any filter.

## 2. Flow index

| Number | Flow | Primary actor | Outcome |
|---|---|---|---|
| F01 | Sign-in and access | Any user | Role-based navigation |
| F02 | Scope selection by Platform | Estimator | Items added to an estimate |
| F03 | Scope selection by Capability | Estimator | Items added, with L3 justification and L4 evidence |
| F04 | Scope selection by Productised Offering | Estimator | The same items as F03, with alignment status |
| F05 | Estimate line configuration | Estimator | A line with snapshot, tier, quantity, assumptions, override |
| F06 | Calculation (version 1, hours) | Estimator | Hours by role and platform, recorded run |
| F07 | Save, reopen and revise | Estimator | Reproducible revisions |
| F08 | Scope Definition Worksheet import | Estimator | Matched and custom lines |
| F09 | Excel export | Estimator | Recorded export file |
| F10 | Custom Scope Item publication | Estimator, GSIM Steward | A new GSIM item with inherited linkage |
| F11 | Bridge review | Capability Mapping Reviewer | Approved Platform and Group bridges and item feature links |
| F12 | Offering review | Offering Mapping Reviewer | Exceptions and classifications |
| F13 | Catalogue release synchronisation | Administrator | New release applied, stale rows flagged |
| F14 | Data quality remediation | GSIM Steward | Issues routed to owners and reviewers |

## 3. F01 Sign-in and access

Actors: any user. Screens: sign-in, My Estimates.

1. The user opens the Estimator address. Identity-Aware Proxy requires a Google Workspace sign-in.
2. If the user is not a member of the Estimator Workspace group, access is denied before the application is reached.
3. The application reads the identity asserted by the proxy (a zennify.com address), creates or updates the user record, and reads the user's roles.
4. The user lands on My Estimates with navigation limited to the screens their roles permit.

Reads: proxy identity, user roles. Writes: user record. The prototype's simulated Google sign-in is replaced by real Workspace identity.

![F01 Sign-in and access](../flows/F01_signin.png)

```mermaid
flowchart TD
  A[User opens the Estimator] --> B[Identity-Aware Proxy checks Workspace sign-in]
  B --> C{Member of the Estimator group?}
  C -- no --> X[Access denied]
  C -- yes --> D[API reads asserted identity]
  D --> E[(User upsert, roles read)]
  E --> F[My Estimates with role-based navigation]
```

## 4. F02 Scope selection by Platform

Actors: Estimator. Screens: Scope Catalogue (Platform rail), Scope Item card, trace panel.

1. The user opens the Scope Catalogue and selects the Platform rail.
2. The user picks a Platform and optionally a Group. The platform filter returns distinct Scope Item identifiers.
3. Cards are drawn from the item trace: the 13 source fields shown verbatim, and the linkage shown separately with its status and release.
4. Opening a card shows the trace panel: L1, L2, the L3 justification, the L4 evidence and the offerings.
5. The user adds the item to the estimate (flow F05).

Reads: platform filter, item trace, counts by Platform and Group. Writes: none.

![F02 Scope selection by Platform](../flows/F02_platform_filter.png)

```mermaid
flowchart TD
  A[Open Scope Catalogue] --> B[Platform rail] --> C[Pick Platform, optional Group]
  C --> D[(filter_by_platform, distinct SI_ID)] --> E[Cards from item trace]
  E --> F{Open card?}
  F -- yes --> G[Trace panel: L1, L2, L3 justification, L4 evidence, Offerings] --> H[Add to estimate]
  F -- no --> H
```

## 5. F03 Scope selection by Capability

Actors: Estimator. Screens: Scope Catalogue (Capability rail).

1. The user selects the Capability rail and picks an L1 capability.
2. The user optionally narrows to one L2 sub-capability.
3. The capability filter returns the items whose Group's approved L4 rows carry that L2. Each item shows its L3 platform as the justification and its L4 rows as evidence; the L3 is bridged to the item's own Platform by construction.
4. The distinct identifier count is shown and agrees with the count the same items produce on any other rail.
5. The user adds items to the estimate.

Reads: L1 and L2 reference, capability filter, item capability view. Writes: none. Rule: nothing is returned for a Group whose bridge is not approved.

![F03 Scope selection by Capability](../flows/F03_capability_filter.png)

```mermaid
flowchart TD
  A[Capability rail] --> B[Pick L1] --> C[Narrow to L2, optional]
  C --> D[(filter_by_capability, APPROVED bridges only)]
  D --> E[Items whose Group L4 rows carry the L2, each with L3 justification and L4 evidence]
  E --> F[Distinct count badge] --> G[Add to estimate]
```

## 6. F04 Scope selection by Productised Offering

Actors: Estimator. Screens: Scope Catalogue (Offering rail).

1. The user selects the Offering rail and picks one of the 13 offerings.
2. The offering filter joins the offering's Tab 12 sub-capabilities to the item capability view and returns the same items the Capability rail would return for those sub-capabilities.
3. Each item shows its alignment status (aligned, partially aligned, multiple candidates) and the offering's position in the item's display order.
4. Items with no offering are not returned; they appear under their classification on the Data Quality and Offering Review screens.
5. The user adds items to the estimate.

Reads: offering reference, offering filter, effective offering view. Writes: none.

![F04 Scope selection by Offering](../flows/F04_offering_filter.png)

```mermaid
flowchart TD
  A[Offering rail] --> B[Pick an Offering] --> C[(filter_by_offering: Tab 12 L2s joined to item L2s)]
  C --> D[Same items as the Capability rail, with alignment status and primary flag]
  D --> E[Items with no offering show classification elsewhere] --> F[Add to estimate]
```

## 7. F05 Estimate line configuration

Actors: Estimator. Screens: estimate cart, line editor.

1. The user adds a Scope Item. The application copies all 13 source fields into the line's snapshot and freezes the line's capability and offering attribution.
2. The user selects the complexity tier (Low, Moderate or High, corresponding to Level 1, 2 or 3 Hours).
3. The user enters a quantity.
4. The user may edit the deal assumptions; the source assumptions remain in the snapshot.
5. The user may override hours; an override requires a reason, and the database rejects an override without one.
6. The line's resolved hours are the adjusted hours if present, otherwise tier hours multiplied by quantity.

Reads: item trace. Writes: estimate line, capability attribution, offering attribution.

![F05 Estimate line configuration](../flows/F05_estimate_line.png)

```mermaid
flowchart TD
  A[Add Scope Item] --> B[(Snapshot the 13 source fields)] --> C[(Freeze attribution)]
  C --> D[Select tier] --> E[Enter quantity] --> F[Edit deal assumptions]
  F --> G{Override hours?}
  G -- yes --> H[Adjusted hours and mandatory reason] --> I[Resolved hours]
  G -- no --> I
```

## 8. F06 Calculation (version 1)

Actors: Estimator. Screens: estimate workspace, results.

1. The user runs Calculate.
2. The application validates the revision: lines with a blank Estimating Factor, unresolved custom lines and overrides are reported as warnings.
3. The user confirms any warnings.
4. The application builds the validated input snapshot for rule version "v1-hours-only" (no rate card) and records a calculation run with a hash of that input.
5. The result stores scope hours, hours by role and hours by platform. Timeline, staffing and financial columns remain empty until version 2.
6. The results screen shows the hours; the financial panel is present but disabled and labelled as version 2.

Reads: lines, rule version. Writes: calculation run, calculation result.

![F06 Calculation](../flows/F06_calculate.png)

```mermaid
flowchart TD
  A[Calculate] --> B[Validate lines] --> C{Warnings?}
  C -- yes --> D[User confirms] --> E[Validated input snapshot, rule v1-hours-only]
  C -- no --> E
  E --> F[(calculation_run with input hash)] --> G[(calculation_result: hours by role and platform)] --> H[Results screen]
```

## 9. F07 Save, reopen and revise

Actors: Estimator. Screens: estimate workspace, My Estimates.

1. Save stores revision N with its lines, snapshots, settings and the catalogue release in force.
2. Reopening reads the lines from their snapshots, never from the GSIM, so the estimate is identical to when it was saved.
3. To change a saved revision the user creates revision N plus 1; revision N becomes superseded and is never edited.
4. The user recalculates the new revision.
5. Both revisions are retained and reproducible from their recorded inputs.

Reads: revisions, lines. Writes: new revision, superseded status.

![F07 Save, reopen and revise](../flows/F07_save_revise.png)

```mermaid
flowchart TD
  A[Save] --> B[(Revision N stored with snapshots)] --> C[Reopen] --> D[Lines read from snapshots]
  D --> E{Change needed?}
  E -- yes --> F[(Revision N+1; N superseded)] --> G[Recalculate] --> H[Both retained]
  E -- no --> H
```

## 10. F08 Scope Definition Worksheet import

Actors: Estimator. Screens: Imports.

1. The user uploads a worksheet. The file is stored and an import job created.
2. The parser locates the sheet and the Platform header row and reads the rows.
3. Each row is matched to the GSIM by Platform and name, then by name only. The match method is recorded per row.
4. Matched rows become GSIM lines; where the worksheet hours differ from the master, an override is flagged. Unmatched rows become custom lines.
5. The user reviews the preview and confirms or rejects. Nothing is written to the revision until confirmation.

Reads: Scope Items for matching. Writes: import job, import rows, then lines on confirmation.

![F08 Scope Definition Worksheet import](../flows/F08_sdw_import.png)

```mermaid
flowchart TD
  A[Upload worksheet] --> B[(import_job)] --> C[Locate sheet and header] --> D[Match rows]
  D --> E{Matched?}
  E -- yes --> F[GSIM line, override flagged if hours differ] --> H[Preview]
  E -- no --> G[Custom line] --> H
  H --> I{Confirm?}
  I -- yes --> J[Lines added]
  I -- no --> K[Rejected, nothing written]
```

## 11. F09 Excel export

Actors: Estimator. Screens: results.

1. Export requires a completed calculation run.
2. The workbook contains a Full Estimate sheet with the lines, their resolved hours and their attribution; the Phases sheet is reserved for version 2.
3. An export job is recorded and the file written to the exports bucket.
4. The user receives a signed, expiring download link.

Reads: result, lines. Writes: export job, file.

![F09 Excel export](../flows/F09_export.png)

```mermaid
flowchart TD
  A[Export] --> B[Requires a calculation run] --> C[Full Estimate sheet] --> D[Phases sheet reserved for v2]
  D --> E[(export_job, file in bucket)] --> F[Signed download link]
```

## 12. F10 Custom Scope Item publication

Actors: Estimator (proposer), GSIM Steward (approver). Screens: line editor, GSIM Administration.

1. From a custom line the user selects Add to GSIM. A candidate is created with the 13 user-supplied values; blanks remain blank.
2. The application checks for a duplicate composite key and a possible existing identifier.
3. If the Group is new, the user proposes the Group-to-L4 bridge rows, assisted by the group capability profile.
4. The GSIM Steward reviews and approves, returns or rejects the candidate.
5. On approval, publication runs in one transaction: the next identifier from the platform counter, the GSIM row, the Group and its proposed bridge if new, the link to the originating line, and the audit event.
6. If the Group's bridge is approved, the new item inherits its L2, L1, L3 and offerings immediately with no mapping step. If not, a proposed NO_CAPABILITY_LINK classification makes the gap visible on the Data Quality screen.

Reads: candidate, group capability profile, data-quality checks. Writes: candidate, proposals, review, GSIM row, publication event, audit event.

![F10 Custom Scope Item publication](../flows/F10_publication.png)

```mermaid
flowchart TD
  A[Add to GSIM] --> B[(Candidate with 13 user values)] --> C[Duplicate key and existing ID checks]
  C --> D{New Group?}
  D -- yes --> E[Propose Group-to-L4 rows] --> F[Steward review]
  D -- no --> F
  F --> G{Approved?}
  G -- no --> R[Returned or rejected]
  G -- yes --> H[(publish_candidate: one transaction)]
  H --> I{Group bridge approved?}
  I -- yes --> J[Item inherits L2, L1, L3, Offerings]
  I -- no --> K[NO_CAPABILITY_LINK proposed]
```

## 13. F11 Bridge review

Actors: Capability Mapping Reviewer. Screens: Capability Mapping Review.

1. The queue lists proposed and stale rows: Platform-to-L3, Group-to-L4 and item feature links.
2. The reviewer opens a Group and sees its candidate L4 rows with the evidence that produced them and the L2, L1 and L3 each row implies.
3. The database checks structure: an L4 row can be approved only if its L3 is bridged to the Group's Platform, and only after that Platform bridge is approved.
4. The reviewer approves or rejects rows; every decision is audited.
5. The reviewer approves each item's own feature rows (the prototype's mapping); rows outside the item's Group bridge are rejected.
6. Filters and traces update immediately because the linkage is derived.

Reads: pending review view, bridges, item feature rows, L4 features. Writes: status transitions, audit events.

![F11 Bridge review](../flows/F11_bridge_review.png)

```mermaid
flowchart TD
  A[Capability Mapping Review] --> B[Queue: Platform, Group, item rows] --> C[Open a Group: candidate L4 rows with evidence]
  C --> D{Structural check passes?}
  D -- no --> X[Cannot approve before Platform bridge]
  D -- yes --> E[(Approve or reject, audited)] --> F[Approve item feature rows] --> G[Filters update instantly]
```

## 14. F12 Offering review

Actors: Offering Mapping Reviewer. Screens: Offering Mapping Review.

1. The screen lists each item's derived offerings (many-to-many) with the overlapping sub-capabilities and overlap count, in the prototype's display order.
2. Where commercial membership must differ from the catalogue derivation, the owner records an include or exclude exception with a rationale.
3. Items that reach no offering are classified as NO_CURRENT_OFFERING or NOT_COMMERCIALLY_PACKAGED.
4. The effective offering view feeds the Offering rail.

Reads: derived offerings. Writes: exceptions, classifications, audit events.

![F12 Offering review](../flows/F12_offering_review.png)

```mermaid
flowchart TD
  A[Offering Mapping Review] --> B[Derived offerings with evidence] --> E{Commercial deviation?}
  E -- yes --> F[Include or exclude exception] --> G[Classify items with no offering]
  E -- no --> G
  G --> H[Effective view feeds the Offering rail]
```

## 15. F13 Catalogue release synchronisation

Actors: Administrator (or the scheduler). Screens: Reference Synchronisation.

1. The job reads the four Pillar files from the sources bucket.
2. It stages and validates them: identifiers well formed, parents present, every effective-status cell holding a value, and the four copies of the offering tab compared for drift.
3. It produces the impact report: added, removed and renamed L2, L3 and L4 entries and alias changes.
4. If validation fails, the run is marked failed, an alert is raised and nothing is applied.
5. Otherwise the new release is applied in one transaction. Derived views recompute themselves.
6. Bridge rows whose L4 row or L3 no longer exists are marked stale for review; nothing is deleted.
7. Estimates are untouched: lines keep their snapshots and each revision records the release in force.

Reads: source files. Writes: release, reference tables, sync run, stale statuses.

![F13 Catalogue release synchronisation](../flows/F13_sync.png)

```mermaid
flowchart TD
  A[Sync run] --> B[Read Pillar files] --> C[Stage and validate] --> D[Impact report]
  D --> E{Validation passed?}
  E -- no --> X[FAILED, alert, nothing applied]
  E -- yes --> F[(New release in one transaction)] --> G[Stale bridge rows flagged] --> H[Estimates untouched]
```

## 16. F14 Data quality remediation

Actors: GSIM Steward. Screens: Data Quality.

1. The screen lists the 13 blank Estimating Factors (reported, never filled), Platforms and Groups without a bridge, items without capability or offering and without a classification, pending reviews, stale rows and failed synchronisations.
2. Issues that require business content go to the responsible owner: the GSIM Steward for Scope Item fields, the Capability Catalogue Owner for catalogue content, the Productised Offering Owner for classifications and exceptions.
3. Issues that require a decision go to the corresponding review queue.

Reads: all data-quality views. Writes: none.

![F14 Data quality remediation](../flows/F14_data_quality.png)

```mermaid
flowchart TD
  A[Data Quality] --> B[Blank factors reported] --> C[Unbridged Platforms and Groups; items without linkage] --> D[Pending reviews, stale rows, failed syncs]
  D --> E{Business content missing?}
  E -- yes --> F[Routed to the owner]
  E -- no --> G[Routed to a reviewer queue]
```

## 17. Cross-flow rules

| Rule | Where enforced |
|---|---|
| Only APPROVED bridge rows feed the Capability and Offering rails | Derived views (F03, F04, F11) |
| An item's L3 justification is always bridged to its own Platform | Group-to-L4 trigger (F11) |
| An item's feature rows are always within its Group's bridge | Item feature link trigger (F11) |
| An hours override requires a reason | Estimate line check (F05) |
| A saved revision is never edited; a change creates a new revision | Revision status (F07) |
| Lines are read from snapshots, never from the GSIM | Estimate line snapshot columns (F05, F07) |
| A new item inherits its Group's linkage on publication | Publication function (F10) |
| Blanks are reported, never filled | Data-quality views (F14) |
| A release is applied whole or not at all; stale rows are flagged, not deleted | Synchronisation transaction (F13) |
