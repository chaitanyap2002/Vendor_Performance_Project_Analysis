"""Step 5: BI-ready tables (CSV) for Power BI / Tableau and the JSON feed for the web dashboard."""
import os as _os
ROOT=_os.path.abspath(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)),'..'))+'/'
import pandas as pd, numpy as np, sqlite3, json
OUT=ROOT; B=OUT+'bi_tables/'
con=sqlite3.connect(OUT+'vendor_analytics.db'); q=lambda s: pd.read_sql(s,con)
card=pd.read_pickle(OUT+'card.pkl'); k=pd.read_pickle(OUT+'k_all.pkl'); R=json.load(open(OUT+'results.json'))
# FY summary
fy=q("""select fy, sum(case when txn_type='Sale' then net_amount else 0 end) gross_sales, sum(case when txn_type='Return' then net_amount else 0 end) returns,
        sum(net_amount) net_sales, sum(case when txn_type='Sale' then net_qty else 0 end) units_sold, min(sale_date) first_day, max(sale_date) last_day,
        count(distinct substr(sale_date,1,7)) months_in_data from sales group by fy order by fy""")
fy['return_rate']=-fy.returns/fy.gross_sales
fy.to_csv(B+'fy_summary.csv',index=False)
apr_nov=q("""select fy, sum(net_amount) net_sales_apr_nov from sales where cast(substr(sale_date,6,2) as int) between 4 and 11 group by fy""")
apr_nov.to_csv(B+'fy_summary_apr_nov_like_for_like.csv',index=False)
m=q("select month, sum(net_amount) net_sales, sum(case when txn_type='Sale' then net_amount else 0 end) gross_sales from sales group by month order by month"); m.to_csv(B+'monthly_sales.csv',index=False)
plat=q("""select fy, platform, sum(case when txn_type='Sale' then net_amount else 0 end) gross_sales, sum(case when txn_type='Return' then net_amount else 0 end) returns, sum(net_amount) net_sales from sales group by fy, platform order by fy, net_sales desc"""); plat['return_rate']=-plat.returns/plat.gross_sales; plat.to_csv(B+'platform_fy.csv',index=False)
vfs=q("select * from vendor_fy_sales"); vfs.to_csv(B+'vendor_fy_sales.csv',index=False)
vms=q("select * from vendor_month_sales"); vms.to_csv(B+'vendor_month_sales.csv',index=False)
gap=q("""select vendor_name, fy, count(*) restock_gaps, sum(lost_net_sales) est_lost_net_sales, sum(case when is_late=1 then lost_net_sales else 0 end) est_lost_on_late_receipts from restock_gaps where vendor_name is not null group by 1,2""")
gap.to_csv(B+'restock_gaps_by_vendor_fy.csv',index=False)
q("select * from restock_gaps").to_csv(B+'restock_gaps_detail.csv',index=False)
q("select * from lead_benchmark").to_csv(B+'lead_time_benchmarks.csv',index=False)
# Pareto
p=k[k.net_sales.fillna(0)>0].sort_values('net_sales',ascending=False).reset_index(drop=True)
p['rank']=p.index+1; p['net_share']=p.net_sales/p.net_sales.sum(); p['cum_share']=p.net_share.cumsum()
p[['rank','vendor_name','net_sales','net_share','cum_share','segment','is_related_group']].to_csv(B+'revenue_pareto.csv',index=False)
# segment summary
seg=card.groupby('segment').agg(vendors=('vendor_name','count'),net_sales=('net_sales','sum'),received_value=('received_value','sum'),avg_composite=('composite','mean'),avg_late_rate=('late_rate','mean'),est_lost_net_sales=('lost','sum')).reset_index()
seg['share_of_scored_net_sales']=seg.net_sales/seg.net_sales.sum(); seg.to_csv(B+'segment_summary.csv',index=False)
# KPI dictionary
kd=[('On-time / late rate','Share of PO x SKU lines whose quantity-weighted receipt lead time (GRC date minus PO date) exceeds the median for that SKU section. ~47% is normal by construction; compare vendors against each other.','Delivery'),
('Severely-late rate','Share of lines above the 75th percentile lead time for the section','Delivery'),
('Lead-time variability (CV)','Standard deviation of lead days / mean lead days; high = unpredictable','Delivery'),
('Short-ship rate','Cancelled qty / ordered qty on lines that received something. Proxy for short supply; includes some admin cancellations','Fulfillment'),
('Full-cancel line rate','Share of PO lines fully cancelled. Informational only: cancellations come in admin clean-up waves, not scored','Info'),
('Return index','Vendor return rate (Rs) / the return rate expected from its category mix. 1.0 = platform average. Proxy for quality; includes fit/size/courier returns','Quality'),
('GRN vs PO price variance','Value-weighted (received rate - PO rate) / PO rate; positive = paid more than PO','Cost'),
('PO vs standard rate variance','Value-weighted (PO unit rate - item standard rate) / standard rate','Cost'),
('Revenue growth FY25-26','Net sales of the vendor SKUs in FY25-26 / FY24-25 - 1 (needs >= Rs 10 lakh base)','Growth'),
('Est. lost sales','Restock-gap proxy: excess days (gap beyond the SKU median interval, capped 90) x SKU average daily net sales; only gaps that contain a GRC receipt','Growth'),
('Composite score','Weighted percentile score: Delivery 30%, Quality 25%, Fulfillment 15%, Cost 15%, Growth impact 15% (re-weighted if a pillar is missing)','Score'),
('Operational score','Composite without the Growth pillar; used when testing whether vendor performance explains growth','Score')]
pd.DataFrame(kd,columns=['kpi','definition','pillar']).to_csv(B+'kpi_definitions.csv',index=False)
# dashboard feed
cl=pd.read_csv(OUT+'cleaning_log.csv')
D={'fy':fy.to_dict('records'),'apr_nov':apr_nov.to_dict('records'),'monthly':m.to_dict('records'),'platform':plat.to_dict('records'),
 'pareto':p[['rank','vendor_name','net_sales','cum_share']].head(25).to_dict('records'),'segments':seg.to_dict('records'),
 'scorecard':card.round(4).replace({np.nan:None}).to_dict('records'),'results':R,
 'po':{'ordered_value':float(q("select sum(net_amount) v from po_lines").v[0]),'fg_ordered_value':float(q("select sum(net_amount) v from po_lines where division in ('Apparels','Non Apparels')").v[0]),'fg_received_value':float(q("select sum(net_total) v from grc_lines where division in ('Apparels','Non Apparels')").v[0]),'all_received_value':float(q("select sum(net_total) v from grc_lines").v[0]),'po_lines':int(q("select count(*) n from po_lines").n[0]),'grc_lines':int(q("select count(*) n from grc_lines").n[0]),'sales_rows':int(q("select count(*) n from sales").n[0])},
 'lead_bm':q("select * from lead_benchmark").to_dict('records'),'cleaning':cl.replace({np.nan:None}).to_dict('records')}
json.dump(D,open(OUT+'dashboard_data.json','w'),default=float)
print(fy.round(3).to_string()); print(apr_nov); print(seg.round(3).to_string()); print(plat.groupby('platform').net_sales.sum().div(1e7).round(1))
a=fy.set_index('fy').net_sales; an=apr_nov.set_index('fy').net_sales_apr_nov
print('FY25-26 vs FY24-25',a['FY25-26']/a['FY24-25']-1,' AprNov FY26-27 vs FY25-26',an['FY26-27']/an['FY25-26']-1)
print(D['po'])
