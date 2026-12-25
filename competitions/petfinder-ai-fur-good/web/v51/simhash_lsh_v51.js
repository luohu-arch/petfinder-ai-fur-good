// simhash_lsh_v51.js — PetFinder.my "AI Fur Good" v5.1 Track C: similar-listing-text check (Batch tab).
// Codepoint char 4-gram uint32-pair SimHash-64 + 4x16 LSH banding at Hamming <= 3 (complete by pigeonhole),
// plus the C-I3 template/repost perturbation gate. Pure ES module, zero deps, zero network, no BigInt.
// Wording is neutral by design: pairs are "similar listing text"; same-poster pairs are labelled as
// templates (informational), other pairs as "check before sharing". Output carries row numbers only.
// Bit-identical twin: simhash_v51_ref.py (Python, stdlib). Academic competition entry, MIT.

export const SCHEMA = "simhash_v51/1";
export const SHINGLE_K = 4;
export const MIN_SHINGLES = 8; // fewer shingles -> "short": exact normalised equality only, never LSH-bucketed
export const HAMMING_MAX = 3;
export const BANDS = 4; // 4 x 16 bits; any pair at H <= 3 shares >= 1 band exactly (pigeonhole)
export const GROUP_LINE_CAP = 64; // components larger than this are reported as one "group of N" line
export const MIN_WORDS_FLAG = 4; // generic one-liners ("good dog", "for adoption") are never flagged; 0 = spec-exact
export const MIN_CJK_FLAG = 8; // space-less scripts: a row with >= 8 Han/Kana/Hangul codepoints is never skipped by the word guard
export const MAX_CODEPOINTS = 200000; // hard input cap after normalisation (identical in the Python twin)
export const FNV_OFFSET_HI = 0xcbf29ce4;
export const FNV_OFFSET_LO = 0x84222325;
// splitmix64 finaliser constants (same as the shipped v5 mix64)
const M1_HI = 0xbf58476d, M1_LO = 0x1ce4e5b9;
const M2_HI = 0x94d049bb, M2_LO = 0x133111eb;

/* ------------------------------ normalisation ------------------------------ */

// Python str.casefold() deltas over String.prototype.toLowerCase(), generated from the Unicode 13.0
// database and checked per codepoint over all 281,392 assigned codepoints (0 mismatches).
const CASEFOLD_EXTRA = new Map([[0xb5,"\u{3bc}"],[0xdf,"\u{73}\u{73}"],[0x149,"\u{2bc}\u{6e}"],[0x17f,"\u{73}"],[0x1f0,"\u{6a}\u{30c}"],[0x345,"\u{3b9}"],[0x390,"\u{3b9}\u{308}\u{301}"],[0x3b0,"\u{3c5}\u{308}\u{301}"],[0x3c2,"\u{3c3}"],[0x3d0,"\u{3b2}"],[0x3d1,"\u{3b8}"],[0x3d5,"\u{3c6}"],[0x3d6,"\u{3c0}"],[0x3f0,"\u{3ba}"],[0x3f1,"\u{3c1}"],[0x3f5,"\u{3b5}"],[0x587,"\u{565}\u{582}"],[0x13f8,"\u{13f0}"],[0x13f9,"\u{13f1}"],[0x13fa,"\u{13f2}"],[0x13fb,"\u{13f3}"],[0x13fc,"\u{13f4}"],[0x13fd,"\u{13f5}"],[0x1c80,"\u{432}"],[0x1c81,"\u{434}"],[0x1c82,"\u{43e}"],[0x1c83,"\u{441}"],[0x1c84,"\u{442}"],[0x1c85,"\u{442}"],[0x1c86,"\u{44a}"],[0x1c87,"\u{463}"],[0x1c88,"\u{a64b}"],[0x1e96,"\u{68}\u{331}"],[0x1e97,"\u{74}\u{308}"],[0x1e98,"\u{77}\u{30a}"],[0x1e99,"\u{79}\u{30a}"],[0x1e9a,"\u{61}\u{2be}"],[0x1e9b,"\u{1e61}"],[0x1f50,"\u{3c5}\u{313}"],[0x1f52,"\u{3c5}\u{313}\u{300}"],[0x1f54,"\u{3c5}\u{313}\u{301}"],[0x1f56,"\u{3c5}\u{313}\u{342}"],[0x1f80,"\u{1f00}\u{3b9}"],[0x1f81,"\u{1f01}\u{3b9}"],[0x1f82,"\u{1f02}\u{3b9}"],[0x1f83,"\u{1f03}\u{3b9}"],[0x1f84,"\u{1f04}\u{3b9}"],[0x1f85,"\u{1f05}\u{3b9}"],[0x1f86,"\u{1f06}\u{3b9}"],[0x1f87,"\u{1f07}\u{3b9}"],[0x1f90,"\u{1f20}\u{3b9}"],[0x1f91,"\u{1f21}\u{3b9}"],[0x1f92,"\u{1f22}\u{3b9}"],[0x1f93,"\u{1f23}\u{3b9}"],[0x1f94,"\u{1f24}\u{3b9}"],[0x1f95,"\u{1f25}\u{3b9}"],[0x1f96,"\u{1f26}\u{3b9}"],[0x1f97,"\u{1f27}\u{3b9}"],[0x1fa0,"\u{1f60}\u{3b9}"],[0x1fa1,"\u{1f61}\u{3b9}"],[0x1fa2,"\u{1f62}\u{3b9}"],[0x1fa3,"\u{1f63}\u{3b9}"],[0x1fa4,"\u{1f64}\u{3b9}"],[0x1fa5,"\u{1f65}\u{3b9}"],[0x1fa6,"\u{1f66}\u{3b9}"],[0x1fa7,"\u{1f67}\u{3b9}"],[0x1fb2,"\u{1f70}\u{3b9}"],[0x1fb3,"\u{3b1}\u{3b9}"],[0x1fb4,"\u{3ac}\u{3b9}"],[0x1fb6,"\u{3b1}\u{342}"],[0x1fb7,"\u{3b1}\u{342}\u{3b9}"],[0x1fbe,"\u{3b9}"],[0x1fc2,"\u{1f74}\u{3b9}"],[0x1fc3,"\u{3b7}\u{3b9}"],[0x1fc4,"\u{3ae}\u{3b9}"],[0x1fc6,"\u{3b7}\u{342}"],[0x1fc7,"\u{3b7}\u{342}\u{3b9}"],[0x1fd2,"\u{3b9}\u{308}\u{300}"],[0x1fd3,"\u{3b9}\u{308}\u{301}"],[0x1fd6,"\u{3b9}\u{342}"],[0x1fd7,"\u{3b9}\u{308}\u{342}"],[0x1fe2,"\u{3c5}\u{308}\u{300}"],[0x1fe3,"\u{3c5}\u{308}\u{301}"],[0x1fe4,"\u{3c1}\u{313}"],[0x1fe6,"\u{3c5}\u{342}"],[0x1fe7,"\u{3c5}\u{308}\u{342}"],[0x1ff2,"\u{1f7c}\u{3b9}"],[0x1ff3,"\u{3c9}\u{3b9}"],[0x1ff4,"\u{3ce}\u{3b9}"],[0x1ff6,"\u{3c9}\u{342}"],[0x1ff7,"\u{3c9}\u{342}\u{3b9}"],[0xab70,"\u{13a0}"],[0xab71,"\u{13a1}"],[0xab72,"\u{13a2}"],[0xab73,"\u{13a3}"],[0xab74,"\u{13a4}"],[0xab75,"\u{13a5}"],[0xab76,"\u{13a6}"],[0xab77,"\u{13a7}"],[0xab78,"\u{13a8}"],[0xab79,"\u{13a9}"],[0xab7a,"\u{13aa}"],[0xab7b,"\u{13ab}"],[0xab7c,"\u{13ac}"],[0xab7d,"\u{13ad}"],[0xab7e,"\u{13ae}"],[0xab7f,"\u{13af}"],[0xab80,"\u{13b0}"],[0xab81,"\u{13b1}"],[0xab82,"\u{13b2}"],[0xab83,"\u{13b3}"],[0xab84,"\u{13b4}"],[0xab85,"\u{13b5}"],[0xab86,"\u{13b6}"],[0xab87,"\u{13b7}"],[0xab88,"\u{13b8}"],[0xab89,"\u{13b9}"],[0xab8a,"\u{13ba}"],[0xab8b,"\u{13bb}"],[0xab8c,"\u{13bc}"],[0xab8d,"\u{13bd}"],[0xab8e,"\u{13be}"],[0xab8f,"\u{13bf}"],[0xab90,"\u{13c0}"],[0xab91,"\u{13c1}"],[0xab92,"\u{13c2}"],[0xab93,"\u{13c3}"],[0xab94,"\u{13c4}"],[0xab95,"\u{13c5}"],[0xab96,"\u{13c6}"],[0xab97,"\u{13c7}"],[0xab98,"\u{13c8}"],[0xab99,"\u{13c9}"],[0xab9a,"\u{13ca}"],[0xab9b,"\u{13cb}"],[0xab9c,"\u{13cc}"],[0xab9d,"\u{13cd}"],[0xab9e,"\u{13ce}"],[0xab9f,"\u{13cf}"],[0xaba0,"\u{13d0}"],[0xaba1,"\u{13d1}"],[0xaba2,"\u{13d2}"],[0xaba3,"\u{13d3}"],[0xaba4,"\u{13d4}"],[0xaba5,"\u{13d5}"],[0xaba6,"\u{13d6}"],[0xaba7,"\u{13d7}"],[0xaba8,"\u{13d8}"],[0xaba9,"\u{13d9}"],[0xabaa,"\u{13da}"],[0xabab,"\u{13db}"],[0xabac,"\u{13dc}"],[0xabad,"\u{13dd}"],[0xabae,"\u{13de}"],[0xabaf,"\u{13df}"],[0xabb0,"\u{13e0}"],[0xabb1,"\u{13e1}"],[0xabb2,"\u{13e2}"],[0xabb3,"\u{13e3}"],[0xabb4,"\u{13e4}"],[0xabb5,"\u{13e5}"],[0xabb6,"\u{13e6}"],[0xabb7,"\u{13e7}"],[0xabb8,"\u{13e8}"],[0xabb9,"\u{13e9}"],[0xabba,"\u{13ea}"],[0xabbb,"\u{13eb}"],[0xabbc,"\u{13ec}"],[0xabbd,"\u{13ed}"],[0xabbe,"\u{13ee}"],[0xabbf,"\u{13ef}"],[0xfb00,"\u{66}\u{66}"],[0xfb01,"\u{66}\u{69}"],[0xfb02,"\u{66}\u{6c}"],[0xfb03,"\u{66}\u{66}\u{69}"],[0xfb04,"\u{66}\u{66}\u{6c}"],[0xfb05,"\u{73}\u{74}"],[0xfb06,"\u{73}\u{74}"],[0xfb13,"\u{574}\u{576}"],[0xfb14,"\u{574}\u{565}"],[0xfb15,"\u{574}\u{56b}"],[0xfb16,"\u{57e}\u{576}"],[0xfb17,"\u{574}\u{56d}"]]);

const LONE_SURROGATE_RE = /[\uD800-\uDBFF](?![\uDC00-\uDFFF])|(?<![\uD800-\uDBFF])[\uDC00-\uDFFF]/g;
const MOBILE_RE = /(?:\+?6?0)?1[0-9][ \t\n\r\f\v-]?[0-9]{3,4}[ \t\n\r\f\v-]?[0-9]{4}/g;
const LANDLINE_RE = /0[0-9]{1,2}[ \t\n\r\f\v-]?[0-9]{6,8}/g;
const DIGITS_RE = /[0-9]+/g;
const VS_RE = /[\uFE00-\uFE0F\u20E3]|\uDB40[\uDD00-\uDDEF]/g; // variation selectors, keycap, VS17-256
const NON_LNM_RUN_RE = /[^\p{L}\p{N}\p{M}]+/gu; // a run of non-letter/number/mark (spaces included) -> one space
const WS_SPLIT_RE = /[ \t\n\r\f\v]+/; // explicit set: identical in Python (no engine-specific \s)

const CASEFOLD_RE = new RegExp("[" + [...CASEFOLD_EXTRA.keys()].map((c) => "\\u" + c.toString(16).padStart(4, "0")).join("") + "]", "g");
function casefold(s) {
  const low = s.toLowerCase();
  CASEFOLD_RE.lastIndex = 0;
  return CASEFOLD_RE.test(low) ? low.replace(CASEFOLD_RE, (ch) => CASEFOLD_EXTRA.get(ch.charCodeAt(0))) : low;
}

/** URL rule (https?://\S+ | www\.\S+) then email rule (\S+@\S+), applied per whitespace token: linear time. */
function stripUrlsEmails(s) {
  if (s.indexOf("@") === -1 && s.indexOf("http://") === -1 && s.indexOf("https://") === -1 && s.indexOf("www.") === -1) return s;
  const toks = s.split(WS_SPLIT_RE);
  for (let i = 0; i < toks.length; i++) {
    let t = toks[i];
    if (t.length === 0) continue;
    let cut = -1;
    for (const pat of ["http://", "https://", "www."]) {
      const j = t.indexOf(pat);
      if (j !== -1 && (cut === -1 || j < cut)) cut = j;
    }
    if (cut !== -1) t = t.slice(0, cut);
    const at = t.indexOf("@", 1);
    if (at !== -1 && at <= t.length - 2) t = ""; // an "@" with >= 1 char on both sides: \S+@\S+ spans the token
    toks[i] = t;
  }
  return toks.join(" ");
}

/** Spec §2.1 normalisation. Deterministic and bit-identical to the Python twin on Unicode 13 text. */
export function normalizeText(text) {
  let s = text === null || text === undefined ? "" : String(text);
  s = (typeof s.isWellFormed === "function" ? (s.isWellFormed() ? s : s.toWellFormed()) : s.replace(LONE_SURROGATE_RE, "\uFFFD")).normalize("NFKC");
  s = casefold(s);
  s = s.replace(MOBILE_RE, " ").replace(LANDLINE_RE, " ");
  s = stripUrlsEmails(s);
  s = s.replace(DIGITS_RE, "").replace(VS_RE, "").replace(NON_LNM_RUN_RE, " ");
  let a = 0, b = s.length;
  while (a < b && s.charCodeAt(a) === 32) a++;
  while (b > a && s.charCodeAt(b - 1) === 32) b--;
  s = s.slice(a, b);
  return s;
}

/* ------------------------------ uint32 64-bit math ------------------------------ */

/** (ah,al) * (bh,bl) mod 2^64 -> writes int32 [hi, lo] into out. 16-bit limbs, no float division/modulo. */
function mul64(ah, al, bh, bl, out) {
  const a0 = al & 0xffff, a1 = al >>> 16, b0 = bl & 0xffff, b1 = bl >>> 16;
  const m1 = a0 * b1, m2 = a1 * b0; // each < 2^32
  const t = ((a0 * b0) >>> 16) + (m1 & 0xffff) + (m2 & 0xffff); // < 2^18
  out[0] = (a1 * b1 + (m1 >>> 16) + (m2 >>> 16) + (t >>> 16) + Math.imul(ah, bl) + Math.imul(al, bh)) | 0;
  out[1] = Math.imul(al, bl);
}

const TMP = new Int32Array(2);
/** splitmix64 finaliser on int32 (hi, lo): x^=x>>30; x*=M1; x^=x>>27; x*=M2; x^=x>>31. */
function mix64(hi, lo, out) {
  lo = lo ^ ((lo >>> 30) | (hi << 2)); hi = hi ^ (hi >>> 30);
  mul64(hi, lo, M1_HI, M1_LO, TMP); hi = TMP[0]; lo = TMP[1];
  lo = lo ^ ((lo >>> 27) | (hi << 5)); hi = hi ^ (hi >>> 27);
  mul64(hi, lo, M2_HI, M2_LO, TMP); hi = TMP[0]; lo = TMP[1];
  out[1] = lo ^ ((lo >>> 31) | (hi << 1)); out[0] = hi ^ (hi >>> 31);
}

// FNV-1a 64 step on int32 limbs, prime 2^40 + 0x1b3: carry = floor(lo * 0x1b3 / 2^32) from 16-bit halves,
// and the 2^40 term adds lo << 8 to hi. Every intermediate stays below 2^31, so V8 keeps it in int32.
/** 64-bit FNV-1a over a byte array -> [hi, lo] uint32 (exposed for parity tests). */
export function fnv1a64Bytes(bytes) {
  let hi = FNV_OFFSET_HI | 0, lo = FNV_OFFSET_LO | 0;
  for (let i = 0; i < bytes.length; i++) {
    lo ^= bytes[i];
    const c = (((lo >>> 16) * 0x1b3) + (((lo & 0xffff) * 0x1b3) >>> 16)) >>> 16;
    hi = (Math.imul(hi, 0x1b3) + c + (lo << 8)) | 0;
    lo = Math.imul(lo, 0x1b3);
  }
  return [hi >>> 0, lo >>> 0];
}

/* ------------------------------ SimHash-64 (lane counters + shingle memo) ------------------------------ */

const CP = new Int32Array(MAX_CODEPOINTS + 4);
const HOUT = new Int32Array(2);
const U8 = new Uint8Array(16);
// Byte-lane counters: LANE_A[b] puts bits 0..3 of byte b into 4 byte lanes, LANE_B[b] bits 4..7.
// 16 int32 accumulators hold 64 counters of 8 bits each; they are flushed every 255 shingles.
const LANE_A = new Int32Array(256), LANE_B = new Int32Array(256);
for (let b = 0; b < 256; b++) {
  let x = 0, y = 0;
  for (let i = 0; i < 4; i++) { if ((b >>> i) & 1) x |= 1 << (8 * i); if ((b >>> (i + 4)) & 1) y |= 1 << (8 * i); }
  LANE_A[b] = x; LANE_B[b] = y;
}
const ACC = new Int32Array(16);
const COUNTS = new Int32Array(64);
// Memo of the pure function (4 codepoints) -> mix64(fnv1a64(utf8)). Direct-mapped, 2^18 slots (6 MiB); a slot is
// only reused when all 4 codepoints match, so results never depend on cache state.
const MEMO_BITS = 18;
const MEMO = new Int32Array((1 << MEMO_BITS) * 6).fill(-1);

function hashShingle(c0, c1, c2, c3, out) {
  let nb = 0;
  for (let q = 0; q < 4; q++) {
    const cp = q === 0 ? c0 : q === 1 ? c1 : q === 2 ? c2 : c3;
    if (cp < 0x80) U8[nb++] = cp;
    else if (cp < 0x800) { U8[nb++] = 0xc0 | (cp >> 6); U8[nb++] = 0x80 | (cp & 63); }
    else if (cp < 0x10000) { U8[nb++] = 0xe0 | (cp >> 12); U8[nb++] = 0x80 | ((cp >> 6) & 63); U8[nb++] = 0x80 | (cp & 63); }
    else { U8[nb++] = 0xf0 | (cp >> 18); U8[nb++] = 0x80 | ((cp >> 12) & 63); U8[nb++] = 0x80 | ((cp >> 6) & 63); U8[nb++] = 0x80 | (cp & 63); }
  }
  let hi = FNV_OFFSET_HI | 0, lo = FNV_OFFSET_LO | 0;
  for (let j = 0; j < nb; j++) {
    lo ^= U8[j];
    const cy = (((lo >>> 16) * 0x1b3) + (((lo & 0xffff) * 0x1b3) >>> 16)) >>> 16;
    hi = (Math.imul(hi, 0x1b3) + cy + (lo << 8)) | 0;
    lo = Math.imul(lo, 0x1b3);
  }
  mix64(hi, lo, out);
}

function flushLanes() {
  for (let w = 0; w < 16; w++) {
    const v = ACC[w];
    if (v === 0) continue;
    // accumulator w covers bits base..base+3: word (w>>3) [0 = lo, 1 = hi], byte ((w&7)>>1), half (w&1)
    const base = (w >> 3) * 32 + ((w & 7) >> 1) * 8 + (w & 1) * 4;
    COUNTS[base] += v & 255; COUNTS[base + 1] += (v >>> 8) & 255; COUNTS[base + 2] += (v >>> 16) & 255; COUNTS[base + 3] += v >>> 24;
    ACC[w] = 0;
  }
}

/**
 * SimHash of one text. Returns { hi, lo, n, short, norm } where n = shingle count (with multiplicity),
 * words = normalised space-separated word count, cjk = Han/Kana/Hangul codepoint count (space-less scripts), hi/lo = uint32 limbs of the 64-bit fingerprint, short = n < MIN_SHINGLES
 * (norm is returned only then).
 */
export function simhash64(text) {
  const norm = normalizeText(text);
  let m = 0;
  for (let i = 0; i < norm.length && m < MAX_CODEPOINTS; i++) {
    let cp = norm.charCodeAt(i);
    if (cp >= 0xd800 && cp <= 0xdbff && i + 1 < norm.length) { cp = norm.codePointAt(i); i++; }
    CP[m++] = cp;
  }
  const n = m >= SHINGLE_K ? m - SHINGLE_K + 1 : 0;
  let words = m > 0 ? 1 : 0, cjk = 0;
  for (let i = 0; i < m; i++) {
    const c = CP[i];
    if (c === 32) words++;
    else if (c >= 0x3040 && (c <= 0x30ff || (c >= 0x3400 && c <= 0x4dbf) || (c >= 0x4e00 && c <= 0x9fff) || (c >= 0xac00 && c <= 0xd7af) || (c >= 0xf900 && c <= 0xfaff) || (c >= 0x20000 && c <= 0x3134f))) cjk++;
  }
  if (n === 0) return { hi: 0, lo: 0, n: 0, words, cjk, short: true, norm };
  ACC.fill(0); COUNTS.fill(0);
  const shift = 32 - MEMO_BITS;
  let pending = 0;
  for (let s = 0; s < n; s++) {
    const c0 = CP[s], c1 = CP[s + 1], c2 = CP[s + 2], c3 = CP[s + 3];
    const slot = ((Math.imul(c0, 0x9e3779b1) ^ Math.imul(c1, 0x85ebca77) ^ Math.imul(c2, 0xc2b2ae3d) ^ Math.imul(c3, 0x27d4eb2f)) >>> shift) * 6;
    let hi, lo;
    if (MEMO[slot] === c0 && MEMO[slot + 1] === c1 && MEMO[slot + 2] === c2 && MEMO[slot + 3] === c3) { hi = MEMO[slot + 4]; lo = MEMO[slot + 5]; }
    else {
      hashShingle(c0, c1, c2, c3, HOUT);
      hi = HOUT[0]; lo = HOUT[1];
      MEMO[slot] = c0; MEMO[slot + 1] = c1; MEMO[slot + 2] = c2; MEMO[slot + 3] = c3; MEMO[slot + 4] = hi; MEMO[slot + 5] = lo;
    }
    let b = lo & 255; ACC[0] += LANE_A[b]; ACC[1] += LANE_B[b];
    b = (lo >>> 8) & 255; ACC[2] += LANE_A[b]; ACC[3] += LANE_B[b];
    b = (lo >>> 16) & 255; ACC[4] += LANE_A[b]; ACC[5] += LANE_B[b];
    b = lo >>> 24; ACC[6] += LANE_A[b]; ACC[7] += LANE_B[b];
    b = hi & 255; ACC[8] += LANE_A[b]; ACC[9] += LANE_B[b];
    b = (hi >>> 8) & 255; ACC[10] += LANE_A[b]; ACC[11] += LANE_B[b];
    b = (hi >>> 16) & 255; ACC[12] += LANE_A[b]; ACC[13] += LANE_B[b];
    b = hi >>> 24; ACC[14] += LANE_A[b]; ACC[15] += LANE_B[b];
    if (++pending === 255) { flushLanes(); pending = 0; }
  }
  flushLanes();
  let rh = 0, rl = 0;
  for (let k = 0; k < 32; k++) {
    if (2 * COUNTS[k] > n) rl |= 1 << k;
    if (2 * COUNTS[32 + k] > n) rh |= 1 << k;
  }
  return { hi: rh >>> 0, lo: rl >>> 0, n, words, cjk, short: n < MIN_SHINGLES, norm: n < MIN_SHINGLES ? norm : null };
}

export function popcount32(x) {
  x = x - ((x >>> 1) & 0x55555555);
  x = (x & 0x33333333) + ((x >>> 2) & 0x33333333);
  return (Math.imul((x + (x >>> 4)) & 0x0f0f0f0f, 0x01010101) >>> 24);
}
export function hamming64(aHi, aLo, bHi, bLo) {
  return popcount32((aHi ^ bHi) >>> 0) + popcount32((aLo ^ bLo) >>> 0);
}
export function toHex(hi, lo) {
  return (hi >>> 0).toString(16).padStart(8, "0") + (lo >>> 0).toString(16).padStart(8, "0");
}

/* ------------------------------ LSH + confirmation ------------------------------ */

/**
 * Near-duplicate pairs over an array of texts. Identical fingerprints are grouped first; groups larger than
 * GROUP_LINE_CAP emit a star of edges (connectivity preserved) instead of all O(k^2) pairs. (Worker-side: texts only, no poster IDs).
 * Returns { n, pairs: [[a, b, h]] (0-based, a < b, sorted), hashes: {hi, lo} Uint32Arrays,
 *           short: Uint8Array (1 = short exact-only, 2 = fewer than minWords words and < MIN_CJK_FLAG CJK: skipped),
 *           stats: {hashMs, lshMs, totalMs, candidates, shortRows} }.
 */
export function findSimilarPairs(texts, { hammingMax = HAMMING_MAX, minWords = MIN_WORDS_FLAG, now = defaultNow } = {}) {
  if (!Array.isArray(texts)) throw new TypeError("texts must be an array");
  if (!Number.isInteger(hammingMax) || hammingMax < 0 || hammingMax > 3) throw new RangeError("hammingMax must be 0..3 (4x16 LSH is complete only up to 3)");
  const N = texts.length;
  if (N > 1048576) throw new RangeError("too many rows");
  if (!Number.isInteger(minWords) || minWords < 0) throw new RangeError("minWords must be a non-negative integer");
  const t0 = now();
  const H = new Uint32Array(N), L = new Uint32Array(N), S = new Uint8Array(N);
  const groups = new Map(); // identical fingerprint (non-short) or identical normalised text (short) -> rows
  for (let i = 0; i < N; i++) {
    const r = simhash64(texts[i]);
    H[i] = r.hi; L[i] = r.lo; S[i] = r.short ? 1 : 0;
    let key = null;
    if (r.words < minWords && r.cjk < MIN_CJK_FLAG) { S[i] = 2; continue; } // Latin one-liner: never flagged; CJK listings are exempt
    if (!r.short) key = "h" + r.hi + "," + r.lo;
    else if (r.norm.length > 0) key = "s" + r.norm;
    if (key !== null) { const g = groups.get(key); if (g) g.push(i); else groups.set(key, [i]); }
  }
  const t1 = now();
  const seen = new Set();
  const pairs = [];
  let candidates = 0, collapsed = 0;
  const add = (a, b, h) => {
    if (a > b) { const t = a; a = b; b = t; }
    const key = a * 1048576 + b;
    if (seen.has(key)) return;
    seen.add(key);
    pairs.push([a, b, h]);
  };
  // 1) rows with identical fingerprints (or identical short text): all pairs, or a star when the group is huge
  const reps = [];
  const members = new Map();
  for (const [key, g] of groups) {
    if (key.charCodeAt(0) === 104) { reps.push(g[0]); members.set(g[0], g); }
    if (g.length <= GROUP_LINE_CAP) { for (let x = 0; x < g.length; x++) for (let y = x + 1; y < g.length; y++) add(g[x], g[y], 0); }
    else { collapsed++; for (let y = 1; y < g.length; y++) add(g[0], g[y], 0); }
  }
  // 2) LSH over one representative per fingerprint, 4 bands x 16 bits, confirm H <= hammingMax
  for (let band = 0; band < BANDS; band++) {
    const buckets = new Map();
    for (const i of reps) {
      const k = band === 0 ? H[i] >>> 16 : band === 1 ? H[i] & 0xffff : band === 2 ? L[i] >>> 16 : L[i] & 0xffff;
      const arr = buckets.get(k);
      if (arr) arr.push(i); else buckets.set(k, [i]);
    }
    for (const arr of buckets.values()) {
      for (let x = 0; x < arr.length; x++) {
        const a = arr[x];
        for (let y = x + 1; y < arr.length; y++) {
          const b = arr[y];
          candidates++;
          const h = popcount32((H[a] ^ H[b]) >>> 0) + popcount32((L[a] ^ L[b]) >>> 0);
          if (h > hammingMax) continue;
          const ga = members.get(a), gb = members.get(b);
          if (ga.length * gb.length <= GROUP_LINE_CAP * GROUP_LINE_CAP) { for (const u of ga) for (const v of gb) add(u, v, h); }
          else { collapsed++; add(a, b, h); }
        }
      }
    }
  }
  pairs.sort((p, q) => p[0] - q[0] || p[1] - q[1]);
  const t2 = now();
  return {
    schema: SCHEMA,
    n: N,
    pairs,
    hashes: { hi: H, lo: L },
    short: S,
    stats: { hashMs: t1 - t0, lshMs: t2 - t1, totalMs: t2 - t0, candidates, shortRows: S.reduce((s, v) => s + (v === 1 ? 1 : 0), 0), fewWordRows: S.reduce((s, v) => s + (v === 2 ? 1 : 0), 0), collapsedGroups: collapsed },
  };
}

function defaultNow() {
  return typeof performance !== "undefined" && performance.now ? performance.now() : Date.now();
}

/* ------------------------------ main-thread labelling (poster IDs never leave) ------------------------------ */

/** Map raw poster-ID strings to dense in-memory Int32 codes; the strings are not retained. Missing -> -1. */
export function encodePosterIds(values) {
  const codes = new Int32Array(values.length);
  const dict = new Map();
  for (let i = 0; i < values.length; i++) {
    const v = values[i];
    if (v === null || v === undefined || v === "") { codes[i] = -1; continue; }
    let c = dict.get(v);
    if (c === undefined) { c = dict.size; dict.set(v, c); }
    codes[i] = c;
  }
  dict.clear();
  return codes;
}

/**
 * Label pairs and build UI lines + a dup_group column. posterCodes: Int32Array from encodePosterIds or null.
 * Line kinds: "cross" (v51.dup_cross, amber, check before sharing), "template" (v51.dup_template, grey),
 * "group" (component > GROUP_LINE_CAP rows: one line). Row numbers are 1-based data rows. No text, no IDs.
 */
export function labelPairs(result, posterCodes = null) {
  const N = result.n;
  if (posterCodes !== null && (!(posterCodes instanceof Int32Array) || posterCodes.length !== N)) throw new TypeError("posterCodes must be an Int32Array of length n");
  const parent = new Int32Array(N);
  for (let i = 0; i < N; i++) parent[i] = i;
  const find = (x) => { while (parent[x] !== x) { parent[x] = parent[parent[x]]; x = parent[x]; } return x; };
  for (const [a, b] of result.pairs) { const ra = find(a), rb = find(b); if (ra !== rb) parent[Math.max(ra, rb)] = Math.min(ra, rb); }
  const comp = new Map();
  for (const [a] of result.pairs) { const r = find(a); if (!comp.has(r)) comp.set(r, { rows: new Set(), pairs: [] }); }
  for (const p of result.pairs) { const c = comp.get(find(p[0])); c.rows.add(p[0]); c.rows.add(p[1]); c.pairs.push(p); }
  const dupGroup = new Int32Array(N); // 0 = none, else 1-based group number
  const lines = [];
  let g = 0;
  let cross = 0, template = 0;
  const roots = [...comp.keys()].sort((x, y) => x - y);
  for (const r of roots) {
    const c = comp.get(r);
    g++;
    for (const row of c.rows) dupGroup[row] = g;
    const kindOf = ([a, b]) => (posterCodes === null || posterCodes[a] < 0 || posterCodes[b] < 0 || posterCodes[a] !== posterCodes[b] ? "cross" : "template");
    const kinds = c.pairs.map(kindOf);
    for (const k of kinds) k === "cross" ? cross++ : template++;
    if (c.rows.size > GROUP_LINE_CAP) {
      let lo = Infinity, hi = -Infinity; // iterative: no spread, so a 150k-row component cannot overflow the stack
      for (const row of c.rows) { if (row < lo) lo = row; if (row > hi) hi = row; }
      const anyCross = kinds.includes("cross");
      lines.push({ kind: "group", group: g, size: c.rows.size, cross: anyCross, key: anyCross ? "v51.dup_cross" : "v51.dup_template", vars: { a: lo + 1, b: hi + 1 } });
    } else {
      c.pairs.forEach((p, i) => lines.push({ kind: kinds[i], group: g, key: kinds[i] === "cross" ? "v51.dup_cross" : "v51.dup_template", vars: { a: p[0] + 1, b: p[1] + 1 }, h: p[2] }));
    }
  }
  return { lines, dupGroup, groups: g, crossPairs: cross, templatePairs: template, noneKey: result.pairs.length === 0 ? "v51.dup_none" : null };
}

/** Pure Worker message handler: {type:"simhash", id, texts} -> {type:"simhash_result", id, pairs, hi, lo, stats}. */
export function handleWorkerMessage(msg) {
  if (!msg || msg.type !== "simhash" || !Array.isArray(msg.texts)) return { type: "error", id: msg && msg.id, error: "bad_request" };
  if (msg.texts.some((t) => t !== null && t !== undefined && typeof t !== "string")) return { type: "error", id: msg.id, error: "texts_must_be_strings" };
  const r = findSimilarPairs(msg.texts);
  return { type: "simhash_result", id: msg.id, n: r.n, pairs: r.pairs, hi: r.hashes.hi, lo: r.hashes.lo, stats: r.stats };
}

// Auto-wire only inside a dedicated module Worker (same-origin file; no blob:/data: workers).
if (typeof WorkerGlobalScope !== "undefined" && typeof self !== "undefined" && self instanceof WorkerGlobalScope) {
  self.onmessage = (ev) => {
    const out = handleWorkerMessage(ev.data);
    self.postMessage(out, out.hi ? [out.hi.buffer, out.lo.buffer] : []);
  };
}

/* ------------------------------ C-I3 perturbation gate ------------------------------ */

export const FAMILIES = Object.freeze(["emoji", "phone", "typo1", "bm_en_swap2", "typo3", "punct_ws"]);
const SWAP = [
  ["dog", "anjing"], ["cat", "kucing"], ["puppy", "anak anjing"], ["kitten", "anak kucing"], ["food", "makanan"],
  ["home", "rumah"], ["adopt", "ambil"], ["healthy", "sihat"], ["playful", "suka bermain"], ["friendly", "mesra"],
  ["vaccinated", "divaksin"], ["female", "betina"], ["male", "jantan"], ["cute", "comel"], ["small", "kecil"],
];
const SWAP_MAP = new Map(SWAP.flatMap(([a, b]) => [[a, b], [b, a]]));

export function mulberry32(seed) {
  let a = seed >>> 0;
  return () => {
    a = (a + 0x6d2b79f5) >>> 0;
    let t = a;
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

const LETTERS = "abcdefghijklmnopqrstuvwxyz";
function typo(text, k, rnd) {
  const chars = [...text];
  const idx = [];
  for (let i = 0; i < chars.length; i++) if (/[A-Za-z]/.test(chars[i])) idx.push(i);
  for (let t = 0; t < k && idx.length; t++) {
    const pos = idx[Math.floor(rnd() * idx.length)];
    let c;
    do c = LETTERS[Math.floor(rnd() * 26)]; while (c === chars[pos].toLowerCase());
    chars[pos] = c;
  }
  return chars.join("");
}

/** Deterministic perturbed copy of `text` for one family. */
export function perturb(text, family, rnd) {
  switch (family) {
    case "emoji": return text + " \u{1F436}\u2764\uFE0F\u{1F431}";
    case "phone": return text + " 01" + Math.floor(rnd() * 10) + "-" + String(100 + Math.floor(rnd() * 900)) + " " + String(1000 + Math.floor(rnd() * 9000));
    case "typo1": return typo(text, 1, rnd);
    case "typo3": return typo(text, 3, rnd);
    case "punct_ws": return text.replace(/ /g, () => (rnd() < 0.3 ? "  " : " ")).replace(/\./g, "!") + " ...";
    case "bm_en_swap2": {
      const w = text.split(" ");
      const hits = [];
      w.forEach((x, i) => { if (SWAP_MAP.has(x.toLowerCase())) hits.push(i); });
      for (let t = 0; t < 2; t++) {
        if (hits.length) { const i = hits.splice(Math.floor(rnd() * hits.length), 1)[0]; w[i] = SWAP_MAP.get(w[i].toLowerCase()); }
        else { const i = Math.floor(rnd() * w.length); w[i] = SWAP[Math.floor(rnd() * SWAP.length)][1]; }
      }
      return w.join(" ");
    }
    default: throw new RangeError("unknown family " + family);
  }
}

/** Wilson score interval (z = 1.96). */
export function wilson(k, n, z = 1.959963984540054) {
  if (n === 0) return [0, 1];
  const p = k / n, z2 = z * z, d = 1 + z2 / n;
  const c = (p + z2 / (2 * n)) / d, h = (z * Math.sqrt((p * (1 - p)) / n + z2 / (4 * n * n))) / d;
  return [Math.max(0, c - h), Math.min(1, c + h)];
}

/**
 * C-I3 gate (spec §2.5). Injects one perturbed copy for up to nSources sources (>= minWords words, distinct
 * posters, distinct exact clusters), each with a fresh synthetic poster code, then measures precision on
 * flagged pairs that include an injected row (TP = copy vs its source or the source's exact cluster) and
 * per-family recall. Also counts real (non-injected) pairs as cross-poster vs same-poster template pairs.
 * posterCodes: Int32Array (encodePosterIds) for the original texts.
 */
export function perturbationGate(texts, posterCodes, { nSources = 2000, seed = 42, minWords = 12, families = FAMILIES, pMin = 0.9, lbMin = 0.85 } = {}) {
  const N = texts.length;
  if (!(posterCodes instanceof Int32Array) || posterCodes.length !== N) throw new TypeError("posterCodes must be an Int32Array of length texts.length");
  const rnd = mulberry32(seed);
  const norms = texts.map(normalizeText);
  const exact = new Map();
  norms.forEach((s, i) => { if (s) { const a = exact.get(s); a ? a.push(i) : exact.set(s, [i]); } });
  const order = Array.from({ length: N }, (_, i) => i);
  for (let i = N - 1; i > 0; i--) { const j = Math.floor(rnd() * (i + 1)); [order[i], order[j]] = [order[j], order[i]]; }
  const usedPoster = new Set(), usedCluster = new Set(), sources = [];
  for (const i of order) {
    if (sources.length >= nSources) break;
    if (norms[i].split(" ").length < minWords) continue;
    const pc = posterCodes[i];
    if (pc >= 0 && usedPoster.has(pc)) continue;
    if (usedCluster.has(norms[i])) continue;
    if (pc >= 0) usedPoster.add(pc);
    usedCluster.add(norms[i]);
    sources.push(i);
  }
  let maxCode = -1;
  for (let i = 0; i < N; i++) if (posterCodes[i] > maxCode) maxCode = posterCodes[i];
  const all = texts.slice();
  const codes = new Int32Array(N + sources.length);
  codes.set(posterCodes);
  const fam = [];
  sources.forEach((src, k) => {
    const f = families[k % families.length];
    fam.push(f);
    all.push(perturb(String(texts[src]), f, rnd));
    codes[N + k] = maxCode + 1 + k;
  });
  const res = findSimilarPairs(all);
  const clusterOf = (i) => exact.get(norms[i]) || [i];
  let tp = 0, fp = 0, realCross = 0, realTemplate = 0;
  const found = new Uint8Array(sources.length);
  for (const [a, b] of res.pairs) {
    const ia = a >= N, ib = b >= N;
    if (!ia && !ib) {
      if (posterCodes[a] >= 0 && posterCodes[a] === posterCodes[b]) realTemplate++; else realCross++;
      continue;
    }
    let ok = false;
    if (ia !== ib) {
      const copy = ia ? a - N : b - N;
      const other = ia ? b : a;
      ok = clusterOf(sources[copy]).includes(other);
      if (ok) found[copy] = 1;
    }
    ok ? tp++ : fp++;
  }
  const perFamily = {};
  for (const f of families) perFamily[f] = { n: 0, found: 0, recall: 0 };
  fam.forEach((f, k) => { perFamily[f].n++; perFamily[f].found += found[k]; });
  for (const f of families) perFamily[f].recall = perFamily[f].n ? perFamily[f].found / perFamily[f].n : 0;
  const flagged = tp + fp;
  const precision = flagged ? tp / flagged : 0;
  const [lb, ub] = wilson(tp, flagged);
  const microFound = found.reduce((s, v) => s + v, 0);
  const macro = families.reduce((s, f) => s + perFamily[f].recall, 0) / families.length;
  return {
    sources: sources.length,
    corpusRows: all.length,
    tp, fp, precision, wilson95: [lb, ub],
    recall: { perFamily, macro, micro: sources.length ? microFound / sources.length : 0 },
    realPairs: { crossPoster: realCross, samePosterTemplate: realTemplate },
    pass: flagged > 0 && precision >= pMin && lb >= lbMin,
    stats: res.stats,
  };
}
