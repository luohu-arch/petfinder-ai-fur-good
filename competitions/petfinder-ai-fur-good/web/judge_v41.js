"use strict";
/**
 * v4.1 judge add-ons (loaded after shelter_v4.js), all client-side and zero-upload:
 *
 *   8. Shelter Cost-Sensitivity Calculator: 100-10,000 pets / month, comparing
 *      $0 static edge Micro-CNN inference vs an always-on server GPU API vs a
 *      per-call cloud VLM API, with a transparent formula breakdown.
 *   9. Shelter Action Card (Save as PDF): a one-page A4 digital staff checklist
 *      for the pet in the listing form, saved as a PDF by the browser (the
 *      @media print rules in styles.css lay out exactly one A4 page). No print
 *      service, merchandise, warehousing or shipping.
 *
 * EN / BM follows the page language toggle. DOM output uses textContent and
 * createElement only. No network, no storage.
 */
(function (root) {
  const PETS_MIN = 100;
  const PETS_MAX = 10000;
  const PETS_DEFAULT = 1000;

  /*
   * Assumptions (illustrative, editable here; shown verbatim in the UI):
   * - each listed pet gets 3 photos scored twice (first draft + one re-score after edits);
   * - edge: inference on the shelter's own device from cached static model files ($0 per call);
   * - server GPU: one always-on cloud GPU instance (T4 class) at an assumed on-demand rate;
   * - cloud VLM: the low-cost multimodal tier used in src/cost_model.py
   *   (1,800 input tokens at $0.15 / 1M, 600 output tokens at $0.60 / 1M, $0.0002 per image)
   *   plus the same $5 / month lightweight backend.
   */
  const ASSUMPTIONS = Object.freeze({
    photos_per_pet: 3,
    passes_per_photo: 2,
    inferences_per_pet: 6,
    edge_hosting_usd_month: 0,
    gpu_usd_per_hour: 0.35,
    gpu_hours_month: 730,
    vlm_input_tokens: 1800,
    vlm_output_tokens: 600,
    vlm_input_usd_per_1m: 0.15,
    vlm_output_usd_per_1m: 0.6,
    vlm_image_usd: 0.0002,
    vlm_backend_usd_month: 5,
  });
  const VLM_PER_CALL =
    (ASSUMPTIONS.vlm_input_tokens / 1e6) * ASSUMPTIONS.vlm_input_usd_per_1m +
    (ASSUMPTIONS.vlm_output_tokens / 1e6) * ASSUMPTIONS.vlm_output_usd_per_1m +
    ASSUMPTIONS.vlm_image_usd;

  const STRINGS = {
    en: {
      "calc.edge": "Static browser edge bundle (v4_student deployed; Micro-CNN gate passed)",
      "calc.gpu": "Server GPU API (always-on)",
      "calc.vlm": "Cloud VLM API (per call)",
      "calc.note.ok": "{pets} pets / month = {inf} photo inferences / month.",
      "calc.note.clamped_low": "Clamped to the minimum of 100 pets / month.",
      "calc.note.clamped_high": "Clamped to the maximum of 10,000 pets / month.",
      "calc.note.invalid": "Invalid number; reset to 1,000 pets / month.",
      "calc.f.inf": "Inferences / month = {pets} pets x {photos} photos x {passes} passes = {inf}",
      "calc.f.edge": "Edge: inference runs on the shelter's own device from cached static model files, so {inf} inferences cost $0.00 / month",
      "calc.f.gpu": "Server GPU: ${rate} / hour x {hours} hours (always on, independent of volume) = {gpu} / month",
      "calc.f.vlm_call": "VLM per call: 1,800 x $0.15 / 1M + 600 x $0.60 / 1M + $0.0002 image = ${call}",
      "calc.f.vlm": "Cloud VLM: {inf} calls x ${call} + $5.00 backend = {vlm} / month",
      "calc.f.save": "At this volume the edge design saves {gpu} / month vs the GPU API and {vlm} / month vs the VLM API.",
      "card.heading": "Shelter Action Card",
      "card.untitled": "Unnamed listing",
      "card.species.1": "Dog",
      "card.species.2": "Cat",
      "card.facts": "{species} | Age {age} months | Photos {photos} | Fee MYR {fee}",
      "card.risk": "Estimated slow-adoption risk: {prob} ({tier})",
      "card.risk_none": "Estimated slow-adoption risk: not scored yet (the model is still loading).",
      "card.tier.high": "high urgency",
      "card.tier.medium": "medium urgency",
      "card.tier.low": "low urgency",
      "card.synthetic": " Synthetic demo weights: not a real estimate.",
      "card.todo.vacc": "Vaccinate, then mark Vaccinated = Yes in the listing",
      "card.todo.deworm": "Deworm, then mark Dewormed = Yes",
      "card.todo.steril": "Book spay / neuter, then mark Sterilized = Yes",
      "card.todo.health": "Vet check for the current health status and say what care is needed",
      "card.todo.photos": "Add photos: {n} now, aim for 3 or more clear, bright photos",
      "card.todo.desc": "Expand the description: {n} words now, aim for 40 or more (temperament, routine, how to adopt)",
      "card.todo.rescore": "Re-score the listing after each update and keep this card with the pet's file",
      "card.tips_none": "No model tips yet.",
      "card.footer": "Made in this browser on {date}. Nothing was uploaded. Risk and tips are model estimates, not guarantees; check every care fact before publishing.",
    },
    bm: {
      "calc.edge": "Pakej tepi pelayar statik (v4_student kini; Micro-CNN lulus get)",
      "calc.gpu": "API GPU pelayan (sentiasa hidup)",
      "calc.vlm": "API VLM awan (setiap panggilan)",
      "calc.note.ok": "{pets} haiwan sebulan = {inf} inferens foto sebulan.",
      "calc.note.clamped_low": "Dihadkan kepada minimum 100 haiwan sebulan.",
      "calc.note.clamped_high": "Dihadkan kepada maksimum 10,000 haiwan sebulan.",
      "calc.note.invalid": "Nombor tidak sah; ditetapkan semula kepada 1,000 haiwan sebulan.",
      "calc.f.inf": "Inferens sebulan = {pets} haiwan x {photos} foto x {passes} pusingan = {inf}",
      "calc.f.edge": "Tepi: inferens berjalan pada peranti pusat perlindungan daripada fail model statik dalam cache, jadi {inf} inferens berharga $0.00 sebulan",
      "calc.f.gpu": "GPU pelayan: ${rate} sejam x {hours} jam (sentiasa hidup, tidak bergantung pada jumlah) = {gpu} sebulan",
      "calc.f.vlm_call": "VLM setiap panggilan: 1,800 x $0.15 / 1J + 600 x $0.60 / 1J + $0.0002 imej = ${call}",
      "calc.f.vlm": "VLM awan: {inf} panggilan x ${call} + $5.00 pelayan = {vlm} sebulan",
      "calc.f.save": "Pada jumlah ini reka bentuk tepi menjimatkan {gpu} sebulan berbanding API GPU dan {vlm} sebulan berbanding API VLM.",
      "card.heading": "Kad Tindakan Pusat Perlindungan",
      "card.untitled": "Iklan tanpa nama",
      "card.species.1": "Anjing",
      "card.species.2": "Kucing",
      "card.facts": "{species} | Umur {age} bulan | Foto {photos} | Yuran RM {fee}",
      "card.risk": "Anggaran risiko lambat diambil: {prob} ({tier})",
      "card.risk_none": "Anggaran risiko lambat diambil: belum dinilai (model masih dimuatkan).",
      "card.tier.high": "keutamaan tinggi",
      "card.tier.medium": "keutamaan sederhana",
      "card.tier.low": "keutamaan rendah",
      "card.synthetic": " Pemberat demo sintetik: bukan anggaran sebenar.",
      "card.todo.vacc": "Beri vaksin, kemudian tandakan Divaksin = Ya dalam iklan",
      "card.todo.deworm": "Beri ubat cacing, kemudian tandakan Dinyahcacing = Ya",
      "card.todo.steril": "Tempah pemandulan, kemudian tandakan Dimandulkan = Ya",
      "card.todo.health": "Pemeriksaan doktor haiwan untuk status kesihatan semasa dan nyatakan penjagaan yang diperlukan",
      "card.todo.photos": "Tambah foto: {n} sekarang, sasarkan 3 atau lebih foto yang jelas dan terang",
      "card.todo.desc": "Panjangkan penerangan: {n} perkataan sekarang, sasarkan 40 atau lebih (perangai, rutin, cara mengambil)",
      "card.todo.rescore": "Nilai semula iklan selepas setiap kemas kini dan simpan kad ini dalam fail haiwan",
      "card.tips_none": "Belum ada cadangan model.",
      "card.footer": "Dibuat dalam pelayar ini pada {date}. Tiada apa-apa dimuat naik. Risiko dan cadangan ialah anggaran model, bukan jaminan; semak setiap fakta penjagaan sebelum diterbitkan.",
    },
  };

  const UI_TEXT = {
    "h-calc": ["8. Shelter Cost-Sensitivity Calculator (zero backend)", "8. Kalkulator Sensitiviti Kos Pusat Perlindungan (tanpa pelayan)"],
    "calc-intro": [
      "How the monthly inference bill grows with the number of pets a shelter lists. Everything is computed in this tab; the assumptions are listed under the table.",
      "Bagaimana bil inferens bulanan meningkat mengikut bilangan haiwan yang diiklankan. Semuanya dikira dalam tab ini; andaian disenaraikan di bawah jadual.",
    ],
    "lbl-calc-pets": ["Pets listed per month (100-10,000)", "Haiwan diiklankan sebulan (100-10,000)"],
    "lbl-calc-pets-input": ["Exact number", "Nombor tepat"],
    "th-calc-arch": ["Architecture", "Seni bina"],
    "th-calc-inf": ["Inference / mo", "Inferens / bulan"],
    "th-calc-fixed": ["Fixed / mo", "Tetap / bulan"],
    "th-calc-total": ["Total / mo", "Jumlah / bulan"],
    "h-calc-formula": ["Formula breakdown", "Pecahan formula"],
    "calc-disclaimer": [
      "Illustrative assumptions, not quotes: the GPU rate ($0.35 / hour) and VLM token prices are placeholders to replace with your provider's current prices. Hosting for the web page itself is excluded from all three rows. The edge row is today's in-browser v4_student scoring: the v3_cover features plus the int8 Micro-CNN student, which passed the Kaggle T4 GroupCV gate (0.6907 > 0.6895); both run on the device.",
      "Andaian ilustrasi, bukan sebut harga: kadar GPU ($0.35 sejam) dan harga token VLM ialah nilai sementara untuk diganti dengan harga semasa pembekal anda. Hos untuk halaman web itu sendiri tidak dimasukkan dalam ketiga-tiga baris. Baris tepi ialah penilaian v4_student dalam pelayar hari ini: ciri v3_cover serta pelajar Micro-CNN int8, yang lulus get GroupCV Kaggle T4 (0.6907 > 0.6895); kedua-duanya berjalan pada peranti.",
    ],
    "h-action": ["9. Shelter Action Card (Save as PDF)", "9. Kad Tindakan Perlindungan (Simpan sebagai PDF)"],
    "action-intro": [
      "A one-page A4 digital staff checklist for the pet in the listing form, built in this tab from the form and the model's tips and saved as a PDF by this browser. Nothing is uploaded; no print service, merchandise, warehousing or shipping is involved.",
      "Senarai semak digital A4 satu muka surat untuk kakitangan bagi haiwan dalam borang iklan, dibina dalam tab ini daripada borang dan cadangan model dan disimpan sebagai PDF oleh pelayar ini. Tiada apa-apa dimuat naik; tiada perkhidmatan cetakan, barangan, pergudangan atau penghantaran.",
    ],
    "action-build": ["Refresh card from form", "Muat semula kad daripada borang"],
    "action-save-pdf": ["Save as PDF", "Simpan sebagai PDF"],
    "ac-h-todo": ["Care and listing to-do", "Tugasan penjagaan dan iklan"],
    "ac-h-tips": ["Top model-ranked improvements", "Penambahbaikan utama mengikut model"],
  };

  let lang = "en";

  function t(key) {
    const table = STRINGS[lang] || STRINGS.en;
    return Object.prototype.hasOwnProperty.call(table, key) ? table[key] : STRINGS.en[key] || key;
  }

  function fmt(key, vars) {
    return String(t(key)).replace(/\{(\w+)\}/g, (_m, k) => (vars && vars[k] !== undefined ? String(vars[k]) : ""));
  }

  function byId(id) {
    return typeof document !== "undefined" ? document.getElementById(id) : null;
  }

  function usd(v) {
    return "$" + Number(v).toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  }

  function int(v) {
    return Number(v).toLocaleString("en-US");
  }

  /** Parses a pets/month value: plain decimal only, rounded, clamped to [100, 10000]. */
  function clampPets(raw) {
    const s = raw === null || raw === undefined ? "" : String(raw).trim();
    if (!/^-?\d+(\.\d+)?$/.test(s)) return { value: PETS_DEFAULT, note: "invalid" };
    const n = Math.round(Number(s));
    if (!Number.isFinite(n)) return { value: PETS_DEFAULT, note: "invalid" };
    if (n < PETS_MIN) return { value: PETS_MIN, note: "clamped_low" };
    if (n > PETS_MAX) return { value: PETS_MAX, note: "clamped_high" };
    return { value: n, note: null };
  }

  /** Pure cost model for one pets/month value (already clamped or clamped here). */
  function computeCosts(pets) {
    const p = clampPets(pets).value;
    const inferences = p * ASSUMPTIONS.inferences_per_pet;
    const gpuFixed = ASSUMPTIONS.gpu_usd_per_hour * ASSUMPTIONS.gpu_hours_month;
    const vlmInference = inferences * VLM_PER_CALL;
    return {
      pets: p,
      inferences,
      assumptions: Object.assign({ vlm_usd_per_call: VLM_PER_CALL }, ASSUMPTIONS),
      edge: { inference: 0, fixed: ASSUMPTIONS.edge_hosting_usd_month, total: 0 + ASSUMPTIONS.edge_hosting_usd_month },
      gpu: { inference: 0, fixed: gpuFixed, total: gpuFixed },
      vlm: { inference: vlmInference, fixed: ASSUMPTIONS.vlm_backend_usd_month, total: vlmInference + ASSUMPTIONS.vlm_backend_usd_month },
    };
  }

  function el(tag, text, cls) {
    const node = document.createElement(tag);
    if (text !== undefined) node.textContent = text;
    if (cls) node.className = cls;
    return node;
  }

  /* --------------------------- calculator --------------------------- */

  const calc = { pets: PETS_DEFAULT, note: null };

  function setPets(raw) {
    const r = clampPets(raw);
    calc.pets = r.value;
    calc.note = r.note;
    renderCalc();
  }

  function renderCalc() {
    const c = computeCosts(calc.pets);
    const range = byId("calc-pets-range");
    const input = byId("calc-pets-input");
    if (range) range.value = String(c.pets);
    if (input) input.value = String(c.pets);
    const note = byId("calc-note");
    if (note) {
      const ok = fmt("calc.note.ok", { pets: int(c.pets), inf: int(c.inferences) });
      note.textContent = calc.note ? t("calc.note." + calc.note) + " " + ok : ok;
    }
    const tbody = byId("calc-tbody");
    if (tbody) {
      const rows = [["calc.edge", c.edge, "calc-row-best"], ["calc.gpu", c.gpu, ""], ["calc.vlm", c.vlm, ""]];
      tbody.replaceChildren(
        ...rows.map(([key, v, cls]) => {
          const tr = el("tr", undefined, cls || undefined);
          tr.appendChild(el("td", t(key)));
          tr.appendChild(el("td", usd(v.inference), "num"));
          tr.appendChild(el("td", usd(v.fixed), "num"));
          tr.appendChild(el("td", usd(v.total), "num"));
          return tr;
        })
      );
    }
    const list = byId("calc-formula");
    if (list) {
      const call = VLM_PER_CALL.toFixed(5);
      const lines = [
        fmt("calc.f.inf", { pets: int(c.pets), photos: ASSUMPTIONS.photos_per_pet, passes: ASSUMPTIONS.passes_per_photo, inf: int(c.inferences) }),
        fmt("calc.f.edge", { inf: int(c.inferences) }),
        fmt("calc.f.gpu", { rate: ASSUMPTIONS.gpu_usd_per_hour.toFixed(2), hours: ASSUMPTIONS.gpu_hours_month, gpu: usd(c.gpu.total) }),
        fmt("calc.f.vlm_call", { call }),
        fmt("calc.f.vlm", { inf: int(c.inferences), call, vlm: usd(c.vlm.total) }),
        fmt("calc.f.save", { gpu: usd(c.gpu.total - c.edge.total), vlm: usd(c.vlm.total - c.edge.total) }),
      ];
      list.replaceChildren(...lines.map((s) => el("li", s)));
    }
  }

  /* --------------------------- action card --------------------------- */

  function val(id) {
    const node = byId(id);
    return node && node.value !== undefined ? String(node.value) : "";
  }

  function clip(s, n) {
    s = String(s || "").replace(/\s+/g, " ").trim();
    return s.length > n ? s.slice(0, n - 1) + "\u2026" : s;
  }

  function wordCount(s) {
    return String(s || "").split(/\s+/).filter(Boolean).length;
  }

  /** Localized tier from the badge's tier-high / tier-medium / tier-low class; falls back to its text. */
  function tierLabel(tierEl) {
    if (!tierEl) return "";
    const k = ["high", "medium", "low"].find((x) => tierEl.classList && tierEl.classList.contains("tier-" + x));
    return k ? t("card.tier." + k) : clip(tierEl.textContent, 30);
  }

  function cardModel() {
    const photos = Math.max(0, Math.round(Number(val("pet-photos")) || 0));
    const desc = val("pet-desc");
    const todo = [];
    if (val("pet-vaccinated") !== "1") todo.push(t("card.todo.vacc"));
    if (val("pet-dewormed") !== "1") todo.push(t("card.todo.deworm"));
    if (val("pet-sterilized") !== "1") todo.push(t("card.todo.steril"));
    if (val("pet-health") === "2" || val("pet-health") === "3") todo.push(t("card.todo.health"));
    if (photos < 3) todo.push(fmt("card.todo.photos", { n: photos }));
    if (wordCount(desc) < 40) todo.push(fmt("card.todo.desc", { n: wordCount(desc) }));
    todo.push(t("card.todo.rescore"));

    const probEl = byId("score-prob");
    const tierEl = byId("score-tier");
    const prob = probEl ? String(probEl.textContent || "").trim() : "";
    let risk = /\d/.test(prob)
      ? fmt("card.risk", { prob: clip(prob, 12), tier: tierLabel(tierEl) })
      : t("card.risk_none");
    const banner = byId("synthetic-banner");
    if (banner && banner.classList && !banner.classList.contains("hidden") && /\d/.test(prob)) risk += t("card.synthetic");

    const tipsList = byId("tips-list");
    const tips = tipsList && tipsList.children ? Array.from(tipsList.children).slice(0, 3).map((li) => clip(li.textContent, 220)).filter(Boolean) : [];

    const typ = val("pet-type");
    return {
      title: clip(val("pet-label"), 60) || t("card.untitled"),
      facts: fmt("card.facts", {
        species: t("card.species." + (typ === "2" ? "2" : "1")),
        age: clip(val("pet-age"), 4),
        photos,
        fee: clip(val("pet-fee"), 6),
      }),
      risk,
      todo,
      tips,
      date: new Date().toISOString().slice(0, 10),
    };
  }

  function renderCard() {
    const m = cardModel();
    const set = (id, text) => {
      const node = byId(id);
      if (node) node.textContent = text;
    };
    set("ac-heading", t("card.heading"));
    set("ac-title", m.title);
    set("ac-facts", m.facts);
    set("ac-risk", m.risk);
    set("ac-date", m.date);
    const todo = byId("ac-todo");
    if (todo) todo.replaceChildren(...m.todo.map((s) => el("li", s)));
    const tips = byId("ac-tips");
    if (tips) tips.replaceChildren(...(m.tips.length ? m.tips : [t("card.tips_none")]).map((s) => el("li", s)));
    set("ac-footer", fmt("card.footer", { date: m.date }));
    return m;
  }

  /** Opens the browser's Save as PDF dialog (window.print is the only browser API for it). */
  function savePdfCard() {
    renderCard();
    if (typeof root.print === "function") root.print();
  }

  /* --------------------------- language + wiring --------------------------- */

  function setLanguage(next) {
    lang = next === "bm" ? "bm" : "en";
    for (const id of Object.keys(UI_TEXT)) {
      const node = byId(id);
      if (node) node.textContent = UI_TEXT[id][lang === "bm" ? 1 : 0];
    }
    renderCalc();
    renderCard();
    return lang;
  }

  function wire() {
    const on = (id, ev, fn) => {
      const node = byId(id);
      if (node) node.addEventListener(ev, fn);
    };
    // shelter_v4.js registers its handlers first, so the main app has already
    // switched language (and re-rendered its tips) when these run.
    on("lang-en", "click", () => setLanguage("en"));
    on("lang-bm", "click", () => setLanguage("bm"));
    on("calc-pets-range", "input", (e) => setPets(e.target.value));
    on("calc-pets-input", "change", (e) => setPets(e.target.value));
    on("action-build", "click", () => renderCard());
    on("action-save-pdf", "click", () => savePdfCard());
    on("listing-form", "input", () => renderCard());
    for (const id of ["preset-urgent", "preset-strong", "preset-senior"]) on(id, "click", () => renderCard());
    if (root.FurGoodApp && Array.isArray(root.FurGoodApp.onReady)) root.FurGoodApp.onReady.push(() => renderCard());
    // N2: the main-form photo upload scores asynchronously; refresh the card preview when it finishes.
    if (root.FurGoodApp && Array.isArray(root.FurGoodApp.onPhotoScored)) root.FurGoodApp.onPhotoScored.push(() => renderCard());
    const v4 = root.FurGoodV4;
    if (v4 && typeof v4.getLanguage === "function") lang = v4.getLanguage();
    setLanguage(lang);
  }

  const api = { STRINGS, UI_TEXT, ASSUMPTIONS, VLM_PER_CALL, PETS_MIN, PETS_MAX, clampPets, computeCosts, cardModel, renderCard, setLanguage, setPets };
  root.FurGoodV41 = api;
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  if (typeof document !== "undefined" && document.addEventListener) document.addEventListener("DOMContentLoaded", wire);
})(typeof window !== "undefined" ? window : this);
