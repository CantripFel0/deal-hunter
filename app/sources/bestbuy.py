"""Best Buy official Developer API (free key: https://developer.bestbuy.com).

Three kinds of listings, labeled clearly:
  * New, sold by Best Buy            -> Products API, condition "New"
  * Refurbished / Pre-owned by BBY   -> Products API, condition field
  * Open-Box (Excellent / Certified) -> Open Box API, sold by Best Buy stores
  * Marketplace (third-party seller) -> flagged when the Products API marks it; see _marketplace_seller()
"""
import re
import time

import httpx

from ..conditions import classify
from .base import Field, Listing, Source, SourceError

API = "https://api.bestbuy.com"
_last_call = [0.0]


def _get(url: str, params: dict) -> dict:
    # Best Buy allows ~5 calls/second; stay well under it
    wait = 0.35 - (time.time() - _last_call[0])
    if wait > 0:
        time.sleep(wait)
    _last_call[0] = time.time()
    try:
        r = httpx.get(url, params=params, timeout=30)
    except httpx.HTTPError as e:
        raise SourceError(f"Best Buy request failed: {e}") from e
    if r.status_code == 403:
        raise SourceError("Best Buy rejected the API key or the daily limit was hit (403). Check Settings.")
    if r.status_code >= 400:
        raise SourceError(f"Best Buy returned {r.status_code}: {r.text[:200]}")
    return r.json()


def _words(query: str) -> list[str]:
    # Best Buy's query syntax breaks on punctuation; keep plain words only
    return [w for w in re.findall(r"[A-Za-z0-9]+", query) if len(w) > 1 or w.isdigit()]


def _marketplace_seller(p: dict) -> str | None:
    """Returns the third-party seller name if this product is a Marketplace listing, else None.
    The public docs don't document a seller field yet, so check the likely ones defensively."""
    seller = p.get("seller")
    seller_name = seller.get("name") if isinstance(seller, dict) else seller
    if str(p.get("marketplace")).lower() == "true":
        return str(p.get("sellerName") or seller_name or "third-party seller")
    for k in ("sellerName", "soldBy", "marketplaceSellerName"):
        v = p.get(k)
        if v and "best buy" not in str(v).lower():
            return str(v)
    return None


class BestBuy(Source):
    key = "bestbuy"
    label = "Best Buy"
    default_on = False
    ship_note = "ship/pickup: see site"
    setup_html = ('Free. Sign up at <a href="https://developer.bestbuy.com" target="_blank" rel="noopener">'
                  'developer.bestbuy.com</a> and activate the key from the email they send.')
    fields = [Field("bestbuy_api_key", "API key", secret=True)]

    def search(self, query, item, settings):
        key = settings["bestbuy_api_key"]
        words = _words(query)
        if not words:
            return []   # e.g. a Japanese-only search term
        expr = "&".join(f"search={w}" for w in words)
        if item["max_price"]:
            expr += f"&salePrice<={item['max_price']:.2f}"
        data = _get(f"{API}/v1/products({expr})",
                    {"apiKey": key, "format": "json", "pageSize": "40", "sort": "salePrice.asc"})
        products = data.get("products") or []

        out = []
        for p in products:
            if p.get("onlineAvailability") is False and p.get("inStoreAvailability") is False:
                continue
            cond = p.get("condition") or "New"
            mseller = _marketplace_seller(p)
            out.append(Listing(
                source=self.key,
                external_id=str(p["sku"]),
                title=p.get("name") or "",
                url=p.get("url") or f"https://www.bestbuy.com/site/{p['sku']}.p",
                price=p.get("salePrice"),
                condition=cond,
                cond_class=classify(cond, "", default="new"),
                seller=f"Marketplace: {mseller}" if mseller else "Best Buy",
                image_url=p.get("image") or p.get("largeImage") or "",
            ))

        if item["condition_pref"] != "new":
            out += self._open_box([str(p["sku"]) for p in products][:100], key)
        return out

    def _open_box(self, skus: list[str], key: str) -> list[Listing]:
        if not skus:
            return []
        try:
            data = _get(f"{API}/beta/products/openBox(sku in({','.join(skus)}))", {"apiKey": key})
        except SourceError:
            return []   # open-box lookup is a bonus; don't fail the whole source
        out = []
        for r in data.get("results") or []:
            sku = str(r.get("sku"))
            title = (r.get("names") or {}).get("title") or ""
            url = (r.get("links") or {}).get("web") or f"https://www.bestbuy.com/site/{sku}.p"
            img = (r.get("images") or {}).get("standard") or ""
            for o in r.get("offers") or []:
                grade = (o.get("condition") or "open box").title()
                price = (o.get("prices") or {}).get("current")
                out.append(Listing(
                    source=self.key,
                    external_id=f"{sku}-openbox-{grade.lower()}",
                    title=title,
                    url=url,
                    price=price,
                    condition=f"Open-Box: {grade}",
                    cond_class="open_box",
                    seller="Best Buy (open-box)",
                    image_url=img,
                ))
        return out

    def test(self, settings):
        data = _get(f"{API}/v1/products(search=nintendo&search=switch)",
                    {"apiKey": settings["bestbuy_api_key"], "format": "json", "pageSize": "10"})
        products = data.get("products") or []
        fields = set().union(*(p.keys() for p in products)) if products else set()
        seller_fields = sorted(f for f in fields if "seller" in f.lower() or "marketplace" in f.lower())
        note = (f"seller fields seen: {', '.join(seller_fields)}" if seller_fields
                else "no marketplace/seller field in API data, so all listings show as sold by Best Buy")
        return f"key works ({data.get('total', len(products))} results for a test search); {note}"
