"""One check run: every active item x every enabled source x every search term."""
import threading

from . import conditions, db, matcher, notify
from .sources import SOURCES, SourceError

_running = threading.Lock()


def is_running() -> bool:
    return _running.locked()


def total(price, shipping):
    if price is None:
        return None
    return price + (shipping or 0)


def run(trigger: str = "manual", item_id: int | None = None) -> int | None:
    """Returns run id, or None if a run is already going."""
    if not _running.acquire(blocking=False):
        return None
    try:
        return _run(trigger, item_id)
    finally:
        _running.release()


def start_background(trigger: str = "manual", item_id: int | None = None) -> bool:
    if is_running():
        return False
    threading.Thread(target=run, args=(trigger, item_id), daemon=True).start()
    return True


def _run(trigger, item_id):
    settings = db.get_settings()
    min_score = int(settings.get("min_score") or 70)
    with db.tx() as c:
        run_id = c.execute("INSERT INTO runs(trigger, started) VALUES (?, ?)", (trigger, db.now())).lastrowid

    if item_id:
        items = db.query("SELECT * FROM items WHERE id = ?", (item_id,))
    else:
        items = db.query("SELECT * FROM items WHERE active = 1")

    errors, found, new_alerts = [], 0, []
    skipped_reported = set()

    for item in items:
        terms = matcher.lines(item["search_terms"]) or [item["name"]]
        for skey in matcher.split_list(item["sources"]):
            src = SOURCES.get(skey)
            if not src:
                continue
            ok, why = src.configured(settings)
            if not ok:
                if skey not in skipped_reported:
                    errors.append(f"{src.label}: skipped, {why}")
                    skipped_reported.add(skey)
                continue
            results = {}
            for term in terms:
                try:
                    for l in src.search(term, item, settings):
                        results[l.external_id] = l
                except SourceError as e:
                    errors.append(f"{item['name']} / {src.label}: {e}")
            for l in results.values():
                s = matcher.score(item, l.title)
                if s is None or s < min_score // 2:   # far off = search noise, don't keep it
                    continue
                if not conditions.accepted(item["condition_pref"], l.cond_class):
                    continue
                found += 1
                is_new = _upsert(item["id"], l, s)
                t = total(l.price, l.shipping)
                if is_new and s >= min_score and (item["max_price"] is None or (t is not None and t <= item["max_price"])):
                    new_alerts.append((item, l, s))

        _record_best(item["id"], run_id, min_score)
        with db.tx() as c:
            c.execute("UPDATE items SET last_checked = ? WHERE id = ?", (db.now(), item["id"]))

    _send_alerts(settings, new_alerts)
    with db.tx() as c:
        c.execute("UPDATE runs SET finished = ?, checked = ?, found = ?, new_count = ?, errors = ? WHERE id = ?",
                  (db.now(), len(items), found, len(new_alerts), "\n".join(errors), run_id))
    return run_id


def _upsert(item_id, l, s) -> bool:
    ts = db.now()
    with db.tx() as c:
        row = c.execute("SELECT id FROM listings WHERE item_id = ? AND source = ? AND external_id = ?",
                        (item_id, l.source, l.external_id)).fetchone()
        if row:
            c.execute("""UPDATE listings SET title=?, price=?, shipping=?, condition=?, cond_class=?, seller=?,
                         url=?, image_url=?, ends_at=?, score=?, last_seen=? WHERE id=?""",
                      (l.title, l.price, l.shipping, l.condition, l.cond_class, l.seller, l.url, l.image_url,
                       l.ends_at, s, ts, row["id"]))
            return False
        c.execute("""INSERT INTO listings(item_id, source, external_id, title, price, shipping, currency, condition,
                     cond_class, seller, url, image_url, ends_at, score, first_seen, last_seen, first_price)
                     VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                  (item_id, l.source, l.external_id, l.title, l.price, l.shipping, l.currency, l.condition,
                   l.cond_class, l.seller, l.url, l.image_url, l.ends_at, s, ts, ts, l.price))
        return True


def _record_best(item_id, run_id, min_score):
    row = db.one(f"""SELECT MIN(l.price + COALESCE(l.shipping, 0)) AS best FROM listings l
                    JOIN items i ON i.id = l.item_id
                    WHERE l.item_id = ? AND l.score >= ? AND l.status NOT IN ('dismissed') AND l.price IS NOT NULL
                    AND {conditions.SQL} AND l.last_seen >= (SELECT started FROM runs WHERE id = ?)""", (item_id, min_score, run_id))
    if row and row["best"] is not None:
        with db.tx() as c:
            c.execute("INSERT INTO item_prices(item_id, run_id, price, at) VALUES (?,?,?,?)",
                      (item_id, run_id, row["best"], db.now()))


def _send_alerts(settings, alerts):
    if not alerts:
        return
    if len(alerts) <= 3:
        for item, l, s in alerts:
            t = total(l.price, l.shipping)
            price = f"${t:,.2f}" if t is not None else "price ?"
            notify.send(settings, f"{item['name']}: {price}",
                        f"{l.title}\n{conditions.LABELS.get(l.cond_class, '')} · {l.condition} · {SOURCES[l.source].label}"
                        + (f" ({l.seller})" if l.seller.startswith("Marketplace") else ""),
                        click=l.url, image=l.image_url)
    else:
        names = sorted({a[0]["name"] for a in alerts})
        notify.send(settings, f"{len(alerts)} new finds", "For: " + ", ".join(names))
