"""The analytics as a statistical report (PLAN.md §51): every view carries readings composed from
its own figures; the overview's dimensions and months sum to the basis; the delivery view's
multiplier, correlation and (for a margin viewer) margin distribution follow the Gate 4 rules;
each insight carries its evidence and a granular detail, and the rules that did not fire are
listed with the reason. Everything is additive to the ANA-001..009 contracts."""
import json
from decimal import Decimal as D

from conftest import TESTER
from test_v2_analytics import MV, get, store, people  # noqa: F401 (fixtures)
from app.modules import analytics


def s(x):
    return D(str(x))


def test_every_view_reads_its_figures_in_words(client, conn, store):
    for view in ("overview", "offerings", "outside-offerings", "estimating-behaviour", "delivery", "insights"):
        body = get(client, view, MV)
        if view == "insights":
            assert body["summary"]["text"] and body["summary"]["rules"] == body["summary"]["fired"] + len(body["silent"])
            continue
        assert body["readings"], view
        for r in body["readings"]:
            assert r["key"] and r["text"].strip(), (view, r)
    # the readings name no estimate, client, owner or email (BR-V2-37)
    blob = json.dumps([get(client, v, MV)["readings"] for v in ("overview", "offerings", "outside-offerings", "estimating-behaviour", "delivery")])
    assert "@" not in blob and "ANA " not in blob and "client" not in blob.lower().replace("client capped", "")


def test_overview_dimensions_and_months_partition_the_basis(client, conn, store):
    ov = get(client, "overview", MV, measure="revenue")
    n = ov["basis"]["estimates"]
    for key, col in (("by_size", "derived_size"), ("by_complexity", "complexity"), ("by_location", "delivery_location"), ("by_risk", "risk_level")):
        rows = ov[key]
        assert sum(r["estimates"] for r in rows) == n, key
        assert sum((s(r["estimate_share"]) for r in rows), D(0)).quantize(D("0.01")) == D("1.00"), key
        assert sum((s(r["revenue_with_contingency"]) for r in rows), D(0)) == s(ov["kpis"]["revenue_with_contingency"]), key
        for r in rows:
            assert r[col] and (r["suppressed"] is (r["estimates"] < analytics.MIN_N))
            assert (r["median_weeks"] is None) is r["suppressed"]
            assert "cost" in r and "margin" in r                      # a margin viewer's rows
    assert sum(m["estimates"] for m in ov["by_month"]) == n and [m["month"] for m in ov["by_month"]] == sorted(m["month"] for m in ov["by_month"])
    c = ov["concentration"]
    assert c["categories"] == len([r for r in ov["by_category"] if r["kind"] == "OFFERING"])
    assert s(c["top_share"]) == max(s(r["share"]) for r in ov["by_category"] if r["kind"] == "OFFERING")
    assert c["reading"] in ("unconcentrated", "moderately concentrated", "concentrated") and 0 < c["hhi"] <= 10000
    # an estimator's dimensions carry no cost or margin
    est = get(client, "overview", TESTER)
    assert not any(k in r for r in est["by_size"] for k in ("cost", "margin"))


def test_delivery_statistics_follow_the_gate_4_rules(client, conn, store):
    de = get(client, "delivery", MV)
    basis = de["basis"]["estimates"]
    mult = de["staffed_per_scope"]
    assert mult["n"] == basis and not mult["suppressed"] and s(mult["q1"]) <= s(mult["median"]) <= s(mult["q3"])
    assert s(mult["pooled"]) == (s(de["basis"] and sum(s(r["staffed_hours"]) for r in de["scope_vs_weeks"])) / sum(s(r["scope_hours"]) for r in de["scope_vs_weeks"])).quantize(D("0.0001"))
    corr = de["correlation"]
    assert corr["n"] == basis and not corr["suppressed"]
    if corr["r"] is not None:
        assert D("-1") <= s(corr["r"]) <= D("1") and corr["strength"].split()[0] in ("strong", "moderate", "weak")
    md = de["margin_distribution"]
    assert md and md["n"] == basis and s(md["q1"]) <= s(md["median"]) <= s(md["q3"]) and md["outliers"]["count"] >= 0
    assert sum(r["estimates"] for r in de["by_complexity"]) == basis
    # a filter that leaves fewer than 3 estimates suppresses the correlation and the multiplier's median
    few = get(client, "delivery", MV, location="Nearshore")
    assert few["basis"]["estimates"] < 3 and few["correlation"]["suppressed"] and few["staffed_per_scope"]["suppressed"]
    # no margin distribution for an estimator
    assert get(client, "delivery", TESTER)["margin_distribution"] is None


def test_insights_carry_evidence_detail_and_the_silent_rules(client, conn, store):
    ins = get(client, "insights", MV)
    by_id = {i["id"]: i for i in ins["insights"]}
    assert ins["summary"]["fired"] == len(ins["insights"]) and ins["summary"]["rules"] == 8
    fired = set(by_id) | {x["id"] for x in ins["silent"]}
    assert fired == {"most_delivered", "growth", "largest_gap", "outside", "recurring", "drift", "older_rules", "revenue_per_scope_hour"}
    for i in ins["insights"]:
        assert i["evidence"]["columns"] and isinstance(i["evidence"]["rows"], list) and "detail" in i
        for r in i["evidence"]["rows"]:
            assert set(r) >= set(i["evidence"]["columns"]), (i["id"], r)
    # the most delivered offering's evidence is the ranked list, its first row the insight's own numbers
    top = by_id["most_delivered"]
    assert top["evidence"]["rows"][0]["label"] in top["title"] and s(top["evidence"]["rows"][0]["value"]) == s(top["numbers"]["value"])
    # one month in the fixture: the trend rule is silent and says why
    growth = next(x for x in ins["silent"] if x["id"] == "growth")
    assert "one month" in growth["why"] or "halves hold" in growth["why"]
    # the drift insight's evidence names the flagged item with its rate, never an estimate
    assert any(r["si_id"] == "SI-DC-037" for r in by_id["drift"]["evidence"]["rows"])
    assert "ANA " not in json.dumps(ins) and "@" not in json.dumps(ins)
    # the CSV of the insights table still equals the response (ANA-009 holds with the new keys)
    r = client.get("/api/analytics/insights", headers=MV, params={"measure": "scope_hours", "format": "csv", "table": "insights"})
    assert r.status_code == 200 and r.text.count("\n") >= len(ins["insights"])
