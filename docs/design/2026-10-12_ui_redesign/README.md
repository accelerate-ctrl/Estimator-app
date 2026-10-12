# Front-end redesign proposal and QA (2026-10-12)

Status: **PROPOSED — nothing built.** Revised 2026-10-12 after the owner's reviews (Details under the offering row, labelled quantity, bold subtitles, full description in Details; the row relabelled Sub-capability; the many-to-many rule mocked on the heaviest item). The product owner asked to see the envisioned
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
| Scope item card, the many-to-many case (SI-AGF-008: 9 sub-capabilities, 5 capabilities, 7 offerings reached) | — | `after-card-many.png` |
| Scope catalogue (standalone) | `before-catalogue.png` | `after-catalogue.png` |
| Estimate line (collapsed, open, adjusted, record open) | `before-line-open.png` | `after-line.png` |

### 2.1 Scope item card

- **One identity line** — `SI-DC-037 · Data Cloud › Identity Resolution` in small type
  above the name; the name is the only bold thing on the card.
- **Hours as a three-cell strip** (Low · Med · High) at the top right, numbers large,
  labels tiny. The cell of the tier an added line uses is tinted.
- **Description clamped to two lines**; the full text is in Details.
- **Sub-capability and Offering as two labelled rows of names.** The vocabulary is the
  catalogue's: L1 is a *capability*, L2 a *sub-capability*, L3 the platform. The names
  an item carries are L2, so the row is labelled Sub-capability (owner's correction,
  2026-10-12); Details groups them under their L1 capability. The offering row names
  the mapping of record with its capability or data product. No codes, no counts, no
  justification/evidence/basis/confidence/rule text.
- **The many-to-many rule** (`after-card-many.png`, SI-AGF-008 Custom Topic, the
  heaviest item in the library: 9 sub-capabilities under 5 capabilities, a catalogue
  derivation reaching 7 offerings). The top of the card never changes: identity line,
  name, tiers, two-line description. Each linkage row is one line: the first two names,
  then a `+N` chip. The chip opens *in place*, as a wrapped list of small chips under
  its own row, below the description; nothing is added above it. On the offering row the
  chip reads `+N via the catalogue`: the mapping of record stays first and bold, and the
  unfolded list marks it "of record" and shows each other offering with how many of the
  item's sub-capabilities it reaches ("4 of 9"). Details carries the whole picture,
  grouped: capabilities as bold subtitles with their sub-capabilities and platform
  beneath, then the offering of record, then "The catalogue also reaches" with the same
  counts. The counts come from `mapping.v_scope_item_offering_derived` (`overlap_count`
  / `item_l2_count`), already returned per line as `catalogue_candidates`; the card
  needs the same two numbers from the list endpoint, a read-only addition to
  `_select_items` with no view or DDL change.
- **A state pill only when something is exceptional** (Link pending review, Link
  stale, Delivery / service, No capability link) — approved linkage says nothing.
- **Details sits under the offering row** (owner's refinement, 2026-10-12), as a link
  with a hint of what it opens: full description, guidance & questions. The word
  "Traceability" is gone everywhere; what the old toggle opened is now Details.
- **Actions on one row**: a labelled quantity (QTY · stepper) and Add. Once on the
  estimate the card reads "✓ Added" (with the quantity when it is not 1). Outside an
  estimate the action slot shows the factor and role instead.
- **Details** opens under the card with a bold title and bold subtitles: the full
  description (the card clamps it to two lines; the whole text is read here), the
  assumptions, scoping guidance and scoping questions verbatim with blank markers, role,
  factor and hours (left); the capabilities with their platform and the offerings with
  their data product (right). Nothing else.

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

- **Collapsed row**: line number · name · `SI-ID · Platform › Group · Role` · tier
  and quantity as small tags · the offering of record in words · hours at the right
  with the arithmetic beneath (`16 × 3`, or `library 32` under an adjusted figure, in
  amber). A draft line carries a dashed *draft* tag; a custom line a *Custom* pill.
- **Editor** (opens on click): Complexity as one segmented control with the hours
  on each option · Quantity stepper with the factor named · Adjusted hours and
  reason side by side (amber when applied) · Deal assumptions with the source
  assumptions beneath · the Offering as one read-only line · a footer with Apply,
  Save this line, the arithmetic, Scope item record ▸ and Remove.
- **Removed from the line**: the offering override control and the *Frozen
  attribution* disclosure. The scout note ("This looks like SI-X …") and the
  "Add to shared library" promotion stay where they are.

## 3. Decisions for the product owner

1. **Pending linkage on the card.** Show the suggested offering with an *awaiting
   review* mark (as mocked), or show nothing until the decision is approved?
2. ~~Details placement~~ — decided 2026-10-12: under the card, entered from a Details
   link under the offering row.
3. **Hours strip.** Always all three tiers (mocked), or the tier in use only once the
   item is on the estimate?
4. **Sales Play.** A sentence in the rail note (mocked) or keep the disabled tab?
5. **The collapsed line's offering words.** Keep them on the row (mocked) or only in
   the editor?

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
| Catalogue list payload | `backend/app/modules/scope_items.py` `_select_items`: the catalogue's reachable offerings with `overlap_count`/`item_l2_count` per item (read of `mapping.v_scope_item_offering_derived` through the crosswalk, the same query `_revision_payload` already runs per line) | `test_scope_items.py` gains one assertion; no view or DDL change |
| Records | PLAN.md §47 approval note, `docs/qa/DEVIATIONS.md` (category D: frozen attribution and the override hidden on screen, kept in the data and the workbook), BUILD_LOG |

The acceptance suite (`e2e/tests/acceptance.spec.ts`) and the backend suite run
unchanged except for the one export assertion. The data test ids above are kept
verbatim so the eleven PRD acceptance criteria keep passing against the new screens.
