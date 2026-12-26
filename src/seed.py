"""One-time seed of the dev store: 20 products, 30 customers, 100 orders (spread over ~75 days).

Run:  python src/seed.py
Safe to re-run: it tops up to the targets instead of duplicating.
"""
import time
import random
import logging
from datetime import datetime, timedelta, timezone

from faker import Faker

import shopify_client as sc

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("seed")
fake = Faker("en_IN")
random.seed(42)
Faker.seed(42)

TARGET_PRODUCTS, TARGET_CUSTOMERS, TARGET_ORDERS = 20, 30, 100

CATALOG = [
    ("Classic Cotton Tee", "Apparel", 699), ("Oversized Hoodie", "Apparel", 1899),
    ("Slim Fit Chinos", "Apparel", 1499), ("Denim Jacket", "Apparel", 2999),
    ("Linen Shirt", "Apparel", 1299), ("Running Shoes", "Footwear", 3499),
    ("Canvas Sneakers", "Footwear", 1999), ("Leather Sandals", "Footwear", 1599),
    ("Steel Water Bottle", "Accessories", 549), ("Laptop Backpack", "Accessories", 2299),
    ("Canvas Tote Bag", "Accessories", 449), ("Analog Watch", "Accessories", 3999),
    ("Sunglasses", "Accessories", 1199), ("Baseball Cap", "Accessories", 399),
    ("Ceramic Coffee Mug", "Home", 349), ("Scented Candle", "Home", 499),
    ("Cotton Bedsheet Set", "Home", 1799), ("Desk Organizer", "Home", 649),
    ("Yoga Mat", "Fitness", 999), ("Resistance Bands Set", "Fitness", 799),
]

PRODUCT_SET = """
mutation($input: ProductSetInput!) {
  productSet(synchronous: true, input: $input) {
    product { id title variants(first: 1) { nodes { id price } } }
    userErrors { field message }
  }
}"""

CUSTOMER_CREATE = """
mutation($input: CustomerInput!) {
  customerCreate(input: $input) { customer { id email } userErrors { field message } }
}"""

ORDER_CREATE = """
mutation($order: OrderCreateOrderInput!, $options: OrderCreateOptionsInput) {
  orderCreate(order: $order, options: $options) {
    order { id name processedAt totalPriceSet { shopMoney { amount } } }
    userErrors { field message }
  }
}"""


def _check(payload: dict, key: str):
    errs = payload[key]["userErrors"]
    if errs:
        raise RuntimeError(f"{key}: {errs}")
    return payload[key]


def shop_currency() -> str:
    return sc.gql("{ shop { currencyCode } }")["shop"]["currencyCode"]


def existing_variants() -> list[dict]:
    q = """query($cursor: String) { products(first: 100, after: $cursor) {
      edges { node { id title variants(first: 1) { nodes { id price } } } }
      pageInfo { hasNextPage endCursor } } }"""
    out = []
    for p in sc.paginate(q, "products"):
        v = p["variants"]["nodes"][0]
        out.append({"product_id": p["id"], "title": p["title"], "variant_id": v["id"], "price": float(v["price"])})
    return out


def existing_customers() -> list[str]:
    q = """query($cursor: String) { customers(first: 100, after: $cursor) {
      edges { node { id } } pageInfo { hasNextPage endCursor } } }"""
    return [c["id"] for c in sc.paginate(q, "customers")]


def order_count() -> int:
    return sc.gql("{ ordersCount(limit: null) { count } }")["ordersCount"]["count"]


def seed_products() -> list[dict]:
    have = existing_variants()
    titles = {p["title"] for p in have}
    for i, (title, ptype, price) in enumerate(CATALOG):
        if len(have) >= TARGET_PRODUCTS:
            break
        if title in titles:
            continue
        res = _check(sc.gql(PRODUCT_SET, {"input": {
            "title": title, "productType": ptype, "vendor": "Daily Thread Co.", "status": "ACTIVE",
            "productOptions": [{"name": "Title", "values": [{"name": "Default Title"}]}],
            "variants": [{"optionValues": [{"optionName": "Title", "name": "Default Title"}],
                          "price": f"{price:.2f}", "sku": f"DT-{i + 1:03d}"}],
        }}), "productSet")
        p = res["product"]
        v = p["variants"]["nodes"][0]
        have.append({"product_id": p["id"], "title": p["title"], "variant_id": v["id"], "price": float(v["price"])})
        log.info("product %s", title)
    return have


def seed_customers() -> list[str]:
    have = existing_customers()
    while len(have) < TARGET_CUSTOMERS:
        first, last = fake.first_name(), fake.last_name()
        email = f"{first}.{last}.{random.randint(100, 999)}@example.com".lower()
        res = _check(sc.gql(CUSTOMER_CREATE, {"input": {
            "firstName": first, "lastName": last, "email": email,
            "addresses": [{"address1": fake.street_address(), "city": fake.city(),
                           "province": fake.state(), "country": "India", "zip": fake.postcode()}],
        }}), "customerCreate")
        have.append(res["customer"]["id"])
        log.info("customer %s", email)
    return have


def create_order(variants, customers, currency, processed_at: datetime) -> dict:
    # Weighted customer choice -> a realistic mix of one-time and repeat buyers.
    weights = [1 / (i + 1) ** 0.6 for i in range(len(customers))]
    cust = random.choices(customers, weights=weights, k=1)[0]
    items = random.sample(variants, k=random.choices([1, 2, 3], weights=[60, 30, 10])[0])
    line_items = [{"variantId": v["variant_id"], "quantity": random.choices([1, 2, 3], [70, 22, 8])[0]} for v in items]
    total = sum(v["price"] * li["quantity"] for v, li in zip(items, line_items))
    # Dev stores throttle order creation (~5/minute): back off and retry instead of failing.
    for attempt in range(10):
        payload = sc.gql(ORDER_CREATE, _order_vars(line_items, cust, processed_at, total, currency))
        errs = payload["orderCreate"]["userErrors"]
        if errs and any("Too many attempts" in e["message"] for e in errs):
            log.info("order creation throttled by Shopify; waiting 65s")
            time.sleep(65)
            continue
        return _check(payload, "orderCreate")["order"]
    raise RuntimeError("orderCreate still throttled after retries")


def _order_vars(line_items, cust, processed_at, total, currency) -> dict:
    return {
        "order": {
            "lineItems": line_items,
            "customer": {"toAssociate": {"id": cust}},
            "processedAt": processed_at.astimezone(timezone.utc).isoformat(),
            "financialStatus": "PAID",
            "transactions": [{"kind": "SALE", "status": "SUCCESS",
                              "amountSet": {"shopMoney": {"amount": f"{total:.2f}", "currencyCode": currency}}}],
            "tags": ["seed"],
        },
        "options": {"inventoryBehaviour": "BYPASS", "sendReceipt": False, "sendFulfillmentReceipt": False},
    }


def seed_orders(variants, customers):
    currency = shop_currency()
    n = order_count()
    now = datetime.now(timezone.utc)
    while n < TARGET_ORDERS:
        # Historical orders spread across the last 55 days (read_orders only exposes the last 60 days
        # without the extra read_all_orders scope).
        days_ago = random.randint(1, 55)
        ts = (now - timedelta(days=days_ago)).replace(hour=random.randint(4, 16), minute=random.randint(0, 59))
        o = create_order(variants, customers, currency, ts)
        n += 1
        log.info("order %s (%d/%d) %s", o["name"], n, TARGET_ORDERS, o["processedAt"])


if __name__ == "__main__":
    variants = seed_products()
    customers = seed_customers()
    seed_orders(variants, customers)
    log.info("done: %d products, %d customers, %d orders", len(variants), len(customers), order_count())
