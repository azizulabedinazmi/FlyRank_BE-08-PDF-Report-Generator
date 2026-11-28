"""Stage 3: numbers -> HTML -> PDF. We never draw a PDF; we print a web page."""
from datetime import datetime, timezone
from html import escape
from pathlib import Path

from playwright.sync_api import sync_playwright

from report_data import get_report_data

STARS = {n: "★" * n + "☆" * (5 - n) for n in range(0, 6)}

CSS = """
@page { size: A4; margin: 18mm 14mm 20mm 14mm; }
* { box-sizing: border-box; }
body { font-family: "Segoe UI", Inter, Helvetica, Arial, sans-serif; color: #10231f; font-size: 10.5pt; margin: 0; }
header.brand { background: #0b2a25; color: #e8fff6; padding: 18px 22px; border-radius: 10px; border-top: 4px solid #4ade80; }
header.brand .kicker { font-size: 8pt; letter-spacing: .14em; text-transform: uppercase; color: #4ade80; font-weight: 700; }
header.brand h1 { margin: 4px 0 2px; font-size: 21pt; }
header.brand p { margin: 0; color: #a7c4bc; }
.kpis { display: flex; gap: 10px; margin: 16px 0 6px; }
.kpi { flex: 1; border: 1px solid #cfe3dc; border-radius: 8px; padding: 10px 12px; background: #f3faf7; }
.kpi .label { font-size: 8pt; text-transform: uppercase; letter-spacing: .08em; color: #4b6b63; }
.kpi .value { font-size: 18pt; font-weight: 700; color: #0b2a25; font-variant-numeric: tabular-nums; }
h2 { font-size: 12.5pt; color: #0b2a25; margin: 18px 0 6px; padding-bottom: 4px; border-bottom: 2px solid #4ade80; break-after: avoid; }
table { width: 100%; border-collapse: collapse; }
thead { display: table-header-group; }      /* repeat header on every page */
tr { break-inside: avoid; page-break-inside: avoid; }  /* never slice a row */
th { background: #0b2a25; color: #e8fff6; text-align: left; font-size: 8.5pt; text-transform: uppercase; letter-spacing: .06em; padding: 6px 8px; }
td { padding: 5px 8px; border-bottom: 1px solid #e2ece8; vertical-align: top; }
tbody tr:nth-child(even) td { background: #f7fbf9; }
td.num, th.num { text-align: right; font-variant-numeric: tabular-nums; white-space: nowrap; }
.stars { color: #d49b00; letter-spacing: 1px; white-space: nowrap; }
.bar { height: 9px; background: #4ade80; border-radius: 3px; }
.note { color: #4b6b63; font-size: 8.5pt; margin-top: 4px; }
"""

FOOTER = """
<div style="font-size:8px; width:100%; padding:0 14mm; color:#4b6b63; display:flex; justify-content:space-between;">
  <span>Bookstore report · data: books.toscrape.com via A9 polite scraper</span>
  <span>Page <span class="pageNumber"></span> of <span class="totalPages"></span></span>
</div>
"""


def money(x: float) -> str:
    return f"£{x:,.2f}"


def build_html(data: dict, generated_at: datetime | None = None) -> str:
    generated_at = generated_at or datetime.now(timezone.utc)
    max_count = max((r["books"] for r in data["by_rating"]), default=1)

    top5 = "".join(
        f"<tr><td>{i}</td><td>{escape(b['title'])}</td>"
        f"<td class='stars'>{STARS[b['rating']]}</td><td class='num'>{money(b['price'])}</td></tr>"
        for i, b in enumerate(data["top5_expensive"], 1)
    )
    by_rating = "".join(
        f"<tr><td class='stars'>{STARS[r['rating']]}</td><td class='num'>{r['books']}</td>"
        f"<td class='num'>{money(r['avg_price'])}</td>"
        f"<td style='width:40%'><div class='bar' style='width:{100 * r['books'] / max_count:.0f}%'></div></td></tr>"
        for r in data["by_rating"]
    )
    all_books = "".join(
        f"<tr><td class='num'>{i}</td><td>{escape(b['title'])}</td>"
        f"<td class='stars'>{STARS[b['rating']]}</td><td class='num'>{money(b['price'])}</td></tr>"
        for i, b in enumerate(data["books"], 1)
    )
    min_rating = data["filters"]["min_rating"]
    scope = "all books" if min_rating <= 1 else f"books rated {min_rating}★ and up"

    return f"""<!doctype html>
<html><head><meta charset="utf-8"><title>Bookstore report</title><style>{CSS}</style></head>
<body>
<header class="brand">
  <div class="kicker">FlyRank · Backend track · BE-08</div>
  <h1>Bookstore report</h1>
  <p>Generated {generated_at:%A %d %B %Y, %H:%M} UTC · scope: {scope}</p>
</header>

<div class="kpis">
  <div class="kpi"><div class="label">Total books</div><div class="value">{data['total_books']}</div></div>
  <div class="kpi"><div class="label">Average price</div><div class="value">{money(data['avg_price'] or 0)}</div></div>
  <div class="kpi"><div class="label">Catalogue value</div><div class="value">{money(data['catalogue_value'] or 0)}</div></div>
</div>

<h2>Top 5 most expensive</h2>
<table><thead><tr><th>#</th><th>Title</th><th>Rating</th><th class="num">Price</th></tr></thead>
<tbody>{top5}</tbody></table>

<h2>Books per star rating</h2>
<table><thead><tr><th>Rating</th><th class="num">Books</th><th class="num">Avg price</th><th>Share</th></tr></thead>
<tbody>{by_rating}</tbody></table>

<h2>Every book ({len(data['books'])})</h2>
<table><thead><tr><th class="num">#</th><th>Title</th><th>Rating</th><th class="num">Price</th></tr></thead>
<tbody>{all_books}</tbody></table>
<p class="note">Prices in GBP as scraped. Ratings are the site's 1–5 star labels.</p>
</body></html>"""


def html_to_pdf(html: str, path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page()
        page.set_content(html, wait_until="load")
        page.pdf(
            path=str(path),
            format="A4",
            print_background=True,
            display_header_footer=True,
            header_template="<div></div>",
            footer_template=FOOTER,
            margin={"top": "18mm", "bottom": "20mm", "left": "14mm", "right": "14mm"},
        )
        browser.close()
    return path


if __name__ == "__main__":
    out = html_to_pdf(build_html(get_report_data()), Path("reports/test.pdf"))
    print(f"wrote {out} ({out.stat().st_size:,} bytes)")
