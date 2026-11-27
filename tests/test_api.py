"""API integration + negative tests (real sample data, real SQLite)."""
import io, os, pytest
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
S = os.path.join(ROOT, "sample_data")

def up(client, h, path, **form):
    with open(path, "rb") as f:
        data = {"file": (io.BytesIO(f.read()), os.path.basename(path)), **form}
    return client.post("/api/data/upload", data=data, headers=h, content_type="multipart/form-data")

def upraw(client, h, content, name="x.csv", **form):
    return client.post("/api/data/upload", data={"file": (io.BytesIO(content), name), **form}, headers=h, content_type="multipart/form-data")

# ---- auth
def test_health(client):
    assert client.get("/api/health").json["status"] == "ok"

def test_unauthorized_access(client):
    for u in ("/api/metrics", "/api/overview", "/api/divergence/results", "/api/data/quality"):
        assert client.get(u).status_code == 401
    assert client.get("/api/metrics", headers={"Authorization": "Bearer garbage"}).status_code == 401

def test_register_validation_and_login(client):
    assert client.post("/api/auth/register", json={"name": "A", "email": "bad", "password": "x"}).status_code == 422
    r = client.post("/api/auth/register", json={"name": "New User", "email": "new@x.io", "password": "Passw0rdX"})
    assert r.status_code == 201 and r.json["user"]["role"] == "analyst"
    assert client.post("/api/auth/register", json={"name": "New User", "email": "new@x.io", "password": "Passw0rdX"}).status_code == 409
    assert client.post("/api/auth/login", json={"email": "new@x.io", "password": "wrong"}).status_code == 401
    assert client.post("/api/auth/login", json={"email": "new@x.io", "password": "Passw0rdX"}).status_code == 200

def test_rbac(client, viewer, analyst, admin):
    body = {"name": "T1", "base": "orders", "expression": "SUM(order_amount)", "unit": "currency"}
    assert client.post("/api/metrics", json=body, headers=viewer).status_code == 403
    assert client.post("/api/metrics", json=body, headers=analyst).status_code == 403
    assert client.post("/api/divergence/detect", headers=viewer).status_code == 403
    assert client.get("/api/users", headers=analyst).status_code == 403
    assert client.get("/api/reports/consistency?format=csv", headers=viewer).status_code == 403
    assert client.get("/api/users", headers=admin).status_code == 200

# ---- divergence on seeded data
def test_seeded_divergence_results(client, admin):
    d = client.get("/api/divergence/results", headers=admin).json
    by = {(r["dashboard_name"], r["metric_name"]): r for r in d["results"]}
    sales_rev = by[("Sales Dashboard", "Revenue")]
    assert sales_rev["status"] == "inconsistent" and sales_rev["severity"] == "high"
    assert sales_rev["differences"][0]["type"] == "refund_handling" and "centralised" in sales_rev["recommendation"]
    assert by[("Finance Dashboard", "Gross Sales")]["status"] == "consistent"
    assert by[("Customer Analytics Dashboard", "Revenue")]["status"] == "consistent"       # equivalent after normalisation
    assert by[("Finance Dashboard", "Revenue")]["status"] == "needs_review"
    assert by[("Sales Dashboard", "Total Orders")]["differences"][0]["type"] == "distinct_count"
    assert by[("Marketing Dashboard", "Active Users")]["differences"][0]["type"] == "time_window"
    assert d["summary"]["total"] == 18

def test_divergence_detail_404(client, admin):
    assert client.get("/api/divergence/99999", headers=admin).status_code == 404

# ---- metric CRUD
def test_metric_crud_and_versioning(client, admin):
    h = admin
    body = {"name": "Test Net Sales", "base": "orders", "expression": "SUM(order_amount)", "filter_sql": "order_status <> 'cancelled'", "unit": "currency", "owner": "QA"}
    r = client.post("/api/metrics", json=body, headers=h); assert r.status_code == 201; mid = r.json["id"]
    assert client.post("/api/metrics", json=body, headers=h).status_code == 409
    assert client.put(f"/api/metrics/{mid}", json={"expression": "SUM(order_amount"}, headers=h).status_code == 422
    r = client.put(f"/api/metrics/{mid}", json={"expression": "SUM(order_amount) - SUM(refund_amount)", "change_note": "net"}, headers=h)
    assert r.status_code == 200 and r.json["version"] == 2
    d = client.get(f"/api/metrics/{mid}", headers=h).json
    assert [v["version"] for v in d["versions"]] == [2, 1] and d["value"] > 0
    rev = next(m["id"] for m in client.get("/api/metrics", headers=h).json["metrics"] if m["name"] == "Revenue")
    assert client.delete(f"/api/metrics/{rev}", headers=h).status_code == 409          # in use -> needs force
    assert client.delete(f"/api/metrics/{mid}", headers=h).status_code == 200          # unused -> fine
def test_metric_unused_delete(client, admin):
    r = client.post("/api/metrics", json={"name": "Temp Metric", "base": "activity", "expression": "COUNT(*)"}, headers=admin)
    assert client.delete(f"/api/metrics/{r.json['id']}", headers=admin).status_code == 200

@pytest.mark.parametrize("expr", ["SUM(order_amount", "DROP TABLE users", "SUM(secret_col)", "order_amount", "SUM(order_amount); --"])
def test_malformed_sql_rejected_by_api(client, admin, expr):
    r = client.post("/api/metrics", json={"name": "Bad " + str(abs(hash(expr))), "base": "orders", "expression": expr}, headers=admin)
    assert r.status_code == 422 and "error" in r.json
    v = client.post("/api/metrics/validate", json={"base": "orders", "expression": expr}, headers=admin).json
    assert v["valid"] is False

def test_dashboard_metric_assignment_triggers_detection(client, admin):
    r = client.post("/api/dashboards", json={"name": "QA Board"}, headers=admin); assert r.status_code == 201; did = r.json["id"]
    assert client.post("/api/dashboards", json={"name": "QA Board"}, headers=admin).status_code == 409
    mets = client.get("/api/metrics", headers=admin).json["metrics"]; mid = next(m["id"] for m in mets if m["name"] == "Revenue")
    r = client.post(f"/api/dashboards/{did}/metrics", json={"metric_id": mid, "use_central": False, "expression": "SUM(order_amount)"}, headers=admin); assert r.status_code == 201
    d = client.get(f"/api/dashboards/{did}", headers=admin).json
    assert d["items"][0]["status"] == "inconsistent"
    dm = d["items"][0]["id"]
    assert client.put(f"/api/dashboard-metrics/{dm}", json={"use_central": True}, headers=admin).status_code == 200
    assert client.get(f"/api/dashboards/{did}", headers=admin).json["items"][0]["status"] == "consistent"
    assert client.delete(f"/api/dashboards/{did}", headers=admin).status_code == 200

# ---- reconciliation, lineage, reports
def test_reconciliation(client, admin):
    r = client.post("/api/reconciliation/run", headers=admin).json
    assert r["failed"] > 0 and r["passed"] > 0
    res = client.get("/api/reconciliation/results", headers=admin).json
    bad = next(x for x in res["results"] if x["dashboard_name"] == "Sales Dashboard" and x["metric_name"] == "Revenue")
    assert bad["status"] == "fail" and abs(bad["difference"] - (bad["actual"] - bad["expected"])) < 1e-6 and bad["pct_difference"] > 5

def test_lineage(client, admin):
    g = client.get("/api/lineage", headers=admin).json
    assert len(g["layers"]) == 6 and {n["layer"] for n in g["nodes"]} == set(range(6))
    mid = next(m["id"] for m in client.get("/api/metrics", headers=admin).json["metrics"] if m["name"] == "Active Users")
    sub = client.get(f"/api/lineage/{mid}", headers=admin).json
    assert any(n["id"] == "src:user_activity" for n in sub["nodes"]) and not any(n["id"] == "src:sales" for n in sub["nodes"])
    assert client.get("/api/lineage/99999", headers=admin).status_code == 404

@pytest.mark.parametrize("name", ["consistency", "divergence", "quality", "reconciliation", "lineage", "dashboard_performance"])
def test_reports_and_exports(client, admin, name):
    j = client.get(f"/api/reports/{name}", headers=admin).json; assert j["rows"] and j["columns"]
    c = client.get(f"/api/reports/{name}?format=csv", headers=admin); assert c.status_code == 200 and c.mimetype == "text/csv"
    p = client.get(f"/api/reports/{name}?format=pdf", headers=admin); assert p.data[:4] == b"%PDF"
    assert client.get("/api/reports/nope", headers=admin).status_code == 404

# ---- ingestion (positive + negative)
def test_upload_negative_cases(client, admin):
    inv = os.path.join(S, "invalid")
    r = up(client, admin, os.path.join(inv, "sales_missing_amount_column.csv")); assert r.status_code == 422 and "amount" in r.json["missing_columns"]
    assert up(client, admin, os.path.join(inv, "empty.csv")).status_code == 422
    assert up(client, admin, os.path.join(inv, "not_a_csv.csv")).status_code == 415
    assert upraw(client, admin, b"a,b\n1,2\n", "x.pdf").status_code == 415
    assert upraw(client, admin, b"foo,bar\n1,2\n").status_code == 422             # unrecognised
    assert client.post("/api/data/upload", headers=admin).status_code == 400       # no file
    r = up(client, admin, os.path.join(inv, "orders_bad_dates.csv"), dataset="orders", dry_run="1")
    assert r.status_code == 200 and r.json["rows_rejected"] == 6 and any("invalid date" in k for k in r.json["rejected_reasons"])
    assert client.post("/api/data/upload", data={"file": (io.BytesIO(b"x"), "a.csv")}, headers={"Authorization": "x"}).status_code == 401

def test_upload_append_flexes_dashboard_and_cleans(client, admin):
    before = client.get("/api/overview", headers=admin).json["business"]["revenue"]["value"]
    tot = {}
    for ds in ["customers", "orders", "sales", "refunds", "user_activity"]:
        r = up(client, admin, os.path.join(S, "batch_nov_2026", f"{ds}.csv"), mode="append")
        assert r.status_code == 201, r.json; tot[ds] = r.json
    s = tot["sales"]
    assert s["rows_rejected"] == 10 and s["duplicates_removed"] == 12              # N/A + missing id + negative; exact dups
    after = client.get("/api/overview", headers=admin).json
    assert after["business"]["revenue"]["value"] > before and after["last_kpi_change"]["changes"]
    again = up(client, admin, os.path.join(S, "batch_nov_2026", "orders.csv"), mode="append").json   # idempotent
    assert again["rows_loaded"] == 0 and again["existing_rows_skipped"] > 0
    hist = client.get("/api/data/sources", headers=admin).json["history"]; assert hist[0]["dataset"] == "orders"
    q = client.get("/api/data/quality", headers=admin).json; assert 0 < q["overall_score"] <= 100 and q["issues"]
    notes = client.get("/api/notifications", headers=admin).json; assert any(n["type"] == "upload" for n in notes["notifications"])
    logs = client.get("/api/activity?q=data.upload", headers=admin).json["logs"]; assert logs

def test_clear_and_empty_state(client, admin):
    assert client.delete("/api/data", headers=admin).status_code == 200
    o = client.get("/api/overview", headers=admin).json; assert o["has_data"] is False
    assert client.get("/api/data/quality", headers=admin).json["overall_score"] is None
    assert client.post("/api/divergence/detect", headers=admin).status_code == 200      # no crash on empty data
    assert client.post("/api/data/sample", json={"folder": "base"}, headers=admin).status_code == 200
    assert client.get("/api/overview", headers=admin).json["has_data"] is True

# ---- resilience
def test_database_connection_failure(tmp_path):
    from backend.app import create_app
    app = create_app(db_path=str(tmp_path / "ok.db"), seed_data=False)
    app.config["DB_PATH"] = "/proc/nonexistent/dir/x.db"
    r = app.test_client().get("/api/health")
    assert r.status_code == 503 and r.json["status"] == "degraded"
    assert app.test_client().get("/api/metrics").status_code in (401, 503)

def test_unknown_api_route_json(client):
    r = client.get("/api/nope"); assert r.status_code == 404 and r.json["error"]

# ---- SEO / routing
def test_clean_urls_404_and_seo_files(client):
    assert client.get("/dashboard").status_code == 200 and client.get("/semantic/3/edit").status_code == 200
    r = client.get("/no-such-page"); assert r.status_code == 404 and b"Page not found" in r.data
    assert client.get("/dist/app.js.map").status_code == 404
    assert b"Sitemap:" in client.get("/robots.txt").data
    assert b"<urlset" in client.get("/sitemap.xml").data and b"# MetricLens" in client.get("/llms.txt").data
    html = client.get("/login").data.decode()
    assert '<link rel="canonical" href="http://localhost/login">' in html and "og:image" in html and "application/ld+json" in html
    assert "vite" not in html.lower() and "react" not in html.lower()
    g = client.get("/dist/app.js", headers={"Accept-Encoding": "gzip"}); assert g.headers.get("Content-Encoding") == "gzip"


def test_open_workspace_starts_empty_and_needs_no_login(tmp_path, monkeypatch):
    from backend.app import create_app
    monkeypatch.setenv("METRICLENS_AUTH", "off")
    c = create_app(db_path=str(tmp_path / "open.db")).test_client()
    assert c.get("/").status_code == 302 and c.get("/").headers["Location"].endswith("/ingestion")
    o = c.get("/api/overview"); assert o.status_code == 200 and o.json["has_data"] is False
    assert all(s["row_count"] == 0 for s in c.get("/api/data/sources").json["sources"])
    assert c.get("/api/notifications").json["unread"] == 0
    with open(os.path.join(S, "base", "products.csv"), "rb") as f:
        r = c.post("/api/data/upload", data={"file": (io.BytesIO(f.read()), "products.csv")}, content_type="multipart/form-data")
    assert r.status_code == 201
    for gone in ("/divergence", "/comparison", "/reconciliation", "/profile"):
        assert c.get(gone).status_code == 404


def test_batch_upload_min_three_and_semantic_check(client, admin):
    def files(names, base=os.path.join(S, "base")):
        return [(io.BytesIO(open(os.path.join(base, n + ".csv"), "rb").read()), n + ".csv") for n in names]
    post = lambda data: client.post("/api/data/upload-batch", data=data, headers=admin, content_type="multipart/form-data")
    r = post({"files": files(["sales", "orders"]), "dry_run": "1"})
    assert r.status_code == 200 and not r.json["can_import"] and "at least 3" in r.json["errors"][0]
    assert post({"files": files(["sales", "orders"])}).status_code == 422                 # import refused too
    dup = files(["sales", "orders"]) + [(io.BytesIO(open(os.path.join(S, "base", "sales.csv"), "rb").read()), "sales_copy.csv")]
    assert not post({"files": dup, "dry_run": "1"}).json["can_import"]                    # same dataset twice
    bad = files(["sales", "orders"]) + [(io.BytesIO(open(os.path.join(S, "invalid", "sales_missing_amount_column.csv"), "rb").read()), "bad.csv")]
    j = post({"files": bad, "dry_run": "1"}).json
    assert not j["can_import"] and [f["ok"] for f in j["files"]].count(False) == 1
    r = post({"files": files(["refunds", "orders", "sales", "products", "customers", "user_activity"]), "mode": "replace"})
    assert r.status_code == 201, r.json
    assert [f["dataset"] for f in r.json["files"]] == ["products", "customers", "orders", "sales", "refunds", "user_activity"]
    sc = r.json["semantic_check"]; assert sc["ready"] == sc["total"] == 10
    rev = next(m for m in sc["metrics"] if m["name"] == "Revenue"); assert set(rev["needs"]) == {"sales", "refunds", "orders"}
    assert client.get("/api/semantic/readiness", headers=admin).json["ready"] == 10
