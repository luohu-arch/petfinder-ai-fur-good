#!/usr/bin/env python3
"""v5.6 K1-K2-K3 offline demo video renderer and pack QA (Python 3.9+; stdlib core, optional Pillow and Kokoro).

Academic entry. 0 network, 0 GPU, USD 0. It never writes into a git checkout: every output goes to a new or empty
absolute --out-dir outside every checkout, and scratch work lives in a private temp dir (prefix "i709.") that is
removed on exit. The 13 shots follow the Item 701 section 3 storyboard (v5.1 -> v5.6) with a hard cap of 175.0 s.

The voice pipeline is the frozen v5.2.1 one, imported (not copied) from scripts/v521_render_demo_video.py:
Kokoro-82M v1.0 int8 (Apache-2.0), voice am_michael, pinned SHA-256 weights, raw onnxruntime CPUExecutionProvider
with 1 thread, misaki G2P (fallback=None) on a digit-free spoken form, torch never loaded. If the local model
files or the Python packages are missing, the MP4 step fails closed: nothing is downloaded and no other voice is
substituted. The SRT, the contact sheet, the QA JSON and SHA256SUMS are still written so the gap is on record.

  plan        [--train-csv <csv>]
              validate the 13-shot plan (contiguous, <= 175.0 s, captions <= 2 lines of <= 42 characters, spoken
              forms digit-free, the 4 honesty labels in script, SRT, slides and QA, no timing claims, leak scan);
              prints one JSON report.
  pack        --out-dir <abs dir> [--train-csv <csv>] [--kokoro-model-dir <abs dir>] [--voice <name>]
              [--asr-python <abs python> --asr-model-dir <abs dir>]
              writes v56_demo.en.srt, v56_contact_sheet.png (Pillow), v56_demo.mp4 (only with Kokoro),
              v56_render_qa.json and SHA256SUMS.
  scan        --file <abs file> [--train-csv <csv>]
              leak scan of one text file (emails, home/temp paths, commercial terms, non-ASCII, train IDs cs/ci/NFKC).
  redos-bench
              times every regex and guard of this module on 256 KiB adversarial inputs; prints one JSON report.

Exit codes: 0 pass; 1 a check failed or the MP4 could not be rendered (fail closed); 2 bad command line, unsafe
path, missing tool or unreadable input (stdout stays empty).
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import importlib.util
import io
import json
import math
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import time
import unicodedata

sys.dont_write_bytecode = True

V521_FILE = "v521_render_demo_video.py"


def _load_v521():
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), V521_FILE)
    if not os.path.isfile(path):
        raise SystemExit("error: frozen %s not found next to this script" % V521_FILE)
    spec = importlib.util.spec_from_file_location("v521_render_demo_video_for_v56", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


R = _load_v521()
Unsafe = R.Unsafe
RenderFail = R.RenderFail

SCHEMA = "petfinder-v56-demo-render-qa/1"
WIDTH, HEIGHT, FPS = 1920, 1080, 30
TOTAL_MS = 174500
HARD_CAP_MS = 175000
DUR_TOL = 0.1
LEAD_MS = 150
MARGIN_MS = 100
MAX_LINE = 42
MAX_LINES = 2
LABEL_MS_MIN, LABEL_MS_MAX = 2500, 3500
SAMPLE_RATE = 48000
ENCODER_THREADS = 2
OUT_MP4 = "v56_demo.mp4"
OUT_SRT = "v56_demo.en.srt"
OUT_SHEET = "v56_contact_sheet.png"
OUT_QA = "v56_render_qa.json"
OUT_SUMS = "SHA256SUMS"
SHEET_COLS, SHEET_ROWS, TILE_W, TILE_H = 4, 4, 480, 270
TMP_PREFIX = "i709."
TMP_ROOT_MAC = "/" + "private/tmp"
MAX_CSV_BYTES = 64 * 1024 * 1024
MAX_SCAN_BYTES = 8 * 1024 * 1024
TRAIN_ID_COUNTS = (5595, 14993)
REDOS_MAX_MS = 25.0
MAX_CLAIM_TEXT = 64 * 1024
MAX_FFMPEG_ARG = 4096
LIVE_URL = "https://luohu-arch.github.io/petfinder-ai-fur-good/v56/"
ZIP_NAME = "petfinder-v56-offline.zip"
KOKORO_DISCLOSURE = "Voice: Kokoro-82M, Apache-2.0 (offline, synthetic)"
FOOTER_TEXT = "AI Fur Good v5.6  -  Academic entry  -  All listings synthetic [simulated]"
LABELS = ("NOT_YET_RUN", "UNMEASURED_PENDING_PILOT", "NEEDS_NATIVE_REVIEW", "[simulated]")
KOKORO_PY_MODULES = ("numpy", "onnxruntime", "misaki", "num2words")
KOKORO_READY = "KOKORO_READY"
KOKORO_MISSING = "KOKORO_MISSING_FAIL_CLOSED"
VERDICT_GO = "V56_PACK_GO"
VERDICT_NO_MP4 = "V56_PACK_HOLD_NO_MP4"
VERDICT_HOLD = "V56_PACK_HOLD"
VERDICT_GO_LISTEN = "V56_PACK_GO_PENDING_OWNER_LISTEN"
FONT_SANS = "/System/Library/Fonts/HelveticaNeue.ttc"
FONT_DISPLAY = "/System/Library/Fonts/Avenir Next.ttc"
FILTER_ALLOW = frozenset(("scale", "format", "aresample", "adelay", "apad", "loudnorm", "ebur128", "volume",
                          "volumedetect", "silencedetect", "blackdetect", "anullsrc"))
FILTER_FLAGS = ("-vf", "-af", "-filter:v", "-filter:a", "-filter_complex", "-lavfi")
_COMMERCIAL = tuple("".join(p) for p in (
    ("xuluo", "hu-alt"), ("fiv", "err"), ("up", "work"), ("free", "lancer"), ("contra", ".com"),
    ("xian", "yu"), ("gum", "road"), ("pay", "pal"), ("stri", "pe.com"), ("tao", "bao"), ("bri", "x-"),
    ("api", "fy"), ("mcp", "ize"),
))
FILTER_FLAG_PREFIXES = ("-filter:", "-vf:", "-af:", "-filter_complex:", "-lavfi:")
# A number (also a leading decimal such as .5) followed by a time unit, or a clock reading: the content must never
# claim a phone timing. The text is NFKC-normalised and stripped of zero-width/format characters first. The gap
# between number and unit is one character class ([whitespace, hyphen, plus]*), so matching stays linear.
_TIME_UNITS = ("ms", "msec", "msecs", "millisecond", "milliseconds", "us", "usec", "usecs", "\u03bcs",
               "microsecond", "microseconds", "ns", "nsec", "nanosecond", "nanoseconds", "s", "sec", "secs",
               "second", "seconds", "min", "mins", "minute", "minutes", "h", "hr", "hrs", "hour", "hours")
# An optional scientific exponent (1e3 ms, 1.5E2 s) follows the number; 'e' is no unit initial, so the exponent,
# the gap class and the unit never compete for a character and the match stays linear.
_TIMING_RE = re.compile(r"(?<![A-Za-z0-9.,])(?:[0-9]+(?:[.,][0-9]+)*|\.[0-9]+)(?:[eE][+-]?[0-9]+)?[\s+\-]*"
                        r"(?=[hmnsu\u03bc])(?:%s)(?![A-Za-z0-9])" % "|".join(sorted(_TIME_UNITS, key=len,
                                                                                    reverse=True)), re.IGNORECASE)
_CLOCK_RE = re.compile(r"(?<![0-9:])[0-9]{1,2}:[0-9]{2}(?![0-9])")
_VOICE_RE = re.compile(r"[a-z]{2}_[a-z]{1,16}")
# Unicode format characters (category Cf, union over Unicode 13.0-15.1) plus zero-width joiners/selectors that NFKC
# keeps; removed before the timing-claim scan so "12\u200bs" cannot hide a claim.
_ZW_RANGES = ((0xAD, 0xAD), (0x34F, 0x34F), (0x600, 0x605), (0x61C, 0x61C), (0x6DD, 0x6DD), (0x70F, 0x70F),
              (0x890, 0x891), (0x8E2, 0x8E2), (0x180B, 0x180F), (0x200B, 0x200F), (0x202A, 0x202E),
              (0x2060, 0x2064), (0x2066, 0x206F), (0xFE00, 0xFE0F), (0xFEFF, 0xFEFF), (0xFFF9, 0xFFFB),
              (0x110BD, 0x110BD), (0x110CD, 0x110CD), (0x13430, 0x1343F), (0x1BCA0, 0x1BCA3), (0x1D173, 0x1D17A),
              (0xE0001, 0xE0001), (0xE0020, 0xE007F), (0xE0100, 0xE01EF))
_ZW_RE = re.compile("[%s]" % "".join("\\U%08x-\\U%08x" % ab for ab in _ZW_RANGES))
# One str.translate table (a single linear C pass) applied before NFKC and again after it: Unicode hyphens, dashes
# and the minus sign (U+2010..U+2015, U+2212; NFKC keeps them) become ASCII '-', and every combining mark (categories
# Mn and Me) and every other non-starter (canonical combining class > 0, e.g. the Mc marks U+302E and U+1B44) of the
# running unicodedata, all in planes 0-1 and U+E0000..U+E0FFF, is deleted, plus the halfwidth (semi-)voiced sound
# marks U+FF9E/U+FF9F (Lm, NFKC -> U+3099/U+309A, ccc 8). Deleting them before NFKC keeps NFKC from composing a unit
# letter with a mark ("12 s\u0301" -> U+015B) and leaves it no run of non-starters to sort (quadratic on CPython
# 3.9), so "12\u2013second", "12\u0301s", "12 s\u0301" and "12\u20dd s" are seen as claims.
_HYPHENS = tuple(range(0x2010, 0x2016)) + (0x2212,)
_HALFWIDTH_SOUND_MARKS = (0xFF9E, 0xFF9F)


def _claim_table():
    cat, ccc = unicodedata.category, unicodedata.combining
    marks = [c for r in (range(0x20000), range(0xE0000, 0xE1000)) for c in r
             if cat(chr(c)) in ("Mn", "Me") or ccc(chr(c)) > 0]
    table = dict.fromkeys(marks + list(_HALFWIDTH_SOUND_MARKS))
    table.update(dict.fromkeys(_HYPHENS, "-"))
    return table


_CLAIM_TABLE = _claim_table()
# Linear C-engine email counter with exactly the semantics of the frozen v5.2.1 email_count(): one local-part
# character consumed before '@' (so a match never starts inside the previous one), a first domain label of at most
# 63 characters that must be followed by '.', then 1..8 '.label' groups of at most 63 characters each.
_EMAIL_FAST_RE = re.compile(r"[A-Za-z0-9._%+\-]@[A-Za-z0-9\-]{1,63}(?:\.[A-Za-z0-9\-]{1,63}){1,8}")
_NON_ASCII_RE = re.compile(r"[^\t\n\r\x20-\x7e]")

# (id, start_ms, end_ms, chapter, narration, on-screen bullets, caption label or None)
SHOTS = (
    ("S01", 0, 12000, "title",
     "v5.1 scored listings. v5.6 is for the shelter with no internet. One volunteer, one phone, and a poster "
     "saved on the device in three steps.",
     ("v5.1 -> v5.6", "AI Fur Good: an offline shelter workflow", "K1 fast load | K2 three steps | K3 offline ZIP"),
     None),
    ("S02", 12000, 30000, "K1 first load",
     "The new page opens with three small files. The page, the style sheet and the core script add up to "
     "42,704 bytes, under a budget of 65,536. Triage, the model and the optional tools wait until someone asks "
     "for them.",
     ("First load 42,704 B / cap 65,536 B", "index.html + app.css + core.js",
      "Full page 302,448 B / cap 327,680 B", "triage.js, model_v51.js, extras.js load only when asked"),
     None),
    ("S03", 30000, 45000, "K1 network safety",
     "No network code at all; the policy blocks connections. The content security policy sets connect source "
     "to none, so nothing can be fetched, and the model ships as a local script instead.",
     ("connect-src 'none'", "No fetch, no XHR, no timers, no storage, no cookies",
      "The model ships as a local script"),
     None),
    ("S04", 45000, 60000, "K3 offline ZIP",
     "One file for the shelter. The archive checks clean. It holds nine entries: the seven web files, a plain "
     "text quick start, and a checksum list. It can travel by cable, memory card or Bluetooth.",
     ("petfinder-v56-offline.zip", "103,183 B, 9 entries", "306,071 B unpacked", "unzip -t: no errors"),
     None),
    ("S05", 60000, 72000, "K3 checksums",
     "Anyone can confirm every file is the one we shipped. All eight files match their checksums, and two "
     "separate builds produced identical bytes.",
     ("sha256sum -c SHA256SUMS", "8/8 OK", "ZIP SHA-256 42522554dc85", "Two builds, identical bytes"),
     None),
    ("S06", 72000, 85000, "K3 local open",
     "Airplane mode on. The page opens from local files. This is a recorded demo, not a measurement; the real "
     "phone check has not been run yet.",
     ("Airplane mode on; open index.html from local files", "[recorded demo; real-phone check NOT_YET_RUN]",
      "Slide only: no phone timing is shown or claimed"),
     "[recorded demo; real-phone check NOT_YET_RUN]"),
    ("S07", 85000, 104500, "K1 lazy triage",
     "Triage and the frozen v5.1 model load only when asked. The model is the same v5.1 bundle, byte for byte. "
     "Every listing here, numbers one to twelve, is simulated. If the model has not loaded, triage falls back "
     "to a simple age rule and says so.",
     ("Open triage: triage.js + model_v51.js load on demand", "Frozen v5.1 model, inner SHA-256 bf84f90a4bc8",
      "Listings SIM-0001..SIM-0012 [simulated]"),
     "Listings SIM-0001..SIM-0012 [simulated]"),
    ("S08", 104500, 124500, "K2 step 1",
     "Step one: tap Make poster on a card. The name, shelter and badge are prefilled, and a banner says the "
     "listing is simulated. The hand-off is a single in-memory call, with no address hash, no storage and no "
     "messaging.",
     ("Step 1: Make poster", "Prefilled from SIM-0003 [simulated]", "Name, shelter and badge copied in memory"),
     "Prefilled from SIM-0003 [simulated]"),
    ("S09", 124500, 139500, "K2 step 2",
     "Step two: choose a clear photo, or keep the placeholder. The photo stays on the device. Nothing is "
     "uploaded, because the page has no network code.",
     ("Step 2: clear photo or placeholder", "Photo stays on the device", "No upload: connect-src 'none'"),
     None),
    ("S10", 139500, 151500, "K2 step 3",
     "Step three: tap Download poster. The poster is saved on the phone. That is three required actions from "
     "triage to a saved poster.",
     ("Step 3: Download poster (PNG)", "3 required actions", "The poster is saved on the device only"),
     None),
    ("S11", 151500, 163500, "K2 languages",
     "English, Bahasa Malaysia and Chinese. The Malay and Chinese strings still need review by native speakers.",
     ("EN | BM | ZH", "BM/ZH: NEEDS_NATIVE_REVIEW", "No native speaker has checked BM or ZH yet"),
     "BM/ZH: NEEDS_NATIVE_REVIEW"),
    ("S12", 163500, 171500, "honesty",
     "Phone timings and shelter results are not measured yet. We report none until a pilot runs.",
     ("NOT_YET_RUN: real 360 px phone check and poster render time",
      "UNMEASURED_PENDING_PILOT: shelter outcomes", "NEEDS_NATIVE_REVIEW: BM and ZH copy",
      "[simulated]: listings, bands and money figures"),
     "NOT_YET_RUN | UNMEASURED_PENDING_PILOT"),
    ("S13", 171500, 174500, "end",
     "Offline, private, ready for a pilot.",
     (LIVE_URL, ZIP_NAME, KOKORO_DISCLOSURE, "All listings synthetic [simulated]"),
     None),
)


# ------------------------------------------------------------------------------------------- plan

def _is_int(x):
    return isinstance(x, int) and not isinstance(x, bool)


def wrap(text, width=MAX_LINE):
    """Greedy word wrap by characters; a word longer than width stays on its own line (caught by the checks)."""
    if not isinstance(text, str):
        raise RenderFail("wrap: text must be a string")
    if not _is_int(width) or width < 1:
        raise RenderFail("wrap: width must be a positive integer")
    lines, cur = [], ""
    for w in text.split():
        t = (cur + " " + w).strip()
        if len(t) <= width:
            cur = t
        else:
            if cur:
                lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines


def _split_window(start, end, chunks):
    """Split [start, end) into len(chunks) contiguous spans weighted by character count (integer arithmetic)."""
    weights = [max(1, sum(len(x) for x in c)) for c in chunks]
    total = sum(weights)
    out, acc = [], 0
    for i, c in enumerate(chunks):
        a = start + (end - start) * acc // total
        acc += weights[i]
        b = end if i == len(chunks) - 1 else start + (end - start) * acc // total
        out.append((a, b, c))
    return out


def shot_cues(shot):
    sid, start, end, _, narration, _, label = shot
    lines = wrap(narration)
    chunks = [lines[i:i + MAX_LINES] for i in range(0, len(lines), MAX_LINES)]
    if label:
        slot = end - start
        lab_ms = min(LABEL_MS_MAX, max(LABEL_MS_MIN, slot * 3 // 10))
        cues = _split_window(start, end - lab_ms, chunks)
        cues.append((end - lab_ms, end, wrap(label)))
        return cues
    return _split_window(start, end, chunks)


def build_plan():
    slots, cues = [], []
    for s in SHOTS:
        sid, start, end, chapter, narration, ost, label = s
        slots.append({"id": sid, "start_ms": start, "end_ms": end, "chapter": chapter, "narration": narration,
                      "onscreen": list(ost), "label": label})
        for a, b, lines in shot_cues(s):
            cues.append((a, b, lines, sid))
    srt = srt_text(cues)
    return {"slots": slots, "cues": cues, "srt": srt}


def _ts(ms):
    h, ms = divmod(ms, 3600000)
    m, ms = divmod(ms, 60000)
    s, ms = divmod(ms, 1000)
    return "%02d:%02d:%02d,%03d" % (h, m, s, ms)


def srt_text(cues):
    parts = []
    for i, (a, b, lines, _) in enumerate(cues, 1):
        parts.append("%d\n%s --> %s\n%s\n" % (i, _ts(a), _ts(b), "\n".join(lines)))
    return "\n".join(parts)


def slide_texts(slot):
    """Every string drawn on the slide of one shot (header, bullets, footer)."""
    return ["AI Fur Good v5.6", "%s  -  %s" % (slot["id"], slot["chapter"])] + list(slot["onscreen"]) + \
        [FOOTER_TEXT]


def claim_view(text):
    """The text the timing-claim scan sees: NFKC-normalised (fullwidth digits become ASCII) with zero-width and
    format characters removed, Unicode hyphens/dashes/minus mapped to '-' and combining marks / non-starters deleted
    (_CLAIM_TABLE, applied before NFKC so no mark composes with a unit letter, and again after it). Capped at
    MAX_CLAIM_TEXT characters before and after normalisation."""
    if not isinstance(text, str):
        raise RenderFail("timing-claim scan needs a string")
    if len(text) > MAX_CLAIM_TEXT:
        raise RenderFail("text for the timing-claim scan exceeds %d characters" % MAX_CLAIM_TEXT)
    if text.isascii():
        return text
    pre = _ZW_RE.sub("", text).translate(_CLAIM_TABLE)
    view = unicodedata.normalize("NFKC", pre)
    if len(view) > MAX_CLAIM_TEXT:
        raise RenderFail("normalised text for the timing-claim scan exceeds %d characters" % MAX_CLAIM_TEXT)
    return _ZW_RE.sub("", view).translate(_CLAIM_TABLE)


def timing_claims(text):
    view = claim_view(text)
    return [m.group(0) for m in _TIMING_RE.finditer(view)] + [m.group(0) for m in _CLOCK_RE.finditer(view)]


def script_text(plan):
    """The narration script and on-screen text of every shot (the 'script' surface)."""
    out = []
    for s in plan["slots"]:
        out.append(s["narration"])
        out += s["onscreen"]
        if s["label"]:
            out.append(s["label"])
    return "\n".join(out)


def all_slides_text(plan):
    return "\n".join(t for s in plan["slots"] for t in slide_texts(s))


def cue_text(plan):
    return "\n".join(ln for _, _, lines, _ in plan["cues"] for ln in lines)


def _plan_shape(plan):
    """Structural problems of a plan object (types and keys only); empty when every later check can index safely."""
    if not isinstance(plan, dict):
        return ["plan is not an object"]
    slots, cues = plan.get("slots"), plan.get("cues")
    if not isinstance(slots, (list, tuple)) or not isinstance(cues, (list, tuple)):
        return ["plan lacks slots or cues lists"]
    bad = []
    for k, s in enumerate(slots, 1):
        ok = isinstance(s, dict) and isinstance(s.get("id"), str) and _is_int(s.get("start_ms")) and \
            _is_int(s.get("end_ms")) and isinstance(s.get("chapter"), str) and \
            isinstance(s.get("narration"), str) and isinstance(s.get("onscreen"), (list, tuple)) and \
            all(isinstance(x, str) for x in s["onscreen"]) and (s.get("label") is None or isinstance(s["label"], str))
        if not ok:
            bad.append("slot %d malformed" % k)
    for k, c in enumerate(cues, 1):
        ok = isinstance(c, (list, tuple)) and len(c) == 4 and _is_int(c[0]) and _is_int(c[1]) and \
            isinstance(c[2], (list, tuple)) and all(isinstance(x, str) for x in c[2]) and isinstance(c[3], str)
        if not ok:
            bad.append("cue %d malformed" % k)
    return bad[:8]


def validate_plan(plan):
    """List of problems (empty when the plan is sound). Pure stdlib, no I/O. A malformed plan object yields a
    structural problem list instead of an exception."""
    bad = _plan_shape(plan)
    if bad:
        return bad
    slots = plan["slots"]
    if len(slots) != 13:
        bad.append("expected 13 shots, got %d" % len(slots))
    t = 0
    windows = {}
    for idx, s in enumerate(slots, 1):
        sid = s["id"][:16]
        if s["id"] != "S%02d" % idx:
            bad.append("slot %d id %r is not S%02d" % (idx, sid, idx))
        if s["id"] in windows:
            bad.append("slot id %r repeated" % sid)
        windows.setdefault(s["id"], (s["start_ms"], s["end_ms"]))
        if s["start_ms"] != t or s["end_ms"] <= s["start_ms"]:
            bad.append("%s not contiguous" % sid)
        if (s["start_ms"] * FPS) % 1000 or (s["end_ms"] * FPS) % 1000:
            bad.append("%s bound not on a frame" % sid)
        t = s["end_ms"]
        texts = [s["id"], s["chapter"], s["narration"]] + list(s["onscreen"]) + ([s["label"]] if s["label"] else [])
        if not all(x.isascii() for x in texts):
            bad.append("%s text is not ASCII" % sid)
        try:
            R.spoken_text(s["narration"])
        except (RenderFail, ValueError) as e:
            bad.append("%s spoken form: %s" % (sid, str(e)[:80]))
    if t != TOTAL_MS or t > HARD_CAP_MS:
        bad.append("total %d ms (expect %d, cap %d)" % (t, TOTAL_MS, HARD_CAP_MS))
    prev = 0
    for a, b, lines, sid in plan["cues"]:
        if a != prev or b <= a:
            bad.append("cue at %d ms not contiguous" % a)
        prev = b
        if not 1 <= len(lines) <= MAX_LINES or any(len(x) > MAX_LINE or not x.strip() for x in lines):
            bad.append("%s cue exceeds %d lines of %d chars" % (sid[:16], MAX_LINES, MAX_LINE))
        if not sid.isascii() or not all(x.isascii() for x in lines):
            bad.append("cue at %d ms is not ASCII" % a)
        win = windows.get(sid)
        if win is None or not win[0] <= a < b <= win[1]:
            bad.append("cue at %d ms is not inside slot %r" % (a, sid[:16]))
    if prev != TOTAL_MS:
        bad.append("cues end at %d ms" % prev)
    for name, fn in (("script", script_text), ("srt", cue_text), ("slides", all_slides_text)):
        text = fn(plan)
        miss = [x for x in LABELS if x not in text]
        if miss:
            bad.append("%s lacks labels %s" % (name, miss))
        try:
            claims = timing_claims(text)
        except RenderFail as e:
            bad.append("%s timing-claim scan: %s" % (name, str(e)[:80]))
            continue
        if claims:
            bad.append("%s has timing claims %s" % (name, claims[:4]))
    end = [s for s in slots if s["chapter"] == "end"]
    if not end or LIVE_URL not in end[0]["onscreen"] or ZIP_NAME not in end[0]["onscreen"] or \
            KOKORO_DISCLOSURE not in end[0]["onscreen"]:
        bad.append("end card lacks URL, ZIP name or voice disclosure")
    return bad


# ------------------------------------------------------------------------------------------- paths and input

def repo_top(path):
    return R.repo_top(path)


def check_out_dir(out):
    """Absolute, no control chars, no '.'/'..', no symlinked parent (macOS /tmp and /var aliases excepted), not a
    symlink, outside every git checkout; an existing leaf must be an empty real directory. Returns the real path."""
    out = R.strict_model_dir(out, "--out-dir")
    parent_real = os.path.realpath(os.path.dirname(out))
    leaf = os.path.join(parent_real, os.path.basename(out))
    if not os.path.isdir(parent_real):
        raise Unsafe("--out-dir parent does not exist")
    if repo_top(parent_real) is not None or os.path.lexists(os.path.join(leaf, ".git")):
        raise Unsafe("--out-dir must not lie inside any git checkout")
    if os.path.lexists(leaf):
        st = os.lstat(leaf)
        if stat.S_ISLNK(st.st_mode) or not stat.S_ISDIR(st.st_mode):
            raise Unsafe("--out-dir exists and is not a real directory")
        if os.listdir(leaf):
            raise Unsafe("--out-dir exists and is not empty")
    return leaf


def abs_file(path, flag):
    """An absolute regular file (no symlinked leaf or parent, no control chars, no '.'/'..')."""
    p = R.strict_model_dir(path, flag)
    try:
        st = os.lstat(p)
    except OSError:
        raise Unsafe("%s does not exist" % flag) from None
    if not stat.S_ISREG(st.st_mode):
        raise Unsafe("%s must be a regular file" % flag)
    return p


def read_nofollow(path, cap, flag):
    try:
        fd = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
    except OSError:
        raise Unsafe("%s cannot be opened" % flag) from None
    with os.fdopen(fd, "rb") as f:
        st = os.fstat(f.fileno())
        if not stat.S_ISREG(st.st_mode):
            raise Unsafe("%s must be a regular file" % flag)
        if st.st_size > cap:
            raise Unsafe("%s is larger than %d B" % (flag, cap))
        data = f.read(cap + 1)
    if len(data) > cap:
        raise Unsafe("%s is larger than %d B" % (flag, cap))
    return data


def load_train_ids(path):
    """{'cs': {len: set}, 'ci': {len: set}, 'n': count} from train.csv (RescuerID + PetID, 5,595 + 14,993)."""
    data = read_nofollow(abs_file(path, "--train-csv"), MAX_CSV_BYTES, "--train-csv")
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        raise Unsafe("--train-csv is not UTF-8") from None
    csv.field_size_limit(1 << 20)
    resc, pets = set(), set()
    try:
        for r in csv.DictReader(io.StringIO(text, newline="")):
            rid, pid = r.get("RescuerID"), r.get("PetID")
            if not isinstance(rid, str) or not isinstance(pid, str):
                raise Unsafe("--train-csv: RescuerID/PetID columns missing or short row")
            resc.add(rid.strip())
            pets.add(pid.strip())
    except csv.Error:
        raise Unsafe("--train-csv is not valid CSV") from None
    resc.discard("")
    pets.discard("")
    if (len(resc), len(pets)) != TRAIN_ID_COUNTS:
        raise Unsafe("--train-csv: %d RescuerIDs / %d PetIDs, expected %d / %d" % (
            len(resc), len(pets), TRAIN_ID_COUNTS[0], TRAIN_ID_COUNTS[1]))
    cs, ci = {}, {}
    for i in resc | pets:
        cs.setdefault(len(i), set()).add(i)
        ci.setdefault(len(i.casefold()), set()).add(i.casefold())
    return {"cs": cs, "ci": ci, "n": len(resc | pets)}


def _windows(text, by_len):
    n = 0
    for ln, ids in by_len.items():
        for i in range(len(text) - ln + 1):
            if text[i:i + ln] in ids:
                n += 1
    return n


def id_hits(text, ids):
    """Train-ID matches: case-sensitive, casefolded and NFKC-casefolded views."""
    if not isinstance(text, str):
        raise RenderFail("train-ID scan needs a string")
    if not ids:
        return None
    if not isinstance(ids, dict) or not all(isinstance(ids.get(k), dict) for k in ("cs", "ci")) or \
            not _is_int(ids.get("n")) or ids["n"] < 0:
        raise RenderFail("train-ID table malformed")
    for k in ("cs", "ci"):
        for ln, group in ids[k].items():
            if not _is_int(ln) or ln < 1 or not isinstance(group, (set, frozenset)) or \
                    not all(isinstance(i, str) and len(i) == ln for i in group):
                raise RenderFail("train-ID table malformed")
    return {"cs": _windows(text, ids["cs"]), "ci": _windows(text.casefold(), ids["ci"]),
            "nfkc": _windows(unicodedata.normalize("NFKC", text).casefold(), ids["ci"])}


def email_count(text):
    """Same count as the frozen v5.2.1 email_count() (see _EMAIL_FAST_RE), in one linear C-engine pass."""
    if not isinstance(text, str):
        raise RenderFail("email scan needs a string")
    return len(_EMAIL_FAST_RE.findall(text))


def leak_hits(text, commercial=_COMMERCIAL):
    """The frozen v5.2.1 leak_hits(text, None, commercial) row without its 'ids' key, computed with C-engine passes
    only (emails and non-ASCII by regex, path markers on R.path_view), so 256 KiB floods stay under REDOS_MAX_MS."""
    if not isinstance(text, str):
        raise RenderFail("leak scan needs a string")
    low = text.casefold()
    view = R.path_view(low)
    return {
        "emails": email_count(text),
        "home_paths": sum(view.count(m.casefold()) for m in R._HOME_MARKERS),
        "temp_paths": sum(view.count(m.casefold()) for m in R._TEMP_MARKERS),
        "commercial_terms": sum(low.count(t.casefold()) for t in commercial),
        "non_ascii": len(_NON_ASCII_RE.findall(text)),
    }


def leak_row(text, ids):
    row = leak_hits(text)
    hits = id_hits(text, ids)
    if hits is not None:
        row.update({"ids_cs": hits["cs"], "ids_ci": hits["ci"], "ids_nfkc": hits["nfkc"]})
    return row


def write_new(path, data):
    """Create a new file (O_EXCL | O_NOFOLLOW): never follows or overwrites."""
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0), 0o644)
    with os.fdopen(fd, "wb") as f:
        f.write(data)


def sha256_hex(data):
    return hashlib.sha256(data).hexdigest()


def tmp_root():
    """An explicit $TMPDIR when it is absolute as given, free of control/DEL characters (also after resolution),
    resolves to an existing writable directory and lies outside every git checkout; else the macOS temp root, else
    the platform temp dir."""
    env = os.environ.get("TMPDIR")
    if env and os.path.isabs(env) and not _has_ctl(env):
        real = os.path.realpath(env)
        if not _has_ctl(real) and os.path.isdir(real) and os.access(real, os.W_OK | os.X_OK) and \
                repo_top(real) is None:
            return real
    return TMP_ROOT_MAC if os.path.isdir(TMP_ROOT_MAC) else tempfile.gettempdir()


def _has_ctl(s):
    return any(ord(c) < 0x20 or ord(c) == 0x7F for c in s)


def png_end(data):
    """Byte offset just past the IEND chunk of a PNG that R.png_info() accepted."""
    i, n = 8, len(data)
    while i + 12 <= n:
        ln = int.from_bytes(data[i:i + 4], "big")
        typ = data[i + 4:i + 8]
        i += 12 + ln
        if typ == b"IEND":
            return i
    raise RenderFail("PNG lacks IEND")


def png_info_strict(data):
    """R.png_info() plus N-2: zero bytes may follow the IEND chunk (no hidden trailing chunks or payload)."""
    if not isinstance(data, (bytes, bytearray)):
        raise RenderFail("PNG data must be bytes")
    data = bytes(data)
    info = R.png_info(data)
    end = png_end(data)
    if end != len(data):
        raise RenderFail("PNG has %d trailing bytes after IEND" % (len(data) - end))
    return info


# ------------------------------------------------------------------------------------------- ffmpeg guards

def filter_names(graph):
    """Filter names of an ffmpeg filter graph string (labels in [..] and instance names after @ removed). Once a
    filter's output labels start, only further [..] labels may follow until the next ',' or ';': any other text
    there (e.g. "scale[out]movie=x.mp4") or an unclosed '[' fails closed."""
    if not isinstance(graph, str):
        raise RenderFail("ffmpeg filter graph must be a string")
    if len(graph) > MAX_FFMPEG_ARG:
        raise RenderFail("ffmpeg filter graph longer than %d characters" % MAX_FFMPEG_ARG)
    names = []
    for part in re.split(r"[,;]", graph):
        p = part.strip()
        while p.startswith("["):
            k = p.find("]")
            if k < 0:
                break
            p = p[k + 1:].strip()
        k = p.find("[")
        if k >= 0:
            _labels_only(p, k)
            p = p[:k]
        name = p.split("=", 1)[0].split("@", 1)[0].strip()
        names.append(name)
    return names


def _labels_only(p, k):
    """Refuse unless p[k:] is a run of closed [..] labels separated by whitespace only."""
    n = len(p)
    while k < n:
        if p[k] != "[":
            if not p[k].isspace():
                raise RenderFail("ffmpeg filter graph has text after an output label")
            k += 1
            continue
        j = p.find("]", k + 1)
        if j < 0:
            raise RenderFail("ffmpeg filter graph has an unclosed '['")
        if p.find("[", k + 1, j) >= 0:
            raise RenderFail("ffmpeg filter graph has a nested '[' in an output label")
        k = j + 1


def guard_ffmpeg(argv):
    """Refuse an ffmpeg argv whose filter graphs name any filter outside FILTER_ALLOW (also the frozen v5.2.1 text
    filter guard), or whose lavfi input is not an allowed source. Every argument is capped at MAX_FFMPEG_ARG.
    Any filter flag form (-vf, -af, -filter, -filter:<spec>, -filter_complex, -lavfi) is inspected; options that
    load a file (any '-..._script..' option, or the ffmpeg 7 '-/option' form) are refused outright."""
    if not isinstance(argv, (list, tuple)) or not argv:
        raise RenderFail("ffmpeg argv must be a non-empty list")
    args = []
    for x in argv:
        if isinstance(x, bool) or not isinstance(x, (str, int, os.PathLike)):
            raise RenderFail("ffmpeg argument of type %s" % type(x).__name__)
        s = os.fspath(x) if isinstance(x, os.PathLike) else str(x)
        if not isinstance(s, str):
            raise RenderFail("ffmpeg argument must be text")
        if len(s) > MAX_FFMPEG_ARG:
            raise RenderFail("ffmpeg argument longer than %d characters" % MAX_FFMPEG_ARG)
        args.append(s)
    R.guard_filters(args)
    lavfi = False
    for i, a in enumerate(args):
        if any(ord(c) < 32 or ord(c) == 127 for c in a):
            raise RenderFail("ffmpeg argument has control characters")
        if a.startswith("-/") or (a.startswith("-") and "_script" in a):
            raise RenderFail("ffmpeg option loads a file: %s" % a[:40])
        graph = None
        nxt = args[i + 1] if i + 1 < len(args) else None
        if a == "-f" and nxt == "lavfi":
            lavfi = True
        elif a in FILTER_FLAGS or a == "-filter" or a.startswith(FILTER_FLAG_PREFIXES):
            if nxt is None:
                raise RenderFail("ffmpeg %s without a filter graph" % a)
            graph = nxt
        elif a == "-i" and lavfi:
            if nxt is None:
                raise RenderFail("ffmpeg lavfi input without a graph")
            graph, lavfi = nxt, False
        if graph is not None:
            bad = [n for n in filter_names(graph) if n not in FILTER_ALLOW]
            if bad:
                raise RenderFail("ffmpeg filter not allowed: %s" % ",".join(sorted(set(bad)))[:120])
    return argv


class Tools(R.Tools):
    def __init__(self):
        R.Tools.__init__(self, need_say=False)

    def run_raw(self, argv, timeout=1800, data=None):
        guard_ffmpeg(argv)
        return R.Tools.run_raw(self, argv, timeout, data)

    def ff(self, *args, **kw):
        """Every helper ffmpeg call is capped at ENCODER_THREADS decoder threads and 1 filter thread."""
        return self.run([self.ffmpeg, "-hide_banner", "-nostdin", "-y", "-threads", str(ENCODER_THREADS),
                         "-filter_threads", "1"] + list(args), **kw)


# ------------------------------------------------------------------------------------------- Kokoro preflight

def real_dir(path, flag):
    """An existing real directory (R.strict_model_dir rules, then lstat must be S_ISDIR: no file, no symlink)."""
    p = R.strict_model_dir(path, flag)
    try:
        st = os.lstat(p)
    except OSError:
        raise Unsafe("%s does not exist" % flag) from None
    if not stat.S_ISDIR(st.st_mode):
        raise Unsafe("%s must be an existing real directory" % flag)
    return p


def sha256_nofollow(path):
    """SHA-256 of a regular file opened with O_NOFOLLOW (OSError on a symlink, unreadable or special file)."""
    fd = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0))
    with os.fdopen(fd, "rb") as f:
        if not stat.S_ISREG(os.fstat(f.fileno()).st_mode):
            raise OSError("not a regular file")
        h = hashlib.sha256()
        while True:
            b = f.read(1 << 20)
            if not b:
                break
            h.update(b)
    return h.hexdigest()


def kokoro_preflight(model_dir, find_spec=None, voice=None):
    """{'status', 'missing', 'model_sha256', 'voice', ...} without importing the heavy packages. Missing entries name
    the exact file (relative to --kokoro-model-dir) or Python package; nothing is downloaded. model_dir is None or an
    existing real directory (Unsafe otherwise); voice is None (the pinned v5.2.1 voice) or a plain voice name."""
    find_spec = find_spec or importlib.util.find_spec
    if voice is not None and (not isinstance(voice, str) or not _VOICE_RE.fullmatch(voice)):
        raise Unsafe("--voice must be a plain Kokoro voice name")
    missing = []
    hashes = {}
    if model_dir is None:
        missing.append("--kokoro-model-dir not given")
    else:
        model_dir = real_dir(model_dir, "--kokoro-model-dir")
        for name, want in R.KOKORO_FILES:
            p = os.path.join(model_dir, name)
            try:
                st = os.lstat(p)
            except OSError:
                missing.append("model file %s" % name)
                continue
            if not stat.S_ISREG(st.st_mode):
                missing.append("model file %s is not a regular file" % name)
                continue
            try:
                h = sha256_nofollow(p)
            except OSError:
                missing.append("model file %s is unreadable" % name)
                continue
            if h != want:
                missing.append("model file %s sha256 %s != pinned %s" % (name, h[:12], want[:12]))
            else:
                hashes[name] = h
    for m in KOKORO_PY_MODULES:
        try:
            spec = find_spec(m)
        except (ImportError, ValueError):
            spec = None
        if spec is None:
            missing.append("python package %s" % m)
    gpl = R.kokoro_gpl_guard(find_spec=find_spec)
    if gpl:
        missing.append("GPL TTS front end present: %s" % ",".join(gpl))
    return {"status": KOKORO_READY if not missing else KOKORO_MISSING, "missing": missing,
            "model_sha256": hashes, "voice": voice or R.KOKORO_VOICE, "engine": R.KOKORO_ENGINE,
            "license": R.KOKORO_LICENSE}


# ------------------------------------------------------------------------------------------- slides (Pillow)

def _pil():
    try:
        from PIL import Image, ImageDraw, ImageFont
    except ImportError:
        raise Unsafe("Pillow is required for slides (use an offline venv)") from None
    for p in (FONT_SANS, FONT_DISPLAY):
        if not os.path.isfile(p):
            raise Unsafe("system font missing: %s" % os.path.basename(p))
    return Image, ImageDraw, ImageFont


class Slides:
    BG = (247, 245, 240)
    INK = (27, 31, 36)
    MUTED = (92, 99, 110)
    ACCENT = (26, 92, 160)
    WARN = (150, 70, 20)
    CAP_BG = (17, 20, 24)
    CAP_INK = (255, 255, 255)
    CAPTION_BOTTOM = 988
    FOOTER_TOP = 1004

    def __init__(self):
        self.Image, self.Draw, self.Font = _pil()
        self._fonts = {}

    def font(self, path, size, index):
        k = (path, size, index)
        if k not in self._fonts:
            self._fonts[k] = self.Font.truetype(path, size, index=index)
        return self._fonts[k]

    def base(self, slot):
        img = self.Image.new("RGB", (WIDTH, HEIGHT), self.BG)
        d = self.Draw.Draw(img)
        head = self.font(FONT_DISPLAY, 34, 2)
        small = self.font(FONT_SANS, 26, 0)
        texts = slide_texts(slot)
        d.text((96, 60), texts[0], font=head, fill=self.ACCENT)
        d.text((WIDTH - 96 - d.textlength(texts[1], font=head), 60), texts[1], font=head, fill=self.MUTED)
        d.rectangle((96, 118, WIDTH - 96, 121), fill=(220, 216, 208))
        done = int((WIDTH - 192) * slot["start_ms"] / TOTAL_MS)
        d.rectangle((96, 118, 96 + done, 121), fill=self.ACCENT)
        if slot["chapter"] == "title":
            self._title(d, slot["onscreen"])
        else:
            self._body(d, slot["onscreen"])
        d.text(((WIDTH - d.textlength(FOOTER_TEXT, font=small)) / 2, self.FOOTER_TOP + 16), FOOTER_TEXT,
               font=small, fill=self.MUTED)
        return img

    def _title(self, d, items):
        big = self.font(FONT_DISPLAY, 140, 0)
        mid = self.font(FONT_DISPLAY, 56, 5)
        for txt, f, y, col in ((items[0], big, 300, self.INK), (items[1], mid, 500, self.MUTED),
                               (items[2], mid, 620, self.ACCENT)):
            w = d.textlength(txt, font=f)
            if w > WIDTH - 192:
                raise RenderFail("title line too wide: %r" % txt[:40])
            d.text(((WIDTH - w) / 2, y), txt, font=f, fill=col)

    def _body(self, d, items):
        width = R.CARD_WIDTH - R.TEXT_INDENT
        for size in R.CARD_SIZES:
            f = self.font(FONT_DISPLAY, size, 2)

            def m(t, f=f):
                return d.textlength(t, font=f)
            lh, gap = int(size * 1.3), int(size * 0.55)
            blocks = [R.wrap_words(it, m, width) for it in items]
            h = sum(len(b) * lh for b in blocks) + gap * (len(blocks) - 1)
            if h <= R.CARD_BOTTOM - R.CARD_TOP and all(m(x) <= width for b in blocks for x in b):
                break
        else:
            raise RenderFail("slide text does not fit")
        y = R.CARD_TOP + (R.CARD_BOTTOM - R.CARD_TOP - h) // 2
        for it, b in zip(items, blocks):
            col = self.WARN if any(lab in it for lab in LABELS) else self.INK
            d.ellipse((R.CARD_LEFT, y + lh // 2 - 9, R.CARD_LEFT + 18, y + lh // 2 + 9), fill=self.ACCENT)
            for ln in b:
                d.text((R.CARD_LEFT + R.TEXT_INDENT, y), ln, font=f, fill=col)
                y += lh
            y += gap

    def caption(self, img, lines):
        if not 1 <= len(lines) <= MAX_LINES or any(len(x) > MAX_LINE for x in lines):
            raise RenderFail("caption exceeds %d lines of %d chars" % (MAX_LINES, MAX_LINE))
        img = img.copy()
        d = self.Draw.Draw(img)
        f = self.font(FONT_SANS, 46, 10)
        lh, pad_x, pad_y = 60, 36, 18
        w = max(d.textlength(x, font=f) for x in lines)
        if w + 2 * pad_x > WIDTH - 120:
            raise RenderFail("caption too wide")
        y1 = self.CAPTION_BOTTOM
        y0 = y1 - (lh * len(lines) + 2 * pad_y)
        x0 = (WIDTH - w) / 2 - pad_x
        d.rounded_rectangle((x0, y0, x0 + w + 2 * pad_x, y1), radius=14, fill=self.CAP_BG)
        for i, x in enumerate(lines):
            d.text(((WIDTH - d.textlength(x, font=f)) / 2, y0 + pad_y + i * lh + 4), x, font=f, fill=self.CAP_INK)
        return img

    def contact_sheet(self, plan):
        sheet = self.Image.new("RGB", (TILE_W * SHEET_COLS, TILE_H * SHEET_ROWS), (255, 255, 255))
        first = {}
        for a, b, lines, sid in plan["cues"]:
            first.setdefault(sid, lines)
        for k, slot in enumerate(plan["slots"]):
            img = self.caption(self.base(slot), first[slot["id"]])
            tile = img.resize((TILE_W, TILE_H), self.Image.LANCZOS)
            sheet.paste(tile, ((k % SHEET_COLS) * TILE_W, (k // SHEET_COLS) * TILE_H))
        buf = io.BytesIO()
        sheet.save(buf, format="PNG", optimize=False)
        return buf.getvalue()


# ------------------------------------------------------------------------------------------- audio + video

def synth_audio(tools, plan, work, engine):
    parts, timings, speech_wavs = [], [], {}
    for s in plan["slots"]:
        slot_ms = s["end_ms"] - s["start_ms"]
        budget = slot_ms - LEAD_MS - MARGIN_MS
        src, speech, param = engine.fit(s["id"], s["narration"], budget, work)
        if speech > budget:
            raise RenderFail("%s speech %d ms over budget %d ms (fail closed)" % (s["id"], speech, budget))
        fit = os.path.join(work, "%s_fit.wav" % s["id"])
        tools.ff("-i", src, "-af", "aresample=%d,adelay=%d:all=1,apad" % (SAMPLE_RATE, LEAD_MS), "-ac", "2",
                 "-ar", str(SAMPLE_RATE), "-t", "%.3f" % (slot_ms / 1000.0), "-c:a", "pcm_s24le", fit)
        got = tools.duration_ms(fit)
        if abs(got - slot_ms) > 1:
            raise RenderFail("%s fitted audio %d ms != slot %d ms" % (s["id"], got, slot_ms))
        words = len(s["narration"].split())
        row = {"id": s["id"], "slot_ms": slot_ms, "speech_ms": speech, "end_gap_ms": slot_ms - LEAD_MS - speech,
               "words": words, "effective_wpm": round(words * 60000.0 / max(1, speech), 1)}
        row.update(param)
        timings.append(row)
        speech_wavs[s["id"]] = src
        parts.append(fit)
    listing = os.path.join(work, "audio.txt")
    with open(listing, "w", encoding="utf-8", newline="\n") as f:
        for p in parts:
            f.write("file '%s'\n" % p.replace("'", "'\\''"))
    narr = os.path.join(work, "narration.wav")
    tools.ff("-f", "concat", "-safe", "0", "-i", listing, "-c", "copy", narr)
    got = tools.duration_ms(narr)
    if abs(got - TOTAL_MS) > 2:
        raise RenderFail("narration track %d ms != %d ms" % (got, TOTAL_MS))
    return narr, timings, speech_wavs


def timeline(plan):
    """[(frame0, frame1, slot index, cue index)] covering every frame of the video once."""
    points = sorted({0, TOTAL_MS} | {c[0] for c in plan["cues"]} | {c[1] for c in plan["cues"]} |
                    {s["start_ms"] for s in plan["slots"]})
    runs = []
    si = ci = 0
    for a, b in zip(points, points[1:]):
        while plan["slots"][si]["end_ms"] <= a:
            si += 1
        while plan["cues"][ci][1] <= a:
            ci += 1
        f0, f1 = a * FPS // 1000, b * FPS // 1000
        if f1 > f0:
            runs.append((f0, f1, si, ci))
    return runs


def encode_video(tools, plan, audio, out_mp4, work):
    slides = Slides()
    runs = timeline(plan)
    argv = guard_ffmpeg([
        tools.ffmpeg, "-hide_banner", "-nostats", "-loglevel", "error", "-y", "-filter_threads", "1",
        "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", "%dx%d" % (WIDTH, HEIGHT), "-framerate", str(FPS),
        "-i", "pipe:0", "-i", audio, "-map", "0:v:0", "-map", "1:a:0",
        "-vf", "scale=out_color_matrix=bt709:out_range=tv,format=yuv420p",
        "-c:v", "libx264", "-profile:v", "high", "-preset", "medium", "-crf", "20",
        "-threads", str(ENCODER_THREADS), "-pix_fmt", "yuv420p", "-r", str(FPS),
        "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709",
        "-c:a", "aac", "-profile:a", "aac_low", "-b:a", "192k", "-ar", str(SAMPLE_RATE), "-ac", "2",
        "-movflags", "+faststart", "-map_metadata", "-1", "-map_chapters", "-1",
        "-fflags", "+bitexact", "-flags:v", "+bitexact", "-flags:a", "+bitexact",
        "-t", "%.1f" % (TOTAL_MS / 1000.0), out_mp4])
    log = os.path.join(work, "encode.log")
    cur_slot, cur_base, cur_key, cur_buf = None, None, None, None
    with open(log, "wb") as logf:
        p = subprocess.Popen(argv, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=logf)
        try:
            for f0, f1, si, ci in runs:
                if si != cur_slot:
                    cur_slot, cur_base = si, slides.base(plan["slots"][si])
                if (si, ci) != cur_key:
                    cur_key = (si, ci)
                    cur_buf = slides.caption(cur_base, plan["cues"][ci][2]).tobytes()
                for _ in range(f1 - f0):
                    p.stdin.write(cur_buf)
        finally:
            p.stdin.close()
            rc = p.wait()
    if rc != 0:
        with open(log, "rb") as f:
            raise RenderFail("ffmpeg encode exited %d: %s" % (rc, f.read().decode("utf-8", "replace")[-300:]))
    return {"frames": TOTAL_MS * FPS // 1000, "segments": len(runs), "encoder_threads": ENCODER_THREADS,
            "caption_backend": "pillow_burn_in"}


def _scalar(x):
    """A JSON-safe copy of one ffprobe field for the QA summary (non-finite floats and containers neutralised)."""
    if x is None or isinstance(x, (str, bool)) or _is_int(x):
        return x
    if isinstance(x, float):
        return x if math.isfinite(x) else None
    return "<%s>" % type(x).__name__


def _tags(blob):
    tags = blob.get("tags")
    if tags is None:
        return {}
    if not isinstance(tags, dict):
        raise RenderFail("ffprobe tags must be an object")
    return tags


def probe_duration(fmt):
    """format.duration as a finite float, or -1.0 (bool, non-numeric, NaN, +-Infinity and overflow all refused)."""
    raw = fmt.get("duration")
    if isinstance(raw, bool) or not isinstance(raw, (str, int, float)):
        return -1.0
    try:
        dur = float(raw)
    except (ValueError, OverflowError):
        return -1.0
    return dur if math.isfinite(dur) else -1.0


def check_probe(probe):
    """Checks on ffprobe -show_format -show_streams JSON. Returns (checks, summary); RenderFail on a malformed
    probe object. The summary is always strict-JSON serialisable (no NaN/Infinity)."""
    checks = []

    def add(name, ok, detail):
        checks.append({"check": name, "status": "pass" if ok else "fail", "detail": detail})
    if not isinstance(probe, dict):
        raise RenderFail("ffprobe output is not an object")
    streams = probe.get("streams")
    streams = [] if streams is None else streams
    fmt = probe.get("format")
    fmt = {} if fmt is None else fmt
    if not isinstance(streams, list) or not all(isinstance(s, dict) for s in streams):
        raise RenderFail("ffprobe streams must be a list of objects")
    if not isinstance(fmt, dict):
        raise RenderFail("ffprobe format must be an object")
    v = [s for s in streams if s.get("codec_type") == "video"]
    a = [s for s in streams if s.get("codec_type") == "audio"]
    add("stream_count", len(v) == 1 and len(a) == 1 and len(streams) == 2,
        "%d video, %d audio, %d total" % (len(v), len(a), len(streams)))
    summary = {}
    if v:
        v = v[0]
        summary["video"] = {k: _scalar(v.get(k)) for k in ("codec_name", "profile", "pix_fmt", "width", "height",
                                                            "r_frame_rate", "avg_frame_rate", "nb_frames")}
        add("video_codec", v.get("codec_name") == "h264" and v.get("profile") == "High",
            "%s %s" % (v.get("codec_name"), v.get("profile")))
        add("video_size", (v.get("width"), v.get("height")) == (WIDTH, HEIGHT),
            "%sx%s" % (v.get("width"), v.get("height")))
        add("video_pix_fmt", v.get("pix_fmt") == "yuv420p", str(v.get("pix_fmt")))
        add("video_fps", v.get("r_frame_rate") == "30/1" and v.get("avg_frame_rate") == "30/1",
            "%s / %s" % (str(v.get("r_frame_rate"))[:16], str(v.get("avg_frame_rate"))[:16]))
        nb = v.get("nb_frames")
        nb = str(nb) if isinstance(nb, str) or _is_int(nb) else ""
        add("video_frames", 0 < len(nb) <= 12 and nb.isascii() and nb.isdigit() and
            int(nb) == TOTAL_MS * FPS // 1000, "%s frames (expect %d)" % (nb[:16], TOTAL_MS * FPS // 1000))
    if a:
        a = a[0]
        summary["audio"] = {k: _scalar(a.get(k)) for k in ("codec_name", "profile", "sample_rate", "channels")}
        add("audio_codec", a.get("codec_name") == "aac" and a.get("profile") == "LC",
            "%s %s" % (a.get("codec_name"), a.get("profile")))
        add("audio_format", str(a.get("sample_rate")) == str(SAMPLE_RATE) and a.get("channels") == 2,
            "%s Hz, %s ch" % (a.get("sample_rate"), a.get("channels")))
    dur = probe_duration(fmt)
    summary["duration_s"] = dur
    add("duration", abs(dur - TOTAL_MS / 1000.0) <= DUR_TOL and dur <= HARD_CAP_MS / 1000.0,
        "%.3f s (target %.1f +/- %.1f, hard cap %.1f)" % (dur, TOTAL_MS / 1000.0, DUR_TOL, HARD_CAP_MS / 1000.0))
    extra = sorted(str(k)[:40] for k in _tags(fmt) if k not in R.FORMAT_TAGS_OK)
    for s in streams:
        extra += sorted("%s:%s" % (str(s.get("codec_type"))[:16], str(k)[:40]) for k in _tags(s)
                        if k not in R.STREAM_TAGS_OK)
    add("metadata_stripped", not extra, "unexpected tags: %s" % extra if extra else "only container/codec tags")
    return checks, summary


def mp4_qa(tools, mp4):
    checks, info = [], {}

    def add(name, ok, detail):
        checks.append({"check": name, "status": "pass" if ok else "fail", "detail": detail})
    probe = tools.probe_json(mp4)
    pc, psum = check_probe(probe)
    checks += pc
    info["ffprobe"] = psum
    types, moov = R.mp4_atoms_file(mp4)
    info["mp4_top_level_boxes"] = types
    add("faststart", R.faststart_ok(types), "top-level boxes %s" % ",".join(types))
    _, err = tools.ff("-i", mp4, "-map", "0:a:0", "-af", "ebur128=peak=true", "-f", "null", "-")
    eb = R.parse_ebur128(err)
    info["ebur128"] = eb
    add("loudness_integrated", abs(eb["integrated_lufs"] - R.LUFS_TARGET) <= R.LUFS_TOL,
        "%.1f LUFS" % eb["integrated_lufs"])
    add("true_peak", eb["true_peak_dbtp"] <= R.TP_MAX, "%.1f dBTP" % eb["true_peak_dbtp"])
    _, err = tools.ff("-i", mp4, "-map", "0:a:0", "-af", "volumedetect", "-f", "null", "-")
    mv = R.parse_maxvol(err)
    info["volumedetect_max_db"] = mv
    add("no_clipping", mv < 0.0, "max_volume %.1f dB" % mv)
    _, err = tools.ff("-i", mp4, "-map", "0:a:0", "-af", "silencedetect=n=%ddB:d=%.1f" % (
        R.SILENCE_DB, R.SILENCE_MAX_S), "-f", "null", "-")
    sil = R.parse_silence(err, total_s=psum["duration_s"] if psum["duration_s"] > 0 else TOTAL_MS / 1000.0)
    info["silencedetect"] = {"noise_db": R.SILENCE_DB, "min_s": R.SILENCE_MAX_S, "runs": len(sil)}
    add("silence", not sil, "%d runs >= %.1f s" % (len(sil), R.SILENCE_MAX_S))
    _, err = tools.ff("-i", mp4, "-map", "0:v:0", "-vf", "blackdetect=d=%.1f:pix_th=0.10" % R.BLACK_MAX_S, "-an",
                      "-f", "null", "-")
    blk = R.parse_black(err)
    info["blackdetect"] = {"min_s": R.BLACK_MAX_S, "runs": len(blk)}
    add("black_frames", not blk, "%d black runs" % len(blk))
    moov_text = "".join(chr(b) if 32 <= b < 127 else "\n" for b in moov)
    surfaces = {"mp4_tags": R.probe_text(probe),
                "mp4_moov_strings": "\n".join(t for t in moov_text.split("\n") if len(t) >= 6)}
    return checks, info, surfaces


# ------------------------------------------------------------------------------------------- pack

def plan_report(plan, ids):
    shape = _plan_shape(plan)
    if shape or not isinstance(plan.get("srt"), str) or not plan["srt"].isascii():
        raise RenderFail("plan malformed: " + "; ".join(shape[:4] or ["srt is not an ASCII string"]))
    bad = validate_plan(plan)
    surfaces = {"script": script_text(plan), "srt": plan["srt"], "slides": all_slides_text(plan)}
    leaks = {k: leak_row(v, ids) for k, v in surfaces.items()}
    nleak = sum(v for row in leaks.values() for v in row.values())
    spoken = {s["id"]: len(R.spoken_text(s["narration"]).split()) for s in plan["slots"]} if not bad else {}
    return {
        "schema": SCHEMA, "shots": len(plan["slots"]), "total_ms": TOTAL_MS, "hard_cap_ms": HARD_CAP_MS,
        "cues": len(plan["cues"]), "srt_sha12": sha256_hex(plan["srt"].encode("ascii"))[:12],
        "spoken_words": spoken, "labels": list(LABELS), "problems": bad, "leak_scan": leaks,
        "id_scan": "run" if ids else "not_run", "train_ids": ids["n"] if ids else 0,
        "ok": not bad and nleak == 0 and bool(ids),
    }


def pack_verdict(checks, kokoro_status, asr_status=None):
    """(verdict, counts). HOLD when any check failed or any check other than 'mp4' did not run (e.g. the train-ID
    scan without --train-csv); HOLD_NO_MP4 when only the Kokoro render is missing; GO only with an ASR pass;
    GO_PENDING_OWNER_LISTEN when the MP4 and every check passed but no ASR round trip passed (--asr-python omitted
    or the helper could not run), matching the v5.2.1 UPLOAD_READY_PENDING_OWNER_LISTEN gate."""
    if not isinstance(checks, (list, tuple)) or not all(
            isinstance(c, dict) and isinstance(c.get("check"), str) and c.get("status") in ("pass", "fail", "not_run")
            for c in checks):
        raise RenderFail("checks malformed")
    counts = {k: sum(1 for c in checks if c["status"] == k) for k in ("pass", "fail", "not_run")}
    if asr_status == R.ASR_FAIL:
        return VERDICT_HOLD, counts
    other_not_run = [c for c in checks if c["status"] == "not_run" and c["check"] != "mp4"]
    if counts["fail"] or other_not_run:
        return VERDICT_HOLD, counts
    if kokoro_status != KOKORO_READY:
        return VERDICT_NO_MP4, counts
    if counts["not_run"]:
        return VERDICT_HOLD, counts
    if asr_status != R.ASR_PASS:
        return VERDICT_GO_LISTEN, counts
    return VERDICT_GO, counts


def label_presence(plan, qa_text):
    surf = {"script": script_text(plan), "srt": plan["srt"], "slides": all_slides_text(plan), "qa": qa_text}
    return {lab: {k: lab in v for k, v in surf.items()} for lab in LABELS}


def build_pack(out_dir, ids, model_dir=None, voice=None, asr_python=None, asr_model_dir=None):
    plan = build_plan()
    rep = plan_report(plan, ids)
    if rep["problems"]:
        raise RenderFail("plan: " + "; ".join(rep["problems"][:4]))
    slides = Slides()
    kok = kokoro_preflight(model_dir, voice=voice)
    tools = Tools() if kok["status"] == KOKORO_READY else None
    if not os.path.isdir(out_dir):
        os.mkdir(out_dir, 0o755)
    work = tempfile.mkdtemp(prefix=TMP_PREFIX, dir=tmp_root())
    checks = []

    def add(name, ok, detail):
        checks.append({"check": name, "status": "pass" if ok else "fail", "detail": detail})
    try:
        write_new(os.path.join(out_dir, OUT_SRT), plan["srt"].encode("ascii"))
        png = slides.contact_sheet(plan)
        write_new(os.path.join(out_dir, OUT_SHEET), png)
        w, h, ptexts = png_info_strict(png)
        add("contact_sheet", (w, h) == (TILE_W * SHEET_COLS, TILE_H * SHEET_ROWS) and not ptexts,
            "%dx%d, %d tiles, %d text chunks" % (w, h, len(plan["slots"]), len(ptexts)))
        add("plan", not rep["problems"], "13 shots, %d cues, %.1f s" % (len(plan["cues"]), TOTAL_MS / 1000.0))
        surfaces = {"script": script_text(plan), "srt": plan["srt"], "slides": all_slides_text(plan),
                    "contact_sheet_text_chunks": "\n".join(ptexts)}
        render, mp4_info = None, None
        if kok["status"] == KOKORO_READY:
            engine = R.KokoroEngine(model_dir, voice or R.KOKORO_VOICE)
            narr, timings, speech_wavs = synth_audio(tools, plan, work, engine)
            engine.post_check()
            asr = R.run_asr(plan["slots"], speech_wavs, asr_python, asr_model_dir, tools)
            audio, loud = R.normalise_audio(tools, narr, work)
            vinfo = encode_video(tools, plan, audio, os.path.join(out_dir, OUT_MP4), work)
            mc, mp4_info, msurf = mp4_qa(tools, os.path.join(out_dir, OUT_MP4))
            checks += mc
            surfaces.update(msurf)
            if (asr or {}).get("status") == R.ASR_FAIL:
                add("asr", False, "WER %s > %s" % (asr.get("wer"), R.ASR_WER_MAX))
            render = {"voice": engine.info(), "asr": asr, "audio_timing": timings, "loudness_passes": loud,
                      "video": vinfo, "ffmpeg_version": tools.version()}
        else:
            checks.append({"check": "mp4", "status": "not_run",
                           "detail": "Kokoro local assets missing; MP4 not rendered (fail closed, no substitute "
                                     "voice, nothing downloaded)"})
        qa = {
            "schema": SCHEMA,
            "track": "academic",
            "shots": [{"id": s["id"], "start_ms": s["start_ms"], "end_ms": s["end_ms"], "chapter": s["chapter"]}
                      for s in plan["slots"]],
            "duration_planned_s": TOTAL_MS / 1000.0,
            "hard_cap_s": HARD_CAP_MS / 1000.0,
            "srt": {"cues": len(plan["cues"]), "max_line_chars": MAX_LINE, "max_lines": MAX_LINES,
                    "sha12": sha256_hex(plan["srt"].encode("ascii"))[:12]},
            "kokoro": kok,
            "render": render,
            "mp4": mp4_info,
            "asr": (render or {}).get("asr") or {"status": "not_run", "detail": "no audio rendered"},
            "honesty_labels": list(LABELS),
            "timing_claims": {"script": len(timing_claims(surfaces["script"])),
                              "srt": len(timing_claims(cue_text(plan))),
                              "slides": len(timing_claims(surfaces["slides"]))},
            "id_scan": "run" if ids else "not_run",
            "train_ids_checked": ids["n"] if ids else 0,
            "artifacts": {},
        }
        for name in (OUT_MP4, OUT_SRT, OUT_SHEET):
            p = os.path.join(out_dir, name)
            if os.path.isfile(p):
                with open(p, "rb") as f:
                    data = f.read()
                qa["artifacts"][name] = {"bytes": len(data), "sha256": sha256_hex(data)}
        leak_rows = {k: leak_row(v, ids) for k, v in surfaces.items()}
        qa["checks"] = checks
        draft = json.dumps(qa, sort_keys=True, indent=1, ensure_ascii=True, allow_nan=False)
        leak_rows["qa_json"] = leak_row(draft, ids)
        qa["leak_scan"] = leak_rows
        nleak = sum(v for row in leak_rows.values() for v in row.values())
        add("leak_scan", nleak == 0, "%d hits across %d surfaces" % (nleak, len(leak_rows)))
        add("timing_claims", sum(qa["timing_claims"].values()) == 0, "%d" % sum(qa["timing_claims"].values()))
        if not ids:
            checks.append({"check": "id_scan", "status": "not_run", "detail": "pass --train-csv"})
        pres = label_presence(plan, draft)
        qa["label_presence"] = pres
        add("honesty_labels", all(all(v.values()) for v in pres.values()), "4 labels x 4 surfaces")
        qa["verdict"], qa["counts"] = pack_verdict(checks, kok["status"], (qa["asr"] or {}).get("status"))
        text = json.dumps(qa, sort_keys=True, indent=1, ensure_ascii=True, allow_nan=False) + "\n"
        final = leak_row(text, ids)
        if sum(final.values()):
            raise RenderFail("QA JSON itself would leak: %s" % final)
        write_new(os.path.join(out_dir, OUT_QA), text.encode("ascii"))
        sums = []
        for name in sorted(os.listdir(out_dir)):
            with open(os.path.join(out_dir, name), "rb") as f:
                sums.append("%s  %s\n" % (sha256_hex(f.read()), name))
        write_new(os.path.join(out_dir, OUT_SUMS), "".join(sums).encode("ascii"))
        return qa
    finally:
        shutil.rmtree(work, ignore_errors=True)


# ------------------------------------------------------------------------------------------- redos bench

def _cpu_wall(fn):
    c0, w0 = time.process_time(), time.perf_counter()
    fn()
    return (time.process_time() - c0) * 1000.0, (time.perf_counter() - w0) * 1000.0


def redos_bench(size=256 * 1024):
    cap = MAX_CLAIM_TEXT
    f07 = "".join(chr(0x0300 + (i % 112)) for i in range(cap))  # mixed-CCC mark flood, built untimed
    probes = {
        "timing_over_cap": lambda: _safe(lambda: timing_claims("1" * size)),
        "timing_digits_cap": lambda: timing_claims("1" * cap),
        "timing_commas_cap": lambda: timing_claims("1," * (cap // 2)),
        "timing_space_unit_cap": lambda: timing_claims("1 " * (cap // 2)),
        "timing_near_miss_cap": lambda: timing_claims("12.5 sx" * (cap // 7)),
        "clock_colons_cap": lambda: timing_claims("1:" * (cap // 2)),
        "clock_digits_colon_cap": lambda: timing_claims("12:3" * (cap // 4)),
        "voice_name": lambda: _VOICE_RE.fullmatch("a" * size),
        "filter_names_over_cap": lambda: _safe(lambda: filter_names("," * size)),
        "filter_names_commas_cap": lambda: filter_names("," * MAX_FFMPEG_ARG),
        "filter_names_brackets_cap": lambda: _safe(lambda: filter_names("[" * MAX_FFMPEG_ARG)),
        "filter_names_label_run_cap": lambda: filter_names("scale" + "[a]" * ((MAX_FFMPEG_ARG - 5) // 3)),
        "filter_names_label_tail_cap": lambda: _safe(lambda: filter_names(
            "scale[a]" + " " * (MAX_FFMPEG_ARG - 9) + "x")),
        "filter_names_long_cap": lambda: filter_names("scale=" + "a" * (MAX_FFMPEG_ARG - 6)),
        "guard_ffmpeg_cap": lambda: _safe(lambda: guard_ffmpeg(["ffmpeg", "-vf", "scale@=" * (
            MAX_FFMPEG_ARG // 7)])),
        "guard_ffmpeg_long": lambda: _safe(lambda: guard_ffmpeg(["ffmpeg", "-vf", "scale=" + "1:" * (size // 2)])),
        "guard_ffmpeg_at": lambda: _safe(lambda: guard_ffmpeg(["ffmpeg", "-vf", "scale@" * (size // 6)])),
        "wrap_long_word": lambda: wrap("a" * size),
        "wrap_many_words": lambda: wrap("ab " * (size // 3)),
        "strict_path_long": lambda: _safe(lambda: R.strict_model_dir("/" + "a/" * 2048, "--x")),
        "timing_space_run_cap": lambda: timing_claims("1" + " " * (cap - 2) + "x"),
        "timing_sep_mix_cap": lambda: timing_claims("1" + " -+\t" * ((cap - 2) // 4) + "x"),
        "timing_hyphen_units_cap": lambda: timing_claims("1-secondx " * (cap // 10)),
        "timing_leading_dot_cap": lambda: timing_claims(".5" * (cap // 2)),
        "timing_dot_space_cap": lambda: timing_claims(". " * (cap // 2)),
        "timing_zero_width_cap": lambda: timing_claims("1\u200b" * (cap // 2)),
        "timing_fullwidth_cap": lambda: timing_claims("\uff11\u3000" * (cap // 2)),
        "timing_nfkc_expand_over_cap": lambda: _safe(lambda: timing_claims("\ufdfa" * (cap // 4))),
        "guard_ffmpeg_script_flags": lambda: _safe(lambda: guard_ffmpeg(["ffmpeg"] + ["-filter:v:0", "scale"] * (
            size // 64) + ["-/vf", "x"])),
        "leak_at_flood_256k": lambda: leak_row("a@" * 131072, None),
        "leak_email_flood_256k": lambda: leak_row("a@b.cd " * (size // 7), None),
        "leak_label_run_256k": lambda: leak_row(("a@" + "b" * 63 + ".") * (size // 66), None),
        "leak_non_ascii_256k": lambda: leak_row("\u00e9" * size, None),
        "leak_backslash_256k": lambda: leak_row("\\" * size, None),
        "timing_unicode_hyphen_cap": lambda: timing_claims("12\u2013x " * (cap // 5)),
        "timing_dash_mix_cap": lambda: timing_claims("1" + "\u2010\u2011\u2012\u2013\u2014\u2015\u2212 " * (
            (cap - 2) // 8) + "x"),
        "timing_sci_notation_cap": lambda: timing_claims("1.5e2 sx " * (cap // 9)),
        "timing_sci_exp_run_cap": lambda: timing_claims("1e" + "5" * (cap - 3) + "x"),
        "timing_combining_mark_cap": lambda: timing_claims("1\u0301" * (cap // 2)),
        "timing_enclosing_mark_cap": lambda: timing_claims("12\u20dd x " * (cap // 6)),
        "timing_mark_run_cap": lambda: timing_claims("1" + "\u0301\u20dd\u2010" * ((cap - 2) // 3) + "x"),
        "timing_unicode_hyphen_256k": lambda: _safe(lambda: timing_claims("12\u2013x " * (size // 5))),
        "timing_sci_notation_256k": lambda: _safe(lambda: timing_claims("1e3 msx " * (size // 8))),
        "timing_combining_mark_256k": lambda: _safe(lambda: timing_claims("1\u0301" * (size // 2))),
        "timing_astral_mark_256kib_utf8": lambda: timing_claims("1" + "\U0001d167" * (cap - 3) + "s"),
        "timing_math_digit_sci_256kib_utf8": lambda: timing_claims("\U0001d7cf" * (cap - 6) + "e3 ms"),
        "f07_diverse_marks_64k": lambda: timing_claims(f07),
        "alt_marks_64k": lambda: timing_claims("\u0301\u0323" * (cap // 2)),
        "mc_nonstarter_64k": lambda: timing_claims("\u302e\u1b44" * (cap // 2)),
        "mc_lm_nonstarter_64k": lambda: timing_claims("\u302e\uff9e" * (cap // 2)),
    }
    out = {}
    for name, fn in probes.items():
        cpu, wall = _cpu_wall(fn)
        out[name] = {"cpu_ms": round(cpu, 3), "wall_ms": round(wall, 3)}
    worst = max(max(v["cpu_ms"], v["wall_ms"]) for v in out.values())
    return {"probes": out, "worst_ms": round(worst, 3), "max_ms": REDOS_MAX_MS, "ok": worst <= REDOS_MAX_MS}


def _safe(fn):
    try:
        fn()
    except (RenderFail, Unsafe):
        pass


# ------------------------------------------------------------------------------------------- cli

class _Parser(argparse.ArgumentParser):
    def error(self, message):
        raise Unsafe(message)


def build_parser():
    p = _Parser(prog="v56_render_demo_video.py", add_help=False)
    sub = p.add_subparsers(dest="cmd", parser_class=_Parser)
    pl = sub.add_parser("plan", add_help=False)
    pl.add_argument("--train-csv", default=None)
    pk = sub.add_parser("pack", add_help=False)
    pk.add_argument("--out-dir", required=True)
    pk.add_argument("--train-csv", default=None)
    pk.add_argument("--kokoro-model-dir", default=None)
    pk.add_argument("--voice", default=None)
    pk.add_argument("--asr-python", default=None)
    pk.add_argument("--asr-model-dir", default=None)
    sc = sub.add_parser("scan", add_help=False)
    sc.add_argument("--file", required=True)
    sc.add_argument("--train-csv", default=None)
    sub.add_parser("redos-bench", add_help=False)
    return p


def _emit(obj):
    sys.stdout.write(json.dumps(obj, sort_keys=True, allow_nan=False) + "\n")


def main(argv=None):
    try:
        a = build_parser().parse_args(sys.argv[1:] if argv is None else argv)
        if a.cmd not in ("plan", "pack", "scan", "redos-bench"):
            raise Unsafe("command required: plan, pack, scan or redos-bench")
        if a.cmd == "redos-bench":
            rep = redos_bench()
            _emit(rep)
            return 0 if rep["ok"] else 1
        ids = load_train_ids(a.train_csv) if a.train_csv is not None else None
        if a.cmd == "plan":
            rep = plan_report(build_plan(), ids)
            _emit(rep)
            return 0 if rep["ok"] else 1
        if a.cmd == "scan":
            p = abs_file(a.file, "--file")
            data = read_nofollow(p, MAX_SCAN_BYTES, "--file")
            row = leak_row(data.decode("utf-8", "replace"), ids)
            rep = {"leak_scan": row, "id_scan": "run" if ids else "not_run", "bytes": len(data),
                   "sha12": sha256_hex(data)[:12]}
            _emit(rep)
            return 0 if ids and sum(row.values()) == 0 else 1
        out_dir = check_out_dir(a.out_dir)
        model_dir = real_dir(a.kokoro_model_dir, "--kokoro-model-dir") if a.kokoro_model_dir is not None else None
        if a.voice is not None and not _VOICE_RE.fullmatch(a.voice):
            raise Unsafe("--voice must be a plain Kokoro voice name")
        if (a.asr_python is None) != (a.asr_model_dir is None):
            raise Unsafe("--asr-python and --asr-model-dir go together")
        asr_python = abs_file(a.asr_python, "--asr-python") if a.asr_python is not None else None
        asr_model = real_dir(a.asr_model_dir, "--asr-model-dir") if a.asr_model_dir is not None else None
        _pil()
        try:
            qa = build_pack(out_dir, ids, model_dir, a.voice, asr_python, asr_model)
        except RenderFail as e:
            sys.stderr.write("fail closed: %s\n" % (str(e)[:400],))
            return 1
        _emit({"verdict": qa["verdict"], "counts": qa["counts"], "artifacts": qa["artifacts"],
               "kokoro": qa["kokoro"]["status"]})
        if qa["kokoro"]["status"] != KOKORO_READY:
            sys.stderr.write("fail closed: Kokoro missing: %s\n" % "; ".join(qa["kokoro"]["missing"])[:400])
        elif qa["verdict"] == VERDICT_GO_LISTEN:
            sys.stderr.write("hold: no ASR round trip passed; the owner must listen end to end\n")
        return 0 if qa["verdict"] == VERDICT_GO else 1
    except (Unsafe, RenderFail, OSError, UnicodeError, ValueError) as e:
        sys.stderr.write("error: %s\n" % (str(e)[:200],))
        return 2


if __name__ == "__main__":
    sys.exit(main())
