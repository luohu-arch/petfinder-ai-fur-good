#!/usr/bin/env node
/**
 * N-6 gate + v5.1 UI acceptance in a local headless Chrome (zero npm deps, DevTools Protocol over Node's
 * built-in WebSocket). Serves competitions/petfinder-ai-fur-good/web/ on 127.0.0.1 only, launches Chrome with
 * a throw-away profile and `--host-resolver-rules="MAP * ~NOTFOUND , EXCLUDE 127.0.0.1"`, fails every
 * non-loopback request at the Fetch layer and counts it, then:
 *
 *   1. Benchmarks the same-origin `simhash_lsh_v51.js` module Worker on 15,000 synthetic rows (the kit's seed-61
 *      generator) and, with --train-csv, on the real train.csv descriptions (text stays on this machine).
 *   2. For 1440x900 and 390x844 x en / ms / zh-Hans: horizontal overflow on all 4 tabs, console errors, R0–R3
 *      bands + Urgent Rescue Alert, suggestTier draft (C1–C7), 307-breed select, reliability plot, compare
 *      slider (keyboard), batch triage + similar-text Worker, ledger CSV and ranked CSV exports.
 *
 * Usage: node scripts/verify_v51_chrome.mjs [--out report.json] [--chrome <path>] [--train-csv <path>] [--runs 21]
 * Exit code 0 only if every check passes and the 15k Worker median is < 200 ms.
 */
import { spawn } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { startServer, WEB_DIR } from "./capture_v5_demo_clips.mjs";
import { parseCsv } from "../web/v5/v5_engine.js";

export const VIEWPORTS = Object.freeze([
  { name: "1440x900", width: 1440, height: 900, mobile: false, dpr: 1 },
  { name: "390x844", width: 390, height: 844, mobile: true, dpr: 3 },
]);
export const LOCALES = Object.freeze(["en", "ms", "zh-Hans"]);
export const GATE_MS = 200;
/** Form overrides that land in each 100+ day band with the shipped listing-only head (checked in the page). */
export const BAND_CASES = Object.freeze({
  R0: { Type: "1", Breed1: "307", Age: "2", PhotoAmt: "1", Description: "" },
  R1: { Type: "2", Breed1: "266", Age: "2", PhotoAmt: "0", Description: "Dog for adoption." },
  R2: { Type: "1", Breed1: "307", Age: "2", PhotoAmt: "0", Description: "" },
  R3: { Type: "1", Breed1: "307", Age: "12", PhotoAmt: "0", Description: "" },
});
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

/** Page-side scenario (runs inside the v5.1 page; returns plain JSON). */
const SCENARIO = `(async (BAND_CASES, BASE) => {
  const $ = (id) => document.getElementById(id);
  const wait = async (fn, ms = 20000) => { const t0 = performance.now(); while (performance.now() - t0 < ms) { if (fn()) return true; await new Promise((r) => setTimeout(r, 50)); } return false; };
  const out = { tabs: {}, bands: {}, errors: [] };
  out.modelReady = await wait(() => document.documentElement.dataset.modelReady === "1");
  const overflow = () => Math.max(0, document.documentElement.scrollWidth - document.documentElement.clientWidth);
  const visibleOverflowers = () => { const W = document.documentElement.clientWidth; const bad = []; for (const e of document.querySelectorAll("body *")) { if (e.closest(".table-wrap") || e.closest("[hidden]") || e.closest(".hidden") || e.closest(".visually-hidden") || e.closest(".sr-only") || e.classList.contains("skip")) continue; const r = e.getBoundingClientRect(); if (r.width > 0 && (r.right > W + 1 || r.left < -1)) bad.push((e.id || e.tagName.toLowerCase()) + ":" + Math.round(r.right)); } return bad.slice(0, 5); };
  const f = $("listing-form");
  const setForm = (rec) => { for (const [k, v] of Object.entries(rec)) { if (k === "Breed1") continue; if (f.elements[k]) { f.elements[k].value = v; if (k === "Type") f.elements[k].dispatchEvent(new Event("change")); } } $("breed-select").value = rec.Breed1; };
  for (const [band, over] of Object.entries(BAND_CASES)) {
    setForm({ ...BASE, ...over });
    f.requestSubmit();
    const alertShown = !$("urgent-alert").classList.contains("hidden");
    out.bands[band] = { got: document.documentElement.dataset.listingBand, alertShown, alertExpected: band === "R2" || band === "R3", chip: $("band-chip").textContent, p100: $("p100-line").textContent, live: $("alert-live").textContent, tips: $("whatif-list").children.length };
    if (band === "R3") {
      $("act-campaign").click();
      out.draft = { tier: document.documentElement.dataset.draftTier, check: $("draft-check").textContent, ok: $("draft-check").classList.contains("ok"), items: $("draft-items").children.length, impactSelected: $("tab-impact").getAttribute("aria-selected") };
      $("tab-listing").click();
    }
  }
  const sel = $("breed-select");
  f.elements.Type.value = "1"; f.elements.Type.dispatchEvent(new Event("change"));
  const dog = sel.querySelectorAll("option").length;
  const groupLabel = (sel.querySelector("optgroup") || {}).label || "";
  const enLang = sel.querySelectorAll("optgroup option[lang=en]").length;
  f.elements.Type.value = "2"; f.elements.Type.dispatchEvent(new Event("change"));
  const cat = sel.querySelectorAll("option").length;
  f.elements.Type.value = "1"; f.elements.Type.dispatchEvent(new Event("change"));
  out.breeds = { dog, cat, total: dog + cat, groupLabel, otherOptionsLangEn: enLang };
  for (const tab of ["listing", "studio", "impact", "batch"]) {
    $("tab-" + tab).click();
    await new Promise((r) => setTimeout(r, 120));
    out.tabs[tab] = { overflowPx: overflow(), offenders: visibleOverflowers() };
  }
  $("tab-batch").click();
  $("batch-sample").click();
  out.batchReady = await wait(() => document.documentElement.dataset.batchReady === "1");
  out.batch = { rows: $("batch-body").children.length, status: $("batch-status").textContent, urgent: $("urgent-status").textContent, dup: $("dup-batch-status").textContent, dupLines: $("dup-lines").children.length, worker: $("dup-worker-status").textContent };
  $("urgent-only").click();
  out.batch.urgentOnlyRows = $("batch-body").children.length;
  $("urgent-only").click();
  out.tabs.batchAfterRun = { overflowPx: overflow(), offenders: visibleOverflowers() };
  $("batch-download").click();
  const tri = (window.__furgoodLastCsv || {}).csv || "";
  out.triageCsv = { header: tri.split("\\n")[0], lines: tri.trim().split("\\n").length, hasRescuer: /RescuerID|demo-shelter|PetID/.test(tri) };
  const svg = document.querySelector("#reliability-plot svg");
  out.reliability = { svg: !!svg, dots: svg ? svg.querySelectorAll("circle").length : 0, whiskers: svg ? svg.querySelectorAll(".rel-whisker").length : 0, caption: (document.querySelector("#reliability-plot .rel-caption") || {}).textContent || "", tableRows: document.querySelectorAll("#reliability-plot table tr").length, labelled: svg ? svg.getAttribute("aria-labelledby") : null };
  out.bench51Rows = $("bench51-body").children.length;
  $("tab-impact").click();
  $("ledger-download").click();
  const led = (window.__furgoodLastCsv || {}).csv || "";
  out.ledger = { header: led.split("\\n")[0], lines: led.trim().split("\\n").length, rows: $("ledger-list").children.length, chain: $("ledger-chain").textContent, banner: $("ledger-banner").textContent };
  $("tab-studio").click();
  const c = document.createElement("canvas"); c.width = 640; c.height = 480; const g = c.getContext("2d");
  const gr = g.createLinearGradient(0, 0, 640, 480); gr.addColorStop(0, "#334"); gr.addColorStop(1, "#c96"); g.fillStyle = gr; g.fillRect(0, 0, 640, 480);
  const blob = await new Promise((r) => c.toBlob(r, "image/png"));
  const dt = new DataTransfer(); dt.items.add(new File([blob], "synthetic.png", { type: "image/png" }));
  $("photo-input").files = dt.files; $("photo-input").dispatchEvent(new Event("change"));
  const sliderReady = await wait(() => document.documentElement.dataset.sliderReady === "1");
  const cv = $("compare-canvas");
  cv.focus(); cv.dispatchEvent(new KeyboardEvent("keydown", { key: "ArrowRight", bubbles: true }));
  const afterRight = $("split").value;
  cv.dispatchEvent(new KeyboardEvent("keydown", { key: "Home", bubbles: true }));
  const afterHome = $("split").value;
  $("split").value = "70"; $("split").dispatchEvent(new Event("input"));
  await new Promise((r) => setTimeout(r, 60));
  $("enhance-btn").click();
  const enhanced = await wait(() => document.documentElement.dataset.enhanced === "1");
  out.slider = { ready: sliderReady, afterRight, afterHome, step: $("split").getAttribute("step"), aria: cv.getAttribute("aria-label"), canvas: cv.width + "x" + cv.height, enhanced };
  $("tab-listing").click();
  setForm({ ...BASE, ...BAND_CASES.R3 }); f.requestSubmit();
  $("act-poster").click();
  out.posterBadge = !$("urgent-poster-badge").classList.contains("hidden") && $("tab-studio").getAttribute("aria-selected") === "true";
  out.tabs.studioAfterPhoto = { overflowPx: overflow(), offenders: visibleOverflowers() };
  out.lang = document.documentElement.lang;
  out.innerHTMLWrites = typeof window.__innerHTMLWrites === "number" ? window.__innerHTMLWrites : null;
  return out;
})`;

function checkScenario(r, locale) {
  const fails = [];
  if (!r.modelReady) fails.push("model not ready");
  for (const [band, b] of Object.entries(r.bands)) {
    if (b.got !== band) fails.push(`band ${band} got ${b.got}`);
    if (b.alertShown !== b.alertExpected) fails.push(`alert ${band}`);
  }
  if (!r.draft || r.draft.tier !== "foster" || !r.draft.ok || r.draft.impactSelected !== "true") fails.push("R3 draft");
  if (r.breeds.total !== 307 || r.breeds.dog !== 241 || r.breeds.cat !== 66) fails.push(`breeds ${r.breeds.total}`);
  for (const [tab, x] of Object.entries(r.tabs)) if (x.overflowPx > 0 || x.offenders.length) fails.push(`overflow ${tab} ${x.overflowPx}px ${x.offenders.join(",")}`);
  if (!r.batchReady || r.batch.rows !== 12) fails.push("batch");
  if (!(r.batch.urgentOnlyRows > 0 && r.batch.urgentOnlyRows < 12)) fails.push("urgent-only filter");
  if (r.triageCsv.lines !== 13 || r.triageCsv.hasRescuer || !/p_100d,band_100d,dup_group$/.test(r.triageCsv.header)) fails.push("triage csv");
  if (!r.reliability.svg || r.reliability.dots < 5 || r.reliability.dots !== r.reliability.whiskers || !r.reliability.labelled) fails.push("reliability");
  if (r.ledger.lines !== 5 || !r.ledger.header.startsWith("entry_id,campaign_id")) fails.push("ledger csv");
  if (!r.slider.ready || r.slider.afterRight !== "55" || r.slider.afterHome !== "0" || !r.slider.enhanced) fails.push("slider");
  if (!r.posterBadge) fails.push("poster badge");
  const want = { en: "en", ms: "ms", "zh-Hans": "zh-Hans" }[locale];
  if (!String(r.lang).startsWith(want.slice(0, 2))) fails.push(`lang ${r.lang}`);
  return fails;
}

async function main(argv) {
  const a = { runs: 21 };
  for (let i = 0; i < argv.length; i += 1) {
    const k = argv[i];
    if (k === "--out") a.out = argv[++i];
    else if (k === "--chrome") a.chrome = argv[++i];
    else if (k === "--train-csv") a.trainCsv = argv[++i];
    else if (k === "--runs") a.runs = Number(argv[++i]);
    else throw new Error(`unknown argument ${k}`);
  }
  const chromePath = findChrome(a.chrome);
  if (!chromePath) throw new Error("local Chrome not found; pass --chrome <path>");
  const extra = {};
  if (a.trainCsv) {
    const recs = parseCsv(fs.readFileSync(a.trainCsv, "utf8"));
    extra["/__bench_real_texts.json"] = { type: "application/json", body: JSON.stringify(recs.map((r) => r.Description || "")) };
  }
  const { server, port } = await startServer(WEB_DIR, extra);
  const origin = `http://127.0.0.1:${port}`;
  const profile = fs.mkdtempSync(path.join(os.tmpdir(), "furgood-v51-chrome-"));
  const debugPort = 9300 + Math.floor(Math.random() * 500);
  const proc = spawn(chromePath, [
    "--headless=new", `--remote-debugging-port=${debugPort}`, `--user-data-dir=${profile}`, "--window-size=1440,900",
    "--no-first-run", "--no-default-browser-check", "--disable-background-networking", "--disable-sync", "--disable-component-update",
    "--disable-domain-reliability", "--disable-client-side-phishing-detection", "--metrics-recording-only", "--disable-extensions",
    "--host-resolver-rules=MAP * ~NOTFOUND , EXCLUDE 127.0.0.1", "about:blank",
  ], { stdio: "ignore" });
  const report = { chrome: null, origin: "127.0.0.1 (loopback only)", host: { cpus: os.cpus().length, loadavg_start: os.loadavg().map((x) => +x.toFixed(2)) }, external_requests: [], console_errors: [], requests_total: 0, bench: {}, matrix: [], ok: false };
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
    await cdp.send("Browser.setDownloadBehavior", { behavior: "deny" }).catch(() => {});
    let ctx = "";
    cdp.on("Runtime.consoleAPICalled", (p) => {
      if (p.type === "error" || p.type === "assert") report.console_errors.push(`${ctx} console.${p.type}: ${(p.args || []).map((x) => x.value || x.description).join(" ")}`);
    });
    cdp.on("Runtime.exceptionThrown", (p) => report.console_errors.push(`${ctx} exception: ${p.exceptionDetails.exception ? p.exceptionDetails.exception.description : p.exceptionDetails.text}`));
    cdp.on("Log.entryAdded", (p) => {
      if (p.entry.level === "error") report.console_errors.push(`${ctx} log: ${p.entry.text} ${p.entry.url || ""}`);
    });
    const evalJs = async (expression) => {
      const r = await cdp.send("Runtime.evaluate", { expression, awaitPromise: true, returnByValue: true });
      if (r.exceptionDetails) throw new Error(r.exceptionDetails.exception ? r.exceptionDetails.exception.description : r.exceptionDetails.text);
      return r.result.value;
    };
    // innerHTML tripwire: counts any write to Element.prototype.innerHTML / outerHTML / insertAdjacentHTML.
    await cdp.send("Page.addScriptToEvaluateOnNewDocument", {
      source: "window.__innerHTMLWrites=0;for(const p of ['innerHTML','outerHTML']){const d=Object.getOwnPropertyDescriptor(Element.prototype,p);Object.defineProperty(Element.prototype,p,{get:d.get,set(v){window.__innerHTMLWrites++;return d.set.call(this,v)},configurable:true})}const iah=Element.prototype.insertAdjacentHTML;Element.prototype.insertAdjacentHTML=function(...x){window.__innerHTMLWrites++;return iah.apply(this,x)};",
    });
    const load = async (vp, locale, extraQuery = "") => {
      await cdp.send("Emulation.setDeviceMetricsOverride", { width: vp.width, height: vp.height, deviceScaleFactor: vp.dpr, mobile: vp.mobile });
      await cdp.send("Emulation.setTouchEmulationEnabled", { enabled: vp.mobile });
      await cdp.send("Page.navigate", { url: `${origin}/v51/index.html?lang=${encodeURIComponent(locale)}${extraQuery}` });
      for (let i = 0; i < 200; i += 1) {
        if ((await evalJs("document.readyState === 'complete' && document.documentElement.dataset.modelReady !== undefined").catch(() => false))) return;
        await sleep(50);
      }
      throw new Error("page load timeout");
    };

    /* ---- 1. N-6 Worker benchmark (desktop viewport, en) ---- */
    ctx = "bench";
    await load(VIEWPORTS[0], "en", "&tab=batch");
    const syn = await evalJs(`(async () => { const m = await import("./app_v51.js"); return window.__furgoodDupBench(m.syntheticTexts(15000), ${a.runs}); })()`);
    report.bench.synthetic_15000 = syn;
    if (a.trainCsv) {
      report.bench.real_train_csv = await evalJs(`(async () => { const texts = await (await fetch("/__bench_real_texts.json")).json(); return window.__furgoodDupBench(texts, ${a.runs}); })()`);
    }
    report.bench.button = await evalJs(`(async () => { document.getElementById("dup-bench-run").click(); for (let i = 0; i < 600; i++) { const r = document.getElementById("dup-bench").dataset.result; if (r) return { status: document.getElementById("dup-bench").textContent, medianMs: JSON.parse(r).medianMs }; await new Promise((x) => setTimeout(x, 50)); } return null; })()`);
    report.host.loadavg_after_bench = os.loadavg().map((x) => +x.toFixed(2));

    /* ---- 2. viewport x locale matrix ---- */
    for (const vp of VIEWPORTS) {
      for (const locale of LOCALES) {
        ctx = `${vp.name}/${locale}`;
        const before = report.console_errors.length;
        await load(vp, locale);
        const r = await evalJs(`${SCENARIO}(${JSON.stringify(BAND_CASES)}, ${JSON.stringify(BASE)})`);
        const fails = checkScenario(r, locale);
        if (r.innerHTMLWrites !== 0) fails.push(`innerHTML writes ${r.innerHTMLWrites}`);
        if (report.console_errors.length > before) fails.push(`${report.console_errors.length - before} console errors`);
        report.matrix.push({ viewport: vp.name, locale, ok: fails.length === 0, fails, result: r });
      }
    }
    cdp.close();
  } finally {
    await new Promise((resolve) => {
      proc.once("exit", resolve);
      proc.kill("SIGTERM");
      setTimeout(resolve, 5000);
    });
    server.close();
    fs.rmSync(profile, { recursive: true, force: true, maxRetries: 5, retryDelay: 200 });
  }
  report.host.loadavg_end = os.loadavg().map((x) => +x.toFixed(2));
  const syn = report.bench.synthetic_15000;
  report.gate = { n6_15k_median_ms: syn ? +syn.medianMs.toFixed(2) : null, n6_15k_p95_ms: syn ? +syn.p95Ms.toFixed(2) : null, gate_ms: GATE_MS, pass: !!syn && syn.worker && syn.medianMs < GATE_MS };
  report.ok = report.gate.pass && report.external_requests.length === 0 && report.console_errors.length === 0 && report.matrix.length === 6 && report.matrix.every((m) => m.ok);
  if (a.out) fs.writeFileSync(a.out, JSON.stringify(report, null, 2) + "\n");
  const real = report.bench.real_train_csv;
  process.stdout.write(
    `chrome ${report.chrome} | worker 15k synthetic median ${syn.medianMs.toFixed(1)} ms p95 ${syn.p95Ms.toFixed(1)} ms (round-trip median ${syn.medianRoundTripMs.toFixed(1)} ms)` +
      (real ? ` | real ${real.n} median ${real.medianMs.toFixed(1)} ms p95 ${real.p95Ms.toFixed(1)} ms` : "") +
      ` | matrix ${report.matrix.filter((m) => m.ok).length}/${report.matrix.length} | external ${report.external_requests.length} | console errors ${report.console_errors.length} | ok ${report.ok}\n`,
  );
  for (const m of report.matrix) if (!m.ok) process.stdout.write(`FAIL ${m.viewport}/${m.locale}: ${m.fails.join("; ")}\n`);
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
