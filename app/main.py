"""Deal Hunter web app. Run: .venv\\Scripts\\python -m uvicorn app.main:app --port 8765"""
import re
import uuid
from urllib.parse import quote
from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path

import httpx
from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger
from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from . import checker, conditions, db, links, notify
from .sources import SOURCES, SourceError

HERE = Path(__file__).resolve().parent
CATEGORIES = ["Book", "Vinyl", "CD", "Video game", "Toy / figure", "Electronics", "Other"]
STATUSES = ["new", "seen", "watching", "dismissed", "bought"]
COND = conditions.SQL   # hides listings that don't fit an item's "Condition wanted"

scheduler = BackgroundScheduler()


def reschedule():
    scheduler.remove_all_jobs()
    for t in (db.get_settings().get("schedule_times") or "").split(","):
        m = re.fullmatch(r"\s*(\d{1,2}):(\d{2})\s*", t)
        if m:
            scheduler.add_job(checker.run, CronTrigger(hour=int(m[1]), minute=int(m[2])),
                              kwargs={"trigger": "scheduled"}, id=f"check-{m[1]}-{m[2]}",
                              misfire_grace_time=3600, coalesce=True)


@asynccontextmanager
async def lifespan(app):
    db.init()
    reschedule()
    scheduler.start()
    yield
    scheduler.shutdown(wait=False)


app = FastAPI(lifespan=lifespan)
app.mount("/static", StaticFiles(directory=HERE / "static"), name="static")
app.mount("/uploads", StaticFiles(directory=db.UPLOAD_DIR, check_dir=False), name="uploads")
templates = Jinja2Templates(directory=HERE / "templates")


# ---------- template helpers ----------
def money(v):
    return "" if v is None else f"${v:,.2f}"


def ago(ts):
    if not ts:
        return "never"
    try:
        d = datetime.now() - datetime.fromisoformat(ts.replace("Z", "+00:00")).replace(tzinfo=None)
    except ValueError:
        return ts
    s = int(d.total_seconds())
    if s < 0:
        return "soon"
    if s < 90:
        return "just now"
    if s < 3600:
        return f"{s // 60} min ago"
    if s < 86400:
        return f"{s // 3600} h ago"
    return f"{s // 86400} d ago"


def ends_in(ts):
    if not ts:
        return ""
    try:
        d = datetime.fromisoformat(ts.replace("Z", "+00:00")).replace(tzinfo=None) - datetime.now()
    except ValueError:
        return ""
    s = int(d.total_seconds())
    if s <= 0:
        return "ended"
    if s < 86400:
        return f"ends in {s // 3600}h {s % 3600 // 60}m"
    return f"ends in {s // 86400}d"


def took(run):
    try:
        s = int((datetime.fromisoformat(run["finished"]) - datetime.fromisoformat(run["started"])).total_seconds())
    except (TypeError, ValueError):
        return ""
    return f"{s}s" if s < 120 else f"{s // 60}m {s % 60}s"


templates.env.filters.update(money=money, ago=ago, ends_in=ends_in, took=took)
templates.env.globals.update(SOURCES=SOURCES, CATEGORIES=CATEGORIES,
                             COND_PREFS=conditions.PREFS, COND_LABELS=conditions.LABELS)


def render(request, name, **ctx):
    last = db.one("SELECT * FROM runs ORDER BY id DESC LIMIT 1")
    new_total = db.one(f"""SELECT COUNT(*) n FROM listings l JOIN items i ON i.id = l.item_id
                          WHERE l.status = 'new' AND l.score >= ? AND {COND}""", (int(db.get_settings()["min_score"]),))["n"]
    nxt = min((j.next_run_time for j in scheduler.get_jobs() if j.next_run_time), default=None)
    return templates.TemplateResponse(request, name, {
        "last_run": last, "running": checker.is_running(), "new_total": new_total, "settings": db.get_settings(),
        "next_run": nxt.strftime("%a %I:%M %p").replace(" 0", " ") if nxt else None, **ctx})


def min_score():
    return int(db.get_settings()["min_score"])


# ---------- pages ----------
@app.get("/", response_class=HTMLResponse)
def watchlist(request: Request):
    ms = min_score()
    items = db.query(f"""
        SELECT i.*,
          (SELECT COUNT(*) FROM listings l WHERE l.item_id = i.id AND l.status = 'new' AND l.score >= ? AND {COND}) AS new_count,
          (SELECT COUNT(*) FROM listings l WHERE l.item_id = i.id AND l.score >= ? AND l.status != 'dismissed' AND {COND}) AS match_count
        FROM items i ORDER BY i.active DESC, new_count DESC, i.name COLLATE NOCASE""", (ms, ms))
    best = {}
    for r in db.query(f"""
        SELECT l.item_id, l.price + COALESCE(l.shipping,0) AS total, l.source FROM listings l
        JOIN items i ON i.id = l.item_id
        WHERE l.score >= ? AND l.status NOT IN ('dismissed','bought') AND l.price IS NOT NULL AND {COND}
        ORDER BY total DESC""", (ms,)):
        best[r["item_id"]] = r   # last write wins = cheapest
    return render(request, "watchlist.html", items=items, best=best)


@app.get("/feed", response_class=HTMLResponse)
def feed(request: Request, show: str = "new"):
    ms = min_score()
    where = "l.status = 'new'" if show == "new" else "l.status = 'watching'" if show == "watching" else "1=1"
    rows = db.query(f"""SELECT l.*, i.name AS item_name, i.max_price, i.photo FROM listings l
                        JOIN items i ON i.id = l.item_id
                        WHERE {where} AND l.score >= ? AND {COND} ORDER BY l.first_seen DESC LIMIT 300""", (ms,))
    return render(request, "feed.html", rows=rows, show=show)


@app.get("/items/new", response_class=HTMLResponse)
def new_item(request: Request):
    return render(request, "item_form.html", item=None)


@app.get("/items/{item_id}", response_class=HTMLResponse)
def item_detail(request: Request, item_id: int, show: str = "matches"):
    item = db.one("SELECT * FROM items WHERE id = ?", (item_id,))
    if not item:
        raise HTTPException(404)
    ms = min_score()
    cond = {"matches": "l.score >= ? AND l.status NOT IN ('dismissed')",
            "weak": "l.score < ? AND l.status NOT IN ('dismissed')",
            "dismissed": "(l.status = 'dismissed' OR ? IS NULL)"}.get(show, "l.score >= ?")
    rows = db.query(f"""SELECT l.* FROM listings l JOIN items i ON i.id = l.item_id
                        WHERE l.item_id = ? AND {cond} AND {COND}
                        ORDER BY (l.price + COALESCE(l.shipping,0)) ASC""", (item_id, ms))
    counts = db.one(f"""SELECT
        SUM(l.score >= :ms AND l.status != 'dismissed') AS matches,
        SUM(l.score <  :ms AND l.status != 'dismissed') AS weak,
        SUM(l.status = 'dismissed') AS dismissed
        FROM listings l JOIN items i ON i.id = l.item_id WHERE l.item_id = :id AND {COND}""", {"ms": ms, "id": item_id})
    history = db.query("SELECT price, at FROM item_prices WHERE item_id = ? ORDER BY at", (item_id,))
    return render(request, "item_detail.html", item=item, rows=rows, show=show, counts=counts,
                  chart=_chart(history), elsewhere=links.for_item(item))


@app.get("/items/{item_id}/edit", response_class=HTMLResponse)
def edit_item(request: Request, item_id: int):
    item = db.one("SELECT * FROM items WHERE id = ?", (item_id,))
    if not item:
        raise HTTPException(404)
    return render(request, "item_form.html", item=item)


@app.post("/items/save")
async def save_item(
    item_id: int | None = Form(None), name: str = Form(...), category: str = Form("Other"),
    search_terms: str = Form(""), include_words: str = Form(""), exclude_words: str = Form(""),
    identifiers: str = Form(""), max_price: str = Form(""), notes: str = Form(""), condition_pref: str = Form("any"),
    sources: list[str] = Form([]), active: str = Form(""), photo_url: str = Form(""),
    remove_photo: str = Form(""), photo: UploadFile | None = File(None),
):
    mp = float(max_price) if max_price.strip() else None
    fields = dict(name=name.strip(), category=category, search_terms=search_terms.strip(),
                  include_words=include_words.strip(), exclude_words=exclude_words.strip(),
                  identifiers=identifiers.strip(), max_price=mp, notes=notes.strip(),
                  condition_pref=condition_pref if condition_pref in conditions.PREFS else "any",
                  sources=",".join(s for s in sources if s in SOURCES), active=1 if active else 0)
    new_photo = await _store_photo(photo, photo_url.strip())
    if new_photo:
        fields["photo"] = new_photo
    elif remove_photo:
        fields["photo"] = ""
    with db.tx() as c:
        if item_id:
            sets = ", ".join(f"{k} = ?" for k in fields)
            c.execute(f"UPDATE items SET {sets} WHERE id = ?", (*fields.values(), item_id))
        else:
            fields["created_at"] = db.now()
            cols = ", ".join(fields)
            item_id = c.execute(f"INSERT INTO items({cols}) VALUES ({', '.join('?' * len(fields))})",
                                tuple(fields.values())).lastrowid
    return RedirectResponse(f"/items/{item_id}", status_code=303)


async def _store_photo(photo: UploadFile | None, photo_url: str) -> str:
    data, ext = None, ".jpg"
    if photo is not None and photo.filename:
        data = await photo.read()
        ext = Path(photo.filename).suffix.lower() or ".jpg"
    elif photo_url:
        try:
            async with httpx.AsyncClient(follow_redirects=True, timeout=20) as client:
                r = await client.get(photo_url, headers={"User-Agent": "Mozilla/5.0"})
                r.raise_for_status()
            data = r.content
            ctype = r.headers.get("content-type", "")
            ext = ".png" if "png" in ctype else ".webp" if "webp" in ctype else ".gif" if "gif" in ctype else ".jpg"
        except httpx.HTTPError:
            return ""
    if not data:
        return ""
    if ext not in {".jpg", ".jpeg", ".png", ".webp", ".gif"}:
        ext = ".jpg"
    fname = f"{uuid.uuid4().hex}{ext}"
    (db.UPLOAD_DIR / fname).write_bytes(data)
    return fname


@app.post("/items/{item_id}/delete")
def delete_item(item_id: int):
    with db.tx() as c:
        c.execute("DELETE FROM items WHERE id = ?", (item_id,))
    return RedirectResponse("/", status_code=303)


@app.post("/items/{item_id}/check")
def check_item(item_id: int):
    checker.start_background("manual", item_id)
    return RedirectResponse(f"/items/{item_id}", status_code=303)


@app.post("/check")
def check_all(request: Request):
    started = checker.start_background("manual")
    return RedirectResponse(request.headers.get("referer") or "/", status_code=303) if started else \
        RedirectResponse("/runs", status_code=303)


@app.get("/api/status")
def status():
    last = db.one("SELECT id, finished, new_count FROM runs ORDER BY id DESC LIMIT 1")
    return {"running": checker.is_running(), "last_run": dict(last) if last else None}


@app.post("/listings/{listing_id}/status")
def set_status(listing_id: int, status: str = Form(...)):
    if status not in STATUSES:
        raise HTTPException(400)
    with db.tx() as c:
        c.execute("UPDATE listings SET status = ? WHERE id = ?", (status, listing_id))
    return JSONResponse({"ok": True, "status": status})


@app.post("/feed/mark-seen")
def mark_all_seen(item_id: int | None = Form(None)):
    with db.tx() as c:
        if item_id:
            c.execute("UPDATE listings SET status = 'seen' WHERE status = 'new' AND item_id = ?", (item_id,))
        else:
            c.execute("UPDATE listings SET status = 'seen' WHERE status = 'new'")
    return RedirectResponse(f"/items/{item_id}" if item_id else "/feed", status_code=303)


@app.get("/runs", response_class=HTMLResponse)
def runs(request: Request):
    return render(request, "runs.html", runs=db.query("SELECT * FROM runs ORDER BY id DESC LIMIT 60"))


@app.get("/settings", response_class=HTMLResponse)
def settings_page(request: Request, msg: str = ""):
    return render(request, "settings.html", s=db.get_settings(), msg=msg)


def _save_settings_form(form) -> None:
    vals = {}
    for k in ("schedule_times", "ntfy_topic"):
        if k in form:
            vals[k] = str(form[k]).strip()
    if "min_score" in form:
        vals["min_score"] = str(max(0, min(100, int(form["min_score"] or 70))))
    if "ntfy_server" in form:
        vals["ntfy_server"] = str(form["ntfy_server"]).strip() or "https://ntfy.sh"
    for src in SOURCES.values():          # each site's credentials
        for f in src.fields:
            if f.key not in form:
                continue
            v = str(form[f.key]).strip()
            if f.secret and not v and not form.get(f"clear_{f.key}"):
                continue                  # blank secret = keep the saved one
            vals[f.key] = v
    db.set_settings(vals)
    reschedule()


@app.post("/settings")
async def save_settings(request: Request):
    _save_settings_form(await request.form())
    return RedirectResponse("/settings?msg=Saved", status_code=303)


@app.post("/settings/test-ntfy")
def test_ntfy():
    ok, why = notify.send(db.get_settings(), "Deal Hunter test", "Notifications are working.")
    return RedirectResponse(f"/settings?msg={quote('Test notification sent' if ok else why)}", status_code=303)


@app.post("/settings/test/{source_key}")
async def test_source(request: Request, source_key: str):
    """Saves the form first, so 'Test' works right after typing a key."""
    src = SOURCES.get(source_key)
    if not src:
        raise HTTPException(404)
    _save_settings_form(await request.form())
    s = db.get_settings()
    ok, why = src.configured(s)
    if ok:
        try:
            why = f"{src.label}: {src.test(s)}"
        except SourceError as e:
            why = f"{src.label}: {e}"
    else:
        why = f"{src.label}: {why}"
    return RedirectResponse(f"/settings?msg={quote(why)}#src-{source_key}", status_code=303)


# ---------- chart ----------
def _chart(history):
    """Tiny inline SVG line of best price per run."""
    pts = [(r["at"], r["price"]) for r in history]
    if len(pts) < 2:
        return None
    w, h, pad = 560, 120, 8
    prices = [p for _, p in pts]
    lo, hi = min(prices), max(prices)
    span = (hi - lo) or 1
    coords = []
    for i, (_, p) in enumerate(pts):
        x = pad + i * (w - 2 * pad) / (len(pts) - 1)
        y = pad + (1 - (p - lo) / span) * (h - 2 * pad)
        coords.append((round(x, 1), round(y, 1)))
    return {"w": w, "h": h, "points": " ".join(f"{x},{y}" for x, y in coords), "last": coords[-1],
            "lo": lo, "hi": hi, "first_at": pts[0][0][:10], "last_at": pts[-1][0][:10], "now": prices[-1]}
