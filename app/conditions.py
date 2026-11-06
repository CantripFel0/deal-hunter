"""Condition normalization: every listing gets one of new | open_box | refurbished | used | unknown."""
import re

PREFS = {
    "any": "Any condition (used is fine)",
    "new": "New / sealed only",
    "new_open": "New or open-box",
}

ACCEPT = {
    "any": None,                       # everything
    "new": {"new"},
    "new_open": {"new", "open_box"},
}

LABELS = {"new": "New", "open_box": "Open-box", "refurbished": "Refurbished", "used": "Used", "unknown": "Condition ?"}

_NEW_TITLE = re.compile(r"\b(factory sealed|sealed|new in box|brand new|nib|nisb|bnib|bnisb|nwt|new with tags|unopened|mint in box)\b", re.I)
_OPEN_TITLE = re.compile(r"\bopen[- ]?box\b", re.I)


def classify(condition: str, title: str = "", default: str = "unknown") -> str:
    c = (condition or "").lower()
    if "refurb" in c:
        return "refurbished"
    if "open box" in c or "open-box" in c or "new other" in c or "new (other)" in c:
        return "open_box"
    if re.search(r"\bnew\b", c) and "like new" not in c:
        return "new"
    if any(w in c for w in ("used", "pre-owned", "preowned", "like new", "very good", "good", "acceptable", "for parts")):
        return "used"
    # site didn't say: read the title
    if _OPEN_TITLE.search(title or ""):
        return "open_box"
    if _NEW_TITLE.search(title or ""):
        return "new"
    return default


# SQL version of accepted(), for queries that join listings l with items i
SQL = ("(i.condition_pref = 'any' OR (i.condition_pref = 'new' AND l.cond_class = 'new') "
       "OR (i.condition_pref = 'new_open' AND l.cond_class IN ('new', 'open_box')))")


def accepted(pref: str, cond_class: str) -> bool:
    allowed = ACCEPT.get(pref or "any")
    return allowed is None or cond_class in allowed
