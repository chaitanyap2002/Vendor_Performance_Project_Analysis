"""
06_sqlite_to_mysql.py : copy the 5 cleaned base tables from SQLite into MySQL, run the MySQL SQL files,
then compare every derived table with the SQLite result.

Usage (after 00_prepare_inputs.py and 01_build_db.py have created vendor_analytics.db):
    pip install pymysql
    set MYSQL_PWD=your_password            (Windows)   |   export MYSQL_PWD=your_password   (Mac/Linux)
    python 06_sqlite_to_mysql.py --host 127.0.0.1 --port 3306 --user root

The password is read from the MYSQL_PWD environment variable, or asked for at the prompt. It is never stored.
Needs MySQL 8.0+ (window functions, CTEs). MariaDB 10.6+ also works; the script detects it.
"""
import argparse, getpass, os, re, sqlite3, sys
import pymysql

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SQLITE = os.path.join(ROOT, "vendor_analytics.db")
SQLDIR = os.path.join(ROOT, "sql_mysql")
DB = "vendor_analytics"
BASE = ["vendor_master", "item_master", "po_lines", "grc_lines", "sales"]
DERIVED = ["vendor_dim", "sku_vendor_item", "sku_vendor_po", "sku_vendor_map", "fg_po_sku", "grc_po_sku",
           "line_lead", "lead_benchmark", "line_lead_flag", "sku_fy_sales", "vendor_fy_sales", "vendor_month_sales",
           "vendor_fy_ops", "k_po", "k_spend", "k_lead", "k_price_grc", "k_price_std", "k_sales", "vendor_kpi", "qa_checks"]
DATE_COLS = {"item_master": ["created_on"], "po_lines": ["po_date"],
             "grc_lines": ["grc_date", "document_date", "po_date"], "sales": ["sale_date"]}
CHUNK = 5000
# columns that legitimately differ: SQLite stores julianday numbers, MySQL stores TO_DAYS numbers (same differences)
SKIP = {("grc_po_sku", "wsum")}


def statements(path, mariadb):
    text = open(path, encoding="utf-8").read()
    if mariadb:
        text = text.replace("utf8mb4_0900_bin", "utf8mb4_nopad_bin")
    text = "\n".join(re.sub(r"--.*$", "", line) for line in text.splitlines())
    return [s.strip() for s in text.split(";") if s.strip()]


def run_file(cur, path, mariadb):
    for stmt in statements(path, mariadb):
        cur.execute(stmt)


def copy_table(src, cur, table):
    cols = [r[1] for r in src.execute(f"PRAGMA table_info({table})")]
    dates = set(DATE_COLS.get(table, []))
    qcols = ", ".join(f"`{c}`" for c in cols)
    sql = f"INSERT INTO `{table}` ({qcols}) VALUES ({', '.join(['%s'] * len(cols))})"
    idx = [i for i, c in enumerate(cols) if c in dates]
    n = 0
    rows = src.execute(f"SELECT {qcols} FROM {table}")
    while True:
        batch = rows.fetchmany(CHUNK)
        if not batch:
            break
        out = []
        for r in batch:
            r = list(r)
            for i in idx:
                if r[i] == "":
                    r[i] = None
            out.append(r)
        cur.executemany(sql, out)
        n += len(out)
    print(f"  loaded {table}: {n:,} rows")


def table_profile_sqlite(src, t):
    cols = [(r[1], (r[2] or "").upper()) for r in src.execute(f"PRAGMA table_info({t})")]
    sample = src.execute(f"SELECT * FROM {t} LIMIT 200").fetchall()
    prof = {"rows": src.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0], "sums": {}, "dist": {}}
    for i, (c, _) in enumerate(cols):
        vals = [r[i] for r in sample if r[i] is not None]
        if vals and all(isinstance(v, (int, float)) for v in vals):
            prof["sums"][c] = src.execute(f"SELECT SUM({c}) FROM {t}").fetchone()[0]
        else:
            prof["dist"][c] = src.execute(f"SELECT COUNT(DISTINCT {c}) FROM {t}").fetchone()[0]
    return prof


def compare(src, cur):
    bad = 0
    print(f"{'table':22}{'rows sqlite':>13}{'rows mysql':>13}  result")
    for t in DERIVED:
        p = table_profile_sqlite(src, t)
        cur.execute(f"SELECT COUNT(*) FROM `{t}`")
        rows = cur.fetchone()[0]
        problems = []
        if rows != p["rows"]:
            problems.append(f"row count {p['rows']} vs {rows}")
        for c, v in p["sums"].items():
            if (t, c) in SKIP:
                continue
            cur.execute(f"SELECT SUM(`{c}`) FROM `{t}`")
            m = cur.fetchone()[0]
            m = float(m) if m is not None else None
            if (v is None) != (m is None) or (v is not None and abs(v - m) > 1e-6 * max(1.0, abs(v))):
                problems.append(f"sum({c}) {v} vs {m}")
        for c, v in p["dist"].items():
            cur.execute(f"SELECT COUNT(DISTINCT `{c}`) FROM `{t}`")
            m = cur.fetchone()[0]
            if m != v:
                problems.append(f"distinct({c}) {v} vs {m}")
        status = "OK" if not problems else "DIFF: " + "; ".join(problems[:4])
        bad += bool(problems)
        print(f"{t:22}{p['rows']:>13,}{rows:>13,}  {status}")
    return bad


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=3306)
    ap.add_argument("--user", default="root")
    ap.add_argument("--no-compare", action="store_true", help="skip the SQLite comparison")
    a = ap.parse_args()
    pwd = os.environ.get("MYSQL_PWD") or getpass.getpass("MySQL password: ")
    if not os.path.exists(SQLITE):
        sys.exit(f"{SQLITE} not found: run 00_prepare_inputs.py and 01_build_db.py first")
    con = pymysql.connect(host=a.host, port=a.port, user=a.user, password=pwd, autocommit=True,
                          local_infile=False, charset="utf8mb4")
    cur = con.cursor()
    cur.execute("SELECT VERSION()")
    version = cur.fetchone()[0]
    mariadb = "mariadb" in version.lower()
    print("server:", version)
    print("1/3 creating database and tables")
    run_file(cur, os.path.join(SQLDIR, "00_create_tables.sql"), mariadb)
    src = sqlite3.connect(SQLITE)
    print("2/3 loading base tables from SQLite")
    for t in BASE:
        copy_table(src, cur, t)
    print("3/3 running staging and KPI SQL")
    for f in ["02_staging.sql", "03_vendor_kpis.sql"]:
        run_file(cur, os.path.join(SQLDIR, f), mariadb)
        print("  ran", f)
    if not a.no_compare:
        print("\nComparing MySQL results with the SQLite results")
        bad = compare(src, cur)
        print("\nAll derived tables match." if not bad else f"\n{bad} table(s) differ: see lines above.")
    con.close()


if __name__ == "__main__":
    main()
