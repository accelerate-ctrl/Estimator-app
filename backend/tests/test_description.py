"""P8 (PLAN.md §52.8, §53.4 P8): the description of how an estimate was reached.

`app.modules.describe` turns the stored fact record, with the run's phases and rows, into entries
grouped "Scope and size", "Timeline", "Roles" and "Price". It is a pure function of fixed
templates: no model call, no randomness, no clock.

What is proved here, on all 23 golden cases, all 47 edge cases and a few synthetic runs:

  1  every number, role, platform and phase named in an entry is among the facts the entry says it
     used, and every one of those facts is found, at the path it names, in the fact record or the
     run (the checker below is written from the contract and shares no code with the module);
  2  every derived value and every staffing row of the fact record is covered by exactly one entry;
  3  the same input gives the same entries, twice, and after a JSON round trip;
  4  every branch of the branch table of document 11 §11 is reached by some case, and the entry
     written for it carries the sentence of that branch (BRANCH_PHRASES, written from the table);
  5  a number, a role or a platform that is not in the facts fails the checker;
  6  no cost, cost rate or margin is in any text, and none is read;
  7  rows adjusted by hand and library lines with adjusted hours are named with the hours before
     and after (figures worked by hand in `refined_estimates.py`).

The expected figures of the worked estimate are those of `refined_estimates.py` (hand arithmetic)
and of the golden file; none is taken from the module under test.
"""
import ast
import copy
import json
import re
from decimal import Decimal as D
from pathlib import Path

import pytest

from app.engine import run
from app.modules import adjustments, describe, full_estimate

from conftest import TESTER, make_estimate
from engine_cases import EDGE_CASES, GOLDEN_CASES, RATES, lines_of
from refined_estimates import calculate as calculate_worked, worked_estimate
from refined_support import PARAMS, refined_params
from test_v2_api import MARGIN_VIEWER, margin_viewer  # noqa: F401 (fixture)

GROUPS = ["Scope and size", "Timeline", "Roles", "Price"]
LABELS = {"Inputs", "Rule", "Arithmetic", "What would change it", "What it drives", "Location"}
DERIVED_KEYS = ["build_hours", "size", "role_tier", "builders", "sprints"] + \
               [f"phase:{k}" for k in ("pre", "disc", "s0", "build", "uat", "train", "golive", "post")] + ["total_weeks", "contingency"]
HIDDEN = {"cost", "cost_rate", "margin", "margin_before_contingency"}
CASES = {**GOLDEN_CASES, **EDGE_CASES}


# ---------------- building a run ----------------

def settings_of(deal):
    return {"complexity": deal["complexity"], "risk": deal["risk"], "new_logo": deal["newLogo"], "location": deal["location"]}


def estimate_of(lines, deal, params=PARAMS, rates=RATES, cells=(), include_contingency=False):
    """The full estimate of a run as the application serves it, after the given adjusted cells."""
    result = run(lines, deal, params, rates)
    summary, _dropped, _checks = adjustments.apply(result, list(cells), params)
    return full_estimate.plain(full_estimate.from_engine(
        result, rule_version="synthetic", rate_card_version="synthetic", settings=settings_of(deal), params=params,
        adjustments=summary, include_contingency=include_contingency))


def case_estimate(case_id, **more):
    case = CASES[case_id]
    return estimate_of(lines_of(case), case["deal"], **more)


def entries_of(fe):
    return describe.of(fe)


WORKED_LINES = [{"id": "L1", "line_no": 1, "platform": "FSC", "role": "Developer", "hours": 320},
                {"id": "L2", "line_no": 2, "platform": "FSC", "role": "Consultant", "hours": 160}]
WORKED_DEAL = {"complexity": "Medium", "risk": "Medium", "newLogo": False, "location": "Onshore"}
# the rule set's aliases name the platform "FSC" in full before any rule runs (CLAUDE.md)
assert PARAMS["platforms"]["aliases"].get("fsc", PARAMS["platforms"]["aliases"].get("FSC")) == "Financial Services Cloud"


# ---------------- the checker (written from the contract, not from the module) ----------------

def resolve(fe, path):
    """The value at a fact's path. A list of entries is entered by an entry's key or row key,
    a plain list by position, and `#` is the number of items of a list."""
    node = fe
    for seg in path:
        if isinstance(node, list):
            if seg == "#":
                node = len(node)
            elif isinstance(seg, int):
                node = node[seg]
            else:
                node = next(x for x in node if isinstance(x, dict) and seg in (x.get("key"), x.get("row_key")))
        else:
            node = node[seg]
    return node


def same(a, b):
    if isinstance(a, bool) or isinstance(b, bool) or a is None or b is None:
        return a is b
    if isinstance(a, str) or isinstance(b, str):
        return a == b
    return D(str(a)) == D(str(b))


NUMBER = re.compile(r"\d[\d,]*(?:\.\d+)?")


def numbers_in(text):
    """(value, is a percentage) for each number written in the text."""
    out = []
    for m in NUMBER.finditer(text):
        token = m.group().rstrip(",")
        out.append((D(token.replace(",", "")), bool(re.match(r"\s?%", text[m.start() + len(token):]))))
    return out


def vocabulary(fe):
    """The roles, platforms and phases an entry could name: those of the rule set and of the run."""
    roles = set(PARAMS["staffing"]["roleNames"].values()) | set(PARAMS["scopeRoleLabels"].values()) \
        | {r["staffing_role"] for r in fe["rows"]} \
        | {name for lanes in PARAMS["locationMap"].values() for name in lanes.values()}
    platforms = set(PARAMS["platforms"]["canonical"]) | {l["normalized_platform"] for l in fe["lines"]} \
        | {r["platform_scope"] for r in fe["rows"]}
    phases = {p["label"] for p in fe["phases"]}
    return {w for w in roles | platforms | phases if w and w != "All"}


def texts_of(entry):
    return [entry["title"], entry["value"], entry["text"], *entry["notes"], *[t for _label, t in entry["working"]]]


def problems(entry, fe, vocab=None):
    """Everything in an entry that is not backed by the facts it names. Empty when the entry is sound."""
    out = []
    values = []
    for fact in entry["facts"]:
        path = fact["path"]
        if HIDDEN & {str(seg) for seg in path}:
            out.append(f"reads a hidden figure: {path}")
        try:
            found = resolve(fe, path)
        except (KeyError, IndexError, StopIteration, TypeError):
            out.append(f"no such fact: {path}")
            continue
        if not same(found, fact["value"]):
            out.append(f"fact {path} is {found!r}, the entry says {fact['value']!r}")
        values.append(fact["value"])
    strings = sorted((v for v in values if isinstance(v, str)), key=len, reverse=True)
    allowed = {D(str(v)) for v in values if isinstance(v, (int, float)) and not isinstance(v, bool)}
    for s in strings:
        allowed |= {n for n, _pct in numbers_in(s)}
    vocab = vocabulary(fe) if vocab is None else vocab
    for text in texts_of(entry):
        named = text.replace("Build hours", "build hours")          # the derived value's own name, not the Build phase
        for word in vocab:
            if re.search(rf"(?<![\w]){re.escape(word)}(?![\w])", named) and not any(word in s for s in strings):
                out.append(f"names {word!r} without a fact: {text!r}")
        bare = text
        for s in strings:
            bare = bare.replace(s, " ")
        for n, pct in numbers_in(bare):
            if not (n in allowed or (pct and n / 100 in allowed)):
                out.append(f"number {n}{' %' if pct else ''} without a fact: {text!r}")
    return out


def sentences(text):
    return len(re.findall(r"[.!?](?:\s|$)", text))


# ---------------- 1, 2: every case is sound and complete ----------------

@pytest.fixture(scope="module")
def described():
    out = {}
    for case_id in CASES:
        fe = case_estimate(case_id)
        out[case_id] = (fe, entries_of(fe))
    return out


def test_the_case_files_are_the_23_golden_and_47_edge_cases():
    assert len(GOLDEN_CASES) == 23 and len(EDGE_CASES) == 47 and len(CASES) == 70


@pytest.mark.parametrize("case_id", list(CASES))
def test_every_number_role_platform_and_phase_is_a_fact_of_the_run(described, case_id):
    fe, entries = described[case_id]
    vocab = vocabulary(fe)
    found = [f"{e['title']}: {p}" for e in entries for p in problems(e, fe, vocab)]
    assert not found, found[:10]


@pytest.mark.parametrize("case_id", list(CASES))
def test_every_derived_value_and_every_row_has_one_entry(described, case_id):
    fe, entries = described[case_id]
    covered = [key for e in entries for key in e["covers"]]
    record = fe["fact_record"]
    # CHANGED 2026-11-18 (PLAN §53.9 answer 9): a run that left scope hours out has one more derived fact, `scope_not_counted`
    derived = [e["key"] for e in record["derived"]]
    assert [k for k in derived if k != "scope_not_counted"] == DERIVED_KEYS
    assert ("scope_not_counted" in derived) == any(l["route"] == "excluded" for l in fe["lines"])
    # every derived value, every staffed row, and every role the rules could have staffed and did not
    assert sorted(covered) == sorted(derived + [e["key"] for e in record["rows"]] + [f"absent:{e['key']}" for e in record["absent"]])
    assert [e["key"] for e in record["rows"]] == [r["row_key"] for r in fe["rows"]]     # every staffed row has its facts


@pytest.mark.parametrize("case_id", list(CASES))
def test_the_shape_of_an_entry(described, case_id):
    _fe, entries = described[case_id]
    assert entries
    groups = [e["group"] for e in entries]
    assert set(groups) <= set(GROUPS) and groups == sorted(groups, key=GROUPS.index)          # grouped, in the fixed order
    assert {"Scope and size", "Timeline", "Price"} <= set(groups)
    assert len({e["key"] for e in entries}) == len(entries)
    for e in entries:
        assert set(e) == {"group", "key", "title", "value", "text", "notes", "working", "covers", "facts"}
        assert e["title"].strip() and e["value"].strip() and e["text"].strip()
        # CHANGED 2026-11-18 (P13, PLAN.md §53.9 answer 13): a short paragraph of two to five sentences, not a line
        assert 2 <= sentences(e["text"]) <= 5, (e["key"], e["text"])
        assert e["working"] and all(len(w) == 2 and w[0] in LABELS and w[1].strip() for w in e["working"]), e["working"]
        assert "Rule" in [w[0] for w in e["working"]]
        assert len([w[0] for w in e["working"]]) == len({w[0] for w in e["working"]})          # a label once
        json.dumps(e)                                                                          # plain JSON


# ---------------- 3: one run, one text ----------------

@pytest.mark.parametrize("case_id", ["G-T02", "G-LT01", "EC-05b", "EC-20", "EC-21", "EC-22"])
def test_the_same_input_gives_the_same_description(case_id):
    fe = case_estimate(case_id)
    first = entries_of(copy.deepcopy(fe))
    assert first == entries_of(copy.deepcopy(fe))
    assert json.dumps(first, sort_keys=True) == json.dumps(entries_of(json.loads(json.dumps(fe))), sort_keys=True)


def test_the_input_is_not_changed():
    fe = case_estimate("G-T02")
    before = json.dumps(fe, sort_keys=True)
    entries_of(fe)
    assert json.dumps(fe, sort_keys=True) == before


def test_the_module_calls_no_model_and_reads_no_clock_or_chance():
    tree = ast.parse(Path(describe.__file__).read_text())
    imported = {a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names} \
        | {n.module for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)}
    assert imported <= {"decimal", "re", "engine.timeline"}, imported                         # the engine's vocabulary; nothing that could call out
    used = {n.id for n in ast.walk(tree) if isinstance(n, ast.Name)} | {n.attr for n in ast.walk(tree) if isinstance(n, ast.Attribute)}
    assert not used & {"random", "datetime", "time", "now", "today", "uuid4", "urandom", "open", "eval", "exec", "__import__"}, used


# ---------------- 4: a sentence for each branch of document 11 §11 ----------------

# (kind of entry, branch) -> words the entry written for that branch carries. From the branch table.
BRANCH_PHRASES = {
    ("build_hours", "lanes"): "build lane", ("build_hours", "none"): "no build hours",
    ("size", "small"): "Small", ("size", "medium"): "Medium", ("size", "large"): "Large",
    ("role_tier", "complexity"): "complexity is the higher", ("role_tier", "size"): "size is the higher",
    ("role_tier", "equal"): "the same tier",
    ("builders", "rung"): "sets the build", ("builders", "none"): "no builder",
    ("sprints", "hours"): "hours decide", ("sprints", "rung_minimum"): "planned for at least", ("sprints", "none"): "no sprint",
    ("phase:pre", "standard"): "standard", ("phase:pre", "new_logo_high"): "new logo",
    ("phase:disc", "minimum"): "minimum", ("phase:disc", "half_the_sprints"): "half the",
    ("phase:s0", "standard"): "standard", ("phase:s0", "large"): "more than",
    ("phase:build", "sprints"): "sprints of", ("phase:build", "none"): "nothing to build",
    ("phase:uat", "discovery"): "matches", ("phase:uat", "discovery_plus_high"): "High complexity",
    ("phase:train", "small"): "or fewer", ("phase:train", "mid"): "between", ("phase:train", "large"): "more than",
    ("phase:golive", "fixed"): "fixed", ("phase:post", "fixed"): "fixed",
    ("total_weeks", "sum_of_the_phases"): "sum",
    ("contingency", "risk:Low"): "Low risk", ("contingency", "risk:Medium"): "Medium risk", ("contingency", "risk:High"): "High risk",
    ("lane", "full_time"): "full time", ("lane", "part_time_additional"): "additional", ("lane", "part_time_only"): "scope fills",   # CHANGED 2026-11-18 (QA review of P13, T2): at a full week the one person is full time
    ("lane", "+post_build"): "after the last sprint",
    ("shared", "share"): "nearest", ("shared", "share_held_at_the_highest_band"): "held at the highest",
    ("sa", "share"): "nearest", ("sa", "share_held_at_the_highest_band"): "held at the highest",
    # CHANGED 2026-11-18 (PLAN §53.9 answer 9): the three scoped branches of the Solution Architect are gone with decision D12
    ("scope_not_counted", "role_not_counted"): "a role the estimating rules do not count",
    ("cm", "spread"): "spread", ("cm", "capped"): "capped",
    ("daa", "fits"): "fits", ("daa", "truncated"): "ends before",
    ("fixed", "low"): "Low weekly level", ("fixed", "medium"): "Medium weekly level", ("fixed", "high"): "High weekly level",
}


def kind_of(key):
    if key in DERIVED_KEYS or key == "scope_not_counted":
        return key
    if key.startswith("lane:"):
        return "lane"
    if key.startswith("sa|"):
        return "sa"
    return {"pm": "shared", "ba": "shared", "qa": "shared", "damule": "shared", "cm": "cm", "daa": "daa", "pc": "fixed", "td": "fixed"}[key]


def branches_of(kind, branch):
    if kind == "builders" and branch.startswith("rung:"):
        return ["rung"]
    if kind == "lane":
        return [branch.replace("+post_build", "")] + (["+post_build"] if branch.endswith("+post_build") else [])
    return [branch]


def synthetic_branch_runs():
    """Runs for the branches the case files do not reach."""
    low = {"complexity": "Low", "risk": "Low", "newLogo": False, "location": "Onshore"}
    def line(i, platform, role, hours):
        return {"id": f"S{i}", "line_no": i, "platform": platform, "role": role, "hours": hours}
    return {
        # two lanes of three full-time people on one platform: a weekly load of 240, 25 % of it is 60, above the highest value
        "architect_held": estimate_of([line(1, "FSC", "Developer", 6000), line(2, "FSC", "Consultant", 6000)], low),
    }


def test_every_branch_of_the_table_is_reached_and_has_its_sentence(described):
    runs = {**{k: fe for k, (fe, _e) in described.items()}, **synthetic_branch_runs()}
    reached = set()
    for name, fe in runs.items():
        entries = entries_of(fe)
        by_cover = {key: e for e in entries for key in e["covers"]}
        for fact in fe["fact_record"]["derived"] + fe["fact_record"]["rows"]:
            kind = kind_of(fact["key"])
            entry = by_cover[fact["key"]]
            words = " ".join(texts_of(entry)).lower()
            for branch in branches_of(kind, fact["branch"]):
                assert (kind, branch) in BRANCH_PHRASES, f"a branch the table does not name: {kind} {branch}"
                reached.add((kind, branch))
                assert BRANCH_PHRASES[(kind, branch)].lower() in words, f"{name}: {fact['key']} took {branch!r}: {texts_of(entry)}"
    assert set(BRANCH_PHRASES) - reached == set(), sorted(set(BRANCH_PHRASES) - reached)


def test_two_branches_of_one_rule_are_told_differently():
    """Discovery at its minimum and at half the sprints; a share and a share held at the highest value."""
    def text(fe, key):
        return next(e for e in entries_of(fe) if key in e["covers"])["text"]
    masked = lambda s: NUMBER.sub("#", s)  # noqa: E731
    assert masked(text(case_estimate("G-T03"), "phase:disc")) != masked(text(case_estimate("G-T06"), "phase:disc"))
    assert masked(text(case_estimate("G-T03"), "pm")) != masked(text(case_estimate("EC-05b"), "pm"))


# ---------------- 5: the checker refuses what is not a fact ----------------

def test_an_injected_number_fails_the_checker():
    fe = case_estimate("G-T02")
    entries = entries_of(fe)
    assert not [p for e in entries for p in problems(e, fe)]
    for e in entries:
        tampered = {**e, "text": e["text"] + " It also adds 987,654 hours."}
        assert any("987654" in p for p in problems(tampered, fe)), e["title"]
    size = next(e for e in entries if "size" in e["covers"])
    assert "480" in " ".join(texts_of(size))
    changed = {**size, "text": size["text"].replace("480", "481"), "value": size["value"].replace("480", "481"),
               "working": [[label, t.replace("480", "481")] for label, t in size["working"]]}
    assert any("481" in p for p in problems(changed, fe))


def test_an_injected_role_platform_or_phase_fails_the_checker():
    fe = case_estimate("G-T02")
    total = next(e for e in entries_of(fe) if "total_weeks" in e["covers"])
    for word in ("Technical Director", "MuleSoft", "UAT"):
        if any(word in str(f["value"]) for f in total["facts"]):
            continue
        assert any(word in p for p in problems({**total, "text": total["text"] + f" The {word} decides it."}, fe)), word


def test_a_fact_that_is_not_in_the_run_fails_the_checker():
    fe = case_estimate("G-T02")
    entry = entries_of(fe)[0]
    wrong_value = {**entry, "facts": [{**entry["facts"][0], "value": 123456}, *entry["facts"][1:]]}
    assert any("the entry says" in p for p in problems(wrong_value, fe))
    wrong_path = {**entry, "facts": [{"path": ["fact_record", "derived", "no_such_value", "inputs", "x"], "value": 1}, *entry["facts"]]}
    assert any("no such fact" in p for p in problems(wrong_path, fe))


# ---------------- 6: no cost, no margin ----------------

@pytest.mark.parametrize("case_id", list(CASES))
def test_no_cost_cost_rate_or_margin_in_any_text(described, case_id):
    fe, entries = described[case_id]
    for e in entries:
        assert not re.search(r"\bcosts?\b|\bmargins?\b", " ".join(texts_of(e)), flags=re.I), texts_of(e)
        assert not [f for f in e["facts"] if HIDDEN & {str(s) for s in f["path"]}]


def test_the_description_is_the_same_with_and_without_the_cost_figures():
    fe = case_estimate("G-LT01")
    stripped = json.loads(json.dumps(fe))
    for r in stripped["rows"]:
        r.pop("cost"), r.pop("cost_rate")
    for l in stripped["lines"]:
        l.pop("cost")
    for k in ("cost", "margin", "margin_before_contingency"):
        stripped["totals"].pop(k)
    assert entries_of(stripped) == entries_of(fe)


@pytest.mark.parametrize("case_id", list(CASES))
def test_a_reader_is_shown_names_never_internal_values(described, case_id):
    """The role tier is Low, Medium or High, never a number; no phase key, row key or branch name is shown."""
    fe, entries = described[case_id]
    internal = {e["branch"] for e in fe["fact_record"]["derived"] + fe["fact_record"]["rows"] if "_" in e["branch"] or ":" in e["branch"]} \
        | {e["key"] for e in fe["fact_record"]["rows"] if "|" in e["key"] or ":" in e["key"]} | {"phase:", "golive", "damule"}
    for e in entries:
        said = " ".join(texts_of(e))
        assert not re.search(r"\btier,? \d", said) and not re.search(r"\brung\b", said), said
        assert not [word for word in internal if word in said], said


def test_the_role_tier_is_written_by_its_name():
    """EC-08: High complexity on a Small scope, so the complexity sets the tier. G-T06: Low complexity on 2,000 build hours."""
    by = {key: e for e in entries_of(case_estimate("EC-08")) for key in e["covers"]}
    assert by["role_tier"]["value"] == "Small · High" and "the role tier is High" in by["role_tier"]["text"]
    assert ["Inputs", "Build hours 100; complexity High; size Small."] in by["role_tier"]["working"]
    assert "the role tier is High, above the lowest" in by["qa"]["text"]
    large = {key: e for e in entries_of(case_estimate("G-T06")) for key in e["covers"]}
    assert large["role_tier"]["value"] == "Large · High" and "size is the higher" in large["role_tier"]["text"]


# ---------------- the sentences are true: each claim recomputed from the rule (QA review of P8, D1 to D5) ----------------

LOW = {"complexity": "Low", "risk": "Low", "newLogo": False, "location": "Onshore"}


def line(i, platform, role, hours):
    return {"id": f"T{i}", "line_no": i, "platform": platform, "role": role, "hours": hours}


def entry_of(fe, key):
    return next(e for e in entries_of(fe) if key in e["covers"] or e["key"] == key)


def working(entry, label):
    return next(text for name, text in entry["working"] if name == label)


@pytest.mark.parametrize("hours, sprints, complexity, discovery, uat, sentence", [
    # 960 h on one lane: 2 builders, 960 ÷ 160 = 6 sprints. Discovery = max(2, 6 // 2) = 3. UAT = Discovery, + 1 at High.
    (960, 6, "Medium", 3, 3, "UAT matches Discovery & Refinement: 3 weeks."),
    (960, 6, "High", 3, 4, "UAT is 4 weeks: the 3 of Discovery & Refinement plus 1 for High complexity."),
    # 2,000 h: 3 builders, 2,000 ÷ 240 rounded up = 9 sprints. Discovery = max(2, 9 // 2) = 4.
    (2000, 9, "Medium", 4, 4, "UAT matches Discovery & Refinement: 4 weeks."),
    (2000, 9, "High", 4, 5, "UAT is 5 weeks: the 4 of Discovery & Refinement plus 1 for High complexity."),
    # 320 h: 4 sprints, Discovery at its minimum of 2
    (320, 4, "Medium", 2, 2, "UAT matches Discovery & Refinement: 2 weeks."),
])
def test_uat_is_described_by_the_length_discovery_actually_has(hours, sprints, complexity, discovery, uat, sentence):
    fe = estimate_of([line(1, "FSC", "Developer", hours)], {**LOW, "complexity": complexity})
    weeks = {p["key"]: p["weeks"] for p in fe["phases"]}
    assert (fe["derived"]["sprints"], weeks["disc"], weeks["uat"]) == (sprints, discovery, uat)          # the run is the one worked above
    entry = entry_of(fe, "phase:uat")
    assert sentence in entry["text"] and "minimum" not in entry["text"].split("Training")[0]
    assert working(entry, "Rule").startswith("UAT matches Discovery & Refinement")
    assert working(entry, "Inputs") == f"Discovery & Refinement {discovery} weeks; {sprints} sprints."
    fact = next(e for e in fe["fact_record"]["derived"] if e["key"] == "phase:uat")
    assert fact["inputs"]["discovery_weeks"] == discovery and "phases.discoveryMinWeeks" not in fact["params"]
    assert not problems(entry, fe)


@pytest.mark.parametrize("scoped, weekly, staffed, said, worked", [
    # 19 weeks. 28 ÷ 19 = 1.47, under the 5-hour minimum: 5 a week, 95 hours
    (28, 5, 95, "raised to 5 hours a week: 95 hours are staffed against the 28 scoped",
     "100 % of 28 hours ÷ 19 weeks, raised to the minimum of 5 hours a week, is 5 hours a week. 5 × 19 = 95 hours."),
    # 152 ÷ 19 = 8, the nearest 5 is 10: 190 hours
    (152, 10, 190, "Rounded to the nearest 5 hours that is 10 hours a week: 190 hours are staffed against the 152 scoped",
     "100 % of 152 hours ÷ 19 weeks, rounded to the nearest 5 hours, is 10 hours a week. 10 × 19 = 190 hours."),
    # 190 ÷ 19 = 10 exactly
    (190, 10, 190, "That is 10 hours a week: 190 hours are staffed against the 190 scoped",
     "100 % of 190 hours ÷ 19 weeks, with no rounding needed, is 10 hours a week. 10 × 19 = 190 hours."),
    # 950 ÷ 19 = 50, above the 40-hour maximum: 760 hours
    (950, 40, 760, "capped at 40 hours a week: 760 hours are staffed against the 950 scoped",
     "100 % of 950 hours ÷ 19 weeks, capped at the maximum of 40 hours a week, is 40 hours a week. 40 × 19 = 760 hours. 190 scoped hours are not staffed."),   # the last sentence added 2026-11-18 (item D)
])
def test_change_management_is_described_by_what_is_staffed(scoped, weekly, staffed, said, worked):
    fe = estimate_of([line(1, "FSC", "Developer", 320), line(2, "Change Management", "Change Management Consultant", scoped)], LOW)
    row = next(r for r in fe["rows"] if r["row_key"] == "cm")
    assert fe["derived"]["total_weeks"] == 19 and row["hours"] == staffed and set(row["weekly_hours"]) == {weekly}
    entry = entry_of(fe, "cm")
    assert said in entry["text"] and working(entry, "Arithmetic") == worked
    assert not problems(entry, fe)


def test_scope_hours_the_rules_do_not_count_are_described_with_why_and_what_to_do():
    """REPLACES the two tests of a scoped Architect (2026-11-18, PLAN.md §53.9 answer 9: decision D12 is removed). 19 weeks. A Solution
    Architect line of 100 hours on a platform with no lane and an Architect line of 40 on the build platform: 140 hours on 2 lines are
    in no calculation. The only Solution Architect row is the share, 25 % of 40 = 10 a week, 190 hours, the same as without the lines."""
    fe = estimate_of([line(1, "FSC", "Developer", 320), line(2, "Marketing Cloud", "Solution Architect", 100),
                      line(3, "FSC", "Architect", 40)], LOW)
    rows = {r["row_key"]: r["hours"] for r in fe["rows"]}
    assert "sa|Marketing Cloud" not in rows and rows["sa|Financial Services Cloud"] == 190
    assert rows == {r["row_key"]: r["hours"] for r in estimate_of([line(1, "FSC", "Developer", 320)], LOW)["rows"]}
    entry = entry_of(fe, "scope_not_counted")
    assert (entry["group"], entry["title"], entry["value"]) == ("Scope and size", "Scope hours not in the estimate", "140 hours")
    assert entry["text"] == (
        "2 scope lines carry a role the estimating rules do not count, so their 140 hours are in no part of this estimate: not the build hours, "
        "the timeline, the staffing or the price. "
        "The rules count only Developer, Consultant, Change Management Consultant and Data Architect scope hours. "
        "A Solution Architect is staffed from the platform's build hours, at 25 % of the weekly build load, not from scope lines.")
    assert working(entry, "What would change it") == ("The role on the line changed to Developer, Consultant, Change Management Consultant or "
                                                      "Data Architect: its hours then enter the estimate under that role's rule.")
    assert not [p for e in entries_of(fe) for p in problems(e, fe)]
    # one line: the singular; no such line: no entry
    one = entry_of(estimate_of([line(1, "FSC", "Developer", 320), line(2, "FSC", "Architect", 40)], LOW), "scope_not_counted")
    assert one["text"].startswith("1 scope line carries a role the estimating rules do not count, so its 40 hours are in no part")
    assert "Solution Architect" not in one["text"]              # QA review of P10b, F3: said only where a line left out names that role
    assert all("scope_not_counted" not in e["covers"] for e in entries_of(estimate_of([line(1, "FSC", "Developer", 320)], LOW)))
    # the names and the percentage are the rule set's: a rule set that says 30 % and calls the role otherwise says so
    other = json.loads(json.dumps(PARAMS))
    other["ratioRoles"]["solutionArchitectPct"] = 0.3
    other["staffing"]["roleNames"]["solutionArchitect"] = "Platform Architect"
    said = entry_of(estimate_of([line(1, "FSC", "Developer", 320), line(2, "FSC", "Platform Architect", 40)], LOW, params=other), "scope_not_counted")["text"]
    assert "A Platform Architect is staffed from the platform's build hours, at 30 % of the weekly build load" in said


def test_the_assessment_is_described_by_what_is_staffed():
    """50 hours at 20 a week in whole weeks: 3 weeks, 60 hours staffed for 50 scoped."""
    fe = estimate_of([line(1, "FSC", "Developer", 320), line(2, "Data Migration", "Data Architect", 50)], LOW)
    assert next(r for r in fe["rows"] if r["row_key"] == "daa")["hours"] == 60
    entry = entry_of(fe, "daa")
    assert "60 hours are staffed against the 50 scoped." in entry["text"]
    assert working(entry, "Arithmetic") == "50 hours ÷ 20 a week, rounded up, is 3 weeks; 3 × 20 = 60 hours."
    assert not problems(entry, fe)


def test_a_lane_that_staffs_more_than_scoped_says_so_and_why():
    """200 h: 1 builder, 3 sprints, 6 build weeks. No full-time person (200 < 240). 200 ÷ 6 = 33.3, the nearest 5 is 35;
    200 ÷ 35 = 5.7, so 6 weeks: 210 hours, 10 more than scoped. After Build: half of 35 is 17.5, the nearest 5 (half up) is 20."""
    fe = estimate_of([line(1, "FSC", "Developer", 200)], LOW)
    lane = next(l for l in fe["lanes"])
    assert (lane["allocated"], lane["variance"], lane["part_time_rate"], lane["part_time_weeks"], lane["pt_tail"]) == (210, 10, 35, 6, 20)
    entry = entry_of(fe, "lane:Financial Services Cloud|developer|pt")
    said = " ".join(texts_of(entry))
    assert "210 of the 200" not in said
    assert working(entry, "Arithmetic") == ("The 200 hours: 35 hours a week for 6 weeks = 210 hours. Staffed in Build: 210 hours against 200 scoped. "
                                            "The part-time figure moves in steps of 5 hours a week and in whole weeks, which staffs 10 hours more than scoped.")
    # weeks: 1 + 2 + 1 + 6 = Build ends in week 10; 2 + 1 + 1 + 2 after it: weeks 11 to 16
    assert "After the last sprint that person stays on at 20 hours a week, from week 11 to week 16." in entry["text"]
    assert not problems(entry, fe)


def test_a_lane_with_a_shortfall_says_how_many_hours_are_unstaffed_and_reconciles_the_builders():
    """2,000 h: 3 builders, 9 sprints, 18 build weeks. 2,000 ÷ (40 × 18) = 2 full-time people, 1,440 hours. The remaining 560:
    31.1 a week, the nearest 5 is 30, for 18 weeks = 540. Staffed 1,980, 20 unstaffed. After Build: 2 × 20 = 40 and 15.
    Weeks: 1 + 4 + 2 + 18 = Build ends in week 25; 4 + 3 + 1 + 2 after it: weeks 26 to 35."""
    fe = estimate_of([line(1, "FSC", "Developer", 2000)], LOW)
    assert (fe["derived"]["builders"], fe["derived"]["total_weeks"], fe["lanes"][0]["allocated"], fe["lanes"][0]["variance"]) == (3, 35, 1980, -20)
    entry = entry_of(fe, "lane:Financial Services Cloud|developer|ft")
    # CHANGED 2026-11-18 (P13): the paragraph starts from the lane's scope and ends with what it was staffed for
    assert entry["text"] == ("It starts from the 2,000 hours of Developer scope on Financial Services Cloud, to be worked within the 18 build weeks. "
                             "2 people work full time through Build, at 40 hours a week each. One additional person works part time, "
                             "30 hours a week for 18 weeks. After the last sprint the full-time people stay on at 40 hours a week together "
                             "and the additional person at 15, from week 26 to week 35. "
                             "In Build the lane is staffed for 1,980 hours, 20 hours short of its scope.")
    assert working(entry, "Arithmetic") == (
        "2 × 40 hours × 18 build weeks = 1,440 hours. The remaining 560 hours: 30 hours a week for 18 weeks = 540 hours. "
        "Staffed in Build: 1,980 hours against 2,000 scoped. The part-time figure moves in steps of 5 hours a week and in whole weeks, "
        "which leaves 20 hours unstaffed.")
    assert "The timeline's 3 builders set how long Build is; the people on this lane are what its own hours need in that time." in working(entry, "Inputs")
    assert "LANE_SHORTFALL" in [c["code"] for c in fe["checks"]]
    assert not problems(entry, fe)


def test_the_builders_are_told_in_words_with_the_next_threshold_of_this_run():
    """One builder finishes up to 1 × 80 × 4 = 320 hours within 4 sprints; 961 h needs the largest team, 3 builders, at least 6 sprints."""
    one = entry_of(estimate_of([line(1, "FSC", "Developer", 320)], LOW), "builders")
    assert "1 builder can finish up to 320 hours within 4 sprints, so no second builder is added." in one["text"]
    assert working(one, "What would change it") == "More than 320 hours in the largest lane brings in 2 builders."
    assert working(one, "Arithmetic") == "320 ÷ (1 × 80), rounded up, is 4 sprints."
    three = entry_of(estimate_of([line(1, "FSC", "Developer", 961)], LOW), "builders")
    assert "the largest team of the rule set, 3 builders, is used." in three["text"]
    assert "The hours alone would need 5 sprints, but a team of 3 is planned for at least 6, so 6 sprints apply." in three["text"]   # 961 ÷ 240 = 4.004


def test_the_size_names_its_boundaries_and_what_it_drives():
    size = entry_of(estimate_of(WORKED_LINES, WORKED_DEAL), "size")
    assert working(size, "What would change it").startswith("Fewer than 400 build hours would make the project Small; more than 1,200 would make it Large.")
    assert working(size, "What it drives") == "The weekly hours of the fixed roles, and whether QA is staffed."
    small = entry_of(estimate_of([line(1, "FSC", "Developer", 320)], LOW), "size")
    assert working(small, "What would change it").startswith("400 build hours or more would make the project Medium.")
    large = entry_of(estimate_of([line(1, "FSC", "Developer", 2000)], LOW), "size")
    assert working(large, "What would change it").startswith("1,200 build hours or fewer would make the project Medium.")


def test_a_role_the_rules_could_have_staffed_and_did_not_is_explained():
    # Low complexity on a Small scope: role tier Low, so no QA and no Technical Director (0 hours a week at Low)
    low = estimate_of([line(1, "FSC", "Developer", 320)], LOW)
    assert {r["row_key"] for r in low["rows"]} & {"qa", "td"} == set()
    # CHANGED 2026-11-18 (P13): each now a short paragraph, its first sentence as before
    assert entry_of(low, "absent:qa")["text"] == ("There is no Offshore QA Engineer because the role tier is Low, the lowest. Here the chosen "
                                                  "complexity and the size both give that tier, so the role has no hours and no price in this estimate.")
    assert entry_of(low, "absent:td")["text"] == ("There is no Technical Director at the Low role tier: the rule set gives the role no hours there. "
                                                  "So the role is left out of the staffing plan and the price of this estimate.")
    # a platform under 80 build hours, and MuleSoft: no Solution Architect for either
    three = estimate_of([line(1, "FSC", "Developer", 320), line(2, "Experience Cloud", "Consultant", 60), line(3, "MuleSoft", "Developer", 100)], LOW)
    assert [r["row_key"] for r in three["rows"] if r["row_key"].startswith("sa|")] == ["sa|Financial Services Cloud"]
    architects = entry_of(three, "absent:sa")
    assert architects["text"] == ("Experience Cloud has fewer than 80 build hours, so no Solution Architect is staffed for it. "
                                  "MuleSoft has no Solution Architect by rule. Each platform's build is checked on its own, so the "
                                  "Solution Architect staffed elsewhere is unchanged, and no hours of the role are priced for these platforms.")
    assert working(architects, "Inputs") == "Experience Cloud: 60 build hours."
    # MuleSoft with Consultant hours only: no Data Architect, which follows Developer hours
    mule = estimate_of([line(1, "FSC", "Developer", 320), line(2, "MuleSoft", "Consultant", 120)], LOW)
    assert "damule" not in {r["row_key"] for r in mule["rows"]}
    assert entry_of(mule, "absent:damule")["text"] == ("MuleSoft has Consultant hours only, 120, and its Data Architect follows Developer hours, "
                                                      "so none is staffed. The Consultant hours on MuleSoft are still built and priced in their own lane.")
    # the workbook example staffs them all: nothing is absent
    assert estimate_of(WORKED_LINES, WORKED_DEAL)["fact_record"]["absent"] == []
    for fe in (low, three, mule):
        assert not [p for e in entries_of(fe) for p in problems(e, fe)]


# ---------------- the worked estimate, against hand arithmetic ----------------

def test_the_worked_estimate_reads_as_worked_by_hand():
    """FSC Developer 320 h and Consultant 160 h, Medium complexity and risk, existing client, Onshore
    (`refined_estimates.py`): 480 build hours, Medium, 1 builder, 4 sprints, 19 weeks, revenue 527,625,
    contingency 5 % = 26,381.25."""
    fe = estimate_of(WORKED_LINES, WORKED_DEAL)
    assert D(str(fe["totals"]["revenue"])) == D(527625) and fe["derived"]["total_weeks"] == 19     # the run is the worked one
    by = {key: e for e in entries_of(fe) for key in e["covers"]}
    assert by["build_hours"]["title"] == "Build hours" and by["build_hours"]["value"] == "480 hours"
    assert by["size"] is by["role_tier"] and by["size"]["title"] == "Size and role tier" and "Medium" in by["size"]["value"]
    assert by["builders"] is by["sprints"] and by["builders"]["value"].startswith("1 builder, 4 sprints")
    assert by["phase:pre"] is by["phase:disc"] is by["phase:s0"] and by["phase:pre"]["value"] == "1, 2 and 1 weeks"
    assert by["phase:uat"] is by["phase:train"] and by["phase:uat"]["value"] == "2 and 2 weeks"
    assert by["total_weeks"]["title"] == "Total length" and by["total_weeks"]["value"] == "19 weeks"
    assert ["Arithmetic", "1 + 2 + 1 + 8 + 2 + 2 + 1 + 2 = 19 weeks."] in by["total_weeks"]["working"]
    assert by["pm"] is by["ba"] is by["sa|Financial Services Cloud"] and by["pm"]["value"] == "Shared roles"
    assert by["pm"]["title"] == "Project Manager, Business Analyst Consultant, Solution Architect"
    shared = " ".join(texts_of(by["pm"]))
    assert "25 % of 60 = 15" in shared and "10, 20 or 40" in shared and "20 hours a week" in shared
    assert by["qa"]["title"] == "Offshore QA Engineer" and "week 5" in " ".join(texts_of(by["qa"]))
    assert by["pc"] is by["td"] and by["pc"]["title"] == "Principal Consultant, Technical Director"
    lanes = [e for e in entries_of(fe) if e["key"].startswith("lane:")]
    assert [e["title"] for e in lanes] == ["Developer (Financial Services Cloud)", "Consultant (Financial Services Cloud)"]
    assert by["contingency"]["title"] == "Contingency" and by["contingency"]["value"] == "Not included"
    assert "$26,381.25" in by["contingency"]["text"] and "would add" in by["contingency"]["text"]
    revenue = next(e for e in entries_of(fe) if e["key"] == "revenue")
    assert revenue["group"] == "Price" and revenue["value"] == "$527,625"
    assert [w for w in revenue["working"] if w[0] == "Location" and "Onshore" in w[1]]


def test_the_contingency_entry_follows_the_tick():
    ticked = next(e for e in entries_of(estimate_of(WORKED_LINES, WORKED_DEAL, include_contingency=True)) if e["key"] == "contingency")
    assert ticked["value"] == "5 % · $26,381.25" and "adds $26,381.25" in ticked["text"] and "would add" not in ticked["text"]


def test_the_location_names_who_builds():
    fe = estimate_of(WORKED_LINES, {**WORKED_DEAL, "location": "Nearshore"})
    assert not [p for e in entries_of(fe) for p in problems(e, fe)]
    lanes = [e for e in entries_of(fe) if e["key"].startswith("lane:")]
    # CHANGED 2026-11-18 (QA review of P13, T1): a lane is named by its scope role; the resource that staffs it is said in its paragraph
    assert [e["title"] for e in lanes] == ["Developer (Financial Services Cloud)", "Consultant (Financial Services Cloud)"]
    assert "staffed by a Nearshore Config Specialist" in lanes[1]["text"] and "staffed by a Nearshore Developer" in lanes[0]["text"]
    assert all([w for w in e["working"] if w[0] == "Location" and "Nearshore" in w[1]] for e in lanes)


# ---------------- 7: adjusted rows and adjusted library lines ----------------

def cell(row_key, week_no, hours):
    return {"row_key": row_key, "week_no": week_no, "hours": D(hours), "adjusted_by": "tester@example.com", "adjusted_at": None}


def test_an_adjusted_row_is_named_with_the_hours_before_and_after():
    """The Project Manager is 20 hours a week for 19 weeks = 380 hours by the rules. Weeks 1 and 2 taken
    to 30 hours: 380 + 20 = 400 hours, in 2 weeks. QA, 300 hours, has week 5 taken to 0: 280 hours, 1 week."""
    fe = estimate_of(WORKED_LINES, WORKED_DEAL, cells=[cell("pm", 1, 30), cell("pm", 2, 30), cell("qa", 5, 0)])
    entries = entries_of(fe)
    assert not [p for e in entries for p in problems(e, fe)]
    by = {key: e for e in entries for key in e["covers"]}
    assert by["pm"]["notes"] == ["Project Manager: adjusted by hand in 2 weeks, 380 → 400 hours."]
    assert by["qa"]["notes"] == ["Offshore QA Engineer: adjusted by hand in 1 week, 300 → 280 hours."]
    assert by["pc"]["notes"] == [] and by["build_hours"]["notes"] == []
    revenue = next(e for e in entries if e["key"] == "revenue")
    # 527,625 by the rules; + 20 h × 255 for the Project Manager, − 20 h × 85 for QA = 531,025
    assert revenue["value"] == "$531,025" and revenue["notes"] == ["Hand adjustments moved it from $527,625."]


def test_a_row_adjusted_to_nothing_is_still_described():
    """Every week of QA (weeks 5 to 19) taken to 0: the row leaves the plan and its entry stays."""
    fe = estimate_of(WORKED_LINES, WORKED_DEAL, cells=[cell("qa", w, 0) for w in range(5, 20)])
    assert "qa" not in [r["row_key"] for r in fe["rows"]]
    entries = entries_of(fe)
    qa = next(e for e in entries if "qa" in e["covers"])
    assert qa["title"] == "Offshore QA Engineer"
    assert qa["notes"] == ["Offshore QA Engineer: adjusted by hand in 15 weeks, 300 → 0 hours."]
    assert not [p for e in entries for p in problems(e, fe)]


def test_library_lines_with_hours_set_by_hand_are_named_with_both_figures_the_reason_and_the_effect():
    """The calculation stores, under `line_adjustments`, each library line whose hours were set by hand
    and the estimate by the rules at the library's hours (document 11 §11). The figures here are
    made up; the description only reads them."""
    fe = estimate_of(WORKED_LINES, WORKED_DEAL)
    assert not [e for e in entries_of(fe) if e["key"] == "adjusted_lines"]                      # nothing set by hand: no entry
    fe["fact_record"]["line_adjustments"] = {
        "lines": [{"line_id": "L1", "line_no": 1, "name": "Referral routing 2", "library_hours": 240, "hours": 320,
                   "reason": "Client asked for 2 more flows"},
                  {"line_id": "L2", "line_no": 2, "name": "Page layouts", "library_hours": 200, "hours": 160, "reason": None}],
        "without": {"scope_hours": 440, "staffed_hours": 2000, "revenue": 450000, "total_weeks": 16},
        "with": {"scope_hours": 480, "staffed_hours": 2320, "revenue": 527625, "total_weeks": 19}}
    entries = entries_of(fe)
    entry = next(e for e in entries if e["key"] == "adjusted_lines")
    assert entry["group"] == "Scope and size" and entry["title"] == "Adjusted lines" and entry["covers"] == []
    assert ["Inputs", 'Referral routing 2: 240 → 320 hours, up. Reason as entered: "Client asked for 2 more flows". '
                      "Page layouts: 200 → 160 hours, down."] in entry["working"]
    for said in ("2,000 hours over 16 weeks", "$450,000", "2,320 hours over 19 weeks", "$527,625"):
        assert said in entry["text"], entry["text"]
    assert not [p for e in entries for p in problems(e, fe)]
    # a library line with no library hours for its tier: the hours are named, nothing is compared
    fe["fact_record"]["line_adjustments"] = {"lines": [{"line_id": "L1", "line_no": 1, "name": "Referral routing 2", "library_hours": None,
                                                        "hours": 320, "reason": None}]}
    entry = next(e for e in entries_of(fe) if e["key"] == "adjusted_lines")
    assert entry["working"][0] == ["Inputs", "Referral routing 2: 320 hours set by hand; the library gives no hours for it."]
    assert sentences(entry["text"]) == 1 and not problems(entry, fe)


def test_a_run_without_a_fact_record_has_no_description():
    fe = estimate_of(WORKED_LINES, WORKED_DEAL)
    assert describe.of({**fe, "fact_record": None}) == [] and describe.of(None) == []


def test_another_rule_set_is_described_with_its_own_numbers():
    """Nothing is written into the templates: other bands and another share give other words."""
    params = refined_params(ratioRoles__bands=[8, 16, 32], ratioRoles__projectManagerPct=0.5)
    fe = estimate_of(WORKED_LINES, WORKED_DEAL, params=params)
    entries = entries_of(fe)
    assert not [p for e in entries for p in problems(e, fe)]
    shared = " ".join(texts_of(next(e for e in entries if "pm" in e["covers"])))
    assert "8, 16 or 32" in shared and "50 % of 60 = 30" in shared and "10, 20 or 40" not in shared


# ---------------- the description in the API (the revision payload and the calculate response) ----------------

def served(client, rev, headers=TESTER):
    r = client.get(f"/api/revisions/{rev}", headers=headers)
    assert r.status_code == 200, r.text
    return r.json()["full_estimate"]


def test_the_calculate_response_and_the_revision_carry_the_same_description(client, writer):
    _, rev = worked_estimate(client)
    before = client.get(f"/api/revisions/{rev}", headers=TESTER).json()
    assert before["full_estimate"] is None                                                   # no run, no description
    r = calculate_worked(client, rev)
    assert r.status_code == 200, r.text
    said = r.json()["full_estimate"]["description"]
    fe = served(client, rev)
    assert said == fe["description"] and said
    assert [e["group"] for e in said] == sorted([e["group"] for e in said], key=GROUPS.index)
    assert {key for e in said for key in e["covers"]} >= set(DERIVED_KEYS) | {"pm", "ba", "qa", "pc", "td"}
    assert "Developer (Financial Services Cloud)" in [e["title"] for e in said]
    # every fact is in the payload this estimator was served, which carries no cost
    assert "cost" not in fe["totals"] and not [p for e in said for p in problems(e, fe)]
    assert next(e for e in said if e["key"] == "revenue")["value"] == "$527,625"


def test_the_description_is_the_same_for_a_margin_viewer(client, writer, margin_viewer):
    _, mine = worked_estimate(client)
    _, theirs = worked_estimate(client, headers=MARGIN_VIEWER)
    assert calculate_worked(client, mine).status_code == 200
    assert calculate_worked(client, theirs, headers=MARGIN_VIEWER).status_code == 200
    seen_by_viewer = served(client, theirs, MARGIN_VIEWER)
    assert "cost" in seen_by_viewer["totals"]
    assert seen_by_viewer["description"] == served(client, mine)["description"]


def test_the_served_description_names_a_row_adjusted_by_hand_and_follows_the_tick(client, writer):
    _, rev = worked_estimate(client)
    assert calculate_worked(client, rev).status_code == 200
    r = client.put(f"/api/revisions/{rev}/staffing-adjustments", headers=TESTER, json={"row_key": "pm", "hours": 30, "scope": "week", "week_no": 1})
    assert r.status_code == 200, r.text
    by = {key: e for e in r.json()["full_estimate"]["description"] for key in e["covers"]}
    assert by["pm"]["notes"] == ["Project Manager: adjusted by hand in 1 week, 380 → 390 hours."]    # 20 × 19 = 380; week 1 at 30
    assert by["contingency"]["value"] == "Not included"
    assert client.put(f"/api/revisions/{rev}/settings", headers=TESTER, json={"include_contingency": True}).status_code == 200
    fe = served(client, rev)
    by = {key: e for e in fe["description"] for key in e["covers"]}
    # revenue 527,625 + 10 h × 255 = 530,175; Medium risk, 5 %: 26,508.75
    assert by["contingency"]["value"] == "5 % · $26,508.75" and by["pm"]["notes"]
    assert not [p for e in fe["description"] for p in problems(e, fe)]


def test_a_library_line_with_adjusted_hours_is_named_in_the_served_description(client, writer):
    _, rev = make_estimate(client)
    line = client.post(f"/api/revisions/{rev}/lines", headers=TESTER, json={"si_id": "SI-DC-037"}).json()
    assert line["snap_level_2_hours"] == 16                                                 # the library's hours at complexity 2, quantity 1
    assert client.patch(f"/api/lines/{line['line_id']}", headers=TESTER,
                        json={"adjusted_hours": 99, "adjustment_reason": "three more sources"}).status_code == 200
    r = calculate_worked(client, rev)
    assert r.status_code == 200, r.text
    fe = served(client, rev)
    assert r.json()["full_estimate"]["description"] == fe["description"]
    entry = next(e for e in fe["description"] if e["key"] == "adjusted_lines")
    assert ["Inputs", f"{line['snap_template_name']}: 16 → 99 hours, up. Reason as entered: \"three more sources\"."] in entry["working"]
    assert not [p for e in fe["description"] for p in problems(e, fe)]
    # "without" is the estimate of the same line at the library's hours: a second estimate, never adjusted, gives it
    _, plain_rev = make_estimate(client, name="the same line as the library has it")
    client.post(f"/api/revisions/{plain_rev}/lines", headers=TESTER, json={"si_id": "SI-DC-037"})
    assert calculate_worked(client, plain_rev).status_code == 200
    library = served(client, plain_rev)
    assert not [e for e in library["description"] if e["key"] == "adjusted_lines"]
    stored = fe["fact_record"]["line_adjustments"]
    assert [(l["library_hours"], l["hours"], l["reason"]) for l in stored["lines"]] == [(16, 99, "three more sources")]
    for ours, theirs in (("scope_hours", library["totals"]["scope_hours"]), ("staffed_hours", library["totals"]["staffed_hours"]),
                         ("revenue", library["totals"]["revenue"]), ("total_weeks", library["derived"]["total_weeks"])):
        assert D(str(stored["without"][ours])) == D(str(theirs)), ours
    assert D(str(stored["with"]["staffed_hours"])) == D(str(fe["totals"]["staffed_hours"])) and stored["without"]["scope_hours"] == 16
    assert "cost" not in json.dumps(stored)


# ---------------- P13: a short paragraph a entry, its figures those of QA's files of record ----------------
# PLAN.md §53.9 answer 13 (the owner: "just a bit of granular description needed to be added instead of one liners").
# Every number of a paragraph is a fact of the run (`problems`, above); here every such fact of a row, a phase, the
# totals or a derived value is compared with QA's independent files of record, which share no code with the engine:
# the golden and edge-case expectations and the hand-worked H1 to H13.

from engine_cases import EDGE_EXPECTED, GOLDEN_EXPECTED                      # noqa: E402
from refined_support import HAND_CASES                                      # noqa: E402

RECORDS = {**{k: (GOLDEN_CASES[k], GOLDEN_EXPECTED[k]) for k in GOLDEN_CASES},
           **{k: (EDGE_CASES[k], EDGE_EXPECTED[k]) for k in EDGE_CASES if k in EDGE_EXPECTED},
           **{k: (c, c["expected"]) for k, c in HAND_CASES.items()}}
ROW_FIELDS = {"hours": "hours", "bill_rate": "billRate", "revenue": "revenue", "headcount": "hc"}
TOTAL_FIELDS = {"staffed_hours": "staffedHours", "revenue": "revenue", "contingency": "contingency", "scope_hours": "scopeHours",
                "build_hours": "buildHours", "revenue_with_contingency": "revenueWithContingency"}
PHASE_FIELDS = {"weeks": "weeks", "start_week": "start", "end_week": "end"}
DERIVED_INPUTS = {("build_hours", "build_hours"): ("totals", "buildHours"), ("total_weeks", "total_weeks"): ("derived", "totalWeeks"),
                  ("builders", "builders"): ("derived", "builders"), ("sprints", "sprints"): ("derived", "sprints"),
                  ("build_hours", "largest_lane_hours"): ("derived", "largestLaneHours")}


@pytest.mark.parametrize("case_id", list(RECORDS))
def test_each_paragraph_is_true_and_its_figures_are_the_files_of_record(case_id):
    case, want = RECORDS[case_id]
    fe = estimate_of(lines_of(case), case["deal"])
    rows = {r["row_key"]: i for i, r in enumerate(fe["rows"])}
    compared = 0
    for e in entries_of(fe):
        assert 2 <= sentences(e["text"]) <= 5, (e["key"], e["text"])
        assert not problems(e, fe), (e["key"], problems(e, fe))
        for fact in e["facts"]:
            path, value = fact["path"], fact["value"]
            expected = None
            if path[0] == "rows" and len(path) == 3 and path[2] in ROW_FIELDS and path[1] in rows:
                expected = want["rows"][rows[path[1]]][ROW_FIELDS[path[2]]]
            elif path[0] == "totals" and len(path) == 2 and path[1] in TOTAL_FIELDS:
                expected = want["totals"][TOTAL_FIELDS[path[1]]]
            elif path[0] == "phases" and len(path) == 3 and path[2] in PHASE_FIELDS:
                expected = next(p for p in want["phases"] if p["key"] == path[1])[PHASE_FIELDS[path[2]]]
            elif path[:2] == ["fact_record", "derived"] and len(path) == 5 and path[3] == "inputs" and (path[2], path[4]) in DERIVED_INPUTS:
                section, name = DERIVED_INPUTS[(path[2], path[4])]
                expected = want[section][name]
            if expected is not None:
                assert same(value, expected), (case_id, e["key"], path, value, expected)
                compared += 1
    assert compared > 0


def test_a_paragraph_says_what_it_starts_from_and_what_it_means():
    """The worked estimate (320 Developer and 160 Consultant hours on FSC, Medium): the build hours name their lanes, the
    shared roles name the lanes that make up the weekly build load and the result for each, a lane ends on what it was
    staffed for."""
    fe = estimate_of(WORKED_LINES, WORKED_DEAL)
    by = {key: e for e in entries_of(fe) for key in e["covers"]}
    assert ("Each is summed into the lane of its platform and role: Developer (Financial Services Cloud) 320 hours; "
            "Consultant (Financial Services Cloud) 160 hours.") in by["build_hours"]["text"]
    assert ("They start from what the build team works in one build week, 60 hours in all, lane by lane: Developer (Financial Services Cloud) "
            "40 hours; Consultant (Financial Services Cloud) 20 hours.") in by["pm"]["text"]
    assert ("Here that gives the Project Manager 20 hours (25 % of 60), the Business Analyst Consultant 20 hours (25 % of 60) and the "
            "Solution Architect (Financial Services Cloud) 20 hours (25 % of 60) a week, from week 1 to week 19.") in by["pm"]["text"]
    assert by["lane:Financial Services Cloud|developer|ft"]["text"].endswith("In Build the lane is staffed for 320 hours, all of its scope.")
    assert "Together they take weeks 1 to 4, before Build starts in week 5." in by["phase:pre"]["text"]
    # the Rule and Arithmetic rows are not repeated in the paragraph
    for e in entries_of(fe):
        for label, text in e["working"]:
            if label in ("Rule", "Arithmetic"):
                assert text not in e["text"], (e["key"], label)
