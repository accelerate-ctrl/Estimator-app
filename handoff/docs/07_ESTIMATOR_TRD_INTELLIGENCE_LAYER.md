# Estimator Technical Requirements Document: Estimate Storage and Intelligence Layer

## 1. Purpose

This document states the technical requirements for storing estimates in the Zennify Estimator so that, over time, they form a dataset from which an intelligence layer can learn estimation patterns and detect when Scope Item patterns change. Estimates are owned per user, but every estimate is stored in one collective store; the collective store is the source of the dataset. This document complements the Estimator Technical Requirements Document (document 4) and the Estimator Backend Schema (document 1), and its storage design has been added to the schema of record and verified. Requirement identifiers use the prefix TRD-INT.

Version 1 delivers the storage, the history, the dataset snapshots, the usage statistics and the pattern-change detection. Model training and in-application suggestions are the intelligence layer proper and are delivered as version 2 of this capability; version 1 makes them possible by ensuring that every saved line is a complete, self-describing training record from the first day.

## 2. Principles

1. One collective store, per-user ownership. Every estimate carries its owner; nothing is stored anywhere else. Users see their own estimates; the dataset sees all of them, with the owner replaced by a stable pseudonym.
2. A line is a training record. Because every estimate line carries its 13-field GSIM snapshot, the tier chosen, the quantity, any override and its reason, the deal settings and the frozen capability and offering attribution, no reconstruction is needed later. The dataset is the estimate data itself, not a second copy of it.
3. History, not just state. Every change to an estimate is written to an append-only event log so that the dataset knows not only what was finally chosen but how estimators arrived there.
4. The intelligence layer suggests; people decide. Suggestions are shown in the estimate workspace and every acceptance, modification or rejection is recorded as a label. Nothing in the intelligence layer writes to the GSIM or changes an estimate on its own.
5. Patterns are tied to versions. Every training row records the GSIM snapshot, the catalogue release and the calculation rule in force, so a change in Scope Item patterns can be separated from a change in estimator behaviour.
6. Privacy by construction. Dataset snapshots and training views never contain user identities or client names; they contain pseudonyms and flags.

## 3. What the dataset is made of

| Source | Content | Why it matters for learning |
|---|---|---|
| Estimate lines (estimate schema) | Scope Item identifier, the 13 snapshot fields, tier chosen, quantity, adjusted hours, reason present, resolved hours, line kind (GSIM or custom) | The core observation: for this item, in this deal, this is what an estimator chose |
| Revision settings | Overall complexity, overall size, risk level, new-logo flag, delivery location, catalogue release, rule version | The deal context that conditions the choice |
| Attribution snapshots | The L2 sub-capabilities and offerings the line carried when it was added | Lets patterns be learned at capability and offering level, not only per item |
| Revision membership | Which items appear together in a revision, and how many lines the revision has | Co-scoping patterns and estimate composition |
| Estimate events (insight schema) | Ordered changes: added, tier changed, quantity changed, overridden, removed, settings changed, calculated, submitted, approved | The path taken, including hesitations and corrections |
| Estimate outcome (insight schema, reserved) | Won, lost, withdrawn; delivered hours when known | Labels for supervised learning once outcomes are recorded |
| GSIM and catalogue versions | Source snapshot identifier and release identifier | Explains pattern changes caused by master or catalogue changes |

## 4. Storage requirements

| ID | Requirement |
|---|---|
| TRD-INT-001 | Every estimate carries its owner; all estimates of all users are stored in the same database and the same tables. No per-user database, schema or file. |
| TRD-INT-002 | Every estimate line stores its 13-field GSIM snapshot, selected tier, quantity, adjusted hours, adjustment reason, resolved hours and frozen attribution, as defined in document 1 section 10.2. |
| TRD-INT-003 | Every revision stores the deal settings, the catalogue release, the GSIM source snapshot in force and the calculation rule version. |
| TRD-INT-004 | An append-only event table records every estimate change with actor, time, estimate, revision, line, event type, the Scope Item identifier where applicable, and the before and after values of the changed fields only. Application roles may insert but never update or delete events. |
| TRD-INT-005 | An estimate outcome table is reserved for the Estimate Approver to record won, lost or withdrawn and, when available, delivered hours. Outcomes are optional in version 1 and never inferred. |
| TRD-INT-006 | Superseded revisions and their lines are retained indefinitely; archiving an estimate hides it from My Estimates but never deletes its data. |
| TRD-INT-007 | Retention: estimate data is kept for the life of the application; a deletion request for a user removes the user record and re-pseudonymises their events but does not remove estimate lines, which contain no personal data. |

## 5. Dataset requirements

| ID | Requirement |
|---|---|
| TRD-INT-010 | A training view exposes one row per saved line with: pseudonymised owner (a stable hash), revision status, the 13 snapshot fields, tier, quantity, override flag and reason flag, resolved hours, deal settings, release and rule version, the line's sub-capabilities and offerings, the number of lines in its revision, and the outcome when known. It contains no user identifier and no client name. |
| TRD-INT-011 | Dataset snapshots are versioned, immutable extracts of the training view and the event log taken at a point in time, with row count, checksum, the GSIM snapshot and catalogue release in force, a scope (lines, events or full) and a filter note (for example, approved revisions only). |
| TRD-INT-012 | Snapshots are written to a dedicated Cloud Storage bucket per environment and loaded into BigQuery for analysis; the database keeps only the snapshot register. |
| TRD-INT-013 | Snapshots are pseudonymised by default; producing an identified snapshot requires the Administrator role and is audited. |
| TRD-INT-014 | A snapshot is never taken from Development or Staging data; only Production forms the dataset. |

## 6. Pattern statistics and change detection (version 1)

| ID | Requirement |
|---|---|
| TRD-INT-020 | A nightly job computes, per Scope Item and per window (90 days, 365 days, all time): estimates using it, distinct owners, tier shares, quantity median and 90th percentile, override rate and median override ratio. |
| TRD-INT-021 | The same job computes co-occurrence of Scope Item pairs within revisions with a lift measure. |
| TRD-INT-022 | The job flags hours drift when an item is overridden in the same direction in a majority of its recent uses; flagged items appear in the GSIM Steward's queue as candidates for an hours review. The job never changes GSIM hours. |
| TRD-INT-023 | The job records a pattern change when: GSIM hours change for an item, an item is added or retired, tier shares shift materially between windows, quantity distribution shifts, an override trend emerges, or co-occurrence shifts. Each record carries its evidence and is reviewed or dismissed by the GSIM Steward. |
| TRD-INT-024 | Statistics are computed from the collective store across all users; per-user statistics are never shown to other users. |

## 7. Intelligence layer (version 2 of this capability)

| ID | Requirement |
|---|---|
| TRD-INT-030 | Models are trained offline from a registered dataset snapshot, never from the live database, using Vertex AI or an equivalent managed service; the model version, purpose, source snapshot and evaluation metrics are registered in the model registry. |
| TRD-INT-031 | Supported purposes: suggest the complexity tier for an item in a deal context; suggest a quantity; estimate the risk that the master hours will be overridden; suggest items commonly scoped together; and, when outcomes exist, predict total hours. |
| TRD-INT-032 | Suggestions are shown in the estimate workspace with their confidence and the model version; the user's decision (accepted, modified, rejected, ignored) and the final value are recorded as feedback and become labels in the next snapshot. |
| TRD-INT-033 | A model may be activated only after evaluation against a held-out snapshot and only by an Administrator; one active model per purpose. |
| TRD-INT-034 | Cold start: no suggestion is shown for an item with fewer than a configured minimum of observations (default twenty across at least five owners). |
| TRD-INT-035 | Suggestions never alter a line without user action, never write to the GSIM, and never bypass the override reason rule. |
| TRD-INT-036 | When the GSIM snapshot or catalogue release changes, active models are marked for re-evaluation and the pattern-change queue is populated; suggestions for items with an open pattern change display a notice. |

## 8. Storage design added to the schema of record

| Object | Content |
|---|---|
| insight.estimate_event | Append-only event log (twelve event types), indexed by Scope Item and by estimate over time |
| insight.estimate_outcome | Reserved outcome and delivered hours per estimate |
| insight.dataset_snapshot | Register of versioned, checksummed, pseudonymised snapshots with the GSIM snapshot and release in force |
| insight.scope_item_usage_stats | Per-item, per-window usage statistics with the hours-drift flag |
| insight.scope_item_cooccurrence | Pair co-occurrence within revisions with lift |
| insight.pattern_change | Detected pattern changes with evidence and review status |
| insight.model_version | Model registry with purpose, source snapshot, metrics and active flag |
| insight.suggestion and insight.suggestion_feedback | Suggestions shown and the user's decision, forming labels |
| insight.v_training_line | The training view: one self-describing row per saved line, owner pseudonymised |

Verified on the schema of record: the insight schema has nine tables and the training view; the training view exposes no user identifier or email; the schema has no routine that writes to the GSIM; and a saved line for SI-DC-037 at Moderate complexity and quantity three produced one training row with resolved hours equal to the Level 2 Hours multiplied by three and a 64-character owner hash.

## 9. Pipeline

![Intelligence pipeline: per-user estimates into one collective store, nightly statistics, versioned snapshots, offline training, suggestions and feedback](../flows/F15_intelligence_pipeline.png)

1. Estimators save estimates; each save writes lines with snapshots and appends events. Ownership is per user; storage is collective.
2. Nightly jobs compute usage statistics and co-occurrence, detect pattern changes and populate the GSIM Steward's queue.
3. On a schedule (monthly by default) or on demand, a snapshot job writes a pseudonymised extract to Cloud Storage and BigQuery and registers it.
4. Models are trained offline from a registered snapshot, evaluated and registered; an Administrator activates one per purpose.
5. The workspace shows suggestions; feedback is recorded and flows back into the next snapshot as labels.

## 10. Google Cloud components

| Component | Use |
|---|---|
| Cloud SQL (existing) | The collective store and the insight schema |
| Cloud Run jobs and Cloud Scheduler | Nightly statistics and pattern-change detection; monthly snapshot export |
| Cloud Storage bucket, datasets, per environment | Immutable snapshot files, versioned and checksummed |
| BigQuery dataset, estimator_insight | Analytical copies of snapshots for exploration and training features |
| Vertex AI | Offline training and evaluation; batch or online prediction for suggestions (version 2) |
| Secret Manager and IAM | Service accounts limited to their bucket and dataset; Administrator-only identified exports |

## 11. Security and privacy

| ID | Requirement |
|---|---|
| TRD-INT-040 | The training view and all snapshots replace the owner with a stable hash and omit client names and free-text reasons; only flags (override present, reason present) are exported. |
| TRD-INT-041 | Per-user estimates remain visible only to their owner, approvers and administrators in the application; collective statistics are aggregated and never reveal an individual's estimates. |
| TRD-INT-042 | Snapshot export and model activation are audited with actor and time. |
| TRD-INT-043 | Only Production forms the dataset; non-production data is never exported to the datasets bucket. |

## 12. Testing

| ID | Requirement |
|---|---|
| TRD-INT-050 | Saving a line produces exactly one training row whose resolved hours equal the line rule and whose owner is pseudonymised. |
| TRD-INT-051 | Every estimate change produces an event; events cannot be updated or deleted by the application role. |
| TRD-INT-052 | A snapshot's row count and checksum match its file; a re-run on the same data produces the same checksum. |
| TRD-INT-053 | A GSIM hours change for an item produces a pattern-change record referencing the item. |
| TRD-INT-054 | A suggestion below the cold-start threshold is not shown; a shown suggestion always yields a feedback row on decision. |

## 13. Dependencies and phasing

Version 1 (with the foundation): storage, events, training view, snapshot register, nightly statistics, pattern-change queue. Version 2: outcome recording by approvers, snapshot export to BigQuery, first models (tier and override risk), suggestions in the workspace, feedback loop. Later: quantity and co-scope models, total-hours prediction once delivered hours accumulate. The dataset grows from the first saved estimate; no historical estimates are fabricated to seed it.
