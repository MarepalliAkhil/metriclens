"""
Metric divergence detection engine.

For every (dashboard, metric) pair the engine compares the dashboard's *local*
definition with the *centralised* definition in the semantic layer:

  1. parse both definitions into ASTs and normalise them (sqlexpr.norm)
  2. extract features: aggregates, additive terms, filter predicates, window
  3. diff the features -> typed differences (refund handling, COUNT vs COUNT
     DISTINCT, SUM vs AVG, missing/extra filters, date filters, windows ...)
  4. map each difference type to a severity + verdict through the configurable
     `business_rules` table
  5. evaluate both definitions on the live data to measure the numeric impact,
     which can escalate the severity (impact thresholds are settings)
  6. store the result with a recommendation ("use the centralised definition")
"""
import json
import uuid
from collections import Counter

from . import sqlexpr as sx
from . import semantic
from .db import BASES, get_setting, log_activity, notify, now, rows

SEV_ORDER = {"low": 1, "medium": 2, "high": 3}


def _fmt_agg(a):
    func, distinct, arg = a
    return f"{func}({'DISTINCT ' if distinct else ''}{arg})"


def analyze(base, expression, filter_sql, window_days):
    """Normalised features of one definition."""
    e_ast, f_ast = semantic.validate_definition(base, expression, filter_sql)
    ne = sx.norm(e_ast)
    nf = sx.norm(f_ast) if f_ast is not None else None
    return {
        "norm_expr": sx.render(ne),
        "norm_filter": sx.render(nf) if nf is not None else "",
        "aggs": sx.aggregates(ne),
        "terms": sx.additive_terms(ne),
        "conj": sx.conjuncts(nf),
        "window": int(window_days) if window_days else None,
        "rounded": sx.uses_round(e_ast),
    }


def _is_date_col(cols, base):
    return BASES[base]["date"] in cols


def compare(base, local, canon):
    """Return the list of typed differences between two definitions' features."""
    diffs = []

    # ---- aggregates ------------------------------------------------------
    lc, cc = Counter(local["aggs"]), Counter(canon["aggs"])
    l_only = list((lc - cc).elements())
    c_only = list((cc - lc).elements())
    # pair up unmatched aggregates that touch the same column
    for la in list(l_only):
        mate = next((ca for ca in c_only if ca[2] == la[2]), None)
        if mate:
            l_only.remove(la); c_only.remove(mate)
            if la[0] == "COUNT" and mate[0] == "COUNT":
                diffs.append(_d("distinct_count",
                                f"Dashboard uses {_fmt_agg(la)}, the semantic layer uses {_fmt_agg(mate)}. "
                                "Duplicate rows (e.g. multi-line orders) are counted differently.",
                                _fmt_agg(la), _fmt_agg(mate)))
            elif la[0] != mate[0]:
                diffs.append(_d("aggregation_function",
                                f"Dashboard aggregates with {la[0]}, the semantic layer with {mate[0]} "
                                f"on the same column ({la[2]}).", _fmt_agg(la), _fmt_agg(mate)))
            else:
                diffs.append(_d("distinct_count",
                                f"DISTINCT handling differs for {la[2]}.", _fmt_agg(la), _fmt_agg(mate)))
    # same function, different column
    for la in list(l_only):
        mate = next((ca for ca in c_only if ca[0] == la[0] and ca[1] == la[1]), None)
        if mate:
            l_only.remove(la); c_only.remove(mate)
            diffs.append(_d("column_mismatch",
                            f"Dashboard aggregates column '{la[2]}', the semantic layer uses '{mate[2]}'.",
                            _fmt_agg(la), _fmt_agg(mate)))
    for ca in c_only:
        if "refund" in ca[2]:
            diffs.append(_d("refund_handling",
                            f"Refund exclusion: the dashboard does not apply {_fmt_agg(ca)} "
                            "although the semantic layer does.", "(absent)", _fmt_agg(ca)))
        else:
            diffs.append(_d("missing_term",
                            f"The dashboard omits {_fmt_agg(ca)} which the semantic layer includes.",
                            "(absent)", _fmt_agg(ca)))
    for la in l_only:
        if "refund" in la[2]:
            diffs.append(_d("refund_handling",
                            f"Dashboard applies {_fmt_agg(la)} but the semantic layer does not.",
                            _fmt_agg(la), "(absent)"))
        else:
            diffs.append(_d("extra_term",
                            f"The dashboard adds {_fmt_agg(la)} which is not in the semantic layer.",
                            _fmt_agg(la), "(absent)"))

    # ---- same aggregates but different arithmetic ---------------------------
    if not diffs and local["norm_expr"] != canon["norm_expr"]:
        diffs.append(_d("formula_structure",
                        "The same aggregates are combined differently (operators, signs or order of operations).",
                        local["norm_expr"], canon["norm_expr"]))

    # ---- rounding (informational) -------------------------------------------
    if local["rounded"] != canon["rounded"]:
        diffs.append(_d("rounding", "Rounding is applied in only one of the two definitions.",
                        "ROUND(...)" if local["rounded"] else "no rounding",
                        "ROUND(...)" if canon["rounded"] else "no rounding"))

    # ---- filters -----------------------------------------------------------------
    lf, cf = dict(local["conj"]), dict(canon["conj"])
    l_missing = [(s, c) for s, c in canon["conj"] if s not in lf]
    l_extra = [(s, c) for s, c in local["conj"] if s not in cf]
    for s_c, cols_c in list(l_missing):
        mate = next(((s_l, cols_l) for s_l, cols_l in l_extra if cols_l == cols_c), None)
        if mate:
            l_missing.remove((s_c, cols_c)); l_extra.remove(mate)
            kind = "date_filter" if _is_date_col(cols_c, base) else "filter_value"
            diffs.append(_d(kind, f"Filter on {', '.join(cols_c)} differs: dashboard uses "
                                  f"'{mate[0]}', semantic layer uses '{s_c}'.", mate[0], s_c))
    for s, cols in l_missing:
        kind = "date_filter" if _is_date_col(cols, base) else "missing_filter"
        diffs.append(_d(kind, f"Dashboard does not apply the filter '{s}' required by the semantic layer.",
                        "(absent)", s))
    for s, cols in l_extra:
        kind = "date_filter" if _is_date_col(cols, base) else "extra_filter"
        diffs.append(_d(kind, f"Dashboard applies the extra filter '{s}' that the semantic layer does not.",
                        s, "(absent)"))

    # ---- rolling window ------------------------------------------------------------
    if local["window"] != canon["window"]:
        def w(x): return f"last {x} days" if x else "all time"
        diffs.append(_d("time_window",
                        f"Time window differs: dashboard uses {w(local['window'])}, "
                        f"the semantic layer uses {w(canon['window'])}.", w(local["window"]), w(canon["window"])))
    return diffs


def _d(dtype, detail, local, canonical):
    return {"type": dtype, "detail": detail, "local": local, "canonical": canonical}


def _impact_severity(pct, conn):
    hi = float(get_setting(conn, "impact_high_pct", 5))
    med = float(get_setting(conn, "impact_medium_pct", 1))
    if pct is None:
        return None
    return "high" if abs(pct) >= hi else "medium" if abs(pct) >= med else None


def evaluate_pair(conn, metric, dm, rules):
    """Full divergence analysis for one dashboard-metric against its metric."""
    base = metric["base"]
    canon_sql = semantic.full_sql(base, metric["expression"], metric["filter_sql"], metric["time_window_days"])
    result = {
        "dashboard_metric_id": dm["id"], "dashboard_id": dm["dashboard_id"], "metric_id": metric["id"],
        "dashboard_name": dm["dashboard_name"], "metric_name": metric["name"],
        "canonical_sql": canon_sql, "differences": [], "severity": None, "impact_pct": None,
        "local_value": None, "canonical_value": None,
    }
    try:
        local = analyze(base, dm["expression"], dm["filter_sql"], dm["time_window_days"])
        canon = analyze(base, metric["expression"], metric["filter_sql"], metric["time_window_days"])
    except sx.SQLParseError as exc:
        # malformed SQL must never crash a run - it becomes a "needs review" finding
        rule = rules["parse_error"]
        result.update(status="needs_review", severity=rule["severity"],
                      original_sql=f"{dm['expression']}" + (f" WHERE {dm['filter_sql']}" if dm["filter_sql"] else ""),
                      normalized_sql="(could not be normalised)",
                      differences=[_d("parse_error", f"Definition could not be parsed: {exc}", dm["expression"], "-")],
                      recommendation=f"Fix the SQL, or replace it with the centralised {metric['name']} definition.")
        return result

    result["original_sql"] = semantic.full_sql(base, dm["expression"], dm["filter_sql"], dm["time_window_days"])
    result["normalized_sql"] = _normalized_sql(base, local)
    result["canonical_normalized"] = _normalized_sql(base, canon)
    diffs = compare(base, local, canon)
    result["differences"] = diffs

    # numeric impact on live data
    try:
        lv = semantic.evaluate(conn, base, dm["expression"], dm["filter_sql"], dm["time_window_days"])
        cv = semantic.evaluate(conn, base, metric["expression"], metric["filter_sql"], metric["time_window_days"])
        result["local_value"], result["canonical_value"] = lv, cv
        if lv is not None and cv is not None:
            result["impact_pct"] = 0.0 if cv == lv else (100.0 if cv == 0 else (lv - cv) / abs(cv) * 100)
    except Exception:
        pass

    if not diffs:
        result.update(status="consistent", severity=None,
                      recommendation="No action needed - definition matches the semantic layer"
                                     + (" (written differently but equivalent after normalisation)."
                                        if semantic_text_differs(dm, metric) else "."))
        return result

    sev, verdicts = "low", set()
    for d in diffs:
        rule = rules.get(d["type"], {"severity": "medium", "verdict": "inconsistent", "label": d["type"]})
        d["severity"], d["label"], d["verdict"] = rule["severity"], rule["label"], rule["verdict"]
        verdicts.add(rule["verdict"])
        if SEV_ORDER[rule["severity"]] > SEV_ORDER[sev]:
            sev = rule["severity"]
    imp = _impact_severity(result["impact_pct"], conn)
    if "inconsistent" in verdicts and imp and SEV_ORDER[imp] > SEV_ORDER[sev]:
        sev = imp
    result["severity"] = sev
    result["status"] = "inconsistent" if "inconsistent" in verdicts else "needs_review"
    result["recommendation"] = (
        f"Replace this dashboard's {metric['name']} with the centralised definition "
        f"(v{metric['version']}): {canon['norm_expr']}"
        + (f" WHERE {canon['norm_filter']}" if canon["norm_filter"] else "")
        + (f", last {canon['window']} days" if canon["window"] else "") + ".")
    return result


def semantic_text_differs(dm, metric):
    return (dm["expression"].strip() != metric["expression"].strip()
            or (dm["filter_sql"] or "").strip() != (metric["filter_sql"] or "").strip())


def _normalized_sql(base, f):
    out = f"SELECT {f['norm_expr']}\nFROM {BASES[base]['view']}"
    wh = []
    if f["norm_filter"]:
        wh.append(f["norm_filter"])
    if f["window"]:
        wh.append(f"{BASES[base]['date']} within last {f['window']} days of data")
    if wh:
        out += "\nWHERE " + "\n  AND ".join(wh)
    return out


def load_rules(conn):
    return {r["difference_type"]: r for r in rows(conn, "SELECT * FROM business_rules")}


def usage_rows(conn, dashboard_id=None):
    sql = ("SELECT dm.*, d.name AS dashboard_name FROM dashboard_metrics dm "
           "JOIN dashboards d ON d.id = dm.dashboard_id")
    params = ()
    if dashboard_id:
        sql += " WHERE dm.dashboard_id=?"
        params = (dashboard_id,)
    return rows(conn, sql + " ORDER BY d.name, dm.id", params)


def run_detection(conn, user="system", metric_id=None, quiet=False):
    """Run detection for all dashboard-metric pairs. Persists and returns the results."""
    rules = load_rules(conn)
    run_id = uuid.uuid4().hex[:12]
    ts = now()
    metrics = {m["id"]: m for m in rows(conn, "SELECT * FROM metrics")}
    out = []
    for dm in usage_rows(conn):
        m = metrics.get(dm["metric_id"])
        if not m or (metric_id and m["id"] != metric_id):
            continue
        r = evaluate_pair(conn, m, dm, rules)
        conn.execute(
            "INSERT INTO divergence_results(run_id,dashboard_metric_id,dashboard_id,metric_id,dashboard_name,"
            "metric_name,status,severity,original_sql,normalized_sql,canonical_sql,differences_json,"
            "recommendation,local_value,canonical_value,impact_pct,created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (run_id, dm["id"], dm["dashboard_id"], m["id"], dm["dashboard_name"], m["name"], r["status"],
             r["severity"], r.get("original_sql"), r.get("normalized_sql"), r["canonical_sql"],
             json.dumps(r["differences"]), r["recommendation"], r["local_value"], r["canonical_value"],
             r["impact_pct"], ts))
        out.append(r)
    inconsistent = [r for r in out if r["status"] == "inconsistent"]
    review = [r for r in out if r["status"] == "needs_review"]
    summary = {"run_id": run_id, "checked": len(out), "consistent": len(out) - len(inconsistent) - len(review),
               "inconsistent": len(inconsistent), "needs_review": len(review),
               "high": sum(1 for r in inconsistent if r["severity"] == "high")}
    log_activity(conn, user, "divergence.run", "divergence",
                 f"{summary['checked']} definitions checked, {summary['inconsistent']} inconsistent")
    if not quiet and inconsistent:
        notify(conn, "inconsistency", f"{len(inconsistent)} inconsistent metric definitions detected",
               f"{summary['high']} high severity. Open Divergence Detection to review.",
               "critical" if summary["high"] else "warning")
    conn.commit()
    return summary


def latest_run_id(conn):
    r = conn.execute("SELECT run_id FROM divergence_results ORDER BY id DESC LIMIT 1").fetchone()
    return r["run_id"] if r else None


def hydrate(row):
    row = dict(row)
    row["differences"] = json.loads(row.pop("differences_json") or "[]")
    return row
