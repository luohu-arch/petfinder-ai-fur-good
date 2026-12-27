/* AI Fur Good v5.4 offline poster and photo studio (pure on-device; no network, no storage, no dynamic code). */
"use strict";
(function () {
  var I18N = /*I18N-BEGIN*/{
  "en": {
    "add_photo": "Add a photo",
    "badge_adopt": "Ready for adoption",
    "badge_fund": "Shelter fundraising [simulated]",
    "badge_label": "Badge",
    "badge_urgent": "Urgent: waiting over a month",
    "banner": "[simulated] Everything runs on this device. Photos are never uploaded and no money moves through this page.",
    "bright_label": "Brightness",
    "canvas_label": "Poster preview",
    "contrast_label": "Contrast",
    "dl_photo": "Download edited photo (PNG)",
    "dl_poster": "Download poster (PNG)",
    "footer": "Contact {shelter} directly. Made offline with AI Fur Good.",
    "goal_label": "Goal [simulated]",
    "head_adopt": "Adopt {name}",
    "head_fund": "Help {shelter} care for {name}",
    "head_urgent": "{name} has waited over a month",
    "lang_label": "Language",
    "no_photo": "No photo yet: a placeholder is used.",
    "out_h": "3. Preview and download",
    "panx_label": "Move left or right",
    "pany_label": "Move up or down",
    "pet_name_label": "Pet name",
    "photo_bad": "This file is not a supported image (PNG, JPEG or WebP up to 20 MB).",
    "photo_h": "1. Photo (stays on this device)",
    "photo_label": "Choose a pet photo",
    "photo_ready": "Photo loaded on this device.",
    "poster_h": "2. Poster",
    "preset_ig_portrait": "Instagram portrait 1080 x 1350",
    "preset_ig_story": "Instagram story 1080 x 1920",
    "preset_label": "Size",
    "preset_wa_portrait": "WhatsApp portrait 1080 x 1350",
    "preset_wa_square": "WhatsApp square 1080 x 1080",
    "privacy": "Nothing leaves this device: no upload, no server, no tracking. Downloads are created in the browser.",
    "raised_label": "Raised so far [simulated]",
    "reset": "Reset photo edits",
    "rotate_label": "Rotate",
    "shelter_label": "Shelter name",
    "sub_adopt": "Meet {name} at {shelter}.",
    "sub_fund": "Raised {raised} of {goal} [simulated]",
    "sub_urgent": "Please share: long-stay pets need extra reach.",
    "title": "AI Fur Good v5.4 offline poster and photo studio",
    "zoom_label": "Zoom"
  },
  "ms": {
    "add_photo": "Tambah foto",
    "badge_adopt": "Sedia untuk diambil",
    "badge_fund": "Kutipan dana pusat perlindungan [simulasi]",
    "badge_label": "Lencana",
    "badge_urgent": "Segera: menunggu lebih sebulan",
    "banner": "[simulasi] Semua berjalan pada peranti ini. Foto tidak pernah dimuat naik dan tiada wang bergerak melalui halaman ini.",
    "bright_label": "Kecerahan",
    "canvas_label": "Pratonton poster",
    "contrast_label": "Kontras",
    "dl_photo": "Muat turun foto yang disunting (PNG)",
    "dl_poster": "Muat turun poster (PNG)",
    "footer": "Hubungi {shelter} secara terus. Dibuat luar talian dengan AI Fur Good.",
    "goal_label": "Sasaran [simulasi]",
    "head_adopt": "Ambil {name} sebagai ahli keluarga",
    "head_fund": "Bantu {shelter} menjaga {name}",
    "head_urgent": "{name} sudah menunggu lebih sebulan",
    "lang_label": "Bahasa",
    "no_photo": "Belum ada foto: pemegang tempat digunakan.",
    "out_h": "3. Pratonton dan muat turun",
    "panx_label": "Gerak kiri atau kanan",
    "pany_label": "Gerak atas atau bawah",
    "pet_name_label": "Nama haiwan",
    "photo_bad": "Fail ini bukan imej yang disokong (PNG, JPEG atau WebP hingga 20 MB).",
    "photo_h": "1. Foto (kekal pada peranti ini)",
    "photo_label": "Pilih foto haiwan",
    "photo_ready": "Foto dimuatkan pada peranti ini.",
    "poster_h": "2. Poster",
    "preset_ig_portrait": "Instagram potret 1080 x 1350",
    "preset_ig_story": "Instagram story 1080 x 1920",
    "preset_label": "Saiz",
    "preset_wa_portrait": "WhatsApp potret 1080 x 1350",
    "preset_wa_square": "WhatsApp segi empat 1080 x 1080",
    "privacy": "Tiada apa-apa meninggalkan peranti ini: tiada muat naik, tiada pelayan, tiada penjejakan. Muat turun dicipta dalam pelayar.",
    "raised_label": "Terkumpul setakat ini [simulasi]",
    "reset": "Set semula suntingan foto",
    "rotate_label": "Putar",
    "shelter_label": "Nama pusat perlindungan",
    "sub_adopt": "Temui {name} di {shelter}.",
    "sub_fund": "Terkumpul {raised} daripada {goal} [simulasi]",
    "sub_urgent": "Sila kongsi: haiwan yang lama menunggu perlukan lebih perhatian.",
    "title": "AI Fur Good v5.4 studio poster dan foto luar talian",
    "zoom_label": "Zum"
  },
  "zh": {
    "add_photo": "\u6dfb\u52a0\u7167\u7247",
    "badge_adopt": "\u7b49\u5f85\u9886\u517b",
    "badge_fund": "\u6536\u5bb9\u6240\u52df\u6350 [\u6a21\u62df]",
    "badge_label": "\u5fbd\u7ae0",
    "badge_urgent": "\u7d27\u6025\uff1a\u5df2\u7b49\u5f85\u8d85\u8fc7\u4e00\u4e2a\u6708",
    "banner": "[\u6a21\u62df] \u4e00\u5207\u90fd\u5728\u672c\u8bbe\u5907\u4e0a\u8fd0\u884c\u3002\u7167\u7247\u7edd\u4e0d\u4e0a\u4f20\uff0c\u672c\u9875\u9762\u4e0d\u7ecf\u624b\u4efb\u4f55\u8d44\u91d1\u3002",
    "bright_label": "\u4eae\u5ea6",
    "canvas_label": "\u6d77\u62a5\u9884\u89c8",
    "contrast_label": "\u5bf9\u6bd4\u5ea6",
    "dl_photo": "\u4e0b\u8f7d\u7f16\u8f91\u540e\u7684\u7167\u7247\uff08PNG\uff09",
    "dl_poster": "\u4e0b\u8f7d\u6d77\u62a5\uff08PNG\uff09",
    "footer": "\u8bf7\u76f4\u63a5\u8054\u7cfb {shelter}\u3002\u7531 AI Fur Good \u79bb\u7ebf\u5236\u4f5c\u3002",
    "goal_label": "\u76ee\u6807\u91d1\u989d [\u6a21\u62df]",
    "head_adopt": "\u9886\u517b {name}",
    "head_fund": "\u5e2e\u52a9 {shelter} \u7167\u987e {name}",
    "head_urgent": "{name} \u5df2\u7b49\u5f85\u8d85\u8fc7\u4e00\u4e2a\u6708",
    "lang_label": "\u8bed\u8a00",
    "no_photo": "\u5c1a\u65e0\u7167\u7247\uff1a\u4f7f\u7528\u5360\u4f4d\u56fe\u3002",
    "out_h": "3. \u9884\u89c8\u4e0e\u4e0b\u8f7d",
    "panx_label": "\u5de6\u53f3\u79fb\u52a8",
    "pany_label": "\u4e0a\u4e0b\u79fb\u52a8",
    "pet_name_label": "\u5ba0\u7269\u540d\u5b57",
    "photo_bad": "\u8be5\u6587\u4ef6\u4e0d\u662f\u652f\u6301\u7684\u56fe\u7247\uff08PNG\u3001JPEG \u6216 WebP\uff0c\u6700\u5927 20 MB\uff09\u3002",
    "photo_h": "1. \u7167\u7247\uff08\u4ec5\u4fdd\u5b58\u5728\u672c\u8bbe\u5907\uff09",
    "photo_label": "\u9009\u62e9\u4e00\u5f20\u5ba0\u7269\u7167\u7247",
    "photo_ready": "\u7167\u7247\u5df2\u5728\u672c\u8bbe\u5907\u52a0\u8f7d\u3002",
    "poster_h": "2. \u6d77\u62a5",
    "preset_ig_portrait": "Instagram \u7ad6\u7248 1080 x 1350",
    "preset_ig_story": "Instagram \u5feb\u62cd 1080 x 1920",
    "preset_label": "\u5c3a\u5bf8",
    "preset_wa_portrait": "WhatsApp \u7ad6\u7248 1080 x 1350",
    "preset_wa_square": "WhatsApp \u65b9\u5f62 1080 x 1080",
    "privacy": "\u6240\u6709\u5185\u5bb9\u90fd\u4e0d\u4f1a\u79bb\u5f00\u672c\u8bbe\u5907\uff1a\u4e0d\u4e0a\u4f20\u3001\u65e0\u670d\u52a1\u5668\u3001\u65e0\u8ffd\u8e2a\u3002\u4e0b\u8f7d\u6587\u4ef6\u5728\u6d4f\u89c8\u5668\u4e2d\u751f\u6210\u3002",
    "raised_label": "\u5df2\u7b79\u91d1\u989d [\u6a21\u62df]",
    "reset": "\u91cd\u7f6e\u7167\u7247\u7f16\u8f91",
    "rotate_label": "\u65cb\u8f6c",
    "shelter_label": "\u6536\u5bb9\u6240\u540d\u79f0",
    "sub_adopt": "\u5728 {shelter} \u8ba4\u8bc6 {name}\u3002",
    "sub_fund": "\u5df2\u7b79 {raised} / {goal} [\u6a21\u62df]",
    "sub_urgent": "\u8bf7\u8f6c\u53d1\uff1a\u4e45\u5f85\u9886\u517b\u7684\u5ba0\u7269\u9700\u8981\u66f4\u591a\u66dd\u5149\u3002",
    "title": "AI Fur Good v5.4 \u79bb\u7ebf\u6d77\u62a5\u4e0e\u7167\u7247\u5de5\u4f5c\u5ba4",
    "zoom_label": "\u7f29\u653e"
  }
}/*I18N-END*/;
  var PRESETS = /*PRESETS-BEGIN*/{"ig_portrait": {"h": 1350, "photo": 0.6, "platform": "instagram", "w": 1080}, "ig_story": {"h": 1920, "photo": 0.62, "platform": "instagram", "w": 1080}, "wa_portrait": {"h": 1350, "photo": 0.6, "platform": "whatsapp", "w": 1080}, "wa_square": {"h": 1080, "photo": 0.56, "platform": "whatsapp", "w": 1080}}/*PRESETS-END*/;
  var BADGES = /*BADGES-BEGIN*/{"adopt": {"accent": "#24584a", "bg": "#fdf6e3", "head": "head_adopt", "label": "badge_adopt", "sub": "sub_adopt"}, "fund": {"accent": "#7a3e9d", "bg": "#f4effa", "head": "head_fund", "label": "badge_fund", "sub": "sub_fund"}, "urgent": {"accent": "#b23a1f", "bg": "#fff1ec", "head": "head_urgent", "label": "badge_urgent", "sub": "sub_urgent"}}/*BADGES-END*/;
  var LOCALES = ["en", "ms", "zh"];
  var MAX_BYTES = 20 * 1024 * 1024;
  var MAX_SIDE = 6000;
  var TYPES = ["image/png", "image/jpeg", "image/webp"];
  var state = { locale: "en", img: null };

  function $(id) {
    return document.getElementById(id);
  }

  function clampInt(v, lo, hi, dflt) {
    var n = parseInt(v, 10);
    if (!isFinite(n)) {
      return dflt;
    }
    return Math.min(hi, Math.max(lo, n));
  }

  function own(obj, key) {
    return Object.prototype.hasOwnProperty.call(obj, key);
  }

  function cleanText(s, maxLen) {
    var out = "";
    var str = String(s || "");
    for (var i = 0; i < str.length && out.length < maxLen; i++) {
      var c = str.charCodeAt(i);
      if (c >= 32 && !(c >= 0x7f && c <= 0x9f) && c !== 0x061c && c !== 0x200e && c !== 0x200f &&
          !(c >= 0x2028 && c <= 0x202e) && !(c >= 0x2066 && c <= 0x2069)) {
        out += str.charAt(i);
      }
    }
    return out.trim();
  }

  function t(key) {
    var d = I18N[state.locale] || I18N.en;
    return Object.prototype.hasOwnProperty.call(d, key) ? d[key] : I18N.en[key];
  }

  function fill(tpl, vars) {
    return tpl.replace(/\{(name|shelter|raised|goal)\}/g, function (m, k) {
      return vars[k];
    });
  }

  function applyLocale(loc) {
    if (LOCALES.indexOf(loc) < 0) {
      return;
    }
    state.locale = loc;
    document.documentElement.lang = loc === "zh" ? "zh-Hans" : loc;
    var nodes = document.querySelectorAll("[data-i18n]");
    for (var i = 0; i < nodes.length; i++) {
      nodes[i].textContent = t(nodes[i].getAttribute("data-i18n"));
    }
    var aria = document.querySelectorAll("[data-i18n-aria]");
    for (var j = 0; j < aria.length; j++) {
      aria[j].setAttribute("aria-label", t(aria[j].getAttribute("data-i18n-aria")));
    }
    var btns = document.querySelectorAll("button.lang");
    for (var k = 0; k < btns.length; k++) {
      btns[k].setAttribute("aria-pressed", btns[k].getAttribute("data-locale") === loc ? "true" : "false");
    }
    $("photo-status").textContent = t(state.img ? "photo_ready" : "no_photo");
    render();
  }

  function edits() {
    return {
      rot: clampInt($("rotate").value, 0, 270, 0) - (clampInt($("rotate").value, 0, 270, 0) % 90),
      zoom: clampInt($("zoom").value, 100, 300, 100) / 100,
      panx: clampInt($("panx").value, -100, 100, 0) / 100,
      pany: clampInt($("pany").value, -100, 100, 0) / 100,
      bright: clampInt($("bright").value, -80, 80, 0),
      contrast: clampInt($("contrast").value, -50, 80, 0)
    };
  }

  function rotatedSource(img, rot) {
    var w = img.naturalWidth;
    var h = img.naturalHeight;
    var s = Math.min(1, MAX_SIDE / Math.max(w, h));
    w = Math.max(1, Math.round(w * s));
    h = Math.max(1, Math.round(h * s));
    var c = document.createElement("canvas");
    var swap = rot === 90 || rot === 270;
    c.width = swap ? h : w;
    c.height = swap ? w : h;
    var g = c.getContext("2d");
    g.translate(c.width / 2, c.height / 2);
    g.rotate(rot * Math.PI / 180);
    g.drawImage(img, -w / 2, -h / 2, w, h);
    return c;
  }

  function cropRect(sw, sh, dw, dh, e) {
    var target = dw / dh;
    var cw = sw;
    var ch = sw / target;
    if (ch > sh) {
      ch = sh;
      cw = sh * target;
    }
    cw = cw / e.zoom;
    ch = ch / e.zoom;
    var cx = (sw - cw) / 2 * (1 + e.panx);
    var cy = (sh - ch) / 2 * (1 + e.pany);
    return { x: Math.max(0, cx), y: Math.max(0, cy), w: cw, h: ch };
  }

  function retouch(g, x, y, w, h, e) {
    if (e.bright === 0 && e.contrast === 0) {
      return;
    }
    var data = g.getImageData(x, y, w, h);
    var px = data.data;
    var c = (100 + e.contrast) / 100;
    var lut = new Uint8ClampedArray(256);
    for (var v = 0; v < 256; v++) {
      lut[v] = Math.round((v - 128) * c + 128 + e.bright);
    }
    for (var i = 0; i < px.length; i += 4) {
      px[i] = lut[px[i]];
      px[i + 1] = lut[px[i + 1]];
      px[i + 2] = lut[px[i + 2]];
    }
    g.putImageData(data, x, y);
  }

  function drawPhoto(g, x, y, w, h, e, placeholderColor) {
    if (!state.img) {
      g.fillStyle = "#e4e1da";
      g.fillRect(x, y, w, h);
      g.save();
      g.beginPath();
      g.rect(x, y, w, h);
      g.clip();
      g.strokeStyle = placeholderColor;
      g.lineWidth = 6;
      for (var s = -h; s < w; s += 60) {
        g.beginPath();
        g.moveTo(x + s, y + h);
        g.lineTo(x + s + h, y);
        g.stroke();
      }
      g.restore();
      g.fillStyle = placeholderColor;
      g.font = "bold 56px sans-serif";
      g.textAlign = "center";
      g.fillText(t("add_photo"), x + w / 2, y + h / 2);
      g.textAlign = "left";
      return;
    }
    var src = rotatedSource(state.img, e.rot);
    var r = cropRect(src.width, src.height, w, h, e);
    g.drawImage(src, r.x, r.y, r.w, r.h, x, y, w, h);
    retouch(g, x, y, w, h, e);
  }

  // Break opportunities: after each space-terminated word and around every CJK (or wider) character, so
  // spaced templates holding long unspaced CJK names still wrap; surrogate pairs are never split.
  function breakTokens(text) {
    var out = [];
    var cur = "";
    for (var i = 0; i < text.length; i++) {
      var ch = text.charAt(i);
      var c = text.charCodeAt(i);
      if (c >= 0xd800 && c <= 0xdbff && i + 1 < text.length) {
        ch = text.substr(i, 2);
        i++;
      }
      if (ch === " ") {
        out.push(cur + ch);
        cur = "";
      } else if (c >= 0x2e80) {
        if (cur) {
          out.push(cur);
        }
        out.push(ch);
        cur = "";
      } else {
        cur += ch;
      }
    }
    if (cur) {
      out.push(cur);
    }
    return out;
  }

  // Split one over-wide token character by character (long unspaced Latin names).
  function hardSplit(g, tok, maxW) {
    var parts = [];
    var cur = "";
    for (var i = 0; i < tok.length; i++) {
      var ch = tok.charAt(i);
      var c = tok.charCodeAt(i);
      if (c >= 0xd800 && c <= 0xdbff && i + 1 < tok.length) {
        ch = tok.substr(i, 2);
        i++;
      }
      if (cur && g.measureText(cur + ch).width > maxW) {
        parts.push(cur);
        cur = ch;
      } else {
        cur += ch;
      }
    }
    if (cur) {
      parts.push(cur);
    }
    return parts;
  }

  function wrap(g, text, maxW, maxLines) {
    var toks = breakTokens(text);
    var lines = [];
    var cur = "";
    for (var i = 0; i < toks.length; i++) {
      var trial = cur + toks[i];
      if (cur.trim() && g.measureText(trial.trim()).width > maxW) {
        lines.push(cur.trim());
        cur = toks[i].replace(/^ +/, "");
      } else {
        cur = trial;
      }
      if (g.measureText(cur.trim()).width > maxW) {
        var parts = hardSplit(g, cur.trim(), maxW);
        for (var j = 0; j < parts.length - 1; j++) {
          lines.push(parts[j]);
        }
        cur = parts.length ? parts[parts.length - 1] : "";
      }
    }
    if (cur.trim()) {
      lines.push(cur.trim());
    }
    return lines.slice(0, maxLines);
  }

  function vars() {
    var raised = clampInt($("raised").value, 0, 100000, 0);
    var goal = clampInt($("goal").value, 1, 100000, 1000);
    return {
      name: cleanText($("pet-name").value, 16) || "Mochi",
      shelter: cleanText($("shelter").value, 24) || "Demo Shelter",
      raised: String(raised),
      goal: String(goal),
      ratio: Math.min(1, raised / goal)
    };
  }

  function preset() {
    var k = $("preset").value;
    return own(PRESETS, k) ? PRESETS[k] : PRESETS.wa_portrait;
  }

  function badgeKey() {
    var k = $("badge").value;
    return own(BADGES, k) ? k : "adopt";
  }

  // Fit head, sub and (fund) progress bar between the photo and the footer: shrink the type in steps and,
  // only if still too tall at the smallest step, drop trailing sub then head lines.
  function layoutText(g, p, ph, b, v, isFund) {
    var maxW = p.w - 120;
    g.font = "30px sans-serif";
    var foot = wrap(g, fill(t("footer"), v), maxW, 2);
    var fy = p.h - 50 - (foot.length - 1) * 40;
    var limit = fy - 40;
    var scales = [1, 0.85, 0.72, 0.6];
    var L = null;
    for (var si = 0; si < scales.length; si++) {
      var s = scales[si];
      L = { hs: Math.round(68 * s), ss: Math.round(40 * s), hl: Math.round(80 * s), sl: Math.round(54 * s) };
      g.font = "bold " + L.hs + "px sans-serif";
      L.head = wrap(g, fill(t(b.head), v), maxW, 3);
      g.font = L.ss + "px sans-serif";
      L.sub = wrap(g, fill(t(b.sub), v), maxW, 3);
      L.y0 = ph + 20 + L.hs;
      if (textBottom(L, isFund) <= limit) {
        break;
      }
    }
    while (textBottom(L, isFund) > limit && L.sub.length > 1) {
      L.sub.pop();
    }
    while (textBottom(L, isFund) > limit && L.head.length > 1) {
      L.head.pop();
    }
    L.foot = foot;
    L.fy = fy;
    return L;
  }

  function textBottom(L, isFund) {
    var after = L.y0 + L.head.length * L.hl + L.sub.length * L.sl;
    return isFund ? after + 36 : after - L.sl + Math.round(L.ss * 0.3);
  }

  function composePoster(canvas) {
    var p = preset();
    var bk = badgeKey();
    var b = BADGES[bk];
    var v = vars();
    var e = edits();
    canvas.width = p.w;
    canvas.height = p.h;
    var g = canvas.getContext("2d");
    g.fillStyle = b.bg;
    g.fillRect(0, 0, p.w, p.h);
    var ph = Math.round(p.h * p.photo);
    drawPhoto(g, 0, 0, p.w, ph, e, b.accent);
    g.font = "bold 40px sans-serif";
    var label = t(b.label);
    var bw = Math.min(p.w - 80, g.measureText(label).width + 60);
    g.fillStyle = b.accent;
    g.fillRect(40, 40, bw, 72);
    g.fillStyle = "#ffffff";
    g.textBaseline = "middle";
    g.fillText(label, 70, 76, bw - 60);
    g.textBaseline = "alphabetic";
    var maxW = p.w - 120;
    var isFund = bk === "fund";
    var L = layoutText(g, p, ph, b, v, isFund);
    var y = L.y0;
    g.fillStyle = b.accent;
    g.font = "bold " + L.hs + "px sans-serif";
    for (var i = 0; i < L.head.length; i++) {
      g.fillText(L.head[i], 60, y, maxW);
      y += L.hl;
    }
    g.fillStyle = "#2b2b29";
    g.font = L.ss + "px sans-serif";
    for (var j = 0; j < L.sub.length; j++) {
      g.fillText(L.sub[j], 60, y, maxW);
      y += L.sl;
    }
    if (isFund) {
      g.fillStyle = "#dcd3e6";
      g.fillRect(60, y, maxW, 36);
      g.fillStyle = b.accent;
      g.fillRect(60, y, Math.round(maxW * v.ratio), 36);
    }
    g.fillStyle = "#4a4a48";
    g.font = "30px sans-serif";
    for (var k = 0; k < L.foot.length; k++) {
      g.fillText(L.foot[k], 60, L.fy + k * 40, maxW);
    }
  }

  function render() {
    composePoster($("canvas"));
  }

  function download(canvas, name) {
    canvas.toBlob(function (blob) {
      if (!blob) {
        return;
      }
      var a = document.createElement("a");
      var href = URL.createObjectURL(blob);
      a.href = href;
      a.download = name;
      document.body.appendChild(a);
      a.click();
      document.body.removeChild(a);
      setTimeout(function () {
        URL.revokeObjectURL(href);
      }, 1000);
    }, "image/png");
  }

  function downloadPhoto() {
    var p = preset();
    var ph = Math.round(p.h * p.photo);
    var c = document.createElement("canvas");
    c.width = p.w;
    c.height = ph;
    drawPhoto(c.getContext("2d"), 0, 0, p.w, ph, edits(), "#24584a");
    download(c, "pet-photo-" + p.w + "x" + ph + ".png");
  }

  function onFile() {
    var f = $("photo").files && $("photo").files[0];
    if (!f) {
      return;
    }
    if (TYPES.indexOf(f.type) < 0 || f.size > MAX_BYTES) {
      $("photo-status").textContent = t("photo_bad");
      return;
    }
    var url = URL.createObjectURL(f);
    var img = new Image();
    img.onload = function () {
      URL.revokeObjectURL(url);
      if (!(img.naturalWidth > 0 && img.naturalHeight > 0)) {
        $("photo-status").textContent = t("photo_bad");
        return;
      }
      state.img = img;
      $("photo-status").textContent = t("photo_ready");
      render();
    };
    img.onerror = function () {
      URL.revokeObjectURL(url);
      $("photo-status").textContent = t("photo_bad");
    };
    img.src = url;
  }

  function resetEdits() {
    $("rotate").value = "0";
    $("zoom").value = "100";
    $("panx").value = "0";
    $("pany").value = "0";
    $("bright").value = "0";
    $("contrast").value = "0";
    render();
  }

  function init() {
    var btns = document.querySelectorAll("button.lang");
    for (var i = 0; i < btns.length; i++) {
      btns[i].addEventListener("click", function (ev) {
        applyLocale(ev.currentTarget.getAttribute("data-locale"));
      });
    }
    $("photo").addEventListener("change", onFile);
    var ids = ["rotate", "zoom", "panx", "pany", "bright", "contrast", "preset", "badge", "pet-name", "shelter",
      "raised", "goal"];
    for (var j = 0; j < ids.length; j++) {
      $(ids[j]).addEventListener("input", render);
      $(ids[j]).addEventListener("change", render);
    }
    $("reset").addEventListener("click", resetEdits);
    $("dl-poster").addEventListener("click", function () {
      var p = $("preset").value;
      download($("canvas"), "poster-" + (own(PRESETS, p) ? p : "wa_portrait") + "-" + state.locale + ".png");
    });
    $("dl-photo").addEventListener("click", downloadPhoto);
    applyLocale("en");
  }

  document.addEventListener("DOMContentLoaded", init);
})();
