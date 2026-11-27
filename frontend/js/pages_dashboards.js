// Dashboard management + dashboard details (values shown next to their definitions).
import { api } from "./api.js";
import { esc, $, $$, icon, fmtValue, fmtPct, can, statusBadge, sevBadge, titleCase, toast, modal, confirmDialog, drawer, empty, tipHtml } from "./ui.js";
import { sparkline } from "./charts.js";

const ringColor = (p) => (p === null ? "var(--border)" : p >= 90 ? "var(--good)" : p >= 60 ? "var(--warn)" : "var(--bad)");

function dashForm(d = {}) {
  return `<div class="field"><label class="f" for="dn">Dashboard name *</label><input id="dn" maxlength="80" value="${esc(d.name || "")}"><div class="err" id="dn-err"></div></div>
    <div class="form-grid"><div class="field"><label class="f" for="dc">Category</label><input id="dc" value="${esc(d.category || "")}" placeholder="Finance, Growth…"></div>
    <div class="field"><label class="f" for="do">Owner</label><input id="do" value="${esc(d.owner || "")}"></div></div>
    <div class="field"><label class="f" for="dd">Description</label><textarea id="dd">${esc(d.description || "")}</textarea></div>`;
}
const readDash = (bg) => ({ name: $("#dn", bg).value.trim(), category: $("#dc", bg).value, owner: $("#do", bg).value, description: $("#dd", bg).value });
function checkDash(bg, b) { if (b.name.length < 2) { $("#dn-err", bg).textContent = "Enter a name (min 2 characters)."; return false; } return true; }

export async function renderList(root, _p, ctx) {
  const { dashboards } = await api.get("/api/dashboards");
  const w = can(ctx.user, "dashboard_write");
  root.innerHTML = `<div class="page-head"><div><h1>Dashboards</h1><p>Business dashboards registered with the semantic layer. Each one is checked for metric definitions that differ from the central logic.</p></div>
    <div class="actions">${w ? `<button class="btn primary" id="add">${icon("plus")} Create dashboard</button>` : ""}</div></div>
    <div class="grid g3">${dashboards.length ? dashboards.map((d) => `<div class="card card-pad click" style="cursor:pointer" data-id="${d.id}">
      <div class="row spread" style="align-items:flex-start"><div style="min-width:0"><span class="tag">${esc(d.category || "General")}</span><h3 style="margin-top:9px;font-size:16px">${esc(d.name)}</h3><p class="muted small" style="margin:5px 0 0">${esc(d.description || "")}</p></div>
        <div class="ring" style="--p:${d.consistency_pct ?? 0};--c-ring:${ringColor(d.consistency_pct)}"><b>${d.consistency_pct === null ? "—" : Math.round(d.consistency_pct) + "%"}</b></div></div>
      <div class="row" style="margin-top:16px;gap:8px">${statusBadge("consistent").replace("Consistent", d.consistent + " consistent")}${d.inconsistent ? `<span class="badge b-bad">${d.inconsistent} inconsistent</span>` : ""}${d.needs_review ? `<span class="badge b-warn">${d.needs_review} review</span>` : ""}</div>
      <div class="row spread" style="margin-top:14px"><span class="muted small">${d.metrics} metrics · ${esc(d.owner || "—")}</span>
        ${w ? `<span><button class="btn sm" data-edit="${d.id}" aria-label="Edit ${esc(d.name)}">${icon("edit")}</button> <button class="btn sm danger" data-del="${d.id}" aria-label="Delete ${esc(d.name)}">${icon("trash")}</button></span>` : ""}</div></div>`).join("")
      : `<div class="card card-pad" style="grid-column:1/-1">${empty("No dashboards yet", "Create the first dashboard to start tracking its metric definitions.")}</div>`}</div>`;
  $("#add")?.addEventListener("click", () => modal({ title: "Create dashboard", body: dashForm(), confirm: "Create",
    onConfirm: async (bg) => { const b = readDash(bg); if (!checkDash(bg, b)) return false; const r = await api.post("/api/dashboards", b); toast("Dashboard created", b.name, "ok"); ctx.nav(`dashboards/${r.id}`); } }));
  root.addEventListener("click", async (e) => {
    const ed = e.target.closest("[data-edit]"), del = e.target.closest("[data-del]");
    if (ed) { e.stopPropagation(); const d = dashboards.find((x) => x.id === +ed.dataset.edit);
      return modal({ title: "Edit dashboard", body: dashForm(d), confirm: "Save", onConfirm: async (bg) => { const b = readDash(bg); if (!checkDash(bg, b)) return false; await api.put(`/api/dashboards/${d.id}`, b); toast("Dashboard updated", b.name, "ok"); ctx.reload(); } }); }
    if (del) { e.stopPropagation(); const d = dashboards.find((x) => x.id === +del.dataset.del);
      if (await confirmDialog(`Delete “${d.name}”?`, `Its ${d.metrics} metric assignment(s) will be removed. The metrics themselves stay in the semantic layer.`)) {
        try { await api.del(`/api/dashboards/${d.id}`); toast("Dashboard deleted", d.name, "ok"); ctx.reload(); } catch (x) { toast("Could not delete", x.message, "error"); } } return; }
    const c = e.target.closest(".card[data-id]"); if (c) ctx.nav(`dashboards/${c.dataset.id}`);
  });
}

export async function renderDetail(root, params, ctx) {
  const id = +params[0];
  const d = await api.get(`/api/dashboards/${id}`);
  const w = can(ctx.user, "dashboard_write");
  ctx.title(d.name);
  const tile = (it) => `<div class="card card-pad click" style="cursor:pointer" data-dm="${it.id}">
      <div class="row spread"><b>${esc(it.metric_name)}</b>${statusBadge(it.status)}</div>
      <div class="row spread" style="align-items:flex-end;margin-top:10px"><div style="font-size:28px;font-weight:700;letter-spacing:-.02em" data-tip="${tipHtml(it.metric_name, fmtValue(it.value, it.unit, true))}">${fmtValue(it.value, it.unit)}</div>${sparkline(it.trend, it.status === "consistent" ? "var(--good)" : it.status === "inconsistent" ? "var(--bad)" : "var(--warn)", 110, 36)}</div>
      ${it.status !== "consistent" && it.canonical_value != null ? `<div class="small" style="margin-top:6px;color:var(--bad)">Semantic layer says <b>${fmtValue(it.canonical_value, it.unit)}</b></div>` : `<div class="small muted" style="margin-top:6px">Matches the semantic layer</div>`}
      <div style="margin-top:12px;border-top:1px solid var(--border);padding-top:10px"><div class="muted small">Definition shown on this dashboard</div>
        <code style="display:block;margin-top:4px;word-break:break-word">${esc(it.local_expression)}${it.local_filter ? ` WHERE ${esc(it.local_filter)}` : ""}${it.local_window ? ` · last ${it.local_window}d` : ""}</code></div></div>`;
  root.innerHTML = `<div class="page-head"><div><h1>${esc(d.name)}</h1><p>${esc(d.description || "")}</p></div>
    <div class="actions">${w ? `<button class="btn primary" id="assign">${icon("plus")} Add metric</button><button class="btn" id="edit">${icon("edit")} Edit</button>` : ""}</div></div>
    <div class="row" style="margin-bottom:18px;gap:10px"><span class="tag">${esc(d.category || "General")}</span><span class="muted small">Owner: ${esc(d.owner || "—")}</span>
      <span class="badge b-good">${d.consistent} consistent</span>${d.inconsistent ? `<span class="badge b-bad">${d.inconsistent} inconsistent</span>` : ""}${d.needs_review ? `<span class="badge b-warn">${d.needs_review} needs review</span>` : ""}</div>
    ${d.items.length ? `<div class="grid g3">${d.items.map(tile).join("")}</div>` : `<div class="card card-pad">${empty("No metrics assigned", "Add metrics from the semantic layer to see their values and definitions here.", w ? `<button class="btn primary" id="assign2">${icon("plus")} Add metric</button>` : "")}</div>`}`;

  const openMetric = (dm) => {
    const it = d.items.find((x) => x.id === dm);
    const diffs = it.differences.map((x) => `<div class="diff-item ${x.severity}"><div class="row spread"><b>${esc(x.label)}</b>${sevBadge(x.severity)}</div><span class="small">${esc(x.detail)}</span></div>`).join("");
    const dr = drawer(`<div class="row spread"><div><div class="crumb">Metric on ${esc(d.name)}</div><h2 style="font-size:22px">${esc(it.metric_name)}</h2></div><button class="btn sm" data-close>${icon("x")}</button></div>
      <div class="row" style="margin:12px 0 18px">${statusBadge(it.status)}${sevBadge(it.severity)}<span class="tag">Central definition v${it.version}</span></div>
      <div class="grid g2" style="margin-bottom:16px"><div class="card card-pad"><div class="muted small">Value on this dashboard</div><div style="font-size:26px;font-weight:700">${fmtValue(it.value, it.unit, true)}</div></div>
        <div class="card card-pad"><div class="muted small">Value by semantic layer</div><div style="font-size:26px;font-weight:700;color:var(--good)">${fmtValue(it.canonical_value, it.unit, true)}</div></div></div>
      <p class="muted" style="margin:0 0 14px">${esc(it.definition || "")}</p>
      <div class="small muted" style="margin-bottom:6px">Dashboard definition</div><pre class="sql ${it.status === "inconsistent" ? "bad" : ""}">${esc(it.original_sql || it.local_expression)}</pre>
      <div class="small muted" style="margin:14px 0 6px">Centralised definition</div><pre class="sql canon">${esc(it.canonical_sql || it.canonical_expression)}</pre>
      ${diffs ? `<h3 style="margin:20px 0 10px">What differs</h3>${diffs}` : `<div class="badge b-good" style="margin-top:16px">Definitions are equivalent</div>`}
      ${it.recommendation && it.status !== "consistent" ? `<div class="card card-pad" style="margin-top:14px;background:var(--accent-soft)"><b>Recommendation</b><p style="margin:6px 0 0" class="small">${esc(it.recommendation)}</p></div>` : ""}
      ${w ? `<div class="row" style="margin-top:20px">${it.status !== "consistent" ? `<button class="btn primary" id="apply">${icon("check")} Apply centralised definition</button>` : ""}<button class="btn" id="custom">${icon("edit")} Edit local definition</button><button class="btn danger" id="remove">${icon("trash")} Remove</button></div>` : ""}`);
    const el = dr.el;
    $("#apply", el)?.addEventListener("click", async () => { try { await api.put(`/api/dashboard-metrics/${dm}`, { use_central: true }); toast("Definition aligned", `${it.metric_name} now uses the semantic layer.`, "ok"); dr.close(); ctx.reload(); } catch (e) { toast("Failed", e.message, "error"); } });
    $("#remove", el)?.addEventListener("click", async () => { if (await confirmDialog("Remove metric?", `Remove ${esc(it.metric_name)} from ${esc(d.name)}?`, "Remove")) { await api.del(`/api/dashboard-metrics/${dm}`); toast("Metric removed", it.metric_name, "ok"); dr.close(); ctx.reload(); } });
    $("#custom", el)?.addEventListener("click", () => modal({ title: `Local definition — ${it.metric_name}`, wide: true, confirm: "Save definition",
      body: `<div class="field"><label class="f" for="le">SQL expression</label><textarea class="code" id="le">${esc(it.local_expression)}</textarea></div><div class="form-grid"><div class="field"><label class="f" for="lf">Filter</label><input class="code" id="lf" value="${esc(it.local_filter || "")}"></div>
        <div class="field"><label class="f" for="lw">Time window (days)</label><input id="lw" type="number" min="1" value="${it.local_window || ""}"></div></div><div class="err" id="lerr"></div>
        <p class="muted small">Saving re-checks this definition against the semantic layer.</p>`,
      onConfirm: async (bg) => { try { await api.put(`/api/dashboard-metrics/${dm}`, { expression: $("#le", bg).value, filter_sql: $("#lf", bg).value, time_window_days: $("#lw", bg).value || null }); toast("Definition saved", "Checks re-run.", "ok"); dr.close(); ctx.reload(); } catch (e) { $("#lerr", bg).textContent = e.message; return false; } } }));
  };
  root.addEventListener("click", (e) => { const t = e.target.closest("[data-dm]"); if (t) openMetric(+t.dataset.dm); });

  const assign = async () => {
    const { metrics } = await api.get("/api/metrics");
    const free = metrics.filter((m) => !d.items.some((i) => i.metric_id === m.id));
    if (!free.length) return toast("Nothing to add", "Every metric is already on this dashboard.");
    modal({ title: `Add a metric to ${d.name}`, confirm: "Add metric", wide: true,
      body: `<div class="field"><label class="f" for="am">Metric</label><select id="am">${free.map((m) => `<option value="${m.id}">${esc(m.name)}</option>`).join("")}</select></div>
        <div class="field"><label class="f"><input type="radio" name="uc" value="1" checked style="width:auto;margin-right:8px">Use the centralised definition (recommended)</label>
        <label class="f"><input type="radio" name="uc" value="0" style="width:auto;margin-right:8px">Use a custom dashboard definition</label></div>
        <div id="cust" style="display:none"><div class="field"><label class="f" for="ce">SQL expression</label><textarea class="code" id="ce"></textarea></div><div class="form-grid"><div class="field"><label class="f" for="cf">Filter</label><input class="code" id="cf"></div><div class="field"><label class="f" for="cw">Window (days)</label><input id="cw" type="number" min="1"></div></div></div><div class="err" id="aerr"></div>`,
      onConfirm: async (bg) => { const central = $('input[name="uc"]:checked', bg).value === "1";
        try { await api.post(`/api/dashboards/${id}/metrics`, { metric_id: +$("#am", bg).value, use_central: central, expression: $("#ce", bg).value, filter_sql: $("#cf", bg).value, time_window_days: $("#cw", bg).value || null }); toast("Metric added", "Divergence detection re-run.", "ok"); ctx.reload(); }
        catch (e) { $("#aerr", bg).textContent = e.message; return false; } } });
    setTimeout(() => $$('input[name="uc"]').forEach((r) => r.addEventListener("change", () => { $("#cust").style.display = $('input[name="uc"]:checked').value === "0" ? "block" : "none"; })), 0);
  };
  $("#assign")?.addEventListener("click", assign); $("#assign2")?.addEventListener("click", assign);
  $("#edit")?.addEventListener("click", () => modal({ title: "Edit dashboard", body: dashForm(d), confirm: "Save",
    onConfirm: async (bg) => { const b = readDash(bg); if (!checkDash(bg, b)) return false; await api.put(`/api/dashboards/${id}`, b); toast("Dashboard updated", b.name, "ok"); ctx.reload(); } }));
}
