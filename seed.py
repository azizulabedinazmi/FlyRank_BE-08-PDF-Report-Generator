"""Seed report.db with the 60 validated books collected by the A9 polite scraper.

Safe to run twice: it starts by deleting every row, so you always end with
exactly one clean copy (60 rows), never 120.
"""
import json

from db import ROOT, connect

BOOKS_JSON = ROOT / "data" / "books.json"


def seed() -> int:
    books = json.loads(BOOKS_JSON.read_text(encoding="utf-8"))
    conn = connect()
    with conn:
        conn.execute("DELETE FROM books")
        conn.executemany(
            "INSERT INTO books (title, price, rating, url) VALUES (?, ?, ?, ?)",
            [(b["title"], b["price_gbp"], b["rating"], b["product_url"]) for b in books],
        )
    count = conn.execute("SELECT COUNT(*) FROM books").fetchone()[0]
    conn.close()
    return count


if __name__ == "__main__":
    print(f"SELECT COUNT(*) FROM books -> {seed()}")
