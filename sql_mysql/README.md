# MySQL version of the SQL layer

The files in `sql/` are written for SQLite. This folder has the same logic for **MySQL 8.0 or newer** (window functions and CTEs need 8.0).

| File | What it does |
| --- | --- |
| `00_create_tables.sql` | Creates the `vendor_analytics` database and the 5 cleaned base tables, with indexes |
| `02_staging.sql` | Vendor dimension, SKU to vendor map, PO and receipt lines, lead times and lateness flags |
| `03_vendor_kpis.sql` | Sales by vendor and year, operations KPIs, the final `vendor_kpi` table and `qa_checks` |

## Fastest way: let the script do everything

1. Build the SQLite database first: run `python/00_prepare_inputs.py` and `python/01_build_db.py` (this needs your original Excel files).
2. `pip install pymysql`
3. Set your password in an environment variable so it is never written in a file:
   - Windows: `set MYSQL_PWD=your_password`
   - Mac or Linux: `export MYSQL_PWD=your_password`
4. `python python/06_sqlite_to_mysql.py --host 127.0.0.1 --port 3306 --user root`

The script creates the database, loads about 1.3 million rows, runs both SQL files, and then compares all 21 result tables with the SQLite results. The last line should read `All derived tables match.` The load takes a few minutes.

## Running the SQL by hand (Workbench or the mysql client)

1. Run `00_create_tables.sql`.
2. Load the five base tables with your own method (Workbench's Table Data Import Wizard, or `LOAD DATA`). Column names and order are in `00_create_tables.sql`. Empty dates must be `NULL`.
3. Run `02_staging.sql`, then `03_vendor_kpis.sql`, in that order.
4. Check `SELECT * FROM qa_checks;`. The values should equal those from the SQLite version.

## What changed from the SQLite files

- `julianday(date)` became `TO_DAYS(date)`, and the date columns are real `DATE` columns.
- Integer division in the median and 75th percentile positions now uses `DIV`, because `/` returns a decimal in MySQL.
- `1.0` became `1e0` so rates stay full precision, and averages of 0/1 flags are forced to `DOUBLE`.
- The "ratio between one third and 3" price filter is written as two multiplications to avoid rounding `1/3`.
- Lead times are rounded to 6 decimals so a same-day receipt is exactly 0 and not a tiny negative number.
- The database uses a case-sensitive, trailing-space-sensitive collation (`utf8mb4_0900_bin`) so text compares like SQLite does.
- Derived tables are aliased, `GROUP BY` is written to pass `ONLY_FULL_GROUP_BY`, and indexes are added so the joins are fast.

## Not ported

The Python steps `03_restock_gaps.py`, `04_scorecard.py` and `05_exports.py` still read the SQLite database. The MySQL tables are the same data, so you can point other tools (Power BI, Tableau) at them, but the lost-sales estimate and the vendor scores come from the Python scripts.

## Tested

The full pipeline was run on MariaDB 10.11 with MySQL 8's strict settings (`ONLY_FULL_GROUP_BY`, strict mode, errors on division by zero). All 21 derived tables matched the SQLite results. I could not run it on an actual MySQL 8 server here, so if one line errors on yours, send me the message.
