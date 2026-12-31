"""v5.6 zero-upload canvas photo enhancer verifier (Item 786; Python 3.9+, stdlib only).

Offline and read-only (except an optional --out report file): no network, no subprocess, no regular expressions,
no dynamic code. Checks, fail-closed, the static page web/v56_photo_enhancer/ (index.html, app.css, enhancer.js,
MANIFEST.json) before it ships next to the frozen v5.6 pages:
  - MANIFEST.json: strict JSON (duplicate keys, NaN/Infinity, any float, depth/node/char caps refused), canonical
    bytes (sorted keys, indent 1, ASCII, LF) and exact bytes + SHA-256 pins for the three sibling files.
  - index.html: exact CSP meta, tag and attribute whitelists, no inline handlers / style / inline script, one
    script (enhancer.js) and one stylesheet (app.css), relative links that resolve to frozen files only.
  - enhancer.js: zero DOM sinks (innerHTML, outerHTML, insertAdjacentHTML, document.write, eval, Function),
    zero network (fetch, XMLHttpRequest, WebSocket, sendBeacon, ...), zero storage, zero clock or randomness,
    no backslash, no backtick, no line comment, no URL; required canvas features present.
  - app.css: no url(, import, expression, escape, comment-free of URLs.
  - every own file (7): ASCII, LF, max_col <= 120, zero literal or encoded at-signs, zero commercial words, and
    0 train IDs when --train-csv is given (20,588 RescuerID + PetID values).
  - frozen trees (git tree object id recomputed from the files on disk) and frozen files (bytes + SHA-256).
Paths must be absolute and normalised; symlinks, wrong-case names, non-regular files and hard links are refused,
and every open uses O_NOFOLLOW | O_NONBLOCK (FIFO-safe).

Commands (exit 0 GO, 1 HOLD with a JSON report on stdout, 2 refused: stdout empty, one ASCII error line on stderr):
  verify           [--root <abs competition dir>] [--train-csv <abs file>] [--out <abs new file>]
  simulate-matrix  [--root <abs competition dir>]
  redos-bench
There is no --help.
"""

import bisect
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

SCHEMA = "petfinder-v56-photo-enhancer/1"
ITEM = 786
KIT = "petfinder-v56-photo-enhancer"
VERSION = "1.0.0"
MP4_HOLD = "MP4_HOLD_PENDING_KOKORO"
NATIVE_REVIEW = "NEEDS_NATIVE_REVIEW"
BASELINE_VIDEO = "v5.2.2"
IDENTITY = "academic"
GO = "PHOTO_ENHANCER_GO"
HOLD = "PHOTO_ENHANCER_HOLD"

APP = "web/v56_photo_enhancer"
ASSETS = ("app.css", "enhancer.js", "index.html")
MANIFEST = "MANIFEST.json"
APP_NAMES = tuple(sorted(ASSETS + (MANIFEST,)))
OWN_CODE = ("docs/v56_photo_enhancer.md", "scripts/v56_photo_enhancer.py", "tests/test_v56_photo_enhancer.py")
OWN = tuple(APP + "/" + n for n in APP_NAMES) + OWN_CODE

# Frozen web trees: git tree object id (SHA-1) of each flat directory at base 53b9041e9e4f, except web/v56_portal,
# re-pinned by Item 801 (Item 863 v5.8, Item 890 v5.9, Item 989 PR1 v6.0) to the portal hub (DAG layer 1).
FROZEN_TREES = {
    "web/v5": "c7160e0d2f69e3a8af3980735c94923d36865397",
    "web/v51": "093cdffaa9cb65deb7fdf88da50470a97a42d7cc",
    "web/v52": "d5bc3311421d1ebd1e916e7ac07c1244e5f9cb21",
    "web/v56": "6d8d897e6ca9867fbab1fda3211c966e659b803a",
    "web/v56_portal": "2d8837965257aeb2233d900598876a2e9cfa0848",  # PR1 (Item 989, v6.0 portal)
    "web/v56_share_studio": "768d2b05ed1bc3ceedb8827d9aa390efeb5712be",
}
# Frozen files: (bytes, SHA-256). Item 801: the downstream verifiers scripts/v56_pages_preflight.py (layer 3) and
# scripts/v56_pages_release_reconcile.py (layer 4) are not pinned here; they pin this file, so the pin graph
# stays acyclic.
FROZEN_FILES = {
    "docs/v521_launch_card.md": (5396, "93194a758c44ffd2199618b65f90d23a3a9ea3cf0607f1284fd04e9c4b02bf23"),
    "scripts/v56_cue33_trilingual_coherence.py":
        (102494, "f765047550a3622dcf17ae0ea5005113db6a7a04ee005a4ea9425c095ac9c4f6"),
    "scripts/v56_judge_kit.py": (93716, "7b423561714a47cd2d97fbe2b5cf0b240e678f33be35a2d57df5770bbb320faa"),
    "scripts/v56_kokoro_recovery_preflight.py":
        (65814, "60a62c5f420fc0e4cda1982967954006015f331d33dd23eeadb1b3ef3d33fe7f"),
    "scripts/v56_offline_zip.py": (41007, "0b0fa8543c42622accd158d850deb22a84a1c19610c9b90c7e3b59beff06610d"),
    "scripts/v56_render_demo_video.py": (71064, "93eeefd087b84017c0a9cc295172a124cc40e7fa27738290ac141c8f4a074256"),
    "scripts/v56_share_studio.py": (68041, "3c5a1be3ce09bf919d37c0341c9cf7deea8ce856065c5c5e93059aba6213560c"),
    "scripts/v56_shelter_share_kit.py": (105589, "129143c6266b03e90fcd0465dc07ca272468434785efe70b9b2f5b6553a90b63"),
    "scripts/v56_verify.py": (77831, "07ef53b6bb88f4722294ec4e06e7820e94986cf986c60eff299cefbfc514a027"),
    "scripts/v56_writeup_submission_pack.py":
        (78544, "a60d4b2d65184ac9a9a546b123fa7a1c62cfba32c80b2410aa277b356597d7e2"),
    "writeup/WRITEUP_V521_DRAFT.md": (9270, "c5b0608aeec8b99fcf49fda1d642a9da433493731d3408c625748784a11f055b"),
}
TRAIN_PIN = (6690166, "589f0edc5cac690b64e123528025f7a5a571ffa096f620260187917b1c7c6e2b")
TRAIN_ID_COUNTS = (5595, 14993)  # RescuerID, PetID: 20,588 IDs

CAPS = {"index.html": 16384, "app.css": 8192, "enhancer.js": 65536, MANIFEST: 4096}
OWN_CAP = 131072
FROZEN_CAP = 262144
FROZEN_DIR_MAX = 64
CSV_CAP = 8388608
MAX_COL = 120
MAX_PATH = 1024
MAX_LISTING = 4096
READ_CHUNK = 1048576
JSON_MAX_DEPTH = 4
JSON_MAX_NODES = 64
JSON_MAX_INT_DIGITS = 12

CSP = "default-src 'self'; connect-src 'none'; object-src 'none'; base-uri 'none'; form-action 'none'"
LINKS = {"../v56_portal/index.html": ("web/v56_portal", "index.html")}
HTML_TAGS = frozenset((
    "html", "head", "meta", "title", "link", "script", "body", "header", "h1", "h2", "p", "a", "noscript", "main",
    "section", "label", "input", "button", "select", "option", "fieldset", "legend", "output", "div", "figure",
    "canvas", "figcaption", "table", "caption", "thead", "tbody", "tr", "th"))
VOID_TAGS = frozenset(("meta", "link", "input"))
HEAD_TAGS = ("meta", "link", "title", "script")  # the only start tags allowed directly in head
_NO_TEXT_STACKS = ([], ["html"], ["html", "head"])  # open-element stacks where only whitespace text may appear
HTML_ATTRS = frozenset((
    "lang", "charset", "http-equiv", "content", "name", "href", "rel", "src", "defer", "class", "id", "for", "type",
    "accept", "min", "max", "step", "value", "disabled", "aria-labelledby", "scope", "width", "height"))
META_ALLOWED = ((("charset", "utf-8"),), (("content", CSP), ("http-equiv", "Content-Security-Policy")),
                (("content", "no-referrer"), ("name", "referrer")),
                (("content", "width=device-width, initial-scale=1"), ("name", "viewport")))
HONESTY = (MP4_HOLD, NATIVE_REVIEW, BASELINE_VIDEO, "Zero upload", "synthetic sample", "not a promise")
URL_TOKENS = ("://", "//", "http", "www.", "data:", "file:", "ftp:", "mailto:", "tel:", "sms:", "blob:",
              "javascript", "vbscript", "cdn", "googleapis", "unpkg", "jsdelivr", "cloudflare", ".com", ".net",
              ".org", ".io", "youtu", "wss:", "ws:")
JS_BANNED = frozenset((
    "innerHTML", "outerHTML", "insertAdjacentHTML", "insertAdjacentElement", "write", "writeln", "eval",
    "Function", "fetch", "XMLHttpRequest", "WebSocket", "sendBeacon", "EventSource", "importScripts", "Worker",
    "SharedWorker", "serviceWorker", "postMessage", "require", "import", "localStorage", "sessionStorage",
    "indexedDB", "caches", "cookie", "location", "open", "opener", "setAttribute", "setAttributeNS", "srcdoc",
    "DOMParser", "createContextualFragment", "outerText", "execCommand", "random", "Date", "now", "performance",
    "setTimeout", "setInterval", "atob", "btoa", "fromCharCode", "fromCodePoint", "unescape", "escape",
    "decodeURI", "decodeURIComponent", "window", "globalThis", "self", "top", "parent", "frames", "Reflect",
    "Proxy", "constructor", "prototype", "__proto__", "navigator", "RTCPeerConnection", "Image", "debugger",
    "XMLSerializer", "WebAssembly", "defaultView", "ownerDocument", "setHTMLUnsafe", "parseHTMLUnsafe", "crypto",
    "BroadcastChannel", "MessageChannel", "Request", "Response", "Headers", "FontFace", "Audio", "Navigation",
    "HTMLElement", "Element", "Node", "Document", "assign", "defineProperty", "defineProperties",
    "getOwnPropertyDescriptor", "getOwnPropertyDescriptors", "getPrototypeOf", "setPrototypeOf"))
JS_URL_TOKENS = ("//", "http", "www.", "data:", "blob:", "javascript", "vbscript", "mailto:", "ftp:", "wss:", "ws:",
                 "cdn", "googleapis", "unpkg", "jsdelivr", "cloudflare")
# "<!--" and "-->" (D5-I-1): ECMA-262 Annex B.1.3 HTML-like comments open a line comment in a classic script.
JS_FORBIDDEN = ("\\", "`", "${", "<!--", "-->") + JS_URL_TOKENS
JS_REQUIRED = ("toBlob", "createImageBitmap", "getImageData", "putImageData", "addEventListener", "textContent",
               "createElement", "grayWorld", "lumaGrid", "makeSample", "cropRect")
CSS_FORBIDDEN = ("url(", "import", "expression", "behavior", "binding", "javascript", "\\", "/*", "<", ">",
                 "image-set", "image(", "cross-fade", "element(", "font-face", "src") + URL_TOKENS
# Commercial vocabulary, stored reversed so this file stays clean of it.
_COMMERCIAL_WORDS_R = (
    "rrevif", "krowpu", "ecnaleerf", "recnaleerf", "gnicnaleerf", "uhoulux", "yfipa", "artnoc", "n" + "8n",
    "g" + "ig",
    "sgig", "erih", "gniri" + "h", "eciovni", "seciovni", "gnicirp", "ecirp", "secirp", "tuokcehc",
    "noitpircsbus", "ebircsbus", "lapyap", "epirts", "dsu", "noissimmoc", "derosnops", "etailiffa", "ezitenom",
    "esitenom", "eunever", "yub", "esahcrup", "elas", "selas", "tnuocsid", "nopuoc", "muimerp", "remotsuc",
    "sremotsuc", "rewollof", "tsoob")
COMMERCIAL_WORDS = frozenset(w[::-1] for w in _COMMERCIAL_WORDS_R)
COMMERCIAL_COMPACT = tuple(w[::-1] for w in ("uhoulux", "rrevif", "krowpu", "yfipa", "nalcnaleerf"[3:],
                                             "lapyap"))
HEX_PIN_LEN = 12

AT_SIGN = chr(ord("A") - 1)
_AMP = "&" + "#"
# (pattern in the lower-case view with leading zeros dropped after each number prefix, characters that must NOT
# follow it for a hit)
_DEC = "0123456789"
_HEXD = "0123456789abcdef"
AT_PATTERNS = (
    (_AMP + "64", _DEC), (_AMP + "x40", _HEXD), ("%" + "40", ""), ("%" + "2540", ""), ("\\" + "x40", ""),
    ("\\" + "u{40}", ""), ("\\" + "40", _HEXD), ("&" + "commat", ""), ("[" + "at]", ""), ("(" + "at)", ""),
    ("{" + "at}", ""), ("\\" + "100", ""),
)
AT_RAW = (AT_SIGN, "\\" + "u0040", "\\" + "100", chr(0xFF20), chr(0xFE6B), "\\" + "u00000040")
# Bracketed word forms also searched in a whitespace-free view (spaced brackets).
AT_SPACED = ("[" + "at]", "(" + "at)", "{" + "at}")
MAX_ID_CANDIDATES = 1024
MAX_ID_LENGTHS = 16
MAX_ID_LEN = 64

_PRINTABLE_LF = bytes(range(32, 127)) + b"\n"
_O_RD = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
_O_WR = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
_WORD_BYTES = bytes(c + 32 if 65 <= c < 91 else c if 48 <= c < 58 or 97 <= c < 123 else 32 for c in range(256))
_ALNUM_DEL = bytes(c for c in range(256) if not (48 <= c < 58 or 65 <= c < 91 or 97 <= c < 123))
_JS_ID_BYTES = bytes(c if (48 <= c < 58 or 65 <= c < 91 or 97 <= c < 123 or c in (36, 95)) else 32
                     for c in range(256))
_NAME_CHARS = frozenset("abcdefghijklmnopqrstuvwxyz0123456789-")
_WS = " \t\n\f\r"  # HTML whitespace (VT is not HTML whitespace)
_JS_WS = " \t\n\x0b\f\r"  # JS whitespace subset used by the bracket scans (D4-N-1 adds VT)


class Refusal(Exception):
    """Bad input: exit 2, stdout empty."""


def sha256(b):
    return hashlib.sha256(b).hexdigest()


def dumps(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True)


def _f(code, where, detail=""):
    return {"code": code, "file": where, "detail": detail}


def _safe(s):
    return "".join(ch if " " <= ch <= "~" else "?" for ch in s)[:200]


# ------------------------------------------------------------------------------------------------ strict JSON

def _pairs(pairs):
    d = {}
    for k, v in pairs:
        if k in d:
            raise ValueError("duplicate key")
        d[k] = v
    return d


def _bad_const(s):
    raise ValueError("non-finite number")


def _bad_float(s):
    raise ValueError("float refused")


def _int(s):
    if len(s.lstrip("-")) > JSON_MAX_INT_DIGITS:
        raise ValueError("integer too long")
    return int(s)


def _json_scan_depth(data):
    """Max bracket depth outside JSON string literals (string and backslash-escape state tracked). A closing bracket
    below depth 0 or an unterminated string raises ValueError."""
    depth = top = 0
    in_str = esc = False
    for c in data:
        if in_str:
            if esc:
                esc = False
            elif c == 92:
                esc = True
            elif c == 34:
                in_str = False
        elif c == 34:
            in_str = True
        elif c == 91 or c == 123:
            depth += 1
            if depth > top:
                top = depth
        elif c == 93 or c == 125:
            depth -= 1
            if depth < 0:
                raise ValueError("unbalanced brackets")
    if in_str:
        raise ValueError("unterminated string")
    return top


def _tree_depth(obj):
    """Nesting depth of a parsed JSON value (iterative; a scalar is 0, [] or {} is 1)."""
    top, todo = 0, [(obj, 0)]
    while todo:
        v, d = todo.pop()
        if type(v) is dict:
            v = list(v.values())
        if type(v) is list:
            d += 1
            if d > top:
                top = d
            todo.extend((x, d) for x in v)
    return top


def strict_json(data, cap=CAPS[MANIFEST]):
    """Parse ASCII JSON bytes fail-closed: cap must be an int in (0, OWN_CAP]; size cap; node cap (counted over the
    raw bytes, so punctuation inside a string also counts: conservative); bracket depth both in a string-aware
    pre-scan (a bracket below depth 0 is refused) and again on the parsed tree; duplicate keys, NaN/Infinity, any
    float (1e309 included) and integers over JSON_MAX_INT_DIGITS digits raise ValueError."""
    if type(cap) is not int or not 0 < cap <= OWN_CAP:
        raise ValueError("cap must be an int in (0, OWN_CAP]")
    if type(data) is not bytes:
        raise ValueError("bytes required")
    if len(data) > cap:
        raise ValueError("oversize")
    if not data.isascii():
        raise ValueError("non-ASCII")
    opens = data.count(b"[") + data.count(b"{")
    if opens + data.count(b":") + data.count(b",") > JSON_MAX_NODES:
        raise ValueError("too many nodes")
    if _json_scan_depth(data) > JSON_MAX_DEPTH:
        raise ValueError("too deep")
    obj = json.loads(data.decode("ascii"), object_pairs_hook=_pairs, parse_constant=_bad_const,
                     parse_float=_bad_float, parse_int=_int)
    if _tree_depth(obj) > JSON_MAX_DEPTH:
        raise ValueError("too deep")
    return obj


def manifest_obj(files):
    """Expected MANIFEST object for a {name: bytes} map holding the three sibling assets."""
    if type(files) is not dict or not all(type(files.get(n)) is bytes for n in ASSETS):
        raise Refusal("manifest_obj needs a {name: bytes} map with the three assets")
    return {
        "baseline_only_video": BASELINE_VIDEO,
        "files": dict((n, {"bytes": len(files[n]), "sha256": sha256(files[n])}) for n in ASSETS),
        "identity": IDENTITY,
        "item": ITEM,
        "kit": KIT,
        "offline_only": True,
        "translation_status": NATIVE_REVIEW,
        "version": VERSION,
        "video_status": MP4_HOLD,
        "zero_upload": True,
    }


def manifest_bytes(files):
    """Canonical MANIFEST bytes: sorted keys, indent 1, ASCII, one trailing LF."""
    return (json.dumps(manifest_obj(files), sort_keys=True, indent=1, ensure_ascii=True) + "\n").encode("ascii")


def check_manifest(files):
    rel = APP + "/" + MANIFEST
    data = files.get(rel)
    assets = dict((n, files.get(APP + "/" + n)) for n in ASSETS)
    if type(data) is not bytes or not all(type(v) is bytes for v in assets.values()):
        return []  # missing members are reported by the tree reader
    try:
        man = strict_json(data)
    except (ValueError, UnicodeDecodeError, RecursionError):
        return [_f("MANIFEST_JSON", rel, "not strict JSON")]
    out = []
    if type(man) is not dict or type(man.get("files")) is not dict:
        return [_f("MANIFEST_JSON", rel, "wrong shape")]
    for n in ASSETS:
        ent = man["files"].get(n)
        if (type(ent) is not dict or set(ent) != {"bytes", "sha256"} or type(ent["bytes"]) is not int
                or ent["bytes"] != len(assets[n]) or ent["sha256"] != sha256(assets[n])):
            out.append(_f("MANIFEST_PIN", rel, n))
    if set(man["files"]) != set(ASSETS):
        out.append(_f("MANIFEST_PIN", rel, "file set"))
    if data != manifest_bytes(assets):
        out.append(_f("MANIFEST_BYTES", rel, "not the canonical manifest"))
    return out


# ------------------------------------------------------------------------------------------------ text scans

def hygiene(rel, data):
    """ASCII printable + LF only, final LF, max_col <= MAX_COL."""
    out = []
    if not data.endswith(b"\n"):
        out.append(_f("HYGIENE", rel, "no final LF"))
    if data.translate(None, _PRINTABLE_LF):
        out.append(_f("HYGIENE", rel, "non-ASCII, CR, TAB or control byte"))
    if max(map(len, data.split(b"\n"))) > MAX_COL:
        out.append(_f("HYGIENE", rel, "line over %d columns" % MAX_COL))
    return out


_ZERO_PREFIXES = (_AMP, _AMP + "x", "\\" + "u{", "\\")


def _drop_leading_zeros(low):
    """Leading zeros dropped after every number prefix (one C-level split / lstrip / join per prefix)."""
    for p in _ZERO_PREFIXES:
        if p in low:
            low = p.join(map(str.lstrip, low.split(p), itertools.repeat("0")))
    return low


def at_sign_hits(text):
    """Names of at-sign forms found in text: literal / full-width / small, HTML entities (decimal or hex, any
    number of leading zeros, with or without ';'), the named commat entity, percent (and double percent)
    encoding, backslash escapes (x, u, u{}, octal, CSS hex) and the word at inside square, round or curly brackets."""
    if type(text) is not str:
        raise Refusal("at_sign_hits needs a str")
    low = text.lower()
    hits = [repr(p) for p in AT_RAW if p in low]
    view = _drop_leading_zeros(low)
    for pat, stop in AT_PATTERNS:
        n = view.count(pat)
        if n and n > sum(view.count(pat + c) for c in stop):
            hits.append(pat)
    if _css_hex6_hit(low, view):
        hits.append("css-hex6")
    nows = "".join(low.split())
    hits.extend("spaced " + p for p in AT_SPACED if p in nows and p not in low)
    return hits


def _css_hex6_hit(low, view=None):
    """CSS Syntax Level 3 escape: a backslash and at most 6 hex digits. The only at-sign escape that a further hex
    digit may follow without changing the code point is the full 6-digit form backslash-000040 (shorter forms
    followed by a non-hex character are AT_PATTERNS hits). One C-level substring test: no split, no list."""
    return ("\\" + "000040") in low


def words(text):
    """Lower-case ASCII alnum tokens (every other byte splits)."""
    return frozenset(text.encode("ascii", "replace").translate(_WORD_BYTES).decode("ascii").split())


def commercial_hits(text):
    if type(text) is not str:
        raise Refusal("commercial_hits needs a str")
    hits = sorted(words(text) & COMMERCIAL_WORDS)
    compact = text.encode("ascii", "replace").translate(None, _ALNUM_DEL).decode("ascii").lower()
    hits.extend("~" + w for w in COMMERCIAL_COMPACT if w in compact)
    return hits


def js_identifiers(text):
    return frozenset(text.encode("ascii", "replace").translate(_JS_ID_BYTES).decode("ascii").split())


_JS_MARKERS = ("/*", "*/", "//", "\n")
_JS_SENTINEL = "\0"
_NON_QUOTE_BYTES = bytes(c for c in range(256) if c not in (34, 39))
_JS_LINE_TERMINATORS = ("\n", "\r", "\u2028", "\u2029")  # ECMA-262 12.3 LineTerminator


def _strip_comments(text):
    """text with every block comment and line comment removed (a space left in place of each); None for an unclosed
    block comment. A block comment whose body holds an ECMA-262 LineTerminator (LF, CR, U+2028, U+2029) is replaced
    by '\\n' instead of a space (ECMA-262 12.4: such a comment counts as a line terminator for ASI, so break lbl
    /*<LF>*/ /r/ keeps the newline that _division_only refuses). A line comment ends at the first of those four
    terminators, which is kept in place (D5 self-found sibling of D4-I-2: ending only at LF would hide live code
    after a CR, U+2028 or U+2029 in a direct scan_js call). Not string-aware (js_code_view only calls it on code
    outside string literals). Linear: each opener position is searched for once (cached until passed); terminators
    are found in lt, a same-length copy of text with CR, U+2028 and U+2029 replaced by LF (three C-level replace
    calls, skipped when none is present; D5-N-2), so each line comment end and each block comment body test is a
    single C-level find (no regular expressions, no per-terminator Python loop)."""
    parts, i, n = [], 0, len(text)
    nb, nl = text.find("/*"), text.find("//")
    lt = text
    for t in _JS_LINE_TERMINATORS[1:]:
        if t in lt:
            lt = lt.replace(t, "\n")
    while i < n:
        if 0 <= nb < i:
            nb = text.find("/*", i)
        if 0 <= nl < i:
            nl = text.find("//", i)
        if nb < 0 and nl < 0:
            parts.append(text[i:])
            break
        if nl < 0 or 0 <= nb < nl:
            end = text.find("*/", nb + 2)
            if end < 0:
                return None
            parts.append(text[i:nb])
            parts.append("\n" if lt.find("\n", nb + 2, end) >= 0 else " ")
            i = end + 2
        else:
            parts.append(text[i:nl])
            parts.append(" ")
            end = lt.find("\n", nl + 2)
            i = n if end < 0 else end
    return "".join(parts)


def _byte_map(keep, space=b"", other=b"#"):
    """A 256-byte translate table: bytes in keep map to themselves, bytes in space to ' ', the rest to other."""
    return bytes(c if c in keep else 32 if c in space else other[0] for c in range(256))


_IDENT_B = b"abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789$_"
_HWS_B = b" \t"
# Vertical tab (D4-N-1) is whitespace for the paren pass; _HWS_B stays b" \t" so a '\x0b' right before '/' is refused.
_ALL_WS_B = b" \t\n\x0b\f\r"
# Slash pass: identifier bytes, '(', ')', ']', '/' and '=' stay, space and tab become ' ', everything else (newline,
# operators, braces, the string sentinel, '?' from non-ASCII) becomes '#'.
_DIV_MAP = _byte_map(_IDENT_B + b"()]/=", _HWS_B)
# Operand classes: on the left of '/' identifier bytes, ')' and ']' are fine; on the right identifier bytes and '('.
_LEFT_MAP = bytes(47 if c == 47 else 97 if c in _IDENT_B + b")]" else 35 for c in range(256))
_RIGHT_MAP = bytes(47 if c == 47 else 97 if c in _IDENT_B + b"(" else 35 for c in range(256))
_WORD_MAP = _byte_map(_IDENT_B + b"/", b"", b" ")
# Paren pass: identifier bytes, '(', ')' and '/' stay, all whitespace becomes ' ', everything else '#'.
_PAREN_MAP = _byte_map(_IDENT_B + b"()/", _ALL_WS_B)
_PAREN_EVENTS = bytes(c for c in range(256) if c not in b"()!^")
_PAREN_ONLY = bytes(c for c in range(256) if c not in b"()")


def _paren_ok(b, headers):
    """Paren stack over b (bytes; '(' / '^' open, ')' / '!' close). False when unbalanced, or when headers is true and
    a '!' (a ')' followed, whitespace skipped, by '/') closes a '^' (a header open)."""
    stack = []
    for c in b.translate(None, _PAREN_EVENTS if headers else _PAREN_ONLY):
        if c == 40 or c == 94:
            stack.append(c == 94)
        elif not stack:
            return False
        elif stack.pop() and c == 33:
            return False
    return not stack


def _division_only(code):
    """True when every '/' in code (comments removed, each string literal replaced by the sentinel) is binary
    division. For each '/':
    left operand -- only spaces and tabs are skipped (a newline before the '/' is refused, so ASI cases such as
    break, continue, do {} while (0) or x followed by a newline and /r/ are all refused); the character found must be
    ']', a ')' that does not close a statement header paren, or an identifier/number character whose whole word is
    not in _JS_DIV_KEYWORDS. right operand -- after an optional '=' (for '/='), only spaces and tabs are skipped; the
    next character must be an identifier/number character or '(' and, for a word, the word must not be in
    _JS_DIV_KEYWORDS. Anything else (operator, '[', '{', '}', a string, a newline, start or end of text) is refused.
    Parens: when code holds a '/', one linear stack pass over the '(' and ')' positions refuses unbalanced parens;
    when a header keyword (_PAREN_HEADER_KEYWORDS: if, while, for, with, switch, catch, await) is a word of code,
    each '(' whose preceding word (any whitespace skipped) is a header keyword is marked as a header open, each ')'
    whose next non-whitespace character is '/' is marked, and a marked ')' that closes a header open is refused
    (await covers for await (...)). Linear: C-level translate, split, strip, join, replace and substring tests, plus
    one Python loop over the paren bytes only."""
    if "/" not in code:
        return True
    b = code.encode("ascii", "replace")
    t = b.translate(_DIV_MAP).replace(b"/=", b"/")
    pieces = t.split(b"/")
    left = b"/".join([x.rstrip(b" ") for x in pieces[:-1]]) + b"/"
    right = b"/" + b"/".join([x.lstrip(b" ") for x in pieces[1:]])
    lm = b"#" + left.translate(_LEFT_MAP)
    rm = right.translate(_RIGHT_MAP) + b"#"
    if b"#/" in lm or b"//" in lm or b"/#" in rm or b"//" in rm:
        return False
    lw = b" " + left.translate(_WORD_MAP).replace(b"/", b"/ ")
    rw = right.translate(_WORD_MAP).replace(b"/", b" /") + b" "
    for kw in _JS_DIV_KEYWORDS_B:
        if b" " + kw + b"/" in lw or b"/" + kw + b" " in rw:
            return False
    s = b.translate(_PAREN_MAP)
    if _PAREN_HEADER_KEYWORDS_B.isdisjoint(s.translate(_WORD_MAP).replace(b"/", b" ").split()):
        return _paren_ok(s, False)
    s = b")".join([x.lstrip(b" ") for x in s.split(b")")]).replace(b")/", b"!/")
    s = b" " + b"(".join([x.rstrip(b" ") for x in s.split(b"(")])
    for ch in (b"(", b")", b"!", b"/", b"#"):
        s = s.replace(ch, ch + b" ")
    for kw in _PAREN_HEADER_KEYWORDS_B:
        s = s.replace(b" " + kw + b"(", b" " + kw + b"^")
    return _paren_ok(s, True)


def js_code_view(text):
    """text with every block comment and line comment removed (a space left in place of each); quoted strings are
    kept. String-aware: backslash and backtick are banned (JS_FORBIDDEN), so a single- or double-quoted string ends
    at the next quote on its line. Returns None (fail closed) for an odd number of quotes, a string closed by the
    other quote kind (so neither kind may sit inside a string), a string holding a newline or a comment marker, or a
    comment that is unclosed or holds a quote (a regex literal such as /[/*]/ then cannot open a fake comment that
    hides live code up to a quoted comment closer). It also returns None when any '/' left outside strings and
    comments is not binary division (_division_only), so no regex literal survives: /[/*]/ ... /[*/]/ and /"/ are
    refused instead of being read as a comment or a quote. Given those rules the quote positions alone fix every
    string, so every step is a C-level split, join, translate or find (comments: one find per comment).
    Delta-6: also None for non-ASCII text (D5-N-1: NBSP, BOM and other Unicode JS whitespace would otherwise become
    '#' in the byte passes), for an Annex B.1.3 HTML-like comment token '<!--' or '-->' anywhere (D5-I-1: a classic
    script reads '<!-- /*' as a line comment, so a later '/*' would hide live code from _strip_comments) and for a
    hashbang '#!' first line (a comment the token rules here do not model)."""
    if type(text) is not str:
        raise Refusal("js_code_view needs a str")
    if not text.isascii() or "<!--" in text or "-->" in text or text.startswith("#!"):
        return None
    if _JS_SENTINEL in text:
        return None
    parts = text.replace("'", '"').split('"')
    if len(parts) % 2 == 0:
        return None
    qs = text.encode("ascii", "replace").translate(None, _NON_QUOTE_BYTES).decode("ascii")
    if qs[0::2] != qs[1::2]:
        return None
    strings = _JS_SENTINEL.join(parts[1::2])
    if any(m in strings for m in _JS_MARKERS):
        return None
    code = _strip_comments(_JS_SENTINEL.join(parts[0::2]))
    if code is None or code.count(_JS_SENTINEL) != len(parts) // 2:
        return None  # unclosed comment, or a comment that swallowed a quote
    if not _division_only(code):
        return None  # a '/' outside strings and comments that is not binary division (regex literal)
    evens = code.split(_JS_SENTINEL)
    body = itertools.chain.from_iterable(zip(evens, qs[0::2], parts[1::2], qs[1::2]))
    return "".join(body) + evens[-1]


_BRACKET_PREV = frozenset("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789$_)].}/" + chr(34) + chr(39))


_BRACKETS = frozenset("[]")
_INDEX_BAD = (chr(34), chr(39), "/")  # quote, apostrophe, slash: never inside an index bracket
_IDENT_CHARS = frozenset("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789$_")
# A '[' after one of these keywords opens an array literal (return [a, b]), unless the keyword is a property name
# (x.return[...] stays an index bracket). Only ES2020 reserved words that can never be a binding name: of, await and
# yield are left out because a strict-mode non-async script may bind of and await (of[...] is then an index).
_JS_KEYWORDS = frozenset(("return", "typeof", "in", "case", "void", "delete", "throw", "else", "do", "new",
                          "instanceof"))
# A '/' after (or before) one of these words is refused by _division_only: it may open a regex literal (await /r/,
# yield /r/, for (x of /r/)) or the word is a statement keyword. Wider than _JS_KEYWORDS, which stays the
# index-bracket set (of[...] and await[...] are still index brackets there).
_JS_DIV_KEYWORDS = _JS_KEYWORDS | frozenset((
    "of", "await", "yield", "break", "continue", "default", "export", "import", "async", "class", "const",
    "debugger", "enum", "extends", "finally", "function", "let", "static", "super", "switch", "try", "var", "while",
    "with", "if", "for", "catch"))
# A ')' closing the paren of one of these headers ends a statement head: a '/' after it opens a regex literal.
# await is listed for for await (...) (D4-I-1): there the word before '(' is await, not for.
_PAREN_HEADER_KEYWORDS = frozenset(("if", "while", "for", "with", "switch", "catch", "await"))
_JS_DIV_KEYWORDS_B = tuple(sorted(w.encode("ascii") for w in _JS_DIV_KEYWORDS))
_PAREN_HEADER_KEYWORDS_B = frozenset(w.encode("ascii") for w in _PAREN_HEADER_KEYWORDS)
_WS_BYTES = b" \t\n\x0b\f\r"


def _is_index_bracket(code, p):
    """True when code[p] == '[' follows (whitespace skipped) an identifier character, ')', ']', '.', '}', '/', or a
    quote, and that identifier is not a keyword. Back-scans stop at the previous non-identifier character, so a
    flood stays linear."""
    k = p - 1
    while k >= 0 and code[k] in _JS_WS:
        k -= 1
    if k < 0 or code[k] not in _BRACKET_PREV:
        return False
    if code[k] not in _IDENT_CHARS:
        return True
    end = k + 1
    while k >= 0 and code[k] in _IDENT_CHARS:
        k -= 1
    if code[k + 1:end] not in _JS_KEYWORDS:
        return True
    while k >= 0 and code[k] in _JS_WS:
        k -= 1
    return k >= 0 and code[k] == "."


def js_string_index(code):
    """True (fail closed) when code (comments already removed) may index something with a computed string: an index
    bracket is a '[' right after an identifier character, ')', ']', '.', '}', '/' or a quote (whitespace ignored),
    and any quote or slash anywhere inside a balanced index bracket counts, at any nesting depth -- x["k"],
    x[("a" + "b")], x[0 || "k"], x[1 ? "k" : "j"], x[["k"][0]], x[/k/.source], f(){}["k"] and ""["k"] alike.
    Unbalanced brackets are also True, and so is any ']' whose next non-whitespace character is ':' (a computed
    object key { [k]: v }, refused whatever k is; a ternary a ? b[0] : c is refused too, and so is ']:' inside a
    string literal -- fail closed). Any ']' whose next non-whitespace character is '(' is True as well (a computed
    method { ["k"]() {} }; a call on an indexed value such as a[0](x) is refused too -- fail closed). A non-index
    bracket [...] that holds a quote or slash and whose next non-whitespace character is a single '=' (not '==') is
    True (a computed class field class C { ["k"] = v }); lut[v] = ... and [a, b] = [b, a] stay clean. Indirect
    variable keys (const k = ...; x[k]) are an explicit static-analysis boundary. The ']:' and '](' tests are one
    C-level whitespace delete and two substring finds; then one pass over the bracket positions only (C-level
    filter); each outermost index region is then searched once for a quote or slash, and the '[...] =' test uses a
    bisect over the quote and slash positions (built once, on first need), so it stays linear (n log n at most).
    Non-ASCII code is True (D5-N-1, fail closed: Unicode whitespace such as NBSP is not in _JS_WS)."""
    if type(code) is not str:
        raise Refusal("js_string_index needs a str")
    if not code.isascii():
        return True
    squeezed = code.encode("ascii", "replace").translate(None, _WS_BYTES)
    if b"]:" in squeezed or b"](" in squeezed:
        return True
    bad = None
    stack, open_index, start, n = [], 0, -1, len(code)
    for p in itertools.compress(range(n), map(_BRACKETS.__contains__, code)):
        if code[p] == "[":
            is_index = _is_index_bracket(code, p)
            if is_index and not open_index:
                start = p
            stack.append(p if not is_index else -1)
            open_index += is_index
        else:
            if not stack:
                return True
            opened = stack.pop()
            if opened < 0:
                open_index -= 1
                if not open_index:  # an outermost index bracket closed (start >= 0 here)
                    region = code[start:p]
                    if any(q in region for q in _INDEX_BAD):
                        return True
                    start = -1
                continue
            k = p + 1
            while k < n and code[k] in _JS_WS:
                k += 1
            if k < n and code[k] == "=" and code[k + 1:k + 2] != "=":
                if bad is None:
                    bad = [q for q in itertools.compress(range(n), map(_INDEX_BAD.__contains__, code))]
                if bisect.bisect_left(bad, opened) < bisect.bisect_left(bad, p):
                    return True  # [<quote or slash>] = ...: computed class field or destructuring key
    return bool(stack)


def scan_js(text):
    rel = APP + "/enhancer.js"
    if type(text) is not str or len(text) > CAPS["enhancer.js"]:
        return [_f("JS_PUNCT", rel, "not a str or over the enhancer.js size cap")]
    out = []
    for name in sorted(js_identifiers(text) & JS_BANNED):
        out.append(_f("JS_SINK", rel, name))
    low = text.lower()
    for tok in JS_FORBIDDEN:
        if tok in low:
            out.append(_f("JS_URL" if tok in JS_URL_TOKENS else "JS_PUNCT", rel, tok))
    code = js_code_view(text)
    if code is None:
        out.append(_f("JS_PUNCT", rel, "unclosed comment or string, comment marker in a string, quote in a comment"))
        code = ""
    elif js_string_index(code):
        out.append(_f("JS_SINK", rel, "computed string index"))
    ids = js_identifiers(code)
    for need in JS_REQUIRED:
        if need not in ids:
            out.append(_f("JS_FEATURE", rel, need))
    if not text.startswith("/*") or '"use strict";' not in code:
        out.append(_f("JS_FEATURE", rel, "header or use strict"))
    return out


def scan_css(text):
    rel = APP + "/app.css"
    if type(text) is not str or len(text) > CAPS["app.css"]:
        return [_f("CSS_FORBIDDEN", rel, "not a str or over the app.css size cap")]
    low = text.lower()
    return [_f("CSS_FORBIDDEN", rel, tok) for tok in CSS_FORBIDDEN if tok in low]


# ------------------------------------------------------------------------------------------------ HTML

def _parse_attrs(s, i, end, add):
    """Attributes in s[i:end] -> list of (name, value or None)."""
    attrs = []
    seen = set()
    while True:
        while i < end and s[i] in _WS:
            i += 1
        if i >= end:
            return attrs
        j = i
        while j < end and s[j] not in _WS and s[j] not in "=/":
            j += 1
        name = s[i:j]
        if not name or not set(name) <= _NAME_CHARS:
            add("HTML_ATTR", "bad attribute name")
            return attrs
        i = j
        while i < end and s[i] in _WS:
            i += 1
        value = None
        if i < end and s[i] == "=":
            i += 1
            while i < end and s[i] in _WS:
                i += 1
            if i < end and s[i] in "\"'":
                q = s[i]
                k = s.find(q, i + 1, end)
                if k < 0:
                    add("HTML_ATTR", "unterminated quote")
                    return attrs
                value = s[i + 1:k]
                i = k + 1
            else:
                add("HTML_ATTR", "unquoted value")
                return attrs
        elif i < end and s[i] == "/":
            add("HTML_ATTR", "self-closing slash")
            return attrs
        if name in seen:
            add("HTML_ATTR", "duplicate " + name)
        seen.add(name)
        attrs.append((name, value))


def scan_html(text, present):
    """present: set of competition-relative paths that exist (for link resolution)."""
    rel = APP + "/index.html"
    if type(present) not in (set, frozenset):
        raise Refusal("scan_html needs a set of present paths")
    if type(text) is not str or len(text) > CAPS["index.html"]:
        return [_f("HTML_TAG", rel, "not a str or over the index.html size cap")]
    out = []

    def add(code, detail):
        out.append(_f(code, rel, detail))

    if not text.startswith("<!DOCTYPE html>\n<html lang=\"en\">\n"):
        add("HTML_TAG", "doctype")
    low = text.lower().replace("http-equiv=\"content-security-policy\"", "")
    for tok in URL_TOKENS:
        if tok in low:
            add("HTML_URL", tok)
    if "<!--" in text:
        add("HTML_TAG", "comment")
    scripts, sheets, metas, stack = [], [], [], []
    heads = bodies = htmls = titles = 0
    csp_at, first_res = -1, -1  # element index of the CSP meta and of the first link or script
    count = 0
    tclose = -2  # cached position of the next </title> (-1: none left, -2: not searched yet)
    i = text.find(">") + 1 if text.startswith("<!DOCTYPE") else 0
    n = len(text)
    while True:
        lt = text.find("<", i)
        if len(stack) <= 2 and stack in _NO_TEXT_STACKS and text[i:n if lt < 0 else lt].strip(_WS):
            add("HTML_HEAD", "text outside title and body")
        if lt < 0:
            break
        gt = lt + 1
        quote = ""
        while gt < n:
            ch = text[gt]
            if quote:
                if ch == quote:
                    quote = ""
            elif ch in "\"'":
                quote = ch
            elif ch == ">":
                break
            elif ch == "<":
                break
            gt += 1
        if gt >= n or text[gt] != ">":
            add("HTML_TAG", "unterminated tag")
            break
        body = text[lt + 1:gt]
        i = gt + 1
        if body.startswith("/"):
            name = body[1:]
            if not stack or stack[-1] != name:
                add("HTML_TAG", "unbalanced </%s>" % _safe(name[:20]))
            else:
                stack.pop()
            continue
        j = 0
        while j < len(body) and body[j] in _NAME_CHARS:
            j += 1
        name = body[:j]
        if name not in HTML_TAGS:
            add("HTML_TAG", "tag " + _safe(name[:20]))
            continue
        attrs = _parse_attrs(body, j, len(body), add)
        amap = dict(attrs)
        count += 1
        for an, av in attrs:
            if an.startswith("on"):
                add("HTML_HANDLER", an)
            elif an == "style":
                add("HTML_STYLE", an)
            elif an not in HTML_ATTRS:
                add("HTML_ATTR", "attribute " + an)
        if name == "html":
            htmls += 1
            if stack or htmls != 1:
                add("HTML_HEAD", "exactly one html, at the top")
        elif not stack:
            add("HTML_HEAD", name + " outside html")
        elif stack == ["html", "head"] and name not in HEAD_TAGS:
            add("HTML_HEAD", name + " inside head")
        elif stack == ["html"] and name not in ("head", "body"):
            add("HTML_HEAD", name + " between head and body")
        if name == "title":
            titles += 1
            if titles != 1:
                add("HTML_HEAD", "exactly one title")
        if name == "head":
            heads += 1
            if stack != ["html"] or heads != 1 or bodies:
                add("HTML_HEAD", "exactly one head, directly in html, before body")
        elif name == "body":
            bodies += 1
            if stack != ["html"] or heads != 1 or bodies != 1:
                add("HTML_HEAD", "exactly one body, directly in html, after the closed head")
        elif name in HEAD_TAGS and stack != ["html", "head"]:
            add("HTML_HEAD", name + " outside head")
        if name == "script":
            scripts.append(tuple(sorted(attrs, key=str)))
            if not text.startswith("</script>", i):
                add("HTML_SCRIPT", "inline script body")
            if first_res < 0:
                first_res = count
        elif name == "link":
            sheets.append(tuple(sorted(attrs, key=str)))
            if first_res < 0:
                first_res = count
        elif name == "meta":
            metas.append(tuple(sorted(attrs, key=str)))
            if amap.get("http-equiv") == "Content-Security-Policy" and csp_at < 0:
                csp_at = count
        elif name == "title":
            if -1 != tclose < i:  # search each region once (a title flood stays linear)
                tclose = text.find("</title>", i)
            close = tclose
            if close < 0:
                add("HTML_HEAD", "unterminated title")
            else:
                if "<" in text[i:close]:
                    add("HTML_HEAD", "markup inside title")
                i = close
        elif name == "a":
            target = LINKS.get(amap.get("href") or "")
            if target is None or target[0] + "/" + target[1] not in present:
                add("HTML_HREF", _safe((amap.get("href") or "")[:60]))
            if "src" in amap:
                add("HTML_ATTR", "src on a")
        elif "href" in amap or "src" in amap:
            add("HTML_ATTR", "href/src on " + name)
        if name not in VOID_TAGS:
            stack.append(name)
    if stack:
        add("HTML_TAG", "unclosed " + _safe(stack[-1]))
    if heads != 1 or bodies != 1 or htmls != 1 or titles != 1:
        add("HTML_HEAD", "head and body count")
    if csp_at < 0 or (first_res >= 0 and first_res < csp_at):
        add("HTML_HEAD", "CSP meta must come before every link and script")
    if scripts != [(("defer", None), ("src", "enhancer.js"))]:
        add("HTML_SCRIPT", "exactly one deferred enhancer.js script")
    if sheets != [(("href", "app.css"), ("rel", "stylesheet"))]:
        add("HTML_LINK", "exactly one app.css stylesheet")
    if sorted(metas) != sorted(META_ALLOWED):
        add("HTML_CSP" if not any(("content", CSP) in m for m in metas) else "HTML_META", "meta set")
    for label in HONESTY:
        if label not in text:
            add("HONESTY", label)
    return out


# ------------------------------------------------------------------------------------------------ train IDs

def _slices(text, ln):
    return map(text.__getitem__, map(slice, range(len(text) - ln + 1), range(ln, len(text) + 1)))


def build_ids(resc, pets):
    """Casefolded ID table {"by_len": {len: set}, "pf": (m, prefixes), "n": count}."""
    for seq in (resc, pets):
        if type(seq) not in (list, tuple, set, frozenset) or not all(type(i) is str and i for i in seq):
            raise Refusal("build_ids needs collections of non-empty str")
    allids = set(i.casefold() for i in resc)
    allids.update(i.casefold() for i in pets)
    by_len = {}
    for i in allids:
        by_len.setdefault(len(i), set()).add(i)
    if len(by_len) > MAX_ID_LENGTHS or any(k > MAX_ID_LEN for k in by_len):
        raise Refusal("build_ids: too many ID lengths or an ID that is too long")
    m = min(by_len) if by_len else 0
    pf = frozenset(i[:m] for group in by_len.values() for i in group)
    return {"by_len": by_len, "pf": (m, pf), "n": len(set(resc) | set(pets))}


def ids_ok(ids):
    try:
        if type(ids) is not dict or set(ids) != {"by_len", "n", "pf"}:
            return False
        bl, (m, pre), n = ids["by_len"], ids["pf"], ids["n"]
        if type(bl) is not dict or type(pre) is not frozenset or type(m) is not int or type(n) is not int:
            return False
        if n < 0 or len(bl) > MAX_ID_LENGTHS:
            return False
        for k, group in bl.items():
            if type(k) is not int or not 0 < k <= MAX_ID_LEN or type(group) is not set or not group:
                return False
            if not all(type(s) is str and len(s) == k and s == s.casefold() for s in group):
                return False
        return m == (min(bl) if bl else 0) and pre == frozenset(s[:m] for g in bl.values() for s in g)
    except Exception:
        return False


def id_hits(text, ids):
    """Casefolded windows of text that are train IDs (text capped at OWN_CAP). A prefix flood of more than
    MAX_ID_CANDIDATES windows returns MAX_ID_CANDIDATES + 1 (fail closed)."""
    if type(text) is not str or not ids_ok(ids):
        raise Refusal("id_hits needs a str and a table from build_ids")
    if len(text) > OWN_CAP:
        raise Refusal("id_hits text over the size cap")
    m, prefixes = ids["pf"]
    t = text.casefold()
    if len(t) > OWN_CAP:
        raise Refusal("id_hits text over the size cap once casefolded")
    if not prefixes or len(t) < m:
        return 0
    hits = itertools.compress(range(len(t) - m + 1), map(prefixes.__contains__, _slices(t, m)))
    starts = list(itertools.islice(hits, MAX_ID_CANDIDATES + 1))
    if len(starts) > MAX_ID_CANDIDATES:
        return MAX_ID_CANDIDATES + 1
    n = 0
    for ln, group in ids["by_len"].items():
        n += sum(map(group.__contains__, map(t.__getitem__, map(slice, starts, map(ln.__add__, starts)))))
    return n


# ------------------------------------------------------------------------------------------------ frozen trees

def git_tree_id(entries):
    """Git tree object id for a flat directory: entries is a list of (name, mode int, bytes)."""
    body = []
    for name, mode, data in sorted(entries, key=lambda e: e[0].encode("utf-8")):
        blob = hashlib.sha1(b"blob %d\0" % len(data) + data).digest()
        body.append(b"%o %s\0" % (mode, name.encode("utf-8")) + blob)
    raw = b"".join(body)
    return hashlib.sha1(b"tree %d\0" % len(raw) + raw).hexdigest()


def check_frozen(files, trees):
    out = []
    for d, want in sorted(FROZEN_TREES.items()):
        ent = trees.get(d)
        if ent is None:
            out.append(_f("FROZEN_TREE", d, "unreadable"))
        elif git_tree_id(ent) != want:
            out.append(_f("FROZEN_TREE", d, "tree id drift"))
    for rel, (size, digest) in sorted(FROZEN_FILES.items()):
        data = files.get(rel)
        if type(data) is not bytes or len(data) != size or sha256(data) != digest:
            out.append(_f("FROZEN_FILE", rel, "bytes or sha256 drift"))
    return out


# ------------------------------------------------------------------------------------------------ verify

def verify_files(files, trees, ids=None):
    """files: {competition-relative path: bytes} for the 7 own files and the frozen files; trees: {dir: entries}.
    -> findings (empty for GO). An own file over OWN_CAP, or an app asset over its CAPS entry, is refused (never
    truncated)."""
    if type(files) is not dict or type(trees) is not dict:
        raise Refusal("verify_files needs a files dict and a trees dict")
    for rel in OWN:
        if type(files.get(rel)) is bytes and len(files[rel]) > OWN_CAP:
            raise Refusal("verify_files: own file over OWN_CAP")
    for n, cap in sorted(CAPS.items()):
        data = files.get(APP + "/" + n)
        if type(data) is bytes and len(data) > cap:
            raise Refusal("verify_files: %s over its %d byte cap" % (n, cap))
    out = []
    present = set()
    for d, ent in trees.items():
        present.update(d + "/" + e[0] for e in ent)
    for rel in OWN:
        data = files.get(rel)
        if type(data) is not bytes:
            out.append(_f("FILE_MISSING", rel))
            continue
        out.extend(hygiene(rel, data))
        text = data.decode("ascii", "replace")
        for h in at_sign_hits(text):
            out.append(_f("AT_SIGN", rel, h))
        for h in commercial_hits(text):
            out.append(_f("COMMERCIAL", rel, h))
        if ids is not None:
            k = id_hits(text, ids)
            if k:
                out.append(_f("TRAIN_ID", rel, str(k)))
    get = lambda n: files.get(APP + "/" + n)  # noqa: E731
    if type(get("index.html")) is bytes:
        out.extend(scan_html(get("index.html").decode("ascii", "replace"), present))
    if type(get("enhancer.js")) is bytes:
        out.extend(scan_js(get("enhancer.js").decode("ascii", "replace")))
    if type(get("app.css")) is bytes:
        out.extend(scan_css(get("app.css").decode("ascii", "replace")))
    out.extend(check_manifest(files))
    out.extend(check_frozen(files, trees))
    return out


def _uniq(findings):
    seen, out = set(), []
    for f in findings:
        k = (f["code"], f["file"], f["detail"])
        if k not in seen:
            seen.add(k)
            out.append(f)
    return sorted(out, key=lambda f: (f["code"], f["file"], f["detail"]))


def codes(findings):
    return sorted(set(f["code"] for f in findings))


def report(findings, files, trees, ids):
    findings = _uniq(findings)
    pins = {}
    for n in APP_NAMES:
        data = files.get(APP + "/" + n)
        if type(data) is bytes:
            pins[n] = {"bytes": len(data), "sha256": sha256(data)}
    tree_ids = dict((d, git_tree_id(e)[:HEX_PIN_LEN]) for d, e in sorted(trees.items()))
    rep = {"command": "verify", "schema": SCHEMA, "item": ITEM, "kit": KIT,
           "status": HOLD if findings else GO, "findings": findings, "codes": codes(findings),
           "app_pins": pins, "frozen_trees": tree_ids, "frozen_files": len(FROZEN_FILES),
           "holds": [MP4_HOLD, NATIVE_REVIEW], "baseline_only_video": BASELINE_VIDEO,
           "zero_upload": True, "offline_only": True}
    if ids is not None:
        rep["train_ids"] = {"checked": ids["n"], "hits": sum(int(f["detail"]) for f in findings
                                                             if f["code"] == "TRAIN_ID")}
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
    """Every component exists, is not a symlink, non-leaves are directories, exact listed case (fail closed)."""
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
        if names is None or part not in names:
            raise OSError("wrong case or unlistable parent")


def _read_capped(fd, cap):
    parts, got = [], 0
    while got <= cap:
        b = os.read(fd, min(READ_CHUNK, cap + 1 - got))
        if not b:
            break
        parts.append(b)
        got += len(b)
    return b"".join(parts)


def read_regular(p, cap):
    """-> (bytes, st_mode) or raise OSError / ValueError for unsafe or oversize files."""
    real_components_ok(p)
    fd = os.open(p, _O_RD)
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode) or st.st_nlink != 1:
            raise OSError("not a regular one-link file")
        if st.st_size > cap:
            raise ValueError("oversize")
        data = _read_capped(fd, cap)
    finally:
        os.close(fd)
    if len(data) > cap:
        raise ValueError("oversize")
    return data, st.st_mode


def _is_dir(p):
    real_components_ok(p)
    if not stat.S_ISDIR(os.lstat(p).st_mode):
        raise OSError("not a directory")


def read_tree(root):
    """-> (fs findings, files, trees)."""
    check_path(root, "--root")
    try:
        _is_dir(root)
    except OSError:
        raise Refusal("--root must be an existing real directory") from None
    out, files, trees = [], {}, {}

    def member(rel, cap):
        try:
            files[rel] = read_regular(root + "/" + rel, cap)[0]
        except OSError:
            out.append(_f("FILE_UNSAFE", rel, "missing, symlinked, wrong case or not a one-link regular file"))
        except ValueError:
            out.append(_f("FILE_OVERSIZE", rel))

    try:
        _is_dir(root + "/" + APP)
        names = listing(root + "/" + APP)
        if names is None:
            raise OSError("unlistable")
        for n in sorted(names):
            if n not in APP_NAMES:
                out.append(_f("SITE_LISTING", APP + "/" + _safe(n[:60]), "extra"))
    except OSError:
        out.append(_f("SITE_LISTING", APP, "directory missing or unsafe"))
    for n in APP_NAMES:
        member(APP + "/" + n, CAPS[n])
    for rel in OWN_CODE:
        member(rel, OWN_CAP)
    for rel in sorted(FROZEN_FILES):
        member(rel, FROZEN_CAP)
    for d in sorted(FROZEN_TREES):
        try:
            _is_dir(root + "/" + d)
            names = listing(root + "/" + d)
            if names is None or len(names) > FROZEN_DIR_MAX:
                raise OSError("unlistable")
            ent = []
            for n in names:
                data, mode = read_regular(root + "/" + d + "/" + n, FROZEN_CAP)
                ent.append((n, 0o100755 if mode & 0o111 else 0o100644, data))
            trees[d] = ent
        except (OSError, ValueError):
            out.append(_f("FROZEN_TREE", d, "missing, unsafe, nested or oversize"))
    return out, files, trees


def verify_tree(root, ids=None):
    fs, files, trees = read_tree(root)
    return report(fs + verify_files(files, trees, ids=ids), files, trees, ids)


class CappedReader(io.RawIOBase):
    """Raw reader over an fd that refuses once more than cap bytes have been read. It never closes the fd."""

    def __init__(self, fd, cap):
        super().__init__()
        self.fd, self.cap, self.got = fd, cap, 0
        self.h = hashlib.sha256()

    def readable(self):
        return True

    def readinto(self, buf):
        data = os.read(self.fd, min(len(buf), READ_CHUNK, self.cap + 1 - self.got))
        self.got += len(data)
        if self.got > self.cap:
            raise Refusal("--train-csv is over the size cap")
        self.h.update(data)
        buf[:len(data)] = data
        return len(data)


def load_train_ids(path, counts=TRAIN_ID_COUNTS, pin=TRAIN_PIN):
    """RescuerID + PetID sets from a train.csv (O_NOFOLLOW|O_NONBLOCK regular one-link file, streamed with a hard
    CSV_CAP). counts: tuple of two exact int; pin: (bytes, sha256) the file must match, or None."""
    if type(counts) is not tuple or len(counts) != 2 or not all(type(c) is int and c >= 0 for c in counts):
        raise Refusal("--train-csv: counts must be a tuple of two non-negative int")
    check_path(path, "--train-csv")
    try:
        real_components_ok(path)
        fd = os.open(path, _O_RD)
    except OSError:
        raise Refusal("--train-csv must be an existing readable regular file without symlinks") from None
    resc, pets = set(), set()
    limit = csv.field_size_limit(1048576)
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode) or st.st_nlink != 1 or st.st_size > CSV_CAP:
            raise Refusal("--train-csv must be a regular one-link file within its size cap")
        raw = CappedReader(fd, CSV_CAP)
        rows = csv.reader(io.TextIOWrapper(io.BufferedReader(raw), encoding="utf-8", newline=""))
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
    except (csv.Error, UnicodeDecodeError, ValueError):
        raise Refusal("--train-csv is not valid UTF-8 CSV") from None
    except OSError:
        raise Refusal("--train-csv is unreadable") from None
    finally:
        csv.field_size_limit(limit)
        os.close(fd)
    if pin is not None and (raw.got, raw.h.hexdigest()) != pin:
        raise Refusal("--train-csv: bytes or sha256 differ from the frozen train.csv pin")
    resc.discard("")
    pets.discard("")
    if (len(resc), len(pets)) != counts:
        raise Refusal("--train-csv: unexpected ID counts")
    return build_ids(resc, pets)


def write_out(path, root, text):
    """Write the report to a new file (O_EXCL | O_NOFOLLOW | O_NONBLOCK) outside --root."""
    check_path(path, "--out")
    if path == root or path.startswith(root + "/"):
        raise Refusal("--out must be outside --root")
    parent = path.rsplit("/", 1)[0] or "/"
    try:
        if parent != "/":
            _is_dir(parent)
        fd = os.open(path, _O_WR, 0o644)
    except OSError:
        raise Refusal("--out must be a new file in an existing real directory") from None
    try:
        data = text.encode("ascii")
        while data:
            data = data[os.write(fd, data):]
    finally:
        os.close(fd)


def default_root():
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


# ------------------------------------------------------------------------------------------------ matrix

def _reseal(files):
    assets = dict((n, files[APP + "/" + n]) for n in ASSETS)
    files[APP + "/" + MANIFEST] = manifest_bytes(assets)


def _edit(rel, old, new, reseal=True):
    def mut(files, trees):
        data = files[APP + "/" + rel] if "/" not in rel else files[rel]
        if data.count(old) < 1:
            raise AssertionError("matrix anchor missing: " + rel)
        key = APP + "/" + rel if "/" not in rel else rel
        files[key] = data.replace(old, new, 1)
        if reseal and "/" not in rel and rel != MANIFEST:
            _reseal(files)
    return mut


def _js(snippet):
    return _edit("enhancer.js", b"  setValues(DEFAULTS);\n", b"  " + snippet + b"\n  setValues(DEFAULTS);\n")


def _html(old, new):
    return _edit("index.html", old, new)


CSP_META = (b'<meta http-equiv="Content-Security-Policy"\ncontent="' + CSP.encode("ascii") + b'">\n')


def _move_csp(anchor, before=False):
    """Cut the CSP meta out of head and paste it right after (or before) anchor in index.html."""
    def mut(files, trees):
        key = APP + "/index.html"
        data = files[key]
        if data.count(CSP_META) != 1 or data.count(anchor) < 1:
            raise AssertionError("matrix anchor missing: CSP meta")
        data = data.replace(CSP_META, b"", 1)
        new = CSP_META + anchor if before else anchor + CSP_META
        files[key] = data.replace(anchor, new, 1)
        _reseal(files)
    return mut


def _set_js(new):
    def mut(files, trees):
        files[APP + "/enhancer.js"] = new
        _reseal(files)
    return mut


def _manifest(new):
    def mut(files, trees):
        files[APP + "/" + MANIFEST] = new
    return mut


def _flip_tree(d):
    def mut(files, trees):
        name, mode, data = trees[d][0]
        trees[d] = [(name, mode, data + b" ")] + trees[d][1:]
    return mut


def _flip_file(rel):
    def mut(files, trees):
        files[rel] = files[rel] + b"\n"
    return mut


def _drop(rel):
    def mut(files, trees):
        del files[rel]
    return mut


SYN_IDS = ("qz" + "p" * 7, "qz" + "r" * 30)


def scenarios():
    """(name, mutation, expected codes, use synthetic ID table)."""
    man_ok = b'{\n "baseline_only_video": "v5.2.2",\n "files": {}\n}\n'
    return [
        ("baseline_go", None, [], False),
        ("js_inner_html", _js(b"ui.note.innerHTML = 1;"), ["JS_SINK"], False),
        ("js_outer_html", _js(b"ui.note.outerHTML = 1;"), ["JS_SINK"], False),
        ("js_insert_adjacent_html", _js(b"ui.note.insertAdjacentHTML(1, 2);"), ["JS_SINK"], False),
        ("js_document_write", _js(b"document.write(1);"), ["JS_SINK"], False),
        ("js_eval", _js(b"eval(1);"), ["JS_SINK"], False),
        ("js_new_function", _js(b"new Function(1);"), ["JS_SINK"], False),
        ("js_fetch", _js(b"fetch(1);"), ["JS_SINK"], False),
        ("js_xhr", _js(b"new XMLHttpRequest();"), ["JS_SINK", "JS_URL"], False),
        ("js_websocket", _js(b"new WebSocket(1);"), ["JS_SINK"], False),
        ("js_send_beacon", _js(b"navigator.sendBeacon(1);"), ["JS_SINK"], False),
        ("js_storage", _js(b"localStorage.x = 1;"), ["JS_SINK"], False),
        ("js_math_random", _js(b"Math.random();"), ["JS_SINK"], False),
        ("js_global_bracket", _js(b"globalThis[1];"), ["JS_SINK"], False),
        ("js_https_url", _js(b'const u = "https:" + "x";'), ["JS_URL"], False),
        ("js_line_comment", _js(b"// note"), ["JS_URL"], False),
        ("js_backslash_escape", _js(b'const q = "a\\x41";'), ["JS_PUNCT"], False),
        ("js_template_literal", _js(b"const q = `a`;"), ["JS_PUNCT"], False),
        ("js_missing_to_blob", _edit("enhancer.js", b"c.toBlob(", b"c.toPng("), ["JS_FEATURE"], False),
        ("html_inline_handler", _html(b'<button id="b-reset" type="button">',
                                      b'<button id="b-reset" type="button" onclick="x">'), ["HTML_HANDLER"], False),
        ("html_style_attr", _html(b'<div class="pair">', b'<div class="pair" style="color:red">'),
         ["HTML_STYLE"], False),
        ("html_inline_script", _html(b'<script src="enhancer.js" defer></script>',
                                     b'<script src="enhancer.js" defer>x</script>'), ["HTML_SCRIPT"], False),
        ("html_second_script", _html(b"</head>", b'<script src="enhancer.js" defer></script>\n</head>'),
         ["HTML_SCRIPT"], False),
        ("html_csp_unsafe_inline", _html(b"default-src 'self';", b"default-src *;"),
         ["HTML_CSP"], False),
        ("html_cdn_script", _html(b'src="enhancer.js"', b'src="https:' + b"/" * 2 + b'cdn.example/x.js"'),
         ["HTML_SCRIPT", "HTML_URL"], False),
        ("html_iframe", _html(b"</main>", b"<iframe></iframe>\n</main>"), ["HTML_TAG"], False),
        ("html_unknown_link", _html(b'href="../v56_portal/index.html"', b'href="../v56_portal/missing.html"'),
         ["HTML_HREF"], False),
        ("html_unbalanced", _html(b"</section>\n<section", b"<section", ), ["HTML_TAG"], False),
        ("html_honesty_mp4", _html(b"MP4_HOLD_PENDING_KOKORO", b"MP4_READY"), ["HONESTY"], False),
        ("html_literal_at", _html(b"<h1>AI Fur Good", b"<h1>AI " + AT_SIGN.encode("ascii") + b" Fur Good"),
         ["AT_SIGN"], False),
        ("html_entity_at", _html(b"<h1>AI Fur Good", b"<h1>AI " + _AMP.encode("ascii") + b"0064; Fur Good"),
         ["AT_SIGN"], False),
        ("html_bracket_at", _html(b"<h1>AI Fur Good", b"<h1>AI [" + b"at] Fur Good"), ["AT_SIGN"], False),
        ("js_percent_at", _js(b"/* %" + b"40 */"), ["AT_SIGN"], False),
        ("css_escape_at", _edit("app.css", b"body { margin: 0; }", b"body { margin: 0; } " + b"\\" + b"40"),
         ["AT_SIGN", "CSS_FORBIDDEN"], False),
        ("css_url", _edit("app.css", b"body { margin: 0; }", b"body { margin: 0; background: url(x); }"),
         ["CSS_FORBIDDEN"], False),
        ("commercial_word", _html(b"<h1>AI Fur Good", b"<h1>AI " + "ecirp"[::-1].encode("ascii") + b" Fur Good"),
         ["COMMERCIAL"], False),
        ("commercial_handle_split", _html(b"<h1>AI Fur Good", b"<h1>AI xu-luo" + b"hu Fur Good"),
         ["COMMERCIAL"], False),
        ("non_ascii", _html(b"<h1>AI Fur Good", b"<h1>AI \xc3\xa9 Fur Good"), ["HYGIENE"], False),
        ("crlf", _html(b"<body>\n", b"<body>\r\n"), ["HYGIENE"], False),
        ("long_line", _html(b"<body>\n", b"<body>\n<p>" + b"x" * 130 + b"</p>\n"), ["HYGIENE"], False),
        ("train_id_leak", _html(b"<h1>AI Fur Good", b"<h1>AI " + SYN_IDS[0].encode("ascii") + b" Fur Good"),
         ["TRAIN_ID"], True),
        ("manifest_dup_key", _manifest(b'{"a": 1, "a": 1}\n'), ["MANIFEST_JSON"], False),
        ("manifest_nan", _manifest(b'{"a": NaN}\n'), ["MANIFEST_JSON"], False),
        ("manifest_1e309", _manifest(b'{"a": 1e309}\n'), ["MANIFEST_JSON"], False),
        ("manifest_deep", _manifest(b'{"a": [[[[[1]]]]]}\n'), ["MANIFEST_JSON"], False),
        ("manifest_shape", _manifest(man_ok), ["MANIFEST_BYTES", "MANIFEST_PIN"], False),
        ("manifest_zero_upload_false", _edit(MANIFEST, b'"zero_upload": true', b'"zero_upload": false'),
         ["MANIFEST_BYTES"], False),
        ("manifest_stale_pin", _edit("app.css", b"body { margin: 0; }", b"body { margin: 1px; }", reseal=False),
         ["MANIFEST_BYTES", "MANIFEST_PIN"], False),
        ("frozen_tree_v56", _flip_tree("web/v56"), ["FROZEN_TREE"], False),
        ("frozen_tree_portal", _flip_tree("web/v56_portal"), ["FROZEN_TREE"], False),
        ("frozen_script", _flip_file("scripts/v56_verify.py"), ["FROZEN_FILE"], False),
        ("frozen_writeup", _flip_file("writeup/WRITEUP_V521_DRAFT.md"), ["FROZEN_FILE"], False),
        ("own_doc_missing", _drop("docs/v56_photo_enhancer.md"), ["FILE_MISSING"], False),
        # Delta-1 (Item 786 R0 I-1..I-3, N-1, N-2)
        ("d1_csp_in_body", _move_csp(b"<body>\n"), ["HTML_HEAD"], False),
        ("d1_csp_in_noscript", _move_csp(b"<noscript>"), ["HTML_HEAD"], False),
        ("d1_csp_in_title", _move_csp(b"<title>"), ["HTML_CSP", "HTML_HEAD"], False),
        ("d1_csp_after_script", _move_csp(b"</head>\n", before=True), ["HTML_HEAD"], False),
        ("d1_second_head", _html(b"<body>\n", b"<body>\n<head></head>\n"), ["HTML_HEAD"], False),
        ("d1_body_before_head", _html(b"<head>\n", b"<body></body>\n<head>\n"), ["HTML_HEAD"], False),
        ("d1_a_src", _html(b' <a href="../v56_portal/index.html">', b'\n<a src="x" href="../v56_portal/index.html">'),
         ["HTML_ATTR"], False),
        ("d1_js_default_view", _js(b'document.defaultView["fe" + "tch"]("/steal");'), ["JS_SINK"], False),
        ("d1_js_computed_inner", _js(b'ui.note["inner" + "HTML"] = "x";'), ["JS_SINK"], False),
        ("d1_js_computed_single", _js(b"ui.note ['inner' + 'HTML'] = 1;"), ["JS_SINK"], False),
        ("d1_js_set_html_unsafe", _js(b'ui.note.setHTMLUnsafe("x");'), ["JS_SINK"], False),
        ("d1_js_crypto", _js(b"crypto.getRandomValues(new Uint32Array(1));"), ["JS_SINK"], False),
        ("d1_js_broadcast", _js(b'new BroadcastChannel("x");'), ["JS_SINK"], False),
        ("d1_js_required_in_comment", _set_js(b"/*\n" + b"\n".join(t.encode("ascii") for t in JS_REQUIRED)
                                              + b'\n*/\n"use strict";\nui.go();\n'), ["JS_FEATURE"], False),
        ("d1_js_unclosed_comment", _js(b"/* unclosed"), ["JS_FEATURE", "JS_PUNCT"], False),
        ("d1_manifest_string_brackets", _manifest(b'{"a":"}}}}}}","b":[[[[[[1]]]]]]}\n'), ["MANIFEST_JSON"], False),
        ("d1_manifest_masked_depth", _manifest(b'[[["]]]",[[[[1]]]],"[[["]]]\n'), ["MANIFEST_JSON"], False),
        ("d1_at_css_hex6", _html(b"<h1>AI Fur Good", b"<h1>AI " + b"\\" + b"000040a Fur Good"), ["AT_SIGN"], False),
        ("d1_at_spaced", _html(b"<h1>AI Fur Good", b"<h1>AI [ " + b"at ] Fur Good"), ["AT_SIGN"], False),
        # Delta-2 (Item 786 D1 re-review D1-I-1, D1-I-2, D1-N-2)
        ("d2_js_string_comment", _js(b'const h1 = "/*"; ui.note["inner" + "HTML"] = "<b>x</b>"; const h2 = "*/";'),
         ["JS_FEATURE", "JS_PUNCT"], False),
        ("d2_js_regex_comment", _js(b'const r1 = /[/*]/; ui.note["inner" + "HTML"] = "<b>x</b>"; const h2 = "*/";'),
         ["JS_FEATURE", "JS_PUNCT"], False),
        ("d2_js_paren_index", _js(b'ui.note[("inner" + "HTML")] = "<b>x</b>";'), ["JS_SINK"], False),
        ("d2_js_ternary_index", _js(b'ui.note[1 ? "inner" + "HTML" : "x"] = "<b>x</b>";'), ["JS_SINK"], False),
        ("d2_head_p", _html(b"<head>\n", b"<head>\n<p></p>\n"), ["HTML_HEAD"], False),
        ("d2_head_text", _html(b"<head>\n", b"<head>\nx\n"), ["HTML_HEAD"], False),
        ("d2_head_noscript", _html(b"<head>\n", b"<head>\n<noscript><p>x</p></noscript>\n"), ["HTML_HEAD"], False),
        ("d2_second_title", _html(b"</title>\n", b"</title>\n<title>second</title>\n"), ["HTML_HEAD"], False),
        ("d2_tag_before_body", _html(b"</head>\n<body>\n", b"</head>\n<p>x</p>\n<body>\n"), ["HTML_HEAD"], False),
        ("d2_after_html", _html(b"</body>\n</html>\n", b"</body>\n</html>\n<html><p>x</p></html>\n"), ["HTML_HEAD"],
         False),
        ("d3_js_regex_sandwich", _js(b'const r1 = /[/*]/; ui.note[/inner/.source + /HTML/.source] = "<b>x</b>";'
                                     b" const r2 = /[*/]/;"), ["JS_FEATURE", "JS_PUNCT"], False),
        ("d3_js_regex_quote", _js(b'const r1 = /"/; const s = "a"; const r2 = /"/;'), ["JS_FEATURE", "JS_PUNCT"],
         False),
        ("d3_js_of_index", _js(b'const of = ui.note; of["inner" + "HTML"] = "<b>x</b>";'), ["JS_SINK"], False),
        ("d3_js_await_index", _js(b'const await = ui.note; await["inner" + "HTML"] = "<b>x</b>";'), ["JS_SINK"],
         False),
        ("d3_js_computed_key", _js(b'const o = { a: 1, ["inner" + "HTML"]: "<b>x</b>" };'), ["JS_SINK"], False),
        ("d3_js_function_ctor", _js(b'const f = function () {}["con" + "structor"]("return 42"); f();'),
         ["JS_SINK"], False),
        ("d3_js_object_assign", _js(b"Object.assign(ui.note, { a: 1 });"), ["JS_SINK"], False),
        ("d4_js_if_regex_sandwich", _js(b'if (1) /[/*]/; ui.note[/inner/.source + /HTML/.source] = "<b>x</b>";'
                                        b" if (1) /[*/]/;"), ["JS_FEATURE", "JS_PUNCT"], False),
        ("d4_js_await_regex", _js(b"async function zf() { await /[/*]/; ui.note[/inner/.source + /HTML/.source] ="
                                  b' "<b>x</b>"; await /[*/]/; } zf();'), ["JS_FEATURE", "JS_PUNCT"], False),
        ("d4_js_break_asi", _js(b"for (let zi = 0; zi < 1; zi += 1) { if (0) break\n/[/*]/; ui.note[/inner/.source"
                                b' + /HTML/.source] = "<b>x</b>"; if (0) break\n/[*/]/; }'), ["JS_FEATURE", "JS_PUNCT"],
         False),
        ("d4_js_computed_method", _js(b'const zo = { ["inner" + "HTML"]() { return 1; } };'), ["JS_SINK"], False),
        ("d4_js_class_field", _js(b'class ZC { ["inner" + "HTML"] = "<b>x</b>"; }'), ["JS_SINK"], False),
    ]


def simulate_matrix(root=None):
    root = check_path(root or default_root(), "--root")
    fs, base_files, base_trees = read_tree(root)
    if fs:
        raise Refusal("simulate-matrix needs a clean tree (verify first)")
    syn = build_ids([SYN_IDS[1]], [SYN_IDS[0]])
    rows, ok_all = [], True
    for name, mut, want, use_syn in scenarios():
        files = dict(base_files)
        trees = dict(base_trees)
        if mut is not None:
            mut(files, trees)
        got = codes(_uniq(verify_files(files, trees, ids=syn if use_syn else None)))
        ok = got == sorted(want)
        ok_all = ok_all and ok
        rows.append({"scenario": name, "expect": sorted(want), "got": got, "ok": ok})
    rep = {"command": "simulate-matrix", "schema": SCHEMA, "item": ITEM, "scenarios": len(rows),
           "passed": sum(r["ok"] for r in rows), "status": "MATRIX_GO" if ok_all else "MATRIX_HOLD", "rows": rows}
    return rep, (0 if ok_all else 1)


# ------------------------------------------------------------------------------------------------ ReDoS bench

def _probes():
    h, j, c, o = CAPS["index.html"], CAPS["enhancer.js"], CAPS["app.css"], OWN_CAP
    syn = build_ids([SYN_IDS[1]], [SYN_IDS[0]])
    present = set()
    rows = [
        ("html_lt_flood", lambda: "<" * h, lambda t: scan_html(t, present)),
        ("html_open_tag_flood", lambda: "<p>" * (h // 3), lambda t: scan_html(t, present)),
        ("html_attr_flood", lambda: "<p " + "a " * (h // 2 - 2) + ">", lambda t: scan_html(t, present)),
        ("html_quote_flood", lambda: '<p class="' + "x" * (h - 12), lambda t: scan_html(t, present)),
        ("html_close_flood", lambda: "</p>" * (h // 4), lambda t: scan_html(t, present)),
        ("html_script_flood", lambda: '<script src="enhancer.js" defer>' * (h // 33), lambda t: scan_html(t, present)),
        ("at_entity_flood", lambda: (_AMP + "640") * (o // 5), at_sign_hits),
        ("at_zero_run", lambda: _AMP + "0" * (o - 2), at_sign_hits),
        ("at_zero_pairs", lambda: (_AMP + "x00") * (o // 5), at_sign_hits),
        ("at_backslash_flood", lambda: "\\" * o, at_sign_hits),
        ("at_percent_flood", lambda: "%4" * (o // 2), at_sign_hits),
        ("commercial_token_flood", lambda: "a " * (o // 2), commercial_hits),
        ("commercial_long_token", lambda: "a" * o, commercial_hits),
        ("js_ident_flood", lambda: "a." * (j // 2), scan_js),
        ("js_slash_flood", lambda: "/" * j, scan_js),
        ("css_flood", lambda: "u" * c, scan_css),
        ("hygiene_long_line", lambda: b"x" * o, lambda t: hygiene("x", t)),
        ("hygiene_lf_flood", lambda: b"\n" * o, lambda t: hygiene("x", t)),
        ("id_prefix_flood", lambda: (SYN_IDS[0] + " ") * (o // 10), lambda t: id_hits(t, syn)),
        ("id_plain_text", lambda: "the quick brown fox " * (o // 20), lambda t: id_hits(t, syn)),
        ("json_bracket_flood", lambda: b"[" * CAPS[MANIFEST], _safe_json),
        ("json_long_int", lambda: b"1" * CAPS[MANIFEST], _safe_json),
        ("json_string_flood", lambda: b'"' + b"a" * (CAPS[MANIFEST] - 3) + b'"\n', _safe_json),
        ("git_tree_big", lambda: [("x", 0o100644, b"a" * FROZEN_CAP)], git_tree_id),
        # Delta-1 probes
        ("d1_html_title_flood", lambda: "<title>" * (h // 7), lambda t: scan_html(t, present)),
        ("d1_html_head_flood", lambda: "<head>" * (h // 6), lambda t: scan_html(t, present)),
        ("d1_html_meta_flood", lambda: "<meta>" * (h // 6), lambda t: scan_html(t, present)),
        ("d1_html_over_cap", lambda: "<>" * (2 * h), lambda t: scan_html(t, present)),
        ("d1_json_string_brackets", lambda: b'{"a":"' + b"}" * (CAPS[MANIFEST] - 9) + b'"}', _safe_json),
        ("d1_json_escape_flood", lambda: b'"' + b"\\" * (CAPS[MANIFEST] - 2) + b'"', _safe_json),
        ("d1_json_own_cap_scan", lambda: b'"' + b"a" * (o - 2) + b'"', lambda b: _safe_json_cap(b, o)),
        ("d1_at_css_hex6_flood", lambda: ("\\" + "00040a") * (o // 7), at_sign_hits),
        ("d1_at_spaced_flood", lambda: "[ ax ] " * (o // 7), at_sign_hits),
        ("d1_js_block_comment_flood", lambda: "/**/" * (j // 4), scan_js),
        ("d1_js_unclosed_comment", lambda: "/*" + "*" * (j - 2), scan_js),
        ("d1_js_bracket_flood", lambda: 'a["' * (j // 3), scan_js),
        ("d1_js_space_flood", lambda: " " * j, scan_js),
        # Delta-2 probes
        ("d2_at_css_hex6_bs_start", lambda: "\\" + "00040a" + "\\" * (o - 7), at_sign_hits),
        ("d2_at_css_hex6_bs_end", lambda: "\\" * (o - 7) + "\\" + "00040a", at_sign_hits),
        ("d2_js_string_flood", lambda: '"a";' * (j // 4), scan_js),
        ("d2_js_quote_pairs", lambda: "''" * (j // 2), scan_js),
        ("d2_js_nested_index", lambda: "a[" * (j // 4) + "]" * (j // 4), scan_js),
        ("d2_js_keyword_index", lambda: "return [" * (j // 8), scan_js),
        ("d2_js_space_index", lambda: "a" + " " * (j - 2) + "[", scan_js),
        ("d2_js_comment_quote", lambda: "/*" + "*" * (j - 5) + "'*/", scan_js),
        ("d2_html_head_text", lambda: "<html><head>" + "x" * (h - 12), lambda t: scan_html(t, present)),
        ("d2_html_text_flood", lambda: "<p>x" * (h // 4), lambda t: scan_html(t, present)),
        # Delta-3 probes (64 KiB each)
        ("d3_js_division_flood", lambda: "a/" * (j // 2), scan_js),
        ("d3_js_paren_division_flood", lambda: "()/" * (j // 3), scan_js),
        ("d3_js_spaced_division_flood", lambda: "a /" * (j // 3), scan_js),
        ("d3_js_long_word_division", lambda: "a" * (j - 3) + " /b", scan_js),
        ("d3_js_space_then_slash", lambda: "a" + " " * (j - 2) + "/", scan_js),
        ("d3_js_regex_flood", lambda: "=/a/" * (j // 4), scan_js),
        ("d3_js_keyword_slash_flood", lambda: "return /" * (j // 8), scan_js),
        ("d3_js_of_index_flood", lambda: "of[0]" * (j // 5), scan_js),
        # await before '/' is refused since Delta-4 (D3-I-1: await /r/ is a regex); the flood stays a timing probe.
        ("d3_js_await_division_flood", lambda: "await/" * (j // 6), scan_js),
        ("d3_js_open_bracket_flood", lambda: "[" * j, scan_js),
        ("d3_js_nested_colon_flood", lambda: "a" + "[" * (j // 2 - 2) + "]" * (j // 2 - 2) + ":", scan_js),
        ("d3_js_colon_bracket_flood", lambda: "a[0] :" * (j // 6), scan_js),
        ("d3_js_close_brace_index", lambda: "}[0]" * (j // 4), scan_js),
        ("d3_js_index_direct", lambda: "a[" * (j // 4) + "]" * (j // 4), js_string_index),
        ("d3_js_division_direct", lambda: "a /" * (j // 3), _division_only),
        # Delta-4 probes (64 KiB each)
        ("d4_js_if_paren_flood", lambda: "if(1)/" * (j // 6), scan_js),
        ("d4_js_header_stack_flood", lambda: "(a)/b" * (j // 5 - 1) + "if(1)", scan_js),
        ("d4_js_header_stack_direct", lambda: "(a)/b" * (j // 5 - 1) + "if(1)", _division_only),
        ("d4_js_nested_header_flood", lambda: "if(" * (j // 6) + ")/b" * (j // 6), scan_js),
        ("d4_js_open_paren_flood", lambda: "(" * (j - 3) + "a/b", scan_js),
        ("d4_js_spaced_header_flood", lambda: "if" + " " * (j - 8) + "(1)/b", scan_js),
        ("d4_js_div_keyword_flood", lambda: "a / of" * (j // 6), scan_js),
        ("d4_js_call_bracket_flood", lambda: "](" * (j // 2), scan_js),
        ("d4_js_call_bracket_direct", lambda: "a[0] (" * (j // 6), js_string_index),
        ("d4_js_bracket_assign_flood", lambda: '[""]=' * (j // 5), scan_js),
        ("d4_js_bracket_assign_direct", lambda: '[""] = ' * (j // 7), js_string_index),
        ("d4_js_nested_assign_direct", lambda: "[" * (j // 4) + '"' + "]=" * (j // 4), js_string_index),
        # Delta-5 probes (64 KiB each)
        ("d5_js_for_await_flood", lambda: "for await (x) /b" * (j // 16), scan_js),
        ("d5_js_for_await_direct", lambda: "for await (x) /b" * (j // 16), _division_only),
        ("d5_js_for_await_balanced", lambda: "for await (x of y) z / b;" * (j // 25), scan_js),
        # Delta-6 (D5-N-2): the two floods below now reach 64 KiB; the non-ASCII floods time _strip_comments
        # directly, since js_code_view (and so scan_js) refuses non-ASCII text up front since Delta-6 (D5-N-1).
        ("d5_js_multiline_comment_flood", lambda: "/*\n*/" * (j // 5), scan_js),
        ("d5_js_ls_comment_flood", lambda: "/*\u2028*/ a / b" * (j // 11), _strip_comments),
        ("d5_js_long_comment_no_lt", lambda: "/*" + "x" * (j - 4) + "*/", scan_js),
        ("d5_js_long_comment_tail_lt", lambda: "/*" + "x" * (j - 5) + "\u2029*/", _strip_comments),
        ("d5_js_vt_index_flood", lambda: "a\x0b[0]" * (j // 5), scan_js),
        ("d5_js_line_comment_flood", lambda: "//\n" * (j // 3), scan_js),
        ("d5_js_line_comment_ls_flood", lambda: "// a\u2028" * (j // 5), _strip_comments),
        # Delta-6 probes (64 KiB each)
        ("d6_js_line_comment_ls_tight", lambda: "//\u2028" * (j // 3 + 1), _strip_comments),
        ("d6_js_line_comment_cr_tight", lambda: "//\r" * (j // 3 + 1), _strip_comments),
        ("d6_js_block_comment_ps_flood", lambda: "/*\u2029*/" * (j // 5 + 1), _strip_comments),
        ("d6_js_html_comment_flood", lambda: "<!--" * (j // 4), scan_js),
        ("d6_js_html_close_flood", lambda: "-->" * (j // 3), scan_js),
        ("d6_js_nbsp_flood", lambda: "if\xa0(1)" * (j // 6), scan_js),
        ("d6_js_nbsp_index_direct", lambda: "a\xa0[0]" * (j // 5 + 1), js_string_index),
    ]
    # Every probe on a JS entry point is at least the enhancer.js cap (64 KiB): a shorter input is padded with
    # spaces (D5-N-2). HTML, CSS and MANIFEST probes stay at their own (smaller) file caps: a longer input would only
    # exercise the over-cap early exit.
    js_runs = (scan_js, _division_only, js_string_index, _strip_comments)
    return [(name, _pad_build(build, j) if run in js_runs else build, run) for name, build, run in rows]


def _pad_build(build, n):
    """build, wrapped so its str result is padded with trailing spaces to at least n characters."""
    def padded():
        s = build()
        return s + " " * (n - len(s)) if len(s) < n else s
    return padded


def _safe_json(b):
    try:
        strict_json(b)
    except (ValueError, UnicodeDecodeError, RecursionError):
        return None
    return None


def _safe_json_cap(b, cap):
    try:
        strict_json(b, cap=cap)
    except (ValueError, UnicodeDecodeError, RecursionError):
        return None
    return None


def _time(fn):
    w, c = time.perf_counter(), time.process_time()
    fn()
    return max(time.perf_counter() - w, time.process_time() - c) * 1000.0


BENCH_RUNS = 3


def _median(fn):
    return sorted(_time(fn) for _ in range(BENCH_RUNS))[BENCH_RUNS // 2]


def redos_bench(limit_ms=20.0):
    """Each probe: median of BENCH_RUNS runs with GC on and with GC off; the larger (each run the larger of wall and
    CPU time) must be <= limit_ms."""
    if type(limit_ms) not in (int, float) or not 0 < limit_ms <= 1000:
        raise Refusal("redos_bench limit_ms must be in (0, 1000]")
    rows = []
    was = gc.isenabled()
    try:
        for name, build, run in _probes():
            data = build()
            gc.enable()
            on = _median(lambda: run(data))
            gc.disable()
            off = _median(lambda: run(data))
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
    "verify": ("--root", "--train-csv", "--out"),
    "simulate-matrix": ("--root",),
    "redos-bench": (),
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
    rest = argv[1:]
    if len(rest) % 2:
        raise Refusal("every flag needs exactly one value")
    got = {}
    for i in range(0, len(rest), 2):
        f, v = rest[i], rest[i + 1]
        if f not in COMMANDS[cmd]:
            raise Refusal("unknown flag")
        if f in got:
            raise Refusal("duplicate flag")
        if not v:
            raise Refusal("empty value")
        got[f] = v
    return cmd, got


def run_cli(argv, out=None, err=None):
    out = out or sys.stdout
    err = err or sys.stderr
    try:
        cmd, a = parse_args(argv)
        if cmd == "verify":
            root = check_path(a.get("--root", default_root()), "--root")
            if "--out" in a:
                check_path(a["--out"], "--out")
            ids = load_train_ids(a["--train-csv"]) if "--train-csv" in a else None
            rep = verify_tree(root, ids)
            rc = 0 if rep["status"] == GO else 1
            text = dumps(rep) + "\n"
            if "--out" in a:
                write_out(a["--out"], root, text)
        elif cmd == "simulate-matrix":
            rep, rc = simulate_matrix(a.get("--root"))
            text = dumps(rep) + "\n"
        else:
            rep, rc = redos_bench()
            text = dumps(rep) + "\n"
    except Refusal as e:
        err.write("error: %s\n" % _safe(str(e)))
        return 2
    except (OSError, ValueError, TypeError, ArithmeticError, RecursionError, MemoryError, KeyError) as e:
        err.write("error: refused (%s)\n" % type(e).__name__)
        return 2
    out.write(text)
    return rc


if __name__ == "__main__":
    sys.exit(run_cli(sys.argv[1:]))
