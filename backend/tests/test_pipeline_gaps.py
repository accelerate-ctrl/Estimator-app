"""The gaps of the org-readiness QA of 2026-12-08 (PLAN.md §63): G1 the first calculation's settings, G2 what each
role sees through the connector, G5 the stale and outdated flags, G6 one shape for every refusal. G4 (concurrency)
is test_pipeline_concurrency.py; G3 (production) was settled by the owner on 2026-12-08: the one environment is the organisation's (PLAN.md §63)."""
import base64
import io
import json
import re
from pathlib import Path

import openpyxl
import pytest

from app.mcp.tools import CATALOGUE
from conftest import grant
from test_mcp import bearer, rpc
from test_pipeline_defects import data, listed, refused, tool

REPO = Path(__file__).resolve().parents[2]
OTHER = "someone.else@zennify.com"
VIEWER = "margin.viewer@zennify.com"
SETTINGS = {"complexity": "Medium", "risk": "Medium", "new_logo": False, "location": "Onshore"}


def build(client, headers, name="Gaps", n=3, platform="Data Cloud"):
    revision_id = data(client, headers, "create_estimate", estimate_name=name)["revisions"][0]["revision_id"]
    for item in data(client, headers, "search_scope_items", platform=platform, limit=n)["items"]:
        data(client, headers, "add_line", revision_id=revision_id, si_id=item["si_id"])
    return revision_id


# ------------------------------------------------------------------ G1

def test_g1_default_settings_are_shown_and_are_not_chosen(client, writer):
    """What is true today, held: a new revision shows defaults; they do not meet gate G5; a calculation that carries
    all four does; storing them with set_revision_settings does not; after one calculation the stored ones are used."""
    headers = bearer(client)
    revision_id = build(client, headers)
    new = data(client, headers, "get_revision", revision_id=revision_id)
    assert (new["overall_complexity"], new["risk_level"], new["new_logo"], new["delivery_location"]) == ("Medium", "Medium", False, "Onshore")
    assert new["settings_chosen"] is False
    g5 = next(g for g in new["gates"] if g["id"] == "G5")
    assert g5["ok"] is False and g5["blocks"] is True

    for attempt in ({}, {"complexity": "High", "risk": "Low", "new_logo": True}):       # none, then three of the four
        no = refused(client, headers, "calculate_revision", revision_id=revision_id, **attempt)
        assert no["status"] == 409 and no["refused"]["code"] == "ESTIMATE_GATES_FAILED"
        assert "G5" in no["refused"]["rule"] and no["refused"]["settings_received"] == attempt
    # a refused calculation stored nothing, the settings it carried included
    assert data(client, headers, "get_revision", revision_id=revision_id)["overall_complexity"] == "Medium"

    # storing all four is not choosing them
    data(client, headers, "set_revision_settings", revision_id=revision_id, overall_complexity="High", risk_level="Low", new_logo=True, delivery_location="Offshore")
    assert data(client, headers, "get_revision", revision_id=revision_id)["settings_chosen"] is False
    assert refused(client, headers, "calculate_revision", revision_id=revision_id)["refused"]["code"] == "ESTIMATE_GATES_FAILED"

    done = data(client, headers, "calculate_revision", revision_id=revision_id, detail="summary", **SETTINGS)
    assert done["full_estimate"]["settings"] == SETTINGS
    after = data(client, headers, "get_revision", revision_id=revision_id, detail="summary")
    assert after["settings_chosen"] is True and next(g for g in after["gates"] if g["id"] == "G5")["ok"] is True
    # later calculations may leave them out and use the stored ones
    assert data(client, headers, "calculate_revision", revision_id=revision_id, detail="summary")["full_estimate"]["settings"] == SETTINGS

    said = listed(client, headers)
    # the tool that takes the four settings says so, plainly (PLAN.md §71); the refusal above is what enforces it
    assert "The first calculation takes the four deal settings: complexity, risk, new_logo and location" in said["calculate_revision"]["description"]
    assert "not choosing" in said["set_revision_settings"]["description"] and "required together" not in said["set_revision_settings"]["description"]


# ------------------------------------------------------------------ G2

def keys(value, found=None) -> set:
    found = set() if found is None else found
    if isinstance(value, dict):
        for k, v in value.items():
            found.add(k)
            keys(v, found)
    elif isinstance(value, list):
        for v in value:
            keys(v, found)
    return found


def cost_keys(value) -> list:
    """Field names that speak of cost. `left_out` is the summary's own list of what it omits, in words, and is not data."""
    if isinstance(value, dict):
        value = {k: v for k, v in value.items() if k != "left_out"}
    return sorted(k for k in keys(value) if "cost" in k.lower())


def every_read(client, headers, revision_id) -> dict:
    estimate_id = data(client, headers, "get_revision", revision_id=revision_id, detail="summary")["estimate_id"]
    topics = [t["key"] for t in data(client, headers, "explain_revision", revision_id=revision_id)["topics"]]
    return {
        "get_revision full": data(client, headers, "get_revision", revision_id=revision_id),
        "get_revision summary": data(client, headers, "get_revision", revision_id=revision_id, detail="summary"),
        "calculate_revision full": data(client, headers, "calculate_revision", revision_id=revision_id),
        "calculate_revision summary": data(client, headers, "calculate_revision", revision_id=revision_id, detail="summary"),
        "try_revision_settings full": data(client, headers, "try_revision_settings", revision_id=revision_id, risk="High"),
        "try_revision_settings summary": data(client, headers, "try_revision_settings", revision_id=revision_id, risk="High", detail="summary"),
        "explain_revision": data(client, headers, "explain_revision", revision_id=revision_id, topics=topics),
        "list_estimates": data(client, headers, "list_estimates"),
        "get_estimate": data(client, headers, "get_estimate", estimate_id=estimate_id),
        "list_staffing_adjustments": data(client, headers, "list_staffing_adjustments", revision_id=revision_id),
        "validate_revision": data(client, headers, "validate_revision", revision_id=revision_id),
        "api_read revision": data(client, headers, "api_read", path=f"/api/revisions/{revision_id}"),
    }


def export_cells(client, headers, revision_id) -> list[str]:
    made = data(client, headers, "api_request", method="POST", path=f"/api/revisions/{revision_id}/export")
    path, _, query = made["download_url"].partition("?")
    got = data(client, headers, "api_read", path=path, query=dict(pair.split("=", 1) for pair in query.split("&")))
    book = openpyxl.load_workbook(io.BytesIO(base64.b64decode(got["file"]["content_base64"])), data_only=False)
    return [str(c.value) for ws in book.worksheets for row in ws.iter_rows() for c in row if c.value is not None]


def test_g2_an_estimator_never_receives_cost_and_a_margin_viewer_does(client, writer, conn):
    """CLAUDE.md: cost and cost rates reach only ADMIN and MARGIN_VIEWER; the margin is shown to every estimator,
    without contingency and with it. The QA asked that margin be withheld too; the rule of record says otherwise,
    so the margin is asserted PRESENT for an estimator here and the difference is raised with the owner."""
    estimator = bearer(client)                                    # tester@: signed in, no role at all
    revision_id = build(client, estimator, n=4)
    data(client, estimator, "calculate_revision", revision_id=revision_id, **SETTINGS)
    assert data(client, estimator, "whoami")["roles"] == []

    seen = every_read(client, estimator, revision_id)
    for name, payload in seen.items():
        assert cost_keys(payload) == [], (name, cost_keys(payload))
        text = json.dumps({k: v for k, v in payload.items() if k != "left_out"}).lower()
        assert "cost_rate" not in text and '"cost"' not in text, name
    # no explanation sentence speaks of cost or margin (describe.py names neither, for every reader)
    for entry in seen["explain_revision"]["explanation"]:
        words = json.dumps({k: entry.get(k) for k in ("title", "value", "text", "notes", "working")}).lower()
        assert not re.search(r"\bcosts?\b|\bcost rate|\bmargin", words), entry["key"]
    # the margin, both ways, is the estimator's to see
    totals = seen["get_revision summary"]["full_estimate"]["totals"]
    assert totals["margin"] is not None and totals["margin_before_contingency"] is not None and "revenue" in totals
    # and the export an estimator downloads carries no cost column or figure label
    cells = export_cells(client, estimator, revision_id)
    assert cells and not any(re.search(r"\bcost\b", c, re.I) for c in cells), [c for c in cells if re.search(r"\bcost\b", c, re.I)][:5]

    # the same estimate, once its owner is a Margin Viewer
    grant(conn, "tester@zennify.com", "MARGIN_VIEWER")
    viewer = bearer(client)
    assert "MARGIN_VIEWER" in data(client, viewer, "whoami")["roles"]
    shown = every_read(client, viewer, revision_id)
    for name in ("get_revision full", "get_revision summary", "calculate_revision full", "calculate_revision summary",
                 "try_revision_settings full", "try_revision_settings summary", "api_read revision"):
        assert "cost" in keys(shown[name]) and "cost_rate" in keys(shown[name]), name
    full = shown["get_revision summary"]["full_estimate"]
    assert full["totals"]["cost"] > 0 and all(r["cost_rate"] > 0 for r in full["rows"] if r["hours"])
    assert any(re.search(r"\bcost\b", c, re.I) for c in export_cells(client, viewer, revision_id))


def test_g2_cost_rates_and_the_rate_card_are_not_an_estimators_to_read(client, writer):
    estimator = bearer(client)
    for path in ("/api/admin/estimating/rate-cards", "/api/admin/estimating/rules", "/api/admin/users"):
        no = refused(client, estimator, "api_read", path=path)
        assert no["status"] == 403 and no["refused"]["code"] == "FORBIDDEN", path
    analytics = tool(client, estimator, "api_read", path="/api/analytics/overview", query={"measure": "cost"})
    assert analytics.get("isError") or cost_keys(analytics["structuredContent"]) == []


def test_g2_another_persons_estimate_cannot_be_read_or_changed(client, writer, conn):
    mine = bearer(client)
    revision_id = build(client, mine, name="Private to its builder")
    data(client, mine, "calculate_revision", revision_id=revision_id, **SETTINGS)
    owned = data(client, mine, "get_revision", revision_id=revision_id)
    estimate_id, line_id = owned["estimate_id"], owned["lines"][0]["line_id"]
    secrets = ["Private to its builder", owned["lines"][0]["snap_template_name"], str(owned["full_estimate"]["totals"]["revenue"])]

    grant(conn, OTHER, "ADMIN")                    # an Administrator, even: no role opens someone else's estimate
    other = bearer(client, email=OTHER)
    attempts = [("get_revision", {"revision_id": revision_id}), ("get_revision", {"revision_id": revision_id, "detail": "summary"}),
                ("get_estimate", {"estimate_id": estimate_id}), ("explain_revision", {"revision_id": revision_id}),
                ("calculate_revision", {"revision_id": revision_id}), ("try_revision_settings", {"revision_id": revision_id, "risk": "High"}),
                ("validate_revision", {"revision_id": revision_id}), ("list_staffing_adjustments", {"revision_id": revision_id}),
                ("add_line", {"revision_id": revision_id, "si_id": owned["lines"][0]["si_id"]}),
                ("update_line", {"line_id": line_id, "quantity": 9}), ("remove_line", {"line_id": line_id}),
                ("set_revision_settings", {"revision_id": revision_id, "overall_complexity": "High", "risk_level": "High", "new_logo": True, "delivery_location": "Offshore"}),
                ("clear_revision_lines", {"revision_id": revision_id, "confirm": True}), ("create_revision", {"estimate_id": estimate_id}),
                ("api_read", {"path": f"/api/revisions/{revision_id}"}),
                ("api_request", {"method": "POST", "path": f"/api/revisions/{revision_id}/export"}),
                ("api_request", {"method": "DELETE", "path": f"/api/estimates/{estimate_id}"})]
    for name, arguments in attempts:
        no = refused(client, other, name, **arguments)
        assert no["status"] in (403, 404) and no["refused"]["code"] in ("FORBIDDEN", "NOT_FOUND", "ESTIMATE_NOT_FOUND", "REVISION_NOT_FOUND", "LINE_NOT_FOUND"), (name, no)
        assert not any(s in json.dumps(no) for s in secrets), (name, no)
    # their own id is refused as taken, and nothing of the estimate comes back with the refusal
    taken = refused(client, other, "create_estimate", estimate_name="Mine now", estimate_id=estimate_id)
    assert taken["status"] == 409 and taken["refused"]["code"] == "ID_TAKEN" and "Private" not in json.dumps(taken)
    assert all(e["estimate_id"] != estimate_id for e in data(client, other, "list_estimates")["estimates"])
    # and the estimate is exactly as its owner left it
    after = data(client, mine, "get_revision", revision_id=revision_id)
    assert [(l["line_id"], l["quantity"]) for l in after["lines"]] == [(l["line_id"], l["quantity"]) for l in owned["lines"]]
    assert after["risk_level"] == owned["risk_level"] and after["latest_run"]["input_hash"] == owned["latest_run"]["input_hash"]


# ------------------------------------------------------------------ G5

def test_g5_every_write_to_a_line_or_a_setting_makes_the_calculation_stale_and_only_a_calculation_clears_it(client, writer):
    headers = bearer(client)
    revision_id = build(client, headers)
    stale = lambda: data(client, headers, "get_revision", revision_id=revision_id, detail="summary")["calculation_stale"]   # noqa: E731
    recalc = lambda: data(client, headers, "calculate_revision", revision_id=revision_id, detail="summary")                # noqa: E731
    assert stale() is False                                   # never calculated: nothing to be stale
    data(client, headers, "calculate_revision", revision_id=revision_id, **SETTINGS)
    assert stale() is False
    lines = data(client, headers, "get_revision", revision_id=revision_id)["lines"]
    spare = data(client, headers, "search_scope_items", platform="Data Cloud", limit=6)["items"][5]["si_id"]
    writes = [
        ("adjusted hours", lambda: data(client, headers, "update_line", line_id=lines[1]["line_id"], adjusted_hours=33)),
        ("level", lambda: data(client, headers, "update_line", line_id=lines[0]["line_id"], selected_complexity=3)),
        ("quantity", lambda: data(client, headers, "update_line", line_id=lines[0]["line_id"], quantity=2)),
        ("cleared adjustment", lambda: data(client, headers, "update_line", line_id=lines[1]["line_id"], clear_override=True)),
        ("role", lambda: data(client, headers, "update_line", line_id=lines[1]["line_id"], role="Developer" if lines[1]["role_used"] != "Developer" else "Consultant")),
        ("added line", lambda: data(client, headers, "add_line", revision_id=revision_id, si_id=spare)),
        ("added custom line", lambda: data(client, headers, "add_custom_line", revision_id=revision_id, template_name="Own", platform="Data Cloud", role="Developer", level_1_hours=4, level_2_hours=8, level_3_hours=12)),
        ("removed line", lambda: data(client, headers, "remove_line", line_id=lines[2]["line_id"])),
        ("setting", lambda: data(client, headers, "set_revision_settings", revision_id=revision_id, overall_complexity="Medium", risk_level="High", new_logo=False, delivery_location="Onshore")),
    ]
    for what, write in writes:
        write()
        assert stale() is True, what
        assert stale() is True, f"{what}: a read does not clear it"
        data(client, headers, "try_revision_settings", revision_id=revision_id, location="Offshore", detail="summary")
        assert stale() is True, f"{what}: trying does not clear it"
        recalc()
        assert stale() is False, what
    # A WRITE THAT RETURNS THE REVISION TO A STATE ALREADY CALCULATED IS NOT STALE: the stored run for those exact
    # inputs (the same input hash) is the estimate of what is there, and it is the one served.
    run_now = data(client, headers, "get_revision", revision_id=revision_id, detail="summary")["latest_run"]
    data(client, headers, "set_revision_settings", revision_id=revision_id, overall_complexity="Medium", risk_level="Low", new_logo=False, delivery_location="Onshore")
    assert stale() is True
    data(client, headers, "set_revision_settings", revision_id=revision_id, overall_complexity="Medium", risk_level="High", new_logo=False, delivery_location="Onshore")
    back = data(client, headers, "get_revision", revision_id=revision_id, detail="summary")
    assert back["calculation_stale"] is False and back["latest_run"]["input_hash"] == run_now["input_hash"] and back["latest_run"]["run_id"] == run_now["run_id"]
    # what changes nothing the engine reads leaves it current: the saved tick
    data(client, headers, "set_include_contingency", revision_id=revision_id, include_contingency=True)
    assert stale() is False
    # a refused calculation clears nothing
    data(client, headers, "update_line", line_id=lines[0]["line_id"], quantity=5)
    data(client, headers, "clear_revision_lines", revision_id=revision_id, confirm=True)
    assert refused(client, headers, "calculate_revision", revision_id=revision_id)["status"] in (409, 422)
    assert stale() is True


ADMIN = {"X-Dev-User": "estimating.admin@zennify.com"}


def test_g5_a_newer_rule_set_or_rate_card_marks_what_was_calculated_on_the_older_one(client, writer, conn):
    """A publish recalculates every open revision, so an open one is brought to the new versions and reads as
    current; a frozen one keeps the figures it was calculated on and says its versions are older. Published here
    in the test's own transaction, which is rolled back: no version outlives the test."""
    headers = bearer(client)
    frozen_rev = build(client, headers, name="Frozen")
    data(client, headers, "calculate_revision", revision_id=frozen_rev, **SETTINGS)
    estimate_id = data(client, headers, "get_revision", revision_id=frozen_rev, detail="summary")["estimate_id"]
    open_rev = data(client, headers, "create_revision", estimate_id=estimate_id)["revision_id"]
    data(client, headers, "calculate_revision", revision_id=open_rev, **SETTINGS)
    before = {r: data(client, headers, "get_revision", revision_id=r, detail="summary") for r in (frozen_rev, open_rev)}
    assert all(not b["rules_outdated"] and not b["rate_card_outdated"] for b in before.values())
    old_rules, old_card = before[open_rev]["rule_version"], before[open_rev]["rate_card_version"]

    grant(conn, ADMIN["X-Dev-User"], "ADMIN")
    assert client.post("/api/admin/estimating/rules/draft", headers=ADMIN).status_code == 201
    published = client.post("/api/admin/estimating/rules/draft/publish", headers=ADMIN, json={"change_note": "G5: a test publish, rolled back"})
    assert published.status_code == 200, published.text
    after = {r: data(client, headers, "get_revision", revision_id=r, detail="summary") for r in (frozen_rev, open_rev)}
    new_rules = after[open_rev]["active_rule_version"]
    assert new_rules != old_rules
    assert after[frozen_rev]["rules_outdated"] is True and after[frozen_rev]["rule_version"] == old_rules
    assert after[frozen_rev]["full_estimate"]["totals"] == before[frozen_rev]["full_estimate"]["totals"]      # frozen figures stand
    assert after[open_rev]["rules_outdated"] is False and after[open_rev]["rule_version"] == new_rules
    assert after[open_rev]["full_estimate"]["rule_version"] == new_rules and after[open_rev]["calculation_stale"] is False
    # the same numbers on unchanged parameters: the publish recalculated, it did not re-price
    assert after[open_rev]["full_estimate"]["totals"] == before[open_rev]["full_estimate"]["totals"]

    assert client.post("/api/admin/estimating/rate-cards/draft", headers=ADMIN).status_code == 201
    card = client.post("/api/admin/estimating/rate-cards/draft/publish", headers=ADMIN, json={"change_note": "G5: a test publish, rolled back"})
    assert card.status_code == 200, card.text
    last = {r: data(client, headers, "get_revision", revision_id=r, detail="summary") for r in (frozen_rev, open_rev)}
    assert last[open_rev]["active_rate_card_version"] != old_card
    assert last[frozen_rev]["rate_card_outdated"] is True and last[frozen_rev]["rate_card_version"] == old_card
    assert last[open_rev]["rate_card_outdated"] is False and last[open_rev]["rate_card_version"] == last[open_rev]["active_rate_card_version"]
    # the list says the same of the estimate's latest revision, and both detail levels carry the flags
    full = data(client, headers, "get_revision", revision_id=frozen_rev)
    assert full["rules_outdated"] is True and full["rate_card_outdated"] is True and "calculation_stale" in full


def test_g5_the_artifact_reads_these_flags_from_get_revision():
    """The page's own code names them (frontend/src, read only here): they are fields of the revision payload."""
    source = "\n".join(p.read_text(encoding="utf-8") for p in (REPO / "frontend" / "src").rglob("*.tsx"))
    for flag in ("calculation_stale", "rules_outdated", "rate_card_outdated"):
        assert flag in source, flag


# ------------------------------------------------------------------ G6

def assert_refusal(body: dict, where):
    assert isinstance(body.get("status"), int) and 400 <= body["status"] < 600, (where, body)
    r = body.get("refused")
    assert isinstance(r, dict), (where, body)
    assert isinstance(r.get("code"), str) and re.fullmatch(r"[A-Z][A-Z0-9_]+", r["code"]), (where, r)
    assert isinstance(r.get("rule"), str) and r["rule"].strip(), (where, r)
    if r["code"] == "VALIDATION":
        assert isinstance(r.get("fields"), list), (where, r)
        for f in r["fields"]:
            assert isinstance(f.get("field"), str) and isinstance(f.get("message"), str), (where, f)


NOTHING_TO_GET_WRONG = {"whoami", "vocabulary", "legal_binding_set", "current_release", "list_platforms", "list_capabilities",
                        "list_offerings", "list_data_product_offerings", "list_prototype_estimates", "console_overview",
                        "data_quality", "catalogue_alignment", "offering_traceability", "delivery_service_disagreement",
                        "list_offering_rulings", "offering_gaps", "list_estimates", "review_queue"}


def bad_input(spec: dict) -> dict | None:
    """One input a tool must refuse: its required arguments left out, or a number or a yes/no given as words."""
    schema = spec["inputSchema"]
    if schema.get("required"):
        return {}
    for name, prop in schema["properties"].items():
        if prop.get("type") in ("integer", "number"):
            return {name: "not a number"}
    for name, prop in schema["properties"].items():
        if prop.get("type") == "boolean":
            return {name: "perhaps"}
    return None


def test_g6_every_tool_refuses_a_bad_input_in_the_one_shape(client, steward):
    headers = bearer(client, email="steward@zennify.com")            # an Administrator, so a refusal is the input's, not the role's
    tools = listed(client, headers)
    walked, skipped = [], []
    for name, spec in tools.items():
        arguments = bad_input(spec)
        if arguments is None:
            skipped.append(name)
            continue
        result = tool(client, headers, name, **arguments)
        assert result.get("isError"), (name, arguments, str(result)[:300])
        assert_refusal(json.loads(result["content"][0]["text"]), name)
        walked.append(name)
    # a tool that takes no argument, or only free text and lists to choose from, has no input of the wrong kind
    assert set(skipped) <= NOTHING_TO_GET_WRONG, sorted(set(skipped) - NOTHING_TO_GET_WRONG)
    assert len(walked) >= 60, (len(walked), sorted(skipped))

    # the refusals named in the contract, each with its code and its status
    revision_id = build(client, headers, name="Refusals")
    line = data(client, headers, "get_revision", revision_id=revision_id)["lines"][0]
    cases = [
        ("add_line", {"revision_id": revision_id, "si_id": "SI-NO-SUCH-ITEM"}, 404, "SCOPE_ITEM_NOT_FOUND"),
        ("add_line", {"revision_id": revision_id, "si_id": line["si_id"], "quantity": 0}, 422, "VALIDATION"),
        ("add_line", {"revision_id": revision_id, "si_id": line["si_id"], "selected_complexity": 4}, 422, "VALIDATION"),
        ("update_line", {"line_id": line["line_id"], "selected_complexity": 0}, 422, "VALIDATION"),
        ("update_line", {"line_id": line["line_id"], "adjusted_hours": 5, "clear_override": True}, 422, "OVERRIDE_AMBIGUOUS"),
        ("create_estimate", {"estimate_name": "x", "estimate_id": "not-a-uuid"}, 422, "VALIDATION"),
        ("get_revision", {"revision_id": "00000000-0000-4000-8000-000000000000"}, 404, "REVISION_NOT_FOUND"),
        ("get_revision", {"revision_id": "not-a-uuid"}, 422, "VALIDATION"),
        ("api_request", {"method": "PUT", "path": f"/api/revisions/{revision_id}/settings", "body": {"overall_size": "Large"}}, 422, "SIZE_IS_DERIVED"),
        ("calculate_revision", {"revision_id": revision_id}, 409, "ESTIMATE_GATES_FAILED"),
        ("api_read", {"path": "/api/no/such/route"}, 404, "NOT_FOUND"),
        ("api_read", {"path": "/elsewhere"}, 422, "API_REQUEST"),
        ("get_revision", {"revision_id": revision_id, "detail": "tiny"}, 422, "VALIDATION"),
        ("update_line", {"line_id": line["line_id"], "quantity": 2, "client": "someone"}, 422, "VALIDATION"),
    ]
    for name, arguments, status, code in cases:
        body = refused(client, headers, name, **arguments)
        assert_refusal(body, (name, arguments))
        assert (body["status"], body["refused"]["code"]) == (status, code), (name, arguments, body)
    data(client, headers, "clear_revision_lines", revision_id=revision_id, confirm=True)
    none = refused(client, headers, "try_revision_settings", revision_id=revision_id, risk="High")
    assert (none["status"], none["refused"]["code"]) == (409, "NO_LINES")
    # a missing argument keeps the two fields a client already reads, beside the shape
    missing = refused(client, headers, "get_revision")
    assert missing["error"] == "missing required arguments" and missing["missing"] == ["revision_id"]
    assert missing["refused"]["fields"] == [{"field": "revision_id", "message": "required"}]


def source_codes() -> set:
    """The codes in the source, read by the same script that writes the document."""
    import importlib.util
    spec = importlib.util.spec_from_file_location("gen_error_codes", REPO / "scripts" / "gen_error_codes.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.codes()


def test_g6_every_code_is_listed_once_in_one_document():
    listed_codes = re.findall(r"^\| `([A-Z][A-Z0-9_]+)` \|", (REPO / "docs" / "ERROR_CODES.md").read_text(encoding="utf-8"), re.M)
    assert len(listed_codes) == len(set(listed_codes)), sorted(c for c in set(listed_codes) if listed_codes.count(c) > 1)
    assert set(listed_codes) == source_codes(), {"not documented": sorted(source_codes() - set(listed_codes)),
                                                  "documented and gone": sorted(set(listed_codes) - source_codes())}
    for code in ("VALIDATION", "NO_LINES", "SCOPE_ITEM_NOT_FOUND", "OVERRIDE_AMBIGUOUS", "ID_TAKEN", "ESTIMATE_GATES_FAILED"):
        assert code in listed_codes
