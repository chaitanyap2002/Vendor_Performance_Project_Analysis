"""Step 1: clean raw ERP exports and load them into SQLite (vendor_analytics.db).
Run with:  python3 -I 01_build_db.py   (expects the converted pickles in ../../data)
Every cleaning action is logged to cleaning_log.csv so nothing is silently dropped."""
import os as _os
ROOT=_os.path.abspath(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)),'..'))+'/'
import pandas as pd, numpy as np, sqlite3, os
D=ROOT+'data/'; OUT=ROOT
log=[]
def L(step,detail,rows=None,value=None): log.append(dict(step=step,detail=detail,rows=rows,value_rs=value))

# ---------- vendor master ----------
vm=pd.read_pickle(D+'vendorlist_full.pkl'); vm.columns=[c.strip() for c in vm.columns]
for c in ['Name','Vendor Id','Alias','City Name','Class Name','Ledger Name','Extinct']: vm[c]=vm[c].astype(str).str.strip()
vm=vm.rename(columns={'CODE':'vendor_code','Name':'vendor_name','Vendor Id':'vendor_id','Alias':'alias','City Name':'city','Class Name':'class_name','Ledger Name':'ledger_name','Extinct':'extinct'})
vm=vm[['vendor_code','vendor_name','vendor_id','alias','city','class_name','ledger_name','extinct']]
L('vendor_master','records loaded (identical in Vendor_Master.xlsx and vendorList.xlsx)',len(vm))

# ---------- item master ----------
it=pd.read_pickle(D+'item__Item_Master.pkl')
n0=len(it)
it['Created On']=pd.to_datetime(it['Created On'],errors='coerce')
it['_ext']=(it['EXTINCT'].astype(str).str.strip()=='Yes').astype(int)
it=it.sort_values(['BARCODE','_ext','Created On'],ascending=[True,True,False]).drop_duplicates('BARCODE',keep='first')
L('item_master',f'duplicate BARCODEs removed (kept non-extinct / latest)',n0-len(it))
sp=it['VENDOR'].astype(str).str.rsplit(' : ',n=1,expand=True)
it['item_vendor_name']=np.where(it['VENDOR'].notna(),sp[0],None); it['item_vendor_code']=np.where(it['VENDOR'].notna()&(sp.shape[1]>1),sp[1],None)
item=it.rename(columns={'BARCODE':'sku','DIVISION':'division','SECTION':'section','DEPARTMENT':'department','ARTICLE_NAME':'article_name','ITEM_NAME':'item_name','STANDARD_RATE':'standard_rate','RSP':'rsp','MRP':'mrp','MATERIAL TYPE':'material_type','EXTINCT':'extinct','Created On':'created_on'})
item=item[['sku','division','section','department','article_name','item_name','standard_rate','rsp','mrp','material_type','item_vendor_name','item_vendor_code','extinct','created_on']].copy()
item['created_on']=item['created_on'].dt.strftime('%Y-%m-%d')

# ---------- PO ----------
po=pd.read_pickle(D+'po__PO_REPORT_IO.pkl')
tot=po[po['PO_NO'].isna()]
L('po_lines','grand-total row at bottom removed (would double-count spend)',len(tot),float(tot['NET_AMOUNT'].sum()))
po=po.dropna(subset=['PO_NO']).copy()
for c in ['PO_DATE','Valid Till(SYSTEM)']: po[c]=pd.to_datetime(po[c],errors='coerce')
num=['STANDARD_RATE','PO_QTY','RECEIVED QTY','CANCELLED QTY','PENDING QTY','PENDING AMOUNT','UNIT_RATE','GROSS_AMOUNT','TAX_AMOUNT','CHARGE_AMOUNT','NET_AMOUNT']
for c in num: po[c]=pd.to_numeric(po[c],errors='coerce')
po=po.reset_index(drop=True); po['po_line_id']=np.arange(1,len(po)+1)
poo=po.rename(columns={'PO_NO':'po_no','PO_DATE':'po_date','VENDOR_NAME':'vendor_name','VENDOR_LOCATION':'vendor_location','SOURCE_SITE':'source_site','DIVISION':'division','ARTICLE_NAME':'article_name','SECTION':'section','DEPARTMENT':'department','SKU_BARCODE':'sku','ITEM_NAME':'item_name','STANDARD_RATE':'standard_rate','PO_QTY':'po_qty','RECEIVED QTY':'received_qty','CANCELLED QTY':'cancelled_qty','PENDING QTY':'pending_qty','PENDING AMOUNT':'pending_amount','UNIT_RATE':'unit_rate','GROSS_AMOUNT':'gross_amount','NET_AMOUNT':'net_amount','REMARKS':'remarks','STATUS':'status'})
poo=poo[['po_line_id','po_no','po_date','vendor_name','vendor_location','source_site','division','article_name','section','department','sku','item_name','standard_rate','po_qty','received_qty','cancelled_qty','pending_qty','pending_amount','unit_rate','gross_amount','net_amount','remarks','status']].copy()
poo['po_date']=poo['po_date'].dt.strftime('%Y-%m-%d')
poo['remarks']=poo['remarks'].astype(str).str.slice(0,200).where(po['REMARKS'].notna(),None)
L('po_lines','lines kept (all divisions; scope filter applied in SQL)',len(poo),float(poo['net_amount'].sum()))
L('po_lines','lines with unit_rate <= 0 (kept, excluded from price KPIs)',int((poo['unit_rate']<=0).sum()))
L('po_lines','PO_NO+SKU pairs appearing on more than one line (kept; aggregated at PO-SKU level)',int(poo.duplicated(['po_no','sku']).sum()))

# ---------- GRC ----------
g=pd.read_pickle(D+'grc_clean.pkl')   # header row already promoted in profiling step
gt=g[g['GRC_NO'].isna()]
L('grc_lines','grand-total row at bottom removed',len(gt),float(gt['NET_TOTAL'].sum()))
g=g.dropna(subset=['GRC_NO']).copy()
dups=g.duplicated(keep='first'); L('grc_lines','exact duplicate lines removed (all columns identical)',int(dups.sum()),float(g.loc[dups,'NET_TOTAL'].sum()))
g=g[~dups].reset_index(drop=True); g['grc_line_id']=np.arange(1,len(g)+1)
g=g.rename(columns={'GRC_NO':'grc_no','GRC_DATE':'grc_date','DOCUMENT DATE':'document_date','PO_NO':'po_no','PO_DATE':'po_date','VENDOR_NAME':'vendor_name','SOURCE_SITE':'source_site','DIVISION':'division','SECTION':'section','DEPARTMENT':'department','SKU_BARCODE':'sku','PRODUCT_SIZE':'product_size','PO RATE':'po_rate','QTY':'qty','RECEIVED_RATE':'received_rate','GROSS_TOTAL':'gross_total','NET_TOTAL':'net_total','STATUS':'status'})
grc=g[['grc_line_id','grc_no','grc_date','document_date','po_no','po_date','vendor_name','source_site','division','section','department','sku','product_size','po_rate','qty','received_rate','gross_total','net_total','status']].copy()
for c in ['grc_date','document_date','po_date']: grc[c]=pd.to_datetime(grc[c],errors='coerce').dt.strftime('%Y-%m-%d')
L('grc_lines','lines kept',len(grc),float(grc['net_total'].sum()))

# ---------- sales ----------
s=pd.read_pickle(D+'sales_all.pkl')
s=s.rename(columns={'Date':'sale_date','SKU / Barcode':'sku','Category':'category','Sub-Category':'sub_category','Collection':'collection','Platform':'platform','Sale Type':'sale_type','Txn Type':'txn_type','Net Qty':'net_qty','Net Amount (Rs.)':'net_amount'})
s=s[['sale_date','sku','category','sub_category','collection','platform','sale_type','txn_type','net_qty','net_amount']].copy()
s['fy']=np.where(s.sale_date.dt.month>=4,s.sale_date.dt.year,s.sale_date.dt.year-1)
s['fy']='FY'+(s['fy']%100).astype(str).str.zfill(2)+'-'+((s['fy']+1)%100).astype(str).str.zfill(2)
s['month']=s.sale_date.dt.strftime('%Y-%m')
s['sale_date']=s.sale_date.dt.strftime('%Y-%m-%d')
L('sales','transaction rows loaded (Jul-2023 to Nov-2026)',len(s),float(s['net_amount'].sum()))
chk=s.groupby('txn_type')['net_amount'].sum(); L('sales','gross sales value',int((s.txn_type=='Sale').sum()),float(chk.get('Sale',0))); L('sales','returns value',int((s.txn_type=='Return').sum()),float(chk.get('Return',0)))
bad=s[(s.txn_type=='Sale')&(s.net_amount<0)|(s.txn_type=='Return')&(s.net_amount>0)]
L('sales','rows where sign disagrees with txn type (kept, informational)',len(bad))

if os.path.exists(OUT+'vendor_analytics.db'): os.remove(OUT+'vendor_analytics.db')
con=sqlite3.connect(OUT+'vendor_analytics.db')
for name,df in [('vendor_master',vm),('item_master',item),('po_lines',poo),('grc_lines',grc),('sales',s)]:
    df.to_sql(name,con,index=False)
con.executescript("""CREATE INDEX ix_po_key ON po_lines(po_no,sku);CREATE INDEX ix_po_v ON po_lines(vendor_name);
CREATE INDEX ix_grc_key ON grc_lines(po_no,sku);CREATE INDEX ix_sales_sku ON sales(sku);CREATE INDEX ix_item_sku ON item_master(sku);CREATE INDEX ix_vm_name ON vendor_master(vendor_name);CREATE INDEX ix_vm_id ON vendor_master(vendor_id);""")
con.commit()
pd.DataFrame(log).to_csv(OUT+'cleaning_log.csv',index=False)
for t in ['vendor_master','item_master','po_lines','grc_lines','sales']:
    print(t,con.execute(f'select count(*) from {t}').fetchone()[0])
print(pd.DataFrame(log).to_string())
