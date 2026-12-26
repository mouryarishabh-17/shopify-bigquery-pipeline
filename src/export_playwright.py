"""Daily download WITHOUT the API: Shopify admin "Export orders" CSV via Playwright.

First time:  python src/export_playwright.py --login
  -> opens a real Chrome window with a dedicated profile; log in to the Shopify admin by hand once.
     The session is kept in .browser_profile/ (gitignored), so later runs need no password.
Daily:       python src/export_playwright.py
  -> saves data/raw/<YYYY-MM-DD>/export/orders_export.csv
"""
import sys
import logging

from playwright.sync_api import sync_playwright, TimeoutError as PWTimeout

import config

log = logging.getLogger("export")


def _ctx(p, headless: bool):
    return p.chromium.launch_persistent_context(
        str(config.BROWSER_PROFILE), channel="chrome", headless=headless,
        accept_downloads=True, viewport={"width": 1400, "height": 900},
        ignore_default_args=["--enable-automation"],
        args=["--disable-blink-features=AutomationControlled"],
    )


def login():
    with sync_playwright() as p:
        ctx = _ctx(p, headless=False)
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        page.goto(f"https://admin.shopify.com/store/{config.SHOP}/orders")
        log.info("Log in in the opened window. Waiting up to 15 minutes for the store admin...")
        page.wait_for_url(f"**/store/{config.SHOP}/**", timeout=900_000)
        page.wait_for_timeout(5000)  # let cookies settle before closing
        log.info("Logged in; session saved.")
        ctx.close()


def export(date: str | None = None, headless: bool = False):
    out = config.day_dir("export", date) / "orders_export.csv"
    with sync_playwright() as p:
        ctx = _ctx(p, headless=headless)
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        page.goto(f"https://admin.shopify.com/store/{config.SHOP}/orders", wait_until="domcontentloaded")
        if "accounts.shopify.com" in page.url:
            raise SystemExit("Shopify session expired: run `python src/export_playwright.py --login` once.")
        # The admin UI lives inside an iframe for some layouts; search both.
        page.get_by_role("button", name="Export").first.click(timeout=60_000)
        dialog = page.get_by_role("dialog")
        dialog.wait_for(timeout=30_000)
        # "All orders" makes Shopify EMAIL the file once a store has >50 orders, so we export the
        # current page: the 50 most recent orders (list is sorted by date, newest first). That window
        # always contains the day's new orders and recent edits; the API pull covers full history.
        dialog.get_by_label("Current page").first.check()
        plain = dialog.get_by_label("Plain CSV file")
        if plain.count():
            plain.first.check()
        try:
            with page.expect_download(timeout=90_000) as dl:
                dialog.get_by_role("button", name="Export orders").click()
            dl.value.save_as(out)
        except PWTimeout:
            raise SystemExit("No direct download (Shopify may have emailed the export instead).")
        ctx.close()
    log.info("export saved -> %s", out)
    return out


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    login() if "--login" in sys.argv else export()
