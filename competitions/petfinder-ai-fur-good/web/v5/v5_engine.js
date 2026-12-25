/**
 * AI Fur Good v5 browser engine: zero-GPU dual-student inference.
 *
 * Line-for-line mirror of the exported-artifact path in src/v5_cpu_model.py
 * (`score_exported_artifact`): raw listing -> leak-guarded columns ->
 * v2 dense features (web/fur_good_v2.js + web/app.js math) + v2 TF-IDF text
 * logit -> in-fold smoothed priors (`te_*`) + log-frequencies (`lf_*`) ->
 * multilingual cues (`mt_*`) -> optional label-free shelter aggregates (`sh_*`,
 * batch CSV triage only) -> 160 depth-3 trees compared as
 * `Math.fround(x) <= threshold` (sklearn float32 splits) -> Platt.
 *
 * Everything runs locally: zero network calls, zero uploads. RescuerID is
 * only read in memory to group a shelter's own uploaded CSV; it is never
 * exported, stored, or displayed.
 */

import { PY_ISDIGIT, PY_ISUPPER, PY_ISSPACE, PY_RE_DIGIT } from "./py_unicode_tables.js";

export const BUNDLE_SCHEMA = "fur_good_v5_edge_dual_student";
export const STUDENT_LISTING = "v5_student_listing_only";
export const STUDENT_BATCH = "v5_student";
export const SEALED_BUNDLE_SHA256 = "6c277f7df1cab4df4076f5c7a87d723cf0617b59af6f55f989b06bc5a2a912aa";
export const SEALED_BUNDLE_BYTES = 202500;
export const VERIFIED_METRICS = Object.freeze({
  v2_full_rerun: 0.6849,
  v5_teacher: 0.7072,
  v5_student: 0.7038,
  v5_student_listing_only: 0.6954,
  v41_live_floor: 0.6907,
});

// ------------------------------------------------------------------ CPython code-point classes
function rangeSet(flatRanges) {
  const starts = [];
  const ends = [];
  for (let i = 0; i < flatRanges.length; i += 2) {
    starts.push(flatRanges[i]);
    ends.push(flatRanges[i + 1]);
  }
  return function has(cp) {
    let lo = 0;
    let hi = starts.length - 1;
    while (lo <= hi) {
      const mid = (lo + hi) >> 1;
      if (cp < starts[mid]) hi = mid - 1;
      else if (cp > ends[mid]) lo = mid + 1;
      else return true;
    }
    return false;
  };
}
const pyIsDigit = rangeSet(PY_ISDIGIT);
const pyIsUpper = rangeSet(PY_ISUPPER);
const pyIsSpace = rangeSet(PY_ISSPACE);
const pyReDigit = rangeSet(PY_RE_DIGIT);

// ------------------------------------------------------------------ v1 / v2 helpers (web/app.js, web/fur_good_v2.js)
const TRIM_PATTERN = /^[ \t\n\r\f\v\u00A0\uFEFF]+|[ \t\n\r\f\v\u00A0\uFEFF]+$/g;
const CTA_PATTERN = /\b(adopt|foster|sponsor|help|home|rescue|care|forever|shelter|donate|family)\b/i;
const MEDICAL_PATTERN = /\b(vaccin\w*|deworm\w*|steriliz\w*|spay\w*|neuter\w*|vet\w*|healthy|microchip\w*)\b/i;
const WORD_PATTERN = /[A-Za-z0-9']+/g;
const SENTENCE_SPLIT_PATTERN = /[.!?]+/;
const WORD_COUNT_PATTERN = /[A-Za-z0-9']+/g;
const STRICT_NUMBER = /^[+-]?[0-9]+(\.[0-9]+)?([eE][+-]?[0-9]+)?$/;
const MIN_WORD_LEN = 2;
const MAX_WORD_LEN = 30;
const CHAR_NGRAM = 4;
const NUMERIC_FIELDS = [
  "Type", "Age", "Breed1", "Breed2", "Gender", "Color1", "Color2", "Color3",
  "MaturitySize", "FurLength", "Vaccinated", "Dewormed", "Sterilized", "Health",
  "Quantity", "Fee", "VideoAmt", "PhotoAmt",
];

/** Python `mp._trim_text`: str(value or "") then v1 trim. */
export function trimText(value) {
  const falsy = value === null || value === undefined || value === "" || value === 0 || value === false;
  return (falsy ? "" : String(value)).replace(TRIM_PATTERN, "");
}

function parseFloatDefault(value, fallback) {
  if (value === null || value === undefined || value === "") return fallback;
  const parsed = Number(value);
  return Number.isFinite(parsed) ? parsed : fallback;
}

function parseOptionalFloat(value) {
  if (value === null || value === undefined || value === "") return null;
  const parsed = Number(value);
  return Number.isFinite(parsed) ? parsed : null;
}

export function strictNumber(value) {
  if (typeof value === "boolean") return null;
  if (typeof value === "number") return Number.isFinite(value) ? value : null;
  if (typeof value === "string" && STRICT_NUMBER.test(value)) {
    const v = Number(value);
    return Number.isFinite(v) ? v : null;
  }
  return null;
}

function sanitizeRecord(record) {
  const out = Object.assign({}, record);
  for (const key of NUMERIC_FIELDS) {
    if (Object.prototype.hasOwnProperty.call(out, key)) {
      const v = strictNumber(out[key]);
      if (v === null) delete out[key];
      else out[key] = v;
    }
  }
  if (typeof out.Description !== "string") out.Description = "";
  return out;
}

// ------------------------------------------------------------------ AntiLeakageGuard
const FORBIDDEN_EXACT = new Set([
  "petid", "name", "rescuerid", "adoptionspeed", "urgencytarget", "high_urgency",
  "donationoutcome", "postadoptionstatus", "actualfundsraised", "matcheddonorid",
]);
const FORBIDDEN_PREFIXES = ["target_", "label_", "leak_", "post_", "future_", "actual_", "outcome_"];
const FORBIDDEN_SUBSTRINGS = ["leakage", "ground_truth", "payout"];

export function isForbiddenColumn(name) {
  const n = String(name).trim().toLowerCase();
  if (FORBIDDEN_EXACT.has(n)) return true;
  if (FORBIDDEN_PREFIXES.some((p) => n.startsWith(p))) return true;
  return FORBIDDEN_SUBSTRINGS.some((s) => n.includes(s));
}

export function stripLeakyColumns(row) {
  const out = {};
  for (const [k, v] of Object.entries(row)) if (!isForbiddenColumn(k)) out[k] = v;
  return out;
}

// ------------------------------------------------------------------ v1 raw features (mirror of web/app.js)
function extractRawFeatures(row) {
  const petType = parseFloatDefault(row.Type, 1.0);
  const age = Math.max(0.0, parseFloatDefault(row.Age, 12.0));
  const breed1 = parseFloatDefault(row.Breed1, 0.0);
  const breed2 = parseFloatDefault(row.Breed2, 0.0);
  const gender = parseFloatDefault(row.Gender, 1.0);
  const maturitySize = parseFloatDefault(row.MaturitySize, 2.0);
  const vaccinated = parseFloatDefault(row.Vaccinated, 3.0);
  const dewormed = parseFloatDefault(row.Dewormed, 3.0);
  const sterilized = parseFloatDefault(row.Sterilized, 3.0);
  const health = parseFloatDefault(row.Health, 1.0);
  const quantity = Math.max(1.0, parseFloatDefault(row.Quantity, 1.0));
  const fee = Math.max(0.0, parseFloatDefault(row.Fee, 0.0));
  const videoAmt = Math.max(0.0, parseFloatDefault(row.VideoAmt, 0.0));
  const photoAmt = Math.max(0.0, parseFloatDefault(row.PhotoAmt, 0.0));
  const medicalReady =
    ((Math.trunc(vaccinated) === 1 ? 1.0 : 0.0) +
      (Math.trunc(dewormed) === 1 ? 1.0 : 0.0) +
      (Math.trunc(sterilized) === 1 ? 1.0 : 0.0)) / 3.0;
  const description = String(row.Description === null || row.Description === undefined ? "" : row.Description).replace(TRIM_PATTERN, "");
  const charLen = Array.from(description).length;
  const words = description.match(WORD_PATTERN) || [];
  const wordCount = words.length;
  const sentences = description
    .split(SENTENCE_SPLIT_PATTERN)
    .map((s) => s.replace(TRIM_PATTERN, ""))
    .filter((s) => s.length > 0);
  const sentenceCount = wordCount > 0 ? Math.max(1, sentences.length) : 0;
  const avgWordLen = wordCount > 0 ? words.reduce((acc, w) => acc + w.length, 0) / wordCount : 0.0;
  const avgSentenceLen = sentenceCount > 0 ? wordCount / sentenceCount : 0.0;
  let readability = 0.0;
  if (wordCount > 0) {
    const raw = 1.0 - 0.02 * Math.max(0.0, avgSentenceLen - 12.0) - 0.08 * Math.max(0.0, avgWordLen - 4.5);
    readability = Math.max(0.0, Math.min(1.0, raw));
  }
  let alphaCount = 0;
  let upperCount = 0;
  for (let i = 0; i < description.length; i += 1) {
    const code = description.charCodeAt(i);
    if ((code >= 65 && code <= 90) || (code >= 97 && code <= 122)) {
      alphaCount += 1;
      if (code >= 65 && code <= 90) upperCount += 1;
    }
  }
  const upperRatio = alphaCount > 0 ? upperCount / alphaCount : 0.0;
  const brightness = parseOptionalFloat(row.ImageBrightness);
  const sharpness = parseOptionalFloat(row.ImageSharpness);
  const aspectRatio = parseOptionalFloat(row.ImageAspectRatio);
  const hasImg = brightness !== null && sharpness !== null && aspectRatio !== null;
  let bDev;
  let sNorm;
  let aPen;
  if (hasImg) {
    bDev = Math.abs(Math.max(0.0, Math.min(1.0, brightness)) - 0.55);
    sNorm = Math.max(0.0, Math.min(1.0, sharpness));
    aPen = Math.min(2.0, Math.abs(Math.max(0.2, aspectRatio) - 1.0));
  } else {
    bDev = photoAmt === 0 ? 0.25 : 0.15;
    sNorm = photoAmt === 0 ? 0.0 : 0.5;
    aPen = photoAmt === 0 ? 0.5 : 0.2;
  }
  return {
    is_dog: Math.trunc(petType) === 1 ? 1.0 : 0.0,
    age_months_log: Math.log1p(age),
    is_puppy_kitten: age <= 6.0 ? 1.0 : 0.0,
    is_senior: age >= 60.0 ? 1.0 : 0.0,
    is_mixed_breed: Math.trunc(breed2) > 0 || Math.trunc(breed1) === 307 ? 1.0 : 0.0,
    is_male: Math.trunc(gender) === 1 ? 1.0 : 0.0,
    size_large: Math.trunc(maturitySize) >= 3 ? 1.0 : 0.0,
    medical_ready_score: medicalReady,
    health_needs_care: Math.trunc(health) >= 2 ? 1.0 : 0.0,
    fee_log: Math.log1p(fee),
    is_free: fee === 0.0 ? 1.0 : 0.0,
    quantity_log: Math.log1p(quantity),
    has_video: videoAmt > 0 ? 1.0 : 0.0,
    photo_count_log: Math.log1p(photoAmt),
    has_no_photo: photoAmt === 0 ? 1.0 : 0.0,
    desc_char_len_log: Math.log1p(charLen),
    desc_word_count_log: Math.log1p(wordCount),
    desc_sentence_count: Math.min(sentenceCount, 20),
    desc_avg_word_len: Math.min(avgWordLen, 15.0),
    desc_avg_sentence_len: Math.min(avgSentenceLen, 60.0),
    desc_readability_score: readability,
    desc_has_cta: CTA_PATTERN.test(description) ? 1.0 : 0.0,
    desc_has_medical_detail: MEDICAL_PATTERN.test(description) ? 1.0 : 0.0,
    desc_upper_ratio: upperRatio,
    desc_is_missing: charLen < 15 ? 1.0 : 0.0,
    img_brightness_dev: bDev,
    img_sharpness_norm: sNorm,
    img_aspect_penalty: aPen,
    has_image_metrics: hasImg ? 1.0 : 0.0,
  };
}

// ------------------------------------------------------------------ v2 text + cues + tabular (mirror of web/fur_good_v2.js)
function isWordCp(cp) {
  return (cp >= 97 && cp <= 122) || (cp >= 48 && cp <= 57) || (cp >= 0xc0 && cp <= 0x24f && cp !== 0xd7 && cp !== 0xf7);
}
function isCjkCp(cp) {
  return (cp >= 0x3400 && cp <= 0x4dbf) || (cp >= 0x4e00 && cp <= 0x9fff) || (cp >= 0xf900 && cp <= 0xfaff);
}
function isEmojiCp(cp) {
  return (cp >= 0x1f000 && cp <= 0x1faff) || (cp >= 0x2600 && cp <= 0x27bf);
}

export function normalizeText(value) {
  const text = trimText(value);
  let out = "";
  for (const ch of text) {
    const cp = ch.codePointAt(0);
    out += cp >= 65 && cp <= 90 ? String.fromCharCode(cp + 32) : ch;
  }
  return out;
}

function tokenize(norm) {
  const tokens = [];
  let word = [];
  let cjk = [];
  const flushWord = () => {
    if (word.length === 0) return;
    const w = word.join("");
    const wLen = word.length;
    word = [];
    if (wLen >= MIN_WORD_LEN && wLen <= MAX_WORD_LEN) {
      tokens.push(w);
      const padded = Array.from("_" + w + "_");
      for (let i = 0; i + CHAR_NGRAM <= padded.length; i += 1) tokens.push("#" + padded.slice(i, i + CHAR_NGRAM).join(""));
    }
  };
  const flushCjk = () => {
    if (cjk.length === 0) return;
    for (const c of cjk) tokens.push(c);
    for (let i = 0; i + 1 < cjk.length; i += 1) tokens.push(cjk[i] + cjk[i + 1]);
    cjk = [];
  };
  for (const ch of norm) {
    const cp = ch.codePointAt(0);
    if (isWordCp(cp)) {
      flushCjk();
      word.push(ch);
    } else if (isCjkCp(cp)) {
      flushWord();
      cjk.push(ch);
    } else {
      flushWord();
      flushCjk();
      if (isEmojiCp(cp)) tokens.push(ch);
    }
  }
  flushWord();
  flushCjk();
  return tokens;
}

function countTokens(tokens) {
  const counts = new Map();
  for (const t of tokens) counts.set(t, (counts.get(t) || 0) + 1);
  return counts;
}

const CARE_CUES = [
  ["cue_vaccinated", ["vaccin", "vaksin", "疫苗"]],
  ["cue_dewormed", ["deworm", "de-worm", "cacing", "驱虫"]],
  ["cue_sterilized", ["steril", "spay", "neuter", "mandul", "绝育", "结扎"]],
  ["cue_house_trained", ["toilet", "potty", "litter", "house train", "housetrain", "house-train", "berak", "kencing", "猫砂", "定点"]],
  ["cue_personality", ["friendly", "playful", "gentle", "loving", "affection", "active", "calm", "manja", "jinak", "aktif", "comel", "亲人", "温顺", "活泼", "可爱"]],
  ["cue_contact", ["call", "whatsapp", "sms", "contact", "hubungi", "telefon", "联系"]],
  ["cue_medical", ["vet", "clinic", "klinik", "medic", "treatment", "rawatan", "sakit", "sick", "injur", "兽医"]],
  ["cue_urgent", ["urgent", "segera", "asap", "紧急"]],
  ["cue_adopt", ["adopt", "angkat", "forever home", "领养"]],
];
const MALAY_HINTS = [" dan ", " yang ", " sudah ", " untuk ", " sangat ", "kucing", "anjing", "comel"];
const CARE_COMPLETENESS_CUES = [
  "cue_vaccinated", "cue_dewormed", "cue_sterilized", "cue_house_trained", "cue_personality", "cue_contact", "cue_medical",
];

function careCueFeatures(norm) {
  const feats = {};
  for (const [name, terms] of CARE_CUES) feats[name] = terms.some((t) => norm.includes(t)) ? 1.0 : 0.0;
  let completeness = 0.0;
  for (const name of CARE_COMPLETENESS_CUES) completeness += feats[name];
  feats.care_completeness = completeness / CARE_COMPLETENESS_CUES.length;
  let nCjk = 0;
  let nEmoji = 0;
  for (const ch of norm) {
    const cp = ch.codePointAt(0);
    if (isCjkCp(cp)) nCjk += 1;
    else if (isEmojiCp(cp)) nEmoji += 1;
  }
  const padded = " " + norm + " ";
  feats.text_cjk_log = Math.log1p(nCjk);
  feats.text_emoji_count = Math.min(nEmoji, 10);
  feats.text_has_malay = MALAY_HINTS.some((h) => padded.includes(h)) ? 1.0 : 0.0;
  return feats;
}

const AGE_BUCKET_EDGES = [3.0, 6.0, 12.0, 36.0, 72.0];
function ageBucketV2(age) {
  for (let i = 0; i < AGE_BUCKET_EDGES.length; i += 1) if (age <= AGE_BUCKET_EDGES[i]) return i;
  return AGE_BUCKET_EDGES.length;
}
function feeTierV2(fee) {
  if (fee <= 0.0) return 0.0;
  if (fee <= 50.0) return 1.0;
  if (fee <= 150.0) return 2.0;
  if (fee <= 300.0) return 3.0;
  return 4.0;
}
function clampInt(v, lo, hi) {
  return Math.min(Math.max(Math.trunc(v), lo), hi);
}

function tabularV2Extras(row, base) {
  const petType = parseFloatDefault(row.Type, 1.0);
  const age = Math.max(0.0, parseFloatDefault(row.Age, 12.0));
  const breed1 = parseFloatDefault(row.Breed1, 0.0);
  const breed2 = parseFloatDefault(row.Breed2, 0.0);
  const gender = parseFloatDefault(row.Gender, 1.0);
  const maturity = parseFloatDefault(row.MaturitySize, 2.0);
  const fur = parseFloatDefault(row.FurLength, 2.0);
  const vacc = parseFloatDefault(row.Vaccinated, 3.0);
  const dew = parseFloatDefault(row.Dewormed, 3.0);
  const ster = parseFloatDefault(row.Sterilized, 3.0);
  const health = parseFloatDefault(row.Health, 1.0);
  const quantity = Math.max(1.0, parseFloatDefault(row.Quantity, 1.0));
  const fee = Math.max(0.0, parseFloatDefault(row.Fee, 0.0));
  const photo = Math.max(0.0, parseFloatDefault(row.PhotoAmt, 0.0));
  let colors = 0.0;
  for (const col of ["Color1", "Color2", "Color3"]) if (parseFloatDefault(row[col], 0.0) > 0.0) colors += 1.0;
  const isDog = Math.trunc(petType) === 1 ? 1.0 : 0.0;
  const b1 = Math.trunc(breed1);
  const b2 = Math.trunc(breed2);
  const isPure = b1 > 0 && b1 !== 307 && (b2 === 0 || b2 === b1) ? 1.0 : 0.0;
  const unsure = ((Math.trunc(vacc) === 3 ? 1.0 : 0.0) + (Math.trunc(dew) === 3 ? 1.0 : 0.0) + (Math.trunc(ster) === 3 ? 1.0 : 0.0)) / 3.0;
  const noFrac = ((Math.trunc(vacc) === 2 ? 1.0 : 0.0) + (Math.trunc(dew) === 2 ? 1.0 : 0.0) + (Math.trunc(ster) === 2 ? 1.0 : 0.0)) / 3.0;
  const bucket = ageBucketV2(age);
  const photoSat = 1.0 - Math.exp(-photo / 4.0);
  const words = (trimText(row.Description).match(WORD_COUNT_PATTERN) || []).length;
  const feats = {
    age_months_capped: Math.min(age, 255.0),
    age_bucket: bucket,
    is_pure_breed: isPure,
    fee_tier: feeTierV2(fee),
    fee_per_pet_log: Math.log1p(fee / quantity),
    photo_saturation: photoSat,
    photos_per_pet_log: Math.log1p(photo / quantity),
    health_unsure_frac: unsure,
    health_no_frac: noFrac,
    health_level: clampInt(health, 1, 3),
    color_count: colors,
    fur_length: clampInt(fur, 0, 3),
    maturity_size: clampInt(maturity, 0, 4),
    gender_code: clampInt(gender, 1, 3),
    dog_x_age_log: isDog * base.age_months_log,
    dog_x_size: isDog * base.size_large,
    desc_words_per_pet_log: Math.log1p(words / quantity),
    desc_len_x_photo: base.desc_word_count_log * photoSat,
  };
  const species = ["dog", "cat"];
  for (let s = 0; s < 2; s += 1) {
    const flag = s === 0 ? isDog : 1.0 - isDog;
    for (let b = 0; b < 6; b += 1) feats[`sa_${species[s]}_${b}`] = flag * (bucket === b ? 1.0 : 0.0);
  }
  return feats;
}

function denseFeatures(stripped, textLogit) {
  const record = sanitizeRecord(stripped);
  const base = extractRawFeatures(record);
  const feats = Object.assign({}, base);
  Object.assign(feats, tabularV2Extras(record, base));
  Object.assign(feats, careCueFeatures(normalizeText(record.Description)));
  feats.text_logit = textLogit;
  return feats;
}

const vocabCache = new WeakMap();
export function textLogitFromArtifact(norm, textArt) {
  let vocab = vocabCache.get(textArt);
  if (!vocab) {
    vocab = new Map(Object.entries(textArt.vocab));
    vocabCache.set(textArt, vocab);
  }
  let sq = 0.0;
  let dot = 0.0;
  for (const [term, tf] of countTokens(tokenize(norm))) {
    const entry = vocab.get(term);
    if (entry === undefined) continue;
    const w = (1.0 + Math.log(tf)) * entry[0];
    sq += w * w;
    dot += w * entry[1];
  }
  let z = Number(textArt.intercept);
  if (sq > 0.0) z += dot / Math.sqrt(sq);
  return z;
}

// ------------------------------------------------------------------ v5 priors (te_*/lf_*)
export const TE_KEYS = [
  ["te_breed1", ["Breed1"]],
  ["te_breed2", ["Breed2"]],
  ["te_breed_pair", ["Breed1", "Breed2"]],
  ["te_mixed", ["Type", "_mixed"]],
  ["te_state", ["State"]],
  ["te_color1", ["Color1"]],
  ["te_color_pair", ["Color1", "Color2"]],
  ["te_age_size", ["Type", "_age_bucket", "MaturitySize"]],
  ["te_type_breed1", ["Type", "Breed1"]],
  ["te_state_type", ["State", "Type"]],
  ["te_fee_tier", ["Type", "_fee_tier"]],
  ["te_care", ["Vaccinated", "Dewormed", "Sterilized"]],
];
const TE_KEY_MAP = new Map(TE_KEYS);
export const FREQ_KEYS = ["te_breed1", "te_breed_pair", "te_state", "te_color_pair", "te_type_breed1"];

function num(r, key) {
  const v = strictNumber(r[key]);
  return v === null ? 0.0 : v;
}

function catValue(r, col) {
  if (col === "_mixed") {
    const b1 = num(r, "Breed1");
    const b2 = num(r, "Breed2");
    return b1 === 307 || (b2 !== 0 && b2 !== b1) ? "1" : "0";
  }
  if (col === "_age_bucket") {
    const a = num(r, "Age");
    const edges = [3, 6, 12, 36, 1e9];
    for (let i = 0; i < edges.length; i += 1) if (a <= edges[i]) return String(i);
    return String(edges.length - 1);
  }
  if (col === "_fee_tier") {
    const f = num(r, "Fee");
    const edges = [0, 50, 150, 1e9];
    for (let i = 0; i < edges.length; i += 1) if (f <= edges[i]) return String(i);
    return String(edges.length - 1);
  }
  return trimText(r[col]);
}

export function categoryKey(stripped, cols) {
  return cols.map((c) => catValue(stripped, c)).join("|");
}

function pyLogit(p) {
  const q = Math.min(Math.max(p, 1e-4), 1 - 1e-4);
  return Math.log(q / (1 - q));
}

function lookup(table, key, fallback) {
  return Object.prototype.hasOwnProperty.call(table, key) ? table[key] : fallback;
}

// ------------------------------------------------------------------ v5 multilingual cues (mt_*)
const MS_WORDS = new Set(
  ("dan yang untuk ini itu dia sangat comel anak kucing anjing manja sihat suntikan vaksin mandul " +
    "percuma adopsi pengambilan cari rumah baru sayang dengan tidak boleh ada saya kami sila hubungi " +
    "lelaki betina umur bulan tahun makan main jinak aktif tolong segera").split(" "),
);
const EN_STOP = new Set("the and is a to of for with he she it very her his this that are be".split(" "));
const MEDICAL = ["vaccin", "deworm", "neuter", "spay", "steril", "vet", "suntik", "mandul", "vaksin", "health", "疫苗", "绝育", "驱虫"];
const URGENCY = ["urgent", "asap", "please", "help", "need home", "segera", "tolong", "moving", "abandon", "dumped", "rescue", "street", "found", "紧急"];
const TEMPER = ["playful", "friendly", "manja", "cute", "comel", "gentle", "loving", "active", "jinak", "affectionate", "calm", "litter", "trained", "toilet"];
const CONTACT = ["call", "whatsapp", "sms", "contact", "hubungi", "pm ", "email", "text me", "wechat"];
const SENT_CPS = new Set([".", "!", "?", "。", "！", "？"]);
export const MTEXT_NAMES = [
  "mt_len_log", "mt_words_log", "mt_unique_ratio", "mt_sent_log", "mt_avg_word_len", "mt_latin_frac",
  "mt_cjk_frac", "mt_digit_frac", "mt_upper_frac", "mt_excl", "mt_ms_frac", "mt_en_frac", "mt_medical",
  "mt_urgency", "mt_temper", "mt_contact", "mt_phone", "mt_empty", "mt_qty_gt1",
];

function pyStr(value) {
  const falsy = value === null || value === undefined || value === "" || value === 0 || value === false;
  return falsy ? "" : String(value);
}

/** Python `_PHONE = re.compile(r"\d[\d\s\-]{7,}\d")` search over code points. */
function hasPhone(cps) {
  let first = -1;
  let last = -1;
  for (let i = 0; i <= cps.length; i += 1) {
    const cp = i < cps.length ? cps[i] : -1;
    const isD = cp >= 0 && pyReDigit(cp);
    const inClass = isD || (cp >= 0 && (pyIsSpace(cp) || cp === 45));
    if (!inClass) {
      if (first >= 0 && last - first >= 8) return true;
      first = -1;
      last = -1;
      continue;
    }
    if (isD) {
      if (first < 0) first = i;
      last = i;
    }
  }
  return false;
}

export function mtextFeatures(stripped) {
  const raw = pyStr(stripped.Description);
  const low = raw.toLowerCase();
  const words = low.match(/[a-z]+/g) || [];
  const cps = Array.from(raw, (c) => c.codePointAt(0));
  const nChars = Math.max(1, cps.length);
  let latin = 0;
  let cjk = 0;
  let digits = 0;
  let upper = 0;
  let sentRuns = 0;
  let inSent = false;
  let excl = false;
  for (const cp of cps) {
    if ((cp >= 65 && cp <= 90) || (cp >= 97 && cp <= 122)) latin += 1;
    if (cp >= 0x4e00 && cp <= 0x9fff) cjk += 1;
    if (pyIsDigit(cp)) digits += 1;
    if (pyIsUpper(cp)) upper += 1;
    if (cp === 33) excl = true;
    const s = SENT_CPS.has(String.fromCodePoint(cp));
    if (s && !inSent) sentRuns += 1;
    inSent = s;
  }
  const nw = Math.max(1, words.length);
  let wordLen = 0;
  let ms = 0;
  let en = 0;
  for (const w of words) {
    wordLen += w.length;
    if (MS_WORDS.has(w)) ms += 1;
    if (EN_STOP.has(w)) en += 1;
  }
  let stripped0 = 0;
  for (const cp of cps) if (!pyIsSpace(cp)) stripped0 += 1;
  const count = (list) => list.reduce((acc, k) => acc + (low.includes(k) ? 1 : 0), 0);
  return [
    Math.log1p(cps.length), Math.log1p(words.length), new Set(words).size / nw,
    Math.log1p(sentRuns), words.length ? wordLen / nw : 0.0,
    latin / nChars, cjk / nChars, digits / nChars, upper / Math.max(1, latin), excl ? 1.0 : 0.0,
    ms / nw, en / nw,
    count(MEDICAL), count(URGENCY), count(TEMPER), CONTACT.some((k) => low.includes(k)) ? 1.0 : 0.0,
    hasPhone(cps) ? 1.0 : 0.0, stripped0 === 0 ? 1.0 : 0.0,
    num(stripped, "Quantity") > 1 ? 1.0 : 0.0,
  ];
}

// ------------------------------------------------------------------ v5 shelter aggregates (sh_*)
export const SHELTER_NAMES = [
  "sh_count_log", "sh_photo_mean", "sh_fee_pos_frac", "sh_dog_frac", "sh_desc_len_mean",
  "sh_breed_div", "sh_age_mean_log", "sh_qty_mean",
];

/** numpy float64 `add.reduce` pairwise summation (PW_BLOCKSIZE = 128, 8-way unrolled). */
function pairwiseSum(a, lo, n) {
  if (n < 8) {
    let res = 0.0;
    for (let i = 0; i < n; i += 1) res += a[lo + i];
    return res;
  }
  if (n <= 128) {
    const r = [];
    for (let j = 0; j < 8; j += 1) r.push(a[lo + j]);
    let i = 8;
    for (; i < n - (n % 8); i += 8) for (let j = 0; j < 8; j += 1) r[j] += a[lo + i + j];
    let res = (r[0] + r[1] + (r[2] + r[3])) + (r[4] + r[5] + (r[6] + r[7]));
    for (; i < n; i += 1) res += a[lo + i];
    return res;
  }
  let n2 = Math.floor(n / 2);
  n2 -= n2 % 8;
  return pairwiseSum(a, lo, n2) + pairwiseSum(a, lo + n2, n - n2);
}
function npMean(values) {
  return pairwiseSum(values, 0, values.length) / values.length;
}

/** Python `_group_keys`: trimmed RescuerID or a per-row singleton. In memory only. */
export function groupKeys(records) {
  return records.map((r, i) => trimText(r.RescuerID) || `__missing_${i}`);
}

export function shelterFeatures(records, groups) {
  const by = new Map();
  groups.forEach((g, i) => {
    if (!by.has(g)) by.set(g, []);
    by.get(g).push(i);
  });
  const cache = new Map();
  return records.map((_, i) => {
    const g = groups[i];
    if (cache.has(g)) return cache.get(g);
    const rows = by.get(g);
    const n = rows.length;
    const breeds = new Set(rows.map((j) => {
      const b = records[j].Breed1;
      return b === undefined || b === null ? "\u0000none" : String(b);
    }));
    const out = [
      Math.log1p(n),
      npMean(rows.map((j) => num(records[j], "PhotoAmt"))),
      npMean(rows.map((j) => (num(records[j], "Fee") > 0 ? 1.0 : 0.0))),
      npMean(rows.map((j) => (num(records[j], "Type") === 1 ? 1.0 : 0.0))),
      npMean(rows.map((j) => Math.log1p(Array.from(pyStr(stripLeakyColumns(records[j]).Description)).length))),
      breeds.size / n,
      npMean(rows.map((j) => Math.log1p(Math.max(0.0, num(records[j], "Age"))))),
      npMean(rows.map((j) => num(records[j], "Quantity"))),
    ];
    cache.set(g, out);
    return out;
  });
}

// ------------------------------------------------------------------ trees
export function treesZ(model, x) {
  let z = Number(model.init);
  for (const nodes of model.trees) {
    let n = 0;
    while (nodes[n].length === 4) {
      const node = nodes[n];
      n = Math.fround(x[node[0]]) <= node[1] ? node[2] : node[3];
    }
    z += nodes[n][0];
  }
  return Number(model.platt[0]) + Number(model.platt[1]) * z;
}

export function sigmoid(z) {
  if (z >= 0) return 1 / (1 + Math.exp(-Math.min(z, 60)));
  const e = Math.exp(Math.max(z, -60));
  return e / (1 + e);
}

export function validateBundle(bundle) {
  if (!bundle || bundle.schema !== BUNDLE_SCHEMA) throw new Error("unexpected bundle schema");
  for (const name of [STUDENT_LISTING, STUDENT_BATCH]) {
    const m = bundle.models && bundle.models[name];
    if (!m || !Array.isArray(m.trees) || !Array.isArray(m.features) || m.compare !== "float32(x) <= threshold") {
      throw new Error(`invalid student ${name}`);
    }
  }
  if (!bundle.te_tables || !bundle.text_model || !bundle.text_model.vocab) throw new Error("missing shared tables");
  return true;
}

/** All named features for one raw record (shelter row optional). */
export function featureMap(record, bundle, shelterRow) {
  const stripped = stripLeakyColumns(record);
  const tLogit = textLogitFromArtifact(normalizeText(stripped.Description), bundle.text_model);
  const feats = denseFeatures(stripped, tLogit);
  const te = bundle.te_tables;
  for (const [name, cols] of TE_KEYS) {
    const info = te[name];
    feats[name] = pyLogit(lookup(info.table, categoryKey(stripped, cols), info.prior));
  }
  for (const name of FREQ_KEYS) {
    const lf = "lf_" + name.slice(3);
    feats[lf] = Math.log1p(lookup(te[lf], categoryKey(stripped, TE_KEY_MAP.get(name)), 0));
  }
  mtextFeatures(stripped).forEach((v, k) => {
    feats[MTEXT_NAMES[k]] = v;
  });
  if (shelterRow) shelterRow.forEach((v, k) => {
    feats[SHELTER_NAMES[k]] = v;
  });
  return feats;
}

function vectorFor(model, feats) {
  return model.features.map((name) => {
    const v = feats[name];
    if (typeof v !== "number" || !Number.isFinite(v)) throw new Error(`missing feature ${name}`);
    return v;
  });
}

/** Single-Listing mode: shelter-free `v5_student_listing_only`. */
export function scoreListing(record, bundle) {
  const model = bundle.models[STUDENT_LISTING];
  const feats = featureMap(record, bundle, null);
  const z = treesZ(model, vectorFor(model, feats));
  return { model: STUDENT_LISTING, z, prob: sigmoid(z), features: feats };
}

/** Batch CSV Triage mode: `v5_student` with per-shelter aggregates over the uploaded rows. */
export function scoreBatch(records, bundle) {
  const model = bundle.models[STUDENT_BATCH];
  const sh = shelterFeatures(records, groupKeys(records));
  return records.map((r, i) => {
    const z = treesZ(model, vectorFor(model, featureMap(r, bundle, sh[i])));
    return { z, prob: sigmoid(z) };
  });
}

/** Listing-only logits for many rows (no shelter context). */
export function scoreListingBatch(records, bundle) {
  return records.map((r) => scoreListing(r, bundle).z);
}

// ------------------------------------------------------------------ CSV (Python csv.DictReader, utf-8-sig)
export function parseCsv(text) {
  let src = text.charCodeAt(0) === 0xfeff ? text.slice(1) : text;
  const rows = [];
  let row = [];
  let field = "";
  let inQuotes = false;
  let fieldStarted = false;
  let i = 0;
  const pushField = () => {
    row.push(field);
    field = "";
    fieldStarted = false;
  };
  const pushRow = () => {
    if (!(row.length === 0 || (row.length === 1 && row[0] === "" && !fieldStarted))) rows.push(row);
    row = [];
  };
  while (i < src.length) {
    const c = src[i];
    if (inQuotes) {
      if (c === '"') {
        if (src[i + 1] === '"') {
          field += '"';
          i += 2;
          continue;
        }
        inQuotes = false;
        i += 1;
        continue;
      }
      field += c;
      i += 1;
      continue;
    }
    if (c === '"' && field === "") {
      inQuotes = true;
      fieldStarted = true;
      i += 1;
    } else if (c === ",") {
      fieldStarted = true;
      pushField();
      i += 1;
    } else if (c === "\r" || c === "\n") {
      const quoted = fieldStarted;
      if (row.length > 0 || field !== "" || quoted) pushField();
      pushRow();
      i += c === "\r" && src[i + 1] === "\n" ? 2 : 1;
    } else {
      field += c;
      fieldStarted = true;
      i += 1;
    }
  }
  if (row.length > 0 || field !== "" || fieldStarted) {
    pushField();
    pushRow();
  }
  src = null;
  if (rows.length === 0) return [];
  const header = rows[0];
  return rows.slice(1).map((vals) => {
    const rec = {};
    header.forEach((h, k) => {
      rec[h] = k < vals.length ? vals[k] : undefined;
    });
    return rec;
  });
}
