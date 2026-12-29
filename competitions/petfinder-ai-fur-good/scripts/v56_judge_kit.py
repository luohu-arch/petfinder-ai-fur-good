#!/usr/bin/env python3
"""v5.6 judge kit: Kokoro recovery preflight, writeup checker and trilingual share pack (Python 3.9+, stdlib only).

Academic entry. Offline and text-only: 0 network, 0 downloads, 0 ffmpeg, 0 GPU, USD 0. Nothing here renders audio
or video, and nothing here ever downloads or fabricates Kokoro weights.

  verify-kokoro-plan --pack-dir <abs dir> [--kokoro-model-dir <abs dir>]
      Low-RSS preflight for a Kokoro-82M re-render of the v5.6 demo video. Checks the frozen demo pack (SHA256SUMS,
      v56_demo.en.srt, v56_render_qa.json; each file hashed in <= 4 MiB chunks), the SRT cue rules and the deferred
      Item 709 N-3 finding (cue 33), then the two pinned weight files (kokoro-v1.0.int8.onnx, voices-v1.0.bin):
      each must be a regular file of at most 500,000,000 B whose streamed SHA-256 equals the pin. Absent weights
      fail closed with KOKORO_MISSING (rc 1).
  check-writeup --writeup <abs file> [--train-csv <abs file>]
      Kaggle writeup gate: <= 1,500 words (only the WRITEUP-V56-DELTA block when the markers are present), the 4
      honesty labels, the live v5.6 facts (42,704 B first load, 302,448 B full page, 103,183 B shelter ZIP,
      SHA-256 42522554dc85), and 0 invented testimonials, 0 live shelter counts, 0 timing claims (also behind
      NFKC, Unicode dashes, zero-width and combining marks), 0 unknown byte figures, 0 off-list URLs.
  emit-share-pack --out-dir <abs dir> [--train-csv <abs file>]
      Writes v56_share_pack.json, v56_share_pack.md and SHA256SUMS: shelter poster, WhatsApp and Instagram copy in
      English, Bahasa Melayu and Simplified Chinese (BM and ZH carry NEEDS_NATIVE_REVIEW). The out dir must be new
      or empty, absolute, writable, free of symlinks and outside every git checkout or worktree.
  simulate-kit-matrix
      Deterministic fixture matrix (Kokoro absent/corrupt/oversized/symlinked, cue 33 and SRT anomalies, writeup
      limits, labels, obfuscated timing claims, testimonials, shelter counts, share-pack parity); prints one JSON
      report whose digest is identical across runs. Fixtures live in a private temp dir (prefix "i722.").
  redos-bench
      Times every scanner and parser of this module on >= 24 adversarial 64-256 KiB inputs (median of 3 runs).

Exit codes: 0 pass; 1 a check failed (JSON report on stdout); 2 bad command line, unsafe path or unreadable input
(stdout stays empty, one line on stderr).
"""

from __future__ import annotations

import argparse
import csv
import gc
import hashlib
import io
import itertools
import json
import math
import os
import re
import shutil
import stat
import sys
import tempfile
import time
import unicodedata

sys.dont_write_bytecode = True

SCHEMA = "petfinder-v56-judge-kit/1"
LIVE_URL = "https://luohu-arch.github.io/petfinder-ai-fur-good/v56/"
ZIP_NAME = "petfinder-v56-offline.zip"
ZIP_BYTES = 103183
ZIP_SHA256 = "42522554dc85312796c212f736961fdf981c95029ce8166418f756a1382c4956"
ZIP_SHA12 = ZIP_SHA256[:12]
K3_COMMIT = "6cf78f7cd051"
FIRST_LOAD_BYTES = 42704
FULL_PAGE_BYTES = 302448
LABELS = ("NOT_YET_RUN", "UNMEASURED_PENDING_PILOT", "NEEDS_NATIVE_REVIEW", "[simulated]")
REQUIRED_FACTS = ("42,704 B", "302,448 B", "103,183 B", ZIP_SHA12)
# Every byte figure Item 701 publishes for 6cf78f7cd051 (page, caps, model, ZIP and its entries).
KNOWN_BYTE_FIGURES = frozenset((42704, 65536, 302448, 327680, 103183, 306071, 249117, 249087, 393216, 524288,
                                5144, 2030, 35530, 4966, 5661, 823, 2179, 621, 28))
STALE_BYTE_FIGURES = {42658: "first load of the R0 build (now 42,704 B)",
                      302402: "full page of the R0 build (now 302,448 B)"}
WRITEUP_WORD_LIMIT = 1500
WRITEUP_BEGIN = "<!-- WRITEUP-V56-DELTA-BEGIN -->"
WRITEUP_END = "<!-- WRITEUP-V56-DELTA-END -->"

KOKORO_PINS = (
    ("kokoro-v1.0.int8.onnx", "6e742170d309016e5891a994e1ce1559c702a2ccd0075e67ef7157974f6406cb"),
    ("voices-v1.0.bin", "bca610b8308e8d99f32e6fe4197e7ec01679264efed0cac9140fe9c29f1fbf7d"),
)
KOKORO_MAX_BYTES = 500 * 1000 * 1000
CHUNK_BYTES = 4 * 1024 * 1024
KOKORO_READY = "KOKORO_READY"
KOKORO_MISSING = "KOKORO_MISSING"

PACK_FILES = ("v56_contact_sheet.png", "v56_demo.en.srt", "v56_render_qa.json")
PACK_FILE_CAP = {"v56_contact_sheet.png": 2 * 1024 * 1024, "v56_demo.en.srt": 64 * 1024,
                 "v56_render_qa.json": 256 * 1024}
PACK_SUMS_SHA12 = "aa2e6424b81c"
PACK_SRT_SHA12 = "39e49fa8618e"

MAX_TEXT_BYTES = 256 * 1024
# A 1,500-word writeup is about 10 KiB; the body cap leaves 6x headroom and bounds every scan.
MAX_WRITEUP_CHARS = 64 * 1024
MAX_SRT_BYTES = 64 * 1024
MAX_SUMS_BYTES = 4096
MAX_CSV_BYTES = 64 * 1024 * 1024
TRAIN_ID_COUNTS = (5595, 14993)
MAX_SRT_CUES = 512
SRT_MAX_LINE = 42
SRT_MAX_LINES = 2
SRT_MAX_CPS = 20.0
SRT_MIN_CUE_MS = 1000
JSON_MAX_DEPTH = 32
JSON_MAX_NODES = 20000
JSON_MAX_NUMBER_CHARS = 32
REDOS_MAX_MS = 25.0
# NFKC runs on <= 4,096-character chunks and stops as soon as the normalised output passes this cap (equal to the
# writeup body cap), so an expanding character (U+FDFA becomes 18 characters) cannot make a scanned view longer
# than the longest accepted ASCII body.
NFKC_CHUNK = 4096
MAX_VIEW_CHARS = MAX_WRITEUP_CHARS
# Python ints in a share pack stay below this bit length (json.dumps refuses > 4,300 digits on 3.11+).
MAX_INT_BITS = 1024
# Each scanner reports at most this many matches; a flood of claims is already a HOLD.
MAX_MATCHES = 64
MAX_FINDINGS_IN = 16 * MAX_SRT_CUES
N3_CODES = ("SRT_FLASH_CUE", "SRT_ORPHAN_WORD_SPLIT")
# Deferred Item 709 R0 finding N-3: cue 33 of the frozen SRT (aa2e6424b81c pack) shows one word for 313 ms.
N3_CUE = {"index": 33, "start_ms": 168687, "end_ms": 169000, "text": "runs."}


class KitError(Exception):
    """A domain failure of the public API (bad argument type or value)."""


class Unsafe(KitError):
    """Unsafe path, unreadable or oversized input; the CLI exits 2."""


# ------------------------------------------------------------------------------------------- strict types

def _is_int(x):
    return type(x) is int


def _is_str(x):
    return type(x) is str


def _need_str(x, what):
    if type(x) is not str:
        raise KitError("%s must be a str" % what)
    return x


def _has_ctl(s):
    return any(ord(c) < 0x20 or ord(c) == 0x7F for c in s)


# ------------------------------------------------------------------------------------------- claim view

_TIME_UNITS = ("ms", "msec", "msecs", "millisecond", "milliseconds", "us", "usec", "usecs", "\u03bcs",
               "microsecond", "microseconds", "ns", "nsec", "nanosecond", "nanoseconds", "s", "sec", "secs",
               "second", "seconds", "min", "mins", "minute", "minutes", "h", "hr", "hrs", "hour", "hours")
# No quantifier is nested and adjacent classes are disjoint (number [0-9.,], gap [whitespace + -], unit letters;
# in _SCI_RE the exponent 'e', sign and digits sit between them), so every attempt is linear; the lookbehind keeps
# a match from starting inside a number or a word, so at most one attempt per number scans forward.
_UNITS_ALT = "|".join(sorted(_TIME_UNITS, key=len, reverse=True))
_TIMING_RE = re.compile(r"(?<![A-Za-z0-9.,])(?:[0-9]|\.[0-9])[0-9.,]*[\s+\-]*(?=[hmnsu\u03bc])(?:%s)"
                        r"(?![A-Za-z0-9])" % _UNITS_ALT, re.IGNORECASE)
_SCI_RE = re.compile(r"(?<![A-Za-z0-9.,])(?:[0-9]|\.[0-9])[0-9.,]*[eE][+\-]?[0-9]+[\s+\-]*(?=[hmnsu\u03bc])"
                     r"(?:%s)(?![A-Za-z0-9])" % _UNITS_ALT, re.IGNORECASE)
_CLOCK_RE = re.compile(r"(?<![0-9:])[0-9]{1,3}:[0-9]{2}(?![0-9])")
_WORD_NUMBERS = ("one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven", "twelve",
                 "thirteen", "fourteen", "fifteen", "sixteen", "seventeen", "eighteen", "nineteen", "twenty",
                 "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety", "hundred", "a hundred",
                 "a dozen", "dozen", "half a", "a few", "few", "several")


def _word_timing_pattern():
    """Spelled-out numbers before a time unit ('three seconds', 'a few ms'), run on casefolded text; single-letter
    units and 'us' are left out so ordinary words never match. One branch per first letter, each opening with that
    literal letter, so the regex engine skips every other position with a C charset scan; the lookbehind after the
    first letter checks the character before it. Word, gap and unit classes are disjoint: the scan stays linear."""
    by_first = {}
    for w in sorted(_WORD_NUMBERS, key=len, reverse=True):
        by_first.setdefault(w[0], []).append(w[1:].replace(" ", r"[\s\-]"))
    units = "|".join(u for u in sorted(_TIME_UNITS, key=len, reverse=True) if len(u) > 1 and u != "us")
    branches = "|".join("%s(?<![a-z0-9].)(?:%s)" % (c, "|".join(rest)) for c, rest in sorted(by_first.items()))
    return r"(?:%s)[\s\-]*(?:%s)(?![a-z0-9])" % (branches, units)


_WORD_TIMING_RE = re.compile(_word_timing_pattern())
_ZW_RANGES = ((0xAD, 0xAD), (0x34F, 0x34F), (0x600, 0x605), (0x61C, 0x61C), (0x6DD, 0x6DD), (0x70F, 0x70F),
              (0x890, 0x891), (0x8E2, 0x8E2), (0x180B, 0x180F), (0x200B, 0x200F), (0x202A, 0x202E),
              (0x2060, 0x2064), (0x2066, 0x206F), (0xFE00, 0xFE0F), (0xFEFF, 0xFEFF), (0xFFF9, 0xFFFB),
              (0x110BD, 0x110BD), (0x110CD, 0x110CD), (0x13430, 0x1343F), (0x1BCA0, 0x1BCA3), (0x1D173, 0x1D17A),
              (0xE0001, 0xE0001), (0xE0020, 0xE007F), (0xE0100, 0xE01EF))
_HYPHENS = tuple(range(0x2010, 0x2016)) + (0x2212, 0xFE58, 0xFE63, 0xFF0D, 0x2E3A, 0x2E3B, 0x2043, 0x1806,
                                           0x058A, 0x2E17, 0x2E1A, 0x2E40, 0x301C, 0x3030, 0x30A0, 0xFE31, 0xFE32)
# Blank fillers that render as nothing or as a space (Hangul fillers, Braille blank).
_FILLERS = (0x115F, 0x1160, 0x3164, 0xFFA0, 0x2800)
_COLONS = (0x2236, 0xA789, 0x02D0, 0x02F8, 0xFE13, 0xFE55)


def _claim_table():
    """One str.translate table (a single linear C pass): zero-width and format characters, blank fillers, every
    combining mark (Mn, Mc, Me) and every other non-starter (combining class > 0) in planes 0-1 and
    U+E0000..U+E0FFF are deleted, plus the halfwidth sound marks U+FF9E/U+FF9F; Unicode hyphens, dashes and minus
    signs become '-' and ratio/modifier colons ':'. Applied before NFKC (so no mark composes with a unit letter and
    NFKC has no run of non-starters to sort, which is quadratic on CPython 3.9) and again after it."""
    cat, ccc = unicodedata.category, unicodedata.combining
    table = {}
    for r in (range(0x20000), range(0xE0000, 0xE1000)):
        for c in r:
            ch = chr(c)
            if cat(ch) in ("Mn", "Mc", "Me") or ccc(ch) > 0:
                table[c] = None
    for a, b in _ZW_RANGES:
        for c in range(a, b + 1):
            table[c] = None
    for c in (0xFF9E, 0xFF9F) + _FILLERS:
        table[c] = None
    for c in _HYPHENS:
        table[c] = "-"
    for c in _COLONS:
        table[c] = ":"
    return table


_CLAIM_TABLE = _claim_table()


# A chunk boundary is moved (at most 64 characters) to a character that never composes with the one before it:
# ASCII, CJK punctuation and ideographs, or a precomposed Hangul syllable.
_NFKC_BOUNDARY_RE = re.compile("[\\x00-\\x7f\u3000-\u3029\u3030-\u303f\u4e00-\u9fff\uac00-\ud7a3]")


def _nfkc_capped(pre, cap):
    """NFKC of pre in <= NFKC_CHUNK-character chunks; KitError as soon as the output passes cap characters. A
    chunk that finds no safe boundary in its 64-character window is split anyway: that can only leave two
    non-ASCII letters uncomposed, never change an ASCII character."""
    out, total, i, n = [], 0, 0, len(pre)
    while i < n:
        j = min(i + NFKC_CHUNK, n)
        if j < n:
            m = _NFKC_BOUNDARY_RE.search(pre, j, min(n, j + 64))
            if m is not None:
                j = m.start()
        part = unicodedata.normalize("NFKC", pre[i:j])
        total += len(part)
        if total > cap:
            raise KitError("normalised text exceeds %d characters" % cap)
        out.append(part)
        i = j
    return "".join(out)


def claim_view(text):
    """NFKC view with zero-width/format characters, fillers and combining marks removed and Unicode dashes mapped to
    '-'. Linear: two str.translate passes around a chunked NFKC pass on mark-free text, whose output is capped at
    MAX_VIEW_CHARS characters (KitError before any scan)."""
    _need_str(text, "text")
    if len(text) > MAX_TEXT_BYTES:
        raise KitError("text exceeds %d characters" % MAX_TEXT_BYTES)
    if text.isascii():
        return text
    pre = text.translate(_CLAIM_TABLE)
    if pre.isascii():
        return pre
    return _nfkc_capped(pre, MAX_VIEW_CHARS).translate(_CLAIM_TABLE)


def _first(rx, view, limit=MAX_MATCHES):
    """At most limit match objects of rx in view (stops scanning once the limit is reached)."""
    return list(itertools.islice(rx.finditer(view), limit))


def timing_claims(text):
    """Timing claims (number or number word + time unit, or a clock reading) in the claim view of text; at most
    MAX_MATCHES per pattern."""
    return _timing_view(claim_view(text))


def _timing_view(view, low=None):
    """low: _low(view) when the caller already has it (spelled-out timings run on the whitespace-collapsed view, so
    'half  a minute' and 'half\\n\\na minute' still match)."""
    return [m.group(0) for r in (_TIMING_RE, _SCI_RE, _CLOCK_RE) for m in _first(r, view)] + [
        m.group(0) for m in _first(_WORD_TIMING_RE, _low(view) if low is None else low)]


# ------------------------------------------------------------------------------------------- copy scanners

_TESTIMONIAL_MARKERS = ("testimonial", "told us", "tells us", "said the", "says the", "volunteer said",
                        "volunteers said", "shelter said", "shelters said", "we heard from", "rated it",
                        "rated us", "loved it", "love it!", "five stars", "5 stars", "5/5", "game changer",
                        "game-changer", "life saver", "lifesaver", "highly recommend", "according to the shelter",
                        "according to a volunteer", "in their words", "feedback from")
_QUOTE_CHARS = "\"\u201c\u201d\u300c\u300d\u00ab\u00bb"
_COUNT_UNITS = ("shelters", "shelter", "rescues", "rescue groups", "adoptions", "adopters", "volunteers",
                "families", "pets adopted", "animals adopted", "pets rehomed", "animals rehomed", "users",
                "downloads", "installs", "posters made", "posters printed")
_NUMBER_WORDS = ("two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven", "twelve",
                 "thirteen", "fourteen", "fifteen", "sixteen", "seventeen", "eighteen", "nineteen", "twenty",
                 "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety", "dozens of", "hundreds of",
                 "thousands of", "dozens", "hundreds", "thousands")
# Run on the casefolded, whitespace-collapsed claim view. The leading lookahead rejects most positions with one set
# test before the lookbehind and the alternation run; digits, gap ([whitespace -]) and unit never compete for a
# character.
_COUNT_RE = re.compile(r"(?=[0-9%s])(?<![a-z0-9.,])(?:[0-9][0-9,]*\+?|(?:%s))[\s\-]*(?:%s)(?![a-z0-9])" % (
    "".join(sorted({w[0] for w in _NUMBER_WORDS})), "|".join(sorted(_NUMBER_WORDS, key=len, reverse=True)),
    "|".join(re.escape(u) for u in sorted(_COUNT_UNITS, key=len, reverse=True))))
# An opening quote directly followed by a first-person word: the shape of a quoted testimonial.
_QUOTED_FIRST_PERSON_RE = re.compile("[\"\u201c\u300c\u00ab\u2018'](?:i|we|my|our)[ \u2019']")
# Digits and commas as one flat class; the spelling is checked in Python (_KNOWN_FIG_STR). Any run of whitespace
# and '-' (or none) may separate the figure from 'B', 'byte' or 'bytes' ('42,658-bytes').
_BYTE_FIG_RE = re.compile(r"(?<![0-9,.])([0-9][0-9,]*)[\s\-]*(?:B|[Bb][Yy][Tt][Ee][Ss]?)(?![A-Za-z0-9])")
# The lookbehind is ASCII only, so a URL glued to CJK text ('\u7f51\u9875https://...') still matches.
_URL_RE = re.compile(r"(?i)(?<![A-Za-z0-9_])(?:https?|ftp)://[^\s<>\"'`()\[\]\u3000-\u303f\uff00-\uffef]*")
_WWW_RE = re.compile(r"(?i)(?<![A-Za-z0-9./])www\.[A-Za-z0-9-]")
_TRACKING = ("utm_", "fbclid", "gclid", "igshid", "mc_eid", "ref=", "?s=", "&s=")
# One local-part character, '@', a label, '.', then labels and dots as one flat class (no nested quantifier).
_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+\-]@[A-Za-z0-9\-]+\.[A-Za-z0-9][A-Za-z0-9.\-]*")
_PHONE_RE = re.compile(r"(?<![0-9A-Za-z])\+?6?0[0-9]{1,2}[- ]?[0-9]{3,4}[- ]?[0-9]{4}(?![0-9])")


def _low(view):
    """Casefolded claim view with every whitespace run collapsed to one space (Markdown wraps, double spaces)."""
    return " ".join(view.casefold().split())


def _testimonial_low(low):
    hits = [m for m in _TESTIMONIAL_MARKERS if m in low]
    if _QUOTED_FIRST_PERSON_RE.search(low):
        hits.append("quoted first-person line")
    return hits


def testimonial_hits(text):
    """Testimonial markers in the casefolded, whitespace-collapsed claim view plus quoted first-person openings."""
    return _testimonial_low(_low(claim_view(text)))


def _count_low(low):
    return [m.group(0) for m in _first(_COUNT_RE, low)]


def shelter_count_claims(text):
    """Unverified counts such as '14 shelters', 'three rescues', '1,200+ volunteers' (casefolded, whitespace-collapsed
    claim view; at most MAX_MATCHES)."""
    return _count_low(_low(claim_view(text)))


def _url_view(view, allowed):
    # Every URL is counted (so 65 allowed URLs are not mistaken for a glued scheme); only the error list is capped.
    bad, found, full = [], 0, True
    for m in _URL_RE.finditer(view):
        found += 1
        u = m.group(0).rstrip(".,;:!?")
        if u in allowed:
            continue
        if len(bad) >= MAX_MATCHES:
            full = False
            break
        why = "off-list url"
        head = u.split("/", 3)[2] if u.count("/") >= 2 else u
        if "@" in head:
            why = "url userinfo"
        elif any(t in u.casefold() for t in _TRACKING):
            why = "tracking parameter"
        bad.append(why)
    # A scheme glued to a preceding ASCII letter or digit ('xhttps://...') escapes _URL_RE: every '://' must belong
    # to a matched URL (checked only when the whole view was scanned).
    if full and view.count("://") > found:
        bad.append("url glued to a word")
    if _WWW_RE.search(view):
        bad.append("bare www host")
    return bad


def url_findings(text, allowed=(LIVE_URL,)):
    """URLs that are not exactly an allowed URL (userinfo, tracking parameters, other hosts, bare www)."""
    if type(allowed) is not tuple or not all(_is_str(a) for a in allowed):
        raise KitError("allowed must be a tuple of str")
    return _url_view(claim_view(text), allowed)


def _pii_view(raw, view):
    if raw is view:
        e, p = len(_first(_EMAIL_RE, view)), len(_first(_PHONE_RE, view))
        return {"emails": e, "phones": p}
    return {"emails": max(len(_first(_EMAIL_RE, raw)), len(_first(_EMAIL_RE, view))),
            "phones": max(len(_first(_PHONE_RE, raw)), len(_first(_PHONE_RE, view)))}


def pii_hits(text):
    """Email and phone counts (at most MAX_MATCHES each) in text and in its claim view (zero-width characters,
    fullwidth '@' and Unicode dashes cannot hide them); text is capped at MAX_TEXT_BYTES characters."""
    return _pii_view(text, claim_view(text))


def byte_figures(text):
    """(known, unknown, stale) byte figures such as '42,704 B' or '42,704 bytes' (at most MAX_MATCHES)."""
    return _byte_view(claim_view(text))


_WORDISH = frozenset("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789_")


def has_token(text, token, alt=None):
    """True when token (or the longer alt that starts with it) occurs in text as a whole token: the character before
    is not an ASCII letter, digit, '_', '.' or ',' and the one after is not an ASCII letter, digit or '_'. So
    '142,704 B', '42522554dc85deadbeef' and 'XNOT_YET_RUNX' do not count. Linear: str.find steps."""
    _need_str(text, "text")
    _need_str(token, "token")
    if not token or (alt is not None and (not _is_str(alt) or not alt.startswith(token))):
        raise KitError("token must be non-empty and alt must start with it")
    i = text.find(token)
    while i >= 0:
        if i == 0 or (text[i - 1] not in _WORDISH and text[i - 1] not in ".,"):
            for t in ((alt, token) if alt is not None else (token,)):
                if text.startswith(t, i) and (i + len(t) == len(text) or text[i + len(t)] not in _WORDISH):
                    return True
        i = text.find(token, i + 1)
    return False


def _has_fact(f, text):
    """A required fact as a whole token; the full ZIP SHA-256 also carries the 12-character fact."""
    return has_token(text, f, ZIP_SHA256 if f == ZIP_SHA12 else None)


# A byte figure is known or stale only in its canonical grouped spelling ('42,704'); anything else is unknown.
_KNOWN_FIG_STR = frozenset("{:,}".format(n) for n in KNOWN_BYTE_FIGURES)
_STALE_FIG_STR = frozenset("{:,}".format(n) for n in STALE_BYTE_FIGURES)


def _byte_view(view):
    """Scans the whole view: known figures never use up the match budget, so a stale or unknown figure after any
    number of known ones is still reported. Each returned list holds at most MAX_MATCHES figures; the scan stops
    once MAX_MATCHES stale or unknown figures were seen."""
    known, unknown, stale = [], [], []
    for m in _BYTE_FIG_RE.finditer(view):
        g = m.group(1)
        if g in _KNOWN_FIG_STR:
            if len(known) < MAX_MATCHES:
                known.append(m.group(0))
            continue
        (stale if g in _STALE_FIG_STR else unknown).append(m.group(0))
        if len(unknown) + len(stale) >= MAX_MATCHES:
            break
    return known, unknown, stale


# ------------------------------------------------------------------------------------------- writeup

def writeup_body(text):
    """The WRITEUP-V56-DELTA block when both markers are present once and in order, else the whole text."""
    _need_str(text, "writeup")
    if len(text) > MAX_TEXT_BYTES:
        raise KitError("writeup exceeds %d characters" % MAX_TEXT_BYTES)
    b, e = text.count(WRITEUP_BEGIN), text.count(WRITEUP_END)
    if b == 0 and e == 0:
        return text
    if b != 1 or e != 1 or text.index(WRITEUP_BEGIN) > text.index(WRITEUP_END):
        raise KitError("writeup markers must appear exactly once each, BEGIN before END")
    return text[text.index(WRITEUP_BEGIN) + len(WRITEUP_BEGIN):text.index(WRITEUP_END)]


def check_writeup_text(text):
    """{'status', 'findings', ...} for a writeup string; status WRITEUP_GO only with 0 findings."""
    body = writeup_body(text)
    if len(body) > MAX_WRITEUP_CHARS:
        raise KitError("writeup body exceeds %d characters" % MAX_WRITEUP_CHARS)
    findings = []
    words = len(body.split())
    if words > WRITEUP_WORD_LIMIT:
        findings.append("WORD_LIMIT: %d > %d" % (words, WRITEUP_WORD_LIMIT))
    labels = {lab: has_token(body, lab) for lab in LABELS}
    findings += ["MISSING_LABEL: %s" % lab for lab, ok in labels.items() if not ok]
    view = claim_view(body)
    low = _low(view)
    facts = {f: _has_fact(f, view) for f in REQUIRED_FACTS}
    findings += ["MISSING_FACT: %s" % f for f, ok in facts.items() if not ok]
    known, unknown, stale = _byte_view(view)
    findings += ["STALE_FACT: %s" % s for s in stale] + ["UNKNOWN_BYTE_FIGURE: %s" % u for u in unknown]
    findings += ["TIMING_CLAIM: %s" % c for c in _timing_view(view, low)]
    findings += ["TESTIMONIAL: %s" % t for t in _testimonial_low(low)]
    findings += ["SHELTER_COUNT: %s" % c for c in _count_low(low)]
    findings += ["URL: %s" % u for u in _url_view(view, (LIVE_URL,))]
    pii = _pii_view(body, view) if view is not body else _pii_view(view, view)
    findings += ["PII: %s=%d" % (k, v) for k, v in sorted(pii.items()) if v]
    return {"status": "WRITEUP_GO" if not findings else "WRITEUP_HOLD", "words": words,
            "word_limit": WRITEUP_WORD_LIMIT, "labels": labels, "facts": facts,
            "byte_figures_known": len(known), "findings": findings}


# ------------------------------------------------------------------------------------------- SRT and N-3

_TS_RE = re.compile(r"([0-9]{2}):([0-5][0-9]):([0-5][0-9]),([0-9]{3}) --> ([0-9]{2}):([0-5][0-9]):([0-5][0-9]),"
                    r"([0-9]{3})")


def _ms(g):
    return ((int(g[0]) * 60 + int(g[1])) * 60 + int(g[2])) * 1000 + int(g[3])


def parse_srt(text):
    """[{'index', 'start_ms', 'end_ms', 'lines'}] from strict SRT text (LF only, <= MAX_SRT_CUES cues)."""
    _need_str(text, "srt")
    if len(text) > MAX_SRT_BYTES:
        raise KitError("srt exceeds %d characters" % MAX_SRT_BYTES)
    if "\r" in text:
        raise KitError("srt must use LF line endings")
    if text.count("\n\n") + 1 > MAX_SRT_CUES:
        raise KitError("srt has more than %d cues" % MAX_SRT_CUES)
    cues = []
    for block in text.strip("\n").split("\n\n"):
        lines = block.split("\n")
        if len(lines) < 2 or not lines[0].isdigit() or not lines[0].isascii() or len(lines[0]) > 6:
            raise KitError("srt block %d: bad index line" % (len(cues) + 1))
        m = _TS_RE.fullmatch(lines[1])
        if m is None:
            raise KitError("srt block %d: bad timestamp line" % (len(cues) + 1))
        g = m.groups()
        cues.append({"index": int(lines[0]), "start_ms": _ms(g[:4]), "end_ms": _ms(g[4:]), "lines": lines[2:]})
    return cues


def srt_findings(cues):
    """Cue-rule findings: index order, monotonic non-overlapping timestamps, non-empty text, <= 2 lines of <= 42
    characters, <= 20 characters per second, >= 1,000 ms, no timing claims; plus the cue anomalies used for N-3."""
    if type(cues) is not list or len(cues) > MAX_SRT_CUES:
        raise KitError("cues must be a list of at most %d cues" % MAX_SRT_CUES)
    out, prev_end, prev_text = [], 0, ""
    for pos, c in enumerate(cues, 1):
        if type(c) is not dict or not _is_int(c.get("index")) or not _is_int(c.get("start_ms")) or \
                not _is_int(c.get("end_ms")) or type(c.get("lines")) is not list or \
                not all(_is_str(x) for x in c["lines"]):
            raise KitError("cue %d malformed" % pos)
        i, s, e = c["index"], c["start_ms"], c["end_ms"]
        text = " ".join(x.strip() for x in c["lines"]).strip()
        if i != pos:
            out.append({"cue": i, "code": "SRT_INDEX_ORDER"})
        if e <= s:
            out.append({"cue": i, "code": "SRT_NON_POSITIVE_DURATION"})
        if s < prev_end:
            out.append({"cue": i, "code": "SRT_NON_MONOTONIC"})
        if not text:
            out.append({"cue": i, "code": "SRT_EMPTY_CUE"})
        if len(c["lines"]) > SRT_MAX_LINES:
            out.append({"cue": i, "code": "SRT_TOO_MANY_LINES"})
        if any(len(x) > SRT_MAX_LINE for x in c["lines"]):
            out.append({"cue": i, "code": "SRT_LINE_TOO_LONG"})
        dur = e - s
        if dur > 0 and text and len(text) * 1000.0 / dur > SRT_MAX_CPS:
            out.append({"cue": i, "code": "SRT_CPS_HIGH", "cps": round(len(text) * 1000.0 / dur, 2)})
        if 0 < dur < SRT_MIN_CUE_MS:
            out.append({"cue": i, "code": "SRT_FLASH_CUE", "duration_ms": dur})
        if text and len(text.split()) == 1 and prev_text and prev_text[-1:] not in ".!?:]" and s == prev_end:
            out.append({"cue": i, "code": "SRT_ORPHAN_WORD_SPLIT", "split_from_cue": i - 1})
        if text:
            try:
                claimed = bool(timing_claims(text))
            except KitError:
                out.append({"cue": i, "code": "SRT_TEXT_UNSCANNABLE"})
            else:
                if claimed:
                    out.append({"cue": i, "code": "SRT_TIMING_CLAIM"})
        prev_end, prev_text = max(prev_end, e), text
    return out


def _check_cues(cues):
    if type(cues) is not list or len(cues) > MAX_SRT_CUES:
        raise KitError("cues must be a list of at most %d cues" % MAX_SRT_CUES)
    for c in cues:
        if type(c) is not dict or not _is_int(c.get("index")) or not _is_int(c.get("start_ms")) or \
                not _is_int(c.get("end_ms")) or type(c.get("lines")) is not list or \
                not all(_is_str(x) for x in c["lines"]):
            raise KitError("cue malformed")


def _check_findings(findings):
    if type(findings) is not list or len(findings) > MAX_FINDINGS_IN:
        raise KitError("findings must be a list of at most %d findings" % MAX_FINDINGS_IN)
    for f in findings:
        if type(f) is not dict or not _is_int(f.get("cue")) or not _is_str(f.get("code")):
            raise KitError("finding malformed")


def n3_status(cues, findings):
    """Regression check for the deferred Item 709 N-3 finding (cue 33 'runs.' shown for 313 ms). cues: parse_srt
    output; findings: srt_findings output (exact types, KitError otherwise)."""
    _check_cues(cues)
    _check_findings(findings)
    flash = {f["cue"] for f in findings if f["code"] in N3_CODES}
    exact = [c for c in cues if c["index"] == N3_CUE["index"] and c["start_ms"] == N3_CUE["start_ms"] and
             c["end_ms"] == N3_CUE["end_ms"] and " ".join(c["lines"]).strip() == N3_CUE["text"]]
    codes = sorted({f["code"] for f in findings if f["cue"] == N3_CUE["index"]})
    return {"cue": N3_CUE["index"], "exact_n3_cue_present": bool(exact),
            "duration_ms": N3_CUE["end_ms"] - N3_CUE["start_ms"] if exact else None,
            "codes": codes, "flash_or_orphan_cues": sorted(flash),
            "status": "N3_OPEN_DEFERRED" if exact or flash else "N3_CLOSED",
            "fix": "rebalance the S12 caption wrap (or drop 1 word) on the Kokoro re-render so no cue is a "
                   "single word under 1,000 ms"}


# ------------------------------------------------------------------------------------------- safe paths and I/O

def _check_abs(path, flag):
    if type(path) is not str or not path:
        raise Unsafe("%s must be a non-empty path" % flag)
    if _has_ctl(path):
        raise Unsafe("%s contains a control character" % flag)
    if not os.path.isabs(path):
        raise Unsafe("%s must be an absolute path" % flag)
    parts = path.split("/")
    if any(p in (".", "..") for p in parts) or "//" in path or (len(path) > 1 and path.endswith("/")):
        raise Unsafe("%s must be a normalised absolute path" % flag)
    return path


def _no_symlink_prefixes(path, flag):
    """lstat every proper prefix: each must exist as a real directory (no symlink anywhere)."""
    parts = path.split("/")[1:]
    cur = ""
    for p in parts[:-1]:
        cur = cur + "/" + p
        try:
            st = os.lstat(cur)
        except OSError:
            raise Unsafe("%s: a parent directory does not exist" % flag) from None
        if stat.S_ISLNK(st.st_mode) or not stat.S_ISDIR(st.st_mode):
            raise Unsafe("%s: a parent is a symlink or not a directory" % flag)


def safe_file(path, flag):
    p = _check_abs(path, flag)
    _no_symlink_prefixes(p, flag)
    try:
        st = os.lstat(p)
    except OSError:
        raise Unsafe("%s does not exist" % flag) from None
    if not stat.S_ISREG(st.st_mode):
        raise Unsafe("%s must be a regular file" % flag)
    return p


def safe_dir(path, flag):
    p = _check_abs(path, flag)
    _no_symlink_prefixes(p, flag)
    try:
        st = os.lstat(p)
    except OSError:
        raise Unsafe("%s does not exist" % flag) from None
    if not stat.S_ISDIR(st.st_mode):
        raise Unsafe("%s must be a real directory" % flag)
    return p


def _open_regular(path, flag):
    try:
        fd = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0))
    except OSError:
        raise Unsafe("%s cannot be opened" % flag) from None
    f = os.fdopen(fd, "rb")
    try:
        if not stat.S_ISREG(os.fstat(f.fileno()).st_mode):
            raise Unsafe("%s must be a regular file" % flag)
    except BaseException:
        f.close()
        raise
    return f


def read_capped(path, cap, flag):
    with _open_regular(path, flag) as f:
        if os.fstat(f.fileno()).st_size > cap:
            raise Unsafe("%s is larger than %d B" % (flag, cap))
        try:
            data = f.read(cap + 1)
        except OSError:
            raise Unsafe("%s cannot be read" % flag) from None
    if len(data) > cap:
        raise Unsafe("%s is larger than %d B" % (flag, cap))
    return data


def read_text(path, cap, flag):
    data = read_capped(path, cap, flag)
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        raise Unsafe("%s is not UTF-8" % flag) from None


def stream_sha256(path, cap, flag):
    """(sha256 hex, size, chunks) with <= CHUNK_BYTES reads; size checked on the open fd before any read."""
    with _open_regular(path, flag) as f:
        size = os.fstat(f.fileno()).st_size
        if size > cap:
            raise Unsafe("%s is larger than %d B" % (flag, cap))
        h, n, chunks = hashlib.sha256(), 0, 0
        while True:
            try:
                b = f.read(CHUNK_BYTES)
            except OSError:
                raise Unsafe("%s cannot be read" % flag) from None
            if not b:
                break
            n += len(b)
            chunks += 1
            if n > cap:
                raise Unsafe("%s grew past %d B while reading" % (flag, cap))
            h.update(b)
    return h.hexdigest(), n, chunks


def _parse_int(s):
    if len(s) > JSON_MAX_NUMBER_CHARS:
        raise KitError("json integer too long")
    return int(s)


def _parse_float(s):
    if len(s) > JSON_MAX_NUMBER_CHARS:
        raise KitError("json number too long")
    v = float(s)
    if not math.isfinite(v):
        raise KitError("json number not finite")
    return v


def _parse_constant(s):
    raise KitError("json constant %s not allowed" % s[:16])


def _unique_pairs(pairs):
    obj = {}
    for k, v in pairs:
        if k in obj:
            raise KitError("duplicate json key")
        obj[k] = v
    return obj


def strict_json_loads(data):
    """Parse bytes (<= 256 KiB, UTF-8) as strict JSON: no NaN/Infinity, numbers <= 32 characters, then an iterative
    walk enforces depth <= 32, <= 20,000 nodes, str keys and exact builtin types. Duplicate keys are refused."""
    if type(data) is not bytes:
        raise KitError("json input must be bytes")
    if len(data) > MAX_TEXT_BYTES:
        raise KitError("json exceeds %d B" % MAX_TEXT_BYTES)
    try:
        text = data.decode("utf-8")
        obj = json.loads(text, parse_int=_parse_int, parse_float=_parse_float, parse_constant=_parse_constant,
                         object_pairs_hook=_unique_pairs)
    except (UnicodeDecodeError, ValueError, RecursionError):
        raise KitError("json is malformed or too deep") from None
    stack, nodes = [(obj, 1)], 0
    while stack:
        x, d = stack.pop()
        nodes += 1
        if d > JSON_MAX_DEPTH or nodes > JSON_MAX_NODES:
            raise KitError("json deeper than %d or more than %d nodes" % (JSON_MAX_DEPTH, JSON_MAX_NODES))
        t = type(x)
        if t is dict:
            stack.extend((v, d + 1) for v in x.values())
        elif t is list:
            stack.extend((v, d + 1) for v in x)
        elif t not in (str, int, float, bool) and x is not None:
            raise KitError("json value of unexpected type")
    return obj


# ------------------------------------------------------------------------------------------- Kokoro preflight

def kokoro_check(model_dir, pins=KOKORO_PINS, cap=KOKORO_MAX_BYTES):
    """Preflight of the pinned Kokoro weights; never downloads. model_dir is None or an absolute real directory.
    Each weight: regular file (lstat, O_NOFOLLOW), size <= cap checked before reading, streamed SHA-256 in
    <= 4 MiB chunks equal to its pin. Peak extra memory is one chunk."""
    if type(pins) is not tuple or not pins or not all(
            type(p) is tuple and len(p) == 2 and _is_str(p[0]) and _is_str(p[1]) and "/" not in p[0] and
            p[0] not in ("", ".", "..") and re.fullmatch(r"[0-9a-f]{64}", p[1]) for p in pins):
        raise KitError("pins must be a tuple of (file name, sha256 hex) pairs")
    if not _is_int(cap) or cap < 1:
        raise KitError("cap must be a positive int")
    files, problems = [], []
    if model_dir is None:
        problems.append("--kokoro-model-dir not given")
        for name, _ in pins:
            files.append({"name": name, "state": "absent"})
    else:
        d = safe_dir(model_dir, "--kokoro-model-dir")
        # Exact-case listing: on a case-insensitive volume lstat would also find 'VOICES-V1.0.BIN'; such a weight
        # counts as absent.
        try:
            listed = set(os.listdir(d))
        except OSError:
            raise Unsafe("--kokoro-model-dir cannot be listed") from None
        for name, want in pins:
            p = os.path.join(d, name)
            row = {"name": name, "pin12": want[:12]}
            try:
                if name not in listed:
                    raise FileNotFoundError(name)
                st = os.lstat(p)
            except OSError:
                row["state"] = "absent"
                files.append(row)
                problems.append("%s absent" % name)
                continue
            if stat.S_ISLNK(st.st_mode) or not stat.S_ISREG(st.st_mode):
                row["state"] = "not_regular"
            elif st.st_size > cap:
                row.update(state="oversized", bytes=st.st_size)
            else:
                try:
                    h, n, chunks = stream_sha256(p, cap, name)
                except Unsafe:
                    row["state"] = "unreadable"
                else:
                    row.update(bytes=n, chunks=chunks, sha12=h[:12], state="ok" if h == want else "corrupt")
            if row["state"] != "ok":
                problems.append("%s %s" % (name, row["state"]))
            files.append(row)
    states = {f["state"] for f in files}
    if not problems:
        status = KOKORO_READY
    elif states <= {"absent"}:
        status = KOKORO_MISSING
    elif {"not_regular", "unreadable"} & states:
        status = "KOKORO_UNSAFE"
    elif "oversized" in states:
        status = "KOKORO_OVERSIZED"
    elif "corrupt" in states:
        status = "KOKORO_CORRUPT"
    else:
        status = KOKORO_MISSING
    return {"status": status, "files": files, "problems": problems,
            "plan": {"chunk_bytes": CHUNK_BYTES, "cap_bytes": cap, "max_chunks_per_file": -(-cap // CHUNK_BYTES),
                     "rss_budget_mb": 500, "download": False, "fabricate": False}}


def _sums_rows(text):
    rows = {}
    for line in text.split("\n"):
        if not line:
            continue
        m = re.fullmatch(r"([0-9a-f]{64})  ([A-Za-z0-9._-]{1,64})", line)
        if m is None or m.group(2) in rows:
            raise Unsafe("SHA256SUMS line malformed or duplicated")
        rows[m.group(2)] = m.group(1)
    return rows


def _exact_names(d, names, flag):
    """Each name must be listed in d with this exact spelling: on a case-insensitive volume (APFS) lstat also finds
    'V56_DEMO.EN.SRT' for 'v56_demo.en.srt', the listing does not."""
    try:
        listed = set(os.listdir(d))
    except OSError:
        raise Unsafe("%s cannot be listed" % flag) from None
    for n in names:
        if n not in listed:
            raise Unsafe("%s: %s is not present with this exact name" % (flag, n))


def verify_pack(pack_dir):
    """Frozen demo pack: SHA256SUMS lists exactly PACK_FILES, each streamed hash matches; QA JSON parses strictly."""
    d = safe_dir(pack_dir, "--pack-dir")
    _exact_names(os.path.dirname(d), (os.path.basename(d),), "--pack-dir")
    _exact_names(d, ("SHA256SUMS",) + PACK_FILES, "--pack-dir")
    sums_path = safe_file(os.path.join(d, "SHA256SUMS"), "SHA256SUMS")
    sums_raw = read_capped(sums_path, MAX_SUMS_BYTES, "SHA256SUMS")
    try:
        rows = _sums_rows(sums_raw.decode("ascii"))
    except UnicodeDecodeError:
        raise Unsafe("SHA256SUMS is not ASCII") from None
    if sorted(rows) != sorted(PACK_FILES):
        raise Unsafe("SHA256SUMS must list exactly %s" % ", ".join(PACK_FILES))
    files, ok = {}, True
    for name in PACK_FILES:
        p = safe_file(os.path.join(d, name), name)
        h, n, chunks = stream_sha256(p, PACK_FILE_CAP[name], name)
        files[name] = {"bytes": n, "chunks": chunks, "sha12": h[:12], "match": h == rows[name]}
        ok = ok and h == rows[name]
    qa = strict_json_loads(read_capped(os.path.join(d, "v56_render_qa.json"), PACK_FILE_CAP["v56_render_qa.json"],
                                       "v56_render_qa.json"))
    if type(qa) is not dict:
        raise Unsafe("v56_render_qa.json must be a JSON object")
    kok = qa.get("kokoro")
    srt_meta = qa.get("srt")
    return {"sums_sha12": hashlib.sha256(sums_raw).hexdigest()[:12],
            "sums_is_item709_pack": hashlib.sha256(sums_raw).hexdigest()[:12] == PACK_SUMS_SHA12,
            "files": files, "hashes_ok": ok,
            "qa_verdict": qa.get("verdict") if _is_str(qa.get("verdict")) else None,
            "qa_kokoro_status": kok.get("status") if type(kok) is dict and _is_str(kok.get("status")) else None,
            "qa_srt_cues": srt_meta.get("cues") if type(srt_meta) is dict and _is_int(srt_meta.get("cues")) else None}


def verify_kokoro_plan(pack_dir, kokoro_model_dir=None, pins=KOKORO_PINS):
    """Pack, SRT, N-3 and Kokoro preflight. Verdict precedence: PACK_HASH_MISMATCH, then any Kokoro status other
    than KOKORO_READY, then SRT_FINDINGS_HOLD (any SRT finding outside the N-3 class), then RERENDER_GO_FIX_N3 or
    RERENDER_GO. pins exists for fixture tests; the CLI always uses KOKORO_PINS."""
    pack = verify_pack(pack_dir)
    srt_path = os.path.join(safe_dir(pack_dir, "--pack-dir"), "v56_demo.en.srt")
    srt_text = read_text(srt_path, MAX_SRT_BYTES, "v56_demo.en.srt")
    try:
        cues = parse_srt(srt_text)
    except KitError as e:
        raise Unsafe("v56_demo.en.srt: %s" % e) from None
    findings = srt_findings(cues)
    n3 = n3_status(cues, findings)
    # Only the N-3 class (flash cue, orphan word split) may be fixed by the re-render; anything else blocks it.
    blocking = sorted({f["code"] for f in findings if f["code"] not in N3_CODES})
    kok = kokoro_check(kokoro_model_dir, pins=pins)
    if not pack["hashes_ok"]:
        verdict = "PACK_HASH_MISMATCH"
    elif kok["status"] != KOKORO_READY:
        verdict = kok["status"]
    elif blocking:
        verdict = "SRT_FINDINGS_HOLD"
    else:
        verdict = "RERENDER_GO_FIX_N3" if n3["status"] != "N3_CLOSED" else "RERENDER_GO"
    return {"schema": SCHEMA, "command": "verify-kokoro-plan", "verdict": verdict, "pack": pack,
            "srt": {"cues": len(cues), "findings": findings, "blocking_codes": blocking, "max_line": SRT_MAX_LINE,
                    "max_cps": SRT_MAX_CPS, "min_cue_ms": SRT_MIN_CUE_MS},
            "n3": n3, "kokoro": kok}


# ------------------------------------------------------------------------------------------- share pack

FACTS_LINE = {
    "en": "Offline kit: %s (103,183 B, SHA-256 %s). First load 42,704 B; full page 302,448 B." % (ZIP_NAME,
                                                                                              ZIP_SHA12),
    "ms": "Kit luar talian: %s (103,183 B, SHA-256 %s). Muatan pertama 42,704 B; halaman penuh 302,448 B." % (
        ZIP_NAME, ZIP_SHA12),
    "zh": ("\u79bb\u7ebf\u5957\u4ef6\uff1a%s\uff08103,183 B\uff0cSHA-256 %s\uff09\u3002"
           "\u9996\u6b21\u52a0\u8f7d 42,704 B\uff1b\u5b8c\u6574\u9875\u9762 302,448 B\u3002" % (ZIP_NAME, ZIP_SHA12)),
}
SHARE_COPY = {
    "en": {
        "language": "English",
        "poster_title": "Make adoption posters offline, on one phone",
        "poster_body": "AI Fur Good v5.6 is a free offline web page for rescue shelters. Open triage, tap Make "
                       "poster, choose a photo, download the PNG: three steps, no internet, no sign-up. Photos "
                       "stay on the device.",
        "whatsapp": "Shelter volunteers: AI Fur Good v5.6 makes adoption posters on a phone with no internet. "
                    "Page: %s . Offline kit: %s (103,183 B, SHA-256 %s); unzip it and open index.html. Demo "
                    "listings are [simulated]. Real-phone checks: NOT_YET_RUN." % (LIVE_URL, ZIP_NAME, ZIP_SHA12),
        "instagram": "Adoption posters without internet. AI Fur Good v5.6: open triage, tap Make poster, save a "
                     "PNG. Free, offline and private: photos never leave the phone. Link: %s . Demo listings are "
                     "[simulated]; shelter results are UNMEASURED_PENDING_PILOT. #adoptdontshop #Malaysia"
                     % LIVE_URL,
        "labels": ["[simulated]", "NOT_YET_RUN", "UNMEASURED_PENDING_PILOT"],
    },
    "ms": {
        "language": "Bahasa Melayu",
        "poster_title": "Buat poster pengambilan haiwan tanpa internet, dengan satu telefon",
        "poster_body": "AI Fur Good v5.6 ialah halaman web luar talian percuma untuk pusat perlindungan haiwan. "
                       "Buka triage, tekan Make poster, pilih foto, muat turun PNG: tiga langkah, tanpa internet, "
                       "tanpa pendaftaran. Foto kekal dalam peranti.",
        "whatsapp": "Sukarelawan pusat perlindungan: AI Fur Good v5.6 membuat poster pengambilan haiwan di telefon "
                    "tanpa internet. Halaman: %s . Kit luar talian: %s (103,183 B, SHA-256 %s); nyahzip dan buka "
                    "index.html. Senarai demo adalah [simulated]. Semakan telefon sebenar: NOT_YET_RUN." % (
                        LIVE_URL, ZIP_NAME, ZIP_SHA12),
        "instagram": "Poster pengambilan haiwan tanpa internet. AI Fur Good v5.6: buka triage, tekan Make poster, "
                     "simpan PNG. Percuma, luar talian dan peribadi: foto tidak meninggalkan telefon. Pautan: %s . "
                     "Senarai demo adalah [simulated]; hasil pusat perlindungan UNMEASURED_PENDING_PILOT. "
                     "#adoptdontshop #Malaysia" % LIVE_URL,
        "labels": ["[simulated]", "NOT_YET_RUN", "UNMEASURED_PENDING_PILOT", "NEEDS_NATIVE_REVIEW"],
    },
    "zh": {
        "language": "\u7b80\u4f53\u4e2d\u6587",
        "poster_title": "\u4e00\u90e8\u624b\u673a\uff0c\u79bb\u7ebf\u5236\u4f5c\u9886\u517b\u6d77\u62a5",
        "poster_body": ("AI Fur Good v5.6 \u662f\u4e00\u4e2a\u514d\u8d39\u7684\u79bb\u7ebf\u7f51\u9875\uff0c"
                        "\u4e13\u4e3a\u52a8\u7269\u6536\u5bb9\u6240\u8bbe\u8ba1\u3002\u6253\u5f00 triage\uff0c"
                        "\u70b9\u51fb Make poster\uff0c\u9009\u62e9\u7167\u7247\uff0c\u4e0b\u8f7d PNG\uff1a"
                        "\u4e09\u6b65\u5b8c\u6210\uff0c\u65e0\u9700\u7f51\u7edc\uff0c\u65e0\u9700\u6ce8\u518c\u3002"
                        "\u7167\u7247\u53ea\u4fdd\u5b58\u5728\u8bbe\u5907\u4e0a\u3002"),
        "whatsapp": ("\u6536\u5bb9\u6240\u5fd7\u613f\u8005\uff1aAI Fur Good v5.6 "
                     "\u53ef\u5728\u6ca1\u6709\u7f51\u7edc\u7684\u624b\u673a\u4e0a"
                     "\u5236\u4f5c\u9886\u517b\u6d77\u62a5\u3002"
                     "\u7f51\u9875\uff1a%s \u3002\u79bb\u7ebf\u5957\u4ef6\uff1a%s"
                     "\uff08103,183 B\uff0cSHA-256 %s\uff09\uff1b"
                     "\u89e3\u538b\u540e\u6253\u5f00 index.html\u3002"
                     "\u6f14\u793a\u5217\u8868\u5747\u4e3a [simulated]\u3002"
                     "\u771f\u673a\u68c0\u67e5\uff1aNOT_YET_RUN\u3002" % (LIVE_URL, ZIP_NAME, ZIP_SHA12)),
        "instagram": ("\u65e0\u9700\u7f51\u7edc\u7684\u9886\u517b\u6d77\u62a5\u3002AI Fur Good v5.6\uff1a"
                      "\u6253\u5f00 triage\uff0c\u70b9\u51fb Make poster\uff0c"
                      "\u4fdd\u5b58 PNG\u3002\u514d\u8d39\u3001\u79bb\u7ebf\u3001\u79c1\u5bc6\uff1a"
                      "\u7167\u7247\u4e0d\u4f1a\u79bb\u5f00\u624b\u673a\u3002\u94fe\u63a5\uff1a%s \u3002"
                      "\u6f14\u793a\u5217\u8868\u5747\u4e3a [simulated]\uff1b\u6536\u5bb9\u6240\u6548\u679c "
                      "UNMEASURED_PENDING_PILOT\u3002#adoptdontshop #Malaysia" % LIVE_URL),
        "labels": ["[simulated]", "NOT_YET_RUN", "UNMEASURED_PENDING_PILOT", "NEEDS_NATIVE_REVIEW"],
    },
}
SHARE_LANGS = ("en", "ms", "zh")
SHARE_FIELDS = ("poster_title", "poster_body", "poster_facts", "whatsapp", "instagram")


def share_pack():
    """The deterministic trilingual pack (a fresh dict on every call)."""
    langs = {}
    for k in SHARE_LANGS:
        c = SHARE_COPY[k]
        langs[k] = {"language": c["language"], "poster_title": c["poster_title"], "poster_body": c["poster_body"],
                    "poster_facts": FACTS_LINE[k], "whatsapp": c["whatsapp"], "instagram": c["instagram"],
                    "labels": list(c["labels"])}
    return {"schema": SCHEMA, "kind": "share-pack", "source_commit": K3_COMMIT, "live_url": LIVE_URL,
            "zip": {"name": ZIP_NAME, "bytes": ZIP_BYTES, "sha256": ZIP_SHA256},
            "page": {"first_load_bytes": FIRST_LOAD_BYTES, "full_page_bytes": FULL_PAGE_BYTES},
            "languages": langs,
            "notes": ["Listings in the app demo are [simulated].",
                      "Bahasa Melayu and Chinese copy: NEEDS_NATIVE_REVIEW.",
                      "No quoted endorsements, no shelter counts, no timings: none have been measured."]}


def _exact_eq(a, b):
    """a == b with identical builtin types at every level (no True for 1, no 103183.0 for 103183, no subclasses)."""
    if type(a) is not type(b):
        return False
    if type(a) is dict:
        # Key views compare as sets, so mixed-type keys ({1: .., 'name': ..}) are simply unequal, never a TypeError.
        return a.keys() == b.keys() and all(_exact_eq(a[k], b[k]) for k in a)
    if type(a) is list:
        return len(a) == len(b) and all(_exact_eq(x, y) for x, y in zip(a, b))
    return a == b


def _check_pack_shape(pack):
    """KitError unless pack is a plain JSON-safe dict (exact builtin types, str keys, finite floats, depth <= 32,
    <= 20,000 nodes) with a 'languages' dict holding a str-field dict for every language."""
    if type(pack) is not dict or type(pack.get("languages")) is not dict:
        raise KitError("share pack must be a dict with a 'languages' dict")
    stack, nodes = [(pack, 1)], 0
    while stack:
        x, d = stack.pop()
        nodes += 1
        if d > JSON_MAX_DEPTH or nodes > JSON_MAX_NODES:
            raise KitError("share pack deeper than %d or more than %d nodes" % (JSON_MAX_DEPTH, JSON_MAX_NODES))
        t = type(x)
        if t is dict:
            if not all(type(k) is str for k in x):
                raise KitError("share pack keys must be str")
            stack.extend((v, d + 1) for v in x.values())
        elif t is list:
            stack.extend((v, d + 1) for v in x)
        elif t is str:
            if len(x) > MAX_TEXT_BYTES:
                raise KitError("share pack string too long")
        elif t is float:
            if not math.isfinite(x):
                raise KitError("share pack number not finite")
        elif t is int:
            if x.bit_length() > MAX_INT_BITS:
                raise KitError("share pack integer longer than %d bits" % MAX_INT_BITS)
        elif t is not bool and x is not None:
            raise KitError("share pack value of unexpected type")
    for k in SHARE_LANGS:
        e = pack["languages"].get(k)
        if type(e) is not dict or not all(_is_str(e.get(f)) for f in SHARE_FIELDS) or \
                type(e.get("labels")) is not list or not all(_is_str(x) for x in e["labels"]):
            raise KitError("share pack language %s malformed" % k)


_PACK_META = (("schema", SCHEMA), ("kind", "share-pack"), ("source_commit", K3_COMMIT), ("live_url", LIVE_URL),
              ("zip", {"name": ZIP_NAME, "bytes": ZIP_BYTES, "sha256": ZIP_SHA256}),
              ("page", {"first_load_bytes": FIRST_LOAD_BYTES, "full_page_bytes": FULL_PAGE_BYTES}))
_PACK_KEYS = ("schema", "kind", "source_commit", "live_url", "zip", "page", "languages", "notes")
_ENTRY_KEYS = ("language", "labels") + SHARE_FIELDS


def _scan_copy(where, t):
    out = []
    for c in timing_claims(t):
        out.append("TIMING_CLAIM: %s %s" % (where, c))
    for c in testimonial_hits(t):
        out.append("TESTIMONIAL: %s %s" % (where, c))
    for c in shelter_count_claims(t):
        out.append("SHELTER_COUNT: %s %s" % (where, c))
    for c in url_findings(t):
        out.append("URL: %s %s" % (where, c))
    for kind, n in sorted(pii_hits(t).items()):
        if n:
            out.append("PII: %s %s=%d" % (where, kind, n))
    _, unknown, stale = byte_figures(t)
    out += ["FACT: %s unknown byte figure %s" % (where, u) for u in unknown + stale]
    return out


def share_pack_findings(pack):
    """Parity and safety findings for a share pack dict (empty list = SHARE_PACK_GO). The top-level metadata
    (schema, kind, source commit, live URL, ZIP, page sizes) must equal the pinned values exactly and every note
    is scanned like the copy."""
    if type(pack) is not dict or type(pack.get("languages")) is not dict:
        raise KitError("share pack must be a dict with a 'languages' dict")
    out = []
    if sorted(map(str, pack)) != sorted(_PACK_KEYS) or not all(type(k) is str for k in pack):
        out.append("META: top-level keys %s != %s" % (",".join(sorted(map(str, pack)))[:200], ",".join(
            sorted(_PACK_KEYS))))
    for key, want in _PACK_META:
        if not _exact_eq(pack.get(key), want):
            out.append("META: %s differs from the pinned value" % key)
    notes = pack.get("notes")
    if type(notes) is not list or not notes or len(notes) > 16 or not all(_is_str(x) and x.strip() for x in notes):
        out.append("META: notes malformed")
    else:
        for i, t in enumerate(notes):
            out += _scan_copy("notes[%d]" % i, t)
    langs = pack["languages"]
    if not all(type(k) is str for k in langs) or sorted(langs) != sorted(SHARE_LANGS):
        out.append("PARITY: languages %s != %s" % (",".join(sorted(map(str, langs)))[:200], ",".join(SHARE_LANGS)))
    for k in SHARE_LANGS:
        entry = langs.get(k)
        if type(entry) is not dict:
            out.append("PARITY: %s missing" % k)
            continue
        if entry.keys() != set(_ENTRY_KEYS) or not all(type(x) is str for x in entry):
            out.append("PARITY: %s keys %s != %s" % (k, ",".join(sorted(map(str, entry)))[:200],
                                                    ",".join(sorted(_ENTRY_KEYS))))
        if not _exact_eq(entry.get("language"), SHARE_COPY[k]["language"]):
            out.append("PARITY: %s.language differs from the pinned name" % k)
        for f in SHARE_FIELDS:
            if not _is_str(entry.get(f)) or not entry[f].strip():
                out.append("PARITY: %s.%s missing" % (k, f))
        labels = entry.get("labels")
        if type(labels) is not list or not all(_is_str(x) for x in labels):
            out.append("PARITY: %s.labels malformed" % k)
            labels = []
        elif not labels or len(set(labels)) != len(labels) or not set(labels) <= set(LABELS):
            # Only the 4 honesty labels, each at most once: a label cannot carry free text.
            out.append("LABEL: %s.labels must be distinct entries of %s" % (k, ", ".join(LABELS)))
        if k != "en" and "NEEDS_NATIVE_REVIEW" not in labels:
            out.append("LABEL: %s lacks NEEDS_NATIVE_REVIEW" % k)
        texts = {f: entry[f] for f in SHARE_FIELDS if _is_str(entry.get(f))}
        for f in ("poster_facts", "whatsapp"):
            for fact in ("103,183 B", ZIP_SHA12, ZIP_NAME):
                if not _has_fact(fact, texts.get(f, "")):
                    out.append("FACT: %s.%s lacks %s" % (k, f, fact))
        for f in ("whatsapp", "instagram"):
            t = texts.get(f, "")
            if LIVE_URL not in t:
                out.append("FACT: %s.%s lacks the live URL" % (k, f))
            if not has_token(t, "[simulated]"):
                out.append("LABEL: %s.%s lacks [simulated]" % (k, f))
        if len(texts.get("instagram", "")) > 2200:
            out.append("LENGTH: %s.instagram > 2200" % k)
        for f, t in sorted(texts.items()):
            out += _scan_copy("%s.%s" % (k, f), t)
    return out


def share_pack_md(pack):
    """The Markdown rendering of a share pack (KitError unless the pack has the share_pack() shape)."""
    _check_pack_shape(pack)
    names = {"en": "English", "ms": "Bahasa Melayu (NEEDS_NATIVE_REVIEW)", "zh": "Simplified Chinese "
                                                                               "(NEEDS_NATIVE_REVIEW)"}
    lines = ["# AI Fur Good v5.6 share pack (Malaysia, EN / BM / ZH)", "",
             "Source commit `%s`. Live page: %s . Offline kit `%s` (%s B, SHA-256 `%s`)." % (
                 K3_COMMIT, LIVE_URL, ZIP_NAME, "{:,}".format(ZIP_BYTES), ZIP_SHA12),
             "Copy only: no quoted endorsements, no shelter counts, no timings. Demo listings are [simulated].", ""]
    for k in SHARE_LANGS:
        e = pack["languages"][k]
        lines += ["## %s" % names[k], "", "Labels: %s" % ", ".join(e["labels"]), "", "### Poster", "",
                  "**%s**" % e["poster_title"], "", e["poster_body"], "", e["poster_facts"], "",
                  "### WhatsApp", "", e["whatsapp"], "", "### Instagram", "", e["instagram"], ""]
    return "\n".join(lines)


def _git_marker_above(path):
    cur = path
    while True:
        if os.path.lexists(os.path.join(cur, ".git")):
            return True
        nxt = os.path.dirname(cur)
        if nxt == cur:
            return False
        cur = nxt


def prepare_out_dir(path):
    """New or empty real directory, absolute, symlink-free, writable, outside every git checkout or worktree."""
    p = _check_abs(path, "--out-dir")
    if p == "/":
        raise Unsafe("--out-dir must not be the root directory")
    _no_symlink_prefixes(p, "--out-dir")
    parent = os.path.dirname(p)
    if _git_marker_above(parent):
        raise Unsafe("--out-dir must not lie inside a git checkout or worktree")
    if os.path.lexists(p):
        _exact_names(parent, (os.path.basename(p),), "--out-dir")
        st = os.lstat(p)
        if stat.S_ISLNK(st.st_mode) or not stat.S_ISDIR(st.st_mode):
            raise Unsafe("--out-dir exists and is not a real directory")
        if os.path.lexists(os.path.join(p, ".git")):
            raise Unsafe("--out-dir is a git checkout")
        try:
            if os.listdir(p):
                raise Unsafe("--out-dir exists and is not empty")
        except OSError:
            raise Unsafe("--out-dir cannot be listed") from None
        if not os.access(p, os.W_OK | os.X_OK):
            raise Unsafe("--out-dir is not writable")
    else:
        if not os.access(parent, os.W_OK | os.X_OK):
            raise Unsafe("--out-dir parent is not writable")
        try:
            os.mkdir(p, 0o755)
        except OSError:
            raise Unsafe("--out-dir cannot be created") from None
    return p


def _write_new(path, data):
    try:
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0), 0o644)
    except OSError:
        raise Unsafe("cannot create %s" % os.path.basename(path)) from None
    with os.fdopen(fd, "wb") as f:
        f.write(data)


def share_pack_bytes(pack):
    """{file name: bytes} for the JSON, Markdown and SHA256SUMS files (KitError unless the pack has the share_pack()
    shape and only JSON-safe values)."""
    _check_pack_shape(pack)
    j = (json.dumps(pack, ensure_ascii=True, sort_keys=True, indent=1, allow_nan=False) + "\n").encode("ascii")
    m = (share_pack_md(pack) + "\n").encode("utf-8")
    sums = "".join("%s  %s\n" % (hashlib.sha256(b).hexdigest(), n) for n, b in
                   (("v56_share_pack.json", j), ("v56_share_pack.md", m))).encode("ascii")
    return {"v56_share_pack.json": j, "v56_share_pack.md": m, "SHA256SUMS": sums}


def emit_share_pack(out_dir, ids=None):
    pack = share_pack()
    findings = share_pack_findings(pack)
    blobs = share_pack_bytes(pack)
    md = blobs["v56_share_pack.md"].decode("utf-8")
    findings += ["MD: %s" % f for f in (timing_claims(md) + testimonial_hits(md) + shelter_count_claims(md) +
                                         url_findings(md) + byte_figures(md)[1] + byte_figures(md)[2])]
    findings += ["MD: PII %s" % k for k, v in sorted(pii_hits(md).items()) if v]
    if ids is not None:
        for name, b in sorted(blobs.items()):
            h = id_hits(b.decode("utf-8"), ids)
            if h["cs"] or h["ci"] or h["nfkc"]:
                findings.append("TRAIN_ID: %s" % name)
    if findings:
        return {"schema": SCHEMA, "command": "emit-share-pack", "status": "SHARE_PACK_HOLD", "findings": findings,
                "written": []}
    d = prepare_out_dir(out_dir)
    for name in ("v56_share_pack.json", "v56_share_pack.md", "SHA256SUMS"):
        _write_new(os.path.join(d, name), blobs[name])
    return {"schema": SCHEMA, "command": "emit-share-pack", "status": "SHARE_PACK_GO", "findings": [],
            "train_ids_checked": ids["n"] if ids is not None else 0,
            "written": [{"name": n, "bytes": len(blobs[n]), "sha12": hashlib.sha256(blobs[n]).hexdigest()[:12]}
                        for n in ("v56_share_pack.json", "v56_share_pack.md", "SHA256SUMS")]}


# ------------------------------------------------------------------------------------------- train IDs

def load_train_ids(path):
    """{'cs': {len: set}, 'ci': {len: set}, 'n': count} from train.csv (RescuerID + PetID, 5,595 + 14,993).
    Streamed row by row from an O_NOFOLLOW descriptor (size-capped first), so memory stays near the ID sets."""
    f = _open_regular(safe_file(path, "--train-csv"), "--train-csv")
    resc, pets = set(), set()
    with io.TextIOWrapper(f, encoding="utf-8", newline="") as t:
        if os.fstat(t.fileno()).st_size > MAX_CSV_BYTES:
            raise Unsafe("--train-csv is larger than %d B" % MAX_CSV_BYTES)
        csv.field_size_limit(1048576)
        try:
            for r in csv.DictReader(t):
                rid, pid = r.get("RescuerID"), r.get("PetID")
                if not _is_str(rid) or not _is_str(pid):
                    raise Unsafe("--train-csv: RescuerID/PetID missing")
                resc.add(rid.strip())
                pets.add(pid.strip())
        except (csv.Error, UnicodeDecodeError):
            raise Unsafe("--train-csv is not valid UTF-8 CSV") from None
    resc.discard("")
    pets.discard("")
    if (len(resc), len(pets)) != TRAIN_ID_COUNTS:
        raise Unsafe("--train-csv: unexpected ID counts")
    cs, ci = {}, {}
    for i in resc | pets:
        cs.setdefault(len(i), set()).add(i)
        ci.setdefault(len(i.casefold()), set()).add(i.casefold())
    return {"cs": cs, "ci": ci, "n": len(resc | pets)}


def _prefix_filter(by_len):
    """(m, set of the first m characters of every ID) with m the shortest ID length; (0, empty) for no IDs."""
    if not by_len:
        return 0, frozenset()
    m = min(by_len)
    return m, frozenset(i[:m] for group in by_len.values() for i in group)


def _candidates(text, m, prefixes):
    """Positions whose m-character window starts some ID: one pass where the slice and the set lookup run in C (map
    over slice objects), so an ID-free text costs one m-window scan however many ID lengths there are."""
    size = len(text)
    if not prefixes or size < m:
        return []
    return list(itertools.compress(range(size - m + 1), map(prefixes.__contains__, map(
        text.__getitem__, map(slice, range(size - m + 1), range(m, size + 1))))))


def _count_at(text, by_len, positions):
    n = 0
    for i in positions:
        for ln, group in by_len.items():
            if text[i:i + ln] in group:
                n += 1
    return n


def _windows(text, by_len):
    """Count of (position, length) windows of text that are IDs."""
    return _count_at(text, by_len, _candidates(text, *_prefix_filter(by_len)))


def _check_id_table(ids):
    """KitError unless ids is a {'cs', 'ci', 'n'} table of exact types whose every case-sensitive ID casefolds to a
    listed casefolded ID (load_train_ids builds it so); that makes every case-sensitive hit a casefolded hit."""
    if type(ids) is not dict or type(ids.get("cs")) is not dict or type(ids.get("ci")) is not dict or \
            not _is_int(ids.get("n")) or ids["n"] < 0:
        raise KitError("train-ID table malformed")
    for k in ("cs", "ci"):
        for ln, group in ids[k].items():
            if not _is_int(ln) or ln < 1 or type(group) not in (set, frozenset) or \
                    not all(_is_str(i) and len(i) == ln for i in group):
                raise KitError("train-ID table malformed")
    ci = ids["ci"]
    for group in ids["cs"].values():
        for i in group:
            f = i.casefold()
            if f not in ci.get(len(f), ()):
                raise KitError("train-ID table malformed: a case-sensitive ID has no casefolded entry")


def id_hits(text, ids):
    """Train-ID window hits: case-sensitive, casefolded, and casefolded on the claim view (zero-width characters and
    combining marks deleted, chunked NFKC capped at MAX_VIEW_CHARS, then the claim table again, as claim_view).
    ASCII text may hold up to MAX_TEXT_BYTES characters and takes one prefix-filtered pass: the case-sensitive IDs
    are checked only where a casefolded ID starts, and the NFKC count is the casefolded count (the claim table and
    NFKC leave ASCII unchanged). Non-ASCII text is capped at MAX_VIEW_CHARS characters (like a writeup body); its
    case-sensitive pass runs only when the casefolded count is not 0 (str.casefold maps each character on its own,
    so a case-sensitive hit is always a casefolded hit)."""
    _need_str(text, "text")
    if len(text) > MAX_TEXT_BYTES:
        raise KitError("text exceeds %d characters" % MAX_TEXT_BYTES)
    _check_id_table(ids)
    m, prefixes = _prefix_filter(ids["ci"])
    if text.isascii():
        low = text.casefold()
        pos = _candidates(low, m, prefixes)
        ci = _count_at(low, ids["ci"], pos)
        return {"cs": _count_at(text, ids["cs"], pos), "ci": ci, "nfkc": ci}
    if len(text) > MAX_VIEW_CHARS:
        raise KitError("non-ASCII text exceeds %d characters" % MAX_VIEW_CHARS)
    view = _nfkc_capped(text.translate(_CLAIM_TABLE), MAX_VIEW_CHARS).translate(_CLAIM_TABLE).casefold()
    low = text.casefold()
    if len(low) > MAX_VIEW_CHARS or len(view) > MAX_VIEW_CHARS:
        raise KitError("casefolded text exceeds %d characters" % MAX_VIEW_CHARS)
    ci = _count_at(low, ids["ci"], _candidates(low, m, prefixes))
    return {"cs": _windows(text, ids["cs"]) if ci else 0, "ci": ci,
            "nfkc": _count_at(view, ids["ci"], _candidates(view, m, prefixes))}


# ------------------------------------------------------------------------------------------- matrix

BASE_WRITEUP = (
    "v5.6 opens with a first load of 42,704 B and a full page of 302,448 B. The offline shelter kit %s is "
    "103,183 B (SHA-256 %s). Listings are [simulated]. Real-phone checks are NOT_YET_RUN. Shelter outcomes are "
    "UNMEASURED_PENDING_PILOT. Bahasa Malaysia and Chinese copy: NEEDS_NATIVE_REVIEW. Live page: %s ."
    % (ZIP_NAME, ZIP_SHA12, LIVE_URL))
BASE_SRT_CUES = (
    (31, 160000, 163500, ["BM/ZH: NEEDS_NATIVE_REVIEW"]),
    (32, 163500, 168687, ["Phone timings and shelter results are not", "measured yet. We report none until a pilot"]),
    (33, 168687, 169000, ["runs."]),
    (34, 169000, 171500, ["NOT_YET_RUN | UNMEASURED_PENDING_PILOT"]),
)


def _srt_text(cues):
    def ts(ms):
        return "%02d:%02d:%02d,%03d" % (ms // 3600000, ms // 60000 % 60, ms // 1000 % 60, ms % 1000)
    return "\n\n".join("%d\n%s --> %s\n%s" % (i, ts(s), ts(e), "\n".join(lines)) for i, s, e, lines in cues) + "\n"


def _renumber(cues):
    return [(n, s, e, l) for n, (_, s, e, l) in enumerate(cues, 1)]


def _srt_case(cues):
    parsed = parse_srt(_srt_text(_renumber(cues)))
    f = srt_findings(parsed)
    return sorted({x["code"] for x in f})


def _tmp_base():
    return "/private/tmp" if os.path.isdir("/private/tmp") else tempfile.gettempdir()


def _refused(fn, arg):
    try:
        fn(arg)
    except KitError:
        return True
    return False


def simulate_kit_matrix():
    cases = []

    def add(group, name, got, want):
        cases.append({"group": group, "case": name, "got": got, "want": want, "ok": got == want})

    work = tempfile.mkdtemp(prefix="i722.", dir=_tmp_base())
    try:
        add("kokoro", "no_model_dir", kokoro_check(None)["status"], KOKORO_MISSING)
        empty = os.path.join(work, "empty")
        os.mkdir(empty)
        add("kokoro", "empty_model_dir", kokoro_check(empty)["status"], KOKORO_MISSING)
        bad = os.path.join(work, "corrupt")
        os.mkdir(bad)
        for name, _ in KOKORO_PINS:
            _write_new(os.path.join(bad, name), b"not a kokoro weight\n")
        add("kokoro", "corrupt_weights", kokoro_check(bad)["status"], "KOKORO_CORRUPT")
        big = os.path.join(work, "oversized")
        os.mkdir(big)
        for name, _ in KOKORO_PINS:
            _write_new(os.path.join(big, name), b"")
            os.truncate(os.path.join(big, name), KOKORO_MAX_BYTES + 1)
        add("kokoro", "oversized_sparse_weights", kokoro_check(big)["status"], "KOKORO_OVERSIZED")
        half = os.path.join(work, "half")
        os.mkdir(half)
        _write_new(os.path.join(half, KOKORO_PINS[0][0]), b"x")
        add("kokoro", "one_weight_absent", kokoro_check(half)["status"], "KOKORO_CORRUPT")
        link = os.path.join(work, "symlinked")
        os.mkdir(link)
        for name, _ in KOKORO_PINS:
            os.symlink(os.path.join(bad, name), os.path.join(link, name))
        add("kokoro", "symlinked_weights", kokoro_check(link)["status"], "KOKORO_UNSAFE")
        dirs = os.path.join(work, "dirs")
        os.mkdir(dirs)
        for name, _ in KOKORO_PINS:
            os.mkdir(os.path.join(dirs, name))
        add("kokoro", "weights_are_directories", kokoro_check(dirs)["status"], "KOKORO_UNSAFE")
        fix = os.path.join(work, "fixture_ready")
        os.mkdir(fix)
        pins = []
        for name, _ in KOKORO_PINS:
            data = ("fixture weight %s\n" % name).encode("ascii")
            _write_new(os.path.join(fix, name), data)
            pins.append((name, hashlib.sha256(data).hexdigest()))
        add("kokoro", "fixture_pins_ready", kokoro_check(fix, pins=tuple(pins))["status"], KOKORO_READY)
        add("kokoro", "small_cap_oversized", kokoro_check(fix, pins=tuple(pins), cap=8)["status"],
            "KOKORO_OVERSIZED")
        mixed = os.path.join(work, "symlink_and_absent")
        os.mkdir(mixed)
        os.symlink(os.path.join(bad, KOKORO_PINS[0][0]), os.path.join(mixed, KOKORO_PINS[0][0]))
        add("kokoro", "symlink_plus_absent", kokoro_check(mixed)["status"], "KOKORO_UNSAFE")
    finally:
        shutil.rmtree(work)

    base = list(BASE_SRT_CUES)
    add("srt", "cue33_n3_present", _srt_case(base), ["SRT_FLASH_CUE", "SRT_ORPHAN_WORD_SPLIT"])
    parsed = parse_srt(_srt_text(BASE_SRT_CUES))
    add("srt", "cue33_n3_status", n3_status(parsed, srt_findings(parsed))["status"], "N3_OPEN_DEFERRED")
    fixed = [base[0], (32, 163500, 166500, ["Phone timings and shelter results are not", "measured yet."]),
             (33, 166500, 169000, ["We report none until a pilot runs."]), base[3]]
    pf = parse_srt(_srt_text(fixed))
    add("srt", "cue33_rebalanced", [_srt_case(fixed), n3_status(pf, srt_findings(pf))["status"]], [[], "N3_CLOSED"])
    add("srt", "non_monotonic", _srt_case([base[0], (32, 163000, 168687, base[1][3])] + base[2:]),
        ["SRT_FLASH_CUE", "SRT_NON_MONOTONIC", "SRT_ORPHAN_WORD_SPLIT"])
    add("srt", "empty_text", _srt_case([base[0], (32, 163500, 168687, [" "])]), ["SRT_EMPTY_CUE"])
    add("srt", "line_too_long", _srt_case([(1, 0, 4000, ["x" * 43])]), ["SRT_LINE_TOO_LONG"])
    add("srt", "three_lines", _srt_case([(1, 0, 4000, ["a", "b", "c"])]), ["SRT_TOO_MANY_LINES"])
    add("srt", "cps_high", _srt_case([(1, 0, 1000, ["a" * 30])]), ["SRT_CPS_HIGH"])
    add("srt", "timing_claim_cue", _srt_case([(1, 0, 4000, ["It renders in 12\u2013seconds."])]),
        ["SRT_TIMING_CLAIM"])
    add("srt", "zero_duration", _srt_case([(1, 4000, 4000, ["word here"])]), ["SRT_NON_POSITIVE_DURATION"])

    def wcodes(text):
        return sorted({f.split(":")[0] for f in check_writeup_text(text)["findings"]})

    add("writeup", "baseline", check_writeup_text(BASE_WRITEUP)["status"], "WRITEUP_GO")
    add("writeup", "over_1500_words", wcodes(BASE_WRITEUP + " word" * 1500), ["WORD_LIMIT"])
    for lab in LABELS:
        add("writeup", "missing_label_%s" % lab.strip("[]"), wcodes(BASE_WRITEUP.replace(lab, "label")),
            ["MISSING_LABEL"])
    add("writeup", "stale_first_load", wcodes(BASE_WRITEUP.replace("42,704 B", "42,658 B")),
        ["MISSING_FACT", "STALE_FACT"])
    add("writeup", "unknown_byte_figure", wcodes(BASE_WRITEUP + " Cache 99,999 B."), ["UNKNOWN_BYTE_FIGURE"])
    obfuscated = ("12 seconds", "12\u2013seconds", "12\u2212s", "1e3 ms", "1.5E2 s", "12\u200bms", "12 s\u0301",
                  "1\u03012 seconds", "\uff11\uff12 seconds", "12\u2009min", "0:42", "12 \u33b3", "3 hours",
                  "12 m\u0301s")
    for i, t in enumerate(obfuscated):
        add("writeup", "timing_claim_%02d" % i, wcodes(BASE_WRITEUP + " Poster ready in " + t + "."),
            ["TIMING_CLAIM"])
    for i, t in enumerate(("A volunteer told us it works.", "\u201cI loved it!\u201d said the shelter.",
                           "Rated it 5 stars.", "A real game\u2010changer.")):
        add("writeup", "testimonial_%02d" % i, wcodes(BASE_WRITEUP + " " + t), ["TESTIMONIAL"])
    for i, t in enumerate(("Used by 14 shelters.", "Already 120 adoptions.", "Three shelters use it.",
                           "Over 1,200+ volunteers.")):
        add("writeup", "shelter_count_%02d" % i, wcodes(BASE_WRITEUP + " " + t), ["SHELTER_COUNT"])
    for i, t in enumerate(("See https://luohu-arch.github.io/petfinder-ai-fur-good/v56/?utm_source=x .",
                           "See https://user@luohu-arch.github.io/petfinder-ai-fur-good/v56/ .",
                           "See https://example.org/kit .")):
        add("writeup", "url_%02d" % i, wcodes(BASE_WRITEUP + " " + t), ["PII", "URL"] if "@" in t else ["URL"])
    add("writeup", "email_pii", wcodes(BASE_WRITEUP + " Mail a.b@c.example.org."), ["PII"])
    # Delta-1 (R0 I-4, N-3): scanner bypasses found by the blind review.
    for i, (t, want) in enumerate((
            (" \u7f51\u9875https://evil.example/track?utm_source=x .", ["URL"]),
            (" xhttps://evil.example/a .", ["URL"]),
            (" A volunteer told\nus it works.", ["TESTIMONIAL"]),
            (" A volunteer told  us it works.", ["TESTIMONIAL"]),
            (" Rated 5\nstars.", ["TESTIMONIAL"]),
            (" Used by 14\nshelters.", ["SHELTER_COUNT"]),
            (" Used by three\nrescues.", ["SHELTER_COUNT"]),
            (" Used by 14\u2013shelters.", ["SHELTER_COUNT"]),
            (" Used by seventeen shelters.", ["SHELTER_COUNT"]),
            (" Call +6012\u2013345\u20136789.", ["PII"]),
            (" Mail a\u200b@b.example.org.", ["PII"]),
            (" Mail a\uff20b.example.org.", ["PII"]),
            (" First load 42,658 bytes.", ["STALE_FACT"]),
            (" First load 42,658  B.", ["STALE_FACT"]),
            (" Cache 99,999 bytes.", ["UNKNOWN_BYTE_FIGURE"]),
            (" Ready in three seconds.", ["TIMING_CLAIM"]),
            (" Ready in 12\u2e3bs.", ["TIMING_CLAIM"]),
            (" Ready in 12\u3164seconds.", ["TIMING_CLAIM"]),
            (" Ready in 12\u0903 s.", ["TIMING_CLAIM"]),
            (" At 120\u223600.", ["TIMING_CLAIM"]))):
        add("writeup", "delta1_bypass_%02d" % i, wcodes(BASE_WRITEUP + t), want)
    add("writeup", "delta1_sha_suffix", wcodes(BASE_WRITEUP.replace(ZIP_SHA12, ZIP_SHA12 + "deadbeef")),
        ["MISSING_FACT"])
    add("writeup", "delta1_label_affix", wcodes(BASE_WRITEUP.replace("NOT_YET_RUN", "XNOT_YET_RUNX")),
        ["MISSING_LABEL"])
    add("writeup", "delta1_fdfa_expansion", _refused(check_writeup_text, "\ufdfa" * 58000), True)
    add("json", "delta1_duplicate_key", _refused(strict_json_loads, b'{"verdict":"HOLD","verdict":"GO"}'), True)
    # Delta-2 (D1-I-1, D1-I-2, D1-N-1, D1-N-2): byte figures after 64 known ones, hyphenated units, collapsed
    # spelled-out timings, 65 allowed URLs, under-cap NFKC expansion now refused.
    add("writeup", "delta2_known64_then_stale",
        wcodes(BASE_WRITEUP + " 28 B" * 64 + " First load 42,658 B. Cache 99,999 bytes."),
        ["STALE_FACT", "UNKNOWN_BYTE_FIGURE"])
    add("writeup", "delta2_hyphen_bytes", wcodes(BASE_WRITEUP + " First load 42,658-bytes. Cache 99,999-byte."),
        ["STALE_FACT", "UNKNOWN_BYTE_FIGURE"])
    add("writeup", "delta2_half_a_minute", [timing_claims("Ready in half  a minute."),
                                            timing_claims("Ready in half\n\na minute.")],
        [["half a minute"], ["half a minute"]])
    add("writeup", "delta2_65_live_urls", url_findings((LIVE_URL + " ") * 65), [])
    add("writeup", "delta2_fdfa_mix_refused",
        _refused(check_writeup_text, "\ufdfa" * 4000 + "1,000 three a@b +6012-345 " * 2270), True)

    pack = share_pack()
    add("share", "parity_go", share_pack_findings(pack), [])
    p = share_pack()
    del p["languages"]["ms"]
    add("share", "drop_bm", sorted({f.split(":")[0] for f in share_pack_findings(p)}), ["PARITY"])
    p = share_pack()
    p["languages"]["zh"]["whatsapp"] = p["languages"]["zh"]["whatsapp"].replace("103,183 B", "")
    add("share", "zh_missing_fact", sorted({f.split(":")[0] for f in share_pack_findings(p)}), ["FACT"])
    p = share_pack()
    p["languages"]["zh"]["labels"] = ["[simulated]"]
    add("share", "zh_missing_native_review", sorted({f.split(":")[0] for f in share_pack_findings(p)}), ["LABEL"])
    p = share_pack()
    p["languages"]["en"]["instagram"] += " https://luohu-arch.github.io/x?utm_source=ig"
    add("share", "tracking_url", sorted({f.split(":")[0] for f in share_pack_findings(p)}), ["URL"])
    p = share_pack()
    p["languages"]["ms"]["poster_body"] += " Sukarelawan said the shelter loved it."
    add("share", "testimonial", sorted({f.split(":")[0] for f in share_pack_findings(p)}), ["TESTIMONIAL"])
    p = share_pack()
    p["languages"]["en"]["poster_body"] += " Ready in 30 seconds."
    add("share", "timing_claim", sorted({f.split(":")[0] for f in share_pack_findings(p)}), ["TIMING_CLAIM"])
    p = share_pack()
    p["languages"]["zh"]["whatsapp"] += " \u7f51\u9875https://evil.example/x"
    add("share", "zh_cjk_glued_url", sorted({f.split(":")[0] for f in share_pack_findings(p)}), ["URL"])
    for key, val in (("live_url", "https://evil.example/"), ("zip", {"name": ZIP_NAME, "bytes": 999999,
                                                                      "sha256": ZIP_SHA256}),
                     ("notes", ["A volunteer told us 14 shelters loved it in 3 seconds."])):
        p = share_pack()
        p[key] = val
        add("share", "meta_%s" % key, sorted({f.split(":")[0] for f in share_pack_findings(p)}),
            ["META"] if key != "notes" else ["SHELTER_COUNT", "TESTIMONIAL", "TIMING_CLAIM"])
    add("share", "md_refuses_subclass", _refused(share_pack_md, type("D", (dict,), {})(share_pack())), True)
    # Delta-2 (D1-I-1, D1-I-3): share-pack smuggling and mixed-type keys.
    p = share_pack()
    p["notes"] = ["Known: " + "28 B " * 64 + "42,658 B 99,999 bytes"]
    add("share", "delta2_notes_known64_then_stale", sorted({f.split(":")[0] for f in share_pack_findings(p)}),
        ["FACT"])
    add("share", "delta2_mixed_language_keys",
        sorted({f.split(":")[0] for f in share_pack_findings(dict(share_pack(), languages={1: {}, "en": {}}))}),
        ["FACT", "LABEL", "PARITY"])
    add("share", "delta2_mixed_zip_keys",
        sorted({f.split(":")[0] for f in share_pack_findings(dict(share_pack(), zip={1: "a", "name": "b"}))}),
        ["META"])
    add("share", "delta2_huge_int_refused", _refused(share_pack_bytes, dict(share_pack(), extra=10 ** 5000)), True)
    for name, mutate in (("language", lambda e: e.update(language="Klingon")),
                         ("extra_key", lambda e: e.update(evil_extra="x")),
                         ("label_text", lambda e: e["labels"].append("5 stars https://evil.example/ 3 seconds")),
                         ("glued_simulated", lambda e: e.update(
                             whatsapp=e["whatsapp"].replace("[simulated]", "X[simulated]X")))):
        p = share_pack()
        mutate(p["languages"]["en"])
        add("share", "delta2_entry_%s" % name, bool(share_pack_findings(p)), True)
    keys = [sorted(share_pack()["languages"][k]) for k in SHARE_LANGS]
    add("share", "key_parity", keys[0] == keys[1] == keys[2], True)
    blobs = share_pack_bytes(share_pack())
    add("share", "deterministic_bytes", blobs == share_pack_bytes(share_pack()), True)

    body = json.dumps(cases, sort_keys=True, ensure_ascii=True, separators=(",", ":"))
    passed = sum(1 for c in cases if c["ok"])
    return {"schema": SCHEMA, "command": "simulate-kit-matrix", "cases": len(cases), "passed": passed,
            "failed": [c["case"] for c in cases if not c["ok"]],
            "share_pack_sha12": {n: hashlib.sha256(b).hexdigest()[:12] for n, b in sorted(blobs.items())},
            "digest": hashlib.sha256(body.encode("ascii")).hexdigest(),
            "status": "MATRIX_GO" if passed == len(cases) else "MATRIX_HOLD"}


# ------------------------------------------------------------------------------------------- redos bench

def _bench_probes():
    k = 1024
    marks = "".join(chr(c) for c in (0x301, 0x316, 0x334, 0x345, 0x5b0, 0x302, 0x323, 0x20dd))
    mix = "1,000 three a@b +6012-345 "
    ids = _bench_ids()
    return (
        ("timing_plus_run_64k", check_writeup_text, "1" + "+" * (64 * k - 1)),
        ("timing_dash_unicode_64k", check_writeup_text, "1 " + "\u2013" * (64 * k - 2)),
        ("timing_digit_flood_64k", check_writeup_text, "1" * (64 * k)),
        ("timing_digit_flood_256k_reject", check_writeup_text, "1" * (255 * k)),
        ("timing_dot_chain_64k", check_writeup_text, "1." * (32 * k)),
        ("exponent_flood_64k", check_writeup_text, "1e" * (32 * k)),
        ("exponent_sign_chain_64k", check_writeup_text, "1e+" * 21845 + "s"),
        ("combining_acute_flood_64k", check_writeup_text, "1" + "\u0301" * (64 * k - 2) + "s"),
        ("diverse_marks_flood_64k", check_writeup_text, "1" + marks * (8 * k - 1) + " s"),
        ("zw_mark_dash_mix_64k", check_writeup_text, ("1\u200b\u0301\u2013" * (16 * k - 1)) + "s"),
        ("fullwidth_digit_flood_64k", check_writeup_text, "\uff11" * (64 * k - 2) + " s"),
        ("clock_colon_flood_64k", check_writeup_text, "1:" * (32 * k)),
        ("testimonial_near_miss_64k", check_writeup_text, "told u" * (10 * k) + "\"i" * (2 * k)),
        ("count_comma_flood_64k", check_writeup_text, "1," * (31 * k) + " shelters"),
        ("count_space_flood_64k", check_writeup_text, "1 " * (32 * k)),
        ("count_word_near_miss_64k", check_writeup_text, "three shelte" * 5461),
        ("byte_figure_flood_64k", check_writeup_text, "1,000" * (12 * k) + " B"),
        ("url_userinfo_flood_64k", check_writeup_text, "http://" + "a@" * (31 * k)),
        ("url_scheme_chain_64k", check_writeup_text, "http://" * (9 * k)),
        ("email_near_miss_64k", check_writeup_text, "a@b" * (21 * k)),
        ("label_near_miss_64k", check_writeup_text, "NOT_YET_RU " * 5957),
        ("cjk_nfkc_flood_64k", check_writeup_text, "\u6d4b\uff08" * (32 * k)),
        ("phone_digit_flood_64k", check_writeup_text, "+60" + "1-" * (32 * k - 2)),
        ("writeup_markers_256k_reject", check_writeup_text,
         WRITEUP_BEGIN + "word " * (50 * k) + WRITEUP_END),
        ("srt_cue_flood_64k", lambda t: srt_findings(parse_srt(t)),
         ("1\n00:00:00,000 --> 00:00:01,000\n" + "x" * 50 + "\n" + "y" * 50 + "\n\n") * 485),
        ("srt_over_cap_256k", parse_srt, "1\n00:00:00,000 --> 00:00:01,000\nx\n\n" * (7 * k)),
        ("srt_timestamp_near_miss_64k", parse_srt, "1\n" + "00:00:00,000 -->" * 4000),
        ("srt_findings_marks_64k", lambda t: srt_findings(parse_srt(t)),
         "1\n00:00:00,000 --> 00:00:09,000\n" + "1" + "\u0301" * (60 * k) + "s\n"),
        ("json_nesting_256k", strict_json_loads, b"[" * (256 * k)),
        ("json_unclosed_string_256k", strict_json_loads, b"\"" + b"a" * (255 * k)),
        ("json_escaped_quote_flood_256k", strict_json_loads, b"\"" + b"\\\"" * (127 * k)),
        ("json_digit_flood_256k", strict_json_loads, b"1" * (255 * k)),
        ("json_exponent_flood_256k", strict_json_loads, b"1e" + b"9" * (255 * k)),
        ("json_wide_list_64k", strict_json_loads, b"[" + b"0," * (30 * k) + b"0]"),
        # Delta-1 (R0 I-1): NFKC expansion (U+FDFA is 18 characters after NFKC) and dense ASCII claims.
        ("nfkc_fdfa_expand_58k", check_writeup_text, "\ufdfa" * 58000),
        ("claim_view_fdfa_255k", claim_view, "\ufdfa" * 261120),
        ("timing_ascii_dense_255k", timing_claims, "1 s " * 64512),
        ("srt_nfkc_fdfa_21500", lambda t: srt_findings(parse_srt(t)),
         "1\n00:00:00,000 --> 00:00:09,000\n" + "\ufdfa" * 21500 + "\n"),
        ("writeup_255k_outer_63k_inner", check_writeup_text,
         "x " * (96 * k) + WRITEUP_BEGIN + BASE_WRITEUP + " " + "\ufdfa" * (63 * k - len(BASE_WRITEUP) - 1) +
         WRITEUP_END),
        ("writeup_255k_outer_63k_inner_ascii", check_writeup_text,
         "x " * (96 * k) + WRITEUP_BEGIN + BASE_WRITEUP + " 1 s" * ((63 * k - len(BASE_WRITEUP)) // 4) +
         WRITEUP_END),
        ("nfkc_fdfa_63k", check_writeup_text, "\ufdfa" * (63 * k)),
        ("nfkc_2493_12dot_63k", check_writeup_text, "\u2493" * (63 * k)),
        ("nfkc_fb03_ligature_63k", check_writeup_text, "\ufb03" * (63 * k)),
        ("nfkc_2493_33b3_timing_63k", check_writeup_text, "\u2493\u33b3" * (31 * k)),
        ("dense_byte_figures_63k", check_writeup_text, "1,000 B " * (8 * k - 8)),
        ("dense_timing_63k", check_writeup_text, "1 s " * (16 * k - 16)),
        ("dense_word_timing_63k", check_writeup_text, "three seconds " * 4600),
        ("dense_counts_63k", check_writeup_text, "14\nshelters " * 5400),
        ("dense_urls_63k", check_writeup_text, "\u7f51https://e.x/a " * 3900),
        ("dense_pii_63k", check_writeup_text, "a\u200b@b.example.org " * 3300),
        ("json_duplicate_key_last_64k", strict_json_loads,
         b"{" + b",".join(b"\"k%05d\":0" % i for i in range(7000)) + b",\"k00000\":1}"),
        # Delta-2 (D1-I-1, D1-I-2, D1-N-2): under-cap U+FDFA plus dense mixed ASCII claims, 64 known byte figures
        # never ending the scan, 64+ allowed URLs, and id_hits on 64 KiB / 128 KiB ASCII with a 20,588-ID table.
        ("writeup_fdfa4000_mix58k_reject", check_writeup_text, "\ufdfa" * 4000 + mix * 2270),
        ("writeup_fdfa7281_zw_reject", check_writeup_text, "\ufdfa" * 7281 + "\u200b" * 14000),
        ("writeup_fdfa1_mix_undercap_64k", check_writeup_text, "\ufdfa" + mix * 2519),
        ("writeup_fdfa3000_zw_mix_undercap", check_writeup_text, "\ufdfa" * 3000 + "\u200b" * 14000 + mix * 442),
        ("writeup_cjk_mix_64k", check_writeup_text, ("\u6d4b" + mix) * 2427),
        ("dense_known_byte_figures_63k", check_writeup_text, "28 B " * 13100),
        ("dense_live_urls_63k", check_writeup_text, (LIVE_URL + " ") * 1149),
        ("byte_figures_known_255k", byte_figures, "28 B " * 52400),
        ("id_hits_ascii_64k", lambda t: id_hits(t, ids), "a" * (64 * k)),
        ("id_hits_ascii_128k", lambda t: id_hits(t, ids), "a" * (128 * k)),
        ("share_pack_findings", share_pack_findings, None),
    )


def _bench_ids():
    """A synthetic table with the train.csv shape (5,595 IDs of 32 characters, 14,993 of 9; none is a train ID)."""
    cs = {32: {"%032x" % (0x9e3779b97f4a7c15 * (i + 1) % (1 << 128)) for i in range(5595)},
          9: {"%09x" % (2654435761 * (i + 1) % (1 << 36)) for i in range(14993)}}
    ci = {ln: {i.casefold() for i in group} for ln, group in cs.items()}
    return {"cs": cs, "ci": ci, "n": sum(len(g) for g in cs.values())}


def _time_once(fn, arg, gc_on):
    was = gc.isenabled()
    if gc_on:
        gc.enable()
    else:
        gc.disable()
    t0 = time.perf_counter()
    try:
        if arg is None:
            fn(share_pack())
        else:
            fn(arg)
        outcome = "ok"
    except KitError:
        outcome = "rejected"
    finally:
        if was:
            gc.enable()
        else:
            gc.disable()
    return (time.perf_counter() - t0) * 1000.0, outcome


def redos_bench():
    """Every probe runs 3 times with the garbage collector enabled and 3 times with it disabled; the pass rule is
    the larger of the two medians (dual-GC median) <= REDOS_MAX_MS."""
    rows = []
    for name, fn, arg in _bench_probes():
        on = [_time_once(fn, arg, True) for _ in range(3)]
        off = [_time_once(fn, arg, False) for _ in range(3)]
        m_on, m_off = sorted(r[0] for r in on), sorted(r[0] for r in off)
        med = max(m_on[1], m_off[1])
        size = 0 if arg is None else len(arg)
        rows.append({"probe": name, "chars": size, "median_ms": round(med, 3), "median_gc_on_ms": round(m_on[1], 3),
                     "median_gc_off_ms": round(m_off[1], 3), "max_ms": round(max(m_on[2], m_off[2]), 3),
                     "outcome": on[0][1], "ok": med <= REDOS_MAX_MS})
    worst = max(r["median_ms"] for r in rows)
    return {"schema": SCHEMA, "command": "redos-bench", "probes": len(rows), "limit_ms": REDOS_MAX_MS,
            "worst_median_ms": worst, "over_limit": [r["probe"] for r in rows if not r["ok"]],
            "python": "%d.%d.%d" % sys.version_info[:3], "rows": rows,
            "status": "REDOS_OK" if all(r["ok"] for r in rows) else "REDOS_HOLD"}


# ------------------------------------------------------------------------------------------- CLI

class _Parser(argparse.ArgumentParser):
    def error(self, message):
        raise Unsafe("bad command line: %s" % message.split("\n")[0][:200])

    def exit(self, status=0, message=None):
        raise Unsafe("bad command line")


def build_parser():
    p = _Parser(prog="v56_judge_kit.py", add_help=False, allow_abbrev=False)
    sub = p.add_subparsers(dest="cmd")
    a = sub.add_parser("verify-kokoro-plan", add_help=False, allow_abbrev=False)
    a.add_argument("--pack-dir", required=True)
    a.add_argument("--kokoro-model-dir")
    b = sub.add_parser("check-writeup", add_help=False, allow_abbrev=False)
    b.add_argument("--writeup", required=True)
    b.add_argument("--train-csv")
    c = sub.add_parser("emit-share-pack", add_help=False, allow_abbrev=False)
    c.add_argument("--out-dir", required=True)
    c.add_argument("--train-csv")
    sub.add_parser("simulate-kit-matrix", add_help=False, allow_abbrev=False)
    sub.add_parser("redos-bench", add_help=False, allow_abbrev=False)
    return p


def _emit(obj):
    sys.stdout.write(json.dumps(obj, ensure_ascii=True, sort_keys=True, indent=1, allow_nan=False) + "\n")


def _run(argv):
    if type(argv) is not list or not all(_is_str(a) for a in argv):
        raise Unsafe("argv must be a list of str")
    for a in argv:
        if _has_ctl(a):
            raise Unsafe("argument contains a control character")
    ns = build_parser().parse_args(argv)
    if ns.cmd is None:
        raise Unsafe("bad command line: a subcommand is required")
    if ns.cmd == "verify-kokoro-plan":
        r = verify_kokoro_plan(ns.pack_dir, ns.kokoro_model_dir)
        return r, 0 if r["verdict"].startswith("RERENDER_GO") else 1
    if ns.cmd == "check-writeup":
        ids = load_train_ids(ns.train_csv) if ns.train_csv is not None else None
        text = read_text(safe_file(ns.writeup, "--writeup"), MAX_TEXT_BYTES, "--writeup")
        try:
            r = check_writeup_text(text)
        except KitError as e:
            raise Unsafe("--writeup: %s" % e) from None
        r = dict(r, schema=SCHEMA, command="check-writeup", train_ids_checked=0)
        if ids is not None:
            h = id_hits(writeup_body(text), ids)
            r["train_ids_checked"] = ids["n"]
            r["train_id_hits"] = h
            if h["cs"] or h["ci"] or h["nfkc"]:
                r["findings"].append("TRAIN_ID: %d/%d/%d" % (h["cs"], h["ci"], h["nfkc"]))
                r["status"] = "WRITEUP_HOLD"
        return r, 0 if r["status"] == "WRITEUP_GO" else 1
    if ns.cmd == "emit-share-pack":
        ids = load_train_ids(ns.train_csv) if ns.train_csv is not None else None
        r = emit_share_pack(ns.out_dir, ids)
        return r, 0 if r["status"] == "SHARE_PACK_GO" else 1
    if ns.cmd == "simulate-kit-matrix":
        r = simulate_kit_matrix()
        return r, 0 if r["status"] == "MATRIX_GO" else 1
    r = redos_bench()
    return r, 0 if r["status"] == "REDOS_OK" else 1


def main(argv=None):
    """CLI entry; returns 0/1/2 and never raises (except SystemExit/KeyboardInterrupt from the caller's side)."""
    try:
        r, rc = _run(sys.argv[1:] if argv is None else argv)
    except KitError as e:
        sys.stderr.write("error: %s\n" % str(e)[:300])
        return 2
    except (OSError, ValueError, TypeError, MemoryError, RecursionError, UnicodeError):
        sys.stderr.write("error: unreadable or malformed input\n")
        return 2
    _emit(r)
    return rc


if __name__ == "__main__":
    sys.exit(main())
