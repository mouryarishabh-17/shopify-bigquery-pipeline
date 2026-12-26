"""Thin Shopify Admin GraphQL client with token handling, throttling and pagination."""
import time
import logging

import requests

import config

log = logging.getLogger(__name__)
_token_cache: dict = {}


def _base() -> str:
    return f"https://{config.SHOP}.myshopify.com/admin"


def access_token() -> str:
    """Use a static token if given, else the client-credentials grant (Dev Dashboard apps, own store)."""
    if config.ACCESS_TOKEN:
        return config.ACCESS_TOKEN
    if _token_cache.get("exp", 0) > time.time() + 60:
        return _token_cache["token"]
    r = requests.post(
        f"{_base()}/oauth/access_token",
        data={
            "grant_type": "client_credentials",
            "client_id": config.CLIENT_ID,
            "client_secret": config.CLIENT_SECRET,
        },
        timeout=30,
    )
    r.raise_for_status()
    body = r.json()
    _token_cache["token"] = body["access_token"]
    _token_cache["exp"] = time.time() + int(body.get("expires_in", 86399))
    return _token_cache["token"]


def gql(query: str, variables: dict | None = None, retries: int = 8) -> dict:
    url = f"{_base()}/api/{config.API_VERSION}/graphql.json"
    for attempt in range(retries):
        r = requests.post(
            url,
            json={"query": query, "variables": variables or {}},
            headers={"X-Shopify-Access-Token": access_token(), "Content-Type": "application/json"},
            timeout=60,
        )
        if r.status_code in (429, 502, 503):
            time.sleep(2 ** min(attempt, 5))
            continue
        r.raise_for_status()
        body = r.json()
        errors = body.get("errors")
        if errors:
            if any((e.get("extensions") or {}).get("code") == "THROTTLED" for e in errors):
                time.sleep(2 + attempt * 2)
                continue
            raise RuntimeError(f"GraphQL errors: {errors}")
        # Respect the cost-based rate limit.
        cost = (body.get("extensions") or {}).get("cost", {})
        avail = cost.get("throttleStatus", {}).get("currentlyAvailable")
        if avail is not None and avail < 200:
            time.sleep(2)
        return body["data"]
    raise RuntimeError("Shopify request kept failing after retries")


def paginate(query: str, root: str, variables: dict | None = None):
    """Yield nodes from a connection query that uses $cursor and returns pageInfo."""
    cursor = None
    while True:
        data = gql(query, {**(variables or {}), "cursor": cursor})
        conn = data[root]
        for edge in conn["edges"]:
            yield edge["node"]
        if not conn["pageInfo"]["hasNextPage"]:
            break
        cursor = conn["pageInfo"]["endCursor"]
