"""Stage 2: the aggregation queries. 60 rows in, a handful of numbers out."""
import json
import sqlite3

from db import connect

# Kept as module constants so the README can quote exactly what runs.
SQL_TOTALS = """
SELECT COUNT(*)              AS total_books,
       ROUND(AVG(price), 2)  AS avg_price,
       ROUND(SUM(price), 2)  AS catalogue_value
FROM books
WHERE rating >= :min_rating
"""

SQL_TOP5_EXPENSIVE = """
SELECT title, price, rating
FROM books
WHERE rating >= :min_rating
ORDER BY price DESC
LIMIT 5
"""

SQL_BY_RATING = """
SELECT rating,
       COUNT(*)             AS books,
       ROUND(AVG(price), 2) AS avg_price
FROM books
WHERE rating >= :min_rating
GROUP BY rating
ORDER BY rating DESC
"""

SQL_ALL_BOOKS = """
SELECT id, title, price, rating
FROM books
WHERE rating >= :min_rating
ORDER BY title
"""


def get_report_data(conn: sqlite3.Connection | None = None, min_rating: int = 1) -> dict:
    own = conn is None
    conn = conn or connect()
    params = {"min_rating": min_rating}
    try:
        totals = dict(conn.execute(SQL_TOTALS, params).fetchone())
        return {
            "filters": {"min_rating": min_rating},
            "total_books": totals["total_books"],
            "avg_price": totals["avg_price"],
            "catalogue_value": totals["catalogue_value"],
            "top5_expensive": [dict(r) for r in conn.execute(SQL_TOP5_EXPENSIVE, params)],
            "by_rating": [dict(r) for r in conn.execute(SQL_BY_RATING, params)],
            "books": [dict(r) for r in conn.execute(SQL_ALL_BOOKS, params)],
        }
    finally:
        if own:
            conn.close()


if __name__ == "__main__":
    data = get_report_data()
    data["books"] = f"<{len(data['books'])} rows, used for the long table>"
    print(json.dumps(data, indent=2, ensure_ascii=False))
