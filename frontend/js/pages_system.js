// Reports & export, notifications, activity logs, settings.
import { api } from "./api.js";
import { esc, $, $$, icon, fmtDate, ago, can, titleCase, roleBadge, toast, empty, debounce, sevBadge } from "./ui.js";

const REPORT_ICON = { consistency: "check", divergence: "alert", quality: "shield", reconciliation: "scale", lineage: "network", dashboard_performance: "grid" };
const cell = (v) => v === null || v === undefined || v === "" ? '<span class="muted">—</span>' : typeof v === "number" ? v.toLocaleString("en-US", { maximumFractionDigits: 3 }) : esc(v);
const statusCell = (v) => { const s = String(v).toLowerCase(); const c = ["consistent", "pass"].includes(s) ? "b-good" : ["inconsistent", "fail", "high"].includes(s) ? "b-bad" : ["needs review", "medium"].includes(s) ? "b-warn" : null; return c ? `<span class="badge ${c}">${esc(v)}</span>` : cell(v); };

export async function renderReports(root, _p, ctx) {
  const { reports } = await api.get("/api/reports");
  const canExport = can(ctx.user, "export");
  let current = reports[0].name;
  root.innerHTML = `<div class="page-head"><div><h1>Reports &amp; Analytics</h1><p>Generated live from the database. Export any report as CSV or a formatted PDF.</p></div></div>
    <div class="grid" style="grid-template-columns:260px minmax(0,1fr);align-items:start" id="rg"><div class="card card-pad" style="padding:10px"><div class="nav" style="--nav-text:var(--text-2)" id="rl">${reports.map((r) => `<a href="javascript:void 0" data-r="${r.name}" style="color:var(--text-2)">${icon(REPORT_ICON[r.name])}<span>${esc(r.title)}</span></a>`).join("")}</div></div><div id="rv"></div></div>`;
  const style = document.createElement("style"); style.textContent = `#rl a.active{background:var(--accent-soft)!important;color:var(--accent-text)!important}#rl a:hover{background:var(--surface-2)!important;color:var(--text)!important}#rl a.active::before{display:none}@media(max-width:920px){#rg{grid-template-columns:1fr!important}}`; root.appendChild(style);
  const load = async (name) => {
    current = name; $$("#rl a").forEach((a) => a.classList.toggle("active", a.dataset.r === name)); $("#rv").innerHTML = `<div class="spinner"></div>`;
    const r = await api.get(`/api/reports/${name}`);
    $("#rv").innerHTML = `<div class="card"><div class="card-head"><div><h3>${esc(r.title)}</h3><div class="sub">Generated ${fmtDate(r.generated_at)}</div></div>
      <div class="row">${canExport ? `<button class="btn" data-f="csv">${icon("download")} CSV</button><button class="btn primary" data-f="pdf">${icon("download")} PDF</button>` : `<span class="muted small">Export requires Analyst role or above</span>`}</div></div>
      <div class="card-body"><div class="row" style="gap:12px;margin-bottom:16px">${Object.entries(r.summary).map(([k, v]) => `<div class="card card-pad" style="min-width:150px;background:var(--surface-2);box-shadow:none"><div class="muted small">${esc(k)}</div><div style="font-size:22px;font-weight:700">${cell(v)}</div></div>`).join("")}</div></div>
      <div class="table-wrap"><table><thead><tr>${r.columns.map((c) => `<th>${esc(c)}</th>`).join("")}</tr></thead><tbody>${r.rows.length ? r.rows.map((row) => `<tr>${row.map((v, i) => `<td class="${typeof v === "number" ? "num" : ""}">${/^(status|severity|reconciliation)/i.test(r.columns[i]) && typeof v === "string" ? statusCell(v) : cell(v)}</td>`).join("")}</tr>`).join("") : `<tr><td colspan="${r.columns.length}">${empty("Nothing to report", "")}</td></tr>`}</tbody></table></div></div>`;
    $$("[data-f]", $("#rv")).forEach((b) => (b.onclick = async () => {
      b.disabled = true;
      try { await api.download(`/api/reports/${name}?format=${b.dataset.f}`, `metriclens_${name}.${b.dataset.f}`); toast("Report exported", `${r.title} (${b.dataset.f.toUpperCase()})`, "ok"); }
      catch (e) { toast("Export failed", e.message, "error"); } finally { b.disabled = false; }
    }));
  };
  $("#rl").onclick = (e) => { const a = e.target.closest("[data-r]"); if (a) load(a.dataset.r); };
  load(current);
}

export async function renderNotifications(root, _p, ctx) {
  let data = await api.get("/api/notifications"), filter = "all";
  const KIND = { critical: ["bad", "alert"], warning: ["warn", "alertc"], success: ["good", "check"], info: ["", "info"] };
  const draw = () => {
    const list = data.notifications.filter((n) => filter === "all" || !n.is_read);
    $("#nl").innerHTML = list.length ? `<ul class="feed">${list.map((n) => { const [c, ic] = KIND[n.severity] || KIND.info;
      return `<li data-id="${n.id}" style="cursor:pointer;${n.is_read ? "opacity:.65" : ""}"><span class="ico ${c}">${icon(ic)}</span><div style="min-width:0;flex:1"><div class="t">${esc(n.title)} ${n.is_read ? "" : '<span class="badge b-info" style="margin-left:6px">New</span>'}</div><div class="d">${esc(n.message || "")}</div></div><div class="d" style="white-space:nowrap">${ago(n.created_at)}</div></li>`; }).join("")}</ul>` : empty("You're all caught up", "No notifications to show.");
    $("#cnt").textContent = `${data.unread} unread`;
  };
  root.innerHTML = `<div class="page-head"><div><h1>Notifications</h1><p>Metric changes, data uploads and data-quality alerts.</p></div>
    <div class="actions"><div class="seg"><button data-f="all" class="on">All</button><button data-f="unread">Unread</button></div><button class="btn" id="all">${icon("check")} Mark all read</button></div></div>
    <div class="card"><div class="card-head"><h3>Inbox</h3><span class="muted small" id="cnt"></span></div><div class="card-body" id="nl"></div></div>`;
  draw();
  $$(".seg button").forEach((b) => (b.onclick = () => { filter = b.dataset.f; $$(".seg button").forEach((x) => x.classList.toggle("on", x === b)); draw(); }));
  $("#all").onclick = async () => { await api.post("/api/notifications/read", {}); data.notifications.forEach((n) => (n.is_read = 1)); data.unread = 0; draw(); ctx.refreshBadge(); };
  $("#nl").onclick = async (e) => { const li = e.target.closest("li[data-id]"); if (!li) return; const n = data.notifications.find((x) => x.id === +li.dataset.id); if (n && !n.is_read) { await api.post("/api/notifications/read", { ids: [n.id] }); n.is_read = 1; data.unread--; draw(); ctx.refreshBadge(); } };
}

export async function renderActivity(root) {
  root.innerHTML = `<div class="page-head"><div><h1>Activity Logs</h1><p>An audit trail of who changed what, and when.</p></div></div>
    <div class="card"><div class="card-body" style="padding-bottom:6px"><div class="search" style="max-width:360px">${icon("search")}<input id="q" placeholder="Search user, action, entity…" aria-label="Search logs"></div></div>
    <div class="table-wrap"><table><thead><tr><th>Time</th><th>User</th><th>Action</th><th>Entity</th><th>Detail</th></tr></thead><tbody id="tb"></tbody></table></div></div>`;
  const load = async (q = "") => {
    const { logs } = await api.get(`/api/activity?limit=300&q=${encodeURIComponent(q)}`);
    $("#tb").innerHTML = logs.length ? logs.map((l) => `<tr><td class="small" style="white-space:nowrap">${fmtDate(l.created_at)}</td><td>${esc(l.user_name)}</td><td><span class="tag">${esc(l.action)}</span></td><td>${esc(l.entity || "—")}</td><td class="small muted" style="max-width:480px;word-break:break-word">${esc(l.detail || "")}</td></tr>`).join("") : `<tr><td colspan="5">${empty("No activity found", "")}</td></tr>`;
  };
  await load(); $("#q").oninput = debounce((e) => load(e.target.value.trim()), 250);
}

export async function renderSettings(root, _p, ctx) {
  const s = await api.get("/api/settings");
  const canRules = can(ctx.user, "rules"), canUsers = can(ctx.user, "users");
  const users = canUsers ? await api.get("/api/users") : null;
  let tab = "rules";
  const dis = canRules ? "" : "disabled";
  const draw = () => {
    $$(".tabs button").forEach((b) => b.classList.toggle("on", b.dataset.t === tab));
    const v = $("#tabv");
    if (tab === "appearance") {
      const dark = document.documentElement.dataset.theme === "dark";
      v.innerHTML = `<div class="card card-pad"><h3>Appearance</h3><p class="muted">Choose the interface theme. Your choice is remembered in this browser.</p><div class="seg" style="margin-top:8px"><button data-th="light" class="${dark ? "" : "on"}">${icon("sun")} Light</button><button data-th="dark" class="${dark ? "on" : ""}">${icon("moon")} Dark</button></div></div>`;
      $$("[data-th]", v).forEach((b) => (b.onclick = () => { document.documentElement.setAttribute("data-theme", b.dataset.th); try { localStorage.setItem("metriclens.theme", b.dataset.th); } catch { /* ignore */ } location.reload(); }));
    } else if (tab === "rules") {
      v.innerHTML = `<div class="grid g-main"><div class="card"><div class="card-head"><div><h3>Business rules for divergence</h3><div class="sub">How each kind of difference is classified. Saving re-runs detection.</div></div></div>
        <div class="table-wrap"><table><thead><tr><th>Difference type</th><th>Severity</th><th>Verdict</th></tr></thead><tbody>${s.rules.map((r) => `<tr><td><b>${esc(r.label)}</b><div class="muted small">${esc(r.description || "")}</div></td>
          <td><select data-sev="${r.id}" ${dis}>${["low", "medium", "high"].map((x) => `<option ${r.severity === x ? "selected" : ""}>${x}</option>`).join("")}</select></td>
          <td><select data-ver="${r.id}" ${dis}><option value="inconsistent" ${r.verdict === "inconsistent" ? "selected" : ""}>Inconsistent</option><option value="review" ${r.verdict === "review" ? "selected" : ""}>Needs review</option></select></td></tr>`).join("")}</tbody></table></div></div>
        <div class="card card-pad"><h3>Thresholds</h3><div class="field" style="margin-top:14px"><label class="f" for="t1">Reconciliation tolerance (%)</label><input id="t1" type="number" step="0.1" min="0" max="50" value="${s.settings.recon_tolerance_pct}" ${dis}><div class="hint">Max |difference| for a pass.</div></div>
          <div class="field"><label class="f" for="t2">High-impact threshold (%)</label><input id="t2" type="number" step="0.5" min="0.1" max="100" value="${s.settings.impact_high_pct}" ${dis}><div class="hint">Value gap that escalates severity to high.</div></div>
          <div class="field"><label class="f" for="t3">Medium-impact threshold (%)</label><input id="t3" type="number" step="0.5" min="0.01" max="100" value="${s.settings.impact_medium_pct}" ${dis}></div>
          <div class="field"><label class="f" for="t4">Data-quality alert score</label><input id="t4" type="number" min="0" max="100" value="${s.settings.quality_alert_score}" ${dis}></div>
          <div class="err" id="se" style="color:var(--bad);margin-bottom:8px"></div>${canRules ? `<button class="btn primary" id="saveS">${icon("check")} Save settings</button>` : `<span class="muted small">Requires Data Engineer or Admin.</span>`}</div></div>`;
      $("#saveS")?.addEventListener("click", async (e) => {
        e.currentTarget.disabled = true;
        try { await api.put("/api/settings", { settings: { recon_tolerance_pct: $("#t1").value, impact_high_pct: $("#t2").value, impact_medium_pct: $("#t3").value, quality_alert_score: $("#t4").value },
          rules: s.rules.map((r) => ({ id: r.id, severity: $(`[data-sev="${r.id}"]`).value, verdict: $(`[data-ver="${r.id}"]`).value })) });
          toast("Settings saved", "Divergence detection re-run with the new rules.", "ok"); ctx.reload(); } catch (x) { $("#se").textContent = x.message; e.target.disabled = false; }
      });
    } else if (tab === "users") {
      v.innerHTML = `<div class="card"><div class="card-head"><div><h3>Users &amp; roles</h3><div class="sub">Admin, Data Engineer, Analyst, Viewer</div></div></div><div class="table-wrap"><table><thead><tr><th>User</th><th>Role</th><th>Status</th><th>Last sign-in</th></tr></thead><tbody>
        ${users.users.map((u) => `<tr><td><b>${esc(u.name)}</b><div class="muted small">${esc(u.email)}</div></td><td><select data-role="${u.id}" ${u.id === ctx.user.id ? "disabled" : ""}>${users.roles.map((r) => `<option value="${r}" ${u.role === r ? "selected" : ""}>${titleCase(r)}</option>`).join("")}</select></td>
          <td><button class="btn sm" data-act="${u.id}" data-on="${u.is_active}" ${u.id === ctx.user.id ? "disabled" : ""}>${u.is_active ? "Active" : "Disabled"}</button></td><td class="small">${fmtDate(u.last_login)}</td></tr>`).join("")}</tbody></table></div></div>`;
      v.onchange = async (e) => { const r = e.target.dataset.role; if (r) { try { await api.put(`/api/users/${r}`, { role: e.target.value }); toast("Role updated", "", "ok"); } catch (x) { toast("Failed", x.message, "error"); } } };
      v.onclick = async (e) => { const b = e.target.closest("[data-act]"); if (b) { try { await api.put(`/api/users/${b.dataset.act}`, { is_active: b.dataset.on !== "1" }); toast("User updated", "", "ok"); ctx.reload(); } catch (x) { toast("Failed", x.message, "error"); } } };
    } else {
      v.innerHTML = `<div class="card card-pad"><h3>Platform</h3><p class="muted">MetricLens API: <code>/api/health</code>. Your role: ${roleBadge(ctx.user.role)}.</p><div class="row" style="margin-top:10px"><a class="btn" href="/api/health" target="_blank" rel="noopener">${icon("activity")} Open health endpoint</a></div></div>`;
    }
  };
  root.innerHTML = `<div class="page-head"><div><h1>Settings</h1><p>Detection rules, thresholds, appearance and user access.</p></div></div>
    <div class="tabs"><button data-t="rules">Detection rules</button><button data-t="appearance">Appearance</button>${canUsers ? '<button data-t="users">Users &amp; roles</button>' : ""}<button data-t="platform">Platform</button></div><div id="tabv"></div>`;
  $(".tabs").onclick = (e) => { const b = e.target.closest("[data-t]"); if (b) { tab = b.dataset.t; draw(); } };
  draw();
}

// Documentation pages: diagrams are SVG files in /docs, inlined so they follow the light/dark theme.
const DOCS = {
  architecture: ["System Architecture", "How MetricLens is layered: browser app, REST API, semantic engine and database.", "Figure 1. Business Intelligence Semantic Layer System Architecture"],
  "data-flow": ["Data Flow Diagram", "How data moves from uploaded CSV files to verified dashboards and reports.", "Figure 2. Data Flow Diagram of the Proposed System"],
  "er-diagram": ["Database ER Diagram", "Tables, keys and relationships behind the semantic layer.", "Figure 3. Database Entity Relationship Diagram"],
  workflow: ["Metric Definition Workflow", "From defining a metric once to keeping every dashboard consistent with it.", "Figure 4. Semantic Layer and Metric Definition Workflow"],
};
export async function renderDoc(root) {
  const key = location.pathname.split("/").pop();
  const [title, desc, caption] = DOCS[key];
  const res = await fetch(`/docs/${key}.svg`);
  if (!res.ok) throw new Error("Diagram could not be loaded.");
  const svg = await res.text();
  const others = Object.entries(DOCS).filter(([k]) => k !== key);
  root.innerHTML = `<div class="page-head"><div><h1>${esc(title)}</h1><p>${esc(desc)}</p></div>
    <div class="actions"><a class="btn" href="/docs/${key}.svg" download="metriclens-${key}.svg">${icon("download")} Download SVG</a></div></div>
    <figure class="card" style="padding:20px;margin:0" role="img" aria-label="${esc(caption)}">${svg}<figcaption class="muted small" style="text-align:center;margin-top:12px">${esc(caption)}</figcaption></figure>
    <div class="row" style="margin-top:18px">${others.map(([k, v]) => `<a class="btn" href="/docs/${k}">${esc(v[0])}</a>`).join("")}</div>`;
}
