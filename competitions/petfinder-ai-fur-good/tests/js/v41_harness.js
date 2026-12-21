"use strict";
/**
 * Stubbed-DOM harness for web/judge_v41.js (cost calculator + action card).
 *
 * Usage: node v41_harness.js <web_dir> <scenario.json>
 *   scenario: { steps: [ {do: "pets", id: "calc-pets-input"|"calc-pets-range", value: "..."} |
 *                        {do: "lang", to: "bm"|"en"} | {do: "card"} | {do: "savePdf"} |
 *                        {do: "photoScored", prob: "41.0%", tip: "..."} ] }
 * Prints one JSON snapshot per step. Any innerHTML write is recorded and reported.
 */
const fs = require("fs");
const path = require("path");
const vm = require("vm");

const webDir = process.argv[2];
const scenario = JSON.parse(fs.readFileSync(process.argv[3], "utf8"));
const innerHtml = [];
const listeners = {};
const els = {};
let printed = 0;

function mkEl(id, tag) {
  const e = {
    id, tagName: tag || "div", value: "", children: [], className: "", attrs: {},
    _text: "",
    classList: {
      set: new Set(),
      contains(c) { return this.set.has(c); }, add(c) { this.set.add(c); }, remove(c) { this.set.delete(c); },
      toggle(c, on) { if (on) this.set.add(c); else this.set.delete(c); },
    },
    get textContent() { return this.children.length ? this.children.map((c) => c.textContent).join("") : this._text; },
    set textContent(v) { this.children = []; this._text = String(v); },
    set innerHTML(v) { innerHtml.push(String(v)); },
    appendChild(c) { this.children.push(c); return c; },
    replaceChildren(...nodes) { this.children = nodes; this._text = ""; },
    setAttribute(k, v) { this.attrs[k] = String(v); },
    addEventListener(ev, fn) { (listeners[id + ":" + ev] = listeners[id + ":" + ev] || []).push(fn); },
  };
  return e;
}

const formDefaults = {
  "pet-label": "Shelter Dog #104", "pet-type": "1", "pet-age": "72", "pet-photos": "0", "pet-fee": "100",
  "pet-vaccinated": "2", "pet-dewormed": "2", "pet-sterilized": "2", "pet-health": "2",
  "pet-desc": "URGENT FREE DOG",
};
const document = {
  documentElement: { lang: "en" },
  getElementById(id) {
    if (!els[id]) {
      els[id] = mkEl(id);
      if (formDefaults[id] !== undefined) els[id].value = formDefaults[id];
    }
    return els[id];
  },
  createElement(tag) { return mkEl("", tag); },
  addEventListener(ev, fn) { if (ev === "DOMContentLoaded") document._ready = fn; },
};
document.getElementById("score-prob").textContent = "62.5%";
document.getElementById("score-tier").textContent = "High Urgency";
document.getElementById("score-tier").classList.add("tier-high");
document.getElementById("synthetic-banner").classList.add("hidden");
const tips = document.getElementById("tips-list");
for (const s of ["Add a clearer photo (-8.1 pts)", "Mark vaccinated (-3.0 pts)", "Write 40+ words (-2.2 pts)", "Fourth tip"]) {
  const li = mkEl("", "li");
  li.textContent = s;
  tips.appendChild(li);
}

const win = { document, print() { printed += 1; }, FurGoodApp: { onReady: [], onPhotoScored: [] } };
win.window = win;
const ctx = vm.createContext(Object.assign(win, { console, Number, Math, String, Array, Object, Date, JSON, RegExp }));
vm.runInContext(fs.readFileSync(path.join(webDir, "judge_v41.js"), "utf8"), ctx, { filename: "judge_v41.js" });
document._ready();

function fire(id, ev, target) {
  for (const fn of listeners[id + ":" + ev] || []) fn({ target, preventDefault() {} });
}

function texts(id) {
  return document.getElementById(id).children.map((c) => c.textContent);
}

const out = [];
for (const step of scenario.steps) {
  if (step.do === "pets") {
    const node = document.getElementById(step.id);
    node.value = step.value;
    fire(step.id, step.id === "calc-pets-range" ? "input" : "change", node);
  } else if (step.do === "lang") {
    fire(step.to === "bm" ? "lang-bm" : "lang-en", "click", {});
  } else if (step.do === "card") {
    fire("action-build", "click", {});
  } else if (step.do === "photoScored") {
    // Simulates app.js finishing async #local-photo-input scoring with a new score + tips.
    document.getElementById("score-prob").textContent = step.prob;
    const li = mkEl("", "li");
    li.textContent = step.tip;
    document.getElementById("tips-list").children.unshift(li);
    for (const fn of win.FurGoodApp.onPhotoScored) fn({});
  } else if (step.do === "savePdf") {
    fire("action-save-pdf", "click", {});
  }
  const rows = document.getElementById("calc-tbody").children.map((tr) => tr.children.map((td) => td.textContent).join(" | "));
  out.push({
    input: document.getElementById("calc-pets-input").value,
    range: document.getElementById("calc-pets-range").value,
    note: document.getElementById("calc-note").textContent,
    edge: rows[0] || "",
    rows,
    formula: texts("calc-formula").join("\n"),
    card: {
      heading: document.getElementById("ac-heading").textContent,
      title: document.getElementById("ac-title").textContent,
      risk: document.getElementById("ac-risk").textContent,
      todo: texts("ac-todo"),
      tips: texts("ac-tips"),
      footer: document.getElementById("ac-footer").textContent,
    },
    cardHidden: document.getElementById("action-card").classList.contains("hidden"),
    printed,
    innerHtml,
  });
}
process.stdout.write(JSON.stringify(out));
