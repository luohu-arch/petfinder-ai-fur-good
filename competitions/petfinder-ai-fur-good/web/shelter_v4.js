/*
 * PetFinder.my - AI Fur Good v4: Malaysian shelter impact add-ons (pure client-side).
 *
 *   1. EN / BM (English / Bahasa Melayu) toggle: UI labels, coaching tips, photo
 *      warnings, the cover picker and the CSV triage export.
 *   2. Best Cover Picker: 2-5 local photos -> each scored as the cover with the
 *      loaded model -> ranked slow-adoption-risk lift + one recommendation.
 *   3. Batch Shelter CSV Triage: local CSV -> browser scoring -> high-retention-risk
 *      flags + improvement checklist -> formula-guarded CSV download.
 *
 * Zero uploads and zero network requests: files are read with FileReader / blob
 * URLs inside the page, every value is rendered with textContent, and the CSV
 * export neutralizes spreadsheet formulas. The v4 Micro-CNN student is used only
 * if the loaded bundle carries it AND records a passed promotion gate (the shipped
 * v4_student bundle does: PROMOTE_V4_STUDENT, GroupCV AUC 0.6907 > 0.6895); otherwise
 * the page says it is experimental / pending the Kaggle T4 gate and never runs it.
 * studentLogit() is shared with app.js so the main cover upload uses the same rule.
 * Code: MIT License.
 */
"use strict";

(function (root) {
  const MAX_PICKER_PHOTOS = 5;
  const MIN_PICKER_PHOTOS = 2;
  const MAX_CSV_BYTES = 2 * 1024 * 1024;
  const MAX_CSV_ROWS = 2000;
  const GATE_AUC = 0.6895;
  const FORMULA_LEADS = ["=", "+", "-", "@", "\t", "\r", "\n"];

  /* ------------------------------ i18n ------------------------------ */

  const STRINGS = {
    en: {
      "ui.pts_risk": "pts risk (est.)",
      "ui.no_cf": "No single listing edit lowers the estimated risk further; fundamentals look strong.",
      "ui.no_rewrite": "No rewrite in the listing's language lowers the estimate further.",
      "ui.lang_en": "English",
      "ui.lang_ms": "Malay",
      "ui.lang_zh": "Chinese",
      "ui.append_desc": "Append to description (edit to keep it true)",
      "album.empty": "Upload 1-5 photos to rank them as the cover (Photo #1).",
      "album.cover_tag": " (cover)",
      "album.quality": "quality {q}/100",
      "album.estimate": "estimate as cover {p}",
      "album.recommended": "recommended cover",
      "album.make_cover": "Make cover",
      "album.first_best_model": "Photo #1 is already the best cover for this model.",
      "album.first_best_quality": "Photo #1 already has the best heuristic quality.",
      "album.promote_scored":
        "Promote photo #{k} to Photo #1: estimated slow-adoption risk {d} pts (model re-score), heuristic quality +{q} pts.",
      "album.promote_quality": "Promote photo #{k} to Photo #1: heuristic quality +{q} pts. ",
      "album.set_count": "Set Photo Count >= 1 to see the model estimate for each cover.",
      "album.untrained": "The loaded model was trained without photos, so the estimate does not change.",
      "lang.label": "Language / Bahasa",
      "photo.prefix": "[Heuristic check]",
      "photo.pass": "Photo passes all heuristic quality checks.",
      "bcp.drop": "Drop 2-5 photos here, or click / press Enter to choose",
      "bcp.need_two": "Choose at least 2 photos (up to 5) of the same pet to compare covers.",
      "bcp.capped": "{n} extra file(s) ignored (max 5 photos).",
      "bcp.skipped": "{n} file(s) could not be decoded and were skipped.",
      "bcp.analyzing": "Analyzing photos locally (nothing is uploaded)...",
      "bcp.status_pending":
        "Scores come from the deployed v3_cover model (cover-photo quality features). The v4 Micro-CNN student is experimental: it is pending the Kaggle T4 RescuerID GroupCV gate (must strictly exceed 0.6895) and does not change any score here.",
      "bcp.status_active":
        "Micro-CNN student active: this bundle passed the T4 RescuerID GroupCV gate (AUC {auc} > 0.6895; same-fold v3_cover {base}); each photo's 64x64 student logit joins the photo-quality features.",
      "bcp.count_zero":
        "Photo Count is 0, so the model ignores photos (every Photo Count 0 training listing had no photo). Ranking uses heuristic photo quality only; set Photo Count to 1 or more to see the model-estimated lift.",
      "bcp.untrained": "The loaded model was trained without photos, so ranking uses heuristic photo quality only.",
      "bcp.best_scored":
        "Best cover: {name} (photo #{k}). Estimated slow-adoption risk {p} vs {p1} with photo #1 as the cover ({lift} pts lower).",
      "bcp.best_is_first": "Photo #1 ({name}) is already the best cover for this listing.",
      "bcp.best_quality": "Best cover by heuristic photo quality: {name} (photo #{k}), quality {q}/100.",
      "bcp.rank": "Rank {r}",
      "bcp.quality": "quality {q}/100",
      "bcp.risk": "slow-adoption risk {p}",
      "bcp.lift": "lift vs photo #1: {lift} pts",
      "bcp.best_badge": "Recommended cover",
      "csv.intro_loaded": "Scored {n} listing(s) in this browser tab: {h} flagged as high retention risk.",
      "csv.ignored_cols": "Ignored identifier column(s): {cols}.",
      "csv.truncated": "Only the first {n} rows were scored.",
      "csv.too_big": "This file is larger than 2 MB; split it into smaller CSV files.",
      "csv.bad": "Could not read this CSV: it needs a header row with at least Type, Age and Description or PhotoAmt.",
      "csv.no_model": "The model is still loading; try again in a moment.",
      "csv.col_pet": "Pet",
      "csv.col_risk": "Slow-adoption risk (%)",
      "csv.col_tier": "Tier",
      "csv.col_flag": "Flag",
      "csv.col_actions": "Improvement checklist",
      "csv.flag_high": "HIGH RETENTION RISK",
      "csv.flag_watch": "monitor",
      "csv.flag_ok": "ok",
      "csv.tier.high": "high",
      "csv.tier.medium": "medium",
      "csv.tier.low": "low",
      "csv.no_action": "No single edit lowers the estimate; keep sharing the listing.",
      "csv.row": "Row {n}",
      "csv.downloaded": "Triage CSV prepared locally ({n} rows); spreadsheet formulas are neutralized.",
      "csv.sample_note": "Loaded the built-in SYNTHETIC sample (not real shelter data).",
    },
    bm: {
      "ui.pts_risk": "mata risiko (anggaran)",
      "ui.no_cf": "Tiada satu suntingan iklan yang menurunkan lagi anggaran risiko; asas iklan sudah kukuh.",
      "ui.no_rewrite": "Tiada tulisan semula dalam bahasa iklan yang menurunkan lagi anggaran.",
      "ui.lang_en": "Inggeris",
      "ui.lang_ms": "Melayu",
      "ui.lang_zh": "Cina",
      "ui.append_desc": "Tambah pada huraian (sunting supaya kekal benar)",
      "album.empty": "Muat naik 1-5 foto untuk menyusunnya sebagai foto muka depan (Foto #1).",
      "album.cover_tag": " (muka depan)",
      "album.quality": "kualiti {q}/100",
      "album.estimate": "anggaran sebagai muka depan {p}",
      "album.recommended": "foto muka depan disyorkan",
      "album.make_cover": "Jadikan muka depan",
      "album.first_best_model": "Foto #1 sudah pun foto muka depan terbaik untuk model ini.",
      "album.first_best_quality": "Foto #1 sudah pun mempunyai kualiti heuristik terbaik.",
      "album.promote_scored":
        "Jadikan foto #{k} sebagai Foto #1: anggaran risiko lambat diambil {d} mata (skor semula model), kualiti heuristik +{q} mata.",
      "album.promote_quality": "Jadikan foto #{k} sebagai Foto #1: kualiti heuristik +{q} mata. ",
      "album.set_count": "Tetapkan Bilangan Foto >= 1 untuk melihat anggaran model bagi setiap foto muka depan.",
      "album.untrained": "Model yang dimuat dilatih tanpa foto, jadi anggaran tidak berubah.",
      "lang.label": "Language / Bahasa",
      "photo.prefix": "[Semakan heuristik]",
      "photo.pass": "Foto lulus semua semakan kualiti heuristik.",
      "bcp.drop": "Letakkan 2-5 foto di sini, atau klik / tekan Enter untuk memilih",
      "bcp.need_two": "Pilih sekurang-kurangnya 2 foto (hingga 5) haiwan yang sama untuk membandingkan foto muka depan.",
      "bcp.capped": "{n} fail tambahan diabaikan (maksimum 5 foto).",
      "bcp.skipped": "{n} fail tidak dapat dibaca dan dilangkau.",
      "bcp.analyzing": "Menganalisis foto dalam peranti anda (tiada apa-apa dimuat naik)...",
      "bcp.status_pending":
        "Skor datang daripada model v3_cover yang sedang digunakan (ciri kualiti foto muka depan). Pelajar Micro-CNN v4 masih eksperimen: ia menunggu ujian GroupCV RescuerID pada Kaggle T4 (mesti melebihi 0.6895) dan tidak mengubah sebarang skor di sini.",
      "bcp.status_active":
        "Pelajar Micro-CNN aktif: model ini lulus ujian GroupCV RescuerID T4 (AUC {auc} > 0.6895; v3_cover lipatan sama {base}); logit pelajar 64x64 bagi setiap foto ditambah kepada ciri kualiti foto.",
      "bcp.count_zero":
        "Bilangan Foto ialah 0, jadi model mengabaikan foto (setiap iklan latihan dengan 0 foto memang tiada foto). Kedudukan hanya berdasarkan kualiti foto heuristik; tetapkan Bilangan Foto kepada 1 atau lebih untuk melihat anggaran model.",
      "bcp.untrained": "Model yang dimuat dilatih tanpa foto, jadi kedudukan hanya berdasarkan kualiti foto heuristik.",
      "bcp.best_scored":
        "Foto muka depan terbaik: {name} (foto #{k}). Anggaran risiko lambat diambil {p} berbanding {p1} jika foto #1 dijadikan muka depan ({lift} mata lebih rendah).",
      "bcp.best_is_first": "Foto #1 ({name}) sudah pun foto muka depan terbaik untuk iklan ini.",
      "bcp.best_quality": "Foto muka depan terbaik mengikut kualiti foto heuristik: {name} (foto #{k}), kualiti {q}/100.",
      "bcp.rank": "Kedudukan {r}",
      "bcp.quality": "kualiti {q}/100",
      "bcp.risk": "risiko lambat diambil {p}",
      "bcp.lift": "perbezaan berbanding foto #1: {lift} mata",
      "bcp.best_badge": "Foto muka depan dicadangkan",
      "csv.intro_loaded": "{n} iklan dinilai dalam tab pelayar ini: {h} ditanda berisiko tinggi untuk tinggal lama.",
      "csv.ignored_cols": "Lajur pengenal diabaikan: {cols}.",
      "csv.truncated": "Hanya {n} baris pertama dinilai.",
      "csv.too_big": "Fail ini melebihi 2 MB; bahagikan kepada beberapa fail CSV yang lebih kecil.",
      "csv.bad": "CSV ini tidak dapat dibaca: ia perlu baris pengepala dengan sekurang-kurangnya Type, Age dan Description atau PhotoAmt.",
      "csv.no_model": "Model masih dimuatkan; cuba sebentar lagi.",
      "csv.col_pet": "Haiwan",
      "csv.col_risk": "Risiko lambat diambil (%)",
      "csv.col_tier": "Tahap",
      "csv.col_flag": "Tanda",
      "csv.col_actions": "Senarai semak penambahbaikan",
      "csv.flag_high": "RISIKO TINGGI TINGGAL LAMA",
      "csv.flag_watch": "pantau",
      "csv.flag_ok": "baik",
      "csv.tier.high": "tinggi",
      "csv.tier.medium": "sederhana",
      "csv.tier.low": "rendah",
      "csv.no_action": "Tiada satu suntingan yang menurunkan anggaran; teruskan berkongsi iklan ini.",
      "csv.row": "Baris {n}",
      "csv.downloaded": "CSV saringan disediakan dalam peranti ({n} baris); formula hamparan dinyahaktifkan.",
      "csv.sample_note": "Contoh SINTETIK terbina dalam dimuat (bukan data sebenar pusat perlindungan).",
      // Coaching tips (keys match counterfactual_labels in the model bundle).
      "cf.care_status": "Nyatakan status vaksin / ubat cacing / pemandulan yang sudah ditanda Ya dalam borang",
      "cf.rich_description":
        "Kesan biasa huraian yang lebih panjang dan khusus (personaliti, rutin, cara melawat); tulis hanya perkara yang benar",
      "cf.more_photos": "Tambah lebih banyak foto (sasarkan 5+ foto yang jelas dan terang)",
      "cf.add_video": "Tambah video pendek haiwan ini",
      "cf.waive_fee": "Kurangkan atau kecualikan yuran pengambilan (tahap harga)",
      "cf.rw_care_status": "Nyatakan status vaksin / ubat cacing / pemandulan yang sudah ditanda Ya dalam borang",
      "cf.rw_adoption_steps": "Terangkan cara mengambil haiwan ini dan cara mengatur lawatan",
      "cf.rw_rich_details": "Tambah butiran khusus (personaliti, rutin, cara bergaul); tulis hanya perkara yang benar",
      "cf.rw_bilingual_en": "Tambah ringkasan status satu baris dalam Bahasa Inggeris untuk pembaca bukan Melayu/Cina",
      // Photo warnings (keys match image_quality_tips).
      "photo.img_res_adequacy": "Gunakan foto beresolusi lebih tinggi (sisi pendek sekurang-kurangnya 600 px).",
      "photo.img_aspect_balance": "Pangkas lebih dekat kepada bingkai segi empat sama atau 4:3 supaya haiwan memenuhi foto.",
      "photo.img_exposure": "Ambil semula dalam cahaya siang yang lembut; foto terlalu gelap atau terlalu terang.",
      "photo.img_dynamic_range": "Tingkatkan kontras: elakkan cahaya mendatar yang kabur dan cahaya belakang yang terlalu terang.",
      "photo.img_sharpness": "Pegang kamera dengan stabil atau ketik untuk fokus pada mata; foto kelihatan kabur.",
      "photo.img_center_vibrancy": "Letakkan haiwan di tengah dengan latar belakang ringkas dan berwarna.",
      "meter.img_res_adequacy": "Resolusi",
      "meter.img_aspect_balance": "Keseimbangan nisbah",
      "meter.img_exposure": "Pendedahan cahaya",
      "meter.img_dynamic_range": "Julat kontras",
      "meter.img_sharpness": "Ketajaman",
      "meter.img_center_vibrancy": "Warna di tengah",
    },
  };

  // English photo warnings used by the picker / CSV when the bundle has none.
  const EN_PHOTO_TIPS = {
    img_res_adequacy: "Use a higher-resolution photo (shorter side of at least 600 px).",
    img_aspect_balance: "Crop closer to a square or 4:3 frame so the pet fills the shot.",
    img_exposure: "Retake in soft daylight; the photo is too dark or washed out.",
    img_dynamic_range: "Increase contrast: avoid flat, hazy light and busy backlighting.",
    img_sharpness: "Hold the camera steady or tap to focus on the eyes; the shot looks blurry.",
    img_center_vibrancy: "Place the pet in the centre against a plain, colourful background.",
  };

  // Static page text switched by the toggle: element id -> [English, Bahasa Melayu].
  const UI_TEXT = {
    "lang-toggle-label": ["Language / Bahasa", "Language / Bahasa"],
    "h-optimizer": ["1. Shelter Listing Urgency & Quality Optimizer", "1. Pengoptimum Keterdesakan & Kualiti Iklan Haiwan"],
    "h-prediction": ["Client-Side Urgency Prediction & Checklist", "Ramalan Keterdesakan & Senarai Semak (dalam pelayar)"],
    "preset-urgent": ["Load Sparse High-Urgency Case", "Muat Kes Ringkas Berisiko Tinggi"],
    "preset-strong": ["Load Well-Optimized Case", "Muat Kes Yang Dioptimumkan"],
    "preset-senior": ["Load Senior Care Case", "Muat Kes Haiwan Berusia"],
    "lbl-pet-label": ["Shelter Listing Label", "Label Iklan"],
    "lbl-pet-type": ["Species", "Spesies"],
    "lbl-pet-age": ["Age (months)", "Umur (bulan)"],
    "lbl-pet-breed": ["Breed Group", "Kumpulan Baka"],
    "lbl-pet-gender": ["Gender", "Jantina"],
    "lbl-pet-size": ["Maturity Size", "Saiz Dewasa"],
    "lbl-pet-vaccinated": ["Vaccinated", "Sudah Divaksin"],
    "lbl-pet-dewormed": ["Dewormed", "Sudah Diberi Ubat Cacing"],
    "lbl-pet-sterilized": ["Sterilized", "Sudah Dimandulkan"],
    "lbl-pet-health": ["Health Status", "Status Kesihatan"],
    "lbl-pet-fee": ["Adoption Fee (MYR)", "Yuran Pengambilan (RM)"],
    "lbl-pet-quantity": ["Pets in Listing", "Bilangan Haiwan dalam Iklan"],
    "lbl-pet-photos": ["Photo Count", "Bilangan Foto"],
    "lbl-pet-video": ["Video Included", "Ada Video"],
    "lbl-pet-fur": ["Fur Length", "Panjang Bulu"],
    "lbl-pet-colors": ["Coat Colours", "Warna Bulu"],
    "btn-score": ["Score Listing Client-Side", "Nilai Iklan dalam Pelayar"],
    "h-tips": ["Ranked Listing Improvements (counterfactual model deltas)", "Penambahbaikan Iklan Mengikut Kedudukan (perubahan anggaran model)"],
    "h-cover-reco": ["Cover Photo Recommender", "Pencadang Foto Muka Depan"],
    "h-coach": ["Shelter Listing Coach: Multilingual Rewrites (exact model deltas)", "Jurulatih Iklan: Cadangan Ayat Pelbagai Bahasa (perubahan tepat model)"],
    "h-bcp": ["6. Best Cover Picker (2-5 photos, zero upload)", "6. Pemilih Foto Muka Depan Terbaik (2-5 foto, tiada muat naik)"],
    "bcp-intro": [
      "Compare 2-5 candidate photos of the same pet. Each one is scored as the cover (Photo #1) with the loaded model and this listing's form fields; photos never leave your device.",
      "Bandingkan 2-5 foto calon haiwan yang sama. Setiap foto dinilai sebagai foto muka depan (Foto #1) dengan model yang dimuat dan maklumat borang iklan ini; foto tidak pernah keluar dari peranti anda.",
    ],
    "bcp-input-label": ["Choose photos", "Pilih foto"],
    "h-csv": ["7. Batch Shelter CSV Triage (zero upload)", "7. Saringan CSV Pukal Pusat Perlindungan (tiada muat naik)"],
    "hero-intro": [
      "Client-side v4_student engine (int8 Micro-CNN cover-photo student + multilingual TF-IDF text model + logistic + compact GBDT, calibrated; 157.9 KB JSON under a 250 KB budget, $0 per-request inference cost) with in-browser multi-photo quality checks, a Cover Photo Recommender, a multilingual (English / Malay / Chinese) listing coach, ranked counterfactual listing tips, transparent, pure-digital shelter care goals and an interactive demo of our edge anti-abuse rule set.",
      "Enjin v4_student dalam pelayar (pelajar Micro-CNN int8 untuk foto muka depan + model teks TF-IDF pelbagai bahasa + logistik + GBDT padat, dikalibrasi; JSON 157.9 KB di bawah had 250 KB, kos inferens $0 setiap permintaan) dengan semakan kualiti pelbagai foto dalam pelayar, Pencadang Foto Muka Depan, jurulatih iklan pelbagai bahasa (Inggeris / Melayu / Cina), cadangan penambahbaikan iklan mengikut kedudukan, matlamat penjagaan digital yang telus dan demo interaktif peraturan anti-penyalahgunaan di tepi rangkaian.",
    ],
    "h-model-card": ["5. Model Card: v1 → v2/v3 → v4_student Ablation & RescuerID GroupCV Honesty", "5. Kad Model: Ablasi v1 → v2/v3 → v4_student & Kejujuran GroupCV RescuerID"],
    "csv-intro": [
      "Load a CSV of your current listings using PetFinder.my column names (Type, Age, Gender, Vaccinated, Fee, PhotoAmt, Description, ...). Every row is scored inside this browser tab; identifier columns such as RescuerID are ignored and never shown.",
      "Muat fail CSV iklan semasa anda dengan nama lajur PetFinder.my (Type, Age, Gender, Vaccinated, Fee, PhotoAmt, Description, ...). Setiap baris dinilai dalam tab pelayar ini; lajur pengenal seperti RescuerID diabaikan dan tidak dipaparkan.",
    ],
    "csv-input-label": ["Choose CSV file", "Pilih fail CSV"],
    "csv-sample": ["Load synthetic sample CSV", "Muat CSV contoh sintetik"],
    "csv-download": ["Download triage CSV", "Muat turun CSV saringan"],
    "th-csv-pet": ["Pet", "Haiwan"],
    "th-csv-risk": ["Slow-adoption risk", "Risiko lambat diambil"],
    "th-csv-tier": ["Tier", "Tahap"],
    "th-csv-flag": ["Flag", "Tanda"],
    "th-csv-actions": ["Improvement checklist", "Senarai semak penambahbaikan"],
  };

  let lang = "en";

  function t(key, fallback) {
    const table = STRINGS[lang] || STRINGS.en;
    if (Object.prototype.hasOwnProperty.call(table, key)) return table[key];
    if (fallback !== undefined) return fallback;
    return Object.prototype.hasOwnProperty.call(STRINGS.en, key) ? STRINGS.en[key] : key;
  }

  function fmt(key, vars) {
    return String(t(key)).replace(/\{(\w+)\}/g, (_m, k) => (vars && vars[k] !== undefined ? String(vars[k]) : ""));
  }

  function byId(id) {
    return typeof document !== "undefined" ? document.getElementById(id) : null;
  }

  function setLanguage(next) {
    lang = next === "bm" ? "bm" : "en";
    if (typeof document !== "undefined") {
      if (document.documentElement) document.documentElement.lang = lang === "bm" ? "ms" : "en";
      for (const id of Object.keys(UI_TEXT)) {
        const el = byId(id);
        if (el) el.textContent = UI_TEXT[id][lang === "bm" ? 1 : 0];
      }
      for (const [id, code] of [["lang-en", "en"], ["lang-bm", "bm"]]) {
        const btn = byId(id);
        if (btn) {
          btn.classList.toggle("lang-active", code === lang);
          if (btn.setAttribute) btn.setAttribute("aria-pressed", code === lang ? "true" : "false");
        }
      }
      const drop = byId("bcp-drop-text");
      if (drop) drop.textContent = t("bcp.drop");
    }
    const app = root.FurGoodApp;
    if (app && typeof app.rerender === "function" && app.getWeights && app.getWeights()) app.rerender();
    renderPickerStatus();
    if (picker.photos.length || picker.notes.length) renderPicker();
    if (triage.rows.length) renderTriage();
    else if (triage.statusKey) renderTriageStatusOnly();
    return lang;
  }

  /* --------------------------- shared helpers --------------------------- */

  function weights() {
    const app = root.FurGoodApp;
    return app && app.getWeights ? app.getWeights() : null;
  }

  function engine() {
    return root.FurGoodV3 || null;
  }

  function strictNum(v) {
    return root.FurGoodV2 ? root.FurGoodV2.strictNumber(v) : Number.isFinite(Number(v)) ? Number(v) : null;
  }

  function pct(p) {
    return `${(p * 100).toFixed(1)}%`;
  }

  /** The Micro-CNN student runs only for a real bundle whose promotion gate passed (fail-closed). */
  function studentStatus(w) {
    const block = w && w.student_cnn;
    const gate = w && w.metadata && w.metadata.v4_gate;
    const auc = gate ? Number(gate.group_auc) : NaN;
    const active =
      Boolean(block && block.model) &&
      w.is_synthetic === false &&
      w.data_source === "kaggle_historical_csv" &&
      Boolean(gate) &&
      gate.promoted === true &&
      Number.isFinite(auc) &&
      auc > GATE_AUC &&
      Array.isArray(w.feature_names) &&
      w.feature_names.indexOf("student_cnn_logit") >= 0;
    const abl = w && w.metadata && w.metadata.ablation;
    const baseRaw = abl && abl.v3_cover && abl.v3_cover.group ? Number(abl.v3_cover.group.roc_auc) : NaN;
    return { active, auc, base: Number.isFinite(baseRaw) ? baseRaw : null };
  }

  let decodedFor = null;
  let decodedModel = null;
  function studentModel(w) {
    if (!studentStatus(w).active || !root.FurGoodMicroCNN) return null;
    if (decodedFor !== w) {
      try {
        decodedModel = root.FurGoodMicroCNN.decode(w.student_cnn.model);
      } catch (_err) {
        decodedModel = null;
      }
      decodedFor = w;
    }
    return decodedModel;
  }

  /** Student logit for one decoded image, or null (gate not passed, no model, decode error). */
  function studentLogit(img, w) {
    const model = studentModel(w);
    if (!model) return null;
    try {
      const logit = root.FurGoodMicroCNN.forward(model, root.FurGoodMicroCNN.imageElementToPixels64(img)).logit;
      return Number.isFinite(logit) ? logit : null;
    } catch (_err) {
      return null;
    }
  }

  function photoWarnings(metrics, w) {
    const cfg = w && w.image_quality_tips && w.image_quality_tips.thresholds ? w.image_quality_tips : null;
    const thresholds = cfg ? cfg.thresholds : {
      img_res_adequacy: 0.5, img_aspect_balance: 0.6, img_exposure: 0.55,
      img_dynamic_range: 0.35, img_sharpness: 0.25, img_center_vibrancy: 0.12,
    };
    const out = [];
    for (const key of Object.keys(thresholds)) {
      const val = metrics[key] === undefined ? 1.0 : Number(metrics[key]);
      if (val < Number(thresholds[key])) out.push(t("photo." + key, (cfg && cfg.tips[key]) || EN_PHOTO_TIPS[key] || key));
    }
    return out;
  }

  /* --------------------------- Best Cover Picker --------------------------- */

  const picker = { photos: [], notes: [], ranking: null };

  function renderPickerStatus() {
    const el = byId("bcp-model-status");
    if (!el) return;
    const st = studentStatus(weights());
    el.textContent = st.active
      ? fmt("bcp.status_active", { auc: st.auc.toFixed(4), base: st.base === null ? "n/a" : st.base.toFixed(4) })
      : t("bcp.status_pending");
  }

  function loadPickerPhoto(file) {
    return new Promise((resolve) => {
      const url = URL.createObjectURL(file);
      const img = new Image();
      img.onload = () => {
        try {
          const buf = root.FurGoodV2.imageElementToRgb(img, 64);
          const metrics = root.FurGoodV2.computeImageQuality(buf.rgb, buf.width, buf.height, buf.origWidth, buf.origHeight);
          const logit = studentLogit(img, weights());
          resolve({ name: String(file.name || "photo"), url, metrics, logit });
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

  /**
   * Ranks candidates as the cover. Pure function of (form record, photos, bundle):
   * scoring is active only for a photo-trained bundle and Photo Count > 0
   * (PhotoAmt <= 0 zero-leakage guard: photos never change the estimate).
   */
  function rankCovers(baseRecord, photos, w) {
    const eng = engine();
    const photo = strictNum(baseRecord.PhotoAmt);
    const trained = Boolean(w) && w.image_features_trained === true;
    const scoring = Boolean(eng && w) && trained && photo !== null && photo > 0;
    const quality = photos.map((p) => (eng ? eng.qualityComposite(p.metrics) : 0));
    const useStudent = studentStatus(w).active;
    const cands = photos.map((p, k) => {
      let prob = null;
      if (scoring) {
        const order = [k].concat(photos.map((_q, j) => j).filter((j) => j !== k));
        const rec = Object.assign({}, baseRecord, {
          image_quality: Object.assign({}, p.metrics),
          photo_album: order.map((j) => Object.assign({}, photos[j].metrics)),
        });
        delete rec.student_cnn_logit;
        if (useStudent && Number.isFinite(p.logit)) rec.student_cnn_logit = p.logit;
        prob = eng.scoreV3(rec, w, false).urgency_probability;
      }
      return { index: k, name: p.name, quality: quality[k], probability: prob };
    });
    const order = cands.slice().sort((a, b) => {
      if (scoring && a.probability !== b.probability) return a.probability - b.probability;
      if (a.quality !== b.quality) return b.quality - a.quality;
      return a.index - b.index;
    });
    const first = cands[0];
    for (const c of cands) c.lift = scoring ? first.probability - c.probability : null;
    return {
      scoring_active: scoring,
      reason: scoring ? "scored" : !trained ? "untrained" : "photo_count_zero",
      student_used: scoring && useStudent,
      ranked: order,
      best: order[0],
    };
  }

  /** picker.notes holds {key, vars} entries so a language switch re-formats them. */
  function pickerNotes() {
    return picker.notes.map((n) => fmt(n.key, n.vars));
  }

  function renderPicker() {
    const list = byId("bcp-list");
    const reco = byId("bcp-reco");
    if (!list || !reco) return;
    list.innerHTML = "";
    const w = weights();
    const app = root.FurGoodApp;
    if (picker.photos.length < MIN_PICKER_PHOTOS) {
      reco.textContent = [t("bcp.need_two")].concat(pickerNotes()).join(" ");
      return;
    }
    const base = app && app.collectFormRecord ? app.collectFormRecord() : {};
    const res = rankCovers(base, picker.photos, w);
    picker.ranking = res;
    res.ranked.forEach((c, r) => {
      const li = document.createElement("li");
      li.className = "album-item bcp-item" + (r === 0 ? " bcp-best" : "");
      const img = document.createElement("img");
      img.className = "album-thumb";
      img.src = picker.photos[c.index].url;
      img.alt = `Photo #${c.index + 1} (local only)`;
      li.appendChild(img);
      const body = document.createElement("div");
      body.className = "bcp-body";
      const head = document.createElement("strong");
      head.textContent = `${fmt("bcp.rank", { r: r + 1 })}: #${c.index + 1} ${c.name}`;
      body.appendChild(head);
      const meta = document.createElement("span");
      meta.className = "small-note";
      const bits = [fmt("bcp.quality", { q: (c.quality * 100).toFixed(0) })];
      if (c.probability !== null) {
        bits.push(fmt("bcp.risk", { p: pct(c.probability) }));
        bits.push(fmt("bcp.lift", { lift: `${c.lift >= 0 ? "+" : ""}${(c.lift * 100).toFixed(1)}` }));
      }
      meta.textContent = " " + bits.join(" | ");
      body.appendChild(meta);
      if (r === 0) {
        const badge = document.createElement("span");
        badge.className = "pill bcp-badge";
        badge.textContent = t("bcp.best_badge");
        body.appendChild(badge);
      }
      const warn = photoWarnings(picker.photos[c.index].metrics, w);
      if (warn.length) {
        const ul = document.createElement("ul");
        ul.className = "tips-list bcp-warnings";
        for (const tip of warn) {
          const wli = document.createElement("li");
          wli.textContent = `${t("photo.prefix")} ${tip}`;
          ul.appendChild(wli);
        }
        body.appendChild(ul);
      }
      li.appendChild(body);
      list.appendChild(li);
    });
    const best = res.best;
    let msg;
    if (res.scoring_active) {
      msg =
        best.index === 0
          ? fmt("bcp.best_is_first", { name: best.name })
          : fmt("bcp.best_scored", {
              name: best.name, k: best.index + 1, p: pct(best.probability), p1: pct(res.ranked.find((c) => c.index === 0).probability),
              lift: (best.lift * 100).toFixed(1),
            });
    } else {
      msg = `${fmt("bcp.best_quality", { name: best.name, k: best.index + 1, q: (best.quality * 100).toFixed(0) })} ${t(
        res.reason === "untrained" ? "bcp.untrained" : "bcp.count_zero"
      )}`;
    }
    reco.textContent = [msg].concat(pickerNotes()).join(" ");
  }

  async function handlePickerFiles(fileList) {
    const selected = Array.from(fileList || []).filter((f) => !f.type || String(f.type).indexOf("image/") === 0);
    const files = selected.slice(0, MAX_PICKER_PHOTOS);
    const reco = byId("bcp-reco");
    if (reco) reco.textContent = t("bcp.analyzing");
    const loaded = [];
    for (const f of files) {
      const res = await loadPickerPhoto(f);
      if (res) loaded.push(res);
    }
    for (const p of picker.photos) URL.revokeObjectURL(p.url);
    picker.photos = loaded;
    picker.notes = [];
    if (selected.length > files.length) picker.notes.push({ key: "bcp.capped", vars: { n: selected.length - files.length } });
    if (files.length > loaded.length) picker.notes.push({ key: "bcp.skipped", vars: { n: files.length - loaded.length } });
    renderPickerStatus();
    renderPicker();
    return picker;
  }

  /* --------------------------- CSV triage --------------------------- */

  const triage = { rows: [], ignored: [], truncated: false, noteKey: "", statusKey: "" };

  /** RFC 4180-style parser (quotes, doubled quotes, CRLF / LF, BOM). */
  function parseCsv(text) {
    const s = String(text || "").replace(/^\uFEFF/, "");
    const rows = [];
    let row = [];
    let field = "";
    let quoted = false;
    for (let i = 0; i < s.length; i += 1) {
      const ch = s[i];
      if (quoted) {
        if (ch === '"') {
          if (s[i + 1] === '"') {
            field += '"';
            i += 1;
          } else {
            quoted = false;
          }
        } else {
          field += ch;
        }
      } else if (ch === '"' && field === "") {
        quoted = true;
      } else if (ch === ",") {
        row.push(field);
        field = "";
      } else if (ch === "\n" || ch === "\r") {
        if (ch === "\r" && s[i + 1] === "\n") i += 1;
        row.push(field);
        rows.push(row);
        row = [];
        field = "";
      } else {
        field += ch;
      }
    }
    if (field !== "" || row.length) {
      row.push(field);
      rows.push(row);
    }
    return rows.filter((r) => r.some((c) => String(c).trim() !== ""));
  }

  const NUMERIC_COLS = [
    "Type", "Age", "Breed1", "Breed2", "Gender", "Color1", "Color2", "Color3", "MaturitySize", "FurLength",
    "Vaccinated", "Dewormed", "Sterilized", "Health", "Quantity", "Fee", "State", "VideoAmt", "PhotoAmt",
  ];
  const LABEL_COLS = ["Name", "PetLabel", "Label"];
  const IGNORED_COLS = ["RescuerID", "PetID", "AdoptionSpeed"];

  function rowsToRecords(table) {
    if (!table.length) return null;
    const header = table[0].map((h) => String(h).trim());
    const has = (c) => header.indexOf(c) >= 0;
    if (!has("Type") || !has("Age") || !(has("Description") || has("PhotoAmt"))) return null;
    const ignored = IGNORED_COLS.filter(has);
    const body = table.slice(1);
    const truncated = body.length > MAX_CSV_ROWS;
    const records = body.slice(0, MAX_CSV_ROWS).map((cells, k) => {
      const rec = {};
      let label = "";
      header.forEach((h, j) => {
        const v = cells[j] === undefined ? "" : String(cells[j]);
        if (IGNORED_COLS.indexOf(h) >= 0) return; // never read identifiers or the target
        if (NUMERIC_COLS.indexOf(h) >= 0) {
          const num = strictNum(v.trim());
          if (num !== null) rec[h] = num;
        } else if (h === "Description") {
          rec.Description = v.slice(0, 5000);
        } else if (LABEL_COLS.indexOf(h) >= 0 && !label) {
          label = v.slice(0, 80);
        }
      });
      if (typeof rec.Description !== "string") rec.Description = "";
      return { record: rec, label: label.trim() || fmt("csv.row", { n: k + 1 }) };
    });
    return { records, ignored, truncated };
  }

  function triageRecords(parsed, w) {
    const eng = engine();
    const thr = (w && w.thresholds) || { high: 0.65, medium: 0.4 };
    const labels = (w && w.counterfactual_labels) || {};
    return parsed.records.map((item) => {
      const res = eng.scoreV3(item.record, w, true);
      const p = res.urgency_probability;
      const tips = (res.counterfactual_tips || []).slice(0, 3).map((tip) => ({ key: tip.key, delta: tip.delta, en: labels[tip.key] || tip.key }));
      return {
        label: item.label,
        probability: p,
        tier: res.urgency_tier,
        flag: p >= Number(thr.high) ? "high" : p >= Number(thr.medium) ? "watch" : "ok",
        photoCountZero: !(strictNum(item.record.PhotoAmt) > 0),
        tips,
      };
    }).sort((a, b) => b.probability - a.probability || (a.label < b.label ? -1 : a.label > b.label ? 1 : 0));
  }

  function checklistText(row) {
    if (!row.tips.length) return t("csv.no_action");
    return row.tips.map((tip) => `${t("cf." + tip.key, tip.en)} (${(tip.delta * 100).toFixed(1)} ${t("ui.pts_risk")})`).join("; ");
  }

  function flagText(row) {
    return t(row.flag === "high" ? "csv.flag_high" : row.flag === "watch" ? "csv.flag_watch" : "csv.flag_ok");
  }

  function renderTriage() {
    const tbody = byId("csv-tbody");
    const status = byId("csv-status");
    if (!tbody || !status) return;
    tbody.innerHTML = "";
    for (const row of triage.rows) {
      const tr = document.createElement("tr");
      if (row.flag === "high") tr.className = "csv-high";
      const cells = [row.label, (row.probability * 100).toFixed(1), t("csv.tier." + row.tier, row.tier), flagText(row), checklistText(row)];
      cells.forEach((text, j) => {
        const td = document.createElement("td");
        if (j === 1) td.className = "num";
        td.textContent = text; // textContent only: CSV values are never parsed as HTML
        tr.appendChild(td);
      });
      tbody.appendChild(tr);
    }
    const high = triage.rows.filter((r) => r.flag === "high").length;
    const parts = [fmt("csv.intro_loaded", { n: triage.rows.length, h: high })];
    if (triage.ignored.length) parts.push(fmt("csv.ignored_cols", { cols: triage.ignored.join(", ") }));
    if (triage.truncated) parts.push(fmt("csv.truncated", { n: MAX_CSV_ROWS }));
    if (triage.noteKey) parts.push(t(triage.noteKey));
    status.textContent = parts.join(" ");
    const dl = byId("csv-download");
    if (dl) dl.disabled = triage.rows.length === 0;
  }

  /** Error / info states without rows keep a message key so a language switch re-renders them. */
  function renderTriageStatusOnly() {
    const status = byId("csv-status");
    if (status && triage.statusKey) status.textContent = t(triage.statusKey);
  }

  /** Clears rows and the table, disables the download button and shows a keyed message. */
  function resetTriage(statusKey) {
    triage.rows = [];
    triage.ignored = [];
    triage.truncated = false;
    triage.noteKey = "";
    triage.statusKey = statusKey;
    const tbody = byId("csv-tbody");
    if (tbody) tbody.innerHTML = "";
    const dl = byId("csv-download");
    if (dl) dl.disabled = true;
    renderTriageStatusOnly();
  }

  function triageText(text, noteKey) {
    const w = weights();
    if (!w || !engine()) {
      resetTriage("csv.no_model");
      return null;
    }
    const parsed = rowsToRecords(parseCsv(text));
    if (!parsed) {
      resetTriage("csv.bad");
      return null;
    }
    triage.rows = triageRecords(parsed, w);
    triage.ignored = parsed.ignored;
    triage.truncated = parsed.truncated;
    triage.noteKey = noteKey && Object.prototype.hasOwnProperty.call(STRINGS.en, noteKey) ? noteKey : "";
    triage.statusKey = "";
    renderTriage();
    return triage;
  }

  /** Neutralizes spreadsheet formula / DDE injection, then RFC 4180-quotes the cell. */
  function guardCell(value) {
    let s = String(value === null || value === undefined ? "" : value);
    const lead = s.replace(/^[\s\u00A0]+/, "").charAt(0);
    if (FORMULA_LEADS.indexOf(s.charAt(0)) >= 0 || FORMULA_LEADS.indexOf(lead) >= 0) s = "'" + s;
    // Line breaks / tabs become spaces, so no physical line inside a cell can start with a formula lead.
    s = s.replace(/[\t\r\n]/g, " ");
    if (/[",\n]/.test(s) || s !== s.trim()) s = '"' + s.replace(/"/g, '""') + '"';
    return s;
  }

  function triageCsv(rows) {
    const header = ["csv.col_pet", "csv.col_risk", "csv.col_tier", "csv.col_flag", "csv.col_actions"].map((k) => guardCell(t(k)));
    const lines = [header.join(",")];
    for (const row of rows) {
      lines.push(
        [row.label, (row.probability * 100).toFixed(1), t("csv.tier." + row.tier, row.tier), flagText(row), checklistText(row)]
          .map(guardCell)
          .join(",")
      );
    }
    return "\uFEFF" + lines.join("\r\n") + "\r\n";
  }

  function downloadTriage() {
    if (!triage.rows.length) return null;
    const text = triageCsv(triage.rows);
    const blob = new Blob([text], { type: "text/csv;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = lang === "bm" ? "saringan_pusat_perlindungan.csv" : "shelter_triage.csv";
    a.rel = "noopener";
    document.body.appendChild(a);
    if (typeof a.click === "function") a.click();
    setTimeout(() => {
      URL.revokeObjectURL(url);
      if (a.remove) a.remove();
    }, 0);
    const status = byId("csv-status");
    if (status) status.textContent = fmt("csv.downloaded", { n: triage.rows.length });
    return text;
  }

  const SAMPLE_CSV = [
    "Name,Type,Age,Breed1,Gender,MaturitySize,FurLength,Vaccinated,Dewormed,Sterilized,Health,Quantity,Fee,VideoAmt,PhotoAmt,Description",
    'Sample Dog A,1,84,307,1,3,2,2,2,2,2,1,150,0,0,"URGENT FREE DOG"',
    'Sample Cat B,2,3,266,2,2,1,1,1,2,1,1,0,0,5,"Playful kitten, vaccinated and dewormed. Litter trained, loves people. Visit by appointment to adopt."',
    'Sample Dog C,1,36,307,2,2,1,1,1,1,1,1,0,1,4,"Gentle, house-trained dog. Vaccinated, dewormed and spayed. Contact us to arrange a visit and adopt."',
    'Sample Cat D,2,60,266,1,2,2,3,3,3,1,2,50,0,1,"Two adult cats"',
    'Sample Dog E,1,10,307,1,2,2,2,1,2,1,1,0,0,2,"Anak anjing yang manja, sudah diberi ubat cacing. Sesiapa berminat boleh hubungi kami."',
  ].join("\n");

  function handleCsvFile(file) {
    if (!file) return Promise.resolve(null);
    if (Number(file.size) > MAX_CSV_BYTES) {
      resetTriage("csv.too_big");
      return Promise.resolve(null);
    }
    const read = typeof file.text === "function"
      ? file.text()
      : new Promise((resolve, reject) => {
          const fr = new FileReader();
          fr.onload = () => resolve(String(fr.result || ""));
          fr.onerror = () => reject(fr.error);
          fr.readAsText(file);
        });
    return read.then((text) => triageText(text), () => {
      resetTriage("csv.bad");
      return null;
    });
  }

  /* --------------------------- wiring --------------------------- */

  function wire() {
    const on = (id, ev, fn) => {
      const el = byId(id);
      if (el) el.addEventListener(ev, fn);
    };
    on("lang-en", "click", () => setLanguage("en"));
    on("lang-bm", "click", () => setLanguage("bm"));
    on("bcp-input", "change", (e) => handlePickerFiles(e.target.files));
    const drop = byId("bcp-drop");
    if (drop) {
      drop.addEventListener("dragover", (e) => {
        e.preventDefault();
        drop.classList.add("bcp-drop-hover");
      });
      drop.addEventListener("dragleave", () => drop.classList.remove("bcp-drop-hover"));
      drop.addEventListener("drop", (e) => {
        e.preventDefault();
        drop.classList.remove("bcp-drop-hover");
        handlePickerFiles(e.dataTransfer && e.dataTransfer.files);
      });
      drop.addEventListener("click", () => {
        const input = byId("bcp-input");
        if (input && input.click) input.click();
      });
      drop.addEventListener("keydown", (e) => {
        if (e.key === "Enter" || e.key === " ") {
          e.preventDefault();
          const input = byId("bcp-input");
          if (input && input.click) input.click();
        }
      });
    }
    on("csv-input", "change", (e) => handleCsvFile(e.target.files && e.target.files[0]));
    on("csv-sample", "click", () => triageText(SAMPLE_CSV, "csv.sample_note"));
    on("csv-download", "click", () => downloadTriage());
    // Re-rank the picker when listing fields change (e.g. Photo Count).
    on("listing-form", "input", () => {
      if (picker.photos.length) renderPicker();
    });
    if (root.FurGoodApp && Array.isArray(root.FurGoodApp.onReady)) {
      root.FurGoodApp.onReady.push(() => {
        renderPickerStatus();
        if (picker.photos.length) renderPicker();
      });
    }
    renderPickerStatus();
  }

  const api = {
    STRINGS, UI_TEXT, FORMULA_LEADS, GATE_AUC,
    t, fmt, setLanguage, getLanguage: () => lang,
    studentStatus, studentLogit, rankCovers, parseCsv, rowsToRecords, guardCell, triageCsv,
    handlePickerFiles, handleCsvFile, triageText, downloadTriage, SAMPLE_CSV,
    state: { picker, triage },
  };
  root.FurGoodI18n = { t: (key, fallback) => (lang === "en" ? fallback : t(key, fallback)) };
  root.FurGoodV4 = api;
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  if (typeof document !== "undefined" && document.addEventListener) document.addEventListener("DOMContentLoaded", wire);
})(typeof window !== "undefined" ? window : this);
