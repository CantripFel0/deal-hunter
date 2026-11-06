from dataclasses import dataclass, field


@dataclass
class Listing:
    source: str
    external_id: str
    title: str
    url: str
    price: float | None = None
    shipping: float | None = None     # None = unknown, 0 = free
    currency: str = "USD"
    condition: str = ""               # the site's own wording, shown as-is ("Open-Box: Excellent")
    cond_class: str = "unknown"       # normalized: new | open_box | refurbished | used | unknown
    seller: str = ""                  # e.g. "Best Buy", "Marketplace: SomeSeller"
    image_url: str = ""
    ends_at: str | None = None


@dataclass
class Field:
    """A credential or setting a source needs. Rendered on the Settings page."""
    key: str                # settings key, e.g. "bestbuy_api_key"
    label: str
    secret: bool = False    # masked in the UI, blank on save = keep existing
    placeholder: str = ""


class SourceError(Exception):
    """A source failed (bad key, site down). Shown in the run log; other sources keep going."""


class Source:
    key = ""              # stored in items.sources
    label = ""            # shown in the UI
    default_on = True     # pre-checked for new items
    ship_note = "+ shipping"   # shown when shipping is unknown
    setup_html = ""       # how to get credentials (Settings page)
    fields: list[Field] = []

    def configured(self, settings: dict) -> tuple[bool, str]:
        missing = [f.label for f in self.fields if not (settings.get(f.key) or "").strip()]
        if missing:
            return False, "not set up yet (add keys in Settings)"
        return True, ""

    def search(self, query: str, item, settings: dict) -> list[Listing]:
        """item gives max_price and condition_pref, so a source can filter server-side."""
        raise NotImplementedError

    def test(self, settings: dict) -> str:
        """Quick check for the Settings page 'Test' button."""
        return f"{len(self.search('nintendo', {'max_price': None, 'condition_pref': 'any'}, settings))} results for a test search"
