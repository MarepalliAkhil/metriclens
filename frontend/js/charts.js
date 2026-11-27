// Dependency-free SVG/HTML charts. All charts are data-driven and carry hover tooltips via data-tip.
import { esc, tipHtml, monthLabel } from "./ui.js";

export function niceScale(max, ticks = 4) {
  if (!isFinite(max) || max <= 0) return { max: 1, step: 0.25, ticks };
  const raw = max / ticks, mag = Math.pow(10, Math.floor(Math.log10(raw))), n = raw / mag;
  const step = (n <= 1 ? 1 : n <= 2 ? 2 : n <= 2.5 ? 2.5 : n <= 5 ? 5 : 10) * mag;
  return { max: step * Math.ceil(max / step), step, ticks: Math.ceil(max / step) };
}
const W = 720;

export function lineChart({ series, fmt = (v) => v, height = 250, area = true }) {
  const pts = series[0]?.points || [];
  if (!pts.length) return `<div class="empty">No data to plot yet.</div>`;
  const H = height, pad = { l: 56, r: 14, t: 12, b: 30 };
  const max = Math.max(...series.flatMap((s) => s.points.map((p) => p.value)), 0);
  const sc = niceScale(max, 4);
  const iw = W - pad.l - pad.r, ih = H - pad.t - pad.b;
  const x = (i) => pad.l + (pts.length === 1 ? iw / 2 : (i / (pts.length - 1)) * iw);
  const y = (v) => pad.t + ih - (v / sc.max) * ih;
  let g = "";
  for (let t = 0; t <= sc.ticks; t++) {
    const v = t * sc.step, yy = y(v);
    g += `<line class="gridline" x1="${pad.l}" x2="${W - pad.r}" y1="${yy}" y2="${yy}"/><text x="${pad.l - 8}" y="${yy + 4}" text-anchor="end">${esc(fmt(v))}</text>`;
  }
  const every = Math.ceil(pts.length / 9);
  pts.forEach((p, i) => { if (i % every === 0 || i === pts.length - 1) g += `<text x="${x(i)}" y="${H - 9}" text-anchor="middle">${esc(monthLabel(p.label))}</text>`; });
  let body = "";
  series.forEach((s, si) => {
    const d = s.points.map((p, i) => `${i ? "L" : "M"}${x(i).toFixed(1)},${y(p.value).toFixed(1)}`).join("");
    const id = `g${Math.random().toString(36).slice(2, 7)}`;
    if (area && si === 0) body += `<defs><linearGradient id="${id}" x1="0" y1="0" x2="0" y2="1"><stop offset="0" style="stop-color:${s.color};stop-opacity:.28"/><stop offset="1" style="stop-color:${s.color};stop-opacity:0"/></linearGradient></defs><path d="${d}L${x(pts.length - 1)},${pad.t + ih}L${x(0)},${pad.t + ih}Z" fill="url(#${id})"/>`;
    body += `<path d="${d}" fill="none" style="stroke:${s.color}" stroke-width="2.4" stroke-linejoin="round" stroke-linecap="round"/>`;
    const last = s.points.length - 1;
    body += `<circle cx="${x(last)}" cy="${y(s.points[last].value)}" r="4" style="fill:${s.color}" stroke="#fff" stroke-width="2"/>`;
  });
  const bw = iw / Math.max(pts.length - 1, 1);
  pts.forEach((p, i) => {
    const tip = tipHtml(monthLabel(p.label), ...series.map((s) => `${s.name}: ${fmt(s.points[i]?.value ?? 0)}`));
    body += `<rect class="hit" x="${x(i) - bw / 2}" y="${pad.t}" width="${bw}" height="${ih}" fill="transparent" data-tip="${tip}"/>`;
  });
  return `<svg class="chart" viewBox="0 0 ${W} ${H}" role="img" aria-label="Line chart">${g}${body}</svg>${legend(series)}`;
}
const legend = (series) => series.length > 1 ? `<div class="legend">${series.map((s) => `<span><i style="background:${s.color}"></i>${esc(s.name)}</span>`).join("")}</div>` : "";

export function barChart({ items, fmt = (v) => v, height = 250, ref = null }) {
  if (!items.length) return `<div class="empty">No data to plot yet.</div>`;
  const H = height, pad = { l: 56, r: 14, t: 14, b: 44 };
  const max = Math.max(...items.map((i) => i.value), ref ? ref.value : 0, 0);
  const sc = niceScale(max, 4), iw = W - pad.l - pad.r, ih = H - pad.t - pad.b;
  const slot = iw / items.length, bw = Math.min(slot * 0.56, 64);
  const y = (v) => pad.t + ih - (v / sc.max) * ih;
  let g = "";
  for (let t = 0; t <= sc.ticks; t++) { const v = t * sc.step; g += `<line class="gridline" x1="${pad.l}" x2="${W - pad.r}" y1="${y(v)}" y2="${y(v)}"/><text x="${pad.l - 8}" y="${y(v) + 4}" text-anchor="end">${esc(fmt(v))}</text>`; }
  let body = "";
  items.forEach((it, i) => {
    const cx = pad.l + slot * i + slot / 2, top = y(Math.max(it.value, 0)), h = pad.t + ih - top;
    const tip = tipHtml(it.label, fmt(it.value), ...(it.tip ? [it.tip] : []));
    body += `<rect x="${cx - slot / 2}" y="${pad.t}" width="${slot}" height="${ih}" fill="transparent" class="hit" data-tip="${tip}"/>`;
    body += `<rect x="${cx - bw / 2}" y="${top}" width="${bw}" height="${Math.max(h, 1)}" rx="5" style="fill:${it.color || "var(--c1)"}" pointer-events="none"/>`;
    const lbl = it.label.length > 16 ? it.label.slice(0, 15) + "…" : it.label;
    const words = lbl.split(" ");
    const lines = words.length > 1 && lbl.length > 9 ? [words.slice(0, Math.ceil(words.length / 2)).join(" "), words.slice(Math.ceil(words.length / 2)).join(" ")] : [lbl];
    lines.forEach((l, k) => { body += `<text x="${cx}" y="${H - 26 + k * 13}" text-anchor="middle">${esc(l)}</text>`; });
  });
  if (ref) body += `<line x1="${pad.l}" x2="${W - pad.r}" y1="${y(ref.value)}" y2="${y(ref.value)}" stroke-dasharray="6 4" style="stroke:var(--good)" stroke-width="2"/><text x="${W - pad.r}" y="${y(ref.value) - 6}" text-anchor="end" style="fill:var(--good);font-weight:700">${esc(ref.label)}</text>`;
  return `<svg class="chart" viewBox="0 0 ${W} ${H}" role="img" aria-label="Bar chart">${g}${body}</svg>`;
}

// horizontal ranked bars (HTML — scales with the container)
export function hbars(items, fmt = (v) => v, color = "var(--c1)") {
  if (!items.length) return `<div class="empty">No data yet.</div>`;
  const max = Math.max(...items.map((i) => i.value), 1);
  return `<div style="display:grid;gap:11px">${items.map((i) => `<div data-tip="${tipHtml(i.label, fmt(i.value))}">
    <div class="row spread small"><span>${esc(i.label)}</span><b>${esc(fmt(i.value))}</b></div>
    <div class="bar"><i style="width:${Math.max((i.value / max) * 100, 2)}%;background:${color}"></i></div></div>`).join("")}</div>`;
}

// 100% stacked rows: [{label, parts:[{name,value,color}]}]
export function stackedRows(items) {
  return `<div style="display:grid;gap:14px">${items.map((it) => {
    const tot = it.parts.reduce((a, p) => a + p.value, 0) || 1;
    return `<div><div class="row spread small"><b>${esc(it.label)}</b><span class="muted">${esc(it.right || "")}</span></div>
      <div style="display:flex;height:12px;border-radius:99px;overflow:hidden;background:var(--border);margin-top:6px">${it.parts.filter((p) => p.value > 0).map((p) =>
        `<i style="width:${(p.value / tot) * 100}%;background:${p.color}" data-tip="${tipHtml(it.label, `${p.name}: ${p.value}`)}"></i>`).join("")}</div></div>`;
  }).join("")}</div>`;
}

export function donut({ segments, big, small }) {
  const total = segments.reduce((a, s) => a + s.value, 0);
  const R = 62, C = 2 * Math.PI * R;
  let off = 0, arcs = "";
  if (!total) arcs = `<circle cx="80" cy="80" r="${R}" fill="none" stroke-width="20" style="stroke:var(--border)"/>`;
  segments.forEach((s) => {
    if (!s.value) return;
    const len = (s.value / total) * C;
    arcs += `<circle cx="80" cy="80" r="${R}" fill="none" stroke-width="20" style="stroke:${s.color}" stroke-dasharray="${Math.max(len - 2, 0.5)} ${C}" stroke-dashoffset="${-off}" transform="rotate(-90 80 80)" data-tip="${tipHtml(s.label, `${s.value} (${((s.value / total) * 100).toFixed(0)}%)`)}"/>`;
    off += len;
  });
  const svg = `<svg viewBox="0 0 160 160" class="chart" role="img" aria-label="Donut chart">${arcs}<text x="80" y="82" text-anchor="middle" style="fill:var(--text);font-size:26px;font-weight:700">${esc(big)}</text><text x="80" y="100" text-anchor="middle">${esc(small || "")}</text></svg>`;
  const leg = `<div style="display:grid;gap:9px;font-size:13px">${segments.map((s) => `<div class="row" style="gap:9px"><i style="width:11px;height:11px;border-radius:3px;background:${s.color};display:inline-block"></i><span>${esc(s.label)}</span><b style="margin-left:auto;padding-left:14px">${s.value}</b></div>`).join("")}</div>`;
  return `<div class="donut-wrap">${svg}${leg}</div>`;
}

export function sparkline(points, color = "var(--c1)", w = 120, h = 34) {
  if (!points || points.length < 2) return `<svg width="${w}" height="${h}"></svg>`;
  const vals = points.map((p) => p.value), mn = Math.min(...vals), mx = Math.max(...vals), span = mx - mn || 1;
  const d = vals.map((v, i) => `${i ? "L" : "M"}${(i / (vals.length - 1)) * (w - 4) + 2},${h - 4 - ((v - mn) / span) * (h - 8)}`).join("");
  return `<svg width="${w}" height="${h}" viewBox="0 0 ${w} ${h}"><path d="${d}" fill="none" style="stroke:${color}" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/></svg>`;
}
