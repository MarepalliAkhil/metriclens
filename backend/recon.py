"""Reconciliation: dashboard-reported value vs value of the centralised definition."""
import uuid

from . import semantic
from .divergence import usage_rows
from .db import get_setting, log_activity, notify, now, rows


def run_reconciliation(conn, user="system"):
    tol = float(get_setting(conn, "recon_tolerance_pct", 0.5))
    run_id = uuid.uuid4().hex[:12]
    ts = now()
    metrics = {m["id"]: m for m in rows(conn, "SELECT * FROM metrics")}
    passed = failed = 0
    for dm in usage_rows(conn):
        m = metrics.get(dm["metric_id"])
        if not m:
            continue
        try:
            expected = semantic.evaluate(conn, m["base"], m["expression"], m["filter_sql"], m["time_window_days"])
            actual = semantic.evaluate(conn, m["base"], dm["expression"], dm["filter_sql"], dm["time_window_days"])
        except Exception:
            expected = actual = None          # un-evaluable definitions fail reconciliation
        if expected is None or actual is None:
            diff = pct = None
            status = "fail"
        else:
            diff = actual - expected
            pct = 0.0 if diff == 0 else (100.0 if expected == 0 else diff / abs(expected) * 100)
            status = "pass" if abs(pct) <= tol else "fail"
        passed += status == "pass"
        failed += status == "fail"
        conn.execute(
            "INSERT INTO reconciliation_results(run_id,dashboard_metric_id,dashboard_id,metric_id,dashboard_name,"
            "metric_name,expected,actual,difference,pct_difference,tolerance_pct,status,created_at) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (run_id, dm["id"], dm["dashboard_id"], m["id"], dm["dashboard_name"], m["name"],
             expected, actual, diff, pct, tol, status, ts))
    summary = {"run_id": run_id, "total": passed + failed, "passed": passed, "failed": failed, "tolerance_pct": tol}
    log_activity(conn, user, "reconciliation.run", "reconciliation",
                 f"{passed} passed, {failed} failed (tolerance {tol}%)")
    if failed:
        notify(conn, "reconciliation", f"Reconciliation failed for {failed} dashboard metric(s)",
               f"{passed} of {passed + failed} checks passed at {tol}% tolerance.", "critical")
    conn.commit()
    return summary


def latest_run(conn):
    r = conn.execute("SELECT run_id FROM reconciliation_results ORDER BY id DESC LIMIT 1").fetchone()
    return r["run_id"] if r else None


def history(conn, limit=20):
    return rows(conn, "SELECT run_id, MIN(created_at) AS created_at, COUNT(*) AS total, "
                      "SUM(status='pass') AS passed, SUM(status='fail') AS failed, "
                      "ROUND(AVG(ABS(COALESCE(pct_difference,0))),3) AS avg_abs_pct "
                      "FROM reconciliation_results GROUP BY run_id ORDER BY MAX(id) DESC LIMIT ?", (limit,))
