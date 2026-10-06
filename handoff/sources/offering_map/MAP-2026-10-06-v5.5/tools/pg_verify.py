"""Run schema.sql on REAL PostgreSQL (pip install pgserver psycopg2-binary), load every seed CSV, then probe every relationship rule.
Usage: python tools/pg_verify.py   -> prints results; exits non-zero if any bad relationship is accepted."""
import pgserver, tempfile, pandas as pd, psycopg2, sys
import pathlib
R=str(pathlib.Path(__file__).resolve().parents[1])+'/'; D=R+'data/'
srv=pgserver.get_server(tempfile.mkdtemp(), cleanup_mode='stop')
cn=psycopg2.connect(srv.get_uri()); cn.autocommit=False; cur=cn.cursor()
cur.execute("select version()"); print(cur.fetchone()[0].split(',')[0])
# Stand-ins for the two existing schemas the offering layer READS (the real ones come from the Estimator repo; see repo_isolation_check.py)
si=pd.read_csv(D+'scope_items.csv')
cur.execute("""CREATE SCHEMA gsim; CREATE TABLE gsim.platform (platform_name text PRIMARY KEY);
CREATE TABLE gsim.scope_item (si_id text PRIMARY KEY, platform_name text NOT NULL REFERENCES gsim.platform, group_name text, template_name text,
  lifecycle_status text NOT NULL DEFAULT 'PUBLISHED');
CREATE SCHEMA mapping; CREATE TABLE mapping.scope_item_classification (si_id text, domain text, classification text, mapping_status text);""")
cur.executemany("INSERT INTO gsim.platform VALUES (%s)",[(x,) for x in sorted(set(si.platform))])
cur.executemany("INSERT INTO gsim.scope_item(si_id,platform_name,group_name,template_name) VALUES (%s,%s,%s,%s)",si[['si_id','platform','group_name','template_name']].values.tolist())
cur.execute(open(sys.argv[1] if len(sys.argv)>1 else R+'schema.sql').read()); cn.commit(); print('DDL: applied (schema "offering")')
cur.execute("SET search_path = offering, public")
BOOL={'is_primary','in_gsim','active','is_active'}
def load(table, f, cols=None, order=None):
    df=pd.read_csv(D+f); df=df[cols] if cols else df
    if order is not None: df=order(df)
    df=df.astype(object).where(df.notna(), None)
    for c in df.columns:
        if c in BOOL: df[c]=df[c].map(lambda v: None if v is None else bool(int(v)))
    q=f"INSERT INTO {table} ({','.join(df.columns)}) VALUES ({','.join(['%s']*len(df.columns))})"
    cur.executemany(q, [tuple(r) for r in df.itertuples(index=False)])
    return len(df)
n={}
n['offering']=load('offering','offerings.csv',order=lambda d: pd.concat([d[d.offering_level=='OFFERING'],d[d.offering_level!='OFFERING']]))
for t,f in [('offering_capability','capabilities.csv'),('offering_catalogue_crosswalk','offering_catalogue_crosswalk.csv'),('data_product_draft_crosswalk','data_product_draft_crosswalk.csv'),
            ('gap_cluster','gap_clusters.csv'),('platform_registry','platform_registry.csv'),('offering_platform_stack','offering_platform_stack.csv'),('platform_alias','platform_alias.csv'),
            ('service_type','service_types.csv')]: n[t]=load(t,f)   # scope items come from gsim.scope_item, never loaded here
n['scope_item_mapping']=load('scope_item_mapping','final_mapping.csv',['si_id','status','offering_id','sub_offering_id','capability_id','gap_cluster_id','service_type','confidence','decision_status','ruling_id','sme_check','rationale','mapping_version'])
for t,f in [('scope_item_link','links.csv'),('routing_rule','routing_rules.csv'),('service_rule','service_rules.csv'),('companion_rule','companion_rules.csv')]: n[t]=load(t,f)
cn.commit(); print('loaded:',n)
def one(q): cur.execute(q); return cur.fetchall()
print('derived tech stack rows:',one("select count(*) from offering_tech_stack")[0][0],'| matches 31-pair file:',
      set(one("select offering_id, gsim_platform from offering_tech_stack"))==set(map(tuple,pd.read_csv(D+'offering_tech_stack.csv').values)))
print('v_mapping_link_mismatch:',one("select count(*) from v_mapping_link_mismatch")[0][0],'| v_relationship_violations:',one("select count(*) from v_relationship_violations")[0][0],
      '| v_not_estimable:',one("select count(*) from v_not_estimable")[0][0])
print('trace SI-DC-027:',one("select offering_name, data_product_offering_name, capability_name, catalogue_offering_id from v_scope_item_offering_trace where si_id='SI-DC-027' and link_type='DELIVERS'"))
print('trace SI-FSC-069:',one("select offering_name, data_product_offering_name, capability_name, catalogue_offering_id from v_scope_item_offering_trace where si_id='SI-FSC-069' and link_type='DELIVERS' and is_primary"))
print('DMOD roll-up == union of data products:',
      set(one("select si_id from scope_item_link where offering_id='OFF-DMOD' and link_type='DELIVERS'"))==set(one("select l.si_id from scope_item_link l join offering o on o.offering_id=l.sub_offering_id where o.parent_offering_id='OFF-DMOD'")))
sys.path.insert(0,R+'tools'); from relationship_probes import PROBES
PROBES=PROBES+[("trigger: link outside the offering tech stack (Marketing Cloud item -> FSCP)","INSERT INTO scope_item_link(si_id,offering_id,sub_offering_id,capability_id,link_type,confidence,is_primary) VALUES ('SI-MC-015','OFF-FSCP',NULL,'OFF-FSCP.C01','DELIVERS','M',false)"),
               ("cross-table: productised decision with its primary link removed","DELETE FROM scope_item_link WHERE si_id='SI-FSC-069' AND is_primary")]
ok=0
for label,sql in PROBES:
    sql=sql.replace("is_primary=1","is_primary=true").replace("'M',0)","'M',false)").replace("'M',1)","'M',true)")
    cur.execute("SAVEPOINT p")
    try:
        cur.execute(sql)
        bad=one("select count(*) from v_relationship_violations")[0][0]
        print(('REJECTED by violations view' if bad else 'ACCEPTED  <-- gap'),'|',label); ok+=bool(bad)
    except psycopg2.Error as e:
        print('REJECTED','|',label,'|',e.pgcode); ok+=1
    cur.execute("ROLLBACK TO SAVEPOINT p")
print(f'{ok}/{len(PROBES)} bad relationships rejected')
if ok != len(PROBES): sys.exit(1)
cn.close()
# --- prove the composite foreign keys hold on their own (tech-stack trigger off)
cn=psycopg2.connect(srv.get_uri()); cur=cn.cursor(); cur.execute("SET search_path = offering, public")
cur.execute("ALTER TABLE scope_item_link DISABLE TRIGGER link_inside_tech_stack")
for label,sql in [("FK alone: link offering_id is a data product","INSERT INTO scope_item_link(si_id,offering_id,sub_offering_id,capability_id,link_type,confidence,is_primary) VALUES ('SI-DC-028','OFF-DMOD-D20',NULL,'OFF-DMOD.C01','DELIVERS','M',false)"),
                  ("FK alone: data product under the wrong parent","INSERT INTO scope_item_link(si_id,offering_id,sub_offering_id,capability_id,link_type,confidence,is_primary) VALUES ('SI-DC-028','OFF-PCE','OFF-DMOD-D20','OFF-PCE.C01','DELIVERS','M',false)")]:
    cur.execute("SAVEPOINT q")
    try: cur.execute(sql); print('ACCEPTED <-- gap |',label)
    except psycopg2.Error as e: print('REJECTED |',label,'|',e.pgcode, (e.diag.constraint_name or e.diag.message_primary)[:70])
    cur.execute("ROLLBACK TO SAVEPOINT q")
cn.rollback(); cn.close()
