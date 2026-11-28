"""Seed report.db with the 60 validated books collected by the A9 polite scraper.

Safe to run twice: it starts by deleting every row, so you always end with
exactly one clean copy (60 rows), never 120.

    python seed.py             # the real 60 books
    python seed.py --big 5000  # big-table experiment: 5,000 synthetic variants
"""
import argparse
import json
import random

import db

BOOKS_JSON = db.ROOT / "data" / "books.json"


def seed(big: int = 0) -> int:
    books = json.loads(BOOKS_JSON.read_text(encoding="utf-8"))
    rows = [(b["title"], b["price_gbp"], b["rating"], b["product_url"]) for b in books]
    if big:
        rng = random.Random(42)  # deterministic, so the experiment is repeatable
        base = rows
        rows = []
        for i in range(big):
            title, price, rating, url = base[i % len(base)]
            price = round(max(5.0, price + rng.uniform(-10, 10)), 2)
            rows.append((f"{title} (copy {i // len(base) + 1})", price, rating, url))
    conn = db.connect()
    with conn:
        conn.execute("DELETE FROM books")
        conn.executemany("INSERT INTO books (title, price, rating, url) VALUES (?, ?, ?, ?)", rows)
    count = conn.execute("SELECT COUNT(*) FROM books").fetchone()[0]
    conn.close()
    return count


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--big", type=int, default=0, help="seed N synthetic rows instead of the 60 real books")
    print(f"SELECT COUNT(*) FROM books -> {seed(ap.parse_args().big)}")
