
## 47. The estimate experience redesigned: a lighter card, one estimate header, a line without diagnostics (2026-10-12, proposed)

The product owner, 2026-10-12: the scope item cards "don't look impressive, and the
information is congested"; the estimate experience should be neater without losing any
function already established. Six changes named: strip the capability and offering
explanations and list them; remove the offering override button; remove the frozen
attribution from the screen (the data stays); print sub-capability names rather than
numbers in the Excel export; remove the catalogue-alignment section; make the scope
catalogue lighter. And: "Do not build first before I curate the design and approve your
proposed screenshots."

### 47.1 What this section is

A proposal, not a build. The QA that preceded it, the before-screenshots, the proposed
screens as screenshots and the mockup sources are in
`docs/design/2026-10-12_ui_redesign/` (README.md: findings, the design, five decisions
for the owner, the build plan with the test contract kept). The gate and the backend
suite were run on a fresh database first and recorded in BUILD_LOG (2026-10-12).

### 47.2 The rules it keeps

No DDL, no migration, no change to a database view or function. Only APPROVED linkage
feeds the rails. A line's offering and capability follow the mapping of record (§43).
`estimate_line_capability_attribution`, `estimate_line_offering_attribution`, the
override columns and the workbook's attribution columns are untouched; the screen stops
printing two of them. Hiding the frozen attribution and the override on the line is a
presentation deviation from PRD-FR-021 (category D) and is recorded in
`docs/qa/DEVIATIONS.md` when built.

### 47.3 Status

**Awaiting the product owner's approval of the screenshots.** Nothing under `frontend/`
or `backend/` changes until it is given; the five decisions in README.md §3 are taken
then, and the build follows README.md §4.
