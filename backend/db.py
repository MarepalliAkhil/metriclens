"""Database layer: connection handling, schema, semantic base views, helpers."""
import json
import os
import sqlite3
from datetime import datetime, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_DB = os.path.join(ROOT, "data", "metriclens.db")

# ---------------------------------------------------------------- schema
SCHEMA = """
CREATE TABLE IF NOT EXISTS roles (
  id INTEGER PRIMARY KEY, name TEXT UNIQUE NOT NULL, description TEXT, permissions TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS users (
  id INTEGER PRIMARY KEY, email TEXT UNIQUE NOT NULL, name TEXT NOT NULL,
  password_hash TEXT NOT NULL, role_id INTEGER NOT NULL REFERENCES roles(id),
  is_active INTEGER NOT NULL DEFAULT 1, created_at TEXT NOT NULL, last_login TEXT
);
CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);

-- semantic layer ----------------------------------------------------
CREATE TABLE IF NOT EXISTS metrics (
  id INTEGER PRIMARY KEY, key TEXT UNIQUE NOT NULL, name TEXT UNIQUE NOT NULL,
  description TEXT, business_definition TEXT,
  base TEXT NOT NULL CHECK (base IN ('orders','activity')),
  expression TEXT NOT NULL, filter_sql TEXT, time_window_days INTEGER,
  aggregation TEXT, unit TEXT NOT NULL DEFAULT 'number',
  dimensions TEXT, owner TEXT, version INTEGER NOT NULL DEFAULT 1,
  created_by INTEGER REFERENCES users(id), created_at TEXT NOT NULL, updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS metric_versions (
  id INTEGER PRIMARY KEY, metric_id INTEGER NOT NULL REFERENCES metrics(id) ON DELETE CASCADE,
  version INTEGER NOT NULL, expression TEXT NOT NULL, filter_sql TEXT, time_window_days INTEGER,
  change_note TEXT, changed_by TEXT, created_at TEXT NOT NULL, UNIQUE(metric_id, version)
);
CREATE TABLE IF NOT EXISTS dashboards (
  id INTEGER PRIMARY KEY, name TEXT UNIQUE NOT NULL, description TEXT, category TEXT,
  owner TEXT, created_at TEXT NOT NULL, updated_at TEXT NOT NULL
);
-- a metric as *this dashboard* defines it (the "local definition")
CREATE TABLE IF NOT EXISTS dashboard_metrics (
  id INTEGER PRIMARY KEY, dashboard_id INTEGER NOT NULL REFERENCES dashboards(id) ON DELETE CASCADE,
  metric_id INTEGER NOT NULL REFERENCES metrics(id) ON DELETE CASCADE,
  expression TEXT NOT NULL, filter_sql TEXT, time_window_days INTEGER,
  created_at TEXT NOT NULL, UNIQUE(dashboard_id, metric_id)
);
CREATE TABLE IF NOT EXISTS business_rules (
  id INTEGER PRIMARY KEY, difference_type TEXT UNIQUE NOT NULL, label TEXT NOT NULL,
  severity TEXT NOT NULL CHECK (severity IN ('low','medium','high')),
  verdict TEXT NOT NULL CHECK (verdict IN ('inconsistent','review')), description TEXT
);

-- data ---------------------------------------------------------------
CREATE TABLE IF NOT EXISTS data_sources (
  id INTEGER PRIMARY KEY, dataset TEXT UNIQUE NOT NULL, name TEXT NOT NULL, table_name TEXT NOT NULL,
  purpose TEXT, row_count INTEGER NOT NULL DEFAULT 0, last_file TEXT, last_loaded_at TEXT
);
CREATE TABLE IF NOT EXISTS uploaded_datasets (
  id INTEGER PRIMARY KEY, dataset TEXT NOT NULL, filename TEXT NOT NULL, mode TEXT NOT NULL,
  rows_total INTEGER, rows_loaded INTEGER, rows_rejected INTEGER, duplicates_removed INTEGER,
  missing_cells INTEGER, quality_score REAL, status TEXT NOT NULL, report_json TEXT,
  uploaded_by TEXT, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS data_lineage (
  id INTEGER PRIMARY KEY, upload_id INTEGER REFERENCES uploaded_datasets(id) ON DELETE CASCADE,
  dataset TEXT NOT NULL, stage TEXT NOT NULL, description TEXT, rows_in INTEGER, rows_out INTEGER,
  processed_at TEXT NOT NULL
);

-- analysis results ---------------------------------------------------
CREATE TABLE IF NOT EXISTS divergence_results (
  id INTEGER PRIMARY KEY, run_id TEXT NOT NULL, dashboard_metric_id INTEGER, dashboard_id INTEGER,
  metric_id INTEGER, dashboard_name TEXT, metric_name TEXT, status TEXT NOT NULL, severity TEXT,
  original_sql TEXT, normalized_sql TEXT, canonical_sql TEXT, differences_json TEXT,
  recommendation TEXT, local_value REAL, canonical_value REAL, impact_pct REAL, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS reconciliation_results (
  id INTEGER PRIMARY KEY, run_id TEXT NOT NULL, dashboard_metric_id INTEGER, dashboard_id INTEGER,
  metric_id INTEGER, dashboard_name TEXT, metric_name TEXT, expected REAL, actual REAL,
  difference REAL, pct_difference REAL, tolerance_pct REAL, status TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS activity_logs (
  id INTEGER PRIMARY KEY, user_name TEXT, action TEXT NOT NULL, entity TEXT, detail TEXT, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS notifications (
  id INTEGER PRIMARY KEY, type TEXT NOT NULL, title TEXT NOT NULL, message TEXT,
  severity TEXT NOT NULL DEFAULT 'info', is_read INTEGER NOT NULL DEFAULT 0, created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS ix_dm_dashboard ON dashboard_metrics(dashboard_id);
CREATE INDEX IF NOT EXISTS ix_dm_metric ON dashboard_metrics(metric_id);
CREATE INDEX IF NOT EXISTS ix_mv_metric ON metric_versions(metric_id);
CREATE INDEX IF NOT EXISTS ix_div_run ON divergence_results(run_id);
CREATE INDEX IF NOT EXISTS ix_rec_run ON reconciliation_results(run_id);
CREATE INDEX IF NOT EXISTS ix_log_created ON activity_logs(created_at);
CREATE INDEX IF NOT EXISTS ix_notif_read ON notifications(is_read);
CREATE INDEX IF NOT EXISTS ix_lineage_ds ON data_lineage(dataset);

-- the six business datasets --------------------------------------------
CREATE TABLE IF NOT EXISTS sales (order_id TEXT, product_id TEXT, customer_id TEXT, amount REAL, date TEXT);
CREATE TABLE IF NOT EXISTS orders (order_id TEXT, customer_id TEXT, order_status TEXT, order_date TEXT);
CREATE TABLE IF NOT EXISTS customers (customer_id TEXT, name TEXT, registration_date TEXT, country TEXT);
CREATE TABLE IF NOT EXISTS refunds (refund_id TEXT, order_id TEXT, refund_amount REAL, refund_date TEXT);
CREATE TABLE IF NOT EXISTS user_activity (user_id TEXT, activity_date TEXT, event_type TEXT);
CREATE TABLE IF NOT EXISTS products (product_id TEXT, product_name TEXT, category TEXT, price REAL);
CREATE INDEX IF NOT EXISTS ix_sales_order ON sales(order_id);
CREATE INDEX IF NOT EXISTS ix_orders_order ON orders(order_id);
CREATE INDEX IF NOT EXISTS ix_refunds_order ON refunds(order_id);
CREATE INDEX IF NOT EXISTS ix_customers_id ON customers(customer_id);
CREATE INDEX IF NOT EXISTS ix_products_id ON products(product_id);
CREATE INDEX IF NOT EXISTS ix_act_date ON user_activity(activity_date);
CREATE INDEX IF NOT EXISTS ix_act_date_user ON user_activity(activity_date, user_id);
"""

# Semantic base views. Metrics are defined over these two "semantic models" so
# that every dashboard resolves column names (order_amount, refund_amount ...)
# the same way. Business rules baked in here:
#   * a refund is attributed to the first line of its order only, so multi-line
#     orders never double count it
#   * reference data (customers, products) is de-duplicated before joining
ORDERS_MODEL_SQL = """
SELECT s.order_id, s.product_id, s.customer_id,
       s.amount AS order_amount,
       CASE WHEN s.rn = 1 THEN COALESCE(r.refund_amount, 0) ELSE 0 END AS refund_amount,
       o.order_status,
       COALESCE(o.order_date, s.date) AS order_date,
       c.country, p.category, p.product_name
FROM (SELECT order_id, product_id, customer_id, amount, date,
             ROW_NUMBER() OVER (PARTITION BY order_id ORDER BY rowid) AS rn FROM sales) s
LEFT JOIN (SELECT order_id, MAX(order_status) AS order_status, MIN(order_date) AS order_date
           FROM orders GROUP BY order_id) o ON o.order_id = s.order_id
LEFT JOIN (SELECT order_id, SUM(refund_amount) AS refund_amount
           FROM refunds GROUP BY order_id) r ON r.order_id = s.order_id
LEFT JOIN (SELECT customer_id, MAX(country) AS country FROM customers GROUP BY customer_id) c
       ON c.customer_id = s.customer_id
LEFT JOIN (SELECT product_id, MAX(category) AS category, MAX(product_name) AS product_name
           FROM products GROUP BY product_id) p ON p.product_id = s.product_id
"""


def _drop(conn, name):
    kind = conn.execute("SELECT type FROM sqlite_master WHERE name=?", (name,)).fetchone()
    if kind:
        conn.execute(f"DROP {kind[0].upper()} {name}")


def refresh_models(conn):
    """Materialise the semantic base models. Business rules baked in here:
       * a refund is attributed to the first line of its order only, so multi-line orders never double count it
       * reference data (customers, products) is de-duplicated before joining
    Rebuilt once after every data change, so metric queries read a ready, indexed table."""
    _drop(conn, "orders_v")
    conn.execute("CREATE TABLE orders_v AS " + ORDERS_MODEL_SQL)
    conn.execute("CREATE INDEX ix_ov_date ON orders_v(order_date)")
    conn.execute("CREATE INDEX ix_ov_status ON orders_v(order_status)")
    _drop(conn, "activity_v")
    conn.execute("CREATE VIEW activity_v AS SELECT user_id, activity_date, event_type FROM user_activity")


BASES = {
    "orders": {"view": "orders_v", "date": "order_date", "label": "Orders & Revenue model",
               "columns": ["order_id", "product_id", "customer_id", "order_amount", "refund_amount",
                           "order_status", "order_date", "country", "category", "product_name"],
               "sources": ["sales", "orders", "refunds", "customers", "products"]},
    "activity": {"view": "activity_v", "date": "activity_date", "label": "User Activity model",
                 "columns": ["user_id", "activity_date", "event_type"],
                 "sources": ["user_activity"]},
}

DATASET_LABELS = {
    "sales": ("Sales", "sales", "Revenue calculation"),
    "orders": ("Orders", "orders", "Order analytics"),
    "customers": ("Customers", "customers", "Customer analytics"),
    "refunds": ("Refunds", "refunds", "Revenue consistency"),
    "user_activity": ("User Activity", "user_activity", "Active user calculations"),
    "products": ("Products", "products", "Product analytics"),
}

DEFAULT_RULES = [
    # type, label, severity, verdict, description
    ("refund_handling", "Refund handling differs", "high", "inconsistent",
     "Refunds are included or excluded differently from the centralised definition."),
    ("missing_term", "Calculation component missing", "high", "inconsistent",
     "The dashboard formula omits an aggregate the semantic layer uses."),
    ("extra_term", "Extra calculation component", "medium", "inconsistent",
     "The dashboard formula adds an aggregate the semantic layer does not use."),
    ("aggregation_function", "Aggregation method differs", "high", "inconsistent",
     "Same column, different aggregation (e.g. SUM vs AVG)."),
    ("distinct_count", "COUNT vs COUNT DISTINCT", "medium", "inconsistent",
     "Duplicates are counted differently."),
    ("column_mismatch", "Different column aggregated", "high", "inconsistent",
     "The dashboard aggregates a different column."),
    ("formula_structure", "Formula structure differs", "high", "inconsistent",
     "Same aggregates combined with different operators or order."),
    ("missing_filter", "Filter missing", "medium", "inconsistent",
     "The semantic layer applies a filter the dashboard does not."),
    ("extra_filter", "Extra filter", "medium", "inconsistent",
     "The dashboard applies a filter the semantic layer does not."),
    ("filter_value", "Filter condition differs", "medium", "inconsistent",
     "Same column filtered with a different condition."),
    ("date_filter", "Date filter differs", "medium", "inconsistent",
     "The dashboard restricts dates differently from the semantic layer."),
    ("time_window", "Time window differs", "medium", "inconsistent",
     "Rolling window length differs (e.g. 7 vs 30 days)."),
    ("rounding", "Rounding applied", "low", "review",
     "Only rounding differs - confirm that this is intentional."),
    ("parse_error", "Definition could not be parsed", "medium", "review",
     "The expression is not valid and needs manual review."),
]

DEFAULT_SETTINGS = {
    "recon_tolerance_pct": "0.5",
    "impact_high_pct": "5",
    "impact_medium_pct": "1",
    "quality_alert_score": "85",
}

ROLE_DEFS = [
    ("admin", "Full access including user management",
     ["read", "run", "export", "dashboard_write", "metric_write", "ingest", "rules", "users"]),
    ("data_engineer", "Defines metrics, loads data and tunes rules",
     ["read", "run", "export", "dashboard_write", "metric_write", "ingest", "rules"]),
    ("analyst", "Runs analyses, manages dashboards, exports reports",
     ["read", "run", "export", "dashboard_write"]),
    ("viewer", "Read-only access", ["read"]),
]


def now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def connect(path=None):
    path = path or os.environ.get("METRICLENS_DB", DEFAULT_DB)
    try:
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    except OSError as exc:                     # unreachable storage is reported as a DB outage (HTTP 503)
        raise sqlite3.OperationalError(f"cannot open database path: {exc}")
    conn = sqlite3.connect(path, timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db(conn):
    conn.executescript(SCHEMA)
    if conn.execute("SELECT type FROM sqlite_master WHERE name='orders_v'").fetchone() is None \
            or conn.execute("SELECT type FROM sqlite_master WHERE name='orders_v'").fetchone()[0] == "view":
        refresh_models(conn)
    for name, desc, perms in ROLE_DEFS:
        conn.execute("INSERT OR IGNORE INTO roles(name, description, permissions) VALUES (?,?,?)",
                     (name, desc, json.dumps(perms)))
    for t, label, sev, verdict, desc in DEFAULT_RULES:
        conn.execute("INSERT OR IGNORE INTO business_rules(difference_type,label,severity,verdict,description)"
                     " VALUES (?,?,?,?,?)", (t, label, sev, verdict, desc))
    for k, v in DEFAULT_SETTINGS.items():
        conn.execute("INSERT OR IGNORE INTO settings(key,value) VALUES (?,?)", (k, v))
    for ds, (name, table, purpose) in DATASET_LABELS.items():
        conn.execute("INSERT OR IGNORE INTO data_sources(dataset,name,table_name,purpose) VALUES (?,?,?,?)",
                     (ds, name, table, purpose))
    conn.commit()


def rows(conn, sql, params=()):
    return [dict(r) for r in conn.execute(sql, params).fetchall()]


def one(conn, sql, params=()):
    r = conn.execute(sql, params).fetchone()
    return dict(r) if r else None


def get_setting(conn, key, default=None):
    r = conn.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
    return r["value"] if r else default


def log_activity(conn, user, action, entity="", detail=""):
    conn.execute("INSERT INTO activity_logs(user_name,action,entity,detail,created_at) VALUES (?,?,?,?,?)",
                 (user or "system", action, entity, detail, now()))


def notify(conn, ntype, title, message="", severity="info"):
    conn.execute("INSERT INTO notifications(type,title,message,severity,created_at) VALUES (?,?,?,?,?)",
                 (ntype, title, message, severity, now()))
