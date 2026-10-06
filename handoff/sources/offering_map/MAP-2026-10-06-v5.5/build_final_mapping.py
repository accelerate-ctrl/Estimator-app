"""Builds data/final_mapping.csv (one row per scope item) from mapping.csv + links.csv + rationale. Version MAP-2026-10-06-v5.4."""
import sqlite3, pandas as pd
D='data/'
si=pd.read_csv(D+'scope_items.csv'); m=pd.read_csv(D+'mapping.csv'); L=pd.read_csv(D+'links.csv')
caps=pd.read_csv(D+'capabilities.csv'); offs=pd.read_csv(D+'offerings.csv'); gaps=pd.read_csv(D+'gap_clusters.csv')
tr=sqlite3.connect('/home/claude/out/offering_traceability.db'); basis={}
for t in ('si_offering_map','si_gap','si_service'):
    for sid,b in tr.execute(f"select si_id, basis from {t}"): basis.setdefault(sid,b)
RUL={**{s:'R1-INTEGRATION' for s in ['SI-FSC-038','SI-MS-001','SI-MS-002','SI-MS-006','SI-MS-007','SI-MS-008','SI-MS-009','SI-MS-010']},
     **{f'SI-EXP-{n:03d}':'R2-EXPERIENCE-CLOUD' for n in (1,2,4,6,7,8,9,10,12,13,15)},
     **{s:'R3-GTM-SOLD-SERVICE' for s in ['SI-AGF-010','SI-AGF-011','SI-AGF-014','SI-CHM-003','SI-MS-018']},
     **{s:'R4-GTM-OVERLAP-PRIMARY' for s in ['SI-AGF-002','SI-AGF-015','SI-DC-006','SI-DC-008','SI-DC-051','SI-DC-052','SI-DC-053','SI-MS-023','SI-MS-024','SI-MS-025','SI-MS-026']}}
dl=L[L.link_type=='DELIVERS'].groupby('si_id').offering_id.apply(lambda s:';'.join(sorted(set(s)))).to_dict()
en=L[L.link_type=='ENABLES'].groupby('si_id').offering_id.apply(lambda s:';'.join(sorted(set(s)))).to_dict()
F=si[['si_id','platform','group_name','template_name']].merge(m,on='si_id')
F=F.merge(offs[['offering_id','offering_name']],how='left').merge(offs[['offering_id','offering_name']].rename(columns={'offering_id':'sub_offering_id','offering_name':'data_product_offering_name'}),how='left').merge(caps[['capability_id','capability_name']],how='left').merge(gaps[['gap_cluster_id','candidate_offering']],how='left')
F['delivers_offerings']=F.si_id.map(dl); F['enables_offerings']=F.si_id.map(en)
F['decision_status']=F.si_id.map(lambda s:'PENDING_RULING' if s in RUL else 'FINAL'); F['ruling_id']=F.si_id.map(RUL)
F['sme_check']=[('LOW_CONFIDENCE' if (st=='PRODUCTISED' and c=='L') else ('POSSIBLE_GAP' if s in ('SI-FSC-060','SI-FSC-061') else None)) for s,st,c in F[['si_id','status','confidence']].values]
import re as _re
def _ids(t):
    if not isinstance(t,str): return t
    t=_re.sub(r'\bDM-(\d{2})\b', r'OFF-DMOD-D\1', t)                                   # data-product offerings
    return _re.sub(r'\b(FSCP|PCE|DAO|DLP|CCM|SPOG|AGW)-(0\d)\b', lambda m: f'OFF-{m.group(1)}.C{m.group(2)}', t)
F['rationale']=F.si_id.map(basis).map(_ids); F['mapping_version']='MAP-2026-10-06-v5.4'
cols=['si_id','platform','group_name','template_name','status','offering_id','offering_name','sub_offering_id','data_product_offering_name','capability_id','capability_name','gap_cluster_id','candidate_offering','service_type',
      'confidence','delivers_offerings','enables_offerings','decision_status','ruling_id','sme_check','rationale','mapping_version']
F[cols].to_csv(D+'final_mapping.csv',index=False)
import sys; sys.path.insert(0,'.'); from membership import not_estimable
ne=not_estimable(L); t=pd.concat([caps[['capability_id','offering_id','capability_name']].rename(columns={'capability_id':'target_id','capability_name':'target_name'}).assign(target_type='CAPABILITY'),
   offs[offs.offering_level=='DATA_PRODUCT_OFFERING'][['offering_id','parent_offering_id','offering_name']].rename(columns={'offering_id':'target_id','parent_offering_id':'offering_id','offering_name':'target_name'}).assign(target_type='DATA_PRODUCT_OFFERING')])
t[t.target_id.isin(ne)][['target_id','target_type','offering_id','target_name']].to_csv(D+'not_estimable.csv',index=False)
import os
if os.path.exists(D+'capabilities_not_estimable.csv'): os.remove(D+'capabilities_not_estimable.csv')
print(F.decision_status.value_counts().to_dict(), F.ruling_id.value_counts().to_dict(), '| null rationale', F.rationale.isna().sum(), '| not estimable', len(ne), t[t.target_id.isin(ne)].target_type.value_counts().to_dict())
