"""Item 847 W-PF58-IMPACT: trilingual (en / bm / zh) shelter adoption and fundraising poster generator.

Pure Python 3.9+ standard library. Offline, deterministic, zero network, zero external fonts / CDN / images.
Every profile is synthetic and anonymous (IDs like SYN-MY-0001). For every (profile, lang, format) the generator
emits one self-contained SVG and one single-file HTML card for three Malaysian shelter distribution formats:

  whatsapp      1080 x 1080  (WhatsApp status / group square)
  instagram     1080 x 1350  (Instagram portrait feed)
  xiaohongshu   1242 x 1660  (Xiaohongshu portrait note)

All free text is XML/HTML-escaped (& < > " '). Inputs carrying URLs, e-mail markers or phone-like digit runs are
refused. Exit codes: 0 ok, 2 refused input (one "REFUSED: <reason>" line on stderr, nothing written).

CLI:
  --demo                     use the three built-in synthetic profiles
  --batch-json PATH          JSON list of profiles (or {"profiles": [...]})
  --out-dir DIR              output directory (created if missing)
  --formats a,b              subset of whatsapp,instagram,xiaohongshu (default all)
  --langs a,b                subset of en,bm,zh (default all)
"""

import argparse
import hashlib
import json
import os
import re
import sys

FORMATS = {
    "whatsapp": (1080, 1080),
    "instagram": (1080, 1350),
    "xiaohongshu": (1242, 1660),
}
FORMAT_ORDER = ("whatsapp", "instagram", "xiaohongshu")
LANG_ORDER = ("en", "bm", "zh")
HTML_LANG = {"en": "en", "bm": "ms", "zh": "zh-Hans"}
SPECIES = ("dog", "cat")
AGE_BANDS = ("baby", "young", "adult", "senior")
URGENCY = ("CRITICAL", "HIGH", "STANDARD")
MODES = ("adoption", "fundraising")
COVERAGES = (80, 90)
ID_RE = re.compile(r"^SYN-[A-Z]{2}-[0-9]{4}$")
SVG_NS = "http://www.w3.org/2000/svg"
URGENCY_COLOR = {"CRITICAL": "#b3261e", "HIGH": "#b35c00", "STANDARD": "#2e6b3f"}
MAX_TEXT = 64

TEXT = {
    "en": {
        "title_adoption": "Adopt Me",
        "title_fundraising": "Help Fund My Care",
        "dog": "Dog",
        "cat": "Cat",
        "baby_dog": "Puppy",
        "baby_cat": "Kitten",
        "young": "Young",
        "adult": "Adult",
        "senior": "Senior",
        "CRITICAL": "CRITICAL",
        "HIGH": "HIGH",
        "STANDARD": "STANDARD",
        "urgency": "Urgency: {u}",
        "interval": "Est. wait {lo}-{hi} days ({cov}% interval)",
        "vacc": "Vaccinated: {v}",
        "neut": "Neutered: {v}",
        "yes": "Yes",
        "no": "No",
        "zone": "Shelter zone: {z}",
        "photo": "Photo placeholder",
        "qr": "QR placeholder (no link)",
        "footer": "Synthetic demo profile. Ask your local shelter in person.",
    },
    "bm": {
        "title_adoption": "Ambil Saya Pulang",
        "title_fundraising": "Bantu Dana Penjagaan Saya",
        "dog": "Anjing",
        "cat": "Kucing",
        "baby_dog": "Anak anjing",
        "baby_cat": "Anak kucing",
        "young": "Muda",
        "adult": "Dewasa",
        "senior": "Warga emas",
        "CRITICAL": "KRITIKAL",
        "HIGH": "TINGGI",
        "STANDARD": "BIASA",
        "urgency": "Keutamaan: {u}",
        "interval": "Anggaran menunggu {lo}-{hi} hari (selang {cov}%)",
        "vacc": "Divaksin: {v}",
        "neut": "Dimandulkan: {v}",
        "yes": "Ya",
        "no": "Tidak",
        "zone": "Zon pusat: {z}",
        "photo": "Ruang foto",
        "qr": "Ruang kod QR (tiada pautan)",
        "footer": "Profil demo sintetik. Tanya pusat perlindungan berdekatan.",
    },
    "zh": {
        "title_adoption": "\u9886\u517b\u6211\u56de\u5bb6",
        "title_fundraising": "\u4e3a\u6211\u7684\u7167\u62a4\u7b79\u6b3e",
        "dog": "\u72d7\u72d7",
        "cat": "\u732b\u54aa",
        "baby_dog": "\u5e7c\u72ac",
        "baby_cat": "\u5e7c\u732b",
        "young": "\u9752\u5e74",
        "adult": "\u6210\u5e74",
        "senior": "\u8001\u5e74",
        "CRITICAL": "\u7d27\u6025",
        "HIGH": "\u8f83\u9ad8",
        "STANDARD": "\u5e38\u89c4",
        "urgency": "\u7d27\u6025\u7a0b\u5ea6\uff1a{u}",
        "interval": "\u9884\u8ba1\u7b49\u5f85 {lo}-{hi} \u5929\uff08{cov}% \u533a\u95f4\uff09",
        "vacc": "\u5df2\u63a5\u79cd\u75ab\u82d7\uff1a{v}",
        "neut": "\u5df2\u7edd\u80b2\uff1a{v}",
        "yes": "\u662f",
        "no": "\u5426",
        "zone": "\u6536\u5bb9\u6240\u533a\u57df\uff1a{z}",
        "photo": "\u7167\u7247\u5360\u4f4d",
        "qr": "\u4e8c\u7ef4\u7801\u5360\u4f4d\uff08\u65e0\u94fe\u63a5\uff09",
        "footer": ("\u5408\u6210\u6f14\u793a\u6863\u6848\u3002"
                   "\u8bf7\u4eb2\u4e34\u5f53\u5730\u6536\u5bb9\u6240\u54a8\u8be2\u3002"),
    },
}

DEMO_PROFILES = [
    {
        "id": "SYN-MY-0001", "name": "Bobo", "species": "dog", "age_band": "young", "urgency": "HIGH",
        "days_lo": 21, "days_hi": 64, "coverage": 90, "vaccinated": True, "neutered": False,
        "zone": "Klang Valley North (synthetic)", "mode": "adoption",
    },
    {
        "id": "SYN-MY-0002", "name": "Comel", "species": "cat", "age_band": "senior", "urgency": "CRITICAL",
        "days_lo": 58, "days_hi": 131, "coverage": 90, "vaccinated": True, "neutered": True,
        "zone": "Penang Island (synthetic)", "mode": "fundraising",
    },
    {
        "id": "SYN-MY-0003", "name": "Xiao Hu", "species": "dog", "age_band": "baby", "urgency": "STANDARD",
        "days_lo": 3, "days_hi": 19, "coverage": 80, "vaccinated": False, "neutered": False,
        "zone": "Johor Bahru South (synthetic)", "mode": "adoption",
    },
]


class Refused(Exception):
    """Raised for invalid input; mapped to exit code 2."""


def esc(value):
    """Escape text for both XML (SVG) and HTML contexts, including attribute values."""
    s = str(value)
    s = s.replace("&", "&amp;")
    s = s.replace("<", "&lt;")
    s = s.replace(">", "&gt;")
    s = s.replace('"', "&quot;")
    s = s.replace("'", "&#39;")
    return s


def _check_text(field, value):
    if not isinstance(value, str):
        raise Refused("%s must be a string" % field)
    if not value.strip():
        raise Refused("%s must be non-empty" % field)
    if len(value) > MAX_TEXT:
        raise Refused("%s longer than %d chars" % (field, MAX_TEXT))
    for ch in value:
        if ord(ch) < 32 or ord(ch) == 127:
            raise Refused("%s contains a control character" % field)
    low = value.lower()
    if "://" in low or "www." in low or low.startswith("data:") or "javascript:" in low:
        raise Refused("%s must not contain a URL" % field)
    if chr(64) in value:
        raise Refused("%s must not contain an e-mail marker" % field)
    if re.search(r"[0-9][0-9 ()+.-]{5,}[0-9]", value) and len(re.sub(r"[^0-9]", "", value)) >= 7:
        raise Refused("%s must not contain a phone-like number" % field)


def validate_profile(p, idx=0):
    """Return a normalized copy of profile p or raise Refused."""
    where = "profile[%d]" % idx
    if not isinstance(p, dict):
        raise Refused("%s must be an object" % where)
    allowed = {"id", "name", "species", "age_band", "urgency", "days_lo", "days_hi", "coverage", "vaccinated",
               "neutered", "zone", "mode"}
    extra = sorted(set(p) - allowed)
    if extra:
        raise Refused("%s unknown field %s" % (where, extra[0]))
    for key in sorted(allowed):
        if key not in p:
            raise Refused("%s missing field %s" % (where, key))
    pid = p["id"]
    if not isinstance(pid, str) or not ID_RE.match(pid):
        raise Refused("%s id must match SYN-XX-NNNN (synthetic only)" % where)
    _check_text(where + ".name", p["name"])
    _check_text(where + ".zone", p["zone"])
    for key, allowed_vals in (("species", SPECIES), ("age_band", AGE_BANDS), ("urgency", URGENCY),
                              ("mode", MODES)):
        if p[key] not in allowed_vals:
            raise Refused("%s.%s must be one of %s" % (where, key, ",".join(allowed_vals)))
    for key in ("days_lo", "days_hi", "coverage"):
        v = p[key]
        if isinstance(v, bool) or not isinstance(v, int):
            raise Refused("%s.%s must be an integer" % (where, key))
    if not 0 <= p["days_lo"] <= p["days_hi"] <= 365:
        raise Refused("%s days interval must satisfy 0 <= days_lo <= days_hi <= 365" % where)
    if p["coverage"] not in COVERAGES:
        raise Refused("%s.coverage must be 80 or 90" % where)
    for key in ("vaccinated", "neutered"):
        if not isinstance(p[key], bool):
            raise Refused("%s.%s must be a boolean" % (where, key))
    return dict(p)


def validate_batch(profiles):
    if isinstance(profiles, dict) and set(profiles) == {"profiles"}:
        profiles = profiles["profiles"]
    if not isinstance(profiles, list) or not profiles:
        raise Refused("batch must be a non-empty list of profiles")
    if len(profiles) > 200:
        raise Refused("batch larger than 200 profiles")
    out = [validate_profile(p, i) for i, p in enumerate(profiles)]
    ids = [p["id"] for p in out]
    if len(set(ids)) != len(ids):
        raise Refused("duplicate profile id")
    return out


def _lines(p, lang):
    t = TEXT[lang]
    yn = lambda b: t["yes"] if b else t["no"]  # noqa: E731
    age_key = "baby_" + p["species"] if p["age_band"] == "baby" else p["age_band"]
    return [
        "%s  |  %s  |  %s" % (p["name"], t[p["species"]], t[age_key]),
        t["urgency"].format(u=t[p["urgency"]]),
        t["interval"].format(lo=p["days_lo"], hi=p["days_hi"], cov=p["coverage"]),
        t["vacc"].format(v=yn(p["vaccinated"])),
        t["neut"].format(v=yn(p["neutered"])),
        t["zone"].format(z=p["zone"]),
    ]


def _n(x):
    """Format a coordinate deterministically (integer pixels)."""
    return str(int(round(x)))


LAYOUT = {
    "whatsapp": {"photo": 0.30, "font": 30},
    "instagram": {"photo": 0.36, "font": 34},
    "xiaohongshu": {"photo": 0.38, "font": 36},
}


def _fs(text, size, avail):
    """Font size, shrunk (never grown) when the estimated width exceeds avail; no font metrics offline."""
    est = sum(size * (1.0 if ord(ch) >= 0x2E80 else 0.56) for ch in text)
    if est <= avail:
        return _n(size)
    return str(max(10, int(size * avail / est)))


def _qr_cells(pid):
    digest = hashlib.sha256(("SYN-QR-PLACEHOLDER:" + pid).encode("ascii")).digest()
    bits = "".join(format(b, "08b") for b in digest)
    return [[bits[(r * 11 + c) % len(bits)] == "1" for c in range(11)] for r in range(11)]


def render_svg(p, lang, fmt, standalone=True):
    """Return the SVG text for one card (no XML declaration when embedded)."""
    w, h = FORMATS[fmt]
    s = w / 1080.0
    t = TEXT[lang]
    color = URGENCY_COLOR[p["urgency"]]
    title = t["title_" + p["mode"]]
    out = []
    head = '<svg xmlns="%s" width="%d" height="%d" viewBox="0 0 %d %d" role="img" aria-label="%s">' % (
        SVG_NS, w, h, w, h, esc(title + " - " + p["name"]))
    if standalone:
        out.append('<?xml version="1.0" encoding="UTF-8"?>')
    out.append(head)
    out.append('<title>%s</title>' % esc(title + " - " + p["name"]))
    out.append('<rect x="0" y="0" width="%d" height="%d" fill="#fffaf2"/>' % (w, h))
    out.append('<rect x="0" y="0" width="%d" height="%s" fill="%s"/>' % (w, _n(150 * s), color))
    out.append('<text x="%s" y="%s" font-family="sans-serif" font-size="%s" font-weight="bold" fill="#ffffff">'
               '%s</text>' % (_n(60 * s), _n(100 * s), _fs(title, 64 * s, w - 120 * s), esc(title)))
    lay = LAYOUT[fmt]
    photo_h = h * lay["photo"]
    out.append('<rect x="%s" y="%s" width="%s" height="%s" rx="%s" fill="#eadfce"/>' % (
        _n(60 * s), _n(190 * s), _n(w - 120 * s), _n(photo_h), _n(24 * s)))
    cx, cy = w / 2.0, 190 * s + photo_h / 2.0
    out.append('<g fill="#c9b79c">')
    out.append('<circle cx="%s" cy="%s" r="%s"/>' % (_n(cx), _n(cy + 30 * s), _n(70 * s)))
    for dx, dy in ((-95, -70), (-35, -120), (35, -120), (95, -70)):
        out.append('<circle cx="%s" cy="%s" r="%s"/>' % (_n(cx + dx * s), _n(cy + dy * s), _n(32 * s)))
    out.append('</g>')
    out.append('<text x="%s" y="%s" font-family="sans-serif" font-size="%s" fill="#7a6a55" text-anchor="middle">'
               '%s</text>' % (_n(cx), _n(190 * s + photo_h - 30 * s), _n(28 * s), esc(t["photo"])))
    qr = 200 * s
    qx, qy = w - 60 * s - qr, h - 100 * s - qr
    y = 190 * s + photo_h + 70 * s
    for i, line in enumerate(_lines(p, lang)):
        weight = ' font-weight="bold"' if i in (0, 2) else ""
        fill = color if i == 1 else "#222222"
        size = (lay["font"] + 10 if i == 0 else lay["font"]) * s
        avail = (qx - 100 * s) if y > qy - size else (w - 120 * s)
        out.append('<text x="%s" y="%s" font-family="sans-serif" font-size="%s" fill="%s"%s>%s</text>' % (
            _n(60 * s), _n(y), _fs(line, size, avail), fill, weight, esc(line)))
        y += size * 1.55
    cell = qr / 11.0
    out.append('<rect x="%s" y="%s" width="%s" height="%s" fill="#ffffff" stroke="#222222" stroke-width="%s" '
               'stroke-dasharray="%s"/>' % (_n(qx), _n(qy), _n(qr), _n(qr), _n(3 * s), _n(10 * s)))
    out.append('<g fill="#9a9a9a">')
    for r, row in enumerate(_qr_cells(p["id"])):
        for c, on in enumerate(row):
            if on:
                out.append('<rect x="%s" y="%s" width="%s" height="%s"/>' % (
                    _n(qx + c * cell + 2 * s), _n(qy + r * cell + 2 * s), _n(cell - 4 * s), _n(cell - 4 * s)))
    out.append('</g>')
    out.append('<text x="%s" y="%s" font-family="sans-serif" font-size="%s" fill="#555555" text-anchor="end">'
               '%s</text>' % (_n(w - 60 * s), _n(qy + qr + 32 * s), _n(22 * s), esc(t["qr"])))
    out.append('<text x="%s" y="%s" font-family="sans-serif" font-size="%s" fill="#555555">%s</text>' % (
        _n(60 * s), _n(h - 68 * s), _n(22 * s), esc(p["id"])))
    out.append('<text x="%s" y="%s" font-family="sans-serif" font-size="%s" fill="#555555">%s</text>' % (
        _n(60 * s), _n(h - 28 * s), _fs(t["footer"], 22 * s, w - 120 * s), esc(t["footer"])))
    out.append('</svg>')
    return "\n".join(out) + "\n"


def render_html(p, lang, fmt):
    """Return a single-file offline HTML card embedding the SVG inline."""
    w, h = FORMATS[fmt]
    t = TEXT[lang]
    title = t["title_" + p["mode"]] + " - " + p["name"]
    csp = "default-src 'none'; style-src 'unsafe-inline'; img-src data:"
    facts = "\n".join("<li>%s</li>" % esc(line) for line in _lines(p, lang))
    parts = [
        "<!DOCTYPE html>",
        '<html lang="%s">' % HTML_LANG[lang],
        "<head>",
        '<meta charset="utf-8">',
        '<meta http-equiv="Content-Security-Policy" content="%s">' % esc(csp),
        '<meta name="viewport" content="width=device-width, initial-scale=1">',
        "<title>%s</title>" % esc(title),
        "<style>body{margin:0;background:#f3efe8;font-family:sans-serif;color:#222}"
        "main{max-width:%dpx;margin:0 auto;padding:12px}svg{width:100%%;height:auto;display:block}"
        "ul{font-size:16px;line-height:1.5}</style>" % w,
        "</head>",
        "<body>",
        '<main data-format="%s" data-size="%dx%d">' % (fmt, w, h),
        render_svg(p, lang, fmt, standalone=False).rstrip("\n"),
        '<ul aria-label="facts">',
        facts,
        "</ul>",
        "<p>%s</p>" % esc(t["footer"]),
        "</main>",
        "</body>",
        "</html>",
    ]
    return "\n".join(parts) + "\n"


def _parse_subset(raw, allowed, what):
    if raw is None:
        return list(allowed)
    items = [x.strip() for x in raw.split(",") if x.strip()]
    if not items:
        raise Refused("empty --%s" % what)
    for x in items:
        if x not in allowed:
            raise Refused("unknown %s %r" % (what[:-1], x))
    return [x for x in allowed if x in items]


def build(profiles, out_dir, formats, langs):
    """Render all cards into out_dir; return the manifest dict."""
    files = []
    rendered = []
    for p in profiles:
        for lang in langs:
            for fmt in formats:
                stem = "%s_%s_%s" % (p["id"], lang, fmt)
                rendered.append((stem + ".svg", render_svg(p, lang, fmt)))
                rendered.append((stem + ".html", render_html(p, lang, fmt)))
    os.makedirs(out_dir, exist_ok=True)
    for name, text in rendered:
        data = text.encode("utf-8")
        with open(os.path.join(out_dir, name), "wb") as fh:
            fh.write(data)
        files.append({"bytes": len(data), "name": name, "sha256": hashlib.sha256(data).hexdigest()})
    manifest = {
        "files": files,
        "formats": formats,
        "langs": langs,
        "profiles": [p["id"] for p in profiles],
        "schema": "pf58-poster-manifest-v1",
        "synthetic_only": True,
    }
    blob = (json.dumps(manifest, indent=2, sort_keys=True, ensure_ascii=True) + "\n").encode("ascii")
    with open(os.path.join(out_dir, "manifest.json"), "wb") as fh:
        fh.write(blob)
    return manifest


def main(argv=None):
    ap = argparse.ArgumentParser(description="Trilingual synthetic shelter poster generator (offline).")
    src = ap.add_mutually_exclusive_group(required=True)
    src.add_argument("--demo", action="store_true")
    src.add_argument("--batch-json")
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("--formats")
    ap.add_argument("--langs")
    args = ap.parse_args(argv)
    try:
        formats = _parse_subset(args.formats, FORMAT_ORDER, "formats")
        langs = _parse_subset(args.langs, LANG_ORDER, "langs")
        if args.demo:
            raw = DEMO_PROFILES
        else:
            try:
                with open(args.batch_json, "rb") as fh:
                    blob = fh.read(1048577)
            except OSError as exc:
                raise Refused("cannot read batch json (%s)" % exc.__class__.__name__)
            if len(blob) > 1048576:
                raise Refused("batch json larger than 1 MiB")
            try:
                raw = json.loads(blob.decode("utf-8"))
            except (UnicodeDecodeError, ValueError):
                raise Refused("batch json is not valid UTF-8 JSON")
        profiles = validate_batch(raw)
    except Refused as exc:
        sys.stderr.write("REFUSED: %s\n" % exc)
        return 2
    manifest = build(profiles, args.out_dir, formats, langs)
    total = sum(f["bytes"] for f in manifest["files"])
    sys.stdout.write("OK files=%d bytes=%d profiles=%d\n" % (len(manifest["files"]), total, len(profiles)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
