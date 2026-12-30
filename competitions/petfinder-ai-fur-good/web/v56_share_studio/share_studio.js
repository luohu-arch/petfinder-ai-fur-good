"use strict";
// PetFinder v5.6 browser share studio (Item 763). Offline, zero dependencies, ES2020, strict mode.
// Builds EN/BM/ZH shelter adoption and fundraising poster cards (1:1 WhatsApp 1080x1080, 4:5 Instagram
// 1080x1350) from synthetic demo fields only. The SVG preview is built with createElementNS and textContent;
// downloads use a pure-string serializer with full XML escaping. Text rules mirror the Item 754 share kit:
// no invisible or control characters, length caps, wrap budgets per role, no emails, links, long digit runs or
// payment handles. The demo video stays MP4_HOLD_PENDING_KOKORO; BM and ZH copy is NEEDS_NATIVE_REVIEW.
(function (root) {
  const SVG_NS = "http://www.w3.org/2000/svg";
  const MP4_HOLD = "MP4_HOLD_PENDING_KOKORO";
  const NATIVE_REVIEW = "NEEDS_NATIVE_REVIEW";
  const LANGS = Object.freeze(["en", "bm", "zh"]);
  const XML_LANG = Object.freeze({ en: "en", bm: "ms", zh: "zh-Hans" });
  const FORMATS = Object.freeze({
    whatsapp_1x1: Object.freeze([1080, 1080]),
    instagram_4x5: Object.freeze([1080, 1350]),
  });
  const FONT = Object.freeze({
    whatsapp_1x1: Object.freeze({
      shelter: 32, label: 40, headline: 64, meta: 32, body: 32, goal: 36, cta: 40, disclaimer: 24, badge: 22,
    }),
    instagram_4x5: Object.freeze({
      shelter: 36, label: 44, headline: 76, meta: 36, body: 38, goal: 40, cta: 44, disclaimer: 26, badge: 24,
    }),
  });
  const WEIGHT = Object.freeze({
    shelter: "700", label: "700", headline: "700", meta: "700", body: "400", goal: "700", cta: "700",
    disclaimer: "400", badge: "700",
  });
  const MAX_LINES = Object.freeze({
    shelter: 2, label: 1, headline: 3, meta: 2, body: 6, goal: 1, cta: 2, disclaimer: 5, badge: 2,
  });
  const MARGIN = 72;
  const BAR_H = 16;
  const GAP = 16;
  const CTA_PAD = 20;
  const CTA_INSET = 24;
  const MIN_CONTRAST = 4.5;
  const CAPS = Object.freeze({ shelter: 40, pet: 24, agesex: 24, city: 24, note: 200, cta: 32, generated: 240 });
  const GOAL_MIN = 1;
  const GOAL_MAX = 100000;
  const CAMPAIGNS = Object.freeze(["adoption", "fundraising"]);
  const PALETTES = Object.freeze({
    forest: Object.freeze({ background: "#0b3d2e", foreground: "#ffffff", accent: "#ffd166" }),
    night: Object.freeze({ background: "#1b1f3b", foreground: "#ffffff", accent: "#8fd3ff" }),
    paper: Object.freeze({ background: "#ffffff", foreground: "#1a1a1a", accent: "#0b5d3b" }),
  });
  // Synthetic URL allowlist: intentionally empty, so every link-like token in user text is refused.
  const SYNTHETIC_URL_ALLOWLIST = Object.freeze([]);

  const LABELS = Object.freeze({
    adoption: Object.freeze({ en: "ADOPT ME", bm: "AMBIL SAYA", zh: "\u9886\u517b\u6211" }),
    fundraising: Object.freeze({
      en: "HELP FUND CARE", bm: "BANTU DANA RAWATAN", zh: "\u652f\u6301\u533b\u7597\u7b79\u6b3e",
    }),
  });
  const DISCLAIMER = Object.freeze({
    en: "Client-side triage aid only: estimates run in your browser, are not a vet diagnosis and can be wrong. " +
      "Synthetic demo poster.",
    bm: "Bantuan triaj di peranti sahaja: anggaran dikira dalam pelayar anda, bukan diagnosis doktor haiwan dan " +
      "boleh silap. Poster demo sintetik.",
    zh: "\u4ec5\u4e3a\u6d4f\u89c8\u5668\u7aef\u672c\u5730\u5206\u8bca\u8f85\u52a9\uff1a\u4f30\u7b97\u5728\u60a8" +
      "\u7684\u6d4f\u89c8\u5668\u4e2d\u5b8c\u6210\uff0c\u5e76\u975e\u517d\u533b\u8bca\u65ad\uff0c\u53ef\u80fd" +
      "\u6709\u8bef\u3002\u5408\u6210\u6f14\u793a\u6d77\u62a5\u3002",
  });
  const DESC = "Synthetic demo poster; video status " + MP4_HOLD;
  const SEP = " \u00b7 ";

  // ---------------------------------------------------------------------------------------------- text policy
  const RE_OK = /^[\p{L}\p{M}\p{N}\p{P}\p{S}]$/u;
  const RE_MARK = /^[\p{Mn}\p{Me}]$/u;
  const RE_ANY_MARK = /^\p{M}$/u;
  const RE_CZ = /^[\p{C}\p{Z}]$/u;
  const RE_DIGIT = /^\p{Nd}$/u;
  const INVISIBLE = new Set([0x034f, 0x115f, 0x1160, 0x17b4, 0x17b5, 0x180b, 0x180c, 0x180d, 0x180e, 0x180f,
    0x2800, 0x3164, 0xffa0, 0x1d159]);
  const URL_TOKENS = Object.freeze(["://", "www.", "http", "javascript:", "vbscript:", "data:", "mailto:", "file:",
    "ftp:", "tel:", "sms:", "whatsapp:", "blob:"]);
  const AT_SIGNS = Object.freeze(["\u0040", "\uff20", "\ufe6b"]);
  const NUM_SEP = new Set(" -+()./_,:;\u2010\u2011\u2012\u2013\u2014\u2015\u2212\u3001\uff0d");
  const NO_LINE_START = new Set("\u3002\uff0c\u3001\uff1a\uff1b\uff01\uff1f\uff09\u300d\u300f\u3011\u300b,.:;!?)]");
  const PAYMENT_TOKENS = Object.freeze(["paypal", "duitnow", "touchngo", "tngewallet", "ewallet", "grabpay",
    "venmo", "cashapp", "iban", "swiftcode", "bankaccount", "accountnumber", "accountno", "akaunbank", "noakaun",
    "nomborakaun", "\u8d26\u53f7", "\u94f6\u884c\u8d26\u6237", "\u8f6c\u8d26", "\u4ed8\u6b3e\u7801"]);
  const CARRY_MAX = 8;
  const COMPACT_DROP = new Set(" -.'_/\u00b7,:+()");

  function isAsciiStr(s) {
    for (let i = 0; i < s.length; i += 1) {
      if (s.charCodeAt(i) > 0x7e) {
        return false;
      }
    }
    return true;
  }

  function isInvisible(cp) {
    return INVISIBLE.has(cp) || (cp >= 0xfe00 && cp <= 0xfe0f) || (cp >= 0xe0100 && cp <= 0xe01ef);
  }

  function hidden(c) {
    return c !== " " && (isInvisible(c.codePointAt(0)) || RE_CZ.test(c));
  }

  function needStr(s, what) {
    if (typeof s !== "string") {
      throw new TypeError(what + " must be a string");
    }
  }

  function codePoints(s) {
    return Array.from(s);
  }

  function charsSpacingCodes(s) {
    needStr(s, "text");
    const out = new Set();
    for (const c of s) {
      if (c !== " " && (!RE_OK.test(c) || isInvisible(c.codePointAt(0)))) {
        out.add("TEXT_CHARS");
        break;
      }
    }
    if (s.startsWith(" ") || s.endsWith(" ") || s.includes("  ")) {
      out.add("TEXT_SPACING");
    }
    return out;
  }

  function piiChar(c) {
    if (c.length === 1 && c.charCodeAt(0) < 0x80) {
      return c.toLowerCase();
    }
    if (RE_ANY_MARK.test(c)) {
      return ""; // every mark (Mn, Mc, Me): a spacing mark must not split a handle
    }
    const n = c.normalize("NFKC").toLowerCase();
    if (n === "\u3002") {
      return ".";
    }
    if (n.length <= 8 && isAsciiStr(n)) {
      return n;
    }
    return hidden(c) ? "" : c;
  }

  function piiView(s) {
    needStr(s, "text");
    let v = "";
    for (const c of s) {
      v += piiChar(c);
    }
    return v;
  }

  function compactView(v) {
    let o = "";
    for (const c of v) {
      if (!COMPACT_DROP.has(c)) {
        o += c;
      }
    }
    return o;
  }

  function piiCodes(s) {
    needStr(s, "text");
    const out = new Set();
    const v = piiView(s);
    if (AT_SIGNS.some((a) => s.includes(a) || v.includes(a))) {
      out.add("PII_EMAIL");
    }
    const allowed = SYNTHETIC_URL_ALLOWLIST.some((u) => v === u);
    if (!allowed && URL_TOKENS.some((t) => v.includes(t))) {
      out.add("PII_URL");
    } else if (!allowed) {
      for (let i = v.indexOf("."); i >= 0; i = v.indexOf(".", i + 1)) {
        if (i > 0 && i < v.length - 1 && /^[a-z0-9]$/.test(v[i - 1]) && /^[a-z]$/.test(v[i + 1])) {
          out.add("PII_URL");
          break;
        }
      }
    }
    let run = 0;
    for (const c of v) {
      if (RE_DIGIT.test(c)) {
        run += 1;
        if (run >= 7) {
          out.add("PII_NUMBER");
          break;
        }
      } else if (!NUM_SEP.has(c)) {
        run = 0;
      }
    }
    const cv = compactView(v);
    if (PAYMENT_TOKENS.some((t) => cv.includes(t))) {
      out.add("PII_PAYMENT");
    }
    for (let i = v.indexOf("$"); i >= 0; i = v.indexOf("$", i + 1)) {
      if (i < v.length - 1 && /^[a-z]$/.test(v[i + 1])) {
        out.add("PII_PAYMENT");
        break;
      }
    }
    return out;
  }

  function textCodes(s, cap) {
    needStr(s, "text");
    if (!Number.isInteger(cap) || cap < 0) {
      throw new TypeError("cap must be an int >= 0");
    }
    const n = codePoints(s).length;
    if (n === 0 || n > cap) {
      return new Set(["TEXT_LENGTH"]);
    }
    const out = charsSpacingCodes(s);
    for (const c of piiCodes(s)) {
      out.add(c);
    }
    return out;
  }

  // -------------------------------------------------------------------------------------------------- colour
  function colorOk(c) {
    return typeof c === "string" && /^#[0-9a-f]{6}$/.test(c);
  }

  function lin(v) {
    const c = v / 255;
    return c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
  }

  function luminance(c) {
    if (!colorOk(c)) {
      throw new TypeError("colour must be lowercase #rrggbb");
    }
    const r = parseInt(c.slice(1, 3), 16);
    const g = parseInt(c.slice(3, 5), 16);
    const b = parseInt(c.slice(5, 7), 16);
    return 0.2126 * lin(r) + 0.7152 * lin(g) + 0.0722 * lin(b);
  }

  function contrast(a, b) {
    const la = luminance(a);
    const lb = luminance(b);
    return (Math.max(la, lb) + 0.05) / (Math.min(la, lb) + 0.05);
  }

  // -------------------------------------------------------------------------------------------------- layout
  function charUnits(c) {
    if (c.length === 1 && c.charCodeAt(0) < 0x80) {
      return 72;
    }
    if (RE_MARK.test(c)) {
      return 0;
    }
    return 100; // conservative: every other non-ASCII character counts as a full em
  }

  function textWidth(s, size) {
    needStr(s, "text");
    if (!posInt(size)) {
      throw new TypeError("size must be a positive int");
    }
    let u = 0;
    for (const c of s) {
      u += charUnits(c);
    }
    return Math.ceil((u * size) / 100);
  }

  function posInt(v) {
    return Number.isInteger(v) && v > 0 && v <= 1e9;
  }

  function wrap(text, size, maxW, lang, maxLines) {
    needStr(text, "text");
    if (!(posInt(size) && posInt(maxW) && posInt(maxLines)) || !LANGS.includes(lang)) {
      throw new TypeError("wrap needs positive int size/maxW/maxLines and lang en, bm or zh");
    }
    const lines = [];
    const lim = maxW * 100;
    if (lang === "zh") {
      let cur = [];
      let cw = 0;
      for (const c of text) {
        const u = charUnits(c) * size;
        if (u > lim) {
          return null;
        }
        if (cw + u > lim && cur.length) {
          let carry = [];
          if (NO_LINE_START.has(c)) {
            let k = cur.length - 1;
            while (k > 0 && NO_LINE_START.has(cur[k]) && cur.length - k <= CARRY_MAX) {
              k -= 1;
            }
            if (k === 0 || NO_LINE_START.has(cur[k])) {
              return null;
            }
            carry = cur.slice(k);
            cur = cur.slice(0, k);
          }
          lines.push(cur.join(""));
          if (lines.length >= maxLines) {
            return null;
          }
          cur = carry;
          cw = carry.reduce((acc, x) => acc + charUnits(x) * size, 0);
          if (cw + u > lim) {
            return null;
          }
        }
        cur.push(c);
        cw += u;
      }
      if (cur.length) {
        lines.push(cur.join(""));
      }
      return lines.length <= maxLines ? lines : null;
    }
    const space = charUnits(" ");
    let cur = [];
    let cu = 0;
    for (const w of text.split(" ")) {
      let wu = 0;
      for (const c of w) {
        wu += charUnits(c);
      }
      if (Math.ceil((wu * size) / 100) > maxW) {
        return null;
      }
      if (cur.length) {
        const nu = cu + space + wu;
        if (Math.ceil((nu * size) / 100) <= maxW) {
          cur.push(w);
          cu = nu;
          continue;
        }
        lines.push(cur.join(" "));
        if (lines.length >= maxLines) {
          return null;
        }
      }
      cur = [w];
      cu = wu;
    }
    if (cur.length) {
      lines.push(cur.join(" "));
    }
    return lines.length <= maxLines ? lines : null;
  }

  function xmlCharOk(cp) {
    return cp === 0x9 || cp === 0xa || cp === 0xd || (cp >= 0x20 && cp <= 0xd7ff) ||
      (cp >= 0xe000 && cp <= 0xfffd) || (cp >= 0x10000 && cp <= 0x10ffff);
  }

  function esc(s) {
    needStr(s, "text");
    for (const c of s) {
      if (!xmlCharOk(c.codePointAt(0))) {
        throw new RangeError("text holds a character XML 1.0 does not allow (control or lone surrogate)");
      }
    }
    return s.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;")
      .replace(/'/g, "&apos;");
  }

  function groupGoal(n) {
    if (!Number.isSafeInteger(n) || n < 1) {
      throw new RangeError("goal must be a positive finite integer");
    }
    const s = String(n);
    let o = "";
    for (let i = 0; i < s.length; i += 1) {
      if (i > 0 && (s.length - i) % 3 === 0) {
        o += ",";
      }
      o += s[i];
    }
    return o;
  }

  // ---------------------------------------------------------------------------------------------------- model
  function defaultModel() {
    return {
      synthetic: true,
      shelter: "Teduh Paws Rescue [simulated]",
      pet: "Milo",
      agesex: "2 years, male",
      city: "Shah Alam",
      campaign: "adoption",
      goal: 2500,
      palette: "forest",
      format: "whatsapp_1x1",
      lang: "en",
      badges: { mp4: true, review: true },
      copy: {
        en: {
          note: "Gentle cat, vaccinated and litter trained. Visit the shelter to meet Milo this weekend.",
          cta: "Ask the shelter desk",
        },
        bm: {
          note: "Kucing yang lembut, sudah divaksin dan terlatih. Lawati pusat perlindungan untuk berjumpa " +
            "Milo hujung minggu ini.",
          cta: "Tanya kaunter pusat",
        },
        zh: {
          note: "\u6e29\u67d4\u7684\u732b\u54aa\uff0c\u5df2\u63a5\u79cd\u75ab\u82d7\u5e76\u4f1a\u4f7f\u7528" +
            "\u732b\u7802\u3002\u6b22\u8fce\u672c\u5468\u672b\u6765\u6536\u5bb9\u6240\u8ba4\u8bc6 Milo\u3002",
          cta: "\u8bf7\u54a8\u8be2\u6536\u5bb9\u6240\u524d\u53f0",
        },
      },
    };
  }

  function headline(m, lang) {
    if (m.campaign === "fundraising") {
      return { en: "Help " + m.pet + " get care", bm: "Bantu " + m.pet + " dapat rawatan",
        zh: "\u5e2e\u52a9 " + m.pet + " \u83b7\u5f97\u6cbb\u7597" }[lang];
    }
    return { en: "Meet " + m.pet, bm: "Kenali " + m.pet, zh: "\u6765\u8ba4\u8bc6 " + m.pet }[lang];
  }

  function goalLine(m, lang) {
    const g = groupGoal(m.goal);
    return { en: "Goal: RM " + g + " [simulated]", bm: "Sasaran: RM " + g + " [simulasi]",
      zh: "\u76ee\u6807\uff1aRM " + g + "\uff08\u6a21\u62df\uff09" }[lang];
  }

  function badgeLine(m, lang) {
    const parts = [];
    if (m.badges.mp4) {
      parts.push("Video: " + MP4_HOLD);
    }
    if (m.badges.review && lang !== "en") {
      parts.push("Translation: " + NATIVE_REVIEW);
    }
    return parts.join(SEP);
  }

  function cardTexts(m, lang) {
    const t = [
      ["shelter", m.shelter],
      ["label", LABELS[m.campaign][lang]],
      ["headline", headline(m, lang)],
      ["meta", m.pet + SEP + m.agesex + SEP + m.city],
      ["body", m.copy[lang].note],
    ];
    if (m.campaign === "fundraising") {
      t.push(["goal", goalLine(m, lang)]);
    }
    return t;
  }

  function finding(code, field) {
    return { code: code, field: field };
  }

  function exactKeys(o, keys) {
    if (o === null || typeof o !== "object" || Array.isArray(o)) {
      return false;
    }
    const k = Object.keys(o).sort();
    return k.length === keys.length && k.every((x, i) => x === keys[i]);
  }

  function validateModel(m) {
    const out = [];
    const keys = ["agesex", "badges", "campaign", "city", "copy", "format", "goal", "lang", "palette", "pet",
      "shelter", "synthetic"];
    if (!exactKeys(m, keys)) {
      return [finding("SCHEMA_KEYS", "$")];
    }
    if (m.synthetic !== true) {
      out.push(finding("SYNTHETIC_FLAG", "synthetic"));
    }
    if (!CAMPAIGNS.includes(m.campaign)) {
      out.push(finding("SCHEMA_VALUE", "campaign"));
    }
    if (!Object.prototype.hasOwnProperty.call(FORMATS, m.format)) {
      out.push(finding("SCHEMA_VALUE", "format"));
    }
    if (!LANGS.includes(m.lang)) {
      out.push(finding("SCHEMA_VALUE", "lang"));
    }
    if (!Object.prototype.hasOwnProperty.call(PALETTES, m.palette)) {
      out.push(finding("SCHEMA_VALUE", "palette"));
    } else {
      const p = PALETTES[m.palette];
      if (contrast(p.foreground, p.background) < MIN_CONTRAST) {
        out.push(finding("CONTRAST_TEXT", "palette"));
      }
      if (contrast(p.background, p.accent) < MIN_CONTRAST) {
        out.push(finding("CONTRAST_CTA", "palette"));
      }
    }
    if (!exactKeys(m.badges, ["mp4", "review"]) || typeof m.badges.mp4 !== "boolean" ||
        typeof m.badges.review !== "boolean") {
      out.push(finding("SCHEMA_TYPE", "badges"));
    }
    if (!Number.isInteger(m.goal) || m.goal < GOAL_MIN || m.goal > GOAL_MAX) {
      out.push(finding("GOAL_RANGE", "goal"));
    }
    for (const k of ["shelter", "pet", "agesex", "city"]) {
      if (typeof m[k] !== "string") {
        out.push(finding("SCHEMA_TYPE", k));
      } else {
        for (const c of textCodes(m[k], CAPS[k])) {
          out.push(finding(c, k));
        }
      }
    }
    if (!exactKeys(m.copy, ["bm", "en", "zh"])) {
      out.push(finding("SCHEMA_KEYS", "copy"));
    } else {
      for (const lang of LANGS) {
        const d = m.copy[lang];
        if (!exactKeys(d, ["cta", "note"])) {
          out.push(finding("SCHEMA_KEYS", "copy." + lang));
          continue;
        }
        for (const k of ["note", "cta"]) {
          if (typeof d[k] !== "string") {
            out.push(finding("SCHEMA_TYPE", "copy." + lang + "." + k));
          } else {
            for (const c of textCodes(d[k], CAPS[k])) {
              out.push(finding(c, "copy." + lang + "." + k));
            }
          }
        }
      }
    }
    if (out.length === 0) {
      for (const lang of LANGS) {
        for (const [role, s] of cardTexts(m, lang)) {
          for (const c of textCodes(s, CAPS.generated)) {
            out.push(finding(c, "generated." + lang + "." + role));
          }
        }
      }
    }
    out.sort((a, b) => {
      const ka = a.code + "|" + a.field;
      const kb = b.code + "|" + b.field;
      return ka < kb ? -1 : ka > kb ? 1 : 0;
    });
    return out;
  }

  // ------------------------------------------------------------------------------------------------------ card
  function layoutCard(m, lang, fmt) {
    const findings = validateModel(m);
    if (findings.length) {
      return { findings: findings, card: null };
    }
    if (!LANGS.includes(lang) || !Object.prototype.hasOwnProperty.call(FORMATS, fmt)) {
      return { findings: [finding("SCHEMA_VALUE", "lang/format")], card: null };
    }
    const [w, h] = FORMATS[fmt];
    const pal = PALETTES[m.palette];
    const font = FONT[fmt];
    const maxW = w - 2 * MARGIN;
    const items = [
      { kind: "rect", x: 0, y: 0, w: w, h: h, fill: pal.background },
      { kind: "rect", x: MARGIN, y: MARGIN, w: maxW, h: BAR_H, fill: pal.accent },
    ];
    const bad = [];
    let y = MARGIN + BAR_H + GAP;
    const block = (role, s, fill, x, width, wrapLang) => {
      const size = font[role];
      const lines = wrap(s, size, width, wrapLang || lang, MAX_LINES[role]);
      if (lines === null) {
        bad.push(finding("TEXT_OVERFLOW", lang + "." + fmt + "." + role));
        return [];
      }
      const lh = (size * 5) / 4;
      return lines.map((line, i) => ({
        kind: "text", role: role, x: x, y: y + size + i * lh, size: size, weight: WEIGHT[role], fill: fill,
        text: line, h: lh,
      }));
    };
    for (const [role, s] of cardTexts(m, lang)) {
      const fill = role === "label" || role === "goal" ? pal.accent : pal.foreground;
      const t = block(role, s, fill, MARGIN, maxW);
      items.push(...t);
      y += t.reduce((acc, it) => acc + it.h, 0) + GAP;
    }
    const ctaSize = font.cta;
    const ctaLines = wrap(m.copy[lang].cta, ctaSize, maxW - 2 * CTA_INSET, lang, MAX_LINES.cta);
    if (ctaLines === null) {
      bad.push(finding("TEXT_OVERFLOW", lang + "." + fmt + ".cta"));
    } else {
      const lh = (ctaSize * 5) / 4;
      const bandH = ctaLines.length * lh + 2 * CTA_PAD;
      items.push({ kind: "rect", x: MARGIN, y: y, w: maxW, h: bandH, fill: pal.accent });
      ctaLines.forEach((line, i) => {
        items.push({ kind: "text", role: "cta", x: MARGIN + CTA_INSET, y: y + CTA_PAD + ctaSize + i * lh,
          size: ctaSize, weight: WEIGHT.cta, fill: pal.background, text: line, h: lh });
      });
      y += bandH + GAP;
    }
    const disc = block("disclaimer", DISCLAIMER[lang], pal.foreground, MARGIN, maxW);
    items.push(...disc);
    y += disc.reduce((acc, it) => acc + it.h, 0) + GAP;
    const badge = badgeLine(m, lang);
    if (badge) {
      // The badge is ASCII English labels on every card: wrap it at spaces ("en") so MP4_HOLD_PENDING_KOKORO and
      // NEEDS_NATIVE_REVIEW are never split inside a token by the ZH character-level wrap.
      const b = block("badge", badge, pal.accent, MARGIN, maxW, "en");
      items.push(...b);
      y += b.reduce((acc, it) => acc + it.h, 0) + GAP;
    }
    if (y - GAP > h - MARGIN) {
      bad.push(finding("TEXT_OVERFLOW", lang + "." + fmt + ".card"));
    }
    if (bad.length) {
      return { findings: bad, card: null };
    }
    return {
      findings: [],
      card: Object.freeze({
        w: w, h: h, lang: lang, fmt: fmt, xmlLang: XML_LANG[lang], title: headline(m, lang), desc: DESC,
        items: Object.freeze(items.map((it) => Object.freeze(it))),
      }),
    };
  }

  function numAttr(v) {
    if (typeof v !== "number" || !Number.isFinite(v) || v < 0 || v > 100000) {
      throw new TypeError("bad number");
    }
    return String(Math.round(v * 100) / 100);
  }

  function fillAttr(c) {
    if (!colorOk(c)) {
      throw new TypeError("bad fill");
    }
    return c;
  }

  const RECT_KEYS = Object.freeze(["fill", "h", "kind", "w", "x", "y"]);
  const TEXT_KEYS = Object.freeze(["fill", "h", "kind", "role", "size", "text", "weight", "x", "y"]);

  function checkCard(card) {
    if (card === null || typeof card !== "object" || Array.isArray(card)) {
      throw new TypeError("card must be an object from layoutCard");
    }
    if (!LANGS.includes(card.lang) || !Array.isArray(card.items)) {
      throw new TypeError("card needs lang en, bm or zh and an items array");
    }
    needStr(card.title, "card.title");
    needStr(card.desc, "card.desc");
    numAttr(card.w);
    numAttr(card.h);
    for (const it of card.items) {
      if (it === null || typeof it !== "object" || (it.kind !== "rect" && it.kind !== "text")) {
        throw new TypeError("card item kind must be rect or text");
      }
      if (!exactKeys(it, it.kind === "rect" ? RECT_KEYS : TEXT_KEYS)) {
        throw new TypeError("card item has unexpected keys");
      }
      numAttr(it.x);
      numAttr(it.y);
      numAttr(it.h);
      fillAttr(it.fill);
      if (it.kind === "rect") {
        numAttr(it.w);
      } else {
        if (!Object.prototype.hasOwnProperty.call(WEIGHT, it.role) || (it.weight !== "700" && it.weight !== "400")) {
          throw new TypeError("card text item needs a known role and weight 400 or 700");
        }
        numAttr(it.size);
        needStr(it.text, "card item text");
        esc(it.text);
      }
    }
    esc(card.title);
    esc(card.desc);
  }

  function serializeSvg(card) {
    checkCard(card);
    const out = [
      "<?xml version=\"1.0\" encoding=\"UTF-8\"?>",
      "<svg xmlns=\"" + SVG_NS + "\" width=\"" + numAttr(card.w) + "\" height=\"" + numAttr(card.h) +
        "\" viewBox=\"0 0 " + numAttr(card.w) + " " + numAttr(card.h) + "\" role=\"img\" " +
        "aria-labelledby=\"t d\" xml:lang=\"" + esc(XML_LANG[card.lang]) + "\">",
      "<title id=\"t\">" + esc(card.title) + "</title>",
      "<desc id=\"d\">" + esc(card.desc) + "</desc>",
    ];
    for (const it of card.items) {
      if (it.kind === "rect") {
        out.push("<rect x=\"" + numAttr(it.x) + "\" y=\"" + numAttr(it.y) + "\" width=\"" + numAttr(it.w) +
          "\" height=\"" + numAttr(it.h) + "\" fill=\"" + fillAttr(it.fill) + "\"/>");
      } else {
        out.push("<text x=\"" + numAttr(it.x) + "\" y=\"" + numAttr(it.y) +
          "\" font-family=\"sans-serif\" font-size=\"" + numAttr(it.size) + "\" font-weight=\"" +
          (it.weight === "700" ? "700" : "400") + "\" fill=\"" + fillAttr(it.fill) + "\" class=\"" +
          esc(it.role) + "\">" + esc(it.text) + "</text>");
      }
    }
    out.push("</svg>");
    return out.join("\n") + "\n";
  }

  function captionDeck(m) {
    const f = validateModel(m);
    if (f.length) {
      return "";
    }
    const parts = [];
    for (const lang of LANGS) {
      const sec = ["[" + lang.toUpperCase() + "] " + LABELS[m.campaign][lang], headline(m, lang),
        m.pet + SEP + m.agesex + SEP + m.city, m.copy[lang].note];
      if (m.campaign === "fundraising") {
        sec.push(goalLine(m, lang));
      }
      sec.push(m.copy[lang].cta, DISCLAIMER[lang], "Video: " + MP4_HOLD);
      if (lang !== "en") {
        sec.push("Translation: " + NATIVE_REVIEW);
      }
      parts.push(sec.join("\n"));
    }
    return parts.join("\n\n") + "\n";
  }

  const api = Object.freeze({
    SVG_NS, MP4_HOLD, NATIVE_REVIEW, LANGS, FORMATS, PALETTES, CAPS, LABELS, DISCLAIMER, SYNTHETIC_URL_ALLOWLIST,
    charsSpacingCodes, piiView, piiCodes, textCodes, contrast, luminance, charUnits, textWidth, wrap, esc,
    defaultModel, validateModel, layoutCard, serializeSvg, captionDeck, groupGoal,
  });

  // ------------------------------------------------------------------------------------------------ browser UI
  function buildSvgDom(doc, card) {
    checkCard(card);
    const svg = doc.createElementNS(SVG_NS, "svg");
    svg.setAttribute("viewBox", "0 0 " + numAttr(card.w) + " " + numAttr(card.h));
    svg.setAttribute("role", "img");
    svg.setAttribute("aria-labelledby", "pv-t pv-d");
    svg.setAttribute("lang", card.xmlLang);
    svg.setAttribute("class", "card");
    const title = doc.createElementNS(SVG_NS, "title");
    title.setAttribute("id", "pv-t");
    title.textContent = card.title;
    const desc = doc.createElementNS(SVG_NS, "desc");
    desc.setAttribute("id", "pv-d");
    desc.textContent = card.desc;
    svg.appendChild(title);
    svg.appendChild(desc);
    for (const it of card.items) {
      const el = doc.createElementNS(SVG_NS, it.kind);
      if (it.kind === "rect") {
        el.setAttribute("x", numAttr(it.x));
        el.setAttribute("y", numAttr(it.y));
        el.setAttribute("width", numAttr(it.w));
        el.setAttribute("height", numAttr(it.h));
      } else {
        el.setAttribute("x", numAttr(it.x));
        el.setAttribute("y", numAttr(it.y));
        el.setAttribute("font-family", "sans-serif");
        el.setAttribute("font-size", numAttr(it.size));
        el.setAttribute("font-weight", it.weight === "700" ? "700" : "400");
        el.textContent = it.text;
      }
      el.setAttribute("fill", fillAttr(it.fill));
      svg.appendChild(el);
    }
    return svg;
  }

  function drawCanvas(ctx, card) {
    for (const it of card.items) {
      ctx.fillStyle = fillAttr(it.fill);
      if (it.kind === "rect") {
        ctx.fillRect(it.x, it.y, it.w, it.h);
      } else {
        ctx.font = (it.weight === "700" ? "700 " : "400 ") + numAttr(it.size) + "px sans-serif";
        ctx.textBaseline = "alphabetic";
        ctx.fillText(it.text, it.x, it.y);
      }
    }
  }

  function startUi(doc) {
    const $ = (id) => doc.getElementById(id);
    const el = {
      shelter: $("f-shelter"), pet: $("f-pet"), agesex: $("f-agesex"), city: $("f-city"), goal: $("f-goal"),
      campaign: $("f-campaign"), note: $("f-note"), cta: $("f-cta"), format: $("f-format"), lang: $("f-lang"),
      palette: $("f-palette"), mp4: $("b-mp4"), review: $("b-review"), preview: $("preview"),
      findings: $("findings"), deck: $("deck"), notice: $("notice"), svgBtn: $("btn-svg"), pngBtn: $("btn-png"),
      copyBtn: $("btn-copy"), editLang: $("edit-lang"),
    };
    if (Object.values(el).some((x) => !x)) {
      return;
    }
    const state = defaultModel();
    let current = null;

    const notice = (msg) => {
      el.notice.textContent = msg;
    };
    const clear = (node) => {
      while (node.firstChild) {
        node.removeChild(node.firstChild);
      }
    };
    const toForm = () => {
      el.shelter.value = state.shelter;
      el.pet.value = state.pet;
      el.agesex.value = state.agesex;
      el.city.value = state.city;
      el.goal.value = String(state.goal);
      el.campaign.value = state.campaign;
      el.format.value = state.format;
      el.lang.value = state.lang;
      el.palette.value = state.palette;
      el.mp4.checked = state.badges.mp4;
      el.review.checked = state.badges.review;
      el.note.value = state.copy[state.lang].note;
      el.cta.value = state.copy[state.lang].cta;
      el.editLang.textContent = state.lang.toUpperCase();
    };
    const fromForm = () => {
      state.shelter = el.shelter.value;
      state.pet = el.pet.value;
      state.agesex = el.agesex.value;
      state.city = el.city.value;
      const g = el.goal.value.trim();
      state.campaign = el.campaign.value;
      if (g === "" && state.campaign === "adoption") {
        // The goal is not shown on adoption cards: an empty field keeps the last valid goal (or the minimum).
        const ok = Number.isInteger(state.goal) && state.goal >= GOAL_MIN && state.goal <= GOAL_MAX;
        state.goal = ok ? state.goal : GOAL_MIN;
      } else {
        state.goal = /^[0-9]{1,6}$/.test(g) ? Number(g) : -1;
      }
      state.format = el.format.value;
      state.palette = el.palette.value;
      state.badges = { mp4: el.mp4.checked, review: el.review.checked };
      if (LANGS.includes(state.lang)) {
        state.copy[state.lang] = { note: el.note.value, cta: el.cta.value };
      }
    };
    const render = () => {
      const res = layoutCard(state, state.lang, state.format);
      clear(el.findings);
      clear(el.preview);
      current = res.card;
      el.svgBtn.disabled = !current;
      el.pngBtn.disabled = !current;
      el.copyBtn.disabled = !current;
      if (!current) {
        for (const f of res.findings) {
          const li = doc.createElement("li");
          li.textContent = f.code + " (" + f.field + ")";
          el.findings.appendChild(li);
        }
        el.deck.value = "";
        notice("Refused: fix the fields listed above. Nothing can be downloaded until they pass.");
        return;
      }
      el.preview.appendChild(buildSvgDom(doc, current));
      el.deck.value = captionDeck(state);
      notice("");
    };
    const download = (blob, name) => {
      const url = URL.createObjectURL(blob);
      const a = doc.createElement("a");
      a.href = url;
      a.download = name;
      a.rel = "noopener";
      doc.body.appendChild(a);
      a.click();
      a.remove();
      URL.revokeObjectURL(url);
    };
    const baseName = () => "share_" + current.lang + "_" + current.fmt;

    el.lang.addEventListener("change", () => {
      fromForm();
      state.lang = el.lang.value;
      if (!LANGS.includes(state.lang)) {
        state.lang = "en";
      }
      toForm();
      render();
    });
    for (const k of ["shelter", "pet", "agesex", "city", "goal", "note", "cta"]) {
      el[k].addEventListener("input", () => {
        fromForm();
        render();
      });
    }
    for (const k of ["campaign", "format", "palette", "mp4", "review"]) {
      el[k].addEventListener("change", () => {
        fromForm();
        render();
      });
    }
    el.svgBtn.addEventListener("click", () => {
      if (!current) {
        return;
      }
      download(new Blob([serializeSvg(current)], { type: "image/svg+xml;charset=utf-8" }), baseName() + ".svg");
      notice("SVG saved (synthetic demo card).");
    });
    el.pngBtn.addEventListener("click", () => {
      if (!current) {
        return;
      }
      const card = current;
      const canvas = doc.createElement("canvas");
      canvas.width = card.w;
      canvas.height = card.h;
      const ctx = typeof canvas.getContext === "function" ? canvas.getContext("2d") : null;
      if (!ctx || typeof canvas.toBlob !== "function") {
        notice("PNG export is not available in this browser; use the SVG download instead.");
        return;
      }
      drawCanvas(ctx, card);
      canvas.toBlob((blob) => {
        if (!blob) {
          notice("PNG export failed in this browser; use the SVG download instead.");
          return;
        }
        download(blob, "share_" + card.lang + "_" + card.fmt + ".png");
        notice("PNG saved (synthetic demo card).");
      }, "image/png");
    });
    el.copyBtn.addEventListener("click", () => {
      const text = el.deck.value;
      if (!text) {
        return;
      }
      const fallback = () => {
        el.deck.focus();
        el.deck.select();
        notice("Clipboard is not available here: the caption deck is selected, press Ctrl+C or Cmd+C.");
      };
      if (root.navigator && root.navigator.clipboard && typeof root.navigator.clipboard.writeText === "function") {
        root.navigator.clipboard.writeText(text).then(() => notice("Caption deck copied."), fallback);
      } else {
        fallback();
      }
    });
    toForm();
    render();
  }

  if (typeof module !== "undefined" && module.exports) {
    module.exports = api;
  }
  if (typeof document !== "undefined" && document && typeof document.getElementById === "function") {
    if (document.readyState === "loading") {
      document.addEventListener("DOMContentLoaded", () => startUi(document));
    } else {
      startUi(document);
    }
  }
})(typeof globalThis !== "undefined" ? globalThis : this);
