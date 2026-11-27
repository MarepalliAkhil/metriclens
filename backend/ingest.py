"""CSV ingestion (pandas): detection, schema validation, cleaning, quality report, load."""
import io
import json

import pandas as pd

from . import semantic
from .db import DATASET_LABELS, log_activity, notify, now, refresh_models, rows

# required columns come straight from the project brief
DATASETS = {
    "sales": {"required": ["order_id", "product_id", "customer_id", "amount", "date"],
              "numeric": {"amount": "positive"}, "dates": ["date"],
              "not_null": ["order_id", "product_id", "customer_id", "amount", "date"], "key": None},
    "orders": {"required": ["order_id", "customer_id", "order_status", "order_date"],
               "numeric": {}, "dates": ["order_date"],
               "not_null": ["order_id", "order_date"], "key": ["order_id"]},
    "customers": {"required": ["customer_id", "name", "registration_date", "country"],
                  "numeric": {}, "dates": ["registration_date"],
                  "not_null": ["customer_id"], "key": ["customer_id"]},
    "refunds": {"required": ["refund_id", "order_id", "refund_amount", "refund_date"],
                "numeric": {"refund_amount": "positive"}, "dates": ["refund_date"],
                "not_null": ["refund_id", "order_id", "refund_amount"], "key": ["refund_id"]},
    "user_activity": {"required": ["user_id", "activity_date", "event_type"],
                      "numeric": {}, "dates": ["activity_date"],
                      "not_null": ["user_id", "activity_date", "event_type"], "key": None},
    "products": {"required": ["product_id", "product_name", "category", "price"],
                 "numeric": {"price": "non_negative"}, "dates": [],
                 "not_null": ["product_id"], "key": ["product_id"]},
}

ALIASES = {"activity": "user_activity", "user activity": "user_activity", "useractivity": "user_activity"}
MAX_ROWS = 2_000_000


class IngestError(ValueError):
    def __init__(self, message, status=422, **extra):
        super().__init__(message)
        self.status, self.extra = status, extra


def normalise_dataset_name(name):
    if not name:
        return None
    n = name.strip().lower().replace("-", "_")
    n = ALIASES.get(n, n)
    return n if n in DATASETS else None


def _clean_header(c):
    return str(c).strip().lower().replace(" ", "_").replace("-", "_").lstrip("﻿")


def read_csv(raw, filename):
    if not raw or not raw.strip():
        raise IngestError("The file is empty.")
    if not filename.lower().endswith((".csv", ".txt")):
        raise IngestError("Unsupported file type - please upload a .csv file.", status=415)
    if b"\x00" in raw[:4096]:
        raise IngestError("This does not look like a text CSV file (binary content detected).", status=415)
    try:
        df = pd.read_csv(io.BytesIO(raw), dtype=str, keep_default_na=False, na_values=[""],
                         encoding="utf-8-sig", skipinitialspace=True)
    except UnicodeDecodeError:
        try:
            df = pd.read_csv(io.BytesIO(raw), dtype=str, keep_default_na=False, na_values=[""],
                             encoding="latin-1", skipinitialspace=True)
        except Exception as exc:
            raise IngestError(f"Could not parse the CSV: {exc}")
    except pd.errors.EmptyDataError:
        raise IngestError("The file has no header or data.")
    except Exception as exc:
        raise IngestError(f"Could not parse the CSV: {exc}")
    if df.shape[1] == 0 or len(df) == 0:
        raise IngestError("The file contains a header but no data rows.")
    if len(df) > MAX_ROWS:
        raise IngestError(f"File too large ({len(df):,} rows, limit {MAX_ROWS:,}).", status=413)
    df.columns = [_clean_header(c) for c in df.columns]
    return df


def detect_dataset(columns):
    """Best-matching dataset for a list of column names."""
    cols = set(columns)
    scored = sorted(((len(cols & set(s["required"])) / len(s["required"]), n) for n, s in DATASETS.items()),
                    reverse=True)
    best_score, best = scored[0]
    return (best if best_score >= 0.6 else None), round(best_score, 2)


def validate_and_clean(df, dataset):
    """Returns (clean_df, report). Raises IngestError when the schema is unusable."""
    spec = DATASETS[dataset]
    missing = [c for c in spec["required"] if c not in df.columns]
    if missing:
        raise IngestError(
            f"Schema validation failed for '{dataset}': missing required column(s) {', '.join(missing)}.",
            missing_columns=missing, detected_columns=list(df.columns), required_columns=spec["required"])

    total = len(df)
    df = df[spec["required"]].copy()
    for c in df.columns:
        df[c] = df[c].astype("string").str.strip()
        df.loc[df[c].isin(["", "nan", "NaN", "NULL", "null", "None"]), c] = pd.NA

    missing_cells = {c: int(df[c].isna().sum()) for c in df.columns}
    reasons = {}
    bad = pd.Series(False, index=df.index)

    def flag(mask, reason):
        nonlocal bad
        mask = mask & ~bad
        if mask.any():
            reasons[reason] = reasons.get(reason, 0) + int(mask.sum())
            bad = bad | mask

    for c in spec["not_null"]:
        flag(df[c].isna(), f"missing required value in '{c}'")
    for c, rule in spec["numeric"].items():
        num = pd.to_numeric(df[c], errors="coerce").astype("float64")
        flag(df[c].notna() & num.isna(), f"non-numeric value in '{c}'")
        if rule == "positive":
            flag(num.notna() & (num <= 0), f"'{c}' must be greater than 0")
        elif rule == "non_negative":
            flag(num.notna() & (num < 0), f"'{c}' must not be negative")
        df[c] = num
    for c in spec["dates"]:
        parsed = pd.to_datetime(df[c], errors="coerce", format="mixed")
        flag(df[c].notna() & parsed.isna(), f"invalid date in '{c}'")
        df[c] = parsed.dt.strftime("%Y-%m-%d")
        df[c] = df[c].where(parsed.notna(), None)

    rejected_sample = df[bad].head(5).astype(object).where(df[bad].head(5).notna(), None).to_dict("records")
    clean = df[~bad].copy()
    dups = int(clean.duplicated().sum())
    clean = clean.drop_duplicates()
    key_dups = 0
    if spec["key"]:                       # same key, different content -> keep first, report
        key_dups = int(clean.duplicated(subset=spec["key"]).sum())
        clean = clean.drop_duplicates(subset=spec["key"], keep="first")

    n_cells = max(len(clean) * len(spec["required"]), 1)
    miss_clean = int(clean.isna().sum().sum())
    completeness = 1 - miss_clean / n_cells
    validity = len(clean) / max(total, 1)
    uniqueness = 1 - (dups + key_dups) / max(total, 1)
    score = round(100 * (0.4 * completeness + 0.3 * validity + 0.3 * uniqueness), 1)

    warnings = []
    if reasons:
        warnings.append(f"{int(bad.sum()):,} row(s) rejected for validation errors.")
    if dups:
        warnings.append(f"{dups:,} exact duplicate row(s) will be removed.")
    if key_dups:
        warnings.append(f"{key_dups:,} row(s) repeat an existing {'/'.join(spec['key'])} with different content and will be skipped.")
    if miss_clean:
        warnings.append(f"{miss_clean:,} missing value(s) in optional fields.")
    extra_cols = [c for c in df.columns if c not in spec["required"]]
    report = {
        "dataset": dataset, "rows_total": total, "rows_valid": len(clean), "rows_rejected": int(bad.sum()),
        "rejected_reasons": reasons, "rejected_sample": rejected_sample,
        "duplicates_removed": dups, "key_duplicates_skipped": key_dups,
        "missing_cells": missing_cells, "missing_total": miss_clean,
        "quality_score": score, "warnings": warnings, "extra_columns_ignored": extra_cols,
        "schema": [{"column": c, "expected": _expected_type(spec, c), "found": True,
                    "missing": missing_cells[c]} for c in spec["required"]],
    }
    return clean, report


def _expected_type(spec, col):
    if col in spec["numeric"]:
        return "number"
    if col in spec["dates"]:
        return "date (YYYY-MM-DD)"
    return "text"


def preview(conn, raw, filename, dataset=None):
    df = read_csv(raw, filename)
    detected, conf = detect_dataset(list(df.columns))
    ds = normalise_dataset_name(dataset) or detected
    if not ds:
        raise IngestError("Could not recognise this file as one of the six datasets "
                          "(sales, orders, customers, refunds, user_activity, products). Choose the dataset type.",
                          detected_columns=list(df.columns))
    clean, report = validate_and_clean(df, ds)
    report.update(filename=filename, detected_dataset=detected, detection_confidence=conf,
                  detected_columns=list(df.columns),
                  preview=clean.head(10).astype(object).where(clean.head(10).notna(), None).to_dict("records"))
    return clean, report


def load(conn, raw, filename, dataset=None, mode="replace", user="system", refresh=True, rebuild=True, prepared=None):
    """Validate and commit a CSV. Dashboards recompute automatically (they are live queries);
    stored analysis (divergence + reconciliation) is refreshed and a before/after KPI diff is returned."""
    from . import divergence, recon        # local import: avoid cycles
    if mode not in ("replace", "append"):
        raise IngestError("mode must be 'replace' or 'append'", status=400)
    clean, report = prepared if prepared else preview(conn, raw, filename, dataset)
    ds = report["dataset"]
    spec, table = DATASETS[ds], DATASET_LABELS[ds][1]
    before = semantic.kpi_snapshot(conn) if refresh else {}
    ts = now()

    existing_skipped = 0
    try:
        if mode == "replace":
            conn.execute(f"DELETE FROM {table}")
        else:
            keycols = spec["key"] or spec["required"]
            have = pd.read_sql_query(f"SELECT {', '.join(keycols)} FROM {table}", conn)
            seen = set(map(tuple, have.itertuples(index=False, name=None)))
            if seen:
                keep = [tuple(r) not in seen for r in clean[keycols].itertuples(index=False, name=None)]
                existing_skipped = len(keep) - sum(keep)
                clean = clean[keep]
        cols = spec["required"]
        recs = clean[cols].astype(object).where(clean[cols].notna(), None).values.tolist()
        conn.executemany(f"INSERT INTO {table}({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})", recs)
        if rebuild:
            refresh_models(conn)                  # rebuild the semantic base models from the new data
        invalidate_quality(conn)
        total_now = conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
        conn.execute("UPDATE data_sources SET row_count=?, last_file=?, last_loaded_at=? WHERE dataset=?",
                     (total_now, filename, ts, ds))
        report.update(rows_loaded=len(recs), existing_rows_skipped=existing_skipped, mode=mode, table_rows=total_now)
        cur = conn.execute(
            "INSERT INTO uploaded_datasets(dataset,filename,mode,rows_total,rows_loaded,rows_rejected,duplicates_removed,"
            "missing_cells,quality_score,status,report_json,uploaded_by,created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (ds, filename, mode, report["rows_total"], len(recs), report["rows_rejected"],
             report["duplicates_removed"] + report["key_duplicates_skipped"] + existing_skipped,
             report["missing_total"], report["quality_score"], "completed", json.dumps(report), user, ts))
        up_id = cur.lastrowid
        stages = [
            ("Source file", f"Received {filename}", report["rows_total"], report["rows_total"]),
            ("Schema validation", f"{len(spec['required'])} required columns present, types checked",
             report["rows_total"], report["rows_total"] - report["rows_rejected"]),
            ("Cleaning", "Whitespace trimmed, dates normalised to ISO, exact duplicates removed",
             report["rows_total"] - report["rows_rejected"], report["rows_valid"]),
            ("Load", f"{mode.title()} into table '{table}'", report["rows_valid"], len(recs)),
        ]
        for st, desc, a, b in stages:
            conn.execute("INSERT INTO data_lineage(upload_id,dataset,stage,description,rows_in,rows_out,processed_at)"
                         " VALUES (?,?,?,?,?,?,?)", (up_id, ds, st, desc, a, b, ts))
        log_activity(conn, user, "data.upload", ds, f"{filename}: {len(recs):,} rows loaded ({mode})")
        notify(conn, "upload", f"Data upload completed: {DATASET_LABELS[ds][0]}",
               f"{filename} - {len(recs):,} rows loaded, {report['rows_rejected']:,} rejected, "
               f"quality score {report['quality_score']}.", "success")
        if report["quality_score"] < float(rows(conn, "SELECT value FROM settings WHERE key='quality_alert_score'")[0]["value"]):
            notify(conn, "quality", f"Data quality issue detected in {DATASET_LABELS[ds][0]}",
                   f"Upload quality score {report['quality_score']} is below the alert threshold.", "warning")
        conn.commit()
    except Exception:
        conn.rollback()
        raise

    report["upload_id"] = up_id
    if rebuild:
        data_quality(conn)                        # pre-compute the quality cache so pages open instantly
    if refresh:
        # refresh stored analyses so every page reflects the new data
        divergence.run_detection(conn, user=user, quiet=True)
        report["reconciliation"] = recon.run_reconciliation(conn, user=user)
        after = semantic.kpi_snapshot(conn)
        report["kpi_changes"] = [{"key": k, "before": before.get(k), "after": after.get(k)} for k in after]
    return report


def clear_all_data(conn):
    for t in ("sales", "orders", "customers", "refunds", "user_activity", "products"):
        conn.execute(f"DELETE FROM {t}")
    refresh_models(conn)
    invalidate_quality(conn)
    conn.execute("UPDATE data_sources SET row_count=0, last_file=NULL, last_loaded_at=NULL")
    conn.commit()
    data_quality(conn)


def upload_history(conn, limit=100):
    out = rows(conn, "SELECT id,dataset,filename,mode,rows_total,rows_loaded,rows_rejected,duplicates_removed,"
                     "missing_cells,quality_score,status,uploaded_by,created_at FROM uploaded_datasets "
                     "ORDER BY id DESC LIMIT ?", (limit,))
    return out


# ------------------------------------------------------------------ live data quality
INTEGRITY = [
    ("sales", "customer_id", "customers", "customer_id", "Sales reference unknown customers"),
    ("sales", "product_id", "products", "product_id", "Sales reference unknown products"),
    ("refunds", "order_id", "orders", "order_id", "Refunds reference unknown orders"),
    ("orders", "order_id", "sales", "order_id", "Orders without any sales lines"),
]


def data_quality(conn):
    """Cached quality report; recomputed after any data change (load / clear)."""
    r = conn.execute("SELECT value FROM settings WHERE key='quality_cache'").fetchone()
    if r:
        return json.loads(r["value"])
    q = compute_data_quality(conn)
    conn.execute("INSERT OR REPLACE INTO settings(key,value) VALUES ('quality_cache', ?)", (json.dumps(q),))
    conn.commit()
    return q


def invalidate_quality(conn):
    conn.execute("DELETE FROM settings WHERE key='quality_cache'")


def compute_data_quality(conn):
    """Quality of the data currently in the six tables (not just of the last upload)."""
    datasets, issues = [], []
    for ds, spec in DATASETS.items():
        table = DATASET_LABELS[ds][1]
        cols = spec["required"]
        n = conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
        item = {"dataset": ds, "name": DATASET_LABELS[ds][0], "rows": n, "missing": {}, "missing_total": 0,
                "duplicate_rows": 0, "key_duplicates": 0, "invalid_rows": 0, "orphans": 0}
        if n == 0:
            item.update(score=None, completeness=None, uniqueness=None, validity=None)
            datasets.append(item)
            continue
        for c in cols:
            m = conn.execute(f"SELECT COUNT(*) FROM {table} WHERE {c} IS NULL OR TRIM(CAST({c} AS TEXT))=''").fetchone()[0]
            if m:
                item["missing"][c] = m
                item["missing_total"] += m
        grp = ", ".join(cols)
        item["duplicate_rows"] = conn.execute(
            f"SELECT COALESCE(SUM(c-1),0) FROM (SELECT COUNT(*) c FROM {table} GROUP BY {grp} HAVING c>1)").fetchone()[0]
        if spec["key"]:
            k = ", ".join(spec["key"])
            item["key_duplicates"] = max(conn.execute(
                f"SELECT COALESCE(SUM(c-1),0) FROM (SELECT COUNT(*) c FROM {table} GROUP BY {k} HAVING c>1)"
            ).fetchone()[0] - item["duplicate_rows"], 0)
        for c, rule in spec["numeric"].items():
            op = "<= 0" if rule == "positive" else "< 0"
            item["invalid_rows"] += conn.execute(f"SELECT COUNT(*) FROM {table} WHERE {c} {op}").fetchone()[0]
        for t, col, rt, rcol, msg in INTEGRITY:
            if t == table:
                o = conn.execute(f"SELECT COUNT(*) FROM {table} WHERE {col} IS NOT NULL AND {col} NOT IN "
                                 f"(SELECT {rcol} FROM {rt} WHERE {rcol} IS NOT NULL)").fetchone()[0]
                if o and (rt != "sales" or True):
                    item["orphans"] += o
                    issues.append({"dataset": ds, "severity": "medium" if o / n > 0.01 else "low",
                                   "issue": msg, "count": o})
        completeness = 1 - item["missing_total"] / (n * len(cols))
        uniqueness = 1 - (item["duplicate_rows"] + item["key_duplicates"]) / n
        validity = 1 - (item["invalid_rows"] + item["orphans"]) / n
        item.update(completeness=round(completeness * 100, 1), uniqueness=round(uniqueness * 100, 1),
                    validity=round(max(validity, 0) * 100, 1),
                    score=round(100 * (0.4 * completeness + 0.3 * uniqueness + 0.3 * max(validity, 0)), 1))
        for c, m in item["missing"].items():
            issues.append({"dataset": ds, "severity": "medium" if m / n > 0.02 else "low",
                           "issue": f"Missing values in '{c}'", "count": m})
        if item["duplicate_rows"]:
            issues.append({"dataset": ds, "severity": "medium" if item["duplicate_rows"] / n > 0.01 else "low",
                           "issue": "Exact duplicate rows", "count": item["duplicate_rows"]})
        if item["key_duplicates"]:
            issues.append({"dataset": ds, "severity": "medium", "issue": f"Repeated {'/'.join(spec['key'])} values",
                           "count": item["key_duplicates"]})
        if item["invalid_rows"]:
            issues.append({"dataset": ds, "severity": "high", "issue": "Invalid (non-positive) numeric values",
                           "count": item["invalid_rows"]})
        datasets.append(item)
    scored = [d["score"] for d in datasets if d.get("score") is not None]
    overall = round(sum(scored) / len(scored), 1) if scored else None
    order = {"high": 0, "medium": 1, "low": 2}
    issues.sort(key=lambda i: (order[i["severity"]], -i["count"]))
    return {"overall_score": overall, "datasets": datasets, "issues": issues}


# ------------------------------------------------------------------ multi-file (batch) ingestion
LOAD_ORDER = ["products", "customers", "orders", "sales", "refunds", "user_activity"]
MIN_BATCH = 3


def batch_preview(conn, files):
    """Validate several CSVs together. files = [(filename, raw_bytes)].
    Returns (prepared {dataset: (clean, report)}, summary). Never raises for a single bad file:
    each file gets its own ok/error entry, and the batch-level problems are listed in summary['errors']."""
    items, prepared, errors = [], {}, []
    for name, raw in files:
        try:
            clean, rep = preview(conn, raw, name)
            if rep["dataset"] in prepared:
                raise IngestError(f"Two files in this upload are both '{rep['dataset']}' "
                                  f"({prepared[rep['dataset']][1]['filename']} and {name}). Upload one per dataset.")
            prepared[rep["dataset"]] = (clean, rep)
            items.append({**{k: v for k, v in rep.items() if k != "preview"}, "preview": rep["preview"][:5],
                          "ok": True, "filename": name})
        except IngestError as exc:
            items.append({"ok": False, "filename": name, "error": str(exc), **exc.extra})
    if len(files) < MIN_BATCH:
        errors.append(f"Select at least {MIN_BATCH} CSV files (you selected {len(files)}).")
    if any(not i["ok"] for i in items):
        errors.append("Fix or remove the files marked invalid, then validate again.")
    items.sort(key=lambda i: LOAD_ORDER.index(i["dataset"]) if i.get("ok") else 99)
    return prepared, {"files": items, "errors": errors, "can_import": not errors and len(prepared) >= MIN_BATCH,
                      "datasets": [d for d in LOAD_ORDER if d in prepared]}


def batch_load(conn, files, mode="replace", user="system"):
    from . import divergence, recon
    prepared, summary = batch_preview(conn, files)
    if not summary["can_import"]:
        raise IngestError(" ".join(summary["errors"]), files=summary["files"])
    before = semantic.kpi_snapshot(conn)
    reports = []
    for ds in LOAD_ORDER:                              # dependency order: reference data first
        if ds in prepared:
            clean, rep = prepared[ds]
            reports.append(load(conn, None, rep["filename"], ds, mode, user, refresh=False, rebuild=False,
                                prepared=(clean, rep)))
    refresh_models(conn)                               # one rebuild of the semantic models for the whole batch
    invalidate_quality(conn)
    conn.commit()
    data_quality(conn)
    divergence.run_detection(conn, user=user, quiet=True)
    rec = recon.run_reconciliation(conn, user=user)
    after = semantic.kpi_snapshot(conn)
    for r in reports:
        r.pop("preview", None)
    return {"files": reports, "mode": mode, "reconciliation": rec,
            "kpi_changes": [{"key": k, "before": before.get(k), "after": after.get(k)} for k in after],
            "semantic_check": semantic.readiness(conn)}
