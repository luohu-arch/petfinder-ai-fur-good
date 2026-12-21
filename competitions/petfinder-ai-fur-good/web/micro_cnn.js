/*
 * PetFinder.my - AI Fur Good: v4 Micro-CNN student (zero-dependency, pure JS).
 *
 * Mirrors src/micro_cnn.py exactly:
 *   - squashAreaRgb: exact 64x64 integer box average (round half up) of an RGB/RGBA buffer
 *   - decode: int8 per-channel weights (base64) -> Float64 weights (w = q * scale)
 *   - forward: stem 3x3/2 conv -> 3 x (depthwise 3x3/2 + pointwise 1x1), ReLU, global
 *     average pool -> 128-d embedding -> 1 logit (clamped to +-logit_clamp)
 *
 * Runs entirely in the page on a local pixel buffer; makes no network requests.
 * Code: MIT License.
 */
"use strict";

(function (root) {
  const SCHEMA = "micro_cnn_int8_v1";
  const INPUT_SIZE = 64;
  const LAYER_ORDER = ["stem", "dw1", "pw1", "dw2", "pw2", "dw3", "pw3", "logit"];
  const KINDS = { stem: "conv", dw1: "dw", pw1: "pw", dw2: "dw", pw2: "pw", dw3: "dw", pw3: "pw", logit: "dense" };
  // Canonical layer geometry (mirrors micro_cnn.LAYERS / param_shapes): [cin, cout, weight shape].
  const CANON = {
    stem: [3, 16, [3, 3, 3, 16]],
    dw1: [16, 16, [9, 16]],
    pw1: [16, 32, [16, 32]],
    dw2: [32, 32, [9, 32]],
    pw2: [32, 64, [32, 64]],
    dw3: [64, 64, [9, 64]],
    pw3: [64, 128, [64, 128]],
    logit: [128, 1, [128, 1]],
  };

  function b64ToInt8(b64) {
    let bin;
    if (typeof atob === "function") {
      bin = atob(b64);
    } else if (typeof Buffer !== "undefined") {
      const buf = Buffer.from(b64, "base64");
      const out = new Int8Array(buf.length);
      for (let i = 0; i < buf.length; i += 1) out[i] = (buf[i] << 24) >> 24;
      return out;
    } else {
      throw new Error("no base64 decoder available");
    }
    const out = new Int8Array(bin.length);
    for (let i = 0; i < bin.length; i += 1) out[i] = (bin.charCodeAt(i) << 24) >> 24;
    return out;
  }

  function prod(shape) {
    return shape.reduce((a, b) => a * b, 1);
  }

  /** Validates and dequantizes an exported student (returns a reusable model object). */
  function decode(art) {
    if (!art || art.schema !== SCHEMA || !Array.isArray(art.layers)) throw new Error("unknown micro-cnn schema");
    if (art.layers.length !== LAYER_ORDER.length) throw new Error("micro-cnn artifact must have " + LAYER_ORDER.length + " layers");
    const layers = {};
    art.layers.forEach((layer, idx) => {
      if (!layer || layer.name !== LAYER_ORDER[idx] || KINDS[layer.name] !== layer.kind) {
        throw new Error("unexpected layer " + String(layer && layer.name));
      }
      const [cinWant, coutWant, shapeWant] = CANON[layer.name];
      if (!Array.isArray(layer.shape) || layer.shape.length !== shapeWant.length
          || !layer.shape.every((v, i) => Number(v) === shapeWant[i])
          || Number(layer.cin) !== cinWant || Number(layer.cout) !== coutWant) {
        throw new Error("non-canonical shape for " + layer.name);
      }
      if (!Array.isArray(layer.scale) || !Array.isArray(layer.bias)) throw new Error("bad scale/bias for " + layer.name);
      const shape = shapeWant.slice();
      const q = b64ToInt8(String(layer.q));
      const n = prod(shape);
      const cout = shape[shape.length - 1];
      if (q.length !== n) throw new Error("bad payload length for " + layer.name);
      if (layer.scale.length !== cout || layer.bias.length !== cout) throw new Error("bad scale/bias for " + layer.name);
      const w = new Float64Array(n);
      for (let i = 0; i < n; i += 1) w[i] = q[i] * Number(layer.scale[i % cout]);
      const b = Float64Array.from(layer.bias.map(Number));
      if (!w.every(Number.isFinite) || !b.every(Number.isFinite)) throw new Error("non-finite weights in " + layer.name);
      layers[layer.name] = { w, b, shape, cin: cinWant, cout };
    });
    // Channel continuity: every layer consumes exactly what the previous one produced.
    for (let i = 1; i < LAYER_ORDER.length; i += 1) {
      if (layers[LAYER_ORDER[i]].cin !== layers[LAYER_ORDER[i - 1]].cout) {
        throw new Error("channel mismatch at " + LAYER_ORDER[i]);
      }
    }
    const input = art.input || {};
    const model = {
      layers,
      mean: Number(input.mean === undefined ? 0.5 : input.mean),
      scale: Number(input.scale === undefined ? 4.0 : input.scale),
      clamp: Number(art.logit_clamp || 20),
      embedDim: Number(art.embed_dim || 128),
    };
    for (const k of ["mean", "scale", "clamp"]) if (!Number.isFinite(model[k])) throw new Error("non-finite " + k);
    if (model.embedDim !== CANON.logit[0]) throw new Error("unexpected embed_dim");
    return model;
  }

  function outSize(h) {
    return Math.floor((h + 2 - 3) / 2) + 1;
  }

  // x: Float64Array (h, w, cin) -> (ho, wo, cout); dense 3x3 stride 2 pad 1, weights [kh][kw][cin][cout].
  function conv3x3s2(x, h, w, cin, L) {
    const ho = outSize(h);
    const wo = outSize(w);
    const cout = L.cout;
    const out = new Float64Array(ho * wo * cout);
    for (let oy = 0; oy < ho; oy += 1) {
      for (let ox = 0; ox < wo; ox += 1) {
        const o = (oy * wo + ox) * cout;
        for (let co = 0; co < cout; co += 1) out[o + co] = 0.0;
        for (let kh = 0; kh < 3; kh += 1) {
          const iy = oy * 2 + kh - 1;
          if (iy < 0 || iy >= h) continue;
          for (let kw = 0; kw < 3; kw += 1) {
            const ix = ox * 2 + kw - 1;
            if (ix < 0 || ix >= w) continue;
            const xi = (iy * w + ix) * cin;
            const wi = (kh * 3 + kw) * cin * cout;
            for (let ci = 0; ci < cin; ci += 1) {
              const v = x[xi + ci];
              if (v === 0) continue;
              const wr = wi + ci * cout;
              for (let co = 0; co < cout; co += 1) out[o + co] += v * L.w[wr + co];
            }
          }
        }
        for (let co = 0; co < cout; co += 1) {
          const z = out[o + co] + L.b[co];
          out[o + co] = z > 0 ? z : 0;
        }
      }
    }
    return { x: out, h: ho, w: wo, c: cout };
  }

  // Depthwise 3x3 stride 2 pad 1, weights [k=kh*3+kw][c].
  function dw3x3s2(x, h, w, c, L) {
    const ho = outSize(h);
    const wo = outSize(w);
    const out = new Float64Array(ho * wo * c);
    for (let oy = 0; oy < ho; oy += 1) {
      for (let ox = 0; ox < wo; ox += 1) {
        const o = (oy * wo + ox) * c;
        for (let kh = 0; kh < 3; kh += 1) {
          const iy = oy * 2 + kh - 1;
          if (iy < 0 || iy >= h) continue;
          for (let kw = 0; kw < 3; kw += 1) {
            const ix = ox * 2 + kw - 1;
            if (ix < 0 || ix >= w) continue;
            const xi = (iy * w + ix) * c;
            const wi = (kh * 3 + kw) * c;
            for (let ch = 0; ch < c; ch += 1) out[o + ch] += x[xi + ch] * L.w[wi + ch];
          }
        }
        for (let ch = 0; ch < c; ch += 1) {
          const z = out[o + ch] + L.b[ch];
          out[o + ch] = z > 0 ? z : 0;
        }
      }
    }
    return { x: out, h: ho, w: wo, c };
  }

  // Pointwise 1x1, weights [cin][cout].
  function pw(x, h, w, cin, L) {
    const cout = L.cout;
    const n = h * w;
    const out = new Float64Array(n * cout);
    for (let p = 0; p < n; p += 1) {
      const xi = p * cin;
      const o = p * cout;
      for (let ci = 0; ci < cin; ci += 1) {
        const v = x[xi + ci];
        if (v === 0) continue;
        const wr = ci * cout;
        for (let co = 0; co < cout; co += 1) out[o + co] += v * L.w[wr + co];
      }
      for (let co = 0; co < cout; co += 1) {
        const z = out[o + co] + L.b[co];
        out[o + co] = z > 0 ? z : 0;
      }
    }
    return { x: out, h, w, c: cout };
  }

  /** pixels: 64*64*3 RGB bytes (row-major). Returns { embedding: Float64Array(128), logit }. */
  function forward(model, pixels) {
    const size = INPUT_SIZE;
    if (!pixels || pixels.length < size * size * 3) throw new Error("micro-cnn expects a 64x64x3 pixel buffer");
    const x0 = new Float64Array(size * size * 3);
    for (let i = 0; i < size * size * 3; i += 1) {
      const v = Number(pixels[i]);
      // Fail closed: NaN would otherwise vanish through ReLU and yield a finite garbage logit.
      if (!Number.isFinite(v)) throw new Error("micro-cnn pixel values must be finite");
      x0[i] = (v / 255.0 - model.mean) * model.scale;
    }
    const L = model.layers;
    let t = conv3x3s2(x0, size, size, 3, L.stem);
    for (const k of [1, 2, 3]) {
      t = dw3x3s2(t.x, t.h, t.w, t.c, L["dw" + k]);
      t = pw(t.x, t.h, t.w, t.c, L["pw" + k]);
    }
    const n = t.h * t.w;
    const emb = new Float64Array(t.c);
    for (let p = 0; p < n; p += 1) for (let ch = 0; ch < t.c; ch += 1) emb[ch] += t.x[p * t.c + ch];
    for (let ch = 0; ch < t.c; ch += 1) emb[ch] /= n;
    let z = L.logit.b[0];
    for (let ch = 0; ch < t.c; ch += 1) z += emb[ch] * L.logit.w[ch];
    if (!Number.isFinite(z)) throw new Error("micro-cnn produced a non-finite logit");
    z = Math.max(-model.clamp, Math.min(model.clamp, z));
    return { embedding: emb, logit: z };
  }

  /** Mirrors micro_cnn.squash_area_rgb_py: exact out x out box average, round half up. */
  function squashAreaRgb(buf, width, height, stride, outSizeArg) {
    const st = stride || 3;
    const out = outSizeArg || INPUT_SIZE;
    const w = Math.trunc(width);
    const h = Math.trunc(height);
    if (!Number.isFinite(w) || !Number.isFinite(h) || !(w > 0 && h > 0)) throw new Error("image width and height must be finite and positive");
    if (!Number.isInteger(st) || st < 3 || !Number.isInteger(out) || out <= 0) throw new Error("bad squash stride or output size");
    if (!buf || buf.length < w * h * st) throw new Error("pixel buffer smaller than width*height*channels");
    const res = new Uint8Array(out * out * 3);
    let o = 0;
    for (let oy = 0; oy < out; oy += 1) {
      const y0 = Math.floor((oy * h) / out);
      const y1 = Math.max(y0 + 1, Math.floor(((oy + 1) * h) / out));
      for (let ox = 0; ox < out; ox += 1) {
        const x0 = Math.floor((ox * w) / out);
        const x1 = Math.max(x0 + 1, Math.floor(((ox + 1) * w) / out));
        let r = 0;
        let g = 0;
        let b = 0;
        for (let yy = y0; yy < y1; yy += 1) {
          for (let xx = x0; xx < x1; xx += 1) {
            const j = (yy * w + xx) * st;
            r += buf[j];
            g += buf[j + 1];
            b += buf[j + 2];
          }
        }
        const cnt = (y1 - y0) * (x1 - x0);
        res[o] = Math.floor((2 * r + cnt) / (2 * cnt));
        res[o + 1] = Math.floor((2 * g + cnt) / (2 * cnt));
        res[o + 2] = Math.floor((2 * b + cnt) / (2 * cnt));
        o += 3;
      }
    }
    return res;
  }

  /** Browser-only: full-resolution canvas readback (local, never uploaded) -> 64x64 RGB. */
  function imageElementToPixels64(img) {
    const ow = img.naturalWidth || img.width;
    const oh = img.naturalHeight || img.height;
    const canvas = document.createElement("canvas");
    canvas.width = ow;
    canvas.height = oh;
    const ctx = canvas.getContext("2d", { willReadFrequently: true });
    ctx.drawImage(img, 0, 0, ow, oh);
    const rgba = ctx.getImageData(0, 0, ow, oh).data;
    return squashAreaRgb(rgba, ow, oh, 4, INPUT_SIZE);
  }

  const api = { SCHEMA, INPUT_SIZE, decode, forward, squashAreaRgb, imageElementToPixels64, b64ToInt8 };
  if (typeof module !== "undefined" && module.exports) {
    module.exports = api;
  } else {
    root.FurGoodMicroCNN = api;
  }
})(typeof window !== "undefined" ? window : this);
