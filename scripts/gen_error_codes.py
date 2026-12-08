"""Write docs/ERROR_CODES.md: every code the backend can answer with, once (PLAN.md §63, G6).

The codes are read from the source, so the document cannot name a code that is gone or miss one that was added;
backend/tests/test_pipeline_gaps.py fails when the two differ. Run from the repository root:

    python scripts/gen_error_codes.py
"""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / "backend" / "app"
CODE = re.compile(r'"code":\s*"([A-Z][A-Z0-9_]+)"')
NAMED = re.compile(r'^[A-Z_]+ = "((?:ESTIMATE|REVISION|LINE)_[A-Z_]+)"', re.M)
BY_STATUS = re.compile(r"_CODE_BY_STATUS = \{([^}]+)\}")
RULE = re.compile(r'"rule":\s*\(?\s*f?"([^"\n]{12,})"')


def found() -> dict:
    """{code: {"status": set, "where": set, "rule": str | None}} for every code in backend/app."""
    out: dict = {}
    for path in sorted(APP.rglob("*.py")):
        text = path.read_text(encoding="utf-8")
        where = str(path.relative_to(APP)).replace("\\", "/")
        hits = [(m.start(), m.group(1)) for m in CODE.finditer(text)] + [(m.start(), m.group(1)) for m in NAMED.finditer(text)]
        for at, code in hits:
            entry = out.setdefault(code, {"status": set(), "where": set(), "rule": None})
            entry["where"].add(where)
            status = re.findall(r"status_code=(\d{3})", text[max(0, at - 260):at])
            if status:
                entry["status"].add(status[-1])
            rule = RULE.search(text[at:at + 320])
            if rule and entry["rule"] is None:
                entry["rule"] = re.sub(r"\{[^}]*\}", "…", rule.group(1)).strip()
        # a code held in a constant: its status and its sentence are where the constant is used
        for m in re.finditer(r'^([A-Z_]+) = "((?:ESTIMATE|REVISION|LINE)_[A-Z_]+)"', text, re.M):
            entry = out[m.group(2)]
            for use in re.finditer(r'"code":\s*' + m.group(1) + r'\b', text):
                rule = RULE.search(text[use.start():use.start() + 400])
                if rule and entry["rule"] is None:
                    entry["rule"] = re.sub(r"\{[^}]*\}", "…", rule.group(1)).strip()
            status = re.findall(r"(\d{3}) " + m.group(2), text)
            entry["status"].update(status[:1])
        for block in BY_STATUS.findall(text):
            for status, code in re.findall(r'(\d+): "([A-Z_]+)"', block):
                entry = out.setdefault(code, {"status": set(), "where": set(), "rule": None})
                entry["status"].add(status)
                entry["where"].add(where)
    return out


def codes() -> set:
    return set(found())


HEAD = """# Error codes

Every code the Estimator's backend answers with, each listed once. Generated from the source by
`scripts/gen_error_codes.py`; do not edit the table by hand. `backend/tests/test_pipeline_gaps.py` fails when a
code is added to the source and not to this document, or the other way round.

## The shape of a refusal

A route refuses with an HTTP status and a body of this shape:

```json
{"detail": {"code": "OVERRIDE_AMBIGUOUS", "rule": "one sentence saying what was refused and why"}}
```

A validation refusal (HTTP 422, code `VALIDATION`) also names the fields:

```json
{"detail": {"code": "VALIDATION", "rule": "quantity: Input should be greater than 0",
            "fields": [{"field": "quantity", "message": "Input should be greater than 0"}]}}
```

Through the connector the same refusal is a tool result with `isError: true`, whose text is:

```json
{"status": 422, "refused": {"code": "VALIDATION", "rule": "...", "fields": [{"field": "quantity", "message": "..."}]}}
```

`status` is the HTTP status. `refused.code` and `refused.rule` are always there. `refused.fields` is there for
`VALIDATION`, and may be empty. A refusal may carry more members beside these (for example `gates` and
`settings_received` on `ESTIMATE_GATES_FAILED`); a client reads `code`, shows `rule`, and ignores what it does not
know. An argument the connector refuses itself (a missing required argument, a `detail` or `client` outside its
list) has the same shape and also keeps `error` and, for a missing argument, `missing`.

A code with no status in the table is not a refusal of a request: it names a check, a gate's problem, a row of an
import or a line of a report, and arrives inside a successful answer or inside another refusal's detail.

The six a client meets most while estimating: `VALIDATION` (422, an argument of the wrong kind or out of range,
such as quantity 0 or level 4), `SCOPE_ITEM_NOT_FOUND` (404), `NO_LINES` (409, nothing to calculate),
`OVERRIDE_AMBIGUOUS` (422, adjusted hours and clear-the-adjustment sent together), `ID_TAKEN` (409, an id that
belongs to someone else or to another revision) and `ESTIMATE_GATES_FAILED` (409, a blocking gate; the detail
lists every gate). Someone else's estimate answers `FORBIDDEN` (403) with nothing of the estimate in it.

## The codes

| Code | HTTP status | Raised in | What it says |
|---|---|---|---|
"""


def write() -> Path:
    rows = []
    for code, e in sorted(found().items()):
        status = ", ".join(sorted(e["status"])) or "—"
        where = ", ".join(f"`{w}`" for w in sorted(e["where"])[:3]) + (" and others" if len(e["where"]) > 3 else "")
        rule = (e["rule"] or "").replace("|", "\\|")
        rows.append(f"| `{code}` | {status} | {where} | {rule[:160]} |")
    dest = ROOT / "docs" / "ERROR_CODES.md"
    dest.write_text(HEAD + "\n".join(rows) + "\n", encoding="utf-8")
    return dest


if __name__ == "__main__":
    print(f"{len(found())} codes -> {write().relative_to(ROOT)}")
