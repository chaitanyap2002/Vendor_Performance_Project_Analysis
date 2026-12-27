-- ============================================================
-- 02_staging.sql : vendor dimension, SKU->vendor map, PO/GRC lead-time lines
-- Dialect: SQLite 3.25+ (window functions). Portable to PostgreSQL with minor edits
-- (julianday(x) -> x::date, integer division stays the same for INT columns).
-- Scope: finished-goods vendors = PO/GRC lines with division in ('Apparels','Non Apparels')
-- ============================================================
DROP TABLE IF EXISTS vendor_dim;
CREATE TABLE vendor_dim AS
SELECT vendor_name, vendor_id, class_name, city, extinct,
       CASE WHEN class_name = 'Related Group' THEN 1 ELSE 0 END AS is_related_group
FROM (SELECT vm.*, ROW_NUMBER() OVER (PARTITION BY vendor_name
              ORDER BY CASE extinct WHEN 'No' THEN 0 ELSE 1 END, vendor_code) AS rn
      FROM vendor_master vm)
WHERE rn = 1;

-- ---------- SKU -> vendor map (item master first, PO fallback) ----------
DROP TABLE IF EXISTS sku_vendor_item;
CREATE TABLE sku_vendor_item AS
SELECT i.sku, vd.vendor_name
FROM item_master i
JOIN vendor_master vm ON vm.vendor_id = i.item_vendor_code
JOIN vendor_dim vd    ON vd.vendor_name = vm.vendor_name
WHERE i.item_vendor_name NOT LIKE 'Default Vendor%'
  AND vd.class_name IN ('Supplier - Domestic','Supplier','Supplier - Import','Jobber','Related Group');

DROP TABLE IF EXISTS sku_vendor_po;
CREATE TABLE sku_vendor_po AS
SELECT sku, vendor_name FROM (
  SELECT sku, vendor_name,
         ROW_NUMBER() OVER (PARTITION BY sku
             ORDER BY SUM(received_qty*unit_rate) DESC, SUM(po_qty*unit_rate) DESC, vendor_name) AS rn
  FROM po_lines
  WHERE division IN ('Apparels','Non Apparels') AND unit_rate > 0 AND vendor_name IS NOT NULL
  GROUP BY sku, vendor_name)
WHERE rn = 1;

DROP TABLE IF EXISTS sku_vendor_map;
CREATE TABLE sku_vendor_map AS
SELECT s.sku,
       COALESCE(a.vendor_name, b.vendor_name) AS vendor_name,
       CASE WHEN a.vendor_name IS NOT NULL THEN 'ITEM_MASTER'
            WHEN b.vendor_name IS NOT NULL THEN 'PO_FALLBACK'
            ELSE 'UNMAPPED' END AS map_source
FROM (SELECT DISTINCT sku FROM sales) s
LEFT JOIN sku_vendor_item a ON a.sku = s.sku
LEFT JOIN sku_vendor_po   b ON b.sku = s.sku;

-- ---------- PO line at PO x SKU grain (finished goods) ----------
DROP TABLE IF EXISTS fg_po_sku;
CREATE TABLE fg_po_sku AS
SELECT po_no, sku, vendor_name,
       MIN(po_date) AS po_date, MIN(section) AS section,
       SUM(po_qty) AS po_qty, SUM(cancelled_qty) AS cancelled_qty,
       SUM(received_qty) AS received_qty, SUM(pending_qty) AS pending_qty,
       SUM(net_amount) AS ordered_value
FROM po_lines
WHERE division IN ('Apparels','Non Apparels') AND vendor_name IS NOT NULL
GROUP BY po_no, sku, vendor_name;

DROP TABLE IF EXISTS grc_po_sku;
CREATE TABLE grc_po_sku AS
SELECT po_no, sku, SUM(qty) AS grc_qty, SUM(net_total) AS grc_value,
       MIN(grc_date) AS first_grc, MAX(grc_date) AS last_grc,
       SUM(qty * julianday(grc_date)) AS wsum        -- quantity-weighted receipt date
FROM grc_lines
WHERE division IN ('Apparels','Non Apparels') AND qty > 0
GROUP BY po_no, sku;

-- ---------- lead time per PO line (qty-weighted receipt date minus PO date) ----------
DROP TABLE IF EXISTS line_lead;
CREATE TABLE line_lead AS
SELECT p.po_no, p.sku, p.vendor_name, p.po_date, p.section, p.po_qty, g.grc_qty, g.grc_value,
       g.wsum / g.grc_qty - julianday(p.po_date)        AS lead_days,
       julianday(g.first_grc) - julianday(p.po_date)    AS first_lead_days,
       julianday(g.last_grc)  - julianday(p.po_date)    AS last_lead_days,
       g.first_grc, g.last_grc
FROM fg_po_sku p
JOIN grc_po_sku g ON g.po_no = p.po_no AND g.sku = p.sku
WHERE g.wsum / g.grc_qty - julianday(p.po_date) >= 0;

-- ---------- benchmark: median & P75 lead time by SECTION (>=100 lines) else ALL ----------
DROP TABLE IF EXISTS lead_benchmark;
CREATE TABLE lead_benchmark AS
WITH r AS (
  SELECT section AS bm_key, lead_days,
         ROW_NUMBER() OVER (PARTITION BY section ORDER BY lead_days) AS rn,
         COUNT(*)     OVER (PARTITION BY section)                    AS n
  FROM line_lead WHERE section IS NOT NULL
  UNION ALL
  SELECT 'ALL', lead_days,
         ROW_NUMBER() OVER (ORDER BY lead_days), COUNT(*) OVER ()
  FROM line_lead)
SELECT bm_key, MAX(n) AS n_lines,
       AVG(CASE WHEN rn IN ((n+1)/2, (n+2)/2) THEN lead_days END) AS median_days,
       MAX(CASE WHEN rn = (3*n+3)/4 THEN lead_days END)           AS p75_days
FROM r
GROUP BY bm_key
HAVING MAX(n) >= 100;

DROP TABLE IF EXISTS line_lead_flag;
CREATE TABLE line_lead_flag AS
SELECT l.*, b.bm_key, b.median_days, b.p75_days,
       CASE WHEN l.lead_days > b.median_days THEN 1 ELSE 0 END AS is_late,
       CASE WHEN l.lead_days > b.p75_days    THEN 1 ELSE 0 END AS is_severe,
       l.lead_days - b.median_days                              AS excess_days,
       CASE WHEN CAST(substr(l.po_date,6,2) AS INT) >= 4 THEN substr(l.po_date,1,4)
            ELSE CAST(CAST(substr(l.po_date,1,4) AS INT)-1 AS TEXT) END AS po_fy_start
FROM line_lead l
JOIN lead_benchmark b
  ON b.bm_key = CASE WHEN l.section IN (SELECT bm_key FROM lead_benchmark) THEN l.section ELSE 'ALL' END;
