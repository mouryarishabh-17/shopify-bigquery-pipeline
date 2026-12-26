"""Load one day's files into BigQuery so repeat records are UPDATED, not duplicated.

Design (works inside the BigQuery sandbox, which doesn't allow DML like MERGE/INSERT):
  1. Read the day's CSV, add _key (business key), _row_hash (content hash), _source_file, _loaded_at.
  2. Drop in-file duplicate keys (counted as skipped).
  3. Load into a staging table (load job, WRITE_TRUNCATE).
  4. Count new / updated / unchanged by comparing staging to target on _key + _row_hash.
  5. Rebuild the target with CREATE OR REPLACE TABLE ... AS SELECT
       untouched target rows + unchanged rows (kept as-is) + new/changed rows from staging.
  6. Append the counts to the load_log table and to evidence/logs/load_log.csv.
"""
import csv
import hashlib
import logging
from datetime import datetime, timezone

import pandas as pd
from google.cloud import bigquery

import config

log = logging.getLogger("load_bq")

# table -> (subfolder, file, key columns, columns ignored for change detection)
TABLES = {
    "orders":           ("api", "orders.csv", ["order_id"], ["_pulled_at"]),
    "order_line_items": ("api", "order_line_items.csv", ["line_item_id"], ["_pulled_at"]),
    "customers":        ("api", "customers.csv", ["customer_id"], ["_pulled_at"]),
    "products":         ("api", "products.csv", ["product_id"], ["_pulled_at"]),
    # Shopify's export fills order-level columns (incl. Id) only on an order's FIRST line-item row,
    # so the key uses the order Name (#1001), which is on every row.
    "export_orders":    ("export", "orders_export.csv", ["Name", "Lineitem name", "Lineitem sku"], []),
}


def client() -> bigquery.Client:
    return bigquery.Client(project=config.GCP_PROJECT, location=config.BQ_LOCATION)


def ensure_datasets(bq: bigquery.Client):
    for ds in (config.BQ_DATASET, config.BQ_MODEL_DATASET):
        d = bigquery.Dataset(f"{config.GCP_PROJECT}.{ds}")
        d.location = config.BQ_LOCATION
        bq.create_dataset(d, exists_ok=True)


def _clean_col(c: str) -> str:
    return "".join(ch if ch.isalnum() else "_" for ch in c.strip()).strip("_").lower()


def _prepare(path, keys, ignore) -> tuple[pd.DataFrame, int]:
    df = pd.read_csv(path, dtype=str, keep_default_na=False)
    hash_cols = [c for c in df.columns if c not in ignore]
    df["_key"] = df[keys].agg("|".join, axis=1)
    df["_row_hash"] = df[hash_cols].agg("\x1f".join, axis=1).map(lambda s: hashlib.md5(s.encode()).hexdigest())
    before = len(df)
    df = df.drop_duplicates("_key", keep="last")
    dupes = before - len(df)
    df.columns = [c if c.startswith("_") else _clean_col(c) for c in df.columns]
    df["_source_file"] = str(path.relative_to(config.ROOT)).replace("\\", "/")
    df["_loaded_at"] = datetime.now(timezone.utc).isoformat()
    df = df.replace({"": None})
    return df, dupes


def _exists(bq, table_id) -> bool:
    try:
        bq.get_table(table_id)
        return True
    except Exception:
        return False


def load_table(bq, name: str, date: str) -> dict | None:
    sub, fname, keys, ignore = TABLES[name]
    path = config.DATA_DIR / date / sub / fname
    if not path.exists():
        log.warning("missing %s, skipping", path)
        return None
    df, in_file_dupes = _prepare(path, keys, ignore)
    ds = f"{config.GCP_PROJECT}.{config.BQ_DATASET}"
    target, stg = f"{ds}.{name}", f"{ds}._stg_{name}"

    job_cfg = bigquery.LoadJobConfig(write_disposition="WRITE_TRUNCATE",
                                     schema=[bigquery.SchemaField(c, "STRING") for c in df.columns])
    bq.load_table_from_dataframe(df, stg, job_config=job_cfg).result()

    if not _exists(bq, target):
        bq.query(f"CREATE TABLE `{target}` AS SELECT * FROM `{stg}`").result()
        new, updated, unchanged = len(df), 0, 0
    else:
        r = list(bq.query(f"""
            SELECT
              COUNTIF(t._key IS NULL) AS new_rows,
              COUNTIF(t._key IS NOT NULL AND t._row_hash != s._row_hash) AS updated_rows,
              COUNTIF(t._row_hash = s._row_hash) AS unchanged_rows
            FROM `{stg}` s LEFT JOIN `{target}` t USING (_key)""").result())[0]
        new, updated, unchanged = r.new_rows, r.updated_rows, r.unchanged_rows
        # Column list from staging; tolerate new columns appearing in the source.
        cols = [f.name for f in bq.get_table(stg).schema]
        tcols = {f.name for f in bq.get_table(target).schema}
        t_select = ", ".join(f"t.`{c}`" if c in tcols else f"CAST(NULL AS STRING) AS `{c}`" for c in cols)
        s_select = ", ".join(f"s.`{c}`" for c in cols)
        bq.query(f"""
            CREATE OR REPLACE TABLE `{target}` AS
            SELECT {t_select} FROM `{target}` t                                  -- not in today's file
              WHERE t._key NOT IN (SELECT _key FROM `{stg}`)
            UNION ALL
            SELECT {t_select} FROM `{target}` t JOIN `{stg}` s USING (_key)      -- unchanged: keep original row
              WHERE t._row_hash = s._row_hash
            UNION ALL
            SELECT {s_select} FROM `{stg}` s LEFT JOIN `{target}` t USING (_key) -- new or changed
              WHERE t._key IS NULL OR t._row_hash != s._row_hash""").result()

    total = list(bq.query(f"SELECT COUNT(*) n, COUNT(DISTINCT _key) k FROM `{target}`").result())[0]
    rec = {
        "run_date": date, "run_ts_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "table_name": name, "source_file": df["_source_file"].iloc[0] if len(df) else str(path),
        "rows_in_file": len(df) + in_file_dupes, "new_rows": new, "updated_rows": updated,
        "skipped_unchanged": unchanged, "skipped_in_file_dupes": in_file_dupes,
        "target_rows_after": total.n, "target_distinct_keys": total.k, "duplicate_keys": total.n - total.k,
    }
    log.info("%s: %s", name, rec)
    return rec


def write_log(bq, records: list[dict]):
    if not records:
        return
    df = pd.DataFrame(records)
    bq.load_table_from_dataframe(
        df, f"{config.GCP_PROJECT}.{config.BQ_DATASET}.load_log",
        job_config=bigquery.LoadJobConfig(write_disposition="WRITE_APPEND")).result()
    config.LOG_DIR.mkdir(parents=True, exist_ok=True)
    f = config.LOG_DIR / "load_log.csv"
    new_file = not f.exists()
    with f.open("a", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(records[0].keys()))
        if new_file:
            w.writeheader()
        w.writerows(records)


def load_day(date: str | None = None) -> list[dict]:
    date = date or config.run_date()
    bq = client()
    ensure_datasets(bq)
    records = [r for r in (load_table(bq, t, date) for t in TABLES) if r]
    write_log(bq, records)
    return records


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    load_day()
