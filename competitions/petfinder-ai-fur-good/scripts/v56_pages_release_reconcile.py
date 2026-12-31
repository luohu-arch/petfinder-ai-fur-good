#!/usr/bin/env python3
"""PetFinder v5.6 Pages release and Writeup diff reconciliation pack (Item 776).

Academic entry luohu-arch. Offline, stdlib only: no network, no subprocess, no GPU, no ffmpeg, no Kokoro.

Commands (run from any directory; exit 0 pass, 1 a check failed with a JSON report on stdout, 2 refused with an
empty stdout and one "error:" line on stderr; there is no --help):

  verify --train-csv <abs file> [--out <abs new file>]
  simulate-matrix
  redos-bench

verify reconciles three things and prints one deterministic JSON report:
  1. media: the verified v5.2.2 Unlisted demo link and its pinned MP4 are recorded as v5.2.2 baseline media only;
     the v5.6 video stays MP4_HOLD_PENDING_KOKORO and the BM/ZH copy stays NEEDS_NATIVE_REVIEW.
  2. pages: a reproducible deployment manifest for /v56/, /v56_share_studio/, /v56_portal/ and (Item 801)
     /v56_photo_enhancer/ (byte counts and SHA-256 read from the frozen assets) plus zero-touch locks for the
     live routes /, /v5/, /v51/, /v52/. Item 801 DAG layer 4: pins the resealed layer-1 portal and the layer-0
     photo enhancer page; nothing upstream pins this file.
  3. writeup: the v5.6 Writeup delta (read from the frozen pack script with ast, never executed) against the
     v5.2.2 Writeup draft: word budgets, placeholders, at signs, commercial cross-links and train IDs.
"""

import ast
import gc
import hashlib
import io
import json
import math
import os
import re
import stat
import sys
import tempfile
import time
import unicodedata

SCHEMA = "petfinder-v56-pages-release-reconcile/1"
ITEM = "776"
AT = chr(64)

# ----------------------------------------------------------------------------------------------- pinned facts

HOLD = "MP4_HOLD_PENDING_KOKORO"
NATIVE = "NEEDS_NATIVE_REVIEW"
V522_URL = "https://youtu.be/_jWbi9JWWdo"
V522_TAG = "v5.2.2"
V522_ITEM = "571"
V522_COMMIT12 = "35e7c9b2d41d"
V522_MP4_SHA12 = "8e29b8774057"
TRAIN_SHA12 = "589f0edc5cac"
TRAIN_IDS = 20588

# (route, source dir relative to the competition dir, ((name, bytes, sha256), ...), status keys required): when
# the last field is True the route's MANIFEST.json must carry video_status and translation_status (pinned or not).
DEPLOY_ROUTES = (
    ("/v56/", "web/v56", (
        ("MANIFEST.json", 823, "1dd9ac582f8ad31245c488e06501fa849bde9e20076ae6b880efe2a1981f4513"),
        ("app.css", 2030, "c7dda71f5b6bcaabcc1a69214189e1fd65bcea058ad46a3c2fd8c8e0584e3f9e"),
        ("core.js", 35530, "9c63d09140d491fa09a668a30003d5264d5ca54961c22e717877bbba013afbad"),
        ("extras.js", 5661, "e6a47b4503b60841d5f327b603c0c4eb9c4677e19fbac32c304cb7419af1d275"),
        ("index.html", 5144, "48d1a526424b292e79c33432fe1db2233f7233b100185f85ff2456d441274264"),
        ("model_v51.js", 249117, "99b4f367d64c806dbdc21c49e96dff90233eb31e942dc7f8033047aaf7c80888"),
        ("triage.js", 4966, "00760dd3a8af42a29bad2ff60c285efa47ebc930994e8d6df56394a11dc2293a")), False),
    ("/v56_share_studio/", "web/v56_share_studio", (
        ("MANIFEST.json", 558, "b8631d3ac1ef23089e0dbb15148f73ebe7c89d1c8a5089601a4cdc874845f6eb"),
        ("app.css", 2164, "fdfda8fa5ab0ba11f74ac9a4ffa7e5a5a50f154ea056076be34329bc4c08a3b2"),
        ("index.html", 4512, "9dcf9db98fa8aa4311811836b5250575bd9ace52a8773b20de9e4a454b2cacf0"),
        ("share_studio.js", 33824, "6fcf6a898ac15d077f6329bb77956072ab2dc22581c06d750dae4d66960b70f5")), True),
    ("/v56_portal/", "web/v56_portal", (
        ("MANIFEST.json", 425, "1580877503fd23e6f265a7baf8d31a90f277d6b660e8a9072e862facc0eaac14"),  # PR1 (Item 989)
        ("app.css", 1069, "6cd6f291ced25176a033deaabc4ee82e1e64e4cb72e5971c90c07b9b8c39034d"),
        ("index.html", 5050, "3b9d7869b1b0dfe5980570670aef81203896938a3f74ef7872d79a2e3623f881")), True),  # PR1
    # Item 801: the zero-upload photo enhancer (frozen at Item 786 D6 41b9cf79984f), linked from the portal.
    ("/v56_photo_enhancer/", "web/v56_photo_enhancer", (
        ("MANIFEST.json", 649, "825fc1d036523c9d0963dd5ec9d62751843a41238687d4515f92ec9973e63bb8"),
        ("app.css", 2315, "0b730b57d3c4128c31214862ee8c1ae0ac656403489d18692ce81db86b8a1859"),
        ("enhancer.js", 13474, "491f2a90c87dee271c70c6f9ec9b19df37d3e8632aa0a8233e322270082273f2"),
        ("index.html", 4002, "3cd6d3935eeb2cd6065294ca498574218cec69648644c5e387e7f8f5210f5d21")), True),
)

# (route, source dir, recursive, file count, tree sha256): live routes that the release must not touch.
PRESERVE_ROUTES = (
    ("/", "web", False, 9, "72eddc2b7afaa1e54cf0eab0262bff4120b9410c327e031e6cc8c42d6d6b902c"),
    ("/v5/", "web/v5", True, 11, "0de1413a7583f4949e58de00d5900e31478a5cd4bfb71c0def3d57f950e93758"),
    ("/v51/", "web/v51", True, 11, "65b4a56c51f891b262868cde1c2d35a16f1a4a4b51c5ef3519a57dc85b709c0a"),
    ("/v52/", "web/v52", True, 9, "9df8d64521e5ff03971d442dd0656d747df64c5c334dd58a162380bbf2a0f23f"),
)

PACK_SCRIPT = ("scripts/v56_writeup_submission_pack.py", 78544,
               "a60d4b2d65184ac9a9a546b123fa7a1c62cfba32c80b2410aa277b356597d7e2")
V522_WRITEUP = ("writeup/WRITEUP_V521_DRAFT.md", 9270,
                "c5b0608aeec8b99fcf49fda1d642a9da433493731d3408c625748784a11f055b")
LAUNCH_CARD = ("docs/v521_launch_card.md", 5396,
               "93194a758c44ffd2199618b65f90d23a3a9ea3cf0607f1284fd04e9c4b02bf23")
V56_DELTA_BYTES = 4594          # v56_writeup_delta.md as emitted by the Item 734 pack
V56_DELTA_SHA12 = "6c705026fcbb"
V522_PLACEHOLDERS = ("[[PENDING_V521_CODE_COMMIT]]", "[[PENDING_V521_VIDEO_URL]]")
SHARED_PINS = ("bf84f90a4bc8",)  # the model bundle is unchanged from v5.1 through v5.2.2 to v5.6
WORD_LIMIT = 1500
OWN_FILES = ("scripts/v56_pages_release_reconcile.py", "tests/test_v56_pages_release_reconcile.py",
             "docs/v56_pages_release_reconcile.md")

FILE_CAP = 512 * 1024
CSV_CAP = 8 * 1024 * 1024
SCAN_CAP = 512 * 1024           # characters per scanned view
JSON_CAP = 64 * 1024
JSON_DEPTH = 32
JSON_NUM_CHARS = 32
REDOS_MAX_MS = 20.0
TMP_PREFIX = "i776."


def _j(*parts):
    return "".join(parts)


# Commercial identity and marketplaces, stored reversed so this file (also in its letters-only view) does not
# carry them. Long distinctive names are matched on the letters-and-digits-only view (so separators cannot split
# them); the short name that also occurs inside ordinary words is matched as a whole word only.
COMMERCIAL_COMPACT = tuple(s[::-1] for s in ("tlauhoulux", "rrevif", "krowpu", "ezipcm"))
COMMERCIAL_WORD = tuple(s[::-1] for s in ("yfipa", "artnoc"))
COMMERCIAL_RAW = tuple(s[::-1] for s in ("moc.artnoc", "tla-uhoulux"))
VIDEO_MARKERS = ("youtu.be", "youtube", "vimeo", ".mp4", ".mov", ".webm", ".mkv")
AT_FORMS = (AT, "\uff20", "\ufe6b", _j("&#", "64;"), _j("&#x", "40;"), _j("%", "40"), _j("&com", "mat;"))
# Escaped forms (counted in strict text, media strings and non-code assets) and spelled-out tokens (matched on the
# whitespace-free view, so spaces inside the brackets do not split them). Built from parts so this file does not
# carry them.
AT_ESCAPES = (_j("\\", "u0040"), _j("\\", "x40"))
AT_ES6 = _j("\\", "u{")         # ES6 code point escape: '\u{' 0* '40' '}' (any zero padding) is counted too
# The one escape literal the frozen Share Studio carries in its own at-sign filter (share_studio.js line 79). Only
# this exact standalone line, in that exact file, is skipped; every other escape in every .js asset is counted.
JS_AT_FILE = "web/v56_share_studio/share_studio.js"
JS_AT_CONSTANT = _j('const AT_SIGNS = Object.freeze(["', "\\", 'u0040", "', "\\", 'uff20", "', "\\", 'ufe6b"]);')
AT_TOKENS = tuple(_j(o, "at", c) for o, c in (("[", "]"), ("(", ")"), ("{", "}"), ("<", ">")))
# Commercial suffixes glued to the short marketplace name (the long names are caught on the compact view).
COMMERCIAL_SUFFIX = ("hire", "store", "app", "pro", "work", "job", "gig", "talent", "freelanc", "profile",
                     "market", "client", "com", "io", "hq", "official", "page", "link")
DASHES = ("\u2010", "\u2011", "\u2012", "\u2013", "\u2014", "\u2015", "\u2212", "\u2043", "\ufe63")


class Refusal(Exception):
    """Unsafe path, unsafe file, bad command line or malformed input; the CLI exits 2."""

    def __init__(self, code, msg):
        Exception.__init__(self, "%s: %s" % (code, msg))
        self.code = code


# ----------------------------------------------------------------------------------------------- safe file access

def _ctrl(s):
    return any(ord(c) < 32 or ord(c) == 127 for c in s)


def _exact_name(parent, part, what):
    """The name must be listed verbatim in its parent (a case-insensitive file system resolves wrong case too)."""
    try:
        names = os.listdir(parent or "/")
    except OSError:
        raise Refusal("BAD_PATH", "%s: a parent directory cannot be listed" % what) from None
    if part not in names:
        raise Refusal("BAD_PATH", "%s: a component does not match the on-disk name exactly" % what)


def check_abs_path(path, what):
    """Absolute, normalised, no control characters, no symlink in any existing component and every existing
    component spelled exactly as listed on disk (case and normalisation included)."""
    if type(path) is not str or not path:
        raise Refusal("BAD_PATH", "%s must be a non-empty string" % what)
    if _ctrl(path) or not path.startswith("/") or os.path.normpath(path) != path or path.startswith("//"):
        raise Refusal("BAD_PATH", "%s must be absolute and normalised" % what)
    parts = path.split("/")[1:]
    cur = ""
    for i, part in enumerate(parts):
        if part in ("", ".", ".."):
            raise Refusal("PATH_TRAVERSAL", "%s has a bad component" % what)
        parent = cur
        cur = cur + "/" + part
        try:
            st = os.lstat(cur)
        except FileNotFoundError:
            if i == len(parts) - 1:
                return None
            raise Refusal("BAD_PATH", "%s: a parent directory is missing" % what) from None
        except OSError:
            raise Refusal("BAD_PATH", "%s cannot be inspected" % what) from None
        _exact_name(parent, part, what)
        if stat.S_ISLNK(st.st_mode):
            raise Refusal("SYMLINK", "%s has a symlinked component" % what)
        if i < len(parts) - 1 and not stat.S_ISDIR(st.st_mode):
            raise Refusal("BAD_PATH", "%s: a parent is not a directory" % what)
    return st


def read_regular(path, cap, what):
    """Read a regular file through O_NOFOLLOW | O_NONBLOCK after an lstat, refusing FIFOs, devices and links."""
    fd = open_regular(path, cap, what)
    try:
        chunks = []
        total = 0
        while True:
            b = os.read(fd, 65536)
            if not b:
                break
            total += len(b)
            if total > cap:
                raise Refusal("OVERSIZE", "%s is over the size cap" % what)
            chunks.append(b)
    finally:
        os.close(fd)
    return b"".join(chunks)


class _HashReader(io.RawIOBase):
    """Raw reader over an open descriptor that hashes every byte and enforces a byte cap while streaming."""

    def __init__(self, fd, cap):
        io.RawIOBase.__init__(self)
        self.fd, self.cap, self.total, self.sha = fd, cap, 0, hashlib.sha256()

    def readable(self):
        return True

    def readinto(self, buf):
        b = os.read(self.fd, len(buf))
        self.total += len(b)
        if self.total > self.cap:
            raise Refusal("OVERSIZE", "input is over the size cap")
        self.sha.update(b)
        buf[:len(b)] = b
        return len(b)

    def close(self):
        if not self.closed:
            os.close(self.fd)
        io.RawIOBase.close(self)


def open_regular(path, cap, what):
    """An O_RDONLY | O_NOFOLLOW | O_NONBLOCK descriptor of a regular file (lstat first, then an inode match)."""
    try:
        st = os.lstat(path)
    except OSError:
        raise Refusal("BAD_PATH", "%s is missing" % what) from None
    if stat.S_ISLNK(st.st_mode):
        raise Refusal("SYMLINK", "%s is a symlink" % what)
    if not stat.S_ISREG(st.st_mode):
        raise Refusal("NON_REGULAR", "%s is not a regular file" % what)
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    try:
        fd = os.open(path, flags)
    except OSError:
        raise Refusal("BAD_PATH", "%s cannot be opened" % what) from None
    try:
        fst = os.fstat(fd)
        if not stat.S_ISREG(fst.st_mode) or (fst.st_dev, fst.st_ino) != (st.st_dev, st.st_ino):
            raise Refusal("NON_REGULAR", "%s changed while opening" % what)
        if fst.st_size > cap:
            raise Refusal("OVERSIZE", "%s is over the size cap" % what)
    except BaseException:
        os.close(fd)
        raise
    return fd


def _safe_rel(rel):
    if type(rel) is not str or not rel or _ctrl(rel) or rel.startswith("/") or "\\" in rel:
        raise Refusal("PATH_TRAVERSAL", "bad relative path")
    for part in rel.split("/"):
        if part in ("", ".", ".."):
            raise Refusal("PATH_TRAVERSAL", "bad relative path")
    return rel


def _join_checked(root, rel):
    """root + rel with every component below root lstat-checked (no symlink, directories only above the leaf)."""
    _safe_rel(rel)
    cur = root
    parts = rel.split("/")
    for part in parts[:-1]:
        cur = cur + "/" + part
        try:
            st = os.lstat(cur)
        except OSError:
            raise Refusal("BAD_PATH", "%s is missing" % rel) from None
        if stat.S_ISLNK(st.st_mode):
            raise Refusal("SYMLINK", "%s has a symlinked component" % rel)
        if not stat.S_ISDIR(st.st_mode):
            raise Refusal("NON_REGULAR", "%s has a non-directory parent" % rel)
    return cur + "/" + parts[-1]


def _list_dir(path, rel):
    try:
        st = os.lstat(path)
    except OSError:
        raise Refusal("BAD_PATH", "%s is missing" % rel) from None
    if stat.S_ISLNK(st.st_mode):
        raise Refusal("SYMLINK", "%s is a symlink" % rel)
    if not stat.S_ISDIR(st.st_mode):
        raise Refusal("NON_REGULAR", "%s is not a directory" % rel)
    try:
        names = os.listdir(path)
    except OSError:
        raise Refusal("BAD_PATH", "%s cannot be listed" % rel) from None
    if len(names) > 4096:
        raise Refusal("OVERSIZE", "%s lists too many entries" % rel)
    for n in names:
        if _ctrl(n) or not n.isascii() or n in (".", "..") or "/" in n:
            raise Refusal("PATH_TRAVERSAL", "%s holds an unsafe name" % rel)
    return sorted(names)


def _sha(b):
    return hashlib.sha256(b).hexdigest()


def canon(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False)


# ----------------------------------------------------------------------------------------------- linear scanners

def _need_text(text, what="text"):
    if type(text) is not str:
        raise Refusal("BAD_INPUT", "%s must be a str" % what)
    if len(text) > SCAN_CAP:
        raise Refusal("OVERSIZE", "%s is over the scan cap" % what)
    return text


# Unicode format characters (category Cf: zero-width space, soft hyphen, bidi controls, tag characters, ...). They
# all sit in planes 0, 1 and 14; the table is built once at import (one C-level translate per folded view).
_CF_TABLE = dict.fromkeys(c for r in (range(0x20000), range(0xE0000, 0xE1000)) for c in r
                          if unicodedata.category(chr(c)) == "Cf")


def _compose_class():
    """One character class (built once at import) of every character that can change NFKC beyond NFKD: Cf
    characters, every character that is the second half of a canonical composition (plus the Hangul medial and
    final jamo) and every character whose NFKD contains one. NFKC(t) is NFC(NFKD(t)) and canonical composition
    only ever joins a pair whose second character is in that set, so for a text with no match NFKC(t) == NFKD(t)
    and the costly composition pass is skipped (any supplementary-plane character always takes full NFKC). The
    seconds are collected from every decomposition (all sit below U+30000). The class is a single
    bracket expression searched once (no alternation, no repetition, so no backtracking)."""
    top = 0x30000
    second = bytearray(top)     # one byte per code point (no large int sets at import)
    second[0x1161:0x1176] = b"\x01" * 0x15
    second[0x11A8:0x11C3] = b"\x01" * 0x1B
    for c in range(top):
        d = unicodedata.decomposition(chr(c))
        if d and d[0] != "<":
            p = d.split()
            if len(p) == 2:
                second[int(p[1], 16)] = 1
    hit = bytearray(second)
    hit[0xAC00:0xD7A4] = b"\x01" * (0xD7A4 - 0xAC00)
    for c in range(top):
        if unicodedata.decomposition(chr(c)) and any(second[ord(x)] for x in unicodedata.normalize("NFKD", chr(c))):
            hit[c] = 1
    for c in _CF_TABLE:
        if c < top:
            hit[c] = 1
    # Only BMP spans are listed; every supplementary-plane character is in the class as one range (such a text
    # simply takes the exact NFKC path). A BMP-only list compiles to SRE's constant-time big charset, while
    # mixing in supplementary ranges would make SRE test the ranges one by one for every character.
    spans = []
    i = hit.find(1, 0, 0x10000)
    while i >= 0:
        j = hit.find(0, i, 0x10000)
        j = 0x10000 if j < 0 else j
        spans.append((i, j - 1))
        i = hit.find(1, j, 0x10000)
    spans.append((0x10000, 0x10FFFF))
    return re.compile("[" + "".join("\\U%08x" % a if a == b else "\\U%08x-\\U%08x" % (a, b) for a, b in spans) + "]")


_COMPOSE_RE = _compose_class()
_FOLD_CHUNK = 65536


def _casefold(v):
    """str.casefold in chunks: full case folding maps each character on its own (no context), so chunking gives
    the same string, while CPython's non-ASCII casefold scratch buffer (12 bytes per character) stays bounded."""
    if v.isascii() or len(v) <= _FOLD_CHUNK:
        return v.casefold()
    return "".join([v[i:i + _FOLD_CHUNK].casefold() for i in range(0, len(v), _FOLD_CHUNK)])


_NFKD_CHUNK = 4096


def _starter(ch):
    """True when ch and the first character of its NFKD both have combining class 0: canonical reordering never
    moves a mark across such a character, so NFKD(a + b) == NFKD(a) + NFKD(b) when b starts with one."""
    return unicodedata.combining(ch) == 0 and unicodedata.combining(unicodedata.normalize("NFKD", ch)[0]) == 0


def _nfkd_casefold(t):
    """casefold(NFKD(t)) in input chunks of about _NFKD_CHUNK characters, each cut just before a starter, so an 18x
    expanding text never needs one full-size scratch buffer. At most 16 characters are tried per cut (at most 128
    cuts per capped text); when none of them is a starter the rest of the text is taken in one piece."""
    n = len(t)
    if n <= _NFKD_CHUNK:
        return _casefold(unicodedata.normalize("NFKD", t))
    out = []
    i = 0
    while i < n:
        k = min(i + _NFKD_CHUNK, n)
        lim = min(k + 16, n)
        while k < lim and not _starter(t[k]):
            k += 1
        if k < n and not _starter(t[k]):
            k = n
        out.append(_casefold(unicodedata.normalize("NFKD", t[i:k])))
        i = k
    return "".join(out)


def fold(text):
    """NFKC + casefold view with format (Cf) characters removed (C-level passes), capped again after folding.
    Cf characters are removed from the input, before NFKC (so neighbours compose and the translate runs on the
    shorter, unexpanded text); no NFKC or casefold output contains a Cf character on Python 3.9, 3.12 or 3.13.
    A non-ASCII text with no Cf and no composing character (one class search) takes NFKD, which equals NFKC
    there, so expanding inputs skip the composition pass."""
    t = _need_text(text)
    if t.isascii():
        v = t.casefold()
    elif _COMPOSE_RE.search(t) is None:
        v = _nfkd_casefold(t)
    else:
        v = _casefold(unicodedata.normalize("NFKC", t.translate(_CF_TABLE)))
    if len(v) > SCAN_CAP:
        raise Refusal("OVERSIZE", "folded text is over the scan cap")
    return v


_ALNUM = bytes(range(48, 58)) + bytes(range(97, 123))
_DROP_NON_ALNUM = bytes(b for b in range(256) if b not in _ALNUM)
_SPACE_NON_ALNUM = bytes(b if b in _ALNUM else 32 for b in range(256))
_DROP_NON_JSON_BRACKETS = bytes(b for b in range(256) if b not in b"[]{}")
_CTRL_BYTES = bytes(b for b in range(32) if b not in (9, 10)) + b"\x7f"


def compact(view):
    """Lower-case ASCII letters and digits only (non-ASCII and punctuation dropped), via bytes passes."""
    return view.encode("ascii", "ignore").translate(None, _DROP_NON_ALNUM).decode("ascii")


def _entity_hits(low):
    """Numeric HTML entities for the at sign with any zero padding: '&#' 0* '64' or '&#x' 0* '40' (the ';' is
    optional, as browsers accept it). One split plus one lstrip per entity start, so linear."""
    if "&#" not in low:
        return 0
    n = 0
    for part in low.split("&#")[1:]:
        if part[:1] == "x":
            s = part[1:].lstrip("0")
            n += s[:2] == "40" and s[2:3] not in _HEX_DIGITS
        else:
            s = part.lstrip("0")
            n += s[:2] == "64" and s[2:3] not in _DEC_DIGITS
    return n


_HEX_DIGITS = tuple("0123456789abcdef")
_DEC_DIGITS = tuple("0123456789")


def at_sign_hits(text, escapes=True):
    """At signs: plain, fullwidth and small forms, zero-padded numeric and named entities, percent encoding,
    spelled-out bracket tokens (AT_TOKENS) and, when escapes is true, backslash escapes (AT_ESCAPES, AT_ES6).
    Runs on the folded view (NFKC, casefold, Cf removed), so fullwidth forms and zero-width characters inside a
    multi-character form are caught too. The whitespace-free view is built whenever an opening bracket, or both an
    'a' and a 't', occur (one split and one join, linear)."""
    v = fold(text)
    n = sum(v.count(f) for f in AT_FORMS) + _entity_hits(v)
    if escapes:
        n += sum(v.count(f) for f in AT_ESCAPES) + _es6_hits(v)
    if "[" in v or "(" in v or "{" in v or "<" in v or ("a" in v and "t" in v):
        squeezed = "".join(v.split())
        n += sum(squeezed.count(f) for f in AT_TOKENS)
    return n


def _es6_hits(v):
    """'\\u{' 0* '40' '}' (zero padding allowed, as in _entity_hits): one split plus one lstrip per start."""
    if AT_ES6 not in v:
        return 0
    return sum(1 for part in v.split(AT_ES6)[1:] if part.lstrip("0")[:3] == "40}")


def _word_hits(w):
    """Short marketplace names in a ' '-padded word view: the whole word, or the word with digits or a known
    commercial suffix glued on (so ordinary words that merely start with the same letters do not match)."""
    hits = []
    for tok in COMMERCIAL_WORD:
        key = " " + tok
        i = w.find(key)
        while i >= 0:
            j = i + len(key)
            rest = w[j:w.find(" ", j)]
            if not rest or rest.isdigit() or rest.startswith(COMMERCIAL_SUFFIX):
                hits.append(tok)
                break
            i = w.find(key, j)
    return hits


def commercial_hits(text):
    v = fold(text)
    c = compact(v)
    dashless = v.replace("-", "").replace("_", "")
    if not dashless.isascii():
        for d in DASHES:
            dashless = dashless.replace(d, "")
    hits = [tok for tok in COMMERCIAL_COMPACT if tok in c]
    for view in (v, dashless):
        hits += _word_hits(" " + view.encode("ascii", "replace").translate(_SPACE_NON_ALNUM).decode("ascii") + " ")
    hits += [tok for tok in COMMERCIAL_RAW if tok in v or tok in dashless]
    return sorted(set(hits))


def video_marker_hits(text):
    v = fold(text)
    return sorted(m for m in VIDEO_MARKERS if m in v)


def _pending_view(text):
    """Folded (NFKC, casefold, Cf removed) and whitespace-free, so '[ [pending_' and fullwidth forms count."""
    return "".join(fold(text).split())


def pending_count(text):
    """Every '[[PENDING_' placeholder start, folded and without a hit cap."""
    return _pending_view(text).count("[[pending_")


def word_count(text):
    return len(_need_text(text).split())


def text_hygiene(text):
    """(printable ascii, lf_only, max_col) without per-character Python loops; printable ascii is false when the
    text is not ASCII or carries a C0 control or DEL other than tab and LF."""
    t = _need_text(text)
    asc = t.isascii()
    if asc:
        a = t.encode("ascii")
        asc = len(a.translate(None, _CTRL_BYTES)) == len(a)
    return asc, "\r" not in t, max((len(x) for x in t.split("\n")), default=0)


def build_id_table(ids):
    """Frozen ID table: (frozenset of lower-case IDs, sorted tuple of their lengths)."""
    if type(ids) not in (set, frozenset):
        raise Refusal("BAD_INPUT", "ids must be a set")
    out = set()
    for x in ids:
        if type(x) is not str or not x or not x.isascii() or not x.isalnum() or len(x) > 64:
            raise Refusal("BAD_INPUT", "every ID must be a short ASCII alphanumeric str")
        out.add(x.lower())
    lens = tuple(sorted({len(x) for x in out}))
    if len(lens) > 4:
        raise Refusal("BAD_INPUT", "too many ID lengths")
    return frozenset(out), lens


_ALPHA_CACHE = [None, None]     # (ID set, bytes table that keeps only the characters any ID uses)


def _id_alphabet(idset):
    """A 256-byte translate table that keeps the characters used by the IDs and turns every other byte into a
    space (hex IDs keep only 0-9a-f), so runs that cannot hold an ID are split before any window is looked up."""
    if _ALPHA_CACHE[0] is not idset:
        try:
            chars = set("".join(idset).encode("ascii"))
        except (TypeError, UnicodeEncodeError):
            raise Refusal("BAD_INPUT", "table must come from build_id_table") from None
        if not chars <= set(_ALNUM):
            raise Refusal("BAD_INPUT", "table must come from build_id_table")
        _ALPHA_CACHE[1] = bytes(b if b in chars else 32 for b in range(256))
        _ALPHA_CACHE[0] = idset
    return _ALPHA_CACHE[1]


def id_hits(text, table):
    """Count of train-ID occurrences in the NFKC-casefolded text: every window of each ID length inside every
    maximal run of ID characters is one set lookup, so the cost is linear in the text length."""
    if type(table) is not tuple or len(table) != 2 or type(table[0]) is not frozenset or type(table[1]) is not tuple:
        raise Refusal("BAD_INPUT", "table must come from build_id_table")
    idset, lens = table
    if len(lens) > 4 or any(type(k) is not int or not 0 < k <= 64 for k in lens) or list(lens) != sorted(set(lens)):
        raise Refusal("BAD_INPUT", "table must come from build_id_table")
    if not lens:
        return 0
    keep = _id_alphabet(idset)
    v = fold(text)
    runs = v.encode("ascii", "replace").translate(keep).split()
    lo = lens[0]
    n = 0
    for r in runs:
        lr = len(r)
        if lr < lo:
            continue
        s = r.decode("ascii")
        for k in lens:
            if lr < k:
                break
            if lr == k:
                n += s in idset
            else:
                n += sum(1 for i in range(lr - k + 1) if s[i:i + k] in idset)
    return n


def load_json_strict(data):
    """Strict JSON: bytes, size cap, depth pre-scan (linear), no duplicate keys, no NaN or Infinity."""
    if type(data) is not bytes:
        raise Refusal("BAD_INPUT", "json input must be bytes")
    if len(data) > JSON_CAP:
        raise Refusal("OVERSIZE", "json over cap")
    depth = 0
    stripped = data.replace(b"\\\\", b"").replace(b'\\"', b"")
    for seg_i, seg in enumerate(stripped.split(b'"')):
        if seg_i % 2:
            continue
        for ch in seg.translate(None, _DROP_NON_JSON_BRACKETS):
            depth += 1 if ch in (91, 123) else -1
            if depth > JSON_DEPTH:
                raise Refusal("MALFORMED", "json too deep")

    def pairs(kv):
        d = {}
        for k, val in kv:
            if k in d:
                raise Refusal("MALFORMED", "duplicate json key")
            d[k] = val
        return d

    def bad_const(x):
        raise Refusal("MALFORMED", "non-finite json number")

    def num_int(s):
        # Same answer on every Python: no int is built from more than 32 characters (3.9 has no digit limit).
        if len(s) > JSON_NUM_CHARS:
            raise Refusal("MALFORMED", "json number too long")
        return int(s)

    def num_float(s):
        if len(s) > JSON_NUM_CHARS:
            raise Refusal("MALFORMED", "json number too long")
        v = float(s)
        if not math.isfinite(v):
            raise Refusal("MALFORMED", "non-finite json number")
        return v

    try:
        return json.loads(data.decode("utf-8"), object_pairs_hook=pairs, parse_constant=bad_const,
                          parse_int=num_int, parse_float=num_float)
    except Refusal:
        raise
    except (ValueError, RecursionError):
        raise Refusal("MALFORMED", "json does not parse") from None


# ----------------------------------------------------------------------------------------------- train IDs

def load_train_ids(path, pin=TRAIN_SHA12):
    """RescuerID + PetID set from train.csv (read in place, never copied); pin None only for synthetic tests."""
    import csv
    check_abs_path(path, "--train-csv")
    fd = open_regular(path, CSV_CAP, "--train-csv")
    raw = _HashReader(fd, CSV_CAP)
    text = io.TextIOWrapper(io.BufferedReader(raw, 65536), encoding="utf-8", newline="")
    ids = set()
    try:
        rows = csv.reader(text)
        head = next(rows)
        if "PetID" not in head or "RescuerID" not in head:
            raise Refusal("MALFORMED", "--train-csv: PetID/RescuerID missing")
        ip, ir = head.index("PetID"), head.index("RescuerID")
        for row in rows:
            if len(row) != len(head):
                raise Refusal("MALFORMED", "--train-csv: short row")
            ids.add(row[ip])
            ids.add(row[ir])
    except (UnicodeDecodeError, StopIteration, csv.Error):
        raise Refusal("MALFORMED", "--train-csv does not parse") from None
    finally:
        text.close()
    if pin is not None and raw.sha.hexdigest()[:12] != pin:
        raise Refusal("PIN_MISMATCH", "--train-csv is not the pinned train.csv")
    if pin is not None and len(ids) != TRAIN_IDS:
        raise Refusal("PIN_MISMATCH", "--train-csv ID count differs")
    return ids


# ----------------------------------------------------------------------------------------------- media and holds

def media_block():
    return {
        "v522_baseline": {"tag": V522_TAG, "item": V522_ITEM, "release_commit12": V522_COMMIT12,
                          "mp4_sha12": V522_MP4_SHA12, "unlisted_demo_link": V522_URL,
                          "scope": "v5.2.2 baseline media only; not a v5.6 video"},
        "v56": {"video_status": HOLD, "translation_status": NATIVE, "video_url": None,
                "kokoro_mp4_rendered": False, "kokoro_mp4_uploaded": False},
    }


def override_seal(rec):
    body = {k: rec[k] for k in sorted(rec) if k != "seal"}
    return _sha(canon(body).encode("ascii"))


OVERRIDE_KEYS = ("clears", "evidence_sha256", "item", "kind", "seal", "signer")
OVERRIDE_CODES = ("OVERRIDE_SHAPE", "OVERRIDE_FIELDS", "OVERRIDE_CLEARS", "OVERRIDE_EVIDENCE", "OVERRIDE_SEAL")


def check_override(rec):
    """An explicit signed override record. The seal is a SHA-256 integrity seal over the other fields, not a
    cryptographic signature: it proves the record was written as a whole, the owner still has to approve it."""
    f = []
    if type(rec) is not dict or any(type(k) is not str for k in rec) or tuple(sorted(rec)) != OVERRIDE_KEYS:
        return ["OVERRIDE_SHAPE"]
    kind, signer, item, seal = rec["kind"], rec["signer"], rec["item"], rec["seal"]
    if type(kind) is not str or kind != "hold-override" or type(signer) is not str or signer != "luohu-arch":
        f.append("OVERRIDE_FIELDS")
    elif type(item) is not str or not item or len(item) > 16 or not item.isascii() or not item.isdigit():
        f.append("OVERRIDE_FIELDS")
    cl = rec["clears"]
    if type(cl) is not list or not cl or len(cl) > 2 or any(type(c) is not str or c not in (HOLD, NATIVE)
                                                            for c in cl) or len(set(cl)) != len(cl):
        f.append("OVERRIDE_CLEARS")
    ev = rec["evidence_sha256"]
    if type(ev) is not str or len(ev) != 64 or any(c not in "0123456789abcdef" for c in ev):
        f.append("OVERRIDE_EVIDENCE")
    if type(seal) is not str:
        f.append("OVERRIDE_SEAL")
    if not f and seal != override_seal(rec):
        f.append("OVERRIDE_SEAL")
    return f


def _strings(obj, budget=10000):
    """Every str leaf and key of a JSON-like value, walked with an explicit stack of containers: at most budget
    nodes and JSON_DEPTH levels; any other value type is refused. Each container is size-checked against the
    remaining budget before any child is touched, and its children are counted then, so a wide list is refused
    at once and the stack never holds more than budget entries."""
    t = type(obj)
    if t is str:
        return [obj]
    if t is not dict and t is not list:
        if obj is not None and t is not bool and t is not int and t is not float:
            raise Refusal("BAD_INPUT", "unsupported value type")
        return []
    out = []
    stack = [(obj, 0)]
    budget -= 1
    while stack:
        node, depth = stack.pop()
        if len(node) > budget:
            raise Refusal("OVERSIZE", "candidate manifest too large")
        if node and depth >= JSON_DEPTH:
            raise Refusal("MALFORMED", "candidate manifest too deep")
        budget -= len(node)
        if type(node) is dict:
            if any(type(k) is not str for k in node):
                raise Refusal("BAD_INPUT", "non-str key")
            out.extend(node)
            children = node.values()
        else:
            children = node
        for v in children:
            t = type(v)
            if t is str:
                out.append(v)
            elif t is dict or t is list:
                stack.append((v, depth + 1))
            elif v is not None and t is not bool and t is not int and t is not float:
                raise Refusal("BAD_INPUT", "unsupported value type")
    return out


def check_media(cand, override=None):
    """Fail-closed hold check on a candidate release media block. Returns sorted finding codes. Every value is
    type-checked first (iterative walk, depth and node caps); a given override is always validated."""
    strings = _strings(cand)
    f = set(check_override(override)) if override is not None else set()
    if type(cand) is not dict or set(cand) != {"v522_baseline", "v56"}:
        return sorted(f | {"MEDIA_SHAPE"})
    base, v56 = cand["v522_baseline"], cand["v56"]
    if type(base) is not dict or type(v56) is not dict:
        return sorted(f | {"MEDIA_SHAPE"})
    want = media_block()
    if base != want["v522_baseline"]:
        f.add("V522_MEDIA_DRIFT")
    if set(v56) != set(want["v56"]):
        f.add("MEDIA_SHAPE")
    cleared = set()
    if v56.get("video_status") != HOLD:
        cleared.add(HOLD)
    if v56.get("translation_status") != NATIVE:
        cleared.add(NATIVE)
    if v56.get("video_url") is not None or v56.get("kokoro_mp4_rendered") is not False \
            or v56.get("kokoro_mp4_uploaded") is not False:
        cleared.add(HOLD)
    if cleared and (override is None or f & set(OVERRIDE_CODES) or not cleared <= set(override["clears"])):
        f.add("HOLD_CLEARED_WITHOUT_OVERRIDE")
    # Every scanned string (values and keys, except the pinned v5.2.2 link) is joined with LF and each scanner runs
    # once on the joined text, so the cost is linear in the total length and not per string. A form split across
    # two strings can only add a finding (fail closed), never hide one. The exemption removes exactly one string
    # equal to the link, and only when the baseline holds that exact link, so the scanned strings are the same
    # multiset as with a path check (an equal string anywhere else is still scanned).
    link = base.get("unlisted_demo_link")
    if type(link) is str and link == V522_URL:
        strings.remove(V522_URL)
    if sum(map(len, strings)) + len(strings) > SCAN_CAP:
        raise Refusal("OVERSIZE", "candidate manifest text is over the scan cap")
    joined = "\n".join(strings)
    if video_marker_hits(joined):
        f.add("INVENTED_VIDEO_URL")
    if at_sign_hits(joined) or commercial_hits(joined):
        f.add("MEDIA_TEXT")
    return sorted(f)


# ----------------------------------------------------------------------------------------------- pages manifest

TREE_DEPTH = 16
MAX_ROUTES = 64


def _tree(root, rel, recursive, out, depth=0):
    """Entries (rel, bytes, sha256) under a preserved route. Recursive routes also record every subdirectory as
    (rel + "/", 0, "dir"), so adding or removing even an empty subdirectory changes the tree digest. Symlinks,
    non-regular files and hard links are refused, as on deploy routes."""
    if depth > TREE_DEPTH:
        raise Refusal("OVERSIZE", "%s is nested too deep" % rel)
    path = _join_checked(root, rel)
    for name in _list_dir(path, rel):
        sub = rel + "/" + name
        st = os.lstat(path + "/" + name)
        if stat.S_ISLNK(st.st_mode):
            raise Refusal("SYMLINK", "%s is a symlink" % sub)
        if stat.S_ISDIR(st.st_mode):
            if recursive:
                out.append((sub + "/", 0, "dir"))
                _tree(root, sub, recursive, out, depth + 1)
            continue
        if not stat.S_ISREG(st.st_mode):
            raise Refusal("NON_REGULAR", "%s is not a regular file" % sub)
        if st.st_nlink != 1:
            raise Refusal("NON_REGULAR", "%s is hard-linked" % sub)
        b = read_regular(path + "/" + name, FILE_CAP, sub)
        out.append((sub, len(b), _sha(b)))
    return out


def tree_digest(entries):
    return _sha("".join("%s\t%d\t%s\n" % e for e in entries).encode("ascii"))


def _route_key(route):
    """'/a/b/' -> 'a/b' casefolded ('/' -> ''), so case and trailing-slash variants share one key."""
    if type(route) is not str or not route.startswith("/") or _ctrl(route) or "\\" in route:
        raise Refusal("PATH_TRAVERSAL", "bad route")
    key = route.strip("/").casefold()
    if key:
        _safe_rel(key)
    return key


def _covers(a, b):
    """True when key a is key b or one of its ancestors ('' is the ancestor of every key)."""
    return a == b or a == "" or b.startswith(a + "/")


def _check_routes(routes, preserve):
    """Refuse malformed route tuples, duplicate routes or sources (case and trailing slash ignored) and any
    ancestor/descendant overlap, on the route and on the source, except below a top-level-files preserved route
    (which covers only its own files)."""
    if type(routes) is not tuple or type(preserve) is not tuple or len(routes) + len(preserve) > MAX_ROUTES:
        raise Refusal("BAD_INPUT", "routes must be short tuples")
    keys = []
    for r in routes:
        if type(r) is not tuple or len(r) != 4 or type(r[2]) is not tuple or type(r[3]) is not bool:
            raise Refusal("BAD_INPUT", "deploy route must be (route, src, files, status_required)")
        keys.append((_route_key(r[0]), _safe_rel(r[1]).casefold(), True, r[0]))
    for r in preserve:
        if type(r) is not tuple or len(r) != 5 or type(r[2]) is not bool or type(r[3]) is not int \
                or type(r[4]) is not str:
            raise Refusal("BAD_INPUT", "preserved route must be (route, src, recursive, count, tree_sha256)")
        keys.append((_route_key(r[0]), _safe_rel(r[1]).casefold(), r[2], r[0]))
    for i, (ra, sa, ca, name) in enumerate(keys):
        for rb, sb, cb, _n in keys[i + 1:]:
            if ra == rb or sa == sb:
                raise Refusal("DUPLICATE_ROUTE", "duplicate route or source %s" % name)
            if (ca and (_covers(ra, rb) or _covers(sa, sb))) or (cb and (_covers(rb, ra) or _covers(sb, sa))):
                raise Refusal("DUPLICATE_ROUTE", "route or source %s overlaps another route" % name)


def _files_match(listed, want):
    """Exact MANIFEST.json files map: same names, each {"bytes": int, "sha256": str} with exact types."""
    if type(listed) is not dict or set(listed) != set(want):
        return False
    for name, w in want.items():
        e = listed[name]
        if type(e) is not dict or set(e) != {"bytes", "sha256"} or type(e["bytes"]) is not int \
                or type(e["sha256"]) is not str or e["bytes"] != w["bytes"] or e["sha256"] != w["sha256"]:
            return False
    return True


def build_pages(root, routes=DEPLOY_ROUTES, preserve=PRESERVE_ROUTES, pinned=True):
    """(manifest dict, findings, blobs) for the deploy routes; refuses unsafe trees and duplicate or overlapping
    targets."""
    _check_routes(routes, preserve)
    findings = []
    blobs = {}
    out_routes = []
    for route, src, files, need_status in routes:
        path = _join_checked(root, src)
        names = _list_dir(path, src)
        entries = []
        for name in names:
            st = os.lstat(path + "/" + name)
            if stat.S_ISLNK(st.st_mode):
                raise Refusal("SYMLINK", "%s/%s is a symlink" % (src, name))
            if not stat.S_ISREG(st.st_mode):
                raise Refusal("NON_REGULAR", "%s/%s is not a regular file" % (src, name))
            if st.st_nlink != 1:
                raise Refusal("NON_REGULAR", "%s/%s is hard-linked" % (src, name))
            b = read_regular(path + "/" + name, FILE_CAP, src + "/" + name)
            blobs[src + "/" + name] = b
            entries.append({"name": name, "bytes": len(b), "sha256": _sha(b)})
        got = tuple((e["name"], e["bytes"], e["sha256"]) for e in entries)
        if pinned and got != tuple(files):
            findings.append("PAGES_PIN_DRIFT: " + route)
        mf = blobs.get(src + "/MANIFEST.json")
        if mf is None:
            findings.append("PAGES_MANIFEST_MISSING: " + route)
        else:
            m = load_json_strict(mf)
            m = m if type(m) is dict else {}
            want = {e["name"]: {"bytes": e["bytes"], "sha256": e["sha256"]} for e in entries
                    if e["name"] != "MANIFEST.json"}
            if not _files_match(m.get("files"), want):
                findings.append("PAGES_MANIFEST_MISMATCH: " + route)
            if need_status and ("video_status" not in m or "translation_status" not in m):
                findings.append("PAGES_STATUS_MISSING: " + route)
            if "video_status" in m and m["video_status"] != HOLD:
                findings.append("PAGES_HOLD_CLEARED: " + route)
            if "translation_status" in m and m["translation_status"] != NATIVE:
                findings.append("PAGES_NATIVE_CLEARED: " + route)
        out_routes.append({"route": route, "source": src, "files": entries,
                           "tree_sha256": tree_digest([(src + "/" + e["name"], e["bytes"], e["sha256"])
                                                       for e in entries]),
                           "action": "PUBLISH_NEW_SUBDIR"})
    locks = []
    for route, src, rec, count, pin in preserve:
        ents = _tree(root, src, rec, [])
        nfiles = sum(1 for e in ents if e[2] != "dir")
        dig = tree_digest(ents)
        if pinned and (nfiles != count or dig != pin):
            findings.append("PRESERVE_DRIFT: " + route)
        locks.append({"route": route, "source": src, "scope": "recursive" if rec else "top-level files",
                      "files": nfiles, "tree_sha256": dig, "mutate": False, "overwrite": False, "delete": False})
    return {"deploy": out_routes, "preserve": locks}, findings, blobs


# ----------------------------------------------------------------------------------------------- writeup diff

def extract_v56_delta(src_bytes):
    """BEGIN + WRITEUP_BODY + END + LF from the pack script source, read with ast (never executed)."""
    if type(src_bytes) is not bytes or len(src_bytes) > FILE_CAP:
        raise Refusal("BAD_INPUT", "pack script source must be bytes within the file cap")
    try:
        tree = ast.parse(src_bytes.decode("utf-8"))
    except (UnicodeDecodeError, SyntaxError, ValueError, RecursionError, MemoryError):
        raise Refusal("MALFORMED", "pack script does not parse") from None
    consts = {}
    for node in tree.body:
        if type(node) is ast.Assign and len(node.targets) == 1 and type(node.targets[0]) is ast.Name:
            name = node.targets[0].id
            v = node.value
            if name in ("BEGIN", "END") and type(v) is ast.Constant and type(v.value) is str:
                consts[name] = v.value
            elif name == "WRITEUP_BODY" and type(v) is ast.Call and type(v.func) is ast.Attribute \
                    and v.func.attr == "join" and type(v.func.value) is ast.Constant and v.func.value.value == "\n" \
                    and len(v.args) == 1 and type(v.args[0]) is ast.Tuple \
                    and all(type(e) is ast.Constant and type(e.value) is str for e in v.args[0].elts):
                consts[name] = "\n".join(e.value for e in v.args[0].elts)
    if set(consts) != {"BEGIN", "END", "WRITEUP_BODY"}:
        raise Refusal("MALFORMED", "pack script lacks the writeup constants")
    return consts["BEGIN"], consts["WRITEUP_BODY"], consts["END"]


def _uniq_words(text):
    return set(compact_words(text))


def compact_words(text):
    v = fold(text).encode("ascii", "ignore")
    return v.translate(_SPACE_NON_ALNUM).decode("ascii").split()


def writeup_contract(v56_body, v522_text, table):
    f = []
    w56, w522 = word_count(v56_body), word_count(v522_text)
    if w56 > WORD_LIMIT:
        f.append("V56_WORD_LIMIT")
    if w522 > WORD_LIMIT:
        f.append("V522_WORD_LIMIT")
    if pending_count(v56_body):
        f.append("V56_PENDING_PLACEHOLDER")
    raw, unclosed = placeholders(v522_text)
    ph = sorted(set(raw))
    if unclosed or tuple(sorted(raw)) != V522_PLACEHOLDERS or pending_count(v522_text) != len(raw):
        f.append("V522_PLACEHOLDER_SET")
    for tag, t in (("V56", v56_body), ("V522", v522_text)):
        if at_sign_hits(t):
            f.append(tag + "_AT_SIGN")
        if commercial_hits(t):
            f.append(tag + "_COMMERCIAL")
        if table is not None and id_hits(t, table):
            f.append(tag + "_TRAIN_ID")
        for pin in SHARED_PINS:
            if pin not in t:
                f.append(tag + "_MISSING_SHARED_PIN")
    if video_marker_hits(v56_body):
        f.append("V56_VIDEO_LINK_WHILE_HOLD")
    if NATIVE not in v56_body:
        f.append("V56_NATIVE_LABEL_MISSING")
    a, b = _uniq_words(v56_body), _uniq_words(v522_text)
    diff = {"v56_words": w56, "v522_words": w522, "word_limit": WORD_LIMIT,
            "v56_pending": pending_count(v56_body), "v522_placeholders_repo_draft": list(ph),
            "unique_words_v56": len(a), "unique_words_v522": len(b), "unique_shared": len(a & b),
            "unique_added": len(a - b), "unique_removed": len(b - a), "shared_pins": list(SHARED_PINS)}
    return diff, f


def placeholders(text):
    """(exact '[[PENDING_...]]' placeholders in order, count of unclosed ones): one split, one bounded find per
    part, no hit cap."""
    out, unclosed = [], 0
    for part in _need_text(text).split("[[PENDING_")[1:]:
        j = part.find("]]")
        if j < 0:
            unclosed += 1
        else:
            out.append("[[PENDING_" + part[:j] + "]]")
    return out, unclosed


# ----------------------------------------------------------------------------------------------- verify

def competition_root():
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _pinned_text(root, spec):
    rel, size, sha = spec
    b = read_regular(_join_checked(root, rel), FILE_CAP, rel)
    ok = len(b) == size and _sha(b) == sha
    try:
        return b.decode("utf-8"), ok
    except UnicodeDecodeError:
        raise Refusal("MALFORMED", "%s is not UTF-8" % rel) from None


def _drop_js_at_constant(t):
    """t without the JS_AT_CONSTANT line when it occurs exactly once and stands alone on its line (only spaces or
    tabs around it); otherwise t unchanged, so every escape in it is counted."""
    if t.count(JS_AT_CONSTANT) != 1:
        return t
    i = t.find(JS_AT_CONSTANT)
    j = i + len(JS_AT_CONSTANT)
    a = t.rfind("\n", 0, i) + 1
    b = t.find("\n", j)
    b = len(t) if b < 0 else b
    if t[a:i].strip(" \t") or t[j:b].strip(" \t"):
        return t
    return t[:a] + t[b:]


def scan_blob(name, b, table, strict_text):
    f = []
    try:
        t = b.decode("utf-8")
    except UnicodeDecodeError:
        return ["NOT_UTF8: " + name]
    if strict_text:
        asc, lf, col = text_hygiene(t)
        if not asc or not lf or col > 120 or not t.endswith("\n"):
            f.append("OWN_HYGIENE: " + name)
    # Route assets: only .css is exempt (it carries at-rules); every other asset and strict text gets every form,
    # escapes included. The one exception is the exact standalone JS_AT_CONSTANT line in JS_AT_FILE (the Share
    # Studio's own at-sign filter), which is cut out before the scan when it occurs there exactly once.
    if strict_text or not name.endswith(".css"):
        body = t if strict_text or name != JS_AT_FILE else _drop_js_at_constant(t)
        if at_sign_hits(body):
            f.append("AT_SIGN: " + name)
    if commercial_hits(t):
        f.append("COMMERCIAL: " + name)
    if table is not None and id_hits(t, table):
        f.append("TRAIN_ID: " + name)
    return f


def verify(root, table):
    findings = []
    pages, pf, blobs = build_pages(root)
    findings += pf
    for name in sorted(blobs):
        findings += scan_blob(name, blobs[name], table, False)
    media = media_block()
    findings += ["MEDIA: " + c for c in check_media(media)]
    card, ok = _pinned_text(root, LAUNCH_CARD)
    if not ok:
        findings.append("PIN_DRIFT: " + LAUNCH_CARD[0])
    if V522_MP4_SHA12 not in card:
        findings.append("LAUNCH_CARD_MP4_MISSING")
    if V522_URL in card:
        findings.append("LAUNCH_CARD_URL_UNEXPECTED")
    src, ok = _pinned_text(root, PACK_SCRIPT)
    if not ok:
        findings.append("PIN_DRIFT: " + PACK_SCRIPT[0])
    begin, body, end = extract_v56_delta(src.encode("utf-8"))
    delta = (begin + body + end + "\n").encode("utf-8")
    if len(delta) != V56_DELTA_BYTES or _sha(delta)[:12] != V56_DELTA_SHA12:
        findings.append("V56_DELTA_DRIFT")
    v522, ok = _pinned_text(root, V522_WRITEUP)
    if not ok:
        findings.append("PIN_DRIFT: " + V522_WRITEUP[0])
    diff, wf = writeup_contract(body, v522, table)
    findings += wf
    for rel in OWN_FILES:
        try:
            b = read_regular(_join_checked(root, rel), FILE_CAP, rel)
        except Refusal as e:
            findings.append("OWN_FILE_" + e.code + ": " + rel)
            continue
        findings += scan_blob(rel, b, table, True)
    report = {
        "schema": SCHEMA, "item": ITEM, "identity": "academic",
        "media": media, "pages": pages,
        "writeup": {"v56_delta_bytes": len(delta), "v56_delta_sha256": _sha(delta),
                    "v522_draft": V522_WRITEUP[0], "v522_draft_sha256": V522_WRITEUP[2], "diff": diff},
        "train_ids": {"csv_sha12": TRAIN_SHA12, "ids": TRAIN_IDS if table is not None else 0,
                      "hits": sum(1 for x in findings if "TRAIN_ID" in x)},
        "findings": sorted(findings),
        "status": "RELEASE_RECONCILE_GO" if not findings else "RELEASE_RECONCILE_HOLD",
    }
    report["digest"] = _sha(canon(report).encode("ascii"))
    return report


def render(report):
    return json.dumps(report, sort_keys=True, indent=1, ensure_ascii=True, allow_nan=False) + "\n"


# ----------------------------------------------------------------------------------------------- simulate-matrix

def _wr(path, data, mode="wb"):
    with open(path, mode) as fh:
        fh.write(data)


def _fixture_manifest(**kw):
    man = {"files": {"a.txt": {"bytes": 6, "sha256": _sha(b"alpha\n")}}, "video_status": HOLD,
           "translation_status": NATIVE}
    man.update(kw)
    return man


def _fixture(base):
    """A tiny synthetic competition tree with one deploy route and one preserved route."""
    os.mkdir(base + "/web")
    os.mkdir(base + "/web/site")
    os.mkdir(base + "/web/keep")
    files = {"web/site/a.txt": b"alpha\n", "web/keep/b.txt": b"beta\n", "web/root.txt": b"root\n"}
    for rel, b in files.items():
        _wr(base + "/" + rel, b)
    _wr(base + "/web/site/MANIFEST.json", canon(_fixture_manifest()).encode("ascii"))
    routes = (("/site/", "web/site", (), True),)
    keep = (("/keep/", "web/keep", True, 1, ""),)
    return routes, keep


def _case(fn):
    try:
        r = fn()
        return sorted(r) if r else ["OK"]
    except Refusal as e:
        return ["REFUSED_" + e.code]


def simulate_matrix():
    rows = []
    good = media_block()

    def mut(path, val):
        m = json.loads(canon(good))
        d = m
        for k in path[:-1]:
            d = d[k]
        d[path[-1]] = val
        return m

    ov = {"kind": "hold-override", "item": "999", "clears": [HOLD], "evidence_sha256": "0" * 64,
          "signer": "luohu-arch", "seal": ""}
    ov["seal"] = override_seal(ov)
    bad_seal = dict(ov, seal="f" * 64)
    media_cases = (
        ("media_ok", good, None, ["OK"]),
        ("hold_cleared", mut(("v56", "video_status"), "MP4_READY"), None, ["HOLD_CLEARED_WITHOUT_OVERRIDE"]),
        ("native_cleared", mut(("v56", "translation_status"), "REVIEWED"), None, ["HOLD_CLEARED_WITHOUT_OVERRIDE"]),
        ("invented_v56_url", mut(("v56", "video_url"), "https://youtu.be/AAAAAAAAAAA"), None,
         ["HOLD_CLEARED_WITHOUT_OVERRIDE", "INVENTED_VIDEO_URL"]),
        ("kokoro_rendered", mut(("v56", "kokoro_mp4_rendered"), True), None, ["HOLD_CLEARED_WITHOUT_OVERRIDE"]),
        ("kokoro_uploaded", mut(("v56", "kokoro_mp4_uploaded"), True), None, ["HOLD_CLEARED_WITHOUT_OVERRIDE"]),
        ("v522_url_drift", mut(("v522_baseline", "unlisted_demo_link"), "https://youtu.be/BBBBBBBBBBB"), None,
         ["INVENTED_VIDEO_URL", "V522_MEDIA_DRIFT"]),
        ("v522_tag_v56", mut(("v522_baseline", "tag"), "v5.6"), None, ["V522_MEDIA_DRIFT"]),
        ("v522_mp4_drift", mut(("v522_baseline", "mp4_sha12"), "000000000000"), None, ["V522_MEDIA_DRIFT"]),
        ("url_in_scope_text", mut(("v522_baseline", "scope"), "see youtube"), None,
         ["INVENTED_VIDEO_URL", "V522_MEDIA_DRIFT"]),
        ("hold_cleared_signed_override", mut(("v56", "video_status"), "MP4_READY"), ov, ["OK"]),
        ("hold_cleared_bad_seal", mut(("v56", "video_status"), "MP4_READY"), bad_seal,
         ["HOLD_CLEARED_WITHOUT_OVERRIDE", "OVERRIDE_SEAL"]),
        ("native_cleared_hold_override", mut(("v56", "translation_status"), "REVIEWED"), ov,
         ["HOLD_CLEARED_WITHOUT_OVERRIDE"]),
        ("override_wrong_signer", mut(("v56", "video_status"), "MP4_READY"), dict(ov, signer="someone"),
         ["HOLD_CLEARED_WITHOUT_OVERRIDE", "OVERRIDE_FIELDS"]),
        ("override_extra_key", mut(("v56", "video_status"), "MP4_READY"), dict(ov, extra=1),
         ["HOLD_CLEARED_WITHOUT_OVERRIDE", "OVERRIDE_SHAPE"]),
        ("media_extra_key", dict(good, extra={}), None, ["MEDIA_SHAPE"]),
    )
    for name, cand, o, want in media_cases:
        got = _case(lambda: check_media(cand, o))
        rows.append({"case": name, "want": want, "got": got, "ok": got == want})

    idt = build_id_table({"zq" + "%07x" % i for i in range(64)})
    body = "Model bundle bf84f90a4bc8 stays; copy carries NEEDS_NATIVE_REVIEW.\n"
    base = "Draft [[PENDING_V521_CODE_COMMIT]] [[PENDING_V521_VIDEO_URL]] bf84f90a4bc8\n"
    wcases = (
        ("writeup_ok", body, base, []),
        ("v56_pending", body + "[[PENDING_X]]", base, ["V56_PENDING_PLACEHOLDER"]),
        ("v56_at_sign", body + "x" + AT + "y", base, ["V56_AT_SIGN"]),
        ("v56_fullwidth_at", body + "x\uff20y", base, ["V56_AT_SIGN"]),
        ("v56_commercial", body + "rrevif"[::-1], base, ["V56_COMMERCIAL"]),
        ("v56_commercial_word", body + " " + "yfipa"[::-1] + ".", base, ["V56_COMMERCIAL"]),
        ("v56_commercial_inner_word_ok", body + " gap if y ", base, []),
        ("v56_commercial_split", body + "krow-pu"[::-1], base, ["V56_COMMERCIAL"]),
        ("v56_train_id", body + "zq0000003", base, ["V56_TRAIN_ID"]),
        ("v56_train_id_upper_glued", body + "xZQ0000005y", base, ["V56_TRAIN_ID"]),
        ("v56_video_link", body + "youtu.be/x", base, ["V56_VIDEO_LINK_WHILE_HOLD"]),
        ("v56_words", body + "w " * WORD_LIMIT, base, ["V56_WORD_LIMIT"]),
        ("v56_no_native", "bf84f90a4bc8\n", base, ["V56_NATIVE_LABEL_MISSING"]),
        ("v56_no_pin", "NEEDS_NATIVE_REVIEW\n", base, ["V56_MISSING_SHARED_PIN"]),
        ("v522_new_placeholder", body, base + "[[PENDING_Z]]", ["V522_PLACEHOLDER_SET"]),
        ("v522_words", body, base + "w " * WORD_LIMIT, ["V522_WORD_LIMIT"]),
    )
    for name, b, v, want in wcases:
        got = _case(lambda: writeup_contract(b, v, idt)[1])
        rows.append({"case": name, "want": want or ["OK"], "got": got, "ok": got == (want or ["OK"])})

    tmp = tempfile.mkdtemp(prefix=TMP_PREFIX, dir="/private/tmp")
    try:
        def fs(name, setup, want, routes_fn=None):
            d = tmp + "/" + name
            os.mkdir(d)
            routes, keep = _fixture(d)
            if setup:
                setup(d)
            if routes_fn:
                routes, keep = routes_fn(routes, keep)
            got = _case(lambda: build_pages(d, routes, keep, pinned=False)[1])
            rows.append({"case": "fs_" + name, "want": want, "got": got, "ok": got == want})

        fs("ok", None, ["OK"])
        fs("symlink_file", lambda d: os.symlink(d + "/web/site/a.txt", d + "/web/site/l.txt"), ["REFUSED_SYMLINK"])
        fs("symlink_dir", lambda d: os.symlink(d + "/web/keep", d + "/web/site/sub"), ["REFUSED_SYMLINK"])
        fs("fifo", lambda d: os.mkfifo(d + "/web/site/p"), ["REFUSED_NON_REGULAR"])
        fs("subdir", lambda d: os.mkdir(d + "/web/site/sub"), ["REFUSED_NON_REGULAR"])
        fs("hardlink", lambda d: os.link(d + "/web/site/a.txt", d + "/web/site/h.txt"), ["REFUSED_NON_REGULAR"])
        fs("preserve_symlink", lambda d: os.symlink(d + "/web/root.txt", d + "/web/keep/l"), ["REFUSED_SYMLINK"])
        fs("preserve_fifo", lambda d: os.mkfifo(d + "/web/keep/p"), ["REFUSED_NON_REGULAR"])
        fs("traversal", None, ["REFUSED_PATH_TRAVERSAL"],
           lambda r, k: ((("/x/", "web/../web/site", (), False),), k))
        fs("abs_source", None, ["REFUSED_PATH_TRAVERSAL"], lambda r, k: ((("/x/", "/etc", (), False),), k))
        fs("duplicate_route", None, ["REFUSED_DUPLICATE_ROUTE"],
           lambda r, k: (r + (("/site/", "web/keep", (), False),), k))
        fs("duplicate_route_case", None, ["REFUSED_DUPLICATE_ROUTE"],
           lambda r, k: (r + (("/SITE/", "web/x", (), False),), k))
        fs("duplicate_route_slash", None, ["REFUSED_DUPLICATE_ROUTE"],
           lambda r, k: (r + (("/site", "web/x", (), False),), k))
        fs("duplicate_source_case", None, ["REFUSED_DUPLICATE_ROUTE"],
           lambda r, k: (r + (("/other/", "WEB/site", (), False),), k))
        fs("overlap_preserved", None, ["REFUSED_DUPLICATE_ROUTE"],
           lambda r, k: (r, k + (("/site/", "web/x", False, 0, ""),)))
        fs("deploy_inside_preserved", None, ["REFUSED_DUPLICATE_ROUTE"],
           lambda r, k: (r + (("/keep/sub/", "web/keep/sub", (), False),), k))
        fs("preserve_twice", None, ["REFUSED_DUPLICATE_ROUTE"], lambda r, k: (r, k + k))
        fs("route_tuple_short", None, ["REFUSED_BAD_INPUT"], lambda r, k: ((("/x/", "web/x", ()),), k))
        fs("preserve_hardlink", lambda d: os.link(d + "/web/keep/b.txt", d + "/web/keep/h.txt"),
           ["REFUSED_NON_REGULAR"])
        fs("manifest_mismatch", lambda d: _wr(d + "/web/site/a.txt", b"x", "ab"),
           ["PAGES_MANIFEST_MISMATCH: /site/"])
        fs("manifest_float_bytes", lambda d: _wr(d + "/web/site/MANIFEST.json", canon(_fixture_manifest(
            files={"a.txt": {"bytes": 6.0, "sha256": _sha(b"alpha\n")}})).encode("ascii")),
           ["PAGES_MANIFEST_MISMATCH: /site/"])
        fs("manifest_dup_key", lambda d: _wr(d + "/web/site/MANIFEST.json", b'{"files":{},"files":{}}'),
           ["REFUSED_MALFORMED"])
        fs("manifest_hold_cleared", lambda d: _wr(d + "/web/site/MANIFEST.json",
           canon(_fixture_manifest(video_status="READY")).encode("ascii")), ["PAGES_HOLD_CLEARED: /site/"])
        fs("manifest_status_missing", lambda d: _wr(d + "/web/site/MANIFEST.json",
           canon({"files": _fixture_manifest()["files"]}).encode("ascii")), ["PAGES_STATUS_MISSING: /site/"])
    finally:
        _rmtree(tmp)
    ok = all(r["ok"] for r in rows)
    out = {"schema": SCHEMA, "cases": len(rows), "rows": rows, "status": "MATRIX_GO" if ok else "MATRIX_FAIL"}
    out["digest"] = _sha(canon(out).encode("ascii"))
    return out


def _rmtree(top):
    for dirpath, dirnames, filenames in os.walk(top, topdown=False):
        for n in filenames + dirnames:
            p = os.path.join(dirpath, n)
            if os.path.islink(p) or not os.path.isdir(p):
                os.unlink(p)
            else:
                os.rmdir(p)
    os.rmdir(top)


# ----------------------------------------------------------------------------------------------- redos-bench

def _probes():
    n = 65536
    idt = build_id_table({"zq" + "%07x" % i for i in range(TRAIN_IDS)} | {"zq%030x" % i for i in range(64)})
    hexrun = ("0123456789abcdef" * (n // 16 + 1))[:n]
    zqrun = ("zq0000001" * (n // 9 + 1))[:n]
    return (
        ("at_sign_flood", lambda: at_sign_hits(AT * n)),
        ("at_entity_flood", lambda: at_sign_hits(_j("&#", "64") * (n // 4))),
        ("at_fullwidth_flood", lambda: at_sign_hits("\uff20" * n)),
        ("commercial_near_miss", lambda: commercial_hits("revif "[::-1] * (n // 6))),
        ("commercial_split_punct", lambda: commercial_hits("u-p-w-o-r-" * (n // 10))),
        ("commercial_fullwidth", lambda: commercial_hits("\uff41" * n)),
        ("commercial_cjk", lambda: commercial_hits("\u4e00" * n)),
        ("commercial_combining", lambda: commercial_hits("a\u0301" * (n // 2))),
        ("video_marker_flood", lambda: video_marker_hits("youtu.b" * (n // 7))),
        ("pending_flood", lambda: pending_count("[[PENDING" * (n // 9))),
        ("word_count_1char", lambda: word_count("a " * (n // 2))),
        ("hygiene_long_line", lambda: text_hygiene("a" * n)),
        ("hygiene_many_lines", lambda: text_hygiene("\n" * n)),
        ("id_hits_hex_run", lambda: id_hits(hexrun, idt)),
        ("id_hits_all_hit", lambda: id_hits(zqrun, idt)),
        ("id_hits_short_runs", lambda: id_hits("zq00000 " * (n // 8), idt)),
        ("id_hits_fullwidth", lambda: id_hits("\uff5a\uff51" * (n // 2), idt)),
        ("id_hits_nfkc_ligature_96kib", lambda: id_hits("\ufb01" * (n // 2), idt)),
        ("json_deep_refused", lambda: _case(lambda: load_json_strict(b"[" * n))),
        ("json_string_brackets", lambda: _case(lambda: load_json_strict(b'["' + b"[" * (n - 4) + b'"]'))),
        ("json_escaped_quotes", lambda: _case(lambda: load_json_strict(b'["' + b'\\"' * (n // 2 - 2) + b'"]'))),
        ("media_check_long_scope", lambda: check_media(dict(media_block(), v522_baseline=dict(
            media_block()["v522_baseline"], scope="x" * n)))),
        ("json_empty_strings_64k", lambda: _case(lambda: load_json_strict(b"[" + b'"",' * 21840 + b'""]'))),
        ("json_bigint_64k_refused", lambda: _case(lambda: load_json_strict(b"[" + b"9" * (n - 6) + b"]"))),
        ("id_hits_u3389_65536_chars", lambda: id_hits("\u3389" * n, idt)),
        ("fold_cf_interleaved", lambda: video_marker_hits("y\u200b" * (n // 2))),
        ("at_entity_zero_pad", lambda: at_sign_hits(_j("&#", "000") * (n // 5))),
        ("at_token_spaced", lambda: at_sign_hits(("[ a" + " t ] ") * (n // 8))),
        ("commercial_prefix_flood", lambda: commercial_hits((" " + COMMERCIAL_WORD[1] + "x") * (n // 8))),
        ("commercial_dash_flood", lambda: commercial_hits("-".join(COMMERCIAL_WORD[1]) * (n // 11))),
        ("pending_spaced_flood", lambda: pending_count("[ [ pending_ " * (n // 13))),
        ("placeholders_unclosed", lambda: placeholders(_j("[[PEN", "DING_") * (n // 10))),
        ("media_deep_refused", lambda: _case(lambda: check_media(_nested(n // 64)))),
        ("hygiene_ctrl", lambda: text_hygiene("a\x01" * (n // 2))),
        ("at_token_cf_fullwidth", lambda: at_sign_hits("\uff3b\u200ba\u200bt\uff3d " * (n // 6))),
        ("at_es6_zero_pad", lambda: at_sign_hits(AT_ES6 + "0" * (n - 6) + "40}")),
        ("json_inf_refused", lambda: _case(lambda: load_json_strict(b"[" + b"1e309," * (n // 6 - 1) + b"0]"))),
        # A 120,000-item list (12x the node budget) is built inside the probe and freed after each run; the full
        # 500,000-item case runs in the separate Gate 3 process (it keeps a 4 MiB block resident here).
        ("media_wide_list_refused", lambda: _case(lambda: check_media(_wide(120000)))),
        # These two include building their input (about 1 ms), so nothing large stays alive between probes.
        ("media_9900_strings", lambda: check_media(_extra(["s%04d" % i for i in range(9900)]))),
        ("media_4500_keys", lambda: check_media(_extra({"k%04d" % i: 0 for i in range(4500)}))),
        ("id_hits_ufdfa_18x_cap", lambda: id_hits("\ufdfa" * 29127, idt)),
    )


def _extra(extra):
    mb = media_block()
    mb["v56"] = dict(mb["v56"], extra=extra)
    return mb


def _wide(n):
    return {"v522_baseline": {}, "v56": {"x": [0] * n}}


def _nested(depth):
    obj = "x"
    for _ in range(depth):
        obj = [obj]
    return {"v522_baseline": {}, "v56": {"video_url": obj}}


def _median3(fn):
    ts = []
    for _ in range(3):
        t0 = time.perf_counter()
        fn()
        ts.append((time.perf_counter() - t0) * 1000.0)
    return sorted(ts)[1]


def redos_bench():
    rows = []
    for name, fn in _probes():
        fn()
        was = gc.isenabled()
        try:
            gc.enable()
            on = _median3(fn)
            gc.disable()
            off = _median3(fn)
        finally:
            if was:
                gc.enable()
            else:
                gc.disable()
        worst = max(on, off)
        rows.append({"probe": name, "gc_on_ms": round(on, 3), "gc_off_ms": round(off, 3),
                     "ok": worst <= REDOS_MAX_MS})
    worst = max(max(r["gc_on_ms"], r["gc_off_ms"]) for r in rows)
    ok = all(r["ok"] for r in rows)
    return {"probes": len(rows), "limit_ms": REDOS_MAX_MS, "worst_ms": worst, "rows": rows,
            "status": "REDOS_OK" if ok else "REDOS_FAIL"}


# ----------------------------------------------------------------------------------------------- CLI

def parse_args(argv):
    if type(argv) is not list or not argv or any(type(a) is not str for a in argv):
        raise Refusal("USAGE", "missing command")
    cmd, rest = argv[0], argv[1:]
    allowed = {"verify": ("--train-csv", "--out"), "simulate-matrix": (), "redos-bench": ()}
    if cmd not in allowed:
        raise Refusal("USAGE", "unknown command")
    opts = {}
    i = 0
    while i < len(rest):
        flag = rest[i]
        if flag not in allowed[cmd]:
            raise Refusal("USAGE", "unknown flag")
        if flag in opts:
            raise Refusal("USAGE", "duplicate flag")
        if i + 1 >= len(rest) or rest[i + 1].startswith("--"):
            raise Refusal("USAGE", "flag needs a value")
        opts[flag] = rest[i + 1]
        i += 2
    if cmd == "verify" and "--train-csv" not in opts:
        raise Refusal("USAGE", "verify needs --train-csv")
    return cmd, opts


def _prepare_out(path, root):
    st = check_abs_path(path, "--out")
    if st is not None:
        raise Refusal("BAD_PATH", "--out must not exist")
    p, r = path.casefold(), root.casefold()
    if p == r or p.startswith(r + "/"):
        raise Refusal("BAD_PATH", "--out must be outside the competition dir")
    try:
        rst = os.stat(root)
        cur = os.path.dirname(path)
        while True:
            st = os.lstat(cur)
            if (st.st_dev, st.st_ino) == (rst.st_dev, rst.st_ino):
                raise Refusal("BAD_PATH", "--out must be outside the competition dir")
            if cur == "/":
                break
            cur = os.path.dirname(cur)
    except OSError:
        raise Refusal("BAD_PATH", "--out parent cannot be inspected") from None
    return path


def _write_out(path, data):
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0)
    try:
        fd = os.open(path, flags, 0o644)
    except OSError:
        raise Refusal("BAD_PATH", "--out cannot be created") from None
    try:
        view = memoryview(data)
        while view:
            try:
                n = os.write(fd, view)
            except OSError:
                raise Refusal("BAD_PATH", "--out cannot be written") from None
            if n <= 0:
                raise Refusal("BAD_PATH", "--out write made no progress")
            view = view[n:]
    finally:
        os.close(fd)


def main(argv):
    try:
        cmd, opts = parse_args(argv)
        if cmd == "verify":
            root = competition_root()
            check_abs_path(root, "competition dir")
            out = _prepare_out(opts["--out"], root) if "--out" in opts else None
            st = check_abs_path(opts["--train-csv"], "--train-csv")
            if st is None:
                raise Refusal("BAD_PATH", "--train-csv is missing")
            table = build_id_table(load_train_ids(opts["--train-csv"]))
            report = verify(root, table)
            text = render(report)
            if out is not None:
                _write_out(out, text.encode("ascii"))
            rc = 0 if report["status"] == "RELEASE_RECONCILE_GO" else 1
        elif cmd == "simulate-matrix":
            report = simulate_matrix()
            text = render(report)
            rc = 0 if report["status"] == "MATRIX_GO" else 1
        else:
            report = redos_bench()
            text = render(report)
            rc = 0 if report["status"] == "REDOS_OK" else 1
    except Refusal as e:
        sys.stderr.write("error: %s\n" % e)
        return 2
    sys.stdout.write(text)
    return rc


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
