"use strict";

/**
 * AI Fur Good v3 client-side engine (browser + Node).
 *
 * Line-for-line mirror of src/v3_features.py and the album part of
 * src/image_quality.py, built on web/fur_good_v2.js:
 *   - scores v2 (schema 2.x) AND v3 (3.x) bundles; a v2 bundle scores exactly as in v2
 *   - multi-photo album aggregation (photos #1..#5, first = cover) with the
 *     Photo Count 0 gate (all photo/album features zero)
 *   - gated multilingual text families (readiness / style / language)
 *   - Cover Photo Recommender (ranks each uploaded photo as Photo #1)
 *   - multilingual Shelter Listing Coach (rewrite suggestions, exact model deltas)
 * Everything runs locally: zero server calls, zero uploads, no neural weights.
 */
(function (root) {
  const isNode = typeof module !== "undefined" && module.exports;
  const v1 = isNode
    ? require("./app.js")
    : { extractRawFeatures: root.extractRawFeatures, trimText: root.trimText, sigmoid: root.sigmoid };
  const v2 = isNode ? require("./fur_good_v2.js") : root.FurGoodV2;

  const MAX_PHOTOS_PER_PET = 5;
  const METRIC_KEYS = v2.IMAGE_METRIC_KEYS;
  const QUALITY_COMPOSITE_KEYS = [
    "img_res_adequacy",
    "img_aspect_balance",
    "img_exposure",
    "img_dynamic_range",
    "img_sharpness",
    "img_center_vibrancy",
  ];
  const ALBUM_FEATURE_NAMES = [
    "alb_sharpness_max",
    "alb_sharpness_mean",
    "alb_exposure_mean",
    "alb_exposure_min",
    "alb_contrast_mean",
    "alb_vibrancy_max",
    "alb_quality_mean",
    "alb_quality_max",
    "alb_cover_gap",
    "alb_aspect_consistency",
  ];

  /** Mirrors image_quality.quality_composite. */
  function qualityComposite(m) {
    let total = 0.0;
    for (const k of QUALITY_COMPOSITE_KEYS) total += Number(m[k]);
    return total / QUALITY_COMPOSITE_KEYS.length;
  }

  /** Mirrors image_quality.album_aggregate. */
  function albumAggregate(photos) {
    const album = photos.slice(0, MAX_PHOTOS_PER_PET);
    const n = album.length;
    if (n === 0) return null;
    let sharpMax = 0.0;
    let sharpSum = 0.0;
    let expSum = 0.0;
    let conSum = 0.0;
    let vibMax = 0.0;
    let qSum = 0.0;
    let qMax = 0.0;
    let expMin = 1.0e9;
    let abMin = 1.0e9;
    let abMax = -1.0e9;
    let qFirst = 0.0;
    for (let i = 0; i < n; i += 1) {
      const m = album[i];
      const s = Number(m.img_sharpness);
      const e = Number(m.img_exposure);
      const c = Number(m.img_contrast);
      const v = Number(m.img_center_vibrancy);
      const ab = Number(m.img_aspect_balance);
      const q = qualityComposite(m);
      if (i === 0) {
        qFirst = q;
        sharpMax = s;
        vibMax = v;
        qMax = q;
      } else {
        if (s > sharpMax) sharpMax = s;
        if (v > vibMax) vibMax = v;
        if (q > qMax) qMax = q;
      }
      if (e < expMin) expMin = e;
      if (ab < abMin) abMin = ab;
      if (ab > abMax) abMax = ab;
      sharpSum += s;
      expSum += e;
      conSum += c;
      qSum += q;
    }
    return {
      alb_sharpness_max: sharpMax,
      alb_sharpness_mean: sharpSum / n,
      alb_exposure_mean: expSum / n,
      alb_exposure_min: expMin,
      alb_contrast_mean: conSum / n,
      alb_vibrancy_max: vibMax,
      alb_quality_mean: qSum / n,
      alb_quality_max: qMax,
      alb_cover_gap: qMax - qFirst,
      alb_aspect_consistency: 1.0 - (abMax - abMin),
    };
  }

  /* --------------------------- Text families --------------------------- */

  const READINESS_CUES = [
    ["rd_child_friendly", ["kid", "child", "kanak", "budak", "小孩", "孩子", "儿童"]],
    ["rd_pet_friendly", ["other dog", "other cat", "other pet", "good with", "get along", "gets along", "mesra", "其他猫", "其他狗", "和其他"]],
    ["rd_trained_skills", ["leash", "cage train", "crate", "obedien", "command", "tali", "听话"]],
    ["rd_medical_need", ["special need", "blind", "deaf", "paraly", "amput", "three leg", " fiv ", " fiv+", "felv", "kurap", "buta", "lumpuh", "残", "瞎"]],
    ["rd_rescue_story", ["rescued", "found", "stray", "abandon", "dumped", "jumpa", "terbiar", "dibuang", "jalanan", "流浪", "遗弃", "捡"]],
    ["rd_owner_surrender", ["moving", "migrat", "relocat", "no time", "allerg", "pindah", "搬家", "过敏"]],
    ["rd_adoption_terms", ["fee", "deposit", "interview", "home visit", "agreement", "serious adopter", "syarat", "temuduga", "条件", "领养费"]],
    ["rd_shy_or_fierce", ["aggressive", "bite", "biting", "shy", "timid", "fierce", "garang", "gigit", "takut", "凶", "胆小", "怕生"]],
    ["rd_age_detail", ["month", "week", "year", "bulan", "minggu", "tahun", "个月", "岁"]],
    ["rd_food_routine", ["food", "kibble", "feed", "makan", "猫粮", "狗粮"]],
  ];
  const STYLE_LEN_EDGES = [0, 10, 30, 80, 200];
  const MALAY_FUNCTION_WORDS = new Set([
    "dan", "yang", "sudah", "untuk", "sangat", "ini", "ada", "dia", "boleh", "saya", "nak", "tak", "dengan",
    "kucing", "anjing", "comel", "sihat", "manja", "sila", "kami",
  ]);
  const ENGLISH_FUNCTION_WORDS = new Set([
    "the", "and", "is", "to", "with", "very", "he", "she", "her", "his", "for", "of", "in", "are", "will", "has",
    "this", "she's", "he's", "loves",
  ]);

  /** Mirrors v3_features._ascii_words. */
  function asciiWords(norm) {
    const words = [];
    let cur = "";
    for (const ch of norm) {
      if ((ch >= "a" && ch <= "z") || (ch >= "0" && ch <= "9") || ch === "'" || (ch >= "A" && ch <= "Z")) {
        cur += ch;
      } else if (cur) {
        words.push(cur);
        cur = "";
      }
    }
    if (cur) words.push(cur);
    return words;
  }

  /** Mirrors v3_features.text_family_features. */
  function textFamilyFeatures(description) {
    const norm = v2.normalizeText(description);
    const padded = " " + norm + " ";
    const feats = {};
    let hits = 0.0;
    for (const [name, terms] of READINESS_CUES) {
      let hit = 0.0;
      for (const term of terms) {
        if (padded.includes(term)) {
          hit = 1.0;
          break;
        }
      }
      feats[name] = hit;
      hits += hit;
    }
    feats.rd_cue_share = hits / READINESS_CUES.length;

    const words = asciiWords(norm);
    const nWords = words.length;
    const unique = new Set();
    let digitWords = 0;
    let longWords = 0;
    let malay = 0;
    let english = 0;
    for (const w of words) {
      unique.add(w);
      let hasDigit = false;
      for (const ch of w) {
        if (ch >= "0" && ch <= "9") {
          hasDigit = true;
          break;
        }
      }
      if (hasDigit) digitWords += 1;
      if (Array.from(w).length >= 7) longWords += 1;
      if (MALAY_FUNCTION_WORDS.has(w)) malay += 1;
      if (ENGLISH_FUNCTION_WORDS.has(w)) english += 1;
    }
    let nExclaim = 0;
    let nQuestion = 0;
    let nNewline = 0;
    let nCjk = 0;
    let nLatin = 0;
    let run = 1;
    let maxRun = 0;
    let prev = "";
    for (const ch of norm) {
      const cp = ch.codePointAt(0);
      if (ch === "!") nExclaim += 1;
      else if (ch === "?") nQuestion += 1;
      else if (ch === "\n") nNewline += 1;
      if (v2.isCjkCp(cp)) nCjk += 1;
      else if (v2.isWordCp(cp)) nLatin += 1;
      if (ch === prev) run += 1;
      else run = 1;
      prev = ch;
      if (ch !== " " && run > maxRun) maxRun = run;
    }
    let bucket = 0;
    for (let i = 0; i < STYLE_LEN_EDGES.length; i += 1) {
      if (nWords > STYLE_LEN_EDGES[i]) bucket = i + 1;
    }
    feats.st_type_token_ratio = nWords > 0 ? unique.size / nWords : 0.0;
    feats.st_digit_word_frac = nWords > 0 ? digitWords / nWords : 0.0;
    feats.st_long_word_frac = nWords > 0 ? longWords / nWords : 0.0;
    feats.st_exclaim_density = nExclaim / (nWords + 1.0);
    feats.st_has_question = nQuestion > 0 ? 1.0 : 0.0;
    feats.st_len_bucket = bucket;
    feats.st_line_break_share = (nNewline < 10 ? nNewline : 10) / 10.0;
    feats.st_char_run = maxRun >= 4 ? 1.0 : 0.0;

    const totalScript = nCjk + nLatin;
    feats.lg_latin_share = totalScript > 0 ? nLatin / totalScript : 0.0;
    feats.lg_cjk_present = nCjk > 0 ? 1.0 : 0.0;
    feats.lg_mixed_script = nCjk > 0 && nLatin > 0 ? 1.0 : 0.0;
    feats.lg_malay_density = nWords > 0 ? malay / nWords : 0.0;
    feats.lg_english_density = nWords > 0 ? english / nWords : 0.0;
    return feats;
  }

  /* --------------------------- Album features --------------------------- */

  function isPlainObject(v) {
    return v !== null && typeof v === "object" && !Array.isArray(v);
  }

  /** Mirrors v3_features.sanitize_photo_metrics. */
  function sanitizePhotoMetrics(metrics) {
    if (!isPlainObject(metrics)) return null;
    const out = {};
    for (const k of METRIC_KEYS) {
      const v = v2.strictNumber(metrics[k]);
      if (v === null) return null;
      out[k] = v;
    }
    return out;
  }

  /** Mirrors v3_features.valid_album. */
  function validAlbum(record) {
    const raw = record ? record.photo_album : undefined;
    if (!Array.isArray(raw)) return [];
    const out = [];
    for (const item of raw.slice(0, MAX_PHOTOS_PER_PET)) {
      const m = sanitizePhotoMetrics(item);
      if (m !== null) out.push(m);
    }
    return out;
  }

  /** Mirrors v3_features.normalize_photo_inputs. */
  function normalizePhotoInputs(record) {
    const rec = Object.assign({}, record);
    const album = validAlbum(rec);
    if (album.length > 0) rec.image_quality = Object.assign({}, album[0]);
    return rec;
  }

  /** Mirrors v3_features.album_feature_values (Photo Count 0 gate). */
  function albumFeatureValues(record, albumMedians) {
    const photo = record ? v2.strictNumber(record.PhotoAmt) : null;
    const zeros = {};
    for (const k of ALBUM_FEATURE_NAMES) zeros[k] = 0.0;
    if (photo === null || photo <= 0.0) return zeros;
    let album = validAlbum(record);
    if (album.length === 0) {
      const cover = sanitizePhotoMetrics(record.image_quality);
      if (cover !== null) album = [cover];
    }
    const agg = albumAggregate(album);
    if (agg !== null) return agg;
    if (albumMedians) {
      const out = {};
      for (const k of ALBUM_FEATURE_NAMES) out[k] = Number(albumMedians[k]);
      return out;
    }
    return zeros;
  }

  function isV3Artifact(artifact) {
    return String((artifact && artifact.schema_version) || "").charAt(0) === "3";
  }

  /** Mirrors v3_features.dense_features_v3. */
  function denseFeaturesV3(rawRecord, textLogit, includeImage, imageMedians, includeAlbum, albumMedians) {
    const rec = v2.sanitizeRecord(normalizePhotoInputs(rawRecord));
    const feats = v2.denseFeatures(rec, textLogit, includeImage, imageMedians);
    Object.assign(feats, textFamilyFeatures(rec.Description));
    if (includeAlbum) Object.assign(feats, albumFeatureValues(rec, albumMedians));
    return feats;
  }

  const STUDENT_COL = "student_cnn_logit";
  const STUDENT_LOGIT_CLAMP = 20.0;

  /** Mirrors v4_distill.student_feature_value (Photo Count gate; median when no scored cover). */
  function studentFeatureValue(rec, artifact) {
    const photo = v2.strictNumber(rec.PhotoAmt);
    if (photo === null || photo <= 0.0) return 0.0;
    const val = v2.strictNumber(rec[STUDENT_COL]);
    if (val === null) {
      const block = artifact.student_cnn || {};
      return Number(block.median_logit === undefined ? 0.0 : block.median_logit);
    }
    return Math.max(-STUDENT_LOGIT_CLAMP, Math.min(STUDENT_LOGIT_CLAMP, val));
  }

  /** Mirrors v3_features.score_components (v2 and v3 bundles). */
  function scoreComponents(rawRecord, artifact) {
    const imageTrained = artifact.image_features_trained === true;
    const albumTrained = artifact.album_features_trained === true && isV3Artifact(artifact);
    const rec = v2.sanitizeRecord(normalizePhotoInputs(rawRecord));
    const norm = v2.normalizeText(rec.Description);
    const tLogit = v2.textLogitFromArtifact(norm, artifact.text_model);
    const feats = denseFeaturesV3(
      rec,
      tLogit,
      imageTrained,
      artifact.image_medians || null,
      albumTrained,
      artifact.album_medians || null
    );
    const names = artifact.feature_names;
    if (names.indexOf(STUDENT_COL) >= 0) feats[STUDENT_COL] = studentFeatureValue(rec, artifact); // v4 bundles only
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
    for (const tree of artifact.gbdt.trees) zGb += v2.treePredict(tree, x);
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

  function probability(record, artifact) {
    return scoreComponents(record, artifact).probability;
  }

  function byDeltaThenKey(a, b) {
    if (a.delta !== b.delta) return a.delta - b.delta;
    return a.key < b.key ? -1 : a.key > b.key ? 1 : 0;
  }

  /** Mirrors v3_features.counterfactual_tips. */
  function counterfactualTips(record, artifact, baseProb) {
    const p0 = baseProb === undefined ? probability(record, artifact) : baseProb;
    const out = [];
    for (const [key, edited] of v2.counterfactualEdits(record, artifact)) {
      const p = probability(edited, artifact);
      const delta = p - p0;
      if (delta < -0.001) out.push({ key, delta, new_probability: p });
    }
    out.sort(byDeltaThenKey);
    return out;
  }

  /* -------------------- Multilingual listing coach -------------------- */

  const REWRITE_TEMPLATES = {
    care_clauses: {
      en: { prefix: "Status: ", sep: ", ", end: ".", vaccinated: "vaccinated", dewormed: "dewormed", sterilized: "spayed/neutered", healthy: "healthy" },
      ms: { prefix: "Status: ", sep: ", ", end: ".", vaccinated: "sudah divaksin", dewormed: "sudah diberi ubat cacing", sterilized: "sudah dimandulkan", healthy: "sihat" },
      zh: { prefix: "状态：", sep: "、", end: "。", vaccinated: "已接种疫苗", dewormed: "已驱虫", sterilized: "已绝育", healthy: "健康" },
    },
    adoption_steps: {
      en: "To adopt, contact us through this PetFinder.my listing to arrange a meet-and-greet.",
      ms: "Untuk mengambil sebagai anak angkat, sila hubungi kami melalui iklan PetFinder.my ini untuk mengatur lawatan.",
      zh: "有意领养请通过本 PetFinder.my 页面联系我们，预约见面。",
    },
    rich_details: {
      en: "More about this pet: personality, daily routine, how they get along with people and other animals, and how to arrange a visit.",
      ms: "Lebih lanjut tentang haiwan ini: personaliti, rutin harian, cara ia bergaul dengan orang dan haiwan lain, dan cara mengatur lawatan.",
      zh: "关于它的更多介绍：性格、日常作息、与人和其他动物的相处方式，以及如何预约探访。",
    },
  };
  const REWRITE_LABELS = {
    rw_care_status: "State the vaccination / deworming / spay-neuter status already marked Yes in the form",
    rw_adoption_steps: "Say how to adopt and how to arrange a visit",
    rw_rich_details: "Add specifics (personality, routine, how the pet gets along); write only what is true",
    rw_bilingual_en: "Add a one-line English status summary for non-Malay/Chinese readers",
  };

  /** Mirrors v3_features.detect_language. */
  function detectLanguage(norm) {
    let nCjk = 0;
    for (const ch of norm) if (v2.isCjkCp(ch.codePointAt(0))) nCjk += 1;
    const nWords = asciiWords(norm).length;
    if (nCjk > 0 && nCjk >= nWords) return "zh";
    const padded = " " + norm + " ";
    for (const hint of v2.MALAY_HINTS) if (padded.includes(hint)) return "ms";
    return "en";
  }

  function rewriteTemplates(artifact) {
    const tpl = (artifact.counterfactual_templates || {}).rewrites;
    return isPlainObject(tpl) ? tpl : REWRITE_TEMPLATES;
  }

  /** Mirrors v3_features.localized_care_sentence. */
  function localizedCareSentence(rawRecord, lang, artifact) {
    const rec = v2.sanitizeRecord(rawRecord);
    const cfg = rewriteTemplates(artifact).care_clauses[lang];
    const cues = v2.careCueFeatures(v2.normalizeText(rec.Description));
    const clauses = [];
    for (const [field, cue, key] of v2.CARE_STATUS_FIELDS) {
      const v = rec[field];
      if (v !== undefined && Math.trunc(v) === 1 && cues[cue] < 1.0) clauses.push(String(cfg[key]));
    }
    if (clauses.length === 0) return "";
    if (rec.Health !== undefined && Math.trunc(rec.Health) === 1) clauses.push(String(cfg.healthy));
    return String(cfg.prefix) + clauses.join(String(cfg.sep)) + String(cfg.end);
  }

  /** Mirrors v3_features.rewrite_candidates. */
  function rewriteCandidates(rawRecord, artifact) {
    const rec = v2.sanitizeRecord(rawRecord);
    const norm = v2.normalizeText(rec.Description);
    const lang = detectLanguage(norm);
    const tpl = rewriteTemplates(artifact);
    const cues = v2.careCueFeatures(norm);
    const out = [];
    const care = localizedCareSentence(rec, lang, artifact);
    if (care) out.push(["rw_care_status", lang, care]);
    if (cues.cue_contact < 1.0) out.push(["rw_adoption_steps", lang, String(tpl.adoption_steps[lang])]);
    const base = v1.extractRawFeatures(rec);
    if (base.desc_word_count_log < Math.log1p(60.0)) out.push(["rw_rich_details", lang, String(tpl.rich_details[lang])]);
    if (lang !== "en") {
      const careEn = localizedCareSentence(rec, "en", artifact);
      if (careEn) out.push(["rw_bilingual_en", "en", careEn]);
    }
    return out;
  }

  /** Mirrors v3_features.rewrite_suggestions. */
  function rewriteSuggestions(rawRecord, artifact, baseProb) {
    const p0 = baseProb === undefined ? probability(rawRecord, artifact) : baseProb;
    const rec = v2.sanitizeRecord(rawRecord);
    const desc = v1.trimText(rec.Description);
    const out = [];
    for (const [key, lang, text] of rewriteCandidates(rec, artifact)) {
      const edited = Object.assign({}, rec, { Description: v2.appendText(desc, text) });
      const p = probability(edited, artifact);
      const delta = p - p0;
      if (delta < -0.001) out.push({ key, lang, text, delta, new_probability: p });
    }
    out.sort(byDeltaThenKey);
    return out;
  }

  /* ------------------------ Cover Photo Recommender ------------------------ */

  /** Mirrors v3_features.cover_photo_recommendation. */
  function coverPhotoRecommendation(rawRecord, artifact) {
    const album = validAlbum(rawRecord);
    const n = album.length;
    if (n === 0) return null;
    const rec = v2.sanitizeRecord(rawRecord);
    const photo = v2.strictNumber(rec.PhotoAmt);
    const scoring = artifact.image_features_trained === true && photo !== null && photo > 0.0;
    const quality = album.map((m) => qualityComposite(m));
    const candidates = [];
    for (let k = 0; k < n; k += 1) {
      const order = [k];
      for (let j = 0; j < n; j += 1) if (j !== k) order.push(j);
      let p = null;
      if (scoring) {
        const edited = Object.assign({}, rec, {
          photo_album: order.map((j) => album[j]),
          image_quality: Object.assign({}, album[k]),
        });
        p = probability(edited, artifact);
      }
      candidates.push({ index: k, quality: quality[k], probability: p });
    }
    let best = 0;
    for (let k = 1; k < n; k += 1) {
      const a = candidates[k];
      const b = candidates[best];
      if (scoring) {
        if (a.probability < b.probability || (a.probability === b.probability && a.quality > b.quality)) best = k;
      } else if (a.quality > b.quality) {
        best = k;
      }
    }
    return {
      scoring_active: scoring,
      current_index: 0,
      best_index: best,
      quality_lift: quality[best] - quality[0],
      probability_delta: scoring ? candidates[best].probability - candidates[0].probability : null,
      candidates,
    };
  }

  /** Mirrors v3_features.score_v3. */
  function scoreV3(record, artifact, withTips) {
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
      urgency_tier: v2.tier(prob, artifact),
      text_logit: comp.text_logit,
      z_linear: comp.z_linear,
      z_gbdt: comp.z_gbdt,
      z_calibrated: comp.z_calibrated,
      is_synthetic: artifact.is_synthetic !== false || artifact.data_source !== "kaggle_historical_csv",
      image_features_trained: artifact.image_features_trained === true,
      album_features_trained: artifact.album_features_trained === true && isV3Artifact(artifact),
      feature_contributions: contribs.slice(0, 8),
    };
    if (withTips !== false) {
      result.counterfactual_tips = counterfactualTips(record, artifact, prob);
      result.rewrite_suggestions = rewriteSuggestions(record, artifact, prob);
      result.cover_recommendation = coverPhotoRecommendation(record, artifact);
    }
    return result;
  }

  const api = {
    MAX_PHOTOS_PER_PET,
    ALBUM_FEATURE_NAMES,
    REWRITE_TEMPLATES,
    REWRITE_LABELS,
    qualityComposite,
    albumAggregate,
    textFamilyFeatures,
    sanitizePhotoMetrics,
    validAlbum,
    albumFeatureValues,
    denseFeaturesV3,
    scoreComponents,
    counterfactualTips,
    detectLanguage,
    localizedCareSentence,
    rewriteSuggestions,
    coverPhotoRecommendation,
    scoreV3,
    isV3Artifact,
    STUDENT_COL,
    studentFeatureValue,
  };
  if (isNode) {
    module.exports = api;
  } else {
    root.FurGoodV3 = api;
  }
})(typeof globalThis !== "undefined" ? globalThis : this);
