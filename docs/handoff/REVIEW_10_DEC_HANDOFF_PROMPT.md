# Hand-off prompt: the 10 December review, complete (page, PS Quote view, back end)

Paste everything below the line into a new session working in the `Estimator-app` repository.

---

You are working in the Zennify Estimator repository (`Estimator-app`). Read `CLAUDE.md` first and follow its order of authority, its non-negotiable rules and its definition of done.

This brief covers every change agreed in the review of 10 December 2026 and the owner's follow-up instructions:

- Part A: the changes to the page (the artifact's user interface). Built, on branch `claude/artifact-timeline-psquote` (commit `9737149`), published to the organisation's artifact. Your job: check each one against this specification, fix any difference, and keep them through your own changes.
- Part B: the PS Quote button and view. The read-only preview is built. The rest is listed as not yet in scope.
- Part C: timeline adjustments in the back end and the connector. Not built. This is the main work.
- Part D: build, checks, publish, commit.

Start from the branch `claude/artifact-timeline-psquote`. Do not rebuild Part A from nothing.

## Ground rules (the owner's, unchanged)

- Change only what is listed. Do not alter calculations, the rule set, the rate card, scope-line behaviour, or any screen not named here, except where Part C requires it and the plan is approved.
- The published artifact is a compiled bundle of the React app. Change the source, rebuild, republish to the same artifact.
- No Salesforce calls and no new connectors. The page uses only the Estimator MCP connector.
- The page never works a timeline or a price out in the browser: the back end calculates and the page shows what it returns.
- Keep every existing `data-testid`; add new ones for everything new.
- No control that does nothing without saying so. A control whose back end is missing is disabled and says why.
- Where this brief conflicts with what you find in the code, stop and ask the owner.
- Do not put the scope item master, the rate card or the rules into the page, a reply or another service. No API keys anywhere.

## Part A. The page

Source: `frontend/src/artifact/redesign/` (the redesigned screens, also the web app's screens) and `frontend/src/artifact/refine/`. Styles: `frontend/src/artifact/redesign/workspace.css` (every rule prefixed `.zr`; never use the class prefix `zl`). The page forces a light colour scheme; check every change in the browser's dark mode too, and never start content at opacity 0.

### A1. Refine page: scope lines last (`artifact/refine/RefineLayer.tsx`)

Order of sections: Refined estimate, Deal and Notes (`rf-deal`), Timeline, Staffing plan, Checks, Scope lines (`rf-scope-lines`, its own last section). Nothing else about the scope lines changes.

### A2. Refine page: no Rates and no Rules sections

Neither section is drawn. Hide only (the owner's ruling): the refinement's stored rates and rules, the Claude panel's `refine_rules` and `refine_change`, and `qa/artifact/walk.js` are untouched. The intro reads "Change anything: hours, roles, the deal and the staffing plan."

### A3. Full estimate: the timeline is adjusted in its own bar (`artifact/redesign/TimelineAdjust.tsx`, used by `FullEstimate.tsx`)

There is no separate adjustment panel. The existing timeline bar, above the staffing plan on the "Estimate and staffing plan" tab, is the control.

- Title row (`timeline-adjust`): "Timeline", "N weeks, phase by phase" (`timeline-total-weeks`), an "Adjusted" badge (`timeline-adjusted-badge`) and "calculated: N weeks" (`timeline-base-weeks`) when adjusted, and "Reset to the calculated timeline" (`timeline-reset`).
- A how-to line above the bar (`timeline-how`) so a new user knows what to do. When the tools are available: "To change the timeline, click a phase in the bar below. Add or remove weeks (and sprints on Build); the staffing plan and the price are rebuilt for you." When they are not: "Each phase in the bar below can be clicked to change its weeks. Timeline adjustments arrive with the next Estimator update; until then the timeline is as calculated."
- The bar (`phase-strip`): each phase is a button (`phase-{key}`) in its phase colour, width in proportion to its weeks. Inside: the phase name (wraps to two lines, never overlaps its neighbour), "N wk" (`phase-weeks-{key}`, with the difference in brackets when adjusted), on Build also "N sprint(s)" (`phase-sprints`), and a strip along the bottom reading "Adjust ▾" ("Close ▴" on the open phase) that darkens on hover. Text is black.
- Clicking a phase outlines it and opens one row under the bar (`timeline-edit-{key}`): "Adjusting" and the phase name; Weeks with − / + (`timeline-less-{key}`, `timeline-weeks-{key}`, `timeline-more-{key}`); on Build also Sprints − / + (`timeline-less-sprints`, `timeline-sprints`, `timeline-more-sprints`); "Reason optional" (`timeline-reason`); Done (`timeline-done`); a status line (`timeline-status`).
- The numbers in the steppers are black, weight 600, tabular figures, like the quantity on an estimate line. They stay fully legible when the control is disabled; only the − / + buttons grey out.
- Each − / + sends at once and the revision is read again; there is no Apply button. The reason is optional and is sent only when typed.
- A phase with zero weeks leaves the bar and is listed under "Not in this timeline" as a link that opens the same row.
- While the connector does not list both timeline tools, the steppers are disabled, the note `timeline-not-yet` reads "Timeline adjustments arrive with the next Estimator update.", and nothing is sent (`connectorHas` / `connectorCall` in `artifact/api.ts`; the web build's `api.ts` answers that no tool is listed).

### A4. Phase labels and week counts come from the returned timeline

`timelineOf(fe)` in `TimelineAdjust.tsx` reads total weeks, build weeks and the sprint count from `full_estimate.phases[]` and `full_estimate.sprints[]`, falling back to `derived` only when they are absent. Everything that shows weeks reads through it: the full estimate's figures (`fe-stat-total_weeks`, `fe-sprints`, `fe-build-weeks`), the workspace's price bar (`Studio.tsx`), the staffing plan's week columns and the timeline axis (`lastWeekOf` in `screens/Results.tsx`), the Explain panel, and the PS Quote view.

### A5. Staffing plan in a narrow window

Below 1200 px the staffing table's pinned Total and money columns scroll with the table instead of covering the week columns. The table's design is otherwise the app's own and is not changed.

## Part B. PS Quote (`artifact/redesign/PSQuote.tsx`, wired in `FullEstimate.tsx`)

Built:

- A button "PS Quote" (`ps-quote-open`, label from `PS_QUOTE_LABEL`), first in the full estimate's action bar. It is not a tab.
- Enabled only when `psQuoteState(revision, estimate)` allows: this is the latest revision, it is calculated, it is not stale, and no blocking gate is failing. Otherwise it is disabled and its tooltip gives the reason: "Revision N is the latest. Open it to prepare a PS Quote." / "Calculate the full estimate first." / "The lines changed since this was calculated. Recalculate first." / "The scope has checks to complete first (…)."
- It opens the view in place (`?view=psquote`; the tabs and the estimate body are hidden while it is open): `ps-quote-view`, the banner `ps-quote-banner` "Submission to Salesforce is not live yet.", a header with Back (`ps-quote-back`), Totals (`ps-quote-totals`), the Timeline (`ps-quote-timeline`, the same returned phases), and the staffing rows (`ps-quote-staffing`, `ps-quote-row-{row_key}`; cost rate and cost only for ADMIN and MARGIN_VIEWER).
- The view makes no call of any kind: no Salesforce, no submit, no write.

Not in scope until the owner gives the brief for it (places are marked by comments in `PSQuote.tsx`; do not build them now, and do not add controls for them): the opportunity search (`ps-quote-opportunity`), the quote settings (`ps-quote-settings`), and review and Submit (`ps-quote-submit`).

Your job on Part B: after Part C, confirm the view shows the adjusted timeline and the recalculated totals and rows exactly as the full estimate does, and that the button's enabled and disabled states still hold.

## Part C. Timeline adjustments in the back end and the connector

Agreed behaviour: a timeline adjustment recomputes the estimate the same way a staffing adjustment does. Adding one sprint rebuilds the whole staffing plan, and staffed hours, revenue, cost, contingency and margin are all recalculated.

### C1. Before you write code

1. Read how staffing adjustments work today and mirror that design wherever it fits: table `estimate.staffing_adjustment` (`db/migrations/0026_refined_estimate.sql`, including the frozen-revision trigger); the routes under `/api/revisions/{revision_id}/staffing-adjustments` in `backend/app/modules/estimates.py`, `_staffing_adjustments`, and the copy to a new revision; how the engine applies adjustments (`backend/app/engine/`, especially `timeline.py` and `staffing.py`) and `full_estimate.adjustments`.
2. Write the design as a new section of `PLAN.md` and stop for the owner's approval before changing the schema or the engine. With no adjustment the engine must still reproduce `handoff_v2/tests/v2_golden_expected.json` exactly.

### C2. What to build

- Storage: a new migration (never edit `schema.sql` or an existing migration) for a table such as `estimate.timeline_adjustment`: one row a revision and phase, with `delta_weeks`, `delta_sprints` (Build only), an optional `reason`, who and when. The same frozen-revision protection as `staffing_adjustment`. Rows are copied to a new revision.
- Meaning: `delta_weeks` is the phase's whole difference from the calculated timeline, not a step. Sending `+1` twice leaves the phase one week longer; `0` returns it to the calculated length. `delta_sprints` works the same on Build, in sprints of the rule set's sprint length. No rule constant is hard-coded.
- Phases: `pre` (Pre-Kick Off), `disc` (Discovery & Refinement), `s0` (Sprint 0), `build` (Build), `uat` (UAT), `train` (Training & Prep), `golive` (Go Live), `post` (Post Go-Live).
- Recalculation: setting or clearing an adjustment recalculates the revision in the same request, so the stored run is never stale because of it. Timeline adjustments are applied to the phases first, the staffing plan is built on the adjusted timeline, and hand staffing adjustments are applied after, as now. Decide in the plan what happens to a hand staffing adjustment whose week no longer exists or has moved phase.
- Refusals, each with a clear message and a code in `docs/ERROR_CODES.md` (by the generator): a phase below zero weeks; Build below one sprint (or below what the scoped build hours need, if the rules require it); `delta_sprints` on a phase other than Build; an unknown phase; a frozen or superseded revision; a revision with no calculation; a caller who does not own the estimate.
- The reason is optional.

### C3. Routes

- `GET /api/revisions/{revision_id}/timeline-adjustments`
- `PUT` (or `POST`) the same path with `{phase, delta_weeks?, delta_sprints?, reason?}`
- `DELETE` the same path to clear them all

Audit log and event stream as for staffing adjustments. Regenerate `docs/openapi.json`.

### C4. Connector tools (`backend/app/mcp/tools.py`, both in `LISTED`)

- `set_timeline_adjustment(revision_id, phase, delta_weeks?, delta_sprints?, reason?)`
- `clear_timeline_adjustments(revision_id)`

The page calls these names with exactly these arguments, and enables the control only when the connector lists both. Describe each plainly in a sentence or two (PLAN.md §71).

### C5. What the revision must return (the page shows these as they are)

- `full_estimate.phases[]`: `key`, `label`, `weeks`, `start_week`, `end_week`, already adjusted. A phase at zero weeks stays in the list with `weeks: 0`.
- `full_estimate.sprints[]`, already adjusted.
- `full_estimate.derived.total_weeks`, `build_weeks`, `sprints`: in agreement with the adjusted phases. Never calculated values in one place and adjusted values in another.
- `full_estimate.rows[]`, `totals` and the checks: recalculated on the adjusted timeline.
- `revision.timeline_adjustments[]`: `{phase, delta_weeks, delta_sprints, reason, adjusted_by, adjusted_at}`; empty when there are none.
- `full_estimate.adjustments.timeline`: `{base_total_weeks, total_weeks}`.
- `full_estimate.description` (How it was produced) says the timeline was adjusted, by how much and why.
- The estimates list's weeks, staffed hours and price reflect the adjusted run. The Excel export shows the adjusted timeline and names the adjustment.

### C6. The page, after the back end

- Regenerate `frontend/src/artifact/tools.ts`; add the two tool names to the `Estimator MCP` entry of `frontend/artifact.capabilities.json`; update `qa/artifact/walk.js`.
- Change a field name in `TimelineAdjust.tsx` only if the approved plan settles on a different name than C5. Do not redesign the bar.

## Part D. Build, checks, publish, commit

Build (in `frontend/`): `npx tsc --noEmit -p .`, then `npm run build:artifact` with `VITE_ESTIMATOR_CONNECTORS="Estimator MCP"`. The count of `NO_CONNECTOR` in `dist-artifact/index.html` must be 1. `npm run build` (the web app) must also pass.

Checks:

- Golden vectors pass exactly with no adjustment. `make db-gate` passes on a fresh database. The connector's, the pipeline's and the artifact walk's suites pass.
- New engine tests: one more sprint rebuilds the plan and every total; a week added to and taken from each phase; a zero-week phase; set then clear returns the calculated figures exactly; a delta is a whole difference, not a step.
- Route and connector tests: the two tools, each refusal, ownership, a frozen revision, the audit rows, the copy to a new revision.
- In the published page, on a calculated estimate, at a narrow window (about 800 px) and a wide one, in light and dark mode:
  1. Refine: sections in the order of A1; no Rates, no Rules.
  2. Full estimate: the how-to line, no overlapping phase names, "Adjust" on every phase; click Build, add one sprint; the bar, the staffing plan, staffed hours, revenue, cost and margin change together and match `get_revision`; Reset returns the original figures.
  3. A reason typed is saved and shown in How it was produced; no reason is accepted.
  4. PS Quote: disabled with the right reason on a stale revision and on one with a blocking gate; enabled on a fresh one; the view matches the full estimate and makes no call.
  5. Home, workspace, scope catalogue and Admin Console load.

Publish: back end first, then the page (the page enables the control only once the connector lists the tools). Declare the capabilities from `frontend/artifact.capabilities.json` on artifact `a8c2338c-3243-4921-90c0-f1b73b2ca2e3` (keep `Estimator MCP`, leave out `Estimator app`), then publish `dist-artifact/index.html` over it with `shared_live: "org"`.

Commit: record the change in `BUILD_LOG.md` and any deviation in `docs/qa/DEVIATIONS.md`. Commit to a branch and open a pull request. Do not deploy and do not push to `main` without being asked.

Report back: what changed and where, the plan section and its approval, test results, anything you stopped on, and the published artifact's version id.
