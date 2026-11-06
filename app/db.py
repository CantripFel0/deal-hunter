"""SQLite storage. One file: data/dealhunter.db"""
import os
import sqlite3
import threading
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

DATA_DIR = Path(os.environ.get("DEALHUNTER_DATA") or Path(__file__).resolve().parent.parent / "data")
UPLOAD_DIR = DATA_DIR / "uploads"
DB_PATH = DATA_DIR / "dealhunter.db"

_lock = threading.Lock()

SCHEMA = """
CREATE TABLE IF NOT EXISTS items (
    id            INTEGER PRIMARY KEY,
    name          TEXT NOT NULL,
    category      TEXT NOT NULL DEFAULT 'Other',
    search_terms  TEXT NOT NULL DEFAULT '',   -- one per line
    include_words TEXT NOT NULL DEFAULT '',   -- one rule per line, "a|b" = a or b
    exclude_words TEXT NOT NULL DEFAULT '',   -- comma or newline separated
    identifiers   TEXT NOT NULL DEFAULT '',   -- ISBN / UPC / catalog no., comma separated
    max_price     REAL,
    sources       TEXT NOT NULL DEFAULT 'ebay,shopgoodwill',
    notes         TEXT NOT NULL DEFAULT '',
    photo         TEXT NOT NULL DEFAULT '',   -- filename in data/uploads
    active        INTEGER NOT NULL DEFAULT 1,
    created_at    TEXT NOT NULL,
    last_checked  TEXT
);
CREATE TABLE IF NOT EXISTS listings (
    id          INTEGER PRIMARY KEY,
    item_id     INTEGER NOT NULL REFERENCES items(id) ON DELETE CASCADE,
    source      TEXT NOT NULL,
    external_id TEXT NOT NULL,
    title       TEXT NOT NULL,
    price       REAL,
    shipping    REAL,
    currency    TEXT NOT NULL DEFAULT 'USD',
    condition   TEXT NOT NULL DEFAULT '',
    url         TEXT NOT NULL,
    image_url   TEXT NOT NULL DEFAULT '',
    ends_at     TEXT,
    score       INTEGER NOT NULL DEFAULT 0,
    status      TEXT NOT NULL DEFAULT 'new',  -- new | seen | watching | dismissed | bought
    first_seen  TEXT NOT NULL,
    last_seen   TEXT NOT NULL,
    first_price REAL,
    UNIQUE(item_id, source, external_id)
);
CREATE TABLE IF NOT EXISTS item_prices (      -- best match price per item per run, for the chart
    item_id INTEGER NOT NULL REFERENCES items(id) ON DELETE CASCADE,
    run_id  INTEGER NOT NULL,
    price   REAL NOT NULL,
    at      TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS runs (
    id         INTEGER PRIMARY KEY,
    trigger    TEXT NOT NULL,
    started    TEXT NOT NULL,
    finished   TEXT,
    checked    INTEGER NOT NULL DEFAULT 0,
    found      INTEGER NOT NULL DEFAULT 0,
    new_count  INTEGER NOT NULL DEFAULT 0,
    errors     TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS settings (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
"""

DEFAULT_SETTINGS = {
    "schedule_times": "08:00,20:00",
    "min_score": "70",
    "ntfy_topic": "",
    "ntfy_server": "https://ntfy.sh",
}


def now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def connect() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH, timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


@contextmanager
def tx():
    """Serialized write transaction."""
    with _lock:
        conn = connect()
        try:
            yield conn
            conn.commit()
        finally:
            conn.close()


def query(sql: str, args=()) -> list[sqlite3.Row]:
    conn = connect()
    try:
        return conn.execute(sql, args).fetchall()
    finally:
        conn.close()


def one(sql: str, args=()):
    rows = query(sql, args)
    return rows[0] if rows else None


MIGRATIONS = [   # columns added after the first release; applied once, safe to re-run
    ("items", "condition_pref", "TEXT NOT NULL DEFAULT 'any'"),   # any | new | new_open
    ("listings", "cond_class", "TEXT NOT NULL DEFAULT 'unknown'"),
    ("listings", "seller", "TEXT NOT NULL DEFAULT ''"),
]


def init() -> None:
    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    with tx() as c:
        c.executescript(SCHEMA)
        c.execute("PRAGMA journal_mode = WAL")
        for table, col, decl in MIGRATIONS:
            cols = {r["name"] for r in c.execute(f"PRAGMA table_info({table})")}
            if col not in cols:
                c.execute(f"ALTER TABLE {table} ADD COLUMN {col} {decl}")
                if col == "cond_class":   # label listings saved before conditions existed
                    from .conditions import classify
                    for r in c.execute("SELECT id, source, condition, title FROM listings").fetchall():
                        default = "used" if r["source"] == "shopgoodwill" else "unknown"
                        c.execute("UPDATE listings SET cond_class = ? WHERE id = ?",
                                  (classify(r["condition"], r["title"], default), r["id"]))
        for k, v in DEFAULT_SETTINGS.items():
            c.execute("INSERT OR IGNORE INTO settings(key, value) VALUES (?, ?)", (k, v))


def get_settings() -> dict:
    return {r["key"]: r["value"] for r in query("SELECT key, value FROM settings")}


def set_settings(values: dict) -> None:
    with tx() as c:
        for k, v in values.items():
            c.execute("INSERT INTO settings(key, value) VALUES (?, ?) "
                      "ON CONFLICT(key) DO UPDATE SET value = excluded.value", (k, v))
