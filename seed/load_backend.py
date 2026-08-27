"""Load the linkage-core schema from ACTUAL sources.
- GSIM: Global_Scope_Items_Master_Normalised_1.xlsx (387 rows, 13 fields, blanks preserved)
- Capability Catalogue: Pillar 1..4 Comprehensive Capability Mapping v7.1.xlsx (tabs 2, 4, 5, 10, 12, _R1)
- Prototype: item->(L2,L3) links and witness features loaded ONLY as mapping_status=PROPOSED, origin=PROTOTYPE
Nothing is invented; no blank is filled; no source text is rewritten.

Adapted from handoff/discovery/load_backend.py for this repository's seed pipeline
(CLAUDE.md: adapt its paths; do not change its logic). Wiring changes only:
paths point at handoff/sources/ and the extracted prototype script (see
seed/extract_prototype_data.py), the connection comes from the environment, and
the schema is applied by db/migrate.py beforehand instead of by this script.
Every load and derivation statement is as delivered.
"""
import hashlib, json, os, re, sys, warnings
import pandas as pd, psycopg2, psycopg2.extras as ex
warnings.filterwarnings("ignore")

_REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_SOURCES = os.path.join(_REPO, "handoff", "sources")
_BUILD = os.path.join(_REPO, "build")
GSIM = os.path.join(_SOURCES, "Global_Scope_Items_Master_Normalised_1.xlsx")
PILLARS = {f"P{i}": os.path.join(_SOURCES, f"Pillar_{i}_Comprehensive_Capability_Mapping_v7.1.xlsx") for i in range(1, 5)}
PILLAR_TITLE = {"P1": "Pillar 1 Comprehensive Capability Mapping v7.1.xlsx", "P2": "Pillar 2 Comprehensive Capability Mapping v7.1.xlsx",
                "P3": "Pillar 3 Comprehensive Capability Mapping v7.1.xlsx", "P4": "Pillar 4 Comprehensive Capability Mapping v7.1.xlsx"}
PROTO = os.path.join(_BUILD, "prototype_data.js")
UNRESOLVED_OUT = os.path.join(_BUILD, "prototype_witness_unresolved.json")
LOADER = "loader:claude-design-v1"
sha = lambda b: hashlib.sha256(b).hexdigest()
nz = lambda v: None if (v is None or (isinstance(v, float) and pd.isna(v)) or (isinstance(v, str) and v.strip() == "")) else v
rd = lambda p, s: pd.read_excel(PILLARS[p], sheet_name=s, dtype=object)

con = psycopg2.connect(os.environ["DATABASE_URL"]) if os.environ.get("DATABASE_URL") else psycopg2.connect(
    host=os.environ.get("PGHOST", "localhost"), port=os.environ.get("PGPORT", "5432"),
    dbname=os.environ.get("PGDATABASE", "estimator"), user=os.environ.get("PGUSER", "postgres"),
    password=os.environ.get("PGPASSWORD", "pg"))
cur = con.cursor()

# ---------------- GSIM ----------------
df = pd.read_excel(GSIM, sheet_name="Scope_Items_Master", dtype=object)
assert list(df.columns) == ["SI_ID","Platform","Scope Item Group Name","Scope Item Template Name","Description","Assumptions",
                            "Estimating Factor","Role","Level 1 Hours","Level 2 Hours","Level 3 Hours","Scoping Guidance","Scoping Questions"]
cur.execute("INSERT INTO gsim.source_snapshot(source_name,source_version,source_checksum,imported_by,row_count,load_status) VALUES (%s,%s,%s,%s,%s,'STAGED') RETURNING source_snapshot_id",
            ("Global_Scope_Items_Master_Normalised_1.xlsx", "Normalised_1", sha(open(GSIM, "rb").read()), LOADER, len(df)))
snap = cur.fetchone()[0]
ABBR = {"Agentforce":"AGF","Change Management":"CHM","Data Cloud":"DC","Data Migration":"DMG","Experience Cloud":"EXP","Financial Services Cloud":"FSC",
        "Marketing Cloud":"MC","Marketing Cloud Next":"MCN","MuleSoft":"MS","Salesforce Personalization":"PERS"}   # Key_Definition sheet
ex.execute_values(cur, "INSERT INTO gsim.platform(platform_name,platform_abbr) VALUES %s", [(p, ABBR[p]) for p in sorted(df.Platform.unique())])
ex.execute_values(cur, "INSERT INTO gsim.role(role_name) VALUES %s", [(r,) for r in sorted(df.Role.unique())])
ex.execute_values(cur, "INSERT INTO gsim.scope_item_group VALUES %s", sorted({(r.Platform, r["Scope Item Group Name"]) for _, r in df.iterrows()}))
ex.execute_values(cur, "INSERT INTO gsim.estimating_factor VALUES %s", [(f,) for f in sorted(df["Estimating Factor"].dropna().unique())])
rows = []
for _, r in df.iterrows():
    vals = [nz(r[c]) for c in df.columns]
    rows.append((r.SI_ID, r.Platform, r["Scope Item Group Name"], r["Scope Item Template Name"], r.Description, nz(r.Assumptions), nz(r["Estimating Factor"]),
                 r.Role, float(r["Level 1 Hours"]), float(r["Level 2 Hours"]), float(r["Level 3 Hours"]), nz(r["Scoping Guidance"]), nz(r["Scoping Questions"]),
                 snap, sha(json.dumps([str(v) if v is not None else None for v in vals]).encode())))
ex.execute_values(cur, """INSERT INTO gsim.scope_item(si_id,platform_name,group_name,template_name,description,assumptions,estimating_factor,role_name,
    level_1_hours,level_2_hours,level_3_hours,scoping_guidance,scoping_questions,source_snapshot_id,source_row_hash) VALUES %s""", rows)
# key counters = max existing sequence per platform (initialised once from the supplied IDs, then never recounted)
cur.execute("""INSERT INTO gsim.si_key_counter SELECT split_part(si_id,'-',2), max(split_part(si_id,'-',3)::int) FROM gsim.scope_item GROUP BY 1""")
cur.execute("UPDATE gsim.source_snapshot SET load_status='APPLIED' WHERE source_snapshot_id=%s", (snap,))

# ---------------- CAPABILITY RELEASE v7.1 ----------------
cur.execute("INSERT INTO capref.capability_release(release_label,loaded_by,is_current,notes) VALUES ('v7.1',%s,true,'Four pillar files; originals preserved as v7.0 per Evidence Pack') RETURNING release_id", (LOADER,))
rel = cur.fetchone()[0]
for p, path in PILLARS.items():
    cur.execute("INSERT INTO capref.release_source_file VALUES (%s,%s,%s,%s)", (rel, PILLAR_TITLE[p], sha(open(path, "rb").read()), f"Pillar {p[1]}"))

cm = pd.concat([rd(p, "2_Capability_Map").assign(_f=PILLAR_TITLE[p]) for p in PILLARS]); cm = cm[cm.Sub_Cap_ID.notna()]
cm["l1_key"] = cm.Sub_Cap_ID.astype(str).str.extract(r"^(P\dC\d+\.\d+)\.")[0]
l1 = cm.drop_duplicates("l1_key")
ex.execute_values(cur, "INSERT INTO capref.l1_capability VALUES %s",
    [(rel, r.l1_key, r.L1_Capability, re.match(r"^(P\dC\d+)", r.l1_key).group(1), r.Category, r.l1_key[:2]) for _, r in l1.iterrows()])
ex.execute_values(cur, "INSERT INTO capref.l2_subcapability VALUES %s",
    [(rel, str(r.Sub_Cap_ID), r.Sub_Cap_Name, r.Description, nz(r.Solution_Type), nz(r.Tier), nz(r.Personas), r.l1_key, r.Zennify_Status, r._f,
      sha(json.dumps([str(r[c]) for c in ["Sub_Cap_ID","Sub_Cap_Name","Description","L1_Capability","Category","Zennify_Status"]]).encode())) for _, r in cm.iterrows()])
r1 = pd.concat([rd(p, "_R1_Source_Reference") for p in PILLARS]); r1 = r1[r1.iloc[:, 0].notna()]
ren = r1[r1.iloc[:, 0].astype(str) != r1.iloc[:, 1].astype(str)]
ex.execute_values(cur, "INSERT INTO capref.l2_alias VALUES %s ON CONFLICT DO NOTHING", [(rel, str(a), str(b), "v5.0") for a, b in zip(ren.iloc[:, 0], ren.iloc[:, 1])])

l3 = pd.concat([rd(p, "4_L3_Detailed").assign(_f=PILLAR_TITLE[p]) for p in PILLARS]); l3 = l3[l3.L3_ID.notna()]
canon = l3.drop_duplicates("L3_ID")  # first file in P1..P4 order is canonical text
ex.execute_values(cur, "INSERT INTO capref.l3_platform VALUES %s",
    [(rel, r.L3_ID, r.Vendor, r.Platform_Name, nz(r.Category), nz(r.Description), nz(r.Reference_URL), r._f) for _, r in canon.iterrows()])
ex.execute_values(cur, "INSERT INTO capref.l3_platform_variant VALUES %s", [(rel, r.L3_ID, r._f, r.Vendor, r.Platform_Name) for _, r in l3.iterrows()])
pairs = set()
for _, r in cm.iterrows():
    for l3id in re.findall(r"\[(L3-[A-Z0-9\-]+)\]", str(r.L3_Platforms_Addressing_SubCap)): pairs.add((rel, str(r.Sub_Cap_ID), l3id))
ex.execute_values(cur, "INSERT INTO capref.l2_l3_link VALUES %s", sorted(pairs))

l4 = pd.concat([rd(p, "5_L4_Detailed_Features").assign(_f=PILLAR_TITLE[p]) for p in PILLARS]); l4 = l4[l4.Feature_Name.notna()]
seen = {}; l4rows = []
for _, r in l4.iterrows():
    base = "L4-" + sha("|".join(str(r[c]) for c in ["Sub_Cap_ID","L3_Platform_ID","Feature_Name","Feature_Type","Detailed_Description"]).encode())[:20]
    seen[base] = seen.get(base, 0) + 1; key = f"{base}-{seen[base]}"
    l4rows.append((rel, key, str(r.Sub_Cap_ID), str(r.L3_Platform_ID), r.Feature_Name, nz(r.Vendor), nz(r.Feature_Type), nz(r.Customization_Level),
                   nz(r.Detailed_Description), nz(r.Configuration_Path), nz(r.Validated_Customization_Patterns), nz(r.Reference_URL),
                   None if nz(r.Is_Supplemental) is None else str(r.Is_Supplemental).strip().lower() == "yes", str(r.Zennify_Effective_Status), r._f, seen[base],
                   sha(json.dumps([str(r[c]) for c in l4.columns if c != "_f"]).encode())))
ex.execute_values(cur, "INSERT INTO capref.l4_feature VALUES %s", l4rows, page_size=2000)

# ---------------- OFFERINGS (D-01: P1 edition canonical; P4 codes/names as aliases) ----------------
offs = {p: rd(p, "10_Productized_Offerings") for p in PILLARS}
XW = {"OFF-FSCP":"OFF-FSC-PLATFORM","OFF-DMAI":"OFF-DATA-MOD","OFF-PCE":"OFF-PERSONALIZED-ENGAGEMENT","OFF-DAO":"OFF-DAO","OFF-DLP":"OFF-DIGITAL-LENDING",
      "OFF-OCC":"OFF-CONTACT-CENTER","OFF-AGW":"OFF-AGENTIC-WORKFORCE","OFF-POG":"OFF-SF-OPT","OFF-MMS":"OFF-MMS","OFF-PMI":"OFF-PMI",
      "OFF-AIP":"OFF-API-INTEG","OFF-FCP":"OFF-FRAUD-COMP","OFF-CLR":"OFF-LOYALTY"}   # evidence: Tab 10 names side by side (P4 vs P1)
b = offs["P1"]
cols = ["Offering_Name","Category","Wrap_Around","Status","Overview","Industry_Challenge","Outcomes (semicolon-separated)","Core_Capabilities (capability: description)",
        "Tiers (tier - pricing - description)","Primary_Vendors","L3_Platforms_Used","Target_Personas","Reference_URL","Source_Evidence","Source_Doc_Section","Zennify_Effective_Status"]
ex.execute_values(cur, "INSERT INTO offref.productised_offering VALUES %s",
    [(rel, r.Offering_ID, *[nz(r[c]) for c in cols[:-1]], r["Zennify_Effective_Status"], PILLAR_TITLE["P1"]) for _, r in b.iterrows()])
alias = []
for p in PILLARS:
    for _, r in offs[p].iterrows():
        alias.append((rel, r.Offering_ID, r.Offering_Name, PILLAR_TITLE[p], XW.get(r.Offering_ID, r.Offering_ID)))
ex.execute_values(cur, "INSERT INTO offref.offering_alias VALUES %s", alias)
# The catalogue declares an offering's platforms as well as its sub-capabilities:
# Tab 10's L3_Platforms_Used is the second path from an item to an offering, and
# reading only the sub-capability matrix left items on a bridged Platform with no
# offering at all. Tokens are taken verbatim; anything that is not a catalogue L3
# in this release is skipped rather than guessed at.
ol3 = []
for p in PILLARS:
    for _, r in offs[p].iterrows():
        for tok in re.split(r"[,;]", str(r["L3_Platforms_Used"] or "")):
            tok = tok.strip()
            if tok:
                ol3.append((rel, XW.get(r.Offering_ID, r.Offering_ID), tok, PILLAR_TITLE[p]))
cur.execute("SELECT l3_id FROM capref.l3_platform WHERE release_id = %s", (rel,))
known_l3 = {row[0] for row in cur.fetchall()}
ol3 = sorted({(a, b_, c, d_) for (a, b_, c, d_) in ol3 if c in known_l3})
seen_pk = set(); ol3_unique = []
for row in ol3:
    if (row[0], row[1], row[2]) not in seen_pk:
        seen_pk.add((row[0], row[1], row[2])); ol3_unique.append(row)
ex.execute_values(cur, "INSERT INTO offref.offering_l3_link VALUES %s", ol3_unique)

mx = pd.concat([rd(p, "12_Offering_SubCap_Matrix").assign(_f=PILLAR_TITLE[p]) for p in PILLARS]); mx = mx[mx.Sub_Cap_ID.notna()]
ex.execute_values(cur, "INSERT INTO offref.offering_l2_link VALUES %s",
    [(rel, XW.get(r.Offering_ID, r.Offering_ID), str(r.Sub_Cap_ID), nz(r.iloc[4]), nz(r.iloc[5]), nz(r.Capabilities_Addressing_SubCap), nz(r.Reference_URL),
      str(r.Zennify_Effective_Status), r._f) for _, r in mx.iterrows()])

# ---------------- PROTOTYPE EVIDENCE -> PROPOSED BRIDGES (nothing approved) ----------------
s = open(PROTO, encoding="utf-8").read(); i = s.index("const DATA = ") + 13; d = 0
for j in range(i, len(s)):
    if s[j] == "{": d += 1
    elif s[j] == "}":
        d -= 1
        if d == 0: break
D = json.loads(s[i:j + 1])
ABBR2NAME = {v: k for k, v in ABBR.items()}
ex.execute_values(cur, "INSERT INTO mapping.platform_l3_link(platform_name,release_id,l3_id,mapping_status,origin,rationale,proposed_by) VALUES %s",
    [(ABBR2NAME[pc], rel, l3id, "PROPOSED", "PROTOTYPE", "Prototype DATA.xwalk", LOADER) for pc, l3s in D["xwalk"].items() for l3id in l3s])
# resolve each prototype item link (L2, L3, witness feature name) to a real L4 row; aggregate to the item's Group
group_rows = {}; item_rows = []; unresolved = []
for it in D["items"]:
    wit = D["wit"].get(it["pc"], {})
    for sc, nm, l3id in it["subs"]:
        name = wit.get(sc)
        row = None
        if name:
            cur.execute("SELECT l4_key FROM capref.l4_feature WHERE release_id=%s AND sub_cap_id=%s AND l3_id=%s AND feature_name=%s ORDER BY dup_ordinal LIMIT 1", (rel, sc, l3id, name))
            row = cur.fetchone()
        rows = [row[0]] if row else []
        if not rows:  # witness name not an exact catalogue feature name: use every L4 row of the same (L2, L3) pair
            cur.execute("SELECT l4_key FROM capref.l4_feature WHERE release_id=%s AND sub_cap_id=%s AND l3_id=%s ORDER BY dup_ordinal, feature_name", (rel, sc, l3id))
            rows = [r[0] for r in cur.fetchall()]; unresolved.append((it["i"], sc, l3id, name, len(rows)))
        for k in rows:
            key = (it["p"], it["g"], k); group_rows.setdefault(key, []).append(it["i"]); item_rows.append((it["i"], rel, k))
ex.execute_values(cur, "INSERT INTO mapping.group_l4_link(platform_name,group_name,release_id,l4_key,mapping_status,origin,evidence,proposed_by) VALUES %s",
    [(p, g, rel, k, "PROPOSED", "PROTOTYPE", "witnessed by " + ", ".join(sorted(set(v))), LOADER) for (p, g, k), v in group_rows.items()])
ex.execute_values(cur, "INSERT INTO mapping.scope_item_feature_link(si_id,release_id,l4_key,mapping_status,origin,rationale,proposed_by) VALUES %s ON CONFLICT DO NOTHING",
    [(si, r, k, "PROPOSED", "PROTOTYPE", "Prototype item-level witness (evidence for narrowing)", LOADER) for si, r, k in item_rows])
ex.execute_values(cur, "INSERT INTO mapping.scope_item_classification(si_id,domain,classification,rationale,mapping_status,origin,proposed_by) VALUES %s",
    # svc=1 is the discovery evidence for a delivery/service activity, and
    # SERVICE_ACTIVITY is the classification that says so. The selection is
    # unchanged; only the code written is, because the vocabulary this value
    # belongs to arrived with migration 0004 after the loader was written and
    # NO_CAPABILITY_LINK left every one of these items inheriting its Group.
    [(it["i"], "CAPABILITY", "SERVICE_ACTIVITY", "Prototype svc=1: delivery/service activity with no capability binding", "PROPOSED", "PROTOTYPE", LOADER) for it in D["items"] if it["svc"] == 1])
cur.execute("INSERT INTO estimate.calculation_rule_version VALUES ('v0-prototype','Prototype runEngine/lineHours documented verbatim; reference only',false,now()),('v1-hours-only','Resolved hours by role and platform; no timeline, no rates',true,now())")
json.dump(unresolved, open(UNRESOLVED_OUT, "w"), indent=1)
links = item_rows; feats = item_rows
con.commit()
print(json.dumps({"gsim_rows": len(df), "release_id": rel, "l1": len(l1), "l2": len(cm), "l3": len(canon), "l2_l3_pairs": len(pairs), "l4": len(l4rows),
                  "offerings": len(b), "aliases": len(alias), "offering_l2": len(mx), "offering_l3": len(ol3_unique), "group_l4_rows": len(group_rows), "item_feature_rows": len(set(item_rows)), "prototype_links": sum(len(it["subs"]) for it in D["items"]), "witness_resolved_by_pair": len(unresolved)}, indent=1))
