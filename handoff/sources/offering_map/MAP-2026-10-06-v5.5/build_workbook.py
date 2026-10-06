import pandas as pd
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment
from openpyxl.utils import get_column_letter
D='data/'; F=pd.read_csv(D+'final_mapping.csv'); si=pd.read_csv(D+'scope_items.csv'); caps=pd.read_csv(D+'capabilities.csv'); offs=pd.read_csv(D+'offerings.csv')
ne=pd.read_csv(D+'not_estimable.csv').merge(offs[['offering_id','offering_name']]); ts=pd.read_csv(D+'offering_tech_stack.csv')
wb=Workbook(); H=PatternFill('solid',fgColor='0B5563'); HF=Font(name='Arial',bold=True,color='FFFFFF',size=10); Fn=Font(name='Arial',size=10); B=Font(name='Arial',bold=True,size=10)
def sheet(name,df,widths):
    ws=wb.create_sheet(name); ws.append(list(df.columns))
    for r in df.itertuples(index=False): ws.append([None if (isinstance(x,float) and pd.isna(x)) else x for x in r])
    for c in ws[1]: c.fill=H; c.font=HF; c.alignment=Alignment(wrap_text=True,vertical='top')
    for row in ws.iter_rows(min_row=2):
        for c in row: c.font=Fn
    for i,w in enumerate(widths,1): ws.column_dimensions[get_column_letter(i)].width=w
    ws.freeze_panes='B2'; ws.auto_filter.ref=f'A1:{get_column_letter(len(df.columns))}{ws.max_row}'
rd=wb.active; rd.title='Read_Me'
sheet('Mapping',F,[12,22,26,40,17,11,34,15,40,13,36,10,30,17,6,26,26,15,22,15,90,18])
sheet('Scope_Items',si,[12,22,26,40,70,16,14,8,8,8])
sheet('Offerings',offs[['offering_id','offering_name','offering_level','parent_offering_id','category','description']],[16,48,24,16,22,90])
sheet('Capabilities',caps.merge(offs[['offering_id','offering_name']])[['offering_id','offering_name','capability_id','capability_name','description']],[11,34,13,44,90])
import sys; sys.path.insert(0,'.'); from membership import trace
tr=[]
for sid in F[F.status=='PRODUCTISED'].si_id:
    for x in trace(sid):
        dp=x['data_product'] or {}
        tr.append(dict(si_id=sid, scope_item=F.set_index('si_id').loc[sid,'template_name'], primary='Yes' if x['primary'] else 'No',
                       productised_offering_id=x['offering']['id'], productised_offering=x['offering']['name'],
                       data_product_offering_id=dp.get('id'), data_product_offering=dp.get('name'),
                       capability_id=x['capability']['id'], capability=x['capability']['name']))
sheet('Traceability',pd.DataFrame(tr),[12,40,8,14,36,16,44,14,40])
Q={'R1-INTEGRATION':'Keep MuleSoft/API integration builds under FSCP-04 (GTM wording), or track them as an integration-platform gap?',
   'R2-EXPERIENCE-CLOUD':'Keep generic Experience Cloud site build under DAO-01, or reclassify as setup work and track portal builds as a gap?',
   'R3-GTM-SOLD-SERVICE':'Keep these service-type activities productised because the GTM doc sells them, or treat them as delivery services?',
   'R4-GTM-OVERLAP-PRIMARY':'Both offerings stay linked. Which is PRIMARY: the domain offering (current) or the Data Modernization / Contact Center alternative?'}
pr=F[F.decision_status=='PENDING_RULING'][['ruling_id','si_id','template_name','status','offering_id','sub_offering_id','capability_id','delivers_offerings','rationale']]
pr.insert(1,'question',pr.ruling_id.map(Q)); sheet('Pending_Rulings',pr,[22,60,12,36,13,11,13,22,80])
sheet('Not_Estimable',ne[['offering_id','offering_name','target_type','target_id','target_name']],[11,34,24,15,60])
sheet('Tech_Stack',ts,[14,30])
n=len(F)+1; T=Font(name='Arial',bold=True,size=13,color='0B5563')
lines=['Scope Item <-> Productised Offering mapping - MAP-2026-10-06-v5.4',
'8 productised offerings. Data Modernization houses 21 data-product offerings and can be filtered down to them (e.g. Data Modernization > Data Platform Foundation and Setup); every data product sits under the one Data Modernization capability and is told apart by its description. The other seven offerings keep their GTM capabilities. One scope item may serve many offerings: delivers_offerings lists every offering an item builds a capability for; the primary (offering_id) is only the default attribution and sort order.',
'Status: Productised / Enabling (setup work) / Delivery service (engagement work, no offering) / Gap (buildable, not productised). PENDING_RULING rows load as-is; see Pending_Rulings.','']
for i,t in enumerate(lines,1): c=rd.cell(i,1,t); c.font=T if i==1 else Fn; c.alignment=Alignment(wrap_text=True)
rd.cell(6,1,'Status').font=B; rd.cell(6,2,'Items').font=B; rd.cell(6,3,'Final').font=B; rd.cell(6,4,'Pending').font=B
for k,s in enumerate(['PRODUCTISED','ENABLING','DELIVERY_SERVICE','GAP'],7):
    rd.cell(k,1,s).font=Fn; rd.cell(k,2,f'=COUNTIF(Mapping!$E$2:$E${n},A{k})')
    rd.cell(k,3,f'=COUNTIFS(Mapping!$E$2:$E${n},A{k},Mapping!$R$2:$R${n},"FINAL")'); rd.cell(k,4,f'=COUNTIFS(Mapping!$E$2:$E${n},A{k},Mapping!$R$2:$R${n},"PENDING_RULING")')
rd.cell(11,1,'Total').font=B
for col in 'BCD': rd[f'{col}11']=f'=SUM({col}7:{col}10)'; rd[f'{col}11'].font=B
rd.cell(12,1,'Items serving 2+ offerings (delivers_offerings contains ";")').font=Fn; rd.cell(12,2,f'=COUNTIF(Mapping!$P$2:$P${n},"*;*")')
rd.cell(13,1,'Capabilities and data-product offerings with no scope item').font=Fn; rd.cell(13,2,f'=COUNTA(Not_Estimable!$A$2:$A${len(ne)+1})')
rd.column_dimensions['A'].width=110
for col in 'BCD': rd.column_dimensions[col].width=12
wb.save('Final_Scope_Item_Offering_Mapping_v5.4.xlsx')
