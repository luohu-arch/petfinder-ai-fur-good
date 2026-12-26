// poster_v521.js — AI Fur Good v5.2.1 candidate (default OFF, `?v521=1` only): trilingual (EN / BM / ZH)
// digital adoption poster for WhatsApp and Instagram (1080x1080 square, 1080x1920 story) rendered as SVG text
// or onto a Canvas 2D context, plus an on-device photo enhancer (exposure, contrast, warmth, framing crop).
//
// Successor of src/web_v53/poster_v53.js (read-only input, commit eefbae5f1225), fixing the Item 502 findings:
//   I-3  the funding line means the same thing in all three languages: EN "Care fund goal", BM "Sasaran dana
//        penjagaan", ZH "关爱基金目标" (a care fund covering food, foster and care, never a narrow medical or
//        treatment fund). The BM headline is a natural phrasing; STRING_META marks BM and ZH as waiting for
//        native-speaker sign-off (metadata only, the visible text is complete).
//   I-4  the SVG root is role="img" with a localised <title id> referenced by aria-labelledby (and aria-label),
//        and the root and every <text> carry lang and xml:lang. The mount container gets a localised aria-label
//        and a lang attribute; none of the labels uses staged-release wording.
//   N-5  the progress-bar track is #b48563 on the #fff8ef page (3.08:1, WCAG 1.4.11 needs 3:1) and the fill is
//        #052e16 on the track (4.60:1); every text colour stays at 4.5:1 or more on the colour behind it.
//
// Pure ES module, zero dependencies, zero network: no fetch, no XHR, no sockets, no storage, no external URLs
// or web fonts (generic `sans-serif` only). Not imported by anything under web/. Every builder throws unless
// called with { enabled: true }, and `mountPoster` does nothing unless the page URL carries exactly `v521=1`.
//
// Honesty rule for the enhancer: the shipped models do not see photo pixels (only the photo count), so an
// edit that only changes pixels has a modelled adoption-rate effect of exactly 0. `photoAdoptionDelta` reports
// that, and only moves when the photo count itself changes, using a rate table the caller supplies.
// Amounts on a poster are illustrative; this module never handles money. Academic competition entry, MIT.

export const FLAG_PARAM = "v521";
export const SCHEMA_POSTER = "furgood-v521-poster/1";
export const SCHEMA_ENHANCE = "furgood-v521-enhance/1";
export const LANGS = Object.freeze(["en", "ms", "zh"]);
/** BCP 47 tags written to lang / xml:lang. */
export const LANG_TAGS = Object.freeze({ en: "en", ms: "ms", zh: "zh-Hans" });
export const SIZES = Object.freeze({
  square: Object.freeze({ w: 1080, h: 1080 }),
  story: Object.freeze({ w: 1080, h: 1920 }),
});
export const PRESETS = Object.freeze({
  whatsapp_status: "story",
  whatsapp_chat: "square",
  ig_story: "story",
  ig_post: "square",
});

export class PosterError extends Error {
  constructor(msg) {
    super(msg);
    this.name = "PosterError";
  }
}

const MAX_NAME = 24;
const MAX_STORY = 280;
const MAX_AGE_MONTHS = 300;
const MAX_GOAL_SEN = 10000000; // RM 100,000
const MAX_QUERY = 2048;
const MAX_DATA_URL = 4 * 1024 * 1024;
const MAX_PIXELS = 4000000;
const MAX_SIDE = 8192;
const ELLIPSIS = "\u2026";

// Unicode categories refused in any user text: Cc Cf Cs Co Cn Zl Zp (one class, linear scan).
const FORBIDDEN_RE = /[\p{Cc}\p{Cf}\p{Cs}\p{Co}\p{Cn}\p{Zl}\p{Zp}]/u;
// No links or contact handles on a share image.
const LINKISH_RE = /:\/\/|www\.|@|\.com\b|\.my\b/i;
// Seven decimal digits of any script (ASCII, fullwidth, Arabic-Indic, ...) in a row read as a phone number.
const DIGIT_RUN_RE = /\p{Nd}{7}/u;
// Spaces, dots, slashes, underscores, brackets and every dash (\p{Pd}: hyphen, en dash, em dash, ...) are removed
// before the digit-run check, so "012-345-6789", "012.345.6789", "012/345/6789" and "(012) 345 6789" are refused.
const PHONE_JOINER_RE = /[\s._\/()\p{Pd}]+/gu;
const DATA_URL_RE = /^data:image\/(?:png|jpeg);base64,[A-Za-z0-9+/]+={0,2}$/;
const hasOwn = (o, k) => Object.prototype.hasOwnProperty.call(o, k);

/** Freeze a plain table and every nested array / object in it (Object.freeze alone is shallow). */
function deepFreeze(obj) {
  for (const k of Object.keys(obj)) {
    const v = obj[k];
    if (v && typeof v === "object") deepFreeze(v);
  }
  return Object.freeze(obj);
}

export const STATES = deepFreeze({
  41336: ["Johor", "Johor", "柔佛"], 41325: ["Kedah", "Kedah", "吉打"], 41367: ["Kelantan", "Kelantan", "吉兰丹"],
  41401: ["Kuala Lumpur", "Kuala Lumpur", "吉隆坡"], 41415: ["Labuan", "Labuan", "纳闽"],
  41324: ["Melaka", "Melaka", "马六甲"], 41332: ["Negeri Sembilan", "Negeri Sembilan", "森美兰"],
  41335: ["Pahang", "Pahang", "彭亨"], 41330: ["Perak", "Perak", "霹雳"], 41380: ["Perlis", "Perlis", "玻璃市"],
  41327: ["Pulau Pinang", "Pulau Pinang", "槟城"], 41345: ["Sabah", "Sabah", "沙巴"],
  41342: ["Sarawak", "Sarawak", "砂拉越"], 41326: ["Selangor", "Selangor", "雪兰莪"],
  41361: ["Terengganu", "Terengganu", "登嘉楼"],
});
const LANG_INDEX = Object.freeze({ en: 0, ms: 1, zh: 2 });

export const STRINGS = deepFreeze({
  en: Object.freeze({
    headline: "Adopt {name}", species: { dog: "Dog", cat: "Cat" }, age: "{n} months old", ageYears: "{n} years old",
    goal: "Care fund goal: {goal}", raised: "Raised so far: {raised} ({pct}%)", cta: "Ask the shelter to meet me",
    watermark: "SIMULATED DEMO · illustrative amounts", photo: "Photo",
    title: "Adoption poster for {name}: care fund goal {goal}, simulated demo amounts",
    region: "Adoption poster maker",
  }),
  ms: Object.freeze({
    headline: "Bawa {name} pulang", species: { dog: "Anjing", cat: "Kucing" },
    age: "Umur {n} bulan", ageYears: "Umur {n} tahun", goal: "Sasaran dana penjagaan: {goal}",
    raised: "Terkumpul setakat ini: {raised} ({pct}%)", cta: "Hubungi pusat perlindungan untuk jumpa saya",
    watermark: "DEMO SIMULASI · amaun ilustrasi", photo: "Foto",
    title: "Poster pengambilan {name}: sasaran dana penjagaan {goal}, amaun demo simulasi",
    region: "Pembuat poster pengambilan haiwan",
  }),
  zh: Object.freeze({
    headline: "领养{name}", species: { dog: "狗狗", cat: "猫咪" }, age: "{n}个月大", ageYears: "{n}岁",
    goal: "关爱基金目标：{goal}", raised: "已筹得：{raised}（{pct}%）", cta: "请联系收容所与我见面",
    watermark: "模拟演示 · 金额仅供示意", photo: "照片",
    title: "{name}的领养海报：关爱基金目标{goal}，金额为模拟演示",
    region: "领养海报制作",
  }),
});

/**
 * Translation metadata (never rendered). The funding line has one meaning in every language: a care fund that
 * covers food, foster care and general care, matching the v5.2 campaign tiers (food, spay/neuter, medical,
 * foster). BM and ZH wording waits for a native speaker; an agent cannot honestly stand in for one.
 */
export const STRING_META = deepFreeze({
  fundScope: ["food", "foster", "care"],
  en: { needsNativeReview: false, source: true },
  ms: { needsNativeReview: true, pendingKeys: ["headline", "goal", "cta", "title", "region"],
    note: "Headline 'Bawa {name} pulang' (bring {name} home) replaces the literal v5.3 'take as a pet'." },
  zh: { needsNativeReview: true, pendingKeys: ["goal", "title", "region"],
    note: "Goal '关爱基金' (care fund) replaces the v5.3 '医疗基金' (medical fund)." },
});

/**
 * Poster colours. WCAG 2.1 contrast (relative luminance): text on page >= 4.5:1 (ink 14.94, muted 6.17,
 * accent 4.91), muted label on the photo placeholder 4.86:1, progress track on page 3.08:1 (1.4.11 non-text
 * >= 3:1) and fill on track 4.60:1. `contrastRatio` recomputes every pair in WCAG_PAIRS.
 */
export const COLORS = Object.freeze({ bg: "#fff8ef", ink: "#2b2118", accent: "#c2410c", bar: "#b48563",
  fill: "#052e16", muted: "#6b5b4d", photo: "#e7ddd3" });

/** [foreground key, background key, minimum ratio, kind]. */
export const WCAG_PAIRS = deepFreeze([
  ["ink", "bg", 4.5, "text"], ["muted", "bg", 4.5, "text"], ["accent", "bg", 4.5, "text"],
  ["muted", "photo", 4.5, "text"], ["bar", "bg", 3.0, "non-text"], ["fill", "bar", 4.5, "non-text"],
]);

function channel(c) {
  const v = c / 255;
  return v <= 0.04045 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4);
}

/** WCAG 2.1 relative luminance of a #rrggbb colour. */
export function luminance(hex) {
  if (typeof hex !== "string" || !/^#[0-9a-f]{6}$/.test(hex)) throw new PosterError("luminance: #rrggbb required");
  const n = [1, 3, 5].map((i) => channel(parseInt(hex.slice(i, i + 2), 16)));
  return 0.2126 * n[0] + 0.7152 * n[1] + 0.0722 * n[2];
}

/** WCAG 2.1 contrast ratio (lighter + 0.05) / (darker + 0.05), in [1, 21]. */
export function contrastRatio(a, b) {
  const la = luminance(a);
  const lb = luminance(b);
  return (Math.max(la, lb) + 0.05) / (Math.min(la, lb) + 0.05);
}

// ------------------------------------------------------------------------------------------- gating

/**
 * True only when the query string carries exactly one `v521` parameter whose value is exactly `1`. Accepts a
 * bare query string (`location.search`, optional single leading `?`) only: anything with a `#` fragment, a
 * second `?`, or a full URL is refused, so a flag in a hash fragment never turns the feature on.
 */
export function isEnabled(search) {
  if (typeof search !== "string" || search.length > MAX_QUERY) return false;
  const q = search.startsWith("?") ? search.slice(1) : search;
  if (q === "" || q.includes("#") || q.includes("?")) return false;
  let hits = 0;
  let ok = false;
  for (const part of q.split("&")) {
    const eq = part.indexOf("=");
    const key = eq < 0 ? part : part.slice(0, eq);
    if (key !== FLAG_PARAM) continue;
    hits += 1;
    ok = eq >= 0 && part.slice(eq + 1) === "1";
  }
  return hits === 1 && ok;
}

function requireEnabled(opts, what) {
  if (!opts || typeof opts !== "object" || !hasOwn(opts, "enabled") || opts.enabled !== true) throw new PosterError(`${what}: v5.2.1 poster is off (pass { enabled: true })`);
}

// ------------------------------------------------------------------------------------------- text

export function escapeXml(s) {
  if (typeof s !== "string") throw new PosterError("escapeXml: string required");
  let out = "";
  for (const ch of s) {
    if (ch === "&") out += "&amp;";
    else if (ch === "<") out += "&lt;";
    else if (ch === ">") out += "&gt;";
    else if (ch === '"') out += "&quot;";
    else if (ch === "'") out += "&#39;";
    else out += ch;
  }
  return out;
}

const SPACE_RE = /^\p{Zs}$/u;

/** Drop leading / trailing space separators (Zs) only; linear, no backtracking regex. */
function trimSpaces(s) {
  const chars = [...s];
  let a = 0;
  let b = chars.length;
  while (a < b && SPACE_RE.test(chars[a])) a += 1;
  while (b > a && SPACE_RE.test(chars[b - 1])) b -= 1;
  return chars.slice(a, b).join("");
}

function cleanText(v, what, max, allowEmpty) {
  if (typeof v !== "string") throw new PosterError(`${what}: string required`);
  if (v.length > max * 4) throw new PosterError(`${what}: too long`);
  const nfc = v.normalize("NFC");
  // Refuse forbidden characters anywhere, including at the ends, before any trimming (`.trim()` would
  // silently drop \t \n \r U+2028 U+2029 U+FEFF at the boundaries).
  if (FORBIDDEN_RE.test(v) || FORBIDDEN_RE.test(nfc)) throw new PosterError(`${what}: control or invisible character refused`);
  const s = trimSpaces(nfc);
  if (LINKISH_RE.test(s) || DIGIT_RUN_RE.test(s.replace(PHONE_JOINER_RE, ""))) throw new PosterError(`${what}: links, handles and phone numbers are not allowed`);
  if ([...s].length > max) throw new PosterError(`${what}: longer than ${max} characters`);
  if (!allowEmpty && s === "") throw new PosterError(`${what}: empty`);
  return s;
}

function isInt(v) {
  return typeof v === "number" && Number.isInteger(v);
}

function isCjk(ch) {
  const c = ch.codePointAt(0);
  return (c >= 0x2e80 && c <= 0x9fff) || (c >= 0xac00 && c <= 0xd7af) || (c >= 0xf900 && c <= 0xfaff) ||
    (c >= 0xff00 && c <= 0xffef) || (c >= 0x3000 && c <= 0x303f);
}

/** Fixed width model in 1/100 em, so line breaks do not depend on the device font. */
export function textWidth(text, size) {
  let em100 = 0;
  for (const ch of text) em100 += isCjk(ch) ? 100 : ch === " " ? 28 : /[A-Z]/.test(ch) ? 64 : 54;
  return Math.ceil((em100 * size) / 100);
}

function tokens(text) {
  const out = [];
  let word = "";
  for (const ch of text) {
    if (isCjk(ch)) {
      if (word) out.push(word), (word = "");
      out.push(ch);
    } else if (ch === " ") {
      if (word) out.push(word), (word = "");
      out.push(" ");
    } else word += ch;
  }
  if (word) out.push(word);
  return out;
}

/** Greedy wrap into at most `maxLines` lines of width <= maxW; overflow ends with an ellipsis. */
export function wrapText(text, size, maxW, maxLines) {
  const lines = [];
  let cur = "";
  const toks = tokens(text);
  let i = 0;
  while (i < toks.length && lines.length < maxLines) {
    const t = toks[i];
    const cand = cur + t;
    if (textWidth(cand.trimEnd(), size) <= maxW) {
      cur = cand;
      i += 1;
      continue;
    }
    if (cur.trim() === "") {
      // a single token wider than the line: hard-break it by characters
      let piece = "";
      for (const ch of t) {
        if (textWidth(piece + ch, size) > maxW && piece) break;
        piece += ch;
      }
      lines.push(piece);
      toks[i] = t.slice(piece.length);
      if (toks[i] === "") i += 1;
    } else {
      lines.push(cur.trim());
      cur = "";
      if (t === " ") i += 1;
    }
  }
  let truncated = false;
  if (lines.length < maxLines) {
    if (cur.trim() !== "") lines.push(cur.trim());
  } else {
    truncated = cur.trim() !== "" || toks.slice(i).some((t) => t.trim() !== "");
  }
  if (truncated) {
    let last = lines[maxLines - 1];
    while (last && textWidth(last + ELLIPSIS, size) > maxW) last = [...last].slice(0, -1).join("");
    lines[maxLines - 1] = last.trimEnd() + ELLIPSIS;
  }
  return lines;
}

function fmt(template, values) {
  return template.replace(/\{(\w{1,12})\}/g, (_, k) => (k in values ? String(values[k]) : ""));
}

export function rm(sen) {
  const ringgit = Math.floor(sen / 100);
  const cents = sen % 100;
  const grouped = String(ringgit).replace(/\B(?=(\d{3})+(?!\d))/g, ",");
  return `RM ${grouped}.${String(cents).padStart(2, "0")}`;
}

// ------------------------------------------------------------------------------------------- poster

/**
 * Own enumerable properties of a plain object (prototype Object.prototype or null) copied into a null-prototype
 * record: inherited properties are never read, and objects with any other prototype are refused.
 */
function ownRecord(input, what) {
  if (!input || typeof input !== "object" || Array.isArray(input)) throw new PosterError(`${what} must be an object`);
  const proto = Object.getPrototypeOf(input);
  if (proto !== Object.prototype && proto !== null) throw new PosterError(`${what} must be a plain object`);
  const rec = Object.create(null);
  for (const k of Object.keys(input)) rec[k] = input[k];
  return rec;
}

export function validatePoster(raw) {
  const input = ownRecord(raw, "poster input");
  const allowed = new Set(["name", "species", "ageMonths", "state", "goalSen", "raisedSen", "story", "photoDataUrl"]);
  for (const k of Object.keys(input)) if (!allowed.has(k)) throw new PosterError(`unknown field: ${k}`);
  const name = cleanText(input.name, "name", MAX_NAME, false);
  if (input.species !== "dog" && input.species !== "cat") throw new PosterError("species must be dog or cat");
  if (!isInt(input.ageMonths) || input.ageMonths < 0 || input.ageMonths > MAX_AGE_MONTHS) throw new PosterError("ageMonths must be an integer 0..300");
  if (!isInt(input.state) || !Object.prototype.hasOwnProperty.call(STATES, input.state)) throw new PosterError("state must be a Malaysian state code");
  if (!isInt(input.goalSen) || input.goalSen < 100 || input.goalSen > MAX_GOAL_SEN) throw new PosterError("goalSen must be an integer 100..10000000");
  if (!isInt(input.raisedSen) || input.raisedSen < 0 || input.raisedSen > input.goalSen) throw new PosterError("raisedSen must be an integer 0..goalSen");
  const story = input.story === undefined ? "" : cleanText(input.story, "story", MAX_STORY, true);
  let photo = null;
  if (input.photoDataUrl !== undefined && input.photoDataUrl !== null) {
    const p = input.photoDataUrl;
    if (typeof p !== "string" || p.length > MAX_DATA_URL || !DATA_URL_RE.test(p)) throw new PosterError("photoDataUrl must be a PNG/JPEG data: URL");
    photo = p;
  }
  return { name, species: input.species, ageMonths: input.ageMonths, state: input.state, goalSen: input.goalSen,
    raisedSen: input.raisedSen, story, photoDataUrl: photo };
}

/** Deterministic integer geometry for one poster. */
export function posterLayout(input, lang, size, opts) {
  requireEnabled(opts, "posterLayout");
  if (!Object.prototype.hasOwnProperty.call(LANG_INDEX, lang)) throw new PosterError("lang must be en, ms or zh");
  const key = Object.prototype.hasOwnProperty.call(PRESETS, size) ? PRESETS[size] : size;
  if (!Object.prototype.hasOwnProperty.call(SIZES, key)) throw new PosterError("size must be square, story or a preset");
  const v = validatePoster(input);
  const { w, h } = SIZES[key];
  const S = STRINGS[lang];
  const margin = 72;
  const inner = w - 2 * margin;
  const els = [{ kind: "rect", x: 0, y: 0, w, h, fill: COLORS.bg }];
  const photoH = key === "story" ? 860 : 300;
  els.push({ kind: "photo", x: margin, y: margin, w: inner, h: photoH, fill: COLORS.photo, label: S.photo,
    hasImage: v.photoDataUrl !== null });
  let y = margin + photoH + 64;
  const headSize = key === "story" ? 76 : 64;
  for (const line of wrapText(fmt(S.headline, { name: v.name }), headSize, inner, 2)) {
    y += headSize;
    els.push({ kind: "text", x: margin, y, size: headSize, weight: 700, fill: COLORS.ink, text: line });
    y += 12;
  }
  const ageText = v.ageMonths >= 24 && v.ageMonths % 12 === 0
    ? fmt(S.ageYears, { n: v.ageMonths / 12 }) : fmt(S.age, { n: v.ageMonths });
  const meta = `${S.species[v.species]} · ${ageText} · ${STATES[v.state][LANG_INDEX[lang]]}`;
  const metaSize = 38;
  for (const line of wrapText(meta, metaSize, inner, key === "story" ? 2 : 1)) {
    y += metaSize + 10;
    els.push({ kind: "text", x: margin, y, size: metaSize, weight: 400, fill: COLORS.muted, text: line });
  }
  if (v.story && key === "story") {
    const storySize = 34;
    y += 18;
    for (const line of wrapText(v.story, storySize, inner, 4)) {
      y += storySize + 10;
      els.push({ kind: "text", x: margin, y, size: storySize, weight: 400, fill: COLORS.ink, text: line });
    }
  }
  const pct = Math.floor((v.raisedSen * 100) / v.goalSen);
  const barY = h - margin - 250;
  // lowest baseline of the top block, taken before any progress-block element is pushed
  const topMaxY = els.reduce((m, e) => (e.kind === "text" && e.y > m ? e.y : m), 0);
  els.push({ kind: "text", x: margin, y: barY - 70, size: 38, weight: 700, fill: COLORS.ink,
    text: wrapText(fmt(S.goal, { goal: rm(v.goalSen) }), 38, inner, 1)[0] });
  els.push({ kind: "text", x: margin, y: barY - 20, size: 34, weight: 400, fill: COLORS.muted,
    text: wrapText(fmt(S.raised, { raised: rm(v.raisedSen), pct }), 34, inner, 1)[0] });
  els.push({ kind: "bar", x: margin, y: barY, w: inner, h: 36, fill: COLORS.bar,
    fillW: Math.floor((inner * v.raisedSen) / v.goalSen), fillColor: COLORS.fill });
  els.push({ kind: "text", x: margin, y: barY + 120, size: 40, weight: 700, fill: COLORS.accent,
    text: wrapText(S.cta, 40, inner, 1)[0] });
  els.push({ kind: "text", x: margin, y: h - margin, size: 28, weight: 700, fill: COLORS.muted,
    text: wrapText(S.watermark, 28, inner, 1)[0] });
  // geometry invariant: every text baseline stays inside the canvas and above the progress block
  const textEls = els.filter((e) => e.kind === "text");
  const overflow = topMaxY > barY - 70 - 40 || textEls.some((e) => e.y > h || textWidth(e.text, e.size) > inner);
  const title = fmt(S.title, { name: v.name, goal: rm(v.goalSen) });
  return { schema: SCHEMA_POSTER, lang, langTag: LANG_TAGS[lang], title, size: key, w, h, overflow,
    photoDataUrl: v.photoDataUrl, elements: els };
}

const TITLE_ID_RE = /^[a-z][a-z0-9-]{0,47}$/;

/** Deterministic id for the SVG <title>; a caller with several posters on one page passes a distinct opts.titleId. */
function titleIdFor(layout, opts) {
  const id = hasOwn(opts, "titleId") ? opts.titleId : `furgood-v521-title-${layout.lang}-${layout.size}`;
  if (typeof id !== "string" || !TITLE_ID_RE.test(id)) throw new PosterError("renderSvg: titleId must match ^[a-z][a-z0-9-]{0,47}$");
  return id;
}

/** Self-contained SVG string: escaped text, generic font, no external references. */
export function renderSvg(layout, opts) {
  requireEnabled(opts, "renderSvg");
  if (!layout || layout.schema !== SCHEMA_POSTER || !Array.isArray(layout.elements)) throw new PosterError("renderSvg: layout required");
  const num = (n) => {
    if (!isInt(n) || Math.abs(n) > 100000) throw new PosterError("renderSvg: integer geometry required");
    return String(n);
  };
  // widths, heights, font sizes and the progress fill are never negative
  const dim = (n) => {
    if (isInt(n) && n < 0) throw new PosterError("renderSvg: non-negative size required");
    return num(n);
  };
  const color = (c) => {
    if (typeof c !== "string" || !/^#[0-9a-f]{6}$/.test(c)) throw new PosterError("renderSvg: #rrggbb colour required");
    return c;
  };
  if (!Object.prototype.hasOwnProperty.call(LANG_TAGS, layout.lang) || layout.langTag !== LANG_TAGS[layout.lang]) throw new PosterError("renderSvg: layout language required");
  if (typeof layout.title !== "string" || layout.title === "") throw new PosterError("renderSvg: layout title required");
  const tag = layout.langTag;
  const lng = `lang="${tag}" xml:lang="${tag}"`;
  const tid = titleIdFor(layout, opts);
  const title = escapeXml(layout.title);
  const parts = [`<svg xmlns="http://www.w3.org/2000/svg" width="${dim(layout.w)}" height="${dim(layout.h)}" viewBox="0 0 ${dim(layout.w)} ${dim(layout.h)}" role="img" aria-labelledby="${tid}" aria-label="${title}" ${lng}>`,
    `<title id="${tid}" ${lng}>${title}</title>`];
  for (const e of layout.elements) {
    if (!e || typeof e !== "object") throw new PosterError("renderSvg: element must be an object");
    if (e.kind === "rect") {
      parts.push(`<rect x="${num(e.x)}" y="${num(e.y)}" width="${dim(e.w)}" height="${dim(e.h)}" fill="${color(e.fill)}"/>`);
    } else if (e.kind === "photo") {
      parts.push(`<rect x="${num(e.x)}" y="${num(e.y)}" width="${dim(e.w)}" height="${dim(e.h)}" rx="24" fill="${color(e.fill)}"/>`);
      if (e.hasImage && typeof layout.photoDataUrl === "string" && DATA_URL_RE.test(layout.photoDataUrl)) {
        parts.push(`<image x="${num(e.x)}" y="${num(e.y)}" width="${dim(e.w)}" height="${dim(e.h)}" preserveAspectRatio="xMidYMid slice" href="${escapeXml(layout.photoDataUrl)}"/>`);
      } else {
        parts.push(`<text x="${num(e.x + Math.floor(e.w / 2))}" y="${num(e.y + Math.floor(e.h / 2))}" font-family="sans-serif" font-size="40" text-anchor="middle" fill="${color(COLORS.muted)}" ${lng}>${escapeXml(String(e.label))}</text>`);
      }
    } else if (e.kind === "text") {
      parts.push(`<text x="${num(e.x)}" y="${num(e.y)}" font-family="sans-serif" font-size="${dim(e.size)}" font-weight="${dim(e.weight)}" fill="${color(e.fill)}" ${lng}>${escapeXml(String(e.text))}</text>`);
    } else if (e.kind === "bar") {
      if (!isInt(e.fillW) || !isInt(e.w) || e.fillW > e.w) throw new PosterError("renderSvg: progress fill wider than its track");
      parts.push(`<rect x="${num(e.x)}" y="${num(e.y)}" width="${dim(e.w)}" height="${dim(e.h)}" rx="18" fill="${color(e.fill)}"/>`);
      parts.push(`<rect x="${num(e.x)}" y="${num(e.y)}" width="${dim(e.fillW)}" height="${dim(e.h)}" rx="18" fill="${color(e.fillColor)}"/>`);
    } else {
      throw new PosterError("renderSvg: unknown element");
    }
  }
  parts.push("</svg>");
  return parts.join("");
}

/** Draw a layout onto a Canvas 2D context (fillText never interprets markup). */
export function renderCanvas(ctx, layout, image, opts) {
  requireEnabled(opts, "renderCanvas");
  if (!ctx || typeof ctx.fillRect !== "function" || typeof ctx.fillText !== "function") throw new PosterError("renderCanvas: 2D context required");
  if (!layout || layout.schema !== SCHEMA_POSTER || !Array.isArray(layout.elements)) throw new PosterError("renderCanvas: layout required");
  for (const e of layout.elements) {
    if (!e || typeof e !== "object") throw new PosterError("renderCanvas: element must be an object");
    if (e.kind === "rect" || e.kind === "photo") {
      ctx.fillStyle = e.fill;
      ctx.fillRect(e.x, e.y, e.w, e.h);
      if (e.kind === "photo" && image && typeof ctx.drawImage === "function") {
        const c = cropBounds(image.width, image.height, e.w, e.h, 0.5, 0.5);
        ctx.drawImage(image, c.sx, c.sy, c.sw, c.sh, e.x, e.y, e.w, e.h);
      }
    } else if (e.kind === "text") {
      ctx.fillStyle = e.fill;
      ctx.font = `${e.weight} ${e.size}px sans-serif`;
      ctx.fillText(e.text, e.x, e.y);
    } else if (e.kind === "bar") {
      ctx.fillStyle = e.fill;
      ctx.fillRect(e.x, e.y, e.w, e.h);
      ctx.fillStyle = e.fillColor;
      ctx.fillRect(e.x, e.y, e.fillW, e.h);
    }
  }
  return layout.elements.length;
}

/** One-click share text for WhatsApp / Instagram captions (no links, escaped by the caller's medium). */
export function shareCaption(input, lang, opts) {
  requireEnabled(opts, "shareCaption");
  if (!Object.prototype.hasOwnProperty.call(LANG_INDEX, lang)) throw new PosterError("lang must be en, ms or zh");
  const v = validatePoster(input);
  const S = STRINGS[lang];
  const pct = Math.floor((v.raisedSen * 100) / v.goalSen);
  return [fmt(S.headline, { name: v.name }), fmt(S.goal, { goal: rm(v.goalSen) }),
    fmt(S.raised, { raised: rm(v.raisedSen), pct }), S.watermark].join("\n");
}

// ------------------------------------------------------------------------------------------- photo enhancer

export const ENHANCE_LIMITS = Object.freeze({
  exposure: Object.freeze([-1, 1, 0]), // EV stops
  contrast: Object.freeze([0.5, 1.5, 1]),
  warmth: Object.freeze([-0.3, 0.3, 0]),
});

function clampFinite(v, [lo, hi, dflt]) {
  if (typeof v !== "number" || !Number.isFinite(v)) return dflt;
  return Math.min(hi, Math.max(lo, v));
}

/** Clamp every parameter into range; non-finite or missing values fall back to the neutral default. */
export function enhanceParams(p) {
  const src = p && typeof p === "object" ? p : {};
  return {
    exposure: clampFinite(src.exposure, ENHANCE_LIMITS.exposure),
    contrast: clampFinite(src.contrast, ENHANCE_LIMITS.contrast),
    warmth: clampFinite(src.warmth, ENHANCE_LIMITS.warmth),
  };
}

/** Three 256-entry lookup tables (R, G, B); integer output 0..255. */
export function buildLut(params) {
  const p = enhanceParams(params);
  const gain = Math.pow(2, p.exposure);
  const luts = [new Uint8Array(256), new Uint8Array(256), new Uint8Array(256)];
  const chan = [1 + p.warmth, 1, 1 - p.warmth];
  for (let i = 0; i < 256; i++) {
    const base = ((i / 255) * gain - 0.5) * p.contrast + 0.5;
    for (let c = 0; c < 3; c++) {
      const v = Math.round(Math.min(1, Math.max(0, base * chan[c])) * 255);
      luts[c][i] = v;
    }
  }
  return luts;
}

function checkImage(w, h, rgba) {
  if (!isInt(w) || !isInt(h) || w < 1 || h < 1 || w > MAX_SIDE || h > MAX_SIDE || w * h > MAX_PIXELS) throw new PosterError("image size out of range");
  if (!(rgba instanceof Uint8ClampedArray || rgba instanceof Uint8Array) || rgba.length !== w * h * 4) throw new PosterError("rgba must be a w*h*4 byte array");
}

/** Return a new RGBA array with the LUT applied (alpha unchanged). */
export function applyEnhance(w, h, rgba, params, opts) {
  requireEnabled(opts, "applyEnhance");
  checkImage(w, h, rgba);
  const [lr, lg, lb] = buildLut(params);
  const out = new Uint8ClampedArray(rgba.length);
  for (let i = 0; i < rgba.length; i += 4) {
    out[i] = lr[rgba[i]];
    out[i + 1] = lg[rgba[i + 1]];
    out[i + 2] = lb[rgba[i + 2]];
    out[i + 3] = rgba[i + 3];
  }
  return out;
}

/** Mean luma (BT.601, integer 0..255) — before/after brightness readout. */
export function meanLuma(w, h, rgba) {
  checkImage(w, h, rgba);
  let sum = 0;
  for (let i = 0; i < rgba.length; i += 4) sum += 299 * rgba[i] + 587 * rgba[i + 1] + 114 * rgba[i + 2];
  return Math.round(sum / (1000 * w * h));
}

/**
 * Largest crop of the source with the target aspect ratio, centred on (fx, fy) in [0, 1] and kept inside the
 * image. All outputs are integers with 0 <= sx, sy and sx + sw <= srcW, sy + sh <= srcH.
 */
export function cropBounds(srcW, srcH, dstW, dstH, fx, fy) {
  for (const v of [srcW, srcH, dstW, dstH]) if (!isInt(v) || v < 1 || v > MAX_SIDE * 4) throw new PosterError("cropBounds: positive integer sizes required");
  const cx = clampFinite(fx, [0, 1, 0.5]);
  const cy = clampFinite(fy, [0, 1, 0.5]);
  let sw = srcW;
  let sh = Math.floor((srcW * dstH) / dstW);
  if (sh > srcH) {
    sh = srcH;
    sw = Math.max(1, Math.min(srcW, Math.floor((srcH * dstW) / dstH)));
  }
  sh = Math.max(1, sh);
  const sx = Math.min(srcW - sw, Math.max(0, Math.round(cx * srcW - sw / 2)));
  const sy = Math.min(srcH - sh, Math.max(0, Math.round(cy * srcH - sh / 2)));
  return { sx, sy, sw, sh };
}

function rate(v, what) {
  if (typeof v !== "number" || !Number.isFinite(v) || v < 0 || v > 1) throw new PosterError(`${what}: rate in [0, 1] required`);
  return v;
}

/**
 * Honest before/after adoption-rate delta. `rateTable` maps a photo-count bucket (0, 1, 2, 3, 4, 5 = "5+") to
 * an observed rate supplied by the caller (e.g. from the out-of-fold evidence tab); nothing is invented here.
 * Pixel edits alone never change the modelled rate, because the model does not see pixels.
 */
export function photoAdoptionDelta(input, opts) {
  requireEnabled(opts, "photoAdoptionDelta");
  const rec = ownRecord(input, "photoAdoptionDelta input");
  const { photosBefore, photosAfter, rateTable, pixelsEdited } = rec;
  if (!Array.isArray(rateTable) || rateTable.length !== 6) throw new PosterError("rateTable must have 6 entries (0..4, 5+)");
  const table = rateTable.map((r, i) => rate(r, `rateTable[${i}]`));
  for (const [v, what] of [[photosBefore, "photosBefore"], [photosAfter, "photosAfter"]]) {
    if (!isInt(v) || v < 0 || v > 30) throw new PosterError(`${what}: integer 0..30 required`);
  }
  const before = table[Math.min(5, photosBefore)];
  const after = table[Math.min(5, photosAfter)];
  const deltaPp = Math.round((after - before) * 10000) / 100;
  return {
    schema: SCHEMA_ENHANCE,
    before,
    after,
    delta_pp: deltaPp,
    pixel_edit_effect_pp: 0,
    pixel_edit_modelled: false,
    note: pixelsEdited === true && photosBefore === photosAfter
      ? "Pixel edits are not an input to the model; the modelled change is 0."
      : "Only the photo count is modelled; the change comes from the photo count alone.",
  };
}

// ------------------------------------------------------------------------------------------- mount

/**
 * Page entry point. Inert (touches nothing, returns { mounted: false }) unless `loc.search` carries exactly
 * `v521=1`. When on, it only appends one container under `root` and never fetches anything.
 */
export function mountPoster(doc, loc, root, lang) {
  const search = loc && typeof loc.search === "string" ? loc.search : "";
  if (!isEnabled(search)) return { mounted: false };
  if (!doc || typeof doc.createElement !== "function" || !root || typeof root.appendChild !== "function") return { mounted: false };
  const l = typeof lang === "string" && Object.prototype.hasOwnProperty.call(LANG_TAGS, lang) ? lang : "en";
  const box = doc.createElement("section");
  box.setAttribute("data-v521", "poster");
  box.setAttribute("lang", LANG_TAGS[l]);
  box.setAttribute("aria-label", STRINGS[l].region);
  root.appendChild(box);
  return { mounted: true, container: box };
}

// ------------------------------------------------------------------------------------------- viewport geometry

/**
 * The /v52/ page geometry this poster would sit in, taken from the shipped stylesheets: body max-width 1180 px
 * with 18 px side padding (10 px at max-width 480 px, web/v51/styles_v51.css), a .card with 16 px padding
 * (12 px at max-width 480 px) and a 1 px border. scripts/v521_judge_leap_verify.py re-derives these numbers
 * from the CSS files and fails if they drift.
 */
export const PAGE_GEOMETRY = deepFreeze({
  bodyMaxWidth: 1180,
  narrowBreakpoint: 480,
  bodyPad: { wide: 18, narrow: 10 },
  cardPad: { wide: 16, narrow: 12 },
  cardBorder: 1,
});
export const VIEWPORTS = deepFreeze([[360, 800], [390, 844], [1440, 900]]);

/**
 * Offline deterministic layout check (not a measurement on a real phone): the poster is shown at
 * min(natural width, card content width) and scaled uniformly. Returns integer CSS px (floored) for the
 * rendered box and the smallest rendered text size, plus whether anything overflows horizontally.
 */
export function fitToViewport(vw, vh, size, opts) {
  requireEnabled(opts, "fitToViewport");
  if (!isInt(vw) || !isInt(vh) || vw < 240 || vh < 240 || vw > 8192 || vh > 8192) throw new PosterError("fitToViewport: viewport 240..8192 px required");
  const key = Object.prototype.hasOwnProperty.call(PRESETS, size) ? PRESETS[size] : size;
  if (!Object.prototype.hasOwnProperty.call(SIZES, key)) throw new PosterError("size must be square, story or a preset");
  const g = PAGE_GEOMETRY;
  const narrow = vw <= g.narrowBreakpoint;
  const body = Math.min(vw, g.bodyMaxWidth) - 2 * (narrow ? g.bodyPad.narrow : g.bodyPad.wide);
  const content = body - 2 * (narrow ? g.cardPad.narrow : g.cardPad.wide) - 2 * g.cardBorder;
  const { w, h } = SIZES[key];
  const shownW = Math.min(w, content);
  const scale = shownW / w;
  const minFont = 28; // the watermark, the smallest text on the poster
  return {
    viewport: [vw, vh], narrow, contentWidth: content, size: key,
    shownWidth: Math.floor(shownW), shownHeight: Math.floor(h * scale),
    scaleMilli: Math.floor(scale * 1000), minTextPx: Math.floor(minFont * scale * 10) / 10,
    horizontalOverflow: shownW > content || content <= 0,
    fitsHeight: Math.floor(h * scale) <= vh,
    method: "offline deterministic geometry from the shipped CSS, not a real-phone measurement",
  };
}
