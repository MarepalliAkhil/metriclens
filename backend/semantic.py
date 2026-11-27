"""Semantic layer: metric validation and evaluation against the base views."""
from . import sqlexpr as sx
from .db import BASES, rows


def allowed_columns(base):
    if base not in BASES:
        raise sx.SQLParseError(f"Unknown base model '{base}'. Use one of: {', '.join(BASES)}")
    return set(BASES[base]["columns"])


def validate_definition(base, expression, filter_sql):
    """Parse and validate. Returns (expr_ast, filter_ast). Raises SQLParseError."""
    cols = allowed_columns(base)
    return sx.validate_expression(expression, cols), sx.validate_filter(filter_sql, cols)


def full_sql(base, expression, filter_sql, window_days):
    """Human-readable SQL for a definition (rendered from the AST, never raw input)."""
    meta = BASES[base]
    e, f = validate_definition(base, expression, filter_sql)
    where = []
    if f is not None:
        where.append(sx.render(f))
    if window_days:
        where.append(f"{meta['date']} within last {int(window_days)} days of data")
    out = f"SELECT {sx.render(e)}\nFROM {meta['view']}"
    if where:
        out += "\nWHERE " + "\n  AND ".join(where)
    return out


def _build_query(base, expression, filter_sql, window_days, group_by_month=False, extra_where=None):
    meta = BASES[base]
    e, f = validate_definition(base, expression, filter_sql)
    view, dcol = meta["view"], meta["date"]
    where, params = [], []
    if f is not None:
        where.append(sx.render(f))
    if window_days:
        # window is anchored on the newest date in the data, so that sample or
        # historical datasets keep producing meaningful rolling-window values
        where.append(f"{dcol} > date((SELECT MAX({dcol}) FROM {view}), ?)")
        params.append(f"-{int(window_days)} days")
    if extra_where:
        where.append(extra_where)
    w = (" WHERE " + " AND ".join(f"({x})" for x in where)) if where else ""
    if group_by_month:
        sql = (f"SELECT substr({dcol},1,7) AS period, {sx.render(e)} AS value FROM {view}{w} "
               f"GROUP BY period HAVING period IS NOT NULL AND period <> '' ORDER BY period")
    else:
        sql = f"SELECT {sx.render(e)} AS value FROM {view}{w}"
    return sql, params


def evaluate(conn, base, expression, filter_sql=None, window_days=None):
    """Value of one definition against current data (None if there is no data)."""
    sql, params = _build_query(base, expression, filter_sql, window_days)
    r = conn.execute(sql, params).fetchone()
    v = r["value"] if r else None
    return None if v is None else float(v)


def trend(conn, base, expression, filter_sql=None, months=None):
    """Monthly series of a definition (window ignored - the series *is* the window)."""
    sql, params = _build_query(base, expression, filter_sql, None, group_by_month=True)
    data = [{"period": r["period"], "value": float(r["value"] or 0)} for r in conn.execute(sql, params)]
    return data[-months:] if months else data


def breakdown(conn, base, expression, filter_sql, dimension, limit=8):
    """Metric split by a dimension (country, category, order_status ...)."""
    cols = allowed_columns(base)
    if dimension not in cols:
        raise sx.SQLParseError(f"Unknown dimension {dimension}")
    sql, params = _build_query(base, expression, filter_sql, None)
    sql = sql.replace("SELECT ", f"SELECT COALESCE({dimension}, 'Unknown') AS dim, ", 1)
    sql += " GROUP BY dim ORDER BY value DESC LIMIT ?"
    return [{"label": r["dim"], "value": float(r["value"] or 0)}
            for r in conn.execute(sql, params + [limit])]


def has_data(conn):
    n = conn.execute("SELECT (SELECT COUNT(*) FROM sales)+(SELECT COUNT(*) FROM user_activity)").fetchone()[0]
    return n > 0


def metric_row(conn, metric_id):
    r = conn.execute("SELECT * FROM metrics WHERE id=?", (metric_id,)).fetchone()
    return dict(r) if r else None


def canonical_value(conn, m):
    try:
        return evaluate(conn, m["base"], m["expression"], m["filter_sql"], m["time_window_days"])
    except Exception:
        return None


def kpi_snapshot(conn):
    """Canonical (semantic-layer) value of every metric, keyed by metric key."""
    out = {}
    for m in rows(conn, "SELECT * FROM metrics"):
        out[m["key"]] = canonical_value(conn, m)
    return out


def data_bounds(conn):
    r = conn.execute("SELECT MIN(order_date) a, MAX(order_date) b FROM orders_v").fetchone()
    r2 = conn.execute("SELECT MIN(activity_date) a, MAX(activity_date) b FROM activity_v").fetchone()
    return {"orders_from": r["a"], "orders_to": r["b"], "activity_from": r2["a"], "activity_to": r2["b"]}


# which uploaded dataset feeds each semantic-model column
COLUMN_SOURCE = {"order_id": "sales", "product_id": "sales", "customer_id": "sales", "order_amount": "sales",
                 "refund_amount": "refunds", "order_status": "orders", "order_date": "orders",
                 "country": "customers", "category": "products", "product_name": "products",
                 "user_id": "user_activity", "activity_date": "user_activity", "event_type": "user_activity"}


def metric_needs(m):
    """Datasets a metric definition depends on, derived from the columns its SQL actually uses."""
    cols = set(sx.columns_of(sx.parse(m["expression"])))
    if m.get("filter_sql"):
        cols |= set(sx.columns_of(sx.parse(m["filter_sql"])))
    if m.get("time_window_days"):
        cols.add(BASES[m["base"]]["date"])
    return sorted({COLUMN_SOURCE[c] for c in cols if c in COLUMN_SOURCE})


def readiness(conn):
    """Semantic-layer check: for every metric, are the datasets it needs loaded, and what is its value?"""
    loaded = {r["dataset"] for r in rows(conn, "SELECT dataset FROM data_sources WHERE row_count > 0")}
    out = []
    for m in rows(conn, "SELECT * FROM metrics ORDER BY name"):
        needs = metric_needs(m)
        missing = [d for d in needs if d not in loaded]
        out.append({"id": m["id"], "name": m["name"], "unit": m["unit"], "needs": needs, "missing": missing,
                    "ready": not missing, "value": None if missing else canonical_value(conn, m)})
    return {"loaded": sorted(loaded), "metrics": out, "ready": sum(1 for x in out if x["ready"]), "total": len(out)}
