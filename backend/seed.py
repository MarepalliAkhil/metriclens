"""First-run seed: roles/users, centralised metrics, dashboards with deliberately divergent definitions,
and the sample CSVs (loaded through the real ingestion pipeline)."""
import os

from . import divergence, ingest, recon
from .auth import hash_password
from .db import ROOT, init_db, log_activity, now, rows

OWNER_FIN, OWNER_DATA, OWNER_GROWTH = "Finance Ops", "Data Platform", "Growth Analytics"
NOT_CANCELLED = "order_status <> 'cancelled'"

# key, name, description, business definition, base, expression, filter, window, aggregation, unit, dims, owner
METRICS = [
    ("revenue", "Revenue", "Net revenue after refunds.",
     "Net revenue = value of all non-cancelled orders minus refunds issued against them.",
     "orders", "SUM(order_amount) - SUM(refund_amount)", NOT_CANCELLED, None, "SUM", "currency",
     "country, category, order_status", OWNER_FIN),
    ("gross_sales", "Gross Sales", "Order value before refunds.",
     "Value of all non-cancelled order lines before refunds.",
     "orders", "SUM(order_amount)", NOT_CANCELLED, None, "SUM", "currency", "country, category", OWNER_FIN),
    ("total_orders", "Total Orders", "Distinct non-cancelled orders.",
     "Number of distinct orders. Multi-line orders count once.",
     "orders", "COUNT(DISTINCT order_id)", NOT_CANCELLED, None, "COUNT DISTINCT", "number",
     "country, order_status", OWNER_DATA),
    ("aov", "Average Order Value", "Net revenue per order.",
     "Net revenue divided by the number of distinct non-cancelled orders.",
     "orders", "(SUM(order_amount) - SUM(refund_amount)) / COUNT(DISTINCT order_id)", NOT_CANCELLED, None,
     "RATIO", "currency", "country, category", OWNER_FIN),
    ("refund_amount", "Refund Amount", "Total value refunded.",
     "Sum of all refunds issued against orders.",
     "orders", "SUM(refund_amount)", None, None, "SUM", "currency", "country, category", OWNER_FIN),
    ("refund_rate", "Refund Rate", "Refunded share of gross sales.",
     "Refund amount as a percentage of gross sales for non-cancelled orders.",
     "orders", "SUM(refund_amount) / SUM(order_amount)", NOT_CANCELLED, None, "RATIO", "percent",
     "country, category", OWNER_FIN),
    ("unique_customers", "Unique Customers", "Customers with at least one order.",
     "Distinct customers with at least one non-cancelled order.",
     "orders", "COUNT(DISTINCT customer_id)", NOT_CANCELLED, None, "COUNT DISTINCT", "number", "country", OWNER_GROWTH),
    ("cancellation_rate", "Cancellation Rate", "Share of orders cancelled.",
     "Cancelled orders divided by all distinct orders.",
     "orders", "1.0 * COUNT(DISTINCT CASE WHEN order_status = 'cancelled' THEN order_id END) / COUNT(DISTINCT order_id)",
     None, None, "RATIO", "percent", "country", OWNER_DATA),
    ("active_users", "Active Users", "Users with any activity in the last 30 days.",
     "Distinct users (customers and guests) with at least one event in the trailing 30 days of data.",
     "activity", "COUNT(DISTINCT user_id)", None, 30, "COUNT DISTINCT", "number", "event_type", OWNER_GROWTH),
    ("purchase_events", "Purchase Events", "Purchase events in the last 30 days.",
     "Number of purchase events recorded in the trailing 30 days of data.",
     "activity", "COUNT(*)", "event_type = 'purchase'", 30, "COUNT", "number", "event_type", OWNER_GROWTH),
]

# dashboard -> (description, category, owner, [(metric key, local expression, local filter, local window)])
# Local definitions marked  # <-- are the intentional inconsistencies used for the demo scenarios.
C = "same"           # use the centralised definition verbatim
DASHBOARDS = {
    "Sales Dashboard": ("Daily sales performance for the commercial team.", "Commercial", "Sales Ops", [
        ("revenue", "SUM(order_amount)", NOT_CANCELLED, None),                                  # S1 refunds ignored
        ("total_orders", "COUNT(order_id)", NOT_CANCELLED, None),                               # S3 COUNT vs DISTINCT
        ("aov", C, C, None), ("unique_customers", C, C, None)]),
    "Marketing Dashboard": ("Campaign and engagement reporting.", "Growth", "Marketing", [
        ("active_users", "COUNT(DISTINCT user_id)", None, 7),                                   # S2 7-day window
        ("purchase_events", C, C, 30),
        ("revenue", "SUM(order_amount) - SUM(refund_amount)", "order_status = 'completed'", None)]),  # filter differs
    "Customer Analytics Dashboard": ("Customer base, retention and engagement.", "Growth", "Customer Insights", [
        ("active_users", C, C, 30),
        ("unique_customers", "COUNT(DISTINCT customer_id)", None, None),                        # missing filter
        ("revenue", "COALESCE(SUM(order_amount),0) - COALESCE(SUM(refund_amount),0)", "order_status != 'cancelled'", None)]),  # equivalent
    "Finance Dashboard": ("Revenue, refunds and margin reporting.", "Finance", "Finance Ops", [
        ("revenue", "ROUND(SUM(order_amount) - SUM(refund_amount), 2)", NOT_CANCELLED, None),   # rounding -> review
        ("gross_sales", C, C, None), ("refund_amount", C, C, None), ("refund_rate", C, C, None),
        ("aov", "AVG(order_amount)", NOT_CANCELLED, None)]),                                    # S5 aggregation
    "Operations Dashboard": ("Fulfilment and order-flow monitoring.", "Operations", "Operations", [
        ("total_orders", "COUNT(DISTINCT order_id)", NOT_CANCELLED, 90),                        # window differs
        ("cancellation_rate", C, C, None),
        ("revenue", "SUM(order_amount) - SUM(refund_amount)",
         "order_status <> 'cancelled' AND order_date >= '2026-01-01'", None)]),                 # S4 date filter
}

USERS = [("admin@metriclens.io", "Avery Admin", "Admin@123", "admin"),
         ("engineer@metriclens.io", "Dana Engineer", "Demo@1234", "data_engineer"),
         ("analyst@metriclens.io", "Alex Analyst", "Demo@1234", "analyst"),
         ("viewer@metriclens.io", "Vic Viewer", "Demo@1234", "viewer")]


def seed_reference(conn):
    """Users, metrics, dashboards. Idempotent."""
    init_db(conn)
    if conn.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 0:
        for email, name, pw, role in USERS:
            rid = conn.execute("SELECT id FROM roles WHERE name=?", (role,)).fetchone()[0]
            conn.execute("INSERT INTO users(email,name,password_hash,role_id,created_at) VALUES (?,?,?,?,?)",
                         (email, name, hash_password(pw), rid, now()))
    if conn.execute("SELECT COUNT(*) FROM metrics").fetchone()[0] == 0:
        ts = now()
        for (key, name, desc, bdef, base, expr, flt, win, agg, unit, dims, owner) in METRICS:
            conn.execute(
                "INSERT INTO metrics(key,name,description,business_definition,base,expression,filter_sql,time_window_days,"
                "aggregation,unit,dimensions,owner,version,created_by,created_at,updated_at) "
                "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (key, name, desc, bdef, base, expr, flt, win, agg, unit, dims, owner,
                 2 if key == "revenue" else 1, 1, ts, ts))
            mid = conn.execute("SELECT id FROM metrics WHERE key=?", (key,)).fetchone()[0]
            if key == "revenue":
                conn.execute("INSERT INTO metric_versions(metric_id,version,expression,filter_sql,time_window_days,"
                             "change_note,changed_by,created_at) VALUES (?,?,?,?,?,?,?,?)",
                             (mid, 1, "SUM(order_amount)", flt, None, "Initial definition (gross, before refunds)",
                              "Avery Admin", ts))
            conn.execute("INSERT INTO metric_versions(metric_id,version,expression,filter_sql,time_window_days,"
                         "change_note,changed_by,created_at) VALUES (?,?,?,?,?,?,?,?)",
                         (mid, 2 if key == "revenue" else 1, expr, flt, win,
                          "Finance policy: net revenue must subtract refunds" if key == "revenue" else "Initial definition",
                          "Avery Admin", ts))
        mm = {m["key"]: m for m in rows(conn, "SELECT * FROM metrics")}
        for dname, (desc, cat, owner, uses) in DASHBOARDS.items():
            conn.execute("INSERT INTO dashboards(name,description,category,owner,created_at,updated_at) VALUES (?,?,?,?,?,?)",
                         (dname, desc, cat, owner, ts, ts))
            did = conn.execute("SELECT id FROM dashboards WHERE name=?", (dname,)).fetchone()[0]
            for key, expr, flt, win in uses:
                m = mm[key]
                conn.execute("INSERT INTO dashboard_metrics(dashboard_id,metric_id,expression,filter_sql,time_window_days,"
                             "created_at) VALUES (?,?,?,?,?,?)",
                             (did, m["id"], m["expression"] if expr == C else expr,
                              m["filter_sql"] if flt == C else flt,
                              m["time_window_days"] if win is None and expr == C else win, ts))
        log_activity(conn, "system", "system.seed", "platform", "Seeded demo metrics and dashboards")
    conn.commit()


def load_sample_data(conn, folder="base", user="system"):
    """Load one of the sample folders through the normal ingestion pipeline.
    Returns {datasets: [reports], kpi_changes: [...], reconciliation: {...}}."""
    from . import semantic
    path = os.path.join(ROOT, "sample_data", folder)
    mode = "replace" if folder == "base" else "append"
    before = semantic.kpi_snapshot(conn)
    reports = []
    for name in ["products", "customers", "orders", "sales", "refunds", "user_activity"]:
        f = os.path.join(path, f"{name}.csv")
        if os.path.exists(f):
            with open(f, "rb") as fh:
                reports.append(ingest.load(conn, fh.read(), f"{name}.csv", name, mode=mode, user=user, refresh=False))
    divergence.run_detection(conn, user=user, quiet=True)
    rec = recon.run_reconciliation(conn, user=user)
    after = semantic.kpi_snapshot(conn)
    return {"datasets": reports, "reconciliation": rec,
            "kpi_changes": [{"key": k, "before": before.get(k), "after": after.get(k)} for k in after]}


def seed_all(conn):
    """Metric definitions and dashboards only. The six datasets start EMPTY: the user loads them from
    the Data Ingestion page (use the files in big_datasets/ or sample_data/)."""
    seed_reference(conn)
    if conn.execute("SELECT COUNT(*) FROM divergence_results").fetchone()[0] == 0:
        divergence.run_detection(conn, quiet=True)
    if conn.execute("SELECT COUNT(*) FROM reconciliation_results").fetchone()[0] == 0:
        recon.run_reconciliation(conn)
        conn.execute("DELETE FROM notifications")            # nothing to alert about before data exists
    conn.commit()
