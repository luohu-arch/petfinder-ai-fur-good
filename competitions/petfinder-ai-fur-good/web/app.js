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

  function collectFormRecord() {
    const breedMode = byId("pet-breed").value;
    const includeImg = byId("img-check-enabled").value === "1";
    const record = {
      Type: readNumberField("pet-type", 1, 1, 2),
      Age: readNumberField("pet-age", 12, 0, 300),
      Breed1: breedMode === "mixed" ? 307 : 103,
      Breed2: breedMode === "mixed" ? 307 : 0,
      Gender: readNumberField("pet-gender", 1, 1, 3),
      MaturitySize: readNumberField("pet-size", 2, 1, 4),
      FurLength: 2,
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
    if (includeImg) {
      record.ImageBrightness = readNumberField("img-brightness", 0.55, 0.1, 0.95);
      record.ImageSharpness = readNumberField("img-sharpness", 0.5, 0.05, 1.0);
      record.ImageAspectRatio = readNumberField("img-aspect", 1.0, 0.5, 2.0);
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
    const res = scoreListing(record, state.weights);
    const dt = Math.max(0.1, performance.now() - t0);

    byId("score-prob").textContent = `${(res.urgency_probability * 100).toFixed(1)}%`;
    byId("score-meta").textContent = `Source: ${res.data_source} | Image ML: ${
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
    for (const tip of res.actionable_tips) {
      const li = document.createElement("li");
      li.textContent = tip;
      tipsList.appendChild(li);
    }

    updateCareCard();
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
        brightness: "0.22",
        sharpness: "0.25",
        aspect: "1.50",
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
        brightness: "0.56",
        sharpness: "0.88",
        aspect: "1.00",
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
        brightness: "0.35",
        sharpness: "0.52",
        aspect: "1.30",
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
    byId("img-brightness").value = p.brightness;
    byId("img-sharpness").value = p.sharpness;
    byId("img-aspect").value = p.aspect;
    byId("img-brightness-val").textContent = p.brightness;
    byId("img-sharpness-val").textContent = p.sharpness;
    byId("img-aspect-val").textContent = p.aspect;
    byId("pet-desc").value = p.desc;
    updateDescriptionCount();
    renderPrediction();
  }

  function analyzeLocalPhoto(file) {
    const statusEl = byId("local-photo-status");
    if (!file) return;
    const reader = new FileReader();
    reader.onload = (ev) => {
      const img = new Image();
      img.onload = () => {
        const canvas = document.createElement("canvas");
        const maxDim = 160;
        const scale = Math.min(1, maxDim / Math.max(img.width, img.height));
        canvas.width = Math.max(8, Math.round(img.width * scale));
        canvas.height = Math.max(8, Math.round(img.height * scale));
        const ctx = canvas.getContext("2d");
        ctx.drawImage(img, 0, 0, canvas.width, canvas.height);
        const data = ctx.getImageData(0, 0, canvas.width, canvas.height).data;
        const nPixels = canvas.width * canvas.height;
        const lum = new Float32Array(nPixels);
        let lumSum = 0;
        for (let i = 0; i < nPixels; i += 1) {
          const y = (0.299 * data[i * 4] + 0.587 * data[i * 4 + 1] + 0.114 * data[i * 4 + 2]) / 255;
          lum[i] = y;
          lumSum += y;
        }
        const brightness = Math.max(0.1, Math.min(0.95, lumSum / nPixels));
        let gradSum = 0;
        let gradCount = 0;
        for (let r = 1; r < canvas.height - 1; r += 1) {
          for (let c = 1; c < canvas.width - 1; c += 1) {
            const idx = r * canvas.width + c;
            const gx = Math.abs(lum[idx + 1] - lum[idx - 1]);
            const gy = Math.abs(lum[idx + canvas.width] - lum[idx - canvas.width]);
            gradSum += gx + gy;
            gradCount += 1;
          }
        }
        const sharpness = Math.max(0.05, Math.min(1.0, (gradSum / Math.max(1, gradCount)) * 4.5));
        const aspect = Math.max(0.5, Math.min(2.0, img.width / Math.max(1, img.height)));

        byId("img-check-enabled").value = "1";
        byId("img-brightness").value = brightness.toFixed(2);
        byId("img-sharpness").value = sharpness.toFixed(2);
        byId("img-aspect").value = aspect.toFixed(2);
        byId("img-brightness-val").textContent = brightness.toFixed(2);
        byId("img-sharpness-val").textContent = sharpness.toFixed(2);
        byId("img-aspect-val").textContent = aspect.toFixed(2);
        if (readNumberField("pet-photos", 0, 0, 30) === 0) {
          byId("pet-photos").value = "1";
        }
        const modeNote =
          state.weights && state.weights.image_features_trained === false
            ? " (advisory checklist only)"
            : "";
        statusEl.textContent = `Analyzed locally on canvas (${img.width}x${img.height})${modeNote}: brightness=${brightness.toFixed(
          2
        )}, sharpness=${sharpness.toFixed(2)}, aspect=${aspect.toFixed(2)}.`;
        renderPrediction();
      };
      img.src = ev.target.result;
    };
    reader.readAsDataURL(file);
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
      if (window.__FUR_GOOD_FALLBACK__) {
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

    // Show advisory-only notice when model was trained without image columns
    const imgAdvisory = byId("img-advisory-note");
    if (state.weights && state.weights.image_features_trained === false) {
      imgAdvisory.classList.remove("hidden");
    } else {
      imgAdvisory.classList.add("hidden");
    }

    updateAbuseStatusLine();
    renderCostDashboard();
    updateDescriptionCount();
    renderPrediction();
  }

  document.addEventListener("DOMContentLoaded", () => {
    byId("listing-form").addEventListener("submit", (e) => {
      e.preventDefault();
      renderPrediction();
    });
    byId("listing-form").addEventListener("input", () => {
      byId("img-brightness-val").textContent = Number(byId("img-brightness").value).toFixed(2);
      byId("img-sharpness-val").textContent = Number(byId("img-sharpness").value).toFixed(2);
      byId("img-aspect-val").textContent = Number(byId("img-aspect").value).toFixed(2);
      updateDescriptionCount();
      renderPrediction();
    });

    byId("preset-urgent").addEventListener("click", () => applyPreset("urgent"));
    byId("preset-strong").addEventListener("click", () => applyPreset("strong"));
    byId("preset-senior").addEventListener("click", () => applyPreset("senior"));
    byId("local-photo-input").addEventListener("change", (e) => {
      analyzeLocalPhoto(e.target.files && e.target.files[0]);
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
