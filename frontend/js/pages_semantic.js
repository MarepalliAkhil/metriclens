// Semantic layer: metric list, create/edit form with live SQL validation, details.
import { api } from "./api.js";
import { esc, $, $$, icon, fmtValue, fmtPct, fmtDate, can, statusBadge, sevBadge, titleCase, toast, confirmDialog, empty, debounce, tipHtml } from "./ui.js";
import { lineChart, hbars } from "./charts.js";

const money = (v) => "$" + (Math.abs(v) >= 1e6 ? (v / 1e6).toFixed(2) + "M" : Math.abs(v) >= 1e3 ? (v / 1e3).toFixed(0) + "K" : v.toFixed(0));
const axisFmt = (unit) => (v) => (unit === "currency" ? money(v) : unit === "percent" ? (v * 100).toFixed(1) + "%" : fmtValue(v, "number"));

export async function renderList(root, _p, ctx) {
  const { metrics } = await api.get("/api/metrics");
  const canWrite = can(ctx.user, "metric_write");
  const state = { q: "", status: "", base: "" };
  const draw = () => {
    const rows = metrics.filter((m) => (!state.q || (m.name + m.description + m.owner + m.expression).toLowerCase().includes(state.q)) &&
      (!state.status || m.status === state.status) && (!state.base || m.base === state.base));
    $("#mbody").innerHTML = rows.length ? rows.map((m) => `<tr class="click" data-id="${m.id}">
      <td><b>${esc(m.name)}</b><div class="muted small">${esc(m.description || "")}</div></td>
      <td><code>${esc(m.expression.length > 54 ? m.expression.slice(0, 52) + "…" : m.expression)}</code></td>
      <td><span class="tag">${m.base === "orders" ? "Orders & Revenue" : "User Activity"}</span></td>
      <td class="num">v${m.version}</td><td>${esc(m.owner || "—")}</td>
      <td class="num" data-tip="${tipHtml(m.name, fmtValue(m.value, m.unit, true))}"><b>${fmtValue(m.value, m.unit)}</b></td>
      <td class="num">${m.dashboards}</td><td>${m.dashboards ? statusBadge(m.status) : '<span class="badge b-neutral">Not used</span>'}</td>
      <td class="right" style="white-space:nowrap"><a class="btn sm" href="/semantic/${m.id}">${icon("eye")} View</a>
        ${canWrite ? `<a class="btn sm" href="/semantic/${m.id}/edit" aria-label="Edit ${esc(m.name)}">${icon("edit")}</a><button class="btn sm danger" data-del="${m.id}" aria-label="Delete ${esc(m.name)}">${icon("trash")}</button>` : ""}</td></tr>`).join("")
      : `<tr><td colspan="9">${empty("No metrics match", "Try clearing the filters.")}</td></tr>`;
  };
  root.innerHTML = `<div class="page-head"><div><h1>Semantic Layer</h1><p>The single source of truth for business metrics. Every dashboard definition is compared against what is defined here.</p></div>
    <div class="actions">${canWrite ? `<a class="btn primary" href="/semantic/new">${icon("plus")} Create metric</a>` : ""}</div></div>
    <div class="card"><div class="card-body" style="padding-bottom:6px"><div class="filters">
      <div class="search">${icon("search")}<input id="q" placeholder="Search metrics, owners, SQL…" aria-label="Search metrics"></div>
      <select id="fs" aria-label="Status"><option value="">All statuses</option><option value="consistent">Consistent</option><option value="inconsistent">Inconsistent</option><option value="needs_review">Needs review</option></select>
      <select id="fb" aria-label="Base model"><option value="">All models</option><option value="orders">Orders &amp; Revenue</option><option value="activity">User Activity</option></select>
      <span class="muted small" style="margin-left:auto">${metrics.length} metrics</span></div></div>
    <div class="table-wrap"><table><thead><tr><th>Metric</th><th>Definition (SQL)</th><th>Model</th><th class="num">Version</th><th>Owner</th><th class="num">Value</th><th class="num">Dashboards</th><th>Status</th><th></th></tr></thead><tbody id="mbody"></tbody></table></div></div>`;
  draw();
  $("#q").oninput = debounce((e) => { state.q = e.target.value.trim().toLowerCase(); draw(); }, 120);
  $("#fs").onchange = (e) => { state.status = e.target.value; draw(); };
  $("#fb").onchange = (e) => { state.base = e.target.value; draw(); };
  root.addEventListener("click", async (e) => {
    const del = e.target.closest("[data-del]");
    if (del) { e.stopPropagation(); return deleteMetric(+del.dataset.del, metrics, ctx); }
    const tr = e.target.closest("tr.click"); if (tr && !e.target.closest("a,button")) ctx.nav(`semantic/${tr.dataset.id}`);
  });
}

async function deleteMetric(id, metrics, ctx) {
  const m = metrics.find((x) => x.id === id);
  const used = m ? m.dashboards : 0;
  const ok = await confirmDialog(`Delete “${m?.name}”?`, used ? `This metric is used by <b>${used}</b> dashboard definition(s). They will be removed from those dashboards. This cannot be undone.` : "This cannot be undone.");
  if (!ok) return;
  try { await api.del(`/api/metrics/${id}?force=true`); toast("Metric deleted", m?.name, "ok"); ctx.reload(); }
  catch (e) { toast("Could not delete", e.message, "error"); }
}

// ---------------------------------------------------------------- form
export async function renderForm(root, params, ctx) {
  const id = params[0] ? +params[0] : null;
  if (!can(ctx.user, "metric_write")) { root.innerHTML = `<div class="card card-pad empty"><b>Not allowed</b>Your role (${esc(titleCase(ctx.user.role))}) cannot define metrics. Ask a Data Engineer or Admin.</div>`; return; }
  const meta = await api.get("/api/metrics");
  const bases = meta.bases;
  const m = id ? await api.get(`/api/metrics/${id}`) : { name: "", base: "orders", unit: "number", expression: "", filter_sql: "", time_window_days: "", description: "", business_definition: "", owner: ctx.user.name, dimensions: "", aggregation: "" };
  if (id) ctx.title(`Edit ${m.name}`);
  root.innerHTML = `<div class="page-head"><div><h1>${id ? "Edit metric" : "Create metric"}</h1>
    <p>${id ? `Changing the SQL logic creates version ${m.version + 1} and automatically re-checks every dashboard.` : "Define the calculation once. Dashboards will be validated against it."}</p></div></div>
    <form id="mf" class="grid g-main" novalidate>
      <div class="card card-pad"><div class="form-grid">
        <div class="field"><label class="f" for="name">Metric name *</label><input id="name" maxlength="80" value="${esc(m.name)}" required><div class="err" data-for="name"></div></div>
        <div class="field"><label class="f" for="owner">Owner</label><input id="owner" value="${esc(m.owner || "")}"></div>
        <div class="field"><label class="f" for="base">Base model *</label><select id="base">${Object.entries(bases).map(([k, v]) => `<option value="${k}" ${m.base === k ? "selected" : ""}>${esc(v.label)}</option>`).join("")}</select></div>
        <div class="field"><label class="f" for="unit">Value type *</label><select id="unit">${["currency", "number", "percent"].map((u) => `<option value="${u}" ${m.unit === u ? "selected" : ""}>${titleCase(u)}</option>`).join("")}</select></div>
      </div>
      <div class="field"><label class="f" for="description">Short description</label><input id="description" value="${esc(m.description || "")}"></div>
      <div class="field"><label class="f" for="business_definition">Business definition</label><textarea id="business_definition" placeholder="What does this metric mean to the business?">${esc(m.business_definition || "")}</textarea></div>
      <div class="field"><label class="f" for="expression">SQL expression (aggregate) *</label><textarea class="code" id="expression" spellcheck="false" placeholder="SUM(order_amount) - SUM(refund_amount)">${esc(m.expression)}</textarea>
        <div class="err" data-for="expression"></div><div class="hint">Columns: <span id="chips"></span></div></div>
      <div class="form-grid"><div class="field"><label class="f" for="filter_sql">Filter (WHERE condition)</label><input class="code" id="filter_sql" spellcheck="false" placeholder="order_status <> 'cancelled'" value="${esc(m.filter_sql || "")}"></div>
        <div class="field"><label class="f" for="time_window_days">Rolling time window (days)</label><input id="time_window_days" type="number" min="1" max="3650" placeholder="all time" value="${m.time_window_days || ""}"><div class="err" data-for="time_window_days"></div></div>
        <div class="field"><label class="f" for="aggregation">Aggregation method</label><input id="aggregation" placeholder="SUM, COUNT DISTINCT, RATIO…" value="${esc(m.aggregation || "")}"></div>
        <div class="field"><label class="f" for="dimensions">Dimensions</label><input id="dimensions" placeholder="country, category" value="${esc(m.dimensions || "")}"><div class="hint">Comma-separated columns this metric can be split by.</div></div></div>
      ${id ? `<div class="field"><label class="f" for="change_note">Change note</label><input id="change_note" placeholder="Why is the definition changing?"></div>` : ""}
      <div class="err" id="formerr" role="alert" style="margin-bottom:10px"></div>
      <div class="row"><button class="btn primary" id="save">${icon("check")} ${id ? "Save changes" : "Create metric"}</button><a class="btn" href="/semantic${id ? "/" + id : ""}">Cancel</a></div></div>
      <div class="stack"><div class="card card-pad"><h3>Live validation</h3><div class="sub" style="margin-bottom:12px">Parsed and executed against current data.</div><div id="live"><span class="muted small">Start typing an expression…</span></div></div>
        <div class="card card-pad"><h3>How it works</h3><p class="muted small" style="margin:8px 0 0">Expressions are parsed (not string-matched), normalised and re-rendered from a syntax tree. Only whitelisted columns and functions (SUM, COUNT, AVG, MIN, MAX, ROUND, COALESCE, ABS, NULLIF, CASE) are accepted.</p></div></div></form>`;

  const f = (k) => $("#" + k);
  const drawChips = () => { $("#chips").innerHTML = bases[f("base").value].columns.map((c) => `<code style="cursor:pointer;margin-right:6px" data-col="${c}">${c}</code>`).join(""); };
  drawChips();
  $("#chips").onclick = (e) => { const c = e.target.dataset.col; if (c) { const t = f("expression"); t.setRangeText(c, t.selectionStart, t.selectionEnd, "end"); t.focus(); validate(); } };
  const validate = debounce(async () => {
    const expression = f("expression").value.trim(); const live = $("#live");
    if (!expression) { live.innerHTML = '<span class="muted small">Start typing an expression…</span>'; $('[data-for="expression"]').textContent = ""; return; }
    try {
      const r = await api.post("/api/metrics/validate", { base: f("base").value, expression, filter_sql: f("filter_sql").value, time_window_days: f("time_window_days").value || null });
      if (!r.valid) { live.innerHTML = `<span class="badge b-bad">Invalid</span><p class="small" style="color:var(--bad);margin:10px 0 0">${esc(r.error)}</p>`; $('[data-for="expression"]').textContent = r.error; return; }
      $('[data-for="expression"]').textContent = "";
      live.innerHTML = `<span class="badge b-good">Valid</span><div class="small muted" style="margin:12px 0 4px">Current value</div><div style="font-size:24px;font-weight:700">${fmtValue(r.value, f("unit").value, true)}</div>
        <div class="small muted" style="margin:12px 0 4px">Normalised SQL</div><pre class="sql">${esc(r.sql)}</pre><div class="small muted" style="margin:12px 0 4px">Aggregates detected</div>${r.aggregates.map((a) => `<span class="tag" style="margin:0 6px 6px 0">${esc(a)}</span>`).join("")}`;
    } catch (e) { live.innerHTML = `<span class="badge b-bad">${esc(e.message)}</span>`; }
  }, 350);
  ["expression", "filter_sql", "time_window_days", "unit"].forEach((k) => f(k).addEventListener("input", validate));
  f("base").addEventListener("change", () => { drawChips(); validate(); });
  if (m.expression) validate();

  $("#mf").onsubmit = async (e) => {
    e.preventDefault(); $$(".err").forEach((x) => (x.textContent = ""));
    const body = {}; ["name", "owner", "base", "unit", "description", "business_definition", "expression", "filter_sql", "aggregation", "dimensions", "change_note"].forEach((k) => { if (f(k)) body[k] = f(k).value; });
    body.time_window_days = f("time_window_days").value || null;
    if (body.name.trim().length < 2) return ($('[data-for="name"]').textContent = "Enter a name (min 2 characters).");
    if (!body.expression.trim()) return ($('[data-for="expression"]').textContent = "SQL expression is required.");
    $("#save").disabled = true;
    try {
      const r = id ? await api.put(`/api/metrics/${id}`, body) : await api.post("/api/metrics", body);
      toast(id ? "Metric updated" : "Metric created", id ? `Now v${r.version}. Dashboards re-checked.` : body.name, "ok");
      ctx.nav(`semantic/${id || r.id}`);
    } catch (ex) { $("#formerr").textContent = ex.message; $("#save").disabled = false; }
  };
}

// ---------------------------------------------------------------- details
export async function renderDetail(root, params, ctx) {
  const id = +params[0];
  const m = await api.get(`/api/metrics/${id}`);
  const canWrite = can(ctx.user, "metric_write");
  ctx.title(`${m.name} metric`);
  const fmtAxis = axisFmt(m.unit);
  const dims = Object.entries(m.breakdowns || {});
  root.innerHTML = `<div class="page-head"><div><h1>${esc(m.name)} <span class="tag">v${m.version}</span> ${m.dashboards ? statusBadge(m.status) : ""}</h1><p>${esc(m.description || "")}</p></div>
      <div class="actions"><a class="btn" href="/lineage?m=${m.id}">${icon("network")} Lineage</a>${canWrite ? `<a class="btn" href="/semantic/${m.id}/edit">${icon("edit")} Edit</a><button class="btn danger" id="del">${icon("trash")} Delete</button>` : ""}</div></div>
    <div class="grid g-main"><div class="stack">
      <div class="card card-pad"><h3>Business definition</h3><p style="margin:10px 0 0;font-size:15px">${esc(m.business_definition || "No business definition recorded.")}</p></div>
      <div class="card"><div class="card-head"><div><h3>Trend</h3><div class="sub">Monthly value using the centralised definition</div></div><div class="kpi" style="padding:0;text-align:right"><div class="val" style="margin:0;font-size:24px">${fmtValue(m.value, m.unit)}</div><div class="note">current value</div></div></div>
        <div class="card-body">${lineChart({ series: [{ name: m.name, color: "var(--c1)", points: m.trend.map((p) => ({ label: p.period, value: p.value })) }], fmt: fmtAxis })}</div></div>
      ${dims.map(([d, items]) => `<div class="card"><div class="card-head"><div><h3>By ${esc(titleCase(d))}</h3><div class="sub">Top values</div></div></div><div class="card-body">${hbars(items, (v) => fmtValue(v, m.unit))}</div></div>`).join("")}
      <div class="card"><div class="card-head"><div><h3>Associated dashboards</h3><div class="sub">How each dashboard currently defines this metric</div></div></div>
        <div class="table-wrap"><table><thead><tr><th>Dashboard</th><th>Dashboard definition</th><th class="num">Shown value</th><th class="num">Δ vs layer</th><th>Status</th><th>Severity</th></tr></thead><tbody>
        ${m.usage.length ? m.usage.map((u) => `<tr class="click" data-href="/dashboards/${u.dashboard_id}"><td><b>${esc(u.dashboard_name)}</b></td><td><code>${esc((u.original_sql || "").replace(/\s+/g, " ").slice(0, 90))}</code></td>
          <td class="num">${fmtValue(u.local_value, m.unit)}</td><td class="num">${u.impact_pct == null ? "—" : fmtPct(u.impact_pct, 2)}</td><td>${statusBadge(u.status)}</td><td>${sevBadge(u.severity)}</td></tr>`).join("") : `<tr><td colspan="6">${empty("Not used by any dashboard yet", "Assign it from a dashboard's detail page.")}</td></tr>`}</tbody></table></div></div>
    </div>
    <div class="stack">
      <div class="card card-pad"><h3>Centralised SQL</h3><pre class="sql canon" style="margin-top:12px">${esc(m.sql)}</pre>
        <div class="small muted" style="margin:14px 0 6px">Normalised expression</div><pre class="sql">${esc(m.normalized)}</pre></div>
      <div class="card card-pad"><h3>Properties</h3><table style="margin-top:8px"><tbody>
        ${[["Model", m.base === "orders" ? "Orders & Revenue" : "User Activity"], ["Value type", titleCase(m.unit)], ["Aggregation", m.aggregation || "—"], ["Filter", m.filter_sql ? `<code>${esc(m.filter_sql)}</code>` : "None"],
          ["Time window", m.time_window_days ? `Last ${m.time_window_days} days` : "All time"], ["Dimensions", esc(m.dimensions || "—")], ["Owner", esc(m.owner || "—")], ["Last updated", fmtDate(m.updated_at)]]
          .map(([a, b]) => `<tr><td class="muted" style="padding:9px 0">${a}</td><td style="padding:9px 0">${b}</td></tr>`).join("")}</tbody></table></div>
      <div class="card card-pad"><h3>Version history</h3><ul class="feed" style="margin-top:8px">${m.versions.map((v) => `<li><span class="ico">v${v.version}</span><div style="min-width:0"><div class="t">${esc(v.change_note || "Updated")}</div>
        <div class="d">${esc(v.changed_by || "")} · ${fmtDate(v.created_at)}</div><code style="display:block;margin-top:5px;word-break:break-word">${esc(v.expression)}</code></div></li>`).join("")}</ul></div>
    </div></div>`;
  $("#del")?.addEventListener("click", async () => {
    const ok = await confirmDialog(`Delete “${m.name}”?`, m.dashboards ? `It is used by ${m.dashboards} dashboard definition(s), which will be removed.` : "This cannot be undone.");
    if (!ok) return;
    try { await api.del(`/api/metrics/${id}?force=true`); toast("Metric deleted", m.name, "ok"); ctx.nav("semantic"); } catch (e) { toast("Could not delete", e.message, "error"); }
  });
}
