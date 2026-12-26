"""Central config. All secrets come from .env (never committed)."""
import os
from pathlib import Path
from datetime import datetime
from zoneinfo import ZoneInfo

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / ".env")

TZ = ZoneInfo(os.getenv("PIPELINE_TZ", "Asia/Kolkata"))

SHOP = os.getenv("SHOPIFY_SHOP", "")  # e.g. my-dev-store (without .myshopify.com)
API_VERSION = os.getenv("SHOPIFY_API_VERSION", "2026-10")
CLIENT_ID = os.getenv("SHOPIFY_CLIENT_ID", "")
CLIENT_SECRET = os.getenv("SHOPIFY_CLIENT_SECRET", "")
ACCESS_TOKEN = os.getenv("SHOPIFY_ACCESS_TOKEN", "")  # optional: skip client-credentials grant

GCP_PROJECT = os.getenv("GCP_PROJECT", "")
BQ_DATASET = os.getenv("BQ_DATASET", "shopify_raw")
BQ_MODEL_DATASET = os.getenv("BQ_MODEL_DATASET", "shopify_model")
BQ_LOCATION = os.getenv("BQ_LOCATION", "US")
GOOGLE_CREDS = os.getenv("GOOGLE_APPLICATION_CREDENTIALS", "")

DATA_DIR = ROOT / "data" / "raw"
EVIDENCE_DIR = ROOT / "evidence"
LOG_DIR = EVIDENCE_DIR / "logs"
BROWSER_PROFILE = ROOT / ".browser_profile"  # gitignored; holds the Shopify admin login session


def run_date() -> str:
    """Pipeline run date (IST). Can be overridden only for re-processing an existing folder."""
    return os.getenv("RUN_DATE") or datetime.now(TZ).strftime("%Y-%m-%d")


def day_dir(kind: str, date: str | None = None) -> Path:
    d = DATA_DIR / (date or run_date()) / kind
    d.mkdir(parents=True, exist_ok=True)
    return d
