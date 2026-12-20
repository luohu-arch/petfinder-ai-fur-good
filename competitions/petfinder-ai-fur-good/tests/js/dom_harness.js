"use strict";
/**
 * Minimal stubbed DOM for regression tests of web/app.js + web/fur_good_v2.js.
 *
 * Usage: node dom_harness.js <web_dir> <fetch_mode: ok|fail> [weights_override.json|""] [fallback_override.js]
 *   env FG_PHOTOS sets the initial Photo Count field (default "0").
 *   env FG_PHOTOS_AFTER (optional) sets Photo Count after the upload and fires
 *   the form "input" event, reported as afterCountChange.
 *   env FG_FILES (optional) is a JSON array of selected file names (default
 *   ["pet.jpg"]). A name containing "corrupt" fires img.onerror; a name
 *   containing "throw" makes the canvas readback throw inside img.onload.
 * Prints JSON with the displayed probability before/after a simulated local
 * photo upload, the Photo Count field, status text, photo-notice visibility
 * and fallback-injection info.
 */
const fs = require("fs");
const path = require("path");
const vm = require("vm");

const webDir = process.argv[2];
const fetchMode = process.argv[3] || "ok";
const weightsOverride = process.argv[4] ? fs.readFileSync(process.argv[4], "utf8") : null;
const fallbackOverride = process.argv[5] || null;

const els = {};
const listeners = {};
const injectedScripts = [];
const revoked = [];
const selectedFiles = (process.env.FG_FILES ? JSON.parse(process.env.FG_FILES) : ["pet.jpg"]).map((name) => ({ name }));
const defaults = {
  "pet-type": "1", "pet-age": "24", "pet-breed": "mixed", "pet-gender": "1", "pet-size": "2",
  "pet-vaccinated": "2", "pet-dewormed": "2", "pet-sterilized": "2", "pet-health": "1",
  "pet-fee": "0", "pet-quantity": "1", "pet-photos": process.env.FG_PHOTOS || "0", "pet-video": "0", "pet-fur": "2",
  "pet-colors": "2", "pet-desc": "Friendly dog looking for a home.", "pet-label": "Dog",
  "sponsor-match": "0.15", "pledge-amount": "12",
};

let ctx;
function mkEl(id, tag) {
  const el = {
    id, tagName: tag || "div", value: "", textContent: "", style: {}, dataset: {}, children: [],
    classes: new Set(["hidden"]),
    options: [{ text: "Vaccination", dataset: { goal: "60", amount: "12" } }], selectedIndex: 0,
    appendChild(c) {
      this.children.push(c);
      if (c.tagName === "script" && c.src) {
        injectedScripts.push(c.src);
        setTimeout(() => {
          const src = c.src === "data/fallback_bundle.js" && fallbackOverride ? fallbackOverride : path.join(webDir, c.src);
          vm.runInContext(fs.readFileSync(src, "utf8"), ctx, { filename: c.src });
          if (c.onload) c.onload();
        }, 0);
      }
    },
    prepend(c) { this.children.unshift(c); },
    addEventListener(ev, fn) { listeners[id + ":" + ev] = fn; },
    getContext() {
      const owner = this;
      return {
        drawImage() {},
        getImageData(_x, _y, w, h) {
          const data = new Uint8ClampedArray(w * h * 4);
          for (let i = 0; i < w * h; i += 1) {
            data[i * 4] = (i * 37) % 256; data[i * 4 + 1] = (i * 91) % 256; data[i * 4 + 2] = (i * 13) % 256; data[i * 4 + 3] = 255;
          }
          owner.read = true;
          return { data };
        },
      };
    },
  };
  // Like a browser, assigning innerHTML replaces the children (app.js only
  // ever assigns "" to clear a container before re-rendering it).
  let html = "";
  Object.defineProperty(el, "innerHTML", {
    get() { return html; },
    set(v) { html = String(v); el.children.length = 0; },
  });
  el.classList = {
    add(c) { el.classes.add(c); },
    remove(c) { el.classes.delete(c); },
    toggle(c, force) {
      const on = force === undefined ? !el.classes.has(c) : Boolean(force);
      if (on) el.classes.add(c); else el.classes.delete(c);
      return on;
    },
    contains(c) { return el.classes.has(c); },
  };
  return el;
}
const document = {
  body: mkEl("body"),
  getElementById(id) {
    if (!els[id]) {
      els[id] = mkEl(id);
      if (defaults[id] !== undefined) els[id].value = defaults[id];
    }
    return els[id];
  },
  createElement(tag) { return mkEl("x", tag); },
  createTextNode(t) { return { t }; },
  addEventListener(ev, fn) { listeners["doc:" + ev] = fn; },
};
function FakeImage() { this.naturalWidth = 320; this.naturalHeight = 240; }
Object.defineProperty(FakeImage.prototype, "src", {
  set(v) {
    this._src = v;
    if (String(v).includes("corrupt")) {
      setTimeout(() => this.onerror && this.onerror(), 0);
      return;
    }
    if (String(v).includes("throw")) {
      Object.defineProperty(this, "naturalWidth", { get() { throw new Error("canvas readback failed"); } });
    }
    setTimeout(() => this.onload && this.onload(), 0);
  },
  get() { return this._src; },
});
async function fakeFetch(url) {
  if (fetchMode === "fail") throw new Error("offline");
  const body = url.endsWith("model_weights.json") && weightsOverride ? weightsOverride : fs.readFileSync(path.join(webDir, url), "utf8");
  return { ok: true, json: async () => JSON.parse(body) };
}
ctx = {
  document, console, performance: { now: () => 0 }, navigator: {},
  URL: {
    createObjectURL: (f) => `blob:local-photo/${(f && f.name) || "photo"}`,
    revokeObjectURL(u) { revoked.push(u); },
  },
  Image: FakeImage, fetch: fakeFetch, setTimeout,
  Math, Number, String, Object, JSON, Map, Set, WeakMap, Array, Float64Array, Uint8Array, Uint8ClampedArray, Date, Promise, Error,
};
ctx.window = ctx;
ctx.globalThis = ctx;
vm.createContext(ctx);
for (const f of ["app.js", "fur_good_v2.js", "fur_good_v3.js"]) {
  if (!fs.existsSync(path.join(webDir, f))) continue;
  vm.runInContext(fs.readFileSync(path.join(webDir, f), "utf8"), ctx, { filename: f });
}
listeners["doc:DOMContentLoaded"]();

const wait = (ms) => new Promise((r) => setTimeout(r, ms));
(async () => {
  await wait(30);
  const rowTexts = (tbodyId) =>
    els[tbodyId] ? els[tbodyId].children.map((tr) => tr.children.map((td) => td.textContent)) : [];
  const ablationTexts = rowTexts("ablation-tbody");
  const subgroupTexts = rowTexts("subgroup-tbody");
  const modelCardNote = els["model-card-note"] ? els["model-card-note"].textContent : "";
  const subgroupNote = els["subgroup-note"] ? els["subgroup-note"].textContent : "";
  const subgroupErrHeader = els["subgroup-cmp-err-th"] ? els["subgroup-cmp-err-th"].textContent : "";
  const subgroupPredHeader = els["subgroup-cmp-pred-th"] ? els["subgroup-cmp-pred-th"].textContent : "";
  const before = els["score-prob"].textContent;
  const photosBefore = els["pet-photos"].value;
  listeners["local-photo-input:change"]({ target: { files: selectedFiles } });
  await wait(60);
  const after = els["score-prob"].textContent;
  const status = els["local-photo-status"].textContent;
  const photosAfter = els["pet-photos"].value;
  let afterCountChange = null;
  if (process.env.FG_PHOTOS_AFTER) {
    els["pet-photos"].value = process.env.FG_PHOTOS_AFTER;
    listeners["listing-form:input"]();
    afterCountChange = els["score-prob"].textContent;
  }
  console.log(JSON.stringify({
    before,
    after,
    afterCountChange,
    photosBefore,
    photosAfter,
    status,
    meters: els["photo-meters"] ? els["photo-meters"].children.length : 0,
    albumItems: els["album-list"] ? els["album-list"].children.length : 0,
    coverReco: els["cover-reco"] ? els["cover-reco"].textContent : "",
    rewrites: els["rewrite-list"] ? els["rewrite-list"].children.length : 0,
    advisoryHidden: els["img-advisory-note"].classes.has("hidden"),
    trainedNoteHidden: els["img-trained-note"].classes.has("hidden"),
    scoreMeta: els["score-meta"].textContent,
    injectedScripts,
    ablationRows: ablationTexts.length,
    subgroupRows: subgroupTexts.length,
    ablationTexts,
    subgroupTexts,
    modelCardNote,
    subgroupNote,
    subgroupErrHeader,
    subgroupPredHeader,
    revoked,
  }));
})();
