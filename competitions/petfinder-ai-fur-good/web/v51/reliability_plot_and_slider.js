// reliability_plot_and_slider.js — PetFinder.my "AI Fur Good" v5.1 Track D:
// (1) 10-bin reliability plot (predicted vs observed) as inline SVG with Wilson 95% whiskers, a diagonal
//     reference, an accessible <title>/<desc> and a hidden data table (spec §3.3). The bundle only needs
//     {bin_mid, mean_p, obs_rate, n} x 10 per head; no row-level data.
// (2) Canvas before/after compare slider (spec §3.2): clip at x = s*W, 2 px divider, 44x44 handle, pointer
//     capture, a mirrored <input type="range"> (5% steps, Home/End), redraw only on requestAnimationFrame from
//     two cached images, no snap animation under prefers-reduced-motion, state never persisted.
// DOM is built node by node (no HTML-string injection), no inline styles, no external refs. Pure ES module, zero deps. Academic entry, MIT.

export const PLOT_SIZE = 320;
export const PAD = 36;
export const N_BINS = 10;
export const SLIDER_STEP = 0.05;
export const HANDLE_PX = 44;
export const DIVIDER_PX = 2;

const isNum = (x) => typeof x === "number" && Number.isFinite(x);
const clamp01 = (x) => (x < 0 ? 0 : x > 1 ? 1 : x);

/* ------------------------------ reliability bins ------------------------------ */

/** Wilson 95% interval for k successes out of n. */
export function wilson95(k, n) {
  if (n === 0) return [0, 1];
  const z = 1.959963984540054, p = k / n, z2 = z * z, d = 1 + z2 / n;
  const c = (p + z2 / (2 * n)) / d, h = (z * Math.sqrt((p * (1 - p)) / n + z2 / (4 * n * n))) / d;
  return [clamp01(c - h), clamp01(c + h)];
}

/** 10 equal-width bins [0,0.1) ... [0.9,1.0] from predictions p and 0/1 labels y. */
export function binsFromPredictions(p, y, nBins = N_BINS) {
  if (!Array.isArray(p) && !ArrayBuffer.isView(p)) throw new TypeError("p must be an array");
  if (p.length !== y.length) throw new RangeError("p and y must have equal length");
  const s = new Float64Array(nBins), k = new Float64Array(nBins), n = new Int32Array(nBins);
  for (let i = 0; i < p.length; i++) {
    const pi = p[i], yi = y[i];
    if (!isNum(pi) || pi < 0 || pi > 1) throw new RangeError("p must be finite in [0,1]");
    if (yi !== 0 && yi !== 1) throw new RangeError("y must be 0/1");
    const b = Math.min(nBins - 1, Math.floor(pi * nBins));
    s[b] += pi; k[b] += yi; n[b]++;
  }
  return Array.from({ length: nBins }, (_, b) => ({ bin_mid: (b + 0.5) / nBins, mean_p: n[b] ? s[b] / n[b] : null, obs_rate: n[b] ? k[b] / n[b] : null, n: n[b] }));
}

/** Validate stored bins: exactly 10, finite values in [0,1] (or null for an empty bin), integer n >= 0. */
export function validateBins(bins) {
  const errors = [];
  if (!Array.isArray(bins) || bins.length !== N_BINS) return { ok: false, errors: ["need exactly 10 bins"] };
  bins.forEach((b, i) => {
    if (!b || typeof b !== "object") { errors.push(`bin ${i}: object`); return; }
    if (!Number.isSafeInteger(b.n) || b.n < 0) errors.push(`bin ${i}: n`);
    if (!isNum(b.bin_mid) || Math.abs(b.bin_mid - (i + 0.5) / N_BINS) > 1e-9) errors.push(`bin ${i}: bin_mid`);
    for (const f of ["mean_p", "obs_rate"]) {
      if (b.n === 0 ? b[f] !== null : !(isNum(b[f]) && b[f] >= 0 && b[f] <= 1)) errors.push(`bin ${i}: ${f}`);
    }
    if (b.n > 0 && isNum(b.mean_p) && (b.mean_p < i / N_BINS - 1e-12 || b.mean_p > (i + 1) / N_BINS + 1e-12)) errors.push(`bin ${i}: mean_p outside its bin`);
  });
  return { ok: errors.length === 0, errors };
}

/** Expected calibration error from bins (n-weighted |mean_p - obs_rate|). */
export function eceFromBins(bins) {
  let N = 0, s = 0;
  for (const b of bins) if (b.n > 0) { N += b.n; s += b.n * Math.abs(b.mean_p - b.obs_rate); }
  return N ? s / N : 0;
}

/* ------------------------------ SVG model ------------------------------ */

let RELIABILITY_SEQ = 0; // unique default title/desc ids so several plots can share one page

const fmt = (x, d = 1) => Number(x.toFixed(d));
export function escapeXml(s) {
  return String(s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
}

/**
 * Pure plot model. opts: { t(key, vars) -> string, slope, ece, size = 320 }. slope/ece are the sealed headline
 * numbers (rendered with 2 / 3 decimals); when absent the bins' own ECE is used and slope shows "n/a".
 * Returns { size, title, desc, caption, nodes: [{tag, attrs, text?}], table: {caption, header, rows} }.
 */
export function buildReliabilityModel(bins, opts = {}) {
  const v = validateBins(bins);
  if (!v.ok) throw new RangeError("invalid bins: " + v.errors.join("; "));
  const size = opts.size || PLOT_SIZE;
  if (!Number.isSafeInteger(size) || size < 160 || size > 1024) throw new RangeError("size 160..1024");
  const t = typeof opts.t === "function" ? opts.t : (k) => k;
  const pad = PAD, span = size - 2 * pad;
  const X = (p) => fmt(pad + clamp01(p) * span);
  const Y = (p) => fmt(size - pad - clamp01(p) * span);
  if (opts.ece !== undefined && opts.ece !== null && !(isNum(opts.ece) && opts.ece >= 0 && opts.ece <= 1)) throw new RangeError("ece must be finite in [0,1]");
  if (opts.idBase !== undefined && !(typeof opts.idBase === "string" && /^[A-Za-z][A-Za-z0-9_-]{0,40}$/.test(opts.idBase))) throw new RangeError("idBase must be a simple id");
  const idBase = opts.idBase || "rel-" + ++RELIABILITY_SEQ;
  const ece = isNum(opts.ece) ? opts.ece : eceFromBins(bins);
  const slope = isNum(opts.slope) ? opts.slope.toFixed(2) : "n/a";
  const caption = t("v51.rel_caption", { slope, ece: ece.toFixed(3) });
  const title = t("v51.rel_title");
  const maxN = Math.max(1, ...bins.map((b) => b.n));
  const nodes = [
    { tag: "rect", attrs: { x: pad, y: pad, width: span, height: span, class: "rel-frame" } },
    { tag: "line", attrs: { x1: X(0), y1: Y(0), x2: X(1), y2: Y(1), class: "rel-diagonal" } },
  ];
  for (let i = 0; i <= 10; i += 5) {
    nodes.push({ tag: "text", attrs: { x: X(i / 10), y: size - pad + 16, class: "rel-tick" }, text: (i / 10).toFixed(1) });
    nodes.push({ tag: "text", attrs: { x: pad - 6, y: Y(i / 10) + 4, class: "rel-tick rel-tick-y" }, text: (i / 10).toFixed(1) });
  }
  const rows = [];
  for (const b of bins) {
    if (b.n === 0) { rows.push([b.bin_mid.toFixed(2), "-", "-", "0"]); continue; }
    const [lo, hi] = wilson95(Math.round(b.obs_rate * b.n), b.n);
    nodes.push({ tag: "line", attrs: { x1: X(b.mean_p), y1: Y(lo), x2: X(b.mean_p), y2: Y(hi), class: "rel-whisker" } });
    const r = fmt(2 + 6 * Math.sqrt(b.n / maxN));
    nodes.push({ tag: "circle", attrs: { cx: X(b.mean_p), cy: Y(b.obs_rate), r, class: "rel-dot" } });
    rows.push([b.bin_mid.toFixed(2), b.mean_p.toFixed(3), b.obs_rate.toFixed(3), String(b.n)]);
  }
  return {
    size,
    titleId: idBase + "-title",
    descId: idBase + "-desc",
    title,
    desc: caption,
    caption,
    nodes,
    table: { caption: title, header: ["bin", "mean_p", "obs_rate", "n"], rows },
  };
}

/** Serialise a model to a standalone SVG string (escaped; no scripts, no external references). */
export function renderReliabilitySvg(model) {
  const attrs = (a) => Object.entries(a).map(([k, v]) => ` ${k}="${escapeXml(v)}"`).join("");
  const body = model.nodes.map((n) => (n.text === undefined ? `<${n.tag}${attrs(n.attrs)}/>` : `<${n.tag}${attrs(n.attrs)}>${escapeXml(n.text)}</${n.tag}>`)).join("");
  return `<svg xmlns="http://www.w3.org/2000/svg" role="img" aria-labelledby="${escapeXml(model.titleId)} ${escapeXml(model.descId)}" viewBox="0 0 ${model.size} ${model.size}" width="${model.size}" height="${model.size}"><title id="${escapeXml(model.titleId)}">${escapeXml(model.title)}</title><desc id="${escapeXml(model.descId)}">${escapeXml(model.desc)}</desc>${body}</svg>`;
}

/** DOM mount via createElementNS / textContent (CSP-safe). Also appends the visually-hidden data table. */
export function mountReliabilityPlot(container, model, doc = globalThis.document) {
  const NS = "http://www.w3.org/2000/svg";
  const svg = doc.createElementNS(NS, "svg");
  svg.setAttribute("viewBox", `0 0 ${model.size} ${model.size}`);
  svg.setAttribute("width", String(model.size));
  svg.setAttribute("height", String(model.size));
  svg.setAttribute("role", "img");
  svg.setAttribute("aria-labelledby", model.titleId + " " + model.descId);
  const title = doc.createElementNS(NS, "title"); title.setAttribute("id", model.titleId); title.textContent = model.title; svg.appendChild(title);
  const desc = doc.createElementNS(NS, "desc"); desc.setAttribute("id", model.descId); desc.textContent = model.desc; svg.appendChild(desc);
  for (const n of model.nodes) {
    const el = doc.createElementNS(NS, n.tag);
    for (const [k, v] of Object.entries(n.attrs)) el.setAttribute(k, String(v));
    if (n.text !== undefined) el.textContent = n.text;
    svg.appendChild(el);
  }
  const table = doc.createElement("table");
  table.setAttribute("class", "visually-hidden");
  const cap = doc.createElement("caption"); cap.textContent = model.table.caption; table.appendChild(cap);
  for (const row of [model.table.header, ...model.table.rows]) {
    const tr = doc.createElement("tr");
    for (const cell of row) { const td = doc.createElement(row === model.table.header ? "th" : "td"); td.textContent = cell; tr.appendChild(td); }
    table.appendChild(tr);
  }
  const figcap = doc.createElement("p"); figcap.setAttribute("class", "rel-caption"); figcap.textContent = model.caption;
  container.appendChild(svg); container.appendChild(figcap); container.appendChild(table);
  return { svg, table, caption: figcap };
}

/* ------------------------------ before/after slider ------------------------------ */

/** Pure geometry for split s in [0,1] on a W x H canvas: divider rect and 44x44 handle, all inside bounds. */
export function sliderGeometry(s, W, H) {
  if (!isNum(s)) throw new RangeError("s must be finite");
  if (!Number.isSafeInteger(W) || !Number.isSafeInteger(H) || W < HANDLE_PX || H < HANDLE_PX) throw new RangeError("canvas must be at least 44x44");
  const sc = clamp01(s);
  const x = Math.round(sc * W);
  const dx = Math.min(Math.max(x - DIVIDER_PX / 2, 0), W - DIVIDER_PX);
  const hx = Math.min(Math.max(x - HANDLE_PX / 2, 0), W - HANDLE_PX);
  const hy = Math.round((H - HANDLE_PX) / 2);
  return { s: sc, clipX: x, divider: { x: dx, y: 0, w: DIVIDER_PX, h: H }, handle: { x: hx, y: hy, w: HANDLE_PX, h: HANDLE_PX } };
}

/** Keyboard: ArrowLeft/Down -5%, ArrowRight/Up +5%, Home 0, End 1; returns the new s or null if not handled. */
export function keyToSplit(key, s) {
  if (!isNum(s)) return null;
  const step = (d) => clamp01(Math.round((s + d) * 100) / 100);
  if (key === "ArrowLeft" || key === "ArrowDown") return step(-SLIDER_STEP);
  if (key === "ArrowRight" || key === "ArrowUp") return step(SLIDER_STEP);
  if (key === "Home") return 0;
  if (key === "End") return 1;
  return null;
}

/**
 * Controller. deps: { canvas (2D, width/height), before, after (cached ImageBitmap/canvas), range (optional
 * <input type=range>), label (localised aria-label, from v51.slider_label), raf, reducedMotion, onChange }.
 * Redraws at most once per animation frame and never re-runs enhancement. Returns { set, get, draw,
 * onPointerDown/Move/Up, onKey, destroy, frames }.
 */
export function createCompareSlider({ canvas, before, after, range = null, label = "", raf, reducedMotion = false, onChange } = {}) {
  if (!canvas || typeof canvas.getContext !== "function") throw new TypeError("canvas required");
  const ctx = canvas.getContext("2d");
  const schedule = typeof raf === "function" ? raf : (globalThis.requestAnimationFrame ? (f) => globalThis.requestAnimationFrame(f) : (f) => f());
  let s = 0.5, pending = false, dragging = false, frames = 0, pointerId = null;
  if (range) {
    range.setAttribute("type", "range"); range.setAttribute("min", "0"); range.setAttribute("max", "100"); range.setAttribute("step", "5");
    range.setAttribute("aria-label", label); range.value = "50";
  }
  function draw() {
    pending = false;
    frames++;
    const W = canvas.width, H = canvas.height;
    const g = sliderGeometry(s, W, H);
    ctx.drawImage(after, 0, 0, W, H);
    ctx.save();
    ctx.beginPath(); ctx.rect(0, 0, g.clipX, H); ctx.clip();
    ctx.drawImage(before, 0, 0, W, H);
    ctx.restore();
    ctx.fillStyle = "#ffffff";
    ctx.fillRect(g.divider.x, g.divider.y, g.divider.w, g.divider.h);
    ctx.fillRect(g.handle.x, g.handle.y, g.handle.w, g.handle.h);
    return g;
  }
  function request() { if (!pending) { pending = true; schedule(draw); } }
  function set(v, { animate = false } = {}) {
    if (!isNum(v)) return s;
    s = clamp01(v);
    if (range) range.value = String(Math.round(s * 100));
    if (typeof onChange === "function") onChange(s, { animate: animate && !reducedMotion });
    request();
    return s;
  }
  function xToSplit(clientX) {
    const r = typeof canvas.getBoundingClientRect === "function" ? canvas.getBoundingClientRect() : { left: 0, width: canvas.width };
    return r.width > 0 ? (clientX - r.left) / r.width : s;
  }
  function onPointerDown(ev) {
    dragging = true; pointerId = ev.pointerId;
    if (typeof canvas.setPointerCapture === "function") canvas.setPointerCapture(ev.pointerId);
    set(xToSplit(ev.clientX));
  }
  function onPointerMove(ev) { if (dragging && ev.pointerId === pointerId) set(xToSplit(ev.clientX)); }
  function onPointerUp(ev) {
    if (!dragging) return;
    dragging = false;
    if (typeof canvas.releasePointerCapture === "function") canvas.releasePointerCapture(ev.pointerId);
    pointerId = null;
  }
  function onKey(ev) { const v = keyToSplit(ev.key, s); if (v === null) return false; if (ev.preventDefault) ev.preventDefault(); set(v); return true; }
  function onRange() { if (range) set(Number(range.value) / 100); }
  const listeners = [["pointerdown", onPointerDown], ["pointermove", onPointerMove], ["pointerup", onPointerUp], ["pointercancel", onPointerUp], ["keydown", onKey]];
  if (typeof canvas.addEventListener === "function") for (const [e, f] of listeners) canvas.addEventListener(e, f);
  if (range && typeof range.addEventListener === "function") range.addEventListener("input", onRange);
  request();
  return {
    set, get: () => s, draw, onPointerDown, onPointerMove, onPointerUp, onKey, onRange,
    frames: () => frames,
    persisted: false,
    destroy() {
      if (typeof canvas.removeEventListener === "function") for (const [e, f] of listeners) canvas.removeEventListener(e, f);
      if (range && typeof range.removeEventListener === "function") range.removeEventListener("input", onRange);
    },
  };
}
