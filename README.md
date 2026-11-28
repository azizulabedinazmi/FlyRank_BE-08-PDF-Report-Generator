<a name="readme-top"></a>

[![LinkedIn](https://custom-icon-badges.demolab.com/badge/LinkedIn-0A66C2?logo=linkedin-white&logoColor=fff)](https://www.linkedin.com/in/azizulabedin/)
[![GitHub](https://img.shields.io/badge/GitHub-181717?logo=github&logoColor=white)](https://github.com/azizulabedinazmi)
[![Portfolio](https://img.shields.io/badge/Portfolio-00C7B7?logo=netlify&logoColor=white)](https://azizulabedinazmi.netlify.app/)
[![FlyRank verified](https://img.shields.io/badge/FlyRank_verified-FR--D1--A84A9--AB526-1A7A4A)](https://internship.flyrank.ai/verify?id=FR-D1-A84A9-AB526&first_name=Azizul)
[![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![Playwright](https://img.shields.io/badge/Playwright-2EAD33?logo=playwright&logoColor=white)](https://playwright.dev/python/)
[![Tests](https://img.shields.io/badge/tests-15_passing-1A7A4A)](tests/test_report.py)

<div align="center">
  <h3>PDF report generator</h3>
  <p>
    One SQL pass turns the 60 books my <a href="https://github.com/azizulabedinazmi/FlyRank_A9-Scraper">A9 polite scraper</a>
    collected into a few numbers, an HTML template turns those numbers into a page, and headless Chromium prints that
    page to a real multi-page PDF. The API generates it, stores it on disk, and hands out a <b>link</b>, never the bytes.
    <br /><br />
    FlyRank AI Internship · Backend AI Engineering · BE-08 / A8 (Week 7) · Python lane
  </p>
</div>

<p align="center"><img src="docs/page1.png" alt="Page 1 of a generated report: a dark green header 'Bookstore report', three KPI cards (60 books, average price £35.00, catalogue value £2,100.16), a top-5 most expensive table, a books-per-star-rating table with share bars, and the start of the 60-row table." width="560"></p>

<details>
  <summary>Table of Contents</summary>
  <ol>
    <li><a href="#pipeline">The pipeline</a></li>
    <li><a href="#run">Run it (under 5 minutes)</a></li>
    <li><a href="#api">API</a></li>
    <li><a href="#sql">The aggregation SQL</a></li>
    <li><a href="#pdf">The page-break trap</a></li>
    <li><a href="#proof">Proof: POST → download, and the double click</a></li>
    <li><a href="#wait">Stage 4: feel the wait</a></li>
    <li><a href="#idempotency">Stage 5: ask twice, get one</a></li>
    <li><a href="#extras">Extras</a></li>
    <li><a href="#stretch">Stretch goals</a></li>
    <li><a href="#tests">Tests</a></li>
    <li><a href="#structure">Repository structure</a></li>
    <li><a href="#about">About</a></li>
  </ol>
</details>

## 🧭 The pipeline <a name="pipeline"></a>

| Move | What it does | Where |
|---|---|---|
| **Query** | Four aggregation queries turn 60 rows into totals, a top 5 and a grouped breakdown | [`report_data.py`](report_data.py) |
| **Render** | An HTML template + those numbers → headless Chromium `page.pdf()` → A4 PDF | [`render.py`](render.py) |
| **Store** | The PDF goes to `reports/<id>.pdf`; only its **path** goes in the `reports` table | [`main.py`](main.py), [`db.py`](db.py) |
| **Serve** | `GET /reports/<id>/file` streams the file from disk; every other endpoint returns a few bytes of JSON | [`main.py`](main.py) |

**Dataset: Option B, the bookstore.** [`data/books.json`](data/books.json) holds the 60 schema-validated records from
my A9 scraper (books.toscrape.com, catalogue pages 1–3). [`seed.py`](seed.py) loads them into `report.db` → `books(id,
title, price, rating, url)`. It starts with `DELETE FROM books`, so running it twice still leaves exactly 60 rows.

`reports/` and `report.db` are git-ignored: they are products, and the seed script is their recipe.

<p align="right">(<a href="#readme-top">back to top</a>)</p>

## 🚀 Run it (under 5 minutes) <a name="run"></a>

Needs Python 3.10+. Everything is free; Playwright downloads Chromium (~1 min).

```bash
git clone https://github.com/azizulabedinazmi/FlyRank_BE-08-PDF-Report-Generator.git
cd FlyRank_BE-08-PDF-Report-Generator
python -m venv .venv
# Windows: .venv\Scripts\activate      macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
playwright install chromium

python seed.py                          # SELECT COUNT(*) FROM books -> 60
python report_data.py                   # Stage 2: prints the report object as JSON
python render.py                        # Stage 3: writes reports/test.pdf (3 pages)
uvicorn main:app --port 8000            # Stage 4+: the API
```

In a second terminal:

```bash
curl -i http://localhost:8000/health                       # 200 {"status":"ok"}
time curl -i -X POST http://localhost:8000/reports         # 201 + {"id":1,...,"file":"/reports/1/file"}
curl -o my-report.pdf http://localhost:8000/reports/1/file # a real 3-page PDF
```

The interactive docs are at <http://localhost:8000/docs>. Run the tests with `pytest`.

<p align="right">(<a href="#readme-top">back to top</a>)</p>

## 🔌 API <a name="api"></a>

| Method & path | Answer |
|---|---|
| `GET /health` | `200 {"status": "ok"}` |
| `POST /reports` | Runs query → render → store in the request. `201` + `{id, status, file, ...}` when it made a new PDF, `200` + the **same id** when today's report already exists |
| `POST /reports` `{"force": true}` | Skips the once-per-day check and always makes a new report (`201`) |
| `POST /reports` `{"min_rating": 4}` | Extra: only books rated 4★+ (1–5, else `422`). Each filter has its own once-per-day slot |
| `POST /reports` `{"background": true}` | Stretch: `202` + id in ~20 ms with `status: "pending"`; the PDF is made after the response |
| `GET /reports` | Extra: every report, newest first, with its link |
| `GET /reports/{id}` | The bookkeeping row: `status` (`pending` / `done` / `failed`), date, filter, `file` link. Unknown id → `404` |
| `GET /reports/{id}/file` | The PDF itself, served from disk with a readable filename such as `bookstore-report-2026-11-28.pdf`. Unknown or unfinished → `404` |

<p align="right">(<a href="#readme-top">back to top</a>)</p>

## 🧮 The aggregation SQL <a name="sql"></a>

Pasted from [`report_data.py`](report_data.py). `:min_rating` defaults to 1, which means every book.

```sql
-- 1. Totals: number of books, average price (+ total catalogue value)
SELECT COUNT(*)              AS total_books,
       ROUND(AVG(price), 2)  AS avg_price,
       ROUND(SUM(price), 2)  AS catalogue_value
FROM books
WHERE rating >= :min_rating;

-- 2. Top 5 most expensive books
SELECT title, price, rating
FROM books
WHERE rating >= :min_rating
ORDER BY price DESC
LIMIT 5;

-- 3. Number of books per star rating
SELECT rating,
       COUNT(*)             AS books,
       ROUND(AVG(price), 2) AS avg_price
FROM books
WHERE rating >= :min_rating
GROUP BY rating
ORDER BY rating DESC;

-- 4. Every book, for the long table at the end of the PDF
SELECT id, title, price, rating
FROM books
WHERE rating >= :min_rating
ORDER BY title;
```

The numbers check out against the data: 60 books, average £35.00, catalogue value £2,100.16. The per-rating counts
(14 + 10 + 13 + 8 + 15) add up to 60, and the most expensive book (£57.31) is also the maximum of the long table. The
tests assert all of this.

<p align="right">(<a href="#readme-top">back to top</a>)</p>

## 📄 The page-break trap <a name="pdf"></a>

The long "Every book" table runs across three A4 pages. Two lines of print CSS in [`render.py`](render.py) stop it from
slicing rows and repeat the header:

```css
thead { display: table-header-group; }                 /* header repeats on every page */
tr    { break-inside: avoid; page-break-inside: avoid; } /* never cut a row in half */
```

The footer ("Page 1 of 3") comes from Playwright's `footer_template`. Page 2 starts with the repeated header, and the
three-line "Foolproof Preserving…" row stays in one piece:

<p align="center"><img src="docs/page2.png" alt="Page 2 of the report: the table header row is repeated at the top, followed by rows 6 to 34, with multi-line titles kept whole." width="420"></p>

<p align="right">(<a href="#readme-top">back to top</a>)</p>

## ✅ Proof: POST → download, and the double click <a name="proof"></a>

Real output from one session, copied from [`docs/proof.txt`](docs/proof.txt). Port 8000 was busy on my machine, so
the capture ran on 8010; the commands below say 8000, which is what you would type.

```text
$ python seed.py
SELECT COUNT(*) FROM books -> 60
$ time curl -i -X POST http://localhost:8000/reports
HTTP/1.1 201 Created
content-type: application/json

{"id":1,"status":"done","created_at":"2026-11-28T07:00:38+00:00","report_date":"2026-11-28","min_rating":1,"forced":false,"trigger":"api","file":"/reports/1/file"}
real	0m0.890s

$ curl -o my-report.pdf http://localhost:8000/reports/1/file
HTTP 200, application/pdf, 76181 bytes
$ curl -i http://localhost:8000/reports/999
HTTP/1.1 404 Not Found
{"detail":"report not found"}

# double-click proof: two identical POSTs fired at the same moment
$ curl -X POST .../reports -d {"min_rating": 4} & curl -X POST .../reports -d {"min_rating": 4} & wait
{"id":2,"status":"done",...,"min_rating":4,"forced":false,"file":"/reports/2/file"}  <- 201
{"id":2,"status":"done",...,"min_rating":4,"forced":false,"file":"/reports/2/file"}  <- 200
$ ls reports/
1.pdf
2.pdf
$ curl -X POST .../reports -d {"force": true}
{"id":3,"status":"done",...,"forced":true,"file":"/reports/3/file"}  <- 201
$ ls reports/
1.pdf
2.pdf
3.pdf
```

Two rapid POSTs got the same id, and `reports/` gained exactly one file. `force: true` made a new id and a new file.

<p align="right">(<a href="#readme-top">back to top</a>)</p>

## ⏳ Stage 4: feel the wait <a name="wait"></a>

With a warm machine `POST /reports` holds the request for about **0.7–1.0 s** (the first one after start-up takes
**~1.9 s**), and most of that is launching Chromium, not SQL.

> **When would I move this out of the request?** As soon as one report can take longer than about a second, or more
> than one user can click at once. Rendering holds a lock, so concurrent requests queue behind each other, and a
> request that takes seconds can time out at a proxy or be retried by an impatient user. That is where the background
> job (stretch below) pays off.

**Big-table experiment (extra).** `python seed.py --big 5000` seeds 5,000 synthetic rows. The PDF grew to **181 pages**
and the POST took **1.3–2.0 s** instead of 0.7–1.0 s. The cost grows with the data, while the fixed cost of starting a
browser is paid on every request. Neither is visible to the database, and both block the caller, which is why this
work belongs in a job once it is real traffic.

<p align="right">(<a href="#readme-top">back to top</a>)</p>

## 🔁 Stage 5: ask twice, get one <a name="idempotency"></a>

`POST /reports` first looks for a non-forced report with the same day and filter. If one exists it returns that id with
`200`, and a new PDF is made only when there is none (`201`). Three layers make it hold under a real double click:

1. A `threading.Lock` makes "check, then insert" one step inside the process.
2. A **partial unique index**, `UNIQUE (report_date, min_rating) WHERE forced = 0 AND status != 'failed'`, is the
   backstop in the database itself if two processes race.
3. A render lock makes the second request wait for the first PDF, so it never gets a link to a file that is not
   written yet. A failed render is marked `failed` and frees the slot, so a retry can succeed.

> **What the check protects against:** a double-clicked button, a client retry after a timeout, or a cron job firing
> next to a manual request. Each would otherwise produce a second identical PDF and a second row for the same day.
> **Where a missing check costs money:** if "generate" also emailed the report to customers, a double click would send
> every customer the same email twice. That spends the email provider's quota, gets the sender marked as spam, and
> costs customer trust. The same mistake in invoicing would bill people twice.

<p align="right">(<a href="#readme-top">back to top</a>)</p>

## ✨ Extras <a name="extras"></a>

- **Make it pretty:** brand colours, KPI cards, star ratings, share bars and a repeating "Page X of Y" footer, all in
  print CSS.
- **Parameterized report:** `{"min_rating": 4}` → only books rated 4★+; validated as 1–5 (`422` otherwise).
- **Control panel:** `GET /reports` lists every report with its link.
- **Nice filenames:** downloads arrive as `bookstore-report-2026-11-28.pdf` (`…-4plus.pdf` for a filtered one). On
  disk they stay `reports/<id>.pdf`.
- **Big-table experiment:** `seed.py --big 5000`, results in [Stage 4](#wait).

<p align="right">(<a href="#readme-top">back to top</a>)</p>

## 🧗 Stretch goals <a name="stretch"></a>

**Bring in A7 (background job).** `POST /reports {"background": true}` claims the row and answers `202` with
`status: "pending"` in ~20 ms. FastAPI `BackgroundTasks` then runs query → render → store after the response, and
`GET /reports/{id}` moves to `done` with a link a moment later (see the end of [`docs/proof.txt`](docs/proof.txt)). The
once-per-day rule still applies. I used FastAPI's in-process `BackgroundTasks` here rather than Inngest, which I used
in [BE-09](https://github.com/azizulabedinazmi/FlyRank_BE-09-AI-Decision-Flow); the shape (202 → pending → done) is the
same, but there are no durable retries.

> **What got better and what got more complex?** The user gets an answer instantly and can do other things while the
> PDF is made. In return there is a third state (`pending`), a `failed` state that someone has to look at, and a client
> that has to poll. If the process dies mid-render, the job is lost; a real queue such as Inngest would retry it.

**Cron it.** On start-up the app runs an APScheduler job on `0 8 * * 1` (Mondays 08:00, server time), using the same
claim → render path, so a cron run and a manual POST on the same day still make one report. Set `REPORT_CRON="* * * * *"`
to watch it fire within a minute, or `REPORT_SCHEDULER=off` to disable it.

> I found a real bug while testing it. APScheduler's `CronTrigger.from_crontab("0 8 * * 1")` scheduled the first run
> for **Tuesday** 1 December, because APScheduler numbers weekdays from 0 = Monday while crontab uses 0 = Sunday.
> `crontab_trigger()` in `main.py` translates weekday numbers to names (`mon`), and a test pins "Monday 08:00".
>
> **What happens to Monday's report if the server was down at 08:00?** If the server comes back within an hour,
> `misfire_grace_time=3600` lets the job still run. After that it is skipped: the scheduler keeps its jobs in memory,
> so nothing remembers the missed run. The next `POST /reports` still produces that day's report. A persistent job
> store or Inngest would catch it up.

**Email it** (Mailpit) and **the AI rematch** (bonus Stage 7) are not done in this submission.

<p align="right">(<a href="#readme-top">back to top</a>)</p>

## 🧪 Tests <a name="tests"></a>

```bash
pytest          # 15 passed
```

[`tests/test_report.py`](tests/test_report.py) gives each test its own temporary `report.db` and `reports/`. The tests
cover every checkpoint: health, seeding twice → 60, aggregations that add up, the filter, page-break CSS + repeated
`<thead>`, `POST` → `201` → a real PDF of ≥2 pages, `404`s, the same-day `200` with the same id, **two concurrent POSTs
→ one file**, `force`, background `202` → `done`, the Monday-not-Tuesday cron, and an idempotent cron job.

<p align="right">(<a href="#readme-top">back to top</a>)</p>

## 🗂️ Repository structure <a name="structure"></a>

| Path | Purpose |
|---|---|
| `main.py` | FastAPI app: endpoints, idempotent claim, render job, background mode, cron scheduler |
| `report_data.py` | Stage 2: the four aggregation queries and `get_report_data()` |
| `render.py` | Stage 3: HTML template + print CSS → Playwright `page.pdf()` |
| `db.py` | SQLite schema (`books`, `reports`, the once-per-day unique index) and connection helper |
| `seed.py` | Loads the 60 A9 books; safe to run twice; `--big N` for the experiment |
| `data/books.json` | The input dataset from my A9 scraper |
| `tests/` | 15 end-to-end tests |
| `docs/` | `page1.png`, `page2.png` (made by `make_screenshots.py`), `proof.txt` (the captured session) |
| `reports/`, `report.db` | Generated at run time, **git-ignored** |

<p align="right">(<a href="#readme-top">back to top</a>)</p>

## 👋 About <a name="about"></a>

Built by **Azizul Abedin Azmi**, Machine Learning Intern at [FlyRank AI](https://www.flyrank.ai/), as assignment
**BE-08: PDF report generator** of the Backend AI Engineering track of the [FlyRank AI Internship](https://internship.flyrank.ai/).
Earlier in this track: [FlyRank_BE-01](https://github.com/azizulabedinazmi/FlyRank_BE-01) (CRUD API → Postgres in
Docker) · [FlyRank_BE-03](https://github.com/azizulabedinazmi/FlyRank_BE-03) (Supabase auth) ·
[FlyRank_A9-Scraper](https://github.com/azizulabedinazmi/FlyRank_A9-Scraper) (the data source for this report) ·
[FlyRank_BE-09](https://github.com/azizulabedinazmi/FlyRank_BE-09-AI-Decision-Flow) (AI decision flow).

[![FlyRank verified](https://img.shields.io/badge/FlyRank_verified-FR--D1--A84A9--AB526-1A7A4A?style=for-the-badge)](https://internship.flyrank.ai/verify?id=FR-D1-A84A9-AB526&first_name=Azizul)

[LinkedIn](https://www.linkedin.com/in/azizulabedin/) · [Portfolio](https://azizulabedinazmi.netlify.app/) · MIT License

<p align="right">(<a href="#readme-top">back to top</a>)</p>
