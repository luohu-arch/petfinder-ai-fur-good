"""v5.6 unified Pages portal pre-publish verifier (Item 768; Python 3.9+, stdlib only).

Offline and read-only: no network, no subprocess, no regular expressions, no dynamic code, nothing written.
Checks, fail-closed, that the four v5.6 static pages are consistent before a GitHub Pages publish:
  web/v56_portal/          index.html, app.css, MANIFEST.json (this item; zero JavaScript)
  web/v56/                 frozen shelter workflow (MANIFEST.json 1dd9ac582f8a, model_v51.js slice bf84f90a4bc8)
  web/v56_share_studio/    frozen share studio (MANIFEST.json b8631d3ac1ef)
  web/v56_photo_enhancer/  frozen zero-upload photo enhancer (MANIFEST.json 825fc1d03652; Item 801)
Item 801 DAG layer 3: pins layer 0 (frozen pages), layer 1 (this portal) and layer 2 (scripts/v56_photo_enhancer.py),
and nothing downstream, so the pin graph stays acyclic.
Gates: frozen pins, manifest bytes and SHA-256 for all four directories, exact directory listings, exact-case
relative links that resolve to listed files, strict CSP / zero JavaScript / zero inline handlers or styles / zero
external URLs or CDNs, ASCII/LF/max_col <= 120, zero e-mail/phone/payment tokens, no commercial identity handle,
honesty labels (MP4_HOLD_PENDING_KOKORO, NEEDS_NATIVE_REVIEW) and a v5.2.2 demo claim backed by the frozen launch
card, and 0 train IDs when --train-csv is given. Paths must be absolute and normalised; symlinks, wrong-case names,
non-regular files and hard links are refused, and every open uses O_NOFOLLOW | O_NONBLOCK (FIFO-safe). A parent
directory that cannot be listed is refused (exact case unprovable). Delta-1 (R0 I-1..I-5, N-1..N-3): balanced tags,
meta whitelist, bound link/a roles, duplicate attributes, CSS whitespace/non-ASCII gates, case-free hex pins,
parenthesised/slash/LF phones, tag-stripped and folded phrase views, capped linear honesty and id_hits, exact-type
public helpers, bare domains, 3-run median bench and a hard train.csv read cap. Delta-2 (D1-I-1..D1-I-3,
D1-N-1..D1-N-2): an unterminated '<' never hides text from the tag-stripped view, honesty also reads the
tag-stripped page and drops a 0x prefix, casefold/lower-case growth is capped, C-level phrase views, head before
body, an exact-int CappedReader cap, parenthesised phones glued to a word, and an exact </code boundary.
Item 801 Delta-1 (R0 I-1, I-2, N-1, N-3): the portal tree id carries each file's on-disk executable bit (100755 vs
100644, as git and the layer-2 verifier do), an extra or unsafe entry in web/v56_portal clears portal_tree, and
portal_tree_id / check_portal_tree check exact argument types (None or Refusal, never a built-in error).
Item 863 (v5.8 re-pin): the portal also links ../v58_shelter_posters/index.html exactly once (existence-only
target), and the layer-1 tree and layer-2 verifier pins follow the Item 860 portal (tree c0ab7dc089f4).
Item 890 (v5.9 promote/re-pin): the portal also links ../v59_mondrian_triage/index.html exactly once (existence-only
target), and the layer-1 tree and layer-2 verifier pins follow the promoted v5.9 portal (tree 536bd9bf5ad8).
Item 989 (PR1 v6.0 portal wire, local unpushed staging): the portal also links the three offline v6.0 routes
(../v60_action_bridge/index.html, ../v60_photo_coach/index.html, ../v60_fundraising_poster/index.html) once each
(existence-only targets), and the layer-1 tree and layer-2 verifier pins follow PR1 (tree 2d8837965257).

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
import operator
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
    # Item 801: layer-0 photo enhancer page (frozen at Item 786 D6 41b9cf79984f) and its layer-2 verifier.
    "web/v56_photo_enhancer/MANIFEST.json": "825fc1d036523c9d0963dd5ec9d62751843a41238687d4515f92ec9973e63bb8",
    "web/v56_photo_enhancer/app.css": "0b730b57d3c4128c31214862ee8c1ae0ac656403489d18692ce81db86b8a1859",
    "web/v56_photo_enhancer/enhancer.js": "491f2a90c87dee271c70c6f9ec9b19df37d3e8632aa0a8233e322270082273f2",
    "web/v56_photo_enhancer/index.html": "3cd6d3935eeb2cd6065294ca498574218cec69648644c5e387e7f8f5210f5d21",
    "scripts/v56_photo_enhancer.py":
        "565023dc66fc64a98fceed62b2d034e51b5b8a2cb8cea00641f9db33fbe65cf8",  # PR1 (Item 989)
}
FROZEN_SIZES = {"web/v56/MANIFEST.json": 823, "web/v56/model_v51.js": 249117,
                "web/v56_share_studio/MANIFEST.json": 558, "web/v56_photo_enhancer/MANIFEST.json": 649}
MODEL_SLICE = (28, 249087, "bf84f90a4bc824d05e155852c7420daefa850ff3cb8451462ad149305fd6a06d")
# Directories published next to the portal: {dir: names the directory must list exactly}.
SITE_DIRS = {
    "web/v56": ("MANIFEST.json", "app.css", "core.js", "extras.js", "index.html", "model_v51.js", "triage.js"),
    "web/v56_share_studio": ("MANIFEST.json", "app.css", "index.html", "share_studio.js"),
    "web/v56_photo_enhancer": ("MANIFEST.json", "app.css", "enhancer.js", "index.html"),
    PORTAL: PORTAL_NAMES,
}
SUB_STATUS = {"web/v56_share_studio": {"video_status": MP4_HOLD, "translation_status": NATIVE_REVIEW},
              "web/v56_photo_enhancer": {"video_status": MP4_HOLD, "translation_status": NATIVE_REVIEW}}
# Manifests of the published sibling directories checked against their bytes (the portal one is checked apart).
SITE_MANIFEST_DIRS = ("web/v56", "web/v56_share_studio", "web/v56_photo_enhancer")
# Layer-1 portal tree as pinned by the layer-2 verifier (git tree object id of web/v56_portal, file modes included);
# verify_tree enforces it on disk and holds with PORTAL_TREE on any drift.
PORTAL_TREE = "2d8837965257aeb2233d900598876a2e9cfa0848"  # PR1 (Item 989, v6.0 portal)
LAUNCH_CARD = "docs/v521_launch_card.md"
DEMO_SHA12 = "8e29b8774057"
DEMO_FACTS = ("v5.2.2", DEMO_SHA12, "172.5 s", "Kokoro-82M", LAUNCH_CARD)
LINKS = ("../v56/index.html", "../v56_share_studio/index.html", "../v56_photo_enhancer/index.html")
# v5.7 C-DEM-4: earlier-version hub links -> the preserved route's index page (existence only).
EARLIER_LINKS = (("../", "web/index.html"), ("../v5/", "web/v5/index.html"),
                 ("../v51/", "web/v51/index.html"), ("../v52/", "web/v52/index.html"))
EARLIER_HREFS = tuple(h for h, _ in EARLIER_LINKS)
# v5.8 (Item 860 portal panel, re-pinned by Item 863): the shelter posters route -> its index page (existence
# only; the route bytes stay locked by tests/test_v58_promote_readiness.py and tests/test_v58_impact_wire.py).
V58_LINKS = (("../v58_shelter_posters/index.html", "web/v58_shelter_posters/index.html"),)
V58_HREFS = tuple(h for h, _ in V58_LINKS)
# v5.9 (Item 890 promote/re-pin): the Mondrian triage route -> its index page (existence only; the route bytes
# stay locked by tests/test_v59_promote_readiness.py and tests/test_v59_mondrian_wire.py).
V59_LINKS = (("../v59_mondrian_triage/index.html", "web/v59_mondrian_triage/index.html"),)
V59_HREFS = tuple(h for h, _ in V59_LINKS)
# v6.0 (Item 989 PR1): the three offline v6.0 routes -> their index pages (existence only; route bytes stay
# locked 40/40 by tests/test_v60_routes_wire.py and tests/test_v60_pr1_portal_wire.py).
V60_LINKS = (
    ("../v60_action_bridge/index.html", "web/v60_action_bridge/index.html"),
    ("../v60_photo_coach/index.html", "web/v60_photo_coach/index.html"),
    ("../v60_fundraising_poster/index.html", "web/v60_fundraising_poster/index.html"),
)
V60_HREFS = tuple(h for h, _ in V60_LINKS)
HREFS = ("app.css",) + LINKS + EARLIER_HREFS + V58_HREFS + V59_HREFS + V60_HREFS  # PR1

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
              "jsdelivr", "cloudflare", ".com", ".net", ".org", ".io/", ".my/", ".me/", "t.me", "wa.me",
              "vimeo", "bit.ly")
# The only <meta> tags the portal may carry (the CSP meta is checked separately against CSP_LINE).
META_ALLOWED = ((("charset", "utf-8"),), (("name", "referrer"), ("content", "no-referrer")),
                (("name", "viewport"), ("content", "width=device-width, initial-scale=1")))
HEAD_ONLY = frozenset(("meta", "link", "title"))
MAX_DEPTH = 32
PAYMENT_TOKENS = ("paypal", "duitnow", "touchngo", "touch 'n go", "grabpay", "venmo", "cashapp", "iban",
                  "bank account", "credit card", "donate now", "pay now")
COMMERCIAL_HANDLES = ("uhoulux"[::-1],)
_COMPACT_DROP = " -._'/,:;+()\n\"`"
HONESTY_TAMPER = ("mp4_ready", "video ready", "video is ready", "now on youtube", "watch the v5.6 video",
                  "narration ready", "native reviewed", "natively reviewed", "review complete",
                  "translation approved", "translations approved", "real donation", "live payment",
                  "verified shelter")
CSS_FORBIDDEN = ("url(", "import", "expression", "behavior", "binding", "javascript", "\\", "font-face", "<", ">",
                 "//", "http", "src", "content", "attr(", "var(", "image-set", "image(", "cross-fade", "element(")
AT_SIGN = chr(0x40)
AT_REFS = ("&" "#64", "&" "#x40", "&" "#0", "&" "#x0", "%" "40", "&" "commat")
HEX_PIN_LEN = 12
MAX_ID_CANDIDATES = 1024       # windows sharing a train-ID prefix before id_hits stops (fail closed)
MAX_ID_LENGTHS = 16
MAX_ID_LEN = 64

_PRINTABLE_LF = bytes(range(32, 127)) + b"\n"
_HEX = frozenset("0123456789abcdef")
_O_RD = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
# Phone scan alphabet: digits -> "0", phone separators -> "s", parentheses -> "p", letters -> "a", everything
# else -> " ". A run of parentheses next to a separator (or alone) folds into ONE separator, so "(555) 123" keeps
# single separators and a digit run in parentheses right after a word is not glued to that word.
_PHONE_MAP = dict((c, "0") for c in range(48, 58))
_PHONE_MAP.update((c, "s") for c in b" -.+/\n")
_PHONE_MAP.update((c, "p") for c in b"()")
_PHONE_MAP.update((c, "a") for c in range(65, 91))
_PHONE_MAP.update((c, "a") for c in range(97, 123))
_PHONE_TABLE = "".join(_PHONE_MAP.get(c, " ") for c in range(128))
PHONE_DIGITS = 9
# Hex token alphabet: hex digits (either case) -> lower-case hex, x/X -> "x" (so a leading 0x prefix can be
# dropped), other letters -> "g", everything else -> " ".
_HEX_MAP = dict((c, chr(c)) for c in b"0123456789abcdef")
_HEX_MAP.update((c, chr(c + 32)) for c in b"ABCDEF")
_HEX_MAP.update((c, "g") for c in b"GHIJKLMNOPQRSTUVWYZghijklmnopqrstuvwyz")
_HEX_MAP.update((c, "x") for c in b"Xx")
_HEX_TABLE = "".join(_HEX_MAP.get(c, " ") for c in range(128))
_HEX_CHARS = "0123456789abcdef"
_THIRD = operator.itemgetter(2)
_NOT_BRACES = bytes(c for c in range(256) if c not in (123, 125))
_NON_ALNUM = bytes(c for c in range(256) if not (48 <= c < 58 or 97 <= c < 123))
# Phrase view (bytes): ASCII letters and digits kept (lower case), every other byte becomes one space.
_WORD_BYTES = bytes(c + 32 if 65 <= c < 91 else c if 48 <= c < 58 or 97 <= c < 123 else 32 for c in range(256))
_COMPACT_BYTES = _COMPACT_DROP.encode("ascii")
_ONE = (1).__add__
_CODE_CLOSE = tuple(">\t\n\f\r ")  # what may follow </code in a closing tag


def _ascii(text):
    """text with every non-ASCII character replaced by '?' (C-level encode; ASCII text is returned as is)."""
    return text if text.isascii() else text.encode("ascii", "replace").decode("ascii")


class Refusal(Exception):
    """Bad input: exit 2, stdout empty."""


def sha256(b):
    return hashlib.sha256(b).hexdigest()


def dumps(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True)


def _f(code, where, detail=""):
    return {"code": code, "file": where, "detail": detail}


# ------------------------------------------------------------------------------------------------ manifests

def _need(value, kind, what):
    """Exact-type guard for the public helpers (subclasses and bool-for-int are refused)."""
    if type(value) is not kind:
        raise Refusal("%s must be %s" % (what, kind.__name__))
    return value


def manifest_obj(files):
    """Expected portal MANIFEST object for a {name: bytes} map holding the two portal assets."""
    if type(files) is not dict or not all(type(files.get(n)) is bytes for n in ASSETS):
        raise Refusal("manifest_obj needs a {name: bytes} map with both portal assets")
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
    """The frozen web/v56, share studio and photo enhancer manifests must describe the published bytes exactly."""
    out = []
    for d in SITE_MANIFEST_DIRS:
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
    _need(name, str, "hygiene name")
    _need(data, bytes, "hygiene data")
    if type(allow_long) is not tuple or not all(type(x) is str for x in allow_long):
        raise Refusal("hygiene allow_long must be a tuple of str")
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
    """low without spaces and the _COMPACT_DROP punctuation (a non-ASCII character reads as '?'). C-level bytes."""
    return low.encode("ascii", "replace").translate(None, _COMPACT_BYTES).decode("ascii")


def phone_like(text):
    """True when a run of >= 9 digits joined only by single phone separators (space - . + / LF; a run of parentheses
    is one separator and merges with a separator next to it) stands free of letters on both sides. Digits glued to
    a letter (hex digests such as 8e29b8774057) never count. Linear (a run of parentheses halves on every pass)."""
    _need(text, str, "phone_like text")
    t = _ascii(text).translate(_PHONE_TABLE)
    if t.count("0") < PHONE_DIGITS:
        return False
    if "p" in t:
        while "pp" in t:
            t = t.replace("pp", "p")
        t = t.replace("sp", "s").replace("ps", "s").replace("p", "s")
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


def strip_tags(text):
    """text with every complete '<...>' span removed (so 'Pay<code>Pal</code>' reads 'PayPal'). A '<' with no '>'
    before the next '<' is dropped but the text after it is kept (Delta-2: an unterminated '<' never hides text
    from this view). C-level map passes only."""
    if "<" not in text or ">" not in text:
        return text
    parts = text.split("<")
    rest = parts[1:]
    starts = map(_ONE, map(str.find, rest, itertools.repeat(">")))
    return parts[0] + "".join(map(str.__getitem__, rest, map(slice, starts, itertools.repeat(None))))


def words(text):
    """Phrase view: ASCII letters/digits lower-cased, every other run (spaces, LF, hyphens, underscores,
    punctuation, non-ASCII characters) folded to one space, wrapped in single spaces. C-level bytes passes; a run
    of spaces halves on every replace pass, so the fold loop runs at most log2(len) passes."""
    b = b" " + text.encode("ascii", "replace").translate(_WORD_BYTES) + b" "
    while b"  " in b:
        b = b.replace(b"  ", b" ")
    return b.decode("ascii")


def alnum(low):
    """Only the ASCII letters and digits of a lower-cased text (C-level)."""
    return low.encode("ascii", "ignore").translate(None, _NON_ALNUM).decode("ascii")


def _needles(tokens):
    """(token, distinct plain needles (raw and word view), letters-and-digits needle or '') per token, built once."""
    out = []
    for t in tokens:
        w = words(t).strip()
        c = alnum(t)
        out.append((t, (t,) if w == t else (t, w), c if len(c) >= 6 else ""))
    return tuple(out)


_PAYMENT_NEEDLES = _needles(PAYMENT_TOKENS)
_TAMPER_NEEDLES = _needles(HONESTY_TAMPER)


def _phrase_hit(needles, views, compact_views):
    for t, plain, c in needles:
        if any(p in v for p in plain for v in views) or (c and any(c in v for v in compact_views)):
            return t
    return None


def scan_common(name, text, web):
    """PII, identity, payment and honesty-tamper gates shared by portal and own files. Phrases are matched on the
    raw text, on a tag-stripped copy, on the collapsed word view of both (LF, hyphens, underscores and double
    spaces fold to one space) and, for phrases of 6+ letters and the identity handle, on the letters-and-digits-only
    view. The tag-stripped views are only scanned when they differ from the raw ones. text (and its lower-cased
    copy) is capped at OWN_CAP characters (Refusal beyond)."""
    _need(name, str, "scan_common name")
    _need(text, str, "scan_common text")
    _need(web, bool, "scan_common web")
    if len(text) > OWN_CAP:
        raise Refusal("scan_common text over the size cap")
    low = text.lower()
    if len(low) > OWN_CAP:
        raise Refusal("scan_common text over the size cap once lower-cased")
    out = []
    bare = strip_tags(low)
    lows = (low, bare) if bare != low else (low,)
    if AT_SIGN in text or any(r in v for r in AT_REFS for v in lows):
        out.append(_f("PII", name, "at sign or encoded at sign"))
    if phone_like(text) or (len(lows) > 1 and phone_like(bare)):
        out.append(_f("PII", name, "phone-like digit run"))
    packed = tuple(map(alnum, lows))
    if any(h in v for h in COMMERCIAL_HANDLES for v in packed + (compact(low),)):
        out.append(_f("IDENTITY_LEAK", name, "commercial identity handle"))
    if web:
        views = lows + tuple(map(words, lows))
        hit = _phrase_hit(_PAYMENT_NEEDLES, views, packed)
        if hit:
            out.append(_f("PAYMENT", name, hit))
        hit = _phrase_hit(_TAMPER_NEEDLES, views, packed)
        if hit:
            out.append(_f("HONESTY", name, "tamper phrase " + hit))
    return out


# ------------------------------------------------------------------------------------------------ HTML

def _parse_attrs(rest, name, out, seen):
    """rest is the tag body after its name: ( ' ' attr '="' value '"' )*; a self-closing '/' is not allowed.
    -> [(attr, value)] or None after recording one HTML_SYNTAX finding. One left-to-right pass: every find() is
    bounded by the next delimiter, so the whole tag body is read O(1) times."""
    attrs = []
    keys = set()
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
        key = rest[i + 1:j].lower()
        if key in keys:
            why = "duplicate attribute"
            break
        keys.add(key)
        attrs.append((key, rest[j + 2:k]))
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
    _need(text, str, "scan_html text")
    return _scan_html(text)[0]


def _scan_html(text):
    """-> (findings, the hrefs of the <a> tags in page order)."""
    if len(text) > CAPS["index.html"]:
        return [_f("FILE_OVERSIZE", "index.html", "scan refused over the size cap")], []
    out = []
    if not text.startswith(DOCTYPE):
        out.append(_f("HTML_SYNTAX", "index.html", "must start with <!DOCTYPE html>"))
        body_from = 0
    else:
        body_from = len(DOCTYPE)
    if text.count("<!") != (1 if body_from else 0):
        out.append(_f("HTML_TAG", "index.html", "comment, CDATA or extra doctype"))
    if text.count(CSP_LINE) != 1 or text.lower().count("content-security-policy") != 1:
        out.append(_f("CSP", "index.html", "exact CSP meta line missing or repeated"))
    amp = text.count("&")
    if amp != sum(text.count(e) for e in ENTITIES):
        out.append(_f("HTML_ENTITY", "index.html", "character reference other than amp/lt/gt/quot"))
    a_hrefs = []
    sheets = 0
    metas = [0] * len(META_ALLOWED)
    tops = {"html": 0, "head": 0, "body": 0}
    stack = []
    broken = False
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
        i = nxt
        if name not in HTML_TAGS:
            add("HTML_TAG", "<%s>" % _safe(name[:24]))
            continue
        if closing:
            if sp >= 0 or name in VOID_TAGS:
                add("HTML_SYNTAX", "</%s> with attributes or void" % name)
            elif not broken:
                if stack and stack[-1] == name:
                    stack.pop()
                else:
                    add("HTML_SYNTAX", "unbalanced tags at </%s>" % name)
                    broken = True
            continue
        parent = stack[-1] if stack else None
        if name in tops:
            if name == "head" and tops["body"]:
                add("HTML_SYNTAX", "<head> after <body>")
            tops[name] += 1
            if not broken and parent != (None if name == "html" else "html"):
                add("HTML_SYNTAX", "<%s> in the wrong place" % name)
        elif not broken and name in HEAD_ONLY and parent != "head" and name != "meta":
            add("HTML_SYNTAX", "<%s> outside <head>" % name)
        elif not broken and name not in HEAD_ONLY and "body" not in stack:
            add("HTML_SYNTAX", "<%s> outside <body>" % name)
        attrs = _parse_attrs(body[len(name):], name, out, seen)
        for attr, val in attrs or ():
            if attr.startswith("on"):
                add("HTML_HANDLER", "<%s %s>" % (name, _safe(attr[:24])))
            elif attr not in HTML_ATTRS:
                add("HTML_ATTR", "<%s %s>" % (name, _safe(attr[:24])))
            elif attr == "href":
                allowed = LINKS + EARLIER_HREFS + V58_HREFS + V59_HREFS + V60_HREFS  # PR1
                if (name, val) != ("link", "app.css") and (name != "a" or val not in allowed):
                    add("HTML_HREF", _safe(val[:60]))
                if name == "a":
                    a_hrefs.append(val)
            if ">" in val or "\\" in val:
                add("HTML_SYNTAX", "markup inside an attribute value")
        if name == "meta" and attrs is not None:
            _check_meta(attrs, parent, metas, add)
        elif name == "link" and attrs is not None:
            if sorted(attrs) == [("href", "app.css"), ("rel", "stylesheet")]:
                sheets += 1
            else:
                add("HTML_LINKS", "<link> must be exactly rel=stylesheet href=app.css")
        if name not in VOID_TAGS and not broken:
            if len(stack) >= MAX_DEPTH:
                add("HTML_SYNTAX", "nesting too deep")
                broken = True
            else:
                stack.append(name)
    if not broken and stack:
        out.append(_f("HTML_SYNTAX", "index.html", "unclosed <%s>" % stack[-1]))
    if any(v != 1 for v in tops.values()):
        out.append(_f("HTML_SYNTAX", "index.html", "html, head and body must each appear exactly once"))
    if any(v != 1 for v in metas):
        out.append(_f("HTML_META", "index.html", "charset, referrer and viewport meta must each appear once"))
    if tags > 2048:
        out.append(_f("HTML_SYNTAX", "index.html", "too many tags"))
    if sheets != 1:
        out.append(_f("HTML_LINKS", "index.html", "stylesheet link must appear exactly once"))
    for ln in LINKS + EARLIER_HREFS + V58_HREFS + V59_HREFS + V60_HREFS:  # PR1
        if a_hrefs.count(ln) != 1:
            out.append(_f("HTML_LINKS", "index.html", "%s must appear exactly once" % ln))
    low = text.replace(CSP_LINE, "", 1).lower()
    hit = [t for t in URL_TOKENS if t in low]
    if hit:
        out.append(_f("URL", "index.html", hit[0]))
    return out, a_hrefs


def _check_meta(attrs, parent, metas, add):
    """A <meta> must sit in <head> and be the CSP meta or one of META_ALLOWED, exactly."""
    keys = [a for a, _ in attrs]
    if "http-equiv" in keys:
        if parent != "head":
            add("CSP", "CSP meta outside <head>")
        if dict(attrs).get("http-equiv") != "Content-Security-Policy" or keys != ["http-equiv", "content"]:
            add("HTML_META", "only the exact CSP http-equiv meta is allowed")
        return
    if parent != "head":
        add("HTML_META", "<meta> outside <head>")
    t = tuple(attrs)
    if t in META_ALLOWED:
        metas[META_ALLOWED.index(t)] += 1
    else:
        add("HTML_META", "<meta> not on the whitelist")


def code_values(text):
    """Stripped contents of every <code ...>...</code> span (tag names in any case, attributes allowed), in
    order. A closing tag is '</code' followed by '>' or ASCII whitespace ('</codec>' does not close a span). One
    pass over a lower-cased copy."""
    _need(text, str, "code_values text")
    low = text.lower()
    vals = []
    i = low.find("<code")
    while i >= 0:
        k = low.find(">", i + 5)
        if k < 0:
            break
        if k == i + 5 or low[i + 5] == " ":
            j = low.find("</code", k + 1)
            while j >= 0 and low[j + 6:j + 7] not in _CODE_CLOSE:
                j = low.find("</code", j + 6)
            if j < 0:
                break
            vals.append(text[k + 1:j].strip())
            i = low.find("<code", j + 6)
        else:
            i = low.find("<code", i + 5)
    return vals


def _hex_norm(v):
    """One leading 0x prefix is dropped; any other x is removed (so 0x0x<hex> still reads as a hex run)."""
    if v[:2] == "0x":
        v = v[2:]
    return v.replace("x", "") if "x" in v else v


def hex_tokens(text):
    """Lower-cased hex runs of 12 or more characters that stand free of other letters and digits, after dropping a
    leading 0x/0X prefix (0x0123456789ab is the run 0123456789ab). Linear: only tokens of 12+ characters (a C-level
    length filter) reach the Python-level normaliser."""
    toks = _ascii(text).translate(_HEX_TABLE).split()
    longs = itertools.compress(toks, map(HEX_PIN_LEN.__le__, map(len, toks)))
    return set(w for w in map(_hex_norm, longs) if len(w) >= HEX_PIN_LEN and not w.strip(_HEX_CHARS))


def honesty(html, card):
    """Labels present, demo facts present and backed by the frozen launch card, and every free-standing hex run of
    12+ characters anywhere on the page (code spans included; any case, padded or not) is a 12-hex pin backed by
    the card or the model slice pin. O(|html| + |card|): both are capped and the card's hex pins are read once."""
    _need(html, str, "honesty html")
    if card is not None:
        _need(card, str, "honesty card")
    if len(html) > CAPS["index.html"]:
        return [_f("FILE_OVERSIZE", "index.html", "honesty refused over the size cap")]
    out = []
    if card is not None and len(card) > FROZEN_CAP:
        out.append(_f("HONESTY", "index.html", "launch card over the size cap"))
        card = None
    for lab in (MP4_HOLD, NATIVE_REVIEW):
        if html.count(lab) < 1:
            out.append(_f("HONESTY", "index.html", "missing " + lab))
    for fact in DEMO_FACTS:
        if fact not in html:
            out.append(_f("HONESTY", "index.html", "missing demo fact " + fact))
        elif card is not None and fact != LAUNCH_CARD and fact not in card:
            out.append(_f("HONESTY", "index.html", "demo fact not in launch card " + fact))
    backed = set(w[:HEX_PIN_LEN] for w in hex_tokens(card)) if card is not None else set()
    backed.add(MODEL_SLICE[2][:HEX_PIN_LEN])
    for v in sorted(hex_tokens(html) | hex_tokens(strip_tags(html))):
        if len(v) != HEX_PIN_LEN or v not in backed:
            out.append(_f("HONESTY", "index.html", "unbacked hash " + _safe(v[:24])))
    return out


# ------------------------------------------------------------------------------------------------ CSS

def scan_css(text):
    """Offline stylesheet gate: ASCII only, no comments, no forbidden token (also checked with all whitespace
    removed, so 'content :' or 'url (' cannot hide), no at-rules, balanced braces at most two deep. Linear."""
    _need(text, str, "scan_css text")
    if len(text) > CAPS["app.css"]:
        return [_f("FILE_OVERSIZE", "app.css", "scan refused over the size cap")]
    out = []
    if not text.isascii():
        out.append(_f("CSS", "app.css", "non-ASCII character"))
    low = text.lower()
    tight = "".join(low.split())
    if "/*" in tight:
        out.append(_f("CSS", "app.css", "comments are not allowed"))
    hit = [t for t in CSS_FORBIDDEN if t in low or t in tight]
    if hit:
        out.append(_f("CSS", "app.css", "forbidden token " + hit[0]))
    if AT_SIGN in low:
        out.append(_f("CSS", "app.css", "at-rule"))
    depth = 0
    bad = False
    for ch in low.encode("ascii", "ignore").translate(None, _NOT_BRACES):
        depth += 1 if ch == 123 else -1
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
    """Casefolded ID table {"by_len": {len: set}, "pf": (m, prefixes), "n": count}. Refusal on bad input
    (non-str members, IDs longer than 64 characters or more than 16 distinct lengths)."""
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
    """True only for a table exactly as build_ids makes it (never raises): exact key set, exact types, non-empty
    sets of casefolded str of their key length, and pf equal to the exact prefix set."""
    try:
        return _ids_ok(ids)
    except Exception:
        return False


def _ids_ok(ids):
    if type(ids) is not dict or len(ids) != 3 or set(ids.keys()) != {"by_len", "n", "pf"}:
        return False
    bl, pf, n = ids["by_len"], ids["pf"], ids["n"]
    if type(n) is not int or type(bl) is not dict or type(pf) is not tuple or len(pf) != 2:
        return False
    m, pre = pf
    if type(m) is not int or type(pre) is not frozenset or len(bl) > MAX_ID_LENGTHS:
        return False
    total = 0
    for k, group in bl.items():
        if type(k) is not int or not 0 < k <= MAX_ID_LEN or type(group) is not set or not group:
            return False
        for s in group:
            if type(s) is not str or len(s) != k or s != s.casefold():
                return False
        total += len(group)
    if m != (min(bl) if bl else 0) or n < total:
        return False
    return pre == frozenset(s[:m] for group in bl.values() for s in group)


def id_hits(text, ids):
    """Casefolded windows of text that are train IDs. text is capped at OWN_CAP. One lazy C-level prefix pass; it
    stops after MAX_ID_CANDIDATES + 1 windows share a train-ID prefix and then returns MAX_ID_CANDIDATES + 1
    (fail closed: a prefix flood is reported as a leak). Each ID length is then one C-level pass over the
    candidate starts."""
    if type(text) is not str or not ids_ok(ids):
        raise Refusal("id_hits needs a str and a table from build_ids")
    return _id_hits(text, ids)


def _id_hits(text, ids):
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


# ------------------------------------------------------------------------------------------------ verify

def _norm_link(href):
    """Resolve a portal-relative link to a competition-relative path (only ../<dir>/<file> is accepted)."""
    parts = href.split("/")
    if len(parts) != 3 or parts[0] != ".." or "" in parts or "." in parts[1:] or ".." in parts[1:]:
        return None
    return "web/" + parts[1] + "/" + parts[2]


def verify_files(files, ids=None):
    """Pure check of a {relpath: bytes} map (portal, the three site directories, frozen and own paths) -> findings.

    It never emits PORTAL_TREE: an in-memory map has no file modes, and the 97 simulate-matrix rows reseal the
    portal on purpose, so their expected codes would all gain PORTAL_TREE. The layer-1 tree pin is enforced on
    disk by verify_tree (check_portal_tree with the real modes); report() on a verify_files result may therefore
    show GO next to portal_tree_matches_layer2_pin false, and only verify_tree output is a publish decision."""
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
        found, a_hrefs = _scan_html(html)
        out.extend(found)
        card = files.get(LAUNCH_CARD)
        out.extend(honesty(html, card.decode("ascii", "replace") if card is not None else None))
        for ln in sorted(set(a_hrefs)):
            target = _norm_link(ln)
            if ln in LINKS and (target is None or target not in files):
                out.append(_f("LINK_TARGET", "index.html", ln))
            if ln in EARLIER_HREFS and dict(EARLIER_LINKS)[ln] not in files:
                out.append(_f("LINK_TARGET", "index.html", ln))
            if ln in V58_HREFS and dict(V58_LINKS)[ln] not in files:
                out.append(_f("LINK_TARGET", "index.html", ln))
            if ln in V59_HREFS and dict(V59_LINKS)[ln] not in files:
                out.append(_f("LINK_TARGET", "index.html", ln))
            if ln in V60_HREFS and dict(V60_LINKS)[ln] not in files:  # PR1
                out.append(_f("LINK_TARGET", "index.html", ln))
    if ids is not None:
        for name, t in sorted(texts.items()):
            h = _id_hits(t, ids)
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


def modes_ok(modes):
    """True for None or an exact {portal name: bool} map (executable bit per portal file; absent names = 100644)."""
    return modes is None or (type(modes) is dict and all(type(k) is str and k in PORTAL_NAMES and type(v) is bool
                                                         for k, v in modes.items()))


def portal_tree_id(portal, modes=None):
    """Git tree object id of the flat portal directory ({name: bytes}; a name marked True in modes is 100755, every
    other one 100644, as git and the layer-2 verifier encode it). Never raises: None when portal is not an exact
    {str: bytes} map of the three portal names or when modes is not None / an exact {portal name: bool} map."""
    if type(portal) is not dict or len(portal) != len(PORTAL_NAMES) or not modes_ok(modes):
        return None
    if not all(type(k) is str and k in PORTAL_NAMES and type(v) is bytes for k, v in portal.items()):
        return None
    raw = b""
    for n in PORTAL_NAMES:
        b = portal[n]
        mode = b"100755 " if modes is not None and modes.get(n) is True else b"100644 "
        raw += mode + n.encode("ascii") + b"\0" + hashlib.sha1(b"blob %d\0" % len(b) + b).digest()
    return hashlib.sha1(b"tree %d\0" % len(raw) + raw).hexdigest()


def _portal_entry_unsafe(findings):
    """True when a SITE_LISTING / FILE_UNSAFE finding targets web/v56_portal itself or anything inside it."""
    return any(f["code"] in ("SITE_LISTING", "FILE_UNSAFE") and (f["file"] == PORTAL or
                                                               f["file"].startswith(PORTAL + "/"))
               for f in findings)


def report(findings, files, ids, portal_modes=None):
    """JSON report. portal_tree uses portal_modes (the on-disk executable bits from verify_tree; None = all
    100644) and is None whenever web/v56_portal has a missing, extra or unsafe entry, so the report never claims a
    layer-2 tree match the disk does not have. PORTAL_TREE itself is only raised by verify_tree (see
    verify_files): a report built from pure verify_files findings can show GO with the match false."""
    portal = dict((n, files[PORTAL + "/" + n]) for n in PORTAL_NAMES if PORTAL + "/" + n in files)
    tree = None if _portal_entry_unsafe(findings) else portal_tree_id(portal, portal_modes)
    rep = {
        "command": "verify", "schema": SCHEMA, "item": ITEM, "identity": IDENTITY,
        "status": "PAGES_PREFLIGHT_GO" if not findings else "PAGES_PREFLIGHT_HOLD",
        "findings": findings, "codes": codes(findings),
        "portal_files": dict((n, {"bytes": len(b), "sha256": sha256(b)}) for n, b in sorted(portal.items())),
        "portal_tree": tree, "portal_tree_matches_layer2_pin": tree == PORTAL_TREE,
        "frozen_pins": len(FROZEN), "model_slice": MODEL_SLICE[2][:12], "links": list(LINKS),
        "earlier_links": list(EARLIER_HREFS), "v58_links": list(V58_HREFS), "v59_links": list(V59_HREFS),
        "v60_links": list(V60_HREFS),  # PR1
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
    """Every component exists, is not a symlink, non-leaves are directories, and each has the exact listed case.
    Fail closed: a parent that cannot be listed (no read permission, or more than MAX_LISTING entries) is refused,
    because the exact case of the component below it cannot be proven."""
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
        if names is None:
            raise OSError("unlistable parent")
        if part not in names:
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


def _read_member(root, rel, cap, out, files, modes=None):
    """Read one member into files[rel]; when modes is a dict, also record its executable bit as modes[rel]."""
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
        executable = bool(st.st_mode & 0o111)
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
    if type(modes) is dict:
        modes[rel] = executable


def read_tree(root, modes=None):
    """-> (fs findings, files). Each published directory must list exactly its expected names (exact case).
    When modes is a dict it receives {portal file name: executable bit} for every portal file read (the return
    value is unchanged)."""
    portal_modes = {}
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
                if d == PORTAL:
                    _read_member(root, d + "/" + n, CAPS[n], out, files, portal_modes)
                else:
                    _read_member(root, d + "/" + n, FROZEN_CAP, out, files)
    for rel in sorted(FROZEN):
        if rel not in files and not any(rel.startswith(d + "/") for d in SITE_DIRS):
            _read_member(root, rel, FROZEN_CAP, out, files)
    for rel in OWN:
        _read_member(root, rel, OWN_CAP, out, files)
    # The 4 EARLIER targets are read with O_NOFOLLOW | O_NONBLOCK as existence-only (regular file, nlink 1);
    # their bytes stay locked by reconcile PRESERVE_ROUTES, so no new content pin is added here. Item 863 / 890 /
    # Item 989 PR1: the v5.8, v5.9 and three v6.0 index pages are read the same way (pinned by their own tests).
    for _, rel in EARLIER_LINKS + V58_LINKS + V59_LINKS + V60_LINKS:
        _read_member(root, rel, FROZEN_CAP, out, files)
    if type(modes) is dict:
        for rel, executable in portal_modes.items():
            modes[rel[len(PORTAL) + 1:]] = executable
    return out, files


def check_portal_tree(files, modes=None):
    """Item 801 layer pin: the on-disk portal (with its executable bits in modes, {portal name: bool}) must hash to
    the git tree id pinned by the layer-2 verifier. Refusal unless files is a dict and modes is None or an exact
    {portal name: bool} map."""
    if type(files) is not dict:
        raise Refusal("check_portal_tree needs a {relpath: bytes} map")
    if not modes_ok(modes):
        raise Refusal("check_portal_tree modes must be None or a {portal name: bool} map")
    portal = dict((n, files[PORTAL + "/" + n]) for n in PORTAL_NAMES if PORTAL + "/" + n in files)
    if len(portal) == len(PORTAL_NAMES) and portal_tree_id(portal, modes) != PORTAL_TREE:
        return [_f("PORTAL_TREE", PORTAL, "git tree id drift from the layer-2 pin")]
    return []


def verify_tree(root, ids=None):
    """verify_files on the disk tree plus the layer-1 portal tree pin with the on-disk executable bits (kept out
    of verify_files so the in-memory simulate-matrix mutations keep their exact expected codes)."""
    modes = {}
    fs, files = read_tree(root, modes)
    findings = _uniq(fs + verify_files(files, ids) + check_portal_tree(files, modes))
    return report(findings, files, ids, modes)


class CappedReader(io.RawIOBase):
    """Raw reader over an open fd that refuses (Refusal) as soon as more than cap bytes have been read, so a file
    that grows after fstat cannot be read past its cap. It never closes the fd."""

    def __init__(self, fd, cap):
        if type(cap) is not int or cap < 0:
            raise Refusal("CappedReader cap must be a non-negative int")
        super().__init__()
        self.fd, self.cap, self.got = fd, cap, 0

    def readable(self):
        return True

    def readinto(self, buf):
        data = os.read(self.fd, min(len(buf), READ_CHUNK, self.cap + 1 - self.got))
        self.got += len(data)
        if self.got > self.cap:
            raise Refusal("--train-csv is over the size cap")
        buf[:len(data)] = data
        return len(data)


def load_train_ids(path, counts=TRAIN_ID_COUNTS):
    """RescuerID + PetID sets from a train.csv (O_NOFOLLOW|O_NONBLOCK regular one-link file, streamed through a
    CappedReader with a hard CSV_CAP byte cap). counts must be a tuple of two exact non-negative int."""
    if type(counts) is not tuple or len(counts) != 2 or not all(type(c) is int and c >= 0 for c in counts):
        raise Refusal("--train-csv: counts must be a tuple of two non-negative int")
    fd = open_regular(path, "--train-csv", CSV_CAP)
    resc, pets = set(), set()
    limit = csv.field_size_limit(1048576)
    try:
        rows = csv.reader(io.TextIOWrapper(io.BufferedReader(CappedReader(fd, CSV_CAP)), encoding="utf-8",
                                           newline=""))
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
    resc.discard("")
    pets.discard("")
    if (len(resc), len(pets)) != counts:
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


def _html_all(old, new):
    """Like _html, but every occurrence is replaced (Item 863: the v5.8 panel repeats the NATIVE_REVIEW label)."""
    def mut(fs):
        out = _edit(fs, PORTAL + "/index.html", old, new)
        while old.encode("ascii") in out[PORTAL + "/index.html"]:
            out = _edit(out, PORTAL + "/index.html", old, new)
        return _reseal(out)
    return mut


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
ANCHOR_V56 = "<a href=\"../v56/index.html\">"
ANCHOR_PE = "<a href=\"../v56_photo_enhancer/index.html\">"
ANCHOR_V52 = "<a href=\"../v52/\">"
ANCHOR_V58 = "<a href=\"../v58_shelter_posters/index.html\">"
ANCHOR_V59 = "<a href=\"../v59_mondrian_triage/index.html\">"
ANCHOR_V60_BRIDGE = "<a href=\"../v60_action_bridge/index.html\">"  # PR1
ANCHOR_V60_COACH = "<a href=\"../v60_photo_coach/index.html\">"  # PR1
ANCHOR_V60_POSTER = "<a href=\"../v60_fundraising_poster/index.html\">"  # PR1
ANCHOR_SHEET = "<link rel=\"stylesheet\" href=\"app.css\">"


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
        ("native_label_removed", _html_all("<code>" + NATIVE_REVIEW + "</code>", "<code>OK</code>"), ["HONESTY"]),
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
        ("link_href_swapped", _html(ANCHOR_SHEET, "<link rel=\"stylesheet\" href=\"../v56/index.html\">"),
         ["HTML_HREF", "HTML_LINKS"]),
        ("a_href_to_css", _html(ANCHOR_V56, "<a href=\"app.css\">"), ["HTML_HREF", "HTML_LINKS"]),
        ("link_without_rel", _html(ANCHOR_SHEET, "<link href=\"app.css\">"), ["HTML_LINKS"]),
        ("duplicate_attr", _html(ANCHOR_V56, "<a href=\"../v56/index.html\" href=\"x\">"),
         ["HTML_LINKS", "HTML_SYNTAX"]),
        ("meta_referrer_unsafe", _html("content=\"no-referrer\"", "content=\"unsafe-url\""), ["HTML_META"]),
        ("meta_http_equiv_extra", _html("<meta charset=\"utf-8\">", "<meta charset=\"utf-8\">\n<meta "
                                        "http-equiv=\"refresh\" content=\"0\">"), ["HTML_META", "URL"]),
        ("csp_moved_to_body", lambda fs: _reseal(_edit(_edit(fs, s + h, CSP_LINE + "\n", ""), s + h, "<body>\n",
                                                       "<body>\n" + CSP_LINE + "\n")), ["CSP"]),
        ("main_unclosed", _html("</main>\n", ""), ["HTML_SYNTAX"]),
        ("css_content_spaced", _css("body { margin: 0; }", "body { margin: 0; content : \"x\"; }"), ["CSS"]),
        ("css_image_set", _css("body { margin: 0; }", "body { margin: 0; background: image-set(\"x.png\" 1x); }"),
         ["CSS"]),
        ("upper_code_hash", _html("<code>bf84f90a4bc8</code>", "<CODE>0123456789AB</CODE>"), ["HONESTY"]),
        ("attr_padded_code_hash", _html("<code>bf84f90a4bc8</code>; nothing was retrained for v5.6.",
                                        "<code class=\"x\"> 0123456789ab </code>."), ["HONESTY"]),
        ("paren_phone", _html("Privacy</h2>", "Privacy +1 (555) 12" "3-4567</h2>"), ["PII"]),
        ("slash_phone", _html("Privacy</h2>", "Privacy 012/34" "5/6789</h2>"), ["PII"]),
        ("tag_split_payment", _html("Privacy</h2>", "Privacy Pay<code>Pal</code></h2>"), ["PAYMENT"]),
        ("wrapped_tamper", _html("there is no narrated", "the video\nis ready, no"), ["HONESTY"]),
        ("star_handle", _html("Privacy</h2>", "Privacy " + COMMERCIAL_HANDLES[0][:2] + "*"
                              + COMMERCIAL_HANDLES[0][2:] + "</h2>"), ["IDENTITY_LEAK"]),
        ("named_at_entity", _html("Privacy</h2>", "Privacy &" "commat;x</h2>"), ["HTML_ENTITY", "PII"]),
        ("bare_domain", _html("Privacy</h2>", "Privacy example.com</h2>"), ["URL"]),
        # Item 801: the photo enhancer is the fourth published directory and the third portal link.
        ("frozen_enhancer_js_edit", _flip("web/v56_photo_enhancer/enhancer.js", 400),
         ["FROZEN_DRIFT", "SITE_MANIFEST"]),
        ("frozen_enhancer_manifest_edit", _flip("web/v56_photo_enhancer/MANIFEST.json", 97),
         ["FROZEN_DRIFT", "SITE_MANIFEST"]),
        ("enhancer_extra_file", _set("web/v56_photo_enhancer/notes.txt", b"x\n"), ["SITE_LISTING"]),
        ("enhancer_target_missing", _drop("web/v56_photo_enhancer/index.html"),
         ["FROZEN_DRIFT", "LINK_TARGET", "SITE_MANIFEST"]),
        ("enhancer_link_wrong_case", _html(ANCHOR_PE, "<a href=\"../v56_photo_enhancer/Index.html\">"),
         ["HTML_HREF", "HTML_LINKS"]),
        ("enhancer_link_dropped", _html(ANCHOR_PE, "<a href=\"../v56/index.html\">"), ["HTML_LINKS"]),
        ("enhancer_verifier_edit", _flip("scripts/v56_photo_enhancer.py", 300), ["FROZEN_DRIFT"]),
        ("earlier_link_dropped", _html(ANCHOR_V52, "<a href=\"../v51/\">"), ["HTML_LINKS"]),
        ("earlier_link_root_absolute", _html(ANCHOR_V52, "<a href=\"/v52/\">"),
         ["HTML_HREF", "HTML_LINKS"]),
        ("earlier_target_missing", _drop("web/v52/index.html"), ["LINK_TARGET"]),
        # Item 863: the v5.8 shelter posters link (Item 860 panel).
        ("v58_link_dropped", _html(ANCHOR_V58, "<a href=\"../v52/\">"), ["HTML_LINKS"]),
        ("v58_link_root_absolute", _html(ANCHOR_V58, "<a href=\"/v58_shelter_posters/index.html\">"),
         ["HTML_HREF", "HTML_LINKS"]),
        ("v58_target_missing", _drop("web/v58_shelter_posters/index.html"), ["LINK_TARGET"]),
        # Item 890: the v5.9 Mondrian triage link (promoted panel).
        ("v59_link_dropped", _html(ANCHOR_V59, "<a href=\"../v52/\">"), ["HTML_LINKS"]),
        ("v59_link_root_absolute", _html(ANCHOR_V59, "<a href=\"/v59_mondrian_triage/index.html\">"),
         ["HTML_HREF", "HTML_LINKS"]),
        ("v59_target_missing", _drop("web/v59_mondrian_triage/index.html"), ["LINK_TARGET"]),
        # Item 989 PR1: the three v6.0 route links (New in v6.0 panel).
        ("v60_bridge_link_dropped", _html(ANCHOR_V60_BRIDGE, "<a href=\"../v52/\">"), ["HTML_LINKS"]),
        ("v60_bridge_link_root_absolute", _html(ANCHOR_V60_BRIDGE, "<a href=\"/v60_action_bridge/index.html\">"),
         ["HTML_HREF", "HTML_LINKS"]),
        ("v60_bridge_target_missing", _drop("web/v60_action_bridge/index.html"), ["LINK_TARGET"]),
        ("v60_coach_link_dropped", _html(ANCHOR_V60_COACH, "<a href=\"../v52/\">"), ["HTML_LINKS"]),
        ("v60_coach_link_root_absolute", _html(ANCHOR_V60_COACH, "<a href=\"/v60_photo_coach/index.html\">"),
         ["HTML_HREF", "HTML_LINKS"]),
        ("v60_coach_target_missing", _drop("web/v60_photo_coach/index.html"), ["LINK_TARGET"]),
        ("v60_poster_link_dropped", _html(ANCHOR_V60_POSTER, "<a href=\"../v52/\">"), ["HTML_LINKS"]),
        ("v60_poster_link_root_absolute",
         _html(ANCHOR_V60_POSTER, "<a href=\"/v60_fundraising_poster/index.html\">"),
         ["HTML_HREF", "HTML_LINKS"]),
        ("v60_poster_target_missing", _drop("web/v60_fundraising_poster/index.html"), ["LINK_TARGET"]),
    ]


def simulate_matrix(root=None):
    """Only None means the default root; any other value must pass check_path (so "" or False is refused)."""
    root = default_root() if root is None else check_path(root, "--root")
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
    f28 = build_ids(["p" * 32], ["p" * 9])
    short = build_ids(["a"], ["ab"])
    nohit = build_ids(["p" * 9 + "q" * 23], ["abcdefghi"])
    # 20,588 synthetic hex IDs with the real lengths (32 and 9); none of them is a real train ID.
    real = build_ids(["%032x" % ((i + 1) * 104729) for i in range(TRAIN_ID_COUNTS[0])],
                     ["%09x" % (i * 40503 + 7) for i in range(TRAIN_ID_COUNTS[1])])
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
        ("id_cap_edge_1024_hits", lambda: (SYN_IDS[0] + " " * (o // 1024 - 9)) * 1024, lambda t: id_hits(t, ids)),
        ("id_20588_hex_text", lambda: "0123456789abcdef" * (o // 16), lambda t: id_hits(t, real)),
        ("id_prefix_flood_no_full_hit", lambda: "p" * o, lambda t: id_hits(t, nohit)),
        ("f07_id_hits_128k_short_m1_all_hit", lambda: "a" * o, lambda t: id_hits(t, short)),
        ("f27_honesty_16k_codes_vs_256k_a_card", lambda: "<code>abcdef012345</code>" * (h // 25),
         lambda t: honesty(t, "a" * K256)),
        ("f28_id_hits_128k_overlap_9char_all_hit", lambda: "p" * o, lambda t: id_hits(t, f28)),
        ("honesty_distinct_codes_vs_hex_card", lambda: "".join("<code>%012x</code>" % (i * 7919) for i in
                                                                range(h // 25)),
         lambda t: honesty(t, "ab" * (K256 // 2))),
        ("honesty_oversize_refused", lambda: "<code>abcdef012345</code>" * (K256 // 25), _honesty_refused),
        ("html_distinct_attr_flood", lambda: "<p" + "".join(" a%d=\"x\"" % i for i in range(h // 10)) + ">",
         scan_html),
        ("html_deep_nesting", lambda: "<html><body>" + "<main>" * (h // 6), scan_html),
        ("html_close_flood", lambda: "</p>" * (h // 4), scan_html),
        ("html_meta_flood", lambda: "<html><head>" + "<meta name=\"x\" content=\"y\">" * (h // 28), scan_html),
        ("css_space_flood", lambda: " " * c, scan_css),
        ("css_non_ascii_brace_flood", lambda: "{\xe9" * (c // 2), scan_css),
        ("common_tag_flood", lambda: "<>" * (o // 2), lambda t: scan_common("index.html", t, True)),
        ("common_open_tag_flood", lambda: "<a" * (o // 2), lambda t: scan_common("index.html", t, True)),
        ("common_phrase_flood", lambda: "pay -\n" * (o // 6), lambda t: scan_common("index.html", t, True)),
        ("phone_paren_flood", lambda: "(1) " * (o // 4), phone_like),
        ("phone_slash_lf_flood", lambda: "12/3\n" * (o // 5), phone_like),
        # Delta-2 (D1-I-1..D1-I-3, D1-N-2) probes.
        ("id_hits_128k_casefold_3x", lambda: "\ufb03" * o, _refused(lambda t: id_hits(t, real))),
        ("id_hits_64k_casefold_2x_at_cap", lambda: "\u00df" * (o // 2), lambda t: id_hits(t, real)),
        ("scan_common_128k_ascii_1char_words", lambda: "a " * (o // 2), lambda t: scan_common("index.html", t, True)),
        ("scan_common_128k_non_ascii", lambda: "\u4e00\u00e9 " * (o // 3),
         lambda t: scan_common("index.html", t, True)),
        ("scan_common_128k_non_ascii_tags", lambda: "\u4e00<b>\u00e9" * (o // 5),
         lambda t: scan_common("index.html", t, True)),
        ("scan_common_128k_unterminated_lt", lambda: "a < b " * (o // 6) + ">",
         lambda t: scan_common("index.html", t, True)),
        ("scan_common_128k_lower_2x_refused", lambda: "\u0130" * o,
         _refused(lambda t: scan_common("index.html", t, True))),
        ("scan_common_64k_lower_2x_at_cap", lambda: "\u0130" * (o // 2), lambda t: scan_common("index.html", t, True)),
        ("scan_common_128k_space_run", lambda: "a" + " " * (o - 2) + "a",
         lambda t: scan_common("index.html", t, True)),
        ("strip_tags_128k_lt_gt_mix", lambda: "<a<b>" * (o // 5), strip_tags),
        ("honesty_0x_code_flood", lambda: "<code>0x0123456789ab</code>" * (h // 27), lambda t: honesty(t, "")),
        ("honesty_0x_run_flood", lambda: "0x" * (h // 2), lambda t: honesty(t, "")),
        ("honesty_split_code_flood", lambda: "<code>012345</code><code>6789ab</code> " * (h // 39),
         lambda t: honesty(t, "")),
        ("phone_paren_run_128k", lambda: "(" * (o - 10) + "01234" "56789", phone_like),
        ("phone_glued_paren_flood", lambda: "a(1)" * (o // 4), phone_like),
        ("code_values_codec_flood", lambda: "<code>x" + "</codec" * (h // 7), code_values),
    ]


def _refused(fn):
    def run(t):
        try:
            fn(t)
        except Refusal:
            return None
        raise AssertionError("oversize input was not refused")
    return run


def _honesty_refused(t):
    if codes(honesty(t, "")) != ["FILE_OVERSIZE"]:
        raise AssertionError("oversize honesty input was not refused")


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


BENCH_RUNS = 3


def _median(fn):
    return sorted(_time(fn) for _ in range(BENCH_RUNS))[BENCH_RUNS // 2]


def redos_bench(limit_ms=25.0):
    """Every probe: median of BENCH_RUNS runs with GC on and median of BENCH_RUNS runs with GC off; the larger of
    the two (each run is the larger of wall and CPU time) must be <= limit_ms."""
    if type(limit_ms) not in (int, float) or not 0 < limit_ms <= 1000:
        raise Refusal("redos_bench limit_ms must be an int or float in (0, 1000]")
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
