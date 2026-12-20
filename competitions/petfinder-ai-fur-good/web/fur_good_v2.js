"use strict";

/**
 * AI Fur Good v2 client-side engine (browser + Node).
 *
 * Line-for-line mirror of src/v2_features.py and src/image_quality.py:
 *   - multilingual tokenizer (ASCII/Latin words + char 4-grams, CJK uni/bigrams, emoji)
 *   - EN/MS/ZH care-completeness cues and tabular domain interactions
 *   - TF-IDF text logit -> standardized logistic + compact GBDT -> calibrated blend
 *   - counterfactual listing tips (real model deltas)
 *   - Canvas photo-quality extractor (identical math to the Pillow pipeline)
 * Everything runs locally: zero server calls, zero uploads.
 */
(function (root) {
  const v1 =
    typeof module !== "undefined" && module.exports
      ? require("./app.js")
      : { extractRawFeatures: root.extractRawFeatures, trimText: root.trimText, sigmoid: root.sigmoid };

  const MIN_WORD_LEN = 2;
  const MAX_WORD_LEN = 30;
  const CHAR_NGRAM = 4;
  const WORD_COUNT_PATTERN = /[A-Za-z0-9']+/g;

  function isWordCp(cp) {
    return (cp >= 97 && cp <= 122) || (cp >= 48 && cp <= 57) || (cp >= 0xc0 && cp <= 0x24f && cp !== 0xd7 && cp !== 0xf7);
  }
  function isCjkCp(cp) {
    return (cp >= 0x3400 && cp <= 0x4dbf) || (cp >= 0x4e00 && cp <= 0x9fff) || (cp >= 0xf900 && cp <= 0xfaff);
  }
  function isEmojiCp(cp) {
    return (cp >= 0x1f000 && cp <= 0x1faff) || (cp >= 0x2600 && cp <= 0x27bf);
  }

  const STRICT_NUMBER = /^[+-]?[0-9]+(\.[0-9]+)?([eE][+-]?[0-9]+)?$/;
  const NUMERIC_FIELDS = [
    "Type", "Age", "Breed1", "Breed2", "Gender", "Color1", "Color2", "Color3",
    "MaturitySize", "FurLength", "Vaccinated", "Dewormed", "Sterilized", "Health",
    "Quantity", "Fee", "VideoAmt", "PhotoAmt",
  ];

  /** Mirrors v2_features.strict_number: finite number or null (no whitespace/hex/booleans). */
  function strictNumber(value) {
    if (typeof value === "number") return Number.isFinite(value) ? value : null;
    if (typeof value === "string" && STRICT_NUMBER.test(value)) {
      const v = Number(value);
      return Number.isFinite(v) ? v : null;
    }
    return null;
  }

  /** Mirrors v2_features.sanitize_record. */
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

  function parseFloatDefault(value, fallback) {
    if (value === null || value === undefined || value === "") return fallback;
    const parsed = Number(value);
    return Number.isFinite(parsed) ? parsed : fallback;
  }

  function normalizeText(value) {
    const text = v1.trimText(value);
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
    function flushWord() {
      if (word.length === 0) return;
      const w = word.join("");
      const wLen = word.length;
      word = [];
      if (wLen >= MIN_WORD_LEN && wLen <= MAX_WORD_LEN) {
        tokens.push(w);
        const padded = "_" + w + "_";
        for (let i = 0; i + CHAR_NGRAM <= padded.length; i += 1) {
          tokens.push("#" + padded.slice(i, i + CHAR_NGRAM));
        }
      }
    }
    function flushCjk() {
      if (cjk.length === 0) return;
      for (const c of cjk) tokens.push(c);
      for (let i = 0; i + 1 < cjk.length; i += 1) tokens.push(cjk[i] + cjk[i + 1]);
      cjk = [];
    }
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
    "cue_vaccinated",
    "cue_dewormed",
    "cue_sterilized",
    "cue_house_trained",
    "cue_personality",
    "cue_contact",
    "cue_medical",
  ];

  function careCueFeatures(norm) {
    const feats = {};
    for (const [name, terms] of CARE_CUES) {
      let hit = 0.0;
      for (const term of terms) {
        if (norm.includes(term)) {
          hit = 1.0;
          break;
        }
      }
      feats[name] = hit;
    }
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
    let malay = 0.0;
    for (const hint of MALAY_HINTS) {
      if (padded.includes(hint)) {
        malay = 1.0;
        break;
      }
    }
    feats.text_cjk_log = Math.log1p(nCjk);
    feats.text_emoji_count = Math.min(nEmoji, 10);
    feats.text_has_malay = malay;
    return feats;
  }

  const AGE_BUCKET_EDGES = [3.0, 6.0, 12.0, 36.0, 72.0];
  function ageBucket(age) {
    for (let i = 0; i < AGE_BUCKET_EDGES.length; i += 1) {
      if (age <= AGE_BUCKET_EDGES[i]) return i;
    }
    return AGE_BUCKET_EDGES.length;
  }
  function feeTier(fee) {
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
    for (const col of ["Color1", "Color2", "Color3"]) {
      if (parseFloatDefault(row[col], 0.0) > 0.0) colors += 1.0;
    }
    const isDog = Math.trunc(petType) === 1 ? 1.0 : 0.0;
    const b1 = Math.trunc(breed1);
    const b2 = Math.trunc(breed2);
    const isPure = b1 > 0 && b1 !== 307 && (b2 === 0 || b2 === b1) ? 1.0 : 0.0;
    const unsure =
      ((Math.trunc(vacc) === 3 ? 1.0 : 0.0) + (Math.trunc(dew) === 3 ? 1.0 : 0.0) + (Math.trunc(ster) === 3 ? 1.0 : 0.0)) / 3.0;
    const noFrac =
      ((Math.trunc(vacc) === 2 ? 1.0 : 0.0) + (Math.trunc(dew) === 2 ? 1.0 : 0.0) + (Math.trunc(ster) === 2 ? 1.0 : 0.0)) / 3.0;
    const bucket = ageBucket(age);
    const photoSat = 1.0 - Math.exp(-photo / 4.0);
    const wordLog = base.desc_word_count_log;
    const words = (v1.trimText(row.Description).match(WORD_COUNT_PATTERN) || []).length;
    const feats = {
      age_months_capped: Math.min(age, 255.0),
      age_bucket: bucket,
      is_pure_breed: isPure,
      fee_tier: feeTier(fee),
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
      desc_len_x_photo: wordLog * photoSat,
    };
    const species = ["dog", "cat"];
    for (let s = 0; s < 2; s += 1) {
      const flag = s === 0 ? isDog : 1.0 - isDog;
      for (let b = 0; b < 6; b += 1) {
        feats[`sa_${species[s]}_${b}`] = flag * (bucket === b ? 1.0 : 0.0);
      }
    }
    return feats;
  }

  const IMAGE_METRIC_KEYS = [
    "img_res_adequacy",
    "img_aspect_balance",
    "img_luminance",
    "img_exposure",
    "img_contrast",
    "img_dynamic_range",
    "img_sharpness",
    "img_edge_density",
    "img_center_vibrancy",
  ];

  /** Mirrors v2_features.image_feature_values (incl. training-median imputation). */
  function imageFeatureValues(record, imageMedians) {
    const metrics =
      record && record.image_quality !== null && typeof record.image_quality === "object" && !Array.isArray(record.image_quality)
        ? record.image_quality
        : null;
    const values = {};
    let present = metrics !== null;
    if (present) {
      for (const k of IMAGE_METRIC_KEYS) {
        const v = strictNumber(metrics[k]);
        if (v === null) {
          present = false;
          break;
        }
        values[k] = v;
      }
    }
    const feats = {};
    // Photo Count 0 (or missing): no photo features, even with an upload, as
    // in training (every PhotoAmt == 0 listing had no photo). Mirrors Python.
    const photo = record ? strictNumber(record.PhotoAmt) : null;
    if (photo === null || photo <= 0.0) {
      feats.img_present = 0.0;
      for (const k of IMAGE_METRIC_KEYS) feats[k] = 0.0;
      return feats;
    }
    if (present) {
      feats.img_present = 1.0;
      for (const k of IMAGE_METRIC_KEYS) feats[k] = values[k];
      return feats;
    }
    if (imageMedians) {
      feats.img_present = 1.0;
      for (const k of IMAGE_METRIC_KEYS) feats[k] = Number(imageMedians[k]);
      return feats;
    }
    feats.img_present = 0.0;
    for (const k of IMAGE_METRIC_KEYS) feats[k] = 0.0;
    return feats;
  }

  function denseFeatures(rawRecord, textLogit, includeImage, imageMedians) {
    const record = sanitizeRecord(rawRecord);
    const base = v1.extractRawFeatures(record);
    const feats = Object.assign({}, base);
    Object.assign(feats, tabularV2Extras(record, base));
    Object.assign(feats, careCueFeatures(normalizeText(record.Description)));
    feats.text_logit = textLogit;
    if (includeImage) Object.assign(feats, imageFeatureValues(record, imageMedians));
    return feats;
  }

  const vocabCache = new WeakMap();
  function vocabMap(textArt) {
    let m = vocabCache.get(textArt);
    if (!m) {
      m = new Map(Object.entries(textArt.vocab));
      vocabCache.set(textArt, m);
    }
    return m;
  }

  function textLogitFromArtifact(norm, textArt) {
    const counts = countTokens(tokenize(norm));
    const vocab = vocabMap(textArt);
    let sq = 0.0;
    let dot = 0.0;
    for (const [term, tf] of counts) {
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

  function treePredict(tree, x) {
    let node = 0;
    for (;;) {
      const item = tree[node];
      if (typeof item === "number") return item;
      node = Math.fround(x[item[0]]) <= item[1] ? item[2] : item[3];
    }
  }

  function scoreComponents(rawRecord, artifact) {
    const imageTrained = artifact.image_features_trained === true;
    const record = sanitizeRecord(rawRecord);
    const norm = normalizeText(record.Description);
    const tLogit = textLogitFromArtifact(norm, artifact.text_model);
    const feats = denseFeatures(record, tLogit, imageTrained, artifact.image_medians || null);
    const names = artifact.feature_names;
    const x = names.map((n) => feats[n]);
    const lin = artifact.linear;
    let zLr = Number(lin.intercept);
    const contribs = [];
    for (let i = 0; i < x.length; i += 1) {
      const std = Math.max(-8.0, Math.min(8.0, (x[i] - lin.means[i]) / lin.stds[i]));
      const c = lin.coef[i] * std;
      contribs.push(c);
      zLr += c;
    }
    let zGb = Number(artifact.gbdt.base);
    for (const tree of artifact.gbdt.trees) zGb += treePredict(tree, x);
    const w = Number(artifact.blend.w_linear);
    const zBlend = w * zLr + (1.0 - w) * zGb;
    const zCal = Number(artifact.blend.platt_a) + Number(artifact.blend.platt_b) * zBlend;
    return {
      x,
      names,
      text_logit: tLogit,
      z_linear: zLr,
      z_gbdt: zGb,
      z_blend: zBlend,
      z_calibrated: zCal,
      probability: v1.sigmoid(zCal),
      linear_contributions: contribs,
    };
  }

  function tier(prob, artifact) {
    const thr = artifact.thresholds || {};
    if (prob >= (thr.high !== undefined ? Number(thr.high) : 0.65)) return "high";
    if (prob >= (thr.medium !== undefined ? Number(thr.medium) : 0.4)) return "medium";
    return "low";
  }

  function appendText(desc, extra) {
    return desc ? desc + " " + extra : extra;
  }

  const CARE_STATUS_FIELDS = [
    ["Vaccinated", "cue_vaccinated", "vaccinated"],
    ["Dewormed", "cue_dewormed", "dewormed"],
    ["Sterilized", "cue_sterilized", "sterilized"],
  ];

  /** Mirrors v2_features.care_status_sentence: only fields marked Yes (=1). */
  function careStatusSentence(rawRecord, artifact) {
    const rec = sanitizeRecord(rawRecord);
    const cfg = ((artifact.counterfactual_templates || {}).care_clauses) || {};
    const cues = careCueFeatures(normalizeText(rec.Description));
    const clauses = [];
    for (const [field, cue, key] of CARE_STATUS_FIELDS) {
      const v = rec[field];
      if (v !== undefined && Math.trunc(v) === 1 && cues[cue] < 1.0) {
        clauses.push(String(cfg[key] !== undefined ? cfg[key] : key));
      }
    }
    if (clauses.length === 0) return "";
    if (rec.Health !== undefined && Math.trunc(rec.Health) === 1 && cfg.healthy !== undefined) {
      // Health == 1 is not a vet check: drop any "vet-checked and " wording (mirrors Python).
      clauses.push(String(cfg.healthy).split("vet-checked and ").join(""));
    }
    return String(cfg.prefix !== undefined ? cfg.prefix : "Status: ") + clauses.join(", ") + ".";
  }

  function counterfactualEdits(rawRecord, artifact) {
    const templates = artifact.counterfactual_templates || {};
    const edits = [];
    const rec = sanitizeRecord(rawRecord);
    const desc = v1.trimText(rec.Description);
    const base = v1.extractRawFeatures(rec);
    const care = careStatusSentence(rec, artifact);
    if (care) {
      edits.push(["care_status", Object.assign({}, rec, { Description: appendText(desc, care) })]);
    }
    if (base.desc_word_count_log < Math.log1p(60.0)) {
      edits.push([
        "rich_description",
        Object.assign({}, rec, { Description: appendText(desc, String(templates.rich_description || "")) }),
      ]);
    }
    if (rec.PhotoAmt === undefined || Math.max(0.0, rec.PhotoAmt) < 5.0) {
      edits.push(["more_photos", Object.assign({}, rec, { PhotoAmt: 5 })]);
    }
    if (rec.VideoAmt === undefined || Math.max(0.0, rec.VideoAmt) <= 0.0) {
      edits.push(["add_video", Object.assign({}, rec, { VideoAmt: 1 })]);
    }
    if (rec.Fee !== undefined && rec.Fee > 0.0) {
      edits.push(["waive_fee", Object.assign({}, rec, { Fee: 0 })]);
    }
    return edits;
  }

  function counterfactualTips(record, artifact, baseProb) {
    const p0 = baseProb === undefined ? scoreComponents(record, artifact).probability : baseProb;
    const out = [];
    for (const [key, edited] of counterfactualEdits(record, artifact)) {
      const p = scoreComponents(edited, artifact).probability;
      const delta = p - p0;
      if (delta < -0.001) out.push({ key, delta, new_probability: p });
    }
    out.sort((a, b) => (a.delta !== b.delta ? a.delta - b.delta : a.key < b.key ? -1 : a.key > b.key ? 1 : 0));
    return out;
  }

  function scoreV2(record, artifact, withTips) {
    const comp = scoreComponents(record, artifact);
    const prob = comp.probability;
    const contribs = comp.names
      .map((n, i) => ({ feature: n, contribution: comp.linear_contributions[i] }))
      .sort((a, b) => {
        const d = Math.abs(b.contribution) - Math.abs(a.contribution);
        if (d !== 0) return d;
        return a.feature < b.feature ? -1 : a.feature > b.feature ? 1 : 0;
      });
    const result = {
      urgency_probability: prob,
      urgency_tier: tier(prob, artifact),
      text_logit: comp.text_logit,
      z_linear: comp.z_linear,
      z_gbdt: comp.z_gbdt,
      z_calibrated: comp.z_calibrated,
      is_synthetic: artifact.is_synthetic !== false || artifact.data_source !== "kaggle_historical_csv",
      image_features_trained: artifact.image_features_trained === true,
      feature_contributions: contribs.slice(0, 8),
    };
    if (withTips !== false) result.counterfactual_tips = counterfactualTips(record, artifact, prob);
    return result;
  }

  /* ----------------------- Photo-quality extractor ----------------------- */

  const DOWNSAMPLE_MAX_DIM = 64;
  const SHARPNESS_HALF = 0.15;
  const EDGE_HALF = 0.5;

  /** Mirrors image_quality.target_size. */
  function targetSize(width, height, maxDim) {
    const limit = maxDim || DOWNSAMPLE_MAX_DIM;
    const w = Math.trunc(width);
    const h = Math.trunc(height);
    const longest = Math.max(w, h);
    if (longest <= limit) return [w, h];
    const tw = Math.max(1, Math.min(w, Math.floor((w * limit) / longest + 0.5)));
    const th = Math.max(1, Math.min(h, Math.floor((h * limit) / longest + 0.5)));
    return [tw, th];
  }

  /** Mirrors image_quality.area_downsample_rgb (integer box average, round half up). */
  function areaDownsampleRgb(rgb, width, height, maxDim, stride) {
    const step = stride || 3;
    const w = Math.trunc(width);
    const h = Math.trunc(height);
    const [tw, th] = targetSize(w, h, maxDim);
    if (rgb.length < w * h * step) throw new Error("RGB buffer smaller than width*height*channels");
    const out = new Uint8Array(tw * th * 3);
    let o = 0;
    for (let oy = 0; oy < th; oy += 1) {
      const y0 = Math.floor((oy * h) / th);
      const y1 = Math.floor(((oy + 1) * h) / th);
      for (let ox = 0; ox < tw; ox += 1) {
        const x0 = Math.floor((ox * w) / tw);
        const x1 = Math.floor(((ox + 1) * w) / tw);
        let r = 0;
        let g = 0;
        let b = 0;
        for (let yy = y0; yy < y1; yy += 1) {
          for (let xx = x0; xx < x1; xx += 1) {
            const j = (yy * w + xx) * step;
            r += rgb[j];
            g += rgb[j + 1];
            b += rgb[j + 2];
          }
        }
        const cnt = (y1 - y0) * (x1 - x0);
        out[o] = Math.floor((2 * r + cnt) / (2 * cnt));
        out[o + 1] = Math.floor((2 * g + cnt) / (2 * cnt));
        out[o + 2] = Math.floor((2 * b + cnt) / (2 * cnt));
        o += 3;
      }
    }
    return { rgb: out, width: tw, height: th };
  }

  function clip01(v) {
    return v < 0.0 ? 0.0 : v > 1.0 ? 1.0 : v;
  }

  function computeImageQuality(rgb, width, height, origWidth, origHeight) {
    const w = Math.trunc(width);
    const h = Math.trunc(height);
    const n = w * h;
    if (w <= 0 || h <= 0 || rgb.length < n * 3) throw new Error("RGB buffer smaller than width*height*3");
    const ow = Math.max(1, Math.trunc(origWidth));
    const oh = Math.max(1, Math.trunc(origHeight));
    const lum = new Float64Array(n);
    let lumSum = 0.0;
    for (let i = 0; i < n; i += 1) {
      const j = i * 3;
      const y = (0.299 * rgb[j] + 0.587 * rgb[j + 1] + 0.114 * rgb[j + 2]) / 255.0;
      lum[i] = y;
      lumSum += y;
    }
    const meanLum = lumSum / n;
    let v = 0.0;
    for (let i = 0; i < n; i += 1) {
      const d = lum[i] - meanLum;
      v += d * d;
    }
    const stdLum = Math.sqrt(v / n);
    const sorted = Float64Array.from(lum).sort();
    const p05 = sorted[Math.floor(0.05 * (n - 1))];
    const p95 = sorted[Math.floor(0.95 * (n - 1))];

    let lapSum = 0.0;
    let sobSum = 0.0;
    let interior = 0;
    for (let r = 1; r < h - 1; r += 1) {
      for (let c = 1; c < w - 1; c += 1) {
        const k = r * w + c;
        const lap = 4.0 * lum[k] - lum[k - 1] - lum[k + 1] - lum[k - w] - lum[k + w];
        lapSum += Math.abs(lap);
        const gx = lum[k - w + 1] + 2.0 * lum[k + 1] + lum[k + w + 1] - lum[k - w - 1] - 2.0 * lum[k - 1] - lum[k + w - 1];
        const gy = lum[k + w - 1] + 2.0 * lum[k + w] + lum[k + w + 1] - lum[k - w - 1] - 2.0 * lum[k - w] - lum[k - w + 1];
        sobSum += Math.sqrt(gx * gx + gy * gy);
        interior += 1;
      }
    }
    const lapMean = interior > 0 ? lapSum / interior : 0.0;
    const sobMean = interior > 0 ? sobSum / interior : 0.0;

    const r0 = Math.floor(h / 4);
    const r1 = Math.max(r0 + 1, Math.floor((3 * h) / 4));
    const c0 = Math.floor(w / 4);
    const c1 = Math.max(c0 + 1, Math.floor((3 * w) / 4));
    let rgSum = 0.0;
    let ybSum = 0.0;
    let rgSq = 0.0;
    let ybSq = 0.0;
    let m = 0;
    for (let r = r0; r < Math.min(r1, h); r += 1) {
      for (let c = c0; c < Math.min(c1, w); c += 1) {
        const j = (r * w + c) * 3;
        const rr = rgb[j];
        const gg = rgb[j + 1];
        const bb = rgb[j + 2];
        const rg = rr - gg;
        const yb = 0.5 * (rr + gg) - bb;
        rgSum += rg;
        ybSum += yb;
        rgSq += rg * rg;
        ybSq += yb * yb;
        m += 1;
      }
    }
    const mRg = rgSum / m;
    const mYb = ybSum / m;
    const sdRg = Math.sqrt(Math.max(0.0, rgSq / m - mRg * mRg));
    const sdYb = Math.sqrt(Math.max(0.0, ybSq / m - mYb * mYb));
    const colourfulness = Math.sqrt(sdRg * sdRg + sdYb * sdYb) + 0.3 * Math.sqrt(mRg * mRg + mYb * mYb);

    return {
      img_res_adequacy: clip01((Math.min(ow, oh) - 120.0) / 480.0),
      img_aspect_balance: 1.0 - clip01(Math.abs(Math.log(ow / oh)) / Math.log(3.0)),
      img_luminance: meanLum,
      img_exposure: 1.0 - clip01(Math.abs(meanLum - 0.5) / 0.5),
      img_contrast: clip01(2.0 * stdLum),
      img_dynamic_range: p95 - p05,
      img_sharpness: lapMean / (lapMean + SHARPNESS_HALF),
      img_edge_density: sobMean / (sobMean + EDGE_HALF),
      img_center_vibrancy: clip01(colourfulness / 150.0),
    };
  }

  const DEFAULT_QUALITY_TIPS = {
    thresholds: {
      img_res_adequacy: 0.5,
      img_aspect_balance: 0.6,
      img_exposure: 0.55,
      img_dynamic_range: 0.35,
      img_sharpness: 0.25,
      img_center_vibrancy: 0.12,
    },
    tips: {
      img_res_adequacy: "Use a higher-resolution photo (shorter side of at least 600 px).",
      img_aspect_balance: "Crop closer to a square or 4:3 frame so the pet fills the shot.",
      img_exposure: "Retake in soft daylight; the photo is too dark or washed out.",
      img_dynamic_range: "Increase contrast: avoid flat, hazy light and busy backlighting.",
      img_sharpness: "Hold the camera steady or tap to focus on the eyes; the shot looks blurry.",
      img_center_vibrancy: "Place the pet in the centre against a plain, colourful background.",
    },
  };

  function heuristicRetakeTips(metrics, config) {
    const cfg = config && config.thresholds ? config : DEFAULT_QUALITY_TIPS;
    const out = [];
    for (const key of Object.keys(cfg.thresholds)) {
      const val = metrics[key] === undefined ? 1.0 : Number(metrics[key]);
      if (val < Number(cfg.thresholds[key])) out.push(cfg.tips[key]);
    }
    return out;
  }

  /**
   * Browser-only: draws the decoded <img> (EXIF orientation applied by the
   * browser) at FULL resolution, then applies the same deterministic area
   * downsample as the Python pipeline. Nothing leaves the page.
   */
  function imageElementToRgb(img, maxDim) {
    const ow = img.naturalWidth || img.width;
    const oh = img.naturalHeight || img.height;
    const canvas = document.createElement("canvas");
    canvas.width = ow;
    canvas.height = oh;
    const ctx = canvas.getContext("2d", { willReadFrequently: true });
    ctx.drawImage(img, 0, 0, ow, oh);
    const rgba = ctx.getImageData(0, 0, ow, oh).data;
    const small = areaDownsampleRgb(rgba, ow, oh, maxDim || DOWNSAMPLE_MAX_DIM, 4);
    return { rgb: small.rgb, width: small.width, height: small.height, origWidth: ow, origHeight: oh };
  }

  const api = {
    normalizeText,
    tokenize,
    strictNumber,
    sanitizeRecord,
    careStatusSentence,
    targetSize,
    areaDownsampleRgb,
    careCueFeatures,
    tabularV2Extras,
    imageFeatureValues,
    denseFeatures,
    textLogitFromArtifact,
    treePredict,
    scoreComponents,
    scoreV2,
    counterfactualTips,
    computeImageQuality,
    heuristicRetakeTips,
    imageElementToRgb,
    IMAGE_METRIC_KEYS,
    // v3 (web/fur_good_v3.js) reuses these helpers unchanged.
    counterfactualEdits,
    appendText,
    isCjkCp,
    isWordCp,
    tier,
    MALAY_HINTS,
    CARE_STATUS_FIELDS,
  };
  if (typeof module !== "undefined" && module.exports) {
    module.exports = api;
  } else {
    root.FurGoodV2 = api;
  }
})(typeof globalThis !== "undefined" ? globalThis : this);
