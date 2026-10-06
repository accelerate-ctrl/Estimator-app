# Scope Item -> Productised Offering Mapping: Acceptance Criteria

Version: MAP-2026-10-06-v5.5 (offering layer isolated in schema "offering"; Data Modernization houses data-product offerings under one Data Modernization capability) · Reference data in `data/` · Every criterion is enforced by a test in `tests/`.
Definition of done: `pytest` (fast) and `pytest -m slow` (accuracy gates) both pass with **zero failures** and no test edited or skipped.

## Reference data (tests/test_01_reference_data.py)
| ID | Given / When / Then |
|---|---|
| AC-01 | The library loads -> exactly 387 scope items; 29 offerings = 8 productised offerings with GTM names + 21 data-product offerings housed by Data Modernization; 50 capabilities = 49 GTM capabilities of the seven other offerings + OFF-DMOD.C01 "Data Modernization"; 6 gap clusters. |
| AC-02 | IDs follow `SI-{PLAT}-{nnn}`, `OFF-{CODE}`, `OFF-{CODE}.C{nn}` / `.D{nn}`; SI_ID and (platform, group, template) are unique. |
| AC-03 | Every scope item has exactly one mapping row with status PRODUCTISED, ENABLING, GAP or DELIVERY_SERVICE. |
| AC-04 | PRODUCTISED has a productised offering and a capability of that offering; a Data Modernization item also has exactly one data-product offering (and only Data Modernization items do); GAP has a gap cluster and no offering; ENABLING has neither; DELIVERY_SERVICE has a valid service type, no offering, no capability, no gap and no links. |
| AC-05 | A mapped capability belongs to the mapped offering; a mapped data-product offering sits under the mapped offering (Data Modernization). |
| AC-06 | The primary DELIVERS link equals the mapping row; non-productised items have no DELIVERS links; low-confidence productised rows <= 5. |

## Offering routing (tests/test_02_routing_rules.py)
| ID | Given / When / Then |
|---|---|
| AC-07 | Rules have unique IDs and priorities, valid offerings and compilable patterns. |
| AC-08 | Routing every productised scope item reproduces its mapped offering for **261 of 261** items. |
| AC-09 | Platform guard: a productised item is routed only to an offering allowed for its platform. **No Data Cloud item may route to FSCP, CCM, DAO or DLP.** |
| AC-10 | Routing is deterministic; an unknown platform returns NO_RULE. |

## Linking a new scope item (tests/test_03_new_items.py)
| ID | Given / When / Then |
|---|---|
| AC-11 | 35 new items (not in GSIM, 7 of them delivery services) -> each gets its expected status and, if productised, its expected offering. |
| AC-12 | A forbidden offering is never returned for any of the 35 items. |
| AC-13 | A platform not in the library -> action REVIEW, no offering. |
| AC-14 | Same input twice -> identical output. |
| AC-15 | Output always carries status, offering_id, capability_id, gap_cluster_id, rule_id, confidence (0-1), action, reason; capability sits inside the offering; GAP has no offering. |

Actions: confidence >= 0.75 `AUTO_LINK`; 0.60-0.75 `AUTO_OFFERING_CONFIRM_CAPABILITY` (offering saved, SME confirms capability); < 0.60 `REVIEW` (suggestion pre-filled). The offering always comes from the routing rule, never from the model.

## Estimate-line resolution (tests/test_04_resolver.py)
| ID | Given / When / Then |
|---|---|
| AC-16 | A line whose item delivers a capability of a header offering -> HEADER_MATCH with that offering's capability. |
| AC-16b | A shared-foundation item (e.g. FSC financial accounts) whose primary offering is not on the header but which enables a header offering -> HEADER_ENABLING on that offering, no capability. |
| AC-17 | Otherwise -> OFF_HEADER_CAPABILITY with the item's primary capability (cross-offering signal). |
| AC-18 | Delivery-service item -> DELIVERY_SERVICE on the lead offering with no capability; gap item -> NOT_PRODUCTISED with its cluster; enabling item -> ENABLING on the lead offering; no SI_ID -> NEW_ROW. |
| AC-18b | The lead offering is optional. With none, header matching is skipped, productised lines take their primary offering, and enabling and delivery-service lines go to UNALLOCATED so hours still sum to the total. |
| AC-19 | A consultant override requires a reason. |

## Accuracy gates (tests/test_05_holdout_accuracy.py, `pytest -m slow`)
Each of the 387 items is hidden and linked as if new, twice: (a) its group still exists, (b) its whole group removed.
| ID | Gate | Measured 2026-10-05 |
|---|---|---|
| AC-20 | Auto-saved links with the wrong offering = **0** in both runs | 0 / 0 |
| AC-21 | Auto-saved status + offering precision >= 97% (a) and >= 95% (b) | 98.3% / 100% |
| AC-22 | Full AUTO_LINK precision (status, offering, acceptable capability) >= 95% and >= 35% of items auto-saved in (a) | 96.6% exact, passes |

## Validator (tests/test_06_validator_mutation.py)
| ID | Given / When / Then |
|---|---|
| AC-23 | Every reference mapping row passes `validate_mapping`. |
| AC-24 | Saving a Data Cloud item as FSCP is rejected; an offering that disagrees with its routing rule is rejected unless an override reason is recorded; a capability from another offering is rejected. |

## Delivery services (tests/test_07_service_rules.py)
A delivery service is engagement work that leaves no configured or built component in the client platform: discovery and design, training, testing, deployment, migration, change management, advisory, hand-off. It has no offering and is not an IP gap.
| ID | Given / When / Then |
|---|---|
| AC-25 | `service_rules.csv` flags exactly the 35 reference delivery services with the right service type, and none of the other 352 items. |
| AC-26 | Activities the GTM doc sells as capabilities stay productised: AI discovery workshops and executive readout, Agentforce readiness (AGW), platform governance/CoE (SPOG-06), release management (SPOG-04). |
| AC-27 | Any new item matching a service rule (e.g. UAT support, design workshop, training, migration assessment, hypercare, runbook) returns DELIVERY_SERVICE with no offering or capability. |

## Link platform guard (tests/test_08_link_platform_guard.py)
| ID | Given / When / Then |
|---|---|
| AC-28 | Every link - primary or secondary, DELIVERS or ENABLES - sits inside its offering's GTM tech stack (Change Management and Data Migration are practice labels and exempt). |

## Database (schema.sql)
| ID | Given / When / Then |
|---|---|
| AC-29 | All seed CSVs load into schema.sql with every CHECK and FK enforced; `v_mapping_link_mismatch` returns 0 rows. |
| AC-30 | PENDING_RULING rows carry a ruling_id; FINAL rows do not. A ruling changes only the rows carrying that ruling_id and must keep AC-01..AC-28 passing. |

## One scope item, many offerings (tests/test_09_many_offerings.py, test_04)
| ID | Given / When / Then |
|---|---|
| AC-31 | An item is listed under EVERY offering it has a DELIVERS link to (48+ items serve 2-3 offerings). The primary link never limits membership. |
| AC-32 | Each estimate line resolves to exactly one offering for hours and records `also_serves` = every other offering the item builds a capability for. |
| AC-33 | ENABLES membership is reported separately from DELIVERS ("builds" vs "enables"). |
| AC-34 | Hours are attributed once: the sum of resolved hours equals the estimate total; `also_serves` never adds hours. |
| AC-35 | final_mapping.csv agrees with mapping.csv and links.csv; 35 rows are PENDING_RULING across R1-R4; every row has a rationale. |
| AC-36 | offering_tech_stack (derived from the platform registry) has exactly 31 rows (GTM stacks plus Marketing Cloud Next and Salesforce Personalization for PCE) and the trigger rejects any link outside it. |

## Future scope items and not-estimable capabilities (tests/test_10_future_items.py)
| ID | Given / When / Then |
|---|---|
| AC-37 | "Not estimable" is derived from links, never stored: 23 today (10 capabilities + 13 data-product offerings), and a capability leaves the list as soon as one DELIVERS link to it exists. |
| AC-38 | A new item whose best capability has no scope item yet gets that capability as the suggestion but always goes to REVIEW ("first scope item for ..."); it is never auto-saved. |
| AC-39 | Assessing or remediating an existing org (health assessment, technical debt, automation consolidation) routes to Platform Optimization (rule R12a), never to FSC Customer Platform. Routing still reproduces 257/257. |
| AC-40 | Secondary offerings for a new item are PROPOSED from companion rules (e.g. onboarding triage agent -> DAO.C07; insurance System API -> DMOD.D03), always inside the companion offering's tech stack, and never auto-approved. |
| AC-41 | Derived companion rules reach >= 50% precision in a blind test on the reference secondaries. |
| AC-42 | A platform with no alias goes to REVIEW ("not registered"); adding one platform_alias row makes links to every offering whose GTM stack has that platform valid, and the first item on it still goes to REVIEW. |
| AC-43 | The platform registry reproduces the 31 current pairs and pre-registers the 10 GTM platforms not yet in GSIM. |

## Data Modernization and its data-product offerings (tests/test_11_data_product_offerings.py, test_12)
| ID | Given / When / Then |
|---|---|
| AC-44 | Data Modernization stays one of the 8 productised offerings and houses 21 data-product offerings (level DATA_PRODUCT_OFFERING, parent OFF-DMOD) with their GTM names, categories and descriptions. |
| AC-45 | Data Modernization has exactly one capability, OFF-DMOD.C01 "Data Modernization"; no data product is stored as a capability. The seven other offerings keep their GTM capabilities. |
| AC-46 | Every productised Data Modernization item carries offering OFF-DMOD, a data-product offering and capability OFF-DMOD.C01; data-product offerings appear only on Data Modernization items. |
| AC-47 | Traceability: every productised item traces to productised offering, data-product offering (Data Modernization only) and capability, as separate fields, primary first. |
| AC-48 | Data Modernization's membership equals the union of its 21 data-product offerings' memberships (Data Modernization can be filtered down to its data products). |
| AC-49 | The validator rejects a Data Modernization item without a data-product offering, any productised item without a capability or with another offering's capability, and a data-product offering on a non-DMOD item. |
| AC-50 | The schema enforces the same rules (and at most one Data Modernization capability); `v_scope_item_trace` returns SI-DC-027 -> Data Modernization > Data Platform Foundation and Setup, capability Data Modernization, catalogue offering OFF-DATA-MOD. |

## Relationship integrity (tests/test_12_schema_load.py, tests/test_13_postgres.py, tools/pg_verify.py)
The database - not application code - guarantees these relationships, using composite foreign keys that check the kind and parent of the referenced row:
- **R1** every `offering_id` on a decision, link, capability, tech-stack or catalogue-crosswalk row is a **productised** offering (never a data product);
- **R2** every `sub_offering_id` is a **data-product offering whose parent is that row's `offering_id`** (only Data Modernization has them);
- **R3** every `capability_id` is a **capability of that row's `offering_id`**;
- **R4** a data-product offering's parent is a productised offering (Data Modernization).

| ID | Given / When / Then |
|---|---|
| AC-51 | Each of the 19 row-level probes in `tools/relationship_probes.py` is rejected (e.g. a data product used as an offering; a data product under the wrong parent; another offering's capability; an ENABLES link as primary; a duplicate link; a capability on a data product). |
| AC-52 | Cross-table rules are caught by `v_relationship_violations`, which is empty on load: every productised decision has one primary DELIVERS link that matches it; non-productised items have no DELIVERS link; every enabling item has an ENABLES link; delivery services and gaps have no links; every scope item has a decision. |
| AC-53 | On real PostgreSQL (`tools/pg_verify.py`): the DDL applies, all seed data loads, both integrity views are empty, the traceability and roll-up checks hold, and every probe (including the tech-stack trigger) is rejected. |

## Isolation from GSIM and the Capability Catalogue mapping (tests/test_14_repo_isolation.py, tools/repo_isolation_check.py)
| ID | Given / When / Then |
|---|---|
| AC-54 | Every offering-layer object lives in schema `offering`. It references `gsim.scope_item` and `gsim.platform` by foreign key only and never copies GSIM. Built on the real Estimator database (repo migrations plus the repo seed loader), applying and loading the offering layer changes **nothing outside schema `offering`**: zero table, row, view, index, function or trigger differences (202 objects compared). |
| AC-55 | Delivery services: the offering layer keeps its own list. `mapping.scope_item_classification` is never written; `offering.v_delivery_service_disagreement` only reports the differences (12 offering-side only, 4 capability-side only on today's data). |

## Non-functional
- Deterministic: same reference data + input -> same output. Version every change to `data/` (`mapping_version`).
- No silent writes: AUTO_LINK writes are logged with rule_id, confidence and nearest precedent; REVIEW items never write until an SME confirms.
- A routing-rule change must keep AC-08 at 261/261 and add a new-item case to `new_item_cases.csv` covering the change.
