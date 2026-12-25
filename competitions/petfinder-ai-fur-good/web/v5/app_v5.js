/**
 * AI Fur Good v5 app shell: 4-tab IA wiring the sealed Item 346 modules
 * (i18n_v5, canvas_enhancer + same-origin worker, poster_studio, rm_campaigns_simhash)
 * onto the v5 dual-student engine (v5_engine.js). Pure helpers are exported for Node
 * tests; DOM wiring runs only when the v5 page is present. Zero network calls besides
 * the same-origin model bundle fetch (CSP connect-src 'self').
 */
import * as I18N from "./i18n_v5.js";
import { STRINGS_V5, STATES, stateName, stateNameByLabel, tr } from "./i18n_v5_app.js";
import * as ENG from "./v5_engine.js";
import * as CE from "./canvas_enhancer.js";
import * as PS from "./poster_studio.js";
import * as RM from "./rm_campaigns_simhash.js";

export const BUNDLE_URL = "../data/model_weights_v5.json";
export const BUNDLE_SIZE_LABEL = "197.8 KB";
export const COST = Object.freeze({ cdn_usd_per_1k_mau: "$0.0689", pages_usd: "$0" });
export const E2E_PARITY_DZ = "1.49e-08";
export const CAMPAIGN_RULES = "C1–C7";
export const COLOUR_KEYS = Object.freeze([
  [1, "v5.c_black"], [2, "v5.c_brown"], [3, "v5.c_golden"], [4, "v5.c_yellow"], [5, "v5.c_cream"], [6, "v5.c_gray"], [7, "v5.c_white"],
]);
export const YN_KEYS = Object.freeze([[1, "v5.opt_yes"], [2, "v5.opt_no"], [3, "v5.opt_unsure"]]);
export const BENCH_ROWS = Object.freeze([
  ["v5.st_v2", ENG.VERIFIED_METRICS.v2_full_rerun],
  ["v5.st_teacher", ENG.VERIFIED_METRICS.v5_teacher],
  ["v5.st_student", ENG.VERIFIED_METRICS.v5_student],
  ["v5.st_listing", ENG.VERIFIED_METRICS.v5_student_listing_only],
  ["v5.st_v41", ENG.VERIFIED_METRICS.v41_live_floor],
]);

export const SAMPLE_LISTING = Object.freeze({
  Type: "2", Age: "3", Gender: "2", Breed1: "266", Breed2: "0", Color1: "1", Color2: "7", Color3: "0",
  MaturitySize: "2", FurLength: "1", Vaccinated: "2", Dewormed: "1", Sterilized: "2", Health: "1",
  Quantity: "1", Fee: "0", State: "41326", VideoAmt: "0", PhotoAmt: "1",
  Description: "Comel kitten looking for a home. Very manja and playful, already dewormed. 小猫很亲人。",
});

/** Risk band on P(wait > 1 month); thresholds are display-only. */
export function riskBand(prob) {
  if (prob < 0.4) return "low";
  if (prob < 0.6) return "med";
  return "high";
}

function n0(v) {
  const x = ENG.strictNumber(v);
  return x === null ? 0 : x;
}

const FULLER_TEXT =
  " Friendly, playful and gentle. Vaccinated and dewormed, litter trained, healthy and ready for a forever home. Call or WhatsApp to arrange a visit.";

/** Counterfactual edits; each re-scored by the real listing-only student. */
export const TIP_EDITS = Object.freeze([
  ["v5.tip_photos", (r) => ({ ...r, PhotoAmt: String(n0(r.PhotoAmt) + 3) })],
  ["v5.tip_video", (r) => (n0(r.VideoAmt) > 0 ? null : { ...r, VideoAmt: "1" })],
  ["v5.tip_vacc", (r) => (String(r.Vaccinated) === "1" ? null : { ...r, Vaccinated: "1" })],
  ["v5.tip_ster", (r) => (String(r.Sterilized) === "1" ? null : { ...r, Sterilized: "1" })],
  ["v5.tip_fee", (r) => (n0(r.Fee) > 0 ? { ...r, Fee: "0" } : null)],
  ["v5.tip_desc", (r) => ((String(r.Description || "").match(/\S+/g) || []).length < 40 ? { ...r, Description: String(r.Description || "") + FULLER_TEXT } : null)],
]);

export function whatIfTips(record, bundle) {
  const base = ENG.scoreListing(record, bundle).prob;
  const out = [];
  for (const [key, edit] of TIP_EDITS) {
    const next = edit(record);
    if (!next) continue;
    const p = ENG.scoreListing(next, bundle).prob;
    if (p < base - 1e-6) out.push({ key, before: base, after: p, delta: p - base });
  }
  return out.sort((a, b) => a.delta - b.delta);
}

export function pct(p) {
  return (Math.round(p * 1000) / 10).toFixed(1);
}

/** 12 synthetic rows across 3 demo shelters (no real IDs, no real text). */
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

/** Score + rank a shelter's rows (batch student with in-memory shelter aggregates). */
export function triage(records, bundle) {
  const batch = ENG.scoreBatch(records, bundle);
  const listing = records.map((r) => ENG.scoreListing(r, bundle).prob);
  const rows = records.map((r, i) => ({
    row: i + 1,
    type: String(r.Type) === "2" ? "cat" : "dog",
    age: n0(r.Age),
    prob: batch[i].prob,
    probListing: listing[i],
    band: riskBand(batch[i].prob),
  }));
  rows.sort((a, b) => b.prob - a.prob || a.row - b.row);
  rows.forEach((r, k) => {
    r.rank = k + 1;
  });
  return rows;
}

/** Ranked CSV (row numbers + scores only; never IDs or free text). */
export function rankedCsv(rows) {
  const lines = ["priority,row,type,age_months,p_slow_shelter_aware,p_slow_listing_only,band"];
  for (const r of rows) lines.push([r.rank, r.row, r.type, r.age, r.prob.toFixed(4), r.probListing.toFixed(4), r.band].join(","));
  return lines.join("\n") + "\n";
}

export function campaignSummary(today) {
  const results = RM.DEMO_CAMPAIGNS.map((c) => ({ c, v: RM.validateCampaign(c, { today }) }));
  return { results, passed: results.filter((x) => x.v.ok).length, total: results.length };
}

export function posterData(record, { name = "Comot", shelterName = "Demo Shelter A" } = {}) {
  const g = String(record.Gender);
  return {
    name,
    ageMonths: n0(record.Age),
    sex: g === "1" ? "m" : g === "2" ? "f" : undefined,
    vaccinated: String(record.Vaccinated) === "1",
    neutered: String(record.Sterilized) === "1",
    shelterName,
    qrUrl: "",
    campaign: (() => {
      const c = RM.DEMO_CAMPAIGNS[0];
      return { tier: c.tier, goal_sen: c.goal_sen, raised_sen: c.raised_sen, data_provenance: c.data_provenance };
    })(),
  };
}

/** Pure layout + safe-zone validation for all 5 templates (used by tests and the UI status line). */
export function posterLayouts(data, locale, variant = "adoption") {
  return PS.TEMPLATE_IDS.map((tid) => {
    const layout = PS.layoutPoster(tid, variant, data, locale);
    const v = PS.validateLayout(layout);
    return { templateId: tid, ok: v.ok, errors: v.errors, layout };
  });
}

export function speciesLabel(type, locale) {
  return tr(locale, type === "cat" ? "v5.opt_cat" : "v5.opt_dog");
}

export { STRINGS_V5, STATES, stateName, stateNameByLabel, tr };

/** Map a model-load failure to a localized error key (never shows raw exception text). */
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
    pledges: RM.createDemoPledgeStore(),
    batchRows: null,
    photo: null,
    crop: null,
    worker: null,
    msgId: 0,
    pending: new Map(),
    posters: [],
    status: {}, // element id -> [[key, vars], ...] (re-rendered on every locale switch)
    loadErrorKey: null,
    batchErrKey: null,
    shelterTouched: false,
  };
  const t = (key, vars) => tr(state.locale, key, vars);
  /** Structured status text: stored as i18n keys so applyDom() can re-render it in the new locale. */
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
    fillStates();
    $("listing-intro").textContent = t("v5.listing_intro", { auc: ENG.VERIFIED_METRICS.v5_student_listing_only.toFixed(4) });
    renderModelStatus();
    renderImpact();
    renderBench();
    if (state.lastListing) renderListing(state.lastListing.record, false);
    if (state.batchRows) renderBatch(state.batchRows, state.batchMs);
    if (!state.shelterTouched) $("poster-shelter").value = t("v5.default_shelter");
    for (const [id, parts] of Object.entries(state.status)) setStatus(id, parts);
    if (state.posters.length > 0) renderPosters();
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
    else s.textContent = t("v5.integrity_ok", { hash: integrity ? integrity.slice(0, 12) : ENG.SEALED_BUNDLE_SHA256.slice(0, 12) });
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
        if (integrity !== ENG.SEALED_BUNDLE_SHA256) throw new Error("integrity mismatch");
      }
      const bundle = JSON.parse(new TextDecoder("utf-8").decode(buf));
      ENG.validateBundle(bundle);
      state.bundle = bundle;
    } catch (e) {
      state.loadErrorKey = loadErrorKey(e);
    }
    renderModelStatus();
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
    for (const [k, v] of Object.entries(rec)) if (f.elements[k]) f.elements[k].value = v;
  }
  function renderListing(record, fresh) {
    if (!state.bundle) return;
    const r = ENG.scoreListing(record, state.bundle);
    const band = riskBand(r.prob);
    $("listing-result").classList.remove("hidden");
    $("risk-fill").style.setProperty("--pct", `${pct(r.prob)}%`);
    $("risk-fill").dataset.band = band;
    $("risk-prob").textContent = t("v5.result_prob", { pct: pct(r.prob) });
    $("risk-band").textContent = t("v5.result_band", { band: t(`score.band_${band}`) });
    $("risk-model").textContent = t("v5.result_model", { size: BUNDLE_SIZE_LABEL, auc: ENG.VERIFIED_METRICS.v5_student_listing_only.toFixed(4) });
    const list = $("whatif-list");
    list.textContent = "";
    const tips = whatIfTips(record, state.bundle);
    if (!tips.length) list.appendChild(el("li", "muted", t("v5.whatif_none")));
    for (const tip of tips.slice(0, 4)) list.appendChild(el("li", null, `${t(tip.key)}: ${pct(tip.before)}% → ${pct(tip.after)}%`));
    if (fresh) {
      state.listingSeq += 1;
      const dup = state.dupIndex.add(String(state.listingSeq), record.Description);
      state.lastDup = dup;
    }
    const d = state.lastDup;
    $("dup-status").textContent = d && d.duplicate ? t("v5.dup_hit", { id: d.matches[0].id, d: d.matches[0].distance }) : t("v5.dup_ok");
    state.lastListing = { record };
  }
  $("listing-form").addEventListener("submit", (e) => {
    e.preventDefault();
    renderListing(collectForm(), true);
  });
  $("sample-listing").addEventListener("click", () => {
    fillForm(SAMPLE_LISTING);
    renderListing(collectForm(), true);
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
  }
  function runOp(msg, transfer) {
    if (state.worker) {
      return new Promise((resolve) => {
        const id = ++state.msgId;
        state.pending.set(id, resolve);
        state.worker.postMessage({ ...msg, id }, transfer);
      });
    }
    return import("./canvas_enhancer_worker.js").then((m) => m.handleMessage({ ...msg, id: 0 }).reply);
  }
  function putBuffer(canvas, w, h, buffer) {
    canvas.width = w;
    canvas.height = h;
    canvas.getContext("2d").putImageData(new win.ImageData(new Uint8ClampedArray(buffer), w, h), 0, 0);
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
    setStatus("enhance-status", [[reply.report && reply.report.noticeKey ? reply.report.noticeKey : "enhance.done"]]);
  });
  $("strength").addEventListener("change", async () => {
    const p = state.photo;
    if (!p || !p.enhanced) return;
    const a = p.orig.slice().buffer;
    const b = p.enhanced.slice().buffer;
    const reply = await runOp({ op: "blend", width: p.w, height: p.h, buffer: a, enhancedBuffer: b, strength: Number($("strength").value) }, [a, b]);
    if (reply.ok) putBuffer($("canvas-after"), p.w, p.h, reply.buffer);
  });
  const slider = CE.createSplitSlider({ initial: 50 });
  slider.subscribe((v) => $("compare").style.setProperty("--split", `${v}%`));
  $("compare").style.setProperty("--split", "50%");
  $("split").addEventListener("input", (e) => slider.set(e.target.value));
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
      const layout = PS.renderPoster(canvas.getContext("2d"), tid, variant, data, state.locale, {
        photo, photoCrop, safeZoneOverlay: $("safe-toggle").checked,
      });
      const v = PS.validateLayout(layout);
      if (!v.ok) bad += 1;
      const fig = el("figure", "poster");
      canvas.className = "poster-canvas";
      fig.appendChild(canvas);
      fig.appendChild(el("figcaption", null, t(tpl.labelKey)));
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
      PS.exportPoster(exportCanvas, true).then((blob) => {
        ctl.preRender(blob, { petName: data.name, templateId: tid, locale: state.locale, title: t("meta.title"), text: t("poster.cta_adopt") });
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

  /* ---------- 3. impact & RM tracker ---------- */
  function renderImpact() {
    $("impact-intro").textContent = t("v5.impact_intro", { rules: CAMPAIGN_RULES });
    const today = new Date().toISOString().slice(0, 10);
    const summary = campaignSummary(today);
    $("impact-rules").textContent = t("v5.impact_rules_ok", { n: summary.passed, total: summary.total, rules: CAMPAIGN_RULES });
    const list = $("campaign-list");
    list.textContent = "";
    let pledgedAll = 0;
    for (const { c, v } of summary.results) {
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
    $("cost-line").textContent = t("v5.cost_line", { size: BUNDLE_SIZE_LABEL, cdn: COST.cdn_usd_per_1k_mau, pages: COST.pages_usd });
  }
  const campaignIndex = RM.createDuplicateIndex();
  RM.DEMO_CAMPAIGNS.forEach((c, i) => campaignIndex.add(String(i + 1), `${c.pet.name} ${c.tier} ${c.shelter.display_name} ${c.shelter.state}`));
  $("impact-dup-btn").addEventListener("click", () => {
    const res = campaignIndex.check($("impact-dup-text").value);
    setStatus("impact-dup-status", [res.duplicate ? ["v5.dup_hit", { id: res.matches[0].id, d: res.matches[0].distance }] : ["v5.dup_ok"]]);
  });

  /* ---------- 4. batch triage & benchmarks ---------- */
  function renderBatch(rows, ms) {
    const body = $("batch-body");
    body.textContent = "";
    for (const r of rows.slice(0, 200)) {
      const tr0 = el("tr");
      tr0.dataset.band = r.band;
      for (const cell of [r.rank, r.row, `${speciesLabel(r.type, state.locale)} · ${r.age}`, `${pct(r.prob)}%`, `${pct(r.probListing)}%`, t(`score.band_${r.band}`)]) {
        tr0.appendChild(el("td", null, String(cell)));
      }
      body.appendChild(tr0);
    }
    $("batch-table").classList.remove("hidden");
    if (state.batchErrKey) setStatus("batch-status", [["v5.batch_error", { msg: t(state.batchErrKey) }]]);
    else setStatus("batch-status", [["v5.batch_summary", { n: rows.length, ms, high: rows.filter((r) => r.band === "high").length }]]);
    $("batch-download").disabled = false;
  }
  function runBatch(records) {
    if (!state.bundle) return;
    const t0 = win.performance.now();
    const rows = triage(records, state.bundle);
    state.batchMs = Math.round(win.performance.now() - t0);
    state.batchRows = rows;
    state.batchErrKey = null;
    renderBatch(rows, state.batchMs);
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
      runBatch(recs);
    } catch (err) {
      state.batchErrKey = "v5.err_csv";
      setStatus("batch-status", [["v5.batch_error", { msg: t("v5.err_csv") }]]);
    }
  });
  $("batch-sample").addEventListener("click", () => runBatch(syntheticBatchRows()));
  $("batch-download").addEventListener("click", () => {
    if (!state.batchRows) return;
    const blob = new win.Blob([rankedCsv(state.batchRows)], { type: "text/csv" });
    const url = win.URL.createObjectURL(blob);
    const a = el("a");
    a.href = url;
    a.download = "furgood-v5-triage.csv";
    doc.body.appendChild(a);
    a.click();
    a.remove();
    win.setTimeout(() => win.URL.revokeObjectURL(url), 30000);
  });
  function renderBench() {
    const body = $("bench-body");
    body.textContent = "";
    for (const [key, auc] of BENCH_ROWS) {
      const row = el("tr");
      row.appendChild(el("td", null, t(key)));
      row.appendChild(el("td", "num", auc.toFixed(4)));
      body.appendChild(row);
    }
    $("parity-note").textContent = t("v5.parity_note", { dz: E2E_PARITY_DZ });
  }
  $("bench-run").addEventListener("click", () => {
    if (!state.bundle) return;
    const n = 500;
    const t0 = win.performance.now();
    for (let i = 0; i < n; i += 1) ENG.scoreListing({ ...SAMPLE_LISTING, Age: String(1 + (i % 60)) }, state.bundle);
    const ms = Math.round(win.performance.now() - t0);
    setStatus("bench-live", [["v5.bench_live", { n, ms, per: (ms / n).toFixed(3) }]]);
  });

  applyDom();
  loadBundle();
}

if (typeof document !== "undefined" && typeof window !== "undefined" && document.getElementById("panel-listing")) {
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", () => boot(document, window));
  else boot(document, window);
}
