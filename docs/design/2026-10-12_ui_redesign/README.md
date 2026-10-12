# Front-end redesign proposal and QA (2026-10-12)

Status: **APPROVED 2026-10-12 and BUILT as v1.36.0** (PLAN.md §47.3–47.4). The screenshots below were the basis of the approval; `built-*.png` are the application after the build.
screens before any front-end change is made. This folder holds the QA that preceded
the proposal, the before-screenshots of the current interface, the proposed screens as
screenshots, and the mockup sources they were rendered from. The build plan is at the
end; PLAN.md §47 carries the approval record.

## 1. What was checked (QA)

### 1.1 Backend schema — verified on a fresh database

| Check | Result |
|---|---|
| `handoff/database/schema.sql` vs `db/migrations/0001_schema.sql` | byte-identical |
| Source checksums (`seed/verify_sources.py`) | all 129 verified |
| `make db-gate` (fresh database → migrate 0001–0024 → bootstrap → seed → `validation.sql` → grants) | **PHASE 0 GATE: PASSED**; `db/check_validation.py`: all checks true, 4 rejections fired, metrics match the facts register |
| Backend contract suite (`backend/tests`) | **992 passed, 0 failed** (12 min 16 s) on the clean database; recorded in BUILD_LOG, 2026-10-12 |

One test in the first run (`test_ac_m04_applying_a_reference_change_writes_audits_and_re_resolves_editable_lines_only`)
failed with `lines_re_resolved == 2` because the screenshot session had an editable
estimate carrying SI-DC-037 in the same database. The test counts every editable line
in the database that carries the changed item, so it is sensitive to any other
estimate holding that item; it is a test-isolation note, not a product defect. The
suite was re-run with the database clean.

### 1.2 Accuracy findings: backend ↔ front end

These are places where what the screen says and what the database holds do not read
the same way, or where the request touches a rule. None requires DDL.

1. **Excel export prints sub-capability codes.** `exports.py` joins
   `estimate_line_capability_attribution.sub_cap_id`; the same table carries
   `sub_cap_name`. Switching the column to names is a two-line change (select the name,
   join on it) and no test pins the codes. Requested change 4.
2. **The card and the trace panel disagree on a fresh database.** The card's
   "Traceability · 0 sub-capabilities · 0 offerings" reads only APPROVED linkage, while
   the panel under it prints the PROPOSED offering decision ("awaiting review · suggested
   Data Modernization · Customer 360 Golden Record"). The list endpoint already returns
   `decision_offering_name`, `decision_data_product_offering_name`,
   `decision_capability_name` and `offering_link_state`, so a card can name the
   suggested offering with an *awaiting review* mark without any backend change. The
   filter rails stay approved-only (CLAUDE.md rule); only the card's wording changes.
3. **Capability names for a pending bridge are not in the list payload** (only the
   approved view feeds `sub_cap_ids`). A card whose Group bridge is pending therefore
   says *awaiting review* for capability. Honest, and no backend change is proposed.
4. **The line's offering reads "Not resolved to an offering"** on every line until the
   owner approves decisions, because the resolver follows the mapping of record only
   (PLAN.md §43). Correct by rule; the proposed line prints the same words more
   quietly and never implies an offering that is not of record.
5. **Frozen attribution (`Frozen attribution` details) and the offering override** on
   the line have no acceptance-suite coverage (`e2e/tests/acceptance.spec.ts` references
   neither `attribution-*` nor `offering-override-*`). Removing them from the screen
   touches no test. The backend keeps `estimate_line_capability_attribution`,
   `estimate_line_offering_attribution`, `override_capability_id` and
   `clear_offering_override` exactly as they are; the export's attribution columns are
   unchanged. PRD-FR-021 lists the capability trace and offering attribution among what
   a line displays, so hiding them is a presentation deviation (register category D)
   and is recorded in `docs/qa/DEVIATIONS.md` when built.
6. **The catalogue-alignment block** (`VERDICT_LABELS`, `ACCURACY_LABELS`, the
   "Catalogue to align / unmapped" paragraphs, the tie note on the line) is steward
   diagnostics. It stays on the Offering Mapping Review screens (`or-verdict-*`,
   `or-alignment-summary`), which the acceptance suite does test, and leaves the
   catalogue card, the trace and the estimate line.
7. **Documents behind the code.** The UI/UX brief (§5.3) still says 13 offerings and
   "Low, Moderate, High"; the application has 8 productised offerings with 21 data
   products (schema `offering`, PLAN.md §33) and prints Low / Medium / High, matching
   the revision's own overall-complexity vocabulary. Order of authority puts the schema
   first; the brief is noted as stale, not followed.
8. **Three stacked bars above the workspace** (top bar, dark work bar, estimate bar)
   plus a full-width notice banner push the catalogue below the fold at 1440×900
   (`before-workspace.png`). The proposal merges the two estimate bars into one.
9. **The Sales Play rail** is a disabled control that takes a row of the rail to say
   it is reserved. The proposal says so in the rail note instead.

## 2. The proposed screens

Rendered from `mockups/` with the application's own tokens, DM Sans and radii
(`frontend/src/styles.css`), at 1440 × 900, 2× scale. Every item, hour figure, group
count and offering name on them is read from the seeded database or the source
workbook; nothing is invented.

| Screen | Before | Proposed |
|---|---|---|
| Creating an estimate (workspace) | `before-workspace.png` | `after-workspace.png` |
| Scope item card (four states, details open) | `before-card.png`, `before-card-open.png` | `after-card.png` |
| Scope item card, the heaviest item (SI-AGF-008: 9 sub-capabilities under 5 capabilities) | — | `after-card-many.png` |
| Scope catalogue (standalone) | `before-catalogue.png` | `after-catalogue.png` |
| Estimate line (collapsed, open, adjusted, record open) | `before-line-open.png` | `after-line.png` |

### 2.1 Scope item card

What must be accurate is the productised-offering mapping (the owner, 2026-10-12): SSAs
and AEs filter by offering and platform. The card therefore reads name, description, **two labelled facts** (the primary
productised offering and the aligned sub-capability), and one drop-down link for
everything else.

- **Top line**: the Platform as a tag, the Group, the identifier in quiet type; the
  three tiers (Low · Med · High) at the right.
- **Name**, then the **description clamped to two lines**.
- **Two fact tiles** under the description (owner's order, 2026-10-12: description,
  then the offering and sub-capability, then Details): **Primary productised offering**
  (a dot, the offering in bold, its capability or data product after it) and
  **Sub-capability** (the one that aligns with the primary offering; `+N more` when the
  item traces to others). The dot carries the state: teal for an offering of record,
  amber with an *awaiting review* pill while the decision is proposed, blue-grey for a
  delivery service, whose sub-capability tile reads "none — a service activity".
- **Footer**: one link, **Details & mapping ▸**; the labelled quantity and Add. On the
  catalogue page, where there is nothing to add, the factor and role sit there instead.
  Once on the estimate the button reads ✓ Added (with the quantity when it is not 1).
- **Details & mapping** is three drop-down sections: *Offerings* (the primary first,
  marked, then the others) and *All sub-capabilities, by capability* (grouped under their
  L1 capability, platform at the right, the aligned one marked) open with the pane —
  opening it is asking for the mapping — and *Description, guidance & questions* (the
  thirteen source fields verbatim, blanks marked) closed until asked. Each sub-capability
  row keeps its trace (the L3 justification and the L4 evidence, with the catalogue
  identifiers) behind a small "trace" drop-down of its own.
- **The aligned sub-capability.** The item's L2 that the primary offering's effective
  matrix lists (`mapping.v_offering_matrix` through the crosswalk); where several, the
  one with the most L4 feature evidence for the item; where none (a delivery service),
  the tile says so. Read-only, from views that exist; no DDL.
- **The heaviest item looks the same** (`after-card-many.png`: SI-AGF-008 Custom Topic,
  9 sub-capabilities under 5 capabilities): "Autonomous AI Agent +8 more" on the tile,
  the eight in the drop-down.
- **Gone from these screens**: the catalogue's reach lists and counts, the alignment
  verdicts, confidence, method, rule and evidence text, and the linkage pill.

### 2.2 Scope catalogue page

Same card; title, one-sentence lede, search and count on one line; rail of 232px with
counts; the pager folded into the count line ("64 scope items · 1–50 · Next ›").
Fifty per page is unchanged.

### 2.3 Estimate workspace

- **One estimate header** (replaces the dark work bar and the estimate bar): back
  link · name and client, editable in place · revision pill · save state · Discard /
  Save · Import SDW / Export to Excel · Proceed to full estimate. Notices become a
  slim line under the header rather than a banner.
- **Three columns**: rail (232px) · cards · estimate lines (456px, sticky).
- **The summary dock** at the bottom keeps the scope total, hours by role, the
  working-total note and the proceed action.

### 2.4 Estimate line

- **The row does the common work.** Line number · name on its own line · beneath it the
  Platform and the offering of record with a state dot, then the **tier as a drop-down
  pill** (Medium · 16 h ▾) and the **quantity stepper**, with the unit named on a
  per-unit line (× 6 segments). Hours at the right, the arithmetic beneath (`16 × 3`, or
  `library 32` in amber under an adjusted figure). A draft line carries a dashed *draft*
  tag; a custom line reads "Custom · not in the library" and has no tier pill.
- **Opening a line shows only what the row cannot hold**: Adjusted hours and the reason
  side by side (amber when applied), Deal assumptions with the source assumptions in
  one quiet line, then Apply · Save line · the arithmetic · Scope item record ▸ · Remove.
  The record drops down as the same thirteen-field block the card uses.
- **Removed**: the offering override control, the *Frozen attribution* disclosure, the
  explanatory sentences under each field. The scout note and "Add to shared library"
  stay where they are. The panel header shows the line count and the working total.

## 3. Decisions for the product owner

1. **Pending offering decision on the card.** Show the proposed offering with an amber
   dot and an *awaiting review* pill (as mocked), or show nothing until the decision is
   approved?
2. ~~Details placement~~ — decided 2026-10-12: under the card, entered from a Details
   link under the offering row.
3. **Hours strip.** Always all three tiers (mocked), or the tier in use only once the
   item is on the estimate?
4. **Sales Play.** A sentence in the rail note (mocked) or keep the disabled tab?
5. ~~The collapsed line's offering words~~ — resolved by the row-level design: the
   offering of record sits on the row with a state dot; the editor no longer repeats it.

## 4. Build plan (on approval)

Front end only, plus the one export change. No DDL, no migration, no change to any
database view or function.

| Area | Files | Test contract kept |
|---|---|---|
| Card + details | `components/CatalogueBrowser.tsx`, `components/TracePanel.tsx` (becomes the details pane), `styles.css` | `card-*`, `open-*`, `add-*`, `trace-panel`, `l3-justification`, `l4-evidence`, `offering-decision`, `distinct-count`, `catalogue-pager-*`, `rail-*`, `platform-*`, `l1-*`, `l2-*`, `offering-*`, `field-*`, `record-*` |
| Workspace header + dock | `screens/Workspace.tsx`, `styles.css` | `estimate-name`, `estimate-client`, `saved-hint`, `save-estimate`, `discard-changes`, `export-lines`, `import`, `proceed-top`, `calculate`, `scope-total`, `working-total`, `revision-heading`, `back` |
| Estimate line | `screens/Workspace.tsx` (`CartLine`; `OfferingOnThisDeal` and the frozen-attribution block removed) | `line-*`, `.line-head`, `resolved-*`, `remove-*`, `tier-*`, `qty-*`, `qty-label-*`, `override-*`, `override-reason-*`, `override-hint-*`, `apply-override-*`, `save-line-*`, `assumptions-*`, `record-*`, `scope-item-record-*`, `fixed-qty-*`, `scout-note-*`, `promote-*`, `library-updated-*`, `.arith` |
| Catalogue page | `screens/ScopeCatalogue.tsx` | `breadcrumbs` |
| Export | `backend/app/modules/exports.py` (sub-capability names; the query selects `sub_cap_name`) | `test_import_export.py` gains one assertion |
| Records | PLAN.md §47 approval note, `docs/qa/DEVIATIONS.md` (category D: frozen attribution and the override hidden on screen, kept in the data and the workbook), BUILD_LOG |

The acceptance suite (`e2e/tests/acceptance.spec.ts`) and the backend suite run
unchanged except for the one export assertion. The data test ids above are kept
verbatim so the eleven PRD acceptance criteria keep passing against the new screens.

## 5. QA of the built screens (v1.36.1)

Every published item was held to the views of record in the simulated-approval state
(`backend/tests/test_linkage_accuracy.py`): the card's primary offering is the decision row's and
the rail's primary; its sub-capabilities are the capability view's rows named by the catalogue; the
aligned one is in the primary offering's effective matrix wherever any of the item's is; the pane,
the three rails and the workbook agree with the card; the database's gates are empty. No
disagreement on any of the 387 items. Two defects were found on the Admin Console and fixed —
Data Quality ignored `?view=` so every deep link to it landed on the closed cards, and the
"Linkage rows awaiting a decision" breakdown omitted classifications and offering exceptions.
Details in PLAN.md §47.5 and BUILD_LOG v1.36.1.
