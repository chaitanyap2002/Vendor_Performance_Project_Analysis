"""Step 3: estimate sales lost to restock gaps (proxy for stock-outs; no inventory data exists).
Rule (documented in README):
  * SKU needs >= 8 distinct sale days.
  * A 'gap' = interval between two consecutive sale days longer than max(14, 4 x the SKU's median interval).
  * It counts as a restock gap only if a GRC receipt for that SKU falls inside the gap [last sale, next sale].
  * excess days = gap - median interval, capped at 90 days.
  * lost sales (net, Rs) = excess days x SKU's average daily net sales over its active span.
Output tables are written to vendor_analytics.db (restock_gaps)."""
import os as _os
ROOT=_os.path.abspath(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)),'..'))+'/'
import pandas as pd, numpy as np, sqlite3
OUT=ROOT
con=sqlite3.connect(OUT+'vendor_analytics.db')
s=pd.read_sql("select sku, sale_date, txn_type, net_qty, net_amount from sales",con,parse_dates=['sale_date'])
tot=s.groupby('sku').agg(net_sales=('net_amount','sum'),gross_qty=('net_qty',lambda x:x[x>0].sum()))
sale=s[(s.txn_type=='Sale')&(s.net_qty>0)]
d=sale.groupby(['sku','sale_date']).size().rename('n').reset_index().sort_values(['sku','sale_date'])
d['prev']=d.groupby('sku').sale_date.shift(); d['gap']=(d.sale_date-d.prev).dt.days
g=d.groupby('sku')
info=pd.DataFrame({'sale_days':g.size(),'first':g.sale_date.min(),'last':g.sale_date.max(),'median_gap':g.gap.median()})
info['span']=(info['last']-info['first']).dt.days+1
info=info.join(tot)
info['daily_net']=info.net_sales/info.span
info['thr']=np.maximum(14,4*info.median_gap)
cand=d.join(info[['sale_days','median_gap','thr','daily_net','span']],on='sku')
cand=cand[(cand.sale_days>=8)&(cand.gap>cand.thr)&cand.prev.notna()].copy()
# receipts
r=pd.read_sql("select po_no, sku, grc_date, qty from grc_lines where division in ('Apparels','Non Apparels') and qty>0",con,parse_dates=['grc_date'])
m=cand.reset_index().merge(r,on='sku',how='inner')
m=m[(m.grc_date>=m.prev)&(m.grc_date<=m.sale_date)]
m=m.sort_values(['index','grc_date']).groupby('index').tail(1)   # receipt closest to end of gap
m['excess_days']=np.minimum(m.gap-m.median_gap,90)
m['lost_net_sales']=m.excess_days*m.daily_net
m=m[m.lost_net_sales>0]
lead=pd.read_sql("select po_no, sku, vendor_name, is_late, excess_days as lead_excess_days, lead_days from line_lead_flag",con)
m=m.merge(lead,on=['po_no','sku'],how='left')
m['fy']=np.where(m.sale_date.dt.month>=4,m.sale_date.dt.year,m.sale_date.dt.year-1)
m['fy']='FY'+(m['fy']%100).astype(str).str.zfill(2)+'-'+((m['fy']+1)%100).astype(str).str.zfill(2)
out=m[['sku','prev','sale_date','gap','median_gap','excess_days','daily_net','lost_net_sales','po_no','grc_date','vendor_name','is_late','lead_days','lead_excess_days','fy']].rename(columns={'prev':'gap_start','sale_date':'gap_end'})
for c in ['gap_start','gap_end','grc_date']: out[c]=out[c].dt.strftime('%Y-%m-%d')
out.to_sql('restock_gaps',con,if_exists='replace',index=False)
print('SKUs eligible',int((info.sale_days>=8).sum()),'candidate gaps',len(cand),'restock gaps',len(out),'with vendor via PO line',int(out.vendor_name.notna().sum()))
print('total est. lost net sales Rs cr',round(out.lost_net_sales.sum()/1e7,2),' late-receipt share',round(out.loc[out.is_late==1,'lost_net_sales'].sum()/out.lost_net_sales.sum(),3))
print(out.groupby('fy').lost_net_sales.sum().div(1e7).round(2))
print('as % of total net sales', out.lost_net_sales.sum()/s.net_amount.sum())
