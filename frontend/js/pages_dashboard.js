// Main dashboard — every number comes from /api/overview (database-backed).
import { api } from "./api.js";
import { esc, icon, fmtValue, fmtPct, fmtDate, ago, can, statusBadge, sevBadge, titleCase, toast, empty, tipHtml } from "./ui.js";
import { lineChart, donut, stackedRows, barChart, hbars, sparkline } from "./charts.js";

const money = (v) => "$" + (Math.abs(v) >= 1000 ? (v >= 1e6 ? (v / 1e6).toFixed(2) + "M" : (v / 1e3).toFixed(0) + "K") : v.toFixed(0));
const series = (arr) => arr.map((p) => ({ label: p.period, value: p.value }));
const ICON_FOR = { create: "plus", update: "edit", delete: "trash", upload: "upload", run: "play", login: "user", sample: "database", export: "download" };
const actIcon = (a) => ICON_FOR[Object.keys(ICON_FOR).find((k) => a.includes(k))] || "activity";

export async function render(root, _p, ctx) {
  const o = await api.get("/api/overview");
  const k = o.kpis, u = ctx.user;
  if (!o.has_data) {
    root.innerHTML = `<h1 class="sr">Main Dashboard</h1><div class="card card-pad empty"><b>No data loaded yet</b>Upload your six CSV datasets (sales, orders, customers, refunds, user activity, products) and every number on this dashboard will populate from them.
      <div class="row" style="justify-content:center;margin-top:16px"><a class="btn primary" href="/ingestion">${icon("upload")} Go to Data Ingestion</a>
</div></div>`;
    return;
  }

  const chg = o.last_kpi_change;
  const wanted = ["Revenue", "Total Orders", "Average Order Value", "Active Users"];
  const changes = chg ? chg.changes.filter((c) => wanted.includes(c.name)).slice(0, 4) : [];
  const hero = `<div class="hero"><div><h3>${chg ? "Dashboard refreshed after your last data load" : "Live from your loaded data"}</h3>
      <p>${chg ? `${esc(chg.source)} · ${ago(chg.at)}` : `Data through ${esc(o.health.data_bounds?.orders_to || "—")} · ${o.health.datasets_loaded}/6 datasets loaded`}</p></div>
      <div class="chg">${changes.length ? changes.map((c) => { const d = c.before ? ((c.after - c.before) / Math.abs(c.before)) * 100 : null;
        return `<div><small>${esc(c.name)}</small><b>${fmtValue(c.before, c.unit)} → ${fmtValue(c.after, c.unit)}</b> <span class="delta ${d >= 0 ? "up" : "down"}">${d === null ? "" : fmtPct(d, 1)}</span></div>`; }).join("")
        : `<div><small>Data through</small><b>${esc(o.health.data_bounds?.orders_to || "—")}</b></div><div><small>Definitions checked</small><b>${k.definitions_checked}</b></div>`}</div>
      <div class="row"><a class="btn" href="/ingestion" style="background:#fff">${icon("upload")} Load data</a></div></div>`;

  const kpi = (label, val, note, ic, cls = "") => `<div class="card kpi ${cls}"><div class="lbl"><span class="ico">${icon(ic)}</span>${label}</div><div class="val">${val}</div><div class="note">${note}</div></div>`;
  const qs = k.data_quality_score;
  const govern = [
    kpi("Total Metrics", k.total_metrics, "in the semantic layer", "layers"),
    kpi("Consistent Metrics", k.consistent_metrics, `${k.total_metrics ? Math.round((k.consistent_metrics / k.total_metrics) * 100) : 0}% of metrics`, "check", "good"),
    kpi("Inconsistent Metrics", k.inconsistent_metrics, k.review_metrics ? `+ ${k.review_metrics} need review` : "diverging definitions", "alert", k.inconsistent_metrics ? "bad" : "good"),
    kpi("Total Dashboards", k.total_dashboards, `${k.definitions_checked} metric definitions`, "grid"),
    kpi("Data Quality Score", qs === null ? "—" : qs + "<small style='font-size:15px;color:var(--text-3)'>/100</small>", "across 6 datasets", "shield", qs !== null && qs < 85 ? "warn" : "good"),
    kpi("Reconciliation Errors", k.reconciliation_errors, `of ${k.reconciliation_checks} checks failed`, "scale", k.reconciliation_errors ? "bad" : "good"),
    kpi("Metric Consistency", k.consistency_pct === null ? "—" : k.consistency_pct + "%", "definitions matching the layer", "trend", k.consistency_pct >= 90 ? "good" : k.consistency_pct >= 60 ? "warn" : "bad"),
  ].join("");

  const b = o.business;
  const biz = (key, ic, trendKey, color) => b[key] ? `<div class="card kpi"><div class="lbl"><span class="ico">${icon(ic)}</span>${esc(b[key].name)}</div>
      <div class="row spread" style="align-items:flex-end"><div class="val" data-tip="${tipHtml(b[key].name, fmtValue(b[key].value, b[key].unit, true))}">${fmtValue(b[key].value, b[key].unit)}</div>
      ${trendKey && o.trends[trendKey] ? sparkline(o.trends[trendKey].slice(-9), color) : ""}</div><div class="note">semantic-layer definition</div></div>` : "";
  const bizRow = biz("revenue", "dollar", "revenue", "var(--c1)") + biz("total_orders", "cart", "orders", "var(--c2)") + biz("aov", "trend", null) + biz("active_users", "users", "active_users", "var(--c3)");

  const st = o.status_breakdown;
  const dashRows = o.dashboards.map((d) => ({ label: d.name, right: d.metrics ? `${d.consistency_pct}% consistent` : "no metrics",
    parts: [{ name: "Consistent", value: d.consistent, color: "var(--good)" }, { name: "Inconsistent", value: d.inconsistent, color: "var(--bad)" }, { name: "Needs review", value: d.needs_review, color: "var(--warn)" }] }));
  const canon = o.business.revenue?.value;
  const spread = o.revenue_spread.map((s) => ({ label: s.dashboard.replace(" Dashboard", ""), value: s.value || 0,
    color: s.status === "consistent" ? "var(--good)" : s.status === "inconsistent" ? "var(--bad)" : "var(--warn)", tip: titleCase(s.status) }));
  const H = o.health;
  const hl = (label, val, cls = "") => `<div><span><i class="dotg ${cls}"></i>${label}</span><b>${val}</b></div>`;

  root.innerHTML = `<h1 class="sr">Main Dashboard</h1><div class="stack">${hero}
    <div class="grid g7">${govern}</div>
    <div class="grid g-kpi">${bizRow}</div>
    <div class="grid g-main">
      <div class="card"><div class="card-head"><div><h3>Revenue trend</h3><div class="sub">Net revenue by month · semantic-layer definition</div></div><a class="btn sm" href="/semantic">Definition</a></div>
        <div class="card-body">${lineChart({ series: [{ name: "Revenue", color: "var(--c1)", points: series(o.trends.revenue) }], fmt: money })}</div></div>
      <div class="card"><div class="card-head"><div><h3>Metric consistency</h3><div class="sub">Dashboard definitions vs the semantic layer</div></div></div>
        <div class="card-body">${donut({ big: (k.consistency_pct ?? 0) + "%", small: "consistent", segments: [
          { label: "Consistent", value: st.consistent, color: "var(--good)" }, { label: "Inconsistent", value: st.inconsistent, color: "var(--bad)" }, { label: "Needs review", value: st.needs_review, color: "var(--warn)" }] })}
          <p class="muted small" style="margin:14px 0 0">${st.inconsistent} definitions differ from the central logic. <a href="/dashboards">Review dashboards</a></p></div></div>
    </div>
    <div class="grid g2">
      <div class="card"><div class="card-head"><div><h3>Active users trend</h3><div class="sub">Distinct users with activity, by month</div></div></div>
        <div class="card-body">${lineChart({ series: [{ name: "Active users", color: "var(--c3)", points: series(o.trends.active_users) }], fmt: (v) => fmtValue(v, "number") })}</div></div>
      <div class="card"><div class="card-head"><div><h3>Dashboard comparison</h3><div class="sub">Share of each dashboard's metrics that match the layer</div></div></div>
        <div class="card-body">${stackedRows(dashRows)}<div class="legend"><span><i style="background:var(--good)"></i>Consistent</span><span><i style="background:var(--bad)"></i>Inconsistent</span><span><i style="background:var(--warn)"></i>Needs review</span></div></div></div>
    </div>
    <div class="grid g2">
      <div class="card"><div class="card-head"><div><h3>Revenue as each dashboard reports it</h3><div class="sub">Dashed line = centralised definition (${canon != null ? fmtValue(canon, "currency") : "—"})</div></div></div>
        <div class="card-body">${barChart({ items: spread, fmt: money, ref: canon != null ? { value: canon, label: "Semantic layer" } : null })}</div></div>
      <div class="card"><div class="card-head"><div><h3>Revenue by category</h3><div class="sub">Net revenue · top categories</div></div></div>
        <div class="card-body">${hbars(o.revenue_by_category.map((x) => ({ label: x.label, value: x.value })), money, "linear-gradient(90deg,var(--accent),var(--accent-2))")}</div></div>
    </div>
    <div class="grid g3">
      <div class="card"><div class="card-head"><h3>Recent inconsistencies</h3><a href="/dashboards" class="small">View dashboards</a></div><div class="card-body">
        ${o.recent_inconsistencies.length ? `<ul class="feed">${o.recent_inconsistencies.map((r) => `<li><span class="ico ${r.severity === "high" ? "bad" : "warn"}">${icon("alert")}</span>
          <div style="min-width:0"><div class="t">${esc(r.metric_name)} <span class="muted" style="font-weight:500">· ${esc(r.dashboard_name.replace(" Dashboard", ""))}</span></div>
          <div class="d">${esc(r.differences.map((d) => d.label).join(", "))}</div><div style="margin-top:4px">${sevBadge(r.severity)} ${r.impact_pct != null ? `<span class="tag">${fmtPct(r.impact_pct, 1)} vs layer</span>` : ""}</div></div></li>`).join("")}</ul>`
          : empty("All definitions agree", "No inconsistencies detected.")}</div></div>
      <div class="card"><div class="card-head"><h3>Recent activity</h3><a href="/activity" class="small">View all</a></div><div class="card-body"><ul class="feed">
        ${o.recent_activity.map((a) => `<li><span class="ico">${icon(actIcon(a.action))}</span><div style="min-width:0"><div class="t">${esc(a.action.replace(".", " · "))}</div><div class="d">${esc(a.user_name)} · ${esc((a.detail || a.entity || "").slice(0, 60))} · ${ago(a.created_at)}</div></div></li>`).join("")}</ul></div></div>
      <div class="card"><div class="card-head"><h3>System health</h3></div><div class="card-body"><div class="health">
        ${hl("Database", "Connected")}
        ${hl("Datasets loaded", `${H.datasets_loaded} / 6`, H.datasets_loaded < 6 ? "warn" : "")}
        ${hl("Last data load", ago(H.last_data_load))}
        ${hl("Last divergence run", ago(H.last_divergence_run))}
        ${hl("Last reconciliation", ago(H.last_reconciliation), k.reconciliation_errors ? "warn" : "")}
        ${hl("Data quality", qs === null ? "—" : qs + " / 100", qs < 85 ? "warn" : "")}
        ${hl("Unread alerts", H.unread_notifications, H.unread_notifications ? "warn" : "")}
        <div class="muted small" style="display:block;margin-top:4px">Data window: ${esc(H.data_bounds?.orders_from || "—")} → ${esc(H.data_bounds?.orders_to || "—")}</div></div></div></div>
    </div></div>`;


}
