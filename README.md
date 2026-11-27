---
title: MetricLens
emoji: 📊
colorFrom: green
colorTo: green
sdk: docker
app_port: 7860
pinned: false
short_description: BI semantic layer & metric consistency platform
---

# MetricLens — Semantic Layer & Metric Consistency Platform

Define each business metric once, detect where dashboards calculate it differently, reconcile the numbers on live data,
and watch every dashboard refresh the moment new data is loaded.

## Run it

**Windows (PowerShell)**
```powershell
cd metriclens
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python run.py
```

**macOS / Linux**
```bash
cd metriclens
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python run.py
```
Open **http://127.0.0.1:5000**: it lands on **Data Ingestion** with no data loaded and no login.
Select **at least 3 CSV files at once** in the upload box (Ctrl+click, or drag them in) — ideally all six files of
`big_datasets/pack1_2025/` in **Replace** mode. They are validated together, imported in dependency order, and the
**Semantic layer check** shows which metrics/graphs the loaded datasets support. Then upload all six files of
`big_datasets/pack2_2026/` in **Append** mode to watch every KPI move.
(Regenerate them with `python -m backend.bigdata`; `sample_data/` holds a smaller set plus invalid test files.)
To require sign-in again (e.g. for deployment) start with `METRICLENS_AUTH=on`; logins are then
`admin@metriclens.io / Admin@123` and `engineer@` / `analyst@` / `viewer@metriclens.io / Demo@1234`.

| Task | Command |
|---|---|
| Backend tests (49) | `python -m pytest tests -q` |
| Frontend tests | `node --test tests/frontend.test.mjs` |
| Rebuild minified JS/CSS after editing `frontend/js` or `frontend/css` (needs Node) | `npm install` then `npm run build` |
| Regenerate sample CSVs | `python -m backend.sampledata` |
| Reset to a fresh database | stop the server, delete `data/metriclens.db`, run `python run.py` |
| Different port | `set PORT=8000` (Windows) / `PORT=8000 python run.py` |

The prebuilt bundle in `frontend/dist/` is included, so Node is only needed if you change the frontend.

## Deploy (Hugging Face Spaces — free, 16 GB RAM)
1. Create a free account at huggingface.co → **New Space** → name `metriclens`, SDK **Docker** (Blank), hardware **CPU basic (free)**, Public.
2. Open the Space → **Files** → **Add file → Upload files**. Drag in everything inside this `metriclens` folder
   **except** `big_datasets/`, `data/` and `.venv/` (those stay on your PC). Commit.
3. The Space builds the Dockerfile (~3 min) and goes live at `https://<your-username>-metriclens.hf.space`.
4. Optional, under **Settings → Variables and secrets**: `METRICLENS_SITE_URL` (your public URL),
   `METRICLENS_SECRET` (any long random text), `METRICLENS_AUTH=on` to require sign-in.

Notes: free Spaces sleep after ~48 h without visits and their disk is not persistent, so uploaded data resets
when the Space restarts or rebuilds (the app always starts empty anyway). A 512 MB host (Render/Koyeb free) is
too small: importing a full six-file pack peaks at ~550 MB of RAM.

Any Docker host works the same way: `docker build -t metriclens . && docker run -p 7860:7860 metriclens`.

## Production / custom domain
| Variable | Purpose |
|---|---|
| `METRICLENS_SITE_URL=https://metriclens.yourdomain.com` | Canonical URLs, sitemap, Open Graph, JSON-LD use your domain |
| `METRICLENS_SECRET=<long random string>` | Fixed JWT signing secret |
| `METRICLENS_DB=/path/metriclens.db` | Database location |
| `METRICLENS_ORG_NAME`, `METRICLENS_ORG_STREET`, `METRICLENS_ORG_LOCALITY`, `METRICLENS_ORG_REGION`, `METRICLENS_ORG_POSTCODE`, `METRICLENS_ORG_COUNTRY`, `METRICLENS_ORG_PHONE` | Optional Organization / **LocalBusiness** schema (LocalBusiness is only emitted when you give a real address) |

Point your domain's DNS (A/CNAME record) at the host running the app and put it behind HTTPS (e.g. Nginx/Caddy reverse proxy to port 5000, or a PaaS such as Render/Railway). Change the demo passwords before going live.

## SEO & polish included
Clean URLs (`/dashboards/3`, no `#`), real HTTP 404 page, unique `<title>` + meta description + canonical per page, one `<h1>` per page,
breadcrumbs (visible + `BreadcrumbList` JSON-LD), `SoftwareApplication`/`WebSite` structured data, `/sitemap.xml`, `/robots.txt`, `/llms.txt`,
favicon (SVG/PNG/Apple touch), 1200×630 social share image with alt text, signed-in pages marked `noindex`,
one minified JS bundle (115 KB → 33 KB gzipped) with no source maps, gzip on all text responses.

## The demo in 2 minutes
1. **Main Dashboard** – KPIs, trends, consistency charts, all computed from the database.
2. **Dashboards** – each dashboard shows its values next to its own SQL definition; 8 of 18 definitions differ from the semantic layer (refunds ignored, COUNT vs COUNT DISTINCT, 7- vs 30-day window, date filter, SUM vs AVG…). Click a tile for the comparison and the recommended fix.
3. **Data Ingestion** – upload pack 2 in *Append* mode. Dirty rows are rejected and the dashboard shows KPIs before → after.
4. **Semantic Layer → Edit Revenue** – changing the SQL creates a new version and re-checks every dashboard automatically.
5. **Reports** – export any report as CSV or PDF.

## Datasets (CSV, required columns)
sales `order_id, product_id, customer_id, amount, date` · orders `order_id, customer_id, order_status, order_date` ·
customers `customer_id, name, registration_date, country` · refunds `refund_id, order_id, refund_amount, refund_date` ·
user_activity `user_id, activity_date, event_type` · products `product_id, product_name, category, price`.
`python -m backend.sampledata` regenerates `sample_data/` (base history, Nov-2026 increment, invalid test files).

## Tests
```bash
python -m pytest tests -q            # 49 backend/API/engine/negative/SEO tests
node --test tests/frontend.test.mjs  # frontend unit tests
```
Covers: SQL parsing & normalisation, all five divergence scenarios, malformed SQL, RBAC/unauthorised access, CSV validation (missing columns, bad dates, empty/binary files, duplicates, append idempotence), reconciliation, lineage, report export, DB outage (HTTP 503).

## Stack note
Built to run with no extra services: Flask + SQLite + pandas + a dependency-free JS frontend (SVG charts). The architecture maps 1:1 to
FastAPI/PostgreSQL/React (see `docs/architecture.md` and `docs/COWORK_PROMPT.md`).
"# metriclens" 
