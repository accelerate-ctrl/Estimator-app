# Hand-off prompt: timeline adjustments in the back end and the connector

Paste everything below the line into a new session working in the `Estimator-app` repository.

---

You are working in the Zennify Estimator repository (`Estimator-app`). Read `CLAUDE.md` first and follow its order of authority, its non-negotiable rules and its definition of done.

## Goal

Let an estimator adjust the timeline of a calculated revision, phase by phase, and have the Estimator recalculate everything from it. The artifact's user interface for this is already built and live; it is waiting for the back end. Your job is the back end, the connector tools and the tests. Do not change the page except where section 6 says so.

Agreed behaviour (review of 10 December 2026): a timeline adjustment recomputes the estimate the same way a staffing adjustment does. Adding one sprint rebuilds the whole staffing plan, and staffed hours, revenue, cost, contingency and margin are all recalculated. The page never works any of this out: the back end calculates and the page shows what is returned.

## 1. Before you write code

1. Read how staffing adjustments work today and mirror that design wherever it fits:
   - table `estimate.staffing_adjustment` (migration `db/migrations/0026_refined_estimate.sql`), including the frozen-revision trigger;
   - the routes under `/api/revisions/{revision_id}/staffing-adjustments` in `backend/app/modules/estimates.py`, `_staffing_adjustments`, and how adjustments are copied to a new revision;
   - how the engine applies adjustments after it has produced the plan (`backend/app/engine/`, especially `timeline.py` and `staffing.py`), and `full_estimate.adjustments`.
2. Write the design as a new section of `PLAN.md` and stop for the owner's approval before changing the schema or the engine. `CLAUDE.md` requires this for any DDL change, and the engine must keep reproducing `handoff_v2/tests/v2_golden_expected.json` exactly when there is no adjustment.

## 2. What to build

**Storage.** A new migration (never edit `schema.sql` or an existing migration) for a table such as `estimate.timeline_adjustment`: one row a revision and phase, holding `delta_weeks`, `delta_sprints` (Build only), an optional `reason`, who and when. Same frozen-revision protection as `staffing_adjustment`. Copy the rows when a new revision is created, as staffing adjustments are.

**Meaning of the numbers.** `delta_weeks` is the phase's whole difference from the calculated timeline, not a step: sending `+1` twice leaves the phase one week longer, not two, and `0` returns the phase to the calculated length. `delta_sprints` works the same way on Build, in sprints of the rule set's sprint length. No rule constant is hard-coded: the sprint length and every limit come from `calculation_rule_version.params`.

**Phases.** Keys and labels as the revision already returns them: `pre` (Pre-Kick Off), `disc` (Discovery & Refinement), `s0` (Sprint 0), `build` (Build), `uat` (UAT), `train` (Training & Prep), `golive` (Go Live), `post` (Post Go-Live).

**Recalculation.** Setting or clearing an adjustment recalculates the revision in the same request, the way a staffing adjustment does, so the stored run is never stale because of it. The engine applies timeline adjustments to the phases first and then builds the staffing plan on the adjusted timeline; hand staffing adjustments are applied after that, as now. Decide and document in the plan what happens to a hand staffing adjustment whose week no longer exists or has moved to another phase.

**Validation, with clear refusals.** A phase cannot go below zero weeks. Build cannot go below one sprint, or below the sprints the scoped build hours need if the rules require that. Refuse `delta_sprints` on any phase but Build. Refuse an unknown phase, a frozen or superseded revision, a revision with no calculation, and a caller who does not own the estimate. Add the new codes to `docs/ERROR_CODES.md` by the generator.

**The reason is optional.** Accept an adjustment with or without one, as hours overrides are.

## 3. Routes

Mirror the staffing-adjustment routes:

- `GET /api/revisions/{revision_id}/timeline-adjustments`
- `PUT` (or `POST`) `/api/revisions/{revision_id}/timeline-adjustments` with body `{phase, delta_weeks?, delta_sprints?, reason?}`
- `DELETE /api/revisions/{revision_id}/timeline-adjustments` to clear them all

Record each change in the audit log and the event stream as staffing adjustments are. Regenerate `docs/openapi.json`.

## 4. Connector tools

Add two tools in `backend/app/mcp/tools.py` and include both in `LISTED`, so the connector lists them for a person:

- `set_timeline_adjustment(revision_id, phase, delta_weeks?, delta_sprints?, reason?)`
- `clear_timeline_adjustments(revision_id)`

The page calls these by name with exactly these arguments and only when the connector lists both. Until then it shows "Timeline adjustments arrive with the next Estimator update" and sends nothing, so the names and argument names must match. Describe each tool plainly in a sentence or two, as the other listed tools are (PLAN.md §71).

## 5. What the revision must return

The page reads only these, and shows them as they are:

- `full_estimate.phases[]` with `key`, `label`, `weeks`, `start_week`, `end_week`, already adjusted. A phase taken to zero weeks stays in the list with `weeks: 0`.
- `full_estimate.sprints[]`, already adjusted (the page shows their count on Build).
- `full_estimate.derived`: `total_weeks`, `build_weeks` and `sprints` must agree with the adjusted phases. Today's symptom was labels showing out-of-date week counts; do not return calculated values in one place and adjusted values in another.
- `full_estimate.rows[]`, `full_estimate.totals` and the checks: recalculated on the adjusted timeline.
- `revision.timeline_adjustments[]`: one entry a phase on record, `{phase, delta_weeks, delta_sprints, reason, adjusted_by, adjusted_at}`. Empty when there are none.
- `full_estimate.adjustments.timeline`: `{base_total_weeks, total_weeks}`, the calculated total beside the adjusted one. The page shows "calculated: N weeks" from `base_total_weeks`.
- `full_estimate.description` (How it was produced) must say that the timeline was adjusted, by how much and why, so the explanation never contradicts the bar.
- The estimates list's `total_weeks`, `staffed_hours` and price reflect the adjusted run. Say in the plan whether the list's `adjusted` flag also covers timeline adjustments.
- The Excel export shows the adjusted timeline and names the adjustment.

## 6. The page

The artifact's source is in `frontend/src/artifact/redesign/`. `TimelineAdjust.tsx` holds the clickable timeline bar and already calls the two tools and reads the fields in section 5. Do not redesign it. You may:

- regenerate `frontend/src/artifact/tools.ts` and add the two tool names to the `Estimator MCP` entry of `frontend/artifact.capabilities.json`;
- change a field name in `TimelineAdjust.tsx` only if the approved plan settles on a different name than section 5.

Then build with `VITE_ESTIMATOR_CONNECTORS="Estimator MCP"` and `npm run build:artifact` in `frontend/` (the count of `NO_CONNECTOR` in `dist-artifact/index.html` must be 1), declare the capabilities from `frontend/artifact.capabilities.json` on artifact `a8c2338c-3243-4921-90c0-f1b73b2ca2e3` (keep `Estimator MCP`, leave out `Estimator app`), and publish `dist-artifact/index.html` over that artifact with `shared_live: "org"`. Order of rollout: the back end first this time, then the page, because the page only enables the control once the connector lists the tools.

## 7. Tests and checks

- The golden vectors still pass exactly with no adjustment.
- New engine tests: one more sprint on Build rebuilds the plan and every total; a week added to and taken from each phase; zero-week phase; set then clear returns the run to the calculated figures exactly; `delta` is a whole difference, not a step.
- Route and connector tests for the two tools, each refusal, ownership, a frozen revision, the audit rows, and copy to a new revision.
- `make db-gate` passes on a fresh database; the connector's, the pipeline's and the artifact walk's suites pass. Update `qa/artifact/walk.js` so it knows the two tools.
- In the published artifact: open a calculated estimate, click Build in the timeline bar, add one sprint, and confirm the bar, the staffing plan, staffed hours, revenue, cost and margin all change together and match `get_revision`; click Reset and confirm the original figures return.

## 8. Rules

- No rule constant hard-coded. No change to a published rule set or rate card. The engine itself is not changed by an adjustment: the adjustment is an input applied to its result or its timeline step, as the approved plan defines.
- Cost and cost rates reach only ADMIN and MARGIN_VIEWER.
- Record the change in `BUILD_LOG.md`, and any deviation in `docs/qa/DEVIATIONS.md`.
- Do not deploy, and do not push to `main`, without being asked. Work on a branch and open a pull request.

## 9. Report back

What changed and where, the plan section and its approval, the test results, anything you stopped on, and the published artifact version id.
