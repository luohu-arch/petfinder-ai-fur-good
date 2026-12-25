// ledger_v51.js — PetFinder.my "AI Fur Good" v5.1 Track D: append-only shelter impact ledger, schema
// ledger_entry/1 (spec §4). Builder, canonical JSON, pure synchronous SHA-256 hash chain, and validator for
// rules L1–L8 (all fail closed). Integer sen only, strict finiteness, closed key sets, no payment or personal
// data, no invented invoices, no partner or endorsement claims. Pure ES module, zero deps.
// Academic competition entry, MIT.

export const SCHEMA = "ledger_entry/1";
export const ZERO_HASH = "0".repeat(64);
export const DISCLAIMER_KEY = "campaign.disclaimer";
export const PROVENANCES = Object.freeze(["demo_synthetic", "pilot", "live"]);
export const KINDS = Object.freeze(["pledge_simulated", "donation_reported", "spend"]);
export const CATEGORIES = Object.freeze(["vaccination", "deworming", "wound_care", "cat_spay", "dry_food_month", "foster_supplies", "foster_board_month"]);
export const REPORTED_BY = Object.freeze(["shelter_self_report", "pilot_partner"]);
export const RECEIPT_STATUSES = Object.freeze(["placeholder", "uploaded", "verified"]);
export const RECEIPT_KINDS = Object.freeze(["vet_invoice", "purchase_receipt", "foster_log"]);
export const REDACTIONS = Object.freeze(["none_needed", "personal_data_redacted"]);
export const VERIFIER_ROLES = Object.freeze(["pilot_partner_reviewer", "independent_vet_clinic"]);
export const PET_STATUSES = Object.freeze(["listed", "adopted", "fostered", "returned", "unknown"]);
export const MAX_AMOUNT_SEN = 2000000; // RM20,000 per entry

const TOP_KEYS = ["schema", "entry_id", "campaign_id", "data_provenance", "kind", "amount_sen", "category", "occurred_on", "reported_by", "receipt", "outcome", "prev_entry_sha256", "disclaimer_key"];
const RECEIPT_KEYS = ["status", "kind", "sha256", "redaction", "verified_by_role", "verified_on"];
const OUTCOME_KEYS = ["pet_status", "reported_on"];
// Reused from the v5 campaign validator (C5 / float-RM rules), plus personal-data keys.
const FLOAT_RM_KEY_RE = /(^|_)(rm|myr|ringgit)$|^(goal|raised|amount)_(rm|myr)$|_rm_|^rm_/i;
const PAYMENT_KEY_RE = /card|cvv|cvc|iban|swift|bank|account_?no|acct|ewallet|e_wallet|duitnow|tng|paypal|stripe|fpx|pin$|otp|password/i;
const PERSONAL_KEY_RE = /phone|email|ic_?no|nric|passport|address|rescuer|petid|full_?name/i;
// Value scans (bounded quantifiers only, linear time).
const EMAIL_VAL_RE = /[^\s@]{1,64}@[^\s@]{1,255}\.[a-z]{2,24}/i;
const MY_PHONE_VAL_RE = /(?:\+?6?0)?1[0-9][ -]?[0-9]{3,4}[ -]?[0-9]{4}/;
const NRIC_VAL_RE = /[0-9]{6}-[0-9]{2}-[0-9]{4}/;
const HEX64_RE = /^[0-9a-f]{64}$/;
const ENTRY_ID_RE = /^led_[a-z0-9]{8}$/;
const CAMPAIGN_ID_RE = /^cmp_[a-z0-9]{8}$/;

const isObj = (v) => v !== null && typeof v === "object" && !Array.isArray(v) && Object.getPrototypeOf(v) === Object.prototype;

export function isDate(s) {
  if (typeof s !== "string" || !/^\d{4}-\d{2}-\d{2}$/.test(s)) return false;
  const t = Date.parse(s + "T00:00:00Z");
  return !Number.isNaN(t) && new Date(t).toISOString().slice(0, 10) === s;
}

/* ------------------------------ canonical JSON + SHA-256 ------------------------------ */

/**
 * Canonical JSON: sorted keys (code-unit order), no whitespace, UTF-8. Only plain objects, arrays, strings,
 * booleans, null and safe integers are allowed (no floats, NaN, Infinity, -0, undefined). Throws otherwise.
 */
export function canonicalJson(v) {
  if (v === null || typeof v === "boolean") return JSON.stringify(v);
  if (typeof v === "string") return JSON.stringify(v);
  if (typeof v === "number") {
    if (!Number.isSafeInteger(v) || Object.is(v, -0)) throw new TypeError("canonicalJson: only safe integers are allowed");
    return String(v);
  }
  if (Array.isArray(v)) return "[" + v.map(canonicalJson).join(",") + "]";
  if (isObj(v)) {
    const keys = Object.keys(v).sort();
    return "{" + keys.map((k) => {
      if (v[k] === undefined) throw new TypeError("canonicalJson: undefined value at " + k);
      return JSON.stringify(k) + ":" + canonicalJson(v[k]);
    }).join(",") + "}";
  }
  throw new TypeError("canonicalJson: unsupported type " + typeof v);
}

const K256 = new Int32Array([
  0x428a2f98, 0x71374491, 0xb5c0fbcf, 0xe9b5dba5, 0x3956c25b, 0x59f111f1, 0x923f82a4, 0xab1c5ed5, 0xd807aa98, 0x12835b01, 0x243185be, 0x550c7dc3,
  0x72be5d74, 0x80deb1fe, 0x9bdc06a7, 0xc19bf174, 0xe49b69c1, 0xefbe4786, 0x0fc19dc6, 0x240ca1cc, 0x2de92c6f, 0x4a7484aa, 0x5cb0a9dc, 0x76f988da,
  0x983e5152, 0xa831c66d, 0xb00327c8, 0xbf597fc7, 0xc6e00bf3, 0xd5a79147, 0x06ca6351, 0x14292967, 0x27b70a85, 0x2e1b2138, 0x4d2c6dfc, 0x53380d13,
  0x650a7354, 0x766a0abb, 0x81c2c92e, 0x92722c85, 0xa2bfe8a1, 0xa81a664b, 0xc24b8b70, 0xc76c51a3, 0xd192e819, 0xd6990624, 0xf40e3585, 0x106aa070,
  0x19a4c116, 0x1e376c08, 0x2748774c, 0x34b0bcb5, 0x391c0cb3, 0x4ed8aa4a, 0x5b9cca4f, 0x682e6ff3, 0x748f82ee, 0x78a5636f, 0x84c87814, 0x8cc70208,
  0x90befffa, 0xa4506ceb, 0xbef9a3f7, 0xc67178f2,
]);

function utf8Bytes(str) {
  const s = typeof str.toWellFormed === "function" ? str.toWellFormed() : str;
  const out = [];
  for (const ch of s) {
    const cp = ch.codePointAt(0);
    if (cp < 0x80) out.push(cp);
    else if (cp < 0x800) out.push(0xc0 | (cp >> 6), 0x80 | (cp & 63));
    else if (cp < 0x10000) out.push(0xe0 | (cp >> 12), 0x80 | ((cp >> 6) & 63), 0x80 | (cp & 63));
    else out.push(0xf0 | (cp >> 18), 0x80 | ((cp >> 12) & 63), 0x80 | ((cp >> 6) & 63), 0x80 | (cp & 63));
  }
  return out;
}

/** Synchronous SHA-256 of a string (UTF-8) or byte array -> lowercase hex. */
export function sha256Hex(input) {
  const bytes = typeof input === "string" ? utf8Bytes(input) : Array.from(input);
  const bitLen = bytes.length * 8;
  bytes.push(0x80);
  while (bytes.length % 64 !== 56) bytes.push(0);
  const hiLen = Math.floor(bitLen / 4294967296);
  for (let i = 3; i >= 0; i--) bytes.push((hiLen >>> (8 * i)) & 255);
  for (let i = 3; i >= 0; i--) bytes.push((bitLen >>> (8 * i)) & 255);
  const H = new Int32Array([0x6a09e667, 0xbb67ae85, 0x3c6ef372, 0xa54ff53a, 0x510e527f, 0x9b05688c, 0x1f83d9ab, 0x5be0cd19]);
  const W = new Int32Array(64);
  for (let off = 0; off < bytes.length; off += 64) {
    for (let i = 0; i < 16; i++) W[i] = (bytes[off + 4 * i] << 24) | (bytes[off + 4 * i + 1] << 16) | (bytes[off + 4 * i + 2] << 8) | bytes[off + 4 * i + 3];
    for (let i = 16; i < 64; i++) {
      const a = W[i - 15], b = W[i - 2];
      const s0 = ((a >>> 7) | (a << 25)) ^ ((a >>> 18) | (a << 14)) ^ (a >>> 3);
      const s1 = ((b >>> 17) | (b << 15)) ^ ((b >>> 19) | (b << 13)) ^ (b >>> 10);
      W[i] = (W[i - 16] + s0 + W[i - 7] + s1) | 0;
    }
    let a = H[0], b = H[1], c = H[2], d = H[3], e = H[4], f = H[5], g = H[6], h = H[7];
    for (let i = 0; i < 64; i++) {
      const S1 = ((e >>> 6) | (e << 26)) ^ ((e >>> 11) | (e << 21)) ^ ((e >>> 25) | (e << 7));
      const t1 = (h + S1 + ((e & f) ^ (~e & g)) + K256[i] + W[i]) | 0;
      const S0 = ((a >>> 2) | (a << 30)) ^ ((a >>> 13) | (a << 19)) ^ ((a >>> 22) | (a << 10));
      const t2 = (S0 + ((a & b) ^ (a & c) ^ (b & c))) | 0;
      h = g; g = f; f = e; e = (d + t1) | 0; d = c; c = b; b = a; a = (t1 + t2) | 0;
    }
    H[0] += a; H[1] += b; H[2] += c; H[3] += d; H[4] += e; H[5] += f; H[6] += g; H[7] += h;
  }
  return Array.from(H, (x) => (x >>> 0).toString(16).padStart(8, "0")).join("");
}

export function entryHash(entry) {
  return sha256Hex(canonicalJson(entry));
}

/* ------------------------------ builder ------------------------------ */

/**
 * Build one entry chained to `prev` (the previous entry object, or null for the first). Fields not given get
 * safe defaults (placeholder receipt, unknown outcome). The result is validated (L1–L4, L7) and frozen.
 */
export function buildLedgerEntry(fields, prev = null) {
  const e = {
    schema: SCHEMA,
    entry_id: fields.entry_id,
    campaign_id: fields.campaign_id,
    data_provenance: fields.data_provenance || "demo_synthetic",
    kind: fields.kind,
    amount_sen: fields.amount_sen,
    category: fields.category,
    occurred_on: fields.occurred_on,
    reported_by: fields.reported_by || "shelter_self_report",
    receipt: {
      status: "placeholder", kind: "vet_invoice", sha256: null, redaction: "none_needed", verified_by_role: null, verified_on: null,
      ...(fields.receipt || {}),
    },
    outcome: { pet_status: "unknown", reported_on: null, ...(fields.outcome || {}) },
    prev_entry_sha256: prev === null ? ZERO_HASH : entryHash(prev),
    disclaimer_key: DISCLAIMER_KEY,
  };
  const r = validateLedgerEntry(e);
  if (!r.ok) throw new Error("invalid ledger entry: " + r.errors.map((x) => x.rule + " " + x.path).join("; "));
  return deepFreeze(e);
}

function deepFreeze(o) {
  if (o && typeof o === "object") { for (const v of Object.values(o)) deepFreeze(v); Object.freeze(o); }
  return o;
}

/* ------------------------------ validation ------------------------------ */

function scanValues(v, path, err) {
  if (typeof v === "string") {
    if (HEX64_RE.test(v)) return; // hashes are opaque hex, not personal data
    if (EMAIL_VAL_RE.test(v)) err("L2", path, "email-like value");
    if (MY_PHONE_VAL_RE.test(v)) err("L2", path, "phone-like value");
    if (NRIC_VAL_RE.test(v)) err("L2", path, "IC/NRIC-like value");
  } else if (typeof v === "number") {
    if (!Number.isSafeInteger(v) || Object.is(v, -0)) err("L1", path, "non-integer or non-finite number");
  } else if (Array.isArray(v)) v.forEach((x, i) => scanValues(x, `${path}[${i}]`, err));
  else if (v !== null && typeof v === "object") {
    for (const [k, x] of Object.entries(v)) {
      const p = path ? `${path}.${k}` : k;
      if (FLOAT_RM_KEY_RE.test(k)) err("L1", p, "RM-denominated key refused: integer *_sen only");
      if (PAYMENT_KEY_RE.test(k) || PERSONAL_KEY_RE.test(k)) err("L2", p, "payment or personal key refused");
      scanValues(x, p, err);
    }
  } else if (v !== null && typeof v !== "boolean") err("L1", path, "unsupported value type");
}

function closedKeys(obj, allowed, path, err) {
  for (const k of Object.keys(obj)) if (!allowed.includes(k)) err("S", path ? `${path}.${k}` : k, "unknown key (closed schema)");
  for (const k of allowed) if (!Object.prototype.hasOwnProperty.call(obj, k)) err("S", path ? `${path}.${k}` : k, "required");
}

/** Validate one entry (rules S, L1–L4, L7 at entry level). Returns { ok, errors: [{rule, path, msg}] }. */
export function validateLedgerEntry(e) {
  const errors = [];
  const err = (rule, path, msg) => errors.push({ rule, path, msg });
  if (!isObj(e)) return { ok: false, errors: [{ rule: "S", path: "", msg: "entry must be a plain object" }] };
  closedKeys(e, TOP_KEYS, "", err);
  scanValues(e, "", err);
  if (e.schema !== SCHEMA) err("S", "schema", "must be " + SCHEMA);
  if (typeof e.entry_id !== "string" || !ENTRY_ID_RE.test(e.entry_id)) err("S", "entry_id", "must match ^led_[a-z0-9]{8}$");
  if (typeof e.campaign_id !== "string" || !CAMPAIGN_ID_RE.test(e.campaign_id)) err("S", "campaign_id", "must match ^cmp_[a-z0-9]{8}$");
  if (!PROVENANCES.includes(e.data_provenance)) err("S", "data_provenance", "invalid enum");
  if (!KINDS.includes(e.kind)) err("S", "kind", "invalid enum");
  if (!CATEGORIES.includes(e.category)) err("S", "category", "invalid enum");
  if (!isDate(e.occurred_on)) err("S", "occurred_on", "must be a real YYYY-MM-DD date");
  if (!REPORTED_BY.includes(e.reported_by)) err("S", "reported_by", "invalid enum");
  if (typeof e.prev_entry_sha256 !== "string" || !HEX64_RE.test(e.prev_entry_sha256)) err("L6", "prev_entry_sha256", "must be 64 lowercase hex");
  if (e.disclaimer_key !== DISCLAIMER_KEY) err("S", "disclaimer_key", "must be " + DISCLAIMER_KEY);
  // L1: integer sen > 0
  if (!Number.isSafeInteger(e.amount_sen) || e.amount_sen <= 0) err("L1", "amount_sen", "must be a safe integer > 0 (sen)");
  else if (e.amount_sen > MAX_AMOUNT_SEN) err("L1", "amount_sen", "above RM20,000 per entry");
  const r = e.receipt;
  if (!isObj(r)) err("S", "receipt", "required object");
  else {
    closedKeys(r, RECEIPT_KEYS, "receipt", err);
    if (!RECEIPT_STATUSES.includes(r.status)) err("S", "receipt.status", "invalid enum");
    if (!RECEIPT_KINDS.includes(r.kind)) err("S", "receipt.kind", "invalid enum");
    if (!REDACTIONS.includes(r.redaction)) err("S", "receipt.redaction", "invalid enum");
    if (r.sha256 !== null && (typeof r.sha256 !== "string" || !HEX64_RE.test(r.sha256))) err("L4", "receipt.sha256", "null or 64 lowercase hex");
    // L3: demo provenance -> only simulated pledges / spends, placeholder receipts, sha256 null
    if (e.data_provenance === "demo_synthetic") {
      if (!["pledge_simulated", "spend"].includes(e.kind)) err("L3", "kind", "demo entries may only be pledge_simulated or spend");
      if (r.status !== "placeholder") err("L3", "receipt.status", "demo entries hold placeholder receipts only (no invented invoices)");
      if (r.sha256 !== null) err("L3", "receipt.sha256", "demo receipts carry no hash");
    } else if (e.kind === "pledge_simulated") err("L3", "kind", "pledge_simulated is demo-only");
    // L4: verified -> pilot/live + sha256 + role + date
    if (r.status === "verified") {
      if (!["pilot", "live"].includes(e.data_provenance)) err("L4", "data_provenance", "verified receipts need pilot or live provenance");
      if (typeof r.sha256 !== "string" || !HEX64_RE.test(r.sha256)) err("L4", "receipt.sha256", "verified receipts need a 64-hex SHA-256");
      if (!VERIFIER_ROLES.includes(r.verified_by_role)) err("L4", "receipt.verified_by_role", "must be a role, never a personal name");
      if (!isDate(r.verified_on)) err("L4", "receipt.verified_on", "must be a real date");
      else if (isDate(e.occurred_on) && r.verified_on < e.occurred_on) err("L4", "receipt.verified_on", "before occurred_on");
    } else {
      if (r.verified_by_role !== null) err("L4", "receipt.verified_by_role", "only verified receipts name a verifier role");
      if (r.verified_on !== null) err("L4", "receipt.verified_on", "only verified receipts carry a verification date");
      if (r.status === "uploaded" && (typeof r.sha256 !== "string" || !HEX64_RE.test(r.sha256))) err("L4", "receipt.sha256", "uploaded receipts need a 64-hex SHA-256");
    }
  }
  const o = e.outcome;
  if (!isObj(o)) err("S", "outcome", "required object");
  else {
    closedKeys(o, OUTCOME_KEYS, "outcome", err); // L7: no model-success or extra fields can ride along
    if (!PET_STATUSES.includes(o.pet_status)) err("L7", "outcome.pet_status", "invalid enum");
    if (o.reported_on !== null && !isDate(o.reported_on)) err("L7", "outcome.reported_on", "null or real date");
    if (o.pet_status !== "unknown" && o.reported_on === null) err("L7", "outcome.reported_on", "a reported outcome needs a report date");
    if (isDate(o.reported_on) && isDate(e.occurred_on) && o.reported_on < e.occurred_on) err("L7", "outcome.reported_on", "before occurred_on");
  }
  return { ok: errors.length === 0, errors };
}

/**
 * Validate a whole ledger (array, oldest first): every entry, unique ids, the L6 hash chain, the L5 per-campaign
 * spend vs reported donations (shortfall exposed as unfunded_sen, never hidden), and the L8 banner state.
 * Returns { ok, errors, chainOk, changedAt, head, campaigns: {id: {donation_reported_sen, spend_sen,
 * pledge_simulated_sen, unfunded_sen}}, showNonePartnerBanner }.
 */
export function validateLedger(entries) {
  const errors = [];
  if (!Array.isArray(entries)) return { ok: false, errors: [{ rule: "S", path: "", msg: "ledger must be an array" }], chainOk: false, changedAt: 0, head: null, campaigns: {}, showNonePartnerBanner: true };
  const ids = new Set();
  let chainOk = true, changedAt = -1, prevHash = ZERO_HASH;
  const campaigns = Object.create(null); // B-1: no prototype, so "__proto__" / "toString" ids cannot reach Object.prototype
  entries.forEach((e, i) => {
    const r = validateLedgerEntry(e);
    r.errors.forEach((x) => errors.push({ ...x, path: `[${i}]${x.path ? "." + x.path : ""}` }));
    if (!isObj(e)) { chainOk = false; if (changedAt < 0) changedAt = i; return; }
    if (ids.has(e.entry_id)) errors.push({ rule: "S", path: `[${i}].entry_id`, msg: "duplicate entry_id" });
    ids.add(e.entry_id);
    if (e.prev_entry_sha256 !== prevHash) {
      chainOk = false;
      if (changedAt < 0) changedAt = i;
      errors.push({ rule: "L6", path: `[${i}].prev_entry_sha256`, msg: "ledger changed: hash chain broken" });
    }
    let h = null;
    try { h = entryHash(e); } catch { h = null; }
    prevHash = h === null ? "invalid" : h;
    if (typeof e.campaign_id === "string" && CAMPAIGN_ID_RE.test(e.campaign_id) && Number.isSafeInteger(e.amount_sen) && e.amount_sen > 0) {
      const c = (campaigns[e.campaign_id] ||= { donation_reported_sen: 0, spend_sen: 0, pledge_simulated_sen: 0, unfunded_sen: 0 });
      if (e.kind === "donation_reported") c.donation_reported_sen += e.amount_sen;
      else if (e.kind === "spend") c.spend_sen += e.amount_sen;
      else if (e.kind === "pledge_simulated") c.pledge_simulated_sen += e.amount_sen;
    }
  });
  for (const c of Object.values(campaigns)) c.unfunded_sen = Math.max(0, c.spend_sen - c.donation_reported_sen); // L5
  const showNonePartnerBanner = !entries.some((e) => isObj(e) && (e.data_provenance === "pilot" || e.data_provenance === "live")); // L8
  return { ok: errors.length === 0, errors, chainOk, changedAt: chainOk ? -1 : changedAt, head: entries.length ? prevHash : ZERO_HASH, campaigns, showNonePartnerBanner };
}

/** Append with chain + validation; returns a new array (the input is never mutated). */
export function appendEntry(entries, fields) {
  const v = validateLedger(entries);
  if (!v.chainOk) throw new Error("ledger changed: refuse to append to a broken chain");
  return [...entries, buildLedgerEntry(fields, entries.length ? entries[entries.length - 1] : null)];
}

/**
 * View model (keys + vars only). L5: unfunded shortfall lines are always present when > 0. L6: "changed" flag
 * and chain head. L7: outcomes are labelled self-reported and never counted as model success. L8: the
 * no-partner banner shows until a pilot entry exists.
 */
export function ledgerView(entries) {
  const v = validateLedger(entries);
  return {
    titleKey: "v51.ledger_title",
    bannerKey: v.showNonePartnerBanner ? "v51.ledger_none_partner" : null,
    changed: !v.chainOk,
    head: v.head,
    rows: (Array.isArray(entries) ? entries : []).filter(isObj).map((e) => ({
      entry_id: e.entry_id,
      kind: e.kind,
      amount_sen: e.amount_sen,
      category: e.category,
      receipt: e.receipt && e.receipt.status === "verified"
        ? { key: "v51.ledger_verified", vars: { checker: e.receipt.verified_by_role, date: e.receipt.verified_on } }
        : { key: "v51.ledger_pending", vars: {} },
      outcome: e.outcome ? { status: e.outcome.pet_status, selfReported: true, countedAsModelSuccess: false } : null,
    })),
    campaigns: Object.entries(v.campaigns).map(([id, c]) => ({ id, ...c, unfunded: c.unfunded_sen > 0 })),
  };
}

/**
 * One CSV cell (RFC 4180): quotes on `"`, `,`, CR or LF, and neutralises spreadsheet formulas by prefixing a
 * leading `=`, `+`, `-`, `@`, TAB or CR with `'` (then quoting). null/undefined -> empty cell.
 */
export function csvCell(v) {
  if (v === null || v === undefined) return "";
  let s = String(v);
  let quote = /[",\r\n]/.test(s);
  if (/^[=+\-@\t\r]/.test(s)) { s = "'" + s; quote = true; }
  return quote ? '"' + s.replace(/"/g, '""') + '"' : s;
}

/** Monthly CSV export: entry fields only, 0 person IDs, integer sen. Validates first and throws on any error. */
export const CSV_COLUMNS = Object.freeze(["entry_id", "campaign_id", "data_provenance", "kind", "amount_sen", "category", "occurred_on", "receipt_status", "receipt_sha256", "outcome_pet_status", "prev_entry_sha256"]);
export function ledgerCsv(entries) {
  const v = validateLedger(entries);
  if (!v.ok) throw new Error("ledgerCsv: refusing to export an invalid ledger: " + v.errors.slice(0, 3).map((x) => x.rule + " " + x.path).join("; "));
  const lines = [CSV_COLUMNS.join(",")];
  for (const e of entries) lines.push([e.entry_id, e.campaign_id, e.data_provenance, e.kind, e.amount_sen, e.category, e.occurred_on, e.receipt.status, e.receipt.sha256, e.outcome.pet_status, e.prev_entry_sha256].map(csvCell).join(","));
  return lines.join("\n") + "\n";
}

/** Synthetic demo ledger (Demo Shelter campaigns only, placeholder receipts). */
export function demoLedger() {
  let L = [];
  L = appendEntry(L, { entry_id: "led_demo0001", campaign_id: "cmp_demo0001", kind: "pledge_simulated", amount_sen: 3000, category: "vaccination", occurred_on: "2026-12-20" });
  L = appendEntry(L, { entry_id: "led_demo0002", campaign_id: "cmp_demo0001", kind: "pledge_simulated", amount_sen: 5000, category: "deworming", occurred_on: "2026-12-21" });
  L = appendEntry(L, { entry_id: "led_demo0003", campaign_id: "cmp_demo0001", kind: "spend", amount_sen: 12000, category: "vaccination", occurred_on: "2026-12-22" });
  L = appendEntry(L, { entry_id: "led_demo0004", campaign_id: "cmp_demo0003", kind: "pledge_simulated", amount_sen: 15000, category: "dry_food_month", occurred_on: "2026-12-23", outcome: { pet_status: "fostered", reported_on: "2026-12-24" } });
  return L;
}
