/**
 * v5.1 four-head bundle tests (node --test, 0 network, 0 GPU).
 *
 * JS-vs-Python end-to-end parity of all 4 heads (`>= 3` and `== 4`, batch and listing-only) on the real
 * Fold 1 validation rows, re-scored with the UNCHANGED `web/v5/v5_engine.js` feature code from raw train.csv
 * against tests/fixtures/v51_fold1_parity_ref.json; size budget; ID-free; rollback bundles untouched.
 *
 * Needs the official train.csv (PETFINDER_TRAIN_CSV, data/raw/train.csv, or the main checkout).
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
const sha256 = (buf) => createHash("sha256").update(buf).digest("hex");
const ENG = await import(rel("web", "v5", "v5_engine.js"));

const V41_SHA = "3776db3b243031c0a13760643f04d962824168796914a2af5abed78470df556b";
const V5_SHA = "6c277f7df1cab4df4076f5c7a87d723cf0617b59af6f55f989b06bc5a2a912aa";
const HEADS = ["v51_student", "v51_student_listing_only", "v51_s4_student", "v51_s4_student_listing_only"];
const PARITY_TOL = 1e-4;

const blob = fs.readFileSync(rel("web", "data", "model_weights_v51.json"));
const bundle = JSON.parse(blob.toString("utf8"));
const fixture = JSON.parse(fs.readFileSync(rel("tests", "fixtures", "v51_fold1_parity_ref.json"), "utf8"));

function resolveTrainCsv() {
  const cands = [];
  if (process.env.PETFINDER_TRAIN_CSV) cands.push(process.env.PETFINDER_TRAIN_CSV);
  cands.push(rel("data", "raw", "train.csv"));
  try {
    const common = execFileSync("git", ["-C", COMP, "rev-parse", "--path-format=absolute", "--git-common-dir"], { encoding: "utf8", stdio: ["ignore", "pipe", "ignore"] }).trim();
    cands.push(path.join(path.dirname(common), "competitions", "petfinder-ai-fur-good", "data", "raw", "train.csv"));
  } catch (_) {}
  return cands.find((p) => fs.existsSync(p)) || null;
}
const TRAIN_CSV = resolveTrainCsv();

function scoreHead(name, records, shelter) {
  const model = bundle.models[name];
  return records.map((r, i) => {
    const feats = ENG.featureMap(r, bundle, shelter ? shelter[i] : null);
    const x = model.features.map((f) => {
      const v = feats[f];
      if (typeof v !== "number" || !Number.isFinite(v)) throw new Error(`missing feature ${f}`);
      return v;
    });
    return ENG.treesZ(model, x);
  });
}

test("v5.1 bundle: schema, 4 heads, <= 320 KB, <= 160 depth-3 trees per head", () => {
  assert.equal(bundle.schema, "fur_good_v51_edge_dual_target_student");
  assert.deepEqual(Object.keys(bundle.models).sort(), [...HEADS].sort());
  assert.ok(blob.length <= 320000, `bundle ${blob.length} B`);
  for (const name of HEADS) {
    const m = bundle.models[name];
    assert.equal(m.compare, "float32(x) <= threshold");
    assert.ok(m.trees.length <= 160);
    for (const nodes of m.trees) assert.ok(nodes.length <= 15, "depth <= 3");
    assert.equal(m.platt.length, 2);
    assert.ok(m.platt[1] > 0, "monotone calibration");
  }
  for (const name of ["v51_student_listing_only", "v51_s4_student_listing_only"]) {
    assert.ok(!bundle.models[name].features.some((f) => f.startsWith("sh_")), "listing-only must be shelter-free");
  }
  assert.ok(bundle.models.v51_s4_student.features.includes("sh_count_log"));
});

test("rollback bundles untouched (v5 sealed, v4.1)", () => {
  assert.equal(sha256(fs.readFileSync(rel("web", "data", "model_weights_v5.json"))), V5_SHA);
  assert.equal(sha256(fs.readFileSync(rel("web", "data", "model_weights_v4_1.json"))), V41_SHA);
  assert.equal(sha256(fs.readFileSync(rel("web", "data", "model_weights.json"))), V41_SHA);
});

test("v5.1 bundle and fixture carry no 32-hex RescuerID-like or PetID-like tokens", () => {
  for (const text of [blob.toString("utf8"), JSON.stringify(fixture)]) {
    assert.equal((text.match(/\b[0-9a-f]{32}\b/g) || []).length, 0);
    assert.equal((text.match(/\b[0-9a-zA-Z]{9}\b/g) || []).filter((t) => /[a-z]/.test(t) && /[0-9]/.test(t)).length, 0);
  }
});

test("JS-vs-Python parity on real Fold 1 rows: all 4 heads max|dz| <= 1e-4", { skip: !TRAIN_CSV }, () => {
  assert.equal(fixture.bundle_sha256, sha256(blob));
  const csv = fs.readFileSync(TRAIN_CSV);
  assert.equal(sha256(csv), fixture.train_csv_sha256);
  const recs = ENG.parseCsv(csv.toString("utf8"));
  assert.equal(recs.length, fixture.train_csv_rows);
  const val = fixture.row_ordinals.map((i) => recs[i]);
  const sh = ENG.shelterFeatures(val, ENG.groupKeys(val));
  const out = {};
  for (const name of HEADS) {
    const batch = fixture.modes[name] === "batch_csv_triage";
    const z = scoreHead(name, val, batch ? sh : null);
    let mx = 0;
    z.forEach((v, i) => { mx = Math.max(mx, Math.abs(v - fixture.z[name][i])); });
    out[name] = mx;
    assert.ok(mx <= PARITY_TOL, `${name} max|dz|=${mx}`);
  }
  console.log(`# v51 parity ${JSON.stringify({ rows: val.length, max_dz: out })}`);
});

/* =============================== v5.1 web app (web/v51/, Item 377) =============================== */
// Network traps for the app-level tests below: any outbound call fails the run.
const netCalls = [];
for (const name of ["fetch", "WebSocket", "XMLHttpRequest"]) globalThis[name] = (...a) => { netCalls.push(name); throw new Error(`network call blocked: ${name}`); };

const V51 = rel("web", "v51");
const readText = (p) => fs.readFileSync(p, "utf8");
const APP51 = await import(path.join(V51, "app_v51.js"));
const E51 = await import(path.join(V51, "v51_engine.js"));
const I51 = await import(path.join(V51, "i18n_v51_app.js"));
const I5 = await import(rel("web", "v5", "i18n_v5.js"));
const UR = await import(path.join(V51, "urgent_rescue_tier.js"));
const SH = await import(path.join(V51, "simhash_lsh_v51.js"));
const BR = await import(path.join(V51, "breeds_v51.js"));
const RP = await import(path.join(V51, "reliability_plot_and_slider.js"));
const LG = await import(path.join(V51, "ledger_v51.js"));
const RM = await import(rel("web", "v5", "rm_campaigns_simhash.js"));
const V5APP = await import(rel("web", "v5", "i18n_v5_app.js"));
const CHROME = await import(rel("scripts", "verify_v51_chrome.mjs"));

/** Item 370 kit modules, copied byte-for-byte (kit SHA256SUMS eeeb4a2a4139, 13/13 OK). */
const KIT51_SHA = {
  "urgent_rescue_tier.js": "804f8547b98bbb2c6d596634614b1ffda2ccddc8731719e560b125546f242c9a",
  "simhash_lsh_v51.js": "9e52a884ad4c08bde79d23a73072ab9b57f9f20166d00af64c0171d13468d33f",
  "breeds_v51.js": "df927bd3c8d97b137730cf855507f651a4368366285642ac7ae7bed6f041b615",
  "reliability_plot_and_slider.js": "fb718531c4a7d9358483ab93574ae3c7d3366efb98dd043cffa052912b5d0e86",
  "ledger_v51.js": "69a5762c8e941b872f4f92ff8faa9d963cbfb7db3af78309af8e335c0cb30c11",
  "i18n_v51_patch.js": "77e6f6f9cd9dd4f9780a25ffcbb58d9e2f1d490dde0b8301f66d24f1d405c3fc",
};
/** web/v5/ and web/index.html are the live rollback targets: pinned byte-for-byte. */
const ROLLBACK_SHA = {
  "web/index.html": "e4507f0c02d660e2f275cc86531e2715b5474ee1af931b4b77e99fbdf2ec7de0",
  "web/v5/app_v5.js": "562384ffd325db6e127f67445e007cdd86d8990237a29e144b7607eba5dcddc3",
  "web/v5/canvas_enhancer.js": "7b496492fe8bc4b4c20c42f4bf94d3756536ae0e52aed70486f85464e66b0651",
  "web/v5/canvas_enhancer_worker.js": "4a4037c42f384a46731b548ee6a40abada1d132dc3ccf88f3de8a271325c3f1f",
  "web/v5/i18n_v5.js": "c40ee776ffb84fa0994642ac9ccef07d821134966365effa5f311055559a921a",
  "web/v5/i18n_v5_app.js": "ed879bdeb5bc5fa789234c0ac20008dd35c3783cb17833f1edc5dfd3205899a9",
  "web/v5/index.html": "8cd718ed7645a98602db64d97c6076c4c28c6eca46d3e95a02ad04d553e180f9",
  "web/v5/poster_studio.js": "a9bdc7781da889c355e66fe17e7adcec715420fdbd1219e7d2be6f7e63161c1e",
  "web/v5/py_unicode_tables.js": "b3240b7355051ded7e559b15035016f007bbda4fac173e44a705a8fe9753d71e",
  "web/v5/rm_campaigns_simhash.js": "5efabed51bee8a7890981c6fd72c857fbb6d665b7cdbae16c28f1227c3c431bf",
  "web/v5/styles_v5.css": "ee3890a0a35d4afc6afa667b3d785614016ed1c45618d6438689098f8d91a552",
  "web/v5/v5_engine.js": "776ae025300edff10313b466148838343960bbb91030e00ebedafd7c55f15aa3",
};
const APP51_FILES = ["index.html", "app_v51.js", "v51_engine.js", "i18n_v51_app.js", "styles_v51.css"];
const ALL51_FILES = [...APP51_FILES, ...Object.keys(KIT51_SHA)];
const IMPORTED_V5 = ["v5_engine.js", "i18n_v5.js", "i18n_v5_app.js", "canvas_enhancer.js", "poster_studio.js", "rm_campaigns_simhash.js", "py_unicode_tables.js", "styles_v5.css", "canvas_enhancer_worker.js"];
const NEUTRAL = new RegExp(["\\bsc" + "am", "\\bfr" + "aud", "\\bfa" + "ke\\b", "\\bche" + "at"].join("|"), "i");
const LOCS = ["en", "ms", "zh-Hans"];
const T51 = (loc) => (k, v) => I51.trV51(loc, k, v);

test("v5.1 app: kit modules byte-exact, v5 + v4.1 rollback files untouched", () => {
  for (const [f, h] of Object.entries(KIT51_SHA)) assert.equal(sha256(fs.readFileSync(path.join(V51, f))), h, f);
  for (const [f, h] of Object.entries(ROLLBACK_SHA)) assert.equal(sha256(fs.readFileSync(rel(...f.split("/")))), h, f);
  assert.equal(sha256(blob), E51.SEALED_BUNDLE_V51_SHA256);
  assert.equal(blob.length, E51.SEALED_BUNDLE_V51_BYTES);
  assert.equal(E51.BUNDLE_V51_SIZE_LABEL, `${(blob.length / 1024).toFixed(1)} KB`);
});

test("v5.1 strings: v5 + 30 v51 kit keys + foster item + app keys merge without collision; L1 parity + L13 ok", () => {
  const T = I51.STRINGS_V51_FULL;
  const nAppV5 = Object.keys(V5APP.APP_STRINGS.en).length;
  assert.equal(Object.keys(T.en).length, I5.EXPECTED_KEY_COUNT + nAppV5 + 30 + 1 + Object.keys(I51.APP_STRINGS_V51.en).length);
  const par = I5.checkParity(T);
  assert.deepEqual(par.problems, []);
  const l13 = I5.checkZeroEnglishLeakage(T);
  assert.deepEqual(l13.hits, []);
  assert.equal(BR.checkBreedsL13(I5.checkZeroEnglishLeakage).ok, true);
  for (const loc of LOCS) for (const v of Object.values(T[loc])) assert.doesNotMatch(v, NEUTRAL);
  const html = readText(path.join(V51, "index.html"));
  for (const m of html.matchAll(/data-i18n="([^"]+)"/g)) assert.ok(Object.prototype.hasOwnProperty.call(T.en, m[1]), m[1]);
  const app = readText(path.join(V51, "app_v51.js"));
  for (const m of app.matchAll(/t\("((?:v5|v51|v51a|score|campaign|poster|enhance|upload|lang|meta)\.[a-z0-9_]+)"[,)]/g)) assert.ok(Object.prototype.hasOwnProperty.call(T.en, m[1]), m[1]);
});

test("v5.1 HTML: same CSP as v5, only local assets, no inline script/style/handlers, every #id the app needs exists", () => {
  const html = readText(path.join(V51, "index.html"));
  const v5html = readText(rel("web", "v5", "index.html"));
  const csp = (s) => /http-equiv="Content-Security-Policy"\s+content="([^"]+)"/.exec(s)[1];
  assert.equal(csp(html), csp(v5html));
  assert.match(csp(html), /default-src 'self'; script-src 'self'; style-src 'self';.*connect-src 'self'; worker-src 'self'; object-src 'none'/);
  const refs = [...html.matchAll(/\s(?:src|href)="([^"]+)"/g)].map((m) => m[1]);
  for (const r of refs) {
    if (r.startsWith("#") || r === "data:,") continue;
    assert.doesNotMatch(r, /^[a-z]+:/i, `non-local ref ${r}`);
    assert.ok(fs.existsSync(path.resolve(V51, r.split("?")[0])), `missing asset ${r}`);
  }
  for (const need of ["../index.html", "../v5/index.html", "app_v51.js", "../v5/styles_v5.css", "styles_v51.css"]) assert.ok(refs.includes(need), need);
  for (const m of html.matchAll(/<script\b([^>]*)>([\s\S]*?)<\/script>/g)) { assert.match(m[1], /src="/); assert.equal(m[2].trim(), ""); }
  assert.doesNotMatch(html, /\sstyle="/);
  assert.doesNotMatch(html, /\son[a-z]+="/i);
  const ids = new Set([...html.matchAll(/\sid="([^"]+)"/g)].map((m) => m[1]));
  const js = readText(path.join(V51, "app_v51.js"));
  for (const m of js.matchAll(/\$\("([a-z0-9-]+)"\)/g)) assert.ok(ids.has(m[1]), `app_v51.js needs #${m[1]}`);
  for (const f of ALL51_FILES.filter((x) => x.endsWith(".js"))) {
    for (const m of readText(path.join(V51, f)).matchAll(/(?:import|from)\s*\(?\s*"(\.{1,2}\/[^"]+)"/g)) assert.ok(fs.existsSync(path.resolve(V51, m[1])), `${f} -> ${m[1]}`);
  }
  assert.ok(fs.existsSync(path.resolve(V51, APP51.BUNDLE_URL)));
  assert.match(js, /new win\.Worker\(new URL\("\.\/simhash_lsh_v51\.js", import\.meta\.url\), \{ type: "module"/);
});

test("v5.1: zero external URLs / CDN / innerHTML / eval / beacons; only the same-origin bundle is fetched", () => {
  const allowedHttp = { "reliability_plot_and_slider.js": 2, "simhash_lsh_v51.js": 4 }; // SVG namespace; URL-stripping patterns
  for (const f of ALL51_FILES) {
    const s = readText(path.join(V51, f));
    assert.equal((s.match(/https?:\/\//g) || []).length, allowedHttp[f] || 0, f);
    assert.doesNotMatch(s, /@import|fonts\.googleapis|gstatic|cdn\.|googletagmanager|analytics|sentry|unpkg|jsdelivr/i, f);
    assert.doesNotMatch(s, /\.innerHTML\s*=|outerHTML\s*=|insertAdjacentHTML|document\.write|\beval\(|new Function\(|XMLHttpRequest|sendBeacon|WebSocket|importScripts/, f);
    if (APP51_FILES.includes(f) && f !== "index.html") assert.doesNotMatch(s, /blob:/, f); // no blob: workers/URLs in app code (CSP img-src only)
    assert.doesNotMatch(s, NEUTRAL, f);
  }
  const app = readText(path.join(V51, "app_v51.js"));
  assert.deepEqual([...app.matchAll(/fetch\(([^,)]+)/g)].map((m) => m[1].trim()), ["BUNDLE_URL"]);
  assert.equal(APP51.BUNDLE_URL, "../data/model_weights_v51.json");
  assert.doesNotMatch(readText(path.join(V51, "v51_engine.js")), /fetch\(|localStorage|document\./);
  assert.deepEqual(netCalls, []);
});

test("v5.1 engine: >= 3 heads score exactly like the sealed v5 students; == 4 heads are probabilities", () => {
  E51.validateBundleV51(bundle);
  const v5b = JSON.parse(fs.readFileSync(rel("web", "data", "model_weights_v5.json"), "utf8"));
  const recs = [APP51.SAMPLE_LISTING, APP51.URGENT_SAMPLE, ...APP51.syntheticBatchRows()];
  for (const r of recs) {
    const a = E51.scoreListingV51(r, bundle);
    assert.equal(a.z30, ENG.scoreListing(r, v5b).z);
    assert.ok(a.p100 > 0 && a.p100 < 1);
  }
  const b51 = E51.scoreBatchV51(recs, bundle);
  const b5 = ENG.scoreBatch(recs, v5b);
  b51.forEach((x, i) => assert.equal(x.p30, b5[i].prob));
});

test("v5.1 listing: R0–R3 bands + alert only for R2/R3; suggestTier drafts pass v5 C1–C7 in 3 locales", () => {
  const base = { ...APP51.URGENT_SAMPLE };
  const strings = I51.STRINGS_V51_FULL;
  for (const [band, over] of Object.entries(CHROME.BAND_CASES)) {
    const m = APP51.listingModel({ ...base, ...over }, bundle);
    assert.equal(m.band.band, band);
    assert.equal(!!m.card.alert, band === "R2" || band === "R3");
    for (const loc of LOCS) for (const line of m.card.lines) assert.doesNotMatch(T51(loc)(line.key, line.vars), /\{|v51\./);
    const d = APP51.draftFor(band, { ...base, ...over }, "2026-12-26");
    if (band === "R0") { assert.equal(d.campaign, null); continue; }
    for (const loc of LOCS) {
      const v = RM.validateCampaign(d.campaign, { today: "2026-12-26", strings });
      assert.deepEqual(v.errors, [], `${band} ${loc}`);
      assert.match(T51(loc)(d.card.suggestKey, { tier: T51(loc)(d.card.vars.tierKey), goal: d.card.vars.goal }), /RM\d/);
    }
    assert.equal(d.campaign.status, "draft");
    assert.equal(d.campaign.suggestion.auto_publish, false);
  }
  assert.equal(APP51.listingModel(APP51.URGENT_SAMPLE, bundle).band.band, "R2");
});

test("v5.1 batch: ranked CSV adds p_100d / band_100d / dup_group and never carries RescuerID, PetID or text", () => {
  const recs = APP51.syntheticBatchRows().map((r, i) => ({ ...r, PetID: `pet${i}x9z` }));
  const rows = APP51.triageV51(recs, bundle);
  assert.equal(rows.length, 12);
  for (let i = 1; i < rows.length; i++) assert.ok(rows[i - 1].p100 >= rows[i].p100);
  const res = SH.handleWorkerMessage({ type: "simhash", id: 1, texts: recs.map((r) => r.Description) });
  const labels = SH.labelPairs({ n: res.n, pairs: res.pairs }, SH.encodePosterIds(recs.map((r) => r.RescuerID)));
  APP51.applyDupGroups(rows, labels.dupGroup);
  assert.ok(labels.templatePairs > 0);
  assert.equal(labels.crossPairs, 0, "identical demo text only within one demo shelter");
  const csv = APP51.rankedCsvV51(rows);
  const lines = csv.trim().split("\n");
  assert.equal(lines[0], APP51.CSV_COLUMNS_V51.join(","));
  assert.equal(lines.length, 13);
  assert.doesNotMatch(csv, /RescuerID|PetID|demo-shelter|pet\dx9z|adoption|manja/i);
  assert.ok(lines.slice(1).some((l) => /,R[0-3],[1-9]\d*$/.test(l)));
});

test("v5.1 benchmarks: sealed reliability bins (14,993 OOF rows) reproduce the sealed == 4 ECE; SVG labelled", () => {
  const bins = E51.RELIABILITY_EQ4_BATCH;
  assert.equal(RP.validateBins(bins).ok, true);
  assert.equal(bins.reduce((s, b) => s + b.n, 0), 14993);
  assert.ok(Math.abs(RP.eceFromBins(bins) - E51.VERIFIED_METRICS_V51.eq4_batch.ece) < 5e-4);
  for (const loc of LOCS) {
    const model = RP.buildReliabilityModel(bins, { t: T51(loc), slope: 1.0625, ece: 0.0176, idBase: "rel-eq4" });
    const svg = RP.renderReliabilitySvg(model);
    assert.match(svg, /aria-labelledby="rel-eq4-title rel-eq4-desc"/);
    assert.ok(model.caption.includes("1.06") && model.caption.includes("0.018"));
  }
});

test("v5.1 ledger + breeds + synthetic speed texts", () => {
  const L = LG.demoLedger();
  const v = LG.ledgerView(L);
  assert.equal(v.bannerKey, "v51.ledger_none_partner");
  assert.equal(v.changed, false);
  const csv = LG.ledgerCsv(L);
  assert.equal(csv.trim().split("\n").length, 5);
  for (const r of v.rows) for (const loc of LOCS) assert.notEqual(T51(loc)("v51a.kind_" + r.kind), "v51a.kind_" + r.kind);
  const dog = BR.breedOptions(1, "ms").groups.reduce((s, g) => s + g.options.length, 0);
  const cat = BR.breedOptions(2, "zh-Hans").groups.reduce((s, g) => s + g.options.length, 0);
  assert.equal(dog + cat, 307);
  const texts = APP51.syntheticTexts(300);
  assert.equal(texts.length, 300);
  assert.deepEqual(APP51.syntheticTexts(300), texts);
  assert.equal(APP51.median([3, 1, 2]), 2);
  assert.equal(APP51.p95([1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20]), 19);
});

test("v5.1 page weight: weights <= 320 KB; total /v51/ transfer reported (raw and gzip)", async () => {
  const { gzipSync } = await import("node:zlib");
  const files = [...ALL51_FILES.map((f) => path.join(V51, f)), ...IMPORTED_V5.map((f) => rel("web", "v5", f)), rel("web", "data", "model_weights_v51.json")];
  let raw = 0, gz = 0;
  for (const f of files) { const b = fs.readFileSync(f); raw += b.length; gz += gzipSync(b, { level: 9 }).length; }
  const code = raw - blob.length;
  console.log(`# v51 page weight ${JSON.stringify({ files: files.length, raw_bytes: raw, gzip9_bytes: gz, code_bytes: code, weights_bytes: blob.length })}`);
  assert.ok(blob.length <= 320000);
  assert.ok(gz < 320000, `gzip total ${gz}`);
});

test("v5.1 N-6 harness is loopback-only (host-resolver rules, Fetch.failRequest, throw-away profile)", () => {
  const src = readText(rel("scripts", "verify_v51_chrome.mjs"));
  assert.ok(src.includes('"--host-resolver-rules=MAP * ~NOTFOUND , EXCLUDE 127.0.0.1"'));
  assert.match(src, /Fetch\.failRequest/);
  assert.match(src, /startsWith\(`\$\{origin\}\/`\)/);
  assert.match(src, /mkdtempSync\(path\.join\(os\.tmpdir\(\)/);
  assert.match(src, /rmSync\(profile/);
  assert.doesNotMatch(src, /https:\/\//);
  assert.deepEqual(CHROME.VIEWPORTS.map((v) => v.name), ["1440x900", "390x844"]);
  assert.equal(CHROME.GATE_MS, 200);
});

test("petfinder_v51_cpu_repro.ipynb: nbformat 4, CPU-only, unexecuted, bounded mount discovery, STRICT_SHA tolerances", () => {
  const nb = JSON.parse(readText(rel("notebooks", "petfinder_v51_cpu_repro.ipynb")));
  assert.equal(nb.nbformat, 4);
  assert.equal(nb.metadata.accelerator, "none");
  const code = nb.cells.filter((c) => c.cell_type === "code");
  assert.ok(code.every((c) => Array.isArray(c.outputs) && c.outputs.length === 0 && c.execution_count === null));
  const all = nb.cells.map((c) => c.source.join("")).join("\n");
  for (const need of ["CUDA_VISIBLE_DEVICES", "MAX_GLOB_DEPTH = 4", "_bounded_hits", "v51.run_all", "v51.build_bundle", E51.SEALED_BUNDLE_V51_SHA256,
    'PINNED = ("3.9.6", "2.0.2", "1.13.1", "1.6.1")', 'os.environ.get("FURGOOD_STRICT_SHA") == "1"', "AUC_TOL = 5e-4 if STRICT_SHA else 2.5e-3",
    "RUNTIME_DRIFT_NOTE: bundle reproduced under", "0.7748", "0.7573", "0.7740", "0.7434", "luohu-arch", "0 GPU"]) assert.ok(all.includes(need), need);
  assert.doesNotMatch(all, /\*\*\//, "no unbounded recursive glob");
  assert.doesNotMatch(all, /\bcuda\(|torch|tensorflow|\.to\("cuda"\)/);
  for (const always of ['assert d["delta_auc"] > 0 and d["folds_improved"] == 5', "assert delta_auc > 0 and folds_improved == 5", "assert len(shared) == 0", "assert hits_r == 0 and hits_p == 0", "assert dz <= PARITY_TOL", "assert abs(diff) < AUC_TOL"]) {
    const cell = nb.cells.find((c) => c.source.join("").includes(always));
    assert.ok(cell, always);
    assert.doesNotMatch(cell.source.join(""), /^\s*if\s+(not\s+)?STRICT_SHA\b/m, `${always} must stay unconditional`);
  }
});

test("WRITEUP_V51.md <= 1,500 words, sealed numbers, measured N-6 ms, only pre-launch placeholders left", () => {
  const s = readText(rel("writeup", "WRITEUP_V51.md"));
  const words = (s.match(/\S+/g) || []).length;
  assert.ok(words <= 1500, `${words} words`);
  const pending = [...new Set(s.match(/\[\[PENDING_[A-Z0-9_]+\]\]/g) || [])].sort();
  assert.ok(pending.every((p) => ["[[PENDING_V51_COMMIT_SHA]]", "[[PENDING_V51_YT_URL]]"].includes(p)), pending.join(","));
  for (const need of ["0.7748", "0.7573", "0.7740 / 0.7434", "249,087 bytes", "It did not pass", "headless Chrome", "R0–R3", "307 breeds"]) assert.ok(s.includes(need), need);
  assert.doesNotMatch(s, NEUTRAL);
  assert.doesNotMatch(s, /\/Users\/|xu[l]uohu/i);
});
