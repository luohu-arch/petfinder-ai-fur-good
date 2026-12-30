"""v5.6 browser share studio verifier (Item 763; Python 3.9+, stdlib only).

Offline and read-only: no network, no subprocess, no regular expressions, no dynamic code, nothing written.
Checks web/v56_share_studio/ (index.html, app.css, share_studio.js, MANIFEST.json) fail-closed: manifest bytes and
SHA-256, frozen web/v56/* and Item 754 pins, zero DOM/code sinks and timers, zero external URLs/CDNs, zero inline
handlers or styles, zero e-mail/phone-like tokens, honesty labels (MP4_HOLD_PENDING_KOKORO, NEEDS_NATIVE_REVIEW),
HTML/CSS/JS integrity, ASCII/LF/max_col <= 120, and 0 train IDs when --train-csv is given.

Commands (exit 0 GO, 1 HOLD with a JSON report on stdout, 2 refused: stdout empty, one ASCII error line on stderr):
  verify           [--comp-dir <abs dir>] [--train-csv <abs file>]
  simulate-matrix  [--comp-dir <abs dir>]
  redos-bench
There is no --help.
"""

import csv
import gc
import hashlib
import io
import itertools
import json
import os
import stat
import sys
import time

SCHEMA = "petfinder-v56-share-studio/1"
ITEM = 763
KIT = "petfinder-v56-share-studio"
VERSION = "1.0.0"
MP4_HOLD = "MP4_HOLD_PENDING_KOKORO"
NATIVE_REVIEW = "NEEDS_NATIVE_REVIEW"
IDENTITY = "academic"

STUDIO = "web/v56_share_studio"
ASSETS = ("app.css", "index.html", "share_studio.js")
MANIFEST = "MANIFEST.json"
STUDIO_NAMES = tuple(sorted(ASSETS + (MANIFEST,)))
OWN = ("docs/v56_share_studio.md", "scripts/v56_share_studio.py", "tests/test_v56_share_studio.py")
FROZEN = {
    "web/v56/MANIFEST.json": "1dd9ac582f8ad31245c488e06501fa849bde9e20076ae6b880efe2a1981f4513",
    "web/v56/app.css": "c7dda71f5b6bcaabcc1a69214189e1fd65bcea058ad46a3c2fd8c8e0584e3f9e",
    "web/v56/core.js": "9c63d09140d491fa09a668a30003d5264d5ca54961c22e717877bbba013afbad",
    "web/v56/extras.js": "e6a47b4503b60841d5f327b603c0c4eb9c4677e19fbac32c304cb7419af1d275",
    "web/v56/index.html": "48d1a526424b292e79c33432fe1db2233f7233b100185f85ff2456d441274264",
    "web/v56/model_v51.js": "99b4f367d64c806dbdc21c49e96dff90233eb31e942dc7f8033047aaf7c80888",
    "web/v56/triage.js": "00760dd3a8af42a29bad2ff60c285efa47ebc930994e8d6df56394a11dc2293a",
    "scripts/v56_shelter_share_kit.py": "129143c6266b03e90fcd0465dc07ca272468434785efe70b9b2f5b6553a90b63",
}
FROZEN_SIZES = {"web/v56/MANIFEST.json": 823, "web/v56/model_v51.js": 249117}
MODEL_SLICE = (28, 249087, "bf84f90a4bc824d05e155852c7420daefa850ff3cb8451462ad149305fd6a06d")

CAPS = {"index.html": 16384, "app.css": 8192, "share_studio.js": 65536, MANIFEST: 4096}
OWN_CAP = 131072
FROZEN_CAP = 262144
MAX_COL = 120
MAX_PATH = 1024
READ_CHUNK = 1048576
CSV_CAP = 8388608                # train.csv is 6,690,166 B
TRAIN_ID_COUNTS = (5595, 14993)  # RescuerID, PetID: 20,588 IDs

CSP_LINE = ('<meta http-equiv="Content-Security-Policy" content="default-src \'none\'; script-src \'self\'; '
            'style-src \'self\'; img-src \'self\' data: blob:; connect-src \'none\'; font-src \'none\'; '
            'object-src \'none\'; media-src \'none\'; frame-src \'none\'; worker-src \'none\'; manifest-src '
            '\'none\'; base-uri \'none\'; form-action \'none\'">')
SCRIPT_TAG = '<script src="share_studio.js" defer></script>'
LINK_TAG = '<link rel="stylesheet" href="app.css">'
BACK_LINK = '<a href="../v56/index.html">'
HTML_STATUS = ('<p class="status" id="status">Video status: MP4_HOLD_PENDING_KOKORO (no narrated video yet). BM '
               'and ZH copy:\nNEEDS_NATIVE_REVIEW.</p>')
HTML_FINDINGS_CAP = 64
SVG_NS_LITERAL = '"http://www.w3.org/2000/svg"'
JS_FIRST_LINE = '"use strict";'
JS_EXPORT_GUARD = 'if (typeof module !== "undefined" && module.exports) {'
JS_LABEL_LINES = ('const MP4_HOLD = "MP4_HOLD_PENDING_KOKORO";', 'const NATIVE_REVIEW = "NEEDS_NATIVE_REVIEW";')
# Quoted policy literals the JS text rules need (they are data, never URLs it loads).
JS_POLICY_LITERALS = (SVG_NS_LITERAL, '"://"', '"www."', '"http"', '"javascript:"', '"vbscript:"', '"data:"',
                      '"mailto:"', '"file:"', '"ftp:"', '"tel:"', '"sms:"', '"whatsapp:"', '"blob:"')

SINKS = ("innerHTML", "outerHTML", "insertAdjacentHTML", "document.write", "writeln", "eval", "Function(",
         "setTimeout", "setInterval", "setImmediate", "requestIdleCallback", "execScript", "srcdoc", "DOMParser",
         "parseFromString", "createContextualFragment", "import(", "importScripts", "Worker", "location",
         "window.open", "fetch", "XMLHttpRequest", "WebSocket", "EventSource", "sendBeacon", "localStorage",
         "sessionStorage", "indexedDB", "cookie", "postMessage", "document.domain", "javascript:", "vbscript:",
         "setAttribute(\"on", "setAttribute('on", "Reflect", "window[", "globalThis[", "self[", "top[",
         "__proto__", "constructor[", "import ", "require(", "process.", "WebAssembly", "navigator.sendBeacon")
URL_TOKENS = ("://", "http", "www.", "data:", "file:", "ftp:", "mailto:", "tel:", "sms:", "whatsapp:", "blob:",
              "cdn", "googleapis", "unpkg", "jsdelivr", "cloudflare", "gstatic", "\"//", "'//")
CSS_FORBIDDEN = ("url(", "@import", "expression(", "behavior", "-moz-binding", "javascript:", "\\", "@font-face",
                 "@charset", "@namespace", "image-set(", "content:")
HONESTY_TAMPER = ("mp4_ready", "video ready", "video is ready", "narration ready", "narration is ready",
                  "narrated video is ready", "native_reviewed", "native review done", "reviewed by", "kokoro ready",
                  "kokoro_ready", "translation approved")
HTML_TAGS = frozenset(("!doctype", "html", "/html", "head", "/head", "meta", "title", "/title", "link", "script",
                       "/script", "body", "/body", "header", "/header", "h1", "/h1", "h2", "/h2", "p", "/p", "a",
                       "/a", "noscript", "/noscript", "main", "/main", "section", "/section", "form", "/form",
                       "fieldset", "/fieldset", "legend", "/legend", "label", "/label", "input", "select",
                       "/select", "option", "/option", "span", "/span", "div", "/div", "textarea", "/textarea",
                       "ul", "/ul", "button", "/button"))
HTML_IDS = ("f-shelter", "f-pet", "f-agesex", "f-city", "f-goal", "f-campaign", "f-note", "f-cta", "f-format",
            "f-lang", "f-palette", "b-mp4", "b-review", "preview", "findings", "deck", "notice", "btn-svg",
            "btn-png", "btn-copy", "edit-lang", "status")
REQUIRED_HREFS = ("app.css", "../v56/index.html")

_DIGITS = frozenset("0123456789")
_LOWER = frozenset("abcdefghijklmnopqrstuvwxyz")
_PRINTABLE_LF = bytes(range(32, 127)) + b"\n"
_O_RD = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)


class Refusal(Exception):
    """Bad input: exit 2, stdout empty."""


def sha256(b):
    return hashlib.sha256(b).hexdigest()


def dumps(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True)


def _f(code, where, detail=""):
    return {"code": code, "file": where, "detail": detail}


# ------------------------------------------------------------------------------------------------ manifest

def manifest_obj(files):
    """Expected MANIFEST object for a {name: bytes} map holding the three studio assets."""
    return {
        "files": dict((n, {"bytes": len(files[n]), "sha256": sha256(files[n])}) for n in ASSETS),
        "identity": IDENTITY,
        "kit": KIT,
        "translation_status": NATIVE_REVIEW,
        "version": VERSION,
        "video_status": MP4_HOLD,
    }


def manifest_bytes(files):
    """Canonical MANIFEST bytes: sorted keys, indent 1, ASCII, one trailing LF (the web/v56 style)."""
    return (json.dumps(manifest_obj(files), sort_keys=True, indent=1, ensure_ascii=True) + "\n").encode("ascii")


def _pairs(pairs):
    d = {}
    for k, v in pairs:
        if k in d:
            raise ValueError("duplicate key")
        d[k] = v
    return d


def _bad_const(s):
    raise ValueError("non-finite number")


def strict_json(data):
    if type(data) is not bytes or len(data) > CAPS[MANIFEST]:
        raise ValueError("oversize")
    if data.count(b"[") + data.count(b"{") > 64:
        raise ValueError("too many containers")
    return json.loads(data.decode("ascii"), object_pairs_hook=_pairs, parse_constant=_bad_const)


# ------------------------------------------------------------------------------------------------ text scans

def _count_tokens(text, tokens):
    return [t for t in tokens if t in text]


def hygiene(name, data, allow_long=()):
    """ASCII, LF only, no TAB/NUL/CR/other control byte, exactly one trailing LF, every line <= 120 columns (except
    the exact lines in allow_long). Linear, C-level passes only."""
    if not data.isascii():
        return [_f("HYGIENE", name, "non-ASCII byte")]
    out = []
    if data.translate(None, _PRINTABLE_LF):
        out.append(_f("HYGIENE", name, "control, CR, TAB or NUL byte"))
    if not data.endswith(b"\n") or data.endswith(b"\n\n"):
        out.append(_f("HYGIENE", name, "must end with exactly one LF"))
    lines = data.decode("ascii").split("\n")
    if max(map(len, lines)) > MAX_COL and any(len(x) > MAX_COL and x not in allow_long for x in lines):
        out.append(_f("HYGIENE", name, "line over 120 columns"))
    return out


def _digit_run(text, limit=7):
    """True when text has `limit` or more digits in a run that only spaces and dashes break (phones, IDs)."""
    run = 0
    for c in text:
        if c in _DIGITS:
            run += 1
            if run >= limit:
                return True
        elif c != " " and c != "-":
            run = 0
    return False


def _handler_assign(text):
    """True for a '.on<letters> =' property assignment (an event-handler sink). Linear."""
    i = text.find(".on")
    n = len(text)
    while i >= 0:
        j = i + 3
        while j < n and text[j] in _LOWER:
            j += 1
        if j > i + 3:
            k = j
            while k < n and text[k] == " ":
                k += 1
            if k < n and text[k] == "=" and text[k + 1:k + 2] != "=":
                return True
        i = text.find(".on", i + 1)
    return False


def scan_html(text):
    """Tag-level checks of index.html. Linear: every '<' is matched with the next '>' once."""
    out = []
    lower = text.lower()
    if not text.startswith("<!DOCTYPE html>\n<html lang=\"en\">\n<head>\n<meta charset=\"utf-8\">\n"):
        out.append(_f("HTML_STRUCTURE", "index.html", "doctype/html/head/charset prologue"))
    for tag, cnt in (("<html", 1), ("</html>", 1), ("<head>", 1), ("</head>", 1), ("<body>", 1), ("</body>", 1),
                     ("<script", 1), ("</script", 1), ("<link", 1), ("http-equiv", 1), ("<title>", 1)):
        if lower.count(tag) != cnt:
            out.append(_f("HTML_STRUCTURE", "index.html", "%s x%d" % (tag, lower.count(tag))))
    if text.count(CSP_LINE) != 1:
        out.append(_f("HTML_CSP", "index.html", "CSP meta line must match web/v56 exactly once"))
    if text.count(SCRIPT_TAG) != 1 or text.count(LINK_TAG) != 1:
        out.append(_f("HTML_STRUCTURE", "index.html", "script/style sheet tag"))
    order = [lower.find(t) for t in ("<head>", "http-equiv", "<link", "<script", "</head>", "<body>", "</body>")]
    if -1 in order or order != sorted(order):
        out.append(_f("HTML_STRUCTURE", "index.html", "head/CSP/link/script/body order"))
    if text.count(HTML_STATUS) != 1:
        out.append(_f("HONESTY", "index.html", "status line with both labels"))
    if text.count(BACK_LINK) != 1:
        out.append(_f("BACK_LINK", "index.html", "one link back to ../v56/index.html"))
    if "<!--" in text:
        out.append(_f("HTML_STRUCTURE", "index.html", "comment"))
    ids = set()
    i = text.find("<")
    n = len(text)
    while i >= 0:
        j = text.find(">", i + 1)
        if j < 0:
            out.append(_f("HTML_STRUCTURE", "index.html", "unclosed tag"))
            break
        body = text[i + 1:j]
        if "<" in body:
            out.append(_f("HTML_STRUCTURE", "index.html", "nested <"))
        parts = body.replace("\n", " ").split(" ")
        name = parts[0].lower().rstrip("/")
        if name not in HTML_TAGS:
            out.append(_f("HTML_TAG", "index.html", name[:24]))
        for p in parts[1:]:
            key = p.split("=", 1)[0].lower()
            val = p.split("=", 1)[1] if "=" in p else ""
            if key.startswith("on"):
                out.append(_f("INLINE_HANDLER", "index.html", key[:24]))
            elif key in ("style", "srcdoc", "formaction", "action", "background", "poster", "xlink:href"):
                out.append(_f("INLINE_STYLE" if key == "style" else "HTML_ATTR", "index.html", key))
            elif key == "href" and val.strip('"') not in REQUIRED_HREFS:
                out.append(_f("EXTERNAL_URL", "index.html", "href " + val[:40]))
            elif key == "src" and val.strip('"') != "share_studio.js":
                out.append(_f("EXTERNAL_URL", "index.html", "src " + val[:40]))
            elif key == "id":
                ids.add(val.strip('"'))
        if len(out) >= HTML_FINDINGS_CAP:
            out.append(_f("HTML_STRUCTURE", "index.html", "too many findings"))
            break
        i = text.find("<", j + 1)
        if i >= n:
            break
    missing = [x for x in HTML_IDS if x not in ids]
    if missing:
        out.append(_f("HTML_IDS", "index.html", ",".join(missing)[:120]))
    return out


def scan_css(text):
    out = []
    low = text.lower()
    for t in _count_tokens(low, CSS_FORBIDDEN):
        out.append(_f("CSS_FORBIDDEN", "app.css", t))
    if low.count("@") != low.count("@media"):
        out.append(_f("CSS_FORBIDDEN", "app.css", "at-rule other than @media"))
    if text.count("{") != text.count("}"):
        out.append(_f("CSS_SYNTAX", "app.css", "unbalanced braces"))
    if ":focus-visible" not in text or "@media" not in text:
        out.append(_f("CSS_SYNTAX", "app.css", "focus-visible and @media rules required"))
    if "/*" in text:
        out.append(_f("CSS_SYNTAX", "app.css", "comment"))
    return out


def scan_js(text):
    out = []
    if text.split("\n", 1)[0] != JS_FIRST_LINE:
        out.append(_f("JS_INTEGRITY", "share_studio.js", "first line must be \"use strict\";"))
    if text.count(JS_EXPORT_GUARD) != 1 or text.count("module.exports = api;") != 1:
        out.append(_f("JS_INTEGRITY", "share_studio.js", "guarded CommonJS export"))
    for need in ("createElementNS(", ".textContent = ", "addEventListener(", "URL.createObjectURL(",
                 "URL.revokeObjectURL(url);", "toBlob(", "function serializeSvg(", "function esc("):
        if need not in text:
            out.append(_f("JS_INTEGRITY", "share_studio.js", "missing " + need))
    if text.count("URL.createObjectURL(") != text.count("URL.revokeObjectURL("):
        out.append(_f("JS_INTEGRITY", "share_studio.js", "every object URL must be revoked"))
    if text.count("createElement(\"script\")") or text.count("createElement('script')"):
        out.append(_f("XSS_SINK", "share_studio.js", "script element"))
    for line in JS_LABEL_LINES:
        if text.count(line) != 1:
            out.append(_f("HONESTY", "share_studio.js", "label constant " + line[6:22]))
    if _handler_assign(text):
        out.append(_f("XSS_SINK", "share_studio.js", ".on* handler property"))
    return out


def scan_common(name, text, web, honesty=True):
    """Sinks, URLs, PII and honesty for one studio asset (web=True) or own file (web=False)."""
    out = []
    view = text
    if name == "share_studio.js":
        for lit in JS_POLICY_LITERALS:
            view = view.replace(lit, '""')
    elif name == "index.html":
        view = view.replace(CSP_LINE, "")
    if web:
        for t in _count_tokens(view, SINKS):
            out.append(_f("XSS_SINK", name, t))
        low = view.lower()
        for t in _count_tokens(low, URL_TOKENS):
            out.append(_f("EXTERNAL_URL", name, t))
        at = text.count("@") - (text.count("@media") if name == "app.css" else 0)
        if at or "\uff20" in text:
            out.append(_f("PII_EMAIL", name, "at sign"))
        if _digit_run(text):
            out.append(_f("PII_NUMBER", name, "7+ digit run"))
    if honesty:
        low = text.lower()
        for t in _count_tokens(low, HONESTY_TAMPER):
            out.append(_f("HONESTY", name, "claim: " + t))
    return out


# ------------------------------------------------------------------------------------------------ train IDs

def _slices(text, ln):
    return map(text.__getitem__, map(slice, range(len(text) - ln + 1), range(ln, len(text) + 1)))


def _prefix_filter(by_len):
    if not by_len:
        return 0, frozenset()
    m = min(by_len)
    return m, frozenset(i[:m] for group in by_len.values() for i in group)


def build_ids(resc, pets):
    """Casefolded ID table {"by_len": {len: set}, "pf": (m, prefixes), "n": count}. Refusal on bad input."""
    for seq in (resc, pets):
        if type(seq) not in (list, tuple, set, frozenset) or not all(type(i) is str and i for i in seq):
            raise Refusal("build_ids needs collections of non-empty str")
    allids = set(i.casefold() for i in resc)
    allids.update(i.casefold() for i in pets)
    by_len = {}
    for i in allids:
        by_len.setdefault(len(i), set()).add(i)
    return {"by_len": by_len, "pf": _prefix_filter(by_len), "n": len(set(resc) | set(pets))}


def ids_ok(ids):
    if type(ids) is not dict or sorted(ids) != ["by_len", "n", "pf"] or type(ids["n"]) is not int:
        return False
    bl, pf = ids["by_len"], ids["pf"]
    if type(bl) is not dict or type(pf) is not tuple or len(pf) != 2 or type(pf[1]) is not frozenset:
        return False
    if not all(type(k) is int and k > 0 and type(v) is set for k, v in bl.items()):
        return False
    return pf[0] == (min(bl) if bl else 0) and bool(pf[1]) == bool(bl)


def id_hits(text, ids):
    """Casefolded windows of text that are train IDs (one C-level prefix pass, then each length at those starts)."""
    if type(text) is not str or not ids_ok(ids):
        raise Refusal("id_hits needs a str and a table from build_ids")
    m, prefixes = ids["pf"]
    t = text.casefold()
    if not prefixes or len(t) < m:
        return 0
    starts = itertools.compress(range(len(t) - m + 1), map(prefixes.__contains__, _slices(t, m)))
    n = 0
    for i in starts:
        for ln, group in ids["by_len"].items():
            if t[i:i + ln] in group:
                n += 1
    return n


# ------------------------------------------------------------------------------------------------ verify

def verify_files(files, ids=None):
    """Pure check of a {relpath: bytes} map (studio files under STUDIO/, FROZEN and OWN paths). -> findings."""
    if type(files) is not dict or not all(type(k) is str and type(v) is bytes for k, v in files.items()):
        raise Refusal("verify_files needs a {str: bytes} map")
    if ids is not None and not ids_ok(ids):
        raise Refusal("verify_files needs an ID table from build_ids")
    out = []
    for rel, digest in sorted(FROZEN.items()):
        b = files.get(rel)
        if b is None:
            out.append(_f("FROZEN_DRIFT", rel, "missing"))
        elif len(b) > FROZEN_CAP or sha256(b) != digest or (rel in FROZEN_SIZES and len(b) != FROZEN_SIZES[rel]):
            out.append(_f("FROZEN_DRIFT", rel, "sha256/size"))
    m = files.get("web/v56/model_v51.js")
    if m is not None and sha256(m[MODEL_SLICE[0]:MODEL_SLICE[0] + MODEL_SLICE[1]]) != MODEL_SLICE[2]:
        out.append(_f("FROZEN_DRIFT", "web/v56/model_v51.js", "inner slice"))
    studio = {}
    for n in STUDIO_NAMES:
        b = files.get(STUDIO + "/" + n)
        if b is None:
            out.append(_f("STUDIO_LISTING", n, "missing"))
        elif len(b) > CAPS[n]:
            out.append(_f("FILE_OVERSIZE", n))
        else:
            studio[n] = b
    extra = sorted(k for k in files if k.startswith(STUDIO + "/") and k[len(STUDIO) + 1:] not in STUDIO_NAMES)
    for k in extra:
        out.append(_f("STUDIO_LISTING", k[len(STUDIO) + 1:][:60], "extra"))
    if len(studio) == len(STUDIO_NAMES):
        try:
            man = strict_json(studio[MANIFEST])
        except (ValueError, UnicodeDecodeError, RecursionError):
            out.append(_f("MANIFEST_MALFORMED", MANIFEST))
        else:
            exp = manifest_obj(studio)
            if man != exp or type(man.get("version")) is not str:
                out.append(_f("MANIFEST_MISMATCH", MANIFEST, "object"))
            elif studio[MANIFEST] != manifest_bytes(studio):
                out.append(_f("MANIFEST_MISMATCH", MANIFEST, "bytes not canonical"))
    texts = {}
    for n, b in sorted(studio.items()):
        allow = (CSP_LINE,) if n == "index.html" else ()
        h = hygiene(n, b, allow)
        out.extend(h)
        if b.isascii():
            texts[n] = b.decode("ascii")
    for rel in OWN:
        b = files.get(rel)
        if b is None:
            out.append(_f("OWN_MISSING", rel))
        elif len(b) > OWN_CAP:
            out.append(_f("FILE_OVERSIZE", rel))
        else:
            out.extend(hygiene(rel, b))
            if b.isascii():
                texts[rel] = b.decode("ascii")
                out.extend(scan_common(rel, texts[rel], False, rel.startswith("docs/")))
    for n in ASSETS:
        if n in texts:
            out.extend(scan_common(n, texts[n], True))
    if "index.html" in texts:
        out.extend(scan_html(texts["index.html"]))
        for lab in (MP4_HOLD, NATIVE_REVIEW):
            if lab not in texts["index.html"]:
                out.append(_f("HONESTY", "index.html", "missing " + lab))
    if "app.css" in texts:
        out.extend(scan_css(texts["app.css"]))
    if "share_studio.js" in texts:
        out.extend(scan_js(texts["share_studio.js"]))
    hits = 0
    if ids is not None:
        for name, t in sorted(texts.items()):
            h = id_hits(t, ids)
            if h:
                out.append(_f("TRAIN_ID_LEAK", name, "%d window(s)" % h))
                hits += h
    out.sort(key=lambda x: (x["code"], x["file"], x["detail"]))
    return out


def codes(findings):
    return sorted(set(f["code"] for f in findings))


def report(findings, files, ids):
    studio = dict((n, files[STUDIO + "/" + n]) for n in STUDIO_NAMES if STUDIO + "/" + n in files)
    rep = {
        "command": "verify", "schema": SCHEMA, "item": ITEM, "identity": IDENTITY,
        "status": "SHARE_STUDIO_GO" if not findings else "SHARE_STUDIO_HOLD",
        "findings": findings, "codes": codes(findings),
        "files": dict((n, {"bytes": len(b), "sha256": sha256(b)}) for n, b in sorted(studio.items())),
        "frozen_pins": len(FROZEN), "video_status": MP4_HOLD, "translation_status": NATIVE_REVIEW,
        "train_ids_checked": ids["n"] if ids is not None else 0,
        "train_id_hits": sum(int(f["detail"].split(" ")[0]) for f in findings if f["code"] == "TRAIN_ID_LEAK"),
    }
    rep["digest"] = sha256(dumps(rep).encode("ascii"))
    return rep


# ------------------------------------------------------------------------------------------------ file system

def check_path(p, flag):
    if type(p) is not str or not p:
        raise Refusal("%s must be a non-empty path" % flag)
    if len(p) > MAX_PATH:
        raise Refusal("%s is too long" % flag)
    if not p.isascii() or not p.isprintable():
        raise Refusal("%s must be printable ASCII" % flag)
    if p[0] != "/" or p == "/":
        raise Refusal("%s must be an absolute path below /" % flag)
    for part in p[1:].split("/"):
        if part in ("", ".", ".."):
            raise Refusal("%s must be normalised" % flag)
    return p


def _listing_has(parent, name):
    try:
        with os.scandir(parent) as it:
            for n, e in enumerate(it):
                if e.name == name:
                    return True
                if n >= 65536:
                    return None
    except OSError:
        return None
    return False


def real_components_ok(p):
    """Every component exists, is not a symlink, non-leaves are directories, and each has the exact listed case."""
    cur = ""
    parts = p[1:].split("/")
    for idx, part in enumerate(parts):
        parent = cur or "/"
        cur = cur + "/" + part
        st = os.lstat(cur)
        if stat.S_ISLNK(st.st_mode):
            raise OSError("symlink component")
        if idx < len(parts) - 1 and not stat.S_ISDIR(st.st_mode):
            raise OSError("non-directory component")
        if _listing_has(parent, part) is False:
            raise OSError("wrong case")


def _read_capped(fd, cap):
    parts = []
    got = 0
    while got <= cap:
        b = os.read(fd, min(READ_CHUNK, cap + 1 - got))
        if not b:
            break
        parts.append(b)
        got += len(b)
    return b"".join(parts)


def open_regular(p, flag, cap):
    check_path(p, flag)
    try:
        real_components_ok(p)
        fd = os.open(p, _O_RD)
    except OSError:
        raise Refusal("%s must be an existing readable regular file without symlinks" % flag) from None
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode) or st.st_nlink != 1 or st.st_size > cap:
            raise Refusal("%s must be a regular one-link file within its size cap" % flag)
    except BaseException:
        os.close(fd)
        raise
    return fd


def read_file(p, flag, cap):
    fd = open_regular(p, flag, cap)
    try:
        data = _read_capped(fd, cap)
    except OSError:
        raise Refusal("%s is unreadable" % flag) from None
    finally:
        os.close(fd)
    if len(data) > cap:
        raise Refusal("%s is over its size cap" % flag)
    return data


def _read_member(comp, rel, cap, out, files):
    p = comp + "/" + rel
    try:
        real_components_ok(p)
        fd = os.open(p, _O_RD)
    except OSError:
        out.append(_f("FILE_UNSAFE", rel, "missing, symlinked or wrong case"))
        return
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode) or st.st_nlink != 1:
            out.append(_f("FILE_UNSAFE", rel, "not a regular one-link file"))
            return
        if st.st_size > cap:
            out.append(_f("FILE_OVERSIZE", rel))
            return
        data = _read_capped(fd, cap)
    except OSError:
        out.append(_f("FILE_UNSAFE", rel, "unreadable"))
        return
    finally:
        os.close(fd)
    if len(data) > cap:
        out.append(_f("FILE_OVERSIZE", rel))
        return
    files[rel] = data


def read_tree(comp):
    """-> (fs findings, files). The studio directory must hold exactly the four studio files."""
    check_path(comp, "--comp-dir")
    try:
        real_components_ok(comp)
        if not stat.S_ISDIR(os.lstat(comp).st_mode):
            raise OSError("not a directory")
    except OSError:
        raise Refusal("--comp-dir must be an existing real directory") from None
    out, files = [], {}
    sd = comp + "/" + STUDIO
    try:
        real_components_ok(sd)
        names = sorted(os.listdir(sd))
    except OSError:
        out.append(_f("STUDIO_LISTING", STUDIO, "studio directory missing or unsafe"))
        names = []
    for n in names:
        if n not in STUDIO_NAMES:
            out.append(_f("STUDIO_LISTING", n[:60].encode("ascii", "replace").decode("ascii"), "extra"))
    for n in STUDIO_NAMES:
        if n in names:
            _read_member(comp, STUDIO + "/" + n, CAPS[n], out, files)
    for rel in sorted(FROZEN):
        _read_member(comp, rel, FROZEN_CAP, out, files)
    for rel in OWN:
        _read_member(comp, rel, OWN_CAP, out, files)
    return out, files


def verify_tree(comp, ids=None):
    fs, files = read_tree(comp)
    findings = fs + verify_files(files, ids)
    seen, uniq = set(), []
    for f in sorted(findings, key=lambda x: (x["code"], x["file"], x["detail"])):
        k = (f["code"], f["file"], f["detail"])
        if k not in seen:
            seen.add(k)
            uniq.append(f)
    return report(uniq, files, ids)


def load_train_ids(path, counts=TRAIN_ID_COUNTS):
    """RescuerID + PetID sets from a train.csv (O_NOFOLLOW|O_NONBLOCK regular one-link file)."""
    fd = open_regular(path, "--train-csv", CSV_CAP)
    resc, pets = set(), set()
    try:
        with io.TextIOWrapper(os.fdopen(fd, "rb", closefd=True), encoding="utf-8", newline="") as t:
            fd = None
            limit = csv.field_size_limit(1048576)
            try:
                rows = csv.reader(t)
                head = next(rows, None)
                if type(head) is not list or "RescuerID" not in head or "PetID" not in head:
                    raise Refusal("--train-csv: RescuerID/PetID missing")
                ri, pi = head.index("RescuerID"), head.index("PetID")
                need = max(ri, pi)
                for r in rows:
                    if len(r) <= need:
                        raise Refusal("--train-csv: short row")
                    resc.add(r[ri].strip())
                    pets.add(r[pi].strip())
            finally:
                csv.field_size_limit(limit)
    except (csv.Error, UnicodeDecodeError, ValueError):
        raise Refusal("--train-csv is not valid UTF-8 CSV") from None
    finally:
        if fd is not None:
            os.close(fd)
    resc.discard("")
    pets.discard("")
    if (len(resc), len(pets)) != tuple(counts):
        raise Refusal("--train-csv: unexpected ID counts")
    return build_ids(resc, pets)


def default_comp():
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


# ------------------------------------------------------------------------------------------------ matrix

def _edit(files, rel, old, new):
    b = files[rel]
    if old.encode("ascii") not in b:
        raise AssertionError("anchor missing: " + old[:40])
    out = dict(files)
    out[rel] = b.replace(old.encode("ascii"), new.encode("ascii"), 1)
    return out


def _reseal(files):
    """Recompute MANIFEST after an asset edit, so only the tampered gate fires."""
    studio = dict((n, files[STUDIO + "/" + n]) for n in ASSETS)
    out = dict(files)
    out[STUDIO + "/" + MANIFEST] = manifest_bytes(studio)
    return out


def _js(files, old, new):
    return _reseal(_edit(files, STUDIO + "/share_studio.js", old, new))


def _html(files, old, new):
    return _reseal(_edit(files, STUDIO + "/index.html", old, new))


def _css(files, old, new):
    return _reseal(_edit(files, STUDIO + "/app.css", old, new))


def _set(files, rel, data):
    out = dict(files)
    out[rel] = data
    return out


def _drop(files, rel):
    out = dict(files)
    out.pop(rel, None)
    return out


ANCHOR_JS = "    const svg = doc.createElementNS(SVG_NS, \"svg\");\n"
ANCHOR_HTML = "<h1>AI Fur Good v5.6 share studio</h1>\n"
ANCHOR_CSS = "body { margin: 0; }\n"
SYN_IDS = ("qz" + "x" * 7, "qzrescuer" + "y" * 23)


def scenarios():
    """(name, mutate(files) -> files, expected code list). Deterministic; synthetic only."""
    j, h, c = ANCHOR_JS, ANCHOR_HTML, ANCHOR_CSS
    sj = STUDIO + "/share_studio.js"
    man = STUDIO + "/" + MANIFEST
    return [
        ("baseline_go", lambda f: f, []),
        ("js_innerhtml", lambda f: _js(f, j, j + "    svg.innerHTML = \"x\";\n"), ["XSS_SINK"]),
        ("js_outerhtml", lambda f: _js(f, j, j + "    svg.outerHTML = \"x\";\n"), ["XSS_SINK"]),
        ("js_insert_adjacent", lambda f: _js(f, j, j + "    svg.insertAdjacentHTML(\"x\", \"y\");\n"), ["XSS_SINK"]),
        ("js_document_write", lambda f: _js(f, j, j + "    document.write(\"x\");\n"), ["XSS_SINK"]),
        ("js_eval", lambda f: _js(f, j, j + "    eval(\"1\");\n"), ["XSS_SINK"]),
        ("js_new_function", lambda f: _js(f, j, j + "    new Function(\"1\");\n"), ["XSS_SINK"]),
        ("js_settimeout_string", lambda f: _js(f, j, j + "    setTimeout(\"x()\", 1);\n"), ["XSS_SINK"]),
        ("js_setinterval", lambda f: _js(f, j, j + "    setInterval(go, 1);\n"), ["XSS_SINK"]),
        ("js_javascript_uri", lambda f: _js(f, j, j + "    const u = \"java\" + \"script:\" + \"javascript:x\";\n"),
         ["XSS_SINK"]),
        ("js_onclick_property", lambda f: _js(f, j, j + "    svg.onclick = go;\n"), ["XSS_SINK"]),
        ("js_setattribute_on", lambda f: _js(f, j, j + "    svg.setAttribute(\"onload\", \"x\");\n"), ["XSS_SINK"]),
        ("js_fetch", lambda f: _js(f, j, j + "    fetch(\"a.json\");\n"), ["XSS_SINK"]),
        ("js_storage", lambda f: _js(f, j, j + "    localStorage.x = 1;\n"), ["XSS_SINK"]),
        ("js_script_element", lambda f: _js(f, j, j + "    doc.createElement(\"script\");\n"), ["XSS_SINK"]),
        ("js_cdn_url", lambda f: _js(f, j, j + "    const u = \"https://cdn.example.net/x.js\";\n"),
         ["EXTERNAL_URL"]),
        ("js_protocol_relative", lambda f: _js(f, j, j + "    const u = \"//unpkg.com/x\";\n"), ["EXTERNAL_URL"]),
        ("js_email", lambda f: _js(f, j, j + "    const e = \"pet\" + \"\\u0040\" + \"x\"; // a" + chr(64) + "b\n"),
         ["PII_EMAIL"]),
        ("js_phone", lambda f: _js(f, j, j + "    const p = \"012-3456789\";\n"), ["PII_NUMBER"]),
        ("js_honesty_label_tamper", lambda f: _js(f, "const MP4_HOLD = \"MP4_HOLD_PENDING_KOKORO\";",
                                                  "const MP4_HOLD = \"MP4_READY\";"), ["HONESTY"]),
        ("js_review_label_tamper", lambda f: _js(f, "const NATIVE_REVIEW = \"NEEDS_NATIVE_REVIEW\";",
                                                 "const NATIVE_REVIEW = \"NATIVE_REVIEWED\";"), ["HONESTY"]),
        ("js_no_strict", lambda f: _js(f, "\"use strict\";\n", "// loose\n"), ["JS_INTEGRITY"]),
        ("js_unguarded_export", lambda f: _js(f, "if (typeof module !== \"undefined\" && module.exports) {",
                                              "if (true) {"), ["JS_INTEGRITY"]),
        ("js_no_revoke", lambda f: _js(f, "URL.revokeObjectURL(url);", "void url;"), ["JS_INTEGRITY"]),
        ("js_non_ascii", lambda f: _reseal(_set(f, sj, f[sj].replace(b"Milo", "Mil\u00f6".encode("utf-8"), 1))),
         ["HYGIENE"]),
        ("js_crlf", lambda f: _js(f, j, j.replace("\n", "\r\n")), ["HYGIENE"]),
        ("js_long_line", lambda f: _js(f, j, j + "    // " + "x" * 130 + "\n"), ["HYGIENE"]),
        ("html_inline_handler", lambda f: _html(f, h, "<h1 onclick=\"go()\">AI Fur Good v5.6 share studio</h1>\n"),
         ["INLINE_HANDLER"]),
        ("html_inline_handler_upper", lambda f: _html(f, h, "<h1 ONMOUSEOVER=\"go()\">AI Fur Good</h1>\n"),
         ["INLINE_HANDLER"]),
        ("html_inline_style", lambda f: _html(f, h, "<h1 style=\"color:red\">AI Fur Good</h1>\n"), ["INLINE_STYLE"]),
        ("html_cdn_script", lambda f: _html(f, h, h + "<p><img src=\"https://cdn.example.net/a.png\"></p>\n"),
         ["EXTERNAL_URL", "HTML_TAG"]),
        ("html_iframe", lambda f: _html(f, h, h + "<iframe></iframe>\n"), ["HTML_TAG"]),
        ("html_csp_drift", lambda f: _html(f, "script-src 'self';", "script-src 'self' 'unsafe-inline';"),
         ["EXTERNAL_URL", "HTML_CSP", "HYGIENE"]),
        ("html_status_label_removed", lambda f: _html(f, "MP4_HOLD_PENDING_KOKORO (no", "VIDEO_PENDING (no"),
         ["HONESTY"]),
        ("html_back_link_removed", lambda f: _html(f, "<a href=\"../v56/index.html\">", "<a href=\"app.css\">"),
         ["BACK_LINK"]),
        ("html_all_labels_removed", lambda f: _html(_html(_html(f, "MP4_HOLD_PENDING_KOKORO (no", "VIDEO (no"),
                                                          "Show MP4_HOLD_PENDING_KOKORO", "Show video"),
                                                    "NEEDS_NATIVE_REVIEW.</p>", "pending.</p>"), ["HONESTY"]),
        ("html_claim_ready", lambda f: _html(f, h, h + "<p>Narration ready for judges.</p>\n"), ["HONESTY"]),
        ("html_comment", lambda f: _html(f, h, h + "<!-- x -->\n"), ["HTML_STRUCTURE", "HTML_TAG"]),
        ("css_import", lambda f: _css(f, c, "@import \"x.css\";\n" + c), ["CSS_FORBIDDEN", "PII_EMAIL", "XSS_SINK"]),
        ("css_remote_url", lambda f: _css(f, c, "body { background: url(http://x.test/a.png); }\n"),
         ["CSS_FORBIDDEN", "EXTERNAL_URL"]),
        ("css_font_face", lambda f: _css(f, c, c + "@font-face { font-family: x; }\n"), ["CSS_FORBIDDEN", "PII_EMAIL"]),
        ("manifest_drift", lambda f: _set(f, man, f[man].replace(b"academic", b"commercial")), ["MANIFEST_MISMATCH"]),
        ("manifest_unsealed_asset", lambda f: _edit(f, sj, "// PetFinder", "// Petfinder"), ["MANIFEST_MISMATCH"]),
        ("manifest_malformed", lambda f: _set(f, man, b"{\"a\":1,\"a\":2}\n"), ["MANIFEST_MALFORMED"]),
        ("manifest_nan", lambda f: _set(f, man, b"{\"a\":NaN}\n"), ["MANIFEST_MALFORMED"]),
        ("frozen_v56_manifest_drift", lambda f: _set(f, "web/v56/MANIFEST.json",
                                                     f["web/v56/MANIFEST.json"] + b" "), ["FROZEN_DRIFT"]),
        ("frozen_model_drift", lambda f: _set(f, "web/v56/model_v51.js",
                                              f["web/v56/model_v51.js"][:-2] + b";;"), ["FROZEN_DRIFT"]),
        ("frozen_share_kit_missing", lambda f: _drop(f, "scripts/v56_shelter_share_kit.py"), ["FROZEN_DRIFT"]),
        ("studio_file_missing", lambda f: _drop(f, STUDIO + "/app.css"), ["STUDIO_LISTING"]),
        ("studio_extra_file", lambda f: _set(f, STUDIO + "/evil.js", b"x\n"), ["STUDIO_LISTING"]),
        ("own_doc_missing", lambda f: _drop(f, "docs/v56_share_studio.md"), ["OWN_MISSING"]),
        ("own_doc_claim", lambda f: _set(f, "docs/v56_share_studio.md",
                                         f["docs/v56_share_studio.md"] + b"Video is ready.\n"), ["HONESTY"]),
        ("train_id_leak_js", lambda f: _js(f, j, j + "    const k = \"" + SYN_IDS[0] + "\";\n"), ["TRAIN_ID_LEAK"]),
        ("train_id_leak_upper", lambda f: _html(f, h, h + "<p>" + SYN_IDS[1].upper() + "</p>\n"),
         ["TRAIN_ID_LEAK"]),
    ]


def simulate_matrix(comp=None):
    comp = comp or default_comp()
    fs, files = read_tree(comp)
    if fs:
        return {"command": "simulate-matrix", "schema": SCHEMA, "item": ITEM, "status": "MATRIX_HOLD",
                "detail": "tree not clean", "codes": codes(fs)}, 1
    ids = build_ids([SYN_IDS[1]], [SYN_IDS[0]])
    rows, bad = [], 0
    for name, mut, want in scenarios():
        try:
            got = codes(verify_files(mut(files), ids))
        except AssertionError:
            got = ["ANCHOR_MISSING"]
        ok = got == sorted(want)
        bad += not ok
        rows.append({"scenario": name, "want": sorted(want), "got": got, "ok": ok})
    rep = {"command": "simulate-matrix", "schema": SCHEMA, "item": ITEM, "scenarios": len(rows), "failed": bad,
           "status": "MATRIX_GO" if not bad else "MATRIX_HOLD", "rows": rows}
    rep["digest"] = sha256(dumps(rep).encode("ascii"))
    return rep, (0 if not bad else 1)


# ------------------------------------------------------------------------------------------------ redos bench

def _time(fn):
    t = time.perf_counter()
    fn()
    return (time.perf_counter() - t) * 1000.0


K256 = 262144


def _probes():
    """Each probe runs at the size cap its scanner can ever see (CAPS / OWN_CAP are enforced before scanning)."""
    ids = build_ids(["qz" + "r" * 30], ["qz" + "p" * 7])
    h, c, j, o = CAPS["index.html"], CAPS["app.css"], CAPS["share_studio.js"], OWN_CAP
    return [
        ("html_lt_flood", lambda: "<" * h, scan_html),
        ("html_lt_gt_flood", lambda: "<a " * (h // 3) + ">", scan_html),
        ("html_onattr_flood", lambda: "<p" + " on=x" * (h // 5) + ">", scan_html),
        ("html_many_tags", lambda: "<p>" * (h // 3), scan_html),
        ("html_many_bad_tags", lambda: "<x>" * (h // 3), scan_html),
        ("css_brace_flood", lambda: "{" * c, scan_css),
        ("css_at_flood", lambda: "@" * c, scan_css),
        ("js_dot_on_flood", lambda: ".on" * (j // 3), _handler_assign),
        ("js_dot_onx_flood", lambda: ".onabc " * (j // 7), _handler_assign),
        ("js_scan_flood", lambda: "a" * j, scan_js),
        ("common_sink_flood", lambda: "innerHTM" * (j // 8), lambda t: scan_common("share_studio.js", t, True)),
        ("common_url_flood", lambda: "htt:/" * (j // 5), lambda t: scan_common("index.html", t, True)),
        ("own_honesty_flood", lambda: "reviewed b" * (o // 10), lambda t: scan_common("docs/x.md", t, False)),
        ("digit_run_flood", lambda: "123456x" * (j // 7), _digit_run),
        ("digit_dash_flood", lambda: "1-2-3-4-5-6x" * (j // 12), _digit_run),
        ("hygiene_newline_flood", lambda: b"\n" * o, lambda b: hygiene("x", b)),
        ("hygiene_long_line", lambda: b"x" * o + b"\n", lambda b: hygiene("x", b)),
        ("hygiene_long_lines", lambda: (b"x" * 121 + b"\n") * (o // 122), lambda b: hygiene("x", b)),
        ("hygiene_control_flood", lambda: b"\x01" * o, lambda b: hygiene("x", b)),
        ("hygiene_non_ascii_flood", lambda: b"\xff" * o, lambda b: hygiene("x", b)),
        ("manifest_nesting", lambda: b"[" * 4096, _safe_json),
        ("manifest_oversize", lambda: b" " * K256, _safe_json),
        ("id_prefix_flood", lambda: "qz" * (o // 2), lambda t: id_hits(t, ids)),
        ("id_near_miss_flood", lambda: ("qz" + "p" * 6 + "x") * (o // 9), lambda t: id_hits(t, ids)),
        ("id_hit_flood", lambda: ("qz" + "p" * 7) * (o // 9), lambda t: id_hits(t, ids)),
    ]


def _safe_json(b):
    try:
        strict_json(b)
    except (ValueError, UnicodeDecodeError, RecursionError):
        return None
    return None


def redos_bench(limit_ms=25.0):
    rows = []
    was = gc.isenabled()
    try:
        for name, build, run in _probes():
            data = build()
            gc.enable()
            on = _time(lambda: run(data))
            gc.disable()
            off = _time(lambda: run(data))
            rows.append({"probe": name, "ms": round(max(on, off), 3)})
            del data
    finally:
        if was:
            gc.enable()
        else:
            gc.disable()
    worst = max(r["ms"] for r in rows)
    ok = worst <= limit_ms
    rep = {"command": "redos-bench", "schema": SCHEMA, "item": ITEM, "status": "REDOS_OK" if ok else "REDOS_HOLD",
           "probes": len(rows), "limit_ms": limit_ms, "worst_ms": worst, "rows": rows,
           "python": "%d.%d.%d" % sys.version_info[:3]}
    return rep, (0 if ok else 1)


# ------------------------------------------------------------------------------------------------ CLI

COMMANDS = {
    "verify": ((), ("--comp-dir", "--train-csv")),
    "simulate-matrix": ((), ("--comp-dir",)),
    "redos-bench": ((), ()),
}


def parse_args(argv):
    if type(argv) is not list or any(type(a) is not str for a in argv):
        raise Refusal("arguments must be strings")
    if not argv:
        raise Refusal("missing command")
    if "--help" in argv or "-h" in argv:
        raise Refusal("there is no --help; see the module docstring")
    cmd = argv[0]
    if cmd not in COMMANDS:
        raise Refusal("unknown command")
    req, opt = COMMANDS[cmd]
    rest = argv[1:]
    if len(rest) % 2:
        raise Refusal("every flag needs exactly one value")
    got = {}
    for i in range(0, len(rest), 2):
        f, v = rest[i], rest[i + 1]
        if f not in req and f not in opt:
            raise Refusal("unknown flag")
        if f in got:
            raise Refusal("duplicate flag")
        if not v:
            raise Refusal("empty value")
        got[f] = v
    for f in req:
        if f not in got:
            raise Refusal("missing required flag")
    return cmd, got


def _safe(s):
    return "".join(ch if " " <= ch <= "~" else "?" for ch in s)[:200]


def run_cli(argv, out=None, err=None):
    out = out or sys.stdout
    err = err or sys.stderr
    try:
        cmd, a = parse_args(argv)
        if cmd == "verify":
            comp = check_path(a.get("--comp-dir", default_comp()), "--comp-dir")
            ids = load_train_ids(a["--train-csv"]) if "--train-csv" in a else None
            rep = verify_tree(comp, ids)
            rc = 0 if rep["status"] == "SHARE_STUDIO_GO" else 1
        elif cmd == "simulate-matrix":
            rep, rc = simulate_matrix(check_path(a.get("--comp-dir", default_comp()), "--comp-dir"))
        else:
            rep, rc = redos_bench()
        text = dumps(rep)
    except Refusal as e:
        err.write("error: %s\n" % _safe(str(e)))
        return 2
    except (OSError, ValueError, TypeError, ArithmeticError, RecursionError, MemoryError) as e:
        err.write("error: refused (%s)\n" % type(e).__name__)
        return 2
    out.write(text + "\n")
    return rc


if __name__ == "__main__":
    sys.exit(run_cli(sys.argv[1:]))
