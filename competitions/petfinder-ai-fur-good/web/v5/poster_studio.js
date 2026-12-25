// poster_studio.js — PetFinder.my "AI Fur Good" v5 social poster studio.
// 5 templates (IG square / IG portrait / WA status / WA chat card / TikTok vertical) x
// 2 variants (adoption / rm_sponsorship) x 3 locales (en / ms / zh-Hans).
// Pure layout engine (testable in Node with an approximate measurer) + Canvas 2D renderer.
// Placeholder-only QR plate: never encodes a payment (DuitNow / e-wallet / bank) payload.
// Academic competition entry (luohu-arch/petfinder-ai-fur-good). MIT.

import { translate, canvasFont, formatRmFromSen, normalizeLocale, STRINGS } from "./i18n_v5.js";

const freezeDeep = (o) => {
  Object.values(o).forEach((v) => v && typeof v === "object" && freezeDeep(v));
  return Object.freeze(o);
};

/** Exact geometry from the Item 341 spec (template id `tiktok` is exposed as `tiktok_vertical`). */
export const TEMPLATES = freezeDeep({
  ig_square: {
    id: "ig_square", labelKey: "poster.fmt_ig_square", width: 1080, height: 1080,
    safe: { left: 64, right: 64, top: 64, bottom: 64 },
    photo: { x: 0, y: 0, w: 1080, h: 700 },
    text: { x: 64, y: 724, w: 700, h: 292 },
    qr: { x: 792, y: 748, w: 224, h: 224 },
    legal: { x: 64, y: 616, w: 952, h: 96 },
    maxTextLines: null, minTextPx: null,
  },
  ig_portrait: {
    id: "ig_portrait", labelKey: "poster.fmt_ig_portrait", width: 1080, height: 1350,
    safe: { left: 80, right: 80, top: 64, bottom: 64 },
    photo: { x: 0, y: 0, w: 1080, h: 900 },
    text: { x: 80, y: 924, w: 664, h: 362 },
    qr: { x: 776, y: 1012, w: 224, h: 224 },
    legal: { x: 80, y: 816, w: 920, h: 96 },
    maxTextLines: null, minTextPx: null,
  },
  wa_status: {
    id: "wa_status", labelKey: "poster.fmt_wa_status", width: 1080, height: 1920,
    safe: { left: 64, right: 64, top: 220, bottom: 260 },
    photo: { x: 0, y: 0, w: 1080, h: 1180 },
    text: { x: 64, y: 1210, w: 952, h: 260 },
    qr: { x: 400, y: 1480, w: 280, h: 180 },
    legal: { x: 64, y: 1102, w: 952, h: 96 },
    maxTextLines: null, minTextPx: null,
  },
  wa_card: {
    id: "wa_card", labelKey: "poster.fmt_wa_card", width: 1080, height: 1080,
    safe: { left: 72, right: 72, top: 72, bottom: 72 },
    photo: { x: 0, y: 0, w: 1080, h: 640 },
    text: { x: 72, y: 664, w: 936, h: 344 },
    qr: null,
    legal: { x: 72, y: 556, w: 936, h: 96 },
    maxTextLines: 3, minTextPx: 52,
  },
  tiktok_vertical: {
    id: "tiktok_vertical", labelKey: "poster.fmt_tiktok", width: 1080, height: 1920,
    safe: { left: 60, right: 140, top: 150, bottom: 480 },
    photo: { x: 0, y: 0, w: 1080, h: 1250 },
    text: { x: 60, y: 1170, w: 880, h: 270 },
    qr: { x: 60, y: 150, w: 200, h: 200 },
    legal: { x: 60, y: 1062, w: 880, h: 96 },
    maxTextLines: null, minTextPx: null,
  },
});

export const TEMPLATE_IDS = Object.freeze(Object.keys(TEMPLATES));
export const TEMPLATE_ALIASES = Object.freeze({ tiktok: "tiktok_vertical" });
export const VARIANTS = Object.freeze(["adoption", "rm_sponsorship"]);
export const VARIANT_ALIASES = Object.freeze({ sponsorship: "rm_sponsorship", adopt: "adoption" });

export const COLOURS = freezeDeep({
  adoption: { bg: "#ffffff", headline: "#162621", body: "#24403a", accent: "#0f766e", onAccent: "#ffffff", chip: "#f0f5f3", chipText: "#0b5852" },
  rm_sponsorship: { bg: "#fffbeb", headline: "#162621", body: "#3b2a0a", accent: "#d97706", onAccent: "#1c1206", chip: "#fef3c7", chipText: "#5c3a06", progressFill: "#15803d", progressTrack: "#d5e1dc" },
  plate: "#ffffff", plateAlpha: 0.9, legalText: "#162621",
  qr: { stroke: "#4b615a", fill: "#f6f8f7", text: "#24403a" },
});

export const TYPE = freezeDeep({
  headline: { size: 76, min: 48, weight: 800, lh: { latin: 1.08, cjk: 1.2 }, maxLines: 2 },
  body: { size: 40, min: 32, weight: 600, lh: { latin: 1.25, cjk: 1.4 }, maxLines: 3 },
  cta: { size: 44, min: 32, weight: 800, lh: { latin: 1.2, cjk: 1.35 }, maxLines: 2 },
  legal: { size: 24, min: 18, weight: 600, lh: { latin: 1.2, cjk: 1.3 }, maxLines: 3 },
  qrLabel: { size: 26, min: 18, weight: 700, lh: { latin: 1.15, cjk: 1.25 }, maxLines: 3 },
  gap: 12,
  nameMaxChars: 18,
});

export function resolveTemplateId(id) {
  const k = TEMPLATE_ALIASES[id] || id;
  if (!Object.prototype.hasOwnProperty.call(TEMPLATES, k)) throw new RangeError(`unknown poster template ${String(id)}`);
  return k;
}

export function resolveVariant(v) {
  const k = VARIANT_ALIASES[v] || v;
  if (!VARIANTS.includes(k)) throw new RangeError(`unknown poster variant ${String(v)}`);
  return k;
}

/* ----------------------------- geometry validators ----------------------------- */

export const safeRect = (t) => ({ x: t.safe.left, y: t.safe.top, w: t.width - t.safe.left - t.safe.right, h: t.height - t.safe.top - t.safe.bottom });
export const rectInside = (r, o) => r.x >= o.x && r.y >= o.y && r.x + r.w <= o.x + o.w && r.y + r.h <= o.y + o.h;
export const rectsOverlap = (a, b) => a.x < b.x + b.w && b.x < a.x + a.w && a.y < b.y + b.h && b.y < a.y + a.h;

/** Static geometry check: text / QR / legal boxes inside the platform safe zone and mutually non-overlapping. */
export function validateTemplateGeometry(t) {
  const errors = [];
  const canvas = { x: 0, y: 0, w: t.width, h: t.height };
  const safe = safeRect(t);
  for (const name of ["photo", "text", "qr", "legal"]) {
    const r = t[name];
    if (!r) continue;
    if (![r.x, r.y, r.w, r.h].every(Number.isInteger) || r.w <= 0 || r.h <= 0) errors.push(`${name}: non-integer or empty`);
    if (!rectInside(r, canvas)) errors.push(`${name}: outside canvas`);
    if (name !== "photo" && !rectInside(r, safe)) errors.push(`${name}: outside safe zone`);
  }
  const live = ["text", "qr", "legal"].filter((n) => t[n]);
  for (let i = 0; i < live.length; i++)
    for (let j = i + 1; j < live.length; j++) if (rectsOverlap(t[live[i]], t[live[j]])) errors.push(`${live[i]} overlaps ${live[j]}`);
  return { ok: errors.length === 0, errors, safe };
}

/* ----------------------------- QR policy ----------------------------- */

const PAYMENT_RE =
  /duit\s*now|duitnow|touch\s*'?\s*n\s*'?\s*go|\btng\b|tngd|e-?wallet|boost|grab\s*pay|shopee\s*pay|paynow|promptpay|\bfpx\b|ipay88|molpay|razer\s*pay|stripe|paypal|venmo|alipay|wechat\s*pay|weixin|\bupi:|bitcoin:|ethereum:|lightning:|\bbank\b|account\s*no|acct|iban|swift|checkout|payment|\bpay\b|\/pay|pay\.|donat(e|ion)\s*qr/i;

/**
 * Fail-closed QR payload policy. The poster NEVER renders a scannable code; at most it prints an
 * https:// shelter link as text under the placeholder plate. Payment-like payloads (DuitNow, EMVCo
 * "000201..." merchant QR, e-wallets, bank details, crypto) and non-https strings throw.
 */
export function assertQrPayloadAllowed(payload) {
  if (payload === null || payload === undefined || payload === "") return { mode: "placeholder", linkText: null };
  if (typeof payload !== "string") throw new TypeError("QR payload must be a string");
  const s = payload.trim();
  if (/^0002\d{2}/.test(s) || /^000201/.test(s)) throw new Error("payment QR (EMVCo/DuitNow) payload refused");
  if (PAYMENT_RE.test(s)) throw new Error("payment-like QR payload refused");
  if (s.length > 200) throw new Error("link longer than 200 chars refused");
  if (!/^https:\/\/[A-Za-z0-9.-]+(\/[^\s<>"'`]*)?$/.test(s)) throw new Error("only plain https:// shelter links allowed");
  return { mode: "placeholder", linkText: s };
}

/* ----------------------------- text measuring & wrapping ----------------------------- */

const CJK_RE = /[\u2E80-\u9FFF\uF900-\uFAFF\uFF00-\uFFEF\u3000-\u303F]/;
const NO_START = "，。！？、）」；：』】〉》,.!?;:)";
const NO_END = "（「『【〈《(";

/** Approximate width (Node/tests): CJK = 1.0 em, Latin bold ~0.56 em. Real renderer uses ctx.measureText. */
export function approxMeasure(text, sizePx) {
  let w = 0;
  for (const ch of String(text)) w += CJK_RE.test(ch) ? sizePx : ch === " " ? 0.28 * sizePx : 0.56 * sizePx;
  return w;
}

function tokenize(text, cjk) {
  const s = String(text);
  if (!cjk) {
    // break opportunities: spaces, and after '/' or '-'
    const out = [];
    for (const word of s.split(/(\s+)/)) {
      if (!word) continue;
      if (/^\s+$/.test(word)) { out.push(" "); continue; }
      const parts = word.split(/(?<=[/-])/);
      out.push(...parts);
    }
    return out;
  }
  // zh-Hans: each CJK char is a unit; Latin/digit runs (RM30, 4:5, Instagram) stay unbroken.
  return s.match(/[A-Za-z0-9][A-Za-z0-9.:%,/'’-]*|\s+|./gu) || [];
}

/**
 * Greedy wrap with kinsoku for zh-Hans (no line starts with ，。！？、）」；： or ends with （「).
 * measure(text) -> px. Returns array of lines (trimmed).
 */
export function wrapText(text, maxWidth, measure, locale) {
  const cjk = normalizeLocale(locale) === "zh-Hans" || CJK_RE.test(String(text));
  const tokens = tokenize(text, cjk);
  const lines = [];
  let cur = [];
  const width = (arr) => measure(arr.join(""));
  for (let i = 0; i < tokens.length; i++) {
    const tok = tokens[i];
    if (!cur.length && /^\s+$/.test(tok)) continue;
    const trial = cur.concat(tok);
    if (width(trial) <= maxWidth || !cur.length) {
      if (!cur.length && measure(tok) > maxWidth && tok.length > 1) {
        // hard-break an over-long single token by characters
        let buf = "";
        for (const ch of tok) {
          if (buf && measure(buf + ch) > maxWidth) { lines.push(buf); buf = ""; }
          buf += ch;
        }
        cur = [buf];
        continue;
      }
      cur = trial;
      continue;
    }
    // need a break before tok
    if (cjk) {
      // kinsoku: pull a no-start char back by carrying the previous unit down with it
      if (NO_START.includes(tok[0]) && cur.length > 1) { const carry = cur.pop(); lines.push(cur.join("").trim()); cur = [carry, tok]; continue; }
      if (NO_END.includes(cur[cur.length - 1]) && cur.length > 1) { const carry = cur.pop(); lines.push(cur.join("").trim()); cur = [carry, tok]; continue; }
    }
    lines.push(cur.join("").trim());
    cur = /^\s+$/.test(tok) ? [] : [tok];
  }
  if (cur.length) lines.push(cur.join("").trim());
  return lines.filter((l) => l.length);
}

const lineHeight = (spec, locale) => (normalizeLocale(locale) === "zh-Hans" ? spec.lh.cjk : spec.lh.latin);

/**
 * Fit text into maxWidth with <= maxLines: shrink 4 px steps down to min; returns null if impossible.
 */
export function fitText(text, spec, maxWidth, locale, measureAt, { maxLines = spec.maxLines, min = spec.min } = {}) {
  for (let size = spec.size; size >= min; size -= 4) {
    const lines = wrapText(text, maxWidth, (s) => measureAt(s, size, spec.weight), locale);
    if (lines.length <= maxLines) return { lines, size, weight: spec.weight, lineHeightPx: Math.ceil(size * lineHeight(spec, locale)) };
  }
  return null;
}

/* ----------------------------- content model ----------------------------- */

const has = (o, k) => o && Object.prototype.hasOwnProperty.call(o, k);

function petAge(locale, months) {
  if (!Number.isInteger(months) || months < 0) return "";
  return months >= 12 ? translate(locale, "poster.age_years", { n: Math.floor(months / 12) }) : translate(locale, "poster.age_months", { n: months });
}

function factsLine(locale, data) {
  const status = [];
  if (data.vaccinated) status.push(translate(locale, "poster.status_vax"));
  if (data.neutered) status.push(translate(locale, "poster.status_neutered"));
  const sep = normalizeLocale(locale) === "zh-Hans" ? "、" : ", ";
  const sex = data.sex === "m" ? translate(locale, "poster.sex_m") : data.sex === "f" ? translate(locale, "poster.sex_f") : "";
  const raw = translate(locale, "poster.facts", { age: petAge(locale, data.ageMonths), sex, status: status.join(sep) });
  return raw.split(" · ").filter((p) => p.trim()).join(" · ");
}

const TIER_KEYS = { medical: "campaign.tier_medical", spay_neuter: "campaign.tier_spay_neuter", food: "campaign.tier_food", foster: "campaign.tier_foster" };

function labelFor(locale, key) {
  return has(STRINGS.en, key) ? translate(locale, key) : String(key || "");
}

export function truncateName(name, max = TYPE.nameMaxChars) {
  const chars = [...String(name || "").normalize("NFC")];
  return chars.length > max ? { name: chars.slice(0, max).join("") + "…", truncated: true } : { name: chars.join(""), truncated: false };
}

/**
 * Build a pure layout (list of draw ops) for template x variant x locale.
 * data: { name, ageMonths, sex: "m"|"f", vaccinated, neutered, shelterName, qrUrl?, campaign? }
 * campaign (rm_sponsorship): { tier, goal_sen, raised_sen, data_provenance, ladder_rm?: [10,30,50], cta_amount_rm?, cta_item_key? }
 * opts.measure(text, sizePx, weight) -> px (default approxMeasure).
 */
export function layoutPoster(templateId, variant, data = {}, locale = "en", opts = {}) {
  const t = TEMPLATES[resolveTemplateId(templateId)];
  const v = resolveVariant(variant);
  const loc = normalizeLocale(locale) || "en";
  const measureAt = opts.measure || ((s, size) => approxMeasure(s, size));
  const C = COLOURS[v];
  const ops = [];
  const flags = { textTooLong: false, shortHeadline: false, demo: false, droppedOptional: [], overflow: false };
  const qr = assertQrPayloadAllowed(data.qrUrl);
  const font = (size, weight) => canvasFont(loc, size, weight);

  ops.push({ kind: "background", rect: { x: 0, y: 0, w: t.width, h: t.height }, color: C.bg });
  ops.push({ kind: "photo", rect: { ...t.photo } });

  // --- sponsorship provenance rules (C1/C6): demo watermark + disclaimer are not optional ---
  let campaign = null;
  if (v === "rm_sponsorship") {
    campaign = data.campaign || {};
    if (!Number.isSafeInteger(campaign.goal_sen) || !Number.isSafeInteger(campaign.raised_sen) || campaign.goal_sen <= 0 || campaign.raised_sen < 0)
      throw new RangeError("sponsorship poster needs integer goal_sen > 0 and raised_sen >= 0");
    const prov = campaign.data_provenance || "demo_synthetic";
    if (prov === "demo_synthetic") {
      flags.demo = true;
      ops.push({ kind: "watermark", rect: { ...t.photo }, text: translate(loc, "poster.demo_watermark"), alpha: 0.1, angleDeg: -30, font: font(220, 900), color: "#000000" });
    }
    if (prov !== "live") {
      const lr = t.legal;
      ops.push({ kind: "plate", rect: { ...lr }, color: COLOURS.plate, alpha: COLOURS.plateAlpha });
      const fit = fitText(translate(loc, "campaign.disclaimer"), TYPE.legal, lr.w - 24, loc, measureAt);
      if (!fit) flags.overflow = true;
      else pushLines(ops, fit, { x: lr.x + 12, y: lr.y + 6, w: lr.w - 24, h: lr.h - 12 }, "legal", COLOURS.legalText, COLOURS.plate, font, flags);
    }
  } else {
    // adoption footer strip: shelter name + wordmark (brand line, 28 px, on a plate over the photo bottom)
    const lr = t.legal;
    const footer = [data.shelterName ? String(data.shelterName).slice(0, 60) : "", "AI Fur Good"].filter(Boolean).join(" · ");
    const fit = fitText(footer, { ...TYPE.legal, size: 28, min: 20, maxLines: 1 }, lr.w - 24, loc, measureAt);
    const h = fit ? fit.lineHeightPx + 16 : 44;
    const rect = { x: lr.x, y: lr.y + lr.h - h, w: lr.w, h };
    ops.push({ kind: "plate", rect, color: COLOURS.plate, alpha: COLOURS.plateAlpha });
    if (fit) pushLines(ops, fit, { x: rect.x + 12, y: rect.y + 8, w: rect.w - 24, h: rect.h - 16 }, "brand", COLOURS.legalText, COLOURS.plate, font, flags);
  }

  // --- text box stack: search font-scale plans (largest first), then name fallbacks, until it fits ---
  const tb = t.text;
  const isCard = t.maxTextLines !== null;
  const minPx = t.minTextPx || 0;
  const name0 = String(data.name || "").normalize("NFC");
  let headlineFor;
  if (v === "adoption") headlineFor = (nm) => translate(loc, "poster.headline_adopt", { name: nm });
  else {
    const goal = labelFor(loc, TIER_KEYS[campaign.tier] || "campaign.tier_medical");
    headlineFor = (nm) => translate(loc, "poster.headline_sponsor", { name: nm, goal });
  }
  const t18 = truncateName(name0);
  const t8 = truncateName(name0, 8);
  const headCands = [{ text: headlineFor(name0), short: false, truncated: false }];
  if (v === "adoption" && loc === "ms") headCands.push({ text: translate(loc, "poster.headline_adopt_short"), short: true, truncated: false });
  if (t18.truncated) headCands.push({ text: headlineFor(t18.name), short: false, truncated: true });
  if (t8.truncated) headCands.push({ text: headlineFor(t8.name), short: false, truncated: true });

  let ctaText;
  if (v === "adoption") ctaText = translate(loc, "poster.cta_adopt", { name: t18.name });
  else {
    const amount = Number.isInteger(campaign.cta_amount_rm) && campaign.cta_amount_rm > 0 ? campaign.cta_amount_rm : 30;
    const item = labelFor(loc, campaign.cta_item_key || TIER_KEYS[campaign.tier] || "campaign.tier_medical");
    ctaText = translate(loc, "poster.cta_sponsor", { amount, item });
  }
  const middleText =
    v === "adoption"
      ? factsLine(loc, data)
      : translate(loc, "campaign.raised", { raised: formatRmFromSen(campaign.raised_sen), goal: formatRmFromSen(campaign.goal_sen) });
  const ladder = v === "rm_sponsorship" ? (campaign.ladder_rm || [10, 30, 50]).filter((n) => Number.isInteger(n) && n > 0).map((n) => `RM${n}`) : [];
  const pct = v === "rm_sponsorship" ? Math.min(100, Math.floor((campaign.raised_sen * 100) / campaign.goal_sen)) : 0;

  const blockH = (b) => b.fit.lines.length * b.fit.lineHeightPx + (b.role === "progress" ? 30 : 0) + (b.chip || b.band ? 12 : 0);
  const totalH = (bs) => bs.reduce((s, b) => s + blockH(b), 0) + TYPE.gap * Math.max(0, bs.length - 1);
  const totalLines = (bs) => bs.reduce((s, b) => s + b.fit.lines.length, 0);
  const capped = (spec, k, extra = {}) => {
    const size = Math.max(extra.min !== undefined ? extra.min : spec.min, Math.floor((spec.size * k) / 2) * 2);
    return { ...spec, ...extra, size };
  };

  function tryPlan(head, k, headLines, ctaLines) {
    const headSpec = capped(TYPE.headline, k, isCard ? { size: 64, min: minPx, maxLines: headLines } : { maxLines: headLines });
    const ctaSpec = capped(TYPE.cta, k, isCard ? { size: 56, min: minPx, maxLines: ctaLines } : { maxLines: ctaLines });
    const hf = fitText(head.text, isCard ? { ...headSpec, size: Math.max(minPx, Math.floor((64 * k) / 2) * 2) } : headSpec, tb.w, loc, measureAt);
    if (!hf) return null;
    const cf = fitText(ctaText, isCard ? { ...ctaSpec, size: Math.max(minPx, Math.floor((56 * k) / 2) * 2) } : ctaSpec, tb.w - 32, loc, measureAt);
    if (!cf) return null;
    const blocks = [{ role: "headline", fit: hf, color: C.headline }];
    if (middleText) {
      const ms = isCard ? { ...TYPE.body, size: 52, min: minPx, maxLines: 1 } : v === "adoption" ? capped(TYPE.body, k, { maxLines: 1 }) : capped({ ...TYPE.body, size: 32, min: 24 }, k, { maxLines: 2 });
      const mf = fitText(middleText, ms, v === "adoption" ? tb.w - 32 : tb.w, loc, measureAt);
      if (mf) {
        if (v === "adoption") blocks.push({ role: "facts", fit: mf, color: C.chipText, chip: C.chip, optional: true, prio: 2 });
        else blocks.push({ role: "progress", fit: mf, color: C.body, pct, optional: isCard, prio: 2 });
      }
    }
    if (!isCard && ladder.length) {
      const lf = fitText(ladder.join("   "), { ...TYPE.body, size: 32, min: 28, maxLines: 1 }, tb.w, loc, measureAt);
      if (lf) blocks.push({ role: "ladder", fit: lf, color: C.chipText, chip: C.chip, optional: true, prio: 1 });
    }
    blocks.push({ role: "cta", fit: cf, color: C.onAccent, band: C.accent });
    const kept = blocks.slice();
    const dropped = [];
    const over = () => totalH(kept) > tb.h || (isCard && totalLines(kept) > t.maxTextLines);
    while (over()) {
      let idx = -1;
      kept.forEach((b, i) => {
        if (b.optional && (idx < 0 || b.prio < kept[idx].prio)) idx = i;
      });
      if (idx < 0) return null;
      dropped.push(kept[idx].role);
      kept.splice(idx, 1);
    }
    return { kept, dropped };
  }

  let plan = null;
  let chosen = null;
  search: for (const head of headCands) {
    for (const k of [1, 0.9, 0.8, 0.7, 0.6]) {
      for (const hl of isCard ? [1, 2] : [2]) {
        for (const cl of isCard ? [1, 2] : [2, 3]) {
          plan = tryPlan(head, k, hl, cl);
          if (plan) { chosen = head; break search; }
        }
      }
    }
  }
  if (!plan) {
    flags.overflow = true;
    flags.textTooLong = true;
  } else {
    flags.shortHeadline = chosen.short;
    flags.textTooLong = chosen.truncated;
    flags.droppedOptional = plan.dropped;
    let y = tb.y;
    for (const b of plan.kept) {
      const h = blockH(b);
      const rect = { x: tb.x, y, w: tb.w, h };
      if (b.band) ops.push({ kind: "rect", rect, color: b.band, radius: 16 });
      if (b.chip) ops.push({ kind: "rect", rect, color: b.chip, radius: 16 });
      let ty = y + (b.chip || b.band ? 6 : 0);
      if (b.role === "progress") {
        ops.push({ kind: "progress", rect: { x: tb.x, y: ty, w: tb.w, h: 24 }, pct: b.pct, fill: COLOURS.rm_sponsorship.progressFill, track: COLOURS.rm_sponsorship.progressTrack });
        ty += 30;
      }
      const inset = b.chip || b.band ? 16 : 0;
      pushLines(ops, b.fit, { x: tb.x + inset, y: ty, w: tb.w - 2 * inset, h: b.fit.lines.length * b.fit.lineHeightPx }, b.role, b.color, b.band || b.chip || C.bg, font, flags);
      y += h + TYPE.gap;
    }
  }
  // QR / link plate (placeholder only)
  if (t.qr) {
    const q = t.qr;
    ops.push({ kind: "qr_placeholder", rect: { ...q }, radius: 24, dash: [12, 8], lineWidth: 4, stroke: COLOURS.qr.stroke, fill: COLOURS.qr.fill, scannable: false });
    const label = qr.linkText ? `${translate(loc, "poster.qr_placeholder")} ${qr.linkText}` : translate(loc, "poster.qr_placeholder");
    const lf = fitText(label, TYPE.qrLabel, q.w - 24, loc, measureAt, { maxLines: Math.max(1, Math.floor((q.h - 16) / 30)) });
    if (lf) {
      const h = lf.lines.length * lf.lineHeightPx;
      pushLines(ops, lf, { x: q.x + 12, y: q.y + Math.max(8, Math.floor((q.h - h) / 2)), w: q.w - 24, h }, "qr_label", COLOURS.qr.text, COLOURS.qr.fill, font, flags, "center");
    }
  }

  return { template: t, variant: v, locale: loc, ops, flags, qrMode: qr.mode };
}

function pushLines(ops, fit, box, role, color, bg, font, flags, align = "left") {
  fit.lines.forEach((line, i) => {
    ops.push({
      kind: "text", role, text: line, align, color, bg,
      font: font(fit.size, fit.weight), size: fit.size,
      rect: { x: box.x, y: box.y + i * fit.lineHeightPx, w: box.w, h: fit.lineHeightPx },
    });
  });
}

/* ----------------------------- layout validation ----------------------------- */

function hexToRgb(h) {
  const m = /^#([0-9a-f]{6})$/i.exec(h);
  if (!m) return null;
  const n = parseInt(m[1], 16);
  return [(n >> 16) & 255, (n >> 8) & 255, n & 255];
}
export function contrastRatio(a, b) {
  const L = (hex) => {
    const [r, g, bb] = hexToRgb(hex).map((c) => {
      const s = c / 255;
      return s <= 0.03928 ? s / 12.92 : Math.pow((s + 0.055) / 1.055, 2.4);
    });
    return 0.2126 * r + 0.7152 * g + 0.0722 * bb;
  };
  const la = L(a), lb = L(b);
  return (Math.max(la, lb) + 0.05) / (Math.min(la, lb) + 0.05);
}

/** Every text/QR op inside the safe zone, no text overlapping the QR plate, contrast >= 4.5:1, no overflow. */
export function validateLayout(layout) {
  const t = layout.template;
  const safe = safeRect(t);
  const errors = [];
  const texts = layout.ops.filter((o) => o.kind === "text");
  for (const o of layout.ops) {
    if ((o.kind === "text" || o.kind === "qr_placeholder" || o.kind === "plate") && !rectInside(o.rect, safe)) errors.push(`${o.kind}:${o.role || ""} outside safe zone`);
  }
  const q = layout.ops.find((o) => o.kind === "qr_placeholder");
  for (const o of texts) {
    if (q && o.role !== "qr_label" && rectsOverlap(o.rect, q.rect)) errors.push(`text ${o.role} overlaps QR`);
    if (contrastRatio(o.color, o.bg) < 4.5) errors.push(`contrast ${o.role} ${o.color}/${o.bg}`);
    if (t.minTextPx && !["legal", "brand"].includes(o.role) && o.size < t.minTextPx) errors.push(`text ${o.role} below ${t.minTextPx}px`);
  }
  if (t.maxTextLines !== null) {
    const n = texts.filter((o) => !["legal", "brand", "qr_label"].includes(o.role)).length;
    if (n > t.maxTextLines) errors.push(`wa_card has ${n} text lines > ${t.maxTextLines}`);
  }
  if (layout.flags.overflow) errors.push("overflow");
  if (layout.variant === "rm_sponsorship" && layout.flags.demo && !layout.ops.some((o) => o.kind === "watermark")) errors.push("demo watermark missing");
  return { ok: errors.length === 0, errors };
}

/* ----------------------------- Canvas 2D renderer ----------------------------- */

function roundRectPath(ctx, r, rad) {
  const { x, y, w, h } = r;
  const k = Math.min(rad, w / 2, h / 2);
  ctx.beginPath();
  ctx.moveTo(x + k, y);
  ctx.arcTo(x + w, y, x + w, y + h, k);
  ctx.arcTo(x + w, y + h, x, y + h, k);
  ctx.arcTo(x, y + h, x, y, k);
  ctx.arcTo(x, y, x + w, y, k);
  ctx.closePath();
}

/**
 * Render onto a CanvasRenderingContext2D (or OffscreenCanvas context). Uses ctx.measureText for layout.
 * opts: { photo (CanvasImageSource), photoCrop: {x,y,w,h} source rect, safeZoneOverlay (preview only), exporting }
 */
export function renderPoster(ctx, templateId, variant, data, locale, opts = {}) {
  const measure = (s, size, weight) => {
    ctx.font = canvasFont(locale, size, weight);
    return ctx.measureText(s).width;
  };
  const layout = layoutPoster(templateId, variant, data, locale, { measure });
  ctx.save();
  if ("direction" in ctx) ctx.direction = "ltr";
  ctx.textBaseline = "top";
  for (const o of layout.ops) {
    switch (o.kind) {
      case "background":
        ctx.fillStyle = o.color;
        ctx.fillRect(o.rect.x, o.rect.y, o.rect.w, o.rect.h);
        break;
      case "photo":
        if (opts.photo) {
          const c = opts.photoCrop;
          if (c) ctx.drawImage(opts.photo, c.x, c.y, c.w, c.h, o.rect.x, o.rect.y, o.rect.w, o.rect.h);
          else ctx.drawImage(opts.photo, o.rect.x, o.rect.y, o.rect.w, o.rect.h);
        } else {
          ctx.fillStyle = "#d5e1dc";
          ctx.fillRect(o.rect.x, o.rect.y, o.rect.w, o.rect.h);
        }
        break;
      case "watermark":
        ctx.save();
        ctx.globalAlpha = o.alpha;
        ctx.translate(o.rect.x + o.rect.w / 2, o.rect.y + o.rect.h / 2);
        ctx.rotate((o.angleDeg * Math.PI) / 180);
        ctx.font = o.font;
        ctx.fillStyle = o.color;
        ctx.textAlign = "center";
        ctx.textBaseline = "middle";
        ctx.fillText(o.text, 0, 0);
        ctx.restore();
        break;
      case "plate":
        ctx.save();
        ctx.globalAlpha = o.alpha;
        ctx.fillStyle = o.color;
        roundRectPath(ctx, o.rect, 16);
        ctx.fill();
        ctx.restore();
        break;
      case "rect":
        ctx.fillStyle = o.color;
        roundRectPath(ctx, o.rect, o.radius || 0);
        ctx.fill();
        break;
      case "progress":
        ctx.fillStyle = o.track;
        roundRectPath(ctx, o.rect, 12);
        ctx.fill();
        ctx.fillStyle = o.fill;
        roundRectPath(ctx, { ...o.rect, w: Math.max(0, Math.round((o.rect.w * o.pct) / 100)) }, 12);
        ctx.fill();
        break;
      case "qr_placeholder":
        ctx.save();
        ctx.fillStyle = o.fill;
        roundRectPath(ctx, o.rect, o.radius);
        ctx.fill();
        ctx.setLineDash(o.dash);
        ctx.lineWidth = o.lineWidth;
        ctx.strokeStyle = o.stroke;
        ctx.stroke();
        ctx.restore();
        break;
      case "text":
        ctx.font = o.font;
        ctx.fillStyle = o.color;
        ctx.textAlign = o.align === "center" ? "center" : "left";
        ctx.fillText(o.text, o.align === "center" ? o.rect.x + o.rect.w / 2 : o.rect.x, o.rect.y, o.rect.w);
        break;
      default:
        break;
    }
  }
  if (opts.safeZoneOverlay && !opts.exporting) drawSafeZoneOverlay(ctx, layout.template);
  ctx.restore();
  return layout;
}

/** Preview-only translucent red over unsafe regions; refuses to run while exporting. */
export function drawSafeZoneOverlay(ctx, t) {
  const s = safeRect(t);
  ctx.save();
  ctx.fillStyle = "rgba(220, 38, 38, 0.25)";
  ctx.fillRect(0, 0, t.width, s.y);
  ctx.fillRect(0, s.y + s.h, t.width, t.height - s.y - s.h);
  ctx.fillRect(0, s.y, s.x, s.h);
  ctx.fillRect(s.x + s.w, s.y, t.width - s.x - s.w, s.h);
  ctx.restore();
}

/** Create a 1x (export) or 0.5x (preview) canvas for a template via document or OffscreenCanvas. */
export function createPosterCanvas(templateId, { doc = globalThis.document, scale = 1 } = {}) {
  const t = TEMPLATES[resolveTemplateId(templateId)];
  const w = Math.round(t.width * scale), h = Math.round(t.height * scale);
  if (doc && typeof doc.createElement === "function") {
    const c = doc.createElement("canvas");
    c.width = w;
    c.height = h;
    return c;
  }
  if (typeof globalThis.OffscreenCanvas === "function") return new globalThis.OffscreenCanvas(w, h);
  return null;
}

/* ----------------------------- export & share ----------------------------- */

export function slugify(name) {
  const s = String(name || "")
    .normalize("NFKD")
    .replace(/[\u0300-\u036f]/g, "")
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-+|-+$/g, "")
    .slice(0, 32)
    .replace(/-+$/g, "");
  return s || "pet";
}

export function posterFilename(petName, templateId, locale, type = "image/png") {
  const ext = type === "image/webp" ? "webp" : "png";
  return `furgood-${slugify(petName)}-${resolveTemplateId(templateId)}-${normalizeLocale(locale) || "en"}.${ext}`;
}

/** Promise wrapper over canvas.toBlob (HTMLCanvasElement) or convertToBlob (OffscreenCanvas). */
export function canvasToBlob(canvas, type = "image/png", quality = 0.92) {
  if (type !== "image/png" && type !== "image/webp") return Promise.reject(new TypeError("only image/png or image/webp"));
  if (canvas && typeof canvas.toBlob === "function") {
    return new Promise((resolve, reject) => canvas.toBlob((b) => (b ? resolve(b) : reject(new Error("toBlob returned null"))), type, quality));
  }
  if (canvas && typeof canvas.convertToBlob === "function") return canvas.convertToBlob({ type, quality });
  return Promise.reject(new TypeError("canvas cannot export"));
}

/** WebP only when the browser actually encodes it (blob.type check); else PNG. */
export async function exportPoster(canvas, preferWebp = true) {
  if (preferWebp) {
    try {
      const b = await canvasToBlob(canvas, "image/webp", 0.92);
      if (b && b.type === "image/webp") return b;
    } catch (_) {}
  }
  return canvasToBlob(canvas, "image/png");
}

const APP_BY_TEMPLATE = { ig_square: "Instagram", ig_portrait: "Instagram", wa_status: "WhatsApp", wa_card: "WhatsApp", tiktok_vertical: "TikTok" };

/**
 * Share controller. Call preRender(blob, meta) on every input change (debounced) so share() can call
 * navigator.share synchronously inside the user gesture. Falls back to <a download> + object URL (revoked after 30 s).
 * env is injectable for tests: { navigator, document, URL, File, setTimeout }.
 */
export function createShareController(env = {}) {
  const nav = env.navigator !== undefined ? env.navigator : globalThis.navigator;
  const doc = env.document !== undefined ? env.document : globalThis.document;
  const URLApi = env.URL || globalThis.URL;
  const FileCtor = env.File || globalThis.File;
  const later = env.setTimeout || globalThis.setTimeout;
  let ready = null;

  function preRender(blob, { petName = "pet", templateId = "ig_square", locale = "en", title = "", text = "" } = {}) {
    const tid = resolveTemplateId(templateId);
    const filename = posterFilename(petName, tid, locale, blob && blob.type);
    const file = typeof FileCtor === "function" ? new FileCtor([blob], filename, { type: blob.type || "image/png" }) : null;
    ready = { blob, file, filename, title, text, app: APP_BY_TEMPLATE[tid], locale: normalizeLocale(locale) || "en" };
    return ready;
  }

  function download() {
    if (!ready) throw new Error("preRender() first");
    if (!doc || !URLApi || typeof URLApi.createObjectURL !== "function") return { method: "none", filename: ready.filename };
    const url = URLApi.createObjectURL(ready.blob);
    const a = doc.createElement("a");
    a.href = url;
    a.download = ready.filename;
    a.rel = "noopener";
    if (doc.body && doc.body.appendChild) doc.body.appendChild(a);
    a.click();
    if (a.remove) a.remove();
    later(() => URLApi.revokeObjectURL(url), 30000);
    return { method: "download", filename: ready.filename, fallbackKey: "poster.share_fallback", fallbackText: translate(ready.locale, "poster.share_fallback", { app: ready.app }) };
  }

  /** Must be called directly from the click handler (no await before it). Returns a Promise of the outcome. */
  function share() {
    if (!ready) return Promise.reject(new Error("preRender() first"));
    const data = ready.file ? { files: [ready.file], title: ready.title, text: ready.text } : null;
    if (data && nav && typeof nav.canShare === "function" && typeof nav.share === "function" && nav.canShare({ files: data.files })) {
      let p;
      try {
        p = nav.share(data);
      } catch (e) {
        return Promise.resolve(download());
      }
      return Promise.resolve(p).then(
        () => ({ method: "share", filename: ready.filename }),
        (e) => (e && e.name === "AbortError" ? { method: "cancelled", filename: ready.filename } : download())
      );
    }
    return Promise.resolve(download());
  }

  return { preRender, share, download, get ready() { return ready; } };
}

/** WhatsApp text-only link (navigation only). Shelter URL must be plain https and non-payment. */
export function whatsappTextLink(cta, shelterUrl) {
  const q = assertQrPayloadAllowed(shelterUrl);
  const text = q.linkText ? `${cta} ${q.linkText}` : String(cta);
  return "https://wa.me/?text=" + encodeURIComponent(text);
}
