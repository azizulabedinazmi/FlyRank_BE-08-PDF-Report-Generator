"""End-to-end checks for every stage checkpoint. Each test gets its own temp
report.db and reports/ folder, so nothing touches your real data."""
import os
import re
import threading
from datetime import datetime

import pytest

os.environ["REPORT_SCHEDULER"] = "off"  # no cron thread during tests

import db  # noqa: E402
import main  # noqa: E402
import seed  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from render import build_html  # noqa: E402
from report_data import get_report_data  # noqa: E402


def pdf_pages(path) -> int:
    return len(re.findall(rb"/Type\s*/Page[^s]", path.read_bytes()))


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "ROOT", tmp_path)
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "report.db")
    seed.seed()
    with TestClient(main.app) as c:
        yield c


# Stage 0
def test_health(client):
    r = client.get("/health")
    assert r.status_code == 200 and r.json() == {"status": "ok"}


# Stage 1
def test_seed_twice_leaves_exactly_60(client):
    assert seed.seed() == 60
    assert seed.seed() == 60


# Stage 2
def test_aggregations_add_up(client):
    data = get_report_data()
    assert data["total_books"] == 60
    assert sum(r["books"] for r in data["by_rating"]) == data["total_books"]
    prices = [b["price"] for b in data["top5_expensive"]]
    assert len(prices) == 5 and prices == sorted(prices, reverse=True)
    assert max(b["price"] for b in data["books"]) == prices[0]
    assert data["catalogue_value"] == pytest.approx(sum(b["price"] for b in data["books"]), abs=0.01)


def test_min_rating_filter(client):
    data = get_report_data(min_rating=4)
    assert {r["rating"] for r in data["by_rating"]} <= {4, 5}
    assert data["total_books"] == len(data["books"]) < 60


# Stage 3
def test_template_has_page_break_rules(client):
    html = build_html(get_report_data(), datetime(2026, 11, 28))
    assert "break-inside: avoid" in html
    assert html.count("<thead>") == 3
    assert "Saturday 28 November 2026" in html


# Stage 4
def test_post_creates_and_serves_by_link(client):
    r = client.post("/reports")
    assert r.status_code == 201
    body = r.json()
    assert body["status"] == "done" and body["file"] == f"/reports/{body['id']}/file"
    assert client.get(f"/reports/{body['id']}").json()["id"] == body["id"]

    f = client.get(body["file"])
    assert f.status_code == 200 and f.headers["content-type"] == "application/pdf"
    assert f.content.startswith(b"%PDF")
    assert pdf_pages(db.ROOT / "reports" / f"{body['id']}.pdf") >= 2


def test_unknown_id_is_404(client):
    assert client.get("/reports/999").status_code == 404
    assert client.get("/reports/999/file").status_code == 404


# Stage 5
def test_second_post_same_day_reuses_report(client):
    first = client.post("/reports")
    second = client.post("/reports")
    assert (first.status_code, second.status_code) == (201, 200)
    assert first.json()["id"] == second.json()["id"]
    assert len(list((db.ROOT / "reports").glob("*.pdf"))) == 1


def test_two_concurrent_posts_make_one_file(client):
    results = []
    threads = [threading.Thread(target=lambda: results.append(client.post("/reports"))) for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sorted(r.status_code for r in results) == [200, 201]
    assert len({r.json()["id"] for r in results}) == 1
    assert len(list((db.ROOT / "reports").glob("*.pdf"))) == 1


def test_force_makes_a_new_report(client):
    a = client.post("/reports").json()["id"]
    b = client.post("/reports", json={"force": True})
    assert b.status_code == 201 and b.json()["id"] != a


def test_different_filter_is_a_different_report(client):
    a = client.post("/reports").json()["id"]
    b = client.post("/reports", json={"min_rating": 4})
    assert b.status_code == 201 and b.json()["id"] != a
    assert "4plus" in client.get(b.json()["file"]).headers["content-disposition"]


# Extras / stretch
def test_list_reports(client):
    client.post("/reports")
    client.post("/reports", json={"min_rating": 5})
    assert [r["min_rating"] for r in client.get("/reports").json()] == [5, 1]


def test_background_mode_returns_202_then_done(client):
    r = client.post("/reports", json={"background": True})
    assert r.status_code == 202 and r.json()["status"] == "pending" and r.json()["file"] is None
    # TestClient runs background tasks before returning, so the job has finished here
    assert client.get(f"/reports/{r.json()['id']}").json()["status"] == "done"


def test_cron_means_monday_not_tuesday():
    saturday = datetime(2026, 11, 28, 9, 0).astimezone()
    nxt = main.crontab_trigger("0 8 * * 1").get_next_fire_time(None, saturday)
    assert nxt.strftime("%A %H:%M") == "Monday 08:00"


def test_cron_job_is_idempotent(client):
    main.weekly_report()
    main.weekly_report()
    rows = client.get("/reports").json()
    assert len(rows) == 1 and rows[0]["trigger"] == "cron"
