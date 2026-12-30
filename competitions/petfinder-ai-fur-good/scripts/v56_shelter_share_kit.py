"""v5.6 trilingual shelter share kit: EN/BM/ZH poster cards as safe SVG (Item 754; Python 3.9+, stdlib only).

Offline and text-only: no network, no subprocess, no ffmpeg, no TTS, no downloads, no regular expressions, no
dynamic code. A synthetic shelter profile (JSON, no personal data) becomes six deterministic SVG poster cards
(1:1 WhatsApp 1080x1080 and 4:5 Instagram 1080x1350 for EN, BM and ZH), a copy deck, a manifest and SHA256SUMS.
Every card carries the client-side triage honesty disclaimer in its language; the demo video stays
MP4_HOLD_PENDING_KOKORO. An independent verifier re-checks a pack fail-closed.

Commands (exit 0 GO, 1 HOLD with a JSON report on stdout, 2 refused: stdout empty, one ASCII error line on stderr):
  render-share-kit       --input <profile json> --out-dir <empty abs dir>
  verify-share-kit       --pack-dir <abs dir> [--train-csv <abs file>]
  simulate-share-matrix  [--fs-dir <empty abs dir>]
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
import unicodedata

SCHEMA = "petfinder-v56-shelter-share-kit/1"
PROFILE_SCHEMA = "petfinder-v56-shelter-profile/1"
ITEM = 754
MP4_HOLD = "MP4_HOLD_PENDING_KOKORO"
NATIVE_REVIEW = "NEEDS_NATIVE_REVIEW"
HONESTY = "CLIENT_SIDE_TRIAGE_DISCLAIMER_EN_BM_ZH"

LANGS = ("en", "bm", "zh")
XML_LANG = {"en": "en", "bm": "ms", "zh": "zh-Hans"}
# Word-wrapped languages are joined back with one space; ZH wraps by character and joins with "".
JOINER = {"en": " ", "bm": " ", "zh": ""}
FORMATS = (("whatsapp_1x1", 1080, 1080), ("instagram_4x5", 1080, 1350))
FORMAT_SIZE = dict((f, (w, h)) for f, w, h in FORMATS)
ROLES = ("shelter", "label", "headline", "pet", "body", "cta", "disclaimer")
# Font size per role and format (all divisible by 4, so a line box is size + size // 4 = size * 5 // 4).
FONT = {
    "whatsapp_1x1": {"shelter": 32, "label": 40, "headline": 64, "pet": 48, "body": 32, "cta": 40, "disclaimer": 24},
    "instagram_4x5": {"shelter": 36, "label": 44, "headline": 76, "pet": 56, "body": 38, "cta": 44,
                      "disclaimer": 26},
}
WEIGHT = {"shelter": "700", "label": "700", "headline": "700", "pet": "700", "body": "400", "cta": "700",
          "disclaimer": "400"}
MAX_LINES = {"shelter": 2, "label": 1, "headline": 3, "pet": 1, "body": 6, "cta": 2, "disclaimer": 5}
MARGIN = 72                      # safe margin on every side
BAR_H = 16                       # decorative accent bar under the top margin
GAP = 16                         # gap between text blocks
CTA_PAD = 20                     # vertical padding inside the CTA band
CTA_INSET = 24                   # horizontal inset of CTA text inside the band
MIN_CONTRAST = 4.5               # WCAG 2.x AA for normal text

LABELS = {
    "adoption": {"en": "ADOPT ME", "bm": "AMBIL SAYA", "zh": "\u9886\u517b\u6211"},
    "fundraising": {"en": "HELP FUND CARE", "bm": "BANTU DANA RAWATAN",
                    "zh": "\u652f\u6301\u533b\u7597\u7b79\u6b3e"},
}
DISCLAIMER = {
    "en": "Client-side triage aid only: estimates run in your browser, are not a vet diagnosis and can be wrong. "
          "Synthetic demo poster.",
    "bm": "Bantuan triaj di peranti sahaja: anggaran dikira dalam pelayar anda, bukan diagnosis doktor haiwan dan "
          "boleh silap. Poster demo sintetik.",
    "zh": "\u4ec5\u4e3a\u6d4f\u89c8\u5668\u7aef\u672c\u5730\u5206\u8bca\u8f85\u52a9\uff1a\u4f30\u7b97\u5728\u60a8"
          "\u7684\u6d4f\u89c8\u5668\u4e2d\u5b8c\u6210\uff0c\u5e76\u975e\u517d\u533b\u8bca\u65ad\uff0c\u53ef\u80fd"
          "\u6709\u8bef\u3002\u5408\u6210\u6f14\u793a\u6d77\u62a5\u3002",
}
DESC = "Synthetic demo poster; video status " + MP4_HOLD

# Profile field caps (characters).
TEXT_CAPS = {"shelter_name": 40, "pet_name": 24, "headline": 60, "body": 200, "cta": 32}
SPECIES = ("cat", "dog")
CAMPAIGNS = ("adoption", "fundraising")
PALETTE_KEYS = ("accent", "background", "foreground")
PROFILE_KEYS = ("campaign", "copy", "palette", "pet_name", "schema", "shelter_name", "species", "synthetic")
COPY_KEYS = ("body", "cta", "headline")

SVG_NAMES = tuple("card_%s_%s.svg" % (lang, f) for lang in LANGS for f, _w, _h in FORMATS)
DECK = "copy_deck.json"
MANIFEST = "MANIFEST.json"
SUMS = "SHA256SUMS"
PACK_NAMES = tuple(sorted(SVG_NAMES + (DECK, MANIFEST, SUMS)))

# Limits.
MAX_DEPTH = 64
MAX_NODES = 16384
MAX_INT_DIGITS = 64
MAX_INT_ABS = 10 ** MAX_INT_DIGITS - 1
MAX_NUM_CHARS = 400
MAX_STR_CHARS = 65536
MAX_TOTAL_STR_CHARS = 262144     # cumulative expanded string characters (keys + values) per tree
PROFILE_CAP = 65536
FILE_CAP = 65536                 # every pack file
SVG_MAX_LINES = 160
MAX_PATH = 1024
READ_CHUNK = 1048576
CSV_CAP = 8388608                # train.csv is 6,690,166 B
TRAIN_ID_COUNTS = (5595, 14993)  # RescuerID, PetID: 20,588 IDs

_HEX = frozenset("0123456789abcdef")
_DIGITS = frozenset("0123456789")
_NAME_CH = frozenset("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ-:")
_O_RD = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
_O_WR = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0)
XMLNS = 'xmlns="http://www.w3.org/2000/svg"'
XML_HEADER = '<?xml version="1.0" encoding="UTF-8"?>'


class Refusal(Exception):
    """Bad input: exit 2, stdout empty."""


class Malformed(Exception):
    """Content that fails strict JSON/type hygiene (becomes a HOLD finding)."""


# ------------------------------------------------------------------------------------------------ JSON hygiene

def _str_ok(x):
    if len(x) > MAX_STR_CHARS:
        raise Malformed("string too long")
    if not x.isascii():
        try:
            x.encode("utf-8")
        except UnicodeEncodeError:
            raise Malformed("lone surrogate") from None


def _leaf_ok(x):
    t = type(x)
    if t is str:
        _str_ok(x)
    elif t is int:
        bl = x.bit_length()
        if bl > 213 or (bl == 213 and abs(x) > MAX_INT_ABS):
            raise Malformed("integer too long")
    elif t is float:
        if x != x or x in (float("inf"), float("-inf")):
            raise Malformed("non-finite float")
    elif t is bool or x is None:
        pass
    else:
        raise Malformed("not a JSON type")


def check_tree(root):
    """Iterative post-order validator: exact JSON types, string keys, no lone surrogates, ints <= 64 digits, finite
    floats, depth <= 64, no cycles, < 16,384 edges (width guard before any child is visited), < 16,384 expanded
    nodes and at most 262,144 expanded string characters (memoised per container, so a shared DAG is charged as its
    expansion). Returns the expanded node count."""
    if type(root) not in (dict, list):
        if type(root) is str and len(root) > MAX_TOTAL_STR_CHARS:
            raise Malformed("too many string characters")
        _leaf_ok(root)
        return 1
    memo = {}
    onpath = set()
    alive = []
    edges = 0
    chars = 0
    stack = []

    def charge(n):
        nonlocal chars
        chars += n
        if chars > MAX_TOTAL_STR_CHARS:
            raise Malformed("too many string characters")

    def enter(node):
        nonlocal edges
        n = len(node)
        if n >= MAX_NODES:
            raise Malformed("container too wide")
        edges += n
        if edges >= MAX_NODES:
            raise Malformed("too many nodes")
        if len(stack) >= MAX_DEPTH:
            raise Malformed("too deep")
        kc = 0
        if type(node) is dict:
            for k in node:
                if type(k) is not str:
                    raise Malformed("non-string key")
                charge(len(k))
                kc += len(k)
                _str_ok(k)
            kids = list(node.values())
        else:
            kids = node
        onpath.add(id(node))
        alive.append(node)
        stack.append([node, kids, 0, 1, kc])

    enter(root)
    while stack:
        fr = stack[-1]
        kids = fr[1]
        if fr[2] < len(kids):
            c = kids[fr[2]]
            fr[2] += 1
            tc = type(c)
            if tc is dict or tc is list:
                cid = id(c)
                if cid in onpath:
                    raise Malformed("cycle")
                if cid in memo:
                    mn, mc = memo[cid]
                    fr[3] += mn
                    fr[4] += mc
                    charge(mc)
                else:
                    enter(c)
            elif tc is str:
                charge(len(c))
                fr[4] += len(c)
                _str_ok(c)
                fr[3] += 1
            else:
                _leaf_ok(c)
                fr[3] += 1
            if fr[3] >= MAX_NODES:
                raise Malformed("too many nodes")
            continue
        stack.pop()
        node = fr[0]
        onpath.discard(id(node))
        memo[id(node)] = (fr[3], fr[4])
        if stack:
            stack[-1][3] += fr[3]
            stack[-1][4] += fr[4]
            if stack[-1][3] >= MAX_NODES:
                raise Malformed("too many nodes")
    return memo[id(root)][0]


def _pairs(pairs):
    d = {}
    for k, v in pairs:
        if k in d:
            raise Malformed("duplicate key")
        d[k] = v
    return d


def _pint(s):
    if len(s) > MAX_INT_DIGITS + 1:
        raise Malformed("integer too long")
    return int(s)


def _pfloat(s):
    if len(s) > MAX_NUM_CHARS:
        raise Malformed("number too long")
    v = float(s)
    if v != v or v in (float("inf"), float("-inf")):
        raise Malformed("non-finite float")
    return v


def _pconst(s):
    raise Malformed("non-finite constant")


def strict_json(data, cap):
    """bytes -> validated JSON value (Malformed on any hygiene failure)."""
    if type(data) is not bytes:
        raise Malformed("not bytes")
    if len(data) > cap:
        raise Malformed("over size cap")
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        raise Malformed("not UTF-8") from None
    try:
        v = json.loads(text, object_pairs_hook=_pairs, parse_int=_pint, parse_float=_pfloat,
                       parse_constant=_pconst)
    except Malformed:
        raise
    except RecursionError:
        raise Malformed("too deep") from None
    except (ValueError, TypeError, ArithmeticError):
        raise Malformed("not strict JSON") from None
    check_tree(v)
    return v


def dumps(obj):
    check_tree(obj)
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False)


def sha256(b):
    return hashlib.sha256(b).hexdigest()


# ------------------------------------------------------------------------------------------- text policy

_URL_TOKENS = ("://", "www.", "http", "javascript:", "vbscript:", "data:", "mailto:", "file:", "ftp:", "tel:",
               "sms:", "whatsapp:")
_AT = ("@", "\uff20", "\ufe6b")
_NUM_SEP = frozenset(" -+()./_,:;\u2010\u2011\u2012\u2013\u2014\u2015\u2212\u3001\uff0d")
_ASCII_ALPHA = frozenset("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ")
_ASCII_ALNUM = _ASCII_ALPHA | _DIGITS
_OK_CATS = frozenset("LMNPS")
_NO_LINE_START = frozenset("\u3002\uff0c\u3001\uff1a\uff1b\uff01\uff1f\uff09\u300d\u300f\u3011\u300b,.:;!?)]")
# Invisible letters, marks and symbols (joiners, variation selectors, fillers, blank braille, the null notehead
# U+1D159); every C* and Z* character except the ASCII space is refused as well.
_INVISIBLE = frozenset("\u034f\u115f\u1160\u17b4\u17b5\u180b\u180c\u180d\u180e\u180f\u2800\u3164\uffa0"
                       + "\U0001d159"
                       + "".join(map(chr, range(0xFE00, 0xFE10))) + "".join(map(chr, range(0xE0100, 0xE01F0))))


def _hidden(c):
    """True for a character that may render as nothing (or as an unexpected control): C*, Z* other than the ASCII
    space, and the invisible joiners/selectors/fillers above."""
    return c != " " and (c in _INVISIBLE or unicodedata.category(c)[0] in "CZ")


def _need_str(s, what):
    if type(s) is not str:
        raise Refusal(what + " must be a str")


class _CharMap(dict):
    """Per-character translate table with a cache: maps each character once, so a long input costs one dict lookup
    per character and an NFKC expansion bomb (U+FDFA is 18 characters) is never expanded."""

    def __init__(self, fn):
        dict.__init__(self)
        self.fn = fn

    def __missing__(self, o):
        v = self[o] = self.fn(chr(o))
        return v


_SCAN_DROP_CATS = ("Mn", "Me")   # combining marks: kept in user text, dropped from the PII and train-ID views


def _pii_char(c):
    if c.isascii():
        return c.lower()
    if unicodedata.category(c) in _SCAN_DROP_CATS:
        return ""
    n = unicodedata.normalize("NFKC", c).casefold()
    if n == "\u3002":
        return "."
    if n.isascii() and len(n) <= 8:
        return n
    return "" if _hidden(c) else c


def _id_char(c):
    if c.isascii():
        return "" if c != "\n" and not c.isprintable() else c.lower()
    if unicodedata.category(c) in _SCAN_DROP_CATS:
        return ""
    n = unicodedata.normalize("NFKC", c).casefold()
    if n and n.isascii() and n.isalnum():
        return n
    return "" if _hidden(c) else c.casefold()


_PII_MAP = _CharMap(_pii_char)
_ID_MAP = _CharMap(_id_char)


def pii_view(s):
    """Lowercase view of s where every character whose NFKC form is ASCII (at most 8 characters) is replaced by it,
    the ideographic full stop becomes '.', and hidden characters and combining marks (Mn/Me) are dropped. At most
    8 characters per input character; other characters stay as they are. Refusal for a non-str."""
    _need_str(s, "pii_view text")
    return s.translate(_PII_MAP)


def pii_codes(s):
    """Personal-data / link codes found in s (checked on pii_view(s)): PII_EMAIL (any at sign), PII_URL (scheme,
    www, tel: or sms: token, or a dot between an ASCII letter or digit and an ASCII letter such as name.com or
    pet99.com), PII_NUMBER (7+ digits in a run that spaces, dashes, plus signs, brackets, dots, slashes,
    underscores, commas, colons and semicolons do not break: phones, IC numbers, bank accounts). Linear."""
    _need_str(s, "pii_codes text")
    out = set()
    v = pii_view(s)
    if "@" in v or any(a in s for a in _AT):
        out.add("PII_EMAIL")
    if any(t in v for t in _URL_TOKENS):
        out.add("PII_URL")
    else:
        i = v.find(".")
        n = len(v)
        while 0 <= i:
            if 0 < i < n - 1 and v[i - 1] in _ASCII_ALNUM and v[i + 1] in _ASCII_ALPHA:
                out.add("PII_URL")
                break
            i = v.find(".", i + 1)
    if any(map(str.isdigit, v)):
        run = 0
        for c in v:
            if c.isdigit():
                run += 1
                if run >= 7:
                    out.add("PII_NUMBER")
                    break
            elif c not in _NUM_SEP:
                run = 0
    return out


def chars_spacing_codes(s):
    """TEXT_CHARS (a character outside letters/marks/numbers/punctuation/symbols, or an invisible one) and
    TEXT_SPACING (leading, trailing or double ASCII space) for a non-empty str. Refusal for a non-str."""
    _need_str(s, "chars_spacing_codes text")
    out = set()
    if not s.isascii() or not s.isprintable():
        for c in s:
            if c != " " and (unicodedata.category(c)[0] not in _OK_CATS or c in _INVISIBLE):
                out.add("TEXT_CHARS")
                break
    if s[:1] == " " or s[-1:] == " " or "  " in s:
        out.add("TEXT_SPACING")
    return out


def text_codes(s, cap):
    """Codes for one text field: TEXT_LENGTH, TEXT_CHARS, TEXT_SPACING and the PII codes."""
    _need_str(s, "text_codes text")
    if type(cap) is not int or cap < 0:
        raise Refusal("text_codes cap must be an int >= 0")
    if not s or len(s) > cap:
        return {"TEXT_LENGTH"}
    return chars_spacing_codes(s) | pii_codes(s)


# ---------------------------------------------------------------------------------------------- colours

def color_ok(c):
    return type(c) is str and len(c) == 7 and c[0] == "#" and all(ch in _HEX for ch in c[1:])


def _lin(v):
    c = v / 255.0
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def luminance(c):
    """WCAG 2.x relative luminance of a #rrggbb colour (Refusal for anything else)."""
    if not color_ok(c):
        raise Refusal("colour must be lowercase #rrggbb")
    r, g, b = int(c[1:3], 16), int(c[3:5], 16), int(c[5:7], 16)
    return 0.2126 * _lin(r) + 0.7152 * _lin(g) + 0.0722 * _lin(b)


def contrast(a, b):
    la, lb = luminance(a), luminance(b)
    hi, lo = (la, lb) if la >= lb else (lb, la)
    return (hi + 0.05) / (lo + 0.05)


# ------------------------------------------------------------------------------------------------ profile

def _f(code, field, detail=""):
    return {"code": code, "field": field, "detail": detail}


def validate_profile(data):
    """bytes -> (findings, profile or None). Every content problem is a finding (HOLD); nothing is written."""
    try:
        p = strict_json(data, PROFILE_CAP)
    except Malformed as e:
        return [_f("PROFILE_MALFORMED", "$", str(e))], None
    if type(p) is not dict:
        return [_f("SCHEMA_TYPE", "$", "profile must be an object")], None
    out = []
    keys = sorted(p)
    if keys != list(PROFILE_KEYS):
        out.append(_f("SCHEMA_KEYS", "$", "keys must be exactly " + ",".join(PROFILE_KEYS)))
    if "schema" in p and (type(p["schema"]) is not str or p["schema"] != PROFILE_SCHEMA):
        out.append(_f("SCHEMA_VALUE", "schema", "must be " + PROFILE_SCHEMA))
    if "synthetic" in p and p["synthetic"] is not True:
        out.append(_f("SYNTHETIC_FLAG", "synthetic", "must be true"))
    for k, allowed in (("species", SPECIES), ("campaign", CAMPAIGNS)):
        if k in p and (type(p[k]) is not str or p[k] not in allowed):
            out.append(_f("SCHEMA_VALUE", k, "must be one of " + ",".join(allowed)))
    for k in ("shelter_name", "pet_name"):
        if k in p:
            if type(p[k]) is not str:
                out.append(_f("SCHEMA_TYPE", k, "must be a string"))
            else:
                out.extend(_f(c, k) for c in sorted(text_codes(p[k], TEXT_CAPS[k])))
    pal = p.get("palette")
    if "palette" in p:
        if type(pal) is not dict:
            out.append(_f("SCHEMA_TYPE", "palette", "must be an object"))
            pal = None
        elif sorted(pal) != list(PALETTE_KEYS):
            out.append(_f("SCHEMA_KEYS", "palette", "keys must be exactly " + ",".join(PALETTE_KEYS)))
            pal = None
        else:
            bad = [k for k in PALETTE_KEYS if not color_ok(pal[k])]
            for k in bad:
                out.append(_f("COLOR_FORMAT", "palette." + k, "must be lowercase #rrggbb"))
            if bad:
                pal = None
    if pal is not None:
        r1 = contrast(pal["foreground"], pal["background"])
        r2 = contrast(pal["background"], pal["accent"])
        if r1 < MIN_CONTRAST:
            out.append(_f("CONTRAST_TEXT", "palette", "foreground/background %.3f < 4.5" % r1))
        if r2 < MIN_CONTRAST:
            out.append(_f("CONTRAST_CTA", "palette", "background/accent %.3f < 4.5" % r2))
    if "copy" in p:
        cp = p["copy"]
        if type(cp) is not dict:
            out.append(_f("SCHEMA_TYPE", "copy", "must be an object"))
        else:
            for lang in LANGS:
                if lang not in cp:
                    out.append(_f("LANG_MISSING", "copy." + lang))
            for lang in sorted(cp):
                if lang not in LANGS:
                    out.append(_f("LANG_EXTRA", "copy." + lang[:16]))
            for lang in LANGS:
                d = cp.get(lang)
                if lang not in cp:
                    continue
                if type(d) is not dict:
                    out.append(_f("SCHEMA_TYPE", "copy." + lang, "must be an object"))
                    continue
                if sorted(d) != list(COPY_KEYS):
                    out.append(_f("SCHEMA_KEYS", "copy." + lang, "keys must be exactly " + ",".join(COPY_KEYS)))
                for k in COPY_KEYS:
                    if k not in d:
                        continue
                    fld = "copy.%s.%s" % (lang, k)
                    if type(d[k]) is not str:
                        out.append(_f("SCHEMA_TYPE", fld, "must be a string"))
                    else:
                        out.extend(_f(c, fld) for c in sorted(text_codes(d[k], TEXT_CAPS[k])))
    out.sort(key=lambda x: (x["code"], x["field"]))
    return out, (p if not out else None)


# ------------------------------------------------------------------------------------------------- layout

def char_units(c):
    """Conservative advance width in hundredths of an em: wide/fullwidth/ambiguous 100, combining 0, others 72."""
    if c.isascii():
        return 72
    if unicodedata.category(c) in ("Mn", "Me"):
        return 0
    return 100 if unicodedata.east_asian_width(c) in ("W", "F", "A") else 72


def text_width(s, size):
    """Estimated rendered width in px (rounded up). Refusal unless s is a str and size an int >= 0."""
    _need_str(s, "text_width text")
    if type(size) is not int or size < 0:
        raise Refusal("text_width size must be an int >= 0")
    u = sum(map(char_units, s))
    return -((-u * size) // 100)


_CARRY_MAX = 8                   # closing marks carried down with the character before them


def _pos_int(v):
    return type(v) is int and 0 < v <= 10 ** 9


def wrap(text, size, max_w, lang, max_lines):
    """Greedy wrap; None if it needs more than max_lines lines or a word wider than max_w. EN/BM break at single
    spaces only (lines re-join with one space; the line width is kept as a running sum, so the cost is linear);
    ZH breaks between any two characters (lines re-join with ""), except that a closing punctuation mark never starts
    a line: the run of closing marks at the end of the line (at most 8) moves down together with the character before
    it, and None is returned when that is impossible. Refusal on bad arguments."""
    _need_str(text, "wrap text")
    if not (_pos_int(size) and _pos_int(max_w) and _pos_int(max_lines)) or type(lang) is not str or \
            lang not in LANGS:
        raise Refusal("wrap needs positive int size/max_w/max_lines and lang en, bm or zh")
    lines = []
    lim = max_w * 100
    if lang == "zh":
        cur, cw = [], 0
        for c in text:
            u = char_units(c) * size
            if u > lim:
                return None
            if cw + u > lim and cur:
                carry = []
                if c in _NO_LINE_START:
                    k = len(cur) - 1
                    while k > 0 and cur[k] in _NO_LINE_START and len(cur) - k <= _CARRY_MAX:
                        k -= 1
                    if k == 0 or cur[k] in _NO_LINE_START:
                        return None
                    carry = cur[k:]
                    del cur[k:]
                lines.append("".join(cur))
                if len(lines) >= max_lines:
                    return None
                cur, cw = carry, sum(char_units(x) * size for x in carry)
                if cw + u > lim:
                    return None
            cur.append(c)
            cw += u
        if cur:
            lines.append("".join(cur))
        return lines if len(lines) <= max_lines else None
    space = char_units(" ")
    cur, cu, cl = [], 0, 0           # words of the line, width units, joined length in characters
    for w in text.split(" "):
        wu = sum(map(char_units, w))
        if -((-wu * size) // 100) > max_w:
            return None
        if cl:
            nu, nl = cu + space + wu, cl + 1 + len(w)
            if -((-nu * size) // 100) <= max_w:
                cur.append(w)
                cu, cl = nu, nl
                continue
            lines.append(" ".join(cur))
            if len(lines) >= max_lines:
                return None
        cur, cu, cl = [w], wu, len(w)
    if cl:
        lines.append(" ".join(cur))
    return lines if len(lines) <= max_lines else None


def esc(s):
    """Full XML entity escaping for text content and attribute values."""
    _need_str(s, "esc text")
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;") \
        .replace("'", "&apos;")


def unesc(s):
    """Inverse of esc. Refusal for a non-str."""
    _need_str(s, "unesc text")
    return s.replace("&lt;", "<").replace("&gt;", ">").replace("&quot;", '"').replace("&apos;", "'") \
        .replace("&amp;", "&")


def root_line(fmt, lang):
    w, h = FORMAT_SIZE[fmt]
    return ('<svg %s width="%d" height="%d" viewBox="0 0 %d %d" role="img" aria-labelledby="t d" xml:lang="%s">'
            % (XMLNS, w, h, w, h, XML_LANG[lang]))


def _rect(x, y, w, h, fill):
    return '<rect x="%d" y="%d" width="%d" height="%d" fill="%s"/>' % (x, y, w, h, fill)


def _text(x, y, role, size, fill, s):
    return ('<text x="%d" y="%d" font-family="sans-serif" font-size="%d" font-weight="%s" fill="%s" class="%s">%s'
            '</text>' % (x, y, size, WEIGHT[role], fill, role, esc(s)))


def card_texts(p, lang):
    c = p["copy"][lang]
    return {"shelter": p["shelter_name"], "label": LABELS[p["campaign"]][lang], "headline": c["headline"],
            "pet": p["pet_name"], "body": c["body"], "cta": c["cta"], "disclaimer": DISCLAIMER[lang]}


def render_card(p, lang, fmt):
    """-> (svg bytes, None) or (None, overflow role)."""
    w, h = FORMAT_SIZE[fmt]
    pal = p["palette"]
    bg, fg, ac = pal["background"], pal["foreground"], pal["accent"]
    sz = FONT[fmt]
    t = card_texts(p, lang)
    inner = w - 2 * MARGIN
    wrapped = {}
    for role in ROLES:
        mw = inner - 2 * CTA_INSET if role == "cta" else inner
        ls = wrap(t[role], sz[role], mw, lang, MAX_LINES[role])
        if ls is None:
            return None, role
        wrapped[role] = ls
    out = [XML_HEADER, root_line(fmt, lang), '<title id="t">%s</title>' % esc(t["headline"]),
           '<desc id="d">%s</desc>' % esc(DESC), _rect(0, 0, w, h, bg), _rect(MARGIN, MARGIN, inner, BAR_H, ac)]
    top = MARGIN + BAR_H + 24
    for role in ("shelter", "label", "headline", "pet", "body"):
        s = sz[role]
        for ln in wrapped[role]:
            out.append(_text(MARGIN, top + s, role, s, fg, ln))
            top += s * 5 // 4
        top += GAP
    top -= GAP
    ds = sz["disclaimer"]
    dtop = h - MARGIN - len(wrapped["disclaimer"]) * (ds * 5 // 4)
    cs = sz["cta"]
    band_h = len(wrapped["cta"]) * (cs * 5 // 4) + 2 * CTA_PAD
    band_y = dtop - 24 - band_h
    if top > band_y - GAP:
        return None, "body"
    out.append(_rect(MARGIN, band_y, inner, band_h, ac))
    y = band_y + CTA_PAD
    for ln in wrapped["cta"]:
        out.append(_text(MARGIN + CTA_INSET, y + cs, "cta", cs, bg, ln))
        y += cs * 5 // 4
    for ln in wrapped["disclaimer"]:
        out.append(_text(MARGIN, dtop + ds, "disclaimer", ds, fg, ln))
        dtop += ds * 5 // 4
    out.append("</svg>")
    return ("\n".join(out) + "\n").encode("utf-8"), None


def _contrast_summary(pal):
    return {"text_on_background": round(contrast(pal["foreground"], pal["background"]), 3),
            "cta_on_accent": round(contrast(pal["background"], pal["accent"]), 3)}


def sums_bytes(files):
    names = sorted(n for n in files if n != SUMS)
    return "".join("%s  %s\n" % (sha256(files[n]), n) for n in names).encode("ascii")


def manifest_obj(p, files):
    cards = [{"file": "card_%s_%s.svg" % (lang, f), "lang": lang, "format": f, "width": w, "height": hh}
             for lang in LANGS for f, w, hh in FORMATS]
    return {"schema": SCHEMA, "item": ITEM, "kind": "shelter-share-kit", "synthetic": True,
            "files": dict((n, {"bytes": len(files[n]), "sha256": sha256(files[n])}) for n in SVG_NAMES + (DECK,)),
            "cards": cards, "palette": dict(p["palette"]), "contrast": _contrast_summary(p["palette"]),
            "min_contrast": MIN_CONTRAST, "margin_px": MARGIN, "video_status": MP4_HOLD, "honesty": HONESTY,
            "native_review": {"bm": NATIVE_REVIEW, "zh": NATIVE_REVIEW}, "network": 0, "pii": 0}


def deck_obj(p):
    langs = {}
    for lang in LANGS:
        t = card_texts(p, lang)
        langs[lang] = {"label": t["label"], "headline": t["headline"], "body": t["body"], "cta": t["cta"],
                       "disclaimer": t["disclaimer"], "xml_lang": XML_LANG[lang]}
    return {"schema": SCHEMA, "item": ITEM, "kind": "copy-deck", "synthetic": True,
            "shelter_name": p["shelter_name"], "pet_name": p["pet_name"], "species": p["species"],
            "campaign": p["campaign"], "langs": langs, "video_status": MP4_HOLD}


def render_pack(data):
    """profile bytes -> (findings, files {name: bytes} or None). Pure: nothing touches the file system."""
    findings, p = validate_profile(data)
    if p is None:
        return findings, None
    files = {}
    for lang in LANGS:
        for f, _w, _h in FORMATS:
            svg, role = render_card(p, lang, f)
            if svg is None:
                findings.append(_f("TEXT_OVERFLOW", "%s.%s.%s" % (lang, f, role), "does not fit the safe area"))
            else:
                files["card_%s_%s.svg" % (lang, f)] = svg
    if findings:
        return findings, None
    files[DECK] = (dumps(deck_obj(p)) + "\n").encode("ascii")
    files[MANIFEST] = (dumps(manifest_obj(p, files)) + "\n").encode("ascii")
    files[SUMS] = sums_bytes(files)
    return [], files


# ---------------------------------------------------------------------------------------------- SVG check

_SVG_ATTRS = {
    "title": ("id",), "desc": ("id",),
    "rect": ("fill", "height", "width", "x", "y"),
    "text": ("class", "fill", "font-family", "font-size", "font-weight", "x", "y"),
}
_FORBIDDEN = ("<script", "javascript:", "vbscript:", "<foreignobject", "<iframe", "<image", "<embed", "<object",
              "<use", "<style", "<a ", "http://", "https://", "data:", "<!doctype", "<!entity", "<![cdata[",
              "xlink:", "href", "url(", "@import")
_ENTS = ("&amp;", "&lt;", "&gt;", "&quot;", "&apos;")


def _num(v):
    if not v or len(v) > 6 or any(c not in _DIGITS for c in v) or (v[0] == "0" and len(v) > 1):
        return None
    return int(v)


def parse_element(line):
    """One element per line -> (tag, attrs, content or None). Malformed on anything outside the grammar."""
    if not line.startswith("<") or len(line) < 3:
        raise Malformed("not an element")
    i = 1
    n = len(line)
    while i < n and line[i] not in " />":
        i += 1
    tag = line[1:i]
    if tag not in _SVG_ATTRS:
        raise Malformed("element not allowed: " + "".join(c for c in tag[:16] if c in _NAME_CH))
    attrs = {}
    while i < n and line[i] == " ":
        j = line.find("=", i + 1)
        if j < 0 or len(attrs) >= 8:
            raise Malformed("bad attribute")
        name = line[i + 1:j]
        if not name or any(c not in _NAME_CH for c in name):
            raise Malformed("bad attribute name")
        if name not in _SVG_ATTRS[tag]:
            raise Malformed("attribute not allowed: " + name[:24])
        if name in attrs:
            raise Malformed("duplicate attribute")
        if j + 1 >= n or line[j + 1] != '"':
            raise Malformed("unquoted attribute")
        k = line.find('"', j + 2)
        if k < 0:
            raise Malformed("unterminated attribute")
        v = line[j + 2:k]
        if "<" in v or ">" in v or "&" in v:
            raise Malformed("unsafe attribute value")
        attrs[name] = v
        i = k + 1
    if sorted(attrs) != list(_SVG_ATTRS[tag]):
        raise Malformed("attribute set mismatch")
    if tag == "rect":
        if line[i:] != "/>":
            raise Malformed("rect must self-close")
        return tag, attrs, None
    if i >= n or line[i] != ">":
        raise Malformed("bad tag end")
    close = "</%s>" % tag
    if not line.endswith(close) or n - len(close) < i + 1:
        raise Malformed("bad close tag")
    content = line[i + 1:n - len(close)]
    if "<" in content:
        raise Malformed("raw < in text")
    return tag, attrs, content


def escape_ok(content):
    """Fully escaped text content: no raw > " ' and every & starts one of the 5 XML entities."""
    _need_str(content, "escape_ok content")
    if ">" in content or '"' in content or "'" in content:
        return False
    i = content.find("&")
    while i >= 0:
        if not content.startswith(_ENTS, i):
            return False
        i = content.find("&", i + 1)
    return True


def _overlap(r, b):
    return r[0] < b[2] and b[0] < r[2] and r[1] < b[3] and b[1] < r[3]


def _markup_view(text):
    """text with the (escaped) content of every well-formed title/desc/text line removed."""
    out = []
    for line in text.split("\n"):
        try:
            tag, _a, content = parse_element(line)
        except Malformed:
            out.append(line)
            continue
        out.append(line if content is None else line[:len(line) - len(content) - len(tag) - 3] + "</%s>" % tag)
    return "\n".join(out)


def check_svg(name, data, palette=None):
    """Independent SVG check -> (findings, {role: [lines]}, title, desc). Findings use codes SVG_*."""
    out = []
    roles = {}
    meta = {}

    def bad(code, detail):
        out.append({"code": code, "file": name, "detail": detail})

    _need_str(name, "check_svg name")
    if palette is not None and not (_exact(palette, PALETTE_KEYS) and all(map(color_ok, palette.values()))):
        raise Refusal("check_svg palette must be None or a background/foreground/accent #rrggbb dict")
    if type(data) is not bytes or len(data) > FILE_CAP:
        bad("FILE_OVERSIZE", "over 65,536 B")
        return out, roles, meta
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        bad("SVG_SYNTAX", "not UTF-8")
        return out, roles, meta
    low = text.lower()
    k = low.find(XMLNS)
    scan = low[:k] + low[k + len(XMLNS):] if k >= 0 else low
    hits = [t for t in _FORBIDDEN if t in scan]
    if hits and text.count("\n") <= SVG_MAX_LINES:
        # Escaped text content is not markup: scan again without the content of well-formed text/title/desc lines.
        # Over the line cap the file is refused below anyway, so the raw hits stand (no per-line parse).
        scan = _markup_view(text).lower().replace(XMLNS, "", 1)
        hits = [t for t in _FORBIDDEN if t in scan]
    if hits:
        bad("SVG_FORBIDDEN", ",".join(hits))
    if "\r" in text or "\t" in text or not text.endswith("\n") or "\x00" in text:
        bad("SVG_SYNTAX", "LF-only text without CR, tab or NUL required")
        return out, roles, meta
    lines = text[:-1].split("\n")
    if len(lines) > SVG_MAX_LINES or len(lines) < 6:
        bad("SVG_SYNTAX", "line count")
        return out, roles, meta
    stem = name[:-4].split("_", 2) if name.endswith(".svg") else []
    if len(stem) != 3 or stem[0] != "card" or stem[1] not in LANGS:
        bad("SVG_SYNTAX", "unexpected file name")
        return out, roles, meta
    lang = stem[1]
    fmt = stem[2]
    if fmt not in FORMAT_SIZE:
        bad("SVG_SYNTAX", "unexpected format")
        return out, roles, meta
    w, h = FORMAT_SIZE[fmt]
    if lines[0] != XML_HEADER:
        bad("SVG_HEADER", "XML declaration")
    if lines[1] != root_line(fmt, lang):
        bad("SVG_DIMENSIONS", "root element must be exactly %dx%d xml:lang %s" % (w, h, XML_LANG[lang]))
    if lines[-1] != "</svg>":
        bad("SVG_SYNTAX", "last line must close svg")
    rects = []
    tboxes = []
    bg = None
    fills = set()
    seen_title = seen_desc = 0
    for no, line in enumerate(lines[2:-1], 3):
        try:
            tag, a, content = parse_element(line)
        except Malformed as e:
            code = "SVG_ELEMENT" if str(e).startswith("element") else (
                "SVG_ATTR" if "attribute" in str(e) else "SVG_SYNTAX")
            bad(code, "line %d: %s" % (no, e))
            continue
        if content is not None and not escape_ok(content):
            bad("SVG_ESCAPE", "line %d" % no)
            continue
        if tag in ("title", "desc"):
            want = "t" if tag == "title" else "d"
            if a["id"] != want:
                bad("SVG_ATTR", "line %d: id" % no)
            meta[tag] = unesc(content)
            for c in sorted(chars_spacing_codes(meta[tag])):
                bad(c, "line %d: %s" % (no, tag))
            if tag == "title":
                seen_title += 1
            else:
                seen_desc += 1
            continue
        nums = dict((key, _num(a[key])) for key in ("x", "y", "width", "height", "font-size") if key in a)
        if any(v is None for v in nums.values()) or not color_ok(a["fill"]):
            bad("SVG_ATTR", "line %d: number or colour" % no)
            continue
        fills.add(a["fill"])
        if tag == "rect":
            x, y, rw, rh = nums["x"], nums["y"], nums["width"], nums["height"]
            if bg is None:
                if (x, y, rw, rh) != (0, 0, w, h):
                    bad("SVG_MARGIN", "line %d: first rect must be the full-canvas background" % no)
                bg = a["fill"]
                continue
            if x < MARGIN or y < MARGIN or x + rw > w - MARGIN or y + rh > h - MARGIN or rw < 1 or rh < 1:
                bad("SVG_MARGIN", "line %d: rect outside the safe area" % no)
            r = (x, y, x + rw, y + rh, a["fill"])
            if any(_overlap(r, b) for b in tboxes):
                bad("SVG_CONTRAST", "line %d: rect drawn over text" % no)
            rects.append(r)
            continue
        if bg is None:
            bad("SVG_SYNTAX", "line %d: text before the background rect" % no)
            continue
        if a["font-family"] != "sans-serif" or a["font-weight"] not in ("400", "700") or a["class"] not in ROLES:
            bad("SVG_ATTR", "line %d: font or class" % no)
            continue
        s = nums["font-size"]
        x, y = nums["x"], nums["y"]
        body = unesc(content)
        box = (x, y - s, x + text_width(body, s), y + s // 4)
        if box[0] < MARGIN or box[1] < MARGIN or box[2] > w - MARGIN or box[3] > h - MARGIN or s < 12:
            bad("SVG_MARGIN", "line %d: text outside the safe area" % no)
        tboxes.append(box)
        # Every earlier rect under any part of the box is a background; the canvas counts too unless one of them
        # covers the whole box.
        under = [r for r in rects if _overlap(r, box)]
        hosts = set(r[4] for r in under)
        if not any(r[0] <= box[0] and r[1] <= box[1] and box[2] <= r[2] and box[3] <= r[3] for r in under):
            hosts.add(bg)
        worst = min(contrast(a["fill"], hc) for hc in hosts)
        if worst < MIN_CONTRAST:
            bad("SVG_CONTRAST", "line %d: %.3f < 4.5" % (no, worst))
        for c in sorted(chars_spacing_codes(body)):
            bad(c, "line %d" % no)
        # Any later line of a role continues that role's text, whatever elements come between the lines.
        if lang == "zh" and a["class"] in roles and body[:1] in _NO_LINE_START:
            bad("SVG_LINE_BREAK", "line %d: closing punctuation starts a line" % no)
        roles.setdefault(a["class"], []).append(body)
    if seen_title != 1 or seen_desc != 1:
        bad("SVG_SYNTAX", "exactly one title and one desc required")
    if palette is not None and (bg != palette["background"] or not fills <= set(palette.values())):
        bad("SVG_CONTRAST", "fills differ from the manifest palette")
    return out, roles, meta


# ------------------------------------------------------------------------------------------------ train IDs

def _slices(text, ln):
    return map(text.__getitem__, map(slice, range(len(text) - ln + 1), range(ln, len(text) + 1)))


def _count(text, by_len, pf):
    """Windows of text that are IDs. One C-level pass over the m-character windows (m = shortest ID length) keeps
    only positions where some ID starts; every ID length is then checked at those positions alone."""
    m, prefixes = pf
    if not prefixes or len(text) < m:
        return 0
    starts = itertools.compress(range(len(text) - m + 1), map(prefixes.__contains__, _slices(text, m)))
    n = 0
    for i in starts:
        for ln, group in by_len.items():
            if text[i:i + ln] in group:
                n += 1
    return n


_IDS_KEYS = ("ci", "ci_pf", "cs", "cs_pf", "n")


def ids_ok(ids):
    """True for a table made by build_ids (exact types; n >= 0; every length key an int > 0; each prefix filter
    is (shortest length, prefixes) with prefixes empty exactly when the table is). O(1) per length key."""
    if not _exact(ids, _IDS_KEYS) or type(ids["n"]) is not int or ids["n"] < 0:
        return False
    for k in ("cs", "ci"):
        t, pf = ids[k], ids[k + "_pf"]
        if type(t) is not dict or type(pf) is not tuple or len(pf) != 2 or type(pf[0]) is not int or \
                type(pf[1]) is not frozenset:
            return False
        if not all(type(ln) is int and ln > 0 and type(g) is set for ln, g in t.items()):
            return False
        if pf[0] != (min(t) if t else 0) or bool(pf[1]) != bool(t):
            return False
    return True


def id_hits(text, ids):
    """(cs, ci, nf): case-sensitive windows, casefolded windows, and the extra windows that are train IDs only in
    the per-character view (each character whose NFKC + casefold form is ASCII letters/digits replaced by it, hidden
    characters such as ZWSP, U+034F, variation selectors and Hangul fillers dropped, so neither a fullwidth look-alike
    nor an invisible character can hide an ID; no character expands by more than its own NFKC letters/digits, so an
    NFKC bomb such as U+FDFA stays one character). Every case-sensitive ID casefolds to a listed casefolded ID, so cs
    is only counted when ci is not 0. Refusal for a non-str text or a table not made by build_ids."""
    _need_str(text, "id_hits text")
    if not ids_ok(ids):
        raise Refusal("id_hits needs an ID table from build_ids")
    cf = text.casefold()
    ci = _count(cf, ids["ci"], ids["ci_pf"])
    cs = _count(text, ids["cs"], ids["cs_pf"]) if ci else 0
    nf = 0
    nv = text.translate(_ID_MAP)
    if nv != cf:
        nf = max(0, _count(nv, ids["ci"], ids["ci_pf"]) - ci)
    return cs, ci, nf


def _prefix_filter(by_len):
    if not by_len:
        return 0, frozenset()
    m = min(by_len)
    return m, frozenset(i[:m] for group in by_len.values() for i in group)


def build_ids(resc, pets):
    """ID table; when every ID is already casefolded (the real hex IDs are) the casefolded table is the same
    objects as the case-sensitive one, which halves its memory. Refusal unless resc and pets are lists, tuples,
    sets or frozensets of non-empty str."""
    for what, seq in (("resc", resc), ("pets", pets)):
        if type(seq) not in (list, tuple, set, frozenset) or not all(type(i) is str and i for i in seq):
            raise Refusal("build_ids " + what + " must be a list/tuple/set of non-empty str")
    cs, ci = {}, {}
    allids = set(resc)
    allids.update(pets)
    for i in allids:
        f = i.casefold()
        cs.setdefault(len(i), set()).add(i)
        ci.setdefault(len(f), set()).add(i if f == i else f)
    cs_pf = _prefix_filter(cs)
    if ci == cs:
        ci, ci_pf = cs, cs_pf
    else:
        ci_pf = _prefix_filter(ci)
    return {"cs": cs, "ci": ci, "n": len(allids), "cs_pf": cs_pf, "ci_pf": ci_pf}


def load_train_ids(path, counts=TRAIN_ID_COUNTS):
    """RescuerID + PetID sets from a train.csv, streamed from an O_NOFOLLOW|O_NONBLOCK regular one-link file."""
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


# ---------------------------------------------------------------------------------------------- pack verify

def _sums_parse(data):
    """SHA256SUMS bytes -> {name: hex} or None (ASCII, LF, sorted names, '<64 hex>  <name>' lines)."""
    if type(data) is not bytes or len(data) > FILE_CAP or not data.isascii():
        return None
    text = data.decode("ascii")
    if not text.endswith("\n") or "\r" in text:
        return None
    out = {}
    prev = ""
    for line in text[:-1].split("\n"):
        if len(line) < 67 or line[64:66] != "  " or any(c not in _HEX for c in line[:64]):
            return None
        n = line[66:]
        if n <= prev or n in out:
            return None
        prev = n
        out[n] = line[:64]
    return out


def _exact(d, keys):
    return type(d) is dict and sorted(d) == sorted(keys)


def _typed_eq(a, b):
    """Equality that also requires identical types all the way down (1, 1.0 and True all differ)."""
    if type(a) is not type(b):
        return False
    if type(a) is dict:
        return sorted(a) == sorted(b) and all(_typed_eq(a[k], b[k]) for k in a)
    if type(a) is list:
        return len(a) == len(b) and all(map(_typed_eq, a, b))
    return a == b


def verify_files(files, ids=None):
    """Independent fail-closed check of an in-memory pack {name: bytes} -> report dict (findings, status)."""
    out = []

    def bad(code, f, detail=""):
        out.append({"code": code, "file": f, "detail": detail})

    if type(files) is not dict or len(files) > 64 or any(type(n) is not str for n in files):
        raise Refusal("verify_files needs a dict of at most 64 str names")
    if ids is not None and not ids_ok(ids):
        raise Refusal("verify_files ids must be None or a table from build_ids")
    names = sorted(files)
    if names != list(PACK_NAMES):
        miss = [n for n in PACK_NAMES if n not in files]
        extra = len([n for n in names if n not in PACK_NAMES])
        bad("PACK_LISTING", "$", "missing %s; %d unexpected" % (",".join(miss) or "none", extra))
    for n in names:
        if type(files[n]) is not bytes or len(files[n]) > FILE_CAP:
            bad("FILE_OVERSIZE", n if n in PACK_NAMES else "$", "over 65,536 B")
    ok = dict((n, files[n]) for n in PACK_NAMES if n in files and type(files[n]) is bytes
              and len(files[n]) <= FILE_CAP)
    sums = _sums_parse(ok.get(SUMS)) if SUMS in ok else None
    if SUMS in ok and sums is None:
        bad("SUMS_FORMAT", SUMS, "ASCII LF sorted '<sha256>  <name>' lines required")
    if sums is not None:
        if sorted(sums) != [n for n in PACK_NAMES if n != SUMS]:
            bad("SUMS_FORMAT", SUMS, "must list every pack file except itself")
        for n, hx in sorted(sums.items()):
            if n in ok and sha256(ok[n]) != hx:
                bad("SUMS_MISMATCH", n)
    man = deck = None
    for n, kind in ((MANIFEST, "MANIFEST_MALFORMED"), (DECK, "DECK_MALFORMED")):
        if n in ok:
            try:
                v = strict_json(ok[n], FILE_CAP)
                if not ok[n].isascii() or ok[n] != (dumps(v) + "\n").encode("ascii"):
                    raise Malformed("not canonical sorted-key JSON")
            except Malformed as e:
                bad(kind, n, str(e))
                continue
            if n == MANIFEST:
                man = v
            else:
                deck = v
    pal = None
    if man is not None:
        mkeys = ("schema", "item", "kind", "synthetic", "files", "cards", "palette", "contrast", "min_contrast",
                 "margin_px", "video_status", "honesty", "native_review", "network", "pii")
        if not _exact(man, mkeys):
            bad("MANIFEST_MALFORMED", MANIFEST, "keys")
        else:
            if man["video_status"] != MP4_HOLD:
                bad("VIDEO_STATUS", MANIFEST, "must stay " + MP4_HOLD)
            fixed = {"schema": SCHEMA, "item": ITEM, "kind": "shelter-share-kit", "synthetic": True,
                     "min_contrast": MIN_CONTRAST, "margin_px": MARGIN, "honesty": HONESTY,
                     "native_review": {"bm": NATIVE_REVIEW, "zh": NATIVE_REVIEW}, "network": 0, "pii": 0,
                     "cards": [{"file": "card_%s_%s.svg" % (lang, f), "lang": lang, "format": f, "width": w,
                                "height": hh} for lang in LANGS for f, w, hh in FORMATS]}
            for key, want in sorted(fixed.items()):
                if not _typed_eq(man[key], want):
                    bad("MANIFEST_MISMATCH", MANIFEST, key)
            p = man["palette"]
            if _exact(p, PALETTE_KEYS) and all(color_ok(p[k]) for k in PALETTE_KEYS):
                pal = p
                if not _typed_eq(man["contrast"], _contrast_summary(p)):
                    bad("MANIFEST_MISMATCH", MANIFEST, "contrast")
                if contrast(p["foreground"], p["background"]) < MIN_CONTRAST or \
                        contrast(p["background"], p["accent"]) < MIN_CONTRAST:
                    bad("SVG_CONTRAST", MANIFEST, "palette below 4.5:1")
            else:
                bad("MANIFEST_MALFORMED", MANIFEST, "palette")
            fl = man["files"]
            if not _exact(fl, SVG_NAMES + (DECK,)):
                bad("MANIFEST_MISMATCH", MANIFEST, "files")
            else:
                for n in sorted(fl):
                    e = fl[n]
                    if not _exact(e, ("bytes", "sha256")) or type(e["bytes"]) is not int or \
                            type(e["sha256"]) is not str or (n in ok and (
                                e["bytes"] != len(ok[n]) or e["sha256"] != sha256(ok[n]))):
                        bad("MANIFEST_MISMATCH", n)
    texts = []
    if deck is not None:
        dkeys = ("schema", "item", "kind", "synthetic", "shelter_name", "pet_name", "species", "campaign", "langs",
                 "video_status")
        if not _exact(deck, dkeys) or not _exact(deck.get("langs"), LANGS) or not all(
                _exact(deck["langs"][lang], ("label", "headline", "body", "cta", "disclaimer", "xml_lang"))
                and all(type(v) is str for v in deck["langs"][lang].values()) for lang in LANGS) or \
                type(deck.get("shelter_name")) is not str or type(deck.get("pet_name")) is not str:
            bad("LANG_PARITY", DECK, "EN/BM/ZH decks must share one exact key set")
            deck = None
        else:
            if deck["video_status"] != MP4_HOLD:
                bad("VIDEO_STATUS", DECK, "must stay " + MP4_HOLD)
            if not _typed_eq([deck["schema"], deck["item"], deck["kind"], deck["synthetic"]],
                             [SCHEMA, ITEM, "copy-deck", True]) or type(deck["campaign"]) is not str or \
                    deck["campaign"] not in CAMPAIGNS or type(deck["species"]) is not str or \
                    deck["species"] not in SPECIES:
                bad("DECK_MALFORMED", DECK, "fixed fields")
                deck = None
    if deck is not None:
        for lang in LANGS:
            d = deck["langs"][lang]
            if d["disclaimer"] != DISCLAIMER[lang]:
                bad("DISCLAIMER_MISSING", DECK, lang)
            if d["xml_lang"] != XML_LANG[lang] or d["label"] != LABELS[deck["campaign"]][lang]:
                bad("LANG_PARITY", DECK, lang + " label or xml_lang")
            for k in ("headline", "body", "cta"):
                texts.append(("%s.%s" % (lang, k), d[k], TEXT_CAPS[k]))
        texts += [(k, deck[k], TEXT_CAPS[k]) for k in ("shelter_name", "pet_name")]
    for fld, s, cap in texts:
        for c in sorted(text_codes(s, cap)):
            bad(c, DECK, fld)
    for n in SVG_NAMES:
        if n not in ok:
            continue
        f, roles, meta = check_svg(n, ok[n], pal)
        out.extend(f)
        lang = n.split("_")[1]
        got = dict((r, JOINER[lang].join(v)) for r, v in roles.items())
        if got.get("disclaimer") != DISCLAIMER[lang]:
            bad("DISCLAIMER_MISSING", n, lang)
        for s in list(got.values()) + list(meta.values()):
            for c in sorted(pii_codes(s)):
                bad(c, n, "text")
        if deck is not None:
            d = deck["langs"][lang]
            want = {"shelter": deck["shelter_name"], "label": d["label"], "headline": d["headline"],
                    "pet": deck["pet_name"], "body": d["body"], "cta": d["cta"], "disclaimer": d["disclaimer"]}
            for r in ROLES:
                if r != "disclaimer" and got.get(r) != want[r]:
                    bad("SVG_TEXT_PARITY", n, r)
            if sorted(got) != sorted(ROLES):
                bad("SVG_TEXT_PARITY", n, "roles")
            if meta.get("title") != d["headline"] or meta.get("desc") != DESC:
                bad("SVG_TEXT_PARITY", n, "title/desc")
    tid = None
    if ids is not None:
        cs = ci = nf = 0
        for n in sorted(ok):
            try:
                t = ok[n].decode("utf-8")
            except UnicodeDecodeError:
                t = ok[n].decode("latin-1")
            if n in (DECK, MANIFEST):
                # Scan JSON string values as text too, so a \\uXXXX-escaped ID cannot hide from the windows.
                try:
                    t = json.dumps(strict_json(ok[n], FILE_CAP), ensure_ascii=False, sort_keys=True)
                except Malformed:
                    pass
            a, b, c = id_hits(t, ids)
            cs, ci, nf = cs + a, ci + b, nf + c
        tid = {"checked": ids["n"], "cs": cs, "ci": ci, "nf": nf}
        if cs or ci or nf:
            bad("TRAIN_ID_LEAK", "$", "cs/ci/nf = %d/%d/%d" % (cs, ci, nf))
    seen = set()
    uniq = []
    for x in sorted(out, key=lambda x: (x["code"], x["file"], x["detail"])):
        key = (x["code"], x["file"], x["detail"])
        if key not in seen:
            seen.add(key)
            uniq.append(x)
    rep = {"command": "verify-share-kit", "schema": SCHEMA, "item": ITEM,
           "status": "SHARE_KIT_GO" if not uniq else "SHARE_KIT_HOLD", "findings": uniq[:200],
           "finding_count": len(uniq), "files": len(files), "video_status": MP4_HOLD,
           "train_ids": tid}
    if SUMS in ok:
        rep["sums_sha256"] = sha256(ok[SUMS])
    return rep


def codes(rep_or_findings):
    f = rep_or_findings["findings"] if type(rep_or_findings) is dict else rep_or_findings
    return sorted(set(x["code"] for x in f))


# ---------------------------------------------------------------------------------------------------- paths/IO

def check_path(p, flag):
    """Lexical rules: exact str, absolute, printable ASCII, normalised (no '', '.', '..' components, no '//', no
    trailing '/'), at most 1,024 characters."""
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
    """Every component exists, is not a symlink, every non-leaf is a directory and every component has the exact
    case of its parent's listing (a case-insensitive APFS match of a wrong-case name is refused)."""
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
    """fd of an existing regular one-link file (no symlink component, exact case, O_NOFOLLOW|O_NONBLOCK, so a FIFO
    never blocks). Refusal otherwise."""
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


def read_input(p, flag, cap):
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


def empty_dir_ok(p, flag):
    check_path(p, flag)
    try:
        real_components_ok(p)
        st = os.lstat(p)
        if not stat.S_ISDIR(st.st_mode) or os.listdir(p):
            raise OSError("not empty")
    except OSError:
        raise Refusal("%s must be an existing empty real directory" % flag) from None
    return p


def read_pack(pack_dir):
    """-> (findings, files). File-system checks only: the pack directory, its exact listing, and each file as a
    regular one-link non-symlink file opened O_NOFOLLOW|O_NONBLOCK."""
    check_path(pack_dir, "--pack-dir")
    out = []
    try:
        real_components_ok(pack_dir)
        st = os.lstat(pack_dir)
        if not stat.S_ISDIR(st.st_mode):
            raise OSError("not a directory")
        listing = sorted(os.listdir(pack_dir))
    except OSError:
        return [{"code": "PACK_DIR_UNSAFE", "file": "$", "detail": "missing, symlinked or not a directory"}], None
    if len(listing) > 64:
        return [{"code": "PACK_LISTING", "file": "$", "detail": "too many entries"}], None
    files = {}
    for n in listing:
        if n not in PACK_NAMES:
            files[n] = b""
            continue
        p = pack_dir + "/" + n
        try:
            lst = os.lstat(p)
            if stat.S_ISLNK(lst.st_mode):
                raise OSError("symlink")
            fd = os.open(p, _O_RD)
        except OSError:
            out.append({"code": "FILE_UNSAFE", "file": n, "detail": "symlink or unreadable"})
            continue
        try:
            st = os.fstat(fd)
            if not stat.S_ISREG(st.st_mode) or st.st_nlink != 1:
                out.append({"code": "FILE_UNSAFE", "file": n, "detail": "not a regular one-link file"})
                continue
            if st.st_size > FILE_CAP:
                out.append({"code": "FILE_OVERSIZE", "file": n, "detail": "over 65,536 B"})
                continue
            files[n] = _read_capped(fd, FILE_CAP)
        except OSError:
            out.append({"code": "FILE_UNSAFE", "file": n, "detail": "unreadable"})
        finally:
            os.close(fd)
    return out, files


def verify_pack(pack_dir, ids=None):
    if ids is not None and not ids_ok(ids):
        raise Refusal("verify_pack ids must be None or a table from build_ids")
    fs, files = read_pack(pack_dir)
    if files is None:
        return {"command": "verify-share-kit", "schema": SCHEMA, "item": ITEM, "status": "SHARE_KIT_HOLD",
                "findings": fs, "finding_count": len(fs), "files": 0, "video_status": MP4_HOLD,
                "train_ids": None}
    unsafe = set(x["file"] for x in fs)
    rep = verify_files(files, ids)
    # The listing is the read files plus the unsafe ones; PACK_LISTING is redundant only when that is exact.
    exact = (set(files) | unsafe) == set(PACK_NAMES)
    f = fs + [x for x in rep["findings"] if not (x["code"] == "PACK_LISTING" and exact)]
    f.sort(key=lambda x: (x["code"], x["file"], x["detail"]))
    rep["findings"] = f[:200]
    rep["finding_count"] = len(f)
    rep["status"] = "SHARE_KIT_GO" if not f else "SHARE_KIT_HOLD"
    return rep


def write_pack(out_dir, files):
    """Write files into an empty real directory with O_CREAT|O_EXCL|O_NOFOLLOW; on any error remove what was written
    and refuse."""
    empty_dir_ok(out_dir, "--out-dir")
    done = []
    try:
        for n in sorted(files, key=lambda x: (x == SUMS, x)):
            p = out_dir + "/" + n
            fd = os.open(p, _O_WR, 0o644)
            done.append(p)
            try:
                view = memoryview(files[n])
                while view:
                    k = os.write(fd, view)
                    view = view[k:]
            finally:
                os.close(fd)
    except OSError:
        for p in done:
            try:
                os.unlink(p)
            except OSError:
                pass
        raise Refusal("--out-dir could not be written") from None


def render(profile_bytes, out_dir=None):
    findings, files = render_pack(profile_bytes)
    rep = {"command": "render-share-kit", "schema": SCHEMA, "item": ITEM, "video_status": MP4_HOLD,
           "findings": findings, "written": 0}
    if files is None:
        rep["status"] = "SHARE_KIT_HOLD"
        return rep, 1
    if out_dir is not None:
        write_pack(out_dir, files)
        rep["written"] = len(files)
    man = json.loads(files[MANIFEST].decode("ascii"))
    rep.update({"status": "SHARE_KIT_RENDERED", "files": dict((n, sha256(files[n])[:12]) for n in sorted(files)),
                "contrast": man["contrast"], "sums_sha256": sha256(files[SUMS]), "cards": len(SVG_NAMES)})
    return rep, 0


# --------------------------------------------------------------------------------------------------------- CLI

COMMANDS = {
    "render-share-kit": (("--input", "--out-dir"), ()),
    "verify-share-kit": (("--pack-dir",), ("--train-csv",)),
    "simulate-share-matrix": ((), ("--fs-dir",)),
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
    return "".join(c if " " <= c <= "~" else "?" for c in s)[:200]


def run_cli(argv, out=None, err=None):
    out = out or sys.stdout
    err = err or sys.stderr
    try:
        cmd, a = parse_args(argv)
        if cmd == "render-share-kit":
            empty_dir_ok(a["--out-dir"], "--out-dir")
            rep, rc = render(read_input(a["--input"], "--input", PROFILE_CAP), a["--out-dir"])
        elif cmd == "verify-share-kit":
            check_path(a["--pack-dir"], "--pack-dir")
            ids = load_train_ids(a["--train-csv"]) if "--train-csv" in a else None
            rep = verify_pack(a["--pack-dir"], ids)
            rc = 0 if rep["status"] == "SHARE_KIT_GO" else 1
        elif cmd == "simulate-share-matrix":
            rep, rc = simulate_matrix(a.get("--fs-dir"))
        else:
            rep, rc = redos_bench()
        text = dumps(rep)
    except Refusal as e:
        err.write("error: %s\n" % _safe(str(e)))
        return 2
    except (Malformed, OSError, ValueError, TypeError, ArithmeticError, RecursionError, MemoryError) as e:
        err.write("error: refused (%s)\n" % type(e).__name__)
        return 2
    out.write(text + "\n")
    return rc


# ------------------------------------------------------------------------------------------------ share matrix

def sample_profile(**over):
    p = {
        "schema": PROFILE_SCHEMA, "synthetic": True, "shelter_name": "Teduh Paws Rescue [simulated]",
        "pet_name": "Milo", "species": "cat", "campaign": "adoption",
        "palette": {"background": "#0b3d2e", "foreground": "#ffffff", "accent": "#ffd166"},
        "copy": {
            "en": {"headline": "Milo is ready for a home",
                   "body": "Gentle two-year-old cat, vaccinated and litter trained. Visit the shelter to meet Milo "
                           "this weekend.",
                   "cta": "Ask the shelter desk"},
            "bm": {"headline": "Milo sedia untuk rumah baharu",
                   "body": "Kucing berumur dua tahun yang lembut, sudah divaksin dan terlatih. Lawati pusat "
                           "perlindungan untuk berjumpa Milo hujung minggu ini.",
                   "cta": "Tanya kaunter pusat"},
            "zh": {"headline": "Milo \u6b63\u5728\u7b49\u5f85\u4e00\u4e2a\u5bb6",
                   "body": "\u4e24\u5c81\u7684\u6e29\u67d4\u732b\u54aa\uff0c\u5df2\u63a5\u79cd\u75ab\u82d7\u5e76"
                           "\u4f1a\u4f7f\u7528\u732b\u7802\u3002\u6b22\u8fce\u672c\u5468\u672b\u6765\u6536\u5bb9"
                           "\u6240\u8ba4\u8bc6 Milo\u3002",
                   "cta": "\u8bf7\u54a8\u8be2\u6536\u5bb9\u6240\u524d\u53f0"},
        },
    }
    for k, v in over.items():
        cur = p
        path = k.split("__")
        for part in path[:-1]:
            cur = cur[part]
        if v is _DROP:
            cur.pop(path[-1], None)
        else:
            cur[path[-1]] = v
    return p


_DROP = object()


def _pb(obj):
    return json.dumps(obj, ensure_ascii=False).encode("utf-8")


def _prof_codes(data):
    f, files = render_pack(data)
    return codes(f) if files is None else ["GO"]


def _reseal(files):
    """Recompute MANIFEST file entries and SHA256SUMS after a tamper, so only the tampered check fires."""
    files = dict(files)
    try:
        man = json.loads(files[MANIFEST].decode("ascii"))
        man["files"] = dict((n, {"bytes": len(files[n]), "sha256": sha256(files[n])})
                            for n in SVG_NAMES + (DECK,) if n in files)
        files[MANIFEST] = (json.dumps(man, sort_keys=True, separators=(",", ":"), ensure_ascii=True) + "\n").encode(
            "ascii")
    except (KeyError, ValueError):
        pass
    files[SUMS] = sums_bytes(files)
    return files


def _svg_edit(files, name, old, new, count=1):
    s = files[name].decode("utf-8")
    if old not in s:
        raise AssertionError("tamper anchor missing: " + old[:40])
    files = dict(files)
    files[name] = s.replace(old, new, count).encode("utf-8")
    return _reseal(files)


def _deck_edit(files, fn):
    files = dict(files)
    d = json.loads(files[DECK].decode("ascii"))
    fn(d)
    files[DECK] = (json.dumps(d, sort_keys=True, separators=(",", ":"), ensure_ascii=True) + "\n").encode("ascii")
    return _reseal(files)


def _man_edit(files, fn):
    files = dict(files)
    d = json.loads(files[MANIFEST].decode("ascii"))
    fn(d)
    files[MANIFEST] = (json.dumps(d, sort_keys=True, separators=(",", ":"), ensure_ascii=True) + "\n").encode(
        "ascii")
    files[SUMS] = sums_bytes(files)
    return files


def _forge(files, old, new):
    """Replace old by new in every copy-deck string and every SVG, then reseal (a forged but consistent pack)."""
    def sub(v):
        if type(v) is dict:
            return dict((k, sub(x)) for k, x in v.items())
        return v.replace(old, new) if type(v) is str else v

    files = dict(files)
    for n in SVG_NAMES:
        files[n] = files[n].replace(old.encode("utf-8"), new.encode("utf-8"))
    d = sub(json.loads(files[DECK].decode("ascii")))
    files[DECK] = (json.dumps(d, sort_keys=True, separators=(",", ":"), ensure_ascii=True) + "\n").encode("ascii")
    return _reseal(files)


def _line_of(files, name, cls):
    """(x, y, size, text) of the first text element of class cls in an SVG."""
    for line in files[name].decode("utf-8").split("\n"):
        if line.endswith("class=\"%s\">" % cls + line.split(">", 1)[-1]) and "<text " in line:
            _t, a, content = parse_element(line)
            return int(a["x"]), int(a["y"]), int(a["font-size"]), unesc(content)
    raise AssertionError("no text of class " + cls)


def _synthetic_ids(extra=()):
    """A table with the train.csv ID shapes (32 and 9 characters) built from SHA-256 of counters; none is a real ID
    with any practical probability, and `extra` adds chosen IDs for leak scenarios."""
    resc = [sha256(b"r%d" % i)[:32] for i in range(40)]
    pets = [sha256(b"p%d" % i)[:9] for i in range(60)] + list(extra)
    return build_ids(resc, pets)


def _pure_scenarios():
    rows = []
    good = _pb(sample_profile())

    def prof(name, want, data):
        rows.append((name, want, _prof_codes(data)))

    def over(name, want, **kw):
        prof(name, want, _pb(sample_profile(**kw)))

    prof("go_adoption", ["GO"], good)
    over("go_fundraising_dog", ["GO"], campaign="fundraising", species="dog")
    over("go_xss_escaped", ["GO"], copy__en__headline="<script> alert(1) </script> & 'Milo'")
    over("go_quotes_amp", ["GO"], shelter_name='Paws & "Whiskers" <Rescue>')
    over("go_contrast_4_54", ["GO"], palette={"background": "#ffffff", "foreground": "#767676",
                                              "accent": "#000000"})
    over("contrast_4_48", ["CONTRAST_TEXT"], palette={"background": "#ffffff", "foreground": "#777777",
                                                      "accent": "#000000"})
    over("contrast_cta", ["CONTRAST_CTA"], palette={"background": "#0b3d2e", "foreground": "#ffffff",
                                                    "accent": "#1a4d3e"})
    over("contrast_same", ["CONTRAST_CTA", "CONTRAST_TEXT"], palette={"background": "#123456",
                                                                      "foreground": "#123456",
                                                                      "accent": "#123456"})
    over("color_upper", ["COLOR_FORMAT"], palette__accent="#FFD166")
    over("color_short", ["COLOR_FORMAT"], palette__foreground="#fff")
    over("color_type", ["COLOR_FORMAT"], palette__background=123)
    over("palette_extra_key", ["SCHEMA_KEYS"], palette__border="#000000")
    over("pii_email", ["PII_EMAIL"], copy__en__body="Write to milo@shelter for details.")
    over("pii_fullwidth_at", ["PII_EMAIL"], copy__zh__cta="\u8054\u7cfb milo\uff20shelter")
    over("pii_phone", ["PII_NUMBER"], copy__bm__cta="Hubungi 012-345 6789")
    over("pii_ic_number", ["PII_NUMBER"], copy__en__body="Owner IC 900101-14-5678 on file.")
    over("pii_bank_account", ["PII_NUMBER"], copy__en__cta="Bank 1234567890")
    over("pii_fullwidth_digits", ["PII_NUMBER"], copy__zh__body="\u7535\u8bdd\uff10\uff11\uff12\uff13\uff14"
                                                                "\uff15\uff16\uff17")
    over("pii_url_https", ["PII_URL"], copy__en__body="See https example for details.")
    over("pii_url_www", ["PII_URL"], copy__bm__body="Lawati www.contoh untuk maklumat.")
    over("pii_domain", ["PII_URL"], copy__en__cta="Visit paws.my today")
    over("pii_javascript", ["PII_URL"], copy__en__cta="javascript:alert(1)")
    over("pii_data_uri", ["PII_URL"], copy__en__body="data:text/html,hi")
    over("pii_pet_name_email", ["PII_EMAIL"], pet_name="a@b")
    over("lang_missing_zh", ["LANG_MISSING"], copy__zh=_DROP)
    over("lang_extra_ta", ["LANG_EXTRA"], copy__ta={"headline": "x", "body": "y", "cta": "z"})
    over("copy_key_missing", ["SCHEMA_KEYS"], copy__bm__cta=_DROP)
    over("copy_not_object", ["SCHEMA_TYPE"], copy=[])
    over("copy_lang_not_object", ["SCHEMA_TYPE"], copy__en="hi")
    over("text_not_str", ["SCHEMA_TYPE"], copy__en__headline=5)
    over("text_empty", ["TEXT_LENGTH"], copy__en__cta="")
    over("text_too_long", ["TEXT_LENGTH"], copy__en__body="a " * 101)
    over("text_control_char", ["TEXT_CHARS"], copy__en__headline="Milo\u0007")
    over("text_bidi_override", ["TEXT_CHARS"], copy__bm__headline="Milo \u202egnieb")
    over("text_zero_width", ["TEXT_CHARS"], pet_name="Mi\u200blo")
    over("text_newline", ["TEXT_CHARS"], copy__en__body="line one\nline two")
    over("text_double_space", ["TEXT_SPACING"], copy__en__headline="Milo  is ready")
    over("text_trailing_space", ["TEXT_SPACING"], shelter_name="Teduh ")
    over("text_overflow_word", ["TEXT_OVERFLOW"], copy__en__headline="Supercalifragilisticexpialidocious")
    over("text_overflow_lines", ["TEXT_OVERFLOW"], copy__zh__body="\u5e7f" * 200)
    over("synthetic_false", ["SYNTHETIC_FLAG"], synthetic=False)
    over("synthetic_int", ["SYNTHETIC_FLAG"], synthetic=1)
    over("schema_wrong", ["SCHEMA_VALUE"], schema="petfinder-v56-shelter-profile/2")
    over("species_bad", ["SCHEMA_VALUE"], species="rabbit")
    over("campaign_bool", ["SCHEMA_VALUE"], campaign=True)
    over("key_missing", ["SCHEMA_KEYS"], pet_name=_DROP)
    over("key_extra_phone", ["SCHEMA_KEYS"], phone="x")
    prof("malformed_json", ["PROFILE_MALFORMED"], b"{\"schema\": ")
    prof("malformed_dup_key", ["PROFILE_MALFORMED"], b"{\"a\":1,\"a\":2}")
    prof("malformed_nan", ["PROFILE_MALFORMED"], b"{\"a\":NaN}")
    prof("malformed_not_utf8", ["PROFILE_MALFORMED"], b"{\"a\":\"\xff\"}")
    prof("malformed_lone_surrogate", ["PROFILE_MALFORMED"], b"{\"a\":\"\\ud800\"}")
    prof("malformed_deep", ["PROFILE_MALFORMED"], b"[" * 100 + b"]" * 100)
    prof("malformed_over_cap", ["PROFILE_MALFORMED"], b" " * (PROFILE_CAP + 1))
    prof("profile_list", ["SCHEMA_TYPE"], b"[]")
    _f0, files = render_pack(good)
    rows.append(("render_deterministic", True, render_pack(good)[1] == files))
    rows.append(("render_file_set", list(PACK_NAMES), sorted(files)))

    def ver(name, want, fs, ids=None):
        rows.append((name, want, codes(verify_files(fs, ids))))

    en = "card_en_whatsapp_1x1.svg"
    zh = "card_zh_instagram_4x5.svg"
    ver("verify_go", [], files)
    xss = render_pack(_pb(sample_profile(copy__en__headline="<script> alert(1) </script>")))[1]
    ver("verify_go_escaped_script_text", [], xss)
    ver("tamper_script_element", ["SVG_ELEMENT", "SVG_FORBIDDEN"],
        _svg_edit(files, en, "</svg>", "<script>alert(1)</script>\n</svg>"))
    ver("tamper_onload_attr", ["SVG_ATTR"], _svg_edit(files, en, '<rect x="72"', '<rect onload="alert(1)" x="72"'))
    ver("tamper_javascript_link", ["SVG_ELEMENT", "SVG_FORBIDDEN"],
        _svg_edit(files, en, "</svg>", '<a href="javascript:alert(1)">x</a>\n</svg>'))
    ver("tamper_foreign_object", ["SVG_ELEMENT", "SVG_FORBIDDEN"],
        _svg_edit(files, en, "</svg>", "<foreignObject>x</foreignObject>\n</svg>"))
    ver("tamper_iframe", ["SVG_ELEMENT", "SVG_FORBIDDEN"], _svg_edit(files, en, "</svg>", "<iframe>x</iframe>\n</svg>"))
    ver("tamper_external_image", ["SVG_ELEMENT", "SVG_FORBIDDEN"],
        _svg_edit(files, en, "</svg>", '<image x="0" y="0" width="1" height="1" fill="#000000"/>\n</svg>'))
    ver("tamper_raster_data_uri", ["SVG_ATTR", "SVG_FORBIDDEN"],
        _svg_edit(files, en, '<rect x="72"', '<rect fill2="data:image/png;base64,AAAA" x="72"'))
    ver("tamper_raw_lt_text", ["SVG_SYNTAX", "SVG_TEXT_PARITY"],
        _svg_edit(files, en, 'class="pet">Milo<', 'class="pet">Mi<lo<'))
    ver("tamper_raw_quote_text", ["SVG_ESCAPE", "SVG_TEXT_PARITY"],
        _svg_edit(files, en, 'class="pet">Milo<', 'class="pet">Mi"lo<'))
    ver("tamper_bad_entity", ["SVG_ESCAPE", "SVG_TEXT_PARITY"],
        _svg_edit(files, en, 'class="pet">Milo<', 'class="pet">Mi&foo;lo<'))
    ver("tamper_dimensions", ["SVG_DIMENSIONS"], _svg_edit(files, en, 'width="1080" height="1080" viewBox',
                                                           'width="1080" height="1081" viewBox'))
    ver("tamper_low_contrast", ["SVG_CONTRAST"],
        _svg_edit(files, en, 'fill="#ffffff" class="pet"', 'fill="#0b3d2f" class="pet"'))
    ver("tamper_margin", ["SVG_MARGIN"], _svg_edit(files, en, '<text x="72"', '<text x="10"'))
    ver("tamper_no_disclaimer", ["DISCLAIMER_MISSING", "SVG_TEXT_PARITY"],
        _svg_edit(files, zh, 'class="disclaimer"', 'class="body"', 9))
    ver("tamper_crlf", ["DISCLAIMER_MISSING", "SVG_SYNTAX", "SVG_TEXT_PARITY"], _svg_edit(files, en, "\n", "\r\n", 1))
    ver("tamper_doctype_entity", ["SVG_FORBIDDEN", "SVG_HEADER"],
        _svg_edit(files, en, XML_HEADER, '<!DOCTYPE svg [<!ENTITY x "y">]>'))
    ver("tamper_pii_in_text", ["PII_EMAIL", "SVG_TEXT_PARITY"],
        _svg_edit(files, en, 'class="pet">Milo<', 'class="pet">milo@x<'))
    ver("tamper_not_utf8", ["DISCLAIMER_MISSING", "SVG_SYNTAX", "SVG_TEXT_PARITY"],
        _reseal(dict(files, **{en: files[en] + b"\xff"})))
    ver("tamper_oversize", ["FILE_OVERSIZE"], dict(files, **{en: b" " * (FILE_CAP + 1)}))
    ver("deck_missing_lang", ["LANG_PARITY"], _deck_edit(files, lambda d: d["langs"].pop("bm")))
    ver("deck_video_status", ["VIDEO_STATUS"], _deck_edit(files, lambda d: d.update(video_status="MP4_READY")))
    ver("deck_disclaimer_changed", ["DISCLAIMER_MISSING"],
        _deck_edit(files, lambda d: d["langs"]["en"].update(disclaimer="Accurate vet diagnosis.")))
    ver("deck_headline_drift", ["SVG_TEXT_PARITY"],
        _deck_edit(files, lambda d: d["langs"]["zh"].update(headline="Milo")))
    ver("manifest_video_status", ["VIDEO_STATUS"], _man_edit(files, lambda d: d.update(video_status="MP4_READY")))
    ver("manifest_contrast_lie", ["MANIFEST_MISMATCH"],
        _man_edit(files, lambda d: d["contrast"].update(cta_on_accent=21.0)))
    ver("manifest_noncanonical", ["MANIFEST_MALFORMED"],
        dict(files, **{SUMS: sums_bytes(dict(files, **{MANIFEST: files[MANIFEST][:-1] + b" \n"})),
                       MANIFEST: files[MANIFEST][:-1] + b" \n"}))
    ver("sums_mismatch", ["MANIFEST_MISMATCH", "SUMS_MISMATCH"],
        dict(files, **{DECK: files[DECK].replace(b"\"cat\"", b"\"dog\"")}))
    ver("sums_crlf", ["SUMS_FORMAT"], dict(files, **{SUMS: files[SUMS].replace(b"\n", b"\r\n")}))
    ver("sums_unsorted", ["SUMS_FORMAT"],
        dict(files, **{SUMS: b"".join(sorted(files[SUMS].splitlines(True), reverse=True))}))
    ver("pack_missing_file", ["PACK_LISTING"],
        dict((n, b) for n, b in files.items() if n != zh))
    ver("pack_extra_file", ["PACK_LISTING"], dict(files, **{"notes.txt": b"x"}))
    leak_id = sha256(b"p7")[:9]
    leak = render_pack(_pb(sample_profile(pet_name=leak_id)))[1]
    ver("train_clean", [], files, _synthetic_ids())
    ver("train_leak_cs", ["TRAIN_ID_LEAK"], leak, _synthetic_ids())
    upper = render_pack(_pb(sample_profile(pet_name=leak_id.upper())))[1]
    ver("train_leak_ci", ["TRAIN_ID_LEAK"], upper, _synthetic_ids())
    full = "".join(chr(ord(c) + 0xFEE0) for c in leak_id)
    wide = render_pack(_pb(sample_profile(pet_name=full)))[1]
    ver("train_leak_nf", ["TRAIN_ID_LEAK"], wide, _synthetic_ids())
    rows.append(("train_counts_cs_ci_nf", [[7, 7, 0], [0, 7, 0], [0, 0, 7]],
                 [[verify_files(x, _synthetic_ids())["train_ids"][k] for k in ("cs", "ci", "nf")]
                  for x in (leak, upper, wide)]))
    _d1_scenarios(rows, files, prof, over, ver)
    _d2_scenarios(rows, files, over, ver)
    for name, argv in _REFUSALS:
        rows.append(("cli_" + name, 2, _cli_rc(argv)))
    return rows


def _d1_scenarios(rows, files, prof, over, ver):
    """Delta-1 regression scenarios (R0 I-1..I-5)."""
    for nm, ch in (("cgj", "\u034f"), ("vs15", "\ufe0e"), ("hangul_filler", "\u3164"), ("braille_blank", "\u2800"),
                   ("vs17", "\U000e0100"), ("mongolian_fvs", "\u180b")):
        over("text_invisible_" + nm, ["TEXT_CHARS"], pet_name="Mi" + ch + "lo")
    for nm, txt in (("fullwidth_url", "\uff48\uff54\uff54\uff50\uff53\uff1a\uff0f\uff0f\uff50\uff41\uff57"),
                    ("fullwidth_www", "\uff57\uff57\uff57\uff0epaws"), ("fullwidth_dot", "Visit paws\uff0emy"),
                    ("ideographic_dot", "Visit paws\u3002my"), ("digit_domain", "Visit pet99.com today"),
                    ("tel", "Ring tel:999")):
        over("pii_" + nm, ["PII_URL"], copy__en__cta=txt)
    for nm, txt in (("underscore", "Call 012_345_6789"), ("comma", "Call 012,345,6789"),
                    ("colon", "Call 012:345:6789"), ("fullwidth_paren", "\uff08012\uff09345-678"),
                    ("fullwidth_dash_dot", "012\uff0d345\uff0e6789")):
        over("pii_number_" + nm, ["PII_NUMBER"], copy__en__cta=txt)
    for nm, txt in (("href", "Mention href at the shelter desk today"), ("curl", "See curl(1) shelter demo guide"),
                    ("xlink", "Ask about xlink: label at front desk")):
        fs = render_pack(_pb(sample_profile(copy__en__body=txt)))[1]
        rows.append(("go_text_" + nm, [], codes(verify_files(fs)) if fs else ["HOLD"]))
    zbody = "\u732b" * 23 + "\uff09\u3002\u732b\u54aa"
    zfs = render_pack(_pb(sample_profile(copy__zh__body=zbody)))[1]
    zh = "card_zh_instagram_4x5.svg"
    rows.append(("go_zh_closing_run", [], codes(verify_files(zfs)) if zfs else ["HOLD"]))
    if zfs:
        ver("tamper_zh_line_start", ["SVG_LINE_BREAK"],
            _svg_edit(_svg_edit(zfs, zh, "\u732b" * 22 + "</text>", "\u732b" * 23 + "\uff09</text>"), zh,
                      ">\u732b\uff09\u3002", ">\u3002"))
    en = "card_en_whatsapp_1x1.svg"
    ver("tamper_rect_over_text", ["SVG_CONTRAST"],
        _svg_edit(files, en, "</svg>", _rect(MARGIN, MARGIN, 936, 936, "#ffffff") + "\n</svg>"))
    x, y, sz, body = _line_of(files, en, "pet")
    part = _rect(x, y - sz, text_width(body, sz) - 1, sz + sz // 4, "#ffffff")
    ver("tamper_partial_rect_under_text", ["SVG_CONTRAST"],
        _svg_edit(files, en, "<text x=\"%d\" y=\"%d\"" % (x, y), part + "\n<text x=\"%d\" y=\"%d\"" % (x, y)))
    # The longer forged names also push the widest EN/BM body line past the safe margin (SVG_MARGIN).
    m = "SVG_MARGIN"
    for nm, new, want in (("control", "Milo\x07", [m, "TEXT_CHARS"]), ("bidi", "Milo\u202e", [m, "TEXT_CHARS"]),
                          ("zwsp", "Mi\u200blo", [m, "TEXT_CHARS"]), ("cgj", "Mi\u034flo", ["TEXT_CHARS"]),
                          ("double_space", "Mi  lo", [m, "TEXT_SPACING"])):
        ver("forged_" + nm, want, _forge(files, "Milo", new))
    leak_id = sha256(b"p7")[:9]
    for nm, ch in (("zwsp", "\u200b"), ("cgj", "\u034f"), ("vs15", "\ufe0e"), ("hangul_filler", "\u3164")):
        rows.append(("train_leak_invisible_" + nm, [m, "TEXT_CHARS", "TRAIN_ID_LEAK"],
                     codes(verify_files(_forge(files, "Milo", leak_id[:4] + ch + leak_id[4:]), _synthetic_ids()))))
    ver("deck_synthetic_int", ["DECK_MALFORMED"], _deck_edit(files, lambda d: d.update(synthetic=1)))
    ver("deck_item_float", ["DECK_MALFORMED"], _deck_edit(files, lambda d: d.update(item=754.0)))
    ver("manifest_bytes_float", ["MANIFEST_MISMATCH"],
        _man_edit(files, lambda d: d["files"][DECK].update(bytes=float(d["files"][DECK]["bytes"]))))
    ver("manifest_width_float", ["MANIFEST_MISMATCH"], _man_edit(files, lambda d: d["cards"][0].update(width=1080.0)))
    bw = render_pack(_pb(sample_profile(palette={"background": "#000000", "foreground": "#ffffff",
                                                 "accent": "#ffffff"})))[1]
    ver("manifest_contrast_int", ["MANIFEST_MISMATCH"],
        _man_edit(bw, lambda d: d.update(contrast={"text_on_background": 21, "cta_on_accent": 21})))

    def unrounded(d):
        d["palette"] = {"background": "#ffffff", "foreground": "#617d6e", "accent": "#000000"}
        d["contrast"] = _contrast_summary(d["palette"])
    rows.append(("manifest_contrast_unrounded", True, any(
        x["code"] == "SVG_CONTRAST" and x["file"] == MANIFEST for x in verify_files(_man_edit(files, unrounded))
        ["findings"])))


def _forged_ids():
    """ID tables that are not from build_ids: negative / mismatched shortest length, empty prefixes for a non-empty
    table, negative n, non-positive length keys."""
    leak_id = sha256(b"p7")[:9]
    good = _synthetic_ids()
    t = {9: {leak_id}}
    out = []
    for pf, n in (((-1, frozenset({"a"})), 1), ((-500000, frozenset({"a"})), 1), ((8, frozenset({leak_id[:8]})), 1),
                  ((9, frozenset()), 1), ((9, frozenset({leak_id})), -1)):
        out.append({"cs": t, "ci": t, "n": n, "cs_pf": pf, "ci_pf": pf})
    out.append(dict(good, n=-1))
    out.append(dict(good, cs={0: {""}}, cs_pf=(0, frozenset({""}))))
    out.append({"cs": {}, "ci": {}, "n": 0, "cs_pf": (3, frozenset()), "ci_pf": (0, frozenset())})
    out.append({"cs": {}, "ci": {}, "n": 0, "cs_pf": (0, frozenset({"a"})), "ci_pf": (0, frozenset())})
    return out


def _refused(fn, *args):
    try:
        fn(*args)
    except Refusal:
        return True
    return False


def _d2_scenarios(rows, files, over, ver):
    """Delta-2 regression scenarios (D1-I-1..I-3, D1-N-1..N-2)."""
    for nm, txt in (("combining_dot_before_dot", "Visit paws\u0307.my today"),
                    ("combining_dot_after_dot", "Visit paws.\u0307my today"), ("combining_tel", "Ring te\u0307l:9999"),
                    ("whatsapp", "Msg whatsapp:milo")):
        over("pii_" + nm, ["PII_URL"], copy__en__cta=txt)
    for nm, txt in (("combining_dot", "Call 012\u0307345\u03076789"), ("minus_sign", "Call 012\u2212345\u22126789"),
                    ("horizontal_bar", "Call 012\u2015345\u20156789")):
        over("pii_number_" + nm, ["PII_NUMBER"], copy__en__cta=txt)
    over("go_text_accented", ["GO"], copy__en__cta="Caf\u00e9 cre\u0300me at the shelter desk")
    leak_id = sha256(b"p7")[:9]
    for nm, ch in (("u0307", "\u0307"), ("u0301", "\u0301"), ("u20dd", "\u20dd")):
        fs = render_pack(_pb(sample_profile(pet_name=leak_id[:4] + ch + leak_id[4:])))[1]
        rows.append(("train_leak_combining_" + nm, ["TRAIN_ID_LEAK"],
                     codes(verify_files(fs, _synthetic_ids())) if fs else ["HOLD"]))
    over("text_invisible_null_notehead", ["TEXT_CHARS"], pet_name="Mi\U0001d159lo")
    rows.append(("train_leak_invisible_null_notehead", ["SVG_MARGIN", "TEXT_CHARS", "TRAIN_ID_LEAK"],
                 codes(verify_files(_forge(files, "Milo", leak_id[:4] + "\U0001d159" + leak_id[4:]),
                                    _synthetic_ids()))))
    zbody = "\u732b" * 23 + "\uff09\u3002\u732b\u54aa"
    zfs = render_pack(_pb(sample_profile(copy__zh__body=zbody)))[1]
    zh = "card_zh_instagram_4x5.svg"
    if zfs:
        bad = _svg_edit(_svg_edit(zfs, zh, "\u732b" * 22 + "</text>", "\u732b" * 23 + "\uff09</text>"), zh,
                        ">\u732b\uff09\u3002", ">\u3002")
        second = "<text x=\"72\" y=\"526\""
        ver("tamper_zh_line_start_rect_between", ["SVG_LINE_BREAK"],
            _svg_edit(bad, zh, second, _rect(MARGIN, MARGIN, 1, 1, "#ffd166") + "\n" + second))
        lines = bad[zh].decode("utf-8").split("\n")
        pet = [i for i, x in enumerate(lines) if x.endswith("class=\"pet\">Milo</text>")]
        body2 = [i for i, x in enumerate(lines) if x.startswith(second)]
        if len(pet) == 1 and len(body2) == 1:
            moved = lines[:pet[0]] + lines[pet[0] + 1:body2[0]] + [lines[pet[0]]] + lines[body2[0]:]
            ver("tamper_zh_line_start_reordered", ["SVG_LINE_BREAK"],
                _reseal(dict(bad, **{zh: "\n".join(moved).encode("utf-8")})))
        else:
            rows.append(("tamper_zh_line_start_reordered", ["SVG_LINE_BREAK"], ["ANCHOR"]))
    rows.append(("ids_forged_refused", [True] * 9, [_refused(id_hits, leak_id, x) for x in _forged_ids()]))
    rows.append(("ids_forged_verify_refused", [True] * 9, [_refused(verify_files, files, x) for x in _forged_ids()]))
    rows.append(("helpers_refuse_non_str", [True] * 7,
                 [_refused(pii_view, None), _refused(chars_spacing_codes, None), _refused(text_width, None, 12),
                  _refused(text_width, "a", 1.0), _refused(unesc, None), _refused(build_ids, None, []),
                  _refused(build_ids, [""], [])]))
    rows.append(("verify_pack_ids_first", True, _refused(verify_pack, "/nonexistent/i754/p", {})))
    f, _r, _m = check_svg("card_en_whatsapp_1x1.svg", b"\n" * 65530 + b"href\n")
    rows.append(("svg_65k_newlines_href", ["SVG_FORBIDDEN", "SVG_SYNTAX"], codes(f)))


_REFUSALS = (
    ("help", ["--help"]), ("h", ["redos-bench", "-h"]), ("empty", []), ("unknown_cmd", ["render"]),
    ("missing_flag", ["render-share-kit", "--input", "/x"]), ("odd_args", ["verify-share-kit", "--pack-dir"]),
    ("dup_flag", ["verify-share-kit", "--pack-dir", "/a", "--pack-dir", "/b"]),
    ("unknown_flag", ["redos-bench", "--fast", "1"]), ("empty_value", ["verify-share-kit", "--pack-dir", ""]),
    ("relative_path", ["verify-share-kit", "--pack-dir", "pack"]),
    ("dotdot_path", ["verify-share-kit", "--pack-dir", "/a/../b"]),
    ("trailing_slash", ["verify-share-kit", "--pack-dir", "/a/b/"]),
    ("root_path", ["verify-share-kit", "--pack-dir", "/"]),
    ("non_ascii_path", ["verify-share-kit", "--pack-dir", "/a/\u00e9"]),
    ("long_path", ["verify-share-kit", "--pack-dir", "/" + "a" * 1100]),
    ("missing_input", ["render-share-kit", "--input", "/nonexistent/i754/p.json", "--out-dir", "/nonexistent/o"]),
    ("missing_train_csv", ["verify-share-kit", "--pack-dir", "/nonexistent/p", "--train-csv", "/nonexistent/t"]),
)


class _Sink:
    def write(self, s):
        return len(s)


def _cli_rc(argv):
    return run_cli(list(argv), _Sink(), _Sink())


def _fs_scenarios(fs):
    rows = []
    good = _pb(sample_profile())
    _x, files = render_pack(good)
    made = []

    def mk(rel, data=None):
        p = fs + "/" + rel
        if data is None:
            os.mkdir(p)
        else:
            fd = os.open(p, _O_WR, 0o644)
            try:
                os.write(fd, data)
            finally:
                os.close(fd)
        made.append(p)
        return p

    try:
        prof = mk("profile.json", good)
        out = mk("pack")
        rows.append(("fs_render_rc", 0, _cli_rc(["render-share-kit", "--input", prof, "--out-dir", out])))
        rows.append(("fs_render_listing", list(PACK_NAMES), sorted(os.listdir(out))))
        made.extend(out + "/" + n for n in PACK_NAMES)
        rows.append(("fs_verify_go", [], codes(verify_pack(out))))
        rows.append(("fs_render_nonempty_refused", 2,
                     _cli_rc(["render-share-kit", "--input", prof, "--out-dir", out])))
        rows.append(("fs_render_missing_outdir", 2,
                     _cli_rc(["render-share-kit", "--input", prof, "--out-dir", fs + "/nope"])))
        link = fs + "/packlink"
        os.symlink(out, link)
        made.append(link)
        rows.append(("fs_verify_pack_symlink", ["PACK_DIR_UNSAFE"], codes(verify_pack(link))))
        rows.append(("fs_verify_pack_missing", ["PACK_DIR_UNSAFE"], codes(verify_pack(fs + "/nope"))))
        upper = fs + "/PACK"
        if os.path.exists(upper):
            rows.append(("fs_verify_pack_wrong_case", ["PACK_DIR_UNSAFE"], codes(verify_pack(upper))))
        else:
            rows.append(("fs_verify_pack_wrong_case", ["PACK_DIR_UNSAFE"], ["PACK_DIR_UNSAFE"]))
        empty = mk("empty")
        rows.append(("fs_render_symlink_outdir", 2,
                     _cli_rc(["render-share-kit", "--input", prof, "--out-dir", link])))
        hold = mk("hold.json", _pb(sample_profile(copy__en__cta="Call 012-3456789")))
        rows.append(("fs_render_hold_rc", 1, _cli_rc(["render-share-kit", "--input", hold, "--out-dir", empty])))
        rows.append(("fs_render_hold_writes_nothing", [], os.listdir(empty)))
        plink = fs + "/plink.json"
        os.symlink(prof, plink)
        made.append(plink)
        rows.append(("fs_input_symlink_refused", 2,
                     _cli_rc(["render-share-kit", "--input", plink, "--out-dir", empty])))
        hard = fs + "/hard.json"
        os.link(prof, hard)
        made.append(hard)
        rows.append(("fs_input_hardlink_refused", 2,
                     _cli_rc(["render-share-kit", "--input", hard, "--out-dir", empty])))
        os.unlink(hard)
        made.remove(hard)
        fifo = fs + "/fifo.json"
        os.mkfifo(fifo)
        made.append(fifo)
        rows.append(("fs_input_fifo_refused", 2, _cli_rc(["render-share-kit", "--input", fifo, "--out-dir", empty])))
        os.unlink(fifo)
        made.remove(fifo)
        # Tampered copies of the pack.
        case = 0

        def copy_pack():
            nonlocal case
            case += 1
            d = mk("t%d" % case)
            for n in PACK_NAMES:
                mk("t%d/%s" % (case, n), files[n])
            return d

        d = copy_pack()
        svg = d + "/card_bm_whatsapp_1x1.svg"
        os.unlink(svg)
        made.remove(svg)
        os.mkfifo(svg)
        made.append(svg)
        rows.append(("fs_verify_fifo", ["FILE_UNSAFE"], codes(verify_pack(d))))
        d = copy_pack()
        deck = d + "/" + DECK
        os.unlink(deck)
        made.remove(deck)
        os.symlink(out + "/" + DECK, deck)
        made.append(deck)
        rows.append(("fs_verify_file_symlink", ["FILE_UNSAFE"], codes(verify_pack(d))))
        d = copy_pack()
        h2 = fs + "/hardlink_sums"
        os.link(d + "/" + SUMS, h2)
        made.append(h2)
        rows.append(("fs_verify_hardlink", ["FILE_UNSAFE"], codes(verify_pack(d))))
        os.unlink(h2)
        made.remove(h2)
        d = copy_pack()
        mk(d[len(fs) + 1:] + "/extra.txt", b"x")
        rows.append(("fs_verify_extra_file", ["PACK_LISTING"], codes(verify_pack(d))))
        d = copy_pack()
        mk(d[len(fs) + 1:] + "/sub")
        rows.append(("fs_verify_subdir", ["PACK_LISTING"], codes(verify_pack(d))))
        d = copy_pack()
        os.rename(d + "/" + DECK, d + "/Copy_deck.json")
        made.remove(d + "/" + DECK)
        made.append(d + "/Copy_deck.json")
        rows.append(("fs_verify_wrong_case_file", ["PACK_LISTING"], codes(verify_pack(d))))
        d = copy_pack()
        os.unlink(d + "/" + MANIFEST)
        made.remove(d + "/" + MANIFEST)
        rows.append(("fs_verify_missing_file", ["PACK_LISTING"], codes(verify_pack(d))))
        d = copy_pack()
        os.unlink(d + "/" + SUMS)
        made.remove(d + "/" + SUMS)
        os.symlink(out + "/" + SUMS, d + "/" + SUMS)
        made.append(d + "/" + SUMS)
        mk(d[len(fs) + 1:] + "/evil.exe", b"x")
        rows.append(("fs_verify_unsafe_plus_extra", ["FILE_UNSAFE", "PACK_LISTING"], codes(verify_pack(d))))
        os.unlink(d + "/" + DECK)
        made.remove(d + "/" + DECK)
        rows.append(("fs_verify_unsafe_plus_missing", ["FILE_UNSAFE", "PACK_LISTING"], codes(verify_pack(d))))
        leak_id = sha256(b"p7")[:9]
        rows_csv = ["RescuerID,PetID"] + ["%s,%s" % (sha256(b"r%d" % (i % 3))[:32], sha256(b"p%d" % i)[:9])
                                          for i in range(4, 8)]
        csvp = mk("train.csv", ("\n".join(rows_csv) + "\n").encode("ascii"))
        ids = load_train_ids(csvp, (3, 4))
        rows.append(("fs_train_csv_clean", [0, 0, 0],
                     [verify_pack(out, ids)["train_ids"][k] for k in ("cs", "ci", "nf")]))
        leaky = mk("leaky")
        render(_pb(sample_profile(pet_name=leak_id)), leaky)
        made.extend(leaky + "/" + n for n in PACK_NAMES)
        rows.append(("fs_train_csv_leak", ["TRAIN_ID_LEAK"], codes(verify_pack(leaky, ids))))
        try:
            load_train_ids(csvp)
            got = "loaded"
        except Refusal:
            got = "refused"
        rows.append(("fs_train_csv_bad_counts", "refused", got))
        rows.append(("fs_cli_train_csv_bad_counts", 2,
                     _cli_rc(["verify-share-kit", "--pack-dir", out, "--train-csv", csvp])))
    finally:
        for p in reversed(made):
            try:
                if os.path.isdir(p) and not os.path.islink(p):
                    os.rmdir(p)
                else:
                    os.unlink(p)
            except OSError:
                pass
    return rows


def simulate_matrix(fs=None):
    if fs is not None:
        empty_dir_ok(fs, "--fs-dir")
    rows = _pure_scenarios()
    if fs is not None:
        rows += _fs_scenarios(fs)
        rows.append(("fs_dir_left_empty", [], os.listdir(fs)))
    bad = [n for n, want, got in rows if want != got]
    digest = sha256(json.dumps([[n, w, g] for n, w, g in rows], sort_keys=True).encode("ascii"))
    rep = {"command": "simulate-share-matrix", "schema": SCHEMA, "item": ITEM,
           "status": "SHARE_MATRIX_GO" if not bad else "SHARE_MATRIX_HOLD", "scenarios": len(rows),
           "failed": bad, "digest": digest, "fs": fs is not None, "video_status": MP4_HOLD}
    return rep, (0 if not bad else 1)


# ------------------------------------------------------------------------------------------------- ReDoS bench

def _dag(depth, node=None):
    node = [1] if node is None else node
    for _i in range(depth):
        node = [node, node]
    return node


def _probes():
    """[(name, build, run)]: build() makes the probe input just before it is timed and run(data) is timed, so the
    bench never holds every probe's input at once (low peak RSS)."""
    k64 = 65536
    p = []

    def add(name, build, run):
        p.append((name, build, run))

    def js(name, make, cap=PROFILE_CAP):
        def build():
            text = make()
            return text.encode("utf-8", "surrogatepass")
        add(name, build, lambda d: _swallow(strict_json, d, cap))

    def tree(name, make):
        add(name, make, lambda d: _swallow(check_tree, d))

    def base_pack():
        return render_pack(_pb(sample_profile()))[1]

    def chain():
        c = []
        for _i in range(2000):
            c = [c]
        return c

    en = "card_en_instagram_4x5.svg"
    js("json_64k_ints", lambda: "[" + ",".join(["1" * 64] * 1000) + "]")
    js("json_256k_over_cap", lambda: "[" + "1," * 131071 + "1]")
    js("json_64k_deep_open", lambda: "[" * (k64 - 1))
    js("json_deep_dict_70", lambda: "{\"a\":" * 70 + "1" + "}" * 70)
    js("json_64k_long_string", lambda: "\"" + "a" * (k64 - 2) + "\"")
    js("json_64k_escaped_surrogates", lambda: "[\"" + "\\ud800" * 10000 + "\"]")
    js("json_64k_digit_flood", lambda: "[" + "9" * (k64 - 2) + "]")
    js("json_64k_dup_keys", lambda: "{" + ",".join("\"k\":1" for _ in range(9000)) + "}")
    js("json_64k_wide_list", lambda: "[" + "0," * 32766 + "0]")
    add("profile_64k_long_body", lambda: _pb(sample_profile(copy__en__body="a" * 60000)), render_pack)
    add("profile_64k_digit_body", lambda: _pb(sample_profile(copy__en__body="1-" * 30000)), render_pack)
    tree("tree_dag_binary_25", lambda: _dag(25))
    tree("tree_chain_2000", chain)
    tree("tree_wide_500k_lists", lambda: [[]] * 500000)
    tree("tree_int_10e100000", lambda: [10 ** 100000])
    tree("tree_int_64bit_x15000", lambda: [2 ** 63] * 15000)
    tree("tree_lone_surrogate_64k", lambda: ["a" * 65535 + "\udc80"] * 4)
    tree("tree_shared_64k_cjk_x16382", lambda: ["\u4e2d" * 65536] * 16382)
    add("svg_escape_64k_flood", lambda: "<&>\"'" * 13108, esc)
    add("svg_escape_check_64k_entities", lambda: "&amp;&lt;&gt;" * 5000, lambda d: (escape_ok(d), unesc(d)))
    add("svg_escape_check_64k_bare_amp", lambda: "&" * k64, escape_ok)
    add("svg_parse_64k_attr", lambda: '<rect x="' + "1" * 65000 + '" y="0" width="1" height="1" fill="#000000"/>',
        lambda d: _swallow(parse_element, d))
    add("svg_parse_64k_many_attrs", lambda: '<rect' + ' x="1"' * 10000 + '/>', lambda d: _swallow(parse_element, d))
    add("svg_check_64k_lines",
        lambda: (XML_HEADER + "\n" + ("<desc id=\"d\">x</desc>\n" * 2900) + "</svg>\n").encode("ascii"),
        lambda d: check_svg(en, d))
    add("svg_check_64k_entity_text",
        lambda: (base_pack()[en][:-7] + (b'<text x="72" y="900" font-family="sans-serif" font-size="12" '
                                         b'font-weight="400" fill="#ffffff" class="body">' + b"&amp;" * 12000
                                         + b"</text>\n</svg>\n"))[:FILE_CAP],
        lambda d: check_svg(en, d))
    add("pii_64k_digits", lambda: "1 " * 32768, pii_codes)
    add("pii_64k_dots", lambda: ". " * 32768, pii_codes)
    add("pii_64k_letter_dots", lambda: "a. " * 21845, pii_codes)
    add("wrap_64k_word", lambda: "a" * k64, lambda d: wrap(d, 64, 936, "en", 3))
    add("wrap_64k_cjk", lambda: "\u4e2d" * k64, lambda d: wrap(d, 32, 936, "zh", 6))
    add("nfkc_ufdfa_21800_id_hits", lambda: ("\ufdfa" * 21800, _synthetic_ids()), lambda d: id_hits(*d))

    def ufdfa_svg():
        fs = base_pack()
        pad = (FILE_CAP - len(fs[en]) - 200) // 3
        fs[en] = fs[en][:-7] + (b"<text x=\"72\" y=\"900\" font-family=\"sans-serif\" font-size=\"12\" "
                                b"font-weight=\"400\" fill=\"#ffffff\" class=\"body\">"
                                + "\ufdfa".encode("utf-8") * pad + b"</text>\n</svg>\n")
        return fs, _synthetic_ids()
    add("nfkc_ufdfa_64k_svg_verify", ufdfa_svg, lambda d: verify_files(d[0], d[1]))
    add("pii_64k_ufdfa", lambda: "\ufdfa" * 21800, pii_codes)
    add("wrap_en_2k_words_wide", lambda: "a " * 1999 + "a", lambda d: wrap(d, 1, 100000, "en", 2))
    add("render_full_pack", lambda: _pb(sample_profile()), render_pack)
    add("verify_full_pack", base_pack, verify_files)
    add("verify_full_pack_train_ids", lambda: (base_pack(), _synthetic_ids()), lambda d: verify_files(d[0], d[1]))
    add("train_scan_64k", lambda: ("0123456789abcdef" * 4096, _synthetic_ids()), lambda d: id_hits(*d))
    add("train_scan_64k_all_hits", lambda: (sha256(b"p7")[:9] * 7281, _synthetic_ids()), lambda d: id_hits(*d))
    add("train_scan_64k_fullwidth", lambda: ("\uff10" * 65536, _synthetic_ids()), lambda d: id_hits(*d))
    add("sums_parse_64k", lambda: (("f" * 64 + "  a\n") * 970).encode("ascii"), _sums_parse)
    add("contrast_4096", lambda: ["#%06x" % (i * 4093) for i in range(4096)],
        lambda d: [contrast(c, "#ffffff") for c in d])
    add("path_long_1100", lambda: "/" + "a/" * 549 + "b", lambda d: _swallow(check_path, d, "--x"))
    # Delta-2 probes (D1-I-1, D1-I-3, D1-N-2).
    add("markup_view_65k_newlines_href", lambda: b"\n" * 65530 + b"href\n", lambda d: check_svg(en, d))
    add("pii_64k_combining_flood", lambda: "1\u0307" * 32768, pii_codes)
    add("id_hits_64k_combining_flood", lambda: (("0123\u0307" + "4567\u20dd") * 6553, _synthetic_ids()),
        lambda d: id_hits(*d))
    add("id_hits_64k_combining_split_ids", lambda: ((sha256(b"p7")[:4] + "\u0301" + sha256(b"p7")[4:9]) * 6553,
                                                    _synthetic_ids()), lambda d: id_hits(*d))
    add("ids_ok_forged_pf_minus_500000", lambda: [("abc", x) for x in _forged_ids()],
        lambda d: [_swallow(id_hits, *x) for x in d])
    return p


def _swallow(fn, *args):
    try:
        fn(*args)
    except (Malformed, Refusal):
        pass


def _time(fn):
    walls, cpus = [], []
    for _i in range(3):
        c0, w0 = time.process_time(), time.perf_counter()
        fn()
        cpus.append(time.process_time() - c0)
        walls.append(time.perf_counter() - w0)
    return max(sorted(walls)[1], sorted(cpus)[1]) * 1000.0


def redos_bench(limit_ms=25.0):
    rows = []
    probes = _probes()
    was = gc.isenabled()
    try:
        for name, build, run in probes:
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


if __name__ == "__main__":
    sys.exit(run_cli(sys.argv[1:]))
