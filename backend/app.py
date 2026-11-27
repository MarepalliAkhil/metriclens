"""MetricLens Flask application: REST API + static frontend."""
import gzip
import json
import logging
import os
import re
import sqlite3

from flask import Flask, Response, g, jsonify, redirect, request, send_from_directory

from . import auth, divergence, ingest, lineage, recon, reports, semantic, seed
from . import sqlexpr as sx
from .db import BASES, ROOT, connect, get_setting, init_db, log_activity, notify, now, one, rows

log = logging.getLogger("metriclens")
UNITS = ("currency", "number", "percent")


def create_app(db_path=None, seed_data=True):
    app = Flask(__name__, static_folder=None)
    app.config["DB_PATH"] = db_path or os.environ.get("METRICLENS_DB")
    app.config["MAX_CONTENT_LENGTH"] = 150 * 1024 * 1024
    FRONT = os.path.join(ROOT, "frontend")

    def db():
        if "db" not in g:
            g.db = connect(app.config["DB_PATH"])
        return g.db

    @app.teardown_appcontext
    def _close(_exc):
        c = g.pop("db", None)
        if c is not None:
            c.close()

    need = lambda perm="read": auth.require(perm, db)            # noqa: E731

    # first-run bootstrap
    if seed_data:
        with app.app_context():
            c = connect(app.config["DB_PATH"])
            seed.seed_all(c)
            c.close()
    else:
        with app.app_context():
            c = connect(app.config["DB_PATH"])
            init_db(c)
            c.close()

    # ------------------------------------------------------------------ errors
    def err(msg, status=400, **extra):
        return jsonify(error=msg, **extra), status

    @app.errorhandler(sx.SQLParseError)
    def _parse(e):
        return err(f"Invalid SQL expression: {e}", 422)

    @app.errorhandler(ingest.IngestError)
    def _ingest(e):
        return err(str(e), e.status, **e.extra)

    @app.errorhandler(sqlite3.OperationalError)
    @app.errorhandler(sqlite3.DatabaseError)
    def _dberr(e):
        log.exception("database error")
        return err("The database is currently unavailable. Please retry shortly.", 503)

    @app.errorhandler(404)
    def _404(_e):
        if request.path.startswith("/api/"):
            return err("Not found", 404)
        return not_found_page()

    @app.errorhandler(413)
    def _413(_e):
        return err("Upload too large (limit 150 MB per upload).", 413)

    @app.errorhandler(405)
    def _405(_e):
        return err("Method not allowed", 405)

    @app.errorhandler(Exception)
    def _500(e):
        from werkzeug.exceptions import HTTPException
        if isinstance(e, HTTPException):
            return err(e.description, e.code)
        log.exception("unhandled error")
        return err("Unexpected server error. The operation was not completed.", 500)

    # ------------------------------------------------------------------ static, SEO & clean URLs
    SPA_ROUTES = re.compile(r"^(|login|register|dashboard|semantic|semantic/new|semantic/\d+|semantic/\d+/edit|dashboards|"
                            r"dashboards/\d+|ingestion|quality|lineage|reports|"
                            r"notifications|activity|settings|docs/(?:architecture|data-flow|er-diagram|workflow))$")
    PUBLIC_PAGES = ["ingestion", "dashboard", "semantic", "dashboards", "quality", "lineage", "reports",
                    "docs/architecture", "docs/data-flow", "docs/er-diagram", "docs/workflow"]

    def site_url():
        # set METRICLENS_SITE_URL=https://your-domain.com in production so canonical/sitemap use your domain
        return (os.environ.get("METRICLENS_SITE_URL") or request.url_root).rstrip("/")

    def org_jsonld():
        name = os.environ.get("METRICLENS_ORG_NAME")
        if not name:
            return ""
        org = {"@type": "LocalBusiness" if os.environ.get("METRICLENS_ORG_LOCALITY") else "Organization",
               "name": name, "url": site_url() + "/", "logo": site_url() + "/img/apple-touch-icon.png"}
        if os.environ.get("METRICLENS_ORG_LOCALITY"):
            org["address"] = {"@type": "PostalAddress",
                              "streetAddress": os.environ.get("METRICLENS_ORG_STREET", ""),
                              "addressLocality": os.environ["METRICLENS_ORG_LOCALITY"],
                              "addressRegion": os.environ.get("METRICLENS_ORG_REGION", ""),
                              "postalCode": os.environ.get("METRICLENS_ORG_POSTCODE", ""),
                              "addressCountry": os.environ.get("METRICLENS_ORG_COUNTRY", "")}
            if os.environ.get("METRICLENS_ORG_PHONE"):
                org["telephone"] = os.environ["METRICLENS_ORG_PHONE"]
        return "," + json.dumps(org)

    def html_page(name, status=200, path=None):
        with open(os.path.join(FRONT, name), encoding="utf-8") as fh:
            html = fh.read()
        html = (html.replace("{{SITE_URL}}", site_url()).replace("{{PATH}}", path if path is not None else request.path)
                    .replace("{{ORG_JSONLD}}", org_jsonld()))
        return Response(html, status=status, mimetype="text/html")

    def not_found_page():
        return html_page("404.html", 404)

    @app.get("/")
    def index():
        return redirect("/ingestion", code=302)          # the workspace opens on Data Ingestion

    @app.get("/robots.txt")
    def robots():
        body = f"User-agent: *\nAllow: /\nDisallow: /api/\n\nSitemap: {site_url()}/sitemap.xml\n"
        return Response(body, mimetype="text/plain")

    @app.get("/sitemap.xml")
    def sitemap():
        day = now()[:10]
        urls = "".join(f"<url><loc>{site_url()}/{p}</loc><lastmod>{day}</lastmod>"
                       f"<priority>{'1.0' if p == 'ingestion' else '0.6'}</priority></url>" for p in PUBLIC_PAGES)
        return Response('<?xml version="1.0" encoding="UTF-8"?>\n'
                        f'<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{urls}</urlset>\n',
                        mimetype="application/xml")

    @app.get("/llms.txt")
    def llms():
        u = site_url()
        body = f"""# MetricLens

> MetricLens is a business-intelligence semantic layer. Business metrics (Revenue, Active Users, Total Orders,
> Average Order Value ...) are defined once as SQL; every dashboard's own definition is parsed, normalised and
> compared against it to detect inconsistent calculations, which are then reconciled on live data.

## Key pages
- [Data Ingestion]({u}/ingestion): upload the six CSV datasets (start page)
- [Main Dashboard]({u}/dashboard): KPIs and trends computed from the loaded data
- [Semantic Layer]({u}/semantic): centralised metric definitions
- [Dashboards]({u}/dashboards): dashboards and how each one defines its metrics
- [Data Quality]({u}/quality) · [Data Lineage]({u}/lineage) · [Reports]({u}/reports)

## Capabilities
- Semantic layer: versioned metric definitions (SQL expression, filter, rolling window, owner)
- Divergence detection: refund handling, COUNT vs COUNT DISTINCT, SUM vs AVG, time windows, date filters
- Data ingestion: CSV upload for sales, orders, customers, refunds, user_activity, products with validation
- Reconciliation, data quality scoring, data lineage, CSV/PDF reports, notifications, audit log

## API
- REST API under {u}/api/ (JWT bearer auth). Health check: {u}/api/health
"""
        return Response(body, mimetype="text/plain")

    @app.get("/<path:p>")
    def static_files(p):
        if p.startswith("api/"):
            return err("Not found", 404)
        if p.endswith(".map"):                        # never serve source maps
            return not_found_page()
        full = os.path.normpath(os.path.join(FRONT, p))
        if full.startswith(FRONT + os.sep) and os.path.isfile(full) and not p.endswith(".html"):
            resp = send_from_directory(FRONT, p)
            resp.headers["Cache-Control"] = "public, max-age=3600" if p.startswith("img/") else "no-cache"
            return resp
        if SPA_ROUTES.match(p.strip("/")):
            return html_page("index.html", path="/" + p.strip("/"))
        return not_found_page()

    @app.after_request
    def compress(resp):
        """gzip text responses (JS/CSS/JSON/HTML) - shrinks the frontend transfer ~4x."""
        if (resp.status_code != 200
                or "gzip" not in request.headers.get("Accept-Encoding", "")
                or resp.headers.get("Content-Encoding")
                or not (resp.mimetype or "").startswith(("text/", "application/json", "application/javascript",
                                                         "application/xml", "image/svg"))):
            return resp
        resp.direct_passthrough = False              # static files are streamed; read them so they can be gzipped
        data = resp.get_data()
        if len(data) < 800:
            return resp
        resp.set_data(gzip.compress(data, 6))
        resp.headers["Content-Encoding"] = "gzip"
        resp.headers["Content-Length"] = len(resp.get_data())
        resp.headers.add("Vary", "Accept-Encoding")
        return resp

    @app.get("/api/health")
    def health():
        try:
            c = db()
            c.execute("SELECT 1").fetchone()
            tables = c.execute("SELECT COUNT(*) FROM sqlite_master WHERE type='table'").fetchone()[0]
            return jsonify(status="ok", database="connected", tables=tables, time=now())
        except Exception:
            return jsonify(status="degraded", database="unavailable", time=now()), 503

    # ------------------------------------------------------------------ auth
    @app.post("/api/auth/register")
    def register():
        d = request.get_json(silent=True) or {}
        name, email, pw = (d.get("name") or "").strip(), (d.get("email") or "").strip().lower(), d.get("password")
        if len(name) < 2:
            return err("Name must be at least 2 characters.", 422)
        if not auth.EMAIL_RE.match(email):
            return err("Enter a valid email address.", 422)
        problem = auth.password_problem(pw)
        if problem:
            return err(problem, 422)
        c = db()
        if c.execute("SELECT 1 FROM users WHERE email=?", (email,)).fetchone():
            return err("An account with this email already exists.", 409)
        rid = c.execute("SELECT id FROM roles WHERE name='analyst'").fetchone()[0]     # self-service default
        cur = c.execute("INSERT INTO users(email,name,password_hash,role_id,created_at) VALUES (?,?,?,?,?)",
                        (email, name, auth.hash_password(pw), rid, now()))
        log_activity(c, name, "user.register", "user", email)
        c.commit()
        return jsonify(token=auth.issue_token(c, cur.lastrowid), user=_user_payload(cur.lastrowid)), 201

    def _user_payload(uid):
        r = db().execute("SELECT u.*, r.name AS role, r.permissions FROM users u JOIN roles r ON r.id=u.role_id "
                         "WHERE u.id=?", (uid,)).fetchone()
        u = dict(r)
        u["permissions"] = json.loads(u["permissions"])
        return auth.public_user(u)

    @app.post("/api/auth/login")
    def login():
        d = request.get_json(silent=True) or {}
        email, pw = (d.get("email") or "").strip().lower(), d.get("password") or ""
        c = db()
        u = c.execute("SELECT * FROM users WHERE email=? AND is_active=1", (email,)).fetchone()
        if not u or not auth.verify_password(pw, u["password_hash"]):
            return err("Invalid email or password.", 401)
        c.execute("UPDATE users SET last_login=? WHERE id=?", (now(), u["id"]))
        log_activity(c, u["name"], "user.login", "user", email)
        c.commit()
        return jsonify(token=auth.issue_token(c, u["id"]), user=_user_payload(u["id"]))

    @app.get("/api/auth/me")
    @need(None)
    def me():
        return jsonify(user=auth.public_user(g.user))

    @app.put("/api/auth/profile")
    @need(None)
    def update_profile():
        d = request.get_json(silent=True) or {}
        name = (d.get("name") or "").strip()
        if len(name) < 2:
            return err("Name must be at least 2 characters.", 422)
        db().execute("UPDATE users SET name=? WHERE id=?", (name, g.user["id"]))
        db().commit()
        return jsonify(user=_user_payload(g.user["id"]))

    @app.post("/api/auth/password")
    @need(None)
    def change_password():
        d = request.get_json(silent=True) or {}
        if not auth.verify_password(d.get("current_password") or "", g.user["password_hash"]):
            return err("Current password is incorrect.", 403)
        problem = auth.password_problem(d.get("new_password"))
        if problem:
            return err(problem, 422)
        db().execute("UPDATE users SET password_hash=? WHERE id=?", (auth.hash_password(d["new_password"]), g.user["id"]))
        log_activity(db(), g.user["name"], "user.password", "user", g.user["email"])
        db().commit()
        return jsonify(ok=True)

    @app.get("/api/users")
    @need("users")
    def list_users():
        return jsonify(users=rows(db(), "SELECT u.id,u.email,u.name,u.is_active,u.created_at,u.last_login,r.name AS role "
                                        "FROM users u JOIN roles r ON r.id=u.role_id ORDER BY u.id"),
                       roles=[r["name"] for r in rows(db(), "SELECT name FROM roles")])

    @app.put("/api/users/<int:uid>")
    @need("users")
    def update_user(uid):
        d = request.get_json(silent=True) or {}
        c = db()
        u = c.execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone()
        if not u:
            return err("User not found", 404)
        if uid == g.user["id"] and (d.get("is_active") is False or (d.get("role") and d["role"] != "admin")):
            return err("You cannot demote or deactivate your own account.", 409)
        if d.get("role"):
            r = c.execute("SELECT id FROM roles WHERE name=?", (d["role"],)).fetchone()
            if not r:
                return err("Unknown role", 422)
            c.execute("UPDATE users SET role_id=? WHERE id=?", (r[0], uid))
        if "is_active" in d:
            c.execute("UPDATE users SET is_active=? WHERE id=?", (1 if d["is_active"] else 0, uid))
        log_activity(c, g.user["name"], "user.update", "user", f"{u['email']} -> {d}")
        c.commit()
        return jsonify(ok=True)

    # ------------------------------------------------------------------ helpers
    def latest_div(c):
        rid = divergence.latest_run_id(c)
        return [divergence.hydrate(r) for r in
                rows(c, "SELECT * FROM divergence_results WHERE run_id=?", (rid,))] if rid else []

    def slug(s):
        return re.sub(r"[^a-z0-9]+", "_", s.lower()).strip("_")[:60] or "metric"

    def clean_metric(d, partial=False):
        out = {}
        name = (d.get("name") or "").strip()
        if not partial or "name" in d:
            if not 2 <= len(name) <= 80:
                raise ValueError("Name must be 2-80 characters.")
            out["name"] = name
        if not partial or "base" in d:
            if d.get("base") not in BASES:
                raise ValueError(f"Base model must be one of: {', '.join(BASES)}.")
            out["base"] = d["base"]
        for f in ("expression",):
            if not partial or f in d:
                if not (d.get(f) or "").strip():
                    raise ValueError("SQL expression is required.")
                out[f] = d[f].strip()
        for f in ("filter_sql", "description", "business_definition", "owner", "dimensions", "aggregation"):
            if f in d or not partial:
                v = d.get(f)
                out[f] = v.strip() if isinstance(v, str) and v.strip() else None
        if "time_window_days" in d or not partial:
            w = d.get("time_window_days")
            if w in (None, "", 0):
                out["time_window_days"] = None
            else:
                try:
                    w = int(w)
                except (TypeError, ValueError):
                    raise ValueError("Time window must be a whole number of days.")
                if not 1 <= w <= 3650:
                    raise ValueError("Time window must be between 1 and 3650 days.")
                out["time_window_days"] = w
        if "unit" in d or not partial:
            out["unit"] = d.get("unit") or "number"
            if out["unit"] not in UNITS:
                raise ValueError(f"Unit must be one of: {', '.join(UNITS)}.")
        return out

    def usage_status(c, metric_id):
        res = latest_div(c)
        return [r for r in res if r["metric_id"] == metric_id]

    def metric_summary(c, m, res):
        mine = [r for r in res if r["metric_id"] == m["id"]]
        m = dict(m)
        m["value"] = semantic.canonical_value(c, m)
        m["dashboards"] = len(mine)
        m["inconsistent"] = sum(1 for r in mine if r["status"] == "inconsistent")
        m["needs_review"] = sum(1 for r in mine if r["status"] == "needs_review")
        m["status"] = ("inconsistent" if m["inconsistent"] else "needs_review" if m["needs_review"]
                       else "consistent")
        return m

    # ------------------------------------------------------------------ metrics
    @app.get("/api/metrics")
    @need("read")
    def list_metrics():
        c = db()
        res = latest_div(c)
        return jsonify(metrics=[metric_summary(c, m, res) for m in rows(c, "SELECT * FROM metrics ORDER BY name")],
                       bases={k: {"label": v["label"], "columns": v["columns"]} for k, v in BASES.items()})

    @app.post("/api/metrics/validate")
    @need("read")
    def validate_metric():
        d = request.get_json(silent=True) or {}
        base = d.get("base")
        if base not in BASES:
            return err("Choose a base model first.", 422)
        try:
            e, f = semantic.validate_definition(base, d.get("expression"), d.get("filter_sql"))
            feat = divergence.analyze(base, d["expression"], d.get("filter_sql"), d.get("time_window_days"))
            value = semantic.evaluate(c := db(), base, d["expression"], d.get("filter_sql"), d.get("time_window_days"))
        except sx.SQLParseError as exc:
            return jsonify(valid=False, error=str(exc))
        return jsonify(valid=True, normalized=feat["norm_expr"], normalized_filter=feat["norm_filter"],
                       aggregates=[divergence._fmt_agg(a) for a in feat["aggs"]], value=value,
                       sql=semantic.full_sql(base, d["expression"], d.get("filter_sql"), d.get("time_window_days")))

    @app.post("/api/metrics")
    @need("metric_write")
    def create_metric():
        d = request.get_json(silent=True) or {}
        try:
            m = clean_metric(d)
        except ValueError as exc:
            return err(str(exc), 422)
        semantic.validate_definition(m["base"], m["expression"], m["filter_sql"])
        c = db()
        key = slug(m["name"])
        if c.execute("SELECT 1 FROM metrics WHERE key=? OR name=?", (key, m["name"])).fetchone():
            return err("A metric with this name already exists.", 409)
        try:
            semantic.evaluate(c, m["base"], m["expression"], m["filter_sql"], m["time_window_days"])
        except sqlite3.Error as exc:
            return err(f"The expression could not be executed: {exc}", 422)
        ts = now()
        cur = c.execute(
            "INSERT INTO metrics(key,name,description,business_definition,base,expression,filter_sql,time_window_days,"
            "aggregation,unit,dimensions,owner,version,created_by,created_at,updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,1,?,?,?)",
            (key, m["name"], m["description"], m["business_definition"], m["base"], m["expression"], m["filter_sql"],
             m["time_window_days"], m["aggregation"], m["unit"], m["dimensions"], m["owner"], g.user["id"], ts, ts))
        c.execute("INSERT INTO metric_versions(metric_id,version,expression,filter_sql,time_window_days,change_note,"
                  "changed_by,created_at) VALUES (?,?,?,?,?,?,?,?)",
                  (cur.lastrowid, 1, m["expression"], m["filter_sql"], m["time_window_days"],
                   d.get("change_note") or "Initial definition", g.user["name"], ts))
        log_activity(c, g.user["name"], "metric.create", m["name"], m["expression"])
        notify(c, "metric", f"Metric created: {m['name']}", f"Defined by {g.user['name']}.", "info")
        c.commit()
        return jsonify(id=cur.lastrowid), 201

    @app.get("/api/metrics/<int:mid>")
    @need("read")
    def metric_detail(mid):
        c = db()
        m = semantic.metric_row(c, mid)
        if not m:
            return err("Metric not found", 404)
        res = [r for r in latest_div(c) if r["metric_id"] == mid]
        out = metric_summary(c, m, latest_div(c))
        out["sql"] = semantic.full_sql(m["base"], m["expression"], m["filter_sql"], m["time_window_days"])
        feat = divergence.analyze(m["base"], m["expression"], m["filter_sql"], m["time_window_days"])
        out["normalized"] = feat["norm_expr"]
        out["versions"] = rows(c, "SELECT * FROM metric_versions WHERE metric_id=? ORDER BY version DESC", (mid,))
        out["usage"] = [{"dashboard_id": r["dashboard_id"], "dashboard_name": r["dashboard_name"], "status": r["status"],
                         "severity": r["severity"], "local_value": r["local_value"], "impact_pct": r["impact_pct"],
                         "original_sql": r["original_sql"], "differences": r["differences"]} for r in res]
        out["trend"] = semantic.trend(c, m["base"], m["expression"], m["filter_sql"])
        dims = [x.strip() for x in (m["dimensions"] or "").split(",") if x.strip() in BASES[m["base"]]["columns"]]
        out["breakdowns"] = {dm: semantic.breakdown(c, m["base"], m["expression"], m["filter_sql"], dm) for dm in dims[:2]}
        return jsonify(out)

    @app.put("/api/metrics/<int:mid>")
    @need("metric_write")
    def update_metric(mid):
        c = db()
        old = semantic.metric_row(c, mid)
        if not old:
            return err("Metric not found", 404)
        d = request.get_json(silent=True) or {}
        try:
            upd = clean_metric(d, partial=True)
        except ValueError as exc:
            return err(str(exc), 422)
        merged = {**old, **upd}
        semantic.validate_definition(merged["base"], merged["expression"], merged["filter_sql"])
        if "name" in upd and upd["name"] != old["name"] and c.execute(
                "SELECT 1 FROM metrics WHERE name=? AND id<>?", (upd["name"], mid)).fetchone():
            return err("A metric with this name already exists.", 409)
        try:
            semantic.evaluate(c, merged["base"], merged["expression"], merged["filter_sql"], merged["time_window_days"])
        except sqlite3.Error as exc:
            return err(f"The expression could not be executed: {exc}", 422)
        logic_changed = any(old[k] != merged[k] for k in ("expression", "filter_sql", "time_window_days", "base"))
        version = old["version"] + 1 if logic_changed else old["version"]
        sets = ", ".join(f"{k}=?" for k in upd) + (", " if upd else "") + "version=?, updated_at=?"
        c.execute(f"UPDATE metrics SET {sets} WHERE id=?", [*upd.values(), version, now(), mid])
        if logic_changed:
            c.execute("INSERT INTO metric_versions(metric_id,version,expression,filter_sql,time_window_days,change_note,"
                      "changed_by,created_at) VALUES (?,?,?,?,?,?,?,?)",
                      (mid, version, merged["expression"], merged["filter_sql"], merged["time_window_days"],
                       d.get("change_note") or "Definition updated", g.user["name"], now()))
            notify(c, "metric", f"Metric definition updated: {merged['name']}",
                   f"Now v{version}, changed by {g.user['name']}. Dashboards were re-checked automatically.", "warning")
        log_activity(c, g.user["name"], "metric.update", merged["name"],
                     f"v{version}" + (" (logic changed)" if logic_changed else ""))
        c.commit()
        if logic_changed:                       # definitions changed -> re-run detection + reconciliation
            divergence.run_detection(c, g.user["name"], quiet=True)
            recon.run_reconciliation(c, g.user["name"])
        return jsonify(id=mid, version=version)

    @app.delete("/api/metrics/<int:mid>")
    @need("metric_write")
    def delete_metric(mid):
        c = db()
        m = semantic.metric_row(c, mid)
        if not m:
            return err("Metric not found", 404)
        used = c.execute("SELECT COUNT(*) FROM dashboard_metrics WHERE metric_id=?", (mid,)).fetchone()[0]
        if used and request.args.get("force") != "true":
            return err(f"'{m['name']}' is used by {used} dashboard(s). Deleting removes it from them.", 409, used_by=used)
        c.execute("DELETE FROM metrics WHERE id=?", (mid,))
        log_activity(c, g.user["name"], "metric.delete", m["name"], f"removed from {used} dashboard(s)")
        c.commit()
        divergence.run_detection(c, g.user["name"], quiet=True)
        recon.run_reconciliation(c, g.user["name"])
        return jsonify(ok=True)

    # ------------------------------------------------------------------ dashboards
    def dash_summary(c, dsh, res):
        mine = [r for r in res if r["dashboard_id"] == dsh["id"]]
        n = len(mine)
        ok = sum(1 for r in mine if r["status"] == "consistent")
        return {**dsh, "metrics": n, "consistent": ok, "inconsistent": sum(1 for r in mine if r["status"] == "inconsistent"),
                "needs_review": sum(1 for r in mine if r["status"] == "needs_review"),
                "consistency_pct": round(100 * ok / n, 1) if n else None}

    def clean_dash(d):
        name = (d.get("name") or "").strip()
        if not 2 <= len(name) <= 80:
            raise ValueError("Dashboard name must be 2-80 characters.")
        return name, (d.get("description") or "").strip() or None, (d.get("category") or "").strip() or None, \
            (d.get("owner") or "").strip() or None

    @app.get("/api/dashboards")
    @need("read")
    def list_dashboards():
        c = db()
        res = latest_div(c)
        return jsonify(dashboards=[dash_summary(c, d, res) for d in rows(c, "SELECT * FROM dashboards ORDER BY name")])

    @app.post("/api/dashboards")
    @need("dashboard_write")
    def create_dashboard():
        try:
            name, desc, cat, owner = clean_dash(request.get_json(silent=True) or {})
        except ValueError as exc:
            return err(str(exc), 422)
        c = db()
        if c.execute("SELECT 1 FROM dashboards WHERE name=?", (name,)).fetchone():
            return err("A dashboard with this name already exists.", 409)
        ts = now()
        cur = c.execute("INSERT INTO dashboards(name,description,category,owner,created_at,updated_at) VALUES (?,?,?,?,?,?)",
                        (name, desc, cat, owner or g.user["name"], ts, ts))
        log_activity(c, g.user["name"], "dashboard.create", name)
        c.commit()
        return jsonify(id=cur.lastrowid), 201

    @app.get("/api/dashboards/<int:did>")
    @need("read")
    def dashboard_detail(did):
        c = db()
        dsh = one(c, "SELECT * FROM dashboards WHERE id=?", (did,))
        if not dsh:
            return err("Dashboard not found", 404)
        res = {r["dashboard_metric_id"]: r for r in latest_div(c) if r["dashboard_id"] == did}
        items = []
        for dm in divergence.usage_rows(c, did):
            m = semantic.metric_row(c, dm["metric_id"])
            r = res.get(dm["id"])
            try:
                val = semantic.evaluate(c, m["base"], dm["expression"], dm["filter_sql"], dm["time_window_days"])
                tr = semantic.trend(c, m["base"], dm["expression"], dm["filter_sql"], months=12)
            except Exception:
                val, tr = None, []
            items.append({"id": dm["id"], "metric_id": m["id"], "metric_name": m["name"], "unit": m["unit"],
                          "local_expression": dm["expression"], "local_filter": dm["filter_sql"],
                          "local_window": dm["time_window_days"], "value": val, "trend": tr,
                          "canonical_value": r["canonical_value"] if r else None,
                          "canonical_expression": m["expression"], "canonical_filter": m["filter_sql"],
                          "canonical_window": m["time_window_days"], "version": m["version"],
                          "definition": m["business_definition"], "owner": m["owner"],
                          "status": r["status"] if r else "unchecked", "severity": r["severity"] if r else None,
                          "differences": r["differences"] if r else [], "recommendation": r["recommendation"] if r else None,
                          "original_sql": r["original_sql"] if r else None,
                          "canonical_sql": r["canonical_sql"] if r else None})
        out = dash_summary(c, dsh, [r for r in res.values()])
        out["items"] = items
        return jsonify(out)

    @app.put("/api/dashboards/<int:did>")
    @need("dashboard_write")
    def update_dashboard(did):
        c = db()
        if not one(c, "SELECT id FROM dashboards WHERE id=?", (did,)):
            return err("Dashboard not found", 404)
        try:
            name, desc, cat, owner = clean_dash(request.get_json(silent=True) or {})
        except ValueError as exc:
            return err(str(exc), 422)
        if c.execute("SELECT 1 FROM dashboards WHERE name=? AND id<>?", (name, did)).fetchone():
            return err("A dashboard with this name already exists.", 409)
        c.execute("UPDATE dashboards SET name=?,description=?,category=?,owner=?,updated_at=? WHERE id=?",
                  (name, desc, cat, owner, now(), did))
        log_activity(c, g.user["name"], "dashboard.update", name)
        c.commit()
        return jsonify(ok=True)

    @app.delete("/api/dashboards/<int:did>")
    @need("dashboard_write")
    def delete_dashboard(did):
        c = db()
        d = one(c, "SELECT name FROM dashboards WHERE id=?", (did,))
        if not d:
            return err("Dashboard not found", 404)
        c.execute("DELETE FROM dashboards WHERE id=?", (did,))
        log_activity(c, g.user["name"], "dashboard.delete", d["name"])
        c.commit()
        return jsonify(ok=True)

    @app.post("/api/dashboards/<int:did>/metrics")
    @need("dashboard_write")
    def assign_metric(did):
        c = db()
        d = request.get_json(silent=True) or {}
        dsh = one(c, "SELECT name FROM dashboards WHERE id=?", (did,))
        m = semantic.metric_row(c, d.get("metric_id") or 0)
        if not dsh or not m:
            return err("Dashboard or metric not found", 404)
        if c.execute("SELECT 1 FROM dashboard_metrics WHERE dashboard_id=? AND metric_id=?", (did, m["id"])).fetchone():
            return err("This metric is already on the dashboard.", 409)
        if d.get("use_central", True) or not (d.get("expression") or "").strip():
            expr, flt, win = m["expression"], m["filter_sql"], m["time_window_days"]
        else:
            expr, flt = d["expression"].strip(), (d.get("filter_sql") or "").strip() or None
            win = d.get("time_window_days") or None
            semantic.validate_definition(m["base"], expr, flt)
        c.execute("INSERT INTO dashboard_metrics(dashboard_id,metric_id,expression,filter_sql,time_window_days,created_at)"
                  " VALUES (?,?,?,?,?,?)", (did, m["id"], expr, flt, win, now()))
        log_activity(c, g.user["name"], "dashboard.assign", dsh["name"], f"added {m['name']}")
        c.commit()
        divergence.run_detection(c, g.user["name"], quiet=True)
        return jsonify(ok=True), 201

    @app.put("/api/dashboard-metrics/<int:dmid>")
    @need("dashboard_write")
    def update_dashboard_metric(dmid):
        c = db()
        dm = one(c, "SELECT dm.*, d.name AS dname FROM dashboard_metrics dm JOIN dashboards d ON d.id=dm.dashboard_id "
                    "WHERE dm.id=?", (dmid,))
        if not dm:
            return err("Not found", 404)
        m = semantic.metric_row(c, dm["metric_id"])
        d = request.get_json(silent=True) or {}
        if d.get("use_central"):
            expr, flt, win = m["expression"], m["filter_sql"], m["time_window_days"]
        else:
            expr = (d.get("expression") or "").strip()
            flt = (d.get("filter_sql") or "").strip() or None
            win = d.get("time_window_days") or None
            if win is not None:
                try:
                    win = int(win)
                except (TypeError, ValueError):
                    return err("Time window must be a whole number of days.", 422)
            semantic.validate_definition(m["base"], expr, flt)
        c.execute("UPDATE dashboard_metrics SET expression=?, filter_sql=?, time_window_days=? WHERE id=?",
                  (expr, flt, win, dmid))
        log_activity(c, g.user["name"], "dashboard.definition", dm["dname"], f"{m['name']} definition changed")
        c.commit()
        divergence.run_detection(c, g.user["name"], quiet=True)
        recon.run_reconciliation(c, g.user["name"])
        return jsonify(ok=True)

    @app.delete("/api/dashboard-metrics/<int:dmid>")
    @need("dashboard_write")
    def remove_dashboard_metric(dmid):
        c = db()
        dm = one(c, "SELECT dm.id, d.name dname, m.name mname FROM dashboard_metrics dm JOIN dashboards d ON "
                    "d.id=dm.dashboard_id JOIN metrics m ON m.id=dm.metric_id WHERE dm.id=?", (dmid,))
        if not dm:
            return err("Not found", 404)
        c.execute("DELETE FROM dashboard_metrics WHERE id=?", (dmid,))
        log_activity(c, g.user["name"], "dashboard.unassign", dm["dname"], f"removed {dm['mname']}")
        c.commit()
        divergence.run_detection(c, g.user["name"], quiet=True)
        return jsonify(ok=True)

    # ------------------------------------------------------------------ divergence & comparison
    @app.post("/api/divergence/detect")
    @need("run")
    def detect():
        return jsonify(divergence.run_detection(db(), g.user["name"]))

    @app.get("/api/divergence/results")
    @need("read")
    def divergence_results():
        c = db()
        res = latest_div(c)
        order = {"high": 0, "medium": 1, "low": 2, None: 3}
        res.sort(key=lambda r: ({"inconsistent": 0, "needs_review": 1, "consistent": 2}[r["status"]], order[r["severity"]]))
        runs = rows(c, "SELECT run_id, MIN(created_at) AS created_at, COUNT(*) AS total, SUM(status='consistent') AS ok, "
                       "SUM(status='inconsistent') AS bad, SUM(status='needs_review') AS review FROM divergence_results "
                       "GROUP BY run_id ORDER BY MAX(id) DESC LIMIT 15")
        return jsonify(results=res, runs=runs,
                       summary={"total": len(res), "consistent": sum(r["status"] == "consistent" for r in res),
                                "inconsistent": sum(r["status"] == "inconsistent" for r in res),
                                "needs_review": sum(r["status"] == "needs_review" for r in res),
                                "high": sum(r["severity"] == "high" and r["status"] != "consistent" for r in res)},
                       rules=rows(c, "SELECT * FROM business_rules ORDER BY id"))

    @app.get("/api/divergence/<int:rid>")
    @need("read")
    def divergence_one(rid):
        r = one(db(), "SELECT * FROM divergence_results WHERE id=?", (rid,))
        if not r:
            return err("Result not found", 404)
        return jsonify(divergence.hydrate(r))

    @app.get("/api/comparison")
    @need("read")
    def comparison():
        c = db()
        res = latest_div(c)
        return jsonify(results=res, dashboards=[d["name"] for d in rows(c, "SELECT name FROM dashboards ORDER BY name")],
                       metrics=[{"id": m["id"], "name": m["name"], "unit": m["unit"]}
                                for m in rows(c, "SELECT id,name,unit FROM metrics ORDER BY name")])

    # ------------------------------------------------------------------ data
    @app.post("/api/data/upload")
    @need("ingest")
    def upload():
        f = request.files.get("file")
        if not f or not f.filename:
            return err("Choose a CSV file to upload.", 400)
        raw = f.read()
        dataset = request.form.get("dataset") or None
        if dataset and not ingest.normalise_dataset_name(dataset):
            return err("Unknown dataset type.", 422)
        c = db()
        if request.form.get("dry_run") in ("1", "true", "yes"):
            _, report = ingest.preview(c, raw, f.filename, dataset)
            report["dry_run"] = True
            return jsonify(report)
        try:
            report = ingest.load(c, raw, f.filename, dataset, request.form.get("mode", "replace"), g.user["name"])
        except ingest.IngestError as exc:
            log_activity(c, g.user["name"], "data.upload_failed", f.filename, str(exc)[:200])
            notify(c, "upload", "Data upload failed", f"{f.filename}: {exc}", "critical")
            c.commit()
            raise
        report["kpi_changes"] = record_kpi_change(c, f"{report['dataset']} upload ({f.filename})",
                                                  report.get("kpi_changes", []))
        return jsonify(report), 201

    @app.post("/api/data/upload-batch")
    @need("ingest")
    def upload_batch():
        """Upload several CSVs at once (min 3). dry_run=1 validates only; otherwise imports all-or-nothing."""
        fs = [f for f in request.files.getlist("files") if f and f.filename]
        if not fs:
            return err("Choose at least 3 CSV files to upload.", 400)
        files = [(f.filename, f.read()) for f in fs]
        c = db()
        if request.form.get("dry_run") in ("1", "true", "yes"):
            _, summary = ingest.batch_preview(c, files)
            return jsonify(summary)
        mode = request.form.get("mode", "replace")
        if mode not in ("replace", "append"):
            return err("mode must be 'replace' or 'append'", 400)
        try:
            out = ingest.batch_load(c, files, mode, g.user["name"])
        except ingest.IngestError as exc:
            log_activity(c, g.user["name"], "data.upload_failed", f"{len(files)} files", str(exc)[:200])
            c.commit()
            raise
        names = ", ".join(r["dataset"] for r in out["files"])
        out["kpi_changes"] = record_kpi_change(c, f"{len(out['files'])}-file upload ({names})", out["kpi_changes"])
        sc = out["semantic_check"]
        notify(c, "upload", f"{len(out['files'])} datasets loaded",
               f"{names}. Semantic layer: {sc['ready']} of {sc['total']} metrics computable.", "success")
        log_activity(c, g.user["name"], "data.upload_batch", names, f"{sum(r['rows_loaded'] for r in out['files']):,} rows ({mode})")
        c.commit()
        return jsonify(out), 201

    @app.get("/api/semantic/readiness")
    @need("read")
    def semantic_readiness():
        return jsonify(semantic.readiness(db()))

    def record_kpi_change(c, source, changes):
        names = {m["key"]: (m["name"], m["unit"]) for m in rows(c, "SELECT key,name,unit FROM metrics")}
        ch = [{"name": names[x["key"]][0], "unit": names[x["key"]][1], "before": x["before"], "after": x["after"]}
              for x in changes if x["key"] in names and x["before"] != x["after"]]
        c.execute("INSERT OR REPLACE INTO settings(key,value) VALUES ('last_kpi_change', ?)",
                  (json.dumps({"at": now(), "source": source, "changes": ch}),))
        c.commit()
        return ch

    @app.post("/api/data/sample")
    @need("ingest")
    def load_sample():
        folder = (request.get_json(silent=True) or {}).get("folder", "base")
        if folder not in ("base", "batch_nov_2026"):
            return err("Unknown sample folder.", 422)
        c = db()
        out = seed.load_sample_data(c, folder, g.user["name"])
        record_kpi_change(c, f"sample data ({folder})", out["kpi_changes"])
        log_activity(c, g.user["name"], "data.sample", folder, f"{len(out['datasets'])} files loaded")
        notify(c, "upload", "Sample data loaded", f"Folder '{folder}' ({len(out['datasets'])} files).", "success")
        c.commit()
        return jsonify(loaded=[{"dataset": r["dataset"], "rows_loaded": r["rows_loaded"], "rejected": r["rows_rejected"]}
                               for r in out["datasets"]], reconciliation=out["reconciliation"])

    @app.delete("/api/data")
    @need("ingest")
    def clear_data():
        c = db()
        ingest.clear_all_data(c)
        log_activity(c, g.user["name"], "data.clear", "all datasets", "All six datasets emptied")
        divergence.run_detection(c, g.user["name"], quiet=True)
        recon.run_reconciliation(c, g.user["name"])
        return jsonify(ok=True)

    @app.get("/api/data/sources")
    @need("read")
    def data_sources():
        c = db()
        return jsonify(sources=rows(c, "SELECT * FROM data_sources ORDER BY id"),
                       history=ingest.upload_history(c),
                       required={k: v["required"] for k, v in ingest.DATASETS.items()})

    @app.get("/api/data/history/<int:uid>")
    @need("read")
    def upload_report(uid):
        r = one(db(), "SELECT * FROM uploaded_datasets WHERE id=?", (uid,))
        if not r:
            return err("Upload not found", 404)
        r["report"] = json.loads(r.pop("report_json") or "{}")
        return jsonify(r)

    @app.get("/api/data/quality")
    @need("read")
    def quality():
        return jsonify(ingest.data_quality(db()))

    # ------------------------------------------------------------------ reconciliation
    @app.post("/api/reconciliation/run")
    @need("run")
    def run_recon():
        return jsonify(recon.run_reconciliation(db(), g.user["name"]))

    @app.get("/api/reconciliation/results")
    @need("read")
    def recon_results():
        c = db()
        rid = request.args.get("run_id") or recon.latest_run(c)
        data = rows(c, "SELECT * FROM reconciliation_results WHERE run_id=? ORDER BY ABS(COALESCE(pct_difference,0)) DESC",
                    (rid,)) if rid else []
        return jsonify(run_id=rid, results=data, history=recon.history(c),
                       summary={"total": len(data), "passed": sum(r["status"] == "pass" for r in data),
                                "failed": sum(r["status"] == "fail" for r in data),
                                "tolerance_pct": float(get_setting(c, "recon_tolerance_pct", 0.5))})

    # ------------------------------------------------------------------ lineage
    @app.get("/api/lineage")
    @need("read")
    def lineage_all():
        return jsonify(lineage.build(db()))

    @app.get("/api/lineage/<int:mid>")
    @need("read")
    def lineage_metric(mid):
        if not semantic.metric_row(db(), mid):
            return err("Metric not found", 404)
        return jsonify(lineage.build(db(), mid))

    # ------------------------------------------------------------------ reports
    @app.get("/api/reports")
    @need("read")
    def report_list():
        return jsonify(reports=[{"name": k, "title": v} for k, v in reports.REPORTS.items()])

    @app.get("/api/reports/<name>")
    @need("read")
    def report(name):
        if name not in reports.REPORTS:
            return err("Unknown report", 404)
        fmt = request.args.get("format", "json")
        if fmt not in ("json", "csv", "pdf"):
            return err("format must be json, csv or pdf", 400)
        if fmt != "json" and "export" not in g.user["permissions"]:
            return err("Your role cannot export reports.", 403)
        rep = reports.build(db(), name)
        if fmt == "json":
            return jsonify(rep)
        log_activity(db(), g.user["name"], "report.export", rep["title"], fmt.upper())
        db().commit()
        if fmt == "csv":
            return Response(reports.to_csv(rep), mimetype="text/csv",
                            headers={"Content-Disposition": f"attachment; filename=metriclens_{name}.csv"})
        return Response(reports.to_pdf(rep), mimetype="application/pdf",
                        headers={"Content-Disposition": f"attachment; filename=metriclens_{name}.pdf"})

    # ------------------------------------------------------------------ notifications / activity
    @app.get("/api/notifications")
    @need("read")
    def notifications():
        c = db()
        return jsonify(notifications=rows(c, "SELECT * FROM notifications ORDER BY id DESC LIMIT 200"),
                       unread=c.execute("SELECT COUNT(*) FROM notifications WHERE is_read=0").fetchone()[0])

    @app.post("/api/notifications/read")
    @need("read")
    def mark_read():
        ids = (request.get_json(silent=True) or {}).get("ids")
        c = db()
        if ids:
            c.executemany("UPDATE notifications SET is_read=1 WHERE id=?", [(int(i),) for i in ids])
        else:
            c.execute("UPDATE notifications SET is_read=1")
        c.commit()
        return jsonify(ok=True)

    @app.get("/api/activity")
    @need("read")
    def activity():
        q = (request.args.get("q") or "").strip()
        try:
            limit = min(int(request.args.get("limit", 200)), 1000)
        except ValueError:
            limit = 200
        sql, p = "SELECT * FROM activity_logs", []
        if q:
            sql += " WHERE user_name LIKE ? OR action LIKE ? OR entity LIKE ? OR detail LIKE ?"
            p = [f"%{q}%"] * 4
        return jsonify(logs=rows(db(), sql + " ORDER BY id DESC LIMIT ?", p + [limit]))

    # ------------------------------------------------------------------ rules & settings
    @app.get("/api/settings")
    @need("read")
    def get_settings():
        c = db()
        keys = ("recon_tolerance_pct", "impact_high_pct", "impact_medium_pct", "quality_alert_score")
        return jsonify(settings={k: float(get_setting(c, k)) for k in keys},
                       rules=rows(c, "SELECT * FROM business_rules ORDER BY id"))

    @app.put("/api/settings")
    @need("rules")
    def put_settings():
        d = request.get_json(silent=True) or {}
        c = db()
        limits = {"recon_tolerance_pct": (0, 50), "impact_high_pct": (0.1, 100), "impact_medium_pct": (0.01, 100),
                  "quality_alert_score": (0, 100)}
        for k, v in (d.get("settings") or {}).items():
            if k not in limits:
                return err(f"Unknown setting {k}", 422)
            try:
                v = float(v)
            except (TypeError, ValueError):
                return err(f"{k} must be a number", 422)
            if not limits[k][0] <= v <= limits[k][1]:
                return err(f"{k} must be between {limits[k][0]} and {limits[k][1]}", 422)
            c.execute("INSERT OR REPLACE INTO settings(key,value) VALUES (?,?)", (k, str(v)))
        for r in d.get("rules") or []:
            if r.get("severity") not in ("low", "medium", "high") or r.get("verdict") not in ("inconsistent", "review"):
                return err("Invalid rule severity or verdict", 422)
            c.execute("UPDATE business_rules SET severity=?, verdict=? WHERE id=?", (r["severity"], r["verdict"], int(r["id"])))
        log_activity(c, g.user["name"], "settings.update", "platform", "Detection rules / thresholds updated")
        c.commit()
        if d.get("rules"):
            divergence.run_detection(c, g.user["name"], quiet=True)
        return jsonify(ok=True)

    # ------------------------------------------------------------------ overview
    @app.get("/api/overview")
    @need("read")
    def overview():
        c = db()
        res = latest_div(c)
        metrics = [metric_summary(c, m, res) for m in rows(c, "SELECT * FROM metrics")]
        q = ingest.data_quality(c)
        rid = recon.latest_run(c)
        rrows = rows(c, "SELECT * FROM reconciliation_results WHERE run_id=?", (rid,)) if rid else []
        by_key = {m["key"]: m for m in metrics}
        has = semantic.has_data(c)

        def tr(key, expr=None, months=18):
            m = by_key.get(key)
            if not m or not has:
                return []
            return semantic.trend(c, m["base"], expr or m["expression"], m["filter_sql"], months)

        rev, act = by_key.get("revenue"), by_key.get("active_users")
        breakdown_cat = semantic.breakdown(c, "orders", rev["expression"], rev["filter_sql"], "category") if rev and has else []
        breakdown_cty = semantic.breakdown(c, "orders", rev["expression"], rev["filter_sql"], "country", 6) if rev and has else []
        dash = [dash_summary(c, d, res) for d in rows(c, "SELECT * FROM dashboards ORDER BY name")]
        spread = []
        if rev:
            for r in res:
                if r["metric_id"] == rev["id"]:
                    spread.append({"dashboard": r["dashboard_name"], "value": r["local_value"], "status": r["status"]})
        total = len(res)
        ok = sum(r["status"] == "consistent" for r in res)
        sev_rank = {"high": 0, "medium": 1, "low": 2}
        recent_bad = sorted([r for r in res if r["status"] != "consistent"],
                            key=lambda r: (sev_rank.get(r["severity"], 3), -(abs(r["impact_pct"] or 0))))[:6]
        last = one(c, "SELECT MAX(last_loaded_at) AS t FROM data_sources")["t"]
        lk = get_setting(c, "last_kpi_change")
        div_at = one(c, "SELECT MAX(created_at) AS t FROM divergence_results")["t"]
        return jsonify(
            has_data=has,
            kpis={"total_metrics": len(metrics),
                  "consistent_metrics": sum(m["status"] == "consistent" for m in metrics),
                  "inconsistent_metrics": sum(m["status"] == "inconsistent" for m in metrics),
                  "review_metrics": sum(m["status"] == "needs_review" for m in metrics),
                  "total_dashboards": len(dash), "data_quality_score": q["overall_score"],
                  "reconciliation_errors": sum(r["status"] == "fail" for r in rrows),
                  "reconciliation_checks": len(rrows),
                  "consistency_pct": round(100 * ok / total, 1) if total else None,
                  "definitions_checked": total},
            business={k: {"name": by_key[k]["name"], "unit": by_key[k]["unit"], "value": by_key[k]["value"]}
                      for k in ("revenue", "total_orders", "aov", "active_users", "refund_rate", "unique_customers")
                      if k in by_key},
            trends={"revenue": tr("revenue"), "orders": tr("total_orders"),
                    "active_users": tr("active_users", "COUNT(DISTINCT user_id)") },
            revenue_by_category=breakdown_cat, revenue_by_country=breakdown_cty,
            dashboards=dash, status_breakdown={"consistent": ok, "inconsistent": sum(r["status"] == "inconsistent" for r in res),
                                               "needs_review": sum(r["status"] == "needs_review" for r in res)},
            revenue_spread=spread, recent_inconsistencies=[{k: r[k] for k in (
                "id", "dashboard_name", "metric_name", "status", "severity", "impact_pct", "differences")} for r in recent_bad],
            recent_activity=rows(c, "SELECT * FROM activity_logs ORDER BY id DESC LIMIT 8"),
            last_kpi_change=json.loads(lk) if lk else None,
            health={"database": "connected", "last_data_load": last, "last_divergence_run": div_at,
                    "last_reconciliation": rrows[0]["created_at"] if rrows else None,
                    "unread_notifications": c.execute("SELECT COUNT(*) FROM notifications WHERE is_read=0").fetchone()[0],
                    "data_bounds": semantic.data_bounds(c) if has else None,
                    "datasets_loaded": c.execute("SELECT COUNT(*) FROM data_sources WHERE row_count>0").fetchone()[0]},
        )

    return app
