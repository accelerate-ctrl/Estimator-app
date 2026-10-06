Two refinements before you revise `PLAN.md`: the offering layer must be **isolated from the existing GSIM → Capability Catalogue mapping**, and Data Modernization and its data products need a clearer model. **v5.5 supersedes v5.2**; everything in my last message still stands except what is below. (If you received a v5.3 or v5.4 note, this replaces it.)

## 0. The offering layer must not touch the GSIM → Capability Catalogue mapping

This work maps GSIM scope items to productised offerings. The existing GSIM → Capability Catalogue mapping stays exactly as it is.

- **Own schema.** Every offering-layer object lives in a new schema, **`offering`**. `schema.sql` creates it and resets `search_path` at the end.
- **Read GSIM; never copy or write it.** The offering layer references `gsim.scope_item (si_id)` and `gsim.platform (platform_name)` by foreign key only, and the tech-stack trigger reads `gsim.scope_item.platform_name`. There is no `scope_item` table in the offering layer; `data/scope_items.csv` is a test reference copy only.
- **Distinct names from the capability side.** The GTM capability table is **`offering.offering_capability`**, not "capability", and the trace view is **`offering.v_scope_item_offering_trace`**. Don't create or replace anything in `mapping` (it already has `v_scope_item_trace`), `capref`, `offref`, `gsim`, `estimate` or any other existing schema from this work.
- **Decision 1 is reversed: there is no single delivery-service list.**
  - Do **not** write `mapping.scope_item_classification` at all. That drops the 12 proposed `SERVICE_ACTIVITY` rows and the R3 alignment.
  - The offering layer keeps its own delivery-service list (`status = DELIVERY_SERVICE`). The capability side keeps its 27.
  - `offering.v_delivery_service_disagreement` only *reports* the differences, reading the capability side without writing it. Today that is 12 offering-only and 4 capability-only.
  - R3 now changes offering-layer rows only.
- **Proven on the real Estimator database.** I built the repo's database from `db/migrations` 0001–0014, loaded GSIM and the catalogue with `seed/load_backend.py`, snapshotted all 202 objects outside `offering`, then applied and loaded the offering layer. Result: **0 changed, 0 added, 0 removed**, covering every table definition, every row, and all views, indexes, functions and triggers. `tools/repo_isolation_check.py <repo>` repeats this, and `tests/test_14_repo_isolation.py` runs it when `ESTIMATOR_REPO` is set. (The embedded server has no `pgcrypto`, so migration 0014 used a test-only `hmac` stand-in. It only affects `insight.v_training_line`.)
- **Your byte-level gate becomes absolute:** everything outside `offering` is identical before and after, with no exception list.

## The model

Offerings and capabilities are separate dimensions and must never stand in for each other.

- **There are still 8 productised offerings.** Data Modernization is one of them.
- **Data Modernization houses 21 data-product offerings** (e.g. Data Platform Foundation and Setup), so it can be filtered down to the data products it offers.
  - Each data product is treated like any other offering. It is simply stored under Data Modernization: `offering_level = DATA_PRODUCT_OFFERING`, `parent_offering_id = OFF-DMOD`, IDs `OFF-DMOD-D01`–`D21`, with its GTM name, category and description.
- **Capabilities:**
  - The seven other offerings keep their GTM capabilities.
  - Data Modernization has **one** capability, `OFF-DMOD.C01` "Data Modernization". Every data product falls under it, and the data products are told apart by their descriptions.
  - No data product is a capability.

Every productised item therefore has the same shape:

| Item | Productised offering | Data-product offering | Capability |
|---|---|---|---|
| SI-FSC-069 Financial Accounts | OFF-FSCP | — | OFF-FSCP.C01 Unified Client & Household Management |
| SI-DC-027 Data Cloud Provisioning & Tenant Setup | OFF-DMOD | OFF-DMOD-D20 Data Platform Foundation and Setup | OFF-DMOD.C01 Data Modernization |

Offering-level behaviour is unchanged: routing, the tech-stack guard, many-offering membership, rulings and resolution all work on the productised offering. Data Modernization's membership equals the union of its data-product offerings.

**Traceability** runs from scope item to productised offering, then to data-product offering for Data Modernization items, then to capability, then through `offering_catalogue_crosswalk` to the catalogue offering (OFF-DMOD → OFF-DATA-MOD).

## What changed in the package (v5.2 → v5.5)

The mapping data is unchanged since v5.4: rows are stamped `MAP-2026-10-06-v5.4`, and v5.5 changes only where the schema lives (§0).

**No decision changed:** status, offering, gap, service type, confidence, decision status and ruling are identical on all 387 rows. Links are identical at offering level, and the capabilities of the seven other offerings are untouched. On Data Modernization's 63 DELIVERS links, the old data-product "capability" IDs (`OFF-DMOD.Dnn`) move one-to-one into the new `sub_offering_id` (`OFF-DMOD-Dnn`), and `capability_id` becomes `OFF-DMOD.C01`.

| File | Change |
|---|---|
| `offerings.csv` | 8 → **29** rows; adds `parent_offering_id`, `offering_level`, `category`, `description`, `source` |
| `capabilities.csv` | 70 → **50** rows: the 21 data-product rows removed, `OFF-DMOD.C01` "Data Modernization" added; `capability_type` column removed. Loads into **`offering.offering_capability`**. |
| `links.csv`, `mapping.csv` | add **`sub_offering_id`**. Every DELIVERS link has a capability; Data Modernization DELIVERS links (and only those) also have a `sub_offering_id`. |
| `final_mapping.csv` | adds `sub_offering_id`, `data_product_offering_name`; rationale text now cites published IDs only |
| `companion_rules.csv` | `primary_capability` / `companion_capability` renamed **`primary_target` / `companion_target`**. A target is a GTM capability, or a data-product offering for Data Modernization. |
| New | `offering_catalogue_crosswalk.csv` (8), `data_product_draft_crosswalk.csv` (21, DRAFT reference only, never used for decisions), `not_estimable.csv` |
| Removed | `capabilities_not_estimable.csv` |
| `schema.sql` | everything in schema **`offering`**; no `scope_item` table (FKs to `gsim.scope_item`); `capability` renamed `offering_capability`; offering hierarchy with checks; `sub_offering_id` on the decision and link tables; at most one Data Modernization capability; `v_not_estimable` replaces `v_capability_not_estimable`; new `v_scope_item_offering_trace`; new `v_delivery_service_disagreement` (read-only) |
| Code | new `build_reference_data.py` (regenerates `data/`); `membership.py` adds `trace()` and `items_for_data_product_offering()`; `autolink.py` returns `sub_offering_id` and `capability_id = OFF-DMOD.C01` for Data Modernization; `validate.py` and `resolver.py` updated |
| Tests | 50 → **82**: adds `test_11_data_product_offerings.py`, `test_12_schema_load.py` (incl. relationship probes), `test_13_postgres.py` (real PostgreSQL; needs `pgserver` and `psycopg2`) and `test_14_repo_isolation.py` (real Estimator database; needs `ESTIMATOR_REPO`); updates tests 01, 03, 04, 05, 09 and 10. New criteria AC-44 to AC-55; AC-01, 04, 05 and 37 amended. New `tools/relationship_probes.py`, `tools/pg_verify.py`, `tools/repo_isolation_check.py`. |

**Re-baselined counts:**

- 8 productised offerings plus 21 data-product offerings (29 rows).
- 50 capabilities.
- 45 Data Modernization items, each with a data-product offering. Data Platform Foundation and Setup holds 22 as primary; Customer 360 and Audience Intelligence 8 each; Behavioral Signal Engine 5; Core Banking Integration and Enterprise Data Governance 1 each.
- 23 not estimable: 10 capabilities + 13 data-product offerings. The Data Modernization capability itself is excluded, since its coverage is measured by data product.
- All other counts from my last message are unchanged.

## What to build differently

1. **Offering registry** (in schema `offering`). Load the 21 data-product offerings beneath Data Modernization, and load `OFF-DMOD.C01` into `offering.offering_capability` as Data Modernization's single capability. Do not create capability rows for data products. Enforce in DDL:
   - an offering is either productised (no parent), or a data-product offering whose parent is OFF-DMOD;
   - at most one capability on OFF-DMOD;
   - every DELIVERS link has a capability of its offering;
   - `sub_offering_id` is present on exactly the Data Modernization DELIVERS links, and on Data Modernization productised decisions.
2. **Decision and link tables.** Add `sub_offering_id`, and extend the mismatch view to compare it.
3. **Screens, filters, Results, exports and MCP tools.** Show offering, data-product offering and capability as **separate fields**. Never show a data product in a capability field, or a capability in an offering field. Let the offering filter and Results drill from Data Modernization into its data-product offerings.
4. **Traceability.** Add `offering.v_scope_item_offering_trace` and show the chain on the review screen and in exports; `membership.trace()` is the reference. Leave the capability side's `mapping.v_scope_item_trace` exactly as it is.
5. **Not estimable.** Use `v_not_estimable`. It covers capabilities of the seven offerings and Data Modernization's data-product offerings, and it is still derived, never stored.
6. **New items.**
   - For Data Modernization, the linker returns `offering_id = OFF-DMOD`, `sub_offering_id` and `capability_id = OFF-DMOD.C01`. For example, a credit-risk model item becomes OFF-DMOD › OFF-DMOD-D15, held for review as the first item for that data product.
   - The `AUTO_OFFERING_CONFIRM_CAPABILITY` action means "confirm the data-product offering" for Data Modernization items.
   - Companion proposals carry the same three fields.
7. **Loader.** For any decision a person has already changed, the 63 Data Modernization targets are a **re-key, not a reference change**: map `OFF-DMOD.Dnn` → `sub_offering_id = OFF-DMOD-Dnn` with `capability_id = OFF-DMOD.C01`, in place. Don't raise a pending change for an Administrator.

## Relationship integrity (the database enforces it, not the app)

I audited the schema by trying to insert bad relationships. Plain foreign keys only prove an ID exists, not that it is the right *kind* of thing with the right *parent*, so 12 of the first 13 probes were accepted. `schema.sql` now enforces four rules with composite foreign keys (a level column on each referencing table, plus a generated `sub_offering_level`):

- **R1:** every `offering_id` on a decision, link, capability, tech-stack or catalogue-crosswalk row is a productised offering, never a data product.
- **R2:** every `sub_offering_id` is a data-product offering **whose parent is that row's `offering_id`**.
- **R3:** every `capability_id` is a capability **of that row's `offering_id`**, enforced by FK `(capability_id, offering_id)`.
- **R4:** a data-product offering's parent is a productised offering.

Also added:

- an ENABLES link can never be primary;
- duplicate links are blocked with a COALESCE unique index, because plain UNIQUE treats NULLs as distinct;
- **`v_relationship_violations`**, which must stay empty and covers the cross-table rules:
  - every productised decision has exactly one matching primary DELIVERS link;
  - no DELIVERS link exists on a non-productised item;
  - every enabling item has an ENABLES link;
  - no links exist on delivery services or gaps;
  - every scope item has a decision.

**Verified on real PostgreSQL 16.2** (`tools/pg_verify.py`, using `pgserver`):

- the DDL applies and all seed data loads;
- `v_mapping_link_mismatch` and `v_relationship_violations` are both 0;
- the traces are correct, and the Data Modernization roll-up equals the union of its data products;
- all 21 bad-relationship probes are rejected, and the composite FKs reject bad links even with the tech-stack trigger disabled.

Keep these constraints as written. Don't relax them to a looser FK.

`schema_relationships.mermaid` in the package shows the intended relationships.

## Next

Fold this into your `PLAN.md` revision. Remove the 17-row classification change and the capability-side exception list from the plan. Then stop for my approval as agreed. The gates are the same as before plus:

- the package's 82 tests pass (with `ESTIMATOR_REPO` set and `pgserver` installed; otherwise the real-database tests skip);
- `tools/pg_verify.py`, or your equivalent against the built database, rejects every probe, and both integrity views are empty;
- `offering.v_scope_item_offering_trace` returns SI-DC-027 → Data Modernization › Data Platform Foundation and Setup, capability Data Modernization, catalogue OFF-DATA-MOD;
- `tools/repo_isolation_check.py`, or your byte-level gate, shows **nothing outside schema `offering` changed**, with no exception list;
- the database rejects every probe in `tools/relationship_probes.py`, including a data-product offering on a non-Data Modernization link, a Data Modernization link without one, a DELIVERS link without a capability, a capability from another offering, and a second Data Modernization capability.

One data note to keep: the GTM doc uses the same name, "Campaign Performance Analytics", for a Personalized Customer Engagement capability (OFF-PCE.C05) and a Data Modernization data product (OFF-DMOD-D08). IDs keep them apart, so never join on names.
