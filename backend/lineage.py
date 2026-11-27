"""Data lineage: Source -> Ingestion -> Processing -> Semantic layer -> Metric -> Dashboard.

The graph is assembled from real records: upload history (sources, timestamps,
row counts), the semantic base views (processing) and dashboard_metrics
(consumption). Nothing here is a static drawing.
"""
from .db import BASES, DATASET_LABELS, rows

LAYERS = ["Data Source", "Ingestion", "Processing", "Semantic Layer", "Metric", "Dashboard"]


def build(conn, metric_id=None):
    nodes, edges = [], []

    def add(nid, layer, label, sub="", meta=None):
        nodes.append({"id": nid, "layer": layer, "label": label, "sub": sub, "meta": meta or {}})

    def link(a, b):
        edges.append({"source": a, "target": b})

    latest = {r["dataset"]: r for r in rows(
        conn, "SELECT u.* FROM uploaded_datasets u JOIN (SELECT dataset, MAX(id) mid FROM uploaded_datasets "
              "GROUP BY dataset) m ON m.mid = u.id")}
    sources = {r["dataset"]: r for r in rows(conn, "SELECT * FROM data_sources")}

    for ds, (label, table, _) in DATASET_LABELS.items():
        up = latest.get(ds)
        src = sources.get(ds, {})
        add(f"src:{ds}", 0, f"{label} CSV", up["filename"] if up else "no file loaded yet",
            {"loaded_at": src.get("last_loaded_at"), "rows": src.get("row_count", 0)})
        add(f"ing:{ds}", 1, f"Ingest {label}",
            f"{src.get('row_count', 0):,} rows" if src.get("row_count") else "empty",
            {"processed_at": up["created_at"] if up else None,
             "rejected": up["rows_rejected"] if up else None, "quality": up["quality_score"] if up else None})
        link(f"src:{ds}", f"ing:{ds}")

    for key, meta in BASES.items():
        add(f"proc:{key}", 2, meta["view"], f"joins {', '.join(meta['sources'])}",
            {"transformations": "validation, de-duplication, refund attribution, reference-data joins"})
        for ds in meta["sources"]:
            link(f"ing:{ds}", f"proc:{key}")
        add(f"sem:{key}", 3, meta["label"], "semantic base model")
        link(f"proc:{key}", f"sem:{key}")

    q = "SELECT * FROM metrics" + (" WHERE id=?" if metric_id else "") + " ORDER BY name"
    metrics = rows(conn, q, (metric_id,) if metric_id else ())
    mids = {m["id"] for m in metrics}
    for m in metrics:
        add(f"met:{m['id']}", 4, m["name"], f"v{m['version']} · {m['aggregation'] or 'metric'}",
            {"metric_id": m["id"], "expression": m["expression"], "updated_at": m["updated_at"]})
        link(f"sem:{m['base']}", f"met:{m['id']}")
    used_dash = set()
    for dm in rows(conn, "SELECT dm.*, d.name dn FROM dashboard_metrics dm JOIN dashboards d ON d.id=dm.dashboard_id"):
        if dm["metric_id"] in mids:
            used_dash.add((dm["dashboard_id"], dm["dn"]))
            link(f"met:{dm['metric_id']}", f"dash:{dm['dashboard_id']}")
    if not metric_id:
        used_dash |= {(d["id"], d["name"]) for d in rows(conn, "SELECT id,name FROM dashboards")}
    for did, dn in sorted(used_dash, key=lambda x: x[1]):
        add(f"dash:{did}", 5, dn, "dashboard", {"dashboard_id": did})

    if metric_id:                              # keep only the upstream path of this metric
        base = next((m["base"] for m in metrics), None)
        keep_proc = f"proc:{base}"
        wanted = {f"met:{metric_id}", f"sem:{base}", keep_proc} | {n["id"] for n in nodes if n["layer"] == 5}
        wanted |= {e["source"] for e in edges if e["target"] == keep_proc}
        wanted |= {e["source"] for e in edges if e["target"] in wanted and e["source"].startswith("src:")}
        nodes = [n for n in nodes if n["id"] in wanted]
        edges = [e for e in edges if e["source"] in wanted and e["target"] in wanted]

    history = rows(conn, "SELECT l.dataset, l.stage, l.description, l.rows_in, l.rows_out, l.processed_at, "
                         "u.filename FROM data_lineage l JOIN uploaded_datasets u ON u.id = l.upload_id "
                         "ORDER BY l.id DESC LIMIT 60")
    return {"layers": LAYERS, "nodes": nodes, "edges": edges, "transformations": history}
