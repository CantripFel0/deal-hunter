"""'Search elsewhere' links for sites we don't (or shouldn't) automate."""
from urllib.parse import quote_plus

from .matcher import lines

SITES = [
    ("Facebook Marketplace", "https://www.facebook.com/marketplace/search/?query={q}"),
    ("Amazon (used offers)", "https://www.amazon.com/s?k={q}"),
    ("CamelCamelCamel", "https://camelcamelcamel.com/search?sq={q}"),
    ("Mercari JP", "https://jp.mercari.com/search?keyword={q}"),
    ("Yahoo Auctions JP (Buyee)", "https://buyee.jp/item/search/query/{qp}"),
    ("Suruga-ya", "https://www.suruga-ya.jp/search?search_word={q}"),
    ("Discogs", "https://www.discogs.com/search/?q={q}&type=all"),
    ("PriceCharting", "https://www.pricecharting.com/search-products?q={q}"),
    ("Mercari US", "https://www.mercari.com/search/?keyword={q}"),
]


def for_item(item) -> list[dict]:
    terms = lines(item["search_terms"]) or [item["name"]]
    out = []
    for label, tpl in SITES:
        group = []
        for term in terms:
            group.append({"term": term, "url": tpl.format(q=quote_plus(term), qp=quote_plus(term).replace("+", "%20"))})
        out.append({"label": label, "links": group})
    return out
