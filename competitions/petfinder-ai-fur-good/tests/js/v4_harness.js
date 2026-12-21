"use strict";
/**
 * Stubbed-DOM regression harness for the v4 shelter add-ons (web/shelter_v4.js)
 * running on top of the unchanged v2/v3 app (app.js, fur_good_v2.js, fur_good_v3.js)
 * and web/micro_cnn.js.
 *
 * Usage: node v4_harness.js <web_dir> <scenario.json>
 *   scenario: { weights?: <path to model_weights.json override>, photos?: "3",
 *               steps: [ {do: "lang", to: "bm"|"en"} | {do: "picker", files: [names]} |
 *                        {do: "setPhotos", value: "0"} | {do: "csv", text: "..."} |
 *                        {do: "csvFile", text: "...", size?: n} | {do: "csvSample"} |
 *                        {do: "download"} | {do: "mainUpload", files: [names]} ] }
 * File names drive the fake pixels: "dark", "bright", "flat", "blurry" change the
 * image statistics; "corrupt" fires onerror. Prints one JSON snapshot per step.
 */
const fs = require("fs");
const path = require("path");
const vm = require("vm");

const webDir = process.argv[2];
const scenario = JSON.parse(fs.readFileSync(process.argv[3], "utf8"));
const weightsOverride = scenario.weights ? fs.readFileSync(scenario.weights, "utf8") : null;

const els = {};
const listeners = {};
const created = [];
const nonEmptyInnerHtml = [];
const revoked = [];
const blobs = [];
const clicks = [];
const defaults = {
  "pet-type": "1", "pet-age": "24", "pet-breed": "mixed", "pet-gender": "1", "pet-size": "2",
  "pet-vaccinated": "2", "pet-dewormed": "2", "pet-sterilized": "2", "pet-health": "1",
  "pet-fee": "0", "pet-quantity": "1", "pet-photos": scenario.photos || "3", "pet-video": "0", "pet-fur": "2",
  "pet-colors": "2", "pet-desc": "Friendly dog looking for a home.", "pet-label": "Dog",
  "sponsor-match": "0.15", "pledge-amount": "12",
};

function hashStr(s) {
  let h = 2166136261;
  for (let i = 0; i < s.length; i += 1) h = Math.imul(h ^ s.charCodeAt(i), 16777619) >>> 0;
  return h;
}

function pixelFor(src, i, w) {
  const name = String(src);
  const x = i % w;
  const y = Math.floor(i / w);
  const h = hashStr(name);
  let base = 90 + (h % 60);
  let amp = 80;
  if (name.includes("dark")) { base = 18; amp = 10; }
  if (name.includes("bright")) { base = 225; amp = 25; }
  if (name.includes("flat")) amp = 2;
  const blurry = name.includes("blurry");
  const v = blurry ? Math.sin(x / 40) * amp + Math.cos(y / 50) * amp : ((x * 37 + y * 91 + (h % 97)) % 160) - 80 + (amp - 80);
  const clamp = (q) => Math.max(0, Math.min(255, Math.round(q)));
  return [clamp(base + v), clamp(base * 0.8 + v * 0.7 + (h % 23)), clamp(base * 0.6 + v * 0.4)];
}

let ctx;
function mkEl(id, tag) {
  const el = {
    id, tagName: tag || "div", value: "", textContent: "", style: {}, dataset: {}, children: [], attrs: {},
    disabled: false, classes: new Set(id === "x" ? [] : ["hidden"]),
    options: [{ text: "Vaccination", dataset: { goal: "60", amount: "12" } }], selectedIndex: 0,
    appendChild(c) {
      this.children.push(c);
      if (c.tagName === "script" && c.src) {
        setTimeout(() => {
          vm.runInContext(fs.readFileSync(path.join(webDir, c.src), "utf8"), ctx, { filename: c.src });
          if (c.onload) c.onload();
        }, 0);
      }
    },
    prepend(c) { this.children.unshift(c); },
    remove() { this.removed = true; },
    setAttribute(k, v) { this.attrs[k] = String(v); },
    addEventListener(ev, fn) { (listeners[id + ":" + ev] = listeners[id + ":" + ev] || []).push(fn); },
    click() { clicks.push({ tag: this.tagName, href: this.href, download: this.download }); },
    getContext() {
      const owner = this;
      let drawn = null;
      return {
        drawImage(img) { drawn = img; },
        getImageData(_x, _y, w, h) {
          const data = new Uint8ClampedArray(w * h * 4);
          const src = drawn ? drawn._src : "none";
          for (let i = 0; i < w * h; i += 1) {
            const [r, g, b] = pixelFor(src, i, w);
            data[i * 4] = r; data[i * 4 + 1] = g; data[i * 4 + 2] = b; data[i * 4 + 3] = 255;
          }
          owner.read = true;
          return { data };
        },
      };
    },
  };
  let html = "";
  Object.defineProperty(el, "innerHTML", {
    get() { return html; },
    set(v) {
      html = String(v);
      if (html !== "") nonEmptyInnerHtml.push({ id, value: html });
      el.children.length = 0;
    },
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
  documentElement: { lang: "en" },
  getElementById(id) {
    if (!els[id]) {
      els[id] = mkEl(id);
      if (defaults[id] !== undefined) els[id].value = defaults[id];
    }
    return els[id];
  },
  createElement(tag) {
    created.push(tag);
    return mkEl("x", tag);
  },
  createTextNode(t) { return { t, textContent: t }; },
  addEventListener(ev, fn) { (listeners["doc:" + ev] = listeners["doc:" + ev] || []).push(fn); },
};

function FakeImage() {
  this.naturalWidth = 640;
  this.naturalHeight = 480;
}
Object.defineProperty(FakeImage.prototype, "src", {
  set(v) {
    this._src = v;
    if (String(v).includes("corrupt")) {
      setTimeout(() => this.onerror && this.onerror(), 0);
      return;
    }
    if (String(v).includes("small")) {
      this.naturalWidth = 90;
      this.naturalHeight = 70;
    }
    setTimeout(() => this.onload && this.onload(), 0);
  },
  get() { return this._src; },
});

function FakeBlob(parts, opts) {
  this.text = parts.join("");
  this.type = (opts && opts.type) || "";
  blobs.push(this);
}

async function fakeFetch(url) {
  const body = url.endsWith("model_weights.json") && weightsOverride ? weightsOverride : fs.readFileSync(path.join(webDir, url), "utf8");
  return { ok: true, json: async () => JSON.parse(body) };
}

let blobCounter = 0;
ctx = {
  document, console, performance: { now: () => 0 }, navigator: {},
  URL: {
    createObjectURL: (f) => (f instanceof FakeBlob ? `blob:download/${(blobCounter += 1)}` : `blob:local-photo/${(f && f.name) || "photo"}`),
    revokeObjectURL(u) { revoked.push(u); },
  },
  Image: FakeImage, Blob: FakeBlob, fetch: fakeFetch, setTimeout, atob: (b) => Buffer.from(b, "base64").toString("binary"),
  Math, Number, String, Object, JSON, Map, Set, WeakMap, Array, Float64Array, Int8Array, Uint8Array, Uint8ClampedArray,
  Date, Promise, Error, RegExp,
};
ctx.window = ctx;
ctx.globalThis = ctx;
vm.createContext(ctx);
for (const f of ["app.js", "fur_good_v2.js", "fur_good_v3.js", "micro_cnn.js", "shelter_v4.js"]) {
  vm.runInContext(fs.readFileSync(path.join(webDir, f), "utf8"), ctx, { filename: f });
}
for (const fn of listeners["doc:DOMContentLoaded"] || []) fn();

const fire = (id, ev, arg) => {
  for (const fn of listeners[id + ":" + ev] || []) fn(arg);
};
const wait = (ms) => new Promise((r) => setTimeout(r, ms));
const textOf = (node) => {
  if (!node) return "";
  if (node.t !== undefined) return node.t;
  return [node.textContent || ""].concat((node.children || []).map(textOf)).join("");
};
const listTexts = (id) => (els[id] ? els[id].children.map(textOf) : []);
const rowTexts = (id) => (els[id] ? els[id].children.map((tr) => tr.children.map((td) => td.textContent)) : []);
const fileObj = (name, text, size) => ({
  name,
  type: name.endsWith(".csv") ? "text/csv" : "image/jpeg",
  size: size === undefined ? (text ? text.length : 1000) : size,
  text: async () => text || "",
});

function snapshot(step) {
  const v4 = ctx.FurGoodV4;
  return {
    step,
    lang: v4.getLanguage(),
    htmlLang: document.documentElement.lang,
    scoreProb: els["score-prob"] ? els["score-prob"].textContent : "",
    labels: {
      age: els["lbl-pet-age"] ? els["lbl-pet-age"].textContent : "",
      photos: els["lbl-pet-photos"] ? els["lbl-pet-photos"].textContent : "",
      bcp: els["h-bcp"] ? els["h-bcp"].textContent : "",
      csv: els["h-csv"] ? els["h-csv"].textContent : "",
      score: els["btn-score"] ? els["btn-score"].textContent : "",
      thRisk: els["th-csv-risk"] ? els["th-csv-risk"].textContent : "",
    },
    langPressed: { en: els["lang-en"] ? els["lang-en"].attrs["aria-pressed"] : null, bm: els["lang-bm"] ? els["lang-bm"].attrs["aria-pressed"] : null },
    tips: listTexts("tips-list"),
    rewrites: listTexts("rewrite-list"),
    photoTips: listTexts("photo-tips"),
    meters: listTexts("photo-meters"),
    modelStatus: els["bcp-model-status"] ? els["bcp-model-status"].textContent : "",
    bcpReco: els["bcp-reco"] ? els["bcp-reco"].textContent : "",
    bcpItems: listTexts("bcp-list"),
    bcpThumbs: els["bcp-list"] ? els["bcp-list"].children.map((li) => (li.children[0] || {}).src) : [],
    ranking: v4.state.picker.ranking
      ? {
          scoring_active: v4.state.picker.ranking.scoring_active,
          reason: v4.state.picker.ranking.reason,
          student_used: v4.state.picker.ranking.student_used,
          order: v4.state.picker.ranking.ranked.map((c) => c.index),
          probs: v4.state.picker.ranking.ranked.map((c) => c.probability),
          lifts: v4.state.picker.ranking.ranked.map((c) => c.lift),
        }
      : null,
    csvStatus: els["csv-status"] ? els["csv-status"].textContent : "",
    csvRows: rowTexts("csv-tbody"),
    csvDownloadDisabled: els["csv-download"] ? els["csv-download"].disabled : null,
    download: blobs.length ? blobs[blobs.length - 1].text : null,
    clicks,
    revoked,
    createdImgCount: created.filter((t) => t === "img").length,
    createdScriptCount: created.filter((t) => t === "script").length,
    nonEmptyInnerHtml,
    albumItems: els["album-list"] ? els["album-list"].children.length : 0,
    albumTexts: listTexts("album-list"),
    coverReco: els["cover-reco"] ? els["cover-reco"].textContent : "",
    localPhotoStatus: els["local-photo-status"] ? els["local-photo-status"].textContent : "",
  };
}

(async () => {
  await wait(40);
  const out = [snapshot("loaded")];
  for (const step of scenario.steps || []) {
    if (step.do === "lang") fire(step.to === "bm" ? "lang-bm" : "lang-en", "click");
    if (step.do === "picker") fire("bcp-input", "change", { target: { files: step.files.map((n) => fileObj(n)) } });
    if (step.do === "drop") fire("bcp-drop", "drop", { preventDefault() {}, dataTransfer: { files: step.files.map((n) => fileObj(n)) } });
    if (step.do === "setPhotos") {
      els["pet-photos"].value = step.value;
      fire("listing-form", "input");
    }
    if (step.do === "csv") ctx.FurGoodV4.triageText(step.text);
    if (step.do === "csvFile") fire("csv-input", "change", { target: { files: [fileObj("shelter.csv", step.text, step.size)] } });
    if (step.do === "csvSample") fire("csv-sample", "click");
    if (step.do === "download") fire("csv-download", "click");
    if (step.do === "mainUpload") fire("local-photo-input", "change", { target: { files: step.files.map((n) => fileObj(n)) } });
    await wait(step.do === "picker" || step.do === "drop" || step.do === "mainUpload" || step.do === "csvFile" ? 250 : 40);
    // Under heavy CPU load decoding + scoring can outlast the fixed wait: poll (max 10 s)
    // until the picker leaves its "analyzing" state instead of snapshotting mid-run.
    if (step.do === "picker" || step.do === "drop") {
      const busy = [ctx.FurGoodV4.STRINGS.en["bcp.analyzing"], ctx.FurGoodV4.STRINGS.bm["bcp.analyzing"]];
      for (let ms = 0; ms < 10000 && busy.includes(els["bcp-reco"].textContent); ms += 50) await wait(50);
    }
    out.push(snapshot(step.do));
  }
  console.log(JSON.stringify(out));
})();
