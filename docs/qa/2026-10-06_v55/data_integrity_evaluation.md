# Data-integrity evaluation: MAP-2026-10-06-v5.5 against the existing schema

**Date:** 2026-10-06 · **Method:** on the real PostgreSQL 16 cluster, a database built from migrations
0001–0014 and `seed/load_backend.py` (387 Scope Items, the catalogue, 27 `SERVICE_ACTIVITY`
classifications); every object outside schema `offering` snapshotted (column definitions,
constraints, row count and row hash; view, index, function and trigger definitions); the
package's `schema.sql` applied and its fourteen data files loaded; snapshot again and diffed;
then the package's relationship probes, the two FK-only probes with the tech-stack trigger
disabled, and cross-schema checks of the v5.5 data against the existing rows. Script:
`qa/offering_map/isolation_gate.py` (built from this evaluation's `eval_v55.py`).

## 1. Isolation from the existing schema

| Check | Result |
|---|---|
| Objects outside `offering` before / after | 237 / 237 compared: **0 changed, 0 removed**. One "added" entry is the new trigger `offering.scope_item_link.link_inside_tech_stack`, which my second snapshot rendered without its schema prefix because `search_path` had been set to `offering`; the product owner's tool never sets it and reports 0. Not a change outside `offering`. |
| Capability side | `mapping.scope_item_classification` holds 27 `SERVICE_ACTIVITY` rows before and after; the catalogue derivation `mapping.v_scope_item_offering` is untouched |
| What the offering layer reads | `gsim.scope_item (si_id)` and `gsim.platform (platform_name)` by FK; `gsim.scope_item.platform_name` and `lifecycle_status` in the trigger and views; `mapping.scope_item_classification` read-only in the disagreement view |

## 2. Integrity of the loaded data

| Check | Result |
|---|---|
| Rows loaded | offerings 29 (8 + 21), capabilities 50, catalogue crosswalk 8, draft crosswalk 21, clusters 6, registry 21, stack 51, aliases 13, service types 8, decisions 387, links 483, routing rules 20, service rules 11, companion rules 10 |
| `v_mapping_link_mismatch` / `v_relationship_violations` | 0 / 0 |
| `v_not_estimable` | 23 = 13 data-product offerings + 10 capabilities |
| Derived tech stack | 31 pairs, equal to `offering_tech_stack.csv` |
| Trace SI-DC-027 | Data Modernization › Data Platform Foundation and Setup · Data Modernization · OFF-DATA-MOD |
| Trace SI-DC-050 | (OFF-DMOD, OFF-DMOD-D06, OFF-DMOD.C01) then (OFF-PCE, —, OFF-PCE.C01) |
| Data Modernization roll-up | equals the union of its 21 data products' DELIVERS links |
| Delivery-service disagreement | 12 offering-side only; 4 capability-side only (all four PROPOSED on the capability side) |

## 3. Cross-schema references against the existing rows

| Check | Result |
|---|---|
| Every link's `si_id` exists in `gsim.scope_item` | yes (483/483) |
| One decision per published item | 387 decisions, 387 published items |
| Every alias names a GSIM Platform | yes; the two GSIM Platforms without an alias are the practice labels Change Management and Data Migration, exempt by design |
| Catalogue crosswalk ids exist in the current release's `offref.productised_offering` | all 8 (OFF-DMOD → OFF-DATA-MOD, OFF-SPOG → OFF-SF-OPT, …) |
| Deleting a Scope Item that has offering rows | blocked by FK (the schema of record's own `scope_item_feature_link` FK fires first; `offering.*` FKs have no `ON DELETE`, the same convention as every `gsim.scope_item` FK in the schema of record). The permanent-delete path must delete the item's `offering` rows explicitly, as it already does for `mapping.*` rows |
| Retiring a Scope Item (`lifecycle_status = RETIRED`) | the v5.5 views (`v_scope_item_offering_trace`, `v_offering_membership`) still list it: they do not filter lifecycle. The application's reads must join `gsim.scope_item` and filter `PUBLISHED`, as the v1.25–1.28 views did |

## 4. Relationship probes on real PostgreSQL

- 23 of 23 probes rejected (19 row-level, the tech-stack trigger, 3 cross-table via `v_relationship_violations`).
- With the trigger disabled, the composite FKs alone reject a data product used as an offering (`scope_item_link_offering_id_offering_level_fkey`) and a data product under the wrong parent (`scope_item_link_check`).
- A decision for an unknown Scope Item is rejected by `scope_item_mapping_si_id_fkey`.
- The package's own `tests/test_13_postgres.py` passes here with `pgserver` installed.

Two relationships the DDL does **not** enforce (reported in PLAN.md §33.9; the loader validates them):

- `routing_rule.offering_id` is a plain FK to `offering`: a routing rule naming a data-product offering is accepted (R1 is not applied to rules).
- `companion_rule.primary_target` / `companion_target` are unchecked text: a target that does not exist is accepted.

## 5. Conventions, compared with the schema of record

| Convention | Schema of record (0001) | v5.5 `offering` | Note |
|---|---|---|---|
| Identifiers | text natural keys (`SI-DC-037`, `OFF-DATA-MOD`) | text natural keys (`OFF-DMOD`, `OFF-DMOD-D20`, `OFF-DMOD.C01`) | a data product (`-D20`) and a capability (`.C01`) differ by one character of punctuation; IDs keep them apart, names do not ("Campaign Performance Analytics" is PCE.C05 and DMOD-D08) |
| FKs to `gsim.scope_item` | no `ON DELETE` | no `ON DELETE` | same; deletes are explicit |
| Review state | enums `mapping.mapping_status`, `mapping.mapping_origin` | none in v5.5; 0016 adds text columns with CHECKs inside `offering` | isolation forbids touching the `mapping` enums; the vocabulary is the same words |
| Shape rules | CHECK constraints per status | CHECK constraints per status plus composite FKs with level columns | stronger than 0016's: the kind and parent of the referenced row are checked, not only its existence |
| Derived, never stored | views (`v_scope_item_offering`, `v_scope_item_trace`) | views (`offering_tech_stack`, `v_not_estimable`, `v_scope_item_offering_trace`, `v_offering_membership`) | same discipline |
| Auditing | `audit.audit_event` | none in v5.5; the application writes the ledger at runtime | unchanged; a runtime write, not a load-time object change |
| Primary link | n/a (0016 kept it on the decision row) | a row in `scope_item_link` with `is_primary`, required to match the decision | kept in step by a trigger in 0016 (PLAN.md §33.3) |

## 6. Verdict

The v5.5 model is internally consistent, loads clean on the real cluster, enforces its four
relationship rules in DDL, and changes nothing outside `offering`. Four things the build must
carry because the package does not: lifecycle filtering in every read, explicit deletion of
`offering` rows in the permanent-delete path, loader-side validation of routing-rule offerings
and companion targets, and the governance columns and primary-link trigger of migration 0016.
