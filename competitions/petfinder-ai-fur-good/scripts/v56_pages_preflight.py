"""v5.6 unified Pages portal pre-publish verifier (Item 768; Python 3.9+, stdlib only).

Offline and read-only: no network, no subprocess, no regular expressions, no dynamic code, nothing written.
Checks, fail-closed, that the three v5.6 static pages are consistent before a GitHub Pages publish:
  web/v56_portal/        index.html, app.css, MANIFEST.json (this item; zero JavaScript)
  web/v56/               frozen shelter workflow (MANIFEST.json 1dd9ac582f8a, model_v51.js slice bf84f90a4bc8)
  web/v56_share_studio/  frozen share studio (MANIFEST.json b8631d3ac1ef)
Gates: frozen pins, manifest bytes and SHA-256 for all three directories, exact directory listings, exact-case
relative links that resolve to listed files, strict CSP / zero JavaScript / zero inline handlers or styles / zero
external URLs or CDNs, ASCII/LF/max_col <= 120, zero e-mail/phone/payment tokens, no commercial identity handle,
honesty labels (MP4_HOLD_PENDING_KOKORO, NEEDS_NATIVE_REVIEW) and a v5.2.2 demo claim backed by the frozen launch
card, and 0 train IDs when --train-csv is given. Paths must be absolute and normalised; symlinks, wrong-case names,
non-regular files and hard links are refused, and every open uses O_NOFOLLOW | O_NONBLOCK (FIFO-safe).

Commands (exit 0 GO, 1 HOLD with a JSON report on stdout, 2 refused: stdout empty, one ASCII error line on stderr):
  verify           [--root <abs competition dir>] [--train-csv <abs file>]
  simulate-matrix  [--root <abs competition dir>]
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

SCHEMA = "petfinder-v56-pages-preflight/1"
ITEM = 768
KIT = "petfinder-v56-portal"
VERSION = "1.0.0"
MP4_HOLD = "MP4_HOLD_PENDING_KOKORO"
NATIVE_REVIEW = "NEEDS_NATIVE_REVIEW"
IDENTITY = "academic"

PORTAL = "web/v56_portal"
ASSETS = ("app.css", "index.html")
MANIFEST = "MANIFEST.json"
PORTAL_NAMES = tuple(sorted(ASSETS + (MANIFEST,)))
OWN = ("docs/v56_pages_preflight.md", "scripts/v56_pages_preflight.py", "tests/test_v56_pages_preflight.py")

FROZEN = {
    "web/v56/MANIFEST.json": "1dd9ac582f8ad31245c488e06501fa849bde9e20076ae6b880efe2a1981f4513",
    "web/v56/app.css": "c7dda71f5b6bcaabcc1a69214189e1fd65bcea058ad46a3c2fd8c8e0584e3f9e",
    "web/v56/core.js": "9c63d09140d491fa09a668a30003d5264d5ca54961c22e717877bbba013afbad",
    "web/v56/extras.js": "e6a47b4503b60841d5f327b603c0c4eb9c4677e19fbac32c304cb7419af1d275",
    "web/v56/index.html": "48d1a526424b292e79c33432fe1db2233f7233b100185f85ff2456d441274264",
    "web/v56/model_v51.js": "99b4f367d64c806dbdc21c49e96dff90233eb31e942dc7f8033047aaf7c80888",
    "web/v56/triage.js": "00760dd3a8af42a29bad2ff60c285efa47ebc930994e8d6df56394a11dc2293a",
    "web/v56_share_studio/MANIFEST.json": "b8631d3ac1ef23089e0dbb15148f73ebe7c89d1c8a5089601a4cdc874845f6eb",
    "web/v56_share_studio/app.css": "fdfda8fa5ab0ba11f74ac9a4ffa7e5a5a50f154ea056076be34329bc4c08a3b2",
    "web/v56_share_studio/index.html": "9dcf9db98fa8aa4311811836b5250575bd9ace52a8773b20de9e4a454b2cacf0",
    "web/v56_share_studio/share_studio.js": "6fcf6a898ac15d077f6329bb77956072ab2dc22581c06d750dae4d66960b70f5",
    "scripts/v56_share_studio.py": "3c5a1be3ce09bf919d37c0341c9cf7deea8ce856065c5c5e93059aba6213560c",
    "scripts/v56_shelter_share_kit.py": "129143c6266b03e90fcd0465dc07ca272468434785efe70b9b2f5b6553a90b63",
    "docs/v521_launch_card.md": "93194a758c44ffd2199618b65f90d23a3a9ea3cf0607f1284fd04e9c4b02bf23",
    "docs/v56_writeup_submission_pack.md": "00d6eecdaf795144ae8e2ef852925409ee80ca0beb79a1f71e42348ea976d3b9",
}
FROZEN_SIZES = {"web/v56/MANIFEST.json": 823, "web/v56/model_v51.js": 249117,
                "web/v56_share_studio/MANIFEST.json": 558}
MODEL_SLICE = (28, 249087, "bf84f90a4bc824d05e155852c7420daefa850ff3cb8451462ad149305fd6a06d")
# Directories published next to the portal: {dir: names the directory must list exactly}.
SITE_DIRS = {
    "web/v56": ("MANIFEST.json", "app.css", "core.js", "extras.js", "index.html", "model_v51.js", "triage.js"),
    "web/v56_share_studio": ("MANIFEST.json", "app.css", "index.html", "share_studio.js"),
    PORTAL: PORTAL_NAMES,
}
SUB_STATUS = {"web/v56_share_studio": {"video_status": MP4_HOLD, "translation_status": NATIVE_REVIEW}}
LAUNCH_CARD = "docs/v521_launch_card.md"
DEMO_SHA12 = "8e29b8774057"
DEMO_FACTS = ("v5.2.2", DEMO_SHA12, "172.5 s", "Kokoro-82M", LAUNCH_CARD)
LINKS = ("../v56/index.html", "../v56_share_studio/index.html")
HREFS = ("app.css",) + LINKS

CAPS = {"index.html": 16384, "app.css": 8192, MANIFEST: 4096}
OWN_CAP = 131072
FROZEN_CAP = 262144
MAX_COL = 120
MAX_PATH = 1024
MAX_LISTING = 4096
READ_CHUNK = 1048576
CSV_CAP = 8388608                # train.csv is 6,690,166 B
TRAIN_ID_COUNTS = (5595, 14993)  # RescuerID, PetID: 20,588 IDs
SYN_IDS = ("qz" + "p" * 7, "qz" + "r" * 30)

CSP = "default-src 'none'; style-src 'self'; img-src 'self' data:; form-action 'none'; base-uri 'none'"
CSP_LINE = '<meta http-equiv="Content-Security-Policy" content="' + CSP + '">'
DOCTYPE = "<!DOCTYPE html>\n"
HTML_TAGS = frozenset(("html", "head", "meta", "title", "link", "body", "header", "main", "section", "h1", "h2",
                       "p", "ol", "li", "a", "dl", "dt", "dd", "code"))
VOID_TAGS = frozenset(("meta", "link"))
HTML_ATTRS = frozenset(("lang", "charset", "http-equiv", "content", "name", "href", "rel", "class", "id",
                        "aria-labelledby"))
ENTITIES = ("&amp;", "&lt;", "&gt;", "&quot;")
URL_TOKENS = ("://", "//", "http", "www.", "data:", "file:", "ftp:", "mailto:", "tel:", "sms:", "whatsapp:",
              "blob:", "javascript", "vbscript", "youtu.be", "youtube.com", "cdn", "googleapis", "unpkg",
              "jsdelivr", "cloudflare", ".com/", ".net/", ".org/", ".io/", ".my/")
PAYMENT_TOKENS = ("paypal", "duitnow", "touchngo", "touch 'n go", "grabpay", "venmo", "cashapp", "iban",
                  "bank account", "credit card", "donate now", "pay now")
COMMERCIAL_HANDLES = ("uhoulux"[::-1],)
_COMPACT_DROP = " -._'/,:;+()\n\"`"
HONESTY_TAMPER = ("mp4_ready", "video ready", "video is ready", "now on youtube", "watch the v5.6 video",
                  "narration ready", "native reviewed", "natively reviewed", "review complete",
                  "translation approved", "translations approved", "real donation", "live payment",
                  "verified shelter")
CSS_FORBIDDEN = ("url(", "import", "expression", "behavior", "binding", "javascript", "\\", "font-face", "<", ">",
                 "//", "http", "src", "content:", "attr(", "var(")
AT_SIGN = chr(0x40)
AT_REFS = ("&" "#64", "&" "#x40", "&" "#0", "&" "#x0", "%" "40")

_PRINTABLE_LF = bytes(range(32, 127)) + b"\n"
_HEX = frozenset("0123456789abcdef")
_O_RD = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
# Phone scan alphabet: digits -> "0", phone separators -> "s", letters -> "a", everything else -> " ".
_PHONE_MAP = dict((c, "0") for c in range(48, 58))
_PHONE_MAP.update((c, "s") for c in b" -.()+")
_PHONE_MAP.update((c, "a") for c in range(65, 91))
_PHONE_MAP.update((c, "a") for c in range(97, 123))
_PHONE_TABLE = "".join(_PHONE_MAP.get(c, " ") for c in range(128))
PHONE_DIGITS = 9


class Refusal(Exception):
    """Bad input: exit 2, stdout empty."""


def sha256(b):
    return hashlib.sha256(b).hexdigest()


def dumps(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True)


def _f(code, where, detail=""):
    return {"code": code, "file": where, "detail": detail}


# ------------------------------------------------------------------------------------------------ manifests

def manifest_obj(files):
    """Expected portal MANIFEST object for a {name: bytes} map holding the two portal assets."""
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


def _entries_ok(man, names, files, prefix):
    """man["files"] lists exactly names with the exact byte length and SHA-256 of files[prefix + name]."""
    if type(man) is not dict or type(man.get("files")) is not dict or sorted(man["files"]) != sorted(names):
        return False
    for n in names:
        e, b = man["files"][n], files.get(prefix + n)
        if b is None or type(e) is not dict or sorted(e) != ["bytes", "sha256"]:
            return False
        if type(e["bytes"]) is not int or e["bytes"] != len(b) or e["sha256"] != sha256(b):
            return False
    return True


def check_site_manifests(files):
    """The frozen web/v56 and share studio manifests must describe the published bytes exactly."""
    out = []
    for d in ("web/v56", "web/v56_share_studio"):
        rel = d + "/" + MANIFEST
        b = files.get(rel)
        if b is None:
            continue
        names = tuple(n for n in SITE_DIRS[d] if n != MANIFEST)
        try:
            man = strict_json(b)
        except (ValueError, UnicodeDecodeError, RecursionError):
            out.append(_f("SITE_MANIFEST", rel, "malformed"))
            continue
        if not _entries_ok(man, names, files, d + "/"):
            out.append(_f("SITE_MANIFEST", rel, "entries do not match the published files"))
        for k, v in sorted(SUB_STATUS.get(d, {}).items()):
            if man.get(k) != v:
                out.append(_f("SITE_MANIFEST", rel, "missing " + v))
    return out


# ------------------------------------------------------------------------------------------------ text scans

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


def compact(low):
    return low.translate(dict.fromkeys(map(ord, _COMPACT_DROP)))


def phone_like(text):
    """True when a run of >= 9 digits joined only by phone separators (space - . ( ) +) stands free of letters
    on both sides. Digits glued to a letter (hex digests such as 8e29b8774057) never count. Linear."""
    t = (text if text.isascii() else text.encode("ascii", "replace").decode("ascii")).translate(_PHONE_TABLE)
    if t.count("0") < PHONE_DIGITS:
        return False
    for chunk in t.split(" "):
        if chunk.count("0") < PHONE_DIGITS:
            continue
        pieces = chunk.split("a")
        last = len(pieces) - 1
        for i, piece in enumerate(pieces):
            if piece.count("0") < PHONE_DIGITS:
                continue
            if i > 0:
                cut = piece.find("s")
                piece = piece[cut:] if cut >= 0 else ""
            if i < last:
                cut = piece.rfind("s")
                piece = piece[:cut + 1] if cut >= 0 else ""
            if piece.count("0") >= PHONE_DIGITS and _longest_group(piece) >= PHONE_DIGITS:
                return True
    return False


def _longest_group(piece):
    """Digits in the piece once single separators are dropped; a doubled separator ends the group."""
    best = 0
    for grp in piece.replace("ss", " ").split(" "):
        best = max(best, grp.count("0"))
    return best


def scan_common(name, text, web):
    """PII, identity, payment and honesty-tamper gates shared by portal and own files."""
    out = []
    low = text.lower()
    if AT_SIGN in text or any(r in low for r in AT_REFS):
        out.append(_f("PII", name, "at sign or encoded at sign"))
    if phone_like(text):
        out.append(_f("PII", name, "phone-like digit run"))
    if any(h in compact(low) for h in COMMERCIAL_HANDLES):
        out.append(_f("IDENTITY_LEAK", name, "commercial identity handle"))
    if web:
        hit = [t for t in PAYMENT_TOKENS if t in low]
        if hit:
            out.append(_f("PAYMENT", name, hit[0]))
        hit = [t for t in HONESTY_TAMPER if t in low]
        if hit:
            out.append(_f("HONESTY", name, "tamper phrase " + hit[0]))
    return out


# ------------------------------------------------------------------------------------------------ HTML

def _parse_attrs(rest, name, out, seen):
    """rest is the tag body after its name: ( ' ' attr '="' value '"' )*; a self-closing '/' is not allowed.
    -> [(attr, value)] or None after recording one HTML_SYNTAX finding. One left-to-right pass: every find() is
    bounded by the next delimiter, so the whole tag body is read O(1) times."""
    attrs = []
    i, n = 0, len(rest)
    why = None
    while i < n:
        if rest[i] != " " or i + 1 >= n or rest[i + 1] == " ":
            why = "attribute spacing"
            break
        j = rest.find("=", i + 1)
        if j < 0 or rest.find(" ", i + 1, j) >= 0:
            why = "attribute without a quoted value"
            break
        if j + 1 >= n or rest[j + 1] != '"':
            why = "unquoted value"
            break
        k = rest.find('"', j + 2)
        if k < 0:
            why = "unterminated value"
            break
        attrs.append((rest[i + 1:j].lower(), rest[j + 2:k]))
        i = k + 1
    if why is None:
        return attrs
    detail = "<%s> %s" % (_safe(name[:24]), why)
    if ("HTML_SYNTAX", detail) not in seen:
        seen.add(("HTML_SYNTAX", detail))
        out.append(_f("HTML_SYNTAX", "index.html", detail))
    return None


def scan_html(text):
    """Whitelist parse of the portal page: known tags and attributes only, no handlers, no styles, no scripts,
    exact CSP, exact relative links. Linear: every '<' is visited once and each tag body is scanned once."""
    if len(text) > CAPS["index.html"]:
        return [_f("FILE_OVERSIZE", "index.html", "scan refused over the size cap")]
    out = []
    if not text.startswith(DOCTYPE):
        out.append(_f("HTML_SYNTAX", "index.html", "must start with <!DOCTYPE html>"))
        body_from = 0
    else:
        body_from = len(DOCTYPE)
    if text.count("<!") != (1 if body_from else 0):
        out.append(_f("HTML_TAG", "index.html", "comment, CDATA or extra doctype"))
    if text.count(CSP_LINE) != 1 or text.count("Content-Security-Policy") != 1:
        out.append(_f("CSP", "index.html", "exact CSP meta line missing or repeated"))
    amp = text.count("&")
    if amp != sum(text.count(e) for e in ENTITIES):
        out.append(_f("HTML_ENTITY", "index.html", "character reference other than amp/lt/gt/quot"))
    hrefs = []
    tags = 0
    seen = set()

    def add(code, detail):
        if (code, detail) not in seen:
            seen.add((code, detail))
            out.append(_f(code, "index.html", detail))

    n = len(text)
    i = text.find("<", body_from)
    while i >= 0:
        nxt = text.find("<", i + 1)
        stop = nxt if nxt >= 0 else n
        j = text.find(">", i + 1, stop)
        if j < 0:
            add("HTML_SYNTAX", "unterminated tag or '<' inside a tag")
            i = nxt
            continue
        body = text[i + 1:j]
        tags += 1
        closing = body.startswith("/")
        if closing:
            body = body[1:]
        sp = body.find(" ")
        name = (body if sp < 0 else body[:sp]).lower()
        if name not in HTML_TAGS:
            add("HTML_TAG", "<%s>" % _safe(name[:24]))
        elif closing and (sp >= 0 or name in VOID_TAGS):
            add("HTML_SYNTAX", "</%s> with attributes or void" % name)
        elif not closing:
            attrs = _parse_attrs(body[len(name):], name, out, seen)
            for attr, val in attrs or ():
                if attr.startswith("on"):
                    add("HTML_HANDLER", "<%s %s>" % (name, _safe(attr[:24])))
                elif attr not in HTML_ATTRS:
                    add("HTML_ATTR", "<%s %s>" % (name, _safe(attr[:24])))
                elif attr == "href":
                    if name not in ("a", "link") or val not in HREFS:
                        add("HTML_HREF", _safe(val[:60]))
                    hrefs.append(val)
                if ">" in val or "\\" in val:
                    add("HTML_SYNTAX", "markup inside an attribute value")
        i = nxt
    if tags > 2048:
        out.append(_f("HTML_SYNTAX", "index.html", "too many tags"))
    if hrefs.count("app.css") != 1:
        out.append(_f("HTML_LINKS", "index.html", "stylesheet link must appear exactly once"))
    for ln in LINKS:
        if hrefs.count(ln) != 1:
            out.append(_f("HTML_LINKS", "index.html", "%s must appear exactly once" % ln))
    low = text.replace(CSP_LINE, "", 1).lower()
    hit = [t for t in URL_TOKENS if t in low]
    if hit:
        out.append(_f("URL", "index.html", hit[0]))
    return out


def code_values(text):
    """Contents of every <code>...</code> span, in order (one pass)."""
    vals = []
    i = text.find("<code>")
    while i >= 0:
        j = text.find("</code>", i + 6)
        if j < 0:
            break
        vals.append(text[i + 6:j])
        i = text.find("<code>", j + 7)
    return vals


def honesty(html, card):
    """Labels present, demo facts present and backed by the frozen launch card, every 12-hex code span backed."""
    out = []
    for lab in (MP4_HOLD, NATIVE_REVIEW):
        if html.count(lab) < 1:
            out.append(_f("HONESTY", "index.html", "missing " + lab))
    for fact in DEMO_FACTS:
        if fact not in html:
            out.append(_f("HONESTY", "index.html", "missing demo fact " + fact))
        elif card is not None and fact != LAUNCH_CARD and fact not in card:
            out.append(_f("HONESTY", "index.html", "demo fact not in launch card " + fact))
    for v in code_values(html):
        if len(v) == 12 and set(v) <= _HEX:
            if v != MODEL_SLICE[2][:12] and (card is None or v not in card):
                out.append(_f("HONESTY", "index.html", "unbacked hash " + v))
    return out


# ------------------------------------------------------------------------------------------------ CSS

def scan_css(text):
    if len(text) > CAPS["app.css"]:
        return [_f("FILE_OVERSIZE", "app.css", "scan refused over the size cap")]
    out = []
    low = text.lower()
    body = low
    if "/*" in low:
        out.append(_f("CSS", "app.css", "comments are not allowed"))
    hit = [t for t in CSS_FORBIDDEN if t in body]
    if hit:
        out.append(_f("CSS", "app.css", "forbidden token " + hit[0]))
    if AT_SIGN in body:
        out.append(_f("CSS", "app.css", "at-rule"))
    depth = 0
    bad = False
    for ch in body.translate(dict.fromkeys(c for c in range(128) if chr(c) not in "{}")):
        depth += 1 if ch == "{" else -1
        if depth < 0 or depth > 2:
            bad = True
            break
    if bad or depth:
        out.append(_f("CSS", "app.css", "unbalanced or too deep braces"))
    return out


# ------------------------------------------------------------------------------------------------ train IDs

def _slices(text, ln):
    return map(text.__getitem__, map(slice, range(len(text) - ln + 1), range(ln, len(text) + 1)))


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
    m = min(by_len) if by_len else 0
    pf = frozenset(i[:m] for group in by_len.values() for i in group)
    return {"by_len": by_len, "pf": (m, pf), "n": len(set(resc) | set(pets))}


def ids_ok(ids):
    if type(ids) is not dict or sorted(ids) != ["by_len", "n", "pf"] or type(ids["n"]) is not int or ids["n"] < 0:
        return False
    bl, pf = ids["by_len"], ids["pf"]
    if type(bl) is not dict or type(pf) is not tuple or len(pf) != 2 or type(pf[1]) is not frozenset:
        return False
    if type(pf[0]) is not int or not all(type(k) is int and k > 0 and type(v) is set for k, v in bl.items()):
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

def _norm_link(href):
    """Resolve a portal-relative link to a competition-relative path (only ../<dir>/<file> is accepted)."""
    parts = href.split("/")
    if len(parts) != 3 or parts[0] != ".." or "" in parts or "." in parts[1:] or ".." in parts[1:]:
        return None
    return "web/" + parts[1] + "/" + parts[2]


def verify_files(files, ids=None):
    """Pure check of a {relpath: bytes} map (portal, the two site directories, frozen and own paths) -> findings."""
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
    out.extend(check_site_manifests(files))
    for d, names in sorted(SITE_DIRS.items()):
        for k in sorted(files):
            if k.startswith(d + "/") and k[len(d) + 1:] not in names:
                out.append(_f("SITE_LISTING", _safe(k[:80]), "extra"))
    portal = {}
    for n in PORTAL_NAMES:
        b = files.get(PORTAL + "/" + n)
        if b is None:
            out.append(_f("SITE_LISTING", PORTAL + "/" + n, "missing"))
        elif len(b) > CAPS[n]:
            out.append(_f("FILE_OVERSIZE", PORTAL + "/" + n))
        else:
            portal[n] = b
    if len(portal) == len(PORTAL_NAMES):
        try:
            man = strict_json(portal[MANIFEST])
        except (ValueError, UnicodeDecodeError, RecursionError):
            out.append(_f("MANIFEST_MALFORMED", MANIFEST))
        else:
            if man != manifest_obj(portal):
                out.append(_f("MANIFEST_MISMATCH", MANIFEST, "object"))
            elif portal[MANIFEST] != manifest_bytes(portal):
                out.append(_f("MANIFEST_MISMATCH", MANIFEST, "bytes not canonical"))
    texts = {}
    for n, b in sorted(portal.items()):
        out.extend(hygiene(n, b, (CSP_LINE,) if n == "index.html" else ()))
        texts[n] = b.decode("ascii", "replace")
    for rel in OWN:
        b = files.get(rel)
        if b is None:
            out.append(_f("OWN_MISSING", rel))
        elif len(b) > OWN_CAP:
            out.append(_f("FILE_OVERSIZE", rel))
        else:
            out.extend(hygiene(rel, b))
            texts[rel] = b.decode("ascii", "replace")
            out.extend(scan_common(rel, texts[rel], False))
    doc = texts.get(OWN[0])
    if doc is not None:
        for lab in (MP4_HOLD, NATIVE_REVIEW, "v5.2.2"):
            if lab not in doc:
                out.append(_f("HONESTY", OWN[0], "missing " + lab))
    if MANIFEST in texts:
        out.extend(scan_common(MANIFEST, texts[MANIFEST], True))
    if "app.css" in texts:
        out.extend(scan_common("app.css", texts["app.css"], True))
        out.extend(scan_css(texts["app.css"]))
    if "index.html" in texts:
        html = texts["index.html"]
        out.extend(scan_common("index.html", html, True))
        out.extend(scan_html(html))
        card = files.get(LAUNCH_CARD)
        out.extend(honesty(html, card.decode("ascii", "replace") if card is not None else None))
        for ln in LINKS:
            target = _norm_link(ln)
            if ln in html and (target is None or target not in files):
                out.append(_f("LINK_TARGET", "index.html", ln))
    if ids is not None:
        for name, t in sorted(texts.items()):
            h = id_hits(t, ids)
            if h:
                out.append(_f("TRAIN_ID_LEAK", name, "%d window(s)" % h))
    return _uniq(out)


def _uniq(findings):
    seen, uniq = set(), []
    for f in sorted(findings, key=lambda x: (x["code"], x["file"], x["detail"])):
        k = (f["code"], f["file"], f["detail"])
        if k not in seen:
            seen.add(k)
            uniq.append(f)
    return uniq


def codes(findings):
    return sorted(set(f["code"] for f in findings))


def report(findings, files, ids):
    portal = dict((n, files[PORTAL + "/" + n]) for n in PORTAL_NAMES if PORTAL + "/" + n in files)
    rep = {
        "command": "verify", "schema": SCHEMA, "item": ITEM, "identity": IDENTITY,
        "status": "PAGES_PREFLIGHT_GO" if not findings else "PAGES_PREFLIGHT_HOLD",
        "findings": findings, "codes": codes(findings),
        "portal_files": dict((n, {"bytes": len(b), "sha256": sha256(b)}) for n, b in sorted(portal.items())),
        "frozen_pins": len(FROZEN), "model_slice": MODEL_SLICE[2][:12], "links": list(LINKS),
        "site_dirs": sorted(SITE_DIRS), "video_status": MP4_HOLD, "translation_status": NATIVE_REVIEW,
        "demo_reference": {"release": "v5.2.2", "mp4_sha12": DEMO_SHA12, "source": LAUNCH_CARD,
                           "link_in_repo": False},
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


def listing(d):
    """Exact names in directory d (None when unreadable or larger than MAX_LISTING)."""
    names = []
    try:
        with os.scandir(d) as it:
            for e in it:
                names.append(e.name)
                if len(names) > MAX_LISTING:
                    return None
    except OSError:
        return None
    return names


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
        names = listing(parent)
        if names is not None and part not in names:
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


def _read_member(root, rel, cap, out, files):
    p = root + "/" + rel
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


def read_tree(root):
    """-> (fs findings, files). Each published directory must list exactly its expected names (exact case)."""
    check_path(root, "--root")
    try:
        real_components_ok(root)
        if not stat.S_ISDIR(os.lstat(root).st_mode):
            raise OSError("not a directory")
    except OSError:
        raise Refusal("--root must be an existing real directory") from None
    out, files = [], {}
    for d, want in sorted(SITE_DIRS.items()):
        try:
            real_components_ok(root + "/" + d)
            if not stat.S_ISDIR(os.lstat(root + "/" + d).st_mode):
                raise OSError("not a directory")
            names = listing(root + "/" + d)
            if names is None:
                raise OSError("unlistable")
        except OSError:
            out.append(_f("SITE_LISTING", d, "directory missing or unsafe"))
            continue
        for n in sorted(names):
            if n not in want:
                out.append(_f("SITE_LISTING", d + "/" + _safe(n[:60]), "extra"))
        for n in want:
            if n not in names:
                out.append(_f("SITE_LISTING", d + "/" + n, "missing or wrong case"))
            else:
                cap = CAPS[n] if d == PORTAL else FROZEN_CAP
                _read_member(root, d + "/" + n, cap, out, files)
    for rel in sorted(FROZEN):
        if rel not in files and not any(rel.startswith(d + "/") for d in SITE_DIRS):
            _read_member(root, rel, FROZEN_CAP, out, files)
    for rel in OWN:
        _read_member(root, rel, OWN_CAP, out, files)
    return out, files


def verify_tree(root, ids=None):
    fs, files = read_tree(root)
    return report(_uniq(fs + verify_files(files, ids)), files, ids)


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


def default_root():
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


# ------------------------------------------------------------------------------------------------ matrix

def _edit(files, rel, old, new):
    b = files[rel]
    if old.encode("ascii") not in b:
        raise AssertionError("anchor missing: " + old[:40])
    out = dict(files)
    out[rel] = b.replace(old.encode("ascii"), new.encode("latin-1"), 1)
    return out


def _reseal(files):
    portal = dict((n, files[PORTAL + "/" + n]) for n in ASSETS if PORTAL + "/" + n in files)
    if len(portal) != len(ASSETS):
        return files
    out = dict(files)
    out[PORTAL + "/" + MANIFEST] = manifest_bytes(portal)
    return out


def _html(old, new):
    return lambda fs: _reseal(_edit(fs, PORTAL + "/index.html", old, new))


def _css(old, new):
    return lambda fs: _reseal(_edit(fs, PORTAL + "/app.css", old, new))


def _drop(rel):
    def mut(fs):
        out = dict(fs)
        del out[rel]
        return out
    return mut


def _set(rel, data):
    def mut(fs):
        out = dict(fs)
        out[rel] = data
        return out
    return mut


def _flip(rel, at):
    def mut(fs):
        b = bytearray(fs[rel])
        b[at] = ord("0") if b[at] != ord("0") else ord("1")
        out = dict(fs)
        out[rel] = bytes(b)
        return out
    return mut


ANCHOR_BODY = "<main class=\"layout\">"
ANCHOR_LINK = "<a href=\"../v56_share_studio/index.html\">"


def scenarios():
    s, h, c = PORTAL + "/", "index.html", "app.css"
    return [
        ("baseline", lambda fs: fs, []),
        ("frozen_v56_index_edit", _flip("web/v56/index.html", 100), ["FROZEN_DRIFT", "SITE_MANIFEST"]),
        ("frozen_model_slice_edit", _flip("web/v56/model_v51.js", 5000), ["FROZEN_DRIFT", "SITE_MANIFEST"]),
        ("frozen_studio_manifest_edit", _flip("web/v56_share_studio/MANIFEST.json", 20),
         ["FROZEN_DRIFT", "SITE_MANIFEST"]),
        ("frozen_studio_js_edit", _flip("web/v56_share_studio/share_studio.js", 400),
         ["FROZEN_DRIFT", "SITE_MANIFEST"]),
        ("frozen_launch_card_edit", _flip(LAUNCH_CARD, 10), ["FROZEN_DRIFT"]),
        ("frozen_script_missing", _drop("scripts/v56_share_studio.py"), ["FROZEN_DRIFT"]),
        ("link_target_missing", _drop("web/v56_share_studio/index.html"),
         ["FROZEN_DRIFT", "LINK_TARGET", "SITE_MANIFEST"]),
        ("portal_css_missing", _drop(s + c), ["SITE_LISTING"]),
        ("portal_extra_file", _set(s + "extra.js", b"x\n"), ["SITE_LISTING"]),
        ("site_extra_file", _set("web/v56/extra.html", b"x\n"), ["SITE_LISTING"]),
        ("manifest_stale", lambda fs: _edit(fs, s + h, "Start here", "Begin here"), ["MANIFEST_MISMATCH"]),
        ("manifest_not_canonical", lambda fs: _edit(fs, s + MANIFEST, "\n}", " \n}"), ["MANIFEST_MISMATCH"]),
        ("manifest_duplicate_key", lambda fs: _edit(fs, s + MANIFEST, "{\n", "{\n \"kit\": \"x\",\n"),
         ["MANIFEST_MALFORMED"]),
        ("manifest_label_dropped", lambda fs: _edit(fs, s + MANIFEST, MP4_HOLD, "MP4_READY"),
         ["HONESTY", "MANIFEST_MISMATCH"]),
        ("script_tag", _html(ANCHOR_BODY, ANCHOR_BODY + "<script>x</script>"), ["HTML_TAG"]),
        ("script_src_tag", _html(ANCHOR_BODY, ANCHOR_BODY + "<script src=\"a.js\"></script>"),
         ["HTML_TAG"]),
        ("style_tag", _html(ANCHOR_BODY, ANCHOR_BODY + "<style>p{}</style>"), ["HTML_TAG"]),
        ("iframe_tag", _html(ANCHOR_BODY, ANCHOR_BODY + "<iframe></iframe>"), ["HTML_TAG"]),
        ("img_tag", _html(ANCHOR_BODY, ANCHOR_BODY + "<img>"), ["HTML_TAG"]),
        ("html_comment", _html(ANCHOR_BODY, ANCHOR_BODY + "<!-- x -->"), ["HTML_TAG"]),
        ("inline_handler", _html("<main class=\"layout\"", "<main onclick=\"x\" class=\"layout\""),
         ["HTML_HANDLER"]),
        ("inline_handler_upper", _html("<main class=\"layout\"", "<main ONLOAD=\"x\" class=\"layout\""),
         ["HTML_HANDLER"]),
        ("style_attr", _html("<main class=\"layout\"", "<main style=\"color:red\" class=\"layout\""), ["HTML_ATTR"]),
        ("unquoted_attr", _html("<main class=\"layout\"", "<main class=layout"), ["HTML_SYNTAX"]),
        ("external_href", _html(ANCHOR_LINK, "<a href=\"https://example.org/\">"),
         ["HTML_HREF", "HTML_LINKS", "URL"]),
        ("protocol_relative_href", _html(ANCHOR_LINK, "<a href=\"//cdn.example/x\">"),
         ["HTML_HREF", "HTML_LINKS", "URL"]),
        ("wrong_case_link", _html(ANCHOR_LINK, "<a href=\"../V56_share_studio/index.html\">"),
         ["HTML_HREF", "HTML_LINKS"]),
        ("traversal_link", _html(ANCHOR_LINK, "<a href=\"../../v56_share_studio/index.html\">"),
         ["HTML_HREF", "HTML_LINKS"]),
        ("csp_weakened", _html("default-src 'none'; style-src", "default-src *; style-src"),
         ["CSP", "HYGIENE", "URL"]),
        ("csp_removed", _html(CSP_LINE + "\n", ""), ["CSP"]),
        ("csp_duplicate", _html(CSP_LINE, CSP_LINE + "\n" + CSP_LINE), ["CSP", "URL"]),
        ("mp4_label_removed", _html("<code>" + MP4_HOLD + "</code>", "<code>MP4</code>"), ["HONESTY"]),
        ("native_label_removed", _html("<code>" + NATIVE_REVIEW + "</code>", "<code>OK</code>"), ["HONESTY"]),
        ("tamper_video_ready", _html("there is no narrated", "the video is ready, no"), ["HONESTY"]),
        ("unbacked_demo_hash", _html(DEMO_SHA12, "8e29b8774058"), ["HONESTY"]),
        ("unbacked_code_hash", _html("<code>bf84f90a4bc8</code>", "<code>0123456789ab</code>"), ["HONESTY"]),
        ("demo_duration_changed", _html("172.5 s", "175.0 s"), ["HONESTY"]),
        ("at_sign", _html("Privacy</h2>", "Privacy " + AT_SIGN + "x</h2>"), ["PII"]),
        ("encoded_at_sign", _html("Privacy</h2>", "Privacy &" "#64;x</h2>"), ["HTML_ENTITY", "PII"]),
        ("phone_number", _html("Privacy</h2>", "Privacy +60 12" "-345 6789</h2>"), ["PII"]),
        ("commercial_handle", _html("Privacy</h2>", "Privacy " + COMMERCIAL_HANDLES[0][:2] + "-"
                                    + COMMERCIAL_HANDLES[0][2:] + "</h2>"), ["IDENTITY_LEAK"]),
        ("payment_token", _html("Privacy</h2>", "Privacy PayPal</h2>"), ["PAYMENT"]),
        ("bare_url_text", _html("Privacy</h2>", "Privacy www.example</h2>"), ["URL"]),
        ("css_url", _css("body { margin: 0; }", "body { margin: 0; background: url(x.png); }"), ["CSS"]),
        ("css_import", _css("body { margin: 0; }", "body { margin: 0; }\n.x { color: red; } import"), ["CSS"]),
        ("css_font_face", _css("body { margin: 0; }", "body { margin: 0; }\n" + AT_SIGN + "font-face { x: y; }"),
         ["CSS", "PII"]),
        ("css_unbalanced", _css("body { margin: 0; }", "body { margin: 0; "), ["CSS"]),
        ("non_ascii_html", _html("Privacy</h2>", "Privacy \xe9</h2>"), ["HYGIENE"]),
        ("crlf_html", _html("<body>\n", "<body>\r\n"), ["HYGIENE"]),
        ("long_line_css", _css("body { margin: 0; }", "body { margin: 0; " + "x" * 130 + ": 0; }"),
         ["HYGIENE"]),
        ("train_id_html", _html("Privacy</h2>", "Privacy " + SYN_IDS[0] + "</h2>"), ["TRAIN_ID_LEAK"]),
        ("own_doc_missing", _drop(OWN[0]), ["OWN_MISSING"]),
    ]


def simulate_matrix(root=None):
    root = root or default_root()
    fs, files = read_tree(root)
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

K256 = 262144


def _probes():
    """Each probe runs at (or far beyond) the size cap its scanner can ever see."""
    ids = build_ids([SYN_IDS[1]], [SYN_IDS[0]])
    h, c, o = CAPS["index.html"], CAPS["app.css"], OWN_CAP
    return [
        ("html_lt_flood", lambda: "<" * h, scan_html),
        ("html_lt_flood_256k_capped", lambda: "<" * K256, scan_html),
        ("html_lt_gt_flood", lambda: "<a " * (h // 3) + ">", scan_html),
        ("html_many_tags", lambda: "<p>" * (h // 3), scan_html),
        ("html_many_bad_tags", lambda: "<x>" * (h // 3), scan_html),
        ("html_attr_flood", lambda: "<p" + " a=\"x\"" * (h // 6) + ">", scan_html),
        ("html_attr_flood_256k_capped", lambda: "<p" + " a=\"x\"" * (K256 // 6) + ">", scan_html),
        ("html_equals_flood", lambda: "<p " + "=" * (h - 4) + ">", scan_html),
        ("html_quote_flood", lambda: "<p a=" + "\"" * (h - 6) + ">", scan_html),
        ("html_space_flood_256k_capped", lambda: "<p" + " " * (K256 - 3) + ">", scan_html),
        ("html_entity_flood", lambda: "&" * h, scan_html),
        ("html_code_spans", lambda: "<code>" * (h // 6), code_values),
        ("honesty_code_flood", lambda: "<code>abcdef012345</code>" * (h // 25), lambda t: honesty(t, "")),
        ("css_brace_flood", lambda: "{" * c, scan_css),
        ("css_brace_pairs", lambda: "{}" * (c // 2), scan_css),
        ("css_at_flood", lambda: AT_SIGN * c, scan_css),
        ("common_at_flood", lambda: "&#" * (o // 2), lambda t: scan_common("index.html", t, True)),
        ("common_handle_flood", lambda: "x-u-l-u-o-h" * (o // 11), lambda t: scan_common("x", t, True)),
        ("phone_digit_flood", lambda: "12345678 " * (o // 9), phone_like),
        ("phone_sep_flood", lambda: "1-2-3-4-5-6-7-8a" * (o // 16), phone_like),
        ("phone_hex_flood", lambda: "8e29b8774057 " * (o // 13), phone_like),
        ("phone_long_run", lambda: "1" * o, phone_like),
        ("phone_double_sep_flood", lambda: "1234--5678--" * (o // 12), phone_like),
        ("hygiene_newline_flood", lambda: b"\n" * o, lambda b: hygiene("x", b)),
        ("hygiene_long_line", lambda: b"x" * o + b"\n", lambda b: hygiene("x", b)),
        ("hygiene_long_lines", lambda: (b"x" * 121 + b"\n") * (o // 122), lambda b: hygiene("x", b)),
        ("hygiene_control_flood", lambda: b"\x01" * o, lambda b: hygiene("x", b)),
        ("hygiene_non_ascii_flood", lambda: b"\xff" * o, lambda b: hygiene("x", b)),
        ("manifest_nesting", lambda: b"[" * 4096, _safe_json),
        ("manifest_oversize", lambda: b" " * K256, _safe_json),
        ("id_prefix_flood", lambda: "qz" * (o // 2), lambda t: id_hits(t, ids)),
        ("id_near_miss_flood", lambda: ("qz" + "p" * 6 + "x") * (o // 9), lambda t: id_hits(t, ids)),
        ("id_hit_flood", lambda: SYN_IDS[0] * (o // 9), lambda t: id_hits(t, ids)),
    ]


def _safe_json(b):
    try:
        strict_json(b)
    except (ValueError, UnicodeDecodeError, RecursionError):
        return None
    return None


def _time(fn):
    w, c = time.perf_counter(), time.process_time()
    fn()
    return max(time.perf_counter() - w, time.process_time() - c) * 1000.0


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
    "verify": ((), ("--root", "--train-csv")),
    "simulate-matrix": ((), ("--root",)),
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
            root = check_path(a.get("--root", default_root()), "--root")
            ids = load_train_ids(a["--train-csv"]) if "--train-csv" in a else None
            rep = verify_tree(root, ids)
            rc = 0 if rep["status"] == "PAGES_PREFLIGHT_GO" else 1
        elif cmd == "simulate-matrix":
            rep, rc = simulate_matrix(check_path(a.get("--root", default_root()), "--root"))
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
