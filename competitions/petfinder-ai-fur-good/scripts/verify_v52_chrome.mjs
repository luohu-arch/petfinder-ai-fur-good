#!/usr/bin/env node
/**
 * v5.2 preview smoke test in a local headless Chrome (zero npm deps, DevTools Protocol over Node's built-in
 * WebSocket). Serves competitions/petfinder-ai-fur-good/web/ on 127.0.0.1 only, launches Chrome with a
 * throw-away profile and `--host-resolver-rules="MAP * ~NOTFOUND , EXCLUDE 127.0.0.1"`, fails and counts every
 * non-loopback request at the Fetch layer, and records console errors and innerHTML writes. Then:
 *
 *   1. 1440x900 and 390x844 x en / ms / zh-Hans on /v52/: model ready, no horizontal overflow on all 5 tabs,
 *      Judge evidence tab (12 rows, bundle SHA-256 recomputed and matching, 0 external requests),
 *      N-2 (the urgent alert is re-announced in the new language after a switch), Home/End/Arrow tab keys,
 *      a visible focus ring, batch triage + similar-text Worker.
 *   2. N-3 with a stub Worker that never replies and then crashes: on /v52/ the batch still finishes via the
 *      main-thread replay and the photo enhancer settles; the same stub on frozen /v51/ is recorded as the
 *      baseline (expected to hang, which is the bug N-3 fixes).
 *   3. Offline drill: opt in on /v52/offline.html, check 28/28 files cached and the bundle hash matching, STOP
 *      the local server, reload /v52/ and score a listing with no server at all, check both CSV downloads
 *      are named furgood-v52-*.csv (Item 418 N-3), then tap Remove twice with no server (Item 418 N-2: both
 *      taps end in "removed", regs=0, keys=0) and confirm a cache outside the furgood-v52- prefix survives.
 *
 * Usage: node scripts/verify_v52_chrome.mjs [--out report.json] [--chrome <path>]
 * Exit code 0 only if every check passes.
 */
import { spawn } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { startServer, WEB_DIR } from "./capture_v5_demo_clips.mjs";
import { VIEWPORTS, LOCALES, BAND_CASES } from "./verify_v51_chrome.mjs";
import { trV52 } from "../web/v52/i18n_v52_app.js";

const BASE = { Gender: "1", Color1: "1", Color2: "0", MaturitySize: "3", FurLength: "1", Vaccinated: "2", Dewormed: "2", Sterilized: "2", Health: "1", Quantity: "1", Fee: "0", State: "41326", VideoAmt: "0" };

function findChrome(explicit) {
  return [explicit, process.env.CHROME_PATH, "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome", "/usr/bin/google-chrome", "/usr/bin/chromium"].find((c) => c && fs.existsSync(c));
}

async function cdpTarget(port) {
  for (let i = 0; i < 150; i += 1) {
    try {
      const list = await (await fetch(`http://127.0.0.1:${port}/json/list`)).json();
      const page = list.find((x) => x.type === "page");
      if (page) return page.webSocketDebuggerUrl;
    } catch (_) {}
    await new Promise((r) => setTimeout(r, 100));
  }
  throw new Error("Chrome DevTools endpoint not reachable");
}

function cdpClient(wsUrl) {
  const ws = new WebSocket(wsUrl);
  let id = 0;
  const pending = new Map();
  const handlers = new Map();
  ws.onmessage = (ev) => {
    const msg = JSON.parse(ev.data);
    if (msg.id && pending.has(msg.id)) {
      const { resolve, reject } = pending.get(msg.id);
      pending.delete(msg.id);
      if (msg.error) reject(new Error(msg.error.message));
      else resolve(msg.result);
    } else if (msg.method && handlers.has(msg.method)) for (const fn of handlers.get(msg.method)) fn(msg.params);
  };
  return new Promise((resolve) => {
    ws.onopen = () =>
      resolve({
        send: (method, params = {}) =>
          new Promise((res, rej) => {
            id += 1;
            pending.set(id, { resolve: res, reject: rej });
            ws.send(JSON.stringify({ id, method, params }));
          }),
        on: (method, fn) => handlers.set(method, [...(handlers.get(method) || []), fn]),
        close: () => ws.close(),
      });
  });
}

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

/** Stub Worker installed only when the page URL has `crash=1`: never replies; window.__crashWorkers() fires onerror. */
const STUB_WORKER = `if (/[?&]crash=1\\b/.test(location.search)) {
  window.__stubWorkers = [];
  window.Worker = class StubWorker { constructor(url, opts) { this.url = String(url); this.name = (opts && opts.name) || ""; this.onmessage = null; this.onerror = null; this.posted = 0; window.__stubWorkers.push(this); } postMessage() { this.posted += 1; } terminate() {} addEventListener() {} };
  window.__crashWorkers = () => { let n = 0; for (const w of window.__stubWorkers) if (typeof w.onerror === "function") { w.onerror(new Event("error")); n += 1; } return n; };
}`;

const MATRIX = `(async (BAND_CASES, BASE, nextLocale) => {
  const $ = (id) => document.getElementById(id);
  const wait = async (fn, ms = 20000) => { const t0 = performance.now(); while (performance.now() - t0 < ms) { if (fn()) return true; await new Promise((r) => setTimeout(r, 50)); } return false; };
  const out = { tabs: {} };
  out.modelReady = await wait(() => document.documentElement.dataset.modelReady === "1");
  const overflow = () => Math.max(0, document.documentElement.scrollWidth - document.documentElement.clientWidth);
  const offenders = () => { const W = document.documentElement.clientWidth; const bad = []; for (const e of document.querySelectorAll("body *")) { if (e.closest(".table-wrap") || e.closest("[hidden]") || e.closest(".hidden") || e.closest(".visually-hidden") || e.closest(".sr-only") || e.classList.contains("skip")) continue; const r = e.getBoundingClientRect(); if (r.width > 0 && (r.right > W + 1 || r.left < -1)) bad.push((e.id || e.tagName.toLowerCase()) + ":" + Math.round(r.right)); } return bad.slice(0, 5); };
  for (const tab of ["listing", "studio", "impact", "batch", "evidence"]) { $("tab-" + tab).click(); await new Promise((r) => setTimeout(r, 100)); out.tabs[tab] = { overflowPx: overflow(), offenders: offenders() }; }
  const ev = (id) => document.querySelector('#evidence-body tr[data-ev="' + id + '"]');
  out.evidence = { rows: $("evidence-body").rows.length, bundleState: (ev("bundle").querySelector(".ev-live") || {}).dataset?.state, bundleValue: ev("bundle").querySelector(".ev-value").textContent, external: ev("external").querySelector(".ev-value").textContent, intro: $("ev-intro").textContent, firstHeader: ev("bundle").querySelector("th").textContent, links: document.querySelectorAll("#evidence-body a[href]").length, ext: document.documentElement.dataset.externalRequests };
  $("evidence-recheck").click();
  out.evidence.recheck = $("evidence-live").textContent;
  out.preview = $("preview-badge").textContent;
  /* keyboard: Home / End / ArrowLeft on the tab list */
  const key = (el, k) => el.dispatchEvent(new KeyboardEvent("keydown", { key: k, bubbles: true, cancelable: true }));
  $("tab-listing").click(); $("tab-listing").focus();
  key($("tab-listing"), "End"); const afterEnd = document.activeElement.id + ":" + $("tab-evidence").getAttribute("aria-selected");
  key($("tab-evidence"), "Home"); const afterHome = document.activeElement.id + ":" + $("tab-listing").getAttribute("aria-selected");
  key($("tab-listing"), "ArrowLeft"); const afterLeft = document.activeElement.id;
  $("tab-listing").click();
  out.keys = { afterEnd, afterHome, afterLeft, panelHidden: $("panel-evidence").hidden };
  /* focus ring */
  const btn = $("sample-listing"); btn.focus({ focusVisible: true });
  const cs = getComputedStyle(btn);
  out.focus = { matches: btn.matches(":focus-visible"), outlineStyle: cs.outlineStyle, outlineWidth: cs.outlineWidth, outlineColor: cs.outlineColor };
  out.skipTarget = $("main").getAttribute("tabindex");
  /* N-2: alert re-announced in the new language */
  const f = $("listing-form");
  for (const [k, v] of Object.entries({ ...BASE, ...BAND_CASES.R3 })) { if (k === "Breed1") continue; if (f.elements[k]) { f.elements[k].value = v; if (k === "Type") f.elements[k].dispatchEvent(new Event("change")); } }
  $("breed-select").value = BAND_CASES.R3.Breed1;
  f.requestSubmit();
  const before = $("alert-live").textContent;
  const bandBefore = document.documentElement.dataset.listingBand;
  $({ en: "lang-en", ms: "lang-bm", "zh-Hans": "lang-zh" }[nextLocale]).click();
  const after = $("alert-live").textContent;
  const titleAfter = $("alert-title").textContent;
  out.n2 = { bandBefore, before, after, titleAfter, changed: before !== after, startsWithTitle: after.startsWith(titleAfter + ":"), lang: document.documentElement.lang };
  /* batch + similar-text worker */
  $("tab-batch").click(); $("batch-sample").click();
  out.batchReady = await wait(() => document.documentElement.dataset.batchReady === "1");
  out.batchRows = $("batch-body").children.length;
  out.innerHTMLWrites = window.__innerHTMLWrites;
  return out;
})`;

function checkMatrix(r, locale, nextLocale) {
  const f = [];
  if (!r.modelReady) f.push("model not ready");
  for (const [tab, x] of Object.entries(r.tabs)) if (x.overflowPx > 0 || x.offenders.length) f.push(`overflow ${tab} ${x.overflowPx}px ${x.offenders.join(",")}`);
  if (r.evidence.rows !== 12) f.push(`evidence rows ${r.evidence.rows}`);
  if (r.evidence.bundleState !== "ev_live_match") f.push(`bundle live ${r.evidence.bundleState}`);
  if (!r.evidence.bundleValue.startsWith("bf84f90a4bc824d05e155852c7420daefa850ff3cb8451462ad149305fd6a06d")) f.push("bundle value");
  if (r.evidence.external !== "0" || r.evidence.ext !== "0") f.push(`external ${r.evidence.external}`);
  if (r.evidence.links < 8) f.push("evidence links");
  if (!r.evidence.recheck) f.push("recheck");
  if (!r.preview.includes("/v51/")) f.push("preview badge");
  if (r.keys.afterEnd !== "tab-evidence:true" || r.keys.afterHome !== "tab-listing:true" || r.keys.afterLeft !== "tab-evidence" || !r.keys.panelHidden) f.push(`keys ${JSON.stringify(r.keys)}`);
  if (!r.focus.matches || r.focus.outlineStyle !== "solid" || r.focus.outlineWidth !== "3px") f.push(`focus ${JSON.stringify(r.focus)}`);
  if (r.skipTarget !== "-1") f.push("skip target");
  if (r.n2.bandBefore !== "R3" || !r.n2.before || !r.n2.changed || !r.n2.startsWithTitle) f.push(`N-2 ${JSON.stringify(r.n2)}`);
  if (!String(r.n2.lang).startsWith(nextLocale.slice(0, 2))) f.push(`lang after switch ${r.n2.lang}`);
  if (!r.batchReady || r.batchRows !== 12) f.push("batch");
  if (r.innerHTMLWrites !== 0) f.push(`innerHTML writes ${r.innerHTMLWrites}`);
  return f;
}

const CRASH = `(async () => {
  const $ = (id) => document.getElementById(id);
  const wait = async (fn, ms) => { const t0 = performance.now(); while (performance.now() - t0 < ms) { if (fn()) return true; await new Promise((r) => setTimeout(r, 50)); } return false; };
  const out = {};
  out.modelReady = await wait(() => document.documentElement.dataset.modelReady === "1", 20000);
  out.stubs = (window.__stubWorkers || []).map((w) => w.name || w.url.split("/").pop());
  $("tab-batch").click(); $("batch-sample").click();
  await new Promise((r) => setTimeout(r, 400));
  out.dupPosted = (window.__stubWorkers || []).reduce((s, w) => s + w.posted, 0);
  out.batchReadyBeforeCrash = document.documentElement.dataset.batchReady === "1";
  out.crashed = window.__crashWorkers();
  out.batchReadyAfterCrash = await wait(() => document.documentElement.dataset.batchReady === "1", 3000);
  out.dupStatus = $("dup-batch-status").textContent;
  out.workerStatus = $("dup-worker-status").textContent;
  return out;
})`;

const CRASH_ENHANCE = `(async () => {
  const $ = (id) => document.getElementById(id);
  const wait = async (fn, ms) => { const t0 = performance.now(); while (performance.now() - t0 < ms) { if (fn()) return true; await new Promise((r) => setTimeout(r, 50)); } return false; };
  await wait(() => document.documentElement.dataset.modelReady === "1", 20000);
  $("tab-studio").click();
  const c = document.createElement("canvas"); c.width = 320; c.height = 240; const g = c.getContext("2d"); g.fillStyle = "#c96"; g.fillRect(0, 0, 320, 240);
  const blob = await new Promise((r) => c.toBlob(r, "image/png"));
  const dt = new DataTransfer(); dt.items.add(new File([blob], "synthetic.png", { type: "image/png" }));
  $("photo-input").files = dt.files; $("photo-input").dispatchEvent(new Event("change"));
  const photoReady = await wait(() => !$("enhance-btn").disabled, 5000);
  $("enhance-btn").click();
  await new Promise((r) => setTimeout(r, 300));
  const posted = (window.__stubWorkers || []).reduce((s, w) => s + w.posted, 0);
  const statusBefore = $("enhance-status").textContent;
  const crashed = window.__crashWorkers();
  const settled = await wait(() => $("enhance-status").textContent !== statusBefore, 3000);
  return { photoReady, posted, crashed, statusBefore, statusAfter: $("enhance-status").textContent, settled, workerStatus: $("worker-status").textContent };
})`;

const OFFLINE = {
  open: `(async () => { const wait = async (fn, ms) => { const t0 = performance.now(); while (performance.now() - t0 < ms) { if (fn()) return true; await new Promise((r) => setTimeout(r, 50)); } return false; }; await wait(() => document.documentElement.dataset.offlineReady === "1", 10000); const pre = await window.__furgoodOffline.check(); return { secure: window.isSecureContext, pre, status: document.getElementById("offline-status").textContent }; })()`,
  enable: `(async () => { const r = await window.__furgoodOffline.enable(); return { r, state: document.documentElement.dataset.offlineState, saved: document.documentElement.dataset.offlineSaved, status: document.getElementById("offline-status").textContent, controller: !!navigator.serviceWorker.controller }; })()`,
  scoreOffline: `(async () => { const $ = (id) => document.getElementById(id); const wait = async (fn, ms) => { const t0 = performance.now(); while (performance.now() - t0 < ms) { if (fn()) return true; await new Promise((r) => setTimeout(r, 50)); } return false; }; const ready = await wait(() => document.documentElement.dataset.modelReady === "1", 15000); $("tab-listing").click(); $("sample-listing").click(); const band = document.documentElement.dataset.listingBand; $("tab-batch").click(); $("batch-sample").click(); const batch = await wait(() => document.documentElement.dataset.batchReady === "1", 10000); $("tab-evidence").click(); const off = document.querySelector('#evidence-body tr[data-ev="offline"] .ev-live').dataset.state; const bundle = document.querySelector('#evidence-body tr[data-ev="bundle"] .ev-live').dataset.state; $("tab-batch").click(); window.__furgoodLastCsv = null; $("batch-download").click(); const triageCsv = (window.__furgoodLastCsv || {}).name || null; $("tab-impact").click(); window.__furgoodLastCsv = null; $("ledger-download").click(); const ledgerCsv = (window.__furgoodLastCsv || {}).name || null; return { ready, band, batch, off, bundle, triageCsv, ledgerCsv, controller: !!navigator.serviceWorker.controller }; })()`,
  /* Item 418 N-2: a cache outside the furgood-v52- prefix must survive removal. */
  foreign: `(async () => { const c = await caches.open("verify-foreign-cache"); await c.put("./verify-foreign", new Response("x")); return (await caches.keys()).includes("verify-foreign-cache"); })()`,
  remove: `(async () => { const wait = async (fn, ms) => { const t0 = performance.now(); while (performance.now() - t0 < ms) { if (fn()) return true; await new Promise((r) => setTimeout(r, 50)); } return false; }; await wait(() => document.documentElement.dataset.offlineReady === "1", 10000); await window.__furgoodOffline.remove(); const regs = (await navigator.serviceWorker.getRegistrations()).length; const keys = (await caches.keys()).filter((k) => k.startsWith("furgood-v52-")).length; return { state: document.documentElement.dataset.offlineState, regs, keys, status: document.getElementById("offline-status").textContent }; })()`,
};

async function main(argv) {
  const a = {};
  for (let i = 0; i < argv.length; i += 1) {
    const k = argv[i];
    if (k === "--out") a.out = argv[++i];
    else if (k === "--chrome") a.chrome = argv[++i];
    else throw new Error(`unknown argument ${k}`);
  }
  const chromePath = findChrome(a.chrome);
  if (!chromePath) throw new Error("local Chrome not found; pass --chrome <path>");
  let { server, port } = await startServer(WEB_DIR);
  const origin = `http://127.0.0.1:${port}`;
  const profile = fs.mkdtempSync(path.join(os.tmpdir(), "furgood-v52-chrome-"));
  const debugPort = 9300 + Math.floor(Math.random() * 500);
  const proc = spawn(chromePath, [
    "--headless=new", `--remote-debugging-port=${debugPort}`, `--user-data-dir=${profile}`, "--window-size=1440,900",
    "--no-first-run", "--no-default-browser-check", "--disable-background-networking", "--disable-sync", "--disable-component-update",
    "--disable-domain-reliability", "--disable-client-side-phishing-detection", "--metrics-recording-only", "--disable-extensions",
    "--host-resolver-rules=MAP * ~NOTFOUND , EXCLUDE 127.0.0.1", "about:blank",
  ], { stdio: "ignore" });
  const report = { chrome: null, origin: "127.0.0.1 (loopback only)", external_requests: [], console_errors: [], requests_total: 0, matrix: [], crash: {}, offline: {}, ok: false };
  try {
    const cdp = await cdpClient(await cdpTarget(debugPort));
    report.chrome = (await cdp.send("Browser.getVersion")).product;
    await cdp.send("Fetch.enable", { patterns: [{ urlPattern: "*" }] });
    cdp.on("Fetch.requestPaused", (p) => {
      const ok = p.request.url.startsWith(`${origin}/`) || /^(data|blob):/.test(p.request.url);
      report.requests_total += 1;
      if (!ok) report.external_requests.push(p.request.url);
      cdp.send(ok ? "Fetch.continueRequest" : "Fetch.failRequest", ok ? { requestId: p.requestId } : { requestId: p.requestId, errorReason: "BlockedByClient" }).catch(() => {});
    });
    await cdp.send("Runtime.enable");
    await cdp.send("Log.enable");
    await cdp.send("Page.enable");
    await cdp.send("Emulation.setFocusEmulationEnabled", { enabled: true });
    await cdp.send("Browser.setDownloadBehavior", { behavior: "deny" }).catch(() => {});
    let ctx = "";
    let expectNetErrors = false;
    cdp.on("Runtime.consoleAPICalled", (p) => {
      if (p.type === "error" || p.type === "assert") report.console_errors.push(`${ctx} console.${p.type}: ${(p.args || []).map((x) => x.value || x.description).join(" ")}`);
    });
    cdp.on("Runtime.exceptionThrown", (p) => report.console_errors.push(`${ctx} exception: ${p.exceptionDetails.exception ? p.exceptionDetails.exception.description : p.exceptionDetails.text}`));
    cdp.on("Log.entryAdded", (p) => {
      if (p.entry.level !== "error") return;
      if (expectNetErrors && p.entry.source === "network") return; // v5.1 baseline only (stub run); never on /v52/
      report.console_errors.push(`${ctx} log: ${p.entry.text} ${p.entry.url || ""}`);
    });
    const evalJs = async (expression) => {
      const r = await cdp.send("Runtime.evaluate", { expression, awaitPromise: true, returnByValue: true });
      if (r.exceptionDetails) throw new Error(r.exceptionDetails.exception ? r.exceptionDetails.exception.description : r.exceptionDetails.text);
      return r.result.value;
    };
    await cdp.send("Page.addScriptToEvaluateOnNewDocument", {
      source: "window.__innerHTMLWrites=0;for(const p of ['innerHTML','outerHTML']){const d=Object.getOwnPropertyDescriptor(Element.prototype,p);Object.defineProperty(Element.prototype,p,{get:d.get,set(v){window.__innerHTMLWrites++;return d.set.call(this,v)},configurable:true})}const iah=Element.prototype.insertAdjacentHTML;Element.prototype.insertAdjacentHTML=function(...x){window.__innerHTMLWrites++;return iah.apply(this,x)};",
    });
    await cdp.send("Page.addScriptToEvaluateOnNewDocument", { source: STUB_WORKER });
    const nav = async (url, readyExpr) => {
      await cdp.send("Page.navigate", { url });
      for (let i = 0; i < 200; i += 1) {
        if (await evalJs(`document.readyState === 'complete' && (${readyExpr})`).catch(() => false)) return;
        await sleep(50);
      }
      throw new Error(`page load timeout ${url}`);
    };
    const setVp = async (vp) => {
      await cdp.send("Emulation.setDeviceMetricsOverride", { width: vp.width, height: vp.height, deviceScaleFactor: vp.dpr, mobile: vp.mobile });
      await cdp.send("Emulation.setTouchEmulationEnabled", { enabled: vp.mobile });
    };

    /* ---- 1. viewport x locale matrix on /v52/ ---- */
    for (const vp of VIEWPORTS) {
      for (const locale of LOCALES) {
        ctx = `${vp.name}/${locale}`;
        const before = report.console_errors.length;
        await setVp(vp);
        await nav(`${origin}/v52/index.html?lang=${encodeURIComponent(locale)}`, "document.documentElement.dataset.modelReady !== undefined");
        const nextLocale = LOCALES[(LOCALES.indexOf(locale) + 1) % LOCALES.length];
        const r = await evalJs(`${MATRIX}(${JSON.stringify(BAND_CASES)}, ${JSON.stringify(BASE)}, ${JSON.stringify(nextLocale)})`);
        const fails = checkMatrix(r, locale, nextLocale);
        if (report.console_errors.length > before) fails.push(`${report.console_errors.length - before} console errors`);
        report.matrix.push({ viewport: vp.name, locale, switched_to: nextLocale, ok: fails.length === 0, fails, result: r });
      }
    }

    /* ---- 2. N-3: stub Worker that never replies, then crashes ---- */
    await setVp(VIEWPORTS[0]);
    ctx = "n3/v52";
    let before = report.console_errors.length;
    await nav(`${origin}/v52/index.html?lang=en&crash=1`, "document.documentElement.dataset.modelReady !== undefined");
    report.crash.v52_batch = await evalJs(`${CRASH}()`);
    await nav(`${origin}/v52/index.html?lang=en&crash=1`, "document.documentElement.dataset.modelReady !== undefined");
    report.crash.v52_enhance = await evalJs(`${CRASH_ENHANCE}()`);
    report.crash.v52_console_errors = report.console_errors.length - before;
    ctx = "n3/v51-baseline";
    before = report.console_errors.length;
    expectNetErrors = true;
    await nav(`${origin}/v51/index.html?lang=en&crash=1`, "document.documentElement.dataset.modelReady !== undefined");
    report.crash.v51_baseline_batch = await evalJs(`${CRASH}()`);
    await nav(`${origin}/v51/index.html?lang=en&crash=1`, "document.documentElement.dataset.modelReady !== undefined");
    report.crash.v51_baseline_enhance = await evalJs(`${CRASH_ENHANCE}()`);
    expectNetErrors = false;
    report.crash.v51_baseline_console_errors = report.console_errors.splice(before).length; // baseline only; not counted
    const c = report.crash;
    const crashFails = [];
    if (!c.v52_batch.modelReady || c.v52_batch.dupPosted < 1 || c.v52_batch.batchReadyBeforeCrash || c.v52_batch.crashed < 1 || !c.v52_batch.batchReadyAfterCrash || !c.v52_batch.dupStatus) crashFails.push("v52 batch did not recover");
    if (!c.v52_enhance.photoReady || c.v52_enhance.posted < 1 || c.v52_enhance.crashed < 1 || !c.v52_enhance.settled) crashFails.push("v52 enhancer did not settle");
    if (c.v52_console_errors !== 0) crashFails.push("v52 console errors under crash");
    if (c.v51_baseline_batch.batchReadyAfterCrash) crashFails.push("baseline unexpectedly recovered (stub not effective)");
    c.ok = crashFails.length === 0;
    c.fails = crashFails;

    /* ---- 3. offline drill ---- */
    ctx = "offline";
    before = report.console_errors.length;
    await nav(`${origin}/v52/offline.html?lang=en`, "document.documentElement.dataset.offlineReady === '1'");
    report.offline.open = await evalJs(OFFLINE.open);
    report.offline.enable = await evalJs(OFFLINE.enable);
    server.closeAllConnections();
    await new Promise((r) => server.close(r));
    report.offline.server_stopped = true;
    await nav(`${origin}/v52/index.html?lang=ms&tab=evidence`, "document.documentElement.dataset.modelReady !== undefined");
    report.offline.score_without_server = await evalJs(OFFLINE.scoreOffline);
    await nav(`${origin}/v52/offline.html?lang=en`, "document.documentElement.dataset.offlineReady === '1'");
    report.offline.foreign_before = await evalJs(OFFLINE.foreign);
    report.offline.remove = await evalJs(OFFLINE.remove);
    /* Item 418 N-2: a second tap on the same page, still with no server, must also end in st_removed. */
    report.offline.remove_again = await evalJs(OFFLINE.remove);
    report.offline.removed_text = trV52("en", "v52o.st_removed");
    report.offline.foreign_after = await evalJs(`(async () => { const keep = (await caches.keys()).includes("verify-foreign-cache"); await caches.delete("verify-foreign-cache"); return keep; })()`);
    report.offline.console_errors = report.console_errors.length - before;
    const o = report.offline;
    const offFails = [];
    if (!o.open.secure || (o.open.pre && o.open.pre.saved !== 0)) offFails.push("pre-state");
    if (o.enable.state !== "ready" || o.enable.saved !== "28/28" || !o.enable.controller) offFails.push(`enable ${JSON.stringify(o.enable)}`);
    const s = o.score_without_server;
    if (!s.ready || !s.band || !s.batch || s.off !== "ev_offline_on" || s.bundle !== "ev_live_match" || !s.controller) offFails.push(`offline scoring ${JSON.stringify(s)}`);
    if (s.triageCsv !== "furgood-v52-triage.csv" || s.ledgerCsv !== "furgood-v52-ledger.csv") offFails.push(`csv names ${s.triageCsv} ${s.ledgerCsv}`);
    for (const [k, rm] of [["remove", o.remove], ["remove_again", o.remove_again]]) {
      if (rm.state !== "removed" || rm.regs !== 0 || rm.keys !== 0 || rm.status !== o.removed_text) offFails.push(`${k} ${JSON.stringify(rm)}`);
    }
    if (!o.foreign_before || !o.foreign_after) offFails.push("foreign cache touched");
    if (o.console_errors !== 0) offFails.push("offline console errors");
    o.ok = offFails.length === 0;
    o.fails = offFails;
    cdp.close();
  } finally {
    await new Promise((resolve) => {
      proc.once("exit", resolve);
      proc.kill("SIGTERM");
      setTimeout(resolve, 5000);
    });
    if (server.listening) server.close();
    fs.rmSync(profile, { recursive: true, force: true, maxRetries: 5, retryDelay: 200 });
  }
  report.ok = report.external_requests.length === 0 && report.console_errors.length === 0 && report.matrix.length === 6 && report.matrix.every((m) => m.ok) && report.crash.ok && report.offline.ok;
  if (a.out) fs.writeFileSync(a.out, JSON.stringify(report, null, 2) + "\n");
  process.stdout.write(
    `chrome ${report.chrome} | matrix ${report.matrix.filter((m) => m.ok).length}/${report.matrix.length} | N-3 ${report.crash.ok} | offline ${report.offline.ok} | requests ${report.requests_total} | external ${report.external_requests.length} | console errors ${report.console_errors.length} | ok ${report.ok}\n`,
  );
  for (const m of report.matrix) if (!m.ok) process.stdout.write(`FAIL ${m.viewport}/${m.locale}: ${m.fails.join("; ")}\n`);
  for (const f of [...(report.crash.fails || []), ...(report.offline.fails || [])]) process.stdout.write(`FAIL ${f}\n`);
  for (const e of report.console_errors.slice(0, 10)) process.stdout.write(`ERR ${e}\n`);
  return report.ok ? 0 : 1;
}

const isMain = process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url);
if (isMain) {
  main(process.argv.slice(2)).then((code) => process.exit(code), (e) => {
    process.stderr.write(`${e.stack || e}\n`);
    process.exit(2);
  });
}
