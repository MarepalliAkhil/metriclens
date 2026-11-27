# Architecture

```
CSV upload ─► ingest.py (pandas: detect, validate, clean, dedupe, load) ─► 6 tables
                                                            │
                         semantic base views orders_v / activity_v (refund attribution, reference de-dup)
                                                            │
 metrics (centralised SQL, versions) ──► semantic.evaluate ◄── dashboard_metrics (local definitions)
                                                            │
              sqlexpr.py (tokenise → AST → whitelist → normalise → features)
                                                            │
        divergence.py (diff aggregates/filters/window + business_rules + live impact) ─► divergence_results
        recon.py (expected vs actual, tolerance) ─► reconciliation_results
        lineage.py, reports.py (CSV/PDF), notifications + activity_logs
                                                            │
                         Flask REST API (JWT, RBAC) ─► SPA (hash router, SVG charts)
```
* **Safety**: user SQL is never executed as text; it is parsed, validated against column/function whitelists, then re-rendered from the AST.
* **Divergence engine**: normalisation makes `a - b`, `-b + a`, `COALESCE(SUM(a),0)`, `!=` vs `<>` equivalent; differences are typed (refund_handling, distinct_count, aggregation_function, time_window, date_filter, …), classified by editable rules, and escalated by measured value impact.
* **Flex on load**: dashboards are live queries; after each import the engine re-runs divergence + reconciliation and stores a before/after KPI diff shown on the dashboard.
* **Tables**: users, roles, metrics, metric_versions, dashboards, dashboard_metrics (local definitions), business_rules, data_sources, uploaded_datasets, data_lineage, divergence_results, reconciliation_results, activity_logs, notifications, settings + the six data tables.
