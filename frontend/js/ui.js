// UI helpers: escaping, formatting, icons, badges, toasts, modals, drawer, tooltip.
export const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
export const $ = (sel, root = document) => root.querySelector(sel);
export const $$ = (sel, root = document) => [...root.querySelectorAll(sel)];

// ---------------------------------------------------------------- formatting
export function compact(n, digits = 1) {
  const a = Math.abs(n);
  if (a >= 1e9) return (n / 1e9).toFixed(digits) + "B";
  if (a >= 1e6) return (n / 1e6).toFixed(digits) + "M";
  if (a >= 1e4) return (n / 1e3).toFixed(digits) + "K";
  return Number.isInteger(n) ? n.toLocaleString("en-US") : n.toLocaleString("en-US", { maximumFractionDigits: 2 });
}
export function fmtValue(v, unit, full = false) {
  if (v === null || v === undefined || Number.isNaN(v)) return "—";
  if (unit === "percent") return (v * 100).toFixed(2) + "%";
  if (unit === "currency") return full ? "$" + v.toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 }) : "$" + compact(v, 2);
  return full ? v.toLocaleString("en-US", { maximumFractionDigits: 2 }) : compact(v, 1);
}
export const fmtPct = (v, d = 2) => (v === null || v === undefined ? "—" : `${v > 0 ? "+" : ""}${v.toFixed(d)}%`);
export function fmtDate(s) {
  if (!s) return "—";
  const d = new Date(s.replace(" ", "T") + (s.includes("T") || s.includes("Z") ? "" : "Z"));
  return isNaN(d) ? s : d.toLocaleString("en-GB", { day: "2-digit", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit" });
}
export function ago(s) {
  if (!s) return "—";
  const d = new Date(s.replace(" ", "T") + "Z");
  const m = Math.round((Date.now() - d) / 60000);
  if (isNaN(m)) return s;
  if (m < 1) return "just now"; if (m < 60) return `${m} min ago`;
  if (m < 1440) return `${Math.round(m / 60)} h ago`; return `${Math.round(m / 1440)} d ago`;
}
export const monthLabel = (p) => { const [y, m] = p.split("-"); return ["Jan","Feb","Mar","Apr","May","Jun","Jul","Aug","Sep","Oct","Nov","Dec"][+m - 1] + " " + y.slice(2); };
export const titleCase = (s) => String(s || "").replace(/_/g, " ").replace(/\b\w/g, (c) => c.toUpperCase());

// ---------------------------------------------------------------- role helpers
export const can = (user, perm) => !!user && user.permissions.includes(perm);

// ---------------------------------------------------------------- icons
const P = {
  dashboard: '<rect x="3" y="3" width="7" height="9" rx="1"/><rect x="14" y="3" width="7" height="5" rx="1"/><rect x="14" y="12" width="7" height="9" rx="1"/><rect x="3" y="16" width="7" height="5" rx="1"/>',
  layers: '<path d="m12 2 10 5-10 5L2 7z"/><path d="m2 12 10 5 10-5"/><path d="m2 17 10 5 10-5"/>',
  grid: '<rect x="3" y="3" width="7" height="7" rx="1"/><rect x="14" y="3" width="7" height="7" rx="1"/><rect x="3" y="14" width="7" height="7" rx="1"/><rect x="14" y="14" width="7" height="7" rx="1"/>',
  alert: '<path d="M10.3 3.9 1.8 18a2 2 0 0 0 1.7 3h17a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0z"/><path d="M12 9v4M12 17h.01"/>',
  compare: '<rect x="3" y="3" width="7" height="18" rx="1"/><rect x="14" y="3" width="7" height="18" rx="1"/>',
  scale: '<path d="M12 3v18M7 21h10M5 7h14"/><path d="m5 7-3 7a4 4 0 0 0 6 0zM19 7l-3 7a4 4 0 0 0 6 0z"/>',
  database: '<ellipse cx="12" cy="5" rx="8" ry="3"/><path d="M4 5v14c0 1.7 3.6 3 8 3s8-1.3 8-3V5"/><path d="M4 12c0 1.7 3.6 3 8 3s8-1.3 8-3"/>',
  upload: '<path d="M12 16V4M7 9l5-5 5 5M4 20h16"/>',
  shield: '<path d="M12 2 4 5v6c0 5 3.4 9.4 8 11 4.6-1.6 8-6 8-11V5z"/><path d="m9 12 2 2 4-4"/>',
  network: '<circle cx="5" cy="6" r="2.5"/><circle cx="5" cy="18" r="2.5"/><circle cx="19" cy="12" r="2.5"/><path d="M7.3 7.2 16.7 11M7.3 16.8l9.4-3.8"/>',
  file: '<path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><path d="M14 2v6h6M8 13h8M8 17h8"/>',
  bell: '<path d="M6 8a6 6 0 0 1 12 0c0 7 3 9 3 9H3s3-2 3-9"/><path d="M10.3 21a1.9 1.9 0 0 0 3.4 0"/>',
  activity: '<path d="M22 12h-4l-3 9L9 3l-3 9H2"/>',
  settings: '<path d="M4 6h10M18 6h2M4 12h4M12 12h8M4 18h12M20 18h0"/><circle cx="16" cy="6" r="2"/><circle cx="10" cy="12" r="2"/><circle cx="18" cy="18" r="2"/>',
  user: '<circle cx="12" cy="8" r="4"/><path d="M4 21a8 8 0 0 1 16 0"/>',
  logout: '<path d="M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4M16 17l5-5-5-5M21 12H9"/>',
  sun: '<circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/>',
  moon: '<path d="M21 12.8A9 9 0 1 1 11.2 3a7 7 0 0 0 9.8 9.8z"/>',
  menu: '<path d="M3 6h18M3 12h18M3 18h18"/>',
  plus: '<path d="M12 5v14M5 12h14"/>',
  edit: '<path d="M17 3l4 4L8 20l-5 1 1-5z"/>',
  trash: '<path d="M3 6h18M8 6V4h8v2M6 6l1 14h10l1-14M10 11v6M14 11v6"/>',
  search: '<circle cx="11" cy="11" r="7"/><path d="m21 21-4.3-4.3"/>',
  check: '<circle cx="12" cy="12" r="10"/><path d="m8 12 3 3 5-6"/>',
  xcircle: '<circle cx="12" cy="12" r="10"/><path d="m15 9-6 6M9 9l6 6"/>',
  alertc: '<circle cx="12" cy="12" r="10"/><path d="M12 8v5M12 16h.01"/>',
  download: '<path d="M12 4v12M7 11l5 5 5-5M4 20h16"/>',
  chevron: '<path d="m9 6 6 6-6 6"/>',
  play: '<path d="M6 4l14 8-14 8z"/>',
  refresh: '<path d="M21 12a9 9 0 0 1-15.5 6.2L3 16M3 12a9 9 0 0 1 15.5-6.2L21 8M21 3v5h-5M3 21v-5h5"/>',
  info: '<circle cx="12" cy="12" r="10"/><path d="M12 16v-5M12 8h.01"/>',
  eye: '<path d="M2 12s4-7 10-7 10 7 10 7-4 7-10 7S2 12 2 12z"/><circle cx="12" cy="12" r="3"/>',
  x: '<path d="M18 6 6 18M6 6l12 12"/>',
  trend: '<path d="m22 7-8.5 8.5-5-5L2 17M16 7h6v6"/>',
  users: '<circle cx="9" cy="8" r="3.5"/><path d="M2 21a7 7 0 0 1 14 0M17 4.5a3.5 3.5 0 0 1 0 7M22 21a6 6 0 0 0-4-5.6"/>',
  dollar: '<path d="M12 2v20M17 6.5C16 5 14.3 4.5 12 4.5c-3 0-5 1.3-5 3.5s2 3.2 5 4 5 1.8 5 4-2 3.5-5 3.5c-2.4 0-4.2-.7-5.3-2.3"/>',
  cart: '<circle cx="9" cy="20" r="1.5"/><circle cx="18" cy="20" r="1.5"/><path d="M2 3h3l2.7 12.4a2 2 0 0 0 2 1.6h7.6a2 2 0 0 0 2-1.5L21 7H6"/>',
  link: '<path d="M10 14a4.5 4.5 0 0 0 6.4 0l3-3a4.5 4.5 0 0 0-6.4-6.4l-1 1M14 10a4.5 4.5 0 0 0-6.4 0l-3 3a4.5 4.5 0 0 0 6.4 6.4l1-1"/>',
  lock: '<rect x="4" y="11" width="16" height="10" rx="2"/><path d="M8 11V7a4 4 0 0 1 8 0v4"/>',
  zap: '<path d="M13 2 3 14h8l-1 8 10-12h-8z"/>',
};
export const icon = (n, cls = "") => `<svg class="i ${cls}" viewBox="0 0 24 24" aria-hidden="true">${P[n] || P.info}</svg>`;
export const LOGO = `<svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="#fff" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"><path d="M5 18V7l7 7 7-7v11"/></svg>`;

// ---------------------------------------------------------------- badges
export const STATUS = {
  consistent: ["b-good", "Consistent"], inconsistent: ["b-bad", "Inconsistent"], needs_review: ["b-warn", "Needs review"],
  unchecked: ["b-neutral", "Unchecked"], pass: ["b-good", "Pass"], fail: ["b-bad", "Fail"],
};
export const statusBadge = (s) => { const [c, l] = STATUS[s] || ["b-neutral", s]; return `<span class="badge ${c}">${l}</span>`; };
export const sevBadge = (s) => s ? `<span class="badge ${s === "high" ? "b-bad" : s === "medium" ? "b-warn" : "b-info"}">${titleCase(s)}</span>` : '<span class="muted">—</span>';
export const roleBadge = (r) => `<span class="badge b-info">${titleCase(r)}</span>`;
export const cmpClass = (s) => (s === "consistent" ? "cmp-good" : s === "inconsistent" ? "cmp-bad" : s === "needs_review" ? "cmp-warn" : "cmp-none");

// ---------------------------------------------------------------- feedback
export function toast(title, msg = "", kind = "info") {
  let box = $(".toasts");
  if (!box) { box = document.createElement("div"); box.className = "toasts"; box.setAttribute("role", "status"); document.body.appendChild(box); }
  const t = document.createElement("div");
  t.className = `toast ${kind}`; t.innerHTML = `<b>${esc(title)}</b>${msg ? `<span class="muted small">${esc(msg)}</span>` : ""}`;
  box.appendChild(t); setTimeout(() => t.remove(), kind === "error" ? 7000 : 4500);
}
export function modal({ title, body, confirm = "Confirm", cancel = "Cancel", danger = false, onConfirm, wide = false }) {
  return new Promise((resolve) => {
    const bg = document.createElement("div"); bg.className = "modal-bg";
    bg.innerHTML = `<div class="modal" role="dialog" aria-modal="true" ${wide ? 'style="width:min(760px,100%)"' : ""}><h3>${esc(title)}</h3><div>${body}</div>
      <div class="actions"><button class="btn" data-x>${esc(cancel)}</button>${confirm ? `<button class="btn ${danger ? "danger" : "primary"}" data-ok>${esc(confirm)}</button>` : ""}</div></div>`;
    const close = (v) => { bg.remove(); resolve(v); };
    bg.addEventListener("click", async (e) => {
      if (e.target === bg || e.target.closest("[data-x]")) return close(false);
      if (e.target.closest("[data-ok]")) {
        const btn = e.target.closest("[data-ok]"); btn.disabled = true;
        try { const r = onConfirm ? await onConfirm(bg) : true; if (r !== false) close(true); else btn.disabled = false; }
        catch (err) { toast("Action failed", err.message, "error"); btn.disabled = false; }
      }
    });
    document.body.appendChild(bg); const f = $("input,select,textarea", bg); if (f) f.focus();
  });
}
export const confirmDialog = (title, text, confirm = "Delete") =>
  modal({ title, body: `<p class="muted" style="margin:0">${text}</p>`, confirm, danger: true });
export function drawer(html, onClose) {
  const bg = document.createElement("div"); bg.className = "drawer-bg";
  bg.innerHTML = `<aside class="drawer" role="dialog" aria-modal="true">${html}</aside>`;
  const close = () => { bg.remove(); onClose && onClose(); };
  bg.addEventListener("click", (e) => { if (e.target === bg || e.target.closest("[data-close]")) close(); });
  document.body.appendChild(bg); return { el: bg, close };
}
export const loading = () => `<div class="spinner" role="progressbar" aria-label="Loading"></div>`;
export const errorBox = (e) => `<div class="card card-pad empty"><b>Something went wrong</b>${esc(e.message || e)}<div style="margin-top:14px"><button class="btn" onclick="location.reload()">Reload</button></div></div>`;
export const empty = (title, text, action = "") => `<div class="empty"><b>${esc(title)}</b>${esc(text)}${action ? `<div style="margin-top:14px">${action}</div>` : ""}</div>`;

// tooltip for any [data-tip]
export function initTooltip() {
  let tip = $("#tip"); if (!tip) { tip = document.createElement("div"); tip.id = "tip"; document.body.appendChild(tip); }
  document.addEventListener("mousemove", (e) => {
    const t = e.target.closest && e.target.closest("[data-tip]");
    if (!t) { tip.style.display = "none"; return; }
    tip.innerHTML = t.getAttribute("data-tip"); tip.style.display = "block";
    const w = tip.offsetWidth, x = Math.min(e.clientX + 14, innerWidth - w - 10);
    tip.style.left = x + "px"; tip.style.top = Math.max(e.clientY - tip.offsetHeight - 12, 6) + "px";
  });
}
// Builds a safe value for a data-tip attribute: inner HTML (text escaped once), then escaped again for the attribute.
export const tipHtml = (title, ...lines) => esc(`<b>${esc(title)}</b>` + lines.map((l) => `<br>${esc(l)}`).join(""));

// debounce for search boxes
export const debounce = (fn, ms = 200) => { let t; return (...a) => { clearTimeout(t); t = setTimeout(() => fn(...a), ms); }; };
