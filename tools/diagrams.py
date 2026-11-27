"""SVG diagrams for report figures 1-4, drawn with the MetricLens design tokens."""
from html import escape as E

ACC, SOFT, LINE, TXT, MUTED = "var(--accent)", "var(--accent-soft)", "var(--border-strong)", "var(--text)", "var(--text-3)"
BLUE, BLUE_SOFT = "#3b82c4", "#e6f0fb"
AMBER, AMBER_SOFT = "#c27a06", "#fdf1da"
PURPLE, PURPLE_SOFT = "#7b5cc4", "#efe9fb"

DEFS = f"""<defs>
<marker id="arr" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="8" markerHeight="8" orient="auto-start-reverse"><path d="M0,0 L10,5 L0,10 z" style="fill:#5f7d6c"/></marker>
<marker id="arrg" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="8" markerHeight="8" orient="auto-start-reverse"><path d="M0,0 L10,5 L0,10 z" style="fill:#2fa36b"/></marker>
<marker id="arrr" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="8" markerHeight="8" orient="auto-start-reverse"><path d="M0,0 L10,5 L0,10 z" style="fill:#d63a3a"/></marker>
</defs>"""


def svg(w, h, body):
    return (f'<svg viewBox="0 0 {w} {h}" width="100%" xmlns="http://www.w3.org/2000/svg" '
            f'style="font-family:Inter,Segoe UI,system-ui,sans-serif;display:block">{DEFS}{body}</svg>')


def text(x, y, s, size=13, weight=400, color=TXT, anchor="middle"):
    return f'<text x="{x}" y="{y}" text-anchor="{anchor}" style="font-size:{size}px;font-weight:{weight};fill:{color}">{E(s)}</text>'


def box(x, y, w, h, title, sub=None, fill="var(--surface)", stroke=LINE, tcolor=TXT, rx=10, size=13.5, sw=1.4):
    out = f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{rx}" style="fill:{fill};stroke:{stroke};stroke-width:{sw}"/>'
    lines = sub if isinstance(sub, list) else ([sub] if sub else [])
    total = 18 + 16 * len(lines)
    ty = y + h / 2 - total / 2 + 14
    out += text(x + w / 2, ty, title, size, 650, tcolor)
    for i, l in enumerate(lines):
        out += text(x + w / 2, ty + 18 + i * 16, l, 11.5, 400, MUTED)
    return out


def arrow(pts, label=None, color="#5f7d6c", marker="arr", dash=False, lx=None, ly=None, both=False):
    d = "M" + " L".join(f"{x},{y}" for x, y in pts)
    st = f"fill:none;stroke:{color};stroke-width:1.7" + (";stroke-dasharray:6 5" if dash else "")
    out = f'<path d="{d}" style="{st}" marker-end="url(#{marker})"' + (f' marker-start="url(#{marker})"' if both else "") + "/>"
    if label:
        if lx is None:
            (x1, y1), (x2, y2) = pts[len(pts) // 2 - 1], pts[len(pts) // 2]
            lx, ly = (x1 + x2) / 2, (y1 + y2) / 2
        w = len(label) * 6.3 + 12
        out += f'<rect x="{lx - w / 2}" y="{ly - 10}" width="{w}" height="19" rx="9" style="fill:var(--surface);stroke:var(--border)"/>'
        out += text(lx, ly + 4, label, 11, 500, "var(--text-2)")
    return out


def band(x, y, w, h, label, fill, stroke, color):
    return (f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="14" style="fill:{fill};stroke:{stroke};stroke-width:1.2;stroke-dasharray:0"/>'
            f'<text x="{x + 16}" y="{y + 24}" style="font-size:12px;font-weight:750;letter-spacing:.06em;fill:{color}">{E(label.upper())}</text>')


# ------------------------------------------------------------------ Figure 1: architecture
def fig1():
    W, b = 1240, ""
    # users
    b += box(470, 8, 300, 50, "Users (Browser)", "Analyst · Data Engineer · Admin", fill=SOFT, stroke=ACC)
    b += arrow([(620, 58), (620, 92)], "HTTPS", lx=680, ly=76)
    # presentation
    b += band(10, 92, W - 20, 132, "Presentation layer — Single-page web app", "#f2faf5", "#bfe3cc", "#12804d")
    items = [("Data Ingestion", "multi-file CSV upload"), ("Main Dashboard", "KPIs · trends · charts"), ("Semantic Layer", "metric definitions"),
             ("Dashboards", "values + definitions"), ("Quality & Lineage", "scores · flow graph"), ("Reports", "CSV / PDF export")]
    for i, (t, s) in enumerate(items):
        b += box(28 + i * 200, 132, 184, 72, t, s)
    b += arrow([(620, 224), (620, 262)], "JSON REST  /api/*", lx=700, ly=243, both=True)
    # API
    b += band(10, 262, W - 20, 118, "Application layer — Flask REST API", BLUE_SOFT, "#c4d9f1", BLUE)
    api = [("Auth & RBAC", "JWT · roles (optional)"), ("Data API", "upload-batch · quality"), ("Metrics API", "CRUD · validate · versions"),
           ("Dashboards API", "assign · local defs"), ("Analysis API", "overview · readiness"), ("Reports API", "JSON · CSV · PDF")]
    for i, (t, s) in enumerate(api):
        b += box(28 + i * 200, 298, 184, 64, t, s)
    b += arrow([(620, 380), (620, 414)], both=True)
    # services
    b += band(10, 414, W - 20, 168, "Service layer — Semantic engine (Python)", PURPLE_SOFT, "#d8ccf1", PURPLE)
    svc = [("Ingestion Engine", ["pandas · detect", "validate · dedupe"]), ("SQL Parser", ["tokenise → AST", "column whitelist"]),
           ("Normaliser", ["canonical SQL", "feature extraction"]), ("Semantic Evaluator", ["metric values", "trends · breakdowns"]),
           ("Divergence Engine", ["diff · business rules", "severity · impact"]), ("Reconciliation", ["expected vs actual", "tolerance check"])]
    for i, (t, s) in enumerate(svc):
        b += box(28 + i * 200, 452, 184, 76, t, s)
    b += text(620, 562, "Also: data-quality scoring · lineage builder · report builder (ReportLab PDF) · notifications · activity log", 12, 500, PURPLE)
    b += arrow([(620, 582), (620, 616)], "SQL (parameterised)", lx=700, ly=599, both=True)
    # data
    b += band(10, 616, W - 20, 150, "Data layer — SQLite database", AMBER_SOFT, "#f0d9a6", AMBER)
    data = [("Raw datasets", ["sales · orders · customers", "refunds · products · user_activity"]),
            ("Semantic models", ["orders_v (materialised)", "activity_v"]),
            ("Metadata", ["metrics · metric_versions", "dashboards · dashboard_metrics"]),
            ("Results & audit", ["divergence · reconciliation", "lineage · logs · notifications"])]
    for i, (t, s) in enumerate(data):
        b += box(28 + i * 300, 654, 284, 92, t, s)
    return svg(W, 776, b)


# ------------------------------------------------------------------ Figure 2: data flow diagram
def proc(x, y, n, title, sub):
    out = f'<rect x="{x}" y="{y}" width="200" height="86" rx="43" style="fill:var(--surface);stroke:#2fa36b;stroke-width:1.8"/>'
    out += f'<rect x="{x + 80}" y="{y - 11}" width="40" height="22" rx="11" style="fill:#2fa36b"/>' + text(x + 100, y + 4, n, 11.5, 700, "#fff")
    out += text(x + 100, y + 42, title, 13.5, 650) + text(x + 100, y + 60, sub, 11.5, 400, MUTED)
    return out


def store(x, y, n, title, w=200):
    return (f'<path d="M{x + w},{y} L{x},{y} L{x},{y + 44} L{x + w},{y + 44}" style="fill:{AMBER_SOFT};stroke:{AMBER};stroke-width:1.6"/>'
            f'<line x1="{x + 44}" y1="{y}" x2="{x + 44}" y2="{y + 44}" style="stroke:{AMBER};stroke-width:1.4"/>'
            + text(x + 22, y + 27, n, 12, 750, AMBER) + text(x + 44 + (w - 44) / 2, y + 27, title, 12.5, 600))


def entity(x, y, title, sub):
    return box(x, y, 170, 70, title, sub, fill=BLUE_SOFT, stroke=BLUE, rx=4, sw=1.8)


def fig2():
    b = ""
    R1, RS, R4, R3 = 60, 250, 380, 520          # row y: processes, stores, results store, bottom processes
    b += entity(10, R1 + 8, "Data Analyst", "uploads CSV files")
    b += proc(220, R1, "1.0", "Upload & Validate", "detect · schema · types")
    b += proc(480, R1, "2.0", "Clean & Load", "dedupe · reject · insert")
    b += proc(740, R1, "3.0", "Build Semantic Models", "joins · refund attribution")
    b += proc(1010, R1, "4.0", "Evaluate Metrics", "central + dashboard SQL")
    b += store(220, RS, "D5", "Lineage & Audit Log")
    b += store(480, RS, "D1", "Raw Datasets")
    b += store(740, RS, "D2", "Semantic Models")
    b += store(1010, RS, "D3", "Metric Definitions")
    b += entity(1040, 360, "Data Engineer", "defines metrics")
    b += store(480, R4, "D4", "Analysis Results")
    b += proc(220, R3, "7.0", "Visualise & Report", "dashboards · CSV · PDF")
    b += proc(480, R3, "6.0", "Reconcile Values", "expected vs actual")
    b += proc(740, R3, "5.0", "Detect Divergence", "compare · rules · severity")
    b += entity(10, R3 + 8, "Business Users", "view insights")
    m1, m3 = R1 + 43, R3 + 43
    b += arrow([(180, m1), (220, m1)], "CSV", lx=200, ly=m1 - 22)
    b += arrow([(420, m1), (480, m1)], "valid rows", lx=450, ly=m1 - 22)
    b += arrow([(320, R1 + 86), (320, RS)], "upload log", lx=320, ly=200)
    b += arrow([(540, R1 + 86), (540, 200), (400, 200), (400, RS)], "lineage", lx=455, ly=200, dash=True)
    b += arrow([(600, R1 + 86), (600, RS)], "insert", lx=620, ly=170) if False else arrow([(620, R1 + 86), (620, RS)], "insert", lx=650, ly=225)
    b += arrow([(680, RS + 22), (710, RS + 22), (710, m1), (740, m1)], "read", lx=710, ly=200)
    b += arrow([(840, R1 + 86), (840, RS)], "materialise", lx=840, ly=200)
    b += arrow([(940, RS + 22), (975, RS + 22), (975, m1), (1010, m1)], "rows", lx=975, ly=200)
    b += arrow([(1110, RS), (1110, R1 + 86)], "metric SQL", lx=1110, ly=200)
    b += arrow([(1125, 360), (1125, RS + 44)], "define / version", lx=1125, ly=327)
    b += arrow([(1210, m1), (1230, m1), (1230, m3), (940, m3)], "values (central & local)", lx=1150, ly=470)
    b += arrow([(840, R3), (840, R4 + 22), (680, R4 + 22)], "divergence", lx=780, ly=R4 + 22)
    b += arrow([(740, m3), (680, m3)], "findings", lx=710, ly=m3 - 22)
    b += arrow([(580, R3), (580, R4 + 44)], "pass / fail", lx=580, ly=R3 - 28)
    b += arrow([(480, R4 + 22), (320, R4 + 22), (320, R3)], "results", lx=400, ly=R4 + 22)
    b += arrow([(220, m3), (180, m3)])
    b += text(95, R3 + 108, "dashboards & reports", 11, 500, "var(--text-2)")
    lg = 650
    b += f'<rect x="10" y="{lg}" width="1220" height="40" rx="10" style="fill:var(--surface-2);stroke:var(--border)"/>'
    b += f'<rect x="30" y="{lg + 12}" width="34" height="16" rx="8" style="fill:var(--surface);stroke:#2fa36b;stroke-width:1.6"/>' + text(72, lg + 25, "Process", 12, 500, anchor="start")
    b += f'<rect x="160" y="{lg + 12}" width="34" height="16" rx="2" style="fill:{BLUE_SOFT};stroke:{BLUE};stroke-width:1.6"/>' + text(202, lg + 25, "External entity", 12, 500, anchor="start")
    b += f'<path d="M354,{lg + 12} L330,{lg + 12} L330,{lg + 28} L354,{lg + 28}" style="fill:{AMBER_SOFT};stroke:{AMBER};stroke-width:1.6"/>' + text(362, lg + 25, "Data store", 12, 500, anchor="start")
    b += arrow([(470, lg + 20), (510, lg + 20)]) + text(518, lg + 25, "Data flow", 12, 500, anchor="start")
    b += text(1210, lg + 25, "Level-1 DFD · Gane–Sarson notation", 12, 500, MUTED, anchor="end")
    return svg(1240, 696, b)


# ------------------------------------------------------------------ Figure 3: ERD
def table(x, y, name, cols, w=228, color=ACC, soft=SOFT):
    h = 30 + 20 * len(cols) + 6
    out = f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="9" style="fill:var(--surface);stroke:{LINE};stroke-width:1.3"/>'
    out += f'<path d="M{x},{y + 9} a9,9 0 0 1 9,-9 h{w - 18} a9,9 0 0 1 9,9 v21 h-{w} z" style="fill:{soft}"/>'
    out += f'<line x1="{x}" y1="{y + 30}" x2="{x + w}" y2="{y + 30}" style="stroke:{LINE}"/>'
    out += text(x + 12, y + 20, name, 13, 750, color, anchor="start")
    pos = {}
    for i, (key, col, typ) in enumerate(cols):
        cy = y + 30 + 20 * i + 15
        pos[col] = cy
        if key:
            bg = "#2fa36b" if key == "PK" else BLUE
            out += f'<rect x="{x + 8}" y="{cy - 9}" width="24" height="14" rx="4" style="fill:{bg}"/>' + text(x + 20, cy + 2, key, 9, 750, "#fff")
        out += text(x + 38, cy + 2, col, 11.5, 600 if key == "PK" else 400, TXT, anchor="start")
        out += text(x + w - 10, cy + 2, typ, 10.5, 400, MUTED, anchor="end")
    return out, {"x": x, "y": y, "w": w, "h": h, "rows": pos}


def rel(a, ac, b_, bc, side_a="r", side_b="l", via=None, label_a="N", label_b="1"):
    """Connector from table a's column ac to table b's column bc (crow's-foot style labels)."""
    ya, yb = a["rows"][ac], b_["rows"][bc]
    xa = a["x"] + (a["w"] if side_a == "r" else 0)
    xb = b_["x"] + (b_["w"] if side_b == "r" else 0)
    if via is None:
        mx = (xa + xb) / 2
        pts = [(xa, ya), (mx, ya), (mx, yb), (xb, yb)]
    else:
        pts = [(xa, ya), (via, ya), (via, yb), (xb, yb)]
    d = "M" + " L".join(f"{x},{y}" for x, y in pts)
    out = f'<path d="{d}" style="fill:none;stroke:#7fa08d;stroke-width:1.5"/>'
    for (x, y), lab, sd in ((pts[0], label_a, side_a), (pts[-1], label_b, side_b)):
        dx = 9 if sd == "r" else -9
        out += f'<circle cx="{x}" cy="{y}" r="3" style="fill:#7fa08d"/>' + text(x + dx, y - 5, lab, 10.5, 750, "#5f7d6c")
    return out


def fig3():
    b = ""
    b += f'<rect x="4" y="4" width="500" height="884" rx="14" style="fill:#f4fbf7;stroke:#cfe9da"/>' + text(20, 28, "BUSINESS DATASETS  (loaded from CSV)", 12, 750, "#12804d", anchor="start")
    b += f'<rect x="516" y="4" width="720" height="884" rx="14" style="fill:#f5f8fd;stroke:#d5e2f3"/>' + text(532, 28, "PLATFORM METADATA & RESULTS", 12, 750, BLUE, anchor="start")
    T = {}

    def add(key, *args, **kw):
        s, info = table(*args, **kw)
        T[key] = info
        return s
    b += add("customers", 20, 44, "customers", [("PK", "customer_id", "text"), ("", "name", "text"), ("", "registration_date", "date"), ("", "country", "text")])
    b += add("orders", 264, 44, "orders", [("PK", "order_id", "text"), ("FK", "customer_id", "text"), ("", "order_status", "text"), ("", "order_date", "date")])
    b += add("products", 20, 260, "products", [("PK", "product_id", "text"), ("", "product_name", "text"), ("", "category", "text"), ("", "price", "real")])
    b += add("sales", 264, 260, "sales", [("FK", "order_id", "text"), ("FK", "product_id", "text"), ("FK", "customer_id", "text"), ("", "amount", "real"), ("", "date", "date")])
    b += add("activity", 20, 476, "user_activity", [("FK", "user_id", "text"), ("", "activity_date", "date"), ("", "event_type", "text")])
    b += add("refunds", 264, 496, "refunds", [("PK", "refund_id", "text"), ("FK", "order_id", "text"), ("", "refund_amount", "real"), ("", "refund_date", "date")])
    b += add("ov", 140, 700, "orders_v  (semantic model)", [("", "order_id · customer_id", ""), ("", "order_amount · refund_amount", ""), ("", "order_status · order_date", ""), ("", "country · category", "")], color=PURPLE, soft=PURPLE_SOFT)
    # metadata
    b += add("roles", 532, 44, "roles", [("PK", "id", "int"), ("", "name", "text"), ("", "permissions", "json")])
    b += add("users", 532, 182, "users", [("PK", "id", "int"), ("FK", "role_id", "int"), ("", "email", "text"), ("", "password_hash", "text")], color=BLUE, soft=BLUE_SOFT)
    b += add("metrics", 768, 44, "metrics", [("PK", "id", "int"), ("", "name", "text"), ("", "base", "text"), ("", "expression", "sql"), ("", "filter_sql", "sql"), ("", "time_window_days", "int"), ("", "version", "int"), ("FK", "created_by", "int")])
    b += add("mv", 768, 296, "metric_versions", [("PK", "id", "int"), ("FK", "metric_id", "int"), ("", "version", "int"), ("", "expression", "sql"), ("", "change_note", "text")])
    b += add("dash", 1004, 44, "dashboards", [("PK", "id", "int"), ("", "name", "text"), ("", "category", "text"), ("", "owner", "text")])
    b += add("dm", 1004, 182, "dashboard_metrics", [("PK", "id", "int"), ("FK", "dashboard_id", "int"), ("FK", "metric_id", "int"), ("", "expression", "sql"), ("", "filter_sql", "sql"), ("", "time_window_days", "int")])
    b += add("div", 1004, 380, "divergence_results", [("PK", "id", "int"), ("FK", "dashboard_metric_id", "int"), ("FK", "metric_id", "int"), ("", "status", "text"), ("", "severity", "text"), ("", "differences_json", "json")])
    b += add("rec", 1004, 578, "reconciliation_results", [("PK", "id", "int"), ("FK", "dashboard_metric_id", "int"), ("", "expected", "real"), ("", "actual", "real"), ("", "status", "text")])
    b += add("rules", 768, 474, "business_rules", [("PK", "id", "int"), ("", "difference_type", "text"), ("", "severity", "text"), ("", "verdict", "text")])
    b += add("up", 532, 362, "uploaded_datasets", [("PK", "id", "int"), ("", "dataset", "text"), ("", "filename", "text"), ("", "quality_score", "real")])
    b += add("lin", 532, 520, "data_lineage", [("PK", "id", "int"), ("FK", "upload_id", "int"), ("", "stage", "text"), ("", "rows_in / rows_out", "int")])
    b += add("src", 532, 676, "data_sources", [("PK", "id", "int"), ("", "dataset", "text"), ("", "row_count", "int")])
    b += add("logs", 768, 640, "activity_logs · notifications", [("PK", "id", "int"), ("", "user_name / type", "text"), ("", "action / title", "text"), ("", "created_at", "time")])
    # relationships
    b += rel(T["orders"], "customer_id", T["customers"], "customer_id", "l", "r")
    b += rel(T["sales"], "customer_id", T["customers"], "customer_id", "l", "r", via=250)
    b += rel(T["sales"], "product_id", T["products"], "product_id", "l", "r", via=250)
    b += rel(T["sales"], "order_id", T["orders"], "order_id", "r", "r", via=508 - 14)
    b += rel(T["refunds"], "order_id", T["orders"], "order_id", "r", "r", via=508 - 4)
    b += rel(T["activity"], "user_id", T["customers"], "customer_id", "l", "l", via=12, label_b="1")
    b += rel(T["users"], "role_id", T["roles"], "id", "l", "l", via=524)
    b += rel(T["metrics"], "created_by", T["users"], "id", "l", "r", via=764)
    b += rel(T["mv"], "metric_id", T["metrics"], "id", "r", "r", via=1000)
    b += rel(T["dm"], "dashboard_id", T["dash"], "id", "r", "r", via=1238 - 4)
    b += rel(T["dm"], "metric_id", T["metrics"], "id", "l", "r", via=998)
    b += rel(T["div"], "dashboard_metric_id", T["dm"], "id", "r", "r", via=1238 - 12)
    b += rel(T["rec"], "dashboard_metric_id", T["dm"], "id", "r", "r", via=1238 - 20) if False else rel(T["rec"], "dashboard_metric_id", T["dm"], "id", "l", "l", via=992)
    b += rel(T["lin"], "upload_id", T["up"], "id", "l", "l", via=524)
    b += text(140, 690, "joined from sales, orders, refunds, customers, products", 11, 500, PURPLE, anchor="start")
    lg = 868
    b += f'<rect x="20" y="{lg - 12}" width="24" height="14" rx="4" style="fill:#2fa36b"/>' + text(32, lg - 1, "PK", 9, 750, "#fff") + text(52, lg, "Primary key", 11.5, 500, anchor="start")
    b += f'<rect x="150" y="{lg - 12}" width="24" height="14" rx="4" style="fill:{BLUE}"/>' + text(162, lg - 1, "FK", 9, 750, "#fff") + text(182, lg, "Foreign key", 11.5, 500, anchor="start")
    b += text(290, lg, "1 — N  cardinality on each relationship", 11.5, 500, MUTED, anchor="start")
    return svg(1240, 892, b)


# ------------------------------------------------------------------ Figure 4: workflow
def step(x, y, n, title, sub, w=176, h=92, fill="var(--surface)", stroke=LINE):
    out = box(x, y, w, h, title, sub, fill=fill, stroke=stroke)
    out += f'<circle cx="{x + 6}" cy="{y + 6}" r="13" style="fill:#2fa36b;stroke:#fff;stroke-width:2"/>' + text(x + 6, y + 10, str(n), 11.5, 750, "#fff")
    return out


def diamond(cx, cy, w, h, title, sub):
    return (f'<path d="M{cx},{cy - h / 2} L{cx + w / 2},{cy} L{cx},{cy + h / 2} L{cx - w / 2},{cy} Z" style="fill:{AMBER_SOFT};stroke:{AMBER};stroke-width:1.6"/>'
            + text(cx, cy - 2, title, 13, 650) + text(cx, cy + 15, sub, 11, 400, MUTED))


def fig4():
    b = ""
    b += band(10, 10, 1220, 300, "Semantic layer — define a metric once", "#f2faf5", "#bfe3cc", "#12804d")
    y = 70
    b += step(28, y, 1, "Define metric", ["name · base model", "SQL · filter · window"])
    b += arrow([(204, y + 46), (236, y + 46)])
    b += step(236, y, 2, "Parse SQL", ["tokenise → AST", "(Pratt parser)"])
    b += arrow([(412, y + 46), (448, y + 46)])
    b += diamond(530, y + 46, 164, 104, "Valid?", "columns & functions")
    b += arrow([(612, y + 46), (654, y + 46)], "yes", lx=633, ly=y + 30)
    b += step(654, y, 4, "Normalise", ["canonical SQL form", "aggregates · filters"])
    b += arrow([(830, y + 46), (862, y + 46)])
    b += step(862, y, 5, "Evaluate", ["preview value on", "live data"])
    b += arrow([(1038, y + 46), (1050, y + 46)])
    b += step(1050, y, 6, "Save version", ["metrics +", "metric_versions"], w=164, fill=SOFT, stroke=ACC)
    b += arrow([(530, y + 98), (530, 238)], "no", lx=548, ly=y + 132, color="#d63a3a", marker="arrr")
    b += box(440, 238, 180, 52, "Show validation error", "user fixes the definition", fill="#fde9e9", stroke="#e8a3a3")
    b += arrow([(440, 264), (116, 264), (116, y + 92)], color="#d63a3a", marker="arrr", dash=True)
    # lower band
    b += band(10, 330, 1220, 360, "Consistency — every dashboard checked against it", PURPLE_SOFT, "#d8ccf1", PURPLE)
    b += arrow([(1132, y + 92), (1132, 390)], "published", lx=1180, ly=350, color="#2fa36b", marker="arrg")
    y2 = 390
    b += step(1050, y2, 7, "Dashboards use it", ["central or local", "definition"], w=164)
    b += arrow([(1050, y2 + 46), (1014, y2 + 46)])
    b += step(838, y2, 8, "Compare", ["aggregates · filters", "time windows"])
    b += arrow([(838, y2 + 46), (802, y2 + 46)])
    b += diamond(720, y2 + 46, 164, 104, "Differences?", "after normalisation")
    b += arrow([(720, y2 + 98), (720, 600)], "no", lx=740, ly=y2 + 130, color="#2fa36b", marker="arrg")
    b += box(630, 600, 180, 56, "Consistent ✓", "value matches the layer", fill="#e3f6ec", stroke="#9fd8b8", tcolor="#15935b")
    b += arrow([(638, y2 + 46), (604, y2 + 46)], "yes", lx=621, ly=y2 + 30)
    b += step(428, y2, 10, "Classify", ["business rules →", "severity · impact %"])
    b += arrow([(428, y2 + 46), (392, y2 + 46)])
    b += step(216, y2, 11, "Recommend", ["use the centralised", "definition"], fill="#fde9e9", stroke="#e8a3a3")
    b += arrow([(216, y2 + 46), (196, y2 + 46)])
    b += step(28, y2, 12, "Apply & re-check", ["dashboard aligned", "detection re-runs"], w=168, fill=SOFT, stroke=ACC)
    b += arrow([(112, y2 + 92), (112, 640), (630, 640)], color="#2fa36b", marker="arrg", dash=True)
    b += text(360, 632, "re-checked → consistent", 11, 600, "#15935b")
    b += text(620, 682, "Also triggered automatically after every data upload and every metric version change.", 12, 500, PURPLE)
    return svg(1240, 700, b)
