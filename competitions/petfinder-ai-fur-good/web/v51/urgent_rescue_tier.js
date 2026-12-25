// urgent_rescue_tier.js — PetFinder.my "AI Fur Good" v5.1 Track C: AdoptionSpeed == 4 risk bands (R0–R3)
// and the risk-band -> integer-sen suggested campaign tier mapping (spec §1). Pure ES module, zero deps.
// Bands are display-only and pre-registered, anchored to the train.csv base rate 4,197 / 14,993 = 27.99%.
// Every amount is an integer number of sen; campaigns are drafts with demo provenance, never auto-published,
// and pass the shipped v5 validateCampaign C1–C7 rules. Academic competition entry, MIT.

export const BASE_RATE = Object.freeze({ n: 4197, N: 14993, rate: 0.2799 });
export const NEAR_MARGIN = 0.02;
export const BANDS = Object.freeze([
  Object.freeze({ id: "R0", lo: 0.0, hi: 0.3, alert: false, key: "v51.band_r0", ui: "chip_neutral" }),
  Object.freeze({ id: "R1", lo: 0.3, hi: 0.45, alert: false, key: "v51.band_r1", ui: "chip_outline_amber" }),
  Object.freeze({ id: "R2", lo: 0.45, hi: 0.6, alert: true, key: "v51.band_r2", ui: "banner_amber" }),
  Object.freeze({ id: "R3", lo: 0.6, hi: 1.0, alert: true, key: "v51.band_r3", ui: "banner_red" }),
]);
const CUTS = [0.3, 0.45, 0.6];
export const GOAL_SEN_MIN = 1000;
export const GOAL_SEN_MAX = 2000000;
export const DISCLAIMER_KEY = "campaign.disclaimer";
/** Tier rules (spec §1.3). Amounts in sen. "foster_board_month" renders via the new app key v5.item_foster_board_month. */
export const TIER_RULES = Object.freeze([
  Object.freeze({ band: "R1", cond: "any", tier: "food", items: Object.freeze([["dry_food_month", 15000]]) }),
  Object.freeze({ band: "R2", cond: "not_sterilized", tier: "spay_neuter", items: Object.freeze([["cat_spay", 25000]]) }),
  Object.freeze({ band: "R2", cond: "not_vaccinated", tier: "medical", items: Object.freeze([["vaccination", 12000], ["deworming", 3000]]) }),
  Object.freeze({ band: "R2", cond: "else", tier: "food", items: Object.freeze([["dry_food_month", 15000], ["foster_supplies", 10000]]) }),
  Object.freeze({ band: "R3", cond: "any", tier: "foster", items: Object.freeze([["foster_board_month", 20000], ["foster_board_month", 20000], ["foster_supplies", 10000]]) }),
]);

/** Strictly validate a probability: finite number in [0, 1]. */
export function assertProbability(p) {
  if (typeof p !== "number" || !Number.isFinite(p) || p < 0 || p > 1) throw new RangeError("p100 must be a finite number in [0, 1]");
  return p;
}

/**
 * Band for p100 = P(AdoptionSpeed == 4). Returns { band, alert, key, ui, near: [bandIds], ariaLive, icon }.
 * near lists both band ids when p100 is within ±0.02 of a cut (inclusive, 1e-12 tolerance).
 */
export function bandFor(p100) {
  assertProbability(p100);
  const idx = p100 < CUTS[0] ? 0 : p100 < CUTS[1] ? 1 : p100 < CUTS[2] ? 2 : 3;
  const b = BANDS[idx];
  const near = [];
  CUTS.forEach((c, i) => {
    if (Math.abs(p100 - c) <= NEAR_MARGIN + 1e-12) near.push(BANDS[i].id, BANDS[i + 1].id);
  });
  return {
    band: b.id,
    alert: b.alert,
    key: b.key,
    ui: b.ui,
    near: [...new Set(near)],
    nearKeys: [...new Set(near)].map((id) => BANDS.find((x) => x.id === id).key),
    ariaLive: b.alert ? "polite" : null,
    icon: b.alert ? (b.id === "R3" ? "alert_red" : "alert_amber") : null, // colour is never the only cue
  };
}

/** Integer percent label (no float formatting drift): 0.2799 -> "28%". */
export function pctLabel(p) {
  assertProbability(p);
  return Math.round(p * 100) + "%";
}

/** Listing-card model: two lines, band chip, optional alert with the three actions. All text via i18n keys. */
export function listingCardModel(p30, p100) {
  assertProbability(p30);
  const b = bandFor(p100);
  return {
    lines: [
      { key: "v51.p30_line", vars: { pct: pctLabel(p30) } },
      { key: "v51.p100_line", vars: { pct: pctLabel(p100) } },
    ],
    chip: { key: b.key, ui: b.ui, nearKeys: b.nearKeys },
    alert: b.alert
      ? {
          titleKey: "v51.alert_title",
          bodyKey: "v51.alert_body",
          ariaLive: "polite",
          icon: b.icon,
          actions: [
            { id: "fix", key: "v51.act_fix", target: "levers_top3" },
            { id: "poster", key: "v51.act_poster", target: "studio", ribbonKey: "v51.poster_badge" },
            { id: "campaign", key: "v51.act_campaign", target: "impact_draft" },
          ],
        }
      : null,
  };
}

/** Real calendar date check: "2026-02-29" / "2026-02-30" / "2026-13-01" are rejected (no Date roll-over). */
export function isRealDate(s) {
  if (typeof s !== "string" || !/^\d{4}-\d{2}-\d{2}$/.test(s)) return false;
  const t = Date.parse(s + "T00:00:00Z");
  return !Number.isNaN(t) && new Date(t).toISOString().slice(0, 10) === s;
}

function intField(v) {
  const n = typeof v === "string" && /^\s*[0-9]+\s*$/.test(v) ? Number(v) : v;
  return Number.isSafeInteger(n) ? n : null;
}

/** Which tier rule applies. Sterilized/Vaccinated follow train.csv coding: 1 = yes, 2 = no, 3 = not sure. */
export function tierRuleFor(band, listing = {}) {
  if (!BANDS.some((b) => b.id === band)) throw new RangeError("unknown band " + band);
  if (band === "R0") return null;
  if (band === "R1") return TIER_RULES[0];
  if (band === "R3") return TIER_RULES[4];
  if (intField(listing.Sterilized) === 2) return TIER_RULES[1];
  if (intField(listing.Vaccinated) === 2) return TIER_RULES[2];
  return TIER_RULES[3];
}

/**
 * suggestTier(band, listing, opts) -> draft campaign object (or null for R0). Pure and deterministic.
 * opts: { campaignId = "cmp_draft001", today = "2026-12-26", petName, shelterName, state }.
 * Output is "draft", demo_synthetic (demo badge + watermark only), raised 0, placeholder receipt, and no
 * payment fields; validateCampaign(...) from the v5 module returns 0 errors.
 */
export function suggestTier(band, listing = {}, opts = {}) {
  const rule = tierRuleFor(band, listing);
  if (rule === null) return null;
  const id = opts.campaignId || "cmp_draft001";
  if (!/^cmp_[a-z0-9]{8}$/.test(id)) throw new RangeError("campaignId must match ^cmp_[a-z0-9]{8}$");
  const today = opts.today || "2026-12-26";
  if (!isRealDate(today)) throw new RangeError("today must be a real YYYY-MM-DD calendar date");
  if (opts.petName !== undefined && (typeof opts.petName !== "string" || !opts.petName || [...opts.petName].length > 40)) throw new RangeError("petName must be 1..40 chars");
  if (opts.shelterName !== undefined && (typeof opts.shelterName !== "string" || !opts.shelterName || [...opts.shelterName].length > 60)) throw new RangeError("shelterName must be 1..60 chars");
  const type = intField(listing.Type) === 2 ? "cat" : "dog";
  const breakdown = rule.items.map(([label_key, amount_sen]) => ({ label_key, amount_sen, basis: "illustrative_estimate" }));
  const goal = breakdown.reduce((s, x) => s + x.amount_sen, 0);
  if (!Number.isSafeInteger(goal) || goal < GOAL_SEN_MIN || goal > GOAL_SEN_MAX) throw new RangeError("goal out of range");
  const flags = [];
  if (rule.tier === "spay_neuter" && type === "dog") flags.push("dog_uses_cat_spay_key_until_dog_neuter_key");
  return {
    id,
    data_provenance: "demo_synthetic",
    shelter: { id: "demo_a", display_name: opts.shelterName || "Demo Shelter A", state: opts.state || "Selangor", verification: { level: "self_declared", evidence: [], reviewed_at: null }, official_donation_url: null },
    pet: { name: opts.petName || (type === "cat" ? "Demo Cat" : "Demo Dog"), type, photo_ref: null },
    tier: rule.tier,
    goal_sen: goal,
    raised_sen: 0,
    pledge_count: 0,
    cost_breakdown: breakdown,
    receipts: [{ id: id + "_r1", kind: "vet_invoice", status: "placeholder", redaction_required: true, amount_sen: null }],
    updates: [],
    status: "draft",
    created_at: today,
    ends_at: null,
    disclaimer_key: DISCLAIMER_KEY,
    suggestion: { source_band: band, rule: rule.band + ":" + rule.cond, basis: "illustrative_estimate", editable: true, auto_publish: false, flags },
  };
}

/** Integer sen -> "RM150" (half-up to whole ringgit, integer math only). */
export function senToRm(sen) {
  if (!Number.isSafeInteger(sen) || sen < 0) throw new RangeError("sen must be a non-negative safe integer");
  const r = sen % 100;
  return "RM" + String((sen - r) / 100 + (r >= 50 ? 1 : 0)).replace(/\B(?=(\d{3})+(?!\d))/g, ",");
}

/** Impact-tab tier card: keys + vars only; the caller's t() localises tier names and the template. */
export function tierCardModel(campaign) {
  if (campaign === null) return null;
  return {
    suggestKey: "v51.tier_suggest",
    vars: { tierKey: "campaign.tier_" + campaign.tier, goal: senToRm(campaign.goal_sen) },
    noteKey: "v51.tier_note",
    items: campaign.cost_breakdown.map((x) => ({ key: "v5.item_" + x.label_key, amount: senToRm(x.amount_sen) })),
    badgeKey: "campaign.badge_demo",
    watermark: true,
    status: campaign.status,
  };
}

/** Batch CSV extension: adds p_100d and band_100d; poster/rescuer and pet ID columns are always dropped. */
export const BATCH_DROP_COLUMNS = Object.freeze(["RescuerID", "PetID"]);
const UNSAFE_KEYS = Object.freeze(["__proto__", "constructor", "prototype"]);
export function batchRowV51(row, p100) {
  const out = {};
  for (const [k, v] of Object.entries(row || {})) if (!BATCH_DROP_COLUMNS.includes(k) && !UNSAFE_KEYS.includes(k)) out[k] = v;
  out.p_100d = Math.round(assertProbability(p100) * 10000) / 10000;
  out.band_100d = bandFor(p100).band;
  return out;
}
export function urgentOnly(rows) {
  return rows.filter((r) => r.band_100d === "R2" || r.band_100d === "R3");
}
