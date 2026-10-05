# Scope Item -> Productised Offering Mapping: Acceptance Criteria

Version: MAP-2026-10-05-v2 · Reference data in `data/` · Every criterion is enforced by a test in `tests/`.
Definition of done: `pytest` (fast) and `pytest -m slow` (accuracy gates) both pass with **zero failures** and no test edited or skipped.

## Reference data (tests/test_01_reference_data.py)
| ID | Given / When / Then |
|---|---|
| AC-01 | The library loads -> exactly 387 scope items, 8 productised offerings with the GTM Positioning names, 70 capabilities, 9 gap clusters. |
| AC-02 | IDs follow `SI-{PLAT}-{nnn}`, `OFF-{CODE}`, `OFF-{CODE}.C{nn}` / `.D{nn}`; SI_ID and (platform, group, template) are unique. |
| AC-03 | Every scope item has exactly one mapping row with status PRODUCTISED, ENABLING or GAP. |
| AC-04 | PRODUCTISED has offering + capability and no gap; GAP has a gap cluster and no offering; ENABLING has neither. |
| AC-05 | A mapped capability always belongs to the mapped offering. |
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
| AC-11 | 30 new items (not in GSIM) -> each gets its expected status and, if productised, its expected offering. |
| AC-12 | A forbidden offering is never returned for any of the 30 items. |
| AC-13 | A platform not in the library -> action REVIEW, no offering. |
| AC-14 | Same input twice -> identical output. |
| AC-15 | Output always carries status, offering_id, capability_id, gap_cluster_id, rule_id, confidence (0-1), action, reason; capability sits inside the offering; GAP has no offering. |

Actions: confidence >= 0.75 `AUTO_LINK`; 0.60-0.75 `AUTO_OFFERING_CONFIRM_CAPABILITY` (offering saved, SME confirms capability); < 0.60 `REVIEW` (suggestion pre-filled). The offering always comes from the routing rule, never from the model.

## Estimate-line resolution (tests/test_04_resolver.py)
| ID | Given / When / Then |
|---|---|
| AC-16 | A line whose item delivers a capability of a header offering -> HEADER_MATCH with that offering's capability. |
| AC-17 | Otherwise -> OFF_HEADER_CAPABILITY with the item's primary capability (cross-offering signal). |
| AC-18 | Gap item -> NOT_PRODUCTISED with its cluster; enabling item -> ENABLING on the lead offering; no SI_ID -> NEW_ROW. |
| AC-19 | A consultant override requires a reason. |

## Accuracy gates (tests/test_05_holdout_accuracy.py, `pytest -m slow`)
Each of the 387 items is hidden and linked as if new, twice: (a) its group still exists, (b) its whole group removed.
| ID | Gate | Measured 2026-10-05 |
|---|---|---|
| AC-20 | Auto-saved links with the wrong offering = **0** in both runs | 0 / 0 |
| AC-21 | Auto-saved status + offering precision >= 97% (a) and >= 95% (b) | 98.8% / 100% |
| AC-22 | Full AUTO_LINK precision (status, offering, acceptable capability) >= 95% and >= 35% of items auto-saved in (a) | 95.7%, 43% |

## Validator (tests/test_06_validator_mutation.py)
| ID | Given / When / Then |
|---|---|
| AC-23 | Every reference mapping row passes `validate_mapping`. |
| AC-24 | Saving a Data Cloud item as FSCP is rejected; an offering that disagrees with its routing rule is rejected unless an override reason is recorded; a capability from another offering is rejected. |

## Non-functional
- Deterministic: same reference data + input -> same output. Version every change to `data/` (`mapping_version`).
- No silent writes: AUTO_LINK writes are logged with rule_id, confidence and nearest precedent; REVIEW items never write until an SME confirms.
- A routing-rule change must keep AC-08 at 261/261 and add a new-item case to `new_item_cases.csv` covering the change.
