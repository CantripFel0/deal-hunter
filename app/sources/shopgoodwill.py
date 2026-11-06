"""ShopGoodwill: uses the same JSON search endpoint the shopgoodwill.com site calls. No key needed."""
import httpx

from ..conditions import classify
from .base import Listing, Source, SourceError

URL = "https://buyerapi.shopgoodwill.com/api/Search/ItemListing"
HEADERS = {"Content-Type": "application/json", "User-Agent": "Mozilla/5.0 (deal-hunter personal watchlist)"}


def _body(query: str, max_price: float | None) -> dict:
    return {
        "isSize": False, "isWeddingCatagory": "false", "isMultipleCategoryIds": False,
        "isFromHeaderMenuTab": False, "layout": "", "searchText": query, "selectedGroup": "",
        "selectedCategoryIds": "", "selectedSellerIds": "", "lowPrice": "0",
        "highPrice": str(int(max_price) + 1 if max_price else 999999),
        "searchBuyNowOnly": "", "searchPickupOnly": "false", "searchNoPickupOnly": "false",
        "searchOneCentShippingOnly": "false", "searchDescriptions": "false",
        "searchClosedAuctions": "false", "closedAuctionEndingDate": "1/1/0001",
        "closedAuctionDaysBack": "7", "searchCanadaShipping": "false", "categoryId": "0",
        "categoryLevelNo": "1", "categoryLevel": 1, "categoryName": "", "page": "1",
        "pageSize": "40", "sortColumn": "1", "sortDescending": "false", "savedSearchId": 0,
        "useBuyerPrefs": "true", "searchUSOnlyShipping": "false", "partNumber": "", "catIds": "",
    }


class ShopGoodwill(Source):
    key = "shopgoodwill"
    label = "ShopGoodwill"
    setup_html = "No account or key needed."

    def search(self, query, item, settings):
        try:
            r = httpx.post(URL, json=_body(query, item["max_price"]), headers=HEADERS, timeout=30)
            r.raise_for_status()
            items = (r.json().get("searchResults") or {}).get("items") or []
        except (httpx.HTTPError, ValueError) as e:
            raise SourceError(f"ShopGoodwill search failed: {e}") from e

        out = []
        for it in items:
            price = it.get("currentPrice")
            if it.get("buyNowPrice") and it.get("numBids", 0) == 0:
                price = min(price or it["buyNowPrice"], it["buyNowPrice"])
            title = it.get("title") or ""
            cc = classify("", title, default="used")
            out.append(Listing(
                source=self.key,
                external_id=str(it["itemId"]),
                title=title,
                url=f"https://shopgoodwill.com/item/{it['itemId']}",
                price=price,
                shipping=it.get("shippingPrice") or None,  # usually calculated at checkout
                condition="Auction" + (" · listed as new/sealed" if cc == "new" else ""),
                cond_class=cc,
                seller="Goodwill",
                image_url=(it.get("imageURL") or "").replace("\\", "/"),
                ends_at=it.get("endTime"),
            ))
        return out
