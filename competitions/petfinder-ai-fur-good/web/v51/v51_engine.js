/**
 * AI Fur Good v5.1 engine: four distilled heads from web/data/model_weights_v51.json scored with the
 * UNCHANGED v5 feature code (../v5/v5_engine.js). The two `AdoptionSpeed >= 3` heads are byte-identical
 * to the sealed v5 students (Track A kept the v5 Platt calibration); the two new heads estimate
 * P(AdoptionSpeed == 4), i.e. 100+ days or not adopted (Track B, Item 363). Pure ES module, 0 network.
 */
import * as ENG from "../v5/v5_engine.js";

export const BUNDLE_SCHEMA_V51 = "fur_good_v51_edge_dual_target_student";
export const SEALED_BUNDLE_V51_SHA256 = "bf84f90a4bc824d05e155852c7420daefa850ff3cb8451462ad149305fd6a06d";
export const SEALED_BUNDLE_V51_BYTES = 249087;
export const BUNDLE_V51_SIZE_LABEL = "243.2 KB";
export const HEADS_V51 = Object.freeze({
  ge3_batch: "v51_student",
  ge3_listing: "v51_student_listing_only",
  eq4_batch: "v51_s4_student",
  eq4_listing: "v51_s4_student_listing_only",
});

/**
 * Sealed Item 363 numbers (GroupKFold by RescuerID, out-of-fold, rescuer-bootstrap CI95, 1,000 resamples).
 * `>= 3` heads equal the sealed v5 students; Track A (nested calibration) failed its pre-registered gates.
 */
export const VERIFIED_METRICS_V51 = Object.freeze({
  ge3_teacher: 0.7072,
  ge3_batch: 0.7038,
  ge3_listing: 0.6954,
  eq4_batch: Object.freeze({ auc: 0.7748, ci: Object.freeze([0.7571, 0.7934]), lift20: 2.117, brier: 0.163, ece: 0.0176, slope: 1.0625 }),
  eq4_listing: Object.freeze({ auc: 0.7573, ci: Object.freeze([0.7443, 0.7696]), lift20: 2.05, brier: 0.1675, ece: 0.0182, slope: 1.0855 }),
  eq4_loso_selangor: Object.freeze({ batch: 0.774, listing: 0.7434, rows: 8714 }),
  track_a: Object.freeze({ slope_median: 1.169, slope_min: 0.84, slope_max: 1.57, ece_nested: 0.0161, ece_v5: 0.0124 }),
  js_parity_max_dz: "5.0e-13",
});

/**
 * 10-bin reliability of the shipped `== 4` shelter-aware head over all 14,993 out-of-fold predictions,
 * regenerated with the sealed Item 363 code (src/v51_cpu_model.py) and cross-checked against the sealed
 * headline AUC 0.7748 / ECE 0.0176 / slope 1.0625 (bundle SHA-256 bf84f90a4bc8 reproduced byte-exact in the same run).
 */
export const RELIABILITY_EQ4_BATCH = Object.freeze([
  Object.freeze({ bin_mid: 0.05, mean_p: 0.069, obs_rate: 0.0589, n: 2820 }),
  Object.freeze({ bin_mid: 0.15, mean_p: 0.147, obs_rate: 0.1319, n: 3797 }),
  Object.freeze({ bin_mid: 0.25, mean_p: 0.2471, obs_rate: 0.2573, n: 2829 }),
  Object.freeze({ bin_mid: 0.35, mean_p: 0.3469, obs_rate: 0.3922, n: 1920 }),
  Object.freeze({ bin_mid: 0.45, mean_p: 0.4479, obs_rate: 0.47, n: 1451 }),
  Object.freeze({ bin_mid: 0.55, mean_p: 0.5447, obs_rate: 0.562, n: 1000 }),
  Object.freeze({ bin_mid: 0.65, mean_p: 0.6453, obs_rate: 0.6381, n: 677 }),
  Object.freeze({ bin_mid: 0.75, mean_p: 0.7397, obs_rate: 0.7225, n: 400 }),
  Object.freeze({ bin_mid: 0.85, mean_p: 0.8341, obs_rate: 0.837, n: 92 }),
  Object.freeze({ bin_mid: 0.95, mean_p: 0.9128, obs_rate: 1.0, n: 7 }),
]);

export function validateBundleV51(bundle) {
  if (!bundle || bundle.schema !== BUNDLE_SCHEMA_V51) throw new Error("unexpected bundle schema");
  for (const name of Object.values(HEADS_V51)) {
    const m = bundle.models && bundle.models[name];
    if (!m || !Array.isArray(m.trees) || !Array.isArray(m.features) || m.compare !== "float32(x) <= threshold") {
      throw new Error(`invalid head ${name}`);
    }
    if (!Array.isArray(m.platt) || m.platt.length !== 2 || !(Number(m.platt[1]) > 0)) throw new Error(`invalid calibration ${name}`);
  }
  for (const name of [HEADS_V51.ge3_listing, HEADS_V51.eq4_listing]) {
    if (bundle.models[name].features.some((f) => f.startsWith("sh_"))) throw new Error("listing-only head must be shelter-free");
  }
  if (!bundle.te_tables || !bundle.text_model || !bundle.text_model.vocab) throw new Error("missing shared tables");
  return true;
}

/** A v5-shaped view (same objects, no copies) so the sealed v5 helpers score the `>= 3` heads unchanged. */
export function asV5View(bundle) {
  return {
    schema: ENG.BUNDLE_SCHEMA,
    models: { [ENG.STUDENT_BATCH]: bundle.models[HEADS_V51.ge3_batch], [ENG.STUDENT_LISTING]: bundle.models[HEADS_V51.ge3_listing] },
    te_tables: bundle.te_tables,
    text_model: bundle.text_model,
  };
}

function vectorFor(model, feats) {
  return model.features.map((name) => {
    const v = feats[name];
    if (typeof v !== "number" || !Number.isFinite(v)) throw new Error(`missing feature ${name}`);
    return v;
  });
}

function headProb(bundle, name, feats) {
  const model = bundle.models[name];
  const z = ENG.treesZ(model, vectorFor(model, feats));
  return { z, prob: ENG.sigmoid(z) };
}

/** Single Listing: shelter-free p30 (`>= 3`) and p100 (`== 4`) from one shared feature map. */
export function scoreListingV51(record, bundle) {
  const feats = ENG.featureMap(record, bundle, null);
  const a = headProb(bundle, HEADS_V51.ge3_listing, feats);
  const b = headProb(bundle, HEADS_V51.eq4_listing, feats);
  return { p30: a.prob, p100: b.prob, z30: a.z, z100: b.z };
}

/** Batch CSV: shelter-aware p30 / p100 (aggregates over the uploaded rows) plus listing-only p30. */
export function scoreBatchV51(records, bundle) {
  const sh = ENG.shelterFeatures(records, ENG.groupKeys(records));
  return records.map((r, i) => {
    const fb = ENG.featureMap(r, bundle, sh[i]);
    const fl = ENG.featureMap(r, bundle, null);
    return {
      p30: headProb(bundle, HEADS_V51.ge3_batch, fb).prob,
      p100: headProb(bundle, HEADS_V51.eq4_batch, fb).prob,
      p30Listing: headProb(bundle, HEADS_V51.ge3_listing, fl).prob,
    };
  });
}

export { ENG };
