// Data ingestion (validate → preview → import), data quality, lineage graph.
import { api, ApiError } from "./api.js";
import { esc, $, $$, icon, fmtValue, fmtPct, fmtDate, ago, can, statusBadge, sevBadge, titleCase, toast, modal, confirmDialog, drawer, empty } from "./ui.js";

const DS_NAMES = { sales: "Sales", orders: "Orders", customers: "Customers", refunds: "Refunds", user_activity: "User Activity", products: "Products" };
const scoreColor = (s) => (s === null || s === undefined ? "var(--border)" : s >= 95 ? "var(--good)" : s >= 85 ? "var(--warn)" : "var(--bad)");
const ring = (s, size = 92) => `<div class="ring" style="--p:${s ?? 0};--c-ring:${scoreColor(s)};width:${size}px;height:${size}px"><b>${s == null ? "—" : Math.round(s)}</b></div>`;

function reportHtml(r, { imported = false } = {}) {
  const reasons = Object.entries(r.rejected_reasons || {});
  return `<div class="grid g4" style="margin-bottom:16px">
      <div class="card card-pad"><div class="muted small">Rows in file</div><div style="font-size:24px;font-weight:700">${r.rows_total.toLocaleString()}</div></div>
      <div class="card card-pad"><div class="muted small">${imported ? "Rows loaded" : "Valid rows"}</div><div style="font-size:24px;font-weight:700;color:var(--good)">${(imported ? r.rows_loaded : r.rows_valid).toLocaleString()}</div></div>
      <div class="card card-pad"><div class="muted small">Rejected</div><div style="font-size:24px;font-weight:700;color:${r.rows_rejected ? "var(--bad)" : "inherit"}">${r.rows_rejected.toLocaleString()}</div></div>
      <div class="card card-pad row spread"><div><div class="muted small">Quality score</div><div class="small muted">${r.duplicates_removed + (r.key_duplicates_skipped || 0)} duplicates</div></div>${ring(r.quality_score, 64)}</div></div>
    ${r.warnings?.length ? `<div class="stack" style="gap:8px;margin-bottom:16px">${r.warnings.map((w) => `<div class="diff-item low"><span class="small">${esc(w)}</span></div>`).join("")}</div>` : ""}
    <div class="grid g2"><div class="card"><div class="card-head"><h3>Schema validation</h3></div><div class="table-wrap"><table class="preview-t"><thead><tr><th>Column</th><th>Expected</th><th class="num">Missing</th><th>Status</th></tr></thead><tbody>
      ${r.schema.map((c) => `<tr><td><code>${esc(c.column)}</code></td><td>${esc(c.expected)}</td><td class="num">${c.missing || 0}</td><td>${c.missing ? '<span class="badge b-warn">Has gaps</span>' : '<span class="badge b-good">OK</span>'}</td></tr>`).join("")}</tbody></table></div></div>
      <div class="card"><div class="card-head"><h3>Rejected rows</h3></div><div class="card-body">${reasons.length ? reasons.map(([k, v]) => `<div class="row spread" style="padding:6px 0;border-bottom:1px solid var(--border)"><span class="small">${esc(k)}</span><b>${v}</b></div>`).join("") : '<span class="muted small">No rows were rejected.</span>'}
        ${r.extra_columns_ignored?.length ? `<p class="muted small" style="margin-top:12px">Ignored extra columns: ${esc(r.extra_columns_ignored.join(", "))}</p>` : ""}</div></div></div>
    ${r.preview ? `<div class="card" style="margin-top:18px"><div class="card-head"><h3>Data preview</h3><span class="muted small">first 10 valid rows</span></div><div class="table-wrap"><table class="preview-t"><thead><tr>${r.schema.map((c) => `<th>${esc(c.column)}</th>`).join("")}</tr></thead><tbody>
      ${r.preview.map((row) => `<tr>${r.schema.map((c) => `<td>${row[c.column] == null ? '<span class="muted">null</span>' : esc(row[c.column])}</td>`).join("")}</tr>`).join("")}</tbody></table></div></div>` : ""}`;
}

const histRows = (history) => { const d = { history }; return d.history.length ? d.history.map((h) => `<tr class="click" data-h="${h.id}"><td class="small">${fmtDate(h.created_at)}</td><td><b>${DS_NAMES[h.dataset] || h.dataset}</b></td><td>${esc(h.filename)}</td><td><span class="tag">${h.mode}</span></td><td class="num">${h.rows_total.toLocaleString()}</td><td class="num">${h.rows_loaded.toLocaleString()}</td>
        <td class="num" style="color:${h.rows_rejected ? "var(--bad)" : "inherit"}">${h.rows_rejected}</td><td class="num">${h.duplicates_removed}</td><td class="num"><b style="color:${scoreColor(h.quality_score)}">${h.quality_score}</b></td><td class="small">${esc(h.uploaded_by)}</td></tr>`).join("")
        : `<tr><td colspan="10">${empty("No imports yet", "Upload at least 3 CSV files to get started.")}</td></tr>`; };
const sourceTile = (s, required) => `<div class="card card-pad" data-ds="${s.dataset}"><div class="row spread"><b>${esc(s.name)}</b>${s.row_count ? '<span class="badge b-good">Loaded</span>' : '<span class="badge b-neutral">Empty</span>'}</div>
  <div class="muted small" style="margin:4px 0 8px">${esc(s.purpose)}</div><div style="font-size:22px;font-weight:700">${s.row_count.toLocaleString()} <span class="muted small" style="font-weight:500">rows</span></div>
  <div class="small muted" style="margin:6px 0">${s.last_file ? `${esc(s.last_file)} · ${ago(s.last_loaded_at)}` : "No file loaded"}</div><div>${required[s.dataset].map((c) => `<span class="tag" style="margin:0 4px 4px 0">${c}</span>`).join("")}</div></div>`;

export async function renderIngestion(root, _p, ctx) {
  const d = await api.get("/api/data/sources");
  const w = can(ctx.user, "ingest");
  const loadedCount = d.sources.filter((x) => x.row_count > 0).length;
  let files = [];
  root.innerHTML = `<div class="page-head"><div><h1>Data Ingestion</h1><p>Upload the six business datasets as CSV. Files are validated, cleaned and previewed before import. Every dashboard and metric refreshes automatically once data is loaded.</p></div>
    ${w && loadedCount ? `<div class="actions"><button class="btn danger" id="clear">${icon("trash")} Clear all data</button></div>` : ""}</div>
    ${loadedCount ? "" : `<div class="hero" id="nodata" style="margin-bottom:18px"><div><h3>No data loaded yet</h3><p>Every dashboard, metric and report is empty until you load data. Select at least 3 of the six CSV files together in the upload box below — all six gives every metric and graph.</p></div>
      <div class="chg"><div><small>Datasets loaded</small><b>0 / 6</b></div></div></div>`}
    <div class="grid g3" style="margin-bottom:18px">${d.sources.map((src) => sourceTile(src, d.required)).join("")}</div>
    ${w ? `<div class="card card-pad" id="up"><h3>Upload datasets</h3><div class="sub">Select at least 3 CSV files at once (hold Ctrl to pick several, or drag them in). They are validated together, imported in the right order, and checked against the semantic layer.</div>
      <div class="steps" style="margin-top:14px"><div class="step on" id="s1"><i>1</i>Choose 3+ files</div><div class="step" id="s2"><i>2</i>Validate &amp; preview</div><div class="step" id="s3"><i>3</i>Import &amp; verify</div></div>
      <div class="grid g-main" style="align-items:start"><div><div class="dropzone" id="dz" tabindex="0" role="button" aria-label="Choose CSV files">${icon("upload")}<b id="dzt">Drop 3 or more CSV files here, or click to browse</b><span class="small">.csv · max 150 MB per upload · e.g. all six files in big_datasets/pack1_2025</span><input type="file" id="fi" accept=".csv,text/csv,.txt" multiple class="sr"></div>
        <div id="flist" style="margin-top:12px"></div></div>
      <div><div class="field"><label class="f" for="msel">Import mode</label><select id="msel"><option value="replace">Replace existing data</option><option value="append">Append (skip rows already loaded)</option></select>
        <div class="hint">Use Replace for the first load, Append to add a later period (e.g. pack2_2026).</div></div>
        <button class="btn primary" id="validate" disabled>${icon("check")} Validate files</button></div></div><div id="result" style="margin-top:20px"></div></div>`
      : `<div class="card card-pad"><div class="row">${icon("lock")}<span class="muted">Your role (${esc(titleCase(ctx.user.role))}) can view ingestion history but cannot upload data.</span></div></div>`}
    <div class="card" style="margin-top:18px"><div class="card-head"><div><h3>Import history</h3><div class="sub">Every upload is logged with its quality report</div></div></div>
      <div class="table-wrap"><table><thead><tr><th>Time</th><th>Dataset</th><th>File</th><th>Mode</th><th class="num">Rows</th><th class="num">Loaded</th><th class="num">Rejected</th><th class="num">Dupes</th><th class="num">Quality</th><th>By</th></tr></thead><tbody id="hist">
      ${histRows(d.history)}</tbody></table></div></div>`;

  root.addEventListener("click", async (e) => {
    const h = e.target.closest("[data-h]");
    if (h) { const r = await api.get(`/api/data/history/${h.dataset.h}`); drawer(`<div class="row spread"><div><div class="crumb">${fmtDate(r.created_at)} · ${esc(r.uploaded_by)}</div><h2 style="font-size:21px">${esc(r.filename)}</h2></div><button class="btn sm" data-close>${icon("x")}</button></div><div style="margin-top:18px">${reportHtml(r.report, { imported: true })}</div>`); }
  });
  if (!w) return;
  const setStep = (n) => [1, 2, 3].forEach((i) => $("#s" + i).classList.toggle("on", i <= n));
  const kb = (n) => (n > 1048576 ? (n / 1048576).toFixed(1) + " MB" : (n / 1024).toFixed(0) + " KB");
  const drawFiles = () => {
    $("#flist").innerHTML = files.length ? `<div class="stack" style="gap:6px">${files.map((f, i) => `<div class="row spread" style="padding:7px 12px;border:1px solid var(--border);border-radius:9px">
      <span class="small"><b>${esc(f.name)}</b> <span class="muted">${kb(f.size)}</span></span><button class="btn sm" data-rm="${i}" aria-label="Remove ${esc(f.name)}">${icon("x")}</button></div>`).join("")}</div>
      <div class="small ${files.length < 3 ? "" : "muted"}" style="margin-top:8px;color:${files.length < 3 ? "var(--bad)" : ""}">${files.length} file(s) selected${files.length < 3 ? ` — add ${3 - files.length} more (minimum 3)` : ""}</div>` : "";
    $("#dzt").textContent = files.length ? "Add more files" : "Drop 3 or more CSV files here, or click to browse";
    $("#validate").disabled = files.length < 3;
  };
  const addFiles = (list) => {
    for (const f of list) { if (!files.some((x) => x.name === f.name && x.size === f.size)) files.push(f); }
    $("#result").innerHTML = ""; setStep(1); drawFiles();
  };
  const dz = $("#dz"), fi = $("#fi");
  dz.onclick = () => fi.click(); dz.onkeydown = (e) => { if (e.key === "Enter" || e.key === " ") fi.click(); };
  fi.onchange = () => { addFiles([...fi.files]); fi.value = ""; };
  ["dragover", "dragenter"].forEach((ev) => dz.addEventListener(ev, (e) => { e.preventDefault(); dz.classList.add("over"); }));
  ["dragleave", "drop"].forEach((ev) => dz.addEventListener(ev, (e) => { e.preventDefault(); dz.classList.remove("over"); }));
  dz.addEventListener("drop", (e) => addFiles([...e.dataTransfer.files]));
  $("#flist").addEventListener("click", (e) => { const b = e.target.closest("[data-rm]"); if (b) { files.splice(+b.dataset.rm, 1); $("#result").innerHTML = ""; setStep(1); drawFiles(); } });

  const form = (dry) => { const f = new FormData(); files.forEach((x) => f.append("files", x)); f.append("mode", $("#msel").value); if (dry) f.append("dry_run", "1"); return f; };
  const fileRow = (r) => r.ok
    ? `<tr><td><b>${esc(r.filename)}</b></td><td>${DS_NAMES[r.dataset]}</td><td class="num">${r.rows_total.toLocaleString()}</td><td class="num">${r.rows_valid.toLocaleString()}</td>
        <td class="num" style="color:${r.rows_rejected ? "var(--bad)" : "inherit"}">${r.rows_rejected.toLocaleString()}</td><td class="num">${(r.duplicates_removed + (r.key_duplicates_skipped || 0)).toLocaleString()}</td>
        <td class="num"><b style="color:${scoreColor(r.quality_score)}">${r.quality_score}</b></td><td><span class="badge b-good">Valid</span></td></tr>`
    : `<tr><td><b>${esc(r.filename)}</b></td><td colspan="6" class="small" style="color:var(--bad)">${esc(r.error)}${r.missing_columns ? ` <span class="muted">Found: ${r.detected_columns.map((c) => `<code>${esc(c)}</code>`).join(" ")}</span>` : ""}</td><td><span class="badge b-bad">Invalid</span></td></tr>`;
  const filesTable = (list) => `<div class="card"><div class="table-wrap"><table class="preview-t"><thead><tr><th>File</th><th>Detected dataset</th><th class="num">Rows</th><th class="num">Valid</th><th class="num">Rejected</th><th class="num">Dupes</th><th class="num">Quality</th><th>Status</th></tr></thead><tbody>${list.map(fileRow).join("")}</tbody></table></div></div>`;
  const semanticCard = (sc, id = "") => `<div class="card" ${id ? `id="${id}"` : ""} style="margin-top:18px"><div class="card-head"><div><h3>Semantic layer check</h3><div class="sub">${sc.ready} of ${sc.total} metrics can be calculated from the loaded datasets</div></div><a class="btn primary" href="/dashboard">${icon("dashboard")} Open dashboard</a></div>
    <div class="table-wrap"><table class="preview-t"><thead><tr><th>Metric</th><th>Needs datasets</th><th class="num">Value</th><th>Status</th></tr></thead><tbody>
    ${sc.metrics.map((m) => `<tr><td><a href="/semantic/${m.id}"><b>${esc(m.name)}</b></a></td><td>${m.needs.map((d) => `<span class="tag" style="margin:0 4px 3px 0;${m.missing.includes(d) ? "color:var(--bad)" : ""}">${DS_NAMES[d]}</span>`).join("")}</td>
      <td class="num">${m.ready ? fmtValue(m.value, m.unit) : "—"}</td><td>${m.ready ? '<span class="badge b-good">Ready</span>' : `<span class="badge b-warn">Load ${m.missing.map((d) => DS_NAMES[d]).join(", ")}</span>`}</td></tr>`).join("")}</tbody></table></div></div>`;

  $("#validate").onclick = async () => {
    $("#validate").disabled = true; $("#result").innerHTML = `<div class="spinner" style="margin:20px auto"></div><p class="muted small" style="text-align:center">Validating ${files.length} files…</p>`;
    try {
      const r = await api.upload("/api/data/upload-batch", form(true));
      setStep(r.can_import ? 2 : 1);
      const rows = r.files.filter((x) => x.ok).reduce((a, x) => a + x.rows_valid, 0);
      $("#result").innerHTML = `<div class="row spread" style="margin-bottom:14px"><h3>Validation result</h3>
        <div class="row"><button class="btn" id="cancel">Clear selection</button><button class="btn primary" id="import" ${r.can_import ? "" : "disabled"}>${icon("check")} Import ${r.datasets.length} datasets (${rows.toLocaleString()} rows)</button></div></div>
        ${r.errors.length ? `<div class="stack" style="gap:8px;margin-bottom:14px">${r.errors.map((x) => `<div class="diff-item"><span class="small">${esc(x)}</span></div>`).join("")}</div>` : ""}
        ${filesTable(r.files)}
        <p class="muted small" style="margin-top:10px">Import order: ${r.datasets.map((d) => DS_NAMES[d]).join(" → ") || "—"} (reference data first).</p>`;
      $("#cancel").onclick = () => { files = []; drawFiles(); $("#result").innerHTML = ""; setStep(1); };
      $("#import").onclick = async () => {
        $("#import").disabled = true; $("#import").innerHTML = `${icon("refresh")} Importing… large uploads can take ~1 min`;
        try {
          const done = await api.upload("/api/data/upload-batch", form(false)); setStep(3);
          const ch = done.kpi_changes || [], loaded = done.files.reduce((a, x) => a + x.rows_loaded, 0);
          toast("Datasets loaded", `${loaded.toLocaleString()} rows across ${done.files.length} datasets.`, "ok");
          files = []; drawFiles(); $("#validate").disabled = true;
          $("#result").innerHTML = `<div class="hero" style="margin-bottom:18px"><div><h3>Import complete — dashboards refreshed</h3><p>${loaded.toLocaleString()} rows loaded into ${done.files.map((x) => DS_NAMES[x.dataset]).join(", ")}</p></div>
            <div class="chg">${ch.filter((c) => ["Revenue", "Total Orders", "Active Users", "Average Order Value"].includes(c.name)).map((c) => { const dl = c.before ? ((c.after - c.before) / Math.abs(c.before)) * 100 : null;
              return `<div><small>${esc(c.name)}</small><b>${fmtValue(c.before, c.unit)} → ${fmtValue(c.after, c.unit)}</b> ${dl === null ? "" : `<span class="delta ${dl >= 0 ? "up" : "down"}">${fmtPct(dl, 1)}</span>`}</div>`; }).join("") || '<div><small>KPIs</small><b>unchanged</b></div>'}</div></div>
            ${filesTable(done.files.map((x) => ({ ...x, ok: true, rows_valid: x.rows_loaded })))}${semanticCard(done.semantic_check)}`;
          ctx.refreshBadge();
          const st = await api.get("/api/data/sources"); // refresh the dataset tiles and history
          $("#hist").innerHTML = histRows(st.history);
          st.sources.forEach((src) => { const tile = document.querySelector(`[data-ds="${src.dataset}"]`); if (tile) tile.outerHTML = sourceTile(src, st.required); });
          document.querySelector("#nodata")?.remove(); document.querySelector("#semcheck")?.remove();
        } catch (ex) { toast("Import failed", ex.message, "error"); $("#import").disabled = false; $("#import").textContent = "Retry import"; }
      };
    } catch (ex) { $("#result").innerHTML = `<div class="diff-item"><b style="color:var(--bad)">${esc(ex.message)}</b></div>`; toast("Validation failed", ex.message, "error"); }
    finally { if (!$("#import")) $("#validate").disabled = files.length < 3; else $("#validate").disabled = files.length < 3; }
  };
  if (loadedCount) api.get("/api/semantic/readiness").then((sc) => { const el = document.createElement("div"); el.innerHTML = semanticCard(sc, "semcheck"); $("#up").after(el.firstElementChild); }).catch(() => {});
  $("#clear") && ($("#clear").onclick = async () => { if (await confirmDialog("Clear all data?", "All six datasets will be emptied. Metric and dashboard definitions are kept. This cannot be undone.", "Clear data")) { try { await api.del("/api/data"); toast("Data cleared", "Dashboards now show empty states.", "ok"); ctx.reload(); } catch (ex) { toast("Failed", ex.message, "error"); } } });
}

// ---------------------------------------------------------------- quality
export async function renderQuality(root, _p, ctx) {
  const q = await api.get("/api/data/quality");
  const bar = (label, v) => `<div style="margin-top:8px"><div class="row spread small"><span class="muted">${label}</span><b>${v == null ? "—" : v + "%"}</b></div><div class="bar"><i style="width:${v ?? 0}%"></i></div></div>`;
  root.innerHTML = `<div class="page-head"><div><h1>Data Quality</h1><p>Live quality of the data currently loaded: completeness, uniqueness and validity (including referential integrity between datasets).</p></div>
    <div class="actions"><a class="btn" href="/reports">${icon("file")} Quality report</a><a class="btn primary" href="/ingestion">${icon("upload")} Load data</a></div></div>
    <div class="grid g-main" style="margin-bottom:18px"><div class="card card-pad row" style="gap:24px">${ring(q.overall_score, 118)}<div><h3>Overall data quality</h3><p class="muted" style="margin:6px 0 0;max-width:460px">Weighted score: completeness 40%, uniqueness 30%, validity 30%, averaged across datasets with data.</p>
      <div class="row" style="margin-top:12px"><span class="badge ${q.issues.length ? "b-warn" : "b-good"}">${q.issues.length} open issue(s)</span></div></div></div>
      <div class="card card-pad"><h3>Score by dataset</h3><div style="display:grid;gap:10px;margin-top:12px">${q.datasets.map((d) => `<div class="row spread"><span>${esc(d.name)}</span><b style="color:${scoreColor(d.score)}">${d.score ?? "no data"}</b></div>`).join("")}</div></div></div>
    <div class="grid g3" style="margin-bottom:18px">${q.datasets.map((d) => `<div class="card card-pad"><div class="row spread"><div><b>${esc(d.name)}</b><div class="muted small">${d.rows.toLocaleString()} rows</div></div>${ring(d.score, 64)}</div>
      ${bar("Completeness", d.completeness)}${bar("Uniqueness", d.uniqueness)}${bar("Validity", d.validity)}</div>`).join("")}</div>
    <div class="card"><div class="card-head"><div><h3>Detected issues</h3><div class="sub">Missing values, duplicates, invalid values and orphan references</div></div></div>
      <div class="table-wrap"><table><thead><tr><th>Dataset</th><th>Issue</th><th class="num">Records</th><th>Severity</th></tr></thead><tbody>
      ${q.issues.length ? q.issues.map((i) => `<tr><td><b>${DS_NAMES[i.dataset] || i.dataset}</b></td><td>${esc(i.issue)}</td><td class="num">${i.count.toLocaleString()}</td><td>${sevBadge(i.severity)}</td></tr>`).join("") : `<tr><td colspan="4">${empty("No issues detected", "All loaded datasets pass the quality checks.")}</td></tr>`}</tbody></table></div></div>`;
}

// ---------------------------------------------------------------- lineage
export async function renderLineage(root, _p, ctx) {
  const ms = await api.get("/api/metrics");
  const mid = ctx.query?.get("m") || "";
  const g = await api.get(mid ? `/api/lineage/${mid}` : "/api/lineage");
  const NW = 170, NH = 50, GX = 58, GY = 14, PADX = 16, TOP = 34;
  const cols = g.layers.map((_, i) => g.nodes.filter((n) => n.layer === i));
  const maxN = Math.max(...cols.map((c) => c.length), 1), H = TOP + maxN * (NH + GY) + 10, Wd = PADX * 2 + g.layers.length * NW + (g.layers.length - 1) * GX;
  const pos = {};
  cols.forEach((c, ci) => { const off = ((maxN - c.length) * (NH + GY)) / 2; c.forEach((n, ri) => { pos[n.id] = { x: PADX + ci * (NW + GX), y: TOP + off + ri * (NH + GY) }; }); });
  const adj = { up: {}, down: {} };
  g.edges.forEach((e) => { (adj.down[e.source] ||= []).push(e.target); (adj.up[e.target] ||= []).push(e.source); });
  const chain = (id) => { const seen = new Set([id]); [["up"], ["down"]].forEach(([dir]) => { const q = [id]; while (q.length) { const x = q.pop(); (adj[dir][x] || []).forEach((y) => { if (!seen.has(y)) { seen.add(y); q.push(y); } }); } }); return seen; };
  const draw = (sel) => {
    const on = sel ? chain(sel) : null;
    const edges = g.edges.map((e) => { const a = pos[e.source], b = pos[e.target]; if (!a || !b) return ""; const x1 = a.x + NW, y1 = a.y + NH / 2, x2 = b.x, y2 = b.y + NH / 2, mx = (x1 + x2) / 2;
      const hot = on && on.has(e.source) && on.has(e.target); return `<path class="edge ${on ? (hot ? "on" : "dim") : ""}" d="M${x1},${y1} C${mx},${y1} ${mx},${y2} ${x2},${y2}"/>`; }).join("");
    const nodes = g.nodes.map((n) => { const p = pos[n.id]; const hot = on && on.has(n.id);
      const lbl = n.label.length > 22 ? n.label.slice(0, 21) + "…" : n.label, sub = (n.sub || "").length > 27 ? n.sub.slice(0, 26) + "…" : n.sub || "";
      return `<g class="node-box ${on ? (hot ? "on" : "dim") : ""}" data-id="${esc(n.id)}" transform="translate(${p.x},${p.y})" tabindex="0"><rect width="${NW}" height="${NH}" rx="10"/><text class="t" x="12" y="21">${esc(lbl)}</text><text class="s" x="12" y="38">${esc(sub)}</text></g>`; }).join("");
    const heads = g.layers.map((l, i) => `<text class="layer-lbl" x="${PADX + i * (NW + GX)}" y="16">${esc(l)}</text>`).join("");
    $("#lg").innerHTML = `<svg viewBox="0 0 ${Wd} ${H}" width="${Wd}" height="${H}" role="img" aria-label="Data lineage graph">${heads}${edges}${nodes}</svg>`;
  };
  root.innerHTML = `<div class="page-head"><div><h1>Data Lineage</h1><p>Data Source → Ingestion → Processing → Semantic Layer → Metric → Dashboard. Built from real upload records, base models and dashboard assignments. Click a node to trace its upstream and downstream path.</p></div>
    <div class="actions"><select id="msel" aria-label="Metric" style="min-width:210px"><option value="">All metrics</option>${ms.metrics.map((m) => `<option value="${m.id}" ${String(m.id) === mid ? "selected" : ""}>${esc(m.name)}</option>`).join("")}</select></div></div>
    <div class="card"><div class="card-body lineage-wrap" id="lg"></div></div>
    <div class="card card-pad" id="detail" style="margin-top:18px"><span class="muted">Select a node to see its processing details and timestamps.</span></div>
    <div class="card" style="margin-top:18px"><div class="card-head"><div><h3>Transformation history</h3><div class="sub">Recorded processing steps from recent uploads</div></div></div><div class="table-wrap"><table><thead><tr><th>Processed</th><th>Dataset</th><th>File</th><th>Step</th><th>Description</th><th class="num">Rows in</th><th class="num">Rows out</th></tr></thead><tbody>
      ${g.transformations.length ? g.transformations.map((t) => `<tr><td class="small">${fmtDate(t.processed_at)}</td><td>${DS_NAMES[t.dataset] || t.dataset}</td><td class="small">${esc(t.filename)}</td><td><b>${esc(t.stage)}</b></td><td class="small">${esc(t.description)}</td><td class="num">${t.rows_in?.toLocaleString() ?? "—"}</td><td class="num">${t.rows_out?.toLocaleString() ?? "—"}</td></tr>`).join("") : `<tr><td colspan="7">${empty("No processing recorded", "Upload data to record its transformations.")}</td></tr>`}</tbody></table></div></div>`;
  let selected = null;
  draw(null);
  $("#msel").onchange = (e) => ctx.nav("lineage" + (e.target.value ? `?m=${e.target.value}` : ""));
  const select = (id) => {
    selected = selected === id ? null : id; draw(selected);
    const n = g.nodes.find((x) => x.id === selected);
    $("#detail").innerHTML = n ? `<div class="row spread"><div><span class="tag">${esc(g.layers[n.layer])}</span><h3 style="margin-top:8px">${esc(n.label)}</h3><div class="muted small">${esc(n.sub)}</div></div></div>
      <div class="grid g3" style="margin-top:14px">${Object.entries(n.meta || {}).filter(([, v]) => v !== null && v !== undefined && v !== "").map(([k, v]) => `<div><div class="muted small">${esc(titleCase(k))}</div><div style="word-break:break-word">${/_at$/.test(k) ? fmtDate(v) : esc(typeof v === "number" ? v.toLocaleString() : v)}</div></div>`).join("") || '<span class="muted small">No extra metadata.</span>'}</div>
      <div class="muted small" style="margin-top:14px">Upstream: ${chainNames(n.id, "up")} · Downstream: ${chainNames(n.id, "down")}</div>` : '<span class="muted">Select a node to see its processing details and timestamps.</span>';
  };
  const chainNames = (id, dir) => { const seen = new Set(), q = [id], out = []; while (q.length) { const x = q.pop(); (adj[dir][x] || []).forEach((y) => { if (!seen.has(y)) { seen.add(y); q.push(y); out.push(g.nodes.find((n) => n.id === y)?.label); } }); } return out.length ? esc(out.slice(0, 8).join(", ")) + (out.length > 8 ? "…" : "") : "—"; };
  $("#lg").addEventListener("click", (e) => { const n = e.target.closest(".node-box"); if (n) select(n.dataset.id); });
  $("#lg").addEventListener("keydown", (e) => { const n = e.target.closest?.(".node-box"); if (n && (e.key === "Enter" || e.key === " ")) { e.preventDefault(); select(n.dataset.id); } });
}
