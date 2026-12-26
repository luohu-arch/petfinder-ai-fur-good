/**
 * v5.3 adoption card tests (node --test, 0 network, 0 GPU, no train.csv needed).
 *
 * Default OFF; layout / cost / share text / exposure LUT / crop equal the Python twin's parity fixture;
 * the Canvas renderer draws every line and the simulated watermark on a recording context; the module has no
 * network or storage APIs and is not referenced by any shipped page.
 */
import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const HERE = path.dirname(fileURLToPath(import.meta.url));
const COMP = path.resolve(HERE, "..");
const MOD_PATH = path.join(COMP, "src", "web_v53", "adoption_card_v53.js");
const C = await import(MOD_PATH);
const FIX = JSON.parse(fs.readFileSync(path.join(HERE, "fixtures", "v53_card_parity.json"), "utf8"));
const ON = { enabled: true };

test("both v5.3 features are off by default and refuse to run without { enabled: true }", () => {
  assert.deepEqual({ ...C.V53_FLAGS }, { adoption_card: false, photo_enhance: false });
  assert.ok(Object.isFrozen(C.V53_FLAGS));
  const listing = FIX.listings[0];
  assert.throws(() => C.buildCardSpec(listing, "en", "wa_status"), C.CardError);
  assert.throws(() => C.buildCardSpec(listing, "en", "wa_status", { enabled: 1 }), C.CardError);
  const img = C.syntheticImage(8, 8, 1);
  assert.throws(() => C.enhancePreview(8, 8, img, "ig_square"), C.CardError);
  assert.throws(() => C.renderCard({}, {}, {}), C.CardError);
});

test("card specs equal the Python twin for 5 listings x 3 languages x 4 formats", () => {
  assert.equal(FIX.cards.length, 60);
  for (const c of FIX.cards) {
    const spec = C.buildCardSpec({ ...FIX.listings[c.listing] }, c.lang, c.format, ON);
    assert.deepEqual(spec, c.spec, `${c.listing} ${c.lang} ${c.format}`);
  }
});

test("exposure LUT, stats and composition crop equal the Python twin", () => {
  assert.equal(FIX.images.length, 16);
  for (const im of FIX.images) {
    const got = C.enhancePreview(im.w, im.h, C.syntheticImage(im.w, im.h, im.seed), im.target, ON);
    assert.deepEqual(got, im.result, `${im.w}x${im.h} seed ${im.seed} ${im.target}`);
  }
});

test("wrapping (Latin hard break, CJK with Latin, ellipsis) equals the Python twin", () => {
  for (const w of FIX.wraps) assert.deepEqual(C.wrapText(w.text, w.size, w.max_w, w.max_lines), w.lines);
});

test("every card is simulated, illustrative, integer sen, without payment fields, URLs or IDs", () => {
  for (const c of FIX.cards) {
    const s = c.spec;
    assert.equal(s.campaign.simulated, true);
    assert.equal(s.campaign.illustrative, true);
    assert.equal(s.campaign.payment_fields, 0);
    for (const i of s.campaign.items) assert.ok(Number.isInteger(i.amount_sen) && i.amount_sen > 0);
    assert.equal(s.campaign.total_sen, s.campaign.items.reduce((a, i) => a + i.amount_sen, 0));
    assert.ok(s.share_text.includes(s.watermark));
    assert.ok(!/https?:\/\/|www\.|wa\.me|\+?60\d{6,}|[0-9a-f]{9}/i.test(s.share_text));
    assert.ok(s.bottom <= s.height - 72);
    for (const b of s.blocks) for (const ln of b.lines) assert.ok(ln.w <= s.width - 144);
  }
});

test("listing validation refuses unknown fields, bools as numbers, ID-like nicknames and bad states", () => {
  const base = { ...FIX.listings[1] };
  assert.throws(() => C.buildCardSpec({ ...base, PetID: "x" }, "en", "ig_square", ON), /unknown/);
  assert.throws(() => C.buildCardSpec({ ...base, age_months: true }, "en", "ig_square", ON), /age_months/);
  assert.throws(() => C.buildCardSpec({ ...base, vaccinated: 1 }, "en", "ig_square", ON), /vaccinated/);
  assert.throws(() => C.buildCardSpec({ ...base, state: 99999 }, "en", "ig_square", ON), /state/);
  assert.throws(() => C.buildCardSpec({ ...base, nickname: "abcdefabc" }, "en", "ig_square", ON), /ID/);
  assert.throws(() => C.buildCardSpec({ ...base, nickname: "Bo1" }, "en", "ig_square", ON), /letters/);
  assert.throws(() => C.buildCardSpec({ ...base, nickname: "a\u202eb" }, "en", "ig_square", ON), /letters/);
  assert.throws(() => C.buildCardSpec(base, "fr", "ig_square", ON), /lang/);
  assert.throws(() => C.rmLabel(1.5), C.CardError);
  assert.equal(C.rmLabel(15005), "RM 150.05");
});

test("renderCard draws every line and the watermark on a recording 2D context", () => {
  const calls = [];
  const ctx = new Proxy({}, {
    get(_t, prop) {
      if (prop === "calls") return calls;
      return (...args) => calls.push([prop, ...args]);
    },
    set(_t, prop, value) { calls.push(["set:" + String(prop), value]); return true; },
  });
  const spec = FIX.cards.find((c) => c.lang === "zh" && c.format === "wa_status").spec;
  const res = C.renderCard(ctx, spec, ON);
  const texts = calls.filter((c) => c[0] === "fillText").map((c) => c[1]);
  const lineCount = spec.blocks.reduce((a, b) => a + b.lines.length, 0);
  assert.equal(res.lines, lineCount);
  assert.equal(texts.length, lineCount + 1);
  assert.equal(texts[texts.length - 1], spec.watermark);
  assert.ok(calls.some((c) => c[0] === "save") && calls.some((c) => c[0] === "restore"));
  const photo = { width: 400, height: 300 };
  calls.length = 0;
  C.renderCard(ctx, spec, { enabled: true, photo, crop: { x: 10, y: 0, w: 240, h: 300 } });
  const draw = calls.find((c) => c[0] === "drawImage");
  assert.ok(draw && draw[1] === photo && draw.length === 10);
});

test("enhanced pixels follow the LUT, alpha is untouched, oversize images are refused", () => {
  const img = C.syntheticImage(50, 40, 2);
  const r = C.enhancePreview(50, 40, img, "ig_square", ON);
  const out = C.applyLut(img, r.lut);
  for (let i = 0; i < img.length; i += 4) {
    assert.equal(out[i], r.lut[img[i]]);
    assert.equal(out[i + 3], img[i + 3]);
  }
  assert.equal(r.ledger.gpu_hours, 0);
  assert.equal(r.ledger.network_requests, 0);
  assert.equal(r.ledger.usd, 0);
  assert.throws(() => C.enhancePreview(50, 40, new Uint8Array(10), "ig_square", ON), /bytes/);
  assert.throws(() => C.enhancePreview(10, 10, new Uint8Array(400), "ig_square", { enabled: true, maxPixels: 50 }), /larger/);
});

test("Item 464 I-5: fullwidth hex nicknames are refused as IDs (NFKC fold, same as Python)", () => {
  const base = { ...FIX.listings[1] };
  for (const nick of ["\uff41\uff42\uff43\uff44\uff45\uff46\uff41\uff42\uff43", "\uff21\uff22\uff23\uff24\uff25\uff26\uff21\uff22\uff23"]) {
    assert.throws(() => C.buildCardSpec({ ...base, nickname: nick }, "en", "ig_square", ON), /ID/);
  }
});

test("Item 464 N-2: maxPixels must be an integer in [1, MAX_PIXELS]; the hard cap matches Python (4,000,000)", () => {
  const img = C.syntheticImage(4, 4, 1);
  for (const bad of [0, -1, 1.5, NaN, Infinity, "16", 4000001]) {
    assert.throws(() => C.enhancePreview(4, 4, img, "ig_square", { enabled: true, maxPixels: bad }), /maxPixels/, String(bad));
  }
  assert.throws(() => C.enhancePreview(2001, 2001, new Uint8Array(2001 * 2001 * 4), "ig_square", ON), /larger/);
});

test("Item 464 N-3: bad crops and prototype-inherited listings are refused", () => {
  const ctx = new Proxy({}, { get: () => () => {}, set: () => true });
  const spec = FIX.cards[0].spec;
  const photo = { width: 400, height: 300 };
  for (const crop of [{ x: 0, y: 0, w: 0, h: 300 }, { x: 0, y: 0, w: 240, h: 0 }, { x: -1, y: 0, w: 10, h: 10 },
    { x: 0, y: 0, w: 401, h: 300 }, { x: 0.5, y: 0, w: 10, h: 10 }, { x: 0, y: 0, w: NaN, h: 10 }]) {
    assert.throws(() => C.renderCard(ctx, spec, { enabled: true, photo, crop }), /crop/, JSON.stringify(crop));
  }
  assert.throws(() => C.renderCard(ctx, spec, { enabled: true, photo: { width: 0, height: 10 } }), /photo/);
  const inherited = Object.create({ ...FIX.listings[1] });
  assert.throws(() => C.buildCardSpec(inherited, "en", "ig_square", ON), /missing/);
});

test("module source has no network, storage or dynamic-code APIs and no shipped page loads it", () => {
  const src = fs.readFileSync(MOD_PATH, "utf8");
  for (const bad of ["fetch(", "XMLHttpRequest", "WebSocket", "sendBeacon", "EventSource", "localStorage",
    "indexedDB", "eval(", "new Function", "import(", "http://", "https://"]) assert.ok(!src.includes(bad), bad);
  for (const page of [["web", "index.html"], ["web", "v52", "index.html"], ["web", "v51", "index.html"],
    ["web", "v5", "index.html"], ["web", "v52", "precache_v52.json"], ["web", "v52", "app_v52.js"]]) {
    assert.ok(!fs.readFileSync(path.join(COMP, ...page), "utf8").includes("v53"), page.join("/"));
  }
});
