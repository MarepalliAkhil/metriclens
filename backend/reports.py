"""Report builders + CSV / PDF export."""
import csv
import io
import json

from . import divergence, ingest, lineage, recon, semantic
from .db import now, rows

REPORTS = {
    "consistency": "Metric Consistency Report",
    "divergence": "Divergence Detection Report",
    "quality": "Data Quality Report",
    "reconciliation": "Reconciliation Report",
    "lineage": "Data Lineage Report",
    "dashboard_performance": "Dashboard Performance Report",
}


def _latest_divergence(conn):
    rid = divergence.latest_run_id(conn)
    return [divergence.hydrate(r) for r in rows(conn, "SELECT * FROM divergence_results WHERE run_id=? ORDER BY "
                                                      "dashboard_name, metric_name", (rid,))] if rid else []


def build(conn, name):
    if name not in REPORTS:
        raise KeyError(name)
    fn = globals()[f"_r_{name}"]
    rep = fn(conn)
    rep.update(name=name, title=REPORTS[name], generated_at=now())
    return rep


def _r_consistency(conn):
    res = _latest_divergence(conn)
    by_metric = {}
    for r in res:
        d = by_metric.setdefault(r["metric_name"], {"n": 0, "ok": 0, "bad": 0, "review": 0})
        d["n"] += 1
        d["ok"] += r["status"] == "consistent"
        d["bad"] += r["status"] == "inconsistent"
        d["review"] += r["status"] == "needs_review"
    metrics = rows(conn, "SELECT name, version, owner FROM metrics ORDER BY name")
    out = []
    for m in metrics:
        d = by_metric.get(m["name"], {"n": 0, "ok": 0, "bad": 0, "review": 0})
        pct = round(100 * d["ok"] / d["n"], 1) if d["n"] else None
        out.append([m["name"], m["version"], m["owner"] or "", d["n"], d["ok"], d["bad"], d["review"],
                    "" if pct is None else pct,
                    "Not used" if not d["n"] else ("Consistent" if not d["bad"] and not d["review"]
                                                    else "Inconsistent" if d["bad"] else "Needs review")])
    total = sum(r[3] for r in out)
    ok = sum(r[4] for r in out)
    return {"summary": {"Definitions checked": total, "Consistent": ok,
                        "Consistency %": round(100 * ok / total, 1) if total else 0},
            "columns": ["Metric", "Version", "Owner", "Dashboards using", "Consistent", "Inconsistent",
                        "Needs review", "Consistency %", "Status"], "rows": out}


def _r_divergence(conn):
    res = _latest_divergence(conn)
    out = []
    for r in res:
        if r["status"] == "consistent":
            continue
        out.append([r["dashboard_name"], r["metric_name"], r["status"].replace("_", " "), r["severity"] or "",
                    "; ".join(d["label"] for d in r["differences"]),
                    "; ".join(d["detail"] for d in r["differences"]),
                    None if r["impact_pct"] is None else round(r["impact_pct"], 2), r["recommendation"]])
    return {"summary": {"Findings": len(out), "High severity": sum(1 for r in out if r[3] == "high")},
            "columns": ["Dashboard", "Metric", "Status", "Severity", "Difference types", "Explanation",
                        "Impact %", "Recommendation"], "rows": out}


def _r_quality(conn):
    q = ingest.data_quality(conn)
    out = [[d["name"], d["rows"], d["missing_total"], d["duplicate_rows"] + d["key_duplicates"],
            d["invalid_rows"], d["orphans"], d["score"]] for d in q["datasets"]]
    return {"summary": {"Overall quality score": q["overall_score"], "Open issues": len(q["issues"])},
            "columns": ["Dataset", "Rows", "Missing values", "Duplicates", "Invalid values",
                        "Orphan references", "Quality score"], "rows": out}


def _r_reconciliation(conn):
    rid = recon.latest_run(conn)
    data = rows(conn, "SELECT * FROM reconciliation_results WHERE run_id=? ORDER BY dashboard_name, metric_name",
                (rid,)) if rid else []
    out = [[r["dashboard_name"], r["metric_name"], r["expected"], r["actual"], r["difference"],
            None if r["pct_difference"] is None else round(r["pct_difference"], 3), r["status"].upper()]
           for r in data]
    return {"summary": {"Checks": len(out), "Passed": sum(1 for r in out if r[6] == "PASS"),
                        "Failed": sum(1 for r in out if r[6] == "FAIL")},
            "columns": ["Dashboard", "Metric", "Expected", "Actual", "Difference", "Difference %", "Status"],
            "rows": out}


def _r_lineage(conn):
    g = lineage.build(conn)
    names = {n["id"]: n for n in g["nodes"]}
    out = []
    for m in rows(conn, "SELECT * FROM metrics ORDER BY name"):
        srcs = ", ".join(names[f"src:{s}"]["label"] for s in
                         __import__("backend.db", fromlist=["BASES"]).BASES[m["base"]]["sources"])
        dashes = [names[e["target"]]["label"] for e in g["edges"]
                  if e["source"] == f"met:{m['id']}" and e["target"] in names]
        out.append([m["name"], srcs, names[f"proc:{m['base']}"]["label"], ", ".join(sorted(dashes)) or "-"])
    return {"summary": {"Metrics traced": len(out), "Recorded transformations": len(g["transformations"])},
            "columns": ["Metric", "Data sources", "Semantic model", "Dashboards"], "rows": out}


def _r_dashboard_performance(conn):
    res = _latest_divergence(conn)
    out = []
    for d in rows(conn, "SELECT * FROM dashboards ORDER BY name"):
        mine = [r for r in res if r["dashboard_id"] == d["id"]]
        n = len(mine)
        ok = sum(1 for r in mine if r["status"] == "consistent")
        sev = [r["severity"] for r in mine if r["status"] != "consistent" and r["severity"]]
        recs = rows(conn, "SELECT status FROM reconciliation_results WHERE dashboard_id=? AND run_id=?",
                    (d["id"], recon.latest_run(conn)))
        rp = sum(1 for r in recs if r["status"] == "pass")
        out.append([d["name"], d["owner"] or "", n, ok, round(100 * ok / n, 1) if n else None,
                    sum(1 for s in sev if s == "high"), f"{rp}/{len(recs)}" if recs else "-"])
    return {"summary": {"Dashboards": len(out)},
            "columns": ["Dashboard", "Owner", "Metrics", "Consistent", "Consistency %", "High-severity issues",
                        "Reconciliation passed"], "rows": out}


# ------------------------------------------------------------------ exporters
def to_csv(rep):
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow([rep["title"]])
    w.writerow(["Generated (UTC)", rep["generated_at"]])
    for k, v in rep["summary"].items():
        w.writerow([k, v])
    w.writerow([])
    w.writerow(rep["columns"])
    for r in rep["rows"]:
        w.writerow(["" if v is None else v for v in r])
    return buf.getvalue().encode("utf-8-sig")


def to_pdf(rep):
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
    from reportlab.lib.units import mm
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=landscape(A4), leftMargin=14 * mm, rightMargin=14 * mm,
                            topMargin=14 * mm, bottomMargin=14 * mm, title=rep["title"])
    ss = getSampleStyleSheet()
    h1 = ParagraphStyle("h1", parent=ss["Title"], textColor=colors.HexColor("#0b1437"), alignment=0, fontSize=20)
    sm = ParagraphStyle("sm", parent=ss["Normal"], fontSize=8, leading=10)
    cell = ParagraphStyle("cell", parent=ss["Normal"], fontSize=7.5, leading=9.5)
    story = [Paragraph("MetricLens", ParagraphStyle("brand", parent=ss["Normal"], textColor=colors.HexColor("#5b6cf6"),
                                                        fontSize=9)),
             Paragraph(rep["title"], h1),
             Paragraph(f"Generated {rep['generated_at']} UTC", sm), Spacer(1, 5 * mm)]
    summ = [[Paragraph(f"<b>{k}</b>", sm), Paragraph(str(v), sm)] for k, v in rep["summary"].items()]
    if summ:
        t = Table(summ, colWidths=[55 * mm, 40 * mm])
        t.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), .25, colors.HexColor("#d5d9e6")),
                               ("BACKGROUND", (0, 0), (0, -1), colors.HexColor("#f2f4fb"))]))
        story += [t, Spacer(1, 6 * mm)]
    data = [[Paragraph(f"<b>{c}</b>", ParagraphStyle("th", parent=cell, textColor=colors.white))
             for c in rep["columns"]]]
    for r in rep["rows"]:
        data.append([Paragraph(_fmt(v), cell) for v in r])
    width = landscape(A4)[0] - 28 * mm
    t = Table(data, colWidths=[width / len(rep["columns"])] * len(rep["columns"]), repeatRows=1)
    st = [("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0b1437")),
          ("GRID", (0, 0), (-1, -1), .25, colors.HexColor("#d5d9e6")),
          ("VALIGN", (0, 0), (-1, -1), "TOP"),
          ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f7f8fc")])]
    t.setStyle(TableStyle(st))
    story.append(t)
    if not rep["rows"]:
        story.append(Paragraph("No data available for this report.", sm))
    doc.build(story)
    return buf.getvalue()


def _fmt(v):
    if v is None:
        return "-"
    if isinstance(v, float):
        return f"{v:,.2f}"
    s = str(v).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    return s
