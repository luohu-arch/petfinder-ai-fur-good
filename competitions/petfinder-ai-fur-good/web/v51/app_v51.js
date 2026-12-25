/**
 * AI Fur Good v5.1 app shell (served at /v51/). Same 4-tab IA as v5, re-using the sealed v5 modules from
 * ../v5/ unchanged, plus the Item 370 v5.1 kit (urgent rescue bands, campaign tier drafts, 307 breeds,
 * similar-text Worker, reliability plot, compare slider, impact ledger) on the Item 363 four-head bundle.
 * Pure helpers are exported for Node tests; DOM wiring runs only on the v5.1 page (marker #urgent-alert).
 * Zero network besides the same-origin bundle fetch (CSP connect-src 'self'); no innerHTML anywhere.
 */
import * as I18N from "../v5/i18n_v5.js";
import { STATES, stateName, stateNameByLabel } from "../v5/i18n_v5_app.js";
import * as CE from "../v5/canvas_enhancer.js";
import * as PS from "../v5/poster_studio.js";
import * as RM from "../v5/rm_campaigns_simhash.js";
import * as E51 from "./v51_engine.js";
import { trV51 } from "./i18n_v51_app.js";
import * as UR from "./urgent_rescue_tier.js";
import * as SH from "./simhash_lsh_v51.js";
import * as BR from "./breeds_v51.js";
import * as RP from "./reliability_plot_and_slider.js";
import * as LG from "./ledger_v51.js";

const ENG = E51.ENG;
export const VERSION = "5.1";
export const BUNDLE_URL = "../data/model_weights_v51.json";
export const COST = Object.freeze({ cdn_usd_per_1k_mau: "$0.0847", pages_usd: "$0" });
export const CAMPAIGN_RULES = "C1–C7";
export const DUP_LINE_CAP = 50;
export const COLOUR_KEYS = Object.freeze([
  [1, "v5.c_black"], [2, "v5.c_brown"], [3, "v5.c_golden"], [4, "v5.c_yellow"], [5, "v5.c_cream"], [6, "v5.c_gray"], [7, "v5.c_white"],
]);
export const YN_KEYS = Object.freeze([[1, "v5.opt_yes"], [2, "v5.opt_no"], [3, "v5.opt_unsure"]]);
export const BENCH_ROWS_V5 = Object.freeze([
  ["v5.st_teacher", E51.VERIFIED_METRICS_V51.ge3_teacher],
  ["v5.st_student", E51.VERIFIED_METRICS_V51.ge3_batch],
  ["v5.st_listing", E51.VERIFIED_METRICS_V51.ge3_listing],
]);

export const SAMPLE_LISTING = Object.freeze({
  Type: "2", Age: "3", Gender: "2", Breed1: "266", Breed2: "0", Color1: "1", Color2: "7", Color3: "0",
  MaturitySize: "2", FurLength: "1", Vaccinated: "2", Dewormed: "1", Sterilized: "2", Health: "1",
  Quantity: "1", Fee: "0", State: "41326", VideoAmt: "0", PhotoAmt: "1",
  Description: "Comel kitten looking for a home. Very manja and playful, already dewormed. 小猫很亲人。",
});

/** Synthetic adult dog with a thin listing (demo of the R2/R3 urgent rescue alert; not a real pet). */
export const URGENT_SAMPLE = Object.freeze({
  Type: "1", Age: "36", Gender: "1", Breed1: "307", Breed2: "0", Color1: "1", Color2: "0", Color3: "0",
  MaturitySize: "3", FurLength: "1", Vaccinated: "2", Dewormed: "2", Sterilized: "2", Health: "1",
  Quantity: "1", Fee: "0", State: "41326", VideoAmt: "0", PhotoAmt: "1",
  Description: "Dog for adoption.",
});

/** Display band on P(wait > 1 month); same thresholds as v5. */
export function riskBand(prob) {
  if (prob < 0.4) return "low";
  if (prob < 0.6) return "med";
  return "high";
}

function n0(v) {
  const x = ENG.strictNumber(v);
  return x === null ? 0 : x;
}

export function pct(p) {
  return (Math.round(p * 1000) / 10).toFixed(1);
}

const FULLER_TEXT =
  " Friendly, playful and gentle. Vaccinated and dewormed, litter trained, healthy and ready for a forever home. Call or WhatsApp to arrange a visit.";

/** Counterfactual edits, each re-scored by the real listing-only heads (same edits as v5). */
export const TIP_EDITS = Object.freeze([
  ["v5.tip_photos", (r) => ({ ...r, PhotoAmt: String(n0(r.PhotoAmt) + 3) })],
  ["v5.tip_video", (r) => (n0(r.VideoAmt) > 0 ? null : { ...r, VideoAmt: "1" })],
  ["v5.tip_vacc", (r) => (String(r.Vaccinated) === "1" ? null : { ...r, Vaccinated: "1" })],
  ["v5.tip_ster", (r) => (String(r.Sterilized) === "1" ? null : { ...r, Sterilized: "1" })],
  ["v5.tip_fee", (r) => (n0(r.Fee) > 0 ? { ...r, Fee: "0" } : null)],
  ["v5.tip_desc", (r) => ((String(r.Description || "").match(/\S+/g) || []).length < 40 ? { ...r, Description: String(r.Description || "") + FULLER_TEXT } : null)],
]);

/** Tips that lower the 100+ day estimate (falls back to the over-a-month estimate order on ties). */
export function whatIfTipsV51(record, bundle) {
  const base = E51.scoreListingV51(record, bundle);
  const out = [];
  for (const [key, edit] of TIP_EDITS) {
    const next = edit(record);
    if (!next) continue;
    const s = E51.scoreListingV51(next, bundle);
    if (s.p100 < base.p100 - 1e-6 || s.p30 < base.p30 - 1e-6) {
      out.push({ key, before: base.p100, after: s.p100, before30: base.p30, after30: s.p30, delta: s.p100 - base.p100, delta30: s.p30 - base.p30 });
    }
  }
  return out.sort((a, b) => a.delta - b.delta || a.delta30 - b.delta30);
}

/** Two-line listing card + band chip + optional alert (kit `listingCardModel`). */
export function listingModel(record, bundle) {
  const s = E51.scoreListingV51(record, bundle);
  return { ...s, card: UR.listingCardModel(s.p30, s.p100), band: UR.bandFor(s.p100) };
}

/** Draft campaign for a band (null for R0) and its v5 C1–C7 validation. */
export function draftFor(band, record, today) {
  const c = UR.suggestTier(band, record, { today });
  if (c === null) return { campaign: null, card: null, check: null };
  return { campaign: c, card: UR.tierCardModel(c), check: RM.validateCampaign(c, { today }) };
}

/** 12 synthetic rows across 3 demo shelters (no real IDs, no real text); 2 rows reuse a template. */
export function syntheticBatchRows() {
  const descs = [
    "Puppy for adoption. Vaccinated, dewormed. Call to adopt.",
    "Very manja kitten, sudah vaksin dan mandul. Hubungi saya.",
    "",
    "Senior dog, gentle and calm, needs a quiet home. Spayed and healthy.",
    "小猫很可爱，已驱虫，已打疫苗。",
    "Found on the street, please help. Urgent!",
  ];
  const rows = [];
  for (let i = 0; i < 12; i += 1) {
    const cat = i % 2 === 1;
    rows.push({
      Type: cat ? "2" : "1", Age: String([2, 3, 12, 60, 4, 24][i % 6]), Gender: String(1 + (i % 3)),
      Breed1: cat ? "266" : "307", Breed2: "0", Color1: String(1 + (i % 7)), Color2: String(i % 3 === 0 ? 0 : 7), Color3: "0",
      MaturitySize: "2", FurLength: String(1 + (i % 2)), Vaccinated: String(1 + (i % 3)), Dewormed: String(1 + ((i + 1) % 3)),
      Sterilized: String(1 + ((i + 2) % 3)), Health: "1", Quantity: String(i === 7 ? 3 : 1), Fee: String(i % 4 === 0 ? 50 : 0),
      State: String([41326, 41401, 41327][i % 3]), VideoAmt: String(i === 5 ? 1 : 0), PhotoAmt: String([0, 1, 3, 5, 2, 8][i % 6]),
      RescuerID: `demo-shelter-${"abc"[i % 3]}`, Description: descs[i % 6],
    });
  }
  return rows;
}

/** Score + rank rows: priority by P(100+ days) (shelter-aware), then P(> 1 month). Never keeps IDs or text. */
export function triageV51(records, bundle) {
  const sc = E51.scoreBatchV51(records, bundle);
  const rows = records.map((r, i) => ({
    row: i + 1,
    type: String(r.Type) === "2" ? "cat" : "dog",
    age: n0(r.Age),
    prob: sc[i].p30,
    probListing: sc[i].p30Listing,
    band: riskBand(sc[i].p30),
    p100: sc[i].p100,
    band100: UR.bandFor(sc[i].p100).band,
    dupGroup: 0,
  }));
  rows.sort((a, b) => b.p100 - a.p100 || b.prob - a.prob || a.row - b.row);
  rows.forEach((r, k) => {
    r.rank = k + 1;
  });
  return rows;
}

export const CSV_COLUMNS_V51 = Object.freeze(["priority", "row", "type", "age_months", "p_slow_shelter_aware", "p_slow_listing_only", "band", "p_100d", "band_100d", "dup_group"]);

/** Ranked CSV: row numbers, scores, bands and dup_group only (batchRowV51 drops RescuerID / PetID). */
export function rankedCsvV51(rows) {
  const lines = [CSV_COLUMNS_V51.join(",")];
  for (const r of rows) {
    const o = UR.batchRowV51({ priority: r.rank, row: r.row, type: r.type, age_months: r.age, p_slow_shelter_aware: r.prob.toFixed(4), p_slow_listing_only: r.probListing.toFixed(4), band: r.band }, r.p100);
    o.dup_group = r.dupGroup || 0;
    lines.push(CSV_COLUMNS_V51.map((c) => LG.csvCell(o[c])).join(","));
  }
  return lines.join("\n") + "\n";
}

/** Apply a labelPairs dupGroup (indexed by 0-based input row) onto ranked rows. */
export function applyDupGroups(rows, dupGroup) {
  for (const r of rows) r.dupGroup = dupGroup && r.row - 1 < dupGroup.length ? dupGroup[r.row - 1] : 0;
  return rows;
}

/** Deterministic synthetic listing texts (same generator as the Item 370 kit's 15k perf test, seed 61). */
const SYL = ["ka", "lo", "mi", "ta", "ne", "ru", "so", "pa", "di", "ve", "go", "hu", "be", "ri", "ya", "zu", "an", "ing", "ter", "cat", "dog", "pup", "kit", "sha", "mel"];
export function syntheticTexts(n = 15000, seed = 61) {
  const rv = SH.mulberry32(7);
  const voc = new Set();
  while (voc.size < 2500) {
    let w = "";
    const k = 1 + Math.floor(rv() * 3);
    for (let i = 0; i < k; i++) w += SYL[Math.floor(rv() * SYL.length)];
    voc.add(w);
  }
  const VOC = [...voc];
  const r = SH.mulberry32(seed);
  return Array.from({ length: n }, () => {
    const m = 20 + Math.floor(r() * 80);
    const w = [];
    for (let i = 0; i < m; i++) w.push(VOC[Math.floor(r() * VOC.length)]);
    return w.join(" ") + ".";
  });
}

export function median(a) {
  const s = [...a].sort((x, y) => x - y);
  return s.length % 2 ? s[(s.length - 1) / 2] : (s[s.length / 2 - 1] + s[s.length / 2]) / 2;
}

export function p95(a) {
  const s = [...a].sort((x, y) => x - y);
  return s[Math.min(s.length - 1, Math.ceil(0.95 * s.length) - 1)];
}

export function speciesLabel(type, locale) {
  return trV51(locale, type === "cat" ? "v5.opt_cat" : "v5.opt_dog");
}

export function posterData(record, { name = "Comot", shelterName = "Demo Shelter A" } = {}) {
  const g = String(record.Gender);
  const c = RM.DEMO_CAMPAIGNS[0];
  return {
    name,
    ageMonths: n0(record.Age),
    sex: g === "1" ? "m" : g === "2" ? "f" : undefined,
    vaccinated: String(record.Vaccinated) === "1",
    neutered: String(record.Sterilized) === "1",
    shelterName,
    qrUrl: "",
    campaign: { tier: c.tier, goal_sen: c.goal_sen, raised_sen: c.raised_sen, data_provenance: c.data_provenance },
  };
}

export function loadErrorKey(err) {
  const m = String((err && err.message) || err || "");
  if (/integrity/i.test(m)) return "v5.err_integrity";
  if (/^HTTP\b|fetch|network/i.test(m)) return "v5.err_network";
  return "v5.err_integrity";
}

/* =============================== DOM wiring =============================== */

function boot(doc, win) {
  const $ = (id) => doc.getElementById(id);
  const storage = I18N.getBrowserStorage(win) || I18N.createMemoryStorage();
  const init = I18N.resolveInitialLocale({ search: win.location.search, storage, languages: win.navigator.languages || [] });
  const state = {
    locale: init.locale,
    bundle: null,
    dupIndex: RM.createDuplicateIndex(),
    listingSeq: 0,
    lastListing: null,
    lastDup: null,
    draft: null,
    urgentPoster: false,
    pledges: RM.createDemoPledgeStore(),
    batchRows: null,
    batchMs: 0,
    dupResult: null,
    photo: null,
    crop: null,
    worker: null,
    dupWorker: null,
    msgId: 0,
    pending: new Map(),
    dupPending: new Map(),
    posters: [],
    status: {},
    loadErrorKey: null,
    batchErrKey: null,
    shelterTouched: false,
    ledger: LG.demoLedger(),
  };
  const t = (key, vars) => trV51(state.locale, key, vars);
  function setStatus(id, parts) {
    state.status[id] = parts;
    $(id).textContent = parts.map(([k, v]) => t(k, v)).join(" ");
  }
  const el = (tag, cls, text) => {
    const e = doc.createElement(tag);
    if (cls) e.className = cls;
    if (text !== undefined) e.textContent = text;
    return e;
  };
  const today = () => new Date().toISOString().slice(0, 10);

  /* ---------- selects ---------- */
  for (const sel of doc.querySelectorAll(".colour-select")) {
    if (sel.dataset.allowNone === "1") {
      const o = el("option");
      o.value = "0";
      o.setAttribute("data-i18n", "v5.c_none");
      sel.appendChild(o);
    }
    for (const [v, key] of COLOUR_KEYS) {
      const o = el("option");
      o.value = String(v);
      o.setAttribute("data-i18n", key);
      sel.appendChild(o);
    }
  }
  for (const sel of doc.querySelectorAll("select.yn")) {
    for (const [v, key] of YN_KEYS) {
      const o = el("option");
      o.value = String(v);
      o.setAttribute("data-i18n", key);
      sel.appendChild(o);
    }
    sel.value = "3";
  }
  function fillStates() {
    const sel = $("state-select");
    const keep = sel.value || "41326";
    sel.textContent = "";
    for (const [code] of STATES) {
      const o = el("option", null, stateName(code, state.locale));
      o.value = String(code);
      sel.appendChild(o);
    }
    sel.value = keep;
  }
  /** Breed select: Mixed/Domestic + top-30 localised, then the rest in an optgroup with lang="en". */
  function fillBreeds(preferred) {
    const sel = $("breed-select");
    const type = $("listing-form").elements.Type.value === "2" ? 2 : 1;
    const keep = preferred !== undefined ? String(preferred) : sel.value;
    const opts = BR.breedOptions(type, state.locale, { query: $("breed-filter").value || "" });
    sel.textContent = "";
    const values = [];
    for (const g of opts.groups) {
      if (!g.options.length) continue;
      let parent = sel;
      if (g.key) {
        parent = el("optgroup");
        parent.label = t(g.key);
        sel.appendChild(parent);
      }
      for (const o of g.options) {
        const op = el("option", null, o.text);
        op.value = String(o.value);
        if (o.lang && o.lang !== state.locale) op.lang = o.lang;
        parent.appendChild(op);
        values.push(String(o.value));
      }
    }
    if (values.includes(keep)) sel.value = keep;
    else if (values.length) sel.value = values[0];
  }
  $("listing-form").elements.Type.addEventListener("change", () => fillBreeds());
  $("breed-filter").addEventListener("input", () => fillBreeds());

  /* ---------- i18n ---------- */
  function applyDom() {
    doc.documentElement.lang = I18N.LOCALE_META[state.locale].htmlLang;
    for (const node of doc.querySelectorAll("[data-i18n]")) node.textContent = t(node.getAttribute("data-i18n"));
    for (const node of doc.querySelectorAll("[data-i18n-attr]")) {
      for (const pair of String(node.getAttribute("data-i18n-attr")).split(";")) {
        const i = pair.indexOf(":");
        if (i <= 0) continue;
        const attr = pair.slice(0, i).trim();
        if (/^on/i.test(attr) || attr === "style" || attr === "src" || attr === "href") continue;
        node.setAttribute(attr, t(pair.slice(i + 1).trim()));
      }
    }
    for (const code of I18N.LOCALES) {
      const b = $(I18N.LOCALE_META[code].buttonId);
      if (b) b.setAttribute("aria-pressed", code === state.locale ? "true" : "false");
    }
    $("version-badge").textContent = t("v51a.version_badge", { ver: VERSION });
    $("v5-link").textContent = t("v51a.v5_link", { ver: "v5" });
    fillStates();
    fillBreeds();
    renderModelStatus();
    renderImpact();
    renderDraft();
    renderLedger();
    renderBench();
    if (state.lastListing) renderListing(state.lastListing.record, false);
    if (state.batchRows) renderBatch();
    if (state.dupResult) renderDup();
    if (!state.shelterTouched) $("poster-shelter").value = t("v5.default_shelter");
    for (const [id, parts] of Object.entries(state.status)) setStatus(id, parts);
    if (state.posters.length > 0) renderPosters();
    if (state.slider) $("compare-canvas").setAttribute("aria-label", t("v51.slider_label"));
    renderWorkerStatus();
  }
  function setLocale(code) {
    const next = I18N.normalizeLocale(code);
    if (!next) return;
    state.locale = next;
    I18N.writeStoredLocale(storage, next);
    applyDom();
    $("lang-status").textContent = t("lang.switched");
  }
  $("lang-en").addEventListener("click", () => setLocale("en"));
  $("lang-bm").addEventListener("click", () => setLocale("ms"));
  $("lang-zh").addEventListener("click", () => setLocale("zh-Hans"));

  /* ---------- tabs ---------- */
  const tabs = [...doc.querySelectorAll('[role="tab"]')];
  function selectTab(tab) {
    for (const x of tabs) {
      const on = x === tab;
      x.setAttribute("aria-selected", on ? "true" : "false");
      x.tabIndex = on ? 0 : -1;
      $(x.getAttribute("aria-controls")).hidden = !on;
    }
  }
  tabs.forEach((tab, i) => {
    tab.addEventListener("click", () => selectTab(tab));
    tab.addEventListener("keydown", (e) => {
      const d = e.key === "ArrowRight" ? 1 : e.key === "ArrowLeft" ? -1 : 0;
      if (!d) return;
      const next = tabs[(i + d + tabs.length) % tabs.length];
      selectTab(next);
      next.focus();
    });
  });
  if (/[?&]tab=(listing|studio|impact|batch)\b/.test(win.location.search)) {
    selectTab($("tab-" + /[?&]tab=(\w+)/.exec(win.location.search)[1]));
  }

  /* ---------- model ---------- */
  let integrity = null;
  function renderModelStatus() {
    const s = $("model-status");
    if (state.loadErrorKey) s.textContent = t("v5.load_error", { msg: t(state.loadErrorKey) });
    else if (!state.bundle) s.textContent = t("v5.loading");
    else s.textContent = t("v5.integrity_ok", { hash: (integrity || E51.SEALED_BUNDLE_V51_SHA256).slice(0, 12) });
    s.classList.toggle("ok", !!state.bundle);
  }
  async function loadBundle() {
    try {
      const res = await win.fetch(BUNDLE_URL, { credentials: "same-origin", cache: "force-cache" });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const buf = await res.arrayBuffer();
      if (win.crypto && win.crypto.subtle) {
        const dig = new Uint8Array(await win.crypto.subtle.digest("SHA-256", buf));
        integrity = [...dig].map((b) => b.toString(16).padStart(2, "0")).join("");
        if (integrity !== E51.SEALED_BUNDLE_V51_SHA256) throw new Error("integrity mismatch");
      }
      const bundle = JSON.parse(new TextDecoder("utf-8").decode(buf));
      E51.validateBundleV51(bundle);
      state.bundle = bundle;
    } catch (e) {
      state.loadErrorKey = loadErrorKey(e);
    }
    renderModelStatus();
    doc.documentElement.dataset.modelReady = state.bundle ? "1" : "0";
  }

  /* ---------- 1. single listing ---------- */
  function collectForm() {
    const fd = new win.FormData($("listing-form"));
    const rec = {};
    for (const [k, v] of fd.entries()) rec[k] = String(v).trim();
    rec.Breed2 = "0";
    rec.Color3 = "0";
    rec.Description = String(fd.get("Description") || "");
    return rec;
  }
  function fillForm(rec) {
    const f = $("listing-form");
    $("breed-filter").value = "";
    for (const [k, v] of Object.entries(rec)) if (f.elements[k] && k !== "Breed1") f.elements[k].value = v;
    fillBreeds(rec.Breed1);
  }
  function renderListing(record, fresh) {
    if (!state.bundle) return;
    const m = listingModel(record, state.bundle);
    const band = riskBand(m.p30);
    $("listing-result").classList.remove("hidden");
    $("risk-fill").style.setProperty("--pct", `${pct(m.p30)}%`);
    $("risk-fill").dataset.band = band;
    $("risk-prob").textContent = t(m.card.lines[0].key, m.card.lines[0].vars);
    $("risk-band").textContent = t("v5.result_band", { band: t(`score.band_${band}`) });
    $("p100-line").textContent = t(m.card.lines[1].key, m.card.lines[1].vars);
    const chip = $("band-chip");
    chip.textContent = `${m.band.band} · ${t(m.card.chip.key)}`;
    chip.dataset.ui = m.card.chip.ui;
    chip.dataset.band = m.band.band;
    $("band-near").textContent = m.card.chip.nearKeys.length ? m.card.chip.nearKeys.map((k) => t(k)).join(" / ") : "";
    const alert = $("urgent-alert");
    const wasHidden = alert.classList.contains("hidden");
    alert.classList.toggle("hidden", !m.card.alert);
    alert.dataset.ui = m.card.chip.ui;
    alert.dataset.band = m.band.band;
    if (m.card.alert && (fresh || wasHidden)) $("alert-live").textContent = `${t("v51.alert_title")}: ${t(m.card.chip.key)}`;
    if (!m.card.alert) $("alert-live").textContent = "";
    $("risk-model").textContent = t("v51a.result_model", {
      size: E51.BUNDLE_V51_SIZE_LABEL,
      auc30: E51.VERIFIED_METRICS_V51.ge3_listing.toFixed(4),
      auc100: E51.VERIFIED_METRICS_V51.eq4_listing.auc.toFixed(4),
    });
    const list = $("whatif-list");
    list.textContent = "";
    const tips = whatIfTipsV51(record, state.bundle);
    if (!tips.length) list.appendChild(el("li", "muted", t("v5.whatif_none")));
    for (const tip of tips.slice(0, 3)) {
      list.appendChild(el("li", null, `${t(tip.key)}: ${pct(tip.before)}% → ${pct(tip.after)}% (100+) · ${pct(tip.before30)}% → ${pct(tip.after30)}%`));
    }
    if (fresh) {
      state.listingSeq += 1;
      state.lastDup = state.dupIndex.add(String(state.listingSeq), record.Description);
    }
    const d = state.lastDup;
    $("dup-status").textContent = d && d.duplicate ? t("v5.dup_hit", { id: d.matches[0].id, d: d.matches[0].distance }) : t("v5.dup_ok");
    state.lastListing = { record, band: m.band.band };
    doc.documentElement.dataset.listingBand = m.band.band;
  }
  $("listing-form").addEventListener("submit", (e) => {
    e.preventDefault();
    renderListing(collectForm(), true);
  });
  $("sample-listing").addEventListener("click", () => {
    fillForm(/[?&]sample=urgent\b/.test(win.location.search) ? URGENT_SAMPLE : SAMPLE_LISTING);
    renderListing(collectForm(), true);
  });
  $("act-fix").addEventListener("click", () => {
    $("whatif-title").focus();
  });
  $("act-poster").addEventListener("click", () => {
    state.urgentPoster = true;
    $("urgent-poster-badge").classList.remove("hidden");
    selectTab($("tab-studio"));
    $("render-posters").focus();
  });
  $("act-campaign").addEventListener("click", () => {
    if (!state.lastListing) return;
    state.draft = draftFor(state.lastListing.band, state.lastListing.record, today());
    renderDraft();
    selectTab($("tab-impact"));
    $("draft-card").scrollIntoView({ block: "nearest" });
  });

  /* ---------- 2. photo & poster studio ---------- */
  state.worker = CE.createEnhancerWorker(win);
  if (state.worker) {
    state.worker.onmessage = (ev) => {
      const cb = state.pending.get(ev.data && ev.data.id);
      if (cb) {
        state.pending.delete(ev.data.id);
        cb(ev.data);
      }
    };
    state.worker.onerror = () => {
      state.worker = null;
      renderWorkerStatus();
    };
  }
  function renderWorkerStatus() {
    $("worker-status").textContent = t(state.worker ? "v5.worker_on" : "v5.worker_off");
    $("dup-worker-status").textContent = t(state.dupWorker ? "v51a.dup_worker_on" : "v51a.dup_worker_off");
  }
  function runOp(msg, transfer) {
    if (state.worker) {
      return new Promise((resolve) => {
        const id = ++state.msgId;
        state.pending.set(id, resolve);
        state.worker.postMessage({ ...msg, id }, transfer);
      });
    }
    return import("../v5/canvas_enhancer_worker.js").then((m) => m.handleMessage({ ...msg, id: 0 }).reply);
  }
  function putBuffer(canvas, w, h, buffer) {
    canvas.width = w;
    canvas.height = h;
    canvas.getContext("2d").putImageData(new win.ImageData(new Uint8ClampedArray(buffer), w, h), 0, 0);
  }
  /** Compare slider: redraws the two cached canvases only (never re-runs enhancement). */
  function mountSlider() {
    const cv = $("compare-canvas");
    cv.width = $("canvas-before").width;
    cv.height = $("canvas-before").height;
    if (state.slider) {
      state.slider.set(state.slider.get());
      return;
    }
    state.slider = RP.createCompareSlider({
      canvas: cv,
      before: $("canvas-before"),
      after: $("canvas-after"),
      range: $("split"),
      label: t("v51.slider_label"),
      reducedMotion: !!(win.matchMedia && win.matchMedia("(prefers-reduced-motion: reduce)").matches),
    });
    cv.setAttribute("aria-label", t("v51.slider_label"));
    doc.documentElement.dataset.sliderReady = "1";
  }
  $("photo-input").addEventListener("change", async (e) => {
    const file = e.target.files && e.target.files[0];
    if (!file) return;
    if (!/^image\/(jpeg|png|webp)$/.test(file.type)) {
      setStatus("photo-status", [["upload.error_type"]]);
      return;
    }
    if (file.size > 25 * 1024 * 1024) {
      setStatus("photo-status", [["upload.error_size", { mb: (file.size / 1048576).toFixed(1), max: 25 }]]);
      return;
    }
    try {
      const bmp = await win.createImageBitmap(file);
      const plan = CE.planWorkingSize(bmp.width, bmp.height, { lowMemory: CE.isLowMemory({ deviceMemory: win.navigator.deviceMemory }) });
      const before = $("canvas-before");
      before.width = plan.width;
      before.height = plan.height;
      const ctx = before.getContext("2d");
      ctx.drawImage(bmp, 0, 0, plan.width, plan.height);
      if (bmp.close) bmp.close();
      const data = ctx.getImageData(0, 0, plan.width, plan.height);
      state.photo = { w: plan.width, h: plan.height, orig: new Uint8ClampedArray(data.data), enhanced: null };
      state.crop = { x: 0, y: 0, w: plan.width, h: plan.height };
      putBuffer($("canvas-after"), plan.width, plan.height, state.photo.orig.slice().buffer);
      mountSlider();
      $("enhance-btn").disabled = false;
      setStatus("photo-status", plan.downscaled ? [["upload.downscaled", { w: plan.width, h: plan.height }]] : []);
    } catch (err) {
      setStatus("photo-status", [["upload.error_type"]]);
    }
  });
  $("enhance-btn").addEventListener("click", async () => {
    const p = state.photo;
    if (!p) return;
    setStatus("enhance-status", [["enhance.working"]]);
    const buf = p.orig.slice().buffer;
    const reply = await runOp({ op: "enhance", width: p.w, height: p.h, buffer: buf, opts: { strength: Number($("strength").value) } }, [buf]);
    if (!reply.ok) {
      setStatus("enhance-status", [["v5.err_enhance"]]);
      return;
    }
    p.enhanced = new Uint8ClampedArray(reply.enhancedBuffer);
    putBuffer($("canvas-after"), p.w, p.h, reply.buffer);
    mountSlider();
    setStatus("enhance-status", [[reply.report && reply.report.noticeKey ? reply.report.noticeKey : "enhance.done"]]);
    doc.documentElement.dataset.enhanced = "1";
  });
  $("strength").addEventListener("change", async () => {
    const p = state.photo;
    if (!p || !p.enhanced) return;
    const a = p.orig.slice().buffer;
    const b = p.enhanced.slice().buffer;
    const reply = await runOp({ op: "blend", width: p.w, height: p.h, buffer: a, enhancedBuffer: b, strength: Number($("strength").value) }, [a, b]);
    if (reply.ok) {
      putBuffer($("canvas-after"), p.w, p.h, reply.buffer);
      mountSlider();
    }
  });
  for (const b of doc.querySelectorAll("#crop-buttons [data-crop]")) {
    b.addEventListener("click", async () => {
      const p = state.photo;
      if (!p) return;
      const cv = $("canvas-after");
      const img = cv.getContext("2d").getImageData(0, 0, cv.width, cv.height);
      const buf = img.data.buffer;
      const reply = await runOp({ op: "crop", width: cv.width, height: cv.height, buffer: buf, preset: b.dataset.crop }, [buf]);
      if (reply.ok) state.crop = reply.crop;
    });
  }
  async function renderPosters() {
    const grid = $("poster-grid");
    grid.textContent = "";
    state.posters = [];
    const variant = $("poster-variant").value;
    const record = collectForm();
    const data = posterData(record, { name: $("poster-name").value || "Comot", shelterName: $("poster-shelter").value });
    const photo = state.photo ? $("canvas-after") : null;
    let bad = 0;
    for (const tid of PS.TEMPLATE_IDS) {
      const tpl = PS.TEMPLATES[tid];
      let photoCrop;
      if (photo && state.crop) {
        const c = state.crop;
        const r = CE.coverFitRect(c.w, c.h, tpl.photo.w, tpl.photo.h);
        photoCrop = { x: c.x + r.sx, y: c.y + r.sy, w: r.sw, h: r.sh };
      }
      const canvas = PS.createPosterCanvas(tid, { doc });
      const layout = PS.renderPoster(canvas.getContext("2d"), tid, variant, data, state.locale, { photo, photoCrop, safeZoneOverlay: $("safe-toggle").checked });
      const v = PS.validateLayout(layout);
      if (!v.ok) bad += 1;
      const fig = el("figure", "poster");
      canvas.className = "poster-canvas";
      fig.appendChild(canvas);
      fig.appendChild(el("figcaption", null, state.urgentPoster ? `${t(tpl.labelKey)} · ${t("v51.poster_badge")}` : t(tpl.labelKey)));
      const exportCanvas = PS.createPosterCanvas(tid, { doc });
      PS.renderPoster(exportCanvas.getContext("2d"), tid, variant, data, state.locale, { photo, photoCrop, exporting: true });
      const ctl = PS.createShareController();
      const btns = el("div", "actions");
      const dl = el("button", null, t("poster.export"));
      const sh = el("button", "primary", t("poster.share"));
      dl.type = "button";
      sh.type = "button";
      dl.disabled = true;
      sh.disabled = true;
      dl.addEventListener("click", () => ctl.download());
      sh.addEventListener("click", () => {
        ctl.share().then((r) => {
          if (r && r.fallbackText) $("poster-status").textContent = r.fallbackText;
        });
      });
      btns.appendChild(dl);
      btns.appendChild(sh);
      fig.appendChild(btns);
      grid.appendChild(fig);
      const shareText = state.urgentPoster ? `${t("v51.poster_badge")} · ${t("poster.cta_adopt")}` : t("poster.cta_adopt");
      PS.exportPoster(exportCanvas, true).then((blob) => {
        ctl.preRender(blob, { petName: data.name, templateId: tid, locale: state.locale, title: t("meta.title"), text: shareText });
        dl.disabled = false;
        sh.disabled = false;
      });
      state.posters.push({ tid, ok: v.ok });
    }
    const n = PS.TEMPLATE_IDS.length;
    setStatus("poster-status", [...(photo ? [] : [["v5.no_photo"]]), bad ? ["v5.poster_warn", { n, bad }] : ["v5.poster_ok", { n }]]);
  }
  $("render-posters").addEventListener("click", () => renderPosters());
  $("poster-shelter").addEventListener("input", () => {
    state.shelterTouched = true;
  });

  /* ---------- 3. impact: campaigns, suggested draft, ledger ---------- */
  function renderImpact() {
    $("impact-intro").textContent = t("v5.impact_intro", { rules: CAMPAIGN_RULES });
    const results = RM.DEMO_CAMPAIGNS.map((c) => ({ c, v: RM.validateCampaign(c, { today: today() }) }));
    const passed = results.filter((x) => x.v.ok).length;
    $("impact-rules").textContent = t("v5.impact_rules_ok", { n: passed, total: results.length, rules: CAMPAIGN_RULES });
    const list = $("campaign-list");
    list.textContent = "";
    let pledgedAll = 0;
    for (const { c, v } of results) {
      if (v.hidden) continue;
      const pledged = state.pledges.total(c.id);
      pledgedAll += pledged;
      const card = el("article", "card campaign");
      const species = speciesLabel(c.pet.type, state.locale);
      const petName = c.pet.name.replace(/^Demo (Dog|Cat) /, "");
      card.appendChild(el("h3", null, t("v5.campaign_pet", { species, name: petName })));
      const letter = c.shelter.display_name.slice(-1);
      card.appendChild(el("p", "muted small", t("v5.campaign_shelter", { letter, state: stateNameByLabel(c.shelter.state, state.locale) })));
      const badges = el("p");
      badges.appendChild(el("span", "badge", t(`campaign.tier_${c.tier}`)));
      badges.appendChild(el("span", "badge warn", t(v.display.badgeKey)));
      card.appendChild(badges);
      const raised = Math.min(c.goal_sen, c.raised_sen + pledged);
      const bar = el("div", "meter");
      const fill = el("div", "meter-fill");
      fill.style.setProperty("--pct", `${Math.min(100, Math.floor((raised * 100) / c.goal_sen))}%`);
      bar.appendChild(fill);
      card.appendChild(bar);
      card.appendChild(el("p", null, t("campaign.raised", { raised: RM.senToRmLabel(raised), goal: RM.senToRmLabel(c.goal_sen) })));
      card.appendChild(el("h4", null, t("campaign.breakdown")));
      const ul = el("ul", "list");
      for (const item of c.cost_breakdown) ul.appendChild(el("li", null, `${t("v5.item_" + item.label_key)} — ${RM.senToRmLabel(item.amount_sen)}`));
      card.appendChild(ul);
      card.appendChild(el("p", "muted small", `${t("campaign.receipts")}: ${t(v.display.receiptPlaceholderKey)}`));
      const acts = el("div", "actions");
      for (const amt of RM.MICRO_AMOUNTS_RM) {
        const b = el("button", null, t("campaign.pledge_cta", { amount: amt }));
        b.type = "button";
        b.addEventListener("click", () => {
          state.pledges.pledge(c.id, amt);
          renderImpact();
        });
        acts.appendChild(b);
      }
      card.appendChild(acts);
      card.appendChild(el("p", "muted small", t(v.display.pledgeNoteKey)));
      list.appendChild(card);
    }
    $("impact-total").textContent = t("v5.impact_total", { amount: RM.senToRmLabel(pledgedAll) });
    $("cost-line").textContent = t("v5.cost_line", { size: E51.BUNDLE_V51_SIZE_LABEL, cdn: COST.cdn_usd_per_1k_mau, pages: COST.pages_usd });
  }
  function renderDraft() {
    const card = $("draft-card");
    if (!state.draft) {
      card.classList.add("hidden");
      return;
    }
    card.classList.remove("hidden");
    const d = state.draft;
    const items = $("draft-items");
    items.textContent = "";
    if (!d.campaign) {
      $("draft-suggest").textContent = t("v51a.tier_none");
      $("draft-check").textContent = "";
      return;
    }
    const m = d.card;
    $("draft-suggest").textContent = t(m.suggestKey, { tier: t(m.vars.tierKey), goal: m.vars.goal });
    for (const it of m.items) items.appendChild(el("li", null, `${t(it.key)} — ${it.amount}`));
    const chk = $("draft-check");
    chk.textContent = d.check.ok ? t("v51a.tier_ok", { rules: CAMPAIGN_RULES }) : t("v51a.tier_bad", { n: d.check.errors.length });
    chk.className = d.check.ok ? "badge ok" : "badge warn";
    doc.documentElement.dataset.draftTier = d.campaign.tier;
  }
  function renderLedger() {
    const v = LG.ledgerView(state.ledger);
    const banner = $("ledger-banner");
    banner.classList.toggle("hidden", !v.bannerKey);
    banner.textContent = v.bannerKey ? t(v.bannerKey) : "";
    $("ledger-chain").textContent = t(v.changed ? "v51a.ledger_changed" : "v51a.ledger_ok", { hash: String(v.head).slice(0, 12) });
    const ul = $("ledger-list");
    ul.textContent = "";
    for (const r of v.rows) {
      const e = state.ledger.find((x) => x.entry_id === r.entry_id);
      const li = el("li", null, t("v51a.ledger_row", { date: e.occurred_on, kind: t("v51a.kind_" + r.kind), category: t("v5.item_" + r.category), amount: RM.senToRmLabel(r.amount_sen) }));
      li.appendChild(el("br"));
      li.appendChild(el("span", "muted small", t(r.receipt.key, r.receipt.vars)));
      if (r.outcome && r.outcome.status) {
        li.appendChild(el("br"));
        li.appendChild(el("span", "muted small", t("v51a.outcome", { status: t("v51a.pet_" + r.outcome.status) })));
      }
      ul.appendChild(li);
    }
    for (const c of v.campaigns) if (c.unfunded) ul.appendChild(el("li", "warn", t("v51a.unfunded", { id: c.id, amount: RM.senToRmLabel(c.unfunded_sen) })));
  }
  function download(text, name) {
    const blob = new win.Blob([text], { type: "text/csv" });
    const url = win.URL.createObjectURL(blob);
    const a = el("a");
    a.href = url;
    a.download = name;
    doc.body.appendChild(a);
    a.click();
    a.remove();
    win.setTimeout(() => win.URL.revokeObjectURL(url), 30000);
  }
  $("ledger-download").addEventListener("click", () => {
    const csv = LG.ledgerCsv(state.ledger);
    win.__furgoodLastCsv = { name: "furgood-v51-ledger.csv", csv };
    download(csv, "furgood-v51-ledger.csv");
  });
  const campaignIndex = RM.createDuplicateIndex();
  RM.DEMO_CAMPAIGNS.forEach((c, i) => campaignIndex.add(String(i + 1), `${c.pet.name} ${c.tier} ${c.shelter.display_name} ${c.shelter.state}`));
  $("impact-dup-btn").addEventListener("click", () => {
    const res = campaignIndex.check($("impact-dup-text").value);
    setStatus("impact-dup-status", [res.duplicate ? ["v5.dup_hit", { id: res.matches[0].id, d: res.matches[0].distance }] : ["v5.dup_ok"]]);
  });

  /* ---------- 4. batch triage, similar text, benchmarks ---------- */
  try {
    state.dupWorker = new win.Worker(new URL("./simhash_lsh_v51.js", import.meta.url), { type: "module", name: "furgood-simhash-v51" });
    state.dupWorker.onmessage = (ev) => {
      const cb = state.dupPending.get(ev.data && ev.data.id);
      if (cb) {
        state.dupPending.delete(ev.data.id);
        cb(ev.data);
      }
    };
    state.dupWorker.onerror = () => {
      state.dupWorker = null;
      renderWorkerStatus();
    };
  } catch (_) {
    state.dupWorker = null;
  }
  /** Post description texts only; resolves {reply, roundTripMs}. Main-thread fallback if no Worker. */
  function runSimhash(texts) {
    const t0 = win.performance.now();
    if (state.dupWorker) {
      return new Promise((resolve) => {
        const id = ++state.msgId;
        state.dupPending.set(id, (reply) => resolve({ reply, roundTripMs: win.performance.now() - t0 }));
        state.dupWorker.postMessage({ type: "simhash", id, texts });
      });
    }
    const reply = SH.handleWorkerMessage({ type: "simhash", id: 0, texts });
    return Promise.resolve({ reply, roundTripMs: win.performance.now() - t0 });
  }
  function renderBatch() {
    const rows = state.batchRows;
    const body = $("batch-body");
    body.textContent = "";
    const only = $("urgent-only").checked;
    const shown = only ? rows.filter((r) => r.band100 === "R2" || r.band100 === "R3") : rows;
    for (const r of shown.slice(0, 200)) {
      const tr0 = el("tr");
      tr0.dataset.band = r.band;
      tr0.dataset.band100 = r.band100;
      const b100 = UR.BANDS.find((b) => b.id === r.band100);
      for (const cell of [r.rank, r.row, `${speciesLabel(r.type, state.locale)} · ${r.age}`, `${pct(r.prob)}%`, `${pct(r.probListing)}%`, t(`score.band_${r.band}`), `${pct(r.p100)}%`, `${r.band100} · ${t(b100.key)}`, r.dupGroup ? String(r.dupGroup) : "—"]) {
        tr0.appendChild(el("td", null, String(cell)));
      }
      body.appendChild(tr0);
    }
    $("batch-table").classList.remove("hidden");
    if (state.batchErrKey) setStatus("batch-status", [["v5.batch_error", { msg: t(state.batchErrKey) }]]);
    else setStatus("batch-status", [["v5.batch_summary", { n: rows.length, ms: state.batchMs, high: rows.filter((r) => r.band === "high").length }]]);
    const urgent = rows.filter((r) => r.band100 === "R2" || r.band100 === "R3").length;
    $("urgent-status").textContent = t("v51a.urgent_summary", { urgent, n: rows.length });
    $("batch-download").disabled = false;
  }
  function renderDup() {
    const d = state.dupResult;
    const ul = $("dup-lines");
    ul.textContent = "";
    if (d.labels.noneKey) {
      $("dup-batch-status").textContent = t(d.labels.noneKey, { n: d.n, ms: d.ms });
    } else {
      $("dup-batch-status").textContent = t("v51a.dup_summary", { cross: d.labels.crossPairs, template: d.labels.templatePairs, n: d.n, ms: d.ms });
    }
    for (const line of d.labels.lines.slice(0, DUP_LINE_CAP)) {
      const li = el("li", null, t(line.key, line.vars));
      li.dataset.kind = line.kind;
      ul.appendChild(li);
    }
    $("dup-more").textContent = d.labels.lines.length > DUP_LINE_CAP ? t("v51a.dup_more", { shown: DUP_LINE_CAP, total: d.labels.lines.length }) : "";
  }
  async function runBatch(records) {
    if (!state.bundle) return;
    const t0 = win.performance.now();
    const rows = triageV51(records, state.bundle);
    state.batchMs = Math.round(win.performance.now() - t0);
    state.batchRows = rows;
    state.batchErrKey = null;
    renderBatch();
    const texts = records.map((r) => (typeof r.Description === "string" ? r.Description : ""));
    const codes = SH.encodePosterIds(records.map((r) => r.RescuerID));
    const { reply } = await runSimhash(texts);
    if (reply.type !== "simhash_result") return;
    const labels = SH.labelPairs({ n: reply.n, pairs: reply.pairs }, codes);
    state.dupResult = { n: reply.n, ms: Math.round(reply.stats.totalMs), labels };
    applyDupGroups(rows, labels.dupGroup);
    renderBatch();
    renderDup();
    doc.documentElement.dataset.batchReady = "1";
  }
  $("batch-input").addEventListener("change", async (e) => {
    const file = e.target.files && e.target.files[0];
    if (!file) return;
    try {
      const recs = ENG.parseCsv(await file.text());
      if (!recs.length) {
        state.batchErrKey = "v5.err_empty_file";
        setStatus("batch-status", [["v5.batch_error", { msg: t("v5.err_empty_file") }]]);
        return;
      }
      await runBatch(recs);
    } catch (err) {
      state.batchErrKey = "v5.err_csv";
      setStatus("batch-status", [["v5.batch_error", { msg: t("v5.err_csv") }]]);
    }
  });
  $("batch-sample").addEventListener("click", () => runBatch(syntheticBatchRows()));
  $("urgent-only").addEventListener("change", () => {
    if (state.batchRows) renderBatch();
  });
  $("batch-download").addEventListener("click", () => {
    if (!state.batchRows) return;
    const csv = rankedCsvV51(state.batchRows);
    win.__furgoodLastCsv = { name: "furgood-v51-triage.csv", csv };
    download(csv, "furgood-v51-triage.csv");
  });
  /** In-app speed test: 1 warm-up + `runs` timed Worker calls on deterministic synthetic texts. */
  async function dupBench(texts, runs = 9) {
    await runSimhash(texts);
    const total = [];
    const trip = [];
    for (let k = 0; k < runs; k++) {
      const { reply, roundTripMs } = await runSimhash(texts);
      total.push(reply.stats.totalMs);
      trip.push(roundTripMs);
    }
    return { n: texts.length, runs, worker: !!state.dupWorker, totalMs: total, roundTripMs: trip, medianMs: median(total), p95Ms: p95(total), maxMs: Math.max(...total), medianRoundTripMs: median(trip), p95RoundTripMs: p95(trip) };
  }
  win.__furgoodDupBench = dupBench;
  $("dup-bench-run").addEventListener("click", async () => {
    const r = await dupBench(syntheticTexts(15000));
    $("dup-bench").dataset.result = JSON.stringify(r);
    setStatus("dup-bench", [["v51a.dup_bench", { n: r.n, med: r.medianMs.toFixed(1), max: r.maxMs.toFixed(1), runs: r.runs }]]);
  });
  function renderBench() {
    const body = $("bench-body");
    body.textContent = "";
    for (const [key, auc] of BENCH_ROWS_V5) {
      const row = el("tr");
      row.appendChild(el("td", null, t(key)));
      row.appendChild(el("td", "num", auc.toFixed(4)));
      body.appendChild(row);
    }
    $("parity-note").textContent = t("v5.parity_note", { dz: E51.VERIFIED_METRICS_V51.js_parity_max_dz });
    const M = E51.VERIFIED_METRICS_V51;
    const b51 = $("bench51-body");
    b51.textContent = "";
    const rows51 = [
      ["v51a.st_ge3_listing", M.ge3_listing.toFixed(4), "—", "—"],
      ["v51a.st_eq4_batch", M.eq4_batch.auc.toFixed(4), `${M.eq4_batch.ci[0].toFixed(4)}–${M.eq4_batch.ci[1].toFixed(4)}`, `${M.eq4_batch.lift20.toFixed(3)}×`],
      ["v51a.st_eq4_listing", M.eq4_listing.auc.toFixed(4), `${M.eq4_listing.ci[0].toFixed(4)}–${M.eq4_listing.ci[1].toFixed(4)}`, `${M.eq4_listing.lift20.toFixed(3)}×`],
      ["v51a.st_eq4_loso", `${M.eq4_loso_selangor.batch.toFixed(4)} / ${M.eq4_loso_selangor.listing.toFixed(4)}`, "—", "—"],
    ];
    for (const [key, auc, ci, lift] of rows51) {
      const row = el("tr");
      row.appendChild(el("td", null, t(key, { state: stateNameByLabel("Selangor", state.locale) })));
      row.appendChild(el("td", "num", auc));
      row.appendChild(el("td", "num", ci));
      row.appendChild(el("td", "num", lift));
      b51.appendChild(row);
    }
    $("tracka-note").textContent = t("v51a.tracka_note", { slope: M.track_a.slope_median.toFixed(3), ece: M.track_a.ece_nested.toFixed(4), ece5: M.track_a.ece_v5.toFixed(4) });
    const plot = $("reliability-plot");
    plot.textContent = "";
    if (E51.RELIABILITY_EQ4_BATCH.length === RP.N_BINS) {
      const model = RP.buildReliabilityModel(E51.RELIABILITY_EQ4_BATCH, { t, slope: M.eq4_batch.slope, ece: M.eq4_batch.ece, idBase: "rel-eq4" });
      RP.mountReliabilityPlot(plot, model, doc);
    }
  }
  $("bench-run").addEventListener("click", () => {
    if (!state.bundle) return;
    const n = 500;
    const t0 = win.performance.now();
    for (let i = 0; i < n; i += 1) E51.scoreListingV51({ ...SAMPLE_LISTING, Age: String(1 + (i % 60)) }, state.bundle);
    const ms = Math.round(win.performance.now() - t0);
    setStatus("bench-live", [["v5.bench_live", { n, ms, per: (ms / n).toFixed(3) }]]);
  });

  applyDom();
  loadBundle();
}

if (typeof document !== "undefined" && typeof window !== "undefined" && document.getElementById("urgent-alert")) {
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", () => boot(document, window));
  else boot(document, window);
}
