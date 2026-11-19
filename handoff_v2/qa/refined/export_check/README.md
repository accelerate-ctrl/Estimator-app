# Export check (QA): the restored release 2.0.0 export, with formulas

The owner rejected the nine-sheet export of P10 and asked for release 2.0.0's (b513bf0: Full Estimate, Summary, Phases,
Staffing, Lines traced), formatted as it was, without the Revenue or Cost by week rows, with formulas so that an edit
moves what depends on it.

- `make_expected.py` writes `export_cases.json`: five synthetic estimates (two lanes; MuleSoft, Change Management, the
  assessment and an excluded line at High risk, Nearshore; library lines at three Levels with an adjustment; a large
  three-builder estimate; High complexity, new logo, Offshore with the assessment cut by the project end). Per estimate:
  the sheets in order, the header rows, the cells that must be formulas, the figures from the independent calculation,
  and the totals after three edits worked out by hand there: (a) line 1's Resolved Hours +10; (b) the first staffing
  row's week-1 cell +5; (c) the Include contingency cell set to Yes and to No.
- `export_check.py` builds each estimate through the API as a plain estimator and as a Margin Viewer, exports it, checks
  the structure and the formulas, reads the figures (cached values as a note; values after a LibreOffice recalculation
  as the test), types the three edits into copies, recalculates them, and compares. A plain estimator's file must hold no
  cost. It refuses to run without `PGDATABASE` set, and never on `estimator`.

Negative control: against b513bf0's export itself (values, no formulas) every case fails on the formula checks and the
missing Include contingency cell, as it should.
