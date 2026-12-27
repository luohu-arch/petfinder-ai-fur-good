"""Offline verifier for the static v5.4 judge-killer UX bundle served under /v54/.

The bundle in web/v54/ (index.html, app.css, app.js, MANIFEST.json) is generated, byte for byte, by the
sealed petfinder-v54-judge-killer-ux-kit v1.1.0 from the frozen web/data/cost_summary.json. This script
never writes anything into the repository; it checks the committed bundle in place:

- exact file set, ASCII only, LF only, single trailing LF, pinned size and SHA-256 per file;
- MANIFEST.json hashes and the cost summary pin it declares;
- zero external URLs, protocol-relative hosts, IPv4 hosts, CDN, font, analytics, tracker or network-API
  tokens, checked on the raw text and on a decoded view (HTML entities, JS/JSON and CSS escapes);
- index.html is parsed by a single-pass, linear-time tokenizer (at most 1024 '&' references in the file):
  allow-listed tags only, canonical <html><head>...</head><body>...</body></html> structure with only
  meta/title/link/script in <head>, exactly one CSP meta tag in <head> before any link/script with the exact
  policy, no other http-equiv, exactly one empty
  <script src="app.js" defer>, no inline event handler, style attribute or <style>, no comments, no
  javascript:/data:/vbscript: values and no URL-bearing attribute other than the two local assets;
- the ROI panel shows the simulated figures, and the ECON literal in app.js reconciles field by field to
  static_cached_classical in the frozen cost summary;
- zero emails, home paths and other identities (raw and decoded, case-insensitive) and, with --train-csv,
  zero training PetID/RescuerID values (case-insensitive, raw and decoded);
- frozen pre-v5.4 surfaces (live /v52/, v5.1 weights, cost summary, v5.2.1 draft and launch files) unchanged;
- (with --kit DIR) the sealed kit directory is verified (exact file set, no symlinks, pinned SHA256SUMS),
  copied into a private temp dir and run there; its output must equal the committed bundle byte for byte.

Every path is opened without following symlinks: each component of the absolute path is checked with
lstat, leaves are opened with O_NOFOLLOW|O_NONBLOCK and must be regular files (no FIFO, device or link).
All regular expressions are linear time; adversarial 72 KiB inputs finish well under 25 ms.

Usage (stdlib only, Python 3.9+):

    python3 -I -B scripts/v54_ux_verify.py check [--train-csv P] [--kit DIR]

Prints one sorted ASCII JSON document. Exit 0 = V54_UX_BUNDLE_GO, 1 = V54_UX_BUNDLE_NO_GO, 2 = refused
(including an empty flag value, an empty or header-only training CSV, a training CSV with NUL bytes,
duplicate header columns or a csv.Error, or any symlinked path).
"""

import csv
import hashlib
import html as _html
import io
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
from pathlib import Path

sys.dont_write_bytecode = True

COMP = Path(__file__).resolve().parent.parent
BUNDLE_REL = "web/v54"
COST_REL = "web/data/cost_summary.json"
KIT_NAME = "petfinder-v54-judge-killer-ux-kit"
KIT_VERSION = "1.1.0"
KIT_SCRIPT = "petfinder_v54_ux_kit.py"
KIT_SHA256SUMS = "d97f7f9009092865ab00af5e15c165b56fe77f2df0da80f69c47318252417b69"
MAX_READ = 64 * 1024 * 1024

BUNDLE_FILES = {
    "MANIFEST.json": (600, "aabee314896ac9d8f76917e215032aa5222dd268ae7496a549b59f493890831a"),
    "app.css": (1346, "b14f8833b464b42489e9b863348081e3afb091733d90e131f32629037f51ca51"),
    "app.js": (24543, "15c355e9e8b5d3593bf74d1d131d31ffcef7a7d9f67502c79f2de4cef9741a1f"),
    "index.html": (8573, "de9467e2ae0b1a5ccbf9d358242e2e2258c9dc8b2fa2ab3b7637a2614bb30ff1"),
}

FROZEN = {
    "web/data/model_weights_v51.json": "bf84f90a4bc824d05e155852c7420daefa850ff3cb8451462ad149305fd6a06d",
    "web/data/cost_summary.json": "d7289c5fb717443c0f99e3498ada765246574966a0db43c10c9f1bfee8e5b229",
    "writeup/WRITEUP_V521_DRAFT.md": "c5b0608aeec8b99fcf49fda1d642a9da433493731d3408c625748784a11f055b",
    "docs/v521_launch_card.md": "93194a758c44ffd2199618b65f90d23a3a9ea3cf0607f1284fd04e9c4b02bf23",
    "scripts/v521_launch_preflight.py": "fff6afa847cc5c84fd11a6a285f709ad4f5fdd02d2fb9f7eee1ee541bf4512ff",
    "tests/test_v521_launch_preflight.py": "2d4933961b6c93c6dee4552b260df86363f98c06d97fb5cddf437ddb4b0f0657",
    "web/v52/app_v52.js": "47e56fafa8acc1c663c35dc78a6dbf2b4aa8af0476545e5099eb3654a3e3762f",
    "web/v52/evidence_v52.js": "3e56c81a5a3c73cfdd2b020046b0c9a7ac942f77f1057b77cd64edd8360157ad",
    "web/v52/i18n_v52_app.js": "3fc580cf80e4ffb05e36b649fd4fa0e886f51495b8965d3ab557d64c223e6acc",
    "web/v52/index.html": "88cb66e2add70575de0a22f80bab461e9b24b2c1a9d0d3a0c72200adbae1b287",
    "web/v52/offline.html": "fdc17fbfd704a4b1b69d86d2010f0c750c9e21aa75dbff79ac5513e9291e5d9e",
    "web/v52/offline_v52.js": "b6161d035ec6323d2bc838a43e5c691e278a8fffa3680ab608c9058e206a686d",
    "web/v52/precache_v52.json": "e0a3d666f439db3349e7b06c1f5701cbf3564ec86f1a47294a3edea26a0f06e7",
    "web/v52/styles_v52.css": "e4d2702f6d077abd4375fdfaaf74f5121d13589b18f2a9b069b27c84c3583dd6",
    "web/v52/sw_v52.js": "d58f4d32001343b4912a2e026bca42f4b3417ac722cd68490f930698422499df",
}

CSP = ("default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' blob:; connect-src 'none'; "
       "font-src 'none'; object-src 'none'; media-src 'none'; frame-src 'none'; worker-src 'none'; "
       "base-uri 'none'; form-action 'none'")

# Simulated ROI figures that must appear in the panel (static_cached_classical, frozen cost summary).
ECON_TOKENS = ("$300.00", "$16.20", "$1.50", "$0.0847", "$0.00", "$282.30", "94.1%", "$45.00", "$17.81",
               "$325.69", "94.4%")
AWARDS = ("Main 1st", "Main 2nd", "Main 3rd", "Budget Deployment", "Community Engagement", "Premium Feature")
CONTROLS = ("C1", "C2", "C3", "C4", "C5", "C6", "C7")
ECON_BEGIN = "/*ECON-BEGIN*/"
ECON_END = "/*ECON-END*/"
ECON_ARCH = "static_cached_classical"

# All patterns below are linear time. URL and host matches are anchored on a single ':' or '.' character
# (one bounded attempt per occurrence), so long letter runs cost nothing.
URL_RE = re.compile(r"(?<=[A-Za-z0-9+.\-]):(?://|\\/\\/)")
WWW_TOKEN = "www."  # counted case-insensitively as a plain substring (broader than a host match)
# TLD candidates after a '.' that follows a host-label character; the TLD is then checked against a set,
# so overlapping labels (x.evil.ru) are all seen.
HOST_RE = re.compile(r"(?<=[A-Za-z0-9\-])\.([A-Za-z]{2,10})(?![A-Za-z0-9\-])")
HOST_TLDS = frozenset((
    "com net org io dev app my cn co ai gl ly be gg xyz ru uk de sg edu gov mil int info biz me tv us eu jp fr "
    "nl in au ca ch se no es it pl br kr tw hk id th vn ph nz ie at dk fi cz pt gr tr il za ar mx cl cc ws to "
    "fm sh site online club link page cloud tech store shop pw tk ml ga cf gq su onion local localhost lan "
    "internal arpa").split())
MAX_ESCAPES = 2048  # JS/CSS decoded views: more backslashes in one file is refused (app.js has 668)
MAX_HTML_ESCAPES = 1024  # index.html: more '&' than this is refused before any decode (the kit emits 26)
MAX_TAGS = 1024  # index.html tokenizer: more tags than this is refused (the kit emits 262 tokens)
MAX_ATTRS = 1024  # index.html tokenizer: more attributes than this is refused (the kit emits 234)
IPV4_RE = re.compile(r"(?<![0-9.])(?:[0-9]{1,3}\.){3}[0-9]{1,3}(?![0-9.])")
# Hosted-asset, font, tracker and network-API tokens (lowercase substrings, raw and decoded views). The
# plain word "CDN" is allowed: the ROI panel names a paid-CDN hosting cost row; actual CDN hosts are caught
# by the URL and host-name checks above.
BANNED = ("cdnjs", "googleapis", "gstatic", "jsdelivr", "unpkg", "cloudflare", "analytics", "gtag", "tracker",
          "tracking", "facebook.", "doubleclick", "sentry", "hotjar", "@import", "@font-face", "sendbeacon",
          "beacon", "xmlhttprequest", "websocket", "eventsource", "fetch", "importscripts", "import(",
          "javascript:", "vbscript:", "data:", "postmessage", "window.open", "document.cookie",
          "serviceworker", "indexeddb")
BANNED_CSS = ("url(", "expression(")
# Checked on three compact views (all whitespace/control characters removed; see _compact_views), so
# `import ("x")`, `import/**/("x")`, `window .open`, `window//x<LF>.open` and `document\n.cookie` are
# seen as well, even after a "/*" inside a string or a quote inside a regex literal.
BANNED_COMPACT = ("import(", "window.open", "document.cookie", "fetch(")
# The bare word "import" (static or dynamic, import.meta) never appears in the bundle; fixed-width
# lookarounds keep this linear.
IMPORT_WORD_RE = re.compile(r"(?<![a-z0-9_$])import(?![a-z0-9_$])")
# Anchored on "@": the lookbehind requires a local-part character, the domain is bounded, so each "@"
# costs O(1) and the scan is linear.
EMAIL_RE = re.compile(r"(?<=[A-Za-z0-9._%+\-])@[A-Za-z0-9\-]{1,63}(?:\.[A-Za-z0-9\-]{1,63}){0,8}\.[A-Za-z]{2,24}")
HOME_RE = re.compile(r"(?i)(?:/u[s]ers/|/h[o]me/|c:\\u[s]ers\\|~/)")  # [s]/[o] keep this line scan-clean
DENY_IDENTITY = ("xu" + "luohu",)  # the commercial identity must never appear in academic deliverables

# Escape decoding for the decoded views. Oversized numeric references are refused (fail closed) so that
# int() never sees an unbounded digit run.
_BIG_NUMREF_RE = re.compile(r"&#[xX]?0*[0-9A-Fa-f]{8}")
_BIG_JS_ESC_RE = re.compile(r"\\u\{0*[0-9A-Fa-f]{7}")
# A backslash before a line terminator (\<LF>, \<CR>, \<CRLF>, and \<FF> in CSS) is a LineContinuation
# and decodes to the empty string, exactly as in JS and CSS strings.
_JS_ESC_RE = re.compile(r"\\(u\{[0-9A-Fa-f]{1,6}\}|u[0-9A-Fa-f]{4}|x[0-9A-Fa-f]{2}|\r\n|.)", re.S)
# After a hex escape one whitespace is consumed; CRLF counts as one (CSS Syntax 3, sections 3.3/4.3.7).
_CSS_ESC_RE = re.compile(r"\\(?:([0-9A-Fa-f]{1,6})(?:\r\n|[ \t\n\r\f])?|(\r\n|.))", re.S)
_JS_LINE_CONT = frozenset(("\n", "\r", "\r\n", "\u2028", "\u2029"))
_CSS_LINE_CONT = frozenset(("\n", "\r", "\r\n", "\f"))
_WS_CTRL_RE = re.compile(r"[\x00-\x20\x7f]+")
# Compact views also drop C1 controls and every JS WhiteSpace/LineTerminator outside ASCII (NBSP, BOM,
# U+1680, U+2000..U+200B, U+2028/U+2029, U+202F, U+205F, U+3000), e.g. a decoded `window//x\u2028.open`.
_COMPACT_WS_RE = re.compile(r"[\x00-\x20\x7f-\xa0\u1680\u2000-\u200b\u2028\u2029\u202f\u205f\u3000\ufeff]+")

# index.html tokenizer pieces (each matched at a fixed position, no backtracking across tokens).
_TAG_NAME_RE = re.compile(r"[A-Za-z][A-Za-z0-9\-]*")
_SKIP_RE = re.compile(r"[ \t\n\r\f/]*")
_WS_RE = re.compile(r"[ \t\n\r\f]*")
_ATTR_NAME_RE = re.compile(r"[^ \t\n\r\f/>=]+")
_UNQUOTED_RE = re.compile(r"[^ \t\n\r\f>]*")
ALLOWED_TAGS = frozenset((
    "html", "head", "meta", "title", "link", "script", "body", "header", "h1", "h2", "p", "div", "button",
    "main", "section", "label", "input", "select", "option", "canvas", "output", "ol", "ul", "li", "span",
    "strong", "table", "tbody", "tr", "th", "td", "textarea"))
_RAWTEXT = ("script", "style", "title", "textarea", "xmp", "iframe", "noembed", "noframes", "noscript",
            "plaintext")
URL_ATTRS = frozenset(("href", "src", "action", "formaction", "srcset", "imagesrcset", "poster", "data",
                       "background", "ping", "manifest", "codebase", "cite", "longdesc", "xlink:href", "lowsrc",
                       "dynsrc", "icon", "usemap", "archive", "classid", "profile", "itemtype"))
LOCAL_ASSETS = {("link", "href"): "app.css", ("script", "src"): "app.js"}
HEAD_TAGS = frozenset(("meta", "title", "link", "script"))


class Refuse(Exception):
    pass


def sha256_bytes(data):
    return hashlib.sha256(data).hexdigest()


# ---------------------------------------------------------------- symlink-safe filesystem access

def _walk_no_symlink(path, want):
    """lstat every component of the absolute path; refuse any symlink; the leaf must be `want`."""
    ap = os.path.abspath(str(path))
    cur = os.sep
    st = None
    for part in ap.split(os.sep):
        if not part:
            continue
        cur = os.path.join(cur, part)
        try:
            st = os.lstat(cur)
        except OSError:
            raise Refuse("path missing: %s" % part)
        if stat.S_ISLNK(st.st_mode):
            raise Refuse("symlink in path: %s" % part)
    if st is None:
        raise Refuse("path is the filesystem root")
    if want == "dir" and not stat.S_ISDIR(st.st_mode):
        raise Refuse("not a directory: %s" % os.path.basename(ap))
    if want == "file" and not stat.S_ISREG(st.st_mode):
        raise Refuse("not a regular file: %s" % os.path.basename(ap))
    return ap


def _read_regular(path, limit=MAX_READ):
    """Read a regular file whose path contains no symlink, without following a leaf link or blocking."""
    ap = _walk_no_symlink(path, "file")
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    try:
        fd = os.open(ap, flags)
    except OSError:
        raise Refuse("cannot open: %s" % os.path.basename(ap))
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode):
            raise Refuse("not a regular file: %s" % os.path.basename(ap))
        if st.st_size > limit:
            raise Refuse("file too large: %s" % os.path.basename(ap))
        chunks = []
        total = 0
        while True:
            b = os.read(fd, 1048576)
            if not b:
                break
            total += len(b)
            if total > limit:
                raise Refuse("file too large: %s" % os.path.basename(ap))
            chunks.append(b)
        return b"".join(chunks)
    finally:
        os.close(fd)


def _list_dir(path):
    ap = _walk_no_symlink(path, "dir")
    return ap, sorted(os.listdir(ap))


def read_bundle(bundle_dir):
    """Return {name: bytes} for regular files in bundle_dir; links, dirs and specials map to None."""
    ap, names = _list_dir(bundle_dir)
    files = {}
    for name in names:
        p = os.path.join(ap, name)
        try:
            st = os.lstat(p)
        except OSError:
            files[name] = None
            continue
        if not stat.S_ISREG(st.st_mode):
            files[name] = None
            continue
        try:
            files[name] = _read_regular(p)
        except Refuse:
            files[name] = None
    return files


# ---------------------------------------------------------------- byte-level checks

def check_files(files):
    errs = []
    names = set(files)
    if names != set(BUNDLE_FILES):
        errs.append("file set mismatch: %s" % sorted(names ^ set(BUNDLE_FILES)))
    for name, (size, digest) in sorted(BUNDLE_FILES.items()):
        data = files.get(name)
        if data is None:
            errs.append("%s: missing or not a regular file" % name)
            continue
        if len(data) != size or sha256_bytes(data) != digest:
            errs.append("%s: size/sha256 differs from sealed kit v%s build" % (name, KIT_VERSION))
        try:
            data.decode("ascii")
        except UnicodeDecodeError:
            errs.append("%s: non-ASCII bytes" % name)
        if b"\r" in data or b"\t" in data:
            errs.append("%s: CR or TAB present" % name)
        if not data.endswith(b"\n") or data.endswith(b"\n\n"):
            errs.append("%s: must end with exactly one LF" % name)
    return errs


def _reject_constant(name):
    raise ValueError("non-finite JSON constant %s" % name)


def _unique_pairs(pairs):
    out = {}
    for k, v in pairs:
        if k in out:
            raise ValueError("duplicate JSON key")
        out[k] = v
    return out


def strict_json(text):
    """json.loads that refuses NaN/Infinity and duplicate object keys (ValueError)."""
    return json.loads(text, parse_constant=_reject_constant, object_pairs_hook=_unique_pairs)


MANIFEST_KEYS = frozenset(("files", "identity", "kit", "source_cost_json_sha256", "version"))


def check_manifest(files, cost_bytes):
    errs = []
    raw = files.get("MANIFEST.json")
    if raw is None:
        return ["MANIFEST.json missing"]
    try:
        man = strict_json(raw.decode("ascii"))
    except (UnicodeDecodeError, ValueError):
        return ["MANIFEST.json is not strict ASCII JSON"]
    if not isinstance(man, dict):
        return ["MANIFEST.json is not an object"]
    if set(man) != MANIFEST_KEYS:
        errs.append("MANIFEST key set mismatch")
    if man.get("kit") != KIT_NAME or man.get("version") != KIT_VERSION or man.get("identity") != "luohu-arch":
        errs.append("MANIFEST identity/kit/version mismatch")
    if man.get("source_cost_json_sha256") != sha256_bytes(cost_bytes):
        errs.append("MANIFEST cost pin does not match web/data/cost_summary.json")
    listed = man.get("files")
    if not isinstance(listed, dict) or set(listed) != {"index.html", "app.css", "app.js"}:
        errs.append("MANIFEST file list mismatch")
        return errs
    for name, meta in sorted(listed.items()):
        data = files.get(name)
        if (data is None or not isinstance(meta, dict) or set(meta) != {"bytes", "sha256"}
                or type(meta["bytes"]) is not int):
            errs.append("MANIFEST entry %s unusable" % name)
            continue
        if meta["bytes"] != len(data) or meta["sha256"] != sha256_bytes(data):
            errs.append("MANIFEST entry %s does not match file" % name)
    return errs


# ---------------------------------------------------------------- decoded views

def _texts(files):
    out = {}
    for name, data in files.items():
        if data is not None:
            out[name] = data.decode("ascii", "replace")
    return out


def _chr(cp):
    return chr(cp) if 0 <= cp <= 0x10FFFF else "\ufffd"


def _js_sub(m):
    g = m.group(1)
    if g[0] == "u" and len(g) > 1:
        return _chr(int(g[2:-1] if g[1] == "{" else g[1:], 16))
    if g[0] == "x" and len(g) == 3:
        return _chr(int(g[1:], 16))
    if g in _JS_LINE_CONT:
        return ""
    return g


def _css_sub(m):
    if m.group(1) is not None:
        return _chr(int(m.group(1), 16))
    g = m.group(2)
    return "" if g in _CSS_LINE_CONT else g


# String-aware comment strip in ONE linear pass (re.findall + join, no Python per-token work). The
# alternatives, in order:
#   - a terminated outside-string /* ... */ (dropped); its body alternatives are disjoint;
#   - a // line comment up to LF/CR/U+2028/U+2029 (dropped);
#   - the kept group: either a non-empty code run, where quoted and template literals (backslash escapes
#     honoured; '...' and "..." also end at a line terminator) are consumed whole with an optional
#     closing quote, so a "/*" or "//" inside a literal is never taken for a comment; or an unterminated
#     outside-string /* with the whole remainder intact (reached only once, after the terminated form
#     failed by running to the end, so the scan stays linear).
_STRIP_STRING_AWARE_RE = re.compile(
    r"""/\*(?:[^*]|\*(?!/))*\*/"""
    r"""|//[^\n\r\u2028\u2029]*"""
    r"""|((?:[^"'`/]+"""
    r"""|"(?:[^"\\\n\r\u2028\u2029]|\\[\s\S])*"?"""
    r"""|'(?:[^'\\\n\r\u2028\u2029]|\\[\s\S])*'?"""
    r"""|`(?:[^`\\]|\\[\s\S])*`?"""
    r"""|/(?![*/]))+"""
    r"""|/\*[\s\S]*)""")
# Innermost-pair strip: a "/*" matches up to the first "*/" only if no other "/*" starts in between, so
# every "*/" pairs with the nearest "/*" before it (after the last removed pair). Quotes are ignored
# entirely (a quote in a regex literal cannot desync it) and an unterminated "/*" is left in place. A
# failed attempt stops at the next "/*", so the scan is linear.
_STRIP_INNERMOST_RE = re.compile(r"/\*(?:(?!/\*)[\s\S])*?\*/")


def _strip_comments_string_aware(text):
    """Drop outside-string /* */ and // comments, skipping '...', "..." and `...` literals; an
    unterminated /* and everything after it are kept intact. One linear pass."""
    if "/" not in text:
        return text
    return "".join(_STRIP_STRING_AWARE_RE.findall(text))


def _strip_comments_innermost(text):
    """Strip each "*/" together with the innermost "/*" before it; ignores quotes; keeps any
    unterminated "/*" tail. One linear pass."""
    if "/*" not in text or "*/" not in text:
        return text
    return _STRIP_INNERMOST_RE.sub("", text)


def _compact(text):
    """Innermost-pair comment strip, then all whitespace/control characters (_COMPACT_WS_RE) removed."""
    return _COMPACT_WS_RE.sub("", _strip_comments_innermost(text))


def _compact_views(text):
    """Three linear views for BANNED_COMPACT: whitespace/control-stripped only (immune to any quote,
    regex or comment desync), string-aware comment strip, and innermost-pair comment strip; the last two
    are whitespace/control-stripped too."""
    return (_COMPACT_WS_RE.sub("", text),
            _COMPACT_WS_RE.sub("", _strip_comments_string_aware(text)),
            _compact(text))


def decode_view(name, text):
    """Return (decoded_text, errors). HTML entities for .html, CSS escapes for .css, JS/JSON otherwise."""
    if name.endswith(".html"):
        if "&" not in text:
            return text, []
        if text.count("&") > MAX_HTML_ESCAPES:
            return text, ["%s: too many character references" % name]
        if _BIG_NUMREF_RE.search(text):
            return text, ["%s: oversized numeric character reference" % name]
        return _html.unescape(text), []
    if "\\" not in text:
        return text, []
    if text.count("\\") > MAX_ESCAPES:
        return text, ["%s: too many escapes" % name]
    if name.endswith(".css"):
        return _CSS_ESC_RE.sub(_css_sub, text), []
    if _BIG_JS_ESC_RE.search(text):
        return text, ["%s: oversized \\u{} escape" % name]
    return _JS_ESC_RE.sub(_js_sub, text), []


def _views(files):
    """Return ({name: [raw] or [raw, decoded]}, errors)."""
    views, errs = {}, []
    for name, text in sorted(_texts(files).items()):
        dec, e = decode_view(name, text)
        errs += e
        views[name] = [text] if dec == text else [text, dec]
    return views, errs


def _count_urls_views(views):
    n = 0
    for name, vs in sorted(views.items()):
        for text in vs:
            n += len(URL_RE.findall(text))
            n += text.lower().count(WWW_TOKEN)
            n += sum(1 for tld in HOST_RE.findall(text) if tld.lower() in HOST_TLDS)
            n += len(IPV4_RE.findall(text))
            n += text.count("//")
    return n


def count_external_urls(files):
    """Count URL schemes, protocol-relative '//', www. hosts, public host names and IPv4 literals in all
    files (app.js included), on the raw text and on the decoded view."""
    views, verrs = _views(files)
    return _count_urls_views(views) + len(verrs)


# ---------------------------------------------------------------- linear HTML tokenizer

def parse_html(text):
    """Single-pass tokenizer for the restricted HTML the kit emits.

    Returns (tokens, errors). Tokens: ("start", name, [(attr, decoded_value)], rawtext_body_or_None),
    ("end", name) and ("text",) for each run of non-whitespace character data between tags (outside
    raw-text bodies). Anything outside the restricted grammar (comments, processing instructions, a stray
    '<', unterminated tags, quotes or raw-text elements, attribute-bearing end tags, more than
    MAX_HTML_ESCAPES '&' characters) is an error and stops the scan (fail closed). Every character is
    examined a bounded number of times, and at most MAX_HTML_ESCAPES references are ever decoded.
    """
    toks, errs = [], []
    if text.count("&") > MAX_HTML_ESCAPES:
        return toks, ["too many character references"]
    low = text.lower()
    n = len(text)
    i = 0
    nattrs = 0
    ntags = 0
    while True:
        j = text.find("<", i)
        if text[i:j if j >= 0 else n].strip(" \t\n\r\f"):
            toks.append(("text",))
        if j < 0:
            break
        if ntags >= MAX_TAGS:
            errs.append("more than %d tags" % MAX_TAGS)
            break
        ntags += 1
        i = j
        if text.startswith("<!--", i):
            errs.append("HTML comment present")
            break
        if low.startswith("<!doctype", i):
            k = text.find(">", i)
            if k < 0 or low[i:k + 1] != "<!doctype html>":
                errs.append("unexpected doctype")
                break
            i = k + 1
            continue
        is_end = text.startswith("</", i)
        p = i + 2 if is_end else i + 1
        m = _TAG_NAME_RE.match(text, p)
        if not m:
            errs.append("stray '<' or markup declaration at offset %d" % i)
            break
        name = low[p:m.end()]
        k = m.end()
        if is_end:
            k = _WS_RE.match(text, k).end()
            if k >= n or text[k] != ">":
                errs.append("malformed end tag </%s>" % name)
                break
            toks.append(("end", name))
            i = k + 1
            continue
        attrs = []
        ok = True
        while True:
            k = _SKIP_RE.match(text, k).end()
            if k >= n:
                errs.append("unterminated <%s> tag" % name)
                ok = False
                break
            if text[k] == ">":
                k += 1
                break
            am = _ATTR_NAME_RE.match(text, k)
            if not am:
                errs.append("malformed attribute in <%s>" % name)
                ok = False
                break
            aname = low[k:am.end()]
            if any(c in aname for c in "\"'<`"):
                errs.append("malformed attribute name in <%s>" % name)
                ok = False
                break
            k = _WS_RE.match(text, am.end()).end()
            val = ""
            if k < n and text[k] == "=":
                k = _WS_RE.match(text, k + 1).end()
                if k >= n:
                    errs.append("unterminated <%s> tag" % name)
                    ok = False
                    break
                q = text[k]
                if q in "\"'":
                    e = text.find(q, k + 1)
                    if e < 0:
                        errs.append("unterminated attribute value in <%s>" % name)
                        ok = False
                        break
                    raw = text[k + 1:e]
                    k = e + 1
                else:
                    e = _UNQUOTED_RE.match(text, k).end()
                    raw = text[k:e]
                    k = e
                if "&" in raw:
                    if _BIG_NUMREF_RE.search(raw):
                        errs.append("oversized numeric character reference in <%s>" % name)
                        ok = False
                        break
                    raw = _html.unescape(raw)
                val = raw
            attrs.append((aname, val))
            nattrs += 1
            if nattrs > MAX_ATTRS:
                errs.append("more than %d attributes" % MAX_ATTRS)
                ok = False
                break
        if not ok:
            break
        body = None
        if name in _RAWTEXT:
            needle = "</" + name
            s = k
            close = -1
            while True:
                c = low.find(needle, s)
                if c < 0:
                    break
                after = c + len(needle)
                if after >= n or text[after] in " \t\n\r\f/>":
                    close = c
                    break
                s = c + 1
            if close < 0:
                errs.append("unterminated <%s> element" % name)
                toks.append(("start", name, attrs, text[k:]))
                break
            body = text[k:close]
            k = close
        toks.append(("start", name, attrs, body))
        i = k
    return toks, errs


def check_html(text):
    """Structural offline/CSP checks on index.html via parse_html().

    The document must follow the canonical HTML5 shape, so that browsers build the same tree this check
    sees: <html>, then <head> holding only meta/title/link/script (anything else, or non-whitespace text,
    would implicitly close <head> and move later metas into <body>, where a CSP meta is ignored), then
    </head>, <body> ... </body>, </html>, with no second <html>/<head>/<body> and no text outside <body>.
    The CSP meta must sit inside <head> before any script or link element.
    """
    errs = []
    toks, perrs = parse_html(text)
    errs += ["index.html: %s" % e for e in perrs]
    state = "pre"  # pre -> html -> head -> afterhead -> body -> afterbody -> done
    struct = []
    csp_metas = 0
    csp_in_head_first = False
    resources = 0
    scripts = []
    for t in toks:
        if t[0] == "text":
            if state != "body":
                struct.append("text outside <body>")
            continue
        if t[0] == "end":
            name = t[1]
            if state == "head" and name == "head":
                state = "afterhead"
            elif state == "head" and name in ("title", "script"):
                pass
            elif state == "body" and name == "body":
                state = "afterbody"
            elif state == "afterbody" and name == "html":
                state = "done"
            elif state != "body" or name in ("head", "html"):
                struct.append("end tag </%s> out of place" % name)
            continue
        _, name, attrs, body = t
        if name not in ALLOWED_TAGS:
            errs.append("index.html: tag <%s> not allowed" % name)
        if name == "html":
            if state == "pre":
                state = "html"
            else:
                struct.append("<html> out of place")
        elif name == "head":
            if state == "html":
                state = "head"
            else:
                struct.append("<head> out of place")
        elif name == "body":
            if state == "afterhead":
                state = "body"
            else:
                struct.append("<body> out of place")
        elif state == "head":
            if name not in HEAD_TAGS:
                struct.append("<%s> inside <head>" % name)
        elif state != "body":
            struct.append("<%s> outside <head>/<body>" % name)
        if name in ("link", "script"):
            resources += 1
        names = [a for a, _ in attrs]
        if len(set(names)) != len(names):
            errs.append("index.html: duplicate attribute in <%s>" % name)
        amap = dict(attrs)
        for a, v in attrs:
            if a.startswith("on"):
                errs.append("index.html: inline event handler attribute present")
            if a == "style":
                errs.append("index.html: inline style present")
            if a in URL_ATTRS and LOCAL_ASSETS.get((name, a)) != v:
                errs.append("index.html: URL-bearing attribute %s on <%s>" % (a, name))
            compact = _WS_CTRL_RE.sub("", v).lower()
            for scheme in ("javascript:", "vbscript:", "data:", "livescript:", "mocha:"):
                if scheme in compact:
                    errs.append("index.html: %s value present" % scheme)
        if name == "style":
            errs.append("index.html: inline style present")
        if name == "meta" and "http-equiv" in amap:
            equiv = _WS_CTRL_RE.sub("", amap["http-equiv"]).lower()
            if equiv != "content-security-policy":
                errs.append("index.html: http-equiv %r not allowed" % equiv[:32])
            else:
                csp_metas += 1
                if (set(amap) == {"http-equiv", "content"} and amap["content"] == CSP and state == "head"
                        and not struct and not resources and csp_metas == 1):
                    csp_in_head_first = True
        if name == "script":
            scripts.append((attrs, body))
    if state != "done" and not perrs:
        struct.append("document does not end with </body></html>")
    for e in struct[:1]:
        errs.append("index.html: document structure: %s" % e)
    if csp_metas != 1 or not csp_in_head_first:
        errs.append("index.html: exact CSP meta tag missing or duplicated")
    if (len(scripts) != 1 or scripts[0][1] is None or scripts[0][1] != ""
            or scripts[0][0] != [("src", "app.js"), ("defer", "")]):
        errs.append("index.html: exactly one external app.js script expected")
    return errs


def check_offline(files):
    errs = []
    views, verrs = _views(files)
    errs += verrs
    if _count_urls_views(views):
        errs.append("external URL or host reference present")
    for name, vs in sorted(views.items()):
        seen = set()
        for text in vs:
            low = text.lower()
            toks = BANNED + (BANNED_CSS if name.endswith(".css") else ())
            for tok in toks:
                if tok not in seen and tok in low:
                    seen.add(tok)
                    errs.append("%s: banned token %r" % (name, tok))
            compacts = _compact_views(low)
            for tok in BANNED_COMPACT:
                key = "compact:" + tok
                if key not in seen and any(tok in c for c in compacts):
                    seen.add(key)
                    errs.append("%s: banned token %r (whitespace/comment split)" % (name, tok))
            if "import" not in seen and "import" in low and IMPORT_WORD_RE.search(low):
                seen.add("import")
                errs.append("%s: banned word 'import'" % name)
    html_text = _texts(files).get("index.html", "")
    if any("refresh" in t.lower() for t in views.get("index.html", [html_text])):
        errs.append("index.html: meta refresh present")
    errs += check_html(html_text)
    return errs


# ---------------------------------------------------------------- content and economics

def _num(v):
    if type(v) not in (int, float) or v != v or v in (float("inf"), float("-inf")):
        raise ValueError("cost summary value is not a finite number")
    return v


def _fmt(v, nd):
    return format(float(_num(v)), ".%df" % nd)


def expected_econ(cost_bytes):
    """ECON literal the kit derives from static_cached_classical in the frozen cost summary (strict JSON,
    finite non-bool numbers only; anything else raises ValueError)."""
    cost = strict_json(cost_bytes.decode("utf-8"))
    if not isinstance(cost, dict) or not isinstance(cost.get("architectures"), list) \
            or not isinstance(cost.get("assumptions"), dict):
        raise ValueError("cost summary shape")
    arch = [a for a in cost["architectures"] if isinstance(a, dict) and a.get("key") == ECON_ARCH]
    if len(arch) != 1:
        raise ValueError("cost summary lacks %s" % ECON_ARCH)
    a = arch[0]
    asm = cost["assumptions"]
    return {
        "avg_donation_usd": _fmt(asm["avg_donation_usd"], 2),
        "break_even_donors": "%d" % _num(a["break_even_donors_no_match"]),
        "break_even_donors_with_match": "%d" % _num(a["break_even_donors_with_match"]),
        "donors": "%d" % round(_num(a["expected_donors"])),
        "fees_usd": _fmt(a["donor_payment_processing_usd"], 2),
        "fees_with_match_usd": _fmt(a["total_payment_processing_with_match_usd"], 2),
        "gross_usd": _fmt(a["gross_donations_usd"], 2),
        "gross_with_match_usd": _fmt(a["gross_fundraising_with_match_usd"], 2),
        "hosting_usd": _fmt(a["monthly_hosting_usd"], 2),
        "infra_total_usd": _fmt(a["monthly_infra_total_usd"], 2),
        "margin_pct": _fmt(a["net_margin_donor_only_pct"], 1),
        "margin_with_match_pct": _fmt(a["net_margin_with_match_pct"], 1),
        "match_ratio_pct": "%d" % round(_num(asm["sponsor_match_ratio"]) * 100),
        "match_usd": _fmt(a["sponsor_match_usd"], 2),
        "net_usd": _fmt(a["net_to_shelters_donor_only_usd"], 2),
        "net_with_match_usd": _fmt(a["net_to_shelters_with_match_usd"], 2),
    }


def check_econ(files, cost_bytes):
    """The ECON literal in app.js must equal the figures derived from the frozen cost summary."""
    js = _texts(files).get("app.js", "")
    b = js.find(ECON_BEGIN)
    e = js.find(ECON_END)
    if b < 0 or e < 0 or js.count(ECON_BEGIN) != 1 or js.count(ECON_END) != 1 or e < b:
        return ["app.js: ECON literal missing or duplicated"]
    try:
        got = strict_json(js[b + len(ECON_BEGIN):e])
        want = expected_econ(cost_bytes)
    except (ValueError, KeyError, TypeError, UnicodeDecodeError):
        return ["app.js: ECON literal or cost summary unreadable"]
    if got != want:
        diff = sorted(k for k in set(got) | set(want) if got.get(k) != want.get(k)) if isinstance(got, dict) \
            else ["<not an object>"]
        return ["app.js: ECON does not reconcile to cost summary: %s" % diff]
    return []


def check_content(files, cost_bytes=None):
    """ROI tokens, awards, controls, locales and sections in index.html; with cost_bytes, also the app.js
    ECON literal reconciled to the frozen cost summary."""
    errs = []
    html_text = _texts(files).get("index.html", "")
    for tok in ECON_TOKENS:
        if tok not in html_text:
            errs.append("ROI panel missing %s" % tok)
    for award in AWARDS:
        if ('<strong>%s</strong>' % award) not in html_text:
            errs.append("award map missing %s" % award)
    pos = -1
    for c in CONTROLS:
        nxt = html_text.find('<li data-control="%s"' % c, pos + 1)
        if nxt <= pos:
            errs.append("anti-abuse control %s missing or out of order" % c)
            break
        pos = nxt
    for loc in ('data-locale="en"', 'data-locale="ms"', 'data-locale="zh-Hans"'):
        if loc not in html_text:
            errs.append("language switch missing %s" % loc)
    for sec in ('id="poster"', 'id="enhance"', 'id="abuse"', 'id="roi"', 'id="awards"'):
        if sec not in html_text:
            errs.append("section missing %s" % sec)
    if html_text.count("[simulated]") < 11:
        errs.append("too few [simulated] labels")
    if cost_bytes is not None:
        errs += check_econ(files, cost_bytes)
    return errs


# ---------------------------------------------------------------- privacy and training IDs

def check_privacy(files):
    errs = []
    views, verrs = _views(files)
    errs += verrs
    for name, vs in sorted(views.items()):
        found = set()
        for text in vs:
            if "email" not in found and "@" in text and EMAIL_RE.search(text):
                found.add("email")
                errs.append("%s: email address present" % name)
            if "home" not in found and HOME_RE.search(text):
                found.add("home")
                errs.append("%s: home path present" % name)
            low = text.lower()
            if "identity" not in found and any(tok in low for tok in DENY_IDENTITY):
                found.add("identity")
                errs.append("%s: denied identity token" % name)
    return errs


def load_train_ids(train_csv):
    """Return the set of PetID/RescuerID values; refuses symlinks, specials, missing columns and no rows."""
    data = _read_regular(train_csv)
    if b"\x00" in data:
        raise Refuse("train csv contains NUL bytes")
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise Refuse("train csv is not UTF-8")
    found = {"PetID": set(), "RescuerID": set()}
    rows = 0
    try:
        rd = csv.reader(io.StringIO(text, newline=""))
        header = next(rd, None)
        if not header:
            raise Refuse("train csv lacks PetID/RescuerID columns")
        header = [h.strip() for h in header]
        if len(set(header)) != len(header):
            raise Refuse("train csv has duplicate header columns")
        if "PetID" not in header or "RescuerID" not in header:
            raise Refuse("train csv lacks PetID/RescuerID columns")
        cols = {c: header.index(c) for c in found}
        for row in rd:
            rows += 1
            for col, idx in cols.items():
                v = row[idx].strip() if idx < len(row) else ""
                if v:
                    found[col].add(v)
    except csv.Error as exc:
        raise Refuse("train csv is malformed: %s" % exc)
    if not rows or not found["PetID"] or not found["RescuerID"]:
        raise Refuse("train csv has no ID rows")
    return found["PetID"] | found["RescuerID"]


def count_id_hits(files, ids):
    """Case-insensitive count of IDs present in any raw or decoded view of the bundle. A file whose
    decoded view is refused (too many or oversized escapes) cannot be scanned and counts as one hit
    (fail closed)."""
    views, verrs = _views(files)
    blob = "\n".join(t for _, vs in sorted(views.items()) for t in vs).lower()
    return sum(1 for i in {x.lower() for x in ids if x} if i in blob) + len(verrs)


# ---------------------------------------------------------------- frozen surfaces and kit

def check_frozen(comp=COMP):
    errs = []
    for rel, digest in sorted(FROZEN.items()):
        try:
            ok = sha256_bytes(_read_regular(Path(comp) / rel)) == digest
        except Refuse:
            ok = False
        if not ok:
            errs.append("frozen file changed: %s" % rel)
    expected = sorted(Path(r).name for r in FROZEN if r.startswith("web/v52/"))
    try:
        ap, present = _list_dir(Path(comp) / "web" / "v52")
        special = [x for x in present if not stat.S_ISREG(os.lstat(os.path.join(ap, x)).st_mode)]
    except (Refuse, OSError):
        present, special = [], ["?"]
    if present != expected or special:
        errs.append("web/v52 file set changed")
    return errs


_SUMS_LINE_RE = re.compile(r"[0-9a-f]{64}  [A-Za-z0-9_][A-Za-z0-9_.\-]{0,127}")


def verify_kit_dir(kit_dir):
    """Verify the sealed kit dir and return {name: bytes} of its exact, regular, non-symlinked files."""
    ap, names = _list_dir(kit_dir)
    sums = _read_regular(os.path.join(ap, "SHA256SUMS"), 4096)
    if sha256_bytes(sums) != KIT_SHA256SUMS:
        raise Refuse("kit SHA256SUMS pin mismatch")
    text = sums.decode("ascii")
    if not text.endswith("\n"):
        raise Refuse("kit SHA256SUMS framing")
    entries = {}
    for line in text[:-1].split("\n"):
        if not _SUMS_LINE_RE.fullmatch(line):
            raise Refuse("kit SHA256SUMS line malformed")
        digest, name = line.split("  ", 1)
        if name in entries or name == "SHA256SUMS":
            raise Refuse("kit SHA256SUMS duplicate entry")
        entries[name] = digest
    if KIT_SCRIPT not in entries or set(names) != set(entries) | {"SHA256SUMS"}:
        raise Refuse("kit dir file set mismatch")
    blobs = {"SHA256SUMS": sums}
    for name, digest in sorted(entries.items()):
        data = _read_regular(os.path.join(ap, name))
        if sha256_bytes(data) != digest:
            raise Refuse("kit file %s fails SHA256SUMS" % name)
        blobs[name] = data
    return blobs


def regenerate(kit_dir, cost_path, python=None):
    """Copy the verified kit and pinned cost summary into a private temp dir, build there, return bytes."""
    blobs = verify_kit_dir(kit_dir)
    cost = _read_regular(cost_path)
    if sha256_bytes(cost) != FROZEN[COST_REL]:
        raise Refuse("cost summary pin mismatch")
    tmp = os.path.realpath(tempfile.mkdtemp(prefix="v54regen."))
    try:
        kdir = os.path.join(tmp, "kit")
        os.mkdir(kdir, 0o700)
        for name, data in sorted(blobs.items()):
            with open(os.path.join(kdir, name), "xb") as fh:
                fh.write(data)
        cpath = os.path.join(tmp, "cost_summary.json")
        with open(cpath, "xb") as fh:
            fh.write(cost)
        out = os.path.join(tmp, "out")
        env = {k: v for k, v in os.environ.items() if k != "PYTHONWARNINGS"}
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        proc = subprocess.run([python or sys.executable, "-I", "-B", "-W", "error",
                               os.path.join(kdir, KIT_SCRIPT), "build-ux-bundle",
                               "--cost-json", cpath, "--out", out],
                              cwd=tmp, env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=300)
        if proc.returncode != 0:
            raise Refuse("kit build failed rc=%d" % proc.returncode)
        return read_bundle(out)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def _opt_path(value, flag):
    if value is None:
        return None
    if not isinstance(value, (str, os.PathLike)) or not str(value).strip():
        raise Refuse("%s must not be empty" % flag)
    return value


def run_check(comp=COMP, train_csv=None, kit_dir=None):
    train_csv = _opt_path(train_csv, "--train-csv")
    kit_dir = _opt_path(kit_dir, "--kit")
    comp = Path(comp)
    files = read_bundle(comp / BUNDLE_REL)
    cost_bytes = _read_regular(comp / COST_REL)
    report = {"bundle": BUNDLE_REL, "kit": KIT_NAME, "kit_version": KIT_VERSION, "identity": "luohu-arch"}
    errs = []
    errs += check_files(files)
    errs += check_manifest(files, cost_bytes)
    errs += check_offline(files)
    errs += check_content(files, cost_bytes)
    errs += check_privacy(files)
    errs += check_frozen(comp)
    report["external_urls"] = count_external_urls(files)
    if train_csv is not None:
        ids = load_train_ids(train_csv)
        hits = count_id_hits(files, ids)
        report["train_ids_scanned"] = len(ids)
        report["train_id_hits"] = hits
        if hits:
            errs.append("training ID leak: %d" % hits)
    if kit_dir is not None:
        regen = regenerate(kit_dir, comp / COST_REL)
        same = regen == files
        report["regen_byte_identical"] = same
        if not same:
            errs.append("bundle differs from sealed kit regeneration")
    report["errors"] = errs
    report["verdict"] = "V54_UX_BUNDLE_NO_GO" if errs else "V54_UX_BUNDLE_GO"
    return report


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv or argv[0] != "check":
        sys.stderr.write("REFUSED: usage: check [--train-csv P] [--kit DIR]\n")
        return 2
    opts = {"--train-csv": None, "--kit": None}
    rest = argv[1:]
    while rest:
        key = rest.pop(0)
        if key not in opts or not rest or opts[key] is not None:
            sys.stderr.write("REFUSED: bad argument\n")
            return 2
        val = rest.pop(0)
        if not val.strip():
            sys.stderr.write("REFUSED: %s must not be empty\n" % key)
            return 2
        opts[key] = val
    try:
        rep = run_check(train_csv=opts["--train-csv"], kit_dir=opts["--kit"])
    except (Refuse, OSError, ValueError, csv.Error) as exc:
        sys.stderr.write("REFUSED: %s\n" % exc)
        return 2
    sys.stdout.write(json.dumps(rep, sort_keys=True, indent=2, ensure_ascii=True) + "\n")
    return 0 if rep["verdict"] == "V54_UX_BUNDLE_GO" else 1


if __name__ == "__main__":
    sys.exit(main())
