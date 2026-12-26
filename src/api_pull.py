"""Pull orders, line items, customers and products from the Shopify Admin GraphQL API.

Writes data/raw/<YYYY-MM-DD>/api/{orders,order_line_items,customers,products}.csv
plus the untouched JSON responses (*.json) for traceability.
Full snapshot each day (store is small); de-duplication happens in the BigQuery load.
"""
import json
import logging
from datetime import datetime, timezone

import pandas as pd

import config
import shopify_client as sc

log = logging.getLogger("api_pull")

M = "{ shopMoney { amount } }"

ORDERS_Q = f"""query($cursor: String) {{ orders(first: 50, after: $cursor, sortKey: CREATED_AT) {{
  edges {{ node {{
    id name createdAt processedAt updatedAt cancelledAt tags sourceName currencyCode
    displayFinancialStatus displayFulfillmentStatus
    customer {{ id }}
    subtotalPriceSet {M} totalDiscountsSet {M} totalTaxSet {M} totalPriceSet {M}
    lineItems(first: 50) {{ nodes {{
      id name sku quantity product {{ id }} variant {{ id }}
      originalUnitPriceSet {M} discountedTotalSet {M}
    }} }}
  }} }}
  pageInfo {{ hasNextPage endCursor }} }} }}"""

CUSTOMERS_Q = """query($cursor: String) { customers(first: 100, after: $cursor) {
  edges { node {
    id firstName lastName createdAt updatedAt numberOfOrders tags
    defaultEmailAddress { emailAddress }
    amountSpent { amount currencyCode }
    defaultAddress { city province country }
  } }
  pageInfo { hasNextPage endCursor } } }"""

PRODUCTS_Q = """query($cursor: String) { products(first: 100, after: $cursor) {
  edges { node {
    id title productType vendor status createdAt updatedAt
    variants(first: 1) { nodes { id sku price } }
  } }
  pageInfo { hasNextPage endCursor } } }"""


def _gid(g: str | None) -> str | None:
    return g.rsplit("/", 1)[-1] if g else None


def _amt(s: dict | None) -> float | None:
    return float(s["shopMoney"]["amount"]) if s else None


def pull(date: str | None = None) -> dict:
    out = config.day_dir("api", date)
    pulled_at = datetime.now(timezone.utc).isoformat()

    orders_raw = list(sc.paginate(ORDERS_Q, "orders"))
    customers_raw = list(sc.paginate(CUSTOMERS_Q, "customers"))
    products_raw = list(sc.paginate(PRODUCTS_Q, "products"))
    for name, raw in [("orders", orders_raw), ("customers", customers_raw), ("products", products_raw)]:
        (out / f"{name}.json").write_text(json.dumps(raw, indent=1), encoding="utf-8")

    orders, lines = [], []
    for o in orders_raw:
        orders.append({
            "order_id": _gid(o["id"]), "order_name": o["name"],
            "created_at": o["createdAt"], "processed_at": o["processedAt"], "updated_at": o["updatedAt"],
            "cancelled_at": o["cancelledAt"], "customer_id": _gid((o["customer"] or {}).get("id")),
            "financial_status": o["displayFinancialStatus"], "fulfillment_status": o["displayFulfillmentStatus"],
            "currency": o["currencyCode"], "source_name": o["sourceName"],
            "subtotal_price": _amt(o["subtotalPriceSet"]), "total_discounts": _amt(o["totalDiscountsSet"]),
            "total_tax": _amt(o["totalTaxSet"]), "total_price": _amt(o["totalPriceSet"]),
            "line_item_count": len(o["lineItems"]["nodes"]), "tags": ",".join(o["tags"]),
            "_pulled_at": pulled_at,
        })
        for li in o["lineItems"]["nodes"]:
            lines.append({
                "line_item_id": _gid(li["id"]), "order_id": _gid(o["id"]),
                "product_id": _gid((li["product"] or {}).get("id")), "variant_id": _gid((li["variant"] or {}).get("id")),
                "title": li["name"], "sku": li["sku"], "quantity": li["quantity"],
                "unit_price": _amt(li["originalUnitPriceSet"]), "line_total": _amt(li["discountedTotalSet"]),
                "updated_at": o["updatedAt"], "_pulled_at": pulled_at,
            })

    customers = [{
        "customer_id": _gid(c["id"]), "first_name": c["firstName"], "last_name": c["lastName"],
        "email": (c["defaultEmailAddress"] or {}).get("emailAddress"),
        "created_at": c["createdAt"], "updated_at": c["updatedAt"],
        "number_of_orders": int(c["numberOfOrders"]), "amount_spent": float(c["amountSpent"]["amount"]),
        "city": (c["defaultAddress"] or {}).get("city"), "province": (c["defaultAddress"] or {}).get("province"),
        "country": (c["defaultAddress"] or {}).get("country"), "tags": ",".join(c["tags"]), "_pulled_at": pulled_at,
    } for c in customers_raw]

    products = [{
        "product_id": _gid(p["id"]), "title": p["title"], "product_type": p["productType"],
        "vendor": p["vendor"], "status": p["status"], "created_at": p["createdAt"], "updated_at": p["updatedAt"],
        "variant_id": _gid(p["variants"]["nodes"][0]["id"]) if p["variants"]["nodes"] else None,
        "sku": p["variants"]["nodes"][0]["sku"] if p["variants"]["nodes"] else None,
        "price": float(p["variants"]["nodes"][0]["price"]) if p["variants"]["nodes"] else None,
        "_pulled_at": pulled_at,
    } for p in products_raw]

    counts = {}
    for name, rows in [("orders", orders), ("order_line_items", lines), ("customers", customers), ("products", products)]:
        pd.DataFrame(rows).to_csv(out / f"{name}.csv", index=False)
        counts[name] = len(rows)
    log.info("api pull -> %s %s", out, counts)
    return counts


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    pull()
