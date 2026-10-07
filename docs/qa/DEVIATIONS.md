# Deviations register — the offering layer and the mapping contract

A deviation is any point where what the repository does differs from what an
approved plan section, the mapping contract package, or an earlier release
said. This file is the one place they live. A deviation is never only a line
in a commit message or a BUILD_LOG paragraph: it has an identifier, a
category, the rule the repository applies instead, the object or test that
enforces that rule, and a status. BUILD_LOG entries cite the identifiers.

## The policy

1. **Classify first.** Every deviation falls under one of the five categories
   below. A deviation that fits none is a plan change and goes through
   `PLAN.md` for approval before anything is built.
2. **The rule, not the instance.** Each category has a standing rule. A new
   deviation of a known category is recorded as an instance of that rule, and
   the rule's enforcement must cover it (a view, a trigger, a test, a gate).
   If nothing enforces it, it is not resolved.
3. **One named place.** Where a rule needs code, it lives in exactly one
   named object: a database view or function in schema `offering` (migration
   0016), or one helper in `backend/app/offering_link/`. Application code and
   the loader call that object; neither repeats its logic in its own words.
4. **The contract stays verbatim.** Migration 0015 is the package's
   `schema.sql` byte for byte and its data files are loaded untranslated
   (regex dialect aside). A rule the repository needs beyond it is additive
   in 0016. The package's own views are never redefined and are reported as
   they are; a repository view may sit beside one, never replace it.
5. **Nothing silent.** A row the contract's integrity rules cannot hold is
   moved to a history that records who and why; a package test that cannot
   run here is deselected with a printed reason and a named equivalent gate;
   a removed endpoint has a test asserting it is gone.
6. **Feedback goes back.** A deviation caused by the package (a wording, a
   count, a constraint it lacks) is also an item in the feedback list at the
   end of this file, so the next package version can close it.
7. **Statuses.** `standing` — the rule is permanent and enforced;
   `transitional` — kept for compatibility with a named sunset;
   `superseded` — a later release or package version removed the need;
   `feedback` — the repository works around it and the package owner is told.

## The categories and their standing rules

| Category | Standing rule | Enforced by |
|---|---|---|
| **A. Contract vs governance** — the package's rows or views and the repository's review workflow pull apart | 0015 untouched. The repository adds, in 0016, the one named object that reconciles them, and every write path and the loader use that object. The package's view keeps reporting as written. | `offering.v_integrity_violations`; `offering.scope_item_link_history` + `trg_link_history`; `integrity.assert_clean` / `integrity.actor` on every write endpoint; `test_offering_link_rules.py`, `test_offering_governance.py` |
| **B. Package tooling vs this environment** — a package test or tool cannot run as shipped | Never skipped quietly. The gate detects the condition, prints why, and names the repository gate that proves the same acceptance criterion against what the repository actually ships. The AC → gate crosswalk is kept in `qa/offering_map/README.md`. | `qa/offering_map/contract_gate.py` (`_pgserver_has`); `qa/offering_map/isolation_gate.py`; the crosswalk |
| **C. Refusal order and wording** — the database refuses a bad write by one rule before another, or in different words than expected | The database decides and the order is whatever the DDL gives; the API maps every refusal to a named code (`errors.py`), and the probes assert both the first refusal and the underlying constraint on a path that reaches it. | `backend/app/errors.py` (`CONSTRAINT_RULES`, `MESSAGE_RULES`); `qa/offering_map/relationship_gate.py`; `test_offering_link_rules.py` |
| **D. Presentation of the model** — how the three fields are named and printed | The data carries three separate fields always (`offering_id`, `data_product_offering_id`, `capability_id`); the label prints offering · data product · capability and omits a capability whose name is the offering's; the backend and the frontend share one label table kept in step by test. Payload aliases are transitional with a named sunset. | `labels.py` / `common.tsx`; `test_offering_labels.py`; the register rows below |
| **E. Repository tooling for a gate** — a script needs a switch the repository did not have | Additive flags only; a flag never changes what a tool records or enforces, and the change is one commit with the gate that needed it. | `db/migrate.py --through`; BUILD_LOG |

## The register

Identifiers are `D-<minor version>.<n>`. v1.28.0 is 28; v1.29.0 is 29 (D-29.9 was added by the traceability audit, PLAN.md §35, before v1.29.0 was released; D-29.10 and D-29.11 after it, PLAN.md §36 and §37, shipped as v1.30.0; D-29.12 is PLAN.md §38, v1.31.0).

| Id | Category | What differed | Rule applied | Enforced by | Status |
|---|---|---|---|---|---|
| D-28.1 | A | PLAN §32 had the seed write 12 SERVICE_ACTIVITY proposals; `validation.sql` pins 27 | Proposals on request only | `--propose-service-classifications`, the alignment endpoint | **superseded** by v5.5 (Decision 1 reversed: the capability side is never written from the offering layer; D-29.7) |
| D-28.2 | C | A FINAL row cannot keep `ruling_id` (0015/S42 CHECK) | The ruling that decided a row is on `sme_check` and in the audit ledger | `scope_item_mapping_check2`; `OFFERING_LINK_RULED` audit rows; `test_offering_governance.py` | standing |
| D-28.3 | A | R4 SWAP on Agentforce and MuleSoft rows: the alternative is in the stack but not an allowed primary | SWAP changes only the rows the guard allows and names the rest (`kept_by_guard`); both links stay | `offering.platform_allowed`; `apply_ruling`; `test_ac_m05_r4_swap_…` | standing; also **feedback** F-3 |
| D-28.4 | A | The link table needed a `rationale` | One nullable column, additive | 0016 (`scope_item_link.rationale`) | standing |
| D-29.1 | A | v5.5's one link table with `v_relationship_violations` leaves no place for a REJECTED link of the wrong kind (a DELIVERS row on an item that became ENABLING) | Such a row is removed by trigger to `offering.scope_item_link_history` with who and why, never from a screen and never silently; a link of a kind that still fits is kept and decided on its own | `trg_sync_primary_link`, `trg_link_history`; `integrity.actor` on every write endpoint; `test_the_primary_link_follows_the_decision_…`; `test_the_secondary_links_follow_a_decision_that_changes_kind` | standing |
| D-29.2 | A | `v_relationship_violations` counts a PUBLISHED item with no decision; publication may leave one when the linker cannot place it | The gate every save and the loader check is `offering.v_integrity_violations`: the package's two views with that one row kind set aside. The package's view is untouched and reported as written; the row kind is the reviewer's worklist (`v_dq_items_without_decision`), listed on Data Quality and counted on the Overview | 0016 `v_integrity_violations`; `integrity.assert_clean`; the loader's gate; `relationship_gate.py`; `test_offering_link_seed.py` | standing; also **feedback** F-6 |
| D-29.3 | B | The package's `test_14` (its isolation check on an embedded PostgreSQL) cannot apply migration 0017: `pgserver` ships without `pg_trgm` and `unaccent` | Deselected only when the embedded server lacks the extension, with a printed note; the same acceptance criterion (AC-54) is proved on the real cluster against what the repository ships | `contract_gate.py` `_pgserver_has`; `isolation_gate.py` (0 changed / 0 added / 0 removed, no exception list) | standing; also **feedback** F-7 |
| D-29.4 | C | A decision naming a data product as its offering is refused by the validator ("not allowed for platform") before the R1 foreign key | Both are probed: the first refusal on a decision, the FK on a link and on a practice-label item | `relationship_gate.py` (R1 probes); `test_r2_a_data_product_belongs_to_data_modernization_only`; `errors.py` `OFFERING_NOT_PRODUCTISED` | standing |
| D-29.5 | D | A Data Modernization decision's capability is named "Data Modernization" | The label prints offering · data product, and the capability only when its name differs from the offering's; the three fields stay separate in every payload and on the review drawer | `labels._target_words` / `common.tsx targetWords`; `test_offering_labels.py` | standing |
| D-29.6 | E | The isolation gate needs the repository at 0001–0014 before the offering layer | `migrate.py --through NNNN` (apply up to a prefix); the ledger rules are unchanged | `db/migrate.py`; `isolation_gate.py` | standing |
| D-29.7 | A | v1.28.0's alignment endpoints wrote the capability side from the offering layer; v5.5 forbids it | Removed, not deprecated; the read-only disagreement view replaces them; tests assert the endpoints are gone and the capability side keeps its 27 rows throughout | `GET /offering-review/disagreement`; `test_ac_n09_…`; AC-044 (e2e) | standing |
| D-29.9 | A | The catalogue's own derivation (`mapping.v_scope_item_offering`, an L2-overlap view whose `is_primary` is an alphabetical tie-break among equals) and the contract's reviewed decision disagree on about two fifths of the productised items in the approved state, and the catalogue carries five productised offerings the contract does not (so no item can be decided to them, and gap cluster GC-INT names one of them) | The reviewed decision is the Scope Item's link; the catalogue derivation is evidence beside it and is never written from the offering layer; the comparison lives in one view with a verdict per item, the data-quality view is that view's differing rows, and the gap register says for every gap whether the catalogue reaches its items (outside the catalogue, inside an uncontracted catalogue offering, or contested) so a gap claim is defendable or visibly not | 0016 `offering.v_rail_agreement`, `v_gap_register`, `v_catalogue_offering_coverage`; `v_dq_contradicts_catalogue` (re-based on the agreement view); `qa/offering_map/traceability_audit.py`; `test_offering_traceability.py` | standing; also **feedback** F-9, F-10 |
| D-29.10 | A | A delivery service was recorded twice, once per rail (`SERVICE_ACTIVITY` on the capability side, `status = 'DELIVERY_SERVICE'` on the offering side), and the two disagreed on 16 items on Development; the catalogue card printed the capability side's word as "DELIVERY / SERVICE" even where the offering side kept the item productised, so an item with no productised offering appeared under a productised offering | A delivery service is ONE kind of Scope Item: zero capabilities and zero offerings, on both rails. Each rail records it on its own screen and is never written from the other; the disagreement view is the finding, the console names it, the card says DELIVERY_SERVICE only when both rails agree and names the side that disagrees otherwise; the reviewer's own offering decision is reachable through the connector so both sides can be decided from one place | `offering.v_delivery_service_disagreement`; `scope_items.py` `LINKAGE_STATUS_SET` / `DELIVERY_SERVICE_AGREEMENT`; the console attention row; connector tool `replace_offering_decision`; `test_delivery_service_kind.py` | standing; also **feedback** F-11 |
| D-29.11 | A | The repository had treated the two rails as peers to compare (D-29.9: AGREES / DIFFERS / CATALOGUE_SILENT, and a gap graded against the catalogue as outside / in an uncontracted offering / contested); the product owner ruled the direction: the offering mapping (the reviewed contract decision) is the mapping of record, the Capability Catalogue's bridges used the old naming and are to be aligned to it later, and a gap is an IP signal, never a quoting discrepancy | The decision is the link that traces what is built to what is sold; the catalogue's own derivation is printed per item only as whether it has aligned yet (ALIGNED, CATALOGUE_TO_ALIGN, CATALOGUE_UNMAPPED) and the two to-align verdicts are the catalogue steward's worklist, never a doubt about the decision; a GAP carries no sub-verdict; nothing is written from one rail to the other and no bridge was moved by code (the catalogue's customer-need side is the owner's later change). D-29.9's verdict vocabulary is superseded; its objects stay | 0019 `offering.v_rail_agreement` (verdict CASE), `v_dq_catalogue_to_align` (replacing `v_dq_contradicts_catalogue`), `v_gap_register` (no grading columns), `v_overview.offering_catalogue_to_align`; `test_offering_traceability.py`; `traceability_audit.py` G6/G9; `isolation_gate.py` step 6 | standing; supersedes D-29.9's vocabulary |
| D-29.12 | A | The owner asked for the catalogue to be aligned to the productised offerings and the accuracy evaluated per Scope Item; the catalogue's derivation reached the offering of record for 109 of 257 productised items, and the matrix lists what the item addresses for only 83 of them | The offering reach is aligned through the schema of record's own lever — an APPROVED INCLUDE row in `mapping.scope_item_offering_exception` per unreached offering of record, written by the alignment endpoint under the reviewer's name with the offering of record as the rationale, retired when the link is no longer of record; the sub-capability accuracy is measured per item and per offering and never changed (no bridge, classification or matrix row moves). Not a deviation from the mapping contract: nothing in schema `offering` changes; recorded so the direction and the lever are on file | 0020 `offering.v_scope_item_alignment`, `v_alignment_summary`, `v_dq_alignment_unsupported`; `backend/app/offering_link/alignment.py`; `qa/offering_map/alignment_report.py` A1–A4; `test_catalogue_alignment.py` | standing |
| D-29.13 | A | The catalogue's offering matrix (`offref.offering_l2_link`, a verbatim projection of the workbook the loader never amends) listed 13 offerings against the 8 productised ones, missed 66 (offering, sub-capability) pairs the offering mapping of record delivers, and its derivation's `is_primary` was an alphabetical tie-break among the 13 — so the catalogue named the offering of record first for 26.5 % of productised items | The reference tables stay verbatim; the owner's amendments are governed rows beside them (`mapping.offering_matrix_amendment`, from a checksummed source, APPROVED rows carrying the owner's review of 2026-10-07, single-item rows PROPOSED), the effective matrix is a view over the crosswalked eight (catalogue rows ∪ approved ADD − approved REMOVE), the derivation ranks tech-stack-first then specificity-weighted among those eight, and a tie at the top is reported as MULTIPLE_CANDIDATES rather than broken. Nothing in schema `offering` changes and estimate lines keep following the mapping of record (§43) | 0024 `mapping.offering_matrix_amendment`, `v_offering_matrix`, `v_offering_matrix_amendments_pending`, `v_scope_item_offering_derived`; `seed/load_matrix_amendments.py`; `qa/offering_map/catalogue_offering_analysis.py` §0; `test_offering_matrix.py` | standing |
| D-29.8 | D | The API payload key for the offering stayed `gtm_offering_id` (beside the canonical `offering_id`) so the screens, the e2e suite and connector callers did not have to move in the same release | Transitional alias emitted beside the canonical key by every endpoint that carries it; the data-product fields are new keys | `offering_review.py` `DECISION_COLUMNS`, `LINK_COLUMNS`; `resolver.RESOLUTION_COLUMNS` | **transitional** — sunset: the release after every frontend and connector read of `gtm_offering_id` is moved to `offering_id` (target v1.30.0); removing the alias then is a one-line change per SQL block |

## Feedback to the mapping-contract owner (package MAP-2026-10-06-v5.5)

Reported, none changed here; each is a line the next package version can close.

| # | Where | What |
|---|---|---|
| F-1 | `ACCEPTANCE_CRITERIA.md` AC-08 | says routing reproduces 261 of 261; AC-39 and the data say 257/257 |
| F-2 | `ACCEPTANCE_CRITERIA.md` AC-50 | names `v_scope_item_trace`; the schema's view is `v_scope_item_offering_trace` (and `mapping.v_scope_item_trace` is the catalogue's) |
| F-3 | `validate.py` ALLOWED vs rule R12a; R4 SWAP on Agentforce/MuleSoft | the map has no FSC → SPOG while R12a routes there; the alternative is not an allowed primary on those Platforms (D-28.3) |
| F-4 | `schema.sql` `routing_rule.offering_id REFERENCES offering` | a plain FK: R1 is not enforced on routing rules; 0016 adds the composite FK |
| F-5 | `schema.sql` `companion_rule.primary_target` / `companion_target` | unchecked text; 0016 adds the target trigger |
| F-6 | `schema.sql` `v_relationship_violations` | counts a published item with no decision as a violation; in a live database that row is the reviewer's worklist after a publication the linker could not place (D-29.2) |
| F-7 | `tests/test_14_repo_isolation.py`, `tools/repo_isolation_check.py` | cannot run against a repository whose migrations install `pg_trgm`/`unaccent` on `pgserver`'s embedded PostgreSQL (D-29.3) |
| F-8 | the note says 82 tests | 82 collect here with `pgserver` installed and `ESTIMATOR_REPO` set; 80 without |
| F-9 | `gap_clusters.csv` GC-INT "API & Integration Platform (Integration Factory)" | is, by exact name, the capability catalogue's productised offering OFF-API-INTEG (Active, marketing positioning): a gap cluster for an offering the catalogue already lists; the contract should either carry the offering or retire the cluster (D-29.9) |
| F-11 | `final_mapping.csv`, ruling R3-GTM-SOLD-SERVICE | the "delivery service test" exception ("kept productised only where the GTM doc names the activity as a capability") makes four workshop, readout, readiness and recommendation items productised (SI-AGF-010, SI-AGF-011, SI-AGF-014, SI-CHM-003) while the capability catalogue classifies them as service activities; the repository treats a delivery service as one kind across both rails (D-29.10), so these four are either delivery services on both or capabilities on both — the owner decides, item by item |
| F-10 | `offerings.csv` / `offering_catalogue_crosswalk.csv` | the contract carries 8 of the catalogue's 13 productised offerings; OFF-API-INTEG, OFF-FRAUD-COMP, OFF-LOYALTY, OFF-MMS and OFF-PMI have no contract offering, so no Scope Item can be decided to them while the catalogue's matrix reaches 116 / 80 / 46 / 45 / 153 items for them and is the first pick for 67 / 7 / 0 / 1 / 10 (approved state). The repository reports this in `offering.v_catalogue_offering_coverage`; whether to contract them is the package owner's call (D-29.9) |

## Adding a deviation

1. Pick the category; if none fits, stop and take it to `PLAN.md`.
2. Add a row with the next `D-<minor>.<n>`; name the rule as the category's
   standing rule says and the object or test that enforces it.
3. If the package caused it, add an `F-` row.
4. Cite the identifier in the BUILD_LOG entry; do not restate the rule there.
