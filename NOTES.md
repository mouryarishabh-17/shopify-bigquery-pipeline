# Build notes: Shopify → BigQuery → Dashboard

**Rishabh Mourya** · personal project · Dec 2026

## Approach

I built a small, free, end-to-end pipeline around a Shopify dev store called **Daily Thread Co** (a demo apparel brand priced in INR).

1. **Store and data.** `seed.py` creates 20 products, 30 customers and 100 orders through the Admin GraphQL API. Every day, `add_daily_orders.py` adds 3–6 orders and a new customer, and edits tags on 2 older orders so that some records actually change.
2. **API pull.** `api_pull.py` pulls orders, line items, customers and products using cursor pagination and cost-based throttling, and saves them to `data/raw/<date>/api/`.
3. **Download without the API.** `export_playwright.py` drives a real Chrome window through **Orders → Export → CSV** in the Shopify admin. It reuses a saved login, so no password is stored, and saves the file to `data/raw/<date>/export/`.
4. **Load without duplicates.** `load_bq.py` gives each row a business key and a content hash, then compares it with the target table. Each row is counted as new, updated or unchanged, and the target is rebuilt from those three parts. Every run appends one row per table to `load_log` (BigQuery and CSV).
5. **Model and dashboard.** The SQL runs in three layers: staging views, then `fct_orders`, `fct_order_lines`, `dim_customers` and `dim_products`, then marts. A single wide view feeds a Looker Studio dashboard showing revenue over time, AOV, top products, new vs returning customers, and repeat-purchase rate.
6. **Scheduling and evidence.** Windows Task Scheduler runs `run_daily.bat` every day and catches up if the PC was off. The job writes a log per day and a duplicate/orphan check file per day. It ran on **26, 27 and 28 Dec 2026** with 0 duplicate keys each day; see `evidence/`.

| Day | New orders | Updated orders | Unchanged | Duplicate keys |
|---|---|---|---|---|
| 26 Dec (first load) | 106 | 0 | 0 | 0 |
| 27 Dec | 5 | 1 | 105 | 0 |
| 28 Dec | 6 | 2 | 109 | 0 |

Re-running a day that has already loaded gives 0 new and 0 updated rows.

## Where I got stuck

- **The BigQuery sandbox blocks `MERGE`** (*"DML queries are not allowed in the free tier"*). Instead of `MERGE`, the upsert uses a staging load, hash comparison and `CREATE OR REPLACE TABLE`, which is allowed. This makes every load a full rebuild of the target table. That is fine at this size, but at scale I would use `MERGE` with partitioning.
- **Shopify dev-store limits.**
  - The dev store allows only about 5 order creations per minute, so the scripts back off and retry.
  - Without `read_all_orders`, the API only returns the last 60 days of orders, so I backdated seed orders within 55 days.
  - I had to configure protected-customer-data access before customer fields would come back.
- **The admin export.**
  - With more than 50 orders, "All orders" gets emailed instead of downloaded, so the script exports the current page (the latest 50 orders).
  - The export puts order-level fields such as `Id` only on the first line-item row of each order, so the key uses `Name + Lineitem name + SKU`.
- **Setup.**
  - My old Shopify trial store used up the dev-store limit, so I created a free Partner organization.
  - The Looker Studio Linking API wouldn't accept my data source, so I built the report by hand in the UI.

## AI tools used

**Claude (Claude Code, with its Chrome extension)** was my main tool, and it wrote most of the code and SQL. I set the direction, made the decisions, handled every login, passkey and approval myself, and reviewed and ran each step. It also did browser setup steps under my supervision. Commits carry a Claude co-author line. I can walk through and explain any part of the code.

## Time spent

About **12 hours** over 26–28 Dec, covering setup, build, debugging, the dashboard and this write-up. The scheduled runs were unattended.
