"""Decides whether a listing title is really the item. Rule-based; returns a 0-100 score or None (rejected)."""
import re
import unicodedata

STOPWORDS = {"the", "a", "an", "of", "and", "for", "with", "by", "in", "on", "to"}


def norm(s: str) -> str:
    s = unicodedata.normalize("NFKC", s).lower()   # folds full-width Japanese ASCII etc.
    s = s.replace("'", "").replace("’", "")
    return re.sub(r"[^\w]+", " ", s).strip()


def _has_cjk(s: str) -> bool:
    return any("぀" <= ch <= "鿿" or "가" <= ch <= "힯" for ch in s)


def _contains(title_n: str, phrase: str) -> bool:
    p = norm(phrase)
    if not p:
        return False
    if _has_cjk(p):
        return p.replace(" ", "") in title_n.replace(" ", "")
    return re.search(rf"(?<!\w){re.escape(p)}(?!\w)", title_n) is not None


def split_list(text: str) -> list[str]:
    return [p.strip() for p in re.split(r"[,\n]", text or "") if p.strip()]


def lines(text: str) -> list[str]:
    return [p.strip() for p in (text or "").splitlines() if p.strip()]


def _term_score(title_n: str, term: str) -> int:
    t = norm(term)
    if _has_cjk(t):
        return 100 if _contains(title_n, term) else 0
    tokens = [w for w in t.split() if w not in STOPWORDS] or t.split()
    if not tokens:
        return 0
    title_words = set(title_n.split())
    hit = [w in title_words for w in tokens]
    for i in range(len(tokens) - 1):           # "Eve 6" also matches "EVE6"
        if tokens[i] + tokens[i + 1] in title_words:
            hit[i] = hit[i + 1] = True
    return round(100 * sum(hit) / len(tokens))


def score(item, title: str) -> int | None:
    title_n = norm(title)

    for bad in split_list(item["exclude_words"]):
        if _contains(title_n, bad):
            return None

    for rule in lines(item["include_words"]):
        if not any(_contains(title_n, alt) for alt in rule.split("|")):
            return None

    for ident in split_list(item["identifiers"]):
        digits = re.sub(r"[^0-9xX]", "", ident)
        if len(digits) >= 6 and digits.lower() in re.sub(r"[^0-9x]", "", title_n):
            return 100

    terms = lines(item["search_terms"]) or [item["name"]]
    return max(_term_score(title_n, t) for t in [item["name"], *terms])
