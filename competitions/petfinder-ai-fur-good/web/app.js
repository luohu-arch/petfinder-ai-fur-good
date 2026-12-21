"use strict";

/**
 * PetFinder.my - AI Fur Good: Client-Side Classical ML Scoring,
 * Pure-Digital Micro-Sponsorship Simulator, Edge-Rule Anti-Abuse Demo,
 * and 1,000-MAU Cost Dashboard.
 *
 * Zero server inference calls; ASCII-normalized numerical parity with
 * src/model_pipeline.py across ASCII, CJK, Malay, accented, and emoji text.
 */

const TRIM_PATTERN = /^[ \t\n\r\f\v\u00A0\uFEFF]+|[ \t\n\r\f\v\u00A0\uFEFF]+$/g;
const CTA_PATTERN = /\b(adopt|foster|sponsor|help|home|rescue|care|forever|shelter|donate|family)\b/i;
const MEDICAL_PATTERN = /\b(vaccin\w*|deworm\w*|steriliz\w*|spay\w*|neuter\w*|vet\w*|healthy|microchip\w*)\b/i;
const WORD_PATTERN = /[A-Za-z0-9']+/g;
const SENTENCE_SPLIT_PATTERN = /[.!?]+/;

const IMAGE_FEATURE_SET = new Set([
  "img_brightness_dev",
  "img_sharpness_norm",
  "img_aspect_penalty",
  "has_image_metrics",
]);

function trimText(value) {
  return String(value === null || value === undefined ? "" : value).replace(TRIM_PATTERN, "");
}

function parseFloatDefault(value, fallback) {
  if (value === null || value === undefined || value === "") {
    return fallback;
  }
  const parsed = Number(value);
  return Number.isFinite(parsed) ? parsed : fallback;
}

function parseOptionalFloat(value) {
  if (value === null || value === undefined || value === "") {
    return null;
  }
  const parsed = Number(value);
  return Number.isFinite(parsed) ? parsed : null;
}

function sigmoid(z) {
  if (z >= 0.0) {
    const expNeg = Math.exp(-Math.min(z, 60.0));
    return 1.0 / (1.0 + expNeg);
  }
  const expPos = Math.exp(Math.max(z, -60.0));
  return expPos / (1.0 + expPos);
}

/**
 * Extracts the exact same leak-guarded features as src/model_pipeline.py.
 */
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
      (Math.trunc(sterilized) === 1 ? 1.0 : 0.0)) /
    3.0;

  const description = trimText(row.Description);
  // Count Unicode code points (matches Python len(description) for emoji/CJK)
  const charLen = Array.from(description).length;
  const words = description.match(WORD_PATTERN) || [];
  const wordCount = words.length;
  const sentences = description
    .split(SENTENCE_SPLIT_PATTERN)
    .map((s) => trimText(s))
    .filter((s) => s.length > 0);
  const sentenceCount = wordCount > 0 ? Math.max(1, sentences.length) : 0;
  const avgWordLen =
    wordCount > 0
      ? words.reduce((acc, w) => acc + w.length, 0) / wordCount
      : 0.0;
  const avgSentenceLen = sentenceCount > 0 ? wordCount / sentenceCount : 0.0;

  let readability = 0.0;
  if (wordCount > 0) {
    const rawReadability =
      1.0 -
      0.02 * Math.max(0.0, avgSentenceLen - 12.0) -
      0.08 * Math.max(0.0, avgWordLen - 4.5);
    readability = Math.max(0.0, Math.min(1.0, rawReadability));
  }

  // Count strictly ASCII [A-Za-z] letters to guarantee Python-vs-JS parity
  let alphaCount = 0;
  let upperCount = 0;
  for (let i = 0; i < description.length; i += 1) {
    const code = description.charCodeAt(i);
    if ((code >= 65 && code <= 90) || (code >= 97 && code <= 122)) {
      alphaCount += 1;
      if (code >= 65 && code <= 90) {
        upperCount += 1;
      }
    }
  }
  const upperRatio = alphaCount > 0 ? upperCount / alphaCount : 0.0;

  const brightness = parseOptionalFloat(row.ImageBrightness);
  const sharpness = parseOptionalFloat(row.ImageSharpness);
  const aspectRatio = parseOptionalFloat(row.ImageAspectRatio);
  const hasImgMetrics =
    brightness !== null && sharpness !== null && aspectRatio !== null;

  let imgBrightnessDev;
  let imgSharpnessNorm;
  let imgAspectPenalty;
  if (hasImgMetrics) {
    imgBrightnessDev = Math.abs(Math.max(0.0, Math.min(1.0, brightness)) - 0.55);
    imgSharpnessNorm = Math.max(0.0, Math.min(1.0, sharpness));
    imgAspectPenalty = Math.min(2.0, Math.abs(Math.max(0.2, aspectRatio) - 1.0));
  } else {
    imgBrightnessDev = photoAmt === 0 ? 0.25 : 0.15;
    imgSharpnessNorm = photoAmt === 0 ? 0.0 : 0.5;
    imgAspectPenalty = photoAmt === 0 ? 0.5 : 0.2;
  }

  return {
    is_dog: Math.trunc(petType) === 1 ? 1.0 : 0.0,
    age_months_log: Math.log1p(age),
    is_puppy_kitten: age <= 6.0 ? 1.0 : 0.0,
    is_senior: age >= 60.0 ? 1.0 : 0.0,
    is_mixed_breed:
      Math.trunc(breed2) > 0 || Math.trunc(breed1) === 307 ? 1.0 : 0.0,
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
    img_brightness_dev: imgBrightnessDev,
    img_sharpness_norm: imgSharpnessNorm,
    img_aspect_penalty: imgAspectPenalty,
    has_image_metrics: hasImgMetrics ? 1.0 : 0.0,
  };
}

/**
 * Scores one unseen pet listing using exported model_weights.json.
 * Exact numerical parity with score_single_record() in src/model_pipeline.py.
 * When artifact.image_features_trained === false, image inputs are never fed
 * into the logit (advisory checklist only).
 */
function scoreListing(record, artifact) {
  const imageTrained = artifact.image_features_trained === true;
  const effectiveRecord = Object.assign({}, record);
  if (!imageTrained) {
    delete effectiveRecord.ImageBrightness;
    delete effectiveRecord.ImageSharpness;
    delete effectiveRecord.ImageAspectRatio;
  }

  const rawForModel = extractRawFeatures(effectiveRecord);
  const rawForTips = extractRawFeatures(record);
  const proc = artifact.preprocessor;
  const featureNames = proc.feature_names;
  const means = proc.means;
  const stds = proc.stds;
  const weights = artifact.weights;

  let z = Number(artifact.bias);
  const contributions = [];

  for (let i = 0; i < featureNames.length; i += 1) {
    const name = featureNames[i];
    if (!imageTrained && IMAGE_FEATURE_SET.has(name)) {
      continue;
    }
    const standardized = Math.max(
      -8.0,
      Math.min(8.0, (rawForModel[name] - Number(means[i])) / Number(stds[i]))
    );
    const w = Number(weights[i]);
    const contrib = w * standardized;
    z += contrib;
    contributions.push({
      feature: name,
      standardized_value: Number(standardized.toFixed(6)),
      weight: Number(w.toFixed(6)),
      contribution: Number(contrib.toFixed(6)),
    });
  }

  const prob = sigmoid(z);
  const thresholds = artifact.thresholds || {};
  const highThr = thresholds.high !== undefined ? Number(thresholds.high) : 0.65;
  const medThr = thresholds.medium !== undefined ? Number(thresholds.medium) : 0.4;

  let tier = "low";
  if (prob >= highThr) {
    tier = "high";
  } else if (prob >= medThr) {
    tier = "medium";
  }

  contributions.sort((a, b) => Math.abs(b.contribution) - Math.abs(a.contribution));

  const tips = [];
  if (rawForTips.has_no_photo >= 1.0 || rawForTips.photo_count_log < Math.log1p(2)) {
    tips.push("Add at least 3 bright, sharp photos showing the pet clearly.");
  }
  if (rawForTips.desc_is_missing >= 1.0 || rawForTips.desc_word_count_log < Math.log1p(25)) {
    tips.push("Write a 40-100 word bio covering temperament and daily routine.");
  }
  if (rawForTips.desc_has_medical_detail < 1.0) {
    tips.push("State vaccination, deworming, and sterilization status explicitly.");
  }
  if (rawForTips.desc_has_cta < 1.0) {
    tips.push("Close with a clear digital sponsorship or adoption call to action.");
  }
  if (
    rawForTips.has_image_metrics >= 1.0 &&
    (rawForTips.img_brightness_dev > 0.22 || rawForTips.img_sharpness_norm < 0.45)
  ) {
    const prefix = imageTrained ? "" : "[Photo advisory] ";
    tips.push(`${prefix}Replace dark or blurry photos with a well-lit natural-light shot.`);
  }
  if (tips.length === 0) {
    tips.push("Listing fundamentals look strong; highlight a specific digital care goal.");
  }

  const isSynthetic =
    artifact.is_synthetic !== false || artifact.data_source !== "kaggle_historical_csv";

  return {
    raw_logit: Number(z.toFixed(8)),
    urgency_probability: Number(prob.toFixed(6)),
    urgency_tier: tier,
    data_source: artifact.data_source || "unknown",
    is_synthetic: isSynthetic,
    image_features_trained: imageTrained,
    feature_contributions: contributions.slice(0, 8),
    actionable_tips: tips.slice(0, 4),
  };
}

/**
 * Strict text sanitization for user-supplied labels and encouragement notes.
 */
function sanitizeText(input, maxLen = 120) {
  const raw = String(input === null || input === undefined ? "" : input);
  const stripped = raw
    .replace(/<script[\s\S]*?>[\s\S]*?<\/script>/gi, "")
    .replace(/<[^>]*>/g, "")
    .replace(/javascript:/gi, "")
    .replace(/[\u0000-\u001F\u007F]/g, " ")
    .trim();
  return stripped.slice(0, maxLen);
}

/**
 * Interactive browser demonstration of the sliding-window & anomaly rule set
 * designed to execute at the edge (e.g., Cloudflare Workers + Turnstile) in
 * production. Uses nullish coalescing (??) so explicit 0 options are honored.
 */
class AntiAbuseGuard {
  constructor(options = {}) {
    this.maxRequestsPerWindow = options.maxRequestsPerWindow ?? 4;
    this.windowMs = options.windowMs ?? 30_000;
    this.duplicateWindowMs = options.duplicateWindowMs ?? 60_000;
    this.highAmountThresholdUsd = options.highAmountThresholdUsd ?? 250;
    this.timestamps = [];
    this.recentFingerprints = new Map();
    this.blockedCount = 0;
    this.flaggedCount = 0;
  }

  reset() {
    this.timestamps = [];
    this.recentFingerprints.clear();
    this.blockedCount = 0;
    this.flaggedCount = 0;
  }

  _prune(nowMs) {
    this.timestamps = this.timestamps.filter((t) => nowMs - t < this.windowMs);
    for (const [fp, ts] of this.recentFingerprints.entries()) {
      if (nowMs - ts >= this.duplicateWindowMs) {
        this.recentFingerprints.delete(fp);
      }
    }
  }

  evaluatePledge(payload, nowMs = Date.now()) {
    this._prune(nowMs);

    const honeypot = trimText(payload.honeypot);
    if (honeypot.length > 0) {
      this.blockedCount += 1;
      return {
        status: "blocked",
        reason: "Honeypot trap triggered (automated form bot detected).",
        sanitizedNote: "",
      };
    }

    if (this.timestamps.length >= this.maxRequestsPerWindow) {
      this.blockedCount += 1;
      const windowSec = Math.max(1, Math.round(this.windowMs / 1000));
      return {
        status: "blocked",
        reason: `Sliding-window rate limit exceeded (${this.maxRequestsPerWindow} pledges per ${windowSec}s window).`,
        sanitizedNote: "",
      };
    }

    const amount = Number(payload.amountUsd);
    if (!Number.isFinite(amount) || amount < 1 || amount > 500) {
      this.blockedCount += 1;
      return {
        status: "blocked",
        reason: "Invalid pledge amount (allowed simulated range: $1-$500).",
        sanitizedNote: "",
      };
    }

    const rawNote = String(payload.note === null || payload.note === undefined ? "" : payload.note);
    const sanitizedNote = sanitizeText(rawNote, 120);
    // Narrow XSS/markup check: only flag actual HTML tags or javascript: URIs, not normal words like "script"
    const xssDetected = /<[^>]*>|javascript:/i.test(rawNote);

    const fingerprint = `${payload.careTier}|${amount.toFixed(2)}|${sanitizedNote.toLowerCase()}`;
    if (this.duplicateWindowMs > 0 && this.recentFingerprints.has(fingerprint)) {
      this.blockedCount += 1;
      return {
        status: "blocked",
        reason: "Duplicate pledge fingerprint detected within cooldown window.",
        sanitizedNote,
      };
    }

    this.timestamps.push(nowMs);
    if (this.duplicateWindowMs > 0) {
      this.recentFingerprints.set(fingerprint, nowMs);
    }

    const flags = [];
    if (xssDetected) {
      flags.push("HTML/script markup stripped from donor note");
    }
    if (amount >= this.highAmountThresholdUsd) {
      flags.push("High single-pledge amount flagged for shelter review");
    }

    if (flags.length > 0) {
      this.flaggedCount += 1;
      return {
        status: "flagged",
        reason: flags.join("; "),
        sanitizedNote,
      };
    }

    return {
      status: "allowed",
      reason: "Passed honeypot, sliding-window rate-limit, duplicate, and sanitization checks.",
      sanitizedNote,
    };
  }
}

/* ========================= Browser UI Wiring ========================= */

if (typeof document !== "undefined") {
  const state = {
    weights: null,
    photoMetrics: null,
    photoUrl: null,
    // v3 album: up to 5 locally analyzed photos ({ metrics, url, name }); album[0] is the cover.
    album: [],
    costSummary: null,
    abuseGuard: new AntiAbuseGuard(),
    simulatedGoalUsd: 60,
    simulatedRaisedUsd: 21,
    lastPledgeBreakdown: {
      donorUsd: 12,
      matchUsd: 1.8,
      donorFeeUsd: 0.65,
      matchFeeUsd: 0.35,
      infraUsd: 0.06,
    },
  };

  function byId(id) {
    return document.getElementById(id);
  }

  // v4 EN / BM toggle (web/shelter_v4.js). Without it, or for English, the
  // original English text is returned unchanged.
  function tr(key, fallback) {
    const i18n = window.FurGoodI18n;
    return i18n && typeof i18n.t === "function" ? i18n.t(key, fallback) : fallback;
  }

  /** tr() for a template with {name} placeholders (English fallback stays byte-identical). */
  function trf(key, fallback, vars) {
    return String(tr(key, fallback)).replace(/\{(\w+)\}/g, (m, k) => (vars && vars[k] !== undefined ? String(vars[k]) : m));
  }

  function readNumberField(id, fallback, minVal, maxVal) {
    const el = byId(id);
    if (!el) return fallback;
    const raw = trimText(el.value);
    if (raw === "") {
      return fallback;
    }
    const parsed = Number(raw);
    if (!Number.isFinite(parsed)) {
      return fallback;
    }
    return Math.max(minVal, Math.min(maxVal, parsed));
  }

  function updateAbuseStatusLine() {
    const statusLine = byId("abuse-status-line");
    const windowSec = Math.max(1, Math.round(state.abuseGuard.windowMs / 1000));
    statusLine.textContent = `Sliding window: ${state.abuseGuard.timestamps.length} / ${state.abuseGuard.maxRequestsPerWindow} requests in ${windowSec}s | Blocked attempts: ${state.abuseGuard.blockedCount} | Flagged anomalies: ${state.abuseGuard.flaggedCount}`;
  }

  function appendAbuseLog(status, message) {
    const log = byId("abuse-log");
    const row = document.createElement("div");
    const cls =
      status === "blocked"
        ? "log-blocked"
        : status === "flagged"
        ? "log-flagged"
        : "log-ok";
    row.className = `log-entry ${cls}`;
    const stamp = new Date().toTimeString().slice(0, 8);
    row.textContent = `[${stamp}] [${status.toUpperCase()}] ${message}`;
    log.prepend(row);
    updateAbuseStatusLine();
  }

  function isV2Artifact(artifact) {
    // v2 and v3 bundles share the ensemble format; v3 adds optional feature families.
    const major = String((artifact && artifact.schema_version) || "").charAt(0);
    return Boolean(artifact) && (major === "2" || major === "3");
  }

  function engine() {
    if (typeof window.FurGoodV3 !== "undefined") return { score: window.FurGoodV3.scoreV3, v3: true };
    return { score: window.FurGoodV2.scoreV2, v3: false };
  }

  function collectFormRecord() {
    const breedMode = byId("pet-breed").value;
    const colorCount = readNumberField("pet-colors", 2, 1, 3);
    const record = {
      Type: readNumberField("pet-type", 1, 1, 2),
      Age: readNumberField("pet-age", 12, 0, 300),
      Breed1: breedMode === "mixed" ? 307 : 103,
      Breed2: breedMode === "mixed" ? 307 : 0,
      Gender: readNumberField("pet-gender", 1, 1, 3),
      MaturitySize: readNumberField("pet-size", 2, 1, 4),
      FurLength: readNumberField("pet-fur", 2, 1, 3),
      Color1: 1,
      Color2: colorCount >= 2 ? 2 : 0,
      Color3: colorCount >= 3 ? 3 : 0,
      Vaccinated: readNumberField("pet-vaccinated", 3, 1, 3),
      Dewormed: readNumberField("pet-dewormed", 3, 1, 3),
      Sterilized: readNumberField("pet-sterilized", 3, 1, 3),
      Health: readNumberField("pet-health", 1, 1, 3),
      Quantity: readNumberField("pet-quantity", 1, 1, 20),
      Fee: readNumberField("pet-fee", 0, 0, 5000),
      VideoAmt: readNumberField("pet-video", 0, 0, 1),
      PhotoAmt: readNumberField("pet-photos", 0, 0, 30),
      Description: byId("pet-desc").value,
    };
    if (state.photoMetrics) {
      record.image_quality = Object.assign({}, state.photoMetrics);
    }
    if (state.album.length > 0) {
      record.photo_album = state.album.map((p) => Object.assign({}, p.metrics));
      // v4 bundles read the cover's (Photo #1) student logit; v2/v3 bundles ignore it.
      if (Number.isFinite(state.album[0].logit)) record.student_cnn_logit = state.album[0].logit;
    }
    return record;
  }

  function updateDescriptionCount() {
    const text = trimText(byId("pet-desc").value);
    const words = text.match(WORD_PATTERN) || [];
    byId("desc-word-count").textContent = String(words.length);
  }

  function renderPrediction() {
    if (!state.weights) {
      return;
    }
    const t0 = performance.now();
    const record = collectFormRecord();
    const v2 = isV2Artifact(state.weights) && typeof window.FurGoodV2 !== "undefined";
    const res = v2 ? engine().score(record, state.weights, true) : scoreListing(record, state.weights);
    const dt = Math.max(0.1, performance.now() - t0);

    byId("score-prob").textContent = `${(res.urgency_probability * 100).toFixed(1)}%`;
    const stageTag = state.weights.deployable_stage ? ` (${state.weights.deployable_stage})` : "";
    byId("score-meta").textContent = v2
      ? `${engine().v3 ? "v3 engine, " : ""}v${String(state.weights.schema_version).charAt(0)} ensemble${stageTag} | Source: ${state.weights.data_source} | Photo ML: ${
          res.image_features_trained ? "trained" : "heuristic coaching only"
        } | Blend: GBDT ${((1 - state.weights.blend.w_linear) * 100).toFixed(0)}% / logistic ${(
          state.weights.blend.w_linear * 100
        ).toFixed(0)}% (${
          state.weights.blend.platt_a === 0 && state.weights.blend.platt_b === 1
            ? "no Platt: inner CV kept the raw blend"
            : "Platt-calibrated"
        }) | Client-side JS`
      : `Source: ${res.data_source} | Image ML: ${
          res.image_features_trained ? "active" : "advisory-only"
        } | Logit: ${res.raw_logit.toFixed(3)} | Client-side JS`;
    byId("inference-timing").textContent = `Scored in ${dt.toFixed(1)} ms locally ($0.00 server cost)`;

    const badge = byId("score-tier");
    badge.className = `tier-badge tier-${res.urgency_tier}`;
    badge.textContent = `${res.urgency_tier} urgency`;

    const contribList = byId("contrib-list");
    contribList.innerHTML = "";
    const maxAbs = Math.max(
      0.1,
      ...res.feature_contributions.map((c) => Math.abs(c.contribution))
    );
    for (const item of res.feature_contributions) {
      const li = document.createElement("li");
      li.className = "contrib-item";

      const nameEl = document.createElement("span");
      nameEl.className = "contrib-name";
      nameEl.textContent = item.feature;

      const track = document.createElement("div");
      track.className = "bar-track";
      const fill = document.createElement("div");
      fill.className = item.contribution >= 0 ? "bar-fill-risk" : "bar-fill-good";
      fill.style.width = `${Math.min(100, (Math.abs(item.contribution) / maxAbs) * 100)}%`;
      track.appendChild(fill);

      const valEl = document.createElement("span");
      valEl.className = "num";
      valEl.textContent = `${item.contribution >= 0 ? "+" : ""}${item.contribution.toFixed(2)}`;

      li.appendChild(nameEl);
      li.appendChild(track);
      li.appendChild(valEl);
      contribList.appendChild(li);
    }

    const tipsList = byId("tips-list");
    tipsList.innerHTML = "";
    if (v2) {
      const labels = state.weights.counterfactual_labels || {};
      const cf = res.counterfactual_tips || [];
      if (cf.length === 0) {
        const li = document.createElement("li");
        li.textContent = tr("ui.no_cf", "No single listing edit lowers the estimated risk further; fundamentals look strong.");
        tipsList.appendChild(li);
      }
      for (const tip of cf) {
        const li = document.createElement("li");
        const strong = document.createElement("strong");
        strong.textContent = `${(tip.delta * 100).toFixed(1)} ${tr("ui.pts_risk", "pts risk (est.)")}: `;
        li.appendChild(strong);
        li.appendChild(document.createTextNode(tr("cf." + tip.key, labels[tip.key] || tip.key)));
        tipsList.appendChild(li);
      }
    } else {
      for (const tip of res.actionable_tips) {
        const li = document.createElement("li");
        li.textContent = tip;
        tipsList.appendChild(li);
      }
    }

    renderRewriteCoach(v2 ? res.rewrite_suggestions || [] : []);
    renderAlbum(v2 ? studentCoverRecommendation(record, res.cover_recommendation || null) : null);
    updateCareCard();
  }

  // v4: with a gate-passed student bundle each candidate cover must be scored with its
  // OWN Micro-CNN logit (the engine's recommender only sees photo-quality metrics), so
  // re-rank with FurGoodV4.rankCovers (same ordering rule) and keep the engine's shape.
  function studentCoverRecommendation(record, reco) {
    const v4 = window.FurGoodV4;
    if (!reco || !v4 || !v4.studentStatus(state.weights).active || reco.candidates.length !== state.album.length) return reco;
    const ranked = v4.rankCovers(record, state.album, state.weights);
    const prob = {};
    for (const c of ranked.ranked) prob[c.index] = c.probability;
    const candidates = reco.candidates.map((c, k) => ({ index: k, quality: c.quality, probability: prob[k] }));
    const best = ranked.best.index;
    return {
      scoring_active: ranked.scoring_active,
      current_index: 0,
      best_index: best,
      quality_lift: candidates[best].quality - candidates[0].quality,
      probability_delta: ranked.scoring_active ? candidates[best].probability - candidates[0].probability : null,
      candidates,
    };
  }

  const LANG_NAMES = { en: "English", ms: "Malay", zh: "Chinese" };

  function renderRewriteCoach(suggestions) {
    const list = byId("rewrite-list");
    if (!list) return;
    list.innerHTML = "";
    const labels = (state.weights && state.weights.counterfactual_labels) || {};
    const fallbackLabels = (window.FurGoodV3 && window.FurGoodV3.REWRITE_LABELS) || {};
    if (suggestions.length === 0) {
      const li = document.createElement("li");
      li.textContent = tr("ui.no_rewrite", "No rewrite in the listing's language lowers the estimate further.");
      list.appendChild(li);
      return;
    }
    for (const sug of suggestions) {
      const li = document.createElement("li");
      const strong = document.createElement("strong");
      const langName = LANG_NAMES[sug.lang] ? tr("ui.lang_" + sug.lang, LANG_NAMES[sug.lang]) : sug.lang;
      strong.textContent = `${(sug.delta * 100).toFixed(1)} ${tr("ui.pts_risk", "pts risk (est.)")} [${langName}]: `;
      li.appendChild(strong);
      li.appendChild(document.createTextNode(tr("cf." + sug.key, labels[sug.key] || fallbackLabels[sug.key] || sug.key)));
      const quote = document.createElement("div");
      quote.className = "rewrite-text";
      quote.textContent = sug.text; // textContent only: never parsed as HTML
      li.appendChild(quote);
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "btn btn-secondary btn-small";
      btn.textContent = tr("ui.append_desc", "Append to description (edit to keep it true)");
      btn.addEventListener("click", () => {
        const desc = byId("pet-desc");
        const cur = trimText(desc.value);
        desc.value = (cur ? cur + " " : "") + sug.text;
        updateDescriptionCount();
        renderPrediction();
      });
      li.appendChild(btn);
      list.appendChild(li);
    }
  }

  function renderAlbum(reco) {
    const list = byId("album-list");
    const recoEl = byId("cover-reco");
    if (!list || !recoEl) return;
    list.innerHTML = "";
    if (!reco || state.album.length === 0) {
      recoEl.textContent = tr("album.empty", "Upload 1-5 photos to rank them as the cover (Photo #1).");
      return;
    }
    const pct = (p) => `${(p * 100).toFixed(1)}%`;
    reco.candidates.forEach((cand, k) => {
      const li = document.createElement("li");
      li.className = "album-item";
      const img = document.createElement("img");
      img.className = "album-thumb";
      img.src = state.album[k].url;
      img.alt = `Photo #${k + 1} (local only)`;
      li.appendChild(img);
      const txt = document.createElement("span");
      txt.className = "small-note";
      txt.textContent =
        `#${k + 1}${k === 0 ? tr("album.cover_tag", " (cover)") : ""} | ${trf("album.quality", "quality {q}/100", { q: (cand.quality * 100).toFixed(0) })}` +
        (cand.probability !== null ? ` | ${trf("album.estimate", "estimate as cover {p}", { p: pct(cand.probability) })}` : "") +
        (k === reco.best_index ? ` | ${tr("album.recommended", "recommended cover")}` : "");
      li.appendChild(txt);
      if (k !== 0) {
        const btn = document.createElement("button");
        btn.type = "button";
        btn.className = "btn btn-secondary btn-small";
        btn.textContent = tr("album.make_cover", "Make cover");
        btn.addEventListener("click", () => promoteCover(k));
        li.appendChild(btn);
      }
      list.appendChild(li);
    });
    const best = reco.best_index;
    const qLift = (reco.quality_lift * 100).toFixed(1);
    if (best === 0) {
      recoEl.textContent = reco.scoring_active
        ? tr("album.first_best_model", "Photo #1 is already the best cover for this model.")
        : tr("album.first_best_quality", "Photo #1 already has the best heuristic quality.");
    } else if (reco.scoring_active) {
      recoEl.textContent = trf(
        "album.promote_scored",
        "Promote photo #{k} to Photo #1: estimated slow-adoption risk {d} pts (model re-score), heuristic quality +{q} pts.",
        { k: best + 1, d: (reco.probability_delta * 100).toFixed(1), q: qLift }
      );
    } else {
      recoEl.textContent =
        trf("album.promote_quality", "Promote photo #{k} to Photo #1: heuristic quality +{q} pts. ", { k: best + 1, q: qLift }) +
        (state.weights && state.weights.image_features_trained === true
          ? tr("album.set_count", "Set Photo Count >= 1 to see the model estimate for each cover.")
          : tr("album.untrained", "The loaded model was trained without photos, so the estimate does not change."));
    }
  }

  function promoteCover(k) {
    if (k <= 0 || k >= state.album.length) return;
    const v2Ready = state.weights && isV2Artifact(state.weights);
    const probBefore = v2Ready ? engine().score(collectFormRecord(), state.weights, false).urgency_probability : null;
    const moved = state.album.splice(k, 1)[0];
    state.album.unshift(moved);
    state.photoMetrics = state.album[0].metrics;
    state.photoUrl = state.album[0].url;
    const probAfter = v2Ready ? engine().score(collectFormRecord(), state.weights, false).urgency_probability : null;
    byId("local-photo-status").textContent = `Photo #${k + 1} is now the cover (Photo #1; local only, nothing uploaded). ${photoScoreMessage(
      probBefore,
      probAfter,
      state.album[0]
    )}`;
    renderPhotoMeters(state.photoMetrics);
    const preview = byId("photo-preview");
    preview.src = state.album[0].url;
    renderPrediction();
    notifyPhotoScored(); // the Section 9 action card preview follows the new cover live
  }

  /**
   * Status sentence for the current cover: how the estimate moved, and the cover's
   * int8 Micro-CNN logit when a gate-passed v4 bundle used it. Shared by the
   * upload and "Make cover" paths so #local-photo-status always matches #score-prob.
   */
  function photoScoreMessage(probBefore, probAfter, cover) {
    const trained = state.weights && state.weights.image_features_trained === true;
    const pct = (p) => `${(p * 100).toFixed(1)}%`;
    if (!trained) return "Heuristic coaching only; adoption-risk estimate unchanged.";
    const photoCount = readNumberField("pet-photos", 0, 0, 30);
    // Photo Count 0: the model ignores photo metrics (as in training, where
    // every Photo Count 0 listing had no photo), so the estimate stays put.
    if (photoCount === 0) {
      return "Photo quality meters updated; set Photo Count >= 1 to score this photo with the photo-trained model.";
    }
    const trainedMsg =
      probBefore !== null && probAfter !== null
        ? `Photo-quality features feed the photo-trained model: estimate ${pct(probBefore)} -> ${pct(probAfter)}.`
        : "Photo-quality features feed the photo-trained model.";
    const studentMsg =
      cover && Number.isFinite(cover.logit)
        ? ` int8 Micro-CNN cover logit ${cover.logit.toFixed(3)} (v4 student, gate passed).`
        : "";
    return trainedMsg + studentMsg;
  }

  /** v4.1: tell add-ons (judge_v41.js action card) that the scored cover photo changed. */
  function notifyPhotoScored() {
    for (const fn of window.FurGoodApp.onPhotoScored) {
      try {
        fn(state.photoMetrics);
      } catch (_err) {
        /* an add-on must never break the core app */
      }
    }
  }

  function updateCareCard() {
    const label = sanitizeText(byId("pet-label").value, 60) || "Shelter Pet";
    const tierSelect = byId("care-tier");
    const tierLabel = tierSelect.options[tierSelect.selectedIndex].text;
    byId("card-title").textContent = `${label} -- ${tierLabel}`;

    const pct = Math.min(
      100,
      Math.round((state.simulatedRaisedUsd / Math.max(1, state.simulatedGoalUsd)) * 100)
    );
    byId("card-progress-bar").style.width = `${pct}%`;
    byId("card-progress-text").textContent = `$${state.simulatedRaisedUsd.toFixed(
      2
    )} / $${state.simulatedGoalUsd.toFixed(2)} simulated digital care goal (${pct}%)`;

    const b = state.lastPledgeBreakdown;
    const gross = b.donorUsd + b.matchUsd;
    const totalFees = b.donorFeeUsd + b.matchFeeUsd;
    const net = Math.max(0, gross - totalFees - b.infraUsd);
    const rows = [
      ["Donor Digital Pledge [SIMULATED]", b.donorUsd, gross > 0 ? (b.donorUsd / gross) * 100 : 0],
      ["Community Sponsor Match [SIMULATED]", b.matchUsd, gross > 0 ? (b.matchUsd / gross) * 100 : 0],
      ["Gateway Fees (Donor + Match Rails)", -totalFees, gross > 0 ? (-totalFees / gross) * 100 : 0],
      ["Amortized Static Infra ($1.50 / 1k MAU)", -b.infraUsd, gross > 0 ? (-b.infraUsd / gross) * 100 : 0],
      ["Net Direct to Shelter Care Fund", net, gross > 0 ? (net / gross) * 100 : 0],
    ];

    const tbody = byId("allocation-tbody");
    tbody.innerHTML = "";
    for (const [name, amt, share] of rows) {
      const tr = document.createElement("tr");
      const tdName = document.createElement("td");
      tdName.textContent = name;
      const tdAmt = document.createElement("td");
      tdAmt.className = "num";
      tdAmt.textContent = `${amt < 0 ? "-" : ""}$${Math.abs(amt).toFixed(2)}`;
      const tdShare = document.createElement("td");
      tdShare.className = "num";
      tdShare.textContent = `${share.toFixed(1)}%`;
      tr.appendChild(tdName);
      tr.appendChild(tdAmt);
      tr.appendChild(tdShare);
      tbody.appendChild(tr);
    }
  }

  function renderCostDashboard() {
    const cost = state.costSummary;
    if (!cost) {
      return;
    }
    byId("cost-notice").textContent = cost.simulated_economics_notice;

    const target =
      cost.architectures.find((a) => a.key === "static_cached_classical") ||
      cost.architectures[0];
    const summary = cost.target_vs_llm_summary;
    const kpis = [
      ["Static + Edge / 1k MAU", `$${target.infra_cost_per_1k_mau_usd.toFixed(2)} / mo`],
      [
        "vs Low-Cost / Premium LLM",
        `${
          summary.monthly_savings_vs_low_cost_llm_pct !== undefined
            ? summary.monthly_savings_vs_low_cost_llm_pct.toFixed(1) + "% / "
            : ""
        }${summary.monthly_savings_pct.toFixed(1)}%`,
      ],
      [
        "Donor-Only Net Margin",
        `${target.net_margin_donor_only_pct !== null ? target.net_margin_donor_only_pct.toFixed(2) + "%" : "N/A"}`,
      ],
      [
        "Break-Even (No Match)",
        `${target.break_even_donors_no_match !== null ? target.break_even_donors_no_match : "N/A"} donor/mo`,
      ],
    ];

    const kpiGrid = byId("cost-kpis");
    kpiGrid.innerHTML = "";
    for (const [label, val] of kpis) {
      const card = document.createElement("div");
      card.className = "kpi-card";
      const l = document.createElement("div");
      l.className = "kpi-label";
      l.textContent = label;
      const v = document.createElement("div");
      v.className = "kpi-value";
      v.textContent = val;
      card.appendChild(l);
      card.appendChild(v);
      kpiGrid.appendChild(card);
    }

    const tbody = byId("cost-arch-tbody");
    tbody.innerHTML = "";
    for (const row of cost.architectures) {
      const tr = document.createElement("tr");
      const cells = [
        [row.name, ""],
        [`$${row.monthly_hosting_usd.toFixed(2)}`, "num"],
        [`$${row.monthly_edge_guard_webhook_usd.toFixed(2)}`, "num"],
        [`$${row.monthly_inference_usd.toFixed(2)}`, "num"],
        [`$${row.monthly_infra_total_usd.toFixed(2)}`, "num"],
        [
          row.net_margin_donor_only_pct !== null
            ? `${row.net_margin_donor_only_pct.toFixed(2)}%`
            : "N/A",
          "num",
        ],
        [
          row.net_margin_with_match_pct !== null
            ? `${row.net_margin_with_match_pct.toFixed(2)}%`
            : "N/A",
          "num",
        ],
        [
          row.break_even_donors_no_match !== null
            ? String(row.break_even_donors_no_match)
            : "Unreachable",
          "num",
        ],
      ];
      for (const [text, cls] of cells) {
        const td = document.createElement("td");
        if (cls) td.className = cls;
        td.textContent = text;
        tr.appendChild(td);
      }
      tbody.appendChild(tr);
    }

    const scaleBody = byId("cost-scale-tbody");
    scaleBody.innerHTML = "";
    for (const tier of cost.scaling_sensitivity) {
      const tr = document.createElement("tr");
      const a = tier.architectures;
      const cells = [
        tier.mau.toLocaleString(),
        `$${a.static_cached_classical.monthly_infra_total_usd.toFixed(2)}`,
        `$${a.serverless_classical_api.monthly_infra_total_usd.toFixed(2)}`,
        a.low_cost_llm_api
          ? `$${a.low_cost_llm_api.monthly_infra_total_usd.toFixed(2)}`
          : "N/A",
        `$${a.live_llm_api_chain.monthly_infra_total_usd.toFixed(2)}`,
      ];
      for (const text of cells) {
        const td = document.createElement("td");
        td.className = "num";
        td.textContent = text;
        tr.appendChild(td);
      }
      scaleBody.appendChild(tr);
    }
  }

  function applyPreset(presetName) {
    const presets = {
      urgent: {
        label: "Shelter Dog #104",
        type: "1",
        age: "72",
        breed: "mixed",
        gender: "1",
        size: "3",
        vaccinated: "2",
        dewormed: "2",
        sterilized: "2",
        health: "2",
        fee: "100",
        qty: "1",
        photos: "0",
        video: "0",
        desc: "URGENT FREE DOG",
      },
      strong: {
        label: "Rescued Kitten #209",
        type: "2",
        age: "4",
        breed: "pure",
        gender: "2",
        size: "1",
        vaccinated: "1",
        dewormed: "1",
        sterilized: "1",
        health: "1",
        fee: "0",
        qty: "1",
        photos: "5",
        video: "1",
        desc: "Gentle rescued kitten who is fully vaccinated, dewormed, sterilized, and healthy. Loves calm indoor play and family company. Please adopt or sponsor shelter care today.",
      },
      senior: {
        label: "Senior Companion #088",
        type: "1",
        age: "96",
        breed: "mixed",
        gender: "2",
        size: "3",
        vaccinated: "1",
        dewormed: "1",
        sterilized: "1",
        health: "2",
        fee: "50",
        qty: "1",
        photos: "2",
        video: "0",
        desc: "Sweet senior companion staying at our rescue shelter. Calm on walks and needs joint supplements. Help sponsor monthly care or offer a quiet forever home.",
      },
    };
    const p = presets[presetName];
    if (!p) return;
    byId("pet-label").value = p.label;
    byId("pet-type").value = p.type;
    byId("pet-age").value = p.age;
    byId("pet-breed").value = p.breed;
    byId("pet-gender").value = p.gender;
    byId("pet-size").value = p.size;
    byId("pet-vaccinated").value = p.vaccinated;
    byId("pet-dewormed").value = p.dewormed;
    byId("pet-sterilized").value = p.sterilized;
    byId("pet-health").value = p.health;
    byId("pet-fee").value = p.fee;
    byId("pet-quantity").value = p.qty;
    byId("pet-photos").value = p.photos;
    byId("pet-video").value = p.video;
    byId("pet-fur").value = p.fur || "2";
    byId("pet-colors").value = p.colors || "2";
    byId("pet-desc").value = p.desc;
    updateDescriptionCount();
    renderPrediction();
  }

  const MAX_ALBUM_PHOTOS = 5;

  const METER_LABELS = [
    ["img_res_adequacy", "Resolution"],
    ["img_aspect_balance", "Aspect balance"],
    ["img_exposure", "Exposure"],
    ["img_dynamic_range", "Contrast range"],
    ["img_sharpness", "Sharpness"],
    ["img_center_vibrancy", "Centre vibrancy"],
  ];

  /** Same rule as FurGoodV2.heuristicRetakeTips, with each tip looked up by its metric key (EN / BM). */
  function localizedRetakeTips(metrics, cfg) {
    const conf = cfg && cfg.thresholds ? cfg : null;
    if (!conf) return window.FurGoodV2.heuristicRetakeTips(metrics, cfg);
    const out = [];
    for (const key of Object.keys(conf.thresholds)) {
      const val = metrics[key] === undefined ? 1.0 : Number(metrics[key]);
      if (val < Number(conf.thresholds[key])) out.push(tr("photo." + key, conf.tips[key]));
    }
    return out;
  }

  function renderPhotoMeters(metrics) {
    const list = byId("photo-meters");
    list.innerHTML = "";
    for (const [key, label] of METER_LABELS) {
      const val = Math.max(0, Math.min(1, Number(metrics[key])));
      const li = document.createElement("li");
      li.className = "contrib-item";
      const nameEl = document.createElement("span");
      nameEl.className = "contrib-name";
      nameEl.textContent = tr("meter." + key, label);
      const track = document.createElement("div");
      track.className = "bar-track";
      const fill = document.createElement("div");
      fill.className = val >= 0.5 ? "bar-fill-good" : "bar-fill-risk";
      fill.style.width = `${(val * 100).toFixed(0)}%`;
      track.appendChild(fill);
      const valEl = document.createElement("span");
      valEl.className = "num";
      valEl.textContent = val.toFixed(2);
      li.appendChild(nameEl);
      li.appendChild(track);
      li.appendChild(valEl);
      list.appendChild(li);
    }
    const tipsEl = byId("photo-tips");
    tipsEl.innerHTML = "";
    const cfg = state.weights && state.weights.image_quality_tips;
    const tips = localizedRetakeTips(metrics, cfg);
    if (tips.length === 0) tips.push(tr("photo.pass", "Photo passes all heuristic quality checks."));
    for (const tip of tips) {
      const li = document.createElement("li");
      li.textContent = `${tr("photo.prefix", "[Heuristic check]")} ${tip}`;
      tipsEl.appendChild(li);
    }
  }

  function loadPhotoMetrics(file) {
    return new Promise((resolve) => {
      const url = URL.createObjectURL(file);
      const img = new Image();
      img.onload = () => {
        // A throw here (0x0 image, tainted/failed canvas readback) must still
        // settle the Promise and release the blob: URL.
        try {
          const t0 = performance.now();
          const buf = window.FurGoodV2.imageElementToRgb(img, 64);
          const metrics = window.FurGoodV2.computeImageQuality(buf.rgb, buf.width, buf.height, buf.origWidth, buf.origHeight);
          // v4: int8 Micro-CNN cover logit, only when the loaded bundle passed the T4 gate (fail-closed: null).
          const logit = window.FurGoodV4 && state.weights ? window.FurGoodV4.studentLogit(img, state.weights) : null;
          resolve({ metrics, url, name: String(file.name || "photo"), ms: performance.now() - t0, w: buf.origWidth, h: buf.origHeight, logit });
        } catch (_err) {
          URL.revokeObjectURL(url);
          resolve(null);
        }
      };
      img.onerror = () => {
        URL.revokeObjectURL(url);
        resolve(null);
      };
      img.src = url;
    });
  }

  async function analyzeLocalPhotos(fileList) {
    const statusEl = byId("local-photo-status");
    const selected = Array.from(fileList || []);
    const files = selected.slice(0, MAX_ALBUM_PHOTOS);
    if (files.length === 0 || typeof window.FurGoodV2 === "undefined") return;
    const loaded = [];
    for (const f of files) {
      const res = await loadPhotoMetrics(f);
      if (res) loaded.push(res);
    }
    const capped = selected.length - files.length;
    const skipped = files.length - loaded.length;
    const notes = [];
    if (capped > 0) notes.push(`${capped} extra file${capped === 1 ? "" : "s"} ignored (max ${MAX_ALBUM_PHOTOS} photos)`);
    if (skipped > 0) notes.push(`${skipped} file${skipped === 1 ? "" : "s"} skipped (could not decode)`);
    const batchNote = notes.length ? ` ${notes.join("; ")}.` : "";
    if (loaded.length === 0) {
      statusEl.textContent = `Could not decode this image locally; try a JPEG or PNG.${batchNote}`;
      return;
    }
    const v2Ready = state.weights && isV2Artifact(state.weights);
    const probBefore = v2Ready ? engine().score(collectFormRecord(), state.weights, false).urgency_probability : null;
    for (const p of state.album) URL.revokeObjectURL(p.url);
    state.album = loaded;
    state.photoMetrics = loaded[0].metrics;
    state.photoUrl = loaded[0].url;
    const probAfter = v2Ready ? engine().score(collectFormRecord(), state.weights, false).urgency_probability : null;
    const preview = byId("photo-preview");
    preview.src = state.photoUrl;
    preview.classList.remove("hidden");
    // Uploading never edits listing fields (Photo Count included). In
    // heuristic-only mode the estimate stays exactly unchanged; with a
    // photo-trained model the cover photo's quality metrics (and, for a v3
    // album-trained model, the album aggregates) replace the training-median
    // imputation (or the no-photo default) and re-score.
    const trained = state.weights && state.weights.image_features_trained === true;
    const photoCount = readNumberField("pet-photos", 0, 0, 30);
    const nudge =
      photoCount === 0 && !trained ? " Want Photo Count to include this photo? Update the Photo Count field yourself." : "";
    const ms = loaded.reduce((acc, p) => acc + p.ms, 0);
    const what = loaded.length === 1 ? `${loaded[0].w}x${loaded[0].h}` : `${loaded.length} photos; #1 is the cover`;
    statusEl.textContent = `Analyzed locally in ${ms.toFixed(1)} ms (${what}, nothing uploaded). ${photoScoreMessage(
      probBefore,
      probAfter,
      loaded[0]
    )}${nudge}${batchNote}`;
    renderPhotoMeters(state.photoMetrics);
    renderPrediction();
    notifyPhotoScored(); // async photo scoring finished
  }

  function fmt4(v) {
    return typeof v === "number" ? v.toFixed(4) : "--";
  }

  // Known stage orders for v2 (`interactions` .. `full_image`) and v3
  // (`v2_full` .. `v3_distilled`) bundles; any other stage key is appended in
  // the bundle's own order so a future schema never silently drops rows.
  const ABLATION_STAGE_ORDER = [
    "v1_baseline",
    "interactions",
    "text",
    "full",
    "full_image",
    "v2_full",
    "v3_text",
    "v3_cover",
    "v3_multiphoto",
    "v3_vision_teacher",
    "v3_distilled",
  ];

  function ablationStageKeys(abl) {
    const isStage = (k) => abl[k] !== null && typeof abl[k] === "object" && !Array.isArray(abl[k]);
    const known = ABLATION_STAGE_ORDER.filter((k) => Object.prototype.hasOwnProperty.call(abl, k) && isStage(k));
    const extra = Object.keys(abl).filter((k) => !ABLATION_STAGE_ORDER.includes(k) && isStage(k));
    return known.concat(extra);
  }

  const NOT_RUN_TEXT = {
    not_run_train_images_absent: "not run: no historical photos available locally",
    not_run_vision_distill_disabled:
      "not run: vision distillation disabled (no local frozen-backbone weights or GPU for this run)",
  };

  function notRunText(status) {
    if (!status) return NOT_RUN_TEXT.not_run_train_images_absent;
    return NOT_RUN_TEXT[status] || `not run: ${String(status)}`;
  }

  // Subgroup comparison stage: the deployable stage when its subgroups were
  // exported, else the (single) non-baseline v3 key, else v2 full_image/full.
  function subgroupCompareKey(sg, deployableStage) {
    if (deployableStage && sg[deployableStage]) return deployableStage;
    if (sg.full_image) return "full_image";
    if (sg.full) return "full";
    const others = Object.keys(sg).filter((k) => k !== "v1_baseline");
    return others.length ? others[others.length - 1] : null;
  }

  function renderModelCard() {
    const meta = state.weights && state.weights.metadata;
    const abl = meta && meta.ablation;
    const tbody = byId("ablation-tbody");
    const sgBody = byId("subgroup-tbody");
    if (!tbody || !sgBody) return;
    tbody.innerHTML = "";
    sgBody.innerHTML = "";
    if (!abl) {
      byId("model-card-note").textContent = "Ablation metrics are attached to v2/v3 artifacts only.";
      return;
    }
    for (const key of ablationStageKeys(abl)) {
      const st = abl[key];
      const tr = document.createElement("tr");
      const cells = [String(st.label || key).replace(/`/g, "")];
      if (st.plain || st.group) {
        for (const sch of ["plain", "group"]) {
          const m = st[sch];
          if (m) cells.push(fmt4(m.roc_auc), fmt4(m.macro_f1), fmt4(m.brier_score), fmt4(m.calibration_ece));
          else cells.push(`${sch === "plain" ? "PlainCV" : "GroupCV"} not run`, "--", "--", "--");
        }
      } else {
        cells.push(notRunText(st.status), "", "", "", "", "", "", "");
      }
      cells.forEach((text, i) => {
        const td = document.createElement("td");
        if (i > 0) td.className = "num";
        td.textContent = text;
        tr.appendChild(td);
      });
      tbody.appendChild(tr);
    }
    const sg = meta.subgroups || {};
    const v1g = (sg.v1_baseline && sg.v1_baseline.group) || {};
    const cmpKey = subgroupCompareKey(sg, state.weights.deployable_stage);
    const v2g = (cmpKey && sg[cmpKey] && sg[cmpKey].group) || {};
    for (const key of ["speed_3", "speed_4", "no_photo", "dog", "cat"]) {
      const a = v1g[key];
      const b = v2g[key];
      if (!a || !b) continue;
      const tr = document.createElement("tr");
      [key, String(b.count), fmt4(a.error_rate), fmt4(b.error_rate), fmt4(b.positive_rate), fmt4(b.mean_pred_prob)].forEach(
        (text, i) => {
          const td = document.createElement("td");
          if (i > 0) td.className = "num";
          td.textContent = text;
          tr.appendChild(td);
        }
      );
      sgBody.appendChild(tr);
    }
    const deployed = state.weights.deployable_stage;
    const isOtherStage = Boolean(cmpKey && deployed && cmpKey !== deployed);
    const errTh = byId("subgroup-cmp-err-th");
    const predTh = byId("subgroup-cmp-pred-th");
    if (errTh) errTh.textContent = isOtherStage ? `${cmpKey} Error` : "Deployed Error";
    if (predTh) predTh.textContent = isOtherStage ? `${cmpKey} Mean Pred` : "Deployed Mean Pred";
    const sgNote = byId("subgroup-note");
    if (sgNote) {
      if (!cmpKey) {
        sgNote.textContent = "No GroupCV subgroup comparison attached to this bundle.";
      } else if (isOtherStage) {
        sgNote.textContent =
          `Comparing v1_baseline vs ${cmpKey} — last v3 ablation stage (not deployed); deployed stage is ${deployed}, ` +
          `whose per-subgroup GroupCV breakdown was not separately exported in this bundle.`;
      } else {
        sgNote.textContent = `Comparing v1_baseline vs ${cmpKey} (deployed stage).`;
      }
    }
    const ov = meta.group_overlap || {};
    byId("model-card-note").textContent =
      `5-fold OOF on ${meta.n_samples} historical listings. GroupCV keeps ${ov.n_distinct_rescuers} rescuers disjoint ` +
      `(max shared rescuers between train and validation folds: ${ov.max_shared_rescuers_between_train_and_val}). ` +
      `Every scaler, TF-IDF vocabulary, text model, tree ensemble and calibrator is fit inside each training fold.`;
  }

  function processSimulatedPledge(customOverride) {
    const tierEl = byId("care-tier");
    const opt = tierEl.options[tierEl.selectedIndex];
    const rawMatch = Number(byId("sponsor-match").value);
    const validMatch = Number.isFinite(rawMatch) && rawMatch >= 0 && rawMatch <= 2 ? rawMatch : 0;

    const payload = Object.assign(
      {
        careTier: tierEl.value,
        amountUsd: readNumberField("pledge-amount", 12, 0, 10000),
        matchRatio: validMatch,
        note: byId("donor-note").value,
        honeypot: byId("hp-website").value,
      },
      customOverride || {}
    );
    const matchRatio =
      Number.isFinite(Number(payload.matchRatio)) && Number(payload.matchRatio) >= 0
        ? Math.min(2, Number(payload.matchRatio))
        : 0;

    const verdict = state.abuseGuard.evaluatePledge(payload);
    appendAbuseLog(verdict.status, verdict.reason);

    if (verdict.status === "blocked") {
      return;
    }

    const donorUsd = Number(payload.amountUsd);
    const matchUsd = donorUsd * matchRatio;
    const donorFeeUsd = donorUsd * 0.029 + 0.3;
    const matchFeeUsd = matchUsd > 0 ? matchUsd * 0.029 + 0.3 : 0;
    const infraUsd = 0.06;

    state.simulatedGoalUsd = Number(opt.dataset.goal || 60);
    state.simulatedRaisedUsd += donorUsd + matchUsd;
    state.lastPledgeBreakdown = { donorUsd, matchUsd, donorFeeUsd, matchFeeUsd, infraUsd };
    updateCareCard();
  }

  function loadFallbackBundle() {
    // Injected only after fetch() fails (e.g. file://), so normal visits do not
    // download the weights twice. script-src 'self' permits this local file.
    return new Promise((resolve) => {
      if (window.__FUR_GOOD_FALLBACK__) {
        resolve(true);
        return;
      }
      const script = document.createElement("script");
      script.src = "data/fallback_bundle.js";
      script.onload = () => resolve(Boolean(window.__FUR_GOOD_FALLBACK__));
      script.onerror = () => resolve(false);
      document.body.appendChild(script);
    });
  }

  async function loadBundles() {
    let usedFallback = false;
    try {
      const [wRes, cRes] = await Promise.all([
        fetch("data/model_weights.json"),
        fetch("data/cost_summary.json"),
      ]);
      if (!wRes.ok || !cRes.ok) {
        throw new Error("HTTP fetch failed");
      }
      state.weights = await wRes.json();
      state.costSummary = await cRes.json();
    } catch (_err) {
      if (await loadFallbackBundle()) {
        state.weights = window.__FUR_GOOD_FALLBACK__.model_weights;
        state.costSummary = window.__FUR_GOOD_FALLBACK__.cost_summary;
        usedFallback = true;
      } else {
        byId("score-meta").textContent =
          "Could not load JSON data. Serve web/ via: python3 -m http.server 8080";
        return;
      }
    }

    if (usedFallback) {
      byId("file-fallback-banner").classList.remove("hidden");
    }

    // Fail-closed synthetic banner: hide ONLY when strictly verified real historical CSV weights
    const isVerifiedReal =
      Boolean(state.weights) &&
      state.weights.is_synthetic === false &&
      state.weights.data_source === "kaggle_historical_csv";

    const banner = byId("synthetic-banner");
    const scorePill = byId("score-synthetic-pill");
    if (isVerifiedReal) {
      banner.classList.add("hidden");
      scorePill.classList.add("hidden");
    } else {
      banner.classList.remove("hidden");
      scorePill.classList.remove("hidden");
      if (state.weights && state.weights.banner_message) {
        byId("synthetic-banner-text").textContent = state.weights.banner_message;
      }
    }

    // At most one photo notice: heuristic-only (trained without historical
    // photos) or photo-trained (estimate responds to the uploaded photo).
    const imgAdvisory = byId("img-advisory-note");
    const imgTrained = byId("img-trained-note");
    const photoTrained = Boolean(state.weights && state.weights.image_features_trained === true);
    imgAdvisory.classList.toggle("hidden", !(state.weights && state.weights.image_features_trained === false));
    imgTrained.classList.toggle("hidden", !photoTrained);

    updateAbuseStatusLine();
    renderCostDashboard();
    renderModelCard();
    updateDescriptionCount();
    renderPrediction();
    for (const fn of window.FurGoodApp.onReady) {
      try {
        fn(state.weights);
      } catch (_err) {
        /* an add-on must never break the core app */
      }
    }
  }

  // Read-only bridge for web/shelter_v4.js (Best Cover Picker, CSV triage, EN / BM).
  window.FurGoodApp = {
    getWeights: () => state.weights,
    collectFormRecord: () => collectFormRecord(),
    isV2Artifact: (a) => isV2Artifact(a),
    rerender: () => {
      if (state.photoMetrics) renderPhotoMeters(state.photoMetrics);
      renderPrediction();
    },
    onReady: [],
    onPhotoScored: [],
  };

  document.addEventListener("DOMContentLoaded", () => {
    byId("listing-form").addEventListener("submit", (e) => {
      e.preventDefault();
      renderPrediction();
    });
    byId("listing-form").addEventListener("input", () => {
      updateDescriptionCount();
      renderPrediction();
    });

    byId("preset-urgent").addEventListener("click", () => applyPreset("urgent"));
    byId("preset-strong").addEventListener("click", () => applyPreset("strong"));
    byId("preset-senior").addEventListener("click", () => applyPreset("senior"));
    byId("local-photo-input").addEventListener("change", (e) => {
      analyzeLocalPhotos(e.target.files);
    });

    byId("care-tier").addEventListener("change", (e) => {
      const opt = e.target.options[e.target.selectedIndex];
      byId("pledge-amount").value = opt.dataset.amount || "12";
      state.simulatedGoalUsd = Number(opt.dataset.goal || 60);
      updateCareCard();
    });

    byId("pledge-form").addEventListener("submit", (e) => {
      e.preventDefault();
      processSimulatedPledge();
    });

    byId("copy-share-btn").addEventListener("click", () => {
      const title = byId("card-title").textContent;
      const progress = byId("card-progress-text").textContent;
      const shareText = `[SIMULATED DEMO] ${title} | ${progress} | Pure-digital shelter care goal (no physical merch/shipping).`;
      if (navigator.clipboard && navigator.clipboard.writeText) {
        navigator.clipboard.writeText(shareText).catch(() => {});
      }
      byId("share-status").textContent = "Copied shareable care card summary.";
    });

    byId("test-honeypot").addEventListener("click", () => {
      processSimulatedPledge({ honeypot: "http://spam-bot.invalid", amountUsd: 15, note: "bot" });
    });
    byId("test-burst").addEventListener("click", () => {
      for (let i = 1; i <= 5; i += 1) {
        processSimulatedPledge({ amountUsd: 10 + i, note: `burst test #${i}`, honeypot: "" });
      }
    });
    byId("test-duplicate").addEventListener("click", () => {
      processSimulatedPledge({ amountUsd: 18, note: "duplicate check", honeypot: "" });
      processSimulatedPledge({ amountUsd: 18, note: "duplicate check", honeypot: "" });
    });
    byId("test-xss").addEventListener("click", () => {
      processSimulatedPledge({
        amountUsd: 20,
        note: "<script>alert('xss')</script>Keep safe!",
        honeypot: "",
      });
    });
    byId("reset-abuse").addEventListener("click", () => {
      state.abuseGuard.reset();
      appendAbuseLog("allowed", "Sliding-window rate log and duplicate cache reset for demo.");
    });

    loadBundles();
  });
}

if (typeof module !== "undefined" && module.exports) {
  module.exports = {
    extractRawFeatures,
    scoreListing,
    AntiAbuseGuard,
    sanitizeText,
    sigmoid,
    trimText,
  };
}
