/**
 * v5.2 preview tests (node --test, 0 network, 0 GPU, no train.csv needed).
 *
 * /v51/ frozen byte-for-byte; web/v52/app_v52.js reproducible from the frozen app_v51.js by
 * scripts/build_v52_preview.py; v5.1.1a N-1 behaviour; strings (L1 parity, L13 zero-English leakage,
 * neutral wording); HTML hygiene (CSP, local assets only, every #id the scripts need); evidence values
 * equal the sealed engine constants and appear verbatim in WRITEUP_V51.md; offline precache covers the
 * static import closure.
 */
import test from "node:test";
import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import { execFileSync } from "node:child_process";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const HERE = path.dirname(fileURLToPath(import.meta.url));
const COMP = path.resolve(HERE, "..");
const rel = (...p) => path.join(COMP, ...p);
const V51 = rel("web", "v51");
const V52 = rel("web", "v52");
const sha256 = (buf) => createHash("sha256").update(buf).digest("hex");
const readText = (p) => fs.readFileSync(p, "utf8");

const I5 = await import(rel("web", "v5", "i18n_v5.js"));
const E51 = await import(rel("web", "v51", "v51_engine.js"));
const I51 = await import(path.join(V51, "i18n_v51_app.js"));
const I52 = await import(path.join(V52, "i18n_v52_app.js"));
const EV = await import(path.join(V52, "evidence_v52.js"));
const OFF = await import(path.join(V52, "offline_v52.js"));

const NEUTRAL = new RegExp(["\\bsc" + "am", "\\bfr" + "aud", "\\bfa" + "ke\\b", "\\bche" + "at"].join("|"), "i");
const LOCS = ["en", "ms", "zh-Hans"];

/** Frozen /v51/ files and the sealed v5.1 bundle at commit 11b49a27979a. */
const FROZEN = {
  "web/v51/app_v51.js": "05e646e127458edc03458d8e49888cb7210350b3f68c10c80ed6fb5c6f246afd",
  "web/v51/breeds_v51.js": "df927bd3c8d97b137730cf855507f651a4368366285642ac7ae7bed6f041b615",
  "web/v51/i18n_v51_app.js": "ecda92ab91a35ae4de7f9e9959654afe080fe170fed45dab7dbb322e23646de5",
  "web/v51/i18n_v51_patch.js": "77e6f6f9cd9dd4f9780a25ffcbb58d9e2f1d490dde0b8301f66d24f1d405c3fc",
  "web/v51/index.html": "0b6e26b3aae487d72cda7d834059f4d47b53d98e1dd677f55fb85d78d15c89b7",
  "web/v51/ledger_v51.js": "69a5762c8e941b872f4f92ff8faa9d963cbfb7db3af78309af8e335c0cb30c11",
  "web/v51/reliability_plot_and_slider.js": "fb718531c4a7d9358483ab93574ae3c7d3366efb98dd043cffa052912b5d0e86",
  "web/v51/simhash_lsh_v51.js": "9e52a884ad4c08bde79d23a73072ab9b57f9f20166d00af64c0171d13468d33f",
  "web/v51/styles_v51.css": "81a9b91d6f94b9c7ccee2ab2dc56c884a44ecb24cd3f1249345a0b27218f8390",
  "web/v51/urgent_rescue_tier.js": "804f8547b98bbb2c6d596634614b1ffda2ccddc8731719e560b125546f242c9a",
  "web/v51/v51_engine.js": "7335e5b4186299437be6e2a23ea31031d6b9019e212d372e60fed0a178530a0b",
  "web/data/model_weights_v51.json": "bf84f90a4bc824d05e155852c7420daefa850ff3cb8451462ad149305fd6a06d",
};

test("v5.2: /v51/ files and the sealed v5.1 bundle are byte-identical to the frozen release", () => {
  for (const [f, h] of Object.entries(FROZEN)) assert.equal(sha256(fs.readFileSync(rel(...f.split("/")))), h, f);
  assert.equal(FROZEN["web/data/model_weights_v51.json"], E51.SEALED_BUNDLE_V51_SHA256);
});

test("v5.2: app_v52.js is exactly what build_v52_preview.py produces from the frozen app_v51.js", () => {
  const env = { ...process.env, PYTHONDONTWRITEBYTECODE: "1" };
  delete env.PYTHONWARNINGS;
  const out = execFileSync("python3", ["-B", "-W", "error", rel("scripts", "build_v52_preview.py"), "--check"], { env, encoding: "utf8" });
  const r = JSON.parse(out);
  assert.equal(r.check, "OK");
  assert.equal(r.source_sha256, FROZEN["web/v51/app_v51.js"]);
  assert.deepEqual(r.hunks.slice(0, 5), ["N-2a", "N-2b", "N-3a", "N-3b", "N-3c"]);
  const app = readText(path.join(V52, "app_v52.js"));
  assert.match(app, /state\.alertLocaleDirty = true;/);
  assert.match(app, /fresh \|\| wasHidden \|\| state\.alertLocaleDirty/);
  assert.match(app, /cb\(\{ ok: false, error: "worker_failed" \}\)/);
  assert.match(app, /for \(const cb of cbs\) cb\.replay\(\);/);
  assert.doesNotMatch(app, /from "\.\/(?:v51_engine|urgent_rescue_tier|simhash_lsh_v51|breeds_v51|reliability_plot_and_slider|ledger_v51|i18n_v51_app)\.js"/);
  assert.match(app, /new URL\("\.\.\/v51\/simhash_lsh_v51\.js", import\.meta\.url\)/);
  assert.match(app, /export const BUNDLE_URL = "\.\.\/data\/model_weights_v51\.json";/);
});

test("v5.2 N-1: trV52 never returns prototype members; v5.1 keys still resolve in every locale", () => {
  for (const loc of LOCS) {
    for (const k of ["toString", "__proto__", "constructor", "valueOf", "hasOwnProperty"]) assert.equal(I52.trV52(loc, k), k, `${loc}:${k}`);
    assert.equal(I52.trV52(loc, "v51.alert_title"), I52.STRINGS_V52_FULL[loc]["v51.alert_title"]);
  }
  assert.equal(I52.trV52("xx", "v52.tab_evidence"), "Judge evidence");
  assert.equal(I52.trV52("ms", "v52.preview_banner", { path: "/v51/" }), "Versi terdahulu kekal tersedia di /v51/ untuk pemulihan");
});

test("v5.2 strings: additive merge, L1 parity, L13 zero-English leakage, neutral wording, every used key exists", () => {
  const T = I52.STRINGS_V52_FULL;
  const nV51 = Object.keys(I51.STRINGS_V51_FULL.en).length;
  assert.equal(Object.keys(T.en).length, nV51 + Object.keys(I52.STRINGS_V52.en).length);
  assert.deepEqual(I5.checkParity(T).problems, []);
  assert.deepEqual(I5.checkZeroEnglishLeakage(T).hits, []);
  for (const loc of LOCS) for (const v of Object.values(T[loc])) assert.doesNotMatch(v, NEUTRAL);
  for (const f of ["index.html", "offline.html"]) {
    for (const m of readText(path.join(V52, f)).matchAll(/data-i18n="([^"]+)"/g)) assert.ok(Object.hasOwn(T.en, m[1]), `${f}: ${m[1]}`);
  }
  for (const f of ["app_v52.js", "offline_v52.js", "evidence_v52.js"]) {
    for (const m of readText(path.join(V52, f)).matchAll(/"((?:v52|v52o)\.[a-z0-9_]+)"/g)) assert.ok(Object.hasOwn(T.en, m[1]), `${f}: ${m[1]}`);
  }
});
test("v5.2 HTML: same CSP as v5.1, local assets only, no inline script/style/handlers, every #id the scripts need", () => {
  const csp = (s) => /http-equiv="Content-Security-Policy"\s+content="([^"]+)"/.exec(s)[1];
  const v51 = readText(path.join(V51, "index.html"));
  for (const [page, script] of [["index.html", "app_v52.js"], ["offline.html", "offline_v52.js"]]) {
    const html = readText(path.join(V52, page));
    assert.equal(csp(html), csp(v51), page);
    for (const r of [...html.matchAll(/\s(?:src|href)="([^"]+)"/g)].map((m) => m[1])) {
      if (r.startsWith("#") || r === "data:,") continue;
      assert.doesNotMatch(r, /^[a-z]+:/i, `${page}: non-local ref ${r}`);
      assert.ok(fs.existsSync(path.resolve(V52, r.split("?")[0])), `${page}: missing asset ${r}`);
    }
    for (const m of html.matchAll(/<script\b([^>]*)>([\s\S]*?)<\/script>/g)) { assert.match(m[1], /src="/); assert.equal(m[2].trim(), ""); }
    assert.doesNotMatch(html, /\sstyle="/);
    assert.doesNotMatch(html, /\son[a-z]+="/i);
    assert.match(html, /<main id="main" tabindex="-1">/);
    const ids = new Set([...html.matchAll(/\sid="([^"]+)"/g)].map((m) => m[1]));
    for (const m of readText(path.join(V52, script)).matchAll(/\$\("([a-z0-9-]+)"\)/g)) assert.ok(ids.has(m[1]), `${script} needs #${m[1]}`);
  }
  const html = readText(path.join(V52, "index.html"));
  const tabs = [...html.matchAll(/role="tab" id="(tab-[a-z]+)" aria-controls="(panel-[a-z]+)"/g)];
  assert.deepEqual(tabs.map((m) => m[1]), ["tab-listing", "tab-studio", "tab-impact", "tab-batch", "tab-evidence"]);
  for (const m of tabs) assert.match(html, new RegExp(`id="${m[2]}" role="tabpanel" aria-labelledby="${m[1]}"`));
  assert.match(html, /<th scope="col" data-i18n="v52\.ev_col_check">/);
});

test("v5.2 scripts: no innerHTML/eval/beacons; external URLs only as evidence link targets, never fetched", () => {
  for (const f of ["app_v52.js", "i18n_v52_app.js", "evidence_v52.js", "offline_v52.js", "sw_v52.js"]) {
    const s = readText(path.join(V52, f));
    assert.doesNotMatch(s, /\.innerHTML|outerHTML|insertAdjacentHTML|\beval\(|new Function|sendBeacon|XMLHttpRequest|WebSocket|EventSource/, f);
    assert.doesNotMatch(s, /@import|fonts\.googleapis|gstatic|cdn\.|googletagmanager|analytics\.js|sentry|unpkg|jsdelivr/i, f);
    const urls = s.match(/https?:\/\/[^\s"'`]+/g) || [];
    if (f === "evidence_v52.js") {
      for (const u of urls) assert.match(u, /^https:\/\/(?:github\.com\/luohu-arch\/petfinder-ai-fur-good\/blob\/|www\.kaggle\.com\/code\/kaee0088\/petfinder-v51-cpu-repro)/, u);
      assert.doesNotMatch(s, /fetch\(/);
    } else {
      assert.equal(urls.length, 0, `${f}: ${urls}`);
    }
  }
  const sw = readText(path.join(V52, "sw_v52.js"));
  assert.match(sw, /if \(url\.origin !== self\.location\.origin\) return;/);
  assert.match(sw, /if \(req\.method !== "GET"\) return;/);
  assert.doesNotMatch(readText(path.join(V52, "app_v52.js")), /serviceWorker\.register/); // opt-in: only offline.html registers
});

test("v5.2 evidence: every value equals the sealed engine constants and is quoted verbatim in WRITEUP_V51.md", () => {
  const rows = EV.evidenceRows(E51, { integrity: E51.SEALED_BUNDLE_V51_SHA256, bundleReady: true, external: 0, offline: false });
  const byId = Object.fromEntries(rows.map((r) => [r.id, r]));
  assert.deepEqual(Object.keys(byId), ["bundle", "commit", "ge3", "eq4", "loso", "calibration", "parity", "leak", "speed", "external", "offline", "partner"]);
  const M = E51.VERIFIED_METRICS_V51;
  assert.ok(byId.bundle.value.startsWith(E51.SEALED_BUNDLE_V51_SHA256));
  assert.equal(byId.bundle.live[0], "v52.ev_live_match");
  assert.equal(byId.ge3.value, "0.7072 / 0.7038 / 0.6954");
  assert.equal(byId.eq4.value, "0.7748 [0.7571–0.7934] / 0.7573 [0.7443–0.7696]");
  assert.equal(byId.loso.value, `${M.eq4_loso_selangor.batch.toFixed(4)} / ${M.eq4_loso_selangor.listing.toFixed(4)} · n = 8,714`);
  assert.equal(byId.calibration.value, "1.169 ∉ [0.92, 1.08] · 0.0161 > 0.010");
  assert.equal(byId.parity.value, "|Δz| ≤ 5.0e-13");
  assert.equal(byId.leak.value, "0 / 5,595 · 0 / 14,993");
  assert.equal(byId.speed.value, "119.8 ms / 133.8 ms · 21 runs");
  assert.equal(byId.commit.value, "bb04c28c3c21");
  assert.equal(byId.partner.live[0], "v52.ev_partner_none");
  const w = readText(rel("writeup", "WRITEUP_V51.md"));
  for (const quote of [
    "commit `bb04c28c3c21`", "0.7072", "0.7038", "0.6954", "0.7748** [0.7571, 0.7934]", "0.7573** [0.7443, 0.7696]",
    "median outer slope was 1.169", "[0.92, 1.08] gate", "ECE was 0.0161 against a 0.010 gate", "within 5.0e-13",
    "0/5,595 rescuer IDs and 0/14,993 pet IDs", "median of 119.8 ms (p95 133.8 ms, 21 runs)", "We claim no partners: all entries shown are synthetic examples.",
  ]) assert.ok(w.includes(quote), quote);
  assert.ok(w.includes("## 5. Campaign tiers and impact ledger"));
  assert.equal(byId.partner.source[1].n, "5");
});

test("v5.2 evidence live helpers: external-origin counting and bundle status", () => {
  const o = "http://127.0.0.1:8080";
  assert.equal(EV.isExternal("http://127.0.0.1:8080/data/model_weights_v51.json", o), false);
  assert.equal(EV.isExternal("../v51/v51_engine.js", o), false);
  assert.equal(EV.isExternal("data:image/png;base64,AA", o), false);
  assert.equal(EV.isExternal("blob:http://127.0.0.1:8080/x", o), false);
  assert.equal(EV.isExternal("https://example.org/a.js", o), true);
  assert.equal(EV.isExternal("http://localhost:8080/a.js", o), true);
  const win = { location: { origin: o }, performance: { getEntriesByType: () => [{ name: o + "/v52/app_v52.js" }, { name: "https://example.org/x" }] } };
  assert.equal(EV.countExternalResources(win), 1);
  const pinned = E51.SEALED_BUNDLE_V51_SHA256;
  assert.equal(EV.bundleLiveKey({ integrity: pinned, pinned }), "v52.ev_live_match");
  assert.equal(EV.bundleLiveKey({ integrity: "0".repeat(64), pinned }), "v52.ev_live_fail");
  assert.equal(EV.bundleLiveKey({ integrity: null, bundleReady: true, pinned }), "v52.ev_live_na");
  assert.equal(EV.bundleLiveKey({ integrity: null, loadFailed: true, pinned }), "v52.ev_live_fail");
  assert.equal(EV.bundleLiveKey({ pinned }), "v52.ev_live_pending");
});

test("v5.2 offline: precache covers the static import closure, cache name matches the service worker", () => {
  const m = JSON.parse(readText(path.join(V52, "precache_v52.json")));
  assert.equal(m.schema, "furgood_v52_precache/1");
  assert.match(readText(path.join(V52, "sw_v52.js")), new RegExp(`const CACHE = "${m.cache}";`));
  assert.ok(m.files.includes(m.bundle));
  assert.equal(new Set(m.files).size, m.files.length);
  for (const f of m.files) if (f !== "./") assert.ok(fs.existsSync(path.resolve(V52, f)), f);
  const need = new Set();
  const visit = (abs) => {
    const key = path.relative(V52, abs).split(path.sep).join("/");
    const k = key.startsWith(".") ? key : "./" + key;
    if (need.has(k)) return;
    need.add(k);
    if (!abs.endsWith(".js")) return;
    const s = readText(abs);
    for (const mm of s.matchAll(/(?:import|from)\s*\(?\s*"(\.{1,2}\/[^"]+)"|new URL\("(\.{1,2}\/[^"]+)", import\.meta\.url\)/g)) visit(path.resolve(path.dirname(abs), mm[1] || mm[2]));
  };
  for (const page of ["index.html", "offline.html"]) {
    need.add("./" + page);
    for (const mm of readText(path.join(V52, page)).matchAll(/\s(?:src|href)="([^"#][^"]*\.(?:js|css))"/g)) visit(path.resolve(V52, mm[1]));
  }
  need.add(m.bundle);
  for (const f of need) assert.ok(m.files.includes(f), `precache misses ${f}`);
  assert.deepEqual(OFF.readinessSummary({ saved: m.files.length, total: m.files.length, bundleSha: E51.SEALED_BUNDLE_V51_SHA256 }).state, "ready");
  assert.equal(OFF.readinessSummary({ saved: m.files.length, total: m.files.length, bundleSha: "x" }).statusKey, "v52o.st_mismatch");
  assert.equal(OFF.readinessSummary({ saved: 3, total: m.files.length, bundleSha: "" }).key, "v52o.st_partial");
});

test("v5.2 Item 418 N-1: fmtInt is linear and keeps the four sealed integers unchanged", () => {
  assert.equal(EV.fmtInt(249087), "249,087");
  assert.equal(EV.fmtInt(8714), "8,714");
  assert.equal(EV.fmtInt(5595), "5,595");
  assert.equal(EV.fmtInt(14993), "14,993");
  assert.equal(EV.fmtInt(0), "0");
  assert.equal(EV.fmtInt(999), "999");
  assert.equal(EV.fmtInt(1000), "1,000");
  assert.equal(EV.fmtInt(-1234567), "-1,234,567");
  assert.equal(EV.fmtInt("12.5"), "12.5");
  const big = "9".repeat(72000);
  const t0 = performance.now();
  const out = EV.fmtInt(big);
  const ms = performance.now() - t0;
  assert.equal(out.length, 72000 + 23999);
  assert.ok(ms < 40, `72,000-digit fmtInt took ${ms.toFixed(3)} ms`);
  assert.doesNotMatch(readText(path.join(V52, "evidence_v52.js")), /\(\?=\(\\d\{3\}\)\+/);
});

test("v5.2 Item 418 N-2: offline removal never reads the manifest and only touches furgood-v52-* caches", () => {
  const src = readText(path.join(V52, "offline_v52.js"));
  const body = /async function remove\(\) \{([\s\S]*?)\n  \}\n/.exec(src)[1];
  assert.doesNotMatch(body, /readManifest|fetch\(/);
  assert.match(body, /win\.caches\.keys\(\)/);
  assert.match(body, /isV52Cache\(k\)/);
  const m = JSON.parse(readText(path.join(V52, "precache_v52.json")));
  assert.ok(m.cache.startsWith(OFF.CACHE_PREFIX));
  assert.equal(OFF.isV52Cache(m.cache), true);
  assert.equal(OFF.isV52Cache("furgood-v52-old"), true);
  for (const other of ["furgood-v51-x", "other-furgood-v52-", "FURGOOD-V52-x", "", null, undefined, 52]) assert.equal(OFF.isV52Cache(other), false, String(other));
  assert.match(readText(path.join(V52, "sw_v52.js")), /k\.startsWith\("furgood-v52-"\)/);
});

test("v5.2 Item 418 N-3: CSV downloads are named furgood-v52-*, app_v51.js keeps its v5.1 names", () => {
  const app = readText(path.join(V52, "app_v52.js"));
  for (const kind of ["ledger", "triage"]) {
    assert.ok(app.includes(`win.__furgoodLastCsv = { name: "furgood-v52-${kind}.csv", csv };`), kind);
    assert.ok(app.includes(`download(csv, "furgood-v52-${kind}.csv");`), kind);
  }
  assert.doesNotMatch(app, /furgood-v51-/);
  const v51 = readText(path.join(V51, "app_v51.js"));
  assert.equal((v51.match(/furgood-v51-(?:ledger|triage)\.csv/g) || []).length, 4);
});

test("WRITEUP_V52.md <= 1,500 words, only the three release placeholders, evidence numbers quoted, L13 key count measurable", () => {
  const w = readText(rel("writeup", "WRITEUP_V52.md"));
  const words = (w.match(/\S+/g) || []).length;
  assert.ok(words <= 1500, `${words} words`);
  assert.deepEqual([...new Set(w.match(/\[\[PENDING_[A-Z0-9_]+\]\]/g))].sort(), ["[[PENDING_V52_CODE_COMMIT]]", "[[PENDING_V52_KEY_COUNT]]", "[[PENDING_V52_VIDEO_URL]]"]);
  for (const quote of ["0.7072", "0.7038", "0.6954", "0.7748** [0.7571, 0.7934]", "0.7573** [0.7443, 0.7696]", "median outer slope was 1.169", "[0.92, 1.08] gate",
    "ECE was 0.0161 against a 0.010 gate", "within 5.0e-13", "0/5,595 rescuer IDs and 0/14,993 pet IDs", "median of 119.8 ms (p95 133.8 ms, 21 runs)",
    "We claim no partners: all entries shown are synthetic examples.", "`bb04c28c3c21`", "Twelve rows", "even while offline"]) assert.ok(w.includes(quote), quote);
  const T = I52.STRINGS_V52_FULL;
  const n = Object.keys(T.en).length;
  for (const loc of LOCS) assert.equal(Object.keys(T[loc]).length, n, loc);
  assert.doesNotMatch(w, NEUTRAL);
});

test("v5.2 a11y CSS: focus ring colour has >= 3:1 contrast on white and on the page background", () => {
  const css = readText(path.join(V52, "styles_v52.css"));
  assert.match(css, /\[tabindex\]:focus-visible/);
  assert.match(css, /outline: 3px solid var\(--warn\)/);
  assert.match(css, /prefers-reduced-motion: reduce/);
  assert.match(css, /forced-colors: active/);
  const v5css = readText(rel("web", "v5", "styles_v5.css"));
  const hexOf = (name) => new RegExp(`--${name}: (#[0-9a-f]{6});`).exec(v5css)[1];
  const lum = (h) => {
    const c = [1, 3, 5].map((i) => parseInt(h.slice(i, i + 2), 16) / 255).map((v) => (v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4));
    return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2];
  };
  const ratio = (a, b) => { const [x, y] = [lum(a), lum(b)].sort((p, q) => q - p); return (x + 0.05) / (y + 0.05); };
  assert.ok(ratio(hexOf("warn"), "#ffffff") >= 3, "warn vs white");
  assert.ok(ratio(hexOf("warn"), hexOf("bg")) >= 3, "warn vs bg");
  assert.ok(ratio(hexOf("warn"), hexOf("warn-bg")) >= 3, "warn vs warn-bg");
});

test("v5.2 Item 455 I-2: banner and copy agree with WRITEUP_V52 (v5.2 is the app, /v51/ stays only for rollback)", () => {
  const T = I52.STRINGS_V52;
  const STALE = /preview|judged|pratonton|dinilai|预览|参评/i;
  for (const loc of LOCS) for (const [k, v] of Object.entries(T[loc])) assert.doesNotMatch(v, STALE, `${loc}: ${k}`);
  assert.equal(I52.trV52("en", "v52.preview_banner", { path: "/v51/" }), "The earlier version stays live at /v51/ for rollback");
  assert.equal(I52.trV52("zh-Hans", "v52.preview_banner", { path: "/v51/" }), "上一版本仍保留在 /v51/，可随时回退");
  const app = readText(path.join(V52, "app_v52.js"));
  assert.match(app, /^export const VERSION = "5\.2";$/m);
  assert.match(app, /t\("v52\.preview_banner", \{ path: "\/v51\/" \}\)/);
  for (const f of ["index.html", "offline.html"]) assert.doesNotMatch(readText(path.join(V52, f)).replace(/preview-badge/g, ""), STALE, f);
  const w = readText(rel("writeup", "WRITEUP_V52.md"));
  assert.match(w, /Live app: https:\/\/luohu-arch\.github\.io\/petfinder-ai-fur-good\/v52\/ \(`\/v51\/`, `\/v5\/` and the site root stay live, unchanged, for rollback\)/);
  assert.doesNotMatch(w, STALE);
});
