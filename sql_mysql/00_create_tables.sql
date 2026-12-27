-- ============================================================
-- 00_create_tables.sql : MySQL 8.0+ database and the 5 cleaned base tables
-- Collation utf8mb4_0900_bin = case-sensitive and trailing-space-sensitive, which matches SQLite's text comparison.
-- (MariaDB: replace utf8mb4_0900_bin with utf8mb4_nopad_bin. The loader script does this for you.)
-- Amounts and quantities are DOUBLE to match SQLite's REAL, so KPI results agree with the Python outputs.
-- ============================================================
CREATE DATABASE IF NOT EXISTS vendor_analytics CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_bin;
USE vendor_analytics;

DROP TABLE IF EXISTS vendor_master;
CREATE TABLE vendor_master (
  vendor_code  VARCHAR(20),
  vendor_name  VARCHAR(255),
  vendor_id    VARCHAR(50),
  alias        VARCHAR(255),
  city         VARCHAR(100),
  class_name   VARCHAR(100),
  ledger_name  VARCHAR(150),
  extinct      VARCHAR(10),
  KEY ix_vm_name (vendor_name),
  KEY ix_vm_id (vendor_id)
);

DROP TABLE IF EXISTS item_master;
CREATE TABLE item_master (
  sku              VARCHAR(64),
  division         VARCHAR(50),
  section          VARCHAR(100),
  department       VARCHAR(100),
  article_name     VARCHAR(255),
  item_name        VARCHAR(500),
  standard_rate    DOUBLE,
  rsp              DOUBLE,
  mrp              DOUBLE,
  material_type    VARCHAR(100),
  item_vendor_name VARCHAR(255),
  item_vendor_code VARCHAR(50),
  extinct          VARCHAR(10),
  created_on       DATE,
  KEY ix_im_sku (sku),
  KEY ix_im_vcode (item_vendor_code)
);

DROP TABLE IF EXISTS po_lines;
CREATE TABLE po_lines (
  po_line_id      INT PRIMARY KEY,
  po_no           VARCHAR(40),
  po_date         DATE,
  vendor_name     VARCHAR(255),
  vendor_location VARCHAR(100),
  source_site     VARCHAR(100),
  division        VARCHAR(50),
  article_name    VARCHAR(255),
  section         VARCHAR(100),
  department      VARCHAR(100),
  sku             VARCHAR(64),
  item_name       VARCHAR(500),
  standard_rate   DOUBLE,
  po_qty          DOUBLE,
  received_qty    DOUBLE,
  cancelled_qty   DOUBLE,
  pending_qty     DOUBLE,
  pending_amount  DOUBLE,
  unit_rate       DOUBLE,
  gross_amount    DOUBLE,
  net_amount      DOUBLE,
  remarks         TEXT,
  status          VARCHAR(100),
  KEY ix_po_posku (po_no, sku),
  KEY ix_po_sku (sku),
  KEY ix_po_vendor (vendor_name),
  KEY ix_po_div (division)
);

DROP TABLE IF EXISTS grc_lines;
CREATE TABLE grc_lines (
  grc_line_id   INT PRIMARY KEY,
  grc_no        VARCHAR(40),
  grc_date      DATE,
  document_date DATE,
  po_no         VARCHAR(40),
  po_date       DATE,
  vendor_name   VARCHAR(255),
  source_site   VARCHAR(100),
  division      VARCHAR(50),
  section       VARCHAR(100),
  department    VARCHAR(100),
  sku           VARCHAR(64),
  product_size  VARCHAR(255),
  po_rate       DOUBLE,
  qty           DOUBLE,
  received_rate DOUBLE,
  gross_total   DOUBLE,
  net_total     DOUBLE,
  status        VARCHAR(100),
  KEY ix_grc_posku (po_no, sku),
  KEY ix_grc_vendor (vendor_name),
  KEY ix_grc_div (division)
);

DROP TABLE IF EXISTS sales;
CREATE TABLE sales (
  sale_date    DATE,
  sku          VARCHAR(64),
  category     VARCHAR(100),
  sub_category VARCHAR(100),
  collection   VARCHAR(255),
  platform     VARCHAR(50),
  sale_type    VARCHAR(50),
  txn_type     VARCHAR(20),
  net_qty      DOUBLE,
  net_amount   DOUBLE,
  fy           VARCHAR(10),
  `month`      VARCHAR(7),
  KEY ix_sales_sku (sku),
  KEY ix_sales_fy_sku (fy, sku),
  KEY ix_sales_month (`month`)
);
