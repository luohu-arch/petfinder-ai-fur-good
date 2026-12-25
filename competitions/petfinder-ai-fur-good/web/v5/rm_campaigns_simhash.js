// rm_campaigns_simhash.js — PetFinder.my "AI Fur Good" v5 shelter RM campaigns + SimHash anti-abuse.
// (1) Integer-sen RM campaign validator enforcing schema + badge rules C1–C7 (Item 341 spec) with a
//     mandatory demo/pilot disclaimer. No float RM arithmetic anywhere: all money is integer sen.
// (2) Pure-JS 64-bit BigInt SimHash + Hamming near-duplicate detector for fundraising copy
//     (NFKC, Unicode-aware tokens: Latin/Malay words, CJK character bigrams). Zero deps, zero network.
// Academic competition entry (luohu-arch/petfinder-ai-fur-good). MIT.

export const DISCLAIMER_KEY = "campaign.disclaimer";
export const PROVENANCES = Object.freeze(["demo_synthetic", "pilot", "live"]);
export const TIERS = Object.freeze(["medical", "spay_neuter", "food", "foster"]);
export const STATUSES = Object.freeze(["draft", "active", "funded", "closed", "cancelled"]);
export const VERIFICATION_LEVELS = Object.freeze(["none", "self_declared", "documents_reviewed", "pilot_partner"]);
export const EVIDENCE = Object.freeze(["ros_or_ssm_registration", "vet_partner_letter", "public_social_presence", "site_visit"]);
export const BASES = Object.freeze(["illustrative_estimate", "vet_quote", "invoice"]);
export const RECEIPT_KINDS = Object.freeze(["vet_invoice", "purchase_receipt", "foster_log"]);
export const RECEIPT_STATUSES = Object.freeze(["placeholder", "uploaded", "verified"]);
export const MY_STATES = Object.freeze([
  "Johor", "Kedah", "Kelantan", "Melaka", "Negeri Sembilan", "Pahang", "Perak", "Perlis", "Pulau Pinang",
  "Sabah", "Sarawak", "Selangor", "Terengganu", "WP Kuala Lumpur", "WP Labuan", "WP Putrajaya",
]);
export const GOAL_SEN_MIN = 1000; // RM10
export const GOAL_SEN_MAX = 2000000; // RM20,000
export const MICRO_AMOUNTS_RM = Object.freeze([5, 10, 30, 50]);

const isObj = (v) => v !== null && typeof v === "object" && !Array.isArray(v);
const isSen = (v) => Number.isSafeInteger(v) && v >= 0;
const DATE_RE = /^\d{4}-\d{2}-\d{2}$/;
const isDate = (s) => typeof s === "string" && DATE_RE.test(s) && !Number.isNaN(Date.parse(s + "T00:00:00Z"));

/** Keys that would carry float RM values or payment instruments — refused anywhere in a campaign. */
const FLOAT_RM_KEY_RE = /(^|_)(rm|myr|ringgit)$|^(goal|raised|amount)_(rm|myr)$|_rm_|^rm_/i;
const PAYMENT_KEY_RE = /card|cvv|cvc|iban|swift|bank|account_?no|acct|ewallet|e_wallet|duitnow|tng|paypal|stripe|fpx|pin$|otp|password/i;

function walkKeys(obj, fn, path = "") {
  if (Array.isArray(obj)) obj.forEach((v, i) => walkKeys(v, fn, `${path}[${i}]`));
  else if (isObj(obj)) for (const [k, v] of Object.entries(obj)) { fn(k, v, path ? `${path}.${k}` : k); walkKeys(v, fn, path ? `${path}.${k}` : k); }
}

/** Integer sen -> "RM1,234" (rounded half-up to whole ringgit, integer math only). */
export function senToRmLabel(sen) {
  if (!isSen(sen)) throw new RangeError("sen must be a non-negative safe integer");
  const r = sen % 100;
  const whole = (sen - r) / 100 + (r >= 50 ? 1 : 0);
  return "RM" + String(whole).replace(/\B(?=(\d{3})+(?!\d))/g, ",");
}

/** Whole-ringgit integer -> sen; rejects floats / strings / negatives / overflow. */
export function rmToSen(rm) {
  if (!Number.isSafeInteger(rm) || rm < 0) throw new RangeError("RM amount must be a non-negative integer (no float RM)");
  const sen = rm * 100;
  if (!Number.isSafeInteger(sen)) throw new RangeError("sen overflow");
  return sen;
}

function daysBetween(a, b) {
  return Math.floor((Date.parse(b + "T00:00:00Z") - Date.parse(a + "T00:00:00Z")) / 86400000);
}

/**
 * Validate a campaign object. opts.today = "YYYY-MM-DD" (for C3 365-day window), opts.strings = i18n table
 * (to assert the disclaimer exists in en/ms/zh-Hans).
 * Returns { ok, hidden, errors: [{rule, path, msg}], badge: "demo"|"verified"|"unverified", display }.
 */
export function validateCampaign(c, opts = {}) {
  const errors = [];
  const err = (rule, path, msg) => errors.push({ rule, path, msg });
  const today = opts.today || new Date().toISOString().slice(0, 10);
  if (!isObj(c)) return { ok: false, hidden: true, errors: [{ rule: "S", path: "", msg: "campaign must be an object" }], badge: "unverified", display: null };

  // --- schema (S) ---
  const required = ["id", "data_provenance", "shelter", "pet", "tier", "goal_sen", "raised_sen", "cost_breakdown", "status", "created_at", "disclaimer_key"];
  for (const k of required) if (!(k in c)) err(k === "disclaimer_key" ? "C6" : "S", k, "required");
  if (typeof c.id !== "string" || !/^cmp_[a-z0-9]{8}$/.test(c.id)) err("S", "id", "must match ^cmp_[a-z0-9]{8}$");
  if (!PROVENANCES.includes(c.data_provenance)) err("S", "data_provenance", "invalid enum");
  if (!TIERS.includes(c.tier)) err("S", "tier", "invalid enum");
  if (!STATUSES.includes(c.status)) err("S", "status", "invalid enum");
  if (!isDate(c.created_at)) err("S", "created_at", "must be YYYY-MM-DD");
  if (c.ends_at !== undefined && c.ends_at !== null && !isDate(c.ends_at)) err("S", "ends_at", "must be YYYY-MM-DD or null");

  const sh = c.shelter;
  if (!isObj(sh)) err("S", "shelter", "required object");
  else {
    if (typeof sh.id !== "string" || !sh.id) err("S", "shelter.id", "required");
    if (typeof sh.display_name !== "string" || !sh.display_name || [...sh.display_name].length > 60) err("S", "shelter.display_name", "1..60 chars");
    if (!MY_STATES.includes(sh.state)) err("S", "shelter.state", "must be a Malaysian state / federal territory");
    if (!isObj(sh.verification) || !VERIFICATION_LEVELS.includes(sh.verification.level)) err("S", "shelter.verification.level", "invalid enum");
    else {
      const ev = sh.verification.evidence;
      if (ev !== undefined && (!Array.isArray(ev) || ev.some((e) => !EVIDENCE.includes(e)))) err("S", "shelter.verification.evidence", "invalid enum");
      const ra = sh.verification.reviewed_at;
      if (ra !== undefined && ra !== null && !isDate(ra)) err("S", "shelter.verification.reviewed_at", "must be date or null");
    }
    const url = sh.official_donation_url;
    if (url !== undefined && url !== null && (typeof url !== "string" || !/^https:\/\/[A-Za-z0-9.-]+(\/\S*)?$/.test(url) || url.length > 200))
      err("C5", "shelter.official_donation_url", "must be a plain https:// link (never processed by the app)");
  }
  const pet = c.pet;
  if (!isObj(pet)) err("S", "pet", "required object");
  else {
    if (typeof pet.name !== "string" || !pet.name || [...pet.name].length > 40) err("S", "pet.name", "1..40 chars");
    if (!["dog", "cat"].includes(pet.type)) err("S", "pet.type", "dog|cat");
  }

  // --- integer sen, no float RM ---
  if (!Number.isSafeInteger(c.goal_sen)) err("S", "goal_sen", "must be an integer number of sen (no float RM)");
  else if (c.goal_sen < GOAL_SEN_MIN || c.goal_sen > GOAL_SEN_MAX) err("S", "goal_sen", `must be within ${GOAL_SEN_MIN}..${GOAL_SEN_MAX} sen`);
  if (!isSen(c.raised_sen)) err("S", "raised_sen", "must be a non-negative integer number of sen");
  if (c.pledge_count !== undefined && !isSen(c.pledge_count)) err("S", "pledge_count", "non-negative integer");
  walkKeys(c, (k, v, path) => {
    if (FLOAT_RM_KEY_RE.test(k)) err("S", path, "RM-denominated field refused: use integer *_sen");
    if (PAYMENT_KEY_RE.test(k)) err("C5", path, "payment instrument field refused (the app never handles card/bank/e-wallet data)");
    if (typeof v === "number" && /_sen$/.test(k) && !Number.isSafeInteger(v)) err("S", path, "sen must be an integer");
  });

  let sum = 0;
  let sumOk = true;
  if (!Array.isArray(c.cost_breakdown) || c.cost_breakdown.length < 1) {
    err("S", "cost_breakdown", "minItems 1");
    sumOk = false;
  } else {
    c.cost_breakdown.forEach((item, i) => {
      const p = `cost_breakdown[${i}]`;
      if (!isObj(item)) { err("S", p, "object required"); sumOk = false; return; }
      if (typeof item.label_key !== "string" || !item.label_key) err("S", `${p}.label_key`, "required");
      if (!BASES.includes(item.basis)) err("S", `${p}.basis`, "invalid enum");
      if (!isSen(item.amount_sen)) { err("S", `${p}.amount_sen`, "non-negative integer sen"); sumOk = false; return; }
      sum += item.amount_sen;
      if (!Number.isSafeInteger(sum)) { err("S", p, "sen overflow"); sumOk = false; }
    });
  }

  // --- C2: arithmetic consistency (integer only) ---
  let hidden = false;
  if (sumOk && Number.isSafeInteger(c.goal_sen) && sum !== c.goal_sen) { err("C2", "cost_breakdown", `sum ${sum} != goal_sen ${c.goal_sen}`); hidden = true; }
  if (Number.isSafeInteger(c.goal_sen) && isSen(c.raised_sen) && c.raised_sen * 2 > c.goal_sen * 3) { err("C2", "raised_sen", "raised_sen > 1.5 x goal_sen"); hidden = true; }

  // --- C6: mandatory disclaimer ---
  if (c.disclaimer_key !== DISCLAIMER_KEY) err("C6", "disclaimer_key", `must be "${DISCLAIMER_KEY}"`);
  if (opts.strings) {
    for (const loc of ["en", "ms", "zh-Hans"]) {
      const s = opts.strings[loc] && opts.strings[loc][DISCLAIMER_KEY];
      if (typeof s !== "string" || !s) err("C6", `strings.${loc}`, "disclaimer text missing");
    }
  }

  // --- C7: receipts ---
  if (c.receipts !== undefined) {
    if (!Array.isArray(c.receipts)) err("S", "receipts", "array");
    else c.receipts.forEach((r, i) => {
      const p = `receipts[${i}]`;
      if (!isObj(r) || typeof r.id !== "string" || !RECEIPT_KINDS.includes(r.kind) || !RECEIPT_STATUSES.includes(r.status)) { err("S", p, "id/kind/status required"); return; }
      if (r.redaction_required !== undefined && r.redaction_required !== true) err("S", `${p}.redaction_required`, "const true");
      if (r.amount_sen !== undefined && r.amount_sen !== null && !isSen(r.amount_sen)) err("S", `${p}.amount_sen`, "integer sen or null");
      if (r.status === "placeholder" && (r.image || r.image_url || r.file || r.photo_ref)) err("C7", p, "placeholder receipts must not carry invoice images");
      if (r.status !== "placeholder" && c.data_provenance === "demo_synthetic") err("C7", p, "demo campaigns may only hold placeholder receipts (no fake invoices)");
    });
  }

  // --- C1 / C3 / C4: badge ---
  let badge = "unverified";
  const level = isObj(sh) && isObj(sh.verification) ? sh.verification.level : "none";
  const reviewedAt = isObj(sh) && isObj(sh.verification) ? sh.verification.reviewed_at : null;
  if (c.data_provenance === "demo_synthetic") {
    badge = "demo"; // C1: demo badge ONLY, regardless of verification level
    if (c.badge !== undefined && c.badge !== "demo") err("C1", "badge", "demo_synthetic campaigns may only show the demo badge");
  } else if (
    ["pilot", "live"].includes(c.data_provenance) &&
    ["documents_reviewed", "pilot_partner"].includes(level) &&
    isDate(reviewedAt) &&
    daysBetween(reviewedAt, today) >= 0 &&
    daysBetween(reviewedAt, today) <= 365
  ) {
    badge = "verified"; // C3
  } else {
    badge = "unverified"; // C4
    if (c.badge === "verified") err("C3", "badge", "verified badge requires pilot/live + documents_reviewed|pilot_partner + review within 365 days");
  }

  const live = c.data_provenance === "live";
  const display = {
    badge,
    badgeKey: badge === "demo" ? "campaign.badge_demo" : badge === "verified" ? "campaign.badge_verified" : "campaign.badge_unverified",
    stickyDisclaimer: !live, // C6
    posterFooterDisclaimer: !live, // C6
    progressSimulatedLabel: !live,
    demoWatermark: c.data_provenance === "demo_synthetic",
    pledgeMode: "in_memory_demo", // C5
    pledgeNoteKey: "campaign.pledge_demo_note",
    receiptPlaceholderKey: "campaign.receipt_placeholder", // C7
    progressPct: Number.isSafeInteger(c.goal_sen) && c.goal_sen > 0 && isSen(c.raised_sen) ? Math.min(100, Math.floor((c.raised_sen * 100) / c.goal_sen)) : 0,
  };
  if (errors.some((e) => e.rule === "S" || e.rule === "C6")) hidden = true;
  return { ok: errors.length === 0, hidden, errors, badge, display };
}

/** C5: pledge store that lives only in memory (no localStorage, no network) and refuses payment data. */
export function createDemoPledgeStore() {
  const pledges = [];
  return {
    pledge(campaignId, amountRm, extra = {}) {
      if (typeof campaignId !== "string" || !/^cmp_[a-z0-9]{8}$/.test(campaignId)) throw new TypeError("campaign id required");
      const sen = rmToSen(amountRm);
      if (sen === 0) throw new RangeError("pledge must be > RM0");
      if (amountRm > 20000) throw new RangeError("pledge above RM20,000 refused");
      for (const k of Object.keys(extra || {})) if (PAYMENT_KEY_RE.test(k) || /phone|email|ic_?no|nric/i.test(k)) throw new Error(`refused field ${k}: demo pledges never collect payment or personal data`);
      const rec = Object.freeze({ campaignId, amount_sen: sen, simulated: true, seq: pledges.length + 1 });
      pledges.push(rec);
      return rec;
    },
    total(campaignId) {
      return pledges.filter((p) => p.campaignId === campaignId).reduce((s, p) => s + p.amount_sen, 0);
    },
    list: () => pledges.slice(),
    clear: () => void (pledges.length = 0),
    persistence: "memory_only",
  };
}

/** Synthetic demo dataset (4 campaigns, one per tier; no real organisation names). */
export const DEMO_CAMPAIGNS = Object.freeze(
  [
    { id: "cmp_demo0001", shelterId: "demo_a", shelter: "Demo Shelter A", state: "Selangor", pet: "Demo Dog Comot", type: "dog", tier: "medical", goal: 30000, raised: 9000, items: [["vaccination", 12000], ["deworming", 3000], ["wound_care", 15000]] },
    { id: "cmp_demo0002", shelterId: "demo_a", shelter: "Demo Shelter A", state: "Selangor", pet: "Demo Cat Oyen", type: "cat", tier: "spay_neuter", goal: 25000, raised: 21250, items: [["cat_spay", 25000]] },
    { id: "cmp_demo0003", shelterId: "demo_b", shelter: "Demo Shelter B", state: "Pulau Pinang", pet: "Demo Dog Hitam", type: "dog", tier: "food", goal: 15000, raised: 3000, items: [["dry_food_month", 15000]] },
    { id: "cmp_demo0004", shelterId: "demo_b", shelter: "Demo Shelter B", state: "Pulau Pinang", pet: "Demo Cat Si Putih", type: "cat", tier: "foster", goal: 20000, raised: 11000, items: [["foster_supplies", 20000]] },
  ].map((d) =>
    Object.freeze({
      id: d.id,
      data_provenance: "demo_synthetic",
      shelter: { id: d.shelterId, display_name: d.shelter, state: d.state, verification: { level: "self_declared", evidence: [], reviewed_at: null }, official_donation_url: null },
      pet: { name: d.pet, type: d.type, photo_ref: null },
      tier: d.tier,
      goal_sen: d.goal,
      raised_sen: d.raised,
      pledge_count: 0,
      cost_breakdown: d.items.map(([label_key, amount_sen]) => ({ label_key, amount_sen, basis: "illustrative_estimate" })),
      receipts: [{ id: `${d.id}_r1`, kind: "vet_invoice", status: "placeholder", redaction_required: true, amount_sen: null }],
      updates: [],
      status: "active",
      created_at: "2026-12-20",
      ends_at: null,
      disclaimer_key: DISCLAIMER_KEY,
    })
  )
);

/* ============================== SimHash ============================== */

const MASK64 = (1n << 64n) - 1n;
const FNV64_OFFSET = 0xcbf29ce484222325n;
const FNV64_PRIME = 0x100000001b3n;

function utf8(str) {
  if (typeof TextEncoder === "function") return new TextEncoder().encode(str);
  const out = [];
  for (const ch of str) {
    let cp = ch.codePointAt(0);
    if (cp < 0x80) out.push(cp);
    else if (cp < 0x800) out.push(0xc0 | (cp >> 6), 0x80 | (cp & 63));
    else if (cp < 0x10000) out.push(0xe0 | (cp >> 12), 0x80 | ((cp >> 6) & 63), 0x80 | (cp & 63));
    else out.push(0xf0 | (cp >> 18), 0x80 | ((cp >> 12) & 63), 0x80 | ((cp >> 6) & 63), 0x80 | (cp & 63));
  }
  return Uint8Array.from(out);
}

/** 64-bit FNV-1a over UTF-8 bytes, as an unsigned BigInt. */
export function fnv1a64(str) {
  let h = FNV64_OFFSET;
  for (const b of utf8(String(str))) {
    h ^= BigInt(b);
    h = (h * FNV64_PRIME) & MASK64;
  }
  return h;
}

/** 64-bit finaliser (splitmix-style) so similar features spread over all bits. */
function mix64(x) {
  x = ((x ^ (x >> 30n)) * 0xbf58476d1ce4e5b9n) & MASK64;
  x = ((x ^ (x >> 27n)) * 0x94d049bb133111ebn) & MASK64;
  return x ^ (x >> 31n);
}

const HAN_RE = /\p{Script=Han}/u;

/**
 * Unicode-safe tokens: NFKC + lowercase; Latin/Malay/other-script letter-number runs are words
 * (apostrophes/hyphens inside words kept); Han runs become character bigrams (single char -> unigram).
 */
export function tokenize(text) {
  const s = String(text === null || text === undefined ? "" : text).normalize("NFKC").toLowerCase();
  const out = [];
  const re = /\p{Script=Han}+|[\p{L}\p{N}\p{M}]+(?:['’-][\p{L}\p{N}\p{M}]+)*/gu;
  for (const m of s.matchAll(re)) {
    const run = m[0];
    if (HAN_RE.test(run[0])) {
      const chars = [...run];
      if (chars.length === 1) out.push(chars[0]);
      else for (let i = 0; i + 1 < chars.length; i++) out.push(chars[i] + chars[i + 1]);
    } else out.push(run);
  }
  return out;
}

/** Weighted features: unigrams (w=1) + adjacent-token shingles (w=1). */
export function features(text) {
  const toks = tokenize(text);
  const f = new Map();
  const add = (k, w) => f.set(k, (f.get(k) || 0) + w);
  toks.forEach((t, i) => {
    add("u:" + t, 1);
    if (i + 1 < toks.length) add("b:" + t + "\u0001" + toks[i + 1], 1);
  });
  return f;
}

/**
 * 64-bit SimHash fingerprint (BigInt). Empty / token-less input -> 0n with empty=true.
 * Deterministic across runs and engines (BigInt integer math only).
 */
export function simhash64(text) {
  const f = features(text);
  if (f.size === 0) return { hash: 0n, hex: "0000000000000000", tokens: 0, empty: true };
  const v = new Array(64).fill(0);
  const keys = [...f.keys()].sort(); // order-independent, but sorted for reproducibility of float-free sums
  for (const k of keys) {
    const w = f.get(k);
    const h = mix64(fnv1a64(k));
    for (let i = 0; i < 64; i++) v[i] += (h >> BigInt(i)) & 1n ? w : -w;
  }
  let out = 0n;
  for (let i = 0; i < 64; i++) if (v[i] > 0) out |= 1n << BigInt(i);
  return { hash: out, hex: out.toString(16).padStart(16, "0"), tokens: tokenize(text).length, empty: false };
}

export function hamming64(a, b) {
  let x = (BigInt(a) ^ BigInt(b)) & MASK64;
  let n = 0;
  while (x) {
    x &= x - 1n;
    n++;
  }
  return n;
}

export const DEFAULT_SIMHASH_THRESHOLD = 12;
export const MIN_TOKENS_FOR_MATCH = 3;

/**
 * Near-duplicate test. Inputs shorter than MIN_TOKENS_FOR_MATCH tokens are only "duplicate" when their
 * normalised token streams are identical (avoids false positives on tiny strings); empty never matches.
 */
export function compareTexts(a, b, { threshold = DEFAULT_SIMHASH_THRESHOLD } = {}) {
  if (!Number.isInteger(threshold) || threshold < 0 || threshold > 64) throw new RangeError("threshold must be an integer 0..64");
  const ha = simhash64(a), hb = simhash64(b);
  const d = hamming64(ha.hash, hb.hash);
  let duplicate;
  let reason;
  if (ha.empty || hb.empty) { duplicate = false; reason = "empty"; }
  else if (ha.tokens < MIN_TOKENS_FOR_MATCH || hb.tokens < MIN_TOKENS_FOR_MATCH) {
    duplicate = tokenize(a).join(" ") === tokenize(b).join(" ");
    reason = "short_exact";
  } else { duplicate = d <= threshold; reason = "hamming"; }
  return { distance: d, duplicate, reason, a: ha.hex, b: hb.hex };
}

/** In-memory near-duplicate index for campaign copy / pledge notes (privacy-safe: stores hashes only). */
export function createDuplicateIndex({ threshold = DEFAULT_SIMHASH_THRESHOLD } = {}) {
  const items = [];
  return {
    check(text) {
      const h = simhash64(text);
      if (h.empty) return { duplicate: false, matches: [], hex: h.hex };
      const toks = h.tokens;
      const matches = items
        .map((it) => ({ id: it.id, distance: hamming64(h.hash, it.hash), short: it.tokens < MIN_TOKENS_FOR_MATCH || toks < MIN_TOKENS_FOR_MATCH, it }))
        .filter((m) => (m.short ? m.distance === 0 : m.distance <= threshold))
        .map(({ id, distance }) => ({ id, distance }))
        .sort((x, y) => x.distance - y.distance || (x.id < y.id ? -1 : 1));
      return { duplicate: matches.length > 0, matches, hex: h.hex };
    },
    add(id, text) {
      const res = this.check(text);
      const h = simhash64(text);
      if (!h.empty) items.push({ id: String(id), hash: h.hash, tokens: h.tokens });
      return res;
    },
    size: () => items.length,
  };
}
