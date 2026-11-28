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
    path        TEXT,
    created_at  TEXT    NOT NULL,
    report_date TEXT    NOT NULL,             -- UTC day, YYYY-MM-DD
    forced      INTEGER NOT NULL DEFAULT 0    -- 1 = made with {"force": true}
);

-- Idempotency backstop in the database itself: at most one normal
-- (non-forced) report per day, even if two processes race.
CREATE UNIQUE INDEX IF NOT EXISTS one_report_per_day
    ON reports (report_date) WHERE forced = 0;
"""


def connect(path: Path = DB_PATH) -> sqlite3.Connection:
    conn = sqlite3.connect(path, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA)
    return conn
