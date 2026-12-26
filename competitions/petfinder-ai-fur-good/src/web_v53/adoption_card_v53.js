// adoption_card_v53.js — AI Fur Good v5.3 (default OFF): trilingual (EN / BM / ZH) client-side Canvas adoption
// fundraising card for WhatsApp status and Instagram, plus a client-side photo exposure / composition preview and
// cost ledger. Pure ES module, zero dependencies, zero network: no fetch, no XHR, no sockets, no uploads.
//
// Kept outside web/ so the Pages deploy tree is unchanged: not served, and not loaded by /v52/, /v51/, /v5/ or
// the site root. A later v5.3 release would copy it under web/. Every entry point throws unless called with
// { enabled: true }. Layout, cost lines, lookup table and crop are integer rules shared with the Python twin
// src/v53_adoption_card.py; tests/fixtures/v53_card_parity.json (written by the twin) is checked by
// tests/test_web_v53.mjs. Text is measured with a fixed width model, not the device font, so line breaks are the
// same everywhere. The card is a digital share image only: simulated-demo watermark, illustrative integer-sen
// amounts, no payment fields, links, phone numbers or IDs. Academic competition entry, MIT.

export const V53_FLAGS = Object.freeze({ adoption_card: false, photo_enhance: false });
export const SCHEMA_CARD = "furgood-v53-adoption-card/1";
export const SCHEMA_ENHANCE = "furgood-v53-photo-enhance/1";
export const LANGS = Object.freeze(["en", "ms", "zh"]);
export const FORMATS = Object.freeze({
  wa_status: Object.freeze([1080, 1920, Object.freeze([9, 16])]),
  ig_story: Object.freeze([1080, 1920, Object.freeze([9, 16])]),
  ig_square: Object.freeze([1080, 1080, Object.freeze([1, 1])]),
  ig_portrait: Object.freeze([1080, 1350, Object.freeze([4, 5])]),
});
const PHOTO_PERMILLE = Object.freeze({ wa_status: 480, ig_story: 480, ig_square: 340, ig_portrait: 400 });
const MARGIN = 72, BLOCK_GAP = 16, PHOTO_GAP = 40, PHOTO_MIN = 200, PHOTO_STEP = 40;
const TEXT_SCALES = Object.freeze([100, 85, 72]);
const MAX_NICKNAME = 24, MAX_AGE_MONTHS = 300, MAX_PIXELS = 4000000, MAX_SIDE = 8192;
const ELLIPSIS = "\u2026";

export const STATES = Object.freeze({
  41336: ["Johor", "Johor", "柔佛"], 41325: ["Kedah", "Kedah", "吉打"], 41367: ["Kelantan", "Kelantan", "吉兰丹"],
  41401: ["Kuala Lumpur", "Kuala Lumpur", "吉隆坡"], 41415: ["Labuan", "Labuan", "纳闽"],
  41324: ["Melaka", "Melaka", "马六甲"], 41332: ["Negeri Sembilan", "Negeri Sembilan", "森美兰"],
  41335: ["Pahang", "Pahang", "彭亨"], 41330: ["Perak", "Perak", "霹雳"], 41380: ["Perlis", "Perlis", "玻璃市"],
  41327: ["Pulau Pinang", "Pulau Pinang", "槟城"], 41345: ["Sabah", "Sabah", "沙巴"],
  41342: ["Sarawak", "Sarawak", "砂拉越"], 41326: ["Selangor", "Selangor", "雪兰莪"],
  41361: ["Terengganu", "Terengganu", "登嘉楼"],
});

export const TIER_RULES = Object.freeze([
  ["R1", "any", "food", [["dry_food_month", 15000]]],
  ["R2", "not_sterilised", "spay_neuter", [["spay_neuter", 25000]]],
  ["R2", "not_vaccinated", "medical", [["vaccination", 12000], ["deworming", 3000]]],
  ["R2", "else", "food", [["dry_food_month", 15000], ["foster_supplies", 10000]]],
  ["R3", "any", "foster", [["foster_board_month", 20000], ["foster_board_month", 20000], ["foster_supplies", 10000]]],
]);

export const STR = Object.freeze({
  en: {
    kicker: "Looking for a home \u00b7 {state}", title_named: "Adopt {name}",
    title_unnamed: "Adopt this {species}", species_dog: "dog", species_cat: "cat",
    age_month: "1 month", age_months: "{n} months", age_year: "1 year", age_years: "{n} years",
    gender_male: "Male", gender_female: "Female", gender_mixed: "Mixed group",
    vacc_yes: "Vaccinated", vacc_no: "Not yet vaccinated", steril_yes: "Sterilised", steril_no: "Not sterilised",
    facts: "{age} \u00b7 {gender} \u00b7 {vacc} \u00b7 {steril}",
    heading: "Illustrative care costs", no_campaign: "No campaign suggested for this listing.",
    item_dry_food_month: "Dry food, 1 month", item_spay_neuter: "Spay / neuter", item_vaccination: "Vaccination",
    item_deworming: "Deworming", item_foster_supplies: "Foster supplies",
    item_foster_board_month: "Foster boarding, 1 month", item_line: "{label} \u2014 {amount}",
    total: "Total (estimate): {amount}",
    disclaimer: "Simulated demo card. Amounts are illustrative; the shelter confirms them with a vet quote. " +
      "No payment is collected here.",
    cta: "Ask the shelter about adoption through its PetFinder.my listing.",
    watermark: "SIMULATED \u00b7 DEMO",
  },
  ms: {
    kicker: "Mencari rumah \u00b7 {state}", title_named: "Jom adopsi {name}",
    title_unnamed: "Jom adopsi {species} ini", species_dog: "anjing", species_cat: "kucing",
    age_month: "1 bulan", age_months: "{n} bulan", age_year: "1 tahun", age_years: "{n} tahun",
    gender_male: "Jantan", gender_female: "Betina", gender_mixed: "Kumpulan campuran",
    vacc_yes: "Sudah divaksin", vacc_no: "Belum divaksin", steril_yes: "Sudah dimandulkan", steril_no: "Belum dimandulkan",
    facts: "{age} \u00b7 {gender} \u00b7 {vacc} \u00b7 {steril}",
    heading: "Anggaran kos penjagaan (ilustrasi)", no_campaign: "Tiada kempen dicadangkan untuk senarai ini.",
    item_dry_food_month: "Makanan kering, 1 bulan", item_spay_neuter: "Pemandulan", item_vaccination: "Vaksinasi",
    item_deworming: "Ubat cacing", item_foster_supplies: "Bekalan jagaan sementara",
    item_foster_board_month: "Jagaan sementara, 1 bulan", item_line: "{label} \u2014 {amount}",
    total: "Jumlah (anggaran): {amount}",
    disclaimer: "Kad demo simulasi. Jumlah adalah ilustrasi; pihak shelter mengesahkannya dengan sebut harga " +
      "doktor haiwan. Tiada bayaran dikutip di sini.",
    cta: "Tanya pihak shelter tentang adopsi melalui senarai PetFinder.my.",
    watermark: "SIMULASI \u00b7 DEMO",
  },
  zh: {
    kicker: "正在寻找家 \u00b7 {state}", title_named: "领养{name}", title_unnamed: "领养这只{species}",
    species_dog: "狗狗", species_cat: "猫咪",
    age_month: "1个月", age_months: "{n}个月", age_year: "1岁", age_years: "{n}岁",
    gender_male: "公", gender_female: "母", gender_mixed: "混合组",
    vacc_yes: "已接种疫苗", vacc_no: "未接种疫苗", steril_yes: "已绝育", steril_no: "未绝育",
    facts: "{age} \u00b7 {gender} \u00b7 {vacc} \u00b7 {steril}",
    heading: "护理费用示例（估算）", no_campaign: "此刊登暂无建议的筹款活动。",
    item_dry_food_month: "干粮（1个月）", item_spay_neuter: "绝育手术", item_vaccination: "疫苗接种",
    item_deworming: "驱虫", item_foster_supplies: "寄养用品", item_foster_board_month: "寄养（1个月）",
    item_line: "{label} \u2014 {amount}", total: "合计（估算）：{amount}",
    disclaimer: "模拟演示卡片。金额仅为示例，由收容所根据兽医报价确认。此处不收取任何款项。",
    cta: "请通过 PetFinder.my 上的刊登信息向收容所咨询领养。",
    watermark: "模拟 \u00b7 演示",
  },
});

const LISTING_KEYS = ["species", "age_months", "gender", "vaccinated", "sterilised", "state", "risk_band", "nickname"];
const REQUIRED_KEYS = LISTING_KEYS.slice(0, 7);
const HEX_RUN_RE = /[0-9A-Fa-f]{9}/;
const LETTER_RE = /^\p{L}$/u;

export class CardError extends Error {}

function requireEnabled(opts, name) {
  if (!opts || opts.enabled !== true) throw new CardError(`v5.3 ${name} is off by default; pass { enabled: true }`);
}
const isInt = (v) => typeof v === "number" && Number.isInteger(v);

// ------------------------------------------------------------------------------------------------ text model
export function isCjk(ch) {
  const o = ch.codePointAt(0);
  return (o >= 0x2e80 && o <= 0x9fff) || (o >= 0xf900 && o <= 0xfaff) || (o >= 0xff00 && o <= 0xffef);
}
export function charEm(ch) {
  if (isCjk(ch)) return 1000;
  if (ch === " ") return 280;
  if ("mwMW\u2014".includes(ch)) return 900;
  if ((ch >= "A" && ch <= "Z") || (ch >= "0" && ch <= "9")) return 640;
  return 560;
}
export function textWidth(text, size) {
  let em = 0;
  for (const ch of text) em += charEm(ch);
  return Math.floor((em * size) / 1000);
}
function tokens(text) {
  const out = [];
  let cur = "", space = false;
  for (const ch of text) {
    if (ch === " ") {
      if (cur) { out.push([cur, space]); cur = ""; }
      space = true;
    } else if (isCjk(ch)) {
      if (cur) { out.push([cur, space]); cur = ""; space = false; }
      out.push([ch, space]);
      space = false;
    } else cur += ch;
  }
  if (cur) out.push([cur, space]);
  return out;
}
function emOf(text) {
  let em = 0;
  for (const ch of text) em += charEm(ch);
  return em;
}
function hardBreak(token, size, maxW) {
  const parts = [];
  let cur = "", curEm = 0;
  for (const ch of token) {
    const e = charEm(ch);
    if (cur && Math.floor(((curEm + e) * size) / 1000) > maxW) { parts.push(cur); cur = ch; curEm = e; }
    else { cur += ch; curEm += e; }
  }
  if (cur) parts.push(cur);
  return parts;
}
function rstripSpaces(s) {
  let end = s.length;
  while (end > 0 && s[end - 1] === " ") end -= 1;
  return s.slice(0, end);
}
export function wrapText(text, size, maxW, maxLines) {
  let lines = [], line = "", lineEm = 0;
  for (const [tok, space] of tokens(text)) {
    const tokEm = emOf(tok);
    const candEm = !line ? tokEm : lineEm + (space ? charEm(" ") : 0) + tokEm;
    if (Math.floor((candEm * size) / 1000) <= maxW) {
      line = !line ? tok : line + (space ? " " : "") + tok;
      lineEm = candEm;
      continue;
    }
    if (line) lines.push(line);
    const pieces = Math.floor((tokEm * size) / 1000) > maxW ? hardBreak(tok, size, maxW) : [tok];
    lines.push(...pieces.slice(0, -1));
    line = pieces[pieces.length - 1];
    lineEm = emOf(line);
  }
  if (line) lines.push(line);
  if (lines.length > maxLines) {
    let last = Array.from(lines[maxLines - 1]);
    while (last.length && textWidth(last.join("") + ELLIPSIS, size) > maxW) last.pop();
    lines = lines.slice(0, maxLines - 1).concat([rstripSpaces(last.join("")) + ELLIPSIS]);
  }
  return lines;
}
export function rmLabel(sen) {
  if (!isInt(sen) || sen < 0) throw new CardError("amount must be a non-negative integer number of sen");
  return `RM ${Math.floor(sen / 100)}.${String(sen % 100).padStart(2, "0")}`;
}
function fmt(template, values) {
  let out = template;
  for (const k of Object.keys(values).sort()) out = out.split("{" + k + "}").join(values[k]);
  return out;
}

// --------------------------------------------------------------------------------------------------- listing
export function validateListing(listing) {
  if (!listing || typeof listing !== "object" || Array.isArray(listing)) throw new CardError("listing must be an object");
  const extra = Object.keys(listing).filter((k) => !LISTING_KEYS.includes(k)).sort();
  if (extra.length) throw new CardError(`unknown listing fields refused: ${extra.join(", ")}`);
  const missing = REQUIRED_KEYS.filter((k) => !Object.prototype.hasOwnProperty.call(listing, k));
  if (missing.length) throw new CardError(`missing listing fields: ${missing.join(", ")}`);
  if (!["dog", "cat"].includes(listing.species)) throw new CardError("species must be 'dog' or 'cat'");
  if (!isInt(listing.age_months) || listing.age_months < 0 || listing.age_months > MAX_AGE_MONTHS)
    throw new CardError(`age_months must be an integer in [0, ${MAX_AGE_MONTHS}]`);
  if (!["male", "female", "mixed"].includes(listing.gender)) throw new CardError("gender must be 'male', 'female' or 'mixed'");
  for (const k of ["vaccinated", "sterilised"]) if (typeof listing[k] !== "boolean") throw new CardError(`${k} must be true or false`);
  if (!isInt(listing.state) || !Object.prototype.hasOwnProperty.call(STATES, listing.state))
    throw new CardError("state must be a PetFinder.my state code");
  if (!["R0", "R1", "R2", "R3"].includes(listing.risk_band)) throw new CardError("risk_band must be R0, R1, R2 or R3");
  const nick = listing.nickname;
  if (nick !== undefined && nick !== null) {
    const chars = typeof nick === "string" ? Array.from(nick) : [];
    if (typeof nick !== "string" || chars.length < 1 || chars.length > MAX_NICKNAME)
      throw new CardError(`nickname must be 1-${MAX_NICKNAME} characters`);
    for (const ch of chars)
      if (!" -'".includes(ch) && !LETTER_RE.test(ch)) throw new CardError("nickname may hold letters, spaces, hyphens and apostrophes only");
    if (HEX_RUN_RE.test(nick.normalize("NFKC"))) throw new CardError("nickname looks like an ID (9+ hex characters) and is refused");
    if (nick !== nick.trim() || nick.includes("  ")) throw new CardError("nickname has leading, trailing or double spaces");
  }
  return listing;
}
export function campaignItems(listing) {
  for (const [band, cond, tier, items] of TIER_RULES) {
    if (band !== listing.risk_band) continue;
    if (cond === "any" || (cond === "not_sterilised" && !listing.sterilised) ||
        (cond === "not_vaccinated" && !listing.vaccinated) || cond === "else")
      return [tier, items.map(([key, amount_sen]) => ({ key, amount_sen }))];
  }
  return [null, []];
}
function ageText(s, months) {
  if (months < 12) return months === 1 ? s.age_month : fmt(s.age_months, { n: String(months) });
  const years = Math.floor(months / 12);
  return years === 1 ? s.age_year : fmt(s.age_years, { n: String(years) });
}

// ------------------------------------------------------------------------------------------------- card spec
function layout(blocks, w, photoH) {
  const contentW = w - 2 * MARGIN;
  let y = MARGIN + photoH + PHOTO_GAP;
  const out = [];
  for (const [role, text, size, bold, maxLines] of blocks) {
    const lh = Math.floor((size * 5 + 2) / 4);
    const lines = [];
    for (const ln of wrapText(text, size, contentW, maxLines)) {
      lines.push({ text: ln, x: MARGIN, y, w: textWidth(ln, size) });
      y += lh;
    }
    out.push({ role, size, bold, text, lines });
    y += BLOCK_GAP;
  }
  return [out, y - BLOCK_GAP];
}

/** Deterministic card layout (canvas pixels, textBaseline "top"). Same result as the Python twin. */
export function buildCardSpec(listing, lang = "en", format = "wa_status", opts = {}) {
  requireEnabled(opts, "adoption card");
  if (!LANGS.includes(lang)) throw new CardError(`lang must be one of ${LANGS.join(", ")}`);
  if (!Object.prototype.hasOwnProperty.call(FORMATS, format)) throw new CardError(`format must be one of ${Object.keys(FORMATS).sort().join(", ")}`);
  validateListing(listing);
  const s = STR[lang];
  const li = LANGS.indexOf(lang);
  const [w, h] = FORMATS[format];
  const species = s["species_" + listing.species];
  const nick = listing.nickname;
  const title = nick ? fmt(s.title_named, { name: nick }) : fmt(s.title_unnamed, { species });
  const facts = fmt(s.facts, {
    age: ageText(s, listing.age_months), gender: s["gender_" + listing.gender],
    vacc: s[listing.vaccinated ? "vacc_yes" : "vacc_no"], steril: s[listing.sterilised ? "steril_yes" : "steril_no"],
  });
  const [tier, items] = campaignItems(listing);
  const total = items.reduce((a, i) => a + i.amount_sen, 0);
  const blocks = [["kicker", fmt(s.kicker, { state: STATES[listing.state][li] }), 32, false, 1],
    ["title", title, 60, true, 2], ["facts", facts, 34, false, 2]];
  if (items.length) {
    blocks.push(["heading", s.heading, 30, true, 1]);
    for (const i of items) blocks.push(["item", fmt(s.item_line, { label: s["item_" + i.key], amount: rmLabel(i.amount_sen) }), 30, false, 1]);
    blocks.push(["total", fmt(s.total, { amount: rmLabel(total) }), 34, true, 1]);
  } else blocks.push(["no_campaign", s.no_campaign, 30, false, 2]);
  blocks.push(["disclaimer", s.disclaimer, 24, false, 4], ["cta", s.cta, 28, false, 2]);
  let laid = null, bottom = 0, photoH = 0;
  for (const scale of TEXT_SCALES) {
    const scaled = blocks.map(([r, t, sz, b, n]) => [r, t, Math.floor((sz * scale) / 100), b, n]);
    photoH = Math.floor((h * PHOTO_PERMILLE[format]) / 1000);
    while (photoH >= PHOTO_MIN) {
      [laid, bottom] = layout(scaled, w, photoH);
      if (bottom <= h - MARGIN) break;
      laid = null;
      photoH -= PHOTO_STEP;
    }
    if (laid !== null) break;
  }
  if (laid === null) throw new CardError(`card text does not fit the ${format} format`);
  return {
    schema: SCHEMA_CARD, lang, format, width: w, height: h,
    photo: { x: MARGIN, y: MARGIN, w: w - 2 * MARGIN, h: photoH },
    blocks: laid, bottom,
    campaign: { tier, items, total_sen: total, illustrative: true, simulated: true, payment_fields: 0 },
    watermark: s.watermark, share_text: laid.map((b) => b.text).concat([s.watermark]).join("\n"),
  };
}

/** Draw a card spec on a 2D context. opts: { enabled: true, photo?: CanvasImageSource, crop?: {x,y,w,h} }. */
export function renderCard(ctx, spec, opts = {}) {
  requireEnabled(opts, "adoption card");
  if (!spec || spec.schema !== SCHEMA_CARD) throw new CardError("not a v5.3 card spec");
  let c = null;
  if (opts.photo) {
    const pw = opts.photo.width, ph = opts.photo.height;
    if (!isInt(pw) || !isInt(ph) || pw < 1 || ph < 1) throw new CardError("photo must have positive integer width and height");
    c = opts.crop || { x: 0, y: 0, w: pw, h: ph };
    // Item 464 N-3: a crop must be a non-empty integer rectangle inside the photo (no divide by zero).
    if (![c.x, c.y, c.w, c.h].every(isInt) || c.w < 1 || c.h < 1 || c.x < 0 || c.y < 0 || c.x + c.w > pw || c.y + c.h > ph)
      throw new CardError("crop must be a non-empty integer rectangle inside the photo");
  }
  ctx.save();
  ctx.fillStyle = "#fffaf2";
  ctx.fillRect(0, 0, spec.width, spec.height);
  const p = spec.photo;
  if (opts.photo) {
    const scale = Math.max(p.w / c.w, p.h / c.h);
    const sw = Math.floor(p.w / scale), sh = Math.floor(p.h / scale);
    const sx = c.x + Math.floor((c.w - sw) / 2), sy = c.y + Math.floor((c.h - sh) / 2);
    ctx.drawImage(opts.photo, sx, sy, sw, sh, p.x, p.y, p.w, p.h);
  } else {
    ctx.fillStyle = "#e8e1d6";
    ctx.fillRect(p.x, p.y, p.w, p.h);
  }
  ctx.textBaseline = "top";
  ctx.textAlign = "left";
  for (const b of spec.blocks) {
    ctx.font = `${b.bold ? "700" : "400"} ${b.size}px system-ui, "Noto Sans", "Noto Sans SC", sans-serif`;
    ctx.fillStyle = b.role === "disclaimer" ? "#5b4b3a" : "#1f1a14";
    for (const ln of b.lines) ctx.fillText(ln.text, ln.x, ln.y);
  }
  ctx.globalAlpha = 0.14;
  ctx.fillStyle = "#8a1c1c";
  ctx.font = `700 96px system-ui, "Noto Sans", "Noto Sans SC", sans-serif`;
  ctx.textAlign = "center";
  ctx.translate(spec.width / 2, spec.height / 2);
  ctx.rotate(-0.35);
  ctx.fillText(spec.watermark, 0, 0);
  ctx.restore();
  return { drawn: true, lines: spec.blocks.reduce((a, b) => a + b.lines.length, 0) };
}

// ------------------------------------------------------------------------------------------- photo enhance
function checkImage(width, height, rgba, maxPixels) {
  if (!isInt(width) || !isInt(height) || width < 1 || height < 1 || width > MAX_SIDE || height > MAX_SIDE)
    throw new CardError(`image sides must be integers in [1, ${MAX_SIDE}]`);
  if (width * height > maxPixels) throw new CardError(`image larger than ${maxPixels} pixels`);
  if (!(rgba instanceof Uint8Array || rgba instanceof Uint8ClampedArray) || rgba.length !== width * height * 4)
    throw new CardError("rgba must be width*height*4 bytes");
}
export function luminanceHistogram(rgba) {
  const hist = new Array(256).fill(0);
  for (let i = 0; i < rgba.length; i += 4) hist[(77 * rgba[i] + 150 * rgba[i + 1] + 29 * rgba[i + 2] + 128) >> 8] += 1;
  return hist;
}
const round3 = (x) => Math.floor(x * 1000 + 0.5) / 1000;
export function exposureParams(hist) {
  const n = hist.reduce((a, b) => a + b, 0);
  if (n <= 0) throw new CardError("empty histogram");
  const skip = Math.floor((n * 2) / 100);
  let cum = 0, lo = 0, hi = 255;
  for (let v = 0; v < 256; v++) { cum += hist[v]; if (cum > skip) { lo = v; break; } }
  cum = 0;
  for (let v = 0; v < 256; v++) { cum += hist[v]; if (cum >= n - skip) { hi = v; break; } }
  if (hi - lo < 102) {
    const mid2 = lo + hi;
    lo = Math.max(0, Math.floor((mid2 - 102) / 2));
    hi = lo + 102;
    if (hi > 255) { hi = 255; lo = 153; }
  }
  const span = hi - lo;
  let acc = 0.0;
  for (let v = 0; v < 256; v++) {
    if (hist[v]) { const t = (v - lo) / span; acc += hist[v] * (t < 0 ? 0.0 : t > 1 ? 1.0 : t); }
  }
  const mean = acc / n;
  let gamma = 1.0;
  if (mean > 0.0 && mean < 1.0) gamma = Math.min(1.5, Math.max(0.67, Math.log(0.5) / Math.log(mean)));
  gamma = round3(gamma);
  let sum = 0;
  for (let v = 0; v < 256; v++) sum += v * hist[v];
  return { lo, hi, gain: round3((255 / span)), gamma, mean_before: round3(sum / n) };
}
export function buildLut(lo, hi, gamma) {
  const span = hi - lo, lut = [];
  for (let v = 0; v < 256; v++) {
    let t = (v - lo) / span;
    t = t < 0 ? 0.0 : t > 1 ? 1.0 : t;
    lut.push(Math.floor(255 * Math.pow(t, gamma) + 0.5));
  }
  return lut;
}
export function applyLut(rgba, lut) {
  const out = new Uint8ClampedArray(rgba);
  for (let i = 0; i < out.length; i += 4) { out[i] = lut[out[i]]; out[i + 1] = lut[out[i + 1]]; out[i + 2] = lut[out[i + 2]]; }
  return out;
}
export function energyCentroid(width, height, rgba) {
  const step = Math.max(1, Math.ceil(Math.max(width, height) / 96));
  const gw = Math.ceil(width / step), gh = Math.ceil(height / step);
  const lum = [];
  for (let gy = 0; gy < gh; gy++) {
    const row = [];
    for (let gx = 0; gx < gw; gx++) {
      const i = (gy * step * width + gx * step) * 4;
      row.push((77 * rgba[i] + 150 * rgba[i + 1] + 29 * rgba[i + 2] + 128) >> 8);
    }
    lum.push(row);
  }
  let tot = 0, sx = 0, sy = 0;
  for (let gy = 0; gy < gh; gy++) for (let gx = 0; gx < gw; gx++) {
    let e = 0;
    if (gx + 1 < gw) e += Math.abs(lum[gy][gx + 1] - lum[gy][gx]);
    if (gy + 1 < gh) e += Math.abs(lum[gy + 1][gx] - lum[gy][gx]);
    tot += e; sx += e * gx * step; sy += e * gy * step;
  }
  if (tot === 0) return [Math.floor(width / 2), Math.floor(height / 2), gw * gh];
  return [Math.floor(sx / tot), Math.floor(sy / tot), gw * gh];
}
function place(center, extent, size) {
  let best = null;
  for (const k of [2, 4, 3]) {
    const off = Math.floor((extent * k) / 6);
    const x0 = Math.min(Math.max(center - off, 0), size - extent);
    const d = Math.abs(center - (x0 + off));
    if (best === null || d < best[0]) best = [d, x0, k];
  }
  return [best[1], best[2]];
}
export function compositionCrop(width, height, cx, cy, aspect) {
  const [aw, ah] = aspect;
  let cw, ch;
  if (width * ah >= height * aw) { ch = height; cw = Math.floor((height * aw) / ah); } else { cw = width; ch = Math.floor((width * ah) / aw); }
  const [x0, kx] = place(cx, cw, width);
  const [y0, ky] = place(cy, ch, height);
  return { x: x0, y: y0, w: cw, h: ch, aspect: `${aw}:${ah}`, anchor_x: kx, anchor_y: ky };
}
/** Preview parameters for an RGBA buffer (e.g. ImageData.data). Nothing leaves the device. */
export function enhancePreview(width, height, rgba, target = "ig_portrait", opts = {}) {
  requireEnabled(opts, "photo enhance");
  if (!Object.prototype.hasOwnProperty.call(FORMATS, target)) throw new CardError(`target must be one of ${Object.keys(FORMATS).sort().join(", ")}`);
  // Item 464 N-2: same 4,000,000-pixel cap as the Python twin; a caller may only lower it.
  let maxPixels = MAX_PIXELS;
  if (opts.maxPixels !== undefined) {
    if (!isInt(opts.maxPixels) || opts.maxPixels < 1 || opts.maxPixels > MAX_PIXELS)
      throw new CardError(`maxPixels must be an integer in [1, ${MAX_PIXELS}]`);
    maxPixels = opts.maxPixels;
  }
  checkImage(width, height, rgba, maxPixels);
  const hist = luminanceHistogram(rgba);
  const params = exposureParams(hist);
  const lut = buildLut(params.lo, params.hi, params.gamma);
  const n = width * height;
  let after = 0, clipped = 0;
  for (let v = 0; v < 256; v++) { after += lut[v] * hist[v]; if (lut[v] === 0 || lut[v] === 255) clipped += hist[v]; }
  const [cx, cy, cells] = energyCentroid(width, height, rgba);
  return {
    schema: SCHEMA_ENHANCE, width, height, target, params, lut,
    mean_after_approx: round3(after / n), clipped_fraction: Math.floor((clipped / n) * 10000 + 0.5) / 10000,
    centroid: { x: cx, y: cy }, crop: compositionCrop(width, height, cx, cy, FORMATS[target][2]),
    ledger: { pixels: n, histogram_ops: n, lut_ops: 3 * n, grid_cells: cells, gpu_hours: 0, network_requests: 0,
      server_uploads: 0, usd: 0, runs_on: "the volunteer's own device" },
  };
}
/** Same deterministic test image as the Python twin. */
export function syntheticImage(width, height, seed) {
  const out = new Uint8ClampedArray(width * height * 4);
  const bx = (seed * 7) % Math.max(1, width - Math.floor(width / 4));
  const by = (seed * 5) % Math.max(1, height - Math.floor(height / 4));
  for (let y = 0; y < height; y++) for (let x = 0; x < width; x++) {
    const i = (y * width + x) * 4;
    let v = 30 + Math.floor((x * 60) / Math.max(1, width - 1)) + Math.floor((y * 20) / Math.max(1, height - 1));
    if (bx <= x && x < bx + Math.floor(width / 4) && by <= y && y < by + Math.floor(height / 4)) v = 200 - ((x + y + seed) % 17);
    out[i] = Math.min(255, v + (seed % 11)); out[i + 1] = v; out[i + 2] = Math.max(0, v - (seed % 13)); out[i + 3] = 255;
  }
  return out;
}
