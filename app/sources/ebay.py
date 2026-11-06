"""eBay Browse API. Needs a free eBay developer app (Client ID + Client Secret, Production keys)."""
import base64
import time

import httpx

from ..conditions import classify
from .base import Field, Listing, Source, SourceError

TOKEN_URL = "https://api.ebay.com/identity/v1/oauth2/token"
SEARCH_URL = "https://api.ebay.com/buy/browse/v1/item_summary/search"

# eBay condition IDs: 1000 New, 1500 New other / open box
CONDITION_FILTER = {"new": "1000", "new_open": "1000|1500"}

_token: dict = {"value": None, "expires": 0.0, "key": None}


def _get_token(client_id: str, secret: str) -> str:
    if _token["value"] and _token["key"] == client_id and time.time() < _token["expires"] - 60:
        return _token["value"]
    basic = base64.b64encode(f"{client_id}:{secret}".encode()).decode()
    try:
        r = httpx.post(TOKEN_URL, timeout=30,
                       headers={"Authorization": f"Basic {basic}",
                                "Content-Type": "application/x-www-form-urlencoded"},
                       data={"grant_type": "client_credentials",
                             "scope": "https://api.ebay.com/oauth/api_scope"})
        r.raise_for_status()
    except httpx.HTTPStatusError as e:
        raise SourceError(f"eBay rejected the keys ({e.response.status_code}). Check Settings.") from e
    except httpx.HTTPError as e:
        raise SourceError(f"eBay token request failed: {e}") from e
    data = r.json()
    _token.update(value=data["access_token"], expires=time.time() + data.get("expires_in", 7200), key=client_id)
    return _token["value"]


class Ebay(Source):
    key = "ebay"
    label = "eBay"
    setup_html = ('Free. Sign in at <a href="https://developer.ebay.com/my/keys" target="_blank" rel="noopener">'
                  'developer.ebay.com</a>, create an app, and copy the <b>Production</b> App ID and Cert ID.')
    fields = [Field("ebay_client_id", "Client ID (App ID)"),
              Field("ebay_client_secret", "Client Secret (Cert ID)", secret=True)]

    def search(self, query, item, settings):
        token = _get_token(settings["ebay_client_id"], settings["ebay_client_secret"])
        filters = []
        if item["max_price"]:
            filters += [f"price:[..{item['max_price']:.2f}]", "priceCurrency:USD"]
        if CONDITION_FILTER.get(item["condition_pref"]):
            filters.append(f"conditionIds:{{{CONDITION_FILTER[item['condition_pref']]}}}")
        params = {"q": query, "limit": "50", "sort": "price"}
        if filters:
            params["filter"] = ",".join(filters)
        try:
            r = httpx.get(SEARCH_URL, params=params, timeout=30,
                          headers={"Authorization": f"Bearer {token}",
                                   "X-EBAY-C-MARKETPLACE-ID": "EBAY_US"})
            r.raise_for_status()
        except httpx.HTTPError as e:
            raise SourceError(f"eBay search failed: {e}") from e

        out = []
        for it in r.json().get("itemSummaries") or []:
            price = it.get("price") or {}
            ship = None
            opts = it.get("shippingOptions") or []
            if opts and opts[0].get("shippingCost"):
                ship = float(opts[0]["shippingCost"].get("value") or 0)
            title = it.get("title") or ""
            cond = it.get("condition") or ""
            out.append(Listing(
                source=self.key,
                external_id=it["itemId"],
                title=title,
                url=it.get("itemWebUrl") or "",
                price=float(price["value"]) if price.get("value") else None,
                shipping=ship,
                currency=price.get("currency") or "USD",
                condition=cond,
                cond_class=classify(cond, title),
                seller=(it.get("seller") or {}).get("username", ""),
                image_url=(it.get("image") or {}).get("imageUrl") or "",
                ends_at=it.get("itemEndDate"),
            ))
        return out
