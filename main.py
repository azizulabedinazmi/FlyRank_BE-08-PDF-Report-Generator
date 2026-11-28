"""PDF report generator API (FlyRank BE-08, Python lane).

POST /reports            query -> render -> store -> 201 {id, file}
                         already made today (same filter)? -> 200, same id
                         {"force": true}     skip the check, make a new one
                         {"min_rating": 4}   only books rated 4+ (extra)
GET  /reports            every report with its link (extra: control panel)
GET  /reports/{id}       the bookkeeping row + its link (404 if unknown)
GET  /reports/{id}/file  the PDF bytes, served from disk
"""
import sqlite3
import threading
from datetime import datetime, timezone

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, Field

import db
from render import build_html, html_to_pdf
from report_data import get_report_data

app = FastAPI(title="PDF report generator")

# Two rapid POSTs land on two worker threads at once. The lock makes
# "check, then claim" one step inside this process; the unique index in
# db.py is the backstop across processes.
claim_lock = threading.Lock()
# Synchronous rendering holds this lock so a second identical request waits for
# the first PDF instead of answering with a link to a file that is not there yet.
render_lock = threading.Lock()


class ReportRequest(BaseModel):
    force: bool = False
    min_rating: int = Field(1, ge=1, le=5)


def reports_dir():
    return db.ROOT / "reports"


def to_json(row) -> dict:
    out = {
        "id": row["id"],
        "status": row["status"],
        "created_at": row["created_at"],
        "report_date": row["report_date"],
        "min_rating": row["min_rating"],
        "forced": bool(row["forced"]),
        "trigger": row["trigger"],
        "file": f"/reports/{row['id']}/file" if row["status"] == "done" else None,
    }
    if row["error"]:
        out["error"] = row["error"]
    return out


def get_row(conn, report_id: int):
    return conn.execute("SELECT * FROM reports WHERE id = ?", (report_id,)).fetchone()


def find_todays(conn, day: str, min_rating: int):
    return conn.execute(
        "SELECT * FROM reports WHERE report_date = ? AND min_rating = ? AND forced = 0 AND status != 'failed'",
        (day, min_rating),
    ).fetchone()


def claim(conn: sqlite3.Connection, req: ReportRequest, trigger: str = "api") -> tuple[sqlite3.Row, bool]:
    """Reserve today's report row. Returns (row, created); created=False means reuse."""
    now = datetime.now(timezone.utc)
    day = now.date().isoformat()
    with claim_lock:
        if not req.force and (existing := find_todays(conn, day, req.min_rating)):
            return existing, False
        try:
            with conn:
                cur = conn.execute(
                    "INSERT INTO reports (created_at, report_date, min_rating, forced, trigger) VALUES (?, ?, ?, ?, ?)",
                    (now.isoformat(timespec="seconds"), day, req.min_rating, int(req.force), trigger),
                )
        except sqlite3.IntegrityError:  # another process won the race
            return find_todays(conn, day, req.min_rating), False
        return get_row(conn, cur.lastrowid), True


def render_report(report_id: int) -> None:
    """query -> render -> store. Opens its own connection so it can run anywhere."""
    conn = db.connect()
    try:
        row = get_row(conn, report_id)
        path = reports_dir() / f"{report_id}.pdf"
        try:
            data = get_report_data(conn, min_rating=row["min_rating"])
            html_to_pdf(build_html(data, datetime.fromisoformat(row["created_at"])), path)  # the slow part
        except Exception as exc:  # mark failed: frees the daily slot so a retry can succeed
            with conn:
                conn.execute("UPDATE reports SET status = 'failed', error = ? WHERE id = ?", (repr(exc), report_id))
            raise
        with conn:
            conn.execute(
                "UPDATE reports SET status = 'done', path = ? WHERE id = ?",
                (path.relative_to(db.ROOT).as_posix(), report_id),
            )
    finally:
        conn.close()


@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/reports")
def create_report(body: ReportRequest | None = None):
    body = body or ReportRequest()
    conn = db.connect()
    try:
        with render_lock:
            row, created = claim(conn, body)
            if created:
                render_report(row["id"])
            row = get_row(conn, row["id"])
        return JSONResponse(to_json(row), status_code=201 if created else 200)
    finally:
        conn.close()


@app.get("/reports")
def list_reports():
    conn = db.connect()
    rows = conn.execute("SELECT * FROM reports ORDER BY id DESC").fetchall()
    conn.close()
    return [to_json(r) for r in rows]


@app.get("/reports/{report_id}")
def get_report(report_id: int):
    conn = db.connect()
    row = get_row(conn, report_id)
    conn.close()
    if row is None:
        raise HTTPException(404, "report not found")
    return to_json(row)


@app.get("/reports/{report_id}/file")
def get_report_file(report_id: int):
    conn = db.connect()
    row = get_row(conn, report_id)
    conn.close()
    if row is None or row["status"] != "done" or not (db.ROOT / row["path"]).exists():
        raise HTTPException(404, "report file not found")
    suffix = "" if row["min_rating"] <= 1 else f"-{row['min_rating']}plus"
    return FileResponse(
        db.ROOT / row["path"],
        media_type="application/pdf",
        filename=f"bookstore-report-{row['report_date']}{suffix}.pdf",
    )
