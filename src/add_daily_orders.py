"""Daily activity simulator: a few new orders, plus small edits to existing records
(so the loader has genuine UPDATES to detect, not only inserts)."""
import random
import logging
from datetime import datetime, timezone

import shopify_client as sc
from seed import existing_variants, existing_customers, shop_currency, create_order, CUSTOMER_CREATE, _check, fake

log = logging.getLogger("daily_orders")

TAGS_ADD = """mutation($id: ID!, $tags: [String!]!) {
  tagsAdd(id: $id, tags: $tags) { node { id } userErrors { field message } } }"""


def recent_order_ids(n: int = 30) -> list[str]:
    q = "{ orders(first: %d, sortKey: PROCESSED_AT, reverse: true) { nodes { id } } }" % n
    return [o["id"] for o in sc.gql(q)["orders"]["nodes"]]


def run(new_orders: int | None = None, updates: int = 2, new_customers: int = 1) -> dict:
    random.seed()  # real randomness for daily runs
    variants, customers, currency = existing_variants(), existing_customers(), shop_currency()
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")

    for _ in range(new_customers):
        first, last = fake.first_name(), fake.last_name()
        res = _check(sc.gql(CUSTOMER_CREATE, {"input": {
            "firstName": first, "lastName": last,
            "email": f"{first}.{last}.{random.randint(1000, 9999)}@example.com".lower()}}), "customerCreate")
        customers.append(res["customer"]["id"])

    n = new_orders if new_orders is not None else random.randint(3, 6)
    created = [create_order(variants, customers, currency, datetime.now(timezone.utc))["name"] for _ in range(n)]

    touched = random.sample(recent_order_ids(), k=updates)
    for oid in touched:
        _check(sc.gql(TAGS_ADD, {"id": oid, "tags": [f"reviewed-{today}"]}), "tagsAdd")

    summary = {"new_orders": created, "new_customers": new_customers, "updated_orders": len(touched)}
    log.info("daily activity: %s", summary)
    return summary


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    run()
