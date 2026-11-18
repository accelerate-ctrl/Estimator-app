"""QA (package P12 review): the three rule sets that test_refined_validation.py treats as "contested" (assumption V7 of the
QA draft), stated as the rulings that decided them, so that none of them is a skip.

The coordinator's ruling of the P2/P3 review (relayed from the owner; PLAN.md §53.5): the bands are one or more values,
strictly ascending, positive, and the highest is not above the weekly maximum P5 (rounding.max); a rule set whose phases
are all 0 weeks is valid, and the engine must not raise on it.

So:
- "bands above the weekly maximum (V7)" ([50, 100, 400]) is not an extreme valid rule set: validation must refuse it, on
  ratioRoles.bands. A skip expressed this as "if refused, nothing to test", which would also pass silently if validation
  stopped refusing it and the engine then staffed one person at 400 hours a week.
- the two phase-0 rule sets must be accepted, and the engine must run on every scope of the table. A skip on refusal
  would let a validator that wrongly refused them pass unnoticed.

With this file the rows can leave CONTESTED in test_refined_validation.py: the V7 row removed from EXTREME_BUT_VALID
(it is a refusal, asserted here) and the two phase-0 rows asserted as accepted (here and there); the suite then has no skip.
"""
import pytest

from refined_support import refined_params
from test_refined_validation import DEAL, EXTREME_BUT_VALID, SCOPES, _run_and_check, accepted, failures, refused

PHASES_ZERO = ("every phase 0 weeks", "every phase 0 weeks but the thresholds")


def test_bands_above_the_weekly_maximum_are_refused_not_skipped():
    params = refined_params(**EXTREME_BUT_VALID["bands above the weekly maximum (V7)"])
    refused(params, ("ratioRoles.bands",))
    text = " ".join(f.get("text", "") or f.get("message", "") or str(f) for f in failures(params))
    assert "P5" in text or "rounding.max" in text, text          # refused for the reason the ruling gives, not another


@pytest.mark.parametrize("name", PHASES_ZERO)
def test_a_rule_set_with_every_phase_at_0_weeks_is_accepted_and_the_engine_runs_on_every_scope(name):
    params = refined_params(**EXTREME_BUT_VALID[name])
    accepted(params)
    for scope_name, lines in SCOPES.items():
        for deal in ({**DEAL}, {"complexity": "High", "risk": "High", "newLogo": True, "location": "Offshore"}):
            _run_and_check(lines, deal, params)
