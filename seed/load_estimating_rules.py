#!/usr/bin/env python3
"""Seed the version 2 rule set and rate card from the checksummed sources (PLAN.md §49,
handoff_v2/docs/10 §9; the shared-role bands PLAN.md §52.3, §53.4 P2, §53.9 point 3).

Sources, all under handoff/sources/estimating/ and listed in handoff/sources/SHA256SUMS.txt:
  Estimating_Rule_Model.xlsx   the only rule authority (decision D-AUTH). Parameters!A5:D44 hold
                               P1–P40; A48:C50 the builder ladder; A55:C57 the location map; the
                               two Calc constants are E87 (Change Management share, 1) and the
                               tier-1 Technical Director value in the formula of I90 (0).
  Rate_Card-2026-10-16.xlsx    the Professional Services rate card export: 34 roles, bill and
                               cost rate, every currency USD.
  shared_role_bands.json       the weekly-hour values the shared roles are rounded to
                               (ratioRoles.bands), the product owner's decision of 2026-11-17.
                               They are not in the workbook, which is not changed.

What it writes:
  estimate.calculation_rule_version  one row 'v2.0.0', PUBLISHED and active, params per
                                     document 10 §4.1, source_file and source_sha256 set;
                                     'v1-hours-only' becomes inactive (its row is otherwise
                                     untouched; the 0025 trigger allows only is_active to move)
  estimate.rate_card_version         'PSA-2026-10-16', loaded as a draft, then published
                                     (effective_from = the export date) and active
  estimate.rate_card_rate            the 34 rows, role names and rates copied unchanged

Idempotent: if 'v2.0.0' exists with the same source_sha256 nothing is written for the rule set;
with a different one the loader aborts (a changed source needs a new version through the
Admin Console, never a rewrite). source_sha256 stays the workbook's checksum, so the key of this
rule is unchanged: a fresh database is seeded with 'v2.0.0' carrying the bands, and a database
that already holds 'v2.0.0' is left exactly as it is (a published version is never edited). The
bands file and its checksum are recorded in the seeded row's change note.

THE RULES COME FROM THE CODE AT DEPLOY (PLAN.md §53.9 answer 14, release 2.1.1). After loading, the
ACTIVE rule set is compared with the rules these sources make. Equal: nothing more is done. Not
equal and not satisfying the current parameter model (an older release's v2.0.0, say): the next
version is published from the sources, by the application's own publish (app.jobs.
publish_rules_from_sources), and one line says what it did. Not equal but satisfying the model: it
is left as published. Nothing is ever asked of the Admin Console. The card is the same: present with the same 34 rates means
done; present with different rates aborts. The staffing block (staffed role names, the
priced-as map and the Solution Architect scope labels) is decisions RC and MS of
handoff_v2/docs/08 §3, carried here as the record of those decisions; the platform aliases
are gsim.platform's abbreviations plus the MuleSoft spellings of document 10 §4.1.

The output must equal handoff_v2/tests/v2_seed_expected.json exactly (SEED-001).
"""
import hashlib
import json
import os
import re
import sys
from datetime import date
from pathlib import Path

import openpyxl
import psycopg2
import psycopg2.extras as ex

REPO = Path(__file__).resolve().parent.parent
SOURCES = REPO / "handoff" / "sources" / "estimating"
WORKBOOK = SOURCES / "Estimating_Rule_Model.xlsx"
RATE_CARD = SOURCES / "Rate_Card-2026-10-16.xlsx"
SHARED_ROLE_BANDS = SOURCES / "shared_role_bands.json"
RULE_VERSION = "v2.0.0"
RATE_CARD_VERSION = "PSA-2026-10-16"
RATE_CARD_DATE = date(2026, 10, 16)
EXPECTED_RATES = 34

# Parameters!A5:D44 → params path (document 10 §4.1). The workbook ID is the key; the value
# lands at the path. Nothing here is a number: every number is read from the workbook.
PARAMETER_PATHS = {
    "P1": ("time", "hoursPerFteWeek"), "P2": ("time", "sprintLengthWeeks"),
    "P3": ("rounding", "step"), "P4": ("rounding", "min"), "P5": ("rounding", "max"),
    "P6": ("buildRoles", "postBuildPct"),
    "P7": ("ratioRoles", "businessAnalystPct"), "P8": ("ratioRoles", "projectManagerPct"),
    "P9": ("ratioRoles", "solutionArchitectPct"), "P10": ("ratioRoles", "solutionArchitectMinPlatformHours"),
    "P11": ("ratioRoles", "offshoreQaPct"), "P12": ("ratioRoles", "dataArchitectMulesoftPct"),
    "P13": ("fixedRoles", "principalLowHrsPerWeek"), "P14": ("fixedRoles", "mediumHrsPerWeek"),
    "P15": ("fixedRoles", "highHrsPerWeek"),
    "P16": ("scopedRoles", "dataArchitectAssessmentHrsPerWeek"),
    "P17": ("size", "smallBelowHours"), "P18": ("size", "mediumUpToHours"),
    "P19": ("contingencyPct", "Low"), "P20": ("contingencyPct", "Medium"), "P21": ("contingencyPct", "High"),
    "P22": ("phases", "preKickoffWeeks"), "P23": ("phases", "preKickoffWeeksNewLogoHigh"),
    "P24": ("phases", "discoveryMinWeeks"), "P25": ("phases", "sprint0Threshold"),
    "P26": ("phases", "sprint0Weeks"), "P27": ("phases", "sprint0WeeksLarge"),
    "P28": ("phases", "uatExtraWeeksHigh"), "P29": ("phases", "trainingSmallMaxSprints"),
    "P30": ("phases", "trainingSmallWeeks"), "P31": ("phases", "trainingLargeMinSprints"),
    "P32": ("phases", "trainingLargeWeeks"), "P33": ("phases", "trainingMidWeeks"),
    "P34": ("phases", "goLiveWeeks"), "P35": ("phases", "postGoLiveWeeks"),
    "P36": ("scopeRoleLabels", "developer"), "P37": ("scopeRoleLabels", "consultant"),
    "P38": ("scopeRoleLabels", "changeManagement"), "P39": ("scopeRoleLabels", "dataArchitect"),
    "P40": ("platformLabels", "mulesoft"),
}

# decisions RC and MS (handoff_v2/docs/08 §3): the staffed role names are the rate-card names,
# Business Analyst Consultant is priced as Consultant, the QA role prints as Offshore QA Engineer
STAFFING = {
    "roleNames": {
        "principal": "Principal Consultant", "technicalDirector": "Technical Director",
        "projectManager": "Project Manager", "businessAnalyst": "Business Analyst Consultant",
        "solutionArchitect": "Solution Architect", "offshoreQa": "Offshore QA Engineer",
        "dataArchitect": "Data Architect", "changeManagement": "Change Management Consultant",
    },
    "pricedAs": {"Business Analyst Consultant": "Consultant"},
}
# the MuleSoft spellings a worksheet import has carried (document 10 §4.1, decision MS)
MULESOFT_SPELLINGS = ("mulesoft", "mule soft", "mule", "anypoint", "anypoint platform",
                      "mulesoft anypoint", "mulesoft anypoint platform", "plt-ms")


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def number(v):
    """A workbook number as JSON writes it: an integral float is an int (40.0 → 40)."""
    if isinstance(v, bool):
        raise ValueError(f"unexpected boolean {v!r}")
    if isinstance(v, float) and v.is_integer():
        return int(v)
    return v


def read_shared_role_bands() -> list:
    """ratioRoles.bands from its checksummed source: a list of numbers, exactly as the file holds
    them. Whether they are a valid set (ascending, positive) is the publish validation's rule
    (backend/app/rule_params.py); the loader only refuses what is not a list of numbers."""
    doc = json.loads(SHARED_ROLE_BANDS.read_text(encoding="utf-8"))
    if doc.get("parameter") != "ratioRoles.bands":
        raise SystemExit(f"ABORT: {SHARED_ROLE_BANDS.name} is for {doc.get('parameter')!r}, expected 'ratioRoles.bands'")
    bands = doc.get("bands")
    if not isinstance(bands, list) or not bands or any(isinstance(b, bool) or not isinstance(b, (int, float)) for b in bands):
        raise SystemExit(f"ABORT: {SHARED_ROLE_BANDS.name} 'bands' is {bands!r}, expected a list of numbers")
    return [number(b) for b in bands]


def read_rule_params(conn) -> dict:
    wbf = openpyxl.load_workbook(WORKBOOK, data_only=False)
    wbv = openpyxl.load_workbook(WORKBOOK, data_only=True)
    pf, pv, cf, cv = wbf["Parameters"], wbv["Parameters"], wbf["Calc"], wbv["Calc"]

    params = {"schema": 1, "time": {}, "rounding": {}, "buildRoles": {}, "ratioRoles": {}, "fixedRoles": {},
              "scopedRoles": {}, "size": {}, "contingencyPct": {}, "phases": {}, "scopeRoleLabels": {},
              "platformLabels": {}}
    seen = []
    for row in range(5, 45):                                   # Parameters!A5:D44
        pid, value = pv[f"A{row}"].value, pv[f"D{row}"].value
        if pid != f"P{row - 4}":
            raise SystemExit(f"ABORT: Parameters!A{row} is {pid!r}, expected P{row - 4}: the workbook layout changed")
        if value is None:
            raise SystemExit(f"ABORT: Parameters!D{row} ({pid}) is blank")
        group, key = PARAMETER_PATHS[pid]
        params[group][key] = value if isinstance(value, str) else number(value)
        seen.append(pid)
    # Calc E87: the Change Management share, a constant cell
    e87 = cf["E87"].value
    if isinstance(e87, str) or e87 is None:
        raise SystemExit(f"ABORT: Calc!E87 is {e87!r}, expected a constant (the Change Management share)")
    params["ratioRoles"]["changeManagementPct"] = number(e87)
    # the shared-role bands: not in the workbook; from their own checksummed file (PLAN.md §52.3)
    params["ratioRoles"]["bands"] = read_shared_role_bands()
    # Calc I90: =IF(Tier=3,Fixed_High,IF(Tier=2,Fixed_Med,<tier-1 value>)) — the tier-1 value is the
    # formula's last literal
    i90 = cf["I90"].value
    m = re.fullmatch(r"=IF\(Tier=3,Fixed_High,IF\(Tier=2,Fixed_Med,([0-9.]+)\)\)", str(i90).replace(" ", ""))
    if not m:
        raise SystemExit(f"ABORT: Calc!I90 is {i90!r}; expected IF(Tier=3,Fixed_High,IF(Tier=2,Fixed_Med,<value>))")
    params["fixedRoles"]["technicalDirectorLowHrsPerWeek"] = number(float(m.group(1)))
    # the builder ladder, Parameters!A48:C50 (a blank max = no limit)
    ladder = []
    for row in range(48, 51):
        b, lo, hi = pv[f"A{row}"].value, pv[f"B{row}"].value, pv[f"C{row}"].value
        if b is None or lo is None:
            raise SystemExit(f"ABORT: Parameters!A{row}:C{row} ladder rung is blank")
        ladder.append({"builders": number(b), "minSprints": number(lo), "maxSprints": None if hi is None else number(hi)})
    params["builderLadder"] = ladder
    # the location map, Parameters!A55:C57
    locmap = {}
    for row in range(55, 58):
        loc, dev, cons = pv[f"A{row}"].value, pv[f"B{row}"].value, pv[f"C{row}"].value
        if not (loc and dev and cons):
            raise SystemExit(f"ABORT: Parameters!A{row}:C{row} location row is blank")
        locmap[loc] = {"developerLane": dev, "consultantLane": cons}
    if set(locmap) != {"Onshore", "Nearshore", "Offshore"}:
        raise SystemExit(f"ABORT: location map rows are {sorted(locmap)}, expected Onshore, Nearshore, Offshore")
    params["locationMap"] = locmap
    params["staffing"] = json.loads(json.dumps(STAFFING))
    # platforms: canonical names from gsim.platform, aliases from the abbreviations + the MuleSoft spellings
    cur = conn.cursor()
    cur.execute("SELECT platform_abbr, platform_name FROM gsim.platform ORDER BY platform_name")
    rows = cur.fetchall()
    if not rows:
        raise SystemExit("ABORT: gsim.platform is empty; load the master first")
    canonical = [name for _abbr, name in rows]
    aliases = {abbr.lower(): name for abbr, name in rows}
    mule = params["platformLabels"]["mulesoft"]
    if mule not in canonical:
        raise SystemExit(f"ABORT: P40 {mule!r} is not a gsim.platform")
    for spelling in MULESOFT_SPELLINGS:
        aliases[spelling] = mule
    params["platforms"] = {"canonical": canonical, "aliases": aliases}
    return params


def read_rate_card() -> list[tuple[str, float, float]]:
    ws = openpyxl.load_workbook(RATE_CARD, data_only=True).worksheets[0]
    rows = [r[:6] for r in ws.iter_rows(values_only=True) if any(c is not None for c in r[:6])]
    header = [str(h) for h in rows[0]]
    if not (header[1].startswith("Resource Role") and header[2] == "Bill Rate Currency"
            and header[3] == "Bill Rate" and header[4] == "Cost Rate Currency" and header[5] == "Cost Rate"):
        raise SystemExit(f"ABORT: unexpected rate card columns: {header}")
    rates = []
    for r in rows[1:]:
        role, bill_ccy, bill, cost_ccy, cost = r[1], r[2], r[3], r[4], r[5]
        if bill_ccy != "USD" or cost_ccy != "USD":
            raise SystemExit(f"ABORT: RATE_CARD_CURRENCY — {role!r} is priced in {bill_ccy}/{cost_ccy}, not USD")
        if not role or bill is None or cost is None:
            raise SystemExit(f"ABORT: incomplete rate card row {r[:6]}")
        rates.append((str(role), float(bill), float(cost)))
    if len(rates) != EXPECTED_RATES or len({r[0] for r in rates}) != EXPECTED_RATES:
        raise SystemExit(f"ABORT: expected {EXPECTED_RATES} distinct roles, got {len(rates)} rows / {len({r[0] for r in rates})} roles")
    return rates


def connect():
    dsn = os.environ.get("DATABASE_URL")
    if dsn:
        return psycopg2.connect(dsn)
    return psycopg2.connect(
        host=os.environ.get("PGHOST", "localhost"), port=os.environ.get("PGPORT", "5432"),
        dbname=os.environ.get("PGDATABASE", "estimator"), user=os.environ.get("PGUSER", "postgres"),
        password=os.environ.get("PGPASSWORD", "pg"),
    )


def load_rule_set(conn, params: dict, digest: str, bands_digest: str) -> str:
    cur = conn.cursor()
    cur.execute("SELECT source_sha256, is_active, state FROM estimate.calculation_rule_version WHERE rule_version = %s",
                (RULE_VERSION,))
    row = cur.fetchone()
    if row:
        if row[0] != digest:
            raise SystemExit(f"ABORT: {RULE_VERSION} exists from a different source ({row[0][:12]}… vs {digest[:12]}…); "
                             "a changed workbook is a new version through the Admin Console, never a rewrite")
        return "already loaded"
    cur.execute("UPDATE estimate.calculation_rule_version SET is_active = false WHERE is_active")
    cur.execute(
        """
        INSERT INTO estimate.calculation_rule_version
          (rule_version, description, is_active, state, params, source_file, source_sha256,
           created_by, published_by, published_at, change_note)
        VALUES (%s, %s, true, 'PUBLISHED', %s, %s, %s, 'seed', 'seed', now(), %s)
        """,
        (RULE_VERSION, "Estimating Rule Model (the workbook's parameters, ladder, location map and Calc constants; "
                       "staffing model per decisions RC and MS)",
         ex.Json(params), WORKBOOK.name, digest,
         f"Seeded from {WORKBOOK.name} and {SHARED_ROLE_BANDS.name} (sha256 {bands_digest})"),
    )
    return "loaded"


def load_rate_card(conn, rates, digest: str) -> str:
    cur = conn.cursor()
    cur.execute("SELECT 1 FROM estimate.rate_card_version WHERE rate_card_version = %s", (RATE_CARD_VERSION,))
    if cur.fetchone():
        cur.execute("SELECT staffing_role, bill_rate, cost_rate FROM estimate.rate_card_rate WHERE rate_card_version = %s",
                    (RATE_CARD_VERSION,))
        have = {r[0]: (float(r[1]), float(r[2])) for r in cur.fetchall()}
        want = {r[0]: (r[1], r[2]) for r in rates}
        if have != want:
            raise SystemExit(f"ABORT: {RATE_CARD_VERSION} exists with different rates; a changed export is a new card "
                             "through the Admin Console, never a rewrite")
        return "already loaded"
    cur.execute("UPDATE estimate.rate_card_version SET is_active = false, effective_to = %s - 1 WHERE is_active",
                (RATE_CARD_DATE,))
    cur.execute(
        "INSERT INTO estimate.rate_card_version (rate_card_version, description, effective_from, effective_to, is_active) "
        "VALUES (%s, %s, NULL, NULL, false)",
        (RATE_CARD_VERSION, f"Professional Services rate card export 2026-10-16 ({RATE_CARD.name}, sha256 {digest[:8]}…)"),
    )
    ex.execute_values(cur, "INSERT INTO estimate.rate_card_rate (rate_card_version, staffing_role, bill_rate, cost_rate) VALUES %s",
                      [(RATE_CARD_VERSION, role, bill, cost) for role, bill, cost in rates])
    cur.execute("UPDATE estimate.rate_card_version SET effective_from = %s, is_active = true WHERE rate_card_version = %s",
                (RATE_CARD_DATE, RATE_CARD_VERSION))
    return "loaded"


def main() -> int:
    for path in (WORKBOOK, RATE_CARD, SHARED_ROLE_BANDS):
        if not path.exists():
            print(f"ABORT: {path} is missing", file=sys.stderr)
            return 1
    wb_digest, rc_digest, bands_digest = sha256(WORKBOOK), sha256(RATE_CARD), sha256(SHARED_ROLE_BANDS)
    conn = connect()
    try:
        params = read_rule_params(conn)
        rates = read_rate_card()
        cur = conn.cursor()
        cur.execute("SELECT 1 FROM information_schema.columns WHERE table_schema='estimate' AND table_name='calculation_rule_version' AND column_name='params'")
        if not cur.fetchone():
            print("ABORT: migration 0025 is not applied (calculation_rule_version.params is missing)", file=sys.stderr)
            return 1
        rules = load_rule_set(conn, params, wb_digest, bands_digest)
        card = load_rate_card(conn, rates, rc_digest)
        active_matches = active_params(conn) == params
        conn.commit()
    except SystemExit as e:
        conn.rollback()
        print(e, file=sys.stderr)
        return 1
    finally:
        conn.close()
    print(f"rule set {RULE_VERSION}: {rules} ({WORKBOOK.name}, sha256 {wb_digest[:12]}…; "
          f"{SHARED_ROLE_BANDS.name}, sha256 {bands_digest[:12]}…)")
    print(f"rate card {RATE_CARD_VERSION}: {card} ({len(rates)} roles, USD)")
    if active_matches:
        print("rule set: nothing to publish (the active rule set is the rules of the sources)")
        return 0
    # THE RULES COME FROM THE CODE AT DEPLOY (PLAN.md §53.9 answer 14). The active rule set is not the one the sources make:
    # if it does not satisfy the current parameter model, the next version is published from the sources through the
    # application's own publish (validated, one transaction, open revisions recalculated). Only here is the backend needed,
    # so a fresh database (whose seeded version is the sources') never imports it.
    return publish_from_sources(params)


def active_params(conn):
    cur = conn.cursor()
    cur.execute("SELECT params FROM estimate.calculation_rule_version WHERE is_active")
    row = cur.fetchone()
    return row[0] if row else None


def publish_from_sources(params: dict) -> int:
    sys.path.insert(0, str(REPO / "backend"))
    try:
        import psycopg
        from psycopg.rows import dict_row
        from app import config
        from app.jobs.publish_rules_from_sources import line_for_the_log, publish_from_sources as publish
    except ImportError as e:
        print(f"ABORT: the active rule set is not the rules of the sources and publishing them needs the backend ({e}); "
              "run this loader with the backend's Python (the image's, or .venv/bin/python)", file=sys.stderr)
        return 1
    with psycopg.connect(config.conninfo(), row_factory=dict_row) as conn:
        try:
            outcome = publish(conn, params)
        except SystemExit as e:
            conn.rollback()
            print(e, file=sys.stderr)
            return 1
        conn.commit()
    print(line_for_the_log(outcome))
    return 0


if __name__ == "__main__":
    sys.exit(main())
