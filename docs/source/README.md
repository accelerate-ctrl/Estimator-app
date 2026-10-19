# docs/source — the version 2 rule sources (Stage 1 copies)

Copied unchanged on 19 October 2026 for the v2 analysis. Checksums in `SHA256SUMS.txt`.

| Id | File | What it is | Authority (v2 rules) |
|---|---|---|---|
| S1 | `estimating-rules-spec.md` | Build spec, config version 2026-10-16, §0–§19, open decisions D1–D11 | Primary |
| S2 | `estimating-engine.reference.js` | Reference implementation `estimate(input, config)`; tie-breaker where S1 is ambiguous | Primary |
| S3 | `estimating-config.default.json` | Every tunable value | Primary |
| S4 | `estimating-golden-tests.json` | 10 cases with exact expected outputs | Acceptance bar |
| S5 | `run-golden-tests.reference.js` | Test runner template | Reference |
| S6 | `Estimating_Rule_Model.xlsx` | Rule workbook (README, Summary, Parameters, Inputs, Scope, Calc, Matrix) | Cross-check only |
| S7 | `Estimate_Scenario_Tester.html` | Scenario tester artefact (browser engine and UI) | UX reference and cross-check |
| S8 | `attachment.txt` | The shared Sam chat: the reasoning history of the rules | Rationale |
| S9 | Roles.docx, Timeline.docx | **Not provided to Stage 1** | History only |
| S10 | Sam/Richard 16 October 2026 meeting notes | **Not provided to Stage 1** | Scope |

Authority order for v2 rules: S1 > S2 > S4 > S3 > S6 > S7 > S8 > S9. For v1 behaviour the repository code is the only authority. These files are inputs to the analysis in `docs/v2/`; they are not read by the application.
