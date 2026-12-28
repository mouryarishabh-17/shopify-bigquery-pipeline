# Shopify → BigQuery → Dashboard pipeline

A personal end-to-end data engineering project: an e-commerce store's data flows from the Shopify API and admin into BigQuery, gets modelled with SQL, and feeds a live dashboard. It runs automatically every day.

A free Shopify dev store (**Daily Thread Co**, a demo apparel and lifestyle brand priced in INR) is filled with test data and gets a few new orders every day. A daily Python job:

1. **Simulates store activity**: 3–6 new orders, 1 new customer, and tag edits on 2 existing orders (so there are real *updates*, not just inserts).
2. **Pulls from the Shopify Admin GraphQL API**: orders, line items, customers and products → `data/raw/<date>/api/*.csv`.
3. **Downloads without the API**: Playwright opens the Shopify admin and clicks **Orders → Export → CSV** → `data/raw/<date>/export/orders_export.csv`.
4. **Loads into BigQuery (sandbox)** so repeat records are **updated, not duplicated**, and logs new / updated / skipped rows.
5. **Rebuilds the SQL models** (staging → star schema → marts).
6. **Runs data-quality checks** (row counts, duplicate keys, orphan line items).

```
Shopify dev store ──► api_pull.py (GraphQL) ──┐
        │                                     ├──► data/raw/YYYY-MM-DD/ ──► load_bq.py ──► shopify_raw.*  ──► sql/ models ──► shopify_model.* ──► Looker Studio
        └──► export_playwright.py (admin CSV)─┘                              (idempotent upsert + load_log)
```

## Repo layout

| Path | What it is |
|---|---|
| `src/seed.py` | One-time seed: 20 products, 30 customers, 100 orders spread over ~55 days (re-runnable; tops up to targets) |
| `src/add_daily_orders.py` | Daily activity: new orders and customers, plus edits to existing orders |
| `src/api_pull.py` | Admin GraphQL API pull with pagination and cost-based throttling → CSV + raw JSON |
| `src/export_playwright.py` | Non-API daily download: Shopify admin orders export via Playwright (saved login session) |
| `src/load_bq.py` | Idempotent BigQuery loader + `load_log` |
| `src/run_daily.py` | Orchestrates all steps; one log file per day |
| `sql/01_staging.sql` | Typed staging views over the all-STRING raw tables |
| `sql/02_model.sql` | `fct_orders`, `fct_order_lines`, `dim_customers`, `dim_products` |
| `sql/03_marts.sql` | `mart_daily_sales`, `mart_top_products`, `mart_kpis` (what the dashboard reads) |
| `sql/04_checks.sql` | Data-quality checks |
| `evidence/raw/<date>/` | The dated raw files from each daily run |
| `evidence/logs/` | `run_<date>.log` per day + cumulative `load_log.csv` |
| `evidence/checks/` | `checks_<date>.csv`: row counts and duplicate-key checks after each load |

## How "updated, not duplicated" works

The BigQuery **sandbox does not allow DML**. I tested `MERGE`, and BigQuery returned *"DML queries are not allowed in the free tier"*. So the loader does an upsert using only load jobs and DDL:

1. Each row gets a business key `_key` (e.g. `order_id`; for the export file `Name + Lineitem name + Lineitem sku`, because the export fills `Id` only on each order's first row) and a `_row_hash` of its content. Volatile columns such as `_pulled_at` are excluded.
2. Duplicate keys inside the day's file are dropped and counted as `skipped_in_file_dupes`.
3. The file goes into a staging table (load job, `WRITE_TRUNCATE`).
4. Counts are computed against the target: **new** (key not in target), **updated** (key exists, hash changed), **skipped_unchanged** (key exists, same hash).
5. The target is rebuilt with `CREATE OR REPLACE TABLE … AS SELECT` from three parts: target rows not in today's file + unchanged rows (kept as they were) + new/changed rows from staging.
6. One row per table per run is appended to `shopify_raw.load_log` and `evidence/logs/load_log.csv`, including `duplicate_keys` after the load (always 0).

Re-running the same day is safe: the second run reports 0 new / 0 updated.

## Data model

- `fct_orders`: one row per non-cancelled order. `customer_order_seq` and `customer_type` (**New** = the customer's first order, **Returning** = any later order).
- `fct_order_lines`: one row per line item, joined to product attributes.
- `dim_customers`: lifetime orders and revenue, first/last order date, `is_repeat_customer`.
- `mart_kpis`: total revenue, orders, **AOV** = revenue / orders, **repeat-purchase rate** = customers with ≥2 orders / customers with ≥1 order.

## Dashboard

**Live dashboard (Looker Studio / Data Studio):** https://datastudio.google.com/reporting/f6227eb2-3649-4c7d-b6f4-0b7017f33617

Built on one BigQuery view, `shopify_model.dash_order_lines` (line-item grain), so a single date-range control filters every chart:

| Tile / chart | Definition |
|---|---|
| Revenue | `SUM(line_total)` |
| Orders | `COUNT_DISTINCT(order_id)` |
| AOV | Revenue / Orders |
| Repeat purchase rate | `COUNT_DISTINCT(repeat_customer_id) / COUNT_DISTINCT(customer_id)`: share of buying customers with ≥2 orders |
| Revenue over time | daily revenue by order date |
| Top 10 products | revenue by product |
| New vs returning | share of orders from a customer's first order (New) vs later orders (Returning), plus orders per ISO week split the same way |

A PDF export is in `dashboard/`. Build notes (approach, challenges, AI tools, time) are in [NOTES.md](NOTES.md). Data freshness is set to 1 hour, so the daily load shows up the same day.

## Running it

```bash
pip install -r requirements.txt
playwright install chrome          # if Chrome isn't installed
cp .env.example .env               # fill in Shopify app + GCP project
python src/seed.py                 # once
python src/export_playwright.py --login   # once: log in to Shopify admin in the opened window
python src/run_daily.py            # daily (Windows Task Scheduler runs run_daily.bat, which also commits and pushes evidence/)
```

**Secrets:** `.env`, the service-account key (`secrets/`) and the browser session (`.browser_profile/`) are gitignored. Shopify auth uses the Dev Dashboard **client-credentials grant** (short-lived token), so no long-lived token is stored.

## Notes and limitations

- Seeded order dates are backdated over ~55 days so revenue-over-time has history. The pipeline *runs* themselves are real and on consecutive days (see `evidence/logs`).
- `read_orders` only exposes the last 60 days of orders without `read_all_orders`, which is why seeding stays inside 55 days.
- Dev stores throttle order creation (~5/min), so the seed backs off and retries.
- Customer data is fake (`@example.com` emails).
