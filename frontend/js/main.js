// App shell: theme, auth, hash router, layout.
import { api, session, setUnauthorizedHandler } from "./api.js";
import { $, $$, esc, icon, LOGO, toast, initTooltip, loading, errorBox, titleCase } from "./ui.js";
import * as P_dash from "./pages_dashboard.js";
import * as P_sem from "./pages_semantic.js";
import * as P_dbs from "./pages_dashboards.js";
import * as P_data from "./pages_data.js";
import * as P_sys from "./pages_system.js";

const app = document.getElementById("app");

// ---------------------------------------------------------------- theme
const THEME_KEY = "metriclens.theme";
const getTheme = () => { try { return localStorage.getItem(THEME_KEY); } catch { return null; } };
function applyTheme(t) { document.documentElement.setAttribute("data-theme", t); try { localStorage.setItem(THEME_KEY, t); } catch { /* ignore */ } }
applyTheme(getTheme() || (matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light"));

// ---------------------------------------------------------------- routes
const NAV = [
  ["Data", [["ingestion", "upload", "Data Ingestion"], ["quality", "shield", "Data Quality"], ["lineage", "network", "Data Lineage"]]],
  ["Overview", [["dashboard", "dashboard", "Main Dashboard"]]],
  ["Semantic Layer", [["semantic", "layers", "Semantic Layer"], ["dashboards", "grid", "Dashboards"]]],
  ["Insights", [["reports", "file", "Reports & Analytics"]]],
  ["Docs", [["docs/architecture", "layers", "System Architecture"], ["docs/data-flow", "network", "Data Flow Diagram"],
            ["docs/er-diagram", "database", "ER Diagram"], ["docs/workflow", "refresh", "Metric Workflow"]]],
  ["System", [["notifications", "bell", "Notifications"], ["activity", "activity", "Activity Logs"], ["settings", "settings", "Settings"]]],
];
const ROUTES = [
  [/^dashboard$/, "Main Dashboard", "dashboard", P_dash.render],
  [/^semantic$/, "Semantic Layer", "semantic", P_sem.renderList],
  [/^semantic\/new$/, "Create Metric", "semantic", P_sem.renderForm],
  [/^semantic\/(\d+)$/, "Metric Details", "semantic", P_sem.renderDetail],
  [/^semantic\/(\d+)\/edit$/, "Edit Metric", "semantic", P_sem.renderForm],
  [/^dashboards$/, "Dashboard Management", "dashboards", P_dbs.renderList],
  [/^dashboards\/(\d+)$/, "Dashboard Details", "dashboards", P_dbs.renderDetail],
  [/^ingestion$/, "Data Ingestion", "ingestion", P_data.renderIngestion],
  [/^quality$/, "Data Quality", "quality", P_data.renderQuality],
  [/^lineage$/, "Data Lineage", "lineage", P_data.renderLineage],
  [/^reports$/, "Reports & Analytics", "reports", P_sys.renderReports],
  [/^notifications$/, "Notifications", "notifications", P_sys.renderNotifications],
  [/^activity$/, "Activity Logs", "activity", P_sys.renderActivity],
  [/^settings$/, "Settings", "settings", P_sys.renderSettings],
  [/^docs\/architecture$/, "System Architecture", "docs/architecture", P_sys.renderDoc],
  [/^docs\/data-flow$/, "Data Flow Diagram", "docs/data-flow", P_sys.renderDoc],
  [/^docs\/er-diagram$/, "Database ER Diagram", "docs/er-diagram", P_sys.renderDoc],
  [/^docs\/workflow$/, "Metric Definition Workflow", "docs/workflow", P_sys.renderDoc],
];
const PUBLIC = ["login", "register"];
// one description per page (meta description + social cards); section powers breadcrumbs
const META = {
  dashboard: ["Overview", "Live KPIs, metric consistency and data health computed from your loaded datasets."],
  semantic: ["Semantic Layer", "Centralised, versioned business metric definitions used to validate every dashboard."],
  dashboards: ["Semantic Layer", "Business dashboards registered with the semantic layer and their consistency scores."],
  ingestion: ["Data", "Upload, validate, preview and import the six business CSV datasets."],
  quality: ["Data", "Completeness, uniqueness and validity scores for every loaded dataset."],
  lineage: ["Data", "Lineage from data source through ingestion and the semantic layer to each dashboard."],
  reports: ["Insights", "Metric consistency, data quality, lineage and dashboard reports with CSV and PDF export."],
  notifications: ["System", "Alerts for metric changes, data uploads and data-quality issues."],
  activity: ["System", "Audit trail of user and system actions."],
  docs: ["Docs", "MetricLens system documentation: architecture, data flow, database design and the metric workflow."],
  settings: ["System", "Detection rules, thresholds, appearance and user access settings."],
  login: ["", "Sign in to MetricLens, the semantic layer and metric consistency platform."],
  register: ["", "Create a MetricLens account."],
};
const ctx = {
  user: null, unread: 0,
  nav: (h) => go(h),
  refreshBadge, toast,
  reload: () => route(),
  title: (t) => setTitle(t, { parent: ctx.parent }),   // detail pages set a specific, unique title
};

// Clean URLs via the History API (/dashboards/3). Legacy "#/x" links are converted on the fly.
function currentPath() {
  if (location.hash.startsWith("#/")) history.replaceState(null, "", "/" + location.hash.slice(2));
  ctx.query = new URLSearchParams(location.search);
  return location.pathname.replace(/^\/+|\/+$/g, "") || "ingestion";
}
function go(path) { history.pushState(null, "", "/" + path.replace(/^\/+/, "")); route(); }
document.addEventListener("click", (e) => {
  const row = e.target.closest && e.target.closest("[data-href]");
  if (row && !e.target.closest("a,button")) { e.preventDefault(); return go(row.dataset.href.slice(1)); }
  const a = e.target.closest && e.target.closest("a[href]");
  if (!a || a.target || e.ctrlKey || e.metaKey || e.shiftKey || e.button) return;
  const h = a.getAttribute("href");
  if (h.startsWith("#/")) { e.preventDefault(); go(h.slice(2)); }
  else if (h.startsWith("/") && !h.startsWith("/api/") && !/\.[a-z0-9]+$/i.test(h.split("?")[0])) { e.preventDefault(); go(h.slice(1)); }
});

async function route() {
  const path = currentPath();
  if (PUBLIC.includes(path)) return renderAuth(path);          // only reachable when the server requires sign-in
  if (!ctx.user) {
    try { ctx.user = (await api.get("/api/auth/me")).user; }
    catch (e) { if (e.status === 401) { session.token = null; return ctx.nav("login"); } throw e; }
  }
  let match = null;
  for (const r of ROUTES) { const m = path.match(r[0]); if (m) { match = { r, params: m.slice(1) }; break; } }
  if (!ctx.shellReady) buildShell();
  setActive(match ? match.r[2] : "");
  // fresh container per navigation so page-level listeners never accumulate
  let root = $("#page"); const fresh = root.cloneNode(false); root.replaceWith(fresh); root = fresh;
  if (!match) {
    root.innerHTML = `<div class="card card-pad" style="text-align:center;padding:60px 20px"><div style="font-size:64px;font-weight:800;color:var(--accent)">404</div>
      <h1 style="margin:6px 0 8px;font-size:24px">This page doesn't exist</h1><p class="muted" style="max-width:460px;margin:0 auto 20px">The link may be outdated or mistyped. Use the navigation or jump to one of these pages.</p>
      <div class="row" style="justify-content:center"><a class="btn primary" href="/ingestion">Data Ingestion</a><a class="btn" href="/dashboard">Main Dashboard</a><a class="btn" href="/semantic">Semantic Layer</a></div></div>`;
    setTitle("Page not found"); return;
  }
  const PARENTS = { "Metric Details": ["Semantic Layer", "semantic"], "Create Metric": ["Semantic Layer", "semantic"],
                    "Edit Metric": ["Semantic Layer", "semantic"], "Dashboard Details": ["Dashboards", "dashboards"] };
  ctx.parent = PARENTS[match.r[1]] || null;
  setTitle(match.r[1], { parent: ctx.parent });
  $("#sidebar").classList.remove("open"); $(".scrim")?.remove();
  root.innerHTML = loading();
  const token = (ctx.renderToken = (ctx.renderToken || 0) + 1);
  try {
    await match.r[3](root, match.params, ctx, () => token === ctx.renderToken);
  } catch (e) {
    if (token === ctx.renderToken) root.innerHTML = errorBox(e);
  }
  window.scrollTo(0, 0);
  refreshBadge();
}

function setMeta(sel, attr, val) {
  let el = document.head.querySelector(sel);
  if (!el) { el = document.createElement(sel.startsWith("link") ? "link" : "meta"); const m = sel.match(/\[(\w+)="([^"]+)"\]/); el.setAttribute(m[1], m[2]); document.head.appendChild(el); }
  el.setAttribute(attr, val);
}
function setTitle(t, opts = {}) {
  const path = location.pathname.replace(/^\/+|\/+$/g, "");
  const key = path.split("/")[0] || "ingestion";
  const [section, desc] = META[key] || ["", "MetricLens page."];
  const full = `${t} | MetricLens`;
  document.title = full;
  const url = location.origin + "/" + path;
  setMeta('meta[name="description"]', "content", desc);
  setMeta('link[rel="canonical"]', "href", url);
  setMeta('meta[property="og:title"]', "content", full);
  setMeta('meta[property="og:description"]', "content", desc);
  setMeta('meta[property="og:url"]', "content", url);
  setMeta('meta[name="twitter:title"]', "content", full);
  setMeta('meta[name="twitter:description"]', "content", desc);
  // signed-in pages are private: keep them out of search indexes
  setMeta('meta[name="robots"]', "content", key === "settings" || key === "activity" || key === "notifications" ? "noindex,follow" : "index,follow");
  // breadcrumbs: visible trail + BreadcrumbList structured data
  const trail = [["MetricLens", "dashboard"]];
  if (opts.parent) trail.push(opts.parent);                       // detail pages link back to their list
  else if (section && section !== "Overview") trail.push([section, null]);
  trail.push([t, null]);
  const bc = $("#crumb");
  if (bc) bc.innerHTML = trail.slice(0, -1).map(([l, h]) => h ? `<a href="/${h}">${esc(l)}</a>` : `<span>${esc(l)}</span>`).join(" / ");
  const h = $("#crumb-title"); if (h) h.textContent = t;
  let ld = document.getElementById("ld-breadcrumb");
  if (!ld) { ld = document.createElement("script"); ld.type = "application/ld+json"; ld.id = "ld-breadcrumb"; document.head.appendChild(ld); }
  ld.textContent = JSON.stringify({ "@context": "https://schema.org", "@type": "BreadcrumbList",
    itemListElement: trail.map(([l, hh], i) => ({ "@type": "ListItem", position: i + 1, name: l, ...(hh || i === trail.length - 1 ? { item: location.origin + "/" + (hh || path) } : {}) })) });
}
function setActive(key) { $$(".nav a").forEach((a) => a.classList.toggle("active", a.dataset.key === key)); }

async function refreshBadge() {
  try {
    const n = await api.get("/api/notifications");
    ctx.unread = n.unread;
    const b = $("#bell-dot"); if (b) { b.textContent = n.unread > 99 ? "99+" : n.unread; b.style.display = n.unread ? "grid" : "none"; }
    const nb = $("#nav-notif"); if (nb) { nb.textContent = n.unread; nb.style.display = n.unread ? "inline" : "none"; }
  } catch { /* non-critical */ }
}

// ---------------------------------------------------------------- shell
function buildShell() {
  ctx.shellReady = true;
  const u = ctx.user;
  app.innerHTML = `<div class="shell">
    <aside class="sidebar" id="sidebar" aria-label="Primary">
      <div class="brand"><div class="mark">${LOGO}</div><div><b>MetricLens</b><small>Semantic Layer</small></div></div>
      <nav class="nav">${NAV.map(([g, items]) => `<div class="nav-group">${g}</div>${items.map(([k, ic, label]) =>
        `<a href="/${k}" data-key="${k}">${icon(ic)}<span>${label}</span>${k === "notifications" ? '<span class="badge-dot" id="nav-notif" style="display:none"></span>' : ""}</a>`).join("")}`).join("")}</nav>
      <div class="side-foot">One definition per metric.<br>Every dashboard, in agreement.</div>
    </aside>
    <div class="main">
      <header class="topbar">
        <button class="iconbtn hamburger" id="burger" aria-label="Open menu">${icon("menu")}</button>
        <div class="grow"><nav class="crumb" id="crumb" aria-label="Breadcrumb">MetricLens</nav><div class="topbar-title" id="crumb-title">…</div></div>
        <button class="iconbtn" id="theme" aria-label="Toggle theme" title="Toggle light / dark">${icon(document.documentElement.dataset.theme === "dark" ? "sun" : "moon")}</button>
        <a class="iconbtn" href="/notifications" aria-label="Notifications" title="Notifications">${icon("bell")}<span class="dot" id="bell-dot" style="display:none"></span></a>
        <a class="userchip" href="/settings" title="Workspace settings" style="color:inherit;text-decoration:none"><div class="avatar">${icon("settings")}</div><div><b>Workspace</b><small>Open access</small></div></a>
      </header>
      <main class="page" id="page"></main>
    </div></div>`;
  $("#theme").onclick = () => {
    const t = document.documentElement.dataset.theme === "dark" ? "light" : "dark";
    applyTheme(t); $("#theme").innerHTML = icon(t === "dark" ? "sun" : "moon"); route();
  };
  $("#burger").onclick = () => {
    $("#sidebar").classList.toggle("open");
    if ($("#sidebar").classList.contains("open")) { const s = document.createElement("div"); s.className = "scrim"; s.onclick = () => { $("#sidebar").classList.remove("open"); s.remove(); }; document.body.appendChild(s); }
  };
}

function logout() {
  session.token = null; ctx.user = null; ctx.shellReady = false;
  $(".menu")?.remove(); ctx.nav("login");
}
setUnauthorizedHandler(() => { if (session.token) { session.token = null; ctx.user = null; ctx.shellReady = false; toast("Session expired", "Please sign in again.", "error"); ctx.nav("login"); } });

// ---------------------------------------------------------------- auth screens
function renderAuth(mode) {
  ctx.shellReady = false;
  setTitle(mode === "login" ? "Sign in" : "Create account");
  const isLogin = mode === "login";
  app.innerHTML = `<div class="auth-wrap">
    <section class="auth-art"><div class="row" style="gap:11px"><div class="brand" style="padding:0"><div class="mark">${LOGO}</div><div><b>MetricLens</b><small>Semantic Layer &amp; Metric Consistency</small></div></div></div>
      <div><h1>One definition per metric. Every dashboard in agreement.</h1>
      <p>Define business metrics once, detect where dashboards calculate them differently, and prove it with live reconciliation.</p>
      <ul><li>${icon("layers")}<span>Centralised semantic layer with versioned metric definitions</span></li>
        <li>${icon("alert")}<span>SQL-aware divergence detection with severity and impact</span></li>
        <li>${icon("scale")}<span>Reconciliation and lineage from CSV upload to dashboard</span></li></ul></div>
      <small style="color:#3d6b53">Business Intelligence Semantic Layers with Metric Definition Consistency</small></section>
    <section class="auth-form"><form class="auth-card" id="authform" novalidate>
      <h2 style="font-size:26px">${isLogin ? "Welcome back" : "Create your account"}</h2>
      <p class="muted" style="margin:6px 0 22px">${isLogin ? "Sign in to your workspace." : "New accounts start with the Analyst role."}</p>
      ${isLogin ? "" : `<div class="field"><label class="f" for="name">Full name</label><input id="name" autocomplete="name" required></div>`}
      <div class="field"><label class="f" for="email">Email</label><input id="email" type="email" autocomplete="email" required></div>
      <div class="field"><label class="f" for="pw">Password</label><input id="pw" type="password" autocomplete="${isLogin ? "current-password" : "new-password"}" required>
        ${isLogin ? "" : `<div class="hint">At least 8 characters with letters and numbers.</div>`}</div>
      <div class="err small" id="autherr" role="alert" style="color:var(--bad);min-height:18px;margin-bottom:8px"></div>
      <button class="btn primary" style="width:100%;justify-content:center;padding:11px" id="authbtn">${isLogin ? "Sign in" : "Create account"}</button>
      <p class="muted small" style="text-align:center;margin-top:16px">${isLogin ? `No account? <a href="/register">Create one</a>` : `Already registered? <a href="/login">Sign in</a>`}</p>
      ${isLogin ? `<div class="muted small" style="margin-top:22px">Demo accounts (click to fill)</div><div class="demo-accts">
        ${[["Admin", "admin@metriclens.io", "Admin@123"], ["Data Engineer", "engineer@metriclens.io", "Demo@1234"], ["Analyst", "analyst@metriclens.io", "Demo@1234"], ["Viewer", "viewer@metriclens.io", "Demo@1234"]]
          .map(([r, e, p]) => `<button type="button" data-e="${e}" data-p="${p}"><b>${r}</b><small>${e.split("@")[0]}</small></button>`).join("")}</div>` : ""}
    </form></section></div>`;
  const form = $("#authform");
  $$(".demo-accts button").forEach((b) => b.onclick = () => { $("#email").value = b.dataset.e; $("#pw").value = b.dataset.p; });
  form.onsubmit = async (e) => {
    e.preventDefault(); const err = $("#autherr"); err.textContent = "";
    const email = $("#email").value.trim(), pw = $("#pw").value, name = $("#name")?.value.trim();
    if (!/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(email)) return (err.textContent = "Enter a valid email address.");
    if (!pw) return (err.textContent = "Enter your password.");
    if (!isLogin && (!name || name.length < 2)) return (err.textContent = "Enter your full name.");
    if (!isLogin && (pw.length < 8 || !/[A-Za-z]/.test(pw) || !/\d/.test(pw))) return (err.textContent = "Password needs 8+ characters with letters and numbers.");
    const btn = $("#authbtn"); btn.disabled = true;
    try {
      const r = isLogin ? await api.login({ email, password: pw }) : await api.register({ name, email, password: pw });
      session.token = r.token; ctx.user = r.user; ctx.shellReady = false;
      toast(isLogin ? "Signed in" : "Account created", `Welcome, ${r.user.name}.`, "ok"); ctx.nav("ingestion");
    } catch (ex) { err.textContent = ex.message; btn.disabled = false; }
  };
}

initTooltip();
window.addEventListener("popstate", route);
window.addEventListener("hashchange", route);
route();
