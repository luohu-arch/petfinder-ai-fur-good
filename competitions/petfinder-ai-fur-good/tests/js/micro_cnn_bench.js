"use strict";
/**
 * Node parity + latency check for web/micro_cnn.js.
 * Usage: node micro_cnn_bench.js <web_dir> <payload.json>
 *   payload: { artifact, pixels: [[...64*64*3 bytes], ...], squash: [{buf, w, h, stride}], iters }
 * Prints { logits, embeddings0, squash, ms: { mean, p95, max, iters } }.
 */
const fs = require("fs");
const path = require("path");
const cnn = require(path.resolve(process.argv[2], "micro_cnn.js"));
const payload = JSON.parse(fs.readFileSync(process.argv[3], "utf8"));
const model = cnn.decode(payload.artifact);
const logits = [];
let emb0 = null;
for (const px of payload.pixels) {
  const out = cnn.forward(model, Uint8Array.from(px));
  logits.push(out.logit);
  if (emb0 === null) emb0 = Array.from(out.embedding);
}
const squash = (payload.squash || []).map((s) => Array.from(cnn.squashAreaRgb(Uint8Array.from(s.buf), s.w, s.h, s.stride, 64)));
const iters = payload.iters || 200;
const px0 = Uint8Array.from(payload.pixels[0]);
for (let i = 0; i < 20; i += 1) cnn.forward(model, px0); // warm-up (JIT)
const times = [];
for (let i = 0; i < iters; i += 1) {
  const t0 = process.hrtime.bigint();
  cnn.forward(model, payload.pixels.length > 1 ? Uint8Array.from(payload.pixels[i % payload.pixels.length]) : px0);
  times.push(Number(process.hrtime.bigint() - t0) / 1e6);
}
times.sort((a, b) => a - b);
const mean = times.reduce((a, b) => a + b, 0) / times.length;
console.log(JSON.stringify({
  logits, embeddings0: emb0, squash,
  ms: { mean, p95: times[Math.floor(0.95 * (times.length - 1))], max: times[times.length - 1], iters },
}));
