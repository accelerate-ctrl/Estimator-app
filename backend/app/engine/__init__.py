"""The version 2 estimating engine (handoff_v2/docs/11; PLAN.md §49).

A pure function: `run(lines, deal, params, rates)` → the full estimate. No database, clock or
randomness; `decimal.Decimal` throughout, quantised only where document 11 says. Every number
comes from `params` (`estimate.calculation_rule_version.params`, document 10 §4.1): no rule
constant lives in this package, and `tests/test_engine_no_constants.py` proves it.

Each step names the workbook cell it reproduces (Estimating_Rule_Model.xlsx, the only rule
authority, decision D-AUTH). The modules follow the document's steps:

    normalise.py   step A, platform normalisation and role keys          (document 11 §3)
    route.py       step B, one route per line                            (§4)
    timeline.py    steps C and D, lanes, size, tier, builders, phases    (§5, §6)
    staffing.py    steps E, F and G, rows, weeks, rates, totals          (§7, §8, §9)
    trace.py       step H, D15 line traceability                         (§10)
    facts.py       the fact record of the run                            (§11; PLAN.md §52.8)
    core.py        `run`, the contract of §1 and the output of §11
"""
from .core import run, Check, EngineResult  # noqa: F401
from .normalise import canon, role_key  # noqa: F401
