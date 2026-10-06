Thanks. I checked your writeback against the package and the analysis holds. The 23 / 12 / 4 delivery-service split is right, and so are the 40 decision moves, the 3 retired gap clusters and 261 → 257 productised. Below are my answers to your three sections, corrections to the proposal, and one change of input: **v5.2 supersedes v5.** Please revise `PLAN.md` accordingly and stop for my approval before building or loading anything.

## 1. Your decisions

1. **One list for delivery services: yes.** The offering side's `service_type` is the authority. Propose `SERVICE_ACTIVITY` on your 12 items. One correction: R3 covers **5** items, not 4. SI-MS-018 Release Management & Environment Promotion Runbooks is also R3, and it has no capability-side classification today. So the capability side can change on **17** `scope_item_classification` rows (your 12, plus the 5 R3 items once ruled). Nothing else on the capability side changes.
2. **Load the pending rows as they are and rule on the review screen: yes.** In v5.2 that is **35** rows, not 24. See §3, new ruling R4.
3. **Lead offering stays optional: yes.** v5's "required" was wrong. v5.2's `resolver.py` implements this:
   - With no lead offering, header matching is skipped and productised lines take their primary.
   - ENABLING and DELIVERY_SERVICE lines go to `UNALLOCATED`, so hours still sum to the total.
   - Add a non-blocking prompt to set the lead before an estimate is frozen.
4. **Retired gap clusters kept inactive, never deleted: yes.** Only active clusters are selectable for a new GAP decision.
5. **Delivery-service hours as their own row: yes.** Show a "Delivery services" row under the lead offering's table, plus an "Unallocated" row whenever it is non-zero.

## 2. Corrections to your proposal

- **The GTM technology-stack table needs 31 pairs, not 29.** GSIM carries Marketing Cloud Next and Salesforce Personalization as separate platforms. Both are in PCE's stack, so with 29 pairs the trigger rejects PCE's secondary links on those platforms. In v5.2 the pairs are no longer a table you load; they are derived from a platform registry (§4.2).
- **The trigger guards every link**, primary and secondary, DELIVERS and ENABLES, not only secondary links.
- **Retiring a rule must be guarded like changing one.** Retiring a service rule or routing rule is refused unless the rules still reproduce 35/35 delivery services (0 false positives) and 257/257 productised offerings.
- **The byte-level "capability side unchanged" gate needs a declared exception list:** exactly the 17 SI_IDs above. It should not fail on them, and it should not mask anything else.
- **Pin down "approved automatically … for a person to confirm".**
  - A service-rule match, or an `AUTO_LINK` (≥ 0.75), writes `mapping_status = APPROVED` with origin `AUTO_LINK`. It is listed in an "Auto-approved — confirm" queue where a person confirms or reverts it, and that action is audited.
  - `AUTO_OFFERING_CONFIRM_CAPABILITY` writes status and offering and queues the capability.
  - `REVIEW` writes nothing.
- Minor, for your docs: in the "both sides agree" row, "four training items" should be **three** (SI-MC-017, SI-MC-041, SI-MC-051). The row still totals 23.

## 3. v5.2 replaces v5

The package is `scope_offering_mapping_v5.2.zip`. Commit it as the checksummed source set in place of v5. The delta from the v5 you analysed is below.

| Area | v5 | v5.2 |
|---|---|---|
| Decision values (status, offering, capability, gap, service type, confidence) | — | **unchanged on all 387 rows** |
| Links | 481 | **483**: added `SI-FSC-112 → OFF-DLP ENABLES` (BRE setup also enables Lending, matching BRE decision tables) and `SI-MS-025 → OFF-DMOD.D16 DELIVERS` (matches the other three IDP items). None removed. |
| Pending rulings | 24 (R1 8, R2 11, R3 5) | **35**: adds **R4-GTM-OVERLAP-PRIMARY** on 11 rows. On these, both offerings stay linked and only the choice of primary is pending (SI-AGF-002, AGF-015, DC-006, DC-008, DC-051, DC-052, DC-053, MS-023, MS-024, MS-025, MS-026) |
| FINAL rows | 363 | **352** |
| `final_mapping.csv` columns | `other_links` | `other_links` removed; **`delivers_offerings`** and **`enables_offerings`** added (`;`-separated offering IDs). Update the loader. |
| Routing rules | 19 | **20**: adds **R12a** (assessing or remediating an existing FSC org → OFF-SPOG). It still reproduces 257/257 and fires on no existing item. |
| New files | — | `companion_rules.csv` (10), `platform_registry.csv` (21), `offering_platform_stack.csv` (51), `platform_alias.csv` (13), `offering_tech_stack.csv` (31: the expected result of registry ⋈ alias) |
| Reference code | — | `membership.py` (new); `resolver.py`, `autolink.py` and `router` data updated |
| Tests | 37 | **50** (adds `test_09_many_offerings.py`, `test_10_future_items.py`; AC-18b, AC-31 to AC-43) |

**Unchanged:** the GSIM (byte-identical), offerings, capabilities, service types and service rules, gap clusters, and the 35 delivery services.

**Re-baselined counts your gates must reproduce:**

- 387 items: 257 PRODUCTISED, 70 ENABLING, 35 DELIVERY_SERVICE, 25 GAP.
- 483 links, of which 48 items deliver capabilities of 2+ offerings and 86 link to 2+.
- 31 derived stack pairs.
- 352 FINAL, 35 PENDING_RULING.
- 23 capabilities not estimable.

## 4. Add to the proposal

### 4.1 One Scope Item may serve many offerings (hard requirement)

- **Membership.** An item belongs to every offering it has a DELIVERS link to, primary or secondary. The offering filter, rail, Results breakdowns, exports and MCP tools list it under all of them, with "builds" (DELIVERS) and "enables" (ENABLES) shown separately. Never filter by primary only.
- **The primary means two things only:** the default attribution of an estimate line when the header names none of the item's offerings, and the sort order.
- **Hours are attributed once.** Each line resolves to one offering for hours and stores **`also_serves`**: every other offering the item builds, as frozen attribution beside the resolved one. `also_serves` never adds hours.
- **Coverage and IP reporting** count an item against every offering it serves. Hour totals use the resolved attribution only.
- Port `membership.py`, and the `also_serves` behaviour in `resolver.py` (AC-31 to AC-34).

### 4.2 Platform registry (replaces the stack table in your proposal)

- Load `platform_registry` (21 canonical GTM platforms: 11 in GSIM, 10 not yet), `offering_platform_stack` (51) and `platform_alias` (13).
- The allowed pairs are a **view** (stack ⋈ alias) that must equal `offering_tech_stack.csv`. The trigger checks a link through the alias table.
- When GSIM adds a platform (Tableau, nCino, Databricks, Snowflake, Hubbl, DevOps Center, Service Cloud Voice, Twilio, Anthropic), an Administrator registers **one alias row**. Nothing else in the stack changes.
- A platform with no alias goes to REVIEW ("register the platform"). The first item on a newly registered platform also goes to REVIEW until a routing rule and a new-item test case exist for it (AC-42, AC-43).

### 4.3 Not estimable is derived, and new items must be able to reach it

- Add `v_capability_not_estimable`, **derived from links, never stored**. It holds 23 capabilities today, and a capability leaves the view the moment one DELIVERS link to it is approved.
- Show "newly estimable" on Data Quality when that happens (AC-37).
- **Cold start:** if a new item's suggested capability is still not estimable, it always goes to REVIEW with the reason "first scope item for …", whatever the confidence (AC-38).

### 4.4 Companion rules propose secondary links for new items

- After the primary is chosen, `companion_rules.csv` proposes secondary links. Five are derived from co-occurrence in the reference and five are curated for capabilities reachable only as a second offering (DAO.C07, DLP.C07, DMOD.D02/D03/D04).
- Each proposal must pass the stack guard and is PROPOSED for a reviewer. **Never approve one automatically** (AC-40, AC-41). Add the table and its reproduction test.

### 4.5 Review-screen ruling card

- Add R4 to the "Pending rulings" card. Its question: both offerings stay linked; which one is primary?
- Deciding any ruling changes only the rows carrying its `ruling_id`, sets them FINAL, and is audited per item.

## 5. Evidence from the repo that this is the right direction

I reproduced `v_scope_item_offering_derived` from the seed inputs. It matches the prototype's primary flag for 98% of items, and it should not be the answer:

- 48% of derived primaries are alphabetical tie-breaks on `offering_id`.
- Only 104 of 387 are a GTM offering on the item's platform.
- 97 are catalogue-only offerings.
- On two real worksheets it attributes 28/39 lines to an offering the deal contains; v5.2 gets 39/39.

**Keep the derived view only as "the catalogue says" evidence on the review screen**, plus a Data Quality view of where it disagrees with the decision. **Do not fix Tab 12.** Log these errors in `BUILD_LOG.md` for the catalogue owner:

- Cross-Channel Orchestration (P2C1.5.6) and Real-Time Decisioning (P2C4.2.2) link only to Agentic Workforce.
- Marketing Automation Platform (P2C1.5.1) links to no offering.

Load the 8 GTM offerings with GTM names, and join them to `offref` **only through an explicit crosswalk**, never by string:

| v5.2 offering | `offref` ID |
|---|---|
| OFF-FSCP | OFF-FSC-PLATFORM |
| OFF-PCE | OFF-PERSONALIZED-ENGAGEMENT |
| OFF-DAO | OFF-DAO |
| OFF-DLP | OFF-DIGITAL-LENDING |
| OFF-CCM | OFF-CONTACT-CENTER |
| OFF-SPOG | OFF-SF-OPT |
| OFF-AGW | OFF-AGENTIC-WORKFORCE |
| OFF-DMOD | OFF-DATA-MOD |

The Pillar 4 alias codes in `offref.offering_alias` reuse some of these strings (OFF-FSCP, OFF-PCE, OFF-DAO, OFF-DLP, OFF-AGW) but not others (OFF-OCC, OFF-POG, OFF-DMAI).

## 6. Next

1. **Revise `PLAN.md`** against your proposal and D-M5. Cover:
   - the v5.2 source swap and the loader changes for the new and changed files;
   - the registry tables, view and trigger;
   - the companion table and proposal queue;
   - `v_capability_not_estimable` and the newly-estimable signal;
   - the `also_serves` storage on estimate lines;
   - the optional lead with Unallocated;
   - R4 on the ruling card;
   - the exact 17 classification rows;
   - the gate list below.

   **Then stop and wait for my approval.**
2. **Gates, on a fresh database:**
   - `validation.sql` passes unchanged.
   - The package's `pytest` and `pytest -m slow` pass (50 tests).
   - Your repo suite passes, including new tests for multi-offering filter membership, `also_serves` without double-counting, the Unallocated row, trigger rejection of an off-stack link, rule-retirement refusal, the alias-unlock path, cold-start REVIEW, and the companion proposals never being auto-approved.
   - Service rules reproduce 35/35 with 0 false positives; routing reproduces 257/257; the registry view reproduces the 31 pairs; the re-baselined counts in §3 are reproduced exactly.
   - The byte-level capability gate passes, with only the 17 declared exceptions.
3. **Report** the gate results with numbers, and any v5.2 row you think is wrong, with the reason. Don't change it. **Wait for approval before loading Development.**
