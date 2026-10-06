"""Prove the offering layer does not touch the existing Estimator database (GSIM, Capability Catalogue mapping, estimates, ...).

Usage:  python tools/repo_isolation_check.py <path-to-Estimator-repo>      (needs: pip install pgserver psycopg2-binary pandas openpyxl)
Steps:  1. build the repo's database from db/migrations/*.sql on an embedded PostgreSQL
        2. load real GSIM + Capability Catalogue with the repo's own seed/load_backend.py
        3. snapshot every object OUTSIDE schema "offering" (table columns, constraints, row content hash; view, index, function, trigger defs)
        4. apply schema.sql and load data/*.csv into schema "offering"
        5. snapshot again and diff. Exit 0 only if nothing outside "offering" changed.
Note: if the embedded server lacks pgcrypto (migration 0014, insight.v_training_line only), a TEST-ONLY public.hmac stand-in is used.
"""
import glob, hashlib, os, subprocess, sys, tempfile, pathlib
import pandas as pd, pgserver, psycopg2
REPO = pathlib.Path(sys.argv[1]).resolve(); PKG = pathlib.Path(__file__).resolve().parents[1]; D = PKG / "data"
srv = pgserver.get_server(tempfile.mkdtemp(), cleanup_mode="stop"); uri = srv.get_uri()
cn = psycopg2.connect(uri); cn.autocommit = True; cur = cn.cursor()
for f in sorted(glob.glob(str(REPO / "db" / "migrations" / "*.sql"))):
    sql = open(f).read()
    try: cur.execute(sql)
    except psycopg2.errors.FeatureNotSupported:
        cur.execute("""CREATE OR REPLACE FUNCTION public.hmac(data text, key text, type text) RETURNS bytea LANGUAGE sql IMMUTABLE AS
                       $$ SELECT CASE WHEN key IS NULL THEN NULL ELSE sha256(convert_to(key || data, 'UTF8')) END $$""")
        cur.execute(sql.replace("CREATE EXTENSION IF NOT EXISTS pgcrypto;", "")); print("note: pgcrypto unavailable; test-only hmac stand-in used for", os.path.basename(f))
    except Exception as e:
        if "pgcrypto" in str(e):
            cur.execute("""CREATE OR REPLACE FUNCTION public.hmac(data text, key text, type text) RETURNS bytea LANGUAGE sql IMMUTABLE AS
                           $$ SELECT CASE WHEN key IS NULL THEN NULL ELSE sha256(convert_to(key || data, 'UTF8')) END $$""")
            cur.execute(sql.replace("CREATE EXTENSION IF NOT EXISTS pgcrypto;", "")); print("note: pgcrypto unavailable; test-only hmac stand-in used for", os.path.basename(f))
        else: raise
print("repo migrations applied:", len(glob.glob(str(REPO / "db" / "migrations" / "*.sql"))))
if not (REPO / "build" / "prototype_data.js").exists():
    subprocess.run([sys.executable, str(REPO / "seed" / "extract_prototype_data.py")], cwd=REPO, check=True, capture_output=True)
r = subprocess.run([sys.executable, str(REPO / "seed" / "load_backend.py")], cwd=REPO, env={**os.environ, "DATABASE_URL": uri}, capture_output=True, text=True)
assert r.returncode == 0, r.stderr[-2000:]
cn.autocommit = False
def snapshot():
    cur.execute("""SELECT n.nspname, c.relname, c.relkind FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
                   WHERE n.nspname NOT IN ('pg_catalog','information_schema','offering','pg_toast') AND c.relkind IN ('r','v','m','i','S') ORDER BY 1,2""")
    snap = {}
    for ns, rel, kind in cur.fetchall():
        q = f'"{ns}"."{rel}"'
        if kind in "vm": cur.execute("SELECT pg_get_viewdef(%s::regclass, true)", (q,)); d = cur.fetchone()[0]
        elif kind == "i": cur.execute("SELECT pg_get_indexdef(%s::regclass)", (q,)); d = cur.fetchone()[0]
        elif kind == "S": d = "sequence"
        else:
            cur.execute("""SELECT string_agg(a.attname||':'||format_type(a.atttypid,a.atttypmod)||':'||a.attnotnull, ',' ORDER BY a.attnum)
                           FROM pg_attribute a WHERE a.attrelid=%s::regclass AND a.attnum>0 AND NOT a.attisdropped""", (q,)); cols = cur.fetchone()[0]
            cur.execute("SELECT string_agg(pg_get_constraintdef(oid), ' | ' ORDER BY conname) FROM pg_constraint WHERE conrelid=%s::regclass", (q,)); cons = cur.fetchone()[0]
            cur.execute(f"SELECT count(*), md5(coalesce(string_agg(t::text, '|' ORDER BY t::text), '')) FROM {q} t"); n, h = cur.fetchone()
            d = f"{cols}#{cons}#rows={n}#{h}"
        snap[(ns, rel)] = hashlib.sha256(d.encode()).hexdigest()
    cur.execute("""SELECT n.nspname||'.'||p.proname||'('||pg_get_function_identity_arguments(p.oid)||')', md5(pg_get_functiondef(p.oid))
                   FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace WHERE n.nspname NOT IN ('pg_catalog','information_schema','offering') AND p.prokind='f'""")
    snap.update({("fn", k): h for k, h in cur.fetchall()})
    cur.execute("SELECT tgrelid::regclass::text||'.'||tgname, tgenabled FROM pg_trigger WHERE NOT tgisinternal")
    snap.update({("trg", k): e for k, e in cur.fetchall() if not k.startswith("offering.")})
    return snap
before = snapshot(); print('objects outside "offering":', len(before))
cur.execute(open(PKG / "schema.sql").read()); cn.commit()
BOOL = {"is_primary", "in_gsim", "active", "is_active"}
def load(table, f, cols=None, order=None):
    df = pd.read_csv(D / f); df = df[cols] if cols else df
    if order is not None: df = order(df)
    df = df.astype(object).where(df.notna(), None)
    for c in df.columns:
        if c in BOOL: df[c] = df[c].map(lambda v: None if v is None else bool(int(v)))
    cur.executemany(f"INSERT INTO offering.{table} ({','.join(df.columns)}) VALUES ({','.join(['%s']*len(df.columns))})", [tuple(x) for x in df.itertuples(index=False)])
load("offering", "offerings.csv", order=lambda d: pd.concat([d[d.offering_level == "OFFERING"], d[d.offering_level != "OFFERING"]]))
for t, f in [("offering_capability", "capabilities.csv"), ("offering_catalogue_crosswalk", "offering_catalogue_crosswalk.csv"), ("data_product_draft_crosswalk", "data_product_draft_crosswalk.csv"),
             ("gap_cluster", "gap_clusters.csv"), ("platform_registry", "platform_registry.csv"), ("offering_platform_stack", "offering_platform_stack.csv"),
             ("platform_alias", "platform_alias.csv"), ("service_type", "service_types.csv")]: load(t, f)
load("scope_item_mapping", "final_mapping.csv", ["si_id","status","offering_id","sub_offering_id","capability_id","gap_cluster_id","service_type","confidence","decision_status","ruling_id","sme_check","rationale","mapping_version"])
for t, f in [("scope_item_link", "links.csv"), ("routing_rule", "routing_rules.csv"), ("service_rule", "service_rules.csv"), ("companion_rule", "companion_rules.csv")]: load(t, f)
cn.commit()
after = snapshot()
changed = [k for k in before if after.get(k) != before[k]]; added = [k for k in after if k not in before]; removed = [k for k in before if k not in after]
cur.execute("SELECT count(*) FROM offering.v_relationship_violations"); viol = cur.fetchone()[0]
cur.execute("SELECT count(*) FROM offering.v_mapping_link_mismatch"); mism = cur.fetchone()[0]
cur.execute("SELECT offering_side_delivery_service, capability_side_service_activity, count(*) FROM offering.v_delivery_service_disagreement GROUP BY 1,2 ORDER BY 1,2")
dis = cur.fetchall()
print(f'outside "offering": changed {len(changed)}, added {len(added)}, removed {len(removed)} | offering violations {viol}, link mismatch {mism}')
print("delivery-service disagreement (reported, not written):", dis)
ok = not changed and not added and not removed and viol == 0 and mism == 0
print("ISOLATION CONFIRMED" if ok else f"ISOLATION BROKEN: changed={changed[:10]} added={added[:10]} removed={removed[:10]}")
sys.exit(0 if ok else 1)
