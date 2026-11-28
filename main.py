"""PDF report generator API (FlyRank BE-08, Python lane).

POST /reports            query -> render -> store -> 201 {id, file}
GET  /reports/{id}       the bookkeeping row + its link (404 if unknown)
GET  /reports/{id}/file  the PDF bytes, served from disk
"""
from datetime import datetime, timezone

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, JSONResponse

from db import ROOT, connect
from render import build_html, html_to_pdf
from report_data import get_report_data

REPORTS_DIR = ROOT / "reports"

app = FastAPI(title="PDF report generator")


def to_json(row) -> dict:
    return {
        "id": row["id"],
        "created_at": row["created_at"],
        "file": f"/reports/{row['id']}/file",
    }


@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/reports", status_code=201)
def create_report():
    conn = connect()
    try:
        now = datetime.now(timezone.utc)
        with conn:
            cur = conn.execute("INSERT INTO reports (created_at) VALUES (?)", (now.isoformat(timespec="seconds"),))
            report_id = cur.lastrowid
        path = REPORTS_DIR / f"{report_id}.pdf"
        html_to_pdf(build_html(get_report_data(conn), now), path)   # the slow part: seconds
        with conn:
            conn.execute("UPDATE reports SET path = ? WHERE id = ?", (str(path.relative_to(ROOT)), report_id))
        row = conn.execute("SELECT * FROM reports WHERE id = ?", (report_id,)).fetchone()
        return JSONResponse(to_json(row), status_code=201)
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
                        filename=f"bookstore-report-{row['created_at'][:10]}.pdf")
