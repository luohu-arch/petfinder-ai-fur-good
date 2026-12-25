// i18n_v51_patch.js — PetFinder.my "AI Fur Good" v5.1: 30 new keys x 3 locales (en / ms / zh-Hans) = 90 strings,
// copied verbatim from the Item 368 spec table, plus one app item key (v5.item_foster_board_month) for the R3
// foster tier. Checked by the repo's own checkZeroEnglishLeakage (L13) and checkParity, and by a neutral-wording
// scan (no accusation words). Merge is additive only: an existing v5 key is never overwritten. Pure ES module.

export const LOCALES = Object.freeze(["en", "ms", "zh-Hans"]);
export const EXPECTED_KEY_COUNT = 30;
export const EXPECTED_STRING_COUNT = 90;

export const STRINGS_V51 = Object.freeze({
  "en": Object.freeze({
    "v51.p100_line": "Chance of waiting 100+ days or not being adopted: {pct}",
    "v51.p30_line": "Chance of waiting more than a month: {pct}",
    "v51.alert_title": "Urgent rescue alert",
    "v51.alert_body": "Similar past listings often waited 100+ days. This is a statistical estimate, not a judgement of this pet.",
    "v51.band_r0": "Usual wait",
    "v51.band_r1": "Watch",
    "v51.band_r2": "Urgent",
    "v51.band_r3": "Critical",
    "v51.act_fix": "Fix the top 3 listing gaps",
    "v51.act_poster": "Make an urgent poster",
    "v51.act_campaign": "Draft a suggested campaign",
    "v51.tier_suggest": "Suggested campaign tier: {tier}, goal {goal}",
    "v51.tier_note": "Illustrative estimate only. The shelter sets the real amount from a vet quote. No money is collected here.",
    "v51.poster_badge": "Needs a home soon",
    "v51.batch_urgent_only": "Show urgent and critical only",
    "v51.batch_col_p100": "100+ days chance",
    "v51.dup_title": "Similar listing text",
    "v51.dup_cross": "Possible cross-listing or repost: check before sharing (rows {a} and {b})",
    "v51.dup_template": "Template text from the same poster (rows {a} and {b}), shown for information only",
    "v51.dup_none": "No near-identical listing text found in {n} rows ({ms} ms)",
    "v51.dup_privacy": "Poster IDs stay on this device and are never included in the download.",
    "v51.rel_title": "Reliability: predicted vs observed",
    "v51.rel_caption": "10 equal-width bins, out-of-fold. Slope {slope}, ECE {ece}.",
    "v51.slider_label": "Drag to compare before and after",
    "v51.ledger_title": "Impact ledger",
    "v51.ledger_pending": "Receipt pending: no verified receipt yet",
    "v51.ledger_verified": "Receipt checked by {checker} on {date}",
    "v51.ledger_none_partner": "No shelter partner yet. All entries are synthetic examples.",
    "v51.breed_other": "Other breeds (original English name)",
    "v51.breed_unknown": "Unknown",
  }),
  "ms": Object.freeze({
    "v51.p100_line": "Peluang menunggu 100+ hari atau tidak diambil: {pct}",
    "v51.p30_line": "Peluang menunggu lebih sebulan: {pct}",
    "v51.alert_title": "Amaran penyelamatan segera",
    "v51.alert_body": "Iklan serupa sebelum ini sering menunggu 100+ hari. Ini anggaran statistik, bukan penilaian terhadap haiwan ini.",
    "v51.band_r0": "Tempoh biasa",
    "v51.band_r1": "Perhatian",
    "v51.band_r2": "Segera",
    "v51.band_r3": "Kritikal",
    "v51.act_fix": "Baiki 3 kelemahan utama iklan",
    "v51.act_poster": "Buat poster segera",
    "v51.act_campaign": "Draf kempen cadangan",
    "v51.tier_suggest": "Peringkat kempen dicadangkan: {tier}, sasaran {goal}",
    "v51.tier_note": "Anggaran ilustrasi sahaja. Rumah perlindungan menetapkan jumlah sebenar daripada sebut harga veterinar. Tiada wang dikutip di sini.",
    "v51.poster_badge": "Perlukan rumah segera",
    "v51.batch_urgent_only": "Papar segera dan kritikal sahaja",
    "v51.batch_col_p100": "Peluang 100+ hari",
    "v51.dup_title": "Teks iklan serupa",
    "v51.dup_cross": "Kemungkinan iklan berganda atau siaran semula: semak sebelum berkongsi (baris {a} dan {b})",
    "v51.dup_template": "Teks templat daripada pengiklan sama (baris {a} dan {b}), sekadar makluman",
    "v51.dup_none": "Tiada teks iklan hampir sama ditemui dalam {n} baris ({ms} ms)",
    "v51.dup_privacy": "ID pengiklan kekal pada peranti ini dan tidak dimasukkan dalam muat turun.",
    "v51.rel_title": "Kebolehpercayaan: ramalan berbanding pemerhatian",
    "v51.rel_caption": "10 sela sama lebar, luar lipatan. Cerun {slope}, ECE {ece}.",
    "v51.slider_label": "Seret untuk banding sebelum dan selepas",
    "v51.ledger_title": "Lejar impak",
    "v51.ledger_pending": "Resit belum ada: tiada resit disahkan lagi",
    "v51.ledger_verified": "Resit disemak oleh {checker} pada {date}",
    "v51.ledger_none_partner": "Belum ada rakan rumah perlindungan. Semua catatan ialah contoh sintetik.",
    "v51.breed_other": "Baka lain (nama asal Inggeris)",
    "v51.breed_unknown": "Tidak diketahui",
  }),
  "zh-Hans": Object.freeze({
    "v51.p100_line": "等待 100 天以上或未被领养的概率：{pct}",
    "v51.p30_line": "等待超过一个月的概率：{pct}",
    "v51.alert_title": "紧急救助提醒",
    "v51.alert_body": "过往相似的刊登常常等待 100 天以上。这是统计估计，不是对这只动物的评判。",
    "v51.band_r0": "一般等待",
    "v51.band_r1": "留意",
    "v51.band_r2": "紧急",
    "v51.band_r3": "危急",
    "v51.act_fix": "修正刊登的 3 个主要不足",
    "v51.act_poster": "制作紧急海报",
    "v51.act_campaign": "起草建议筹款活动",
    "v51.tier_suggest": "建议筹款级别：{tier}，目标 {goal}",
    "v51.tier_note": "仅为示意估算。实际金额由收容所依据兽医报价决定。本站不收取任何款项。",
    "v51.poster_badge": "急需一个家",
    "v51.batch_urgent_only": "只显示紧急和危急",
    "v51.batch_col_p100": "100 天以上概率",
    "v51.dup_title": "相似的刊登文字",
    "v51.dup_cross": "可能是跨平台重复刊登或转贴：分享前请核实（第 {a} 行与第 {b} 行）",
    "v51.dup_template": "同一发布者的模板文字（第 {a} 行与第 {b} 行），仅供参考",
    "v51.dup_none": "在 {n} 行中未发现几乎相同的刊登文字（{ms} 毫秒）",
    "v51.dup_privacy": "发布者编号只保留在本设备上，不会包含在下载文件中。",
    "v51.rel_title": "可靠性：预测与实际对比",
    "v51.rel_caption": "10 个等宽区间，折外预测。斜率 {slope}，校准误差 {ece}。",
    "v51.slider_label": "拖动以对比修图前后",
    "v51.ledger_title": "影响力账本",
    "v51.ledger_pending": "收据待上传：尚无已核实收据",
    "v51.ledger_verified": "收据已由 {checker} 于 {date} 核实",
    "v51.ledger_none_partner": "尚无合作收容所。所有记录均为合成示例。",
    "v51.breed_other": "其他品种（英文原名）",
    "v51.breed_unknown": "未知",
  }),
});

/** New app_v5 item label for the R3 foster tier (goes into the i18n_v5_app.js table, not the v5 STRINGS table). */
export const APP_ITEM_KEYS_V51 = Object.freeze({
  en: Object.freeze({ "v5.item_foster_board_month": "One month of foster boarding" }),
  ms: Object.freeze({ "v5.item_foster_board_month": "Penjagaan foster sebulan" }),
  "zh-Hans": Object.freeze({ "v5.item_foster_board_month": "一个月寄养食宿" }),
});

/**
 * Additive merge of a patch table into a base table ({en, ms, "zh-Hans"}). Throws on a key collision or on a
 * locale missing from either side. Returns a new frozen table; inputs are not mutated.
 */
export function mergeStrings(base, patch = STRINGS_V51) {
  const out = {};
  for (const loc of LOCALES) {
    if (!base || !base[loc] || !patch[loc]) throw new Error("missing locale " + loc);
    for (const t of [base[loc], patch[loc]]) if (Object.prototype.hasOwnProperty.call(t, "__proto__")) throw new Error("refusing own __proto__ key");
    for (const k of Object.keys(patch[loc])) if (Object.prototype.hasOwnProperty.call(base[loc], k)) throw new Error("key collision " + k);
    out[loc] = Object.freeze({ ...base[loc], ...patch[loc] });
  }
  return Object.freeze(out);
}

/** {name} placeholder interpolation (same grammar as i18n_v5.js); unknown placeholders are left untouched. */
export function interpolate(template, vars = {}) {
  return String(template).replace(/\{([A-Za-z_][A-Za-z0-9_]*)\}/g, (m, k) => (Object.prototype.hasOwnProperty.call(vars, k) ? String(vars[k]) : m));
}

/** Lookup with en fallback, then the key itself. */
export function tV51(locale, key, vars) {
  const l = LOCALES.includes(locale) ? locale : "en";
  const own = (t) => (t && typeof key === "string" && Object.prototype.hasOwnProperty.call(t, key) ? t[key] : undefined);
  const s = own(STRINGS_V51[l]) ?? own(STRINGS_V51.en) ?? String(key);
  return interpolate(s, vars);
}
