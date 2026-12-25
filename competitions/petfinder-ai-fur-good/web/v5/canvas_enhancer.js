// canvas_enhancer.js — PetFinder.my "AI Fur Good" v5 one-tap photo enhancer + smart crop.
// Pure pixel-buffer math: no DOM, no window, no network. Works unchanged inside the
// same-origin module Worker (canvas_enhancer_worker.js) and directly under Node.js tests.
// An "image" is { width, height, data } with data = RGBA Uint8ClampedArray (ImageData-compatible).
// Academic competition entry (luohu-arch/petfinder-ai-fur-good). MIT.

export const PRIVACY = Object.freeze({
  badgeKey: "privacy.badge",
  badgeText: "Photos never leave your phone",
  detailKey: "privacy.detail",
  network: "none", // zero outbound network calls anywhere in this module
  exif: "stripped by canvas re-encode (incl. GPS)",
  storage: "none", // pixel buffers live in memory only
});

export const PARAMS = Object.freeze({
  maxPixels: 16777216, // 16.7 MP hard cap (iOS Safari canvas limit) — fail closed above this
  workingLongEdge: 2048,
  workingLongEdgeLowMemory: 1600,
  analysisLongEdge: 512,
  saliencyLongEdge: 128,
  exposure: Object.freeze({ pLow: 0.005, pHigh: 0.995, loMax: 40, hiMin: 200, gammaMin: 0.75, gammaMax: 1.35, alpha: 0.8 }),
  whiteBalance: Object.freeze({ gainMin: 0.85, gainMax: 1.18, blendToOne: 0.6, yMin: 0.15, yMax: 0.9, satMax: 0.35, minFraction: 0.02, warmthDefault: 3 }),
  clahe: Object.freeze({ tiles: 8, bins: 64, clip: 2.0, strength: 0.35, ratioMin: 0.6, ratioMax: 1.6 }),
  unsharp: Object.freeze({ sigma: 1.2, amount: 0.5, threshold: 3, halo: 24, sigmaMin: 0.8, sigmaMax: 2.5 }),
  strengthDefault: 70,
  cropPresets: Object.freeze({ "1:1": [1, 1], "4:5": [4, 5], "9:16": [9, 16] }),
});

const clamp = (v, lo, hi) => (v < lo ? lo : v > hi ? hi : v);
const clamp255 = (v) => (v < 0 ? 0 : v > 255 ? 255 : Math.round(v));
const luma = (r, g, b) => 0.2126 * r + 0.7152 * g + 0.0722 * b;

/* ----------------------------- RAM guard ----------------------------- */

/** Throws RangeError for non-integer / non-positive dimensions or anything above the 16.7 MP cap. */
export function assertWithinPixelCap(width, height, maxPixels = PARAMS.maxPixels) {
  if (!Number.isSafeInteger(width) || !Number.isSafeInteger(height) || width <= 0 || height <= 0) {
    throw new RangeError(`invalid image dimensions ${width}x${height}`);
  }
  if (width * height > maxPixels) {
    throw new RangeError(`image ${width}x${height} exceeds ${maxPixels} px hard cap (fail-closed)`);
  }
  return true;
}

/** Validates an ImageData-like buffer before any allocation. Dimensions are checked before data. */
export function validateImageBuffer(img, maxPixels = PARAMS.maxPixels) {
  if (!img || typeof img !== "object") throw new TypeError("image buffer required");
  assertWithinPixelCap(img.width, img.height, maxPixels);
  const d = img.data;
  if (!(d instanceof Uint8ClampedArray || d instanceof Uint8Array)) throw new TypeError("data must be Uint8ClampedArray/Uint8Array");
  if (d.length !== img.width * img.height * 4) throw new RangeError("data length must equal width*height*4");
  return true;
}

/** Working-size plan: long edge <= 2048 (1600 on low-memory phones), never upscales. */
export function planWorkingSize(width, height, { lowMemory = false, maxPixels = PARAMS.maxPixels } = {}) {
  if (!Number.isSafeInteger(width) || !Number.isSafeInteger(height) || width <= 0 || height <= 0) {
    throw new RangeError(`invalid image dimensions ${width}x${height}`);
  }
  const maxEdge = lowMemory ? PARAMS.workingLongEdgeLowMemory : PARAMS.workingLongEdge;
  const long = Math.max(width, height);
  const scale = long > maxEdge ? maxEdge / long : 1;
  const w = Math.max(1, Math.round(width * scale));
  const h = Math.max(1, Math.round(height * scale));
  assertWithinPixelCap(w, h, maxPixels);
  return { width: w, height: h, scale, maxEdge, downscaled: scale < 1, sourceOverCap: width * height > maxPixels };
}

/** Low-memory rule from the spec: deviceMemory <= 4 OR (iOS Safari AND > 12 MP). */
export function isLowMemory({ deviceMemory, iosSafari = false, megapixels = 0 } = {}) {
  return (typeof deviceMemory === "number" && deviceMemory <= 4) || (iosSafari && megapixels > 12);
}

export function createImage(width, height, fill = [0, 0, 0, 255]) {
  assertWithinPixelCap(width, height);
  const data = new Uint8ClampedArray(width * height * 4);
  for (let i = 0; i < data.length; i += 4) {
    data[i] = fill[0];
    data[i + 1] = fill[1];
    data[i + 2] = fill[2];
    data[i + 3] = fill[3];
  }
  return { width, height, data };
}

export function cloneImage(img) {
  return { width: img.width, height: img.height, data: new Uint8ClampedArray(img.data) };
}

/** Area-average downscale (deterministic, integer output). */
export function downscaleArea(img, tw, th) {
  validateImageBuffer(img);
  assertWithinPixelCap(tw, th);
  if (tw > img.width || th > img.height) throw new RangeError("downscaleArea never upscales");
  const out = new Uint8ClampedArray(tw * th * 4);
  const sx = img.width / tw;
  const sy = img.height / th;
  for (let y = 0; y < th; y++) {
    const y0 = Math.floor(y * sy);
    const y1 = Math.max(y0 + 1, Math.floor((y + 1) * sy));
    for (let x = 0; x < tw; x++) {
      const x0 = Math.floor(x * sx);
      const x1 = Math.max(x0 + 1, Math.floor((x + 1) * sx));
      let r = 0, g = 0, b = 0, a = 0, n = 0;
      for (let yy = y0; yy < y1; yy++) {
        let i = (yy * img.width + x0) * 4;
        for (let xx = x0; xx < x1; xx++, i += 4) {
          r += img.data[i];
          g += img.data[i + 1];
          b += img.data[i + 2];
          a += img.data[i + 3];
          n++;
        }
      }
      const o = (y * tw + x) * 4;
      out[o] = Math.round(r / n);
      out[o + 1] = Math.round(g / n);
      out[o + 2] = Math.round(b / n);
      out[o + 3] = Math.round(a / n);
    }
  }
  return { width: tw, height: th, data: out };
}

/* ----------------------------- exposure ----------------------------- */

export function lumaHistogram(img) {
  const hist = new Float64Array(256);
  let n = 0;
  let sum = 0;
  const d = img.data;
  for (let i = 0; i < d.length; i += 4) {
    if (d[i + 3] === 0) continue; // ignore fully transparent pixels
    const y = luma(d[i], d[i + 1], d[i + 2]);
    hist[clamp(Math.round(y), 0, 255)]++;
    sum += y;
    n++;
  }
  return { hist, count: n, mean: n ? sum / n : 0 };
}

/** Smallest bin v with cumulative share >= p. */
export function histPercentile(hist, count, p) {
  if (!count) return 0;
  const target = p * count;
  let c = 0;
  for (let v = 0; v < 256; v++) {
    c += hist[v];
    if (c >= target) return v;
  }
  return 255;
}

/**
 * 0.5 / 99.5 percentile stretch with clipping guards lo = min(p_low, 40), hi = max(p_high, 200),
 * midtone gamma (mean -> 0.5, clamped [0.75, 1.35]) and alpha blend, merged into one 256-entry LUT.
 * Spec erratum fixed here: the exponent applied is gamma itself (m^gamma = 0.5), not 1/gamma,
 * otherwise dark photos would get darker.
 */
export function autoExposureLut(img, opts = {}) {
  const P = { ...PARAMS.exposure, ...opts };
  const { hist, count, mean } = lumaHistogram(img);
  const identity = new Uint8Array(256).map((_, i) => i);
  if (!count) return { lut: identity, lo: 0, hi: 255, gamma: 1, skipped: true, reason: "no_opaque_pixels" };
  const lo = Math.min(histPercentile(hist, count, P.pLow), P.loMax);
  const hi = Math.max(histPercentile(hist, count, P.pHigh), P.hiMin);
  const span = hi - lo; // >= 160 by construction (hi >= 200, lo <= 40) -> never divides by zero
  const m0 = mean / 255;
  if (span > 235 && m0 >= 0.42 && m0 <= 0.58) {
    return { lut: identity, lo, hi, gamma: 1, skipped: true, reason: "already_well_exposed" };
  }
  const stretch = (v) => clamp(((v - lo) * 255) / span, 0, 255);
  let sm = 0;
  for (let v = 0; v < 256; v++) sm += hist[v] * stretch(v);
  const m = sm / count / 255;
  let gamma = 1;
  if (m > 0 && m < 1) gamma = clamp(Math.log(0.5) / Math.log(m), P.gammaMin, P.gammaMax);
  const lut = new Uint8Array(256);
  for (let v = 0; v < 256; v++) {
    const full = 255 * Math.pow(stretch(v) / 255, gamma);
    lut[v] = clamp255(v + P.alpha * (full - v));
  }
  return { lut, lo, hi, gamma, skipped: false, reason: null };
}

/* --------------------------- white balance --------------------------- */

/** Gray-world gains on near-neutral mid-tone pixels; each gain clamped to [0.85, 1.18] then blended 0.6 toward 1. */
export function grayWorldGains(img, opts = {}) {
  const P = { ...PARAMS.whiteBalance, ...opts };
  const d = img.data;
  let r = 0, g = 0, b = 0, n = 0, total = 0;
  for (let i = 0; i < d.length; i += 4) {
    if (d[i + 3] === 0) continue;
    total++;
    const R = d[i], G = d[i + 1], B = d[i + 2];
    const y = luma(R, G, B) / 255;
    if (y < P.yMin || y > P.yMax) continue;
    const mx = Math.max(R, G, B);
    const mn = Math.min(R, G, B);
    const sat = mx === 0 ? 0 : (mx - mn) / mx;
    if (sat >= P.satMax) continue;
    r += R; g += G; b += B; n++;
  }
  if (!total || n < P.minFraction * total || r <= 0 || g <= 0 || b <= 0) {
    return { gains: [1, 1, 1], rawGains: [1, 1, 1], sampled: n, skipped: true };
  }
  const mr = r / n, mg = g / n, mb = b / n;
  const gray = (mr + mg + mb) / 3;
  const raw = [gray / mr, gray / mg, gray / mb].map((x) => clamp(x, P.gainMin, P.gainMax));
  const gains = raw.map((x) => x + P.blendToOne * (1 - x));
  return { gains, rawGains: raw, sampled: n, skipped: false };
}

/** Warmth knob -10..+10: R *= 1 + 0.01w, B *= 1 - 0.01w, G unchanged. */
export function warmthMultipliers(warmth = PARAMS.whiteBalance.warmthDefault) {
  const w = clamp(Number.isFinite(warmth) ? warmth : 0, -10, 10);
  return [1 + 0.01 * w, 1, 1 - 0.01 * w];
}

/** Merge exposure LUT + WB gains + warmth into three per-channel LUTs (one pass over pixels). */
export function buildChannelLuts(expLut, gains = [1, 1, 1], warmth = 0) {
  const wm = warmthMultipliers(warmth);
  return [0, 1, 2].map((c) => {
    const lut = new Uint8Array(256);
    for (let v = 0; v < 256; v++) lut[v] = clamp255(expLut[v] * gains[c] * wm[c]);
    return lut;
  });
}

export function applyChannelLuts(img, luts) {
  const out = cloneImage(img);
  const d = out.data;
  for (let i = 0; i < d.length; i += 4) {
    d[i] = luts[0][d[i]];
    d[i + 1] = luts[1][d[i + 1]];
    d[i + 2] = luts[2][d[i + 2]];
  }
  return out;
}

/* ----------------------------- CLAHE-lite ----------------------------- */

/** 8x8-tile, 64-bin, clip 2.0 CLAHE on luminance; RGB scaled by Y'/Y clamped [0.6, 1.6]. */
export function claheLite(img, opts = {}) {
  const P = { ...PARAMS.clahe, ...opts };
  const { width: W, height: H } = img;
  const tx = Math.max(1, Math.min(P.tiles, W));
  const ty = Math.max(1, Math.min(P.tiles, H));
  const bins = P.bins;
  const d = img.data;
  const Y = new Float32Array(W * H);
  for (let p = 0, i = 0; p < W * H; p++, i += 4) Y[p] = luma(d[i], d[i + 1], d[i + 2]);
  const binOf = (y) => Math.min(bins - 1, Math.floor((y * bins) / 256));
  const maps = new Array(tx * ty);
  for (let j = 0; j < ty; j++) {
    const y0 = Math.floor((j * H) / ty), y1 = Math.floor(((j + 1) * H) / ty);
    for (let i = 0; i < tx; i++) {
      const x0 = Math.floor((i * W) / tx), x1 = Math.floor(((i + 1) * W) / tx);
      const hist = new Float64Array(bins);
      let n = 0;
      for (let y = y0; y < y1; y++) for (let x = x0; x < x1; x++) { hist[binOf(Y[y * W + x])]++; n++; }
      const limit = (P.clip * n) / bins;
      let excess = 0;
      for (let b = 0; b < bins; b++) if (hist[b] > limit) { excess += hist[b] - limit; hist[b] = limit; }
      const add = excess / bins; // excess redistributed uniformly
      const map = new Float32Array(bins);
      let c = 0;
      for (let b = 0; b < bins; b++) { c += hist[b] + add; map[b] = n ? (c / n) * 255 : (b * 255) / (bins - 1); }
      maps[j * tx + i] = map;
    }
  }
  const out = cloneImage(img);
  const o = out.data;
  const tileW = W / tx, tileH = H / ty;
  for (let y = 0; y < H; y++) {
    const gy = clamp((y + 0.5) / tileH - 0.5, 0, ty - 1);
    const j0 = Math.floor(gy), j1 = Math.min(ty - 1, j0 + 1), fy = gy - j0;
    for (let x = 0; x < W; x++) {
      const gx = clamp((x + 0.5) / tileW - 0.5, 0, tx - 1);
      const i0 = Math.floor(gx), i1 = Math.min(tx - 1, i0 + 1), fx = gx - i0;
      const p = y * W + x;
      const yv = Y[p];
      const b = binOf(yv);
      const top = maps[j0 * tx + i0][b] * (1 - fx) + maps[j0 * tx + i1][b] * fx;
      const bot = maps[j1 * tx + i0][b] * (1 - fx) + maps[j1 * tx + i1][b] * fx;
      const mapped = top * (1 - fy) + bot * fy;
      const y2 = yv + P.strength * (mapped - yv);
      const r = yv < 1 ? 1 : clamp(y2 / yv, P.ratioMin, P.ratioMax);
      const k = p * 4;
      o[k] = clamp255(d[k] * r);
      o[k + 1] = clamp255(d[k + 1] * r);
      o[k + 2] = clamp255(d[k + 2] * r);
    }
  }
  return out;
}

/* ----------------------------- unsharp mask ----------------------------- */

function boxBlur1D(src, dst, W, H, r, horizontal) {
  const n = horizontal ? W : H;
  const lines = horizontal ? H : W;
  const norm = 1 / (2 * r + 1);
  for (let l = 0; l < lines; l++) {
    const at = (k) => (horizontal ? l * W + clamp(k, 0, n - 1) : clamp(k, 0, n - 1) * W + l);
    let acc = 0;
    for (let k = -r; k <= r; k++) acc += src[at(k)];
    for (let k = 0; k < n; k++) {
      dst[horizontal ? l * W + k : k * W + l] = acc * norm;
      acc += src[at(k + r + 1)] - src[at(k - r)];
    }
  }
}

/** Gaussian approximation: 3 passes of separable box blur (edge-clamped). */
export function gaussianApprox(plane, W, H, sigma) {
  const passes = 3;
  const ideal = Math.sqrt((12 * sigma * sigma) / passes + 1);
  const r = Math.max(1, Math.round((ideal - 1) / 2));
  let a = Float32Array.from(plane);
  let b = new Float32Array(plane.length);
  for (let p = 0; p < passes; p++) {
    boxBlur1D(a, b, W, H, r, true);
    boxBlur1D(b, a, W, H, r, false);
  }
  return a;
}

export function sigmaForLongEdge(longEdge) {
  const P = PARAMS.unsharp;
  return clamp(1.2 * (longEdge / 1080), P.sigmaMin, P.sigmaMax);
}

/** Luminance unsharp mask: sigma 1.2, amount 0.5, threshold 3/255, per-pixel delta clamped to +/-24 (halo guard). */
export function unsharpMask(img, opts = {}) {
  const P = { ...PARAMS.unsharp, ...opts };
  const { width: W, height: H, data: d } = img;
  const Y = new Float32Array(W * H);
  for (let p = 0, i = 0; p < W * H; p++, i += 4) Y[p] = luma(d[i], d[i + 1], d[i + 2]);
  const B = gaussianApprox(Y, W, H, P.sigma);
  const out = cloneImage(img);
  const o = out.data;
  let maxDelta = 0;
  for (let p = 0, i = 0; p < W * H; p++, i += 4) {
    const diff = Y[p] - B[p];
    if (Math.abs(diff) < P.threshold) continue;
    const delta = clamp(P.amount * diff, -P.halo, P.halo);
    if (Math.abs(delta) > maxDelta) maxDelta = Math.abs(delta);
    o[i] = clamp255(d[i] + delta);
    o[i + 1] = clamp255(d[i + 1] + delta);
    o[i + 2] = clamp255(d[i + 2] + delta);
  }
  out.maxDelta = maxDelta;
  return out;
}

/* ----------------------------- pipeline ----------------------------- */

/** Strength slider: out = orig + (enh - orig) * s/100 (cheap lerp, no re-run). */
export function blendStrength(orig, enh, strength = PARAMS.strengthDefault) {
  const s = clamp(Number.isFinite(strength) ? strength : PARAMS.strengthDefault, 0, 100) / 100;
  const out = cloneImage(orig);
  const o = out.data, a = orig.data, e = enh.data;
  for (let i = 0; i < o.length; i += 4) {
    o[i] = clamp255(a[i] + (e[i] - a[i]) * s);
    o[i + 1] = clamp255(a[i + 1] + (e[i + 1] - a[i + 1]) * s);
    o[i + 2] = clamp255(a[i + 2] + (e[i + 2] - a[i + 2]) * s);
  }
  return out;
}

/**
 * Full one-tap pipeline: auto_exposure -> white_balance_warmth -> clahe_lite -> unsharp_mask -> strength_blend.
 * Fail-closed: rejects buffers above the 16.7 MP cap or with a long edge above maxLongEdge (default 4096).
 * Returns { image, enhanced, report }; `enhanced` is the 100% buffer reused by the strength slider.
 */
export function enhance(img, opts = {}) {
  validateImageBuffer(img);
  const maxLongEdge = opts.maxLongEdge || 4096;
  if (Math.max(img.width, img.height) > maxLongEdge) throw new RangeError(`long edge exceeds ${maxLongEdge} px; downscale first (planWorkingSize)`);
  const warmth = opts.warmth === undefined ? PARAMS.whiteBalance.warmthDefault : opts.warmth;
  const exp = autoExposureLut(img);
  const wb = grayWorldGains(img);
  const luts = buildChannelLuts(exp.lut, wb.gains, warmth);
  let work = applyChannelLuts(img, luts);
  work = claheLite(work);
  const sigma = opts.sigma || PARAMS.unsharp.sigma;
  const sharp = unsharpMask(work, { sigma });
  const enhanced = { width: sharp.width, height: sharp.height, data: sharp.data };
  const strength = opts.strength === undefined ? PARAMS.strengthDefault : opts.strength;
  const image = blendStrength(img, enhanced, strength);
  return {
    image,
    enhanced,
    report: {
      exposure: { lo: exp.lo, hi: exp.hi, gamma: exp.gamma, skipped: exp.skipped, reason: exp.reason },
      whiteBalance: { gains: wb.gains, rawGains: wb.rawGains, skipped: wb.skipped, warmth },
      unsharp: { sigma, maxDelta: sharp.maxDelta },
      strength,
      noticeKey: exp.skipped && exp.reason === "already_well_exposed" ? "enhance.skipped_flat" : "enhance.done",
    },
  };
}

/** FNV-1a 32-bit digest of a buffer — determinism checks without crypto deps. */
export function fnv1a32(bytes) {
  let h = 0x811c9dc5;
  for (let i = 0; i < bytes.length; i++) {
    h ^= bytes[i];
    h = Math.imul(h, 0x01000193) >>> 0;
  }
  return h.toString(16).padStart(8, "0");
}

/* ----------------------------- smart crop ----------------------------- */

/** Saliency map on a <=128 px thumbnail (contrast-vs-blur + Sobel + saturation) x centre prior, 4% border x0.5. */
export function saliencyMap(img, longEdge = PARAMS.saliencyLongEdge) {
  validateImageBuffer(img);
  const long = Math.max(img.width, img.height);
  let th = img;
  if (long > longEdge) {
    const s = longEdge / long;
    th = downscaleArea(img, Math.max(1, Math.round(img.width * s)), Math.max(1, Math.round(img.height * s)));
  }
  const { width: W, height: H, data: d } = th;
  const N = W * H;
  const Y = new Float32Array(N), Sat = new Float32Array(N);
  for (let p = 0, i = 0; p < N; p++, i += 4) {
    Y[p] = luma(d[i], d[i + 1], d[i + 2]) / 255;
    const mx = Math.max(d[i], d[i + 1], d[i + 2]), mn = Math.min(d[i], d[i + 1], d[i + 2]);
    Sat[p] = mx === 0 ? 0 : (mx - mn) / mx;
  }
  const blur = gaussianApprox(Y, W, H, Math.max(1, 0.12 * Math.max(W, H)));
  const sob = new Float32Array(N);
  let sobMax = 0;
  const at = (x, y) => Y[clamp(y, 0, H - 1) * W + clamp(x, 0, W - 1)];
  for (let y = 0; y < H; y++) for (let x = 0; x < W; x++) {
    const gx = at(x + 1, y - 1) + 2 * at(x + 1, y) + at(x + 1, y + 1) - at(x - 1, y - 1) - 2 * at(x - 1, y) - at(x - 1, y + 1);
    const gy = at(x - 1, y + 1) + 2 * at(x, y + 1) + at(x + 1, y + 1) - at(x - 1, y - 1) - 2 * at(x, y - 1) - at(x + 1, y - 1);
    const m = Math.sqrt(gx * gx + gy * gy);
    sob[y * W + x] = m;
    if (m > sobMax) sobMax = m;
  }
  const S = new Float64Array(N);
  const bx = Math.max(1, Math.round(0.04 * W)), by = Math.max(1, Math.round(0.04 * H));
  for (let y = 0; y < H; y++) for (let x = 0; x < W; x++) {
    const p = y * W + x;
    let s = 0.45 * Math.abs(Y[p] - blur[p]) + 0.3 * (sobMax > 0 ? sob[p] / sobMax : 0) + 0.25 * Sat[p];
    const nx = (x + 0.5) / W - 0.5, ny = (y + 0.5) / H - 0.45;
    s *= Math.exp(-(nx * nx + ny * ny) / (2 * 0.35 * 0.35));
    if (x < bx || y < by || x >= W - bx || y >= H - by) s *= 0.5;
    S[p] = s;
  }
  return { width: W, height: H, map: S, scaleX: img.width / W, scaleY: img.height / H };
}

/** Largest window of aspect a = aw/ah fitting in W x H (integer, >= 1 px). */
export function largestFittingWindow(W, H, aw, ah) {
  const a = aw / ah;
  let w, h;
  if (W / H > a) { h = H; w = Math.max(1, Math.min(W, Math.round(H * a))); }
  else { w = W; h = Math.max(1, Math.min(H, Math.round(W / a))); }
  return { w, h };
}

/**
 * Saliency smart crop. preset: "1:1" | "4:5" | "9:16" | "original" (or [aw, ah]).
 * Returns integer { x, y, w, h, score, preset } in source coordinates, always inside the image.
 * Honest label: saliency heuristic, not AI pet detection (crop.auto_note).
 */
export function smartCrop(img, preset = "1:1") {
  validateImageBuffer(img);
  const W0 = img.width, H0 = img.height;
  if (preset === "original" || preset === null) return { x: 0, y: 0, w: W0, h: H0, score: 1, preset: "original" };
  const ratio = Array.isArray(preset) ? preset : PARAMS.cropPresets[preset];
  if (!ratio || !(ratio[0] > 0) || !(ratio[1] > 0)) throw new RangeError(`unknown crop preset ${String(preset)}`);
  const sal = saliencyMap(img);
  const { width: W, height: H, map } = sal;
  const I = new Float64Array((W + 1) * (H + 1));
  for (let y = 0; y < H; y++) {
    let row = 0;
    for (let x = 0; x < W; x++) {
      row += map[y * W + x];
      I[(y + 1) * (W + 1) + x + 1] = I[y * (W + 1) + x + 1] + row;
    }
  }
  const total = I[H * (W + 1) + W];
  const sum = (x, y, w, h) => I[(y + h) * (W + 1) + x + w] - I[y * (W + 1) + x + w] - I[(y + h) * (W + 1) + x] + I[y * (W + 1) + x];
  const base = largestFittingWindow(W, H, ratio[0], ratio[1]);
  const strideX = Math.max(1, Math.round(0.02 * W)), strideY = Math.max(1, Math.round(0.02 * H));
  let best = { score: -1, x: 0, y: 0, w: base.w, h: base.h, s: 1 };
  for (const s of [1.0, 0.9, 0.8, 0.7]) {
    const w = Math.max(1, Math.round(base.w * s)), h = Math.max(1, Math.round(base.h * s));
    const xs = [], ys = [];
    for (let x = 0; x + w <= W; x += strideX) xs.push(x);
    if (xs[xs.length - 1] !== W - w) xs.push(W - w);
    for (let y = 0; y + h <= H; y += strideY) ys.push(y);
    if (ys[ys.length - 1] !== H - h) ys.push(H - h);
    for (const y of ys) for (const x of xs) {
      const sc = (total > 0 ? sum(x, y, w, h) / total : (w * h) / (W * H)) * Math.pow(s, 0.35);
      if (sc > best.score + 1e-12) best = { score: sc, x, y, w, h, s };
    }
  }
  // Map to source coordinates with exact aspect from the source-sized largest window.
  const src = largestFittingWindow(W0, H0, ratio[0], ratio[1]);
  let w = Math.max(1, Math.round(src.w * best.s));
  let h = Math.max(1, Math.round(src.h * best.s));
  w = Math.min(w, W0);
  h = Math.min(h, H0);
  let cx = (best.x + best.w / 2) * sal.scaleX;
  let cy = (best.y + best.h / 2) * sal.scaleY;
  const portrait = ratio[1] > ratio[0];
  if (portrait && total > 0) {
    // composition: saliency centroid at 42% from the top of the window
    let my = 0, mass = 0;
    for (let y = best.y; y < best.y + best.h; y++) for (let x = best.x; x < best.x + best.w; x++) {
      const v = map[y * W + x];
      my += v * (y + 0.5);
      mass += v;
    }
    if (mass > 0) cy = (my / mass) * sal.scaleY + (0.5 - 0.42) * h;
  }
  const x = clamp(Math.round(cx - w / 2), 0, W0 - w);
  const y = clamp(Math.round(cy - h / 2), 0, H0 - h);
  return { x, y, w, h, score: best.score, preset: Array.isArray(preset) ? `${ratio[0]}:${ratio[1]}` : preset };
}

/** Cover-fit a crop of aspect boxW:boxH inside a crop rect (used by poster photo boxes). */
export function coverFitRect(srcW, srcH, boxW, boxH, focus = { x: 0.5, y: 0.5 }) {
  const a = boxW / boxH;
  let w, h;
  if (srcW / srcH > a) { h = srcH; w = h * a; } else { w = srcW; h = w / a; }
  const x = clamp(focus.x * srcW - w / 2, 0, srcW - w);
  const y = clamp(focus.y * srcH - h / 2, 0, srcH - h);
  return { sx: x, sy: y, sw: w, sh: h };
}

/* ----------------------------- before/after slider ----------------------------- */

/**
 * CSP-safe split-slider state controller (no DOM, no inline style attributes).
 * The caller applies `cssVar()` via el.style.setProperty(name, value) — CSSOM is allowed under style-src 'self'.
 */
export function createSplitSlider({ initial = 50, step = 2, labelKey = "enhance.slider_label" } = {}) {
  let value = clamp(Math.round(Number.isFinite(initial) ? initial : 50), 0, 100);
  const subs = new Set();
  const emit = () => subs.forEach((fn) => fn(value));
  const api = {
    get value() { return value; },
    labelKey,
    beforeKey: "enhance.before",
    afterKey: "enhance.after",
    privacyKey: PRIVACY.badgeKey,
    privacyText: PRIVACY.badgeText,
    set(v) {
      const n = Number(v);
      const next = clamp(Math.round(Number.isFinite(n) ? n : value), 0, 100);
      if (next !== value) { value = next; emit(); }
      return value;
    },
    key(k) {
      if (k === "ArrowLeft" || k === "ArrowDown") return api.set(value - step);
      if (k === "ArrowRight" || k === "ArrowUp") return api.set(value + step);
      if (k === "Home") return api.set(0);
      if (k === "End") return api.set(100);
      return value;
    },
    pointer(clientX, left, width) {
      if (!(width > 0)) return value;
      return api.set(((clientX - left) / width) * 100);
    },
    cssVar() { return { name: "--split", value: `${value}%` }; },
    aria() { return { min: 0, max: 100, now: value, labelKey }; },
    subscribe(fn) { subs.add(fn); return () => subs.delete(fn); },
  };
  return api;
}

/* ----------------------------- same-origin worker ----------------------------- */

/**
 * Validate a worker URL: must be same-origin http(s) file — blob:, data:, javascript: and cross-origin
 * URLs are refused (CSP default-src 'self' blocks blob: workers anyway).
 */
export function assertSameOriginWorkerUrl(url, origin) {
  const u = new URL(String(url), origin);
  if (u.protocol !== "https:" && u.protocol !== "http:" && u.protocol !== "file:") throw new Error(`worker URL scheme ${u.protocol} refused`);
  if (u.protocol !== "file:" && u.origin !== new URL(origin).origin) throw new Error("cross-origin worker refused");
  return u.href;
}

/**
 * Browser helper: spin up the module worker from a real same-origin file. Returns null if Worker is
 * unavailable (caller then runs enhance() on the main thread in chunks).
 */
export function createEnhancerWorker(root = globalThis, url = new URL("./canvas_enhancer_worker.js", import.meta.url)) {
  if (!root || typeof root.Worker !== "function" || !root.location) return null;
  const href = assertSameOriginWorkerUrl(url, root.location.href);
  try {
    return new root.Worker(href, { type: "module", name: "furgood-enhance-v5" });
  } catch (_) {
    return null;
  }
}
