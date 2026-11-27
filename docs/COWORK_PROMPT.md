# Cowork prompt — MetricLens

**Project title:** MetricLens — Semantic Layer & Metric Consistency Platform
*(Business Intelligence Semantic Layers with Metric Definition Consistency)*

Paste this into Cowork / Antigravity (add your original master prompt's stack: React+Vite, FastAPI, PostgreSQL, SQLGlot if you need that exact stack):

---
Act as a senior full-stack engineer, data engineer and UI designer. Build **MetricLens – Semantic Layer & Metric Consistency Platform**, a complete working web application (frontend, backend, database, APIs, tests), not a mockup.

**Core idea.** Business metrics are defined once in a semantic layer. Users upload six CSV datasets; every dashboard recalculates from the data, shows each metric's definition beside its value, and the system detects dashboards that define the same metric differently.

**Datasets (CSV upload, validated with pandas)**
| Dataset | Columns | Purpose |
|---|---|---|
| Sales | order_id, product_id, customer_id, amount, date | Revenue |
| Orders | order_id, customer_id, order_status, order_date | Order analytics |
| Customers | customer_id, name, registration_date, country | Customer analytics |
| Refunds | refund_id, order_id, refund_amount, refund_date | Revenue consistency |
| User Activity | user_id, activity_date, event_type | Active users |
| Products | product_id, product_name, category, price | Product analytics |

**Must-have behaviour**
1. *Dashboards flex on data load:* after any upload/append, KPIs, charts, divergence results and reconciliation refresh automatically and a before→after KPI summary is shown. Empty-state UI when no data.
2. *Ingestion:* file/type validation, column auto-detect, schema validation, preview, missing-value + duplicate detection, quality score, replace/append modes, import history, rejected-row reasons.
3. *Semantic layer:* CRUD metrics (SQL expression, filter, rolling window, unit, owner, dimensions), versioning with change notes, details page with associated dashboards; Revenue = SUM(order_amount) − SUM(refund_amount), Active Users = COUNT(DISTINCT user_id) over 30 days, Total Orders = COUNT(DISTINCT order_id), AOV = Revenue / Orders.
4. *Divergence engine (the differentiator):* parse SQL (SQLGlot or own AST), normalise, compare aggregates/filters/joins/time windows against the semantic layer, typed differences, configurable business-rule severities, numeric impact on live data, recommendation = centralised definition. Seed inconsistent dashboards for: refunds included vs excluded; 7- vs 30-day active users; COUNT vs COUNT DISTINCT; different date filters; SUM vs AVG. No hardcoded comparisons.
5. *Comparison page* (original SQL, normalised SQL, centralised definition, difference, status, severity, correction; green/red/yellow; search + filters), *reconciliation* (expected, actual, difference, %, pass/fail, history), *lineage* graph Source → Ingestion → Processing → Semantic Layer → Metric → Dashboard from real records, *reports* (consistency, divergence, quality, reconciliation, lineage, dashboard performance) exportable to CSV and PDF, notifications + activity log.
6. *Auth:* register/login, hashed passwords, JWT, protected routes, roles Admin / Data Engineer / Analyst / Viewer enforced on the API and reflected in the UI.

**Design.** Enterprise SaaS look (Datadog/Power BI feel): dark-navy sidebar, light-grey canvas, blue→violet accent, rounded cards, KPI tiles with sparklines, area/line/bar/donut charts with tooltips, light + dark mode, responsive. Main dashboard: Total/Consistent/Inconsistent metrics, Total dashboards, Data-quality score, Reconciliation errors, Consistency %, revenue and active-user trends, dashboard comparison, revenue-by-dashboard vs semantic layer, recent inconsistencies, recent activity, system health.

**Pages (19):** Login, Register, Main Dashboard, Semantic Layer, Create Metric, Metric Details, Dashboard Management, Dashboard Details, Divergence Detection, Metric Comparison, Data Ingestion, Data Quality, Data Lineage, Reconciliation, Reports, Notifications, Activity Logs, Profile, Settings.

**Quality bar.** Real DB-backed APIs only (no hardcoded values), loading/error/success states, form validation, tests (unit, API, ingestion, divergence, reconciliation, negative cases: invalid CSV, missing columns, duplicates, malformed SQL, unauthorised, DB failure). After each phase run tests and fix. Finish with exact run commands and a README. Do not mark anything done unless it works.
---
