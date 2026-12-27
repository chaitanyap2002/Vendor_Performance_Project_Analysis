"""Step 2: execute the SQL scripts in order against vendor_analytics.db and print QA checks."""
import os as _os
ROOT=_os.path.abspath(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)),'..'))+'/'
import sqlite3, pandas as pd, glob, os
OUT=ROOT
con=sqlite3.connect(OUT+'vendor_analytics.db')
for f in sorted(glob.glob(OUT+'sql/0*.sql')):
    con.executescript(open(f).read()); print('ran',os.path.basename(f))
con.commit()
pd.set_option('display.width',200,'display.max_colwidth',80,'display.float_format',lambda x:f'{x:,.2f}')
print(pd.read_sql('select * from qa_checks',con).to_string())
