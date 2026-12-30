/* AI Fur Good v5.6 photo enhancer (Item 786). Vanilla ES2020, zero upload, zero network, zero storage.
 * Every pixel stays in this tab: a local photo is decoded by createImageBitmap, edited on a canvas
 * and saved as a PNG blob made by the canvas. The readiness score is a deterministic pure-pixel
 * heuristic (integer rounding, no clock, no randomness); the synthetic sample uses a seeded integer
 * generator.
 * DOM output uses createElement and textContent only. */
"use strict";
(function () {
  const MAX_EDGE = 1280;
  const SCORE_EDGE = 256;
  const MAX_FILE_BYTES = 25 * 1024 * 1024;
  const TYPES = ["image/png", "image/jpeg", "image/webp"];
  const CROPS = { "original": null, "1:1": [1, 1], "4:3": [4, 3], "16:9": [16, 9] };
  const WEIGHTS = { exposure: 30, contrast: 25, sharpness: 25, framing: 20 };
  const ROWS = [["exposure", "Exposure"], ["contrast", "Contrast"], ["sharpness", "Sharpness"],
    ["framing", "Framing"], ["composite", "Composite"]];
  const DEFAULTS = { bright: 0, contrast: 0, red: 100, green: 100, blue: 100, crop: "original" };

  const el = function (id) { return document.getElementById(id); };
  const ui = {
    file: el("f-file"), seed: el("f-seed"), sample: el("b-sample"), note: el("src-note"),
    bright: el("r-bright"), contrast: el("r-contrast"), red: el("r-red"), green: el("r-green"),
    blue: el("r-blue"), auto: el("b-auto"), crop: el("f-crop"), reset: el("b-reset"), save: el("b-save"),
    before: el("c-before"), after: el("c-after"), table: el("t-scores"),
    out: { bright: el("o-bright"), contrast: el("o-contrast"), red: el("o-red"), green: el("o-green"),
      blue: el("o-blue") }
  };
  const state = { src: null, pending: false, href: "" };

  function clamp(v, lo, hi) { return v < lo ? lo : (v > hi ? hi : v); }
  function clampInt(text, lo, hi, dflt) {
    const n = Number(text);
    return Number.isFinite(n) ? clamp(Math.round(n), lo, hi) : dflt;
  }

  /* ---------------------------------------------------------------- seeded synthetic sample */
  function lcg(seed) {
    let s = (seed >>> 0) || 1;
    return function () {
      s = (Math.imul(s, 1664525) + 1013904223) >>> 0;
      return s / 4294967296;
    };
  }

  function rgb(r, g, b) {
    return "rgb(" + clamp(Math.round(r), 0, 255) + "," + clamp(Math.round(g), 0, 255) + "," +
      clamp(Math.round(b), 0, 255) + ")";
  }

  function makeSample(seed) {
    const w = 640, h = 360;
    const c = document.createElement("canvas");
    c.width = w; c.height = h;
    const g = c.getContext("2d");
    const rnd = lcg(seed * 2654435761);
    /* dim, blue-cast, low-contrast backdrop */
    for (let y = 0; y < h; y += 8) {
      const t = y / h;
      g.fillStyle = rgb(52 + 18 * t, 58 + 16 * t, 96 + 12 * t);
      g.fillRect(0, y, w, 8);
    }
    /* cluttered side stripes that a centred crop removes */
    for (let i = 0; i < 18; i += 1) {
      const x = (i % 2 === 0) ? Math.floor(rnd() * 90) : w - 90 + Math.floor(rnd() * 80);
      g.fillStyle = rgb(30 + rnd() * 60, 34 + rnd() * 60, 70 + rnd() * 60);
      g.fillRect(x, Math.floor(rnd() * h), 6 + Math.floor(rnd() * 12), 30 + Math.floor(rnd() * 80));
    }
    /* a soft, centred synthetic pet silhouette */
    const cx = w / 2 + Math.floor(rnd() * 21) - 10, cy = h / 2 + 30;
    const fur = [92 + rnd() * 20, 80 + rnd() * 16, 98 + rnd() * 10];
    g.fillStyle = rgb(fur[0], fur[1], fur[2]);
    g.beginPath(); g.ellipse(cx, cy, 92, 58, 0, 0, Math.PI * 2); g.fill();
    g.beginPath(); g.ellipse(cx + 70, cy - 70, 50, 44, 0, 0, Math.PI * 2); g.fill();
    g.beginPath(); g.moveTo(cx + 34, cy - 100); g.lineTo(cx + 50, cy - 140); g.lineTo(cx + 64, cy - 104);
    g.fill();
    g.beginPath(); g.moveTo(cx + 78, cy - 106); g.lineTo(cx + 96, cy - 144); g.lineTo(cx + 106, cy - 100);
    g.fill();
    g.fillStyle = rgb(26, 26, 40);
    g.beginPath(); g.arc(cx + 56, cy - 76, 6, 0, Math.PI * 2); g.fill();
    g.beginPath(); g.arc(cx + 86, cy - 76, 6, 0, Math.PI * 2); g.fill();
    g.fillStyle = rgb(fur[0] - 20, fur[1] - 20, fur[2] - 14);
    for (let i = 0; i < 40; i += 1) {
      g.fillRect(cx - 80 + Math.floor(rnd() * 160), cy - 30 + Math.floor(rnd() * 60), 3, 3);
    }
    return c;
  }

  /* ---------------------------------------------------------------- pixel pipeline */
  function sourceFrom(drawable, w, h) {
    const k = Math.min(1, MAX_EDGE / Math.max(w, h));
    const sw = Math.max(1, Math.round(w * k)), sh = Math.max(1, Math.round(h * k));
    const c = document.createElement("canvas");
    c.width = sw; c.height = sh;
    c.getContext("2d").drawImage(drawable, 0, 0, sw, sh);
    return c;
  }

  function cropRect(w, h, key) {
    const r = CROPS[key];
    if (!r) { return [0, 0, w, h]; }
    let cw = w, ch = Math.round(w * r[1] / r[0]);
    if (ch > h) { ch = h; cw = Math.round(h * r[0] / r[1]); }
    cw = Math.max(1, cw); ch = Math.max(1, ch);
    return [Math.floor((w - cw) / 2), Math.floor((h - ch) / 2), cw, ch];
  }

  function settings() {
    return {
      bright: clampInt(ui.bright.value, -100, 100, 0), contrast: clampInt(ui.contrast.value, -100, 100, 0),
      red: clampInt(ui.red.value, 50, 200, 100), green: clampInt(ui.green.value, 50, 200, 100),
      blue: clampInt(ui.blue.value, 50, 200, 100),
      crop: Object.keys(CROPS).includes(ui.crop.value) ? ui.crop.value : "original"
    };
  }

  function buildLut(gainPct, bright, contrast) {
    const lut = new Uint8ClampedArray(256);
    const c = contrast * 2.55;
    const f = (259 * (c + 255)) / (255 * (259 - c));
    const b = bright * 1.28;
    for (let v = 0; v < 256; v += 1) {
      const x = v * gainPct / 100 + b;
      lut[v] = clamp(Math.round(f * (x - 128) + 128), 0, 255);
    }
    return lut;
  }

  function enhance(srcCanvas, s) {
    const rect = cropRect(srcCanvas.width, srcCanvas.height, s.crop);
    const img = srcCanvas.getContext("2d").getImageData(rect[0], rect[1], rect[2], rect[3]);
    const lr = buildLut(s.red, s.bright, s.contrast);
    const lg = buildLut(s.green, s.bright, s.contrast);
    const lb = buildLut(s.blue, s.bright, s.contrast);
    const d = img.data;
    for (let i = 0; i < d.length; i += 4) {
      d[i] = lr[d[i]]; d[i + 1] = lg[d[i + 1]]; d[i + 2] = lb[d[i + 2]];
    }
    return img;
  }

  function grayWorld(srcCanvas) {
    const d = srcCanvas.getContext("2d").getImageData(0, 0, srcCanvas.width, srcCanvas.height).data;
    let r = 0, g = 0, b = 0;
    for (let i = 0; i < d.length; i += 4) { r += d[i]; g += d[i + 1]; b += d[i + 2]; }
    const n = Math.max(1, d.length / 4);
    r /= n; g /= n; b /= n;
    const gray = (r + g + b) / 3;
    const gain = function (m) { return m > 0 ? clamp(Math.round(100 * gray / m), 50, 200) : 100; };
    return [gain(r), gain(g), gain(b)];
  }

  /* ---------------------------------------------------------------- readiness score */
  function lumaGrid(img) {
    const w = img.width, h = img.height, d = img.data;
    const step = Math.max(1, Math.ceil(Math.max(w, h) / SCORE_EDGE));
    const gw = Math.max(1, Math.floor(w / step)), gh = Math.max(1, Math.floor(h / step));
    const out = new Float64Array(gw * gh);
    for (let gy = 0; gy < gh; gy += 1) {
      for (let gx = 0; gx < gw; gx += 1) {
        let sum = 0, cnt = 0;
        for (let y = gy * step; y < Math.min(h, (gy + 1) * step); y += 1) {
          for (let x = gx * step; x < Math.min(w, (gx + 1) * step); x += 1) {
            const i = (y * w + x) * 4;
            sum += 299 * d[i] + 587 * d[i + 1] + 114 * d[i + 2];
            cnt += 1;
          }
        }
        out[gy * gw + gx] = cnt ? sum / (1000 * cnt) : 0;
      }
    }
    return { w: gw, h: gh, v: out };
  }

  function score(img) {
    const g = lumaGrid(img), w = g.w, h = g.h, v = g.v, n = v.length;
    let sum = 0, clip = 0;
    for (let i = 0; i < n; i += 1) { sum += v[i]; if (v[i] <= 8 || v[i] >= 247) { clip += 1; } }
    const mean = sum / n;
    let sq = 0;
    for (let i = 0; i < n; i += 1) { sq += (v[i] - mean) * (v[i] - mean); }
    const sd = Math.sqrt(sq / n);
    let lap = 0, lap2 = 0, ln = 0, edge = 0, centre = 0;
    const x0 = Math.floor(w / 5), x1 = Math.ceil(w * 4 / 5), y0 = Math.floor(h / 5), y1 = Math.ceil(h * 4 / 5);
    for (let y = 1; y < h - 1; y += 1) {
      for (let x = 1; x < w - 1; x += 1) {
        const i = y * w + x;
        const l = v[i - 1] + v[i + 1] + v[i - w] + v[i + w] - 4 * v[i];
        lap += l; lap2 += l * l; ln += 1;
        const e = Math.abs(v[i + 1] - v[i - 1]) + Math.abs(v[i + w] - v[i - w]);
        edge += e;
        if (x >= x0 && x < x1 && y >= y0 && y < y1) { centre += e; }
      }
    }
    const lapVar = ln ? Math.max(0, lap2 / ln - (lap / ln) * (lap / ln)) : 0;
    const out = {
      exposure: clamp(Math.round(100 - Math.abs(mean - 128) * 100 / 128 - 150 * clip / n), 0, 100),
      contrast: clamp(Math.round(sd * 100 / 60), 0, 100),
      sharpness: clamp(Math.round(100 * lapVar / (lapVar + 150)), 0, 100),
      framing: edge > 0 ? clamp(Math.round(100 * (centre / edge) / 0.6), 0, 100) : 0
    };
    out.composite = Math.round((WEIGHTS.exposure * out.exposure + WEIGHTS.contrast * out.contrast +
      WEIGHTS.sharpness * out.sharpness + WEIGHTS.framing * out.framing) / 100);
    return out;
  }

  /* ---------------------------------------------------------------- view */
  function paint(canvas, img) {
    canvas.width = img.width; canvas.height = img.height;
    canvas.getContext("2d").putImageData(img, 0, 0);
  }

  function cell(tag, text, cls) {
    const c = document.createElement(tag);
    c.textContent = text;
    if (cls) { c.className = cls; }
    return c;
  }

  function renderScores(a, b) {
    const rows = [];
    for (const pair of ROWS) {
      const tr = document.createElement("tr");
      const d = b[pair[0]] - a[pair[0]];
      tr.appendChild(cell("th", pair[1], ""));
      tr.appendChild(cell("td", String(a[pair[0]]), ""));
      tr.appendChild(cell("td", String(b[pair[0]]), ""));
      tr.appendChild(cell("td", (d > 0 ? "+" : "") + String(d), d > 0 ? "up" : (d < 0 ? "down" : "")));
      rows.push(tr);
    }
    ui.table.replaceChildren.apply(ui.table, rows);
  }

  function syncOutputs(s) {
    ui.out.bright.textContent = String(s.bright);
    ui.out.contrast.textContent = String(s.contrast);
    ui.out.red.textContent = String(s.red);
    ui.out.green.textContent = String(s.green);
    ui.out.blue.textContent = String(s.blue);
  }

  function render() {
    state.pending = false;
    const s = settings();
    syncOutputs(s);
    if (!state.src) { return; }
    const full = state.src.getContext("2d").getImageData(0, 0, state.src.width, state.src.height);
    const after = enhance(state.src, s);
    paint(ui.before, full);
    paint(ui.after, after);
    renderScores(score(full), score(after));
  }

  function schedule() {
    if (!state.pending) { state.pending = true; requestAnimationFrame(render); }
  }

  function setValues(v) {
    ui.bright.value = String(v.bright); ui.contrast.value = String(v.contrast);
    ui.red.value = String(v.red); ui.green.value = String(v.green); ui.blue.value = String(v.blue);
    ui.crop.value = v.crop;
  }

  function useSource(canvas, label) {
    state.src = canvas;
    ui.save.disabled = false;
    ui.note.textContent = label + " (" + canvas.width + " x " + canvas.height + " px, kept on this device).";
    schedule();
  }

  /* ---------------------------------------------------------------- events */
  ui.sample.addEventListener("click", function () {
    const seed = clampInt(ui.seed.value, 1, 999, 7);
    ui.seed.value = String(seed);
    useSource(sourceFrom(makeSample(seed), 640, 360), "Synthetic sample, seed " + seed);
  });

  ui.file.addEventListener("change", function () {
    const f = ui.file.files && ui.file.files[0];
    if (!f) { return; }
    if (f.size > MAX_FILE_BYTES || !TYPES.includes(f.type)) {
      ui.note.textContent = "Refused: pick a PNG, JPEG or WebP photo up to 25 MB.";
      return;
    }
    createImageBitmap(f).then(function (bmp) {
      const c = sourceFrom(bmp, bmp.width, bmp.height);
      bmp.close();
      useSource(c, "Local photo");
    }, function () {
      ui.note.textContent = "Refused: this file could not be decoded as an image.";
    });
  });

  for (const r of [ui.bright, ui.contrast, ui.red, ui.green, ui.blue]) { r.addEventListener("input", schedule); }
  ui.crop.addEventListener("change", schedule);

  ui.auto.addEventListener("click", function () {
    if (!state.src) { return; }
    const g = grayWorld(state.src);
    ui.red.value = String(g[0]); ui.green.value = String(g[1]); ui.blue.value = String(g[2]);
    schedule();
  });

  ui.reset.addEventListener("click", function () { setValues(DEFAULTS); schedule(); });

  ui.save.addEventListener("click", function () {
    if (!state.src) { return; }
    const s = settings();
    const img = enhance(state.src, s);
    const c = document.createElement("canvas");
    paint(c, img);
    c.toBlob(function (blob) {
      if (!blob) { ui.note.textContent = "PNG export failed in this browser."; return; }
      if (state.href) { URL.revokeObjectURL(state.href); }
      const href = URL.createObjectURL(blob);
      state.href = href;
      const a = document.createElement("a");
      a.href = href;
      a.download = "v56-enhanced-" + img.width + "x" + img.height + ".png";
      document.body.appendChild(a);
      a.click();
      a.remove();
    }, "image/png");
  });

  setValues(DEFAULTS);
  syncOutputs(DEFAULTS);
}());
