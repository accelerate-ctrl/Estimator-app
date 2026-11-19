"""Import every worksheet of the corpus through the API and compare the lines with expected/, field by field.

    cd backend && PYTHONPATH=$PWD DATABASE_URL= PGHOST=localhost PGPORT=5432 PGUSER=postgres PGPASSWORD=pg \
      PGDATABASE=estimator_qa ESTIMATOR_ENV=local ../.venv/bin/python ../handoff_v2/qa/sdw_corpus/check.py [--only 05,11] [--json report.json]

It writes estimates (one per import, owned by qa.sdw.corpus@zennify.com) to the database it is given: use a QA database.
For every workbook it makes three imports: the sheet, the same sheet again, and the copy with its columns shuffled
(shuffled/). The first is compared with expected/<name>.json; all three must give identical lines (determinism).

Field by field (see build_corpus.py for the conventions the expectations follow):
  kind, si_id    line_kind GSIM with that si_id, or CUSTOM
  name           name_used (else snap_template_name)
  description    snap_description (blank and null are the same)
  hours          the line's hours (current_hours, else resolved_hours) equal the worksheet's; where the worksheet gives none,
                 0 with "hours" among the line's missing fields, or for a library line its library_hours
  role           role_used (else snap_role)
  platform       snap_platform
  level          selected_complexity 1/2/3 as Low/Medium/High, where the worksheet gives one
  quantity       quantity, where the worksheet gives one
  story          blank on a custom line: grouping columns are not written to the line (the owner, 2026-11-19)
  §54.10         library line: story_name = the label where it differs from the template, deal_assumptions = the
                 Assumptions cell then "Scope Item Description: …" where the description differs, adjusted_hours only
                 where the hours differ; custom line: snap_assumptions = deal_assumptions = the assumptions, the per-unit
                 base = hours / quantity. Each core column's readout entry says where it lands (`lands_in`); a column
                 not used says none. Readout entries are matched by sheet, table_header_row and column.
  adjusted       a library line whose worksheet hours differ from the library's carries them as adjusted_hours
  assumptions    a custom line's deal_assumptions (else snap_assumptions); blank where the worksheet gives none
  confirm        every expected candidate si_id appears in the line's catalogue_candidates (or anywhere in the import's
                 answer for that row); extra candidates are listed, not failed
  columns        the import's answer lists the columns it read (`columns`): each expected column is found there by its
                 letter (or header) and is read as the expected field, or not used (with its kind when the answer
                 gives one); checked for the file and for the shuffled copy, whose columns sit elsewhere
  skipped        every total, subtotal and grand-total row is not a line; when the import's answer lists skipped rows
                 (rows_skipped, by sheet_row), each such row is listed
The API's field names are in FIELDS below: if the reader's answer names them differently, change them there only.
"""
import argparse
import io
import json
import sys
from pathlib import Path

from fastapi.testclient import TestClient

from app.main import create_app

HERE = Path(__file__).resolve().parent
OWNER = {"X-Dev-User": "qa.sdw.corpus@zennify.com"}
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
LEVEL = {1: "Low", 2: "Medium", 3: "High"}
FIELDS = {"name": ("name_used", "snap_template_name"), "role": ("role_used", "snap_role"), "hours": ("current_hours", "resolved_hours"),
          "platform": ("snap_platform",), "description": ("snap_description",), "quantity": ("quantity",), "level": ("selected_complexity",),
          "assumptions": ("deal_assumptions",), "story": ("story_name",), "candidates": ("catalogue_candidates",), "missing": ("missing",)}


def field(line, name):
    for k in FIELDS[name]:
        if k in line and line[k] is not None:
            return line[k]
    return None


def blank(v):
    return v is None or (isinstance(v, str) and not v.strip())


def num_eq(a, b):
    try:
        return abs(float(a) - float(b)) < 1e-6
    except (TypeError, ValueError):
        return False


def import_lines(client, path, label):
    e = client.post("/api/estimates", headers=OWNER, json={"estimate_name": f"SDW corpus {label}", "client_name": "QA corpus"})
    assert e.status_code == 201, e.text
    rev = e.json()["revisions"][0]["revision_id"]
    r = client.post(f"/api/revisions/{rev}/imports", headers=OWNER, files={"file": (path.name, path.read_bytes(), XLSX)})
    if r.status_code != 201:
        return None, {"status": r.status_code, "text": r.text[:400]}
    lines = sorted(client.get(f"/api/revisions/{rev}", headers=OWNER).json()["lines"], key=lambda l: l["line_no"])
    return lines, r.json()


def normal(line):
    """What determinism compares: the extracted content of a line, not its ids."""
    return (line["line_kind"], line.get("si_id"), field(line, "name"), field(line, "description") or None,
            None if field(line, "hours") is None else round(float(field(line, "hours")), 6), field(line, "role"), field(line, "platform"),
            line.get("selected_complexity"), None if line.get("quantity") is None else round(float(line["quantity"]), 6),
            field(line, "assumptions") or None, field(line, "story") or None, json.dumps(field(line, "candidates"), sort_keys=True, default=str))


def compare(exp, got, answer):
    out, notes = [], []
    if (got["line_kind"] == "GSIM") != (exp["kind"] == "library"):
        out.append(f"kind: {got['line_kind']} {got.get('si_id')} != {exp['kind']} {exp['si_id']}")
        return out, notes
    if exp["kind"] == "library" and got.get("si_id") != exp["si_id"]:
        out.append(f"si_id: {got.get('si_id')} != {exp['si_id']}")
    for f in ("name", "role", "platform"):
        if field(got, f) != exp[f]:
            out.append(f"{f}: {field(got, f)!r} != {exp[f]!r}")
    d = field(got, "description")
    if (blank(d) and not blank(exp["description"])) or (not blank(d) and d != exp["description"]):
        out.append(f"description: {d!r} != {exp['description']!r}")
    h = field(got, "hours")
    if exp["hours"] is not None:
        if not num_eq(h, exp["hours"]):
            out.append(f"hours: {h} != {exp['hours']}")
    else:
        zero_reported = (h is None or num_eq(h, 0)) and "hours" in (field(got, "missing") or [])
        from_library = exp["library_hours"] is not None and num_eq(h, exp["library_hours"])
        if not (zero_reported or from_library):
            out.append(f"hours: the worksheet gives none; the line has {h} (missing {field(got, 'missing')})")
        else:
            notes.append(f"hours blank: line {'0, reported' if zero_reported else 'library hours ' + str(h)}")
    if exp.get("adjusted") and not num_eq(got.get("adjusted_hours"), exp["hours"]):
        out.append(f"adjustment: the worksheet's {exp['hours']} h differ from the library's {exp['library_hours']} h, but adjusted_hours is {got.get('adjusted_hours')}")
    if exp["level"] is not None and LEVEL.get(got.get("selected_complexity")) != exp["level"]:
        out.append(f"level: {LEVEL.get(got.get('selected_complexity'))} != {exp['level']}")
    if exp["quantity"] is not None and not num_eq(got.get("quantity"), exp["quantity"]):
        out.append(f"quantity: {got.get('quantity')} != {exp['quantity']}")
    same = lambda a, b: (blank(a) and blank(b)) or a == b  # noqa: E731
    if exp["kind"] == "custom":                         # PLAN.md §54.10, custom line
        for f in ("snap_assumptions", "deal_assumptions"):
            if not same(got.get(f), exp["assumptions"]):
                out.append(f"{f}: {got.get(f)!r} != {exp['assumptions']!r}")
        if not blank(field(got, "story")):              # a grouping is never written to the line
            out.append(f"story_name: {field(got, 'story')!r} != blank")
        lv = got.get("selected_complexity")
        if exp["hours"] is not None and exp["quantity"] and lv in (1, 2, 3):
            base = got.get(f"snap_level_{lv}_hours")
            if not num_eq(base, exp["hours"] / exp["quantity"]):
                out.append(f"per-unit base: snap_level_{lv}_hours {base} != {exp['hours']} / {exp['quantity']}")
    else:                                               # PLAN.md §54.10, library line: nothing of the row is lost
        kept = exp.get("worksheet") or {}
        if not same(got.get("story_name"), kept.get("label")):
            out.append(f"story_name (the Scope Item Label): {got.get('story_name')!r} != {kept.get('label')!r}")
        if not same(got.get("deal_assumptions"), exp.get("deal_assumptions")):
            out.append(f"deal_assumptions: {got.get('deal_assumptions')!r} != {exp.get('deal_assumptions')!r}")
        if not exp.get("adjusted") and exp["hours"] is not None and got.get("adjusted_hours") is not None:
            out.append(f"adjusted_hours {got.get('adjusted_hours')} set, though the worksheet's {exp['hours']} h equal the library's {exp['library_hours']}")
    return out, notes


# words the readout's `lands_in` must use for each core column (PLAN.md §54.10, said in the builder's prose)
LANDS_WORDS = {"platform": ["platform"], "scope_item": ["library"], "label": ["name", "scope item label"],
               "description": ["description", "deal assumptions"], "assumptions": ["assumptions"], "role": ["role"], "level": ["level"],
               "estimating_factor": ["factor"], "quantity": ["quantity"], "hours": ["hours", "adjusted"], "hours_per_unit": ["hours", "quantity"],
               "new_flag": ["custom"]}
READ_AS = ("field", "read_as", "as", "used_as", "maps_to")
NOT_USED = (None, "", "not used", "not_used", "ignored", "unused")


def check_columns(exp_cols, answer, letter_key):
    listed = answer.get("columns") if isinstance(answer, dict) else None
    if not isinstance(listed, list) or not listed:
        return ["columns: the import's answer lists no columns (expected `columns`, one entry per column read or not used)"]
    out = []
    for c in exp_cols:
        want = c[letter_key]
        same_table = lambda x: x.get("sheet") in (None, c["sheet"]) and x.get("table_header_row") in (None, c["table_header_row"])  # noqa: E731
        hit = next((x for x in listed if isinstance(x, dict) and str(x.get("column") or x.get("letter") or "").upper() == want and same_table(x)), None)
        if hit is None:
            hit = next((x for x in listed if isinstance(x, dict) and " ".join(str(x.get("header") or "").split()).lower() == c["header"].lower()
                        and same_table(x)), None)
        if hit is None:
            out.append(f"columns: {c['sheet']}!{want} '{c['header']}' is not listed")
            continue
        got = next((hit[k] for k in READ_AS if k in hit), None)
        got = "not used" if (got in NOT_USED or hit.get("used") is False) else got
        if got != c["field"]:
            out.append(f"columns: {c['sheet']}!{want} '{c['header']}' read as {got!r}, expected {c['field']!r}")
        elif c["field"] == "not used":
            k = hit.get("kind") or hit.get("category")
            if (c["kind"] == "grouping") != (k == "grouping"):
                out.append(f"columns: {c['sheet']}!{want} '{c['header']}' not used as {k!r}, expected {c['kind']!r}")
            if hit.get("lands_in"):
                out.append(f"columns: {c['sheet']}!{want} '{c['header']}' is not used but says it lands in {hit['lands_in']!r}")
        else:
            li = str(hit.get("lands_in") or "").lower()
            missing = [w for w in LANDS_WORDS[c["field"]] if w not in li]
            if not li or missing:
                out.append(f"columns: {c['sheet']}!{want} '{c['header']}' lands_in {hit.get('lands_in')!r} does not say {missing} (PLAN.md §54.10: {c['lands_in']})")
    return out


def check_one(client, name, only_first=False):
    exp = json.loads((HERE / "expected" / f"{name}.json").read_text())
    res = {"name": name, "failures": [], "notes": []}
    first, answer = import_lines(client, HERE / exp["file"], f"{name} (1)")
    if first is None:
        res["failures"].append(f"import refused: {answer}")
        return res
    if len(first) != len(exp["lines"]):
        res["failures"].append(f"{len(first)} lines, expected {len(exp['lines'])}: got {[field(l, 'name') for l in first]}")
    for i, (e, g) in enumerate(zip(exp["lines"], first), start=1):
        diffs, notes = compare(e, g, answer)
        res["failures"] += [f"line {i} ({e['sheet']}!{e['row']} {e['name']}): {d}" for d in diffs]
        res["notes"] += [f"line {i}: {n}" for n in notes]
    # near-ties shown for confirmation
    by_pos = {(e["sheet"], e["row"]): i for i, e in enumerate(exp["lines"])}
    for c in exp["confirm"]:
        i = by_pos[(c["sheet"], c["row"])]
        line = first[i] if i < len(first) else {}
        shown = json.dumps(field(line, "candidates"), default=str) + json.dumps(answer, default=str)
        missing = [si for si in c["candidates"] if si not in shown]
        if missing:
            res["failures"].append(f"confirm {c['sheet']}!{c['row']} {c['name']}: {missing} not offered (candidates {field(line, 'candidates')})")
    # rows that are not scope: none of them is a line (counted above); totals listed when the answer lists skipped rows
    listed = answer.get("rows_skipped")
    if isinstance(listed, list):
        rows = {(s.get("sheet"), s.get("sheet_row")) for s in listed} | {(None, s.get("sheet_row")) for s in listed}
        for s in exp["skipped"]:
            if s["reason"] in ("total", "subtotal", "grand_total") and (s["sheet"], s["row"]) not in rows and (None, s["row"]) not in rows:
                res["failures"].append(f"skipped {s['sheet']}!{s['row']} ({s['reason']}: {s.get('text')}) is not listed in rows_skipped")
    res["failures"] += check_columns(exp["columns"], answer, "column")
    if only_first:
        return res
    # determinism: the same file again, and the copy with its columns shuffled
    again, _ = import_lines(client, HERE / exp["file"], f"{name} (2)")
    shuffled, ans3 = import_lines(client, HERE / exp["shuffled"], f"{name} (shuffled)")
    base = [normal(l) for l in first]
    if again is None or [normal(l) for l in again] != base:
        res["failures"].append("determinism: the same file imported twice gave different lines")
    if shuffled is None:
        res["failures"].append(f"determinism: the shuffled copy was refused: {ans3}")
    else:
        res["failures"] += [f"shuffled copy: {f}" for f in check_columns(exp["columns"], ans3, "shuffled_column")]
    if shuffled is not None and [normal(l) for l in shuffled] != base:
        diff = [(a, b) for a, b in zip(base, [normal(l) for l in shuffled]) if a != b][:2]
        res["failures"].append(f"determinism: the shuffled copy gave different lines ({len(shuffled)} vs {len(first)}): {diff}")
    return res


def refuse_shared_database():
    """The corpus writes estimates: never into the builder's database `estimator` (QA uses estimator_qa)."""
    import os
    from app import config
    info = config.conninfo()
    name = os.environ.get("PGDATABASE") or next((p.split("=", 1)[1] for p in str(info).split() if p.startswith("dbname=")), "")
    if name.strip() == "estimator" or "/estimator?" in str(info) or str(info).rstrip("/").endswith("/estimator"):
        sys.exit("check.py: refusing to write to database 'estimator'; set PGDATABASE=estimator_qa")


def main():
    refuse_shared_database()
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", help="comma-separated prefixes, e.g. 05,11")
    ap.add_argument("--json", help="write the report here")
    ap.add_argument("--no-determinism", action="store_true")
    args = ap.parse_args()
    names = sorted(p.stem for p in (HERE / "expected").glob("*.json"))
    if args.only:
        names = [n for n in names if any(n.startswith(o) for o in args.only.split(","))]
    report = []
    with TestClient(create_app()) as client:
        for n in names:
            r = check_one(client, n, only_first=args.no_determinism)
            report.append(r)
            print(f"{'PASS' if not r['failures'] else 'FAIL'}  {n}" + ("" if not r["failures"] else f"  ({len(r['failures'])})"))
            for f in r["failures"][:12]:
                print("      ", f[:300])
    bad = sum(bool(r["failures"]) for r in report)
    print(f"\n{len(report) - bad} of {len(report)} worksheets pass")
    if args.json:
        Path(args.json).write_text(json.dumps(report, indent=1, default=str))
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
