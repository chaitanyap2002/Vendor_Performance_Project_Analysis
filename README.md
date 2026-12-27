# Vendor performance and sales growth analysis

An end-to-end analyst project for a retail apparel business: which vendors drive (or hold back) sales growth, and which to **grow, fix, renegotiate or exit**. Built from real ERP exports (purchase orders, goods receipts, item and vendor masters, 992,777 sales transactions, Jul 2023 to Nov 2026).

## About the data

The raw ERP files and the database are not included. Vendor names and codes, SKUs, PO and receipt numbers, store names and collection names have been replaced with neutral labels (for example `Vendor 0528`, `SKU-000123`). All amounts, quantities, dates and ratios are unchanged, and every result was checked to be identical to the run on the original data. To rerun the pipeline you need your own exports in the format described in `python/00_prepare_inputs.py`.

## How it is built

![Project layers](docs/project_layers.png)

Using MySQL instead of SQLite? See `sql_mysql/README.md`.

## Key insights

**Sales.** Net sales were Rs 271.9 cr from July 2023 to November 2026. FY25-26 grew only 0.1% on FY24-25, and April to November FY26-27 is up 2.6% on the same months a year earlier. About 17% of gross sales value comes back as returns, and sales peak every August to October.

**Dependence.**
- Seven vendors make up 80% of attributed sales.
- The top 5 vendors supply 66% of purchases, and the five-vendor related group supplies 45%.
- 91% of purchased SKUs have a single vendor, so a delay has no fallback.
- 19% of net sales sit on SKUs with no usable vendor in the data.

**Segments (38 vendors scored).**
- **Fix (5 vendors):** large, below the median score, 74% of scored sales. Weakest on returns, cost and short supply; lateness is near the platform average.
- **Review / Exit (14):** small, below the median, about 61% of lines late.
- **Strategic (2):** large and above the median.
- **Grow (17):** small and above the median; candidates as second sources.

**Money at stake.**
- An estimated Rs 9.7 cr (3.6% of net sales) is lost to restock gaps, and Rs 7.7 cr of it is on the Fix vendors' SKUs.
- About Rs 4.6 cr of returns is above what the product mix would predict.
- 29% of receipt lines were booked at a different rate from the PO.

**What the data can and cannot say.**
- Late receipts end 63% of restock gaps, against 47% of restock orders overall, but they do not make gaps longer. The Rs 6.1 cr tied to late receipts is therefore an upper bound.
- No vendor metric reliably predicts a vendor's growth. With only 20 to 25 vendors this means no evidence of a link, not proof of none.
- Lateness is measured against a median lead time, quality is a returns proxy, and lost sales is a model, not measured stock-outs.

## Tech stack

| Layer | Tools |
| --- | --- |
| Cleaning and loading | Python (pandas), SQLite |
| KPI tables | SQL with window functions and CTEs; MySQL 8 port in `sql_mysql/` |
| Analysis | Python: percentile-rank scoring with adjustable weights, K-means, weight-sensitivity tests, Spearman correlation, OLS regression, Mann-Whitney test |
| Reporting | Jupyter notebook, BI-ready CSVs for Power BI and Tableau, this README |

## What this project shows

- A reproducible pipeline from raw exports to results, with every cleaning step logged.
- SQL for the KPI layer and Python for scoring and statistics, with results checked against each other.
- Scoring weights that are tested, not assumed: rankings stay stable across alternative weights.
- Honest reporting of what the data cannot prove.

## Headline findings
- **Sales are flat.** Net sales Rs 271.9 cr over the period; FY25-26 is +0.1% on FY24-25, and Apr-Nov FY26-27 is +2.6% on the same months a year earlier. About 17% of gross sales value is returned.
- **Five high-volume vendors need fixing.** They carry 74% of scored vendor sales but score below the median overall. They are weakest on returns and cost, and below the median on delivery.
- **Restock gaps cost an estimated Rs 9.7 cr (3.6% of net sales).** Rs 7.7 cr of it sits on the Fix vendors' SKUs. Late receipts end 63% of these gaps versus 47% of restock orders overall.
- **Concentration risk.** The top 5 vendors are 66% of purchases; the five related "Related Group" vendors are 45% of purchases and 36% of attributed sales; 91% of purchased SKUs have a single vendor.
- **Honest limit:** across the 20 to 25 vendors with enough history, no delivery or quality metric shows a statistically reliable link to vendor-level sales growth. Lateness lengthening the gaps is also not supported, so the lost-sales link to lateness is an upper bound.

## Method in brief
| Step | What | Tool |
|---|---|---|
| 0 | Convert raw Excel exports | Python (`00_prepare_inputs.py`) |
| 1 | Clean (grand-total rows, header rows, duplicates), load SQLite, log every action | Python + SQLite (`01_build_db.py`) |
| 2 | Vendor dimension, SKU-to-vendor map, lead-time lines, benchmarks, KPI tables, QA reconciliation | SQL (`sql/02_staging.sql`, `sql/03_vendor_kpis.sql`) |
| 3 | Estimate sales lost to restock gaps (no inventory data exists) | Python (`03_restock_gaps.py`) |
| 4 | Composite score, weight sensitivity, segmentation, concentration, growth tests | pandas, SciPy, statsmodels, scikit-learn (`04_scorecard.py`) |
| 5 | BI-ready tables and dashboard feed | Python (`05_exports.py`) |

**KPIs:** late rate and severely-late rate (lead time vs section median / P75), lead-time variability, short-ship rate, category-adjusted return index (quality proxy), GRN-vs-PO and PO-vs-standard price variance, revenue and growth by vendor, estimated lost sales, concentration (top-N, HHI, group share).
**Score:** Delivery 30%, Quality 25%, Fulfillment 15%, Cost 15%, Growth impact 15% (percentile ranks; a missing pillar is re-weighted). Ranking stability is tested with equal, delivery-heavy, leave-one-out and 2,000 random weightings.
**Segments:** revenue class A (vendors making the first 80% of attributed sales) crossed with composite score above or below the median: Strategic, Fix, Grow, Review / Exit.

## Reproduce
```bash
pip install pandas numpy scipy statsmodels scikit-learn openpyxl matplotlib nbformat nbclient ipykernel
python3 python/00_prepare_inputs.py /path/to/raw/exports   # Vendor_Master, PO_REPORT, GRC_REPORT, Item_Master, Sales_Data xlsx
for s in 01_build_db 02_run_sql 03_restock_gaps 04_scorecard 05_exports; do python3 python/$s.py; done
jupyter notebook notebook/vendor_performance_analysis.ipynb
```
The raw ERP data is private and is not in this repo. `bi_tables/` holds the aggregated outputs the notebook reads.

## Power BI / Tableau
Load these from `bi_tables/`: `vendor_scorecard.csv` (one row per scored vendor), `vendor_kpi_all_fg_vendors.csv` (all 253), `vendor_fy_sales.csv`, `vendor_month_sales.csv`, `monthly_sales.csv`, `fy_summary.csv`, `platform_fy.csv`, `revenue_pareto.csv`, `segment_summary.csv`, `restock_gaps_by_vendor_fy.csv`, `kpi_definitions.csv`. Join on `vendor_name`. Suggested pages: (1) sales and returns trend, (2) vendor scorecard with segment slicer, (3) concentration and risk, (4) lost-sales view. For Tableau Public use the CSVs; Power BI can also connect to the SQLite file through an ODBC driver.

## Data quality and assumptions (see `cleaning_log.csv`)
- PO and GRC exports end with a grand-total row (removed); GRC has a title row above the header; 24 exact duplicate GRC lines removed; 6 duplicate item barcodes resolved.
- PO value includes cancelled quantity (32.5% of ordered finished-goods quantity), so spend is measured from goods receipts.
- No promised delivery date, QC data or inventory exists. Lateness is relative to a median benchmark; quality is a returns proxy; stock-outs are inferred from sales gaps.
- 19% of net sales are on SKUs with no usable vendor in the item master or PO history and are not attributed to any vendor.
- Only 38 of 253 finished-goods vendors have enough history to score (at least 30 received PO lines and Rs 5 lakh of mapped sales); they cover 95% of purchases and 79% of sales.
