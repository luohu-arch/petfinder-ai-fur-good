/**
 * v5.2.1 default-off poster and walkthrough tests (node --test, zero dependencies, 0 network, 0 GPU).
 *
 * - src/web_v521/poster_v521.js: gating, I-3 care-fund wording parity (EN / BM / ZH), I-4 SVG accessible name and
 *   language tags, N-5 WCAG 2.1 contrast, I-5 offline deterministic geometry at 360x800, 390x844 and 1440x900.
 * - docs/v521_before_after_walkthrough.md: every number is re-scored here from the live v5.2 code and the frozen
 *   bundle bf84f90a4bc8; a drifted value fails.
 * - Nothing under web/ imports the v5.2.1 poster.
 * Any call to fetch during the run fails the suite.
 */
import test from "node:test";
import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const HERE = path.dirname(fileURLToPath(import.meta.url));
const COMP = path.resolve(HERE, "..");
const rel = (...p) => path.join(COMP, ...p);
const sha256 = (buf) => createHash("sha256").update(buf).digest("hex");

const netCalls = [];
globalThis.fetch = (...a) => {
  netCalls.push(a);
  throw new Error("network refused in tests");
};

const P = await import(rel("src", "web_v521", "poster_v521.js"));
const APP = await import(rel("web", "v52", "app_v52.js"));
const UR = await import(rel("web", "v51", "urgent_rescue_tier.js"));
const BUNDLE_BYTES = fs.readFileSync(rel("web", "data", "model_weights_v51.json"));
const bundle = JSON.parse(BUNDLE_BYTES.toString("utf8"));
const ON = Object.freeze({ enabled: true });
const STAGED = new RegExp("pre" + "view", "i");
const DRIFT = /medical|treatment|rawatan|perubatan|医疗|治疗|医药/i;
const BASE = Object.freeze({ name: "Biscuit", species: "dog", ageMonths: 48, state: 41401, goalSen: 25000, raisedSen: 5000 });

test("bundle is the frozen v5.1 bundle", () => {
  assert.equal(BUNDLE_BYTES.length, 249087);
  assert.equal(sha256(BUNDLE_BYTES), "bf84f90a4bc824d05e155852c7420daefa850ff3cb8451462ad149305fd6a06d");
});

test("gating: default off, exact v521=1 only, builders refuse without { enabled: true }", () => {
  for (const s of ["?v521=1", "v521=1", "?a=2&v521=1"]) assert.equal(P.isEnabled(s), true, s);
  for (const s of ["", "?", "?v521=0", "?v521=1&v521=1", "?v53=1", "?v521=1#x", "?x?v521=1", "?v521", null, 5]) assert.equal(P.isEnabled(s), false, String(s));
  for (const opts of [undefined, {}, { enabled: 1 }, { enabled: "true" }, Object.create({ enabled: true })]) {
    assert.throws(() => P.posterLayout(BASE, "en", "square", opts), P.PosterError);
    assert.throws(() => P.fitToViewport(360, 800, "square", opts), P.PosterError);
  }
  const doc = { createElement: () => assert.fail("must stay inert") };
  assert.deepEqual(P.mountPoster(doc, { search: "?v53=1" }, { appendChild: () => assert.fail("inert") }), { mounted: false });
});

function fakeDom() {
  const made = [];
  const doc = {
    createElement(tag) {
      const el = { tag, attrs: {}, setAttribute(k, v) { this.attrs[k] = String(v); } };
      made.push(el);
      return el;
    },
  };
  const root = { kids: [], appendChild(el) { this.kids.push(el); } };
  return { doc, root, made };
}

test("I-4 mount: localised aria-label and lang, no staged-release wording", () => {
  const seen = new Set();
  for (const [lang, tag] of [["en", "en"], ["ms", "ms"], ["zh", "zh-Hans"]]) {
    const { doc, root } = fakeDom();
    const r = P.mountPoster(doc, { search: "?v521=1" }, root, lang);
    assert.equal(r.mounted, true);
    const a = root.kids[0].attrs;
    assert.equal(a.lang, tag);
    assert.equal(a["data-v521"], "poster");
    assert.equal(a["aria-label"], P.STRINGS[lang].region);
    assert.doesNotMatch(a["aria-label"], STAGED);
    assert.doesNotMatch(a["aria-label"], /v5\.?\d/);
    seen.add(a["aria-label"]);
  }
  assert.equal(seen.size, 3);
  const { doc, root } = fakeDom();
  P.mountPoster(doc, { search: "?v521=1" }, root, "__proto__");
  assert.equal(root.kids[0].attrs.lang, "en");
  assert.doesNotMatch(fs.readFileSync(rel("src", "web_v521", "poster_v521.js"), "utf8"), STAGED);
});

test("I-3: one care-fund meaning in EN, BM and ZH; BM/ZH marked for native review in metadata only", () => {
  assert.equal(P.STRINGS.en.goal, "Care fund goal: {goal}");
  assert.equal(P.STRINGS.ms.goal, "Sasaran dana penjagaan: {goal}");
  assert.equal(P.STRINGS.zh.goal, "关爱基金目标：{goal}");
  assert.equal(P.STRINGS.ms.headline, "Bawa {name} pulang");
  for (const lang of P.LANGS) {
    for (const [k, v] of Object.entries(P.STRINGS[lang])) {
      const s = typeof v === "string" ? v : Object.values(v).join(" ");
      assert.doesNotMatch(s, DRIFT, `${lang}.${k}`);
      assert.doesNotMatch(s, /needsNativeReview|TODO|\?\?/, `${lang}.${k}`);
    }
    const cap = P.shareCaption(BASE, lang, ON);
    assert.ok(cap.includes(P.STRINGS[lang].goal.split("{goal}")[0].replace(/[:：]\s?$/, "")), lang);
    assert.doesNotMatch(cap, DRIFT);
  }
  assert.deepEqual([...P.STRING_META.fundScope], ["food", "foster", "care"]);
  assert.equal(P.STRING_META.en.needsNativeReview, false);
  assert.equal(P.STRING_META.ms.needsNativeReview, true);
  assert.equal(P.STRING_META.zh.needsNativeReview, true);
  assert.ok(Object.isFrozen(P.STRING_META.ms.pendingKeys));
});

function countMatches(s, re) {
  return (s.match(re) || []).length;
}

test("I-4 SVG: role=img, localised <title id> named by aria-labelledby, lang and xml:lang on root and every <text>", () => {
  const ids = new Set();
  for (const lang of P.LANGS) {
    const tag = P.LANG_TAGS[lang];
    for (const size of ["square", "story", "whatsapp_status", "ig_post"]) {
      const layout = P.posterLayout({ ...BASE, name: "Mi & <Ko>" }, lang, size, ON);
      const svg = P.renderSvg(layout, ON);
      const root = svg.slice(0, svg.indexOf(">") + 1);
      assert.match(root, /^<svg [^>]*role="img"/);
      const id = root.match(/aria-labelledby="([a-z0-9-]+)"/)[1];
      assert.match(root, new RegExp(`lang="${tag}" xml:lang="${tag}"`));
      assert.match(root, /aria-label="[^"]+"/);
      const after = svg.slice(root.length);
      assert.ok(after.startsWith(`<title id="${id}" lang="${tag}" xml:lang="${tag}">`), "title is the first child");
      const title = after.slice(after.indexOf(">") + 1, after.indexOf("</title>"));
      assert.ok(title.includes("Mi &amp; &lt;Ko&gt;"), "title escaped and names the pet");
      assert.ok(title.includes("RM 250.00"));
      assert.doesNotMatch(title, STAGED);
      assert.doesNotMatch(title, DRIFT);
      const texts = countMatches(svg, /<text /g);
      assert.ok(texts >= 7);
      assert.equal(countMatches(svg, new RegExp(`<text [^>]*lang="${tag}" xml:lang="${tag}"`, "g")), texts);
      assert.equal(countMatches(svg, /<title /g), 1);
      ids.add(id);
    }
  }
  assert.equal(ids.size, 6);
  const l = P.posterLayout(BASE, "ms", "square", ON);
  assert.ok(P.renderSvg(l, { enabled: true, titleId: "card-7-title" }).includes('aria-labelledby="card-7-title"'));
  for (const bad of ["7x", "A", "x\"y", "x".repeat(49), 5]) assert.throws(() => P.renderSvg(l, { enabled: true, titleId: bad }), P.PosterError);
  assert.throws(() => P.renderSvg({ ...l, langTag: "fr" }, ON), P.PosterError);
  assert.throws(() => P.renderSvg({ ...l, title: "" }, ON), P.PosterError);
  assert.equal(P.renderSvg(l, ON), P.renderSvg(P.posterLayout(BASE, "ms", "square", ON), ON), "deterministic");
});

test("N-5: exact WCAG 2.1 contrast of every poster colour pair", () => {
  const expect = { "ink/bg": 14.943, "muted/bg": 6.171, "accent/bg": 4.913, "muted/photo": 4.857, "bar/bg": 3.077, "fill/bar": 4.597 };
  const got = {};
  for (const [f, b, min, kind] of P.WCAG_PAIRS) {
    const r = P.contrastRatio(P.COLORS[f], P.COLORS[b]);
    assert.ok(r >= min, `${f}/${b} ${r} < ${min} (${kind})`);
    got[`${f}/${b}`] = Math.round(r * 1000) / 1000;
  }
  assert.deepEqual(got, expect);
  assert.equal(P.contrastRatio("#ffffff", "#000000"), 21);
  assert.ok(P.contrastRatio("#f3d9c4", "#fff8ef") < 3, "the v5.3 track failed 1.4.11");
  const svg = P.renderSvg(P.posterLayout(BASE, "en", "square", ON), ON);
  assert.ok(svg.includes('fill="#b48563"') && svg.includes('fill="#052e16"'));
  assert.throws(() => P.luminance("#FFF"), P.PosterError);
});

test("I-5 geometry: no overflow for every language, size and stress input; offline viewport fit table", () => {
  const stress = [
    BASE,
    { ...BASE, name: "W".repeat(24), raisedSen: 25000, story: "M".repeat(280) },
    { ...BASE, name: "领".repeat(24), ageMonths: 300, goalSen: 10000000, raisedSen: 0, story: "猫".repeat(280) },
    { ...BASE, name: "Comel Manja Bulu Lebat", state: 41332, species: "cat", ageMonths: 0, story: "Suka bermain. ".repeat(20).trim() },
  ];
  for (const lang of P.LANGS) for (const size of ["square", "story"]) for (const inp of stress) {
    const L = P.posterLayout(inp, lang, size, ON);
    assert.equal(L.overflow, false, `${lang} ${size} ${inp.name}`);
    const inner = L.w - 2 * 72;
    for (const e of L.elements) {
      assert.ok(e.x >= 0 && e.y >= 0 && e.y <= L.h, "inside canvas");
      if (e.kind === "text") assert.ok(P.textWidth(e.text, e.size) <= inner, `${lang} width`);
      if (e.kind === "bar") assert.ok(e.fillW >= 0 && e.fillW <= e.w);
    }
  }
  const rows = P.VIEWPORTS.map(([w, h]) => {
    const sq = P.fitToViewport(w, h, "square", ON);
    const st = P.fitToViewport(w, h, "story", ON);
    assert.equal(sq.horizontalOverflow, false);
    assert.equal(st.horizontalOverflow, false);
    assert.match(sq.method, /not a real-phone measurement/);
    return [`${w}x${h}`, sq.narrow, sq.contentWidth, sq.shownWidth, st.shownHeight, sq.minTextPx];
  });
  assert.deepEqual(rows, [
    ["360x800", true, 314, 314, 558, 8.1],
    ["390x844", true, 344, 344, 611, 8.9],
    ["1440x900", false, 1110, 1080, 1920, 28],
  ]);
  assert.throws(() => P.fitToViewport(100, 800, "square", ON), P.PosterError);
  assert.throws(() => P.fitToViewport(360, 800, "banner", ON), P.PosterError);
});

test("enhancer honesty kept: pixel edits have a modelled effect of exactly 0", () => {
  const r = P.photoAdoptionDelta({ photosBefore: 1, photosAfter: 1, pixelsEdited: true, rateTable: [0.3, 0.3, 0.3, 0.3, 0.3, 0.3] }, ON);
  assert.equal(r.pixel_edit_effect_pp, 0);
  assert.equal(r.delta_pp, 0);
  assert.equal(r.pixel_edit_modelled, false);
});

function walkJson() {
  const md = fs.readFileSync(rel("docs", "v521_before_after_walkthrough.md"), "utf8");
  const s = md.indexOf("```json\n");
  const e = md.indexOf("\n```", s + 8);
  return { md, data: JSON.parse(md.slice(s + 8, e)) };
}

test("walkthrough: every number re-scored from the live /v52/ code and the frozen bundle", () => {
  const { md, data } = walkJson();
  assert.equal(data.claim, "illustrative composite, not a real pet or shelter outcome");
  assert.equal(data.pixel_edit_effect_pp, 0);
  assert.equal(data.base, "URGENT_SAMPLE");
  const base = { ...APP.URGENT_SAMPLE, ...data.base_overrides };
  const r4 = (x) => Math.round(x * 10000) / 10000;
  const scored = {};
  for (const [k, st] of Object.entries(data.states)) {
    const over = {};
    for (const [f, v] of Object.entries(st.overrides)) over[f] = v === "@description_b" ? data.description_b : v;
    const rec = { ...base, ...over };
    const m = APP.listingModel(rec, bundle);
    scored[k] = m;
    assert.equal(r4(m.p30), st.p30, `${k} p30`);
    assert.equal(r4(m.p100), st.p100, `${k} p100`);
    assert.equal(m.band.band, st.band, `${k} band`);
    if (st.label30) assert.equal(UR.pctLabel(m.p30), st.label30);
    if (st.label100) assert.equal(UR.pctLabel(m.p100), st.label100);
    if (st.near) assert.deepEqual(m.band.near, st.near);
    if (st.tier) {
      const d = APP.draftFor(m.band.band, rec, "2026-12-26");
      assert.equal(d.campaign.tier, st.tier);
      assert.equal(d.card.vars.goal, st.goal);
      assert.equal(d.check.ok, true);
      assert.deepEqual(d.check.errors, []);
      assert.equal(d.check.display.demoWatermark, true);
      assert.equal(d.campaign.status, "draft");
      assert.equal(d.campaign.raised_sen, 0);
      assert.equal(d.campaign.suggestion.auto_publish, false);
    }
  }
  // The prose quotes the same numbers.
  for (const s of ["81% (0.8130)", "61% (0.6089)", "81% (0.8053)", "53% (0.5298)", "| 0.5614 | -4.7 pp |",
    "| 0.6112 | +0.2 pp |", "| 0.5563 | -5.3 pp |", "| 0.5298 | -7.9 pp |", "RM250", "foster care: RM500", "7.9 percentage points"]) {
    assert.ok(md.includes(s), s);
  }
  const pp = (k) => Math.round((scored[k].p100 - scored.a.p100) * 1000) / 10;
  assert.deepEqual([pp("photos_only"), pp("health_only"), pp("health_described"), pp("b")], [-4.7, 0.2, -5.3, -7.9]);
  // Only the photo count changed among photo inputs; the model has no pixel input.
  assert.equal(base.PhotoAmt, "1");
  assert.equal(data.states.b.overrides.PhotoAmt, "3");
  assert.ok(!Object.keys(data.states.b.overrides).some((k) => /pixel|image|photo_?data/i.test(k)));
});

test("N-2: spaced or hyphenated phone numbers refused; renderSvg refuses negative sizes; top block tracked directly", () => {
  for (const name of ["012-345-6789", "Tel 012 345 6789", "0123-4567", "01-2-3-4-5-6-7"]) {
    assert.throws(() => P.posterLayout({ ...BASE, name }, "en", "square", ON), P.PosterError, name);
  }
  assert.throws(() => P.posterLayout({ ...BASE, story: "Call 03 2222 3333 today" }, "en", "story", ON), P.PosterError);
  for (const name of ["Biscuit 2", "Ah Boy 123", "Lucky 12-34"]) {
    assert.equal(P.posterLayout({ ...BASE, name }, "en", "square", ON).overflow, false, name);
  }
  const L = P.posterLayout(BASE, "en", "square", ON);
  assert.ok(P.renderSvg(L, ON).startsWith("<svg "));
  const tamper = (fn) => {
    const copy = JSON.parse(JSON.stringify(L));
    fn(copy);
    return copy;
  };
  const bar = L.elements.findIndex((e) => e.kind === "bar");
  const text = L.elements.findIndex((e) => e.kind === "text");
  for (const fn of [
    (c) => { c.w = -1080; }, (c) => { c.h = -1; },
    (c) => { c.elements[0].w = -5; }, (c) => { c.elements[0].h = -5; },
    (c) => { c.elements[bar].fillW = -10; }, (c) => { c.elements[text].size = -38; },
  ]) assert.throws(() => P.renderSvg(tamper(fn), ON), P.PosterError);
  // negative coordinates stay allowed (x/y are positions, not sizes)
  assert.ok(P.renderSvg(tamper((c) => { c.elements[text].x = -4; }), ON).includes('x="-4"'));
  const src = fs.readFileSync(rel("src", "web_v521", "poster_v521.js"), "utf8");
  const body = src.slice(src.indexOf("export function posterLayout("), src.indexOf("const TITLE_ID_RE"));
  assert.ok(body.indexOf("const topMaxY") >= 0 && body.indexOf("const topMaxY") < body.indexOf("y: barY - 70"));
  assert.match(body, /const overflow = topMaxY > barY - 70 - 40 \|\|/);
});

test("D1-N-2: dotted, slashed, bracketed, dashed and non-ASCII-digit phones refused; weight and fill width checked", () => {
  for (const name of ["012.345.6789", "012/345/6789", "012_345_6789", "(012) 345 6789", "012\u2013345\u20136789",
    "012\u2014345\u20146789", "\uff10\uff11\uff12\uff13\uff14\uff15\uff16\uff17", "\u0660\u0661\u0662\u0663\u0664\u0665\u0666"]) {
    assert.throws(() => P.posterLayout({ ...BASE, name }, "en", "square", ON), P.PosterError, name);
  }
  assert.throws(() => P.posterLayout({ ...BASE, story: "Ring 03.2222.3333 today" }, "en", "story", ON), P.PosterError);
  for (const name of ["Biscuit 2", "Mochi (2)", "Lucky 12.34", "Ah Boy 123456"]) {
    assert.equal(P.posterLayout({ ...BASE, name }, "en", "square", ON).overflow, false, name);
  }
  const L = P.posterLayout(BASE, "en", "square", ON);
  const tamper = (fn) => {
    const copy = JSON.parse(JSON.stringify(L));
    fn(copy);
    return copy;
  };
  const bar = L.elements.findIndex((e) => e.kind === "bar");
  const text = L.elements.findIndex((e) => e.kind === "text");
  for (const fn of [
    (c) => { c.elements[text].weight = -700; },
    (c) => { c.elements[bar].fillW = c.elements[bar].w + 1; },
    (c) => { c.elements[bar].fillW = 1.5; },
    (c) => { c.elements[bar].w = "936"; },
  ]) assert.throws(() => P.renderSvg(tamper(fn), ON), P.PosterError);
  // a full bar (fillW === w) is still allowed
  assert.ok(P.renderSvg(tamper((c) => { c.elements[bar].fillW = c.elements[bar].w; }), ON).startsWith("<svg "));
});

test("isolation: nothing under web/ imports the v5.2.1 poster; the poster has no network or storage API", () => {
  const hits = [];
  const walk = (d) => {
    for (const ent of fs.readdirSync(d, { withFileTypes: true })) {
      const p = path.join(d, ent.name);
      if (ent.isDirectory()) walk(p);
      else if (/\.(js|html|json|css)$/.test(ent.name) && /web_v521|poster_v521/.test(fs.readFileSync(p, "utf8"))) hits.push(p);
    }
  };
  walk(rel("web"));
  assert.deepEqual(hits, []);
  const src = fs.readFileSync(rel("src", "web_v521", "poster_v521.js"), "utf8").replace('xmlns="http://www.w3.org/2000/svg"', "");
  assert.doesNotMatch(src, /fetch\(|XMLHttpRequest|WebSocket|sendBeacon|EventSource|localStorage|indexedDB|https?:\/\/|\beval\(|new Function\(|\bimport\s*\(|^import /m);
  assert.deepEqual(netCalls, []);
});
