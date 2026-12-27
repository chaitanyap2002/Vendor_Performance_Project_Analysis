"""Step 4: vendor scorecard, weight sensitivity, segmentation, concentration and growth-impact tests.
Inputs : vendor_analytics.db (tables created by steps 1-3)
Outputs: ../bi_tables/*.csv and ../results.json"""
import os as _os
ROOT=_os.path.abspath(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)),'..'))+'/'
import pandas as pd, numpy as np, sqlite3, json, os
from scipy import stats
import statsmodels.api as sm
from sklearn.cluster import KMeans
from sklearn.preprocessing import StandardScaler
from sklearn.metrics import adjusted_rand_score
OUT=ROOT; os.makedirs(OUT+'bi_tables',exist_ok=True)
con=sqlite3.connect(OUT+'vendor_analytics.db'); q=lambda s: pd.read_sql(s,con)
R={}   # results for write-up / dashboard
MIN_LINES=30; MIN_GROSS=500_000; MIN_BASE=1_000_000
W={'Delivery':.30,'Quality':.25,'Fulfillment':.15,'Cost':.15,'Growth':.15}

k=q("select * from vendor_kpi")
# ---------- category-adjusted return index ----------
vc=q("""select coalesce(m.vendor_name,'(UNMAPPED)') vendor_name, s.category,
        sum(case when s.txn_type='Sale' then s.net_amount else 0 end) gross,
        sum(case when s.txn_type='Return' then s.net_amount else 0 end) ret
        from sales s left join sku_vendor_map m on m.sku=s.sku group by 1,2""")
cat=vc.groupby('category')[['gross','ret']].sum(); cat['rate']=-cat.ret/cat.gross
vc['exp_ret']=vc.gross*vc.category.map(cat.rate)
vi=vc.groupby('vendor_name').agg(gross=('gross','sum'),ret=('ret','sum'),exp=('exp_ret','sum'))
vi['return_index']=(-vi.ret)/vi.exp
k=k.merge(vi[['return_index']],left_on='vendor_name',right_index=True,how='left')
k.loc[k.gross_sales.fillna(0)<MIN_GROSS,['return_index','return_rate_value']]=np.nan
# ---------- lost sales ----------
rg=q("select vendor_name, count(*) gaps, sum(lost_net_sales) lost, sum(case when is_late=1 then lost_net_sales else 0 end) lost_late from restock_gaps where vendor_name is not null group by 1")
k=k.merge(rg,on='vendor_name',how='left'); k[['gaps','lost','lost_late']]=k[['gaps','lost','lost_late']].fillna(0)
k['lost_rate']=np.where(k.gross_sales.fillna(0)>=MIN_GROSS,k.lost/k.net_sales.replace(0,np.nan),np.nan)
# ---------- growth ----------
k['growth_fy2526']=np.where(k.net_fy2425>=MIN_BASE,k.net_fy2526/k.net_fy2425-1,np.nan)
k['growth_ytd']=np.where(k.net_fy2526_aprnov>=MIN_BASE,k.net_fy2627_aprnov/k.net_fy2526_aprnov-1,np.nan)
k['lead_cv']=np.sqrt(k.lead_var.clip(lower=0))/k.avg_lead_days
k['scored']=(k.received_lines>=MIN_LINES)&(k.gross_sales.fillna(0)>=MIN_GROSS)   # enough deliveries AND enough mapped sales to measure quality/growth
ops=q('select vendor_name, fy_start, received_lines, late_lines from vendor_fy_ops')
for y in ['2024','2025']:
    o=ops[(ops.fy_start==y)&(ops.received_lines>=15)].set_index('vendor_name'); k['late_rate_fy'+y]=k.vendor_name.map(o.late_lines/o.received_lines)
sc_=k[k.scored].copy().reset_index(drop=True)

def score(s,higher_better):
    n=s.notna().sum()
    if n<2: return pd.Series(np.nan,index=s.index)
    r=s.rank(method='average'); v=(r-1)/(n-1)*100
    return v if higher_better else 100-v
def pillars(d):
    p=pd.DataFrame(index=d.index)
    p['Delivery']=(0.4*score(d.late_rate,False)+0.3*score(d.severe_rate,False)+0.3*score(d.lead_cv,False))
    p['Quality']=score(d.return_index,False)
    p['Fulfillment']=score(d.short_ship_rate,False)
    p['Cost']=pd.concat([score(d.grn_vs_po_var,False),score(d.po_vs_std_var,False)],axis=1).mean(axis=1,skipna=True)
    p['Growth']=pd.concat([score(d.growth_fy2526.clip(-1,2),True),score(d.lost_rate,False)],axis=1).mean(axis=1,skipna=True)
    return p
def combine(p,w,cols=None):
    cols=cols or list(w); ww=pd.Series({c:w[c] for c in cols}); a=p[cols]
    return (a*ww).sum(axis=1,skipna=True)/(a.notna()*ww).sum(axis=1).replace(0,np.nan)
P=pillars(sc_)
sc_=pd.concat([sc_,P.add_prefix('score_')],axis=1)
sc_['composite']=combine(P,W)
sc_['operational']=combine(P,W,['Delivery','Quality','Fulfillment','Cost'])
sc_['pillars_available']=P.notna().sum(axis=1)

# ---------- segmentation ----------
tot_attr=k.net_sales.sum()
k=k.sort_values('net_sales',ascending=False)
k['cum_share']=k.net_sales.fillna(0).cumsum()/k.net_sales.fillna(0).sum()
k['rev_class']=np.where((k.cum_share-k.net_sales.fillna(0)/k.net_sales.fillna(0).sum())<0.80,'A','B')   # A = vendors that make up the first 80% of attributed net sales
sc_=sc_.merge(k[['vendor_name','rev_class','cum_share']],on='vendor_name')
med=sc_.composite.median()
def seg(r):
    hi_rev=r.rev_class=='A'; hi=r.composite>=med
    return 'Strategic' if hi_rev and hi else 'Fix' if hi_rev else 'Grow' if hi else 'Review / Exit'
sc_['segment']=sc_.apply(seg,axis=1)
R['median_composite']=float(med)
print(sc_.segment.value_counts())

# ---------- weight sensitivity ----------
rng=np.random.default_rng(42); base_rank=sc_.composite.rank(ascending=False)
ranks=[];halves=[];segs=[]
for _ in range(2000):
    w=dict(zip(W,rng.dirichlet(np.ones(5)))); c=combine(P,w); ranks.append(c.rank(ascending=False).values)
    halves.append((c>=c.median()).values)
ranks=np.array(ranks); halves=np.array(halves)
sc_['rank_base']=base_rank.values; sc_['rank_p5']=np.percentile(ranks,5,axis=0); sc_['rank_p95']=np.percentile(ranks,95,axis=0)
base_half=(sc_.composite>=sc_.composite.median()).values
sc_['perf_half_stability']=(halves==base_half).mean(axis=0)
alts={'Equal weights':{c:.2 for c in W},'No Fulfillment (caveat: partly admin cancels)':{**W,'Fulfillment':0},'No Quality (return proxy)':{**W,'Quality':0},'Delivery-heavy (50/15/10/10/15)':{'Delivery':.5,'Quality':.15,'Fulfillment':.1,'Cost':.1,'Growth':.15}}
sens=[]
for n_,w in alts.items():
    c=combine(P,w); rho=stats.spearmanr(c,sc_.composite,nan_policy='omit')[0]
    top10=len(set(c.nlargest(10).index)&set(sc_.composite.nlargest(10).index))
    sens.append({'scenario':n_,'spearman_vs_base':rho,'top10_overlap':top10})
sens.append({'scenario':'2,000 random weight sets (median spearman)','spearman_vs_base':float(np.median([stats.spearmanr(r,sc_.rank_base)[0] for r in ranks[:500]])),'top10_overlap':np.nan})
sens=pd.DataFrame(sens); print(sens)
R['sensitivity']=sens.to_dict('records')

# ---------- k-means cross-check ----------
Pz=P.fillna(P.mean()); km=KMeans(4,n_init=20,random_state=0).fit(StandardScaler().fit_transform(Pz))
sc_['kmeans_cluster']=km.labels_
R['kmeans_ari_vs_segments']=float(adjusted_rand_score(sc_.segment,km.labels_))

# ---------- concentration ----------
spend=k.received_value.sort_values(ascending=False); sh=spend/spend.sum()
R['concentration']={'vendors_with_fg_receipts':int((k.received_value>0).sum()),'top1_spend':float(sh.iloc[0]),'top3_spend':float(sh.iloc[:3].sum()),'top5_spend':float(sh.iloc[:5].sum()),'top10_spend':float(sh.iloc[:10].sum()),'hhi_spend':float((sh**2).sum()*10000)}
rv=k.net_sales.fillna(0).sort_values(ascending=False); rs=rv/rv.sum()
R['concentration'].update({'top1_rev':float(rs.iloc[0]),'top3_rev':float(rs.iloc[:3].sum()),'top5_rev':float(rs.iloc[:5].sum()),'top10_rev':float(rs.iloc[:10].sum()),'hhi_rev':float((rs**2).sum()*10000),'vendors_for_80pct_rev':int((k.rev_class=='A').sum())})
kg=k[k.is_related_group==1]
R['concentration'].update({'related_group_vendors_in_fg':int(len(kg)),'related_group_spend_share':float(kg.received_value.sum()/spend.sum()),'related_group_rev_share':float(kg.net_sales.sum()/k.net_sales.sum()),'related_group_names':kg.vendor_name.tolist()})
single=q("""select sum(case when nv=1 then 1 else 0 end)*1.0/count(*) share_single, count(*) n from (select sku, count(distinct vendor_name) nv from po_lines where division in ('Apparels','Non Apparels') and vendor_name is not null group by sku)""")
ss=q("""select sum(s.net_amount) rev from sales s where s.sku in (select sku from (select sku, count(distinct vendor_name) nv from po_lines where division in ('Apparels','Non Apparels') and vendor_name is not null group by sku) where nv=1)""")
R['concentration']['single_source_sku_share']=float(single.share_single[0]); R['concentration']['single_source_rev_share_of_total_net']=float(ss.rev[0]/q('select sum(net_amount) s from sales').s[0])

# ---------- coverage ----------
cov=q("select map_source, count(*) skus from sku_vendor_map group by 1"); 
mp=q("select m.map_source, sum(s.net_amount) rev from sales s join sku_vendor_map m on m.sku=s.sku group by 1").set_index('map_source').rev
R['coverage']={'net_sales_total':float(mp.sum()),**{f'rev_share_{i}':float(v/mp.sum()) for i,v in mp.items()},'scored_vendor_rev_share':float(sc_.net_sales.sum()/mp.sum()),'scored_vendor_spend_share':float(sc_.received_value.sum()/k.received_value.sum()),'scored_vendors':int(len(sc_)),'fg_vendors':int(len(k))}

# ---------- growth-impact tests ----------
T={}
a=sc_.dropna(subset=['growth_fy2526']).copy(); a['g']=a.growth_fy2526.clip(-1,2)
T['n_vendors_growth_test']=int(len(a))
rows=[]
for col,lab in [('late_rate_fy2024','Late-delivery rate in FY24-25 (lagged)'),('late_rate','Late-delivery rate'),('severe_rate','Severely-late rate'),('lead_cv','Lead-time variability (CV)'),('return_index','Return index (category adjusted)'),('short_ship_rate','Short-ship rate'),('lost_rate','Est. lost-sales rate'),('operational','Operational score (no growth component)')]:
    b=a[[col,'g']].dropna()
    if len(b)>=8:
        rho,p=stats.spearmanr(b[col],b.g); rows.append({'metric':lab,'n':len(b),'spearman_rho_vs_FY25-26_growth':rho,'p_value':p})
T['vendor_level_correlations']=rows
X=a[['late_rate','return_index']].dropna(); y=a.loc[X.index,'g']; X['ln_rev']=np.log(a.loc[X.index,'net_fy2425'])
if len(X)>=15:
    m=sm.OLS(y,sm.add_constant(X)).fit(cov_type='HC3'); T['ols']={'n':int(m.nobs),'r2':float(m.rsquared),'coef':m.params.to_dict(),'p':m.pvalues.to_dict()}
# restock-gap level evidence
gaps=q("select * from restock_gaps where is_late is not null")
base_late=q("select avg(is_late) l from line_lead_flag").l[0]
# apples-to-apples baseline: only PO lines for SKUs that had already sold before the PO date (i.e. restock POs, not new launches)
restock_base=q("""select avg(l.is_late) late_share, count(*) n from line_lead_flag l
   join (select sku, min(sale_date) fs from sales where txn_type='Sale' group by sku) f on f.sku=l.sku where f.fs < l.po_date""")
T_base_restock=float(restock_base.late_share[0]); T_base_restock_n=int(restock_base.n[0])
late_share=gaps.is_late.mean(); n=len(gaps)
bt=stats.binomtest(int(gaps.is_late.sum()),n,T_base_restock,alternative='greater')
T['restock_gap_late_share']={'late_share_in_restock_gaps':float(late_share),'baseline_late_share_all_lines':float(base_late),'baseline_late_share_restock_pos':T_base_restock,'baseline_restock_lines':T_base_restock_n,'n_gaps':int(n),'p_value':float(bt.pvalue)}
late=gaps[gaps.is_late==1].excess_days; ont=gaps[gaps.is_late==0].excess_days
T['gap_length_late_vs_ontime']={'median_excess_gap_days_late':float(late.median()),'median_excess_gap_days_ontime':float(ont.median()),'mannwhitney_p':float(stats.mannwhitneyu(late,ont,alternative='greater').pvalue)}
rho,p=stats.spearmanr(gaps.lead_excess_days,gaps.excess_days); T['lead_excess_vs_gap_excess']={'spearman':float(rho),'p':float(p),'n':int(len(gaps))}
R['tests']=T
R['params']={'min_received_lines':MIN_LINES,'min_gross_sales_rs':MIN_GROSS,'min_growth_base_rs':MIN_BASE,'weights':W}
for kk,v in T.items(): print(kk,v)

# ---------- impact sizing ----------
fyl=q("select fy, sum(lost_net_sales) lost, sum(case when is_late=1 then lost_net_sales else 0 end) lost_late, count(*) gaps from restock_gaps group by fy")
R['lost_sales_by_fy']=fyl.to_dict('records'); R['lost_sales_total']=float(fyl.lost.sum()); R['lost_sales_late_total']=float(fyl.lost_late.sum())
sc_['excess_returns_rs']=np.where(sc_.return_index>1,(sc_.return_index-1)*(-sc_.returns)/sc_.return_index,0)   # returns above category-expected level
R['excess_returns_all_scored_rs']=float(sc_.excess_returns_rs.sum())
# ---------- write ----------
keep=['vendor_name','class_name','is_related_group','segment','composite','operational','rank_base','rank_p5','rank_p95','perf_half_stability','score_Delivery','score_Quality','score_Fulfillment','score_Cost','score_Growth','pillars_available','rev_class','cum_share','kmeans_cluster','received_lines','avg_lead_days','late_rate','severe_rate','lead_cv','short_ship_rate','full_cancel_line_rate','return_rate_value','return_index','grn_vs_po_var','po_vs_std_var','received_value','spend_share','ordered_value','net_sales','gross_sales','returns','net_fy2324','net_fy2425','net_fy2526','net_fy2627_partial','net_fy2526_aprnov','net_fy2627_aprnov','growth_fy2526','growth_ytd','gaps','lost','lost_late','lost_rate','excess_returns_rs','po_count','sku_count','first_po_date','last_po_date']
card=sc_[keep].sort_values('composite',ascending=False)
card.to_csv(OUT+'bi_tables/vendor_scorecard.csv',index=False)
k['scored']=k.vendor_name.isin(sc_.vendor_name)
k_all=k.merge(sc_[['vendor_name','segment','composite']],on='vendor_name',how='left'); k_all['segment']=k_all.segment.fillna('Not scored (<30 received lines)')
k_all.to_csv(OUT+'bi_tables/vendor_kpi_all_fg_vendors.csv',index=False)
sens.to_csv(OUT+'bi_tables/weight_sensitivity.csv',index=False)
k_all.to_pickle(OUT+'k_all.pkl'); card.to_pickle(OUT+'card.pkl')
json.dump(R,open(OUT+'results.json','w'),indent=1,default=float)
print(json.dumps({x:R[x] for x in ['coverage','concentration','lost_sales_total','lost_sales_late_total','excess_returns_all_scored_rs']},indent=1,default=float))
print(card[['vendor_name','segment','composite','score_Delivery','score_Quality','late_rate','return_index','net_sales','growth_fy2526','lost']].head(40).round(3).to_string())
