"""Daily pipeline entry point (scheduled with Windows Task Scheduler via run_daily.bat).

Steps: simulate store activity -> API pull -> Playwright export -> BigQuery load -> models -> checks.
Each step is logged to evidence/logs/run_<date>.log; a failing step is recorded and the rest still run
where it makes sense (e.g. the API files still load if the browser export fails).
"""
import sys
import logging
import argparse

import pandas as pd

import config


def setup_logging(date: str):
    config.LOG_DIR.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
        handlers=[logging.FileHandler(config.LOG_DIR / f"run_{date}.log", encoding="utf-8"),
                  logging.StreamHandler(sys.stdout)])


def build_models(bq):
    for f in sorted((config.ROOT / "sql").glob("0[1-3]_*.sql")):
        sql = f.read_text(encoding="utf-8").format(
            project=config.GCP_PROJECT, raw=config.BQ_DATASET, model=config.BQ_MODEL_DATASET)
        for stmt in (s.strip() for s in sql.split(";")):
            if "CREATE" in stmt:
                bq.query(stmt).result()
        logging.getLogger("models").info("built %s", f.name)


def run_checks(bq, date: str) -> pd.DataFrame:
    from load_bq import TABLES, _exists
    ds = f"{config.GCP_PROJECT}.{config.BQ_DATASET}"
    parts = [f"SELECT '{t}' AS table_name, COUNT(*) AS row_count, COUNT(DISTINCT _key) AS distinct_keys, "
             f"COUNT(*) - COUNT(DISTINCT _key) AS duplicate_keys FROM `{ds}.{t}`"
             for t in TABLES if _exists(bq, f"{ds}.{t}")]
    parts.append(f"SELECT 'orphan_line_items', COUNT(*), NULL, NULL FROM `{ds}.order_line_items` l "
                 f"LEFT JOIN `{ds}.orders` o USING (order_id) WHERE o.order_id IS NULL")
    df = bq.query(" UNION ALL ".join(parts)).to_dataframe(create_bqstorage_client=False)
    df.insert(0, "run_date", date)
    out = config.EVIDENCE_DIR / "checks"
    out.mkdir(parents=True, exist_ok=True)
    df.to_csv(out / f"checks_{date}.csv", index=False)
    logging.getLogger("checks").info("\n%s", df.to_string(index=False))
    return df


def copy_raw_to_evidence(date: str):
    import shutil
    src = config.DATA_DIR / date
    dst = config.EVIDENCE_DIR / "raw" / date
    if src.exists():
        shutil.copytree(src, dst, dirs_exist_ok=True,
                        ignore=shutil.ignore_patterns("*.json"))  # CSVs are the evidence; JSON stays local


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--skip-activity", action="store_true", help="don't create new orders today")
    ap.add_argument("--skip-export", action="store_true")
    args = ap.parse_args()

    date = config.run_date()
    setup_logging(date)
    log = logging.getLogger("run_daily")
    log.info("=== pipeline run %s ===", date)
    failures = []

    def step(name, fn):
        try:
            return fn()
        except BaseException as e:  # noqa: BLE001 - log and keep going
            log.exception("step %s failed: %s", name, e)
            failures.append(name)

    import add_daily_orders, api_pull, export_playwright, load_bq
    if not args.skip_activity:
        step("activity", add_daily_orders.run)
    step("api_pull", lambda: api_pull.pull(date))
    if not args.skip_export:
        step("export", lambda: export_playwright.export(date))
    step("copy_evidence", lambda: copy_raw_to_evidence(date))
    step("load_bq", lambda: load_bq.load_day(date))
    bq = load_bq.client()
    step("models", lambda: build_models(bq))
    step("checks", lambda: run_checks(bq, date))

    log.info("=== finished %s; failed steps: %s ===", date, failures or "none")
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    main()
