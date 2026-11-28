"""PDF report generator API (FlyRank BE-08, Python lane).

POST /reports            query -> render -> store -> 201 {id, file}
                         already made today? -> 200 with the same id (idempotent)
                         {"force": true} skips the check and makes a new one
GET  /reports/{id}       the bookkeeping row + its link (404 if unknown)
GET  /reports/{id}/file  the PDF bytes, served from disk
"""
import sqlite3
import threading
from datetime import datetime, timezone

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel

from db import ROOT, connect
from render import build_html, html_to_pdf
from report_data import get_report_data

REPORTS_DIR = ROOT / "reports"

app = FastAPI(title="PDF report generator")

# Two rapid POSTs land on two worker threads at once. The lock makes
# "check, then generate" one step inside this process; the unique index in
# db.py is the backstop across processes.
generate_lock = threading.Lock()


class ReportRequest(BaseModel):
    force: bool = False


def to_json(row) -> dict:
    return {
        "id": row["id"],
        "created_at": row["created_at"],
        "report_date": row["report_date"],
        "forced": bool(row["forced"]),
        "file": f"/reports/{row['id']}/file",
    }


def find_todays_report(conn: sqlite3.Connection, day: str):
    return conn.execute(
        "SELECT * FROM reports WHERE report_date = ? AND forced = 0", (day,)
    ).fetchone()


def generate(conn: sqlite3.Connection, force: bool) -> tuple[sqlite3.Row, bool]:
    """Returns (row, created). created=False means today's report was reused."""
    now = datetime.now(timezone.utc)
    day = now.date().isoformat()
    with generate_lock:
        if not force and (existing := find_todays_report(conn, day)):
            return existing, False
        try:
            with conn:
                cur = conn.execute(
                    "INSERT INTO reports (created_at, report_date, forced) VALUES (?, ?, ?)",
                    (now.isoformat(timespec="seconds"), day, int(force)),
                )
        except sqlite3.IntegrityError:          # another process won the race
            return find_todays_report(conn, day), False
        report_id = cur.lastrowid
        path = REPORTS_DIR / f"{report_id}.pdf"
        try:
            html_to_pdf(build_html(get_report_data(conn), now), path)   # the slow part
        except Exception:
            with conn:                           # free the slot so a retry can succeed
                conn.execute("DELETE FROM reports WHERE id = ?", (report_id,))
            raise
        with conn:
            conn.execute("UPDATE reports SET path = ? WHERE id = ?",
                         (str(path.relative_to(ROOT)), report_id))
        return conn.execute("SELECT * FROM reports WHERE id = ?", (report_id,)).fetchone(), True


@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/reports")
def create_report(body: ReportRequest | None = None):
    body = body or ReportRequest()
    conn = connect()
    try:
        row, created = generate(conn, body.force)
        return JSONResponse(to_json(row), status_code=201 if created else 200)
    finally:
        conn.close()


@app.get("/reports/{report_id}")
def get_report(report_id: int):
    conn = connect()
    row = conn.execute("SELECT * FROM reports WHERE id = ?", (report_id,)).fetchone()
    conn.close()
    if row is None:
        raise HTTPException(404, "report not found")
    return to_json(row)


@app.get("/reports/{report_id}/file")
def get_report_file(report_id: int):
    conn = connect()
    row = conn.execute("SELECT * FROM reports WHERE id = ?", (report_id,)).fetchone()
    conn.close()
    if row is None or not row["path"] or not (ROOT / row["path"]).exists():
        raise HTTPException(404, "report file not found")
    return FileResponse(ROOT / row["path"], media_type="application/pdf",
                        filename=f"bookstore-report-{row['report_date']}.pdf")
