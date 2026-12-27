"""Step 0: convert the raw ERP Excel exports into pickles used by the pipeline.
Usage: python3 00_prepare_inputs.py /path/to/folder/with/the/xlsx/exports
Expected files (any prefix is fine): Vendor_Master, PO_REPORT, GRC_REPORT, Item_Master, Sales_Data (4 yearly sheets)."""
import openpyxl, pandas as pd, glob, os, sys
RAW=sys.argv[1] if len(sys.argv)>1 else '.'
D=os.path.join(os.path.dirname(os.path.abspath(__file__)),'..','data')+'/'
os.makedirs(D,exist_ok=True)
def find(pat):
    f=sorted(glob.glob(os.path.join(RAW,pat))); 
    if not f: sys.exit(f'missing input file matching {pat}')
    return f[0]
def sheets(path):
    wb=openpyxl.load_workbook(path,read_only=True,data_only=True)
    for ws in wb.worksheets:
        rows=ws.iter_rows(values_only=True)
        try: hdr=next(rows)
        except StopIteration: continue
        data=list(rows)
        if data: yield ws.title, pd.DataFrame(data,columns=[str(h) for h in hdr])
# vendor master (the vendorList export is identical)
vm=next(df for _,df in sheets(find('*Vendor_Master*.xlsx')) if len(df)>10); vm.columns=[c.strip() for c in vm.columns]; vm.to_pickle(D+'vendorlist_full.pkl')
it=next(df for _,df in sheets(find('*Item_Master*.xlsx')) if len(df)>10); it.to_pickle(D+'item__Item_Master.pkl')
po=next(df for _,df in sheets(find('*PO_REPORT*.xlsx')) if len(df)>10); po.to_pickle(D+'po__PO_REPORT_IO.pkl')
# GRC export has a title row above the header row
g=next(df for _,df in sheets(find('*GRC_REPORT*.xlsx')) if len(df)>10)
g.columns=[str(c) for c in g.iloc[0]]; g=g.iloc[1:].reset_index(drop=True)
for c in ['GRC_DATE','DOCUMENT DATE','PO_DATE']: g[c]=pd.to_datetime(g[c],errors='coerce')
for c in ['QTY','PO RATE','RECEIVED_RATE','GROSS_TOTAL','TAX_CHARGE','NET_TOTAL']: g[c]=pd.to_numeric(g[c],errors='coerce')
g.to_pickle(D+'grc_clean.pkl')
s=pd.concat([df for t,df in sheets(find('Sales_Data*.xlsx')) if t.startswith('Data')],ignore_index=True)
s['Date']=pd.to_datetime(s['Date'],errors='coerce'); s.to_pickle(D+'sales_all.pkl')
print('prepared',{n:len(x) for n,x in dict(vendors=vm,items=it,po=po,grc=g,sales=s).items()})
