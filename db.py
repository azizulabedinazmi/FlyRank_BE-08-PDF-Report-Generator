"""SQLite connection helper. The whole database is one file: report.db."""
import sqlite3
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DB_PATH = ROOT / "report.db"

SCHEMA = """
CREATE TABLE IF NOT EXISTS books (
    id     INTEGER PRIMARY KEY,
    title  TEXT    NOT NULL,
    price  REAL    NOT NULL,
    rating INTEGER NOT NULL,
    url    TEXT    NOT NULL
);

-- Report bookkeeping lives next to the data. Only the file's *path* is stored,
-- never its bytes: store and link.
CREATE TABLE IF NOT EXISTS reports (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    path        TEXT,                                -- NULL until the PDF exists
    status      TEXT    NOT NULL DEFAULT 'pending',  -- pending | done | failed
    created_at  TEXT    NOT NULL,
    report_date TEXT    NOT NULL,                    -- UTC day, YYYY-MM-DD
    min_rating  INTEGER NOT NULL DEFAULT 1,
    forced      INTEGER NOT NULL DEFAULT 0,          -- 1 = made with {"force": true}
    trigger     TEXT    NOT NULL DEFAULT 'api',      -- api | cron
    error       TEXT
);

-- Idempotency backstop in the database itself: at most one live, non-forced
-- report per day per filter, even if two processes race. A failed report
-- does not hold the slot, so a retry can succeed.
CREATE UNIQUE INDEX IF NOT EXISTS one_report_per_day
    ON reports (report_date, min_rating) WHERE forced = 0 AND status != 'failed';
"""


def connect(path: Path | None = None) -> sqlite3.Connection:
    conn = sqlite3.connect(path or DB_PATH, check_same_thread=False, timeout=10)
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA)
    return conn
