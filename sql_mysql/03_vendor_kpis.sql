-- ============================================================
-- 03_vendor_kpis.sql (MySQL 8.0+) : vendor-level KPI tables
-- Ported from SQLite: julianday -> TO_DAYS, substr -> SUBSTRING, CAST AS INT -> UNSIGNED,
-- 1.0 -> 1e0 (forces DOUBLE so rates are not rounded to 4-5 decimals), returns and `month` quoted.
USE vendor_analytics;
-- ============================================================
-- ---------- sales by SKU and FY (gross sales, returns, net) ----------
DROP TABLE IF EXISTS sku_fy_sales;
CREATE TABLE sku_fy_sales AS
SELECT sku, fy,
       SUM(CASE WHEN txn_type='Sale'   THEN net_amount ELSE 0 END) AS gross_sales,
       SUM(CASE WHEN txn_type='Return' THEN net_amount ELSE 0 END) AS `returns`,       -- negative numbers
       SUM(net_amount)                                             AS net_sales,
       SUM(CASE WHEN txn_type='Sale'   THEN net_qty ELSE 0 END)    AS gross_qty,
       SUM(CASE WHEN txn_type='Return' THEN net_qty ELSE 0 END)    AS return_qty,
       SUM(CASE WHEN CAST(SUBSTRING(`month`,6,2) AS UNSIGNED) BETWEEN 4 AND 11 THEN net_amount ELSE 0 END) AS net_sales_apr_nov
FROM sales GROUP BY sku, fy;
ALTER TABLE sku_fy_sales ADD INDEX ix_sfs_sku (sku);

DROP TABLE IF EXISTS vendor_fy_sales;
CREATE TABLE vendor_fy_sales AS
SELECT COALESCE(m.vendor_name,'(UNMAPPED)') AS vendor_name, f.fy,
       SUM(f.gross_sales) AS gross_sales, SUM(f.`returns`) AS `returns`, SUM(f.net_sales) AS net_sales,
       SUM(f.gross_qty) AS gross_qty, SUM(f.return_qty) AS return_qty, SUM(f.net_sales_apr_nov) AS net_sales_apr_nov
FROM sku_fy_sales f LEFT JOIN sku_vendor_map m ON m.sku = f.sku
GROUP BY 1, 2;   -- positional, so the grouped expression matches the select list under ONLY_FULL_GROUP_BY

DROP TABLE IF EXISTS vendor_month_sales;
CREATE TABLE vendor_month_sales AS
SELECT COALESCE(m.vendor_name,'(UNMAPPED)') AS vendor_name, s.`month`,
       SUM(s.net_amount) AS net_sales,
       SUM(CASE WHEN s.txn_type='Sale' THEN s.net_amount ELSE 0 END) AS gross_sales
FROM sales s LEFT JOIN sku_vendor_map m ON m.sku = s.sku
GROUP BY 1, 2;

-- ---------- operations by vendor and PO financial year ----------
DROP TABLE IF EXISTS vendor_fy_ops;
CREATE TABLE vendor_fy_ops AS
SELECT vendor_name, po_fy_start AS fy_start, COUNT(*) AS received_lines,
       SUM(is_late) AS late_lines, SUM(is_severe) AS severe_lines, AVG(lead_days) AS avg_lead_days
FROM line_lead_flag GROUP BY vendor_name, po_fy_start;

-- ---------- component aggregates ----------
DROP TABLE IF EXISTS k_po;
CREATE TABLE k_po AS
SELECT vendor_name,
       COUNT(*) AS po_lines, COUNT(DISTINCT po_no) AS po_count, COUNT(DISTINCT sku) AS sku_count,
       SUM(po_qty) AS ordered_qty, SUM(cancelled_qty) AS cancelled_qty, SUM(received_qty) AS received_qty,
       SUM(pending_qty) AS pending_qty, SUM(ordered_value) AS ordered_value,
       SUM(CASE WHEN cancelled_qty >= po_qty THEN 1 ELSE 0 END) AS fully_cancelled_lines,
       SUM(CASE WHEN received_qty > 0 THEN cancelled_qty ELSE 0 END) AS short_ship_qty,
       SUM(CASE WHEN received_qty > 0 THEN po_qty ELSE 0 END)        AS qty_on_received_lines,
       MIN(po_date) AS first_po_date, MAX(po_date) AS last_po_date
FROM fg_po_sku GROUP BY vendor_name;

DROP TABLE IF EXISTS k_spend;
CREATE TABLE k_spend AS
SELECT vendor_name, SUM(net_total) AS received_value, SUM(qty) AS grc_qty, COUNT(DISTINCT grc_no) AS grc_docs
FROM grc_lines WHERE division IN ('Apparels','Non Apparels') GROUP BY vendor_name;

DROP TABLE IF EXISTS k_lead;
CREATE TABLE k_lead AS
SELECT vendor_name, COUNT(*) AS received_lines,
       AVG(lead_days) AS avg_lead_days, AVG(excess_days) AS avg_excess_days,
       AVG(lead_days*lead_days) - AVG(lead_days)*AVG(lead_days) AS lead_var,
       AVG(is_late*1e0) AS late_rate, AVG(is_severe*1e0) AS severe_rate
FROM line_lead_flag GROUP BY vendor_name;

-- price: received rate vs PO rate (lines with ratio outside 1/3..3 treated as data-entry errors and excluded)
DROP TABLE IF EXISTS k_price_grc;
CREATE TABLE k_price_grc AS
SELECT vendor_name,
       SUM((received_rate - po_rate) * qty) / SUM(po_rate * qty) AS grn_vs_po_var,
       COUNT(*) AS price_lines_used
FROM grc_lines
WHERE division IN ('Apparels','Non Apparels') AND qty > 0 AND po_rate > 0 AND received_rate > 0
  AND received_rate * 3 >= po_rate AND received_rate <= po_rate * 3
GROUP BY vendor_name;

-- price: PO unit rate vs item standard rate
DROP TABLE IF EXISTS k_price_std;
CREATE TABLE k_price_std AS
SELECT vendor_name,
       SUM((unit_rate - standard_rate) * po_qty) / SUM(standard_rate * po_qty) AS po_vs_std_var,
       COUNT(*) AS std_lines_used
FROM po_lines
WHERE division IN ('Apparels','Non Apparels') AND po_qty > 0 AND unit_rate > 0 AND standard_rate > 0
  AND unit_rate * 3 >= standard_rate AND unit_rate <= standard_rate * 3
GROUP BY vendor_name;

-- sales attributed to the vendor through the SKU map
DROP TABLE IF EXISTS k_sales;
CREATE TABLE k_sales AS
SELECT vendor_name,
       SUM(gross_sales) AS gross_sales, SUM(`returns`) AS `returns`, SUM(net_sales) AS net_sales,
       SUM(gross_qty) AS gross_qty, SUM(return_qty) AS return_qty,
       SUM(CASE WHEN fy='FY23-24' THEN net_sales END) AS net_fy2324,
       SUM(CASE WHEN fy='FY24-25' THEN net_sales END) AS net_fy2425,
       SUM(CASE WHEN fy='FY25-26' THEN net_sales END) AS net_fy2526,
       SUM(CASE WHEN fy='FY26-27' THEN net_sales END) AS net_fy2627_partial,
       SUM(CASE WHEN fy='FY25-26' THEN net_sales_apr_nov END) AS net_fy2526_aprnov,
       SUM(CASE WHEN fy='FY26-27' THEN net_sales_apr_nov END) AS net_fy2627_aprnov
FROM vendor_fy_sales GROUP BY vendor_name;

-- ---------- final vendor KPI table (finished-goods vendors) ----------
DROP TABLE IF EXISTS vendor_kpi;
CREATE TABLE vendor_kpi AS
SELECT p.vendor_name, d.vendor_id, d.class_name, d.city, d.is_related_group,
       p.first_po_date, p.last_po_date,
       p.po_count, p.po_lines, p.sku_count, p.ordered_qty, p.cancelled_qty, p.received_qty, p.pending_qty,
       p.ordered_value, COALESCE(sp.received_value,0) AS received_value,
       COALESCE(sp.received_value,0) / (SELECT SUM(received_value) FROM k_spend
              WHERE vendor_name IN (SELECT vendor_name FROM k_po)) AS spend_share,
       p.fully_cancelled_lines * 1e0 / p.po_lines                       AS full_cancel_line_rate,
       CASE WHEN p.qty_on_received_lines > 0 THEN p.short_ship_qty * 1e0 / p.qty_on_received_lines END AS short_ship_rate,
       l.received_lines, l.avg_lead_days, l.avg_excess_days, l.lead_var, l.late_rate, l.severe_rate,
       pg.grn_vs_po_var, ps.po_vs_std_var,
       s.gross_sales, s.`returns`, s.net_sales,
       CASE WHEN s.gross_sales > 0 THEN -s.`returns` * 1e0 / s.gross_sales END AS return_rate_value,
       CASE WHEN s.gross_qty  > 0 THEN -s.return_qty * 1e0 / s.gross_qty  END AS return_rate_qty,
       s.net_fy2324, s.net_fy2425, s.net_fy2526, s.net_fy2627_partial, s.net_fy2526_aprnov, s.net_fy2627_aprnov
FROM k_po p
LEFT JOIN vendor_dim   d  ON d.vendor_name  = p.vendor_name
LEFT JOIN k_spend      sp ON sp.vendor_name = p.vendor_name
LEFT JOIN k_lead       l  ON l.vendor_name  = p.vendor_name
LEFT JOIN k_price_grc  pg ON pg.vendor_name = p.vendor_name
LEFT JOIN k_price_std  ps ON ps.vendor_name = p.vendor_name
LEFT JOIN k_sales      s  ON s.vendor_name  = p.vendor_name;

-- ---------- QA reconciliation table ----------
DROP TABLE IF EXISTS qa_checks;
CREATE TABLE qa_checks (check_name VARCHAR(100), value DOUBLE, note VARCHAR(200));
INSERT INTO qa_checks SELECT 'sales_total_net_rs', SUM(net_amount), 'sum of sales table' FROM sales;
INSERT INTO qa_checks SELECT 'sales_total_via_vendor_fy', SUM(net_sales), 'must equal sales_total_net_rs' FROM vendor_fy_sales;
INSERT INTO qa_checks SELECT 'sales_attributed_to_any_vendor_rs', SUM(net_sales), 'excludes (UNMAPPED)' FROM vendor_fy_sales WHERE vendor_name <> '(UNMAPPED)';
INSERT INTO qa_checks SELECT 'sales_attributed_to_scorecard_vendors_rs', SUM(net_sales), 'vendors with finished-goods PO history' FROM k_sales WHERE vendor_name IN (SELECT vendor_name FROM k_po);
INSERT INTO qa_checks SELECT 'fg_grc_value_rs', SUM(net_total), 'finished goods GRC value' FROM grc_lines WHERE division IN ('Apparels','Non Apparels');
INSERT INTO qa_checks SELECT 'fg_grc_value_in_scorecard_rs', SUM(received_value), 'must equal fg_grc_value_rs if every GRC vendor has FG POs' FROM vendor_kpi;
INSERT INTO qa_checks SELECT 'grc_fg_value_without_matching_po_sku_rs', SUM(net_total), 'GRC lines whose PO+SKU is not in the PO file' FROM grc_lines g WHERE division IN ('Apparels','Non Apparels') AND NOT EXISTS (SELECT 1 FROM fg_po_sku p WHERE p.po_no=g.po_no AND p.sku=g.sku);
INSERT INTO qa_checks SELECT 'fg_po_lines_with_receipt_and_lead', COUNT(*), 'PO x SKU lines used for lead time' FROM line_lead_flag;
INSERT INTO qa_checks SELECT 'fg_po_lines_with_receipt_but_negative_lead_dropped', COUNT(*), 'GRC before PO date' FROM fg_po_sku p JOIN grc_po_sku g ON g.po_no=p.po_no AND g.sku=p.sku WHERE ROUND(g.wsum/g.grc_qty - TO_DAYS(p.po_date), 6) < 0;
INSERT INTO qa_checks SELECT 'grc_price_lines_excluded_ratio_outside_1/3_to_3', COUNT(*), 'treated as data-entry errors' FROM grc_lines WHERE division IN ('Apparels','Non Apparels') AND qty>0 AND po_rate>0 AND received_rate>0 AND NOT (received_rate*3 >= po_rate AND received_rate <= po_rate*3);
INSERT INTO qa_checks SELECT 'skus_with_sales', COUNT(*), '' FROM sku_vendor_map;
INSERT INTO qa_checks SELECT 'skus_mapped_item_master', COUNT(*), '' FROM sku_vendor_map WHERE map_source='ITEM_MASTER';
INSERT INTO qa_checks SELECT 'skus_mapped_po_fallback', COUNT(*), '' FROM sku_vendor_map WHERE map_source='PO_FALLBACK';
INSERT INTO qa_checks SELECT 'skus_unmapped', COUNT(*), '' FROM sku_vendor_map WHERE map_source='UNMAPPED';
INSERT INTO qa_checks SELECT 'scorecard_vendors', COUNT(*), '' FROM vendor_kpi;
INSERT INTO qa_checks SELECT 'po_ordered_value_all_divisions_rs', SUM(net_amount), 'includes cancelled qty value' FROM po_lines;
