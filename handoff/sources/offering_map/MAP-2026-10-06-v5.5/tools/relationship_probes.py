import re, sqlite3, pandas as pd, sys
import pathlib
R=str(pathlib.Path(__file__).resolve().parents[1])+'/'; D=R+'data/'
def emulate_ddl(ddl):
    """SQLite has no schemas or plpgsql: drop the schema wrapper, the trigger, and map gsim./mapping. objects to local stubs."""
    ddl=re.sub(r"CREATE FUNCTION trg_link_inside_tech_stack.*?END \$\$;\nCREATE TRIGGER link_inside_tech_stack.*?;\n","",ddl,flags=re.S)
    for a,b in [("CREATE SCHEMA IF NOT EXISTS offering;",""),("SET search_path = offering;",""),("RESET search_path;",""),
                ("gsim.scope_item","gsim_scope_item"),("gsim.platform","gsim_platform"),("mapping.scope_item_classification","mapping_scope_item_classification"),
                ("mapping_status::text","mapping_status"),("TIMESTAMPTZ NOT NULL DEFAULT now()","TEXT"),("BOOLEAN","INTEGER"),("IS DISTINCT FROM","IS NOT"),
                (" WHERE is_primary;"," WHERE is_primary=1;"),("AND l.is_primary","AND l.is_primary=1"),("DEFAULT true","DEFAULT 1")]:
        ddl=ddl.replace(a,b)
    return ddl
STUBS="""CREATE TABLE gsim_platform (platform_name TEXT PRIMARY KEY);
CREATE TABLE gsim_scope_item (si_id TEXT PRIMARY KEY, platform_name TEXT NOT NULL REFERENCES gsim_platform, group_name TEXT, template_name TEXT,
  lifecycle_status TEXT NOT NULL DEFAULT 'PUBLISHED');
CREATE TABLE mapping_scope_item_classification (si_id TEXT, domain TEXT, classification TEXT, mapping_status TEXT);"""
def build(path=R+'schema.sql'):
    c=sqlite3.connect(':memory:'); c.execute('PRAGMA foreign_keys=ON'); c.executescript(STUBS)
    si=pd.read_csv(D+'scope_items.csv')
    c.executemany("INSERT INTO gsim_platform VALUES (?)",[(x,) for x in sorted(set(si.platform))])
    c.executemany("INSERT INTO gsim_scope_item(si_id,platform_name,group_name,template_name) VALUES (?,?,?,?)",si[['si_id','platform','group_name','template_name']].values.tolist())
    c.executescript(emulate_ddl(open(path).read()))
    def load(t,f,cols=None):
        df=pd.read_csv(D+f); df=df[cols] if cols else df; df.where(df.notna(),None).to_sql(t,c,if_exists='append',index=False)
    o=pd.read_csv(D+'offerings.csv'); o=pd.concat([o[o.offering_level=='OFFERING'],o[o.offering_level!='OFFERING']]); o.where(o.notna(),None).to_sql('offering',c,if_exists='append',index=False)
    for t,f in [('offering_capability','capabilities.csv'),('offering_catalogue_crosswalk','offering_catalogue_crosswalk.csv'),('data_product_draft_crosswalk','data_product_draft_crosswalk.csv'),
                ('gap_cluster','gap_clusters.csv'),('platform_registry','platform_registry.csv'),('offering_platform_stack','offering_platform_stack.csv'),('platform_alias','platform_alias.csv'),('service_type','service_types.csv')]: load(t,f)
    load('scope_item_mapping','final_mapping.csv',['si_id','status','offering_id','sub_offering_id','capability_id','gap_cluster_id','service_type','confidence','decision_status','ruling_id','sme_check','rationale','mapping_version'])
    for t,f in [('scope_item_link','links.csv'),('routing_rule','routing_rules.csv'),('service_rule','service_rules.csv'),('companion_rule','companion_rules.csv')]: load(t,f)
    return c
"""Adversarial relationship probes: each statement is a bad scope-item / offering / capability relationship the schema must reject."""
PROBES=[
 ("link: offering_id is a data product, not a productised offering","INSERT INTO scope_item_link(si_id,offering_id,sub_offering_id,capability_id,link_type,confidence,is_primary) VALUES ('SI-DC-028','OFF-DMOD-D20',NULL,'OFF-DMOD.C01','DELIVERS','M',0)"),
 ("link: DMOD data product is actually a productised offering","INSERT INTO scope_item_link(si_id,offering_id,sub_offering_id,capability_id,link_type,confidence,is_primary) VALUES ('SI-DC-028','OFF-DMOD','OFF-FSCP','OFF-DMOD.C01','DELIVERS','M',0)"),
 ("link: capability belongs to another offering","INSERT INTO scope_item_link(si_id,offering_id,sub_offering_id,capability_id,link_type,confidence,is_primary) VALUES ('SI-FSC-069','OFF-CCM',NULL,'OFF-FSCP.C01','DELIVERS','M',0)"),
 ("link: DMOD item with another offering's capability","INSERT INTO scope_item_link(si_id,offering_id,sub_offering_id,capability_id,link_type,confidence,is_primary) VALUES ('SI-DC-028','OFF-DMOD','OFF-DMOD-D01','OFF-PCE.C01','DELIVERS','M',0)"),
 ("link: ENABLES marked primary","UPDATE scope_item_link SET is_primary=1 WHERE si_id='SI-FSC-130' AND link_type='ENABLES' AND offering_id='OFF-FSCP'"),
 ("link: duplicate ENABLES row (NULLs in unique key)","INSERT INTO scope_item_link(si_id,offering_id,sub_offering_id,capability_id,link_type,confidence,is_primary) VALUES ('SI-FSC-130','OFF-FSCP',NULL,NULL,'ENABLES','M',0)"),
 ("mapping: offering_id is a data product","UPDATE scope_item_mapping SET offering_id='OFF-DMOD-D20' WHERE si_id='SI-DC-027'"),
 ("mapping: capability of another offering","UPDATE scope_item_mapping SET capability_id='OFF-CCM.C02' WHERE si_id='SI-FSC-069'"),
 ("mapping: DMOD data product is a productised offering","UPDATE scope_item_mapping SET sub_offering_id='OFF-PCE' WHERE si_id='SI-DC-027'"),
 ("capability: attached to a data-product offering","INSERT INTO offering_capability(capability_id,offering_id,capability_name,description) VALUES ('OFF-DMOD-D20.C01','OFF-DMOD-D20','x','y')"),
 ("stack: data-product offering given its own tech stack","INSERT INTO offering_platform_stack(offering_id,platform_id) VALUES ('OFF-DMOD-D20','PLT-SF-DC')"),
 ("crosswalk: data product mapped to a catalogue offering","INSERT INTO offering_catalogue_crosswalk(offering_id,catalogue_offering_id) VALUES ('OFF-DMOD-D20','OFF-X')"),
 ("offering: data product parented by a non-DMOD offering","INSERT INTO offering(offering_id,offering_name,short_code,parent_offering_id,offering_level,category,source) VALUES ('OFF-X-D01','x','X-D01','OFF-FSCP','DATA_PRODUCT_OFFERING','c','s')"),
 ("offering: data product parented by another data product","UPDATE offering SET parent_offering_id='OFF-DMOD-D01' WHERE offering_id='OFF-DMOD-D20'"),
 ("mapping: DMOD item with a data product but no capability","UPDATE scope_item_mapping SET capability_id=NULL WHERE si_id='SI-DC-027'"),
 ("mapping: FSC item given a data product","UPDATE scope_item_mapping SET sub_offering_id='OFF-DMOD-D20' WHERE si_id='SI-FSC-069'"),
 ("link: second primary on one item","INSERT INTO scope_item_link(si_id,offering_id,sub_offering_id,capability_id,link_type,confidence,is_primary) VALUES ('SI-FSC-069','OFF-DAO',NULL,'OFF-DAO.C01','DELIVERS','M',1)"),
 ("draft crosswalk: keyed by a productised offering","INSERT INTO data_product_draft_crosswalk(offering_id,draft_offering_id,draft_offering_name,draft_status) VALUES ('OFF-FSCP','OFF-DATA-M1','x','DRAFT')"),
    ("trigger or FK: link outside the offering tech stack (Marketing Cloud item -> FSCP)","INSERT INTO scope_item_link(si_id,offering_id,sub_offering_id,capability_id,link_type,confidence,is_primary) VALUES ('SI-MC-015','OFF-FSCP',NULL,'OFF-FSCP.C01','DELIVERS','M',0)"),
]
CROSS_TABLE=[("productised decision with its primary link removed","DELETE FROM scope_item_link WHERE si_id='SI-FSC-069' AND is_primary=1"),
             ("delivery service given a link","INSERT INTO scope_item_link(si_id,offering_id,sub_offering_id,capability_id,link_type,confidence,is_primary) VALUES ('SI-CHM-001','OFF-SPOG',NULL,NULL,'ENABLES','M',0)"),
             ("enabling item with its ENABLES links removed","DELETE FROM scope_item_link WHERE si_id='SI-FSC-130'")]
if __name__=='__main__':
    c=build(sys.argv[1] if len(sys.argv)>1 else R+'schema.sql')
    print('loaded: FK', c.execute('PRAGMA foreign_key_check').fetchall(), '| mismatch view', c.execute('select count(*) from v_mapping_link_mismatch').fetchone()[0])
    for label,sql in PROBES:
        c.execute('SAVEPOINT p')
        try: c.execute(sql); fk=c.execute('PRAGMA foreign_key_check').fetchall(); print(('REJECTED (FK)' if fk else 'ACCEPTED  <-- gap'),'|',label)
        except sqlite3.IntegrityError as e: print('REJECTED','|',label)
        c.execute('ROLLBACK TO p')
