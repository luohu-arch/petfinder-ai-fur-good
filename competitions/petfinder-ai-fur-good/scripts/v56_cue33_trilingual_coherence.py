#!/usr/bin/env python3
"""PetFinder v5.6 cue-33 patch plan and trilingual coherence checker (Item 744).

Stdlib only, offline, text only. Two jobs:

1. Item 709 finding N-3: cue 33 of the frozen demo SRT ("runs.") shows for 313 ms. This tool reproduces that
   margin from the frozen demo pack (read only, SHA256SUMS checked), computes a deterministic re-wrap and
   re-time plan for cues 32/33 inside shot S12 (cue 33 margin >= 500 ms, total <= 175,000 ms, monotonic, no
   overlap, word sequence unchanged) and can emit the plan plus a patched SRT into an empty directory. The
   patch is for the Kokoro re-render only: the frozen pack is never changed and the video stays
   MP4_HOLD_PENDING_KOKORO.
2. Cross-checks EN/BM/ZH copy, pinned metrics and honesty labels across web/v56, the offline shelter ZIP and
   the canonical Item 734 writeup pack, plus a train-ID firewall (case-sensitive, casefolded, NFKC).

Exit codes: 0 GO, 1 HOLD (JSON report on stdout), 2 refused (stdout empty, one ASCII line on stderr).
No network, no subprocess, no regular expressions, no dynamic code.
"""

import csv
import gc
import hashlib
import io
import json
import os
import stat
import string
import sys
import time
import unicodedata
import zipfile

SCHEMA = "petfinder-v56-cue33-trilingual-coherence/1"
ITEM = 744
TRACK = "academic"
HOLD_STATUS = "MP4_HOLD_PENDING_KOKORO"
QA_VERDICT = "V56_PACK_HOLD_NO_MP4"
KOKORO_STATUS = "KOKORO_MISSING_FAIL_CLOSED"
LABELS = ("NOT_YET_RUN", "UNMEASURED_PENDING_PILOT", "NEEDS_NATIVE_REVIEW", "[simulated]")

# ---------------------------------------------------------------------------------------------- frozen pins
PACK_SUMS_SHA256 = "aa2e6424b81cae0cc61efac209cfefacd717fc76a9ff03b722b2ab949677618a"
SRT_NAME = "v56_demo.en.srt"
QA_NAME = "v56_render_qa.json"
PNG_NAME = "v56_contact_sheet.png"
SUMS_NAME = "SHA256SUMS"
PACK_FILES = (SUMS_NAME, PNG_NAME, SRT_NAME, QA_NAME)
CUE = 33
CUE_BEFORE = (168687, 169000)
CUE_BEFORE_MARGIN = 313
SHOT = "S12"

MIN_MARGIN_MS = 500
TARGET_MARGIN_MS = 1000
STEP_MS = 100
DURATION_CAP_MS = 175000
MAX_CPS = 20.0
MAX_LINE = 42
MAX_LINES = 2
MIN_WORDS = 3
MAX_CUES = 2000

PLAN_NAME = "cue33_patch_plan.json"
PATCHED_NAME = "v56_demo_cue33_patched.en.srt"
EMIT_FILES = (PLAN_NAME, PATCHED_NAME, SUMS_NAME)

WEB_FILES = (("index.html", 5144, "48d1a526424b"), ("app.css", 2030, "c7dda71f5b6b"),
             ("core.js", 35530, "9c63d09140d4"), ("triage.js", 4966, "00760dd3a8af"),
             ("model_v51.js", 249117, "99b4f367d64c"), ("extras.js", 5661, "e6a47b4503b6"),
             ("MANIFEST.json", 823, "1dd9ac582f8a"))
FIRST_LOAD = ("index.html", "app.css", "core.js")
FULL_PAGE = ("index.html", "app.css", "core.js", "triage.js", "model_v51.js", "extras.js")
MODEL_FILE = "model_v51.js"
ZIP_BYTES = 103183
ZIP_SHA256 = "42522554dc85312796c212f736961fdf981c95029ce8166418f756a1382c4956"
ZIP_PREFIX = "petfinder-v56-offline/"
ZIP_EXTRA = ("README_SHELTER.txt", "SHA256SUMS")
WRITEUP_FILE = "v56_writeup_delta.md"
MANIFEST_JSON = "v56_judge_repro_manifest.json"
MANIFEST_MD = "v56_judge_repro_manifest.md"
WRITEUP_FILES = (WRITEUP_FILE, MANIFEST_JSON, MANIFEST_MD, SUMS_NAME)
WRITEUP_SHA256 = {
    WRITEUP_FILE: "6c705026fcbbc5919d6c9ddc49d65e1b63ee7cceb7d19bee96a74d082378311f",
    MANIFEST_JSON: "217e5e93740190fe03972f9e422850337f1f16accda1077a312a9dd10a1927d3",
    MANIFEST_MD: "06dae81fe4c3d4b24d2bb344690dfab35251e203485e5dc6b9b9275e3606e020",
    SUMS_NAME: "5d0e835bf427337de6cc6156c758f27a2fa771c5bd71f0677ddbe4e95a731cb2",
}
TRAIN_SHA256 = "589f0edc5cac"
TRAIN_IDS = 20588
ID_COLUMNS = ("PetID", "RescuerID")

BEGIN = "<!-- WRITEUP-V56-DELTA-BEGIN -->"
END = "<!-- WRITEUP-V56-DELTA-END -->"
WORD_LIMIT = 1500
D5_BARE = "no " + "timers"  # spelled in two parts so this file never carries the bare phrase as one string
D5_FIX = ("no background timers (an opt-in manual stopwatch shows minutes on screen only and stores "
          "nothing)")
CAP_TOKENS = ("65,536 B", "327,680 B", "14 of 14", "connect-src 'none'", "SIM-0001", "SIM-0003")
VIDEO_MARKERS = (".mp4", ".mov", ".webm", ".mkv", "youtube", "youtu.be", "vimeo", "video link", "watch the video")
TESTIMONIAL_MARKERS = ("testimonial:", "testimonial from", "a volunteer said", "the volunteer said", "volunteers said",
                       "staff said",
                       "a shelter said", "the shelter said", "an adopter said", "a user said", "users said",
                       "told us", "loved it", "five stars", "5 stars", "game changer", "game-changer",
                       "changed our lives", "in their words", "quote from")
SIM_TAGS = {"en": ("[simulated]",), "ms": ("[simulasi]", "[simulated]"), "zh": ("[\u6a21\u62df]", "[simulated]")}
LOCALES = ("en", "ms", "zh")
STOPWATCH_KEYS = ("stopwatch_h", "timer_note", "timer_start", "timer_stop")
I18N_BEGIN = "/*I18N-BEGIN*/"
I18N_END = "/*I18N-END*/"

FILE_CAP = 64 * 1024
PNG_CAP = 1024 * 1024
WEB_CAP = 512 * 1024
ZIP_CAP = 256 * 1024
ZIP_ENTRY_CAP = 512 * 1024
TRAIN_CAP = 16 * 1024 * 1024
SUMS_CAP = 4096
SCAN_CAP = 512 * 1024
MAX_HITS = 64
MAX_DEPTH = 64
MAX_INT_DIGITS = 64
REDOS_MAX_MS = 25.0
PATH_MAX = 1024


class Refused(Exception):
    """Unsafe path, bad command line, unreadable or oversized input: exit 2."""


class Malformed(Exception):
    """Malformed input text (SRT, JSON, SUMS); turned into a finding."""


# -------------------------------------------------------------------------------------------------- helpers

def sha256(b):
    return hashlib.sha256(b).hexdigest()


def sha12(b):
    return sha256(b)[:12]


def _finding(code, detail):
    return {"code": code, "detail": detail}


def dumps(obj):
    return json.dumps(obj, sort_keys=True, indent=1, ensure_ascii=True, allow_nan=False) + "\n"


def _no_dup(pairs):
    out = {}
    for k, v in pairs:
        if k in out:
            raise Malformed("duplicate key")
        out[k] = v
    return out


def _no_const(s):
    raise Malformed("non-finite number")


def _int(s):
    if len(s) > MAX_INT_DIGITS:
        raise Malformed("integer too long")
    return int(s)


def _depth_ok(text):
    """Bracket depth outside strings. Linear: each of the 5 next-position cursors only moves forward."""
    depth = 0
    i = 0
    n = len(text)
    find = text.find
    nxt_pos = {ch: -2 for ch in '"[{]}'}
    while i < n:
        nxt = n
        for ch in '"[{]}':
            j = nxt_pos[ch]
            if j != -1 and j < i:
                j = find(ch, i)
                nxt_pos[ch] = j
            if -1 < j < nxt:
                nxt = j
        if nxt == n:
            return True
        c = text[nxt]
        if c == '"':
            k = nxt + 1
            while True:
                k = find('"', k)
                if k < 0:
                    return True  # unterminated: json will reject it
                b = k - 1
                while text[b] == "\\":
                    b -= 1
                if (k - 1 - b) % 2 == 0:
                    break
                k += 1
            i = k + 1
            continue
        if c in "[{":
            depth += 1
            if depth > MAX_DEPTH:
                return False
        else:
            depth -= 1
        i = nxt + 1
    return True


def strict_json(data):
    """bytes -> object; duplicate keys, NaN/Infinity, deep nesting and long integers are Malformed."""
    if not isinstance(data, (bytes, bytearray)):
        raise Malformed("not bytes")
    if len(data) > SCAN_CAP:
        raise Malformed("oversize")
    try:
        text = bytes(data).decode("utf-8")
    except UnicodeDecodeError:
        raise Malformed("not utf-8")
    if not _depth_ok(text):
        raise Malformed("too deep")
    try:
        return json.loads(text, object_pairs_hook=_no_dup, parse_constant=_no_const, parse_int=_int)
    except Malformed:
        raise
    except (ValueError, RecursionError):
        raise Malformed("invalid json")


# ---------------------------------------------------------------------------------------------- path rules

def _components(path):
    return path.split("/")[1:]


def check_path(path, what):
    """Absolute, normalised, no control characters, every component exact-case and not a symlink."""
    if not isinstance(path, str) or not path:
        raise Refused(what + ": empty path")
    if len(path) > PATH_MAX:
        raise Refused(what + ": path too long")
    if any(ord(c) < 32 or ord(c) == 127 for c in path):
        raise Refused(what + ": control character in path")
    if not path.isascii():
        raise Refused(what + ": non-ASCII path")
    if not path.startswith("/") or path == "/":
        raise Refused(what + ": path must be absolute")
    if path.endswith("/") or "//" in path:
        raise Refused(what + ": path not normalised")
    parts = _components(path)
    if any(p in ("", ".", "..") for p in parts):
        raise Refused(what + ": path not normalised")
    cur = ""
    for p in parts:
        parent = cur or "/"
        try:
            names = os.listdir(parent)
        except OSError:
            raise Refused(what + ": cannot list a parent directory")
        if p not in names:
            raise Refused(what + ": missing or wrong-case path component")
        cur = cur + "/" + p
        try:
            st = os.lstat(cur)
        except OSError:
            raise Refused(what + ": cannot stat a path component")
        if stat.S_ISLNK(st.st_mode):
            raise Refused(what + ": symlink in path")
    return path


def inside_git(path):
    cur = path
    while True:
        try:
            os.lstat(os.path.join(cur, ".git"))
            return True
        except OSError:
            pass
        if cur == "/":
            return False
        cur = os.path.dirname(cur)


def read_file(path, cap, what):
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
    try:
        fd = os.open(path, flags)
    except OSError:
        raise Refused(what + ": cannot open")
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode):
            raise Refused(what + ": not a regular file")
        if st.st_size > cap:
            raise Refused(what + ": oversize")
        chunks = []
        total = 0
        while True:
            b = os.read(fd, 65536)
            if not b:
                break
            total += len(b)
            if total > cap:
                raise Refused(what + ": oversize")
            chunks.append(b)
        return b"".join(chunks)
    finally:
        os.close(fd)


def list_dir(path, what):
    check_path(path, what)
    if not stat.S_ISDIR(os.lstat(path).st_mode):
        raise Refused(what + ": not a directory")
    try:
        return sorted(os.listdir(path))
    except OSError:
        raise Refused(what + ": cannot list")


def read_dir_files(path, names, cap_for, what):
    """Exact file set check (case-exact); returns (blobs, finding-or-None)."""
    listing = list_dir(path, what)
    blobs = {}
    finding = None
    if listing != sorted(names):
        finding = _finding("PACK_FILE_SET" if what == "--pack-dir" else "FILE_SET",
                           what + ": expected " + ",".join(sorted(names)) + "; got " + ",".join(listing[:16]))
    for n in names:
        if n in listing:
            blobs[n] = read_file(path + "/" + n, cap_for(n), what + "/" + n)
    return blobs, finding


def empty_out_dir(path, what):
    listing = list_dir(path, what)
    if listing:
        raise Refused(what + ": directory not empty")
    if inside_git(path):
        raise Refused(what + ": directory inside a git checkout")


def write_new(path, data):
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0)
    fd = os.open(path, flags, 0o644)
    try:
        view = memoryview(data)
        while view:
            n = os.write(fd, view)
            view = view[n:]
    finally:
        os.close(fd)


# -------------------------------------------------------------------------------------------------- SHA256SUMS

def parse_sums(data):
    if len(data) > SUMS_CAP:
        raise Malformed("SHA256SUMS oversize")
    try:
        text = data.decode("ascii")
    except UnicodeDecodeError:
        raise Malformed("SHA256SUMS not ASCII")
    if not text.endswith("\n") or "\r" in text or "\n\n" in text:
        raise Malformed("SHA256SUMS line format")
    out = []
    for line in text[:-1].split("\n"):
        if len(line) < 67 or line[64:66] != "  ":
            raise Malformed("SHA256SUMS line format")
        h, name = line[:64], line[66:]
        if any(c not in "0123456789abcdef" for c in h) or not name or "/" in name or name in (".", ".."):
            raise Malformed("SHA256SUMS line format")
        out.append((h, name))
    return out


def sums_bytes(blobs):
    return "".join(sha256(blobs[n]) + "  " + n + "\n" for n in sorted(blobs)).encode("ascii")


def seal_findings(sums, blobs, prefix):
    """Every listed file present with the listed hash; every other blob listed."""
    out = []
    try:
        rows = parse_sums(sums)
    except Malformed as e:
        return [_finding(prefix + "_SUMS_FORMAT", str(e))]
    names = [n for _, n in rows]
    if len(set(names)) != len(names) or sorted(names) != sorted(blobs):
        out.append(_finding(prefix + "_SUMS_SET", "listed " + ",".join(names)))
    for h, n in rows:
        if n in blobs and sha256(blobs[n]) != h:
            out.append(_finding(prefix + "_SUMS_MISMATCH", n))
    return out


# --------------------------------------------------------------------------------------------------- SRT

def _ts(s):
    if (len(s) != 12 or s[2] != ":" or s[5] != ":" or s[8] != ","
            or not (s[0:2] + s[3:5] + s[6:8] + s[9:12]).isdigit()
            or not (s[0:2] + s[3:5] + s[6:8] + s[9:12]).isascii()):
        raise Malformed("bad timestamp")
    h, m, sec, ms = int(s[0:2]), int(s[3:5]), int(s[6:8]), int(s[9:12])
    if m > 59 or sec > 59:
        raise Malformed("bad timestamp")
    return ((h * 60 + m) * 60 + sec) * 1000 + ms


def fmt_ts(ms):
    if not isinstance(ms, int) or ms < 0 or ms >= 100 * 3600 * 1000:
        raise Malformed("timestamp out of range")
    h, r = divmod(ms, 3600000)
    m, r = divmod(r, 60000)
    s, r = divmod(r, 1000)
    return "%02d:%02d:%02d,%03d" % (h, m, s, r)


def parse_srt(data):
    """bytes -> [(index, start_ms, end_ms, (line, ...))]; strict ASCII LF SRT, 1-2 lines of <= 42 chars."""
    if not isinstance(data, (bytes, bytearray)):
        raise Malformed("SRT not bytes")
    if len(data) > FILE_CAP:
        raise Malformed("SRT oversize")
    if not bytes(data).isascii():
        raise Malformed("SRT not ASCII")
    text = bytes(data).decode("ascii")
    if "\r" in text or "\t" in text:
        raise Malformed("SRT CR or TAB")
    if not text.endswith("\n") or text.endswith("\n\n") or text.startswith("\n"):
        raise Malformed("SRT framing")
    blocks = text[:-1].split("\n\n")
    if len(blocks) > MAX_CUES:
        raise Malformed("SRT too many cues")
    cues = []
    for i, block in enumerate(blocks, 1):
        lines = block.split("\n")
        if not 3 <= len(lines) <= 2 + MAX_LINES:
            raise Malformed("SRT cue %d line count" % i)
        if lines[0] != str(i):
            raise Malformed("SRT cue %d index" % i)
        t = lines[1]
        if len(t) != 29 or t[12:17] != " --> ":
            raise Malformed("SRT cue %d timing line" % i)
        start, end = _ts(t[:12]), _ts(t[17:])
        body = tuple(lines[2:])
        for ln in body:
            if not ln or len(ln) > MAX_LINE or ln != ln.strip() or "  " in ln:
                raise Malformed("SRT cue %d text line" % i)
        cues.append((i, start, end, body))
    return cues


def format_srt(cues):
    parts = []
    for idx, start, end, body in cues:
        parts.append("%d\n%s --> %s\n%s\n" % (idx, fmt_ts(start), fmt_ts(end), "\n".join(body)))
    return "\n".join(parts).encode("ascii")


def cue_chars(body):
    return len(" ".join(body))


def cue_cps(cue):
    dur = cue[2] - cue[1]
    return cue_chars(cue[3]) * 1000.0 / dur if dur > 0 else float("inf")


def timing_findings(cues, prefix, cap=DURATION_CAP_MS, min_ms=None):
    out = []
    if not cues:
        return [_finding(prefix + "_EMPTY", "no cues")]
    prev_start = -1
    prev_end = 0
    for idx, start, end, _ in cues:
        if end <= start:
            out.append(_finding(prefix + "_ORDER", "cue %d ends before it starts" % idx))
        if start <= prev_start:
            out.append(_finding(prefix + "_ORDER", "cue %d start not strictly increasing" % idx))
        if start < prev_end:
            out.append(_finding(prefix + "_OVERLAP", "cue %d overlaps the previous cue" % idx))
        if min_ms is not None and end - start < min_ms:
            out.append(_finding(prefix + "_MARGIN", "cue %d shows %d ms < %d ms" % (idx, end - start, min_ms)))
        prev_start, prev_end = start, max(prev_end, end)
    if prev_end > cap:
        out.append(_finding(prefix + "_DURATION", "last cue ends at %d ms > %d ms" % (prev_end, cap)))
    return out[:MAX_HITS]


def words_of(cues):
    return " ".join(" ".join(c[3]) for c in cues).split()


def wrap(words):
    """Greedy wrap into lines of <= MAX_LINE characters; None if more than MAX_LINES lines are needed."""
    lines = []
    cur = ""
    for w in words:
        cand = (cur + " " + w) if cur else w
        if len(cand) <= MAX_LINE:
            cur = cand
        else:
            if not cur:
                return None
            lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return tuple(lines) if 1 <= len(lines) <= MAX_LINES else None


# --------------------------------------------------------------------------------------------- pack checks

def check_pack_blobs(blobs, sums_pin=PACK_SUMS_SHA256):
    """Frozen demo pack blobs -> (findings, cues or None, qa or None)."""
    out = []
    names = sorted(blobs)
    if names != sorted(PACK_FILES):
        out.append(_finding("PACK_FILE_SET", ",".join(names)))
    sums = blobs.get(SUMS_NAME)
    if sums is None:
        return out, None, None
    if sha256(sums) != sums_pin:
        out.append(_finding("PACK_SUMS_PIN", "SHA256SUMS sha12 " + sha12(sums)))
    sealed = {n: b for n, b in blobs.items() if n != SUMS_NAME}
    out.extend(seal_findings(sums, sealed, "PACK"))
    cues = qa = None
    if SRT_NAME in blobs:
        try:
            cues = parse_srt(blobs[SRT_NAME])
        except Malformed as e:
            out.append(_finding("SRT_FORMAT", str(e)))
    if QA_NAME in blobs:
        try:
            qa = strict_json(blobs[QA_NAME])
            if not isinstance(qa, dict):
                raise Malformed("QA not an object")
        except Malformed as e:
            out.append(_finding("QA_MALFORMED", str(e)))
            qa = None
    if cues is not None:
        out.extend(timing_findings(cues, "SRT"))
    if qa is not None:
        out.extend(qa_findings(qa, blobs, cues))
    if cues is not None:
        out.extend(cue_before_findings(cues))
    return out, cues, qa


def _get(d, *keys):
    for k in keys:
        if not isinstance(d, dict) or k not in d:
            return None
        d = d[k]
    return d


def qa_findings(qa, blobs, cues):
    out = []
    if qa.get("schema") != "petfinder-v56-demo-render-qa/1" or qa.get("track") != TRACK:
        out.append(_finding("QA_SCHEMA", "schema or track"))
    srt = blobs.get(SRT_NAME, b"")
    if _get(qa, "srt", "sha12") != sha12(srt) or _get(qa, "artifacts", SRT_NAME, "sha256") != sha256(srt):
        out.append(_finding("QA_SRT_SHA", "QA does not describe the pack SRT"))
    png = blobs.get(PNG_NAME, b"")
    if _get(qa, "artifacts", PNG_NAME, "sha256") != sha256(png):
        out.append(_finding("QA_PNG_SHA", "QA does not describe the contact sheet"))
    if cues is not None and _get(qa, "srt", "cues") != len(cues):
        out.append(_finding("QA_CUE_COUNT", "QA cues %r vs SRT %d" % (_get(qa, "srt", "cues"), len(cues))))
    cap = qa.get("hard_cap_s")
    planned = qa.get("duration_planned_s")
    if cap != 175.0 or not isinstance(planned, (int, float)) or isinstance(planned, bool) or planned > cap:
        out.append(_finding("QA_DURATION", "planned %r cap %r" % (planned, cap)))
    elif cues is not None and int(round(planned * 1000)) != cues[-1][2]:
        out.append(_finding("QA_DURATION", "planned %r s vs SRT end %d ms" % (planned, cues[-1][2])))
    mp4_check = [c for c in qa.get("checks", []) if isinstance(c, dict) and c.get("check") == "mp4"]
    if (qa.get("verdict") != QA_VERDICT or qa.get("mp4") is not None or qa.get("render") is not None
            or _get(qa, "kokoro", "status") != KOKORO_STATUS
            or len(mp4_check) != 1 or mp4_check[0].get("status") != "not_run"):
        out.append(_finding("QA_MP4_HOLD", "the pack must stay " + QA_VERDICT + " with no MP4"))
    if list(qa.get("honesty_labels") or []) != list(LABELS):
        out.append(_finding("QA_LABELS", "honesty labels"))
    if shot_window(qa) is None:
        out.append(_finding("QA_SHOTS", "shot " + SHOT + " missing or malformed"))
    return out


def shot_window(qa):
    shots = qa.get("shots") if isinstance(qa, dict) else None
    if not isinstance(shots, list):
        return None
    hit = [s for s in shots if isinstance(s, dict) and s.get("id") == SHOT]
    if len(hit) != 1:
        return None
    a, b = hit[0].get("start_ms"), hit[0].get("end_ms")
    if type(a) is not int or type(b) is not int or not 0 <= a < b:
        return None
    return a, b


def cue_before_findings(cues):
    if len(cues) < CUE + 1:
        return [_finding("SRT_CUE_COUNT", "%d cues" % len(cues))]
    c = cues[CUE - 1]
    if (c[1], c[2]) != CUE_BEFORE or c[2] - c[1] != CUE_BEFORE_MARGIN:
        return [_finding("CUE33_BEFORE_DRIFT", "cue 33 is %d..%d ms" % (c[1], c[2]))]
    return []


# ------------------------------------------------------------------------------------------------ the plan

def build_plan(cues, window):
    """Re-wrap and re-time cue 32 (donor) and cue 33 (target) inside the shot window.

    Rule: move the fewest trailing donor words into the target so the target has >= MIN_WORDS words (both
    cues still wrap into <= 2 lines of <= 42 characters), then put the 32/33 boundary TARGET_MARGIN_MS before
    the target end, stepping down by STEP_MS to MIN_MARGIN_MS until the donor reads at <= MAX_CPS. Only these
    two cues change; the target end and every other cue stay byte-identical. Returns (patched, info) or
    raises Malformed with the reason.
    """
    if window is None or len(cues) < CUE + 1:
        raise Malformed("PLAN_INPUT")
    d, t = cues[CUE - 2], cues[CUE - 1]
    if d[2] != t[1]:
        raise Malformed("PLAN_NOT_CONTIGUOUS")
    if not (window[0] <= d[1] and t[2] <= window[1]):
        raise Malformed("PLAN_OUTSIDE_SHOT")
    dw = list(" ".join(d[3]).split())
    tw = list(" ".join(t[3]).split())
    moved = 0
    while len(tw) < MIN_WORDS and len(dw) > 1:
        tw.insert(0, dw.pop())
        moved += 1
    dbody, tbody = wrap(dw), wrap(tw)
    if dbody is None or tbody is None:
        raise Malformed("PLAN_WRAP")
    margin = TARGET_MARGIN_MS
    while margin >= MIN_MARGIN_MS:
        boundary = t[2] - margin
        nd = (d[0], d[1], boundary, dbody)
        nt = (t[0], boundary, t[2], tbody)
        if boundary > d[1] and cue_cps(nd) <= MAX_CPS and cue_cps(nt) <= MAX_CPS:
            patched = list(cues)
            patched[CUE - 2] = nd
            patched[CUE - 1] = nt
            info = {"moved_words": moved, "margin_ms": margin, "boundary_ms": boundary,
                    "donor_cps": round(cue_cps(nd), 3), "target_cps": round(cue_cps(nt), 3)}
            return patched, info
        margin -= STEP_MS
    raise Malformed("PLAN_INFEASIBLE")


def patch_findings(before, after, window):
    """Validate a patched cue list against the original."""
    out = timing_findings(after, "PATCH", min_ms=None)
    if len(after) != len(before):
        out.append(_finding("PATCH_SCOPE", "cue count changed"))
        return out
    for i, (b, a) in enumerate(zip(before, after), 1):
        if i in (CUE - 1, CUE):
            continue
        if a != b:
            out.append(_finding("PATCH_SCOPE", "cue %d changed" % i))
    if words_of(after) != words_of(before):
        out.append(_finding("PATCH_WORDS", "word sequence changed"))
    if len(after) >= CUE:
        t = after[CUE - 1]
        d = after[CUE - 2]
        if t[2] - t[1] < MIN_MARGIN_MS:
            out.append(_finding("PATCH_MARGIN", "cue 33 shows %d ms < %d ms" % (t[2] - t[1], MIN_MARGIN_MS)))
        if t[2] != before[CUE - 1][2] or d[1] != before[CUE - 2][1]:
            out.append(_finding("PATCH_SCOPE", "cue 32 start or cue 33 end moved"))
        if window is not None and not (window[0] <= d[1] and t[2] <= window[1]):
            out.append(_finding("PATCH_SCOPE", "cues 32/33 left shot " + SHOT))
        for c in (d, t):
            if cue_cps(c) > MAX_CPS:
                out.append(_finding("PATCH_CPS", "cue %d reads at %.1f cps" % (c[0], cue_cps(c))))
            if not 1 <= len(c[3]) <= MAX_LINES or any(len(x) > MAX_LINE for x in c[3]):
                out.append(_finding("PATCH_WRAP", "cue %d" % c[0]))
    try:
        if parse_srt(format_srt(after)) != after:
            out.append(_finding("PATCH_ROUNDTRIP", "patched SRT does not round-trip"))
    except Malformed as e:
        out.append(_finding("PATCH_ROUNDTRIP", str(e)))
    return out[:MAX_HITS]


def _cue_row(c):
    return {"cue": c[0], "start_ms": c[1], "end_ms": c[2], "start": fmt_ts(c[1]), "end": fmt_ts(c[2]),
            "ms": c[2] - c[1], "text": list(c[3]), "cps": round(cue_cps(c), 3)}


def plan_document(blobs, cues, patched, info, window):
    srt_after = format_srt(patched)
    return {
        "schema": SCHEMA, "item": ITEM, "kind": "cue33-patch-plan", "track": TRACK,
        "source": {"pack_sums_sha12": sha12(blobs[SUMS_NAME]), "srt_sha12": sha12(blobs[SRT_NAME]),
                   "qa_sha12": sha12(blobs[QA_NAME]), "qa_verdict": QA_VERDICT, "finding": "Item 709 N-3"},
        "video": {"status": HOLD_STATUS, "video_link": None, "kokoro": KOKORO_STATUS,
                  "applies_to": "Kokoro re-render only; the frozen demo pack SRT stays unchanged"},
        "rules": {"min_margin_ms": MIN_MARGIN_MS, "target_margin_ms": TARGET_MARGIN_MS, "step_ms": STEP_MS,
                  "duration_cap_ms": DURATION_CAP_MS, "max_cps": MAX_CPS, "max_line_chars": MAX_LINE,
                  "max_lines": MAX_LINES, "min_target_words": MIN_WORDS, "shot": SHOT,
                  "shot_window_ms": list(window)},
        "before": [_cue_row(cues[CUE - 2]), _cue_row(cues[CUE - 1])],
        "after": [_cue_row(patched[CUE - 2]), _cue_row(patched[CUE - 1])],
        "cue33": {"before_ms": cues[CUE - 1][2] - cues[CUE - 1][1],
                  "after_ms": patched[CUE - 1][2] - patched[CUE - 1][1]},
        "plan": info,
        "totals": {"cues": len(patched), "last_end_ms": patched[-1][2], "cap_ms": DURATION_CAP_MS,
                   "min_cue_ms": min(c[2] - c[1] for c in patched),
                   "unchanged_cues": sum(1 for a, b in zip(cues, patched) if a == b)},
        "patched_srt": {"name": PATCHED_NAME, "bytes": len(srt_after), "sha256": sha256(srt_after)},
    }


def plan_doc_findings(doc):
    out = []
    v = doc.get("video") if isinstance(doc, dict) else None
    if not isinstance(v, dict) or v.get("status") != HOLD_STATUS or v.get("video_link") is not None:
        out.append(_finding("PLAN_MP4_HOLD", "plan must keep " + HOLD_STATUS))
    low = dumps(doc).lower()
    if any(m in low for m in VIDEO_MARKERS):
        out.append(_finding("PLAN_MP4_HOLD", "video marker in plan"))
    return out


def cue33_run(blobs, sums_pin=PACK_SUMS_SHA256):
    """-> (findings, plan doc or None, patched srt bytes or None)."""
    findings, cues, qa = check_pack_blobs(blobs, sums_pin)
    if cues is None or qa is None:
        return findings, None, None
    window = shot_window(qa)
    try:
        patched, info = build_plan(cues, window)
    except Malformed as e:
        findings.append(_finding(str(e), "no feasible cue-33 plan"))
        return findings, None, None
    findings.extend(patch_findings(cues, patched, window))
    doc = plan_document(blobs, cues, patched, info, window)
    findings.extend(plan_doc_findings(doc))
    return findings, doc, format_srt(patched)


# ------------------------------------------------------------------------------------------ train-ID scan

class IdIndex(object):
    """Sampled 5-gram index: an ID of length >= 5 at position p covers a position j = 0 (mod 5) in [p, p+4]."""

    def __init__(self, ids):
        self.ids = ids if isinstance(ids, (set, frozenset)) else frozenset(ids)
        self.lengths = tuple(sorted(set(len(i) for i in self.ids)))
        if not self.ids or self.lengths[0] < 5:
            raise Malformed("ID table")
        grams = {}
        for x in self.ids:
            for o in range(5):
                g = x[o:o + 5]
                grams[g] = grams.get(g, 0) | (2 ** o)
        self.grams = grams
        offs = {}
        for g, mask in grams.items():
            if mask not in offs:
                offs[mask] = tuple(o for o in range(5) if (mask // (2 ** o)) % 2)
        self.offs = offs

    def hits(self, view):
        out = []
        get = self.grams.get
        ids = self.ids
        lengths = self.lengths
        offs = self.offs
        n = len(view)
        for j in range(0, n - 4, 5):
            mask = get(view[j:j + 5])
            if mask:
                for o in offs[mask]:
                    p = j - o
                    if p < 0:
                        continue
                    for ln in lengths:
                        s = view[p:p + ln]
                        if len(s) == ln and s in ids:
                            out.append(s)
                            if len(out) >= MAX_HITS:
                                return out
        return out


def id_views(text):
    if len(text) > SCAN_CAP:
        raise Malformed("scan view oversize")
    views = [("cs", text)]
    low = text.casefold()
    if low != text:
        views.append(("ci", low))
    if not text.isascii():
        nf = unicodedata.normalize("NFKC", text)
        if len(nf) > SCAN_CAP:
            raise Malformed("scan view oversize")
        nf = nf.casefold()
        if nf != low:
            views.append(("nfkc", nf))
    return views


def id_findings(index, surfaces):
    """surfaces: [(name, text)] -> TRAIN_ID findings (IDs never echoed, only counts and views)."""
    out = []
    for name, text in surfaces:
        try:
            views = id_views(text)
        except Malformed:
            out.append(_finding("SCAN_OVERSIZE", name))
            continue
        for vname, view in views:
            n = len(index.hits(view))
            if n:
                out.append(_finding("TRAIN_ID", "%s: %d hit(s) in %s view" % (name, n, vname)))
    return out


def load_train_ids(data):
    """train.csv bytes -> set of PetID and RescuerID strings."""
    def lines():
        # line-by-line decode keeps peak memory near the raw size (no whole-file str or UCS-4 StringIO buffer)
        for raw in io.BytesIO(data):
            try:
                yield raw.decode("utf-8")
            except UnicodeDecodeError:
                raise Refused("--train-csv: not UTF-8")

    reader = csv.reader(lines())
    try:
        head = next(reader)
        cols = [head.index(c) for c in ID_COLUMNS]
    except (StopIteration, ValueError, csv.Error):
        raise Refused("--train-csv: missing ID columns")
    ids = set()
    try:
        for row in reader:
            for c in cols:
                if c >= len(row):
                    raise Refused("--train-csv: short row")
                ids.add(row[c])
    except csv.Error:
        raise Refused("--train-csv: malformed CSV")
    for x in ids:
        if not 5 <= len(x) <= 64 or not x.isascii() or not x.isalnum():
            raise Refused("--train-csv: unexpected ID form")
    return ids


# ----------------------------------------------------------------------------------------- trilingual pack

def split_i18n(core_text):
    a = core_text.find(I18N_BEGIN)
    b = core_text.find(I18N_END)
    if a < 0 or b < 0 or b < a or core_text.count(I18N_BEGIN) != 1 or core_text.count(I18N_END) != 1:
        raise Malformed("I18N markers")
    d = strict_json(core_text[a + len(I18N_BEGIN):b].encode("utf-8"))
    if not isinstance(d, dict):
        raise Malformed("I18N not an object")
    for loc, table in d.items():
        if not isinstance(table, dict) or not all(isinstance(v, str) for v in table.values()):
            raise Malformed("I18N table " + str(loc))
    return d


_NUM_TABLE = bytes(c if (48 <= c <= 57 or c == 44) else 32 for c in range(256))


def numbers(s):
    """ASCII digit runs with thousands commas, e.g. '1,000' or '1080'; order-free multiset (C-speed passes)."""
    b = s.encode("ascii", "replace").translate(_NUM_TABLE)
    return sorted(t for t in (x.strip(b",").decode("ascii") for x in b.split()) if t)


def placeholders(s):
    try:
        return sorted(f for _, f, _, _ in string.Formatter().parse(s) if f is not None)
    except ValueError:
        return ["<malformed>"]


def i18n_findings(d):
    out = []
    if sorted(d) != sorted(LOCALES):
        return [_finding("I18N_LOCALES", ",".join(sorted(str(k) for k in d)))], {}
    en = d["en"]
    for loc in ("ms", "zh"):
        if sorted(d[loc]) != sorted(en):
            miss = sorted(set(en) - set(d[loc]))[:8]
            extra = sorted(set(d[loc]) - set(en))[:8]
            out.append(_finding("I18N_KEYS", "%s missing %s extra %s" % (loc, miss, extra)))
    info = {"keys": len(en), "english_sim_leftovers": {}}
    for key in sorted(en):
        vals = [d[loc].get(key) for loc in LOCALES]
        if any(v is None for v in vals):
            continue
        if not (numbers(vals[0]) == numbers(vals[1]) == numbers(vals[2])):
            out.append(_finding("I18N_METRIC_DRIFT", key))
        if not (placeholders(vals[0]) == placeholders(vals[1]) == placeholders(vals[2])):
            out.append(_finding("I18N_PLACEHOLDER", key))
        en_tag = "[simulated]" in vals[0]
        for loc, v in zip(LOCALES[1:], vals[1:]):
            tagged = any(t in v for t in SIM_TAGS[loc])
            if en_tag and not tagged:
                out.append(_finding("I18N_SIM_TAG", "%s.%s lost the simulated label" % (loc, key)))
            if tagged and not en_tag:
                out.append(_finding("I18N_SIM_TAG", "%s.%s has a simulated label English lacks" % (loc, key)))
            if en_tag and SIM_TAGS[loc][0] not in v and "[simulated]" in v:
                info["english_sim_leftovers"].setdefault(loc, []).append(key)
    for loc in LOCALES:
        rs = d[loc].get("review_status", "")
        want = loc != "en"
        if ("NEEDS_NATIVE_REVIEW" in rs) != want:
            out.append(_finding("I18N_NATIVE_REVIEW", loc + ".review_status"))
        if "UNMEASURED_PENDING_PILOT" not in d[loc].get("status_unmeasured", ""):
            out.append(_finding("I18N_UNMEASURED", loc + ".status_unmeasured"))
        if not all(k in d[loc] for k in STOPWATCH_KEYS):
            out.append(_finding("I18N_STOPWATCH", loc + " stopwatch keys"))
    return out[:MAX_HITS], info


def zip_facts(zip_bytes, zip_pin):
    """-> (findings, {name: bytes} of entries without the prefix, facts)."""
    out = []
    if (len(zip_bytes), sha256(zip_bytes)) != zip_pin:
        out.append(_finding("ZIP_PIN", "%d B sha12 %s" % (len(zip_bytes), sha12(zip_bytes))))
    entries = {}
    total = 0
    try:
        with zipfile.ZipFile(io.BytesIO(zip_bytes)) as zf:
            infos = zf.infolist()
            if len(infos) > 32:
                raise Malformed("too many entries")
            names = [i.filename for i in infos]
            want = sorted(ZIP_PREFIX + n for n in [f[0] for f in WEB_FILES] + list(ZIP_EXTRA))
            if sorted(names) != want or len(set(names)) != len(names):
                out.append(_finding("ZIP_ENTRIES", ",".join(sorted(names)[:16])))
            for i in infos:
                if i.file_size > ZIP_ENTRY_CAP or not i.filename.startswith(ZIP_PREFIX):
                    raise Malformed("entry size or name")
                b = zf.read(i)
                if len(b) != i.file_size:
                    raise Malformed("entry size")
                total += len(b)
                entries[i.filename[len(ZIP_PREFIX):]] = b
    except (zipfile.BadZipFile, zipfile.LargeZipFile, Malformed, ValueError, EOFError, OSError,
            NotImplementedError, RuntimeError) as e:
        out.append(_finding("ZIP_MALFORMED", type(e).__name__))
        return out, {}, {"bytes": len(zip_bytes), "sha12": sha12(zip_bytes), "unpacked": 0}
    inner = entries.get("SHA256SUMS")
    if inner is not None:
        sealed = {n: b for n, b in entries.items() if n != "SHA256SUMS"}
        out.extend(seal_findings(inner, sealed, "ZIP"))
    return out, entries, {"bytes": len(zip_bytes), "sha12": sha12(zip_bytes), "unpacked": total,
                          "entries": len(entries)}


def word_count(text):
    return len(text.split())


def delta_body(text):
    a, b = text.find(BEGIN), text.find(END)
    return None if a < 0 or b < a else text[a + len(BEGIN):b]


def delta_words(text):
    body = delta_body(text)
    return word_count(text if body is None else body)


_SPACE_CODES = ([c for c in range(0x80) if not chr(c).isalnum()]
                + [0x00A0, 0x00AB, 0x00B7, 0x00BB, 0x2022, 0x2044, 0x2212, 0x2215, 0x3000, 0x3001, 0x3002]
                + list(range(0x2010, 0x2016)) + list(range(0x2018, 0x2020)) + list(range(0x200B, 0x200E))
                + [0x00AD, 0x2060, 0xFEFF])
_SPACE_TABLE = {c: " " for c in _SPACE_CODES}


def norm_view(text):
    """NFKC, casefold, ASCII punctuation and common typographic marks as spaces, runs collapsed."""
    t = unicodedata.normalize("NFKC", text).casefold().translate(_SPACE_TABLE)
    return " " + " ".join(t.split()) + " "


def writeup_findings(blobs, expect_tokens, pins):
    """Canonical writeup pack checks: seal, canonical bytes, words, labels, D-5, testimonials, video links."""
    out = []
    for n in WRITEUP_FILES:
        if n in blobs and pins is not None and sha256(blobs[n]) != pins.get(n):
            out.append(_finding("WRITEUP_NOT_CANONICAL", n))
    if SUMS_NAME in blobs:
        sealed = {n: b for n, b in blobs.items() if n != SUMS_NAME}
        out.extend(seal_findings(blobs[SUMS_NAME], sealed, "WRITEUP"))
    texts = {}
    for n in (WRITEUP_FILE, MANIFEST_JSON, MANIFEST_MD):
        try:
            texts[n] = blobs[n].decode("utf-8")
        except (KeyError, UnicodeDecodeError):
            out.append(_finding("WRITEUP_FILE", n))
    w = texts.get(WRITEUP_FILE)
    if w is not None:
        body = delta_body(w)
        if body is None:
            out.append(_finding("WRITEUP_MARKERS", "delta markers"))
            body = w
        words = word_count(body)
        if words > WORD_LIMIT:
            out.append(_finding("WRITEUP_WORDS", "%d words > %d" % (words, WORD_LIMIT)))
        for lab in LABELS:
            if lab not in body:
                out.append(_finding("WRITEUP_LABEL", lab))
        for tok in expect_tokens:
            if tok not in body:
                out.append(_finding("WRITEUP_METRIC", tok))
        if " ".join(D5_FIX.split()) not in " ".join(body.split()):
            out.append(_finding("WRITEUP_D5", "opt-in stopwatch wording missing"))
    for n, t in sorted(texts.items()):
        nv = norm_view(t)
        bare = nv.count(" " + D5_BARE + " ")
        if bare:
            out.append(_finding("WRITEUP_D5", "%s: bare phrase x%d" % (n, bare)))
        low = " ".join(unicodedata.normalize("NFKC", t).casefold().split())
        for m in TESTIMONIAL_MARKERS:
            if m in low:
                out.append(_finding("WRITEUP_TESTIMONIAL", "%s: %s" % (n, m)))
        for m in VIDEO_MARKERS:
            if m in low:
                out.append(_finding("WRITEUP_MP4_LINK", "%s: %s" % (n, m)))
    return out[:MAX_HITS], texts


def manifest_findings(text, web_facts, zfacts):
    out = []
    try:
        m = strict_json(text.encode("utf-8"))
        if not isinstance(m, dict):
            raise Malformed("not an object")
    except Malformed as e:
        return [_finding("MANIFEST_MALFORMED", str(e))]
    v = m.get("video")
    if not isinstance(v, dict) or v.get("status") != HOLD_STATUS or v.get("video_link", 0) is not None:
        out.append(_finding("MANIFEST_MP4_HOLD", "video status/link"))
    n3 = _get(m, "video", "n3")
    if (not isinstance(n3, dict) or n3.get("cue") != CUE or (n3.get("start_ms"), n3.get("end_ms")) != CUE_BEFORE
            or n3.get("status") != "N3_OPEN_DEFERRED"):
        out.append(_finding("MANIFEST_N3", "cue 33 record"))
    z = m.get("shelter_zip")
    if (not isinstance(z, dict) or z.get("bytes") != zfacts.get("bytes") or z.get("sha12") != zfacts.get("sha12")
            or z.get("unpacked_bytes") != zfacts.get("unpacked")):
        out.append(_finding("MANIFEST_ZIP", "shelter ZIP facts"))
    lp = m.get("live_page")
    if not isinstance(lp, dict):
        out.append(_finding("MANIFEST_WEB", "live page"))
    else:
        files = lp.get("files")
        got = [(f.get("name"), f.get("bytes"), f.get("sha12")) for f in files if isinstance(f, dict)] \
            if isinstance(files, list) else []
        if got != web_facts["files"]:
            out.append(_finding("MANIFEST_WEB", "file list"))
        if lp.get("first_load_bytes") != web_facts["first_load"] or lp.get("full_page_bytes") != web_facts["full"]:
            out.append(_finding("MANIFEST_WEB", "first-load or full-page bytes"))
    tf = m.get("train_id_firewall")
    if not isinstance(tf, dict) or tf.get("hits") != 0:
        out.append(_finding("MANIFEST_FIREWALL", "train-ID firewall record"))
    return out


def trilingual_run(web, zip_bytes, writeup, ids_index, n_ids, pins=None):
    """Pure core of check-trilingual-pack; pins None means the frozen Item 744 pins."""
    if pins is None:
        pins = {"web": {n: (b, h) for n, b, h in WEB_FILES}, "zip": (ZIP_BYTES, ZIP_SHA256),
                "writeup": WRITEUP_SHA256}
    out = []
    files = []
    for n in [f[0] for f in WEB_FILES]:
        b = web.get(n)
        if b is None:
            out.append(_finding("WEB_FILE_SET", n))
            continue
        files.append((n, len(b), sha12(b)))
        if (len(b), sha12(b)) != pins["web"].get(n):
            out.append(_finding("WEB_PIN", n))
    first = sum(len(web.get(n, b"")) for n in FIRST_LOAD)
    full = sum(len(web.get(n, b"")) for n in FULL_PAGE)
    web_facts = {"files": files, "first_load": first, "full": full}
    i18n_info = {}
    try:
        d = split_i18n(web.get("core.js", b"").decode("utf-8"))
        f, i18n_info = i18n_findings(d)
        out.extend(f)
    except (Malformed, UnicodeDecodeError) as e:
        out.append(_finding("I18N_PARSE", str(e)))
    zf, entries, zfacts = zip_facts(zip_bytes, pins["zip"])
    out.extend(zf)
    for n in [f[0] for f in WEB_FILES]:
        if n in entries and n in web and entries[n] != web[n]:
            out.append(_finding("ZIP_WEB_DRIFT", n))
    tokens = ["{:,} B".format(first), "{:,} B".format(full), "{:,} B".format(zfacts["bytes"]), zfacts["sha12"],
              "{:,} B".format(zfacts["unpacked"]), "{:,} B".format(len(web.get(MODEL_FILE, b""))),
              "{:,}".format(n_ids)] + list(CAP_TOKENS)
    wf, texts = writeup_findings(writeup, tokens, pins["writeup"])
    out.extend(wf)
    if MANIFEST_JSON in texts:
        out.extend(manifest_findings(texts[MANIFEST_JSON], web_facts, zfacts))
    surfaces = []
    for n in sorted(web):
        surfaces.append(("web/" + n, web[n].decode("utf-8", "replace")))
    for n in ZIP_EXTRA:
        if n in entries:
            surfaces.append(("zip/" + n, entries[n].decode("utf-8", "replace")))
    for n in sorted(texts):
        surfaces.append(("writeup/" + n, texts[n]))
    out.extend(id_findings(ids_index, surfaces))
    facts = {"first_load_bytes": first, "full_page_bytes": full, "zip": zfacts, "i18n": i18n_info,
             "writeup_words": delta_words(texts.get(WRITEUP_FILE, "")), "tokens_checked": len(tokens),
             "surfaces_scanned": len(surfaces), "train_ids": n_ids}
    return out, facts


# ------------------------------------------------------------------------------------------------ commands

def _pack_cap(name):
    return PNG_CAP if name == PNG_NAME else (SUMS_CAP if name == SUMS_NAME else FILE_CAP)


def load_pack(pack_dir):
    blobs, fs = read_dir_files(pack_dir, PACK_FILES, _pack_cap, "--pack-dir")
    return blobs, fs


def load_ids(train_csv):
    check_path(train_csv, "--train-csv")
    data = read_file(train_csv, TRAIN_CAP, "--train-csv")
    pin_ok = sha12(data) == TRAIN_SHA256
    ids = load_train_ids(data)
    del data
    return ids, pin_ok


def cmd_verify_cue33_plan(args):
    opts = parse_opts(args, ("--pack-dir",), ())
    blobs, fs = load_pack(opts["--pack-dir"])
    findings, doc, _ = cue33_run(blobs)
    if fs:
        findings.insert(0, fs)
    rep = {"command": "verify-cue33-plan", "schema": SCHEMA, "findings": findings,
           "video": HOLD_STATUS, "status": "CUE33_PLAN_GO" if not findings and doc else "CUE33_PLAN_HOLD"}
    if doc:
        rep["cue33"] = doc["cue33"]
        rep["before"] = doc["before"]
        rep["after"] = doc["after"]
        rep["totals"] = doc["totals"]
        rep["plan"] = doc["plan"]
        rep["patched_srt"] = doc["patched_srt"]
    return rep


def emit_blobs(doc, srt_bytes):
    files = {PLAN_NAME: dumps(doc).encode("ascii"), PATCHED_NAME: srt_bytes}
    files[SUMS_NAME] = sums_bytes(files)
    return files


def cmd_emit_cue33_patch(args):
    opts = parse_opts(args, ("--pack-dir", "--out-dir"), ("--train-csv",))
    out_dir = opts["--out-dir"]
    blobs, fs = load_pack(opts["--pack-dir"])
    empty_out_dir(out_dir, "--out-dir")
    findings, doc, srt_bytes = cue33_run(blobs)
    if fs:
        findings.insert(0, fs)
    rep = {"command": "emit-cue33-patch", "schema": SCHEMA, "video": HOLD_STATUS, "written": []}
    files = emit_blobs(doc, srt_bytes) if doc else {}
    if files and "--train-csv" in opts:
        ids, pin_ok = load_ids(opts["--train-csv"])
        if not pin_ok:
            findings.append(_finding("TRAIN_CSV_PIN", "train.csv sha12 differs from " + TRAIN_SHA256))
        findings.extend(id_findings(IdIndex(ids), [(n, b.decode("ascii")) for n, b in sorted(files.items())]))
        rep["train_ids_checked"] = len(ids)
    rep["findings"] = findings
    if findings or not files:
        rep["status"] = "CUE33_PATCH_HOLD"
        return rep
    for n in EMIT_FILES:
        write_new(out_dir + "/" + n, files[n])
        rep["written"].append({"name": n, "bytes": len(files[n]), "sha12": sha12(files[n])})
    rep["status"] = "CUE33_PATCH_GO"
    return rep


def _web_cap(name):
    return WEB_CAP


def _writeup_cap(name):
    return SUMS_CAP if name == SUMS_NAME else FILE_CAP


def cmd_check_trilingual_pack(args):
    opts = parse_opts(args, ("--web-dir", "--zip-path", "--writeup-dir", "--train-csv"), ())
    web, f1 = read_dir_files(opts["--web-dir"], [f[0] for f in WEB_FILES], _web_cap, "--web-dir")
    check_path(opts["--zip-path"], "--zip-path")
    zip_bytes = read_file(opts["--zip-path"], ZIP_CAP, "--zip-path")
    writeup, f2 = read_dir_files(opts["--writeup-dir"], WRITEUP_FILES, _writeup_cap, "--writeup-dir")
    ids, pin_ok = load_ids(opts["--train-csv"])
    findings = [f for f in (f1, f2) if f]
    if not pin_ok:
        findings.append(_finding("TRAIN_CSV_PIN", "train.csv sha12 differs from " + TRAIN_SHA256))
    if len(ids) != TRAIN_IDS:
        findings.append(_finding("TRAIN_CSV_IDS", "%d IDs" % len(ids)))
    f, facts = trilingual_run(web, zip_bytes, writeup, IdIndex(ids), len(ids))
    findings.extend(f)
    return {"command": "check-trilingual-pack", "schema": SCHEMA, "findings": findings, "facts": facts,
            "video": HOLD_STATUS, "status": "TRILINGUAL_GO" if not findings else "TRILINGUAL_HOLD"}


def cmd_simulate(args):
    opts = parse_opts(args, (), ("--fs-dir",))
    fs_dir = opts.get("--fs-dir")
    if fs_dir is not None:
        empty_out_dir(fs_dir, "--fs-dir")
    rows = run_matrix(fs_dir)
    if fs_dir is not None and list_dir(fs_dir, "--fs-dir"):
        raise Refused("--fs-dir: not left empty")
    bad = [r for r in rows if not r["ok"]]
    digest = sha256(dumps(rows).encode("ascii"))
    return {"command": "simulate-coherence-matrix", "schema": SCHEMA, "scenarios": len(rows),
            "passed": len(rows) - len(bad), "failed": [r["name"] for r in bad], "digest": digest,
            "fs_scenarios": sum(1 for r in rows if r["name"].startswith("fs_")),
            "status": "COHERENCE_MATRIX_GO" if not bad else "COHERENCE_MATRIX_HOLD"}


def cmd_redos(args):
    parse_opts(args, (), ())
    rows = run_redos()
    worst = max(r["ms"] for r in rows)
    return {"command": "redos-bench", "schema": SCHEMA, "probes": len(rows), "worst_ms": round(worst, 3),
            "limit_ms": REDOS_MAX_MS, "rows": rows,
            "status": "REDOS_OK" if worst <= REDOS_MAX_MS else "REDOS_SLOW"}


def parse_opts(args, required, optional):
    allowed = set(required) | set(optional)
    if len(args) % 2:
        raise Refused("options come in --name value pairs")
    opts = {}
    for i in range(0, len(args), 2):
        k, v = args[i], args[i + 1]
        if k not in allowed:
            raise Refused("unknown option")
        if k in opts:
            raise Refused("repeated option")
        if not isinstance(v, str) or v.startswith("-") or not v:
            raise Refused("bad option value")
        opts[k] = v
    for k in required:
        if k not in opts:
            raise Refused("missing option " + k)
    return opts


COMMANDS = {"verify-cue33-plan": cmd_verify_cue33_plan, "emit-cue33-patch": cmd_emit_cue33_patch,
            "check-trilingual-pack": cmd_check_trilingual_pack, "simulate-coherence-matrix": cmd_simulate,
            "redos-bench": cmd_redos}

GO_STATUSES = ("CUE33_PLAN_GO", "CUE33_PATCH_GO", "TRILINGUAL_GO", "COHERENCE_MATRIX_GO", "REDOS_OK")


def _ascii_line(msg):
    msg = "".join(c if 32 <= ord(c) < 127 else "?" for c in str(msg))
    return "error: " + msg[:300] + "\n"


def run_cli(argv, out=None, err=None):
    out = out if out is not None else sys.stdout
    err = err if err is not None else sys.stderr
    try:
        if not isinstance(argv, (list, tuple)) or not argv or not all(isinstance(a, str) for a in argv):
            raise Refused("usage: <command> [--option value ...]")
        cmd = COMMANDS.get(argv[0])
        if cmd is None:
            raise Refused("unknown command")
        rep = cmd(list(argv[1:]))
        text = dumps(rep)
    except Refused as e:
        err.write(_ascii_line(e))
        return 2
    except (Malformed, OSError, MemoryError, RecursionError, ValueError, TypeError, KeyError) as e:
        err.write(_ascii_line("refused: " + type(e).__name__))
        return 2
    out.write(text)
    return 0 if rep.get("status") in GO_STATUSES else 1


# ---------------------------------------------------------------------------------- synthetic fixtures

def syn_cues():
    """35 contiguous cues; 32..35 copy the frozen S12/S13 timing and text, 1..31 are synthetic filler."""
    cues = []
    t = 0
    step = 163500 // 31
    for i in range(1, 32):
        end = t + step if i < 31 else 163500
        cues.append((i, t, end, ("Synthetic cue %d words here." % i,)))
        t = end
    cues.append((32, 163500, 168687, ("Phone timings and shelter results are not",
                                      "measured yet. We report none until a pilot")))
    cues.append((33, 168687, 169000, ("runs.",)))
    cues.append((34, 169000, 171500, ("NOT_YET_RUN | UNMEASURED_PENDING_PILOT",)))
    cues.append((35, 171500, 174500, ("Offline, private, ready for a pilot.",)))
    return cues


def syn_qa(srt, png):
    shots = [{"id": "S%02d" % i, "chapter": "c%d" % i, "start_ms": (i - 1) * 13000, "end_ms": i * 13000}
             for i in range(1, 12)]
    shots[-1]["end_ms"] = 163500
    shots.append({"id": "S12", "chapter": "honesty", "start_ms": 163500, "end_ms": 171500})
    shots.append({"id": "S13", "chapter": "end", "start_ms": 171500, "end_ms": 174500})
    return {"schema": "petfinder-v56-demo-render-qa/1", "track": TRACK, "verdict": QA_VERDICT, "mp4": None,
            "render": None, "kokoro": {"status": KOKORO_STATUS}, "hard_cap_s": 175.0,
            "duration_planned_s": 174.5, "honesty_labels": list(LABELS),
            "checks": [{"check": "mp4", "status": "not_run", "detail": "Kokoro missing"}],
            "srt": {"cues": 35, "sha12": sha12(srt)},
            "artifacts": {SRT_NAME: {"sha256": sha256(srt)}, PNG_NAME: {"sha256": sha256(png)}},
            "shots": shots}


def syn_pack(cues=None, qa_edit=None, srt_bytes=None):
    srt = srt_bytes if srt_bytes is not None else format_srt(cues if cues is not None else syn_cues())
    png = b"\x89PNG\r\n\x1a\nsynthetic"
    qa = syn_qa(srt, png)
    if qa_edit:
        qa_edit(qa)
    qa_b = dumps(qa).encode("ascii")
    sealed = {PNG_NAME: png, SRT_NAME: srt, QA_NAME: qa_b}
    blobs = dict(sealed)
    blobs[SUMS_NAME] = sums_bytes(sealed)
    return blobs


def syn_ids(n=2000):
    return ["zq" + sha256(b"syn%d" % i)[:7] for i in range(n)] + \
           ["zr" + sha256(b"res%d" % i)[:30] for i in range(n // 4)]


SYN_I18N = {
    "en": {"title": "Demo page", "preset": "Square 1080 x 1080", "card": "{name}, {months} months [simulated]",
           "review_status": "Copy status: English is the source text.",
           "status_unmeasured": "UNMEASURED_PENDING_PILOT (not yet measured)",
           "stopwatch_h": "Manual stopwatch", "timer_note": "Opt-in, nothing stored.", "timer_start": "Start",
           "timer_stop": "Stop", "sens": "Per 1,000 users [simulated]"},
    "ms": {"title": "Halaman demo", "preset": "Segi empat 1080 x 1080", "card": "{name}, {months} bulan [simulasi]",
           "review_status": "NEEDS_NATIVE_REVIEW: belum disemak.",
           "status_unmeasured": "UNMEASURED_PENDING_PILOT (belum diukur)",
           "stopwatch_h": "Jam randik", "timer_note": "Pilihan sendiri.", "timer_start": "Mula",
           "timer_stop": "Henti", "sens": "Setiap 1,000 pengguna [simulated]"},
    "zh": {"title": "\u6f14\u793a", "preset": "\u65b9\u5f62 1080 x 1080",
           "card": "{name}\uff0c{months} \u4e2a\u6708 [\u6a21\u62df]",
           "review_status": "NEEDS_NATIVE_REVIEW\uff1a\u672a\u5ba1\u6821\u3002",
           "status_unmeasured": "UNMEASURED_PENDING_PILOT\uff08\u5c1a\u672a\u6d4b\u91cf\uff09",
           "stopwatch_h": "\u79d2\u8868", "timer_note": "\u81ea\u613f\u3002", "timer_start": "\u5f00\u59cb",
           "timer_stop": "\u505c\u6b62", "sens": "\u6bcf 1,000 \u7528\u6237 [simulated]"},
}


def syn_web(i18n=None):
    table = json.dumps(i18n if i18n is not None else SYN_I18N, sort_keys=True, indent=1, ensure_ascii=True)
    core = ("\"use strict\";\nvar I18N = " + I18N_BEGIN + table + I18N_END + ";\n").encode("ascii")
    return {"index.html": b"<!doctype html><title>demo</title>\n", "app.css": b"body{margin:0}\n",
            "core.js": core, "triage.js": b"var T=1;\n", "model_v51.js": b"var M=[1,2,3];\n" * 40,
            "extras.js": b"var X=2;\n", "MANIFEST.json": b"{\"v\":1}\n"}


def syn_zip(web, extra=None, drop=None, override=None):
    readme = b"Shelter quick start: unzip, open index.html.\n"
    files = dict(web)
    files["README_SHELTER.txt"] = readme
    if override:
        files.update(override)
    sealed = {n: b for n, b in files.items() if n != "SHA256SUMS"}
    files["SHA256SUMS"] = sums_bytes({n: b for n, b in sealed.items()})
    if extra:
        files.update(extra)
    if drop:
        files.pop(drop, None)
    bio = io.BytesIO()
    with zipfile.ZipFile(bio, "w", zipfile.ZIP_DEFLATED) as zf:
        for n in sorted(files):
            zi = zipfile.ZipInfo(ZIP_PREFIX + n, date_time=(1980, 1, 1, 0, 0, 0))
            zi.compress_type = zipfile.ZIP_DEFLATED
            zi.external_attr = 0o644 * 0x10000
            zf.writestr(zi, files[n])
    return bio.getvalue()


def syn_zip_unpacked(zb):
    with zipfile.ZipFile(io.BytesIO(zb)) as zf:
        return sum(i.file_size for i in zf.infolist())


def syn_writeup(web, zb, n_ids, body_edit=None, manifest_edit=None):
    first = sum(len(web[n]) for n in FIRST_LOAD)
    full = sum(len(web[n]) for n in FULL_PAGE)
    body = "\n".join([
        "### v5.6 synthetic update",
        "First load is `{:,} B` (budget `65,536 B`); full page `{:,} B` (budget `327,680 B`).".format(first, full),
        "Model `{:,} B`. CSP sets `connect-src 'none'`. Gate 14 of 14. Listings SIM-0001 and SIM-0003.".format(
            len(web[MODEL_FILE])),
        "ZIP `{:,} B`, SHA-256 `{}`, `{:,} B` unpacked.".format(len(zb), sha12(zb), syn_zip_unpacked(zb)),
        "Privacy: " + D5_FIX + ".",
        "We check all {:,} training identifiers.".format(n_ids),
        "- `NOT_YET_RUN`: phone.", "- `UNMEASURED_PENDING_PILOT`: pilot.", "- `NEEDS_NATIVE_REVIEW`: BM/ZH.",
        "- `[simulated]`: money.", ""])
    if body_edit:
        body = body_edit(body)
    wtext = (BEGIN + "\n" + body + END + "\n").encode("utf-8")
    m = {"video": {"status": HOLD_STATUS, "video_link": None,
                   "n3": {"cue": CUE, "start_ms": CUE_BEFORE[0], "end_ms": CUE_BEFORE[1],
                          "status": "N3_OPEN_DEFERRED"}},
         "shelter_zip": {"bytes": len(zb), "sha12": sha12(zb), "unpacked_bytes": syn_zip_unpacked(zb)},
         "live_page": {"files": [{"name": n, "bytes": len(web[n]), "sha12": sha12(web[n])}
                                 for n in [f[0] for f in WEB_FILES]],
                       "first_load_bytes": first, "full_page_bytes": full},
         "train_id_firewall": {"hits": 0, "ids": n_ids}}
    if manifest_edit:
        manifest_edit(m)
    mj = dumps(m).encode("ascii")
    md = b"# Judge manifest\n\nVideo: MP4_HOLD_PENDING_KOKORO.\n"
    sealed = {WRITEUP_FILE: wtext, MANIFEST_JSON: mj, MANIFEST_MD: md}
    blobs = dict(sealed)
    blobs[SUMS_NAME] = sums_bytes(sealed)
    return blobs


def syn_pins(web, zb, writeup):
    return {"web": {n: (len(b), sha12(b)) for n, b in web.items()}, "zip": (len(zb), sha256(zb)),
            "writeup": None if writeup is None else {n: sha256(b) for n, b in writeup.items()}}


# --------------------------------------------------------------------------------------------- the matrix

def _codes(findings):
    return sorted(set(f["code"] for f in findings))


def run_matrix(fs_dir=None):
    rows = []
    ids = syn_ids()
    index = IdIndex(ids)
    leak = ids[7]
    leak_r = ids[-3]

    def add(name, expect, got_codes):
        ok = (not got_codes) if expect == "GO" else (expect in got_codes)
        rows.append({"name": name, "expect": expect, "got": got_codes[:6] if got_codes else ["GO"], "ok": ok})

    # ---- pack and plan
    base = syn_pack()
    pin = sha256(base[SUMS_NAME])

    def pack_case(name, expect, blobs, sums_pin=None):
        f, doc, _ = cue33_run(blobs, sums_pin if sums_pin is not None else sha256(blobs.get(SUMS_NAME, b"")))
        codes = _codes(f)
        if expect == "GO" and doc is not None:
            if doc["cue33"] != {"before_ms": 313, "after_ms": 1000}:
                codes = codes + ["UNEXPECTED_PLAN"]
        add(name, expect, codes)

    pack_case("pack_valid_plan_go", "GO", base)
    pack_case("pack_sums_pin", "PACK_SUMS_PIN", base, sums_pin="0" * 64)
    t = dict(base)
    t[SRT_NAME] = t[SRT_NAME].replace(b"runs.", b"ends.")
    pack_case("pack_srt_tampered", "PACK_SUMS_MISMATCH", t, sums_pin=pin)
    t = dict(base)
    t[QA_NAME] = t[QA_NAME].replace(b"honesty", b"honestx")
    pack_case("pack_qa_tampered", "PACK_SUMS_MISMATCH", t, sums_pin=pin)
    t = dict(base)
    t[SUMS_NAME] = t[SUMS_NAME][:-2]
    pack_case("pack_sums_format", "PACK_SUMS_FORMAT", t)

    def qa_set(path, value):
        def edit(qa):
            d = qa
            for k in path[:-1]:
                d = d[k]
            d[path[-1]] = value
        return edit

    pack_case("qa_srt_sha12_drift", "QA_SRT_SHA", syn_pack(qa_edit=qa_set(("srt", "sha12"), "0" * 12)))
    pack_case("qa_verdict_pack_go", "QA_MP4_HOLD", syn_pack(qa_edit=qa_set(("verdict",), "V56_PACK_GO")))
    pack_case("qa_mp4_present", "QA_MP4_HOLD", syn_pack(qa_edit=qa_set(("mp4",), {"bytes": 1})))
    pack_case("qa_kokoro_ready", "QA_MP4_HOLD", syn_pack(qa_edit=qa_set(("kokoro", "status"), "KOKORO_OK")))
    pack_case("qa_cue_count_drift", "QA_CUE_COUNT", syn_pack(qa_edit=qa_set(("srt", "cues"), 34)))
    pack_case("qa_duration_over_cap", "QA_DURATION", syn_pack(qa_edit=qa_set(("duration_planned_s",), 175.5)))
    pack_case("qa_labels_dropped", "QA_LABELS", syn_pack(qa_edit=qa_set(("honesty_labels",), list(LABELS[:3]))))
    pack_case("qa_shot_missing", "QA_SHOTS", syn_pack(qa_edit=lambda q: q["shots"].pop(11)))
    srt = format_srt(syn_cues())
    for name, bad in (("srt_crlf", srt.replace(b"\n", b"\r\n")),
                      ("srt_bad_index", srt.replace(b"\n\n2\n", b"\n\n7\n", 1)),
                      ("srt_bad_minute", srt.replace(b"00:02:49,000 --> 00:02:51", b"00:02:49,000 --> 00:61:51")),
                      ("srt_long_line", srt.replace(b"runs.", b"runs." + b"x" * 40)),
                      ("srt_three_lines", srt.replace(b"runs.", b"runs.\nmore\nlines")),
                      ("srt_non_ascii", srt.replace(b"runs.", "r\u00fcns.".encode("utf-8"))),
                      ("srt_no_final_lf", srt[:-1]),
                      ("srt_double_space", srt.replace(b"runs.", b"ru  ns."))):
        pack_case(name, "SRT_FORMAT", syn_pack(srt_bytes=bad))
    c = syn_cues()
    c[10] = (c[10][0], c[10][1], c[11][1] + 200, c[10][3])
    pack_case("srt_overlap", "SRT_OVERLAP", syn_pack(cues=c))
    c = syn_cues()
    c[20] = (c[20][0], c[19][1], c[20][2], c[20][3])
    pack_case("srt_non_monotonic", "SRT_ORDER", syn_pack(cues=c))
    c = syn_cues()
    c[5] = (c[5][0], c[5][2], c[5][2], c[5][3])
    pack_case("srt_zero_length", "SRT_ORDER", syn_pack(cues=c))
    c = syn_cues()
    c[-1] = (c[-1][0], c[-1][1], 175200, c[-1][3])
    pack_case("srt_duration_over_cap", "SRT_DURATION", syn_pack(cues=c))
    c = syn_cues()
    c[32] = (33, 168500, 169000, c[32][3])
    c[31] = (32, 163500, 168500, c[31][3])
    pack_case("cue33_before_drift", "CUE33_BEFORE_DRIFT", syn_pack(cues=c))
    pack_case("srt_cue_count_short", "SRT_CUE_COUNT", syn_pack(cues=syn_cues()[:30],
                                                               qa_edit=qa_set(("srt", "cues"), 30)))
    t = dict(base)
    t["extra.txt"] = b"x"
    pack_case("pack_extra_file", "PACK_FILE_SET", t, sums_pin=pin)
    t = dict(base)
    t.pop(PNG_NAME)
    pack_case("pack_missing_file", "PACK_FILE_SET", t, sums_pin=pin)
    t = dict(base)
    t["V56_DEMO.EN.SRT"] = t.pop(SRT_NAME)
    pack_case("pack_wrong_case_name", "PACK_FILE_SET", t, sums_pin=pin)
    for name, qab in (("qa_duplicate_key", b'{"schema": 1, "schema": 2}'), ("qa_nan", b'{"x": NaN}'),
                      ("qa_deep", b"[" * 200 + b"]" * 200), ("qa_long_int", b'{"x": ' + b"9" * 80 + b"}")):
        t = dict(base)
        t[QA_NAME] = qab
        t[SUMS_NAME] = sums_bytes({n: b for n, b in t.items() if n != SUMS_NAME})
        pack_case(name, "QA_MALFORMED", t)

    # ---- patch validation on the synthetic plan
    cues = syn_cues()
    window = (163500, 171500)
    patched, info = build_plan(cues, window)
    add("patch_valid_go", "GO", _codes(patch_findings(cues, patched, window)))
    add("patch_rewrap_moves_two_words", "GO", [] if info["moved_words"] == 2 and patched[32][3] == ("a pilot runs.",)
        else ["UNEXPECTED_REWRAP"])

    def mut(i, start=None, end=None, body=None):
        p = list(patched)
        a = p[i]
        p[i] = (a[0], a[1] if start is None else start, a[2] if end is None else end, a[3] if body is None else body)
        return p

    p = mut(31, end=168600)
    p = list(p)
    p[32] = (33, 168600, 169000, p[32][3])
    add("patch_margin_400", "PATCH_MARGIN", _codes(patch_findings(cues, p, window)))
    add("patch_overlap", "PATCH_OVERLAP", _codes(patch_findings(cues, mut(31, end=168200), window)))
    p = mut(34, end=175001)
    add("patch_duration_over_cap", "PATCH_DURATION", _codes(patch_findings(cues, p, window)))
    add("patch_words_changed", "PATCH_WORDS", _codes(patch_findings(cues, mut(32, body=("a test runs.",)), window)))
    add("patch_other_cue_moved", "PATCH_SCOPE", _codes(patch_findings(cues, mut(10, end=cues[10][2] - 1), window)))
    add("patch_non_monotonic", "PATCH_ORDER", _codes(patch_findings(cues, mut(32, start=163000), window)))
    p = list(patched)
    p[32] = (33, p[32][1], 169400, p[32][3])
    p[33] = (34, 169400, p[33][2], p[33][3])
    add("patch_cue33_end_moved", "PATCH_SCOPE", _codes(patch_findings(cues, p, window)))
    short = list(cues)
    short[31] = (32, 168400, 168687, short[31][3])
    short[30] = (31, short[30][1], 168400, short[30][3])
    try:
        build_plan(short, window)
        add("plan_infeasible_short_donor", "PLAN_INFEASIBLE", [])
    except Malformed as e:
        add("plan_infeasible_short_donor", "PLAN_INFEASIBLE", [str(e)])
    gap = list(cues)
    gap[31] = (32, 163500, 168600, gap[31][3])
    try:
        build_plan(gap, window)
        add("plan_not_contiguous", "PLAN_NOT_CONTIGUOUS", [])
    except Malformed as e:
        add("plan_not_contiguous", "PLAN_NOT_CONTIGUOUS", [str(e)])
    add("patch_roundtrip_go", "GO", [] if parse_srt(format_srt(patched)) == patched else ["PATCH_ROUNDTRIP"])
    f, doc, srt_b = cue33_run(base, pin)
    files1 = emit_blobs(doc, srt_b)
    files2 = emit_blobs(cue33_run(base, pin)[1], cue33_run(base, pin)[2])
    add("emit_deterministic", "GO", [] if files1 == files2 and not seal_findings(
        files1[SUMS_NAME], {n: b for n, b in files1.items() if n != SUMS_NAME}, "EMIT") else ["EMIT_DRIFT"])
    d2 = json.loads(files1[PLAN_NAME].decode("ascii"))
    d2["video"]["status"] = "MP4_READY"
    add("plan_mp4_status_drift", "PLAN_MP4_HOLD", _codes(plan_doc_findings(d2)))
    d2 = json.loads(files1[PLAN_NAME].decode("ascii"))
    d2["video"]["video_link"] = "https://example.invalid/v.mp4"
    add("plan_mp4_link", "PLAN_MP4_HOLD", _codes(plan_doc_findings(d2)))
    add("emit_train_id_leak", "TRAIN_ID", _codes(id_findings(index, [
        (n, b.decode("ascii").replace("a pilot runs.", "a pilot runs " + leak)) for n, b in files1.items()])))

    # ---- trilingual
    web = syn_web()
    zb = syn_zip(web)
    n_ids = len(ids)
    wu = syn_writeup(web, zb, n_ids)

    def tri(name, expect, web_=None, zb_=None, wu_=None, pins_from=None):
        w = web_ if web_ is not None else web
        z = zb_ if zb_ is not None else zb
        u = wu_ if wu_ is not None else wu
        pf = pins_from if pins_from is not None else (w, z, u)
        f, _ = trilingual_run(w, z, u, index, n_ids, syn_pins(*pf))
        add(name, expect, _codes(f))

    tri("tri_valid_go", "GO")

    def i18n_edit(fn):
        t = json.loads(json.dumps(SYN_I18N))
        fn(t)
        w = syn_web(t)
        z = syn_zip(w)
        return w, z, syn_writeup(w, z, n_ids)

    def setv(loc, key, value):
        return lambda t: t[loc].__setitem__(key, value)

    def popv(loc, key):
        return lambda t: t[loc].pop(key)

    for name, expect, fn in (
            ("i18n_metric_drift_ms", "I18N_METRIC_DRIFT", setv("ms", "preset", "Segi 1080 x 1350")),
            ("i18n_metric_drift_zh", "I18N_METRIC_DRIFT", setv("zh", "sens", "\u6bcf 100 [simulated]")),
            ("i18n_placeholder_zh", "I18N_PLACEHOLDER", setv("zh", "card", "{name} [\u6a21\u62df]")),
            ("i18n_missing_key_ms", "I18N_KEYS", popv("ms", "title")),
            ("i18n_extra_key_zh", "I18N_KEYS", setv("zh", "bonus", "x")),
            ("i18n_sim_tag_dropped_ms", "I18N_SIM_TAG", setv("ms", "card", "{name}, {months} bulan")),
            ("i18n_sim_tag_extra_zh", "I18N_SIM_TAG", setv("zh", "title", "\u6f14\u793a [\u6a21\u62df]")),
            ("i18n_native_review_zh", "I18N_NATIVE_REVIEW", setv("zh", "review_status", "ok")),
            ("i18n_native_review_en", "I18N_NATIVE_REVIEW", setv("en", "review_status", "NEEDS_NATIVE_REVIEW")),
            ("i18n_unmeasured_ms", "I18N_UNMEASURED", setv("ms", "status_unmeasured", "diukur")),
            ("i18n_stopwatch_dropped", "I18N_KEYS", popv("ms", "timer_stop")),
            ("i18n_locale_missing", "I18N_LOCALES", lambda t: t.pop("zh"))):
        tri(name, expect, *i18n_edit(fn))
    w2 = dict(web)
    w2["core.js"] = w2["core.js"].replace(I18N_END.encode("ascii"), b"")
    z2 = syn_zip(w2)
    tri("i18n_markers_broken", "I18N_PARSE", w2, z2, syn_writeup(w2, z2, n_ids))
    w2 = dict(web)
    w2["app.css"] = b"body{margin:1px}\n"
    tri("web_pin_tampered", "WEB_PIN", w2, syn_zip(w2), syn_writeup(w2, syn_zip(w2), n_ids), pins_from=(web, zb, wu))
    z2 = syn_zip(web, override={"triage.js": b"var T=2;\n"})
    tri("zip_web_drift", "ZIP_WEB_DRIFT", web, z2, syn_writeup(web, z2, n_ids))
    tri("zip_pin_tampered", "ZIP_PIN", web, zb + b"\x00", None, pins_from=(web, zb, wu))
    z2 = syn_zip(web, extra={"evil.txt": b"x"})
    tri("zip_extra_entry", "ZIP_ENTRIES", web, z2, syn_writeup(web, z2, n_ids))
    z2 = syn_zip(web, extra={"README_SHELTER.txt": b"changed after sealing\n"})
    tri("zip_inner_sums_mismatch", "ZIP_SUMS_MISMATCH", web, z2, syn_writeup(web, z2, n_ids))
    tri("zip_garbage", "ZIP_MALFORMED", web, b"PK\x03\x04garbage" * 10, None)
    first = sum(len(web[n]) for n in FIRST_LOAD)

    def wcase(name, expect, body_edit=None, manifest_edit=None, blobs_edit=None):
        u = syn_writeup(web, zb, n_ids, body_edit, manifest_edit)
        if blobs_edit:
            blobs_edit(u)
        tri(name, expect, web, zb, u)

    wcase("writeup_first_load_drift", "WRITEUP_METRIC",
          lambda b: b.replace("{:,} B".format(first), "{:,} B".format(first + 1)))
    wcase("writeup_zip_sha_drift", "WRITEUP_METRIC", lambda b: b.replace(sha12(zb), "0" * 12))
    wcase("writeup_train_count_drift", "WRITEUP_METRIC",
          lambda b: b.replace("{:,} training".format(n_ids), "{:,} training".format(n_ids - 1)))
    wcase("writeup_word_limit", "WRITEUP_WORDS", lambda b: b + "word " * 1500 + "\n")
    wcase("writeup_word_limit_exact_ok", "GO",
          lambda b: b + "word " * (WORD_LIMIT - word_count(b)) + "\n")
    wcase("writeup_label_missing", "WRITEUP_LABEL", lambda b: b.replace("`NEEDS_NATIVE_REVIEW`", "native"))
    wcase("writeup_d5_bare_regression", "WRITEUP_D5", lambda b: b.replace(D5_FIX, D5_BARE))
    wcase("writeup_d5_bare_fullwidth", "WRITEUP_D5",
          lambda b: b + "\nAlso \uff2e\uff2f  \uff34\uff29\uff2d\uff25\uff32\uff33 here.\n")
    wcase("writeup_d5_bare_dashed", "WRITEUP_D5", lambda b: b + "\nAnd No-Timers at all.\n")
    wcase("writeup_d5_fix_missing", "WRITEUP_D5", lambda b: b.replace(D5_FIX, "an optional stopwatch"))
    wcase("writeup_testimonial", "WRITEUP_TESTIMONIAL", lambda b: b + "\nA volunteer said it saved hours.\n")
    wcase("writeup_mp4_link", "WRITEUP_MP4_LINK", lambda b: b + "\nSee demo.mp4 for the walkthrough.\n")
    wcase("manifest_mp4_status", "MANIFEST_MP4_HOLD",
          manifest_edit=lambda m: m["video"].__setitem__("status", "MP4_READY"))
    wcase("manifest_video_link", "MANIFEST_MP4_HOLD",
          manifest_edit=lambda m: m["video"].__setitem__("video_link", "x"))
    wcase("manifest_n3_drift", "MANIFEST_N3", manifest_edit=lambda m: m["video"]["n3"].__setitem__("end_ms", 169500))
    wcase("manifest_zip_drift", "MANIFEST_ZIP", manifest_edit=lambda m: m["shelter_zip"].__setitem__("bytes", 1))
    wcase("manifest_web_drift", "MANIFEST_WEB",
          manifest_edit=lambda m: m["live_page"].__setitem__("first_load_bytes", 1))
    wcase("manifest_firewall_hits", "MANIFEST_FIREWALL",
          manifest_edit=lambda m: m["train_id_firewall"].__setitem__("hits", 1))

    def reseal_break(u):
        u[MANIFEST_MD] = u[MANIFEST_MD] + b"extra\n"

    u = syn_writeup(web, zb, n_ids)
    reseal_break(u)
    tri("writeup_seal_mismatch", "WRITEUP_SUMS_MISMATCH", web, zb, u, pins_from=(web, zb, syn_writeup(web, zb, n_ids)))
    tri("writeup_not_canonical", "WRITEUP_NOT_CANONICAL", web, zb, syn_writeup(web, zb, n_ids, lambda b: b + "\n"),
        pins_from=(web, zb, wu))
    wcase("train_id_leak_writeup_cs", "TRAIN_ID", lambda b: b + "\nlisting " + leak + "\n")
    wcase("train_id_leak_writeup_ci", "TRAIN_ID", lambda b: b + "\nlisting " + leak.upper() + "\n")
    fw = "".join(chr(ord(ch) + 0xFEE0) for ch in leak_r)
    wcase("train_id_leak_writeup_nfkc", "TRAIN_ID", lambda b: b + "\nrescuer " + fw + "\n")
    w2 = dict(web)
    w2["extras.js"] = b"var X='" + leak.upper().encode("ascii") + b"';\n"
    z2 = syn_zip(w2)
    tri("train_id_leak_web_ci", "TRAIN_ID", w2, z2, syn_writeup(w2, z2, n_ids))
    z2 = syn_zip(web, override={"README_SHELTER.txt": b"ref " + leak.encode("ascii") + b"\n"})
    tri("train_id_leak_zip_readme", "TRAIN_ID", web, z2, syn_writeup(web, z2, n_ids))
    add("train_id_near_miss_go", "GO", _codes(id_findings(index, [("x", leak[:-1] + " " + leak[1:])])))

    # ---- path traps (lexical, always)
    for name, path in (("path_relative", "tmp/x"), ("path_dotdot", "/private/tmp/../tmp"),
                       ("path_double_slash", "/private//tmp"), ("path_trailing_slash", "/private/tmp/"),
                       ("path_control_char", "/private/tmp/a\nb"), ("path_nul", "/private/tmp/a\x00b"),
                       ("path_dot", "/private/./tmp"), ("path_non_ascii", "/private/tmp/\u00e9"),
                       ("path_root", "/"), ("path_empty", "")):
        try:
            check_path(path, "--x")
            add(name, "REFUSED", [])
        except Refused:
            add(name, "REFUSED", ["REFUSED"])
    for name, argv in (("cli_no_args", []), ("cli_unknown_cmd", ["nope"]), ("cli_help", ["--help"]),
                       ("cli_odd_args", ["verify-cue33-plan", "--pack-dir"]),
                       ("cli_unknown_opt", ["redos-bench", "--fast", "1"]),
                       ("cli_repeat_opt", ["simulate-coherence-matrix", "--fs-dir", "/a", "--fs-dir", "/a"]),
                       ("cli_missing_opt", ["emit-cue33-patch", "--pack-dir", "/private/tmp"])):
        o, e = io.StringIO(), io.StringIO()
        rc = run_cli(argv, o, e) if name != "cli_repeat_opt" else _parse_only(argv, o, e)
        add(name, "REFUSED", ["REFUSED"] if rc == 2 and not o.getvalue() and e.getvalue().count("\n") == 1
            and e.getvalue().isascii() else ["rc%d" % rc])

    # ---- path traps on the file system (only with --fs-dir)
    if fs_dir is not None:
        rows.extend(fs_matrix(fs_dir))
    return rows


def _parse_only(argv, o, e):
    try:
        parse_opts(argv[1:], (), ("--fs-dir",))
    except Refused as ex:
        e.write(_ascii_line(ex))
        return 2
    return 0


def fs_matrix(fs_dir):
    rows = []

    def add(name, ok):
        rows.append({"name": name, "expect": "REFUSED", "got": ["REFUSED" if ok else "ACCEPTED"], "ok": ok})

    def refused(fn):
        try:
            fn()
            return False
        except Refused:
            return True

    sub = fs_dir + "/sub"
    os.mkdir(sub)
    try:
        add("fs_wrong_case_component", refused(lambda: check_path(fs_dir + "/SUB", "--x")))
        link = fs_dir + "/lnk"
        os.symlink(sub, link)
        try:
            add("fs_symlink_component", refused(lambda: check_path(link, "--x")))
        finally:
            os.unlink(link)
        write_new(sub + "/f", b"x")
        try:
            add("fs_out_dir_not_empty", refused(lambda: empty_out_dir(sub, "--out-dir")))
            add("fs_out_dir_is_file", refused(lambda: empty_out_dir(sub + "/f", "--out-dir")))
            add("fs_pack_dir_wrong_set", read_dir_files(sub, PACK_FILES, _pack_cap, "--pack-dir")[1] is not None)
        finally:
            os.unlink(sub + "/f")
        os.mkdir(sub + "/.git")
        os.mkdir(sub + "/inner")
        try:
            add("fs_out_dir_inside_git", refused(lambda: empty_out_dir(sub + "/inner", "--out-dir")))
        finally:
            os.rmdir(sub + "/inner")
            os.rmdir(sub + "/.git")
        add("fs_missing_component", refused(lambda: check_path(sub + "/missing", "--x")))
        os.mkdir(sub + "/d")
        try:
            add("fs_read_dir_as_file", refused(lambda: read_file(sub + "/d", FILE_CAP, "--x")))
        finally:
            os.rmdir(sub + "/d")
    finally:
        os.rmdir(sub)
    return rows


# -------------------------------------------------------------------------------------------- ReDoS bench

def _median_ms(fn, gc_on):
    times = []
    was = gc.isenabled()
    try:
        if gc_on:
            gc.enable()
        else:
            gc.disable()
        for _ in range(3):
            t0 = time.perf_counter()
            fn()
            times.append((time.perf_counter() - t0) * 1000.0)
    finally:
        if was:
            gc.enable()
        else:
            gc.disable()
    times.sort()
    return times[len(times) // 2]


def _swallow(fn, *a):
    def run():
        try:
            fn(*a)
        except (Malformed, Refused):
            pass
    return run


def _full_cap_srt(size):
    """A valid SRT of exactly `size` bytes (the parser cap): 10-char cues, last cue padded to fit."""
    cues = []
    total = -1
    i = 1
    while True:
        c = (i, i * 10, i * 10 + 5, ("w" * 10,))
        blen = len(format_srt([c])) + 1
        if total + blen > size - 60:
            break
        cues.append(c)
        total += blen
        i += 1
    head = len(format_srt([(i, i * 10, i * 10 + 5, ("",))])) + 1  # includes the separating blank line
    room = size - total - head  # characters left for the last cue's text (one LF between two lines)
    first = min(MAX_LINE, room)
    body = ("a" * first,) if room <= MAX_LINE else ("a" * first, "a" * (room - first - 1))
    cues.append((i, i * 10, i * 10 + 5, body))
    data = format_srt(cues)
    if len(data) != size:
        raise Malformed("probe size")
    return data


def redos_probes():
    ids = syn_ids()
    index = IdIndex(ids)
    k64, k128, k256 = 64 * 1024, 128 * 1024, 256 * 1024
    cue = b"1\n00:00:00,000 --> 00:00:01,000\nword word word word word\n\n"
    many = (cue * (k64 // len(cue) + 1))[:k64]
    gram = ids[0][:5]
    probes = [
        ("srt_valid_full_cap_64k", parse_srt, _full_cap_srt(k64)),
        ("srt_repeat_index_64k", parse_srt, many),
        ("srt_newlines_64k", parse_srt, b"\n" * k64),
        ("srt_arrows_64k", parse_srt, (b"1\n" + b" --> " * (k64 // 5 + 1))[:k64]),
        ("srt_digits_64k", parse_srt, b"9" * k64),
        ("srt_colons_64k", parse_srt, b":" * k64),
        ("srt_oversize_256k", parse_srt, b"a" * k256),
        ("srt_non_ascii_64k", parse_srt, "\u00e9".encode("utf-8") * (k64 // 2)),
        ("json_open_brackets_256k", strict_json, b"[" * k256),
        ("json_open_braces_256k", strict_json, b'{"a":' * (k256 // 5)),
        ("json_long_string_256k", strict_json, b'"' + b"a" * (k256 - 2) + b'"'),
        ("json_escapes_256k", strict_json, b'"' + b"\\\\" * (k256 // 2 - 1) + b'"'),
        ("json_quotes_backslash_256k", strict_json, b'["' + b'\\"' * (k256 // 2 - 4) + b'"]'),
        ("json_digits_256k", strict_json, b"[" + b"1," * (k256 // 2 - 2) + b"1]"),
        ("json_long_int_256k", strict_json, b"9" * k256),
        ("json_many_keys_128k", strict_json,
         ("{" + ",".join('"k%d":%d' % (i, i) for i in range(12000)) + "}").encode("ascii")),
        ("json_dup_keys_128k", strict_json, b"{" + b'"a":1,' * (k128 // 6 - 1) + b'"a":1}'),
        ("md_words_256k", word_count, "word " * (k256 // 5)),
        ("md_normview_ascii_256k", norm_view, (D5_BARE + ". ") * (k256 // 11)),
        ("md_normview_fullwidth_256k", norm_view, "\uff2e\uff2f " * (k256 // 3)),
        ("md_normview_punct_256k", norm_view, "-" * k256),
        ("md_normview_cjk_128k", norm_view, "\u6a21\u62df" * (k128 // 2)),
        ("md_writeup_scan_256k", lambda t: writeup_findings({WRITEUP_FILE: t.encode("utf-8")}, CAP_TOKENS, None),
         BEGIN + "\n" + "no background " * (k256 // 15) + END),
        ("md_numbers_256k", numbers, "1,0" * (k256 // 3)),
        ("md_placeholders_64k", placeholders, "{a}" * (k64 // 3 + 1)),
        ("md_placeholders_unbalanced_64k", placeholders, "{" * k64),
        ("ids_ascii_a_256k", index.hits, "a" * k256),
        ("ids_gram_flood_256k", index.hits, gram * (k256 // 5)),
        ("ids_hex_256k", index.hits, ("0123456789abcdef" * (k256 // 16))),
        ("ids_views_upper_256k", lambda t: id_findings(index, [("x", t)]), "ZQ0A1B2C3 " * (k256 // 10)),
        ("ids_views_fullwidth_128k", lambda t: id_findings(index, [("x", t)]), "\uff5a\uff51" * (k128 // 2)),
        ("ids_views_mixed_256k", lambda t: id_findings(index, [("x", t)]), ("zq\u00e9" * (k256 // 3))),
        ("sums_oversize_256k", parse_sums, b"0" * k256),
        ("i18n_split_256k", split_i18n, I18N_BEGIN + "{" + '"en":{"a":"b"},' * 0 + '"x":"' + "y" * k256 + '"}'
         + I18N_END),
        ("i18n_missing_end_256k", split_i18n, I18N_BEGIN + "z" * k256),
    ]
    return probes


def run_redos():
    rows = []
    for name, fn, arg in redos_probes():
        run = _swallow(fn, arg)
        run()  # warm-up
        a = _median_ms(run, True)
        b = _median_ms(run, False)
        rows.append({"name": name, "bytes": len(arg), "ms": round(max(a, b), 3)})
    return rows


def main():
    return run_cli(sys.argv[1:])


if __name__ == "__main__":
    sys.exit(main())
