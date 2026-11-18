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
