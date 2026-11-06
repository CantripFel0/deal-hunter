"""Source registry. To add a site: write a Source subclass and add it here."""
from .base import Field, Listing, Source, SourceError
from .bestbuy import BestBuy
from .ebay import Ebay
from .shopgoodwill import ShopGoodwill

SOURCES: dict[str, Source] = {s.key: s for s in (Ebay(), ShopGoodwill(), BestBuy())}

__all__ = ["Field", "Listing", "Source", "SourceError", "SOURCES"]
