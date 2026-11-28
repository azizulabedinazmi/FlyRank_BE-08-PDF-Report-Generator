"""PDF report generator API (FlyRank BE-08, Python lane).

POST /reports            query -> render -> store -> 201 {id, file}
                         already made today (same filter)? -> 200, same id
                         {"force": true}     skip the check, make a new one
                         {"min_rating": 4}   only books rated 4+ (extra)
                         {"background": true} 202 + id instantly, render later (stretch)
GET  /reports            every report with its link (extra: control panel)
GET  /reports/{id}       the bookkeeping row: status pending|done|failed + link (404 if unknown)
GET  /reports/{id}/file  the PDF bytes, served from disk

Stretch: an in-process APScheduler job makes the report every Monday at 08:00
(cron "0 8 * * 1", override with REPORT_CRON; disable with REPORT_SCHEDULER=off).
"""
import logging
import os
import re
import sqlite3
import threading
from contextlib import asynccontextmanager
from datetime import datetime, timezone

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger
from fastapi import BackgroundTasks, FastAPI, HTTPException
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, Field

import db
from render import build_html, html_to_pdf
from report_data import get_report_data

log = logging.getLogger("uvicorn.error")
REPORT_CRON = os.getenv("REPORT_CRON", "0 8 * * 1")  # Mondays 08:00, server local time
DOW_NAMES = ["sun", "mon", "tue", "wed", "thu", "fri", "sat", "sun"]


def crontab_trigger(expr: str) -> CronTrigger:
    """Standard 5-field crontab -> APScheduler trigger.

    Gotcha found while testing: APScheduler numbers weekdays 0=Monday, standard
    cron numbers them 0=Sunday, so CronTrigger.from_crontab("0 8 * * 1") fires
    on *Tuesdays*. Translating weekday numbers to names removes the ambiguity.
    """
    minute, hour, day, month, dow = expr.split()
    dow = re.sub(r"\d", lambda m: DOW_NAMES[int(m.group())], dow)
    return CronTrigger(minute=minute, hour=hour, day=day, month=month, day_of_week=dow)


def weekly_report() -> None:
    """The cron job: same claim -> render path as the API, so it is idempotent too."""
    conn = db.connect()
    try:
        row, created = claim(conn, ReportRequest(), trigger="cron")
        if created:
            render_report(row["id"])
        log.info("cron report %s: id=%s", "created" if created else "already existed", row["id"])
    finally:
        conn.close()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    scheduler = None
    if os.getenv("REPORT_SCHEDULER", "on") != "off":
        scheduler = BackgroundScheduler()
        scheduler.add_job(weekly_report, crontab_trigger(REPORT_CRON),
                          id="weekly_report", coalesce=True, misfire_grace_time=3600)
        scheduler.start()
        log.info("scheduler on: weekly report at cron '%s', next run %s",
                 REPORT_CRON, scheduler.get_job("weekly_report").next_run_time)
    yield
    if scheduler:
        scheduler.shutdown(wait=False)


app = FastAPI(title="PDF report generator", lifespan=lifespan)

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
    background: bool = False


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
def create_report(background_tasks: BackgroundTasks, body: ReportRequest | None = None):
    body = body or ReportRequest()
    conn = db.connect()
    try:
        if body.background:  # A7 pattern: answer now, do the slow work after the response
            row, created = claim(conn, body)
            if created:
                background_tasks.add_task(render_report, row["id"])
            return JSONResponse(to_json(row), status_code=202 if created else 200)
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
