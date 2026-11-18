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
LABELS = {"Inputs", "Rule", "Arithmetic", "What would change it", "Location"}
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
        | set(PARAMS["staffing"]["solutionArchitectScopeLabels"]) | {r["staffing_role"] for r in fe["rows"]} \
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
    assert [e["key"] for e in record["derived"]] == DERIVED_KEYS
    assert sorted(covered) == sorted(DERIVED_KEYS + [e["key"] for e in record["rows"]])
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
        assert 1 <= sentences(e["text"]) <= 3, e["text"]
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
    ("builders", "rung"): "rung", ("builders", "none"): "no builder",
    ("sprints", "hours"): "hours decide", ("sprints", "rung_minimum"): "minimum", ("sprints", "none"): "no sprint",
    ("phase:pre", "standard"): "standard", ("phase:pre", "new_logo_high"): "new logo",
    ("phase:disc", "minimum"): "minimum", ("phase:disc", "half_the_sprints"): "half the",
    ("phase:s0", "standard"): "standard", ("phase:s0", "large"): "more than",
    ("phase:build", "sprints"): "sprints of", ("phase:build", "none"): "nothing to build",
    ("phase:uat", "discovery"): "as long as", ("phase:uat", "discovery_plus_high"): "High complexity",
    ("phase:train", "small"): "or fewer", ("phase:train", "mid"): "between", ("phase:train", "large"): "more than",
    ("phase:golive", "fixed"): "fixed", ("phase:post", "fixed"): "fixed",
    ("total_weeks", "sum_of_the_phases"): "sum",
    ("contingency", "risk:Low"): "Low risk", ("contingency", "risk:Medium"): "Medium risk", ("contingency", "risk:High"): "High risk",
    ("lane", "full_time"): "full time", ("lane", "part_time_additional"): "additional", ("lane", "part_time_only"): "part time",
    ("lane", "+post_build"): "after the last sprint",
    ("shared", "share"): "nearest", ("shared", "share_held_at_the_highest_band"): "held at the highest",
    ("sa", "share"): "nearest", ("sa", "share_held_at_the_highest_band"): "held at the highest",
    ("sa", "scoped_over_share"): "scoped hours are the larger", ("sa", "scoped_only"): "only from its scoped hours",
    ("sa", "share_over_scoped"): "share is the larger",
    ("cm", "spread"): "spread", ("cm", "capped"): "capped",
    ("daa", "fits"): "fits", ("daa", "truncated"): "ends before",
    ("fixed", "low"): "Low weekly level", ("fixed", "medium"): "Medium weekly level", ("fixed", "high"): "High weekly level",
}


def kind_of(key):
    if key in DERIVED_KEYS:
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
        # the share (25 % of 40 = 10) against scoped Architect hours of 5 a week: the share is the larger
        "share_over_scoped": estimate_of([line(1, "FSC", "Developer", 320), line(2, "FSC", "Solution Architect", 40)], low),
        # scoped hours well above the share
        "scoped_over_share": estimate_of([line(1, "FSC", "Developer", 320), line(2, "FSC", "Solution Architect", 400)], low),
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
        assert not re.search(r"\btier,? \d", said), said
        assert not [word for word in internal if word in said], said


def test_the_role_tier_is_written_by_its_name():
    """EC-08: High complexity on a Small scope, so the complexity sets the tier. G-T06: Low complexity on 2,000 build hours."""
    by = {key: e for e in entries_of(case_estimate("EC-08")) for key in e["covers"]}
    assert by["role_tier"]["value"] == "Small · High" and "the role tier is High" in by["role_tier"]["text"]
    assert ["Inputs", "Build hours 100; complexity High; size Small."] in by["role_tier"]["working"]
    assert "the role tier is High, above the lowest" in by["qa"]["text"]
    large = {key: e for e in entries_of(case_estimate("G-T06")) for key in e["covers"]}
    assert large["role_tier"]["value"] == "Large · High" and "size is the higher" in large["role_tier"]["text"]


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
    assert [e["title"] for e in lanes] == ["Nearshore Developer (Financial Services Cloud)", "Nearshore Config Specialist (Financial Services Cloud)"]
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
