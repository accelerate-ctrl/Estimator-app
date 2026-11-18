# Review of P13: the description's paragraphs (commit 4f98d71)

Reviewed in a detached copy of `4f98d71` on database `estimator_qa`, against my independent calculation; no builder file
edited. 2026-11-18, time-boxed. Probe: `probes/p13/qa_probe_p13.py` (nine synthetic estimates, each as MARGIN_VIEWER and
as a plain estimator; the descriptions written beside the independent figures).

## Verdict: NO-GO, on four sentences of the text. The figures are right.

Every number in every paragraph I read equals my independent calculation. Four sentence patterns are false or
misleading on some estimates. All four are in `backend/app/modules/describe.py` and are text-only fixes; nothing in
the calculation, the export's figures or the payload's figures is affected. I can re-check a fix in minutes with the
same probe.

## Defects (each quoted exactly, with the estimate that shows it)

**T1 (medium). A build lane is named by the person who staffs it, as if that were the scope role.** With an Offshore or
Nearshore location, a Consultant lane is described as Developer or Config Specialist scope, and in Offshore both
lanes of a platform get the same name.
- D9 (Financial Services Cloud Developer 200, Consultant 100; Offshore), the Build hours entry: "Each is summed into
  the lane of its platform and role: Offshore Developer (Financial Services Cloud) 200 hours; Offshore Developer
  (Financial Services Cloud) 100 hours."
- D9, the Consultant lane: "It starts from the 100 hours of Offshore Developer scope on Financial Services Cloud, to be
  worked within the 6 build weeks." The scope lines say Consultant.
- D4 (Nearshore): "It starts from the 100 hours of Nearshore Config Specialist scope on Financial Services Cloud …"
- Cause: `role = f.role(first)` (the staffed resource) is used for the scope role in the lane sentence and in
  `_lane_name`. Suggested: "the 100 hours of Consultant scope on Financial Services Cloud, staffed by an Offshore
  Developer"; in the list, "Consultant (Financial Services Cloud) 100 hours".

**T2 (medium). "Part time" for a person staffed 40 hours a week.**
- D6 (Agentforce Developer 80, Experience Cloud Developer 79; Low): "The scope fills less than one person, so one person
  works part time, 40 hours a week for 2 weeks." 79 hours in 2 weeks rounds to 40 a week, a full week. Suggested, when
  the part-time rate equals the hours of a full week: "so one person is staffed for 40 hours a week for 2 weeks".

**T3 (low). One person written as several.**
- D2, D7: "1 person works full time through Build, at 40 hours a week each."
- D2: "After the last sprint the full-time people stay on at 20 hours a week together and the additional person at 10,
  from week 11 to week 16." (one full-time person). D7 the same with 20 and 15.

**T4 (low). Untrue where a line is excluded.**
- D4 (with a 16-hour Solution Architect line left out): "… the other scope lines are staffed by their own rules." The
  excluded line is staffed by no rule (the entry below it says so). Suggested: "the Change Management and Data Architect
  lines are staffed by their own rules", or the sentence only when every other line is staffed.

## What was checked

1. **Paragraphs on nine synthetic estimates** (`probes/p13/qa_probe_p13.py`), every statement and number against my
   independent calculation:
   - D1 two builders (Marketing Cloud Developer 960 at the 960 boundary, FSC Consultant 160; a gap week 17);
   - D2 a share held at 10 (13.75), one full-time person plus an additional part-time person;
   - D3 a lane with no post-build hours (Consultant 20 h: 5 a week for 4 weeks) and a lane 10 h over;
   - D4 five lanes, MuleSoft Developer and Consultant (gap week 10), the MuleSoft Data Architect, Change Management
     raised to the minimum, the assessment, an excluded line, High risk, Nearshore, one lane short and one over;
   - D5 Change Management capped at 40, the assessment cut by the project end (500 of 600), High complexity with a new
     logo, Offshore;
   - D6 the Low tier (no QA, no Technical Director), a platform under the Solution Architect minimum;
   - D7 a library Solution Architect item chosen as Developer and adjusted to 400 h (H11), staffing hand-adjusted (PM row,
     QA week 6), contingency ticked;
   - D8 every share above 40 (held at 40, RATIO_CAPPED), three builders, Large;
   - D9 Offshore, two lanes on one platform.
   Staffed hours and revenue of every estimate equal the independent calculation (D1 3,925 h / 905,375; D2 1,270 /
   295,100; D3 1,110 / 258,300; D4 2,280 / 454,600; D5 5,480 / 1,100,650; D6 1,060 / 258,200; D7 2,605 / 600,825, which is
   H11 + 190 h of PM at 255 − 20 h of QA at 85). Phases, weeks, lane rates and tails, shares and their rounding, the
   held-at-40 sentence (only the roles whose share is above 40), the assessment window, the CM cap and minimum, the
   library-hours comparison of D7 (1,030 h / 239,900, worked by hand), the contingency amounts: all true.
2. **Plain estimator:** in all nine, no cost key and no "cost" or "margin" word in the payload's text; the export's
   Description sheet contains neither word.
3. **Diff 4f98d71 against c40a87c:** application code: `backend/app/modules/describe.py` only. Otherwise tests
   (`test_description.py`, `test_refined_validation.py`), documents (BUILD_LOG, PLAN, docs 09, 12, 13, three QA
   reports), screenshots and the LT-01 artefacts under `handoff_v2/qa/run`. No database, frontend, engine or end-to-end
   file.
4. **V7:** `EXTREME_BUT_VALID` keeps the row "bands above the weekly maximum (V7)", which `test_qa_v7_rulings.py` reads
   and asserts as refused for the P5 reason; `ACCEPTED_EXTREMES` leaves it out, so `test_refined_validation.py` runs the
   phase-0 sets as accepted without a condition. Nothing is conditional or skipped, and if the row were removed my test
   would fail loudly (KeyError), not pass. Meaningful.

## Observations (no action needed for the push)

- No paragraph says that a library line counts as a role other than its own (D7: the 400 hours appear as "Developer
  scope" with no mention that the item is a Solution Architect item chosen as Developer).
- A gap week (a part-time person who stops before the last sprint and returns at the post-build level) is not stated;
  the weeks given are true.
- The shared-roles paragraph names each lane's weekly hours but not the share (25 %) or the total weekly build load.
- For two builders the builders paragraph does not say why one is not enough (D2: 330 hours, above the 320 one builder
  finishes).

## Not done

The CI-order run was stopped on the coordinator's instruction (the builder ran it; GitHub CI runs it on the push).
Real Excel.

---

# Re-review: the fix commit ad34c58, and the whole-build gate on it

Reviewed in a detached copy of `ad34c58` (the final head), database `estimator_qa`, every step in sequence
(`probes/whole_build.sh ad34c58`; `qa/release/rehearse.sh` on its own database `estimator_upgrade`). 2026-11-18.

## Verdict: GO for the push

## The fix

- `p13_text_check.py` on D1–D9: **14 of 14**. T1–T4 corrected, and the four additions present. I also read each new
  sentence against the independent calculation; all are true:
  - D9 (Offshore): "Developer (Financial Services Cloud) 200 hours; Consultant (Financial Services Cloud) 100 hours";
    "the 100 hours of Consultant scope on Financial Services Cloud, staffed by an Offshore Developer".
  - D6: "The scope fills one person, who works full time, 40 hours a week for 2 weeks."
  - D2, D7: "1 person works full time through Build, at 40 hours a week." and "the full-time person stays on at 20
    hours a week and the additional person at 10".
  - D4: "the other counted scope lines are staffed by their own rules, and the lines whose role the rules do not count
    by none."
  - O1 (D7): "On this estimate line 2 counts as Developer, not as its library role Solution Architect."
  - O2 (D1): "15 hours a week for 11 weeks, with no hours in week 17, the rest of Build"; D4 MuleSoft Consultant
    "with no hours in week 10".
  - O3: "50 hours in all … 10 hours (25 % of 50)"; D6 "the Solution Architect (Agentforce) 10 hours (25 % of 40)".
  - O4: "330 hours is above the 320 that 1 builder finishes within 4 sprints"; D8 "2,400 hours is above the 960 that 2
    builders finish within 6 sprints".
  - One wording point, not false: in D7 the new sentence sits between "the largest lane has 560 hours" and "That figure
    decides the size", so "That figure" no longer follows its number. Cosmetic; not a reason to hold the push.
- **Diff ad34c58 against 4f98d71.** Application files:
  - `backend/app/modules/describe.py` (the text);
  - `backend/app/engine/core.py`, which adds two optional inputs to the fact record: `part_time_gap_from_week` and
    `part_time_gap_to_week` on a lane row, and `smaller_team_*` on the builders fact. The index of the smaller rung
    reads `at = rung - 1`, then `ladder[at - 1]`, and is guarded for rung 1 and for no rung;
  - `backend/app/modules/calculation.py`, which adds `chosen_roles` to the fact record from `estimate_line`.
  - None of these writes a row, a week, an hour, a rate or a total. Every engine output figure is computed as before,
    and the fact record is not part of the input hash. The rest is tests (`test_description.py`, new
    `test_description_qa_p13.py`), document 11, BUILD_LOG and the LT-01 artefacts. Confirmed by the run below: every
    figure equals the files of record.

## The whole-build gate on ad34c58

| # | Step | Result |
|---|---|---|
| 1 | 0001 identical to the schema of record | identical |
| 2 | `make db-gate` | PHASE 0 GATE: PASSED on a fresh database |
| Q1 | Engine against the files of record, through the API | 54 cases (golden, edge, H1–H10), 0 differences. 29 cannot be entered as custom lines as written: unknown platform or role, a gate, or a chosen role (H11–H13, covered by Q2) |
| Q2 | P12 probe (H11, H12, H13 through a library line; refusals 422 ROLE_NOT_OFFERED, frozen 409; gsim.scope_item and snapshot unchanged) | 33 of 33 |
| Q3 | P13 probe: nine plain estimates, payload and Description sheet | 9 of 9 with no cost or margin text |
| Q4 | P13 text check (T1–T4, O1–O4) | 14 of 14 |
| Q5 | 17 exports recalculated in LibreOffice against the cached values, the app and the independent calculation (Offshore included) | 17 of 17 clean, 0 differences |
| Q6 | Plain-estimator exports (11 files) | no part with "cost", no hidden sheet |
| Q7 | P12 exports (H11 MV and plain, H12, H13; "Counts as" edited to H12) | OK |
| Q8 | Isolation gate names 0028's objects exactly | OK |
| 3 | backend suite | **2,512 passed, 0 skipped** |
| 4 | `make openapi-check` | matches |
| 5 | `make offering-gates` | all hard gates pass; sync confirmed |
| 6 | `db/measure_budgets.py` | 30 of 30 inside budget; v2 over budget: none |
| 7 | `tsc --noEmit` | clean |
| 8 | `vite build` | built |
| 9 | `make db-fresh migrate bootstrap seed` | exit 0 |
| 10 | `CI=true npx playwright test`, every specification | **84 passed** |
| 11 | `handoff_v2/qa/export/recalc.py` | 9 of 9 |
| 12 | `qa/release/rehearse.sh` | ALL CHECKS PASSED (53 PASS, 0 FAIL) |
| U1 | Upgrade from 2.0.0: database and estimates built by release 2.0.0 (13948ec) | PASSED |
| U2 | RUNBOOK §2b step 1 (migrate, roles, rule loader, grants, schema tests) | 0026, 0027, 0028 applied (3 applied); the WARNING; 29 grant checks; 16 rejections fired |
| U3 | Steps 2–8 | 3 of 3 calculations and 3 of 3 tries refused (409 RULES_NEED_PUBLISHING); 0 runs written in the window; publish v2.1.0 from v2.0.0, recalculated 3, skipped 0; recalculated figures as the files of record |
| U4 | 0028 on a 2.0.0 library line | every existing line has `chosen_role` NULL; Developer, Consultant and back give H11, H12, H13 exactly; gsim.scope_item unchanged |

Differences from CI: database `estimator_qa`; no `npm ci` or browser install.

On 4f98d71 the same run had reached step 5 before it was replaced by this one: backend suite 2,496 passed, 0 skipped;
openapi-check and offering-gates passed.

Not checked: real Excel; the screens by eye (only through the browser suite); Cloud Build and the deployed service;
rollback (the runbook says it is not rehearsed).
