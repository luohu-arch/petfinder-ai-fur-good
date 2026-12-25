#!/usr/bin/env node
/**
 * AI Fur Good v5 web integration tests (zero dependencies: node:test + node:assert).
 *
 *   node competitions/petfinder-ai-fur-good/tests/test_web_v5.mjs
 *
 * Covers: sealed bundles + rollback weights, JS-vs-Python dual-student parity on the real
 * Fold 1 validation rows (raw train.csv -> v5_engine.js vs tests/fixtures/v5_fold1_parity_ref.json),
 * CPython Unicode cue parity, L13 zero-English-leakage over EN/BM/ZH, Canvas worker, 5 safe-zone
 * posters, integer-sen RM rules, 64-bit SimHash, HTML asset/link/CSP integrity, zero external
 * URLs, privacy, the demo-capture plan, the repro notebook, and the WRITEUP_V5.md word budget.
 *
 * Real data: set PETFINDER_TRAIN_CSV, or keep the official file at
 * competitions/petfinder-ai-fur-good/data/raw/train.csv (also resolved from the main git checkout).
 */
import test from "node:test";
import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import { execFileSync } from "node:child_process";
import fs from "node:fs";
import http from "node:http";
import https from "node:https";
import net from "node:net";
import path from "node:path";
import { fileURLToPath } from "node:url";

const HERE = path.dirname(fileURLToPath(import.meta.url));
const COMP = path.resolve(HERE, "..");
const WEB = path.join(COMP, "web");
const V5 = path.join(WEB, "v5");
const rel = (...p) => path.join(COMP, ...p);
const read = (p) => fs.readFileSync(p);
const readText = (p) => fs.readFileSync(p, "utf8");
const sha256 = (buf) => createHash("sha256").update(buf).digest("hex");

/* ---------------- global network traps: any outbound call fails the run ---------------- */
const netCalls = [];
const trap = (name) => (...args) => {
  netCalls.push(name);
  throw new Error(`network call blocked in tests: ${name}`);
};
globalThis.fetch = trap("fetch");
globalThis.WebSocket = trap("WebSocket");
globalThis.XMLHttpRequest = trap("XMLHttpRequest");
http.request = trap("http.request");
http.get = trap("http.get");
https.request = trap("https.request");
https.get = trap("https.get");
net.connect = trap("net.connect");
net.createConnection = trap("net.createConnection");

const ENG = await import(path.join(V5, "v5_engine.js"));
const I18N = await import(path.join(V5, "i18n_v5.js"));
const APPI18N = await import(path.join(V5, "i18n_v5_app.js"));
const APP = await import(path.join(V5, "app_v5.js"));
const CE = await import(path.join(V5, "canvas_enhancer.js"));
const WK = await import(path.join(V5, "canvas_enhancer_worker.js"));
const PS = await import(path.join(V5, "poster_studio.js"));
const RM = await import(path.join(V5, "rm_campaigns_simhash.js"));
const CAP = await import(rel("scripts", "capture_v5_demo_clips.mjs"));

const V41_SHA = "3776db3b243031c0a13760643f04d962824168796914a2af5abed78470df556b";
const V5_SHA = "6c277f7df1cab4df4076f5c7a87d723cf0617b59af6f55f989b06bc5a2a912aa";
const KIT_SHA = {
  "canvas_enhancer.js": "7b496492fe8bc4b4c20c42f4bf94d3756536ae0e52aed70486f85464e66b0651",
  "canvas_enhancer_worker.js": "4a4037c42f384a46731b548ee6a40abada1d132dc3ccf88f3de8a271325c3f1f",
  "i18n_v5.js": "c40ee776ffb84fa0994642ac9ccef07d821134966365effa5f311055559a921a",
  "poster_studio.js": "a9bdc7781da889c355e66fe17e7adcec715420fdbd1219e7d2be6f7e63161c1e",
  "rm_campaigns_simhash.js": "5efabed51bee8a7890981c6fd72c857fbb6d665b7cdbae16c28f1227c3c431bf",
};
const APP_FILES = ["index.html", "app_v5.js", "v5_engine.js", "i18n_v5_app.js", "styles_v5.css", "py_unicode_tables.js"];
const PARITY_TOL = 1e-4;
// Built from fragments so this file never contains the literal strings it hunts for.
const HOME_OR_EMAIL = new RegExp(["\\/" + "Users" + "\\/", "\\/" + "home" + "\\/[a-z]", "[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+\\.(com|edu|net|org|my)\\b"].join("|"));
const IDENTITY = new RegExp(["xu" + "luohu", "lu" + "ogu\\b"].join("|"), "i");

const bundleBytes = read(rel("web", "data", "model_weights_v5.json"));
const bundle = JSON.parse(bundleBytes.toString("utf8"));
const fixture = JSON.parse(readText(rel("tests", "fixtures", "v5_fold1_parity_ref.json")));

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
const NO_DATA_OK = process.env.FURGOOD_ALLOW_NO_DATA === "1";
let csvRecords = null;
function trainRecords() {
  if (!csvRecords) csvRecords = ENG.parseCsv(readText(TRAIN_CSV));
  return csvRecords;
}
const report = {};

/* ================================ 1. weights ================================ */
test("sealed v5 dual-student bundle is byte-exact (202,500 B, 6c277f7d...)", () => {
  assert.equal(bundleBytes.length, 202500);
  assert.equal(bundleBytes.length, ENG.SEALED_BUNDLE_BYTES);
  assert.equal(sha256(bundleBytes), V5_SHA);
  assert.equal(ENG.SEALED_BUNDLE_SHA256, V5_SHA);
  assert.equal(ENG.validateBundle(bundle), true);
  assert.equal(bundle.models.v5_student.features.length, 113);
  assert.equal(bundle.models.v5_student_listing_only.features.length, 105);
  assert.equal(bundle.models.v5_student.trees.length, 160);
  assert.ok(!bundle.models.v5_student_listing_only.features.some((f) => f.startsWith("sh_")), "listing-only must be shelter-free");
});

test("frozen v4.1 weights preserved verbatim for rollback", () => {
  assert.equal(sha256(read(rel("web", "data", "model_weights_v4_1.json"))), V41_SHA);
  assert.equal(sha256(read(rel("web", "data", "model_weights.json"))), V41_SHA);
  const readme = readText(rel("web", "README.md"));
  assert.match(readme, /model_weights_v4_1\.json/);
  assert.match(readme, /[Rr]ollback/);
});

test("sealed Item 346 modules are byte-identical copies", () => {
  for (const [f, h] of Object.entries(KIT_SHA)) assert.equal(sha256(read(path.join(V5, f))), h, f);
});

/* ================================ 2. parity ================================ */
test("JS-vs-Python end-to-end parity on real Fold 1 rows: both students max|dz| <= 1e-4", { skip: !TRAIN_CSV && NO_DATA_OK }, () => {
  assert.ok(TRAIN_CSV, "official train.csv not found (set PETFINDER_TRAIN_CSV)");
  assert.equal(fixture.bundle_sha256, V5_SHA);
  assert.equal(sha256(read(TRAIN_CSV)), fixture.train_csv_sha256, "train.csv differs from the fixture source");
  const recs = trainRecords();
  assert.equal(recs.length, fixture.train_csv_rows);
  assert.equal(fixture.n_rows, 3000);
  const val = fixture.row_ordinals.map((i) => recs[i]);
  const zl = ENG.scoreListingBatch(val, bundle);
  const zb = ENG.scoreBatch(val, bundle).map((r) => r.z);
  const maxDz = (a, b) => a.reduce((m, z, i) => Math.max(m, Math.abs(z - b[i])), 0);
  const dl = maxDz(zl, fixture.z.v5_student_listing_only);
  const db = maxDz(zb, fixture.z.v5_student);
  report.parity = { rows: val.length, listing_only_max_dz: dl, batch_max_dz: db };
  assert.ok(dl <= PARITY_TOL, `listing-only max|dz| ${dl}`);
  assert.ok(db <= PARITY_TOL, `batch max|dz| ${db}`);
  const nOver = zl.filter((z, i) => Math.abs(z - fixture.z.v5_student_listing_only[i]) > PARITY_TOL).length +
    zb.filter((z, i) => Math.abs(z - fixture.z.v5_student[i]) > PARITY_TOL).length;
  assert.equal(nOver, 0);
});

test("JS shelter aggregates change only batch scores and need RescuerID only in memory", { skip: !TRAIN_CSV && NO_DATA_OK }, () => {
  const val = fixture.row_ordinals.slice(0, 200).map((i) => trainRecords()[i]);
  const noId = val.map(({ RescuerID, PetID, Name, ...rest }) => rest);
  const l1 = ENG.scoreListingBatch(val, bundle);
  const l2 = ENG.scoreListingBatch(noId, bundle);
  assert.deepEqual(l1, l2, "listing-only must ignore IDs and names");
  const keys = ENG.groupKeys(noId);
  assert.ok(keys.every((k, i) => k === `__missing_${i}`), "missing rescuer -> singleton group (Python _group_keys)");
});

test("CPython Unicode cue parity (isdigit/isupper/isspace/re \\d) on multilingual edge cases", () => {
  const cases = [
    { Description: "  Call 012-345 6789! Comel kucing, sudah vaksin. 疫苗 m² Ⅻ ÀÉ\u2003end.  ", Quantity: "2", Name: "X" },
    { Description: "" },
    { Description: "٣٤٥٦٧٨٩٠١٢ phone" },
    { Description: "URGENT!!! need home asap... 紧急。。" },
  ];
  const expected = [
    [4.204692619390966, 2.0794415416798357, 1.0, 1.3862943611198906, 4.285714285714286, 0.45454545454545453, 0.030303030303030304, 0.16666666666666666, 0.16666666666666666, 1.0, 0.42857142857142855, 0.0, 2.0, 0.0, 1.0, 1.0, 1.0, 0.0, 1.0],
    [0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 1.0, 0.0],
    [2.833213344056216, 0.6931471805599453, 1.0, 0.0, 5.0, 0.3125, 0.0, 0.625, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0],
    [3.4965075614664802, 1.6094379124341003, 1.0, 1.3862943611198906, 4.5, 0.5625, 0.0625, 0.0, 0.3333333333333333, 1.0, 0.0, 0.0, 0.0, 4.0, 0.0, 0.0, 0.0, 0.0, 0.0],
  ];
  cases.forEach((c, k) => {
    const got = ENG.mtextFeatures(ENG.stripLeakyColumns(c));
    got.forEach((v, j) => assert.ok(Math.abs(v - expected[k][j]) <= 1e-12, `case ${k} ${ENG.MTEXT_NAMES[j]} ${v} vs ${expected[k][j]}`));
  });
});

test("CSV parser matches Python csv.DictReader on quotes, BOM, CRLF and embedded newlines", () => {
  const text = '\uFEFFType,Description,Fee\r\n1,"Hello, ""friend""\nline2",0\r\n\r\n2,plain,50\n2,,\n';
  const rows = ENG.parseCsv(text);
  assert.equal(rows.length, 3);
  assert.equal(rows[0].Type, "1");
  assert.equal(rows[0].Description, 'Hello, "friend"\nline2');
  assert.equal(rows[1].Fee, "50");
  assert.equal(rows[2].Description, "");
  assert.equal(ENG.trimText(0), "");
  assert.equal(ENG.trimText("\u00A0 x \uFEFF"), "x");
  assert.equal(ENG.categoryKey({ Breed1: " 307 ", Breed2: "0" }, ["Breed1", "Breed2"]), "307|0");
});

/* ================================ 3. i18n / L13 ================================ */
test("L13 zero-English-leakage ok=true and L1 parity across EN/BM/ZH (kit + app keys)", () => {
  const l13 = I18N.checkZeroEnglishLeakage(APPI18N.STRINGS_V5);
  assert.equal(l13.ok, true, JSON.stringify(l13.hits));
  const par = I18N.checkParity(APPI18N.STRINGS_V5);
  assert.equal(par.ok, true, JSON.stringify(par.problems));
  const kit = I18N.checkParity(I18N.STRINGS);
  assert.equal(kit.keys, 123);
  assert.equal(kit.strings, 369);
  assert.equal(I18N.checkZeroEnglishLeakage(I18N.STRINGS).ok, true);
  report.i18n = { keys: par.keys, strings: par.strings, l13_checked: l13.checked };
  assert.ok(par.keys >= 240);
});

test("every UI string key used by index.html and app_v5.js exists in all 3 locales", () => {
  const html = readText(path.join(V5, "index.html"));
  const keys = new Set();
  for (const m of html.matchAll(/data-i18n="([^"]+)"/g)) keys.add(m[1]);
  for (const m of html.matchAll(/data-i18n-attr="([^"]+)"/g)) for (const pair of m[1].split(";")) keys.add(pair.split(":")[1].trim());
  const js = readText(path.join(V5, "app_v5.js"));
  for (const m of js.matchAll(/\bt\("([a-z0-9_.]+)"\s*[,)]/g)) keys.add(m[1]);
  // setStatus(id, [["key", vars], ...]) parts and localized error keys
  for (const m of js.matchAll(/\[\s*"([a-z0-9_]+\.[a-z0-9_.]+)"\s*[,\]]/g)) keys.add(m[1]);
  for (const m of js.matchAll(/"(v5\.err_[a-z_]+|v5\.default_shelter)"/g)) keys.add(m[1]);
  for (const k of ["v5.err_integrity", "v5.err_network", "v5.err_empty_file", "v5.err_csv", "v5.err_enhance", "v5.default_shelter"]) assert.ok(keys.has(k), k);
  for (const [k] of APP.TIP_EDITS) keys.add(k);
  for (const [, k] of APP.COLOUR_KEYS) keys.add(k);
  for (const [, k] of APP.YN_KEYS) keys.add(k);
  for (const [k] of APP.BENCH_ROWS) keys.add(k);
  for (const b of ["low", "med", "high"]) keys.add(`score.band_${b}`);
  for (const c of RM.DEMO_CAMPAIGNS) {
    keys.add(`campaign.tier_${c.tier}`);
    for (const item of c.cost_breakdown) keys.add(`v5.item_${item.label_key}`);
    const v = RM.validateCampaign(c, { today: "2026-12-25" });
    keys.add(v.display.badgeKey);
    keys.add(v.display.receiptPlaceholderKey);
    keys.add(v.display.pledgeNoteKey);
  }
  for (const t of Object.values(PS.TEMPLATES)) keys.add(t.labelKey);
  for (const loc of I18N.LOCALES) {
    for (const k of keys) assert.ok(typeof APPI18N.STRINGS_V5[loc][k] === "string" && APPI18N.STRINGS_V5[loc][k], `${loc} missing ${k}`);
  }
  assert.ok(keys.size > 150);
  assert.equal(APPI18N.STATES.length, 15);
  for (const [code, , zh] of APPI18N.STATES) assert.match(APPI18N.stateName(code, "zh-Hans"), /^[\u4e00-\u9fff]+$/, zh);
});

/* ================================ 4. canvas / posters / RM / SimHash ================================ */
function synthImage(w, h) {
  const data = new Uint8ClampedArray(w * h * 4);
  for (let y = 0; y < h; y += 1) for (let x = 0; x < w; x += 1) {
    const i = (y * w + x) * 4;
    const blob = (x - w * 0.55) ** 2 + (y - h * 0.5) ** 2 < (w * 0.18) ** 2;
    data[i] = blob ? 150 : 40 + (x % 17);
    data[i + 1] = blob ? 120 : 35 + (y % 13);
    data[i + 2] = blob ? 80 : 30;
    data[i + 3] = 255;
  }
  return { width: w, height: h, data };
}

test("Canvas enhancer worker handler: enhance, blend and smart crop with transferable buffers", () => {
  const img = synthImage(96, 72);
  const enh = WK.handleMessage({ id: 1, op: "enhance", width: 96, height: 72, buffer: img.data.slice().buffer, opts: { strength: 80 } });
  assert.equal(enh.reply.ok, true, enh.reply.error);
  assert.equal(enh.transfer.length, 2);
  assert.equal(new Uint8ClampedArray(enh.reply.buffer).length, img.data.length);
  const blend = WK.handleMessage({ id: 2, op: "blend", width: 96, height: 72, buffer: img.data.slice().buffer, enhancedBuffer: enh.reply.enhancedBuffer, strength: 0 });
  assert.equal(blend.reply.ok, true);
  assert.deepEqual(new Uint8ClampedArray(blend.reply.buffer), img.data, "strength 0 returns the original");
  for (const preset of ["1:1", "4:5", "9:16"]) {
    const c = WK.handleMessage({ id: 3, op: "crop", width: 96, height: 72, buffer: img.data.slice().buffer, preset }).reply.crop;
    assert.ok(c.x >= 0 && c.y >= 0 && c.x + c.w <= 96 && c.y + c.h <= 72, preset);
  }
  assert.equal(WK.handleMessage({ id: 4, op: "enhance", width: 5000, height: 5000, buffer: new ArrayBuffer(16) }).reply.ok, false);
  assert.throws(() => CE.assertSameOriginWorkerUrl("blob:https://x/1", "https://example.invalid/"));
  assert.match(readText(path.join(V5, "app_v5.js")), /CE\.createEnhancerWorker\(win\)/);
});

test("5 posters x 2 variants x 3 locales pass safe-zone, contrast and placeholder-QR rules", () => {
  const data = APP.posterData(APP.SAMPLE_LISTING, { name: "Comot", shelterName: "Demo Shelter A" });
  let n = 0;
  for (const loc of I18N.LOCALES) for (const variant of ["adoption", "rm_sponsorship"]) {
    const res = APP.posterLayouts(data, loc, variant);
    assert.equal(res.length, 5);
    for (const r of res) {
      assert.equal(r.ok, true, `${loc} ${variant} ${r.templateId}: ${r.errors.join("; ")}`);
      n += 1;
    }
    if (variant === "rm_sponsorship") assert.ok(res.every((r) => r.layout.ops.some((o) => o.kind === "watermark")), "demo watermark");
  }
  assert.equal(n, 30);
  assert.deepEqual([...PS.TEMPLATE_IDS].sort(), ["ig_portrait", "ig_square", "tiktok_vertical", "wa_card", "wa_status"]);
  assert.equal(PS.assertQrPayloadAllowed("").mode, "placeholder");
  assert.throws(() => PS.assertQrPayloadAllowed("00020101021126580014A000000615"));
  assert.throws(() => PS.assertQrPayloadAllowed("https://shelter.example/duitnow"));
});

test("integer-sen RM campaigns pass C1-C7; demo pledges stay in memory and refuse payment data", () => {
  const s = APP.campaignSummary("2026-12-25");
  assert.equal(s.total, 4);
  assert.equal(s.passed, 4);
  for (const { c, v } of s.results) {
    assert.ok(Number.isSafeInteger(c.goal_sen) && Number.isSafeInteger(c.raised_sen));
    assert.equal(c.cost_breakdown.reduce((a, b) => a + b.amount_sen, 0), c.goal_sen);
    assert.equal(v.display.pledgeMode, "in_memory_demo");
  }
  const store = RM.createDemoPledgeStore();
  store.pledge(s.results[0].c.id, 10);
  store.pledge(s.results[0].c.id, 5);
  assert.equal(store.total(s.results[0].c.id), 1500);
  assert.equal(store.persistence, "memory_only");
  assert.throws(() => store.pledge(s.results[0].c.id, 5, { card_number: "4111" }));
  assert.equal(RM.senToRmLabel(123456), "RM1,235");
  assert.equal(I18N.formatRmFromSen(2125000), "RM21,250");
  const bad = { ...s.results[0].c, goal_rm: 300 };
  assert.equal(RM.validateCampaign(bad, { today: "2026-12-25" }).ok, false, "float RM field refused");
});

test("64-bit SimHash flags near-duplicate listings and the app wires it", () => {
  const idx = RM.createDuplicateIndex();
  const a = "Very manja kitten looking for a loving home, vaccinated and dewormed, litter trained, please call";
  idx.add("1", a);
  const near = idx.check(a.replace("please call", "please call now"));
  assert.equal(near.duplicate, true);
  assert.ok(near.matches[0].distance <= RM.DEFAULT_SIMHASH_THRESHOLD);
  assert.equal(idx.check("Senior dog, gentle and calm guard dog needs a quiet family garden in Penang").duplicate, false);
  assert.equal(RM.simhash64(a).hex.length, 16);
  const js = readText(path.join(V5, "app_v5.js"));
  assert.match(js, /dupIndex\.add\(/);
  assert.match(js, /campaignIndex\.check\(/);
});

test("Single-Listing what-if tips are real re-scores that lower risk; triage ranks and exports no IDs", () => {
  const base = ENG.scoreListing(APP.SAMPLE_LISTING, bundle);
  assert.ok(base.prob > 0 && base.prob < 1);
  assert.equal(base.model, "v5_student_listing_only");
  const tips = APP.whatIfTips(APP.SAMPLE_LISTING, bundle);
  assert.ok(tips.length >= 1);
  for (const t of tips) {
    assert.ok(t.after < t.before);
    assert.ok(Math.abs(t.before - base.prob) < 1e-12);
  }
  const rows = APP.triage(APP.syntheticBatchRows(), bundle);
  assert.equal(rows.length, 12);
  for (let i = 1; i < rows.length; i += 1) assert.ok(rows[i - 1].prob >= rows[i].prob);
  const csv = APP.rankedCsv(rows);
  assert.equal(csv.trim().split("\n").length, 13);
  assert.doesNotMatch(csv, /demo-shelter|RescuerID|PetID|Description/);
  const shelterAware = ENG.scoreBatch(APP.syntheticBatchRows(), bundle).map((r) => r.z);
  assert.ok(shelterAware.every(Number.isFinite));
});

test("I-2: batch triage with negative Age (-1, -5) yields finite probabilities", () => {
  const recs = APP.syntheticBatchRows().map((r, i) => (i === 0 ? { ...r, Age: "-1" } : i === 1 ? { ...r, Age: "-5" } : r));
  assert.ok(recs.some((r) => r.Age === "-1") && recs.some((r) => r.Age === "-5"));
  const scored = ENG.scoreBatch(recs, bundle);
  assert.equal(scored.length, recs.length);
  for (const r of scored) assert.ok(Number.isFinite(r.z) && Number.isFinite(r.prob) && r.prob > 0 && r.prob < 1);
  const rows = APP.triage(recs, bundle);
  assert.equal(rows.length, recs.length);
  for (const r of rows) assert.ok(Number.isFinite(r.prob) && Number.isFinite(r.probListing));
  // CSV path end to end (header + negative ages) scores cleanly too
  const cols = Object.keys(recs[0]);
  const csv = [cols.join(","), ...recs.map((r) => cols.map((c) => `"${String(r[c]).replace(/"/g, '""')}"`).join(","))].join("\n");
  const parsed = ENG.parseCsv(csv);
  assert.ok(APP.triage(parsed, bundle).every((r) => Number.isFinite(r.prob)));
});

test("I-1/N-2/N-4: dynamic outputs are stored as i18n keys and re-rendered on locale switch", () => {
  const js = readText(path.join(V5, "app_v5.js"));
  for (const id of ["enhance-status", "bench-live", "photo-status", "poster-status", "impact-dup-status", "batch-status"]) {
    assert.match(js, new RegExp(`setStatus\\("${id}"`), id);
    assert.doesNotMatch(js, new RegExp(`\\$\\("${id}"\\)\\.textContent\\s*=\\s*t\\(`), `${id} bypasses setStatus`);
  }
  const apply = js.slice(js.indexOf("function applyDom()"), js.indexOf("function setLocale("));
  assert.match(apply, /for \(const \[id, parts\] of Object\.entries\(state\.status\)\) setStatus\(id, parts\)/);
  assert.match(apply, /if \(state\.posters\.length > 0\) renderPosters\(\)/);
  assert.match(apply, /shelterTouched\) \$\("poster-shelter"\)\.value = t\("v5\.default_shelter"\)/);
  // no raw exception text reaches the UI
  assert.doesNotMatch(js, /reply\.error|msg: String\(|loadError = String/);
  assert.equal(APP.loadErrorKey(new Error("integrity mismatch")), "v5.err_integrity");
  assert.equal(APP.loadErrorKey(new Error("HTTP 404")), "v5.err_network");
  assert.equal(APP.loadErrorKey(new Error("bad json")), "v5.err_integrity");
  // Tab 3 state names localize through STATES
  assert.equal(APP.stateNameByLabel("Selangor", "zh-Hans"), "雪兰莪");
  assert.equal(APP.stateNameByLabel("Pulau Pinang", "zh-Hans"), "槟城");
  assert.equal(APP.stateNameByLabel("Pulau Pinang", "ms"), "Pulau Pinang");
  for (const c of RM.DEMO_CAMPAIGNS) assert.match(APP.stateNameByLabel(c.shelter.state, "zh-Hans"), /^[\u4e00-\u9fff]+$/, c.shelter.state);
  assert.match(js, /stateNameByLabel\(c\.shelter\.state, state\.locale\)/);
  const html = readText(path.join(V5, "index.html"));
  assert.match(html, /id="poster-shelter"[^>]*value="Demo Shelter A"/);
  assert.equal(APP.tr("en", "v5.default_shelter"), "Demo Shelter A");
  assert.doesNotMatch(APP.tr("zh-Hans", "v5.default_shelter"), /[A-Za-z]/);
});

/* ================================ 5. HTML / links / external URLs ================================ */
test("v5 HTML: CSP, 4-tab IA, local asset/link integrity, no inline script/style/handlers", () => {
  const html = readText(path.join(V5, "index.html"));
  assert.match(html, /http-equiv="Content-Security-Policy"[\s\S]*default-src 'self'; script-src 'self'; style-src 'self'/);
  const tabs = [...html.matchAll(/role="tab" id="(tab-[a-z]+)" aria-controls="(panel-[a-z]+)"/g)].map((m) => [m[1], m[2]]);
  assert.deepEqual(tabs.map((t) => t[0]), ["tab-listing", "tab-studio", "tab-impact", "tab-batch"]);
  for (const [, panel] of tabs) assert.match(html, new RegExp(`id="${panel}" role="tabpanel"`));
  const refs = [...html.matchAll(/\s(?:src|href)="([^"]+)"/g)].map((m) => m[1]);
  assert.ok(refs.length >= 4);
  for (const r of refs) {
    if (r.startsWith("#") || r === "data:,") continue;
    assert.doesNotMatch(r, /^[a-z]+:/i, `non-local ref ${r}`);
    assert.ok(fs.existsSync(path.resolve(V5, r.split("?")[0])), `missing asset ${r}`);
  }
  assert.ok(refs.includes("../index.html"), "rollback link to the v4.1 page");
  for (const m of html.matchAll(/<script\b([^>]*)>([\s\S]*?)<\/script>/g)) {
    assert.match(m[1], /src="/);
    assert.equal(m[2].trim(), "");
  }
  assert.doesNotMatch(html, /\sstyle="/);
  assert.doesNotMatch(html, /\son[a-z]+="/i);
  const ids = new Set([...html.matchAll(/\sid="([^"]+)"/g)].map((m) => m[1]));
  const js = readText(path.join(V5, "app_v5.js"));
  for (const m of js.matchAll(/\$\("([a-z0-9-]+)"\)/g)) assert.ok(ids.has(m[1]), `app_v5.js needs #${m[1]}`);
  for (const m of js.matchAll(/import\s.*?from\s+"(\.\/[^"]+)"/g)) assert.ok(fs.existsSync(path.join(V5, m[1])), m[1]);
  assert.ok(fs.existsSync(path.resolve(V5, APP.BUNDLE_URL)), "bundle URL resolves");
});

test("zero external URLs / CDN / fonts / trackers; only the same-origin bundle is fetched", () => {
  for (const f of APP_FILES) {
    const s = readText(path.join(V5, f));
    assert.doesNotMatch(s, /https?:\/\//i, `${f} contains an absolute URL`);
    assert.doesNotMatch(s, /@import|fonts\.googleapis|gstatic|cdn\.|googletagmanager|analytics|sentry|unpkg|jsdelivr/i, f);
  }
  const allowed = { "poster_studio.js": 3, "rm_campaigns_simhash.js": 1 };
  for (const f of Object.keys(KIT_SHA)) {
    const hits = (readText(path.join(V5, f)).match(/https?:\/\//g) || []).length;
    assert.equal(hits, allowed[f] || 0, `${f}: only sealed https-validator / unused share-link helper strings`);
  }
  const app = readText(path.join(V5, "app_v5.js"));
  assert.doesNotMatch(app, /whatsappTextLink|XMLHttpRequest|sendBeacon|navigator\.sendBeacon|WebSocket/);
  const fetches = [...app.matchAll(/fetch\(([^,)]+)/g)].map((m) => m[1].trim());
  assert.deepEqual(fetches, ["BUNDLE_URL"]);
  assert.equal(APP.BUNDLE_URL, "../data/model_weights_v5.json");
  const engine = readText(path.join(V5, "v5_engine.js"));
  assert.doesNotMatch(engine, /fetch\(|localStorage|document\./);
  assert.deepEqual(netCalls, []);
});

/* ================================ 6. privacy / leaks ================================ */
test("no IDs, emails, home paths or commercial identity in shipped v5 files", { skip: !TRAIN_CSV && NO_DATA_OK }, () => {
  const files = [
    ...APP_FILES.map((f) => path.join(V5, f)),
    rel("web", "data", "model_weights_v5.json"), rel("tests", "fixtures", "v5_fold1_parity_ref.json"),
    rel("writeup", "WRITEUP_V5.md"), rel("notebooks", "petfinder_v5_cpu_repro.ipynb"),
    rel("scripts", "capture_v5_demo_clips.mjs"), rel("scripts", "export_v5_web_bundle.py"), rel("scripts", "check_writeup_v5.py"),
    rel("scripts", "gen_v5_unicode_tables.py"), rel("web", "README.md"), path.join(HERE, "test_web_v5.mjs"),
  ];
  const texts = files.map((f) => [path.basename(f), readText(f)]);
  for (const [name, s] of texts) {
    assert.doesNotMatch(s, HOME_OR_EMAIL, name);
    assert.doesNotMatch(s, IDENTITY, name);
  }
  const recs = trainRecords();
  const rescuers = new Set(recs.map((r) => ENG.trimText(r.RescuerID)).filter(Boolean));
  const pets = new Set(recs.map((r) => ENG.trimText(r.PetID)).filter(Boolean));
  assert.equal(rescuers.size, 5595);
  assert.equal(pets.size, 14993);
  const big = texts.filter(([n]) => n !== "test_web_v5.mjs").map(([, s]) => s).join("\n");
  let hits = 0;
  for (const id of rescuers) if (big.includes(id)) hits += 1;
  for (const id of pets) if (big.includes(id)) hits += 1;
  assert.equal(hits, 0);
});

/* ================================ 7. launch assets ================================ */
test("WRITEUP_V5.md <= 1,500 words, cites verified metrics, links live YouTube/Kaggle/v5/commit (E-2)", () => {
  const s = readText(rel("writeup", "WRITEUP_V5.md"));
  const words = (s.match(/\S+/g) || []).length;
  report.writeup_words = words;
  assert.ok(words <= 1500, `${words} words`);
  for (const need of ["0.6849", "0.7072", "0.7038", "0.6954", "202,500 B", "197.8 KB", "$0.0689", "1.49e-08", "Bahasa Melayu", "Simplified Chinese", "5 posters", "integer sen", "SimHash", "https://luohu-arch.github.io/petfinder-ai-fur-good/v5/", "https://www.kaggle.com/code/kaee0088/petfinder-v5-cpu-repro", "fa6d00c9670a26ca9ba25ce7e9392d3984df712b"]) {
    assert.ok(s.includes(need), need);
  }
  assert.ok(!s.includes("[[PENDING_"), "no pending placeholders");
  assert.match(s, /https:\/\/youtu\.be\/d-c_Busf5Fs\b/);
  assert.match(s, /https:\/\/youtu\.be\/[A-Za-z0-9_-]{11}/);
});

test("demo capture plan aligns with the 8 shots of narration_script_v5.json (6bfff526eccd)", () => {
  assert.equal(sha256(read(CAP.NARRATION_PATH)), "6bfff526eccd886c552b376842e37d691052242b41d33ca0b1dd636ec9615018");
  const plan = CAP.loadPlan();
  assert.equal(plan.shots.length, 8);
  assert.deepEqual(plan.shots.map((s) => s.id), [1, 2, 3, 4, 5, 6, 7, 8]);
  assert.equal(plan.total, 145);
  assert.equal(plan.runtime_seconds, 145);
  assert.deepEqual(plan.shots.map((s) => s.file), ["01", "02", "03", "04", "05", "06", "07", "08"].map((n) => `shot_${n}.mp4`));
  for (const s of plan.shots) assert.ok(["listing", "studio", "impact", "batch"].includes(s.tab));
  const src = readText(rel("scripts", "capture_v5_demo_clips.mjs"));
  assert.match(src, /Fetch\.failRequest/);
  assert.match(src, /"127\.0\.0\.1"/);
  assert.doesNotMatch(src, /https:\/\//);
  // N-3: strict same-origin allow-list and URI-decode guard
  assert.match(src, /startsWith\(`\$\{origin\}\/`\)/);
  assert.doesNotMatch(src, /127\\\.0\\\.0\\\.1:\\d\+/);
  assert.match(src, /try \{\s*pathname = decodeURIComponent\(url\.pathname\);\s*\} catch \(_\) \{\s*res\.writeHead\(400\)/);
  // TV-range BT.709 tagging for yuv420p
  for (const f of ['"-pix_fmt", "yuv420p"', '"-color_range", "tv"', '"-colorspace", "bt709"', '"-color_primaries", "bt709"', '"-color_trc", "bt709"']) assert.ok(src.includes(f), f);
});

test("I-3: Studio shots 4 and 6 re-load (and for 6, enhance) the demo photo after navigation", () => {
  assert.equal(CAP.SHOT_ACTIONS[3].tab, "studio");
  assert.equal(CAP.SHOT_ACTIONS[4].pre, "photo");
  assert.equal(CAP.SHOT_ACTIONS[6].pre, "photo+enhance");
  assert.deepEqual([...CAP.PRECONDITIONS.photo], ["load_photo", "await_enhance_enabled"]);
  assert.deepEqual([...CAP.PRECONDITIONS["photo+enhance"]], ["load_photo", "await_enhance_enabled", "click_enhance", "await_enhance_done"]);
  for (const id of [4, 6]) assert.ok(CAP.PRECONDITIONS[CAP.SHOT_ACTIONS[id].pre].includes("load_photo"), `shot ${id}`);
  for (const id of [1, 2, 5, 7, 8]) assert.equal(CAP.SHOT_ACTIONS[id].pre, undefined);
  const src = readText(rel("scripts", "capture_v5_demo_clips.mjs"));
  const loop = src.slice(src.indexOf('cdp.send("Page.navigate"'), src.indexOf("const framesDir"));
  assert.match(loop, /PRECONDITIONS\[action\.pre\]/);
});

test("petfinder_v5_cpu_repro.ipynb is valid nbformat 4, CPU-only, academic, unexecuted", () => {
  const nb = JSON.parse(readText(rel("notebooks", "petfinder_v5_cpu_repro.ipynb")));
  assert.equal(nb.nbformat, 4);
  assert.ok(nb.cells.length >= 10);
  const code = nb.cells.filter((c) => c.cell_type === "code");
  assert.ok(code.every((c) => Array.isArray(c.outputs) && c.outputs.length === 0 && c.execution_count === null));
  const all = nb.cells.map((c) => c.source.join("")).join("\n");
  for (const need of ["CUDA_VISIBLE_DEVICES", "run_cv", "final_student_artifact", V5_SHA, "luohu-arch", "0 GPU", "shared_rescuers"]) assert.ok(all.includes(need), need);
  assert.doesNotMatch(all, /\bcuda\(|torch|tensorflow|\.to\("cuda"\)/);
  // E-3: strict-SHA mode on the pinned runtime / FURGOOD_STRICT_SHA=1, drift note elsewhere
  for (const need of ["Python 3.9.6, numpy==2.0.2, scipy==1.13.1, scikit-learn==1.6.1, threadpoolctl==3.7.0", 'PINNED = ("3.9.6", "2.0.2", "1.13.1", "1.6.1")', 'os.environ.get("FURGOOD_STRICT_SHA") == "1"', "RUNTIME_DRIFT_NOTE: bundle reproduced under", "if STRICT_SHA:"]) assert.ok(all.includes(need), need);
  assert.ok(all.includes("AUC_TOL = 5e-4 if STRICT_SHA else 2.5e-3"), "AUC tolerance: strict 5e-4, cross-runtime 2.5e-3");
  for (const always of ["assert abs(diff) < AUC_TOL", 'assert p["pass_le_1e4"]', "assert hits_r == 0 and hits_p == 0"]) {
    const cell = nb.cells.find((c) => c.source.join("").includes(always));
    assert.ok(cell, always);
    assert.doesNotMatch(cell.source.join(""), /^\s*if\s+(not\s+)?STRICT_SHA\b/m, `${always} must stay unconditional`);
  }
  assert.equal(nb.metadata.accelerator, "none");
});

test.after(() => {
  process.stdout.write(`\n# v5 report ${JSON.stringify(report)}\n`);
});
