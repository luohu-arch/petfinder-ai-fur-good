#!/usr/bin/env python3
"""v5.2.1 offline demo video renderer and QA (Python 3.9+; pure stdlib core, optional Pillow card backend).

Academic entry. 0 network, 0 GPU. It never writes into the repository: every output goes to a new or empty
--out-dir that must lie outside the checkout, and scratch work happens in a private temp dir that is removed on exit.

Inputs are read through scripts/v521_demo_video_pack.py (imported, not copied): the preflight runs the full pack
check and refuses to render unless the SRT and manifest hashes, the 11 contiguous shots (172.5 s) and the 41 caption
cues (<= 2 lines of <= 42 characters) match the sealed release pack.

  preflight  --repo-root <comp> [--train-csv <csv>]        pack check plus render pins; prints one JSON report
  render     --repo-root <comp> --out-dir <dir> [--train-csv <csv>] [--voice <name>]
             per-shot offline narration (macOS say, AUDIO_BACKEND=macos_say_fallback), rate fitted per shot so the
             speech ends at least 0.10 s before its slot ends (fail closed otherwise), 48 kHz stereo PCM, three-pass
             loudness (loudnorm measure, loudnorm linear, exact gain trim) to -16.0 +/- 0.5 LUFS and <= -1.5 dBTP;
             1920x1080 30 fps cards with burned captions drawn by Pillow (never ffmpeg text filters), H.264 High
             yuv420p crf 20, AAC-LC 48 kHz stereo, +faststart, stripped metadata, -t 172.5; sidecar SRT; then qa.
  qa         --repo-root <comp> --out-dir <dir> [--train-csv <csv>]
             ffprobe stream/format checks, faststart atom order, ebur128 loudness and true peak, volumedetect
             clipping, silencedetect (no silence >= 5 s), blackdetect (no black run > 0.5 s), SRT re-validation,
             a 6x5 contact sheet, and a leak scan of MP4 metadata, SRT, manifest, contact sheet and the QA JSON.

Exit codes: 0 pass; 1 a check failed (fail closed, nothing is reported as ready); 2 bad command line, unsafe path,
missing tool or unreadable input (stdout stays empty).
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
import re
import shutil
import stat
import struct
import subprocess
import sys
import tempfile
import zlib

sys.dont_write_bytecode = True

SCHEMA = "petfinder-v521-demo-render-qa/1"
PACK_FILE = "v521_demo_video_pack.py"
EXPECT_SRT12 = "1b13d02b16ee"
EXPECT_MANIFEST12 = "7f437249da4e"
EXPECT_SHOTS = 11
EXPECT_TOTAL_MS = 172500
EXPECT_NARRATED_MS = 169500
EXPECT_CUES = 41
MAX_LINE = 42
MAX_LINES = 2
CUE_ALIGN_MS = 100

WIDTH, HEIGHT, FPS = 1920, 1080, 30
SLOT_MARGIN_MS = 100
LEAD_MS = 150
FILL_TARGET = 0.96
RATE_START = 185
RATE_MIN = 140
RATE_MAX = 260
FIT_ITERS = 10
SAMPLE_RATE = 48000

LUFS_TARGET = -16.0
LUFS_TOL = 0.5
TP_MAX = -1.5
TP_AIM = -2.0
LRA_MAX = 11.0
DUR_TOL = 0.1
DUR_PREFERRED = 175.0
DUR_CAP = 180.0
SILENCE_DB = -45
SILENCE_MAX_S = 5.0
BLACK_MAX_S = 0.5
CAPTION_BOTTOM_MAX = 988
FOOTER_TOP = 1004
SHEET_COLS, SHEET_ROWS, SHEET_W = 6, 5, 480

AUDIO_BACKEND = "macos_say_fallback"
DEFAULT_VOICE = "Samantha"
OUT_MP4 = "v521_demo.mp4"
OUT_SRT = "v521_demo.en.srt"
OUT_SHEET = "v521_contact_sheet.png"
OUT_QA = "v521_render_qa.json"
OUT_NAMES = (OUT_MP4, OUT_SRT, OUT_SHEET, OUT_QA)

FONT_SANS = "/System/Library/Fonts/HelveticaNeue.ttc"
FONT_DISPLAY = "/System/Library/Fonts/Avenir Next.ttc"
FORBIDDEN_FILTERS = ("subtitles", "ass", "drawtext")
FORMAT_TAGS_OK = ("major_brand", "minor_version", "compatible_brands", "encoder")
STREAM_TAGS_OK = ("language", "handler_name", "vendor_id", "encoder")
_HOME_MARKERS = ("/" + "Users/", "/" + "home/", "C:\\" + "Users\\", "~" + "/")
_TEMP_MARKERS = ("/" + "tmp/", "/" + "private/", "/" + "var/folders", "/" + "var/tmp", "Temp" + "\\")
_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]{1,64}@[A-Za-z0-9-]{1,63}(?:\.[A-Za-z0-9-]{1,63}){1,8}")
_NUM = r"(-?(?:inf|[0-9]+(?:\.[0-9]+)?))"
_SIL_END_RE = re.compile(r"silence_end: " + _NUM + r" \| silence_duration: " + _NUM)
_SIL_START_RE = re.compile(r"silence_start: " + _NUM)
_BLACK_RE = re.compile(r"black_start:" + _NUM + r" black_end:" + _NUM + r" black_duration:" + _NUM)
_MAXVOL_RE = re.compile(r"max_volume: " + _NUM + r" dB")

CHAPTER_LABELS = {
    "title": "Title", "hook": "Why it matters", "live_scoring": "Live scoring", "poster": "Poster",
    "edge_photo": "Edge case: photos", "held_back": "Tried and held back", "cost_ledger": "Cost ledger",
    "judge_leap": "What changed", "pilot": "Pilot protocol", "close": "Thank you",
}
REPO_NAME = "luohu-arch / petfinder-ai-fur-good"
FOOTER_TEXT = "AI Fur Good v5.2.1  -  Academic entry  -  All examples synthetic"


class Unsafe(Exception):
    """Bad input: exit 2."""


class RenderFail(Exception):
    """A fail-closed render or QA condition: exit 1."""


# ------------------------------------------------------------------------------------------- pack + paths

def load_pack(scripts_dir=None):
    d = scripts_dir or os.path.dirname(os.path.abspath(__file__))
    path = os.path.join(d, PACK_FILE)
    if not os.path.isfile(path):
        raise Unsafe("release pack script not found")
    spec = importlib.util.spec_from_file_location("v521_demo_video_pack_render", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def sha256_hex(data):
    return hashlib.sha256(data).hexdigest()


def repo_top(path):
    """Nearest ancestor holding .git (realpath), or None."""
    d = os.path.realpath(path)
    while True:
        if os.path.lexists(os.path.join(d, ".git")):
            return d
        up = os.path.dirname(d)
        if up == d:
            return None
        d = up


def _inside(child, parent):
    return child == parent or child.startswith(parent.rstrip(os.sep) + os.sep)


def _parents(pack, path):
    """The pack's symlinked-parent guard, re-raised as this module's Unsafe (exit 2)."""
    try:
        pack.check_parent_dirs(path)
    except pack.Unsafe as e:
        raise Unsafe(str(e)) from None


def check_out_dir(out, comp, pack):
    """Validate --out-dir. Returns the safe absolute path. Raises Unsafe.

    Absolute, no raw '.'/'..' segments, no control characters, no symlinked parent (macOS /tmp and /var aliases
    excepted), outside the checkout; an existing leaf must be a real (non-symlink) empty directory."""
    if not isinstance(out, str) or not out or any(ord(c) < 32 or ord(c) == 127 for c in out):
        raise Unsafe("--out-dir: bad path")
    if not os.path.isabs(out):
        raise Unsafe("--out-dir must be absolute")
    if any(p in (".", "..") for p in out.split(os.sep)):
        raise Unsafe("--out-dir must not contain '.' or '..' segments")
    out = out.rstrip(os.sep) or os.sep
    if out == os.sep:
        raise Unsafe("--out-dir must not be the filesystem root")
    _parents(pack, out)
    tops = set()
    for t in (repo_top(comp), os.path.realpath(comp)):
        if t:
            tops.add(t)
    parent_real = os.path.realpath(os.path.dirname(out))
    leaf_real = os.path.join(parent_real, os.path.basename(out))
    for t in tops:
        if _inside(leaf_real, t):
            raise Unsafe("--out-dir must be outside the repository")
    if repo_top(parent_real) is not None and os.path.isdir(parent_real):
        raise Unsafe("--out-dir must not lie inside any git checkout")
    if os.path.lexists(out):
        st = os.lstat(out)
        if stat.S_ISLNK(st.st_mode):
            raise Unsafe("--out-dir is a symlink")
        if not stat.S_ISDIR(st.st_mode):
            raise Unsafe("--out-dir exists and is not a directory")
        if os.listdir(out):
            raise Unsafe("--out-dir exists and is not empty")
    elif not os.path.isdir(parent_real):
        raise Unsafe("--out-dir parent does not exist")
    return leaf_real


def check_qa_dir(out, comp, pack):
    """Validate an existing render dir for the standalone qa command."""
    if not isinstance(out, str) or not os.path.isabs(out) or any(p in (".", "..") for p in out.split(os.sep)):
        raise Unsafe("--out-dir must be absolute without '.'/'..'")
    _parents(pack, out)
    st = os.lstat(out)
    if stat.S_ISLNK(st.st_mode) or not stat.S_ISDIR(st.st_mode):
        raise Unsafe("--out-dir must be a real directory")
    real = os.path.realpath(out)
    for t in (repo_top(comp), os.path.realpath(comp)):
        if t and _inside(real, t):
            raise Unsafe("--out-dir must be outside the repository")
    for name in (OUT_MP4, OUT_SRT):
        p = os.path.join(real, name)
        s = os.lstat(p)
        if not stat.S_ISREG(s.st_mode):
            raise Unsafe("%s must be a regular file" % name)
    for name in (OUT_SHEET, OUT_QA):
        if os.path.lexists(os.path.join(real, name)):
            raise Unsafe("%s already exists; refusing to overwrite" % name)
    return real


# ------------------------------------------------------------------------------------------- timing

def tenths_to_ms(s):
    if not isinstance(s, str) or not re.fullmatch(r"(?:0|[1-9][0-9]{0,3})\.[0-9]", s):
        raise RenderFail("bad time %r" % (s,))
    a, b = s.split(".")
    return int(a) * 1000 + int(b) * 100


def shot_slots(manifest):
    """[{id, chapter, start_ms, end_ms, narration, onscreen, visual}] with contiguity and total enforced."""
    shots = manifest.get("shots")
    if not isinstance(shots, list) or len(shots) != EXPECT_SHOTS:
        raise RenderFail("expected %d shots" % EXPECT_SHOTS)
    out = []
    prev = 0
    for i, s in enumerate(shots):
        a, b = tenths_to_ms(s["start"]), tenths_to_ms(s["end"])
        if a != prev:
            raise RenderFail("shot %s starts at %d ms, expected %d (gap or overlap)" % (s.get("id"), a, prev))
        if b <= a:
            raise RenderFail("shot %s ends before it starts" % s.get("id"))
        if s.get("id") != "S%02d" % i:
            raise RenderFail("shot ids out of order")
        out.append({"id": s["id"], "chapter": s["chapter"], "start_ms": a, "end_ms": b,
                    "narration": s["narration"], "onscreen": s["onscreen"], "visual": s["visual"]})
        prev = b
    if prev != EXPECT_TOTAL_MS:
        raise RenderFail("cut is %d ms, expected %d" % (prev, EXPECT_TOTAL_MS))
    narrated = sum(s["end_ms"] - s["start_ms"] for s in out if s["narration"])
    if narrated != EXPECT_NARRATED_MS:
        raise RenderFail("narrated window %d ms, expected %d" % (narrated, EXPECT_NARRATED_MS))
    return out


def fit_budget_ms(slot):
    """Longest speech allowed in a slot: slot - lead-in - 0.10 s margin."""
    return (slot["end_ms"] - slot["start_ms"]) - LEAD_MS - SLOT_MARGIN_MS


def check_fit(timings):
    """timings: [{id, slot_ms, speech_ms}] for narrated shots. Returns a list of errors (empty = fits)."""
    bad = []
    total = 0
    for t in timings:
        total += t["speech_ms"]
        if t["speech_ms"] <= 0:
            bad.append("%s has no audio" % t["id"])
        if LEAD_MS + t["speech_ms"] > t["slot_ms"] - SLOT_MARGIN_MS:
            bad.append("%s speech %d ms + lead %d ms overflows slot %d ms - %d ms" % (
                t["id"], t["speech_ms"], LEAD_MS, t["slot_ms"], SLOT_MARGIN_MS))
    if total > EXPECT_NARRATED_MS:
        bad.append("total speech %d ms > %d ms" % (total, EXPECT_NARRATED_MS))
    return bad


def fit_shot(synth, budget_ms, start=RATE_START):
    """Find a say rate (words per minute) whose speech lasts at most budget_ms, as close to FILL_TARGET of it as the
    rate grid allows. synth(rate) -> duration in ms. Raises RenderFail if no rate up to RATE_MAX fits."""
    if budget_ms <= 0:
        raise RenderFail("no time budget")
    rate = max(RATE_MIN, min(RATE_MAX, int(start)))
    best = None
    tried = {}
    for _ in range(FIT_ITERS):
        d = tried[rate] if rate in tried else synth(rate)
        tried[rate] = d
        if d <= budget_ms and (best is None or d > best[1]):
            best = (rate, d)
        if d <= budget_ms and d >= budget_ms * (FILL_TARGET - 0.05):
            return rate, d
        want = int(round(rate * d / (budget_ms * FILL_TARGET)))
        if want == rate:
            want = rate + (2 if d > budget_ms else -2)
        want = max(RATE_MIN, min(RATE_MAX, want))
        if want in tried:
            break
        rate = want
    if best is not None:
        return best
    raise RenderFail("speech does not fit %d ms even at %d wpm (fail closed)" % (budget_ms, RATE_MAX))


def frame_ms(f):
    return (f * 1000) // FPS


def frame_count():
    return EXPECT_TOTAL_MS * FPS // 1000


def segment_timeline(slots, cues):
    """Runs [(first_frame, last_frame_exclusive, shot_index, cue_index_or_None)] covering every frame."""
    runs = []
    si = ci = 0
    for f in range(frame_count()):
        t = frame_ms(f)
        while si + 1 < len(slots) and t >= slots[si]["end_ms"]:
            si += 1
        while ci < len(cues) and t >= cues[ci][1]:
            ci += 1
        cue = ci if ci < len(cues) and cues[ci][0] <= t < cues[ci][1] else None
        key = (si, cue)
        if runs and runs[-1][2:] == key:
            runs[-1] = (runs[-1][0], f + 1) + key
        else:
            runs.append((f, f + 1) + key)
    return runs


def validate_cues(cues, slots):
    """Errors for SRT cues [(a_ms, b_ms, lines)] against the shot slots."""
    bad = []
    if len(cues) != EXPECT_CUES:
        bad.append("%d cues, expected %d" % (len(cues), EXPECT_CUES))
    prev = 0
    for n, (a, b, lines) in enumerate(cues, 1):
        if not 0 <= a < b <= EXPECT_TOTAL_MS:
            bad.append("cue %d outside [0, %d]" % (n, EXPECT_TOTAL_MS))
        if a < prev:
            bad.append("cue %d overlaps the previous cue" % n)
        prev = b
        if not 1 <= len(lines) <= MAX_LINES:
            bad.append("cue %d has %d lines" % (n, len(lines)))
        for ln in lines:
            if len(ln) > MAX_LINE or not ln.strip():
                bad.append("cue %d line length %d" % (n, len(ln)))
            if any(not 32 <= ord(c) < 127 for c in ln):
                bad.append("cue %d non-ASCII" % n)
        owner = [s for s in slots if s["start_ms"] <= a < s["end_ms"]]
        if not owner or b > owner[0]["end_ms"] or not owner[0]["narration"]:
            bad.append("cue %d crosses a shot boundary or sits in a silent shot" % n)
    for s in slots:
        if not s["narration"]:
            continue
        mine = [c for c in cues if s["start_ms"] <= c[0] < s["end_ms"]]
        if not mine:
            bad.append("%s has no cue" % s["id"])
            continue
        if abs(mine[0][0] - s["start_ms"]) > CUE_ALIGN_MS:
            bad.append("%s first cue starts %d ms from the shot start" % (s["id"], mine[0][0] - s["start_ms"]))
        if abs(mine[-1][1] - s["end_ms"]) > CUE_ALIGN_MS:
            bad.append("%s last cue ends %d ms from the shot end" % (s["id"], mine[-1][1] - s["end_ms"]))
    return bad


# ------------------------------------------------------------------------------------------- preflight

def preflight(comp, pack, ids_by_len=None):
    """Run the release pack checks read-only and pin the render inputs. Returns (ok, report, plan_or_None)."""
    code, rep, srt, manifest = pack.run(comp, ids_by_len)
    fails = [c["check"] for c in rep["checks"] if c["status"] == "fail"]
    checks = []

    def add(name, ok, detail):
        checks.append({"check": name, "status": "pass" if ok else "fail", "detail": detail})

    add("pack_checks", not fails and code in (0, 3), "pack verdict %s, %s" % (rep["verdict"], json.dumps(rep["counts"],
                                                                                                    sort_keys=True)))
    if ids_by_len is not None:
        add("pack_leaks_with_ids", code == 0, "pack exit %d with --train-csv" % code)
    plan = None
    if srt is not None and manifest is not None:
        s12 = sha256_hex(srt.encode("utf-8"))[:12]
        m12 = sha256_hex(pack.canonical_json(manifest).encode("utf-8"))[:12]
        add("srt_pin", s12 == EXPECT_SRT12, "srt %s (expect %s)" % (s12, EXPECT_SRT12))
        add("manifest_pin", m12 == EXPECT_MANIFEST12, "manifest %s (expect %s)" % (m12, EXPECT_MANIFEST12))
        try:
            slots = shot_slots(manifest)
            add("shots", True, "%d contiguous shots, %.1f s" % (len(slots), EXPECT_TOTAL_MS / 1000.0))
        except (RenderFail, KeyError) as e:
            slots = None
            add("shots", False, str(e))
        try:
            cues = pack.parse_srt(srt)
        except Exception as e:  # pack raises its own ScriptError
            cues = None
            add("cues", False, "srt parse: %s" % e)
        if slots is not None and cues is not None:
            bad = validate_cues(cues, slots)
            add("cues", not bad, "; ".join(bad[:4]) or "%d cues, <= %d lines of <= %d chars, aligned to shots" % (
                len(cues), MAX_LINES, MAX_LINE))
            plan = {"slots": slots, "cues": cues, "srt": srt, "manifest": manifest, "srt12": s12, "manifest12": m12,
                    "links": list(pack.PINNED_URLS)}
    else:
        add("pack_outputs", False, "pack refused to build the SRT/manifest")
    ok = all(c["status"] == "pass" for c in checks)
    report = {"schema": SCHEMA + "#preflight", "verdict": "V521_RENDER_PREFLIGHT_GO" if ok else
              "V521_RENDER_PREFLIGHT_HOLD", "checks": checks,
              "pack": {"verdict": rep["verdict"], "counts": rep["counts"]}}
    return ok, report, (plan if ok else None)


# ------------------------------------------------------------------------------------------- parsers (pure)

def parse_loudnorm_json(text):
    """The last {...} block that loudnorm prints with print_format=json."""
    end = text.rfind("}")
    start = text.rfind("{", 0, end)
    if start < 0 or end < 0:
        raise RenderFail("loudnorm printed no JSON")
    try:
        d = json.loads(text[start:end + 1])
    except ValueError:
        raise RenderFail("loudnorm JSON unreadable") from None
    for k in ("input_i", "input_tp", "input_lra", "input_thresh", "target_offset"):
        if k not in d:
            raise RenderFail("loudnorm JSON lacks %s" % k)
    return d


def parse_ebur128(text):
    """Integrated loudness, LRA and true peak from the ebur128 Summary block."""
    i = text.rfind("Summary:")
    if i < 0:
        raise RenderFail("ebur128 printed no summary")
    s = text[i:]
    out = {}
    for key, pat in (("integrated_lufs", r"I:\s+" + _NUM + r" LUFS"), ("lra_lu", r"LRA:\s+" + _NUM + r" LU"),
                     ("true_peak_dbtp", r"True peak:\s+Peak:\s+" + _NUM + r" dBFS")):
        m = re.search(pat, s)
        if not m:
            raise RenderFail("ebur128 summary lacks %s" % key)
        out[key] = float(m.group(1))
    return out


def parse_silence(text, total_s=EXPECT_TOTAL_MS / 1000.0):
    """[(start, end, duration)] from silencedetect; an unterminated run ends at total_s."""
    runs = []
    pending = None
    for line in text.splitlines():
        m = _SIL_START_RE.search(line)
        if m:
            pending = float(m.group(1))
            continue
        m = _SIL_END_RE.search(line)
        if m:
            end, dur = float(m.group(1)), float(m.group(2))
            runs.append((end - dur, end, dur))
            pending = None
    if pending is not None:
        runs.append((pending, total_s, total_s - pending))
    return runs


def parse_black(text):
    return [tuple(float(x) for x in m.groups()) for m in _BLACK_RE.finditer(text)]


def parse_maxvol(text):
    m = None
    for m in _MAXVOL_RE.finditer(text):
        pass
    if m is None:
        raise RenderFail("volumedetect printed no max_volume")
    return float(m.group(1))


def mp4_top_atoms(data):
    """Top-level box types of an MP4 byte string (or its head and tail), stopping at the first malformed box."""
    out = []
    i = 0
    n = len(data)
    while i + 8 <= n:
        size, typ = struct.unpack(">I4s", data[i:i + 8])
        hdr = 8
        if size == 1:
            if i + 16 > n:
                break
            size = struct.unpack(">Q", data[i + 8:i + 16])[0]
            hdr = 16
        elif size == 0:
            size = n - i
        if size < hdr:
            break
        out.append(typ.decode("latin-1"))
        i += size
    return out


def mp4_atoms_file(path):
    """(types, moov_bytes) walking the file box by box without reading mdat."""
    types = []
    moov = b""
    total = os.path.getsize(path)
    with open(path, "rb") as f:
        pos = 0
        while pos + 8 <= total:
            f.seek(pos)
            h = f.read(16)
            size, typ = struct.unpack(">I4s", h[:8])
            if size == 1:
                size = struct.unpack(">Q", h[8:16])[0]
            elif size == 0:
                size = total - pos
            if size < 8:
                break
            t = typ.decode("latin-1")
            types.append(t)
            if t == "moov" and size <= 64 * 1024 * 1024:
                f.seek(pos)
                moov = f.read(size)
            pos += size
    return types, moov


def faststart_ok(types):
    return "moov" in types and "mdat" in types and types.index("moov") < types.index("mdat")


def png_info(data):
    """(width, height, [text chunk payloads]) of a PNG byte string."""
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        raise RenderFail("not a PNG")
    i = 8
    w = h = None
    texts = []
    while i + 8 <= len(data):
        ln, typ = struct.unpack(">I4s", data[i:i + 8])
        body = data[i + 8:i + 8 + ln]
        if typ == b"IHDR":
            w, h = struct.unpack(">II", body[:8])
        elif typ == b"tEXt":
            texts.append(body.decode("latin-1"))
        elif typ == b"zTXt":
            k, _, rest = body.partition(b"\x00")
            texts.append(k.decode("latin-1") + " " + zlib.decompress(rest[1:]).decode("latin-1"))
        elif typ == b"iTXt":
            texts.append(body.decode("utf-8", "replace"))
        elif typ in (b"eXIf", b"iCCP"):
            texts.append(typ.decode("ascii") + " chunk present")
        i += 12 + ln
        if typ == b"IEND":
            break
    return w, h, texts


def check_probe(probe):
    """Checks on ffprobe -show_format -show_streams JSON. Returns (checks, summary)."""
    checks = []

    def add(name, ok, detail):
        checks.append({"check": name, "status": "pass" if ok else "fail", "detail": detail})

    streams = probe.get("streams") or []
    fmt = probe.get("format") or {}
    v = [s for s in streams if s.get("codec_type") == "video"]
    a = [s for s in streams if s.get("codec_type") == "audio"]
    add("stream_count", len(v) == 1 and len(a) == 1 and len(streams) == 2,
        "%d video, %d audio, %d total" % (len(v), len(a), len(streams)))
    summary = {}
    if v:
        v = v[0]
        summary["video"] = {k: v.get(k) for k in ("codec_name", "profile", "pix_fmt", "width", "height",
                                                   "r_frame_rate", "avg_frame_rate", "nb_frames")}
        add("video_codec", v.get("codec_name") == "h264" and v.get("profile") == "High",
            "%s %s" % (v.get("codec_name"), v.get("profile")))
        add("video_size", (v.get("width"), v.get("height")) == (WIDTH, HEIGHT),
            "%sx%s" % (v.get("width"), v.get("height")))
        add("video_pix_fmt", v.get("pix_fmt") == "yuv420p", str(v.get("pix_fmt")))
        add("video_fps", v.get("r_frame_rate") == "30/1" and v.get("avg_frame_rate") == "30/1",
            "%s / %s" % (v.get("r_frame_rate"), v.get("avg_frame_rate")))
    if a:
        a = a[0]
        summary["audio"] = {k: a.get(k) for k in ("codec_name", "profile", "sample_rate", "channels",
                                                   "channel_layout")}
        add("audio_codec", a.get("codec_name") == "aac" and a.get("profile") == "LC",
            "%s %s" % (a.get("codec_name"), a.get("profile")))
        add("audio_format", str(a.get("sample_rate")) == str(SAMPLE_RATE) and a.get("channels") == 2,
            "%s Hz, %s ch" % (a.get("sample_rate"), a.get("channels")))
    try:
        dur = float(fmt.get("duration"))
    except (TypeError, ValueError):
        dur = -1.0
    summary["duration_s"] = dur
    target = EXPECT_TOTAL_MS / 1000.0
    add("duration", abs(dur - target) <= DUR_TOL and dur <= DUR_PREFERRED and dur <= DUR_CAP,
        "%.3f s (target %.1f +/- %.1f, preferred <= %.1f, cap %.1f)" % (dur, target, DUR_TOL, DUR_PREFERRED, DUR_CAP))
    extra = sorted(k for k in (fmt.get("tags") or {}) if k not in FORMAT_TAGS_OK)
    for s in streams:
        extra += sorted("%s:%s" % (s.get("codec_type"), k) for k in (s.get("tags") or {}) if k not in STREAM_TAGS_OK)
    add("metadata_stripped", not extra, "unexpected tags: %s" % extra if extra else "only container/codec tags")
    return checks, summary


def probe_text(probe):
    """Every tag key and value of the probe, for the leak scan."""
    parts = []
    for blob in [probe.get("format") or {}] + list(probe.get("streams") or []):
        for k, val in sorted((blob.get("tags") or {}).items()):
            parts.append("%s=%s" % (k, val))
    return "\n".join(parts)


def leak_hits(text, ids_by_len=None, commercial=()):
    """Counts of leak classes in text."""
    low = text.casefold()
    out = {
        "emails": len(_EMAIL_RE.findall(text)),
        "home_paths": sum(low.count(m.casefold()) for m in _HOME_MARKERS),
        "temp_paths": sum(low.count(m.casefold()) for m in _TEMP_MARKERS),
        "commercial_terms": sum(low.count(t.casefold()) for t in commercial),
        "non_ascii": sum(1 for c in text if ord(c) > 126 or (ord(c) < 32 and c not in "\n\t\r")),
        "ids": 0,
    }
    if ids_by_len:
        n = 0
        for ln, ids in ids_by_len.items():
            for i in range(len(low) - ln + 1):
                if low[i:i + ln] in ids:
                    n += 1
        out["ids"] = n
    return out


def guard_filters(argv):
    """Refuse any ffmpeg command that would use the missing libass/freetype text filters."""
    for a in argv:
        for f in FORBIDDEN_FILTERS:
            if re.search(r"(?:^|[,;\[\]])\s*" + f + r"\s*=", str(a)):
                raise RenderFail("ffmpeg filter %s= is not available offline here" % f)
    return argv


# ------------------------------------------------------------------------------------------- tools

class Tools:
    def __init__(self, need_say=True):
        self.ffmpeg = shutil.which("ffmpeg")
        self.ffprobe = shutil.which("ffprobe")
        self.say = shutil.which("say") if need_say else None
        if not self.ffmpeg or not self.ffprobe or (need_say and not self.say):
            raise Unsafe("ffmpeg, ffprobe%s must be on PATH" % (" and say" if need_say else ""))

    def run(self, argv, timeout=1800, data=None):
        guard_filters(argv)
        p = subprocess.run(argv, input=data, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=timeout,
                           stdin=None if data is not None else subprocess.DEVNULL)
        if p.returncode != 0:
            raise RenderFail("%s exited %d: %s" % (os.path.basename(argv[0]), p.returncode,
                                                   p.stderr.decode("utf-8", "replace")[-300:]))
        return p.stdout.decode("utf-8", "replace"), p.stderr.decode("utf-8", "replace")

    def ff(self, *args, **kw):
        return self.run([self.ffmpeg, "-hide_banner", "-nostdin", "-y"] + list(args), **kw)

    def probe_json(self, path):
        out, _ = self.run([self.ffprobe, "-v", "error", "-show_format", "-show_streams", "-of", "json", path])
        return json.loads(out)

    def duration_ms(self, path):
        out, _ = self.run([self.ffprobe, "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", path])
        return int(round(float(out.strip()) * 1000))

    def version(self):
        out, _ = self.run([self.ffmpeg, "-hide_banner", "-version"])
        m = re.match(r"ffmpeg version ([0-9][0-9A-Za-z.]*)", out)
        return m.group(1) if m else "unknown"


# ------------------------------------------------------------------------------------------- audio

def synth_audio(tools, slots, work, voice):
    """Per-shot narration: fit a say rate per shot, then 48 kHz stereo PCM padded to the exact slot length."""
    parts = []
    timings = []
    for s in slots:
        slot_ms = s["end_ms"] - s["start_ms"]
        fit = os.path.join(work, "%s_fit.wav" % s["id"])
        if not s["narration"]:
            tools.ff("-f", "lavfi", "-i", "anullsrc=r=%d:cl=stereo" % SAMPLE_RATE, "-t", "%.3f" % (slot_ms / 1000.0),
                     "-c:a", "pcm_s24le", fit)
            parts.append(fit)
            continue
        txt = os.path.join(work, "%s.txt" % s["id"])
        with open(txt, "w", encoding="ascii", newline="\n") as f:
            f.write(s["narration"] + "\n")
        aiff = os.path.join(work, "%s.aiff" % s["id"])

        def synth(rate, _txt=txt, _aiff=aiff):
            tools.run([tools.say, "-v", voice, "-r", str(rate), "-f", _txt, "-o", _aiff])
            return tools.duration_ms(_aiff)

        budget = fit_budget_ms(s)
        rate, _ = fit_shot(synth, budget)
        speech = synth(rate)
        if speech > budget:
            raise RenderFail("%s speech %d ms over budget %d ms (fail closed)" % (s["id"], speech, budget))
        tools.ff("-i", aiff, "-af", "aresample=%d,adelay=%d:all=1,apad" % (SAMPLE_RATE, LEAD_MS),
                 "-ac", "2", "-ar", str(SAMPLE_RATE), "-t", "%.3f" % (slot_ms / 1000.0), "-c:a", "pcm_s24le", fit)
        got = tools.duration_ms(fit)
        if abs(got - slot_ms) > 1:
            raise RenderFail("%s fitted audio %d ms != slot %d ms" % (s["id"], got, slot_ms))
        timings.append({"id": s["id"], "slot_ms": slot_ms, "speech_ms": speech, "rate_wpm": rate,
                        "lead_ms": LEAD_MS, "end_gap_ms": slot_ms - LEAD_MS - speech, "words": len(
                            s["narration"].split())})
        parts.append(fit)
    bad = check_fit(timings)
    if bad:
        raise RenderFail("narration fit failed: " + "; ".join(bad))
    listing = os.path.join(work, "audio.txt")
    with open(listing, "w", encoding="utf-8", newline="\n") as f:
        for p in parts:
            f.write("file '%s'\n" % p.replace("'", "'\\''"))
    narr = os.path.join(work, "narration.wav")
    tools.ff("-f", "concat", "-safe", "0", "-i", listing, "-c", "copy", narr)
    got = tools.duration_ms(narr)
    if abs(got - EXPECT_TOTAL_MS) > 2:
        raise RenderFail("narration track %d ms != %d ms" % (got, EXPECT_TOTAL_MS))
    return narr, timings


def normalise_audio(tools, narr, work):
    """Three passes: loudnorm measure, loudnorm linear apply, exact gain trim checked by ebur128."""
    ln = "loudnorm=I=%.1f:TP=%.1f:LRA=%.1f" % (LUFS_TARGET, TP_AIM, LRA_MAX)
    _, err = tools.ff("-i", narr, "-af", ln + ":print_format=json", "-f", "null", "-")
    m1 = parse_loudnorm_json(err)
    pass2 = os.path.join(work, "norm.wav")
    f2 = (ln + ":measured_I=%s:measured_TP=%s:measured_LRA=%s:measured_thresh=%s:offset=%s:linear=true"
          ":print_format=json,aresample=%d") % (m1["input_i"], m1["input_tp"], m1["input_lra"], m1["input_thresh"],
                                               m1["target_offset"], SAMPLE_RATE)
    _, err = tools.ff("-i", narr, "-af", f2, "-ar", str(SAMPLE_RATE), "-ac", "2", "-c:a", "pcm_f32le", pass2)
    m2 = parse_loudnorm_json(err)
    _, err = tools.ff("-i", pass2, "-af", "ebur128=peak=true", "-f", "null", "-")
    e2 = parse_ebur128(err)
    gain = LUFS_TARGET - e2["integrated_lufs"]
    headroom = (TP_MAX - 0.4) - (e2["true_peak_dbtp"] + gain)
    if headroom < 0:
        gain += headroom
    final = os.path.join(work, "final.wav")
    tools.ff("-i", pass2, "-af", "volume=%.3fdB" % gain, "-ar", str(SAMPLE_RATE), "-ac", "2", "-c:a", "pcm_f32le",
             final)
    _, err = tools.ff("-i", final, "-af", "ebur128=peak=true", "-f", "null", "-")
    e3 = parse_ebur128(err)
    if abs(e3["integrated_lufs"] - LUFS_TARGET) > LUFS_TOL or e3["true_peak_dbtp"] > TP_MAX:
        raise RenderFail("loudness after trim %.2f LUFS / %.2f dBTP out of spec" % (
            e3["integrated_lufs"], e3["true_peak_dbtp"]))
    return final, {
        "pass1_measure": {k: m1[k] for k in ("input_i", "input_tp", "input_lra", "input_thresh", "target_offset")},
        "pass2_linear": {"normalization_type": m2.get("normalization_type"), "output_i": m2.get("output_i"),
                         "output_tp": m2.get("output_tp")},
        "pass3_trim_db": round(gain, 3),
        "pcm_after_trim": e3,
    }


# ------------------------------------------------------------------------------------------- cards (Pillow)

def _pil():
    try:
        from PIL import Image, ImageDraw, ImageFont
    except ImportError:
        raise Unsafe("Pillow is required for the card backend (use a throwaway offline venv)") from None
    return Image, ImageDraw, ImageFont


class Cards:
    BG = (247, 245, 240)
    INK = (27, 31, 36)
    MUTED = (92, 99, 110)
    ACCENT = (26, 92, 160)
    BADGE = (214, 236, 222)
    CAP_BG = (17, 20, 24)
    CAP_INK = (255, 255, 255)

    def __init__(self, links):
        self.Image, self.Draw, self.Font = _pil()
        for p in (FONT_SANS, FONT_DISPLAY):
            if not os.path.isfile(p):
                raise Unsafe("system font missing: %s" % os.path.basename(p))
        self.links = links
        self._cache = {}

    def font(self, path, size, index):
        k = (path, size, index)
        if k not in self._cache:
            self._cache[k] = self.Font.truetype(path, size, index=index)
        return self._cache[k]

    def _wrap(self, draw, text, font, width):
        lines, cur = [], ""
        for w in text.split():
            t = (cur + " " + w).strip()
            if draw.textlength(t, font=font) <= width:
                cur = t
            else:
                if cur:
                    lines.append(cur)
                cur = w
        if cur:
            lines.append(cur)
        return lines

    def _items(self, slot):
        items = [x.strip() for x in slot["onscreen"].split("|") if x.strip()]
        if slot["chapter"] == "close":
            items = items + ["Live app: " + self.links[0], "Notebook: " + self.links[1], REPO_NAME]
        return items

    def base(self, slots, idx):
        """The card for shot idx without a caption: header, body, progress bar and footer."""
        slot = slots[idx]
        img = self.Image.new("RGB", (WIDTH, HEIGHT), self.BG)
        d = self.Draw.Draw(img)
        head = self.font(FONT_DISPLAY, 34, 2)
        small = self.font(FONT_SANS, 26, 0)
        d.text((96, 60), "AI Fur Good v5.2.1", font=head, fill=self.ACCENT)
        label = "%s  -  %s" % (slot["id"], CHAPTER_LABELS.get(slot["chapter"], slot["chapter"]))
        d.text((WIDTH - 96 - d.textlength(label, font=head), 60), label, font=head, fill=self.MUTED)
        d.rectangle((96, 118, WIDTH - 96, 121), fill=(220, 216, 208))
        done = int((WIDTH - 192) * slot["start_ms"] / EXPECT_TOTAL_MS)
        d.rectangle((96, 118, 96 + done, 121), fill=self.ACCENT)
        if slot["chapter"] == "title":
            self._title(d, slot)
        else:
            self._body(d, slot)
        d.text(((WIDTH - d.textlength(FOOTER_TEXT, font=small)) / 2, FOOTER_TOP + 16), FOOTER_TEXT, font=small,
               fill=self.MUTED)
        return img

    def _title(self, d, slot):
        items = self._items(slot)
        big = self.font(FONT_DISPLAY, 120, 0)
        mid = self.font(FONT_DISPLAY, 56, 5)
        t = items[0]
        d.text(((WIDTH - d.textlength(t, font=big)) / 2, 330), t, font=big, fill=self.INK)
        if len(items) > 1:
            d.text(((WIDTH - d.textlength(items[1], font=mid)) / 2, 500), items[1], font=mid, fill=self.MUTED)
        if len(items) > 2:
            bw = d.textlength(items[2], font=mid) + 80
            x0 = (WIDTH - bw) / 2
            d.rounded_rectangle((x0, 610, x0 + bw, 700), radius=45, fill=self.BADGE)
            d.text((x0 + 40, 622), items[2], font=mid, fill=self.INK)

    def _body(self, d, slot):
        items = self._items(slot)
        top, bottom, left, width = 180, 800, 150, WIDTH - 300
        for size in (60, 56, 52, 48, 44, 40, 36, 32):
            f = self.font(FONT_DISPLAY, size, 2)
            lh = int(size * 1.3)
            gap = int(size * 0.55)
            blocks = [self._wrap(d, it, f, width - 50) for it in items]
            h = sum(len(b) * lh for b in blocks) + gap * (len(blocks) - 1)
            if h <= bottom - top:
                break
        else:
            raise RenderFail("%s on-screen text does not fit the card" % slot["id"])
        y = top + (bottom - top - h) // 2
        for b in blocks:
            d.ellipse((left, y + lh // 2 - 9, left + 18, y + lh // 2 + 9), fill=self.ACCENT)
            for ln in b:
                d.text((left + 50, y), ln, font=f, fill=self.INK)
                y += lh
            y += gap

    def caption(self, img, lines):
        """Burn a caption box (<= 2 lines, <= 42 chars) whose bottom edge sits at CAPTION_BOTTOM_MAX or above."""
        if not 1 <= len(lines) <= MAX_LINES or any(len(ln) > MAX_LINE for ln in lines):
            raise RenderFail("caption exceeds %d lines of %d chars" % (MAX_LINES, MAX_LINE))
        img = img.copy()
        d = self.Draw.Draw(img)
        f = self.font(FONT_SANS, 46, 10)
        lh, pad_x, pad_y = 60, 36, 18
        w = max(d.textlength(ln, font=f) for ln in lines)
        if w + 2 * pad_x > WIDTH - 120:
            raise RenderFail("caption too wide")
        bh = lh * len(lines) + 2 * pad_y
        y1 = CAPTION_BOTTOM_MAX
        y0 = y1 - bh
        x0 = (WIDTH - w) / 2 - pad_x
        d.rounded_rectangle((x0, y0, x0 + w + 2 * pad_x, y1), radius=14, fill=self.CAP_BG)
        for i, ln in enumerate(lines):
            d.text(((WIDTH - d.textlength(ln, font=f)) / 2, y0 + pad_y + i * lh + 4), ln, font=f, fill=self.CAP_INK)
        return img, {"box_top": int(y0), "box_bottom": int(y1)}


def encode_video(tools, plan, audio, out_mp4, work):
    cards = Cards(plan["links"])
    slots, cues = plan["slots"], plan["cues"]
    runs = segment_timeline(slots, cues)
    bases = {}
    frames = {}
    max_bottom = 0
    for f0, f1, si, ci in runs:
        key = (si, ci)
        if key in frames:
            continue
        if si not in bases:
            bases[si] = cards.base(slots, si)
        img = bases[si]
        if ci is not None:
            img, box = cards.caption(img, cues[ci][2])
            max_bottom = max(max_bottom, box["box_bottom"])
        frames[key] = img.tobytes()
    if max_bottom > CAPTION_BOTTOM_MAX:
        raise RenderFail("caption box below y=%d" % CAPTION_BOTTOM_MAX)
    argv = guard_filters([
        tools.ffmpeg, "-hide_banner", "-nostats", "-loglevel", "error", "-y",
        "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", "%dx%d" % (WIDTH, HEIGHT),
        "-framerate", str(FPS), "-i", "pipe:0", "-i", audio, "-map", "0:v:0", "-map", "1:a:0",
        "-vf", "scale=out_color_matrix=bt709:out_range=tv,format=yuv420p",
        "-c:v", "libx264", "-profile:v", "high", "-preset", "medium", "-crf", "20", "-pix_fmt", "yuv420p",
        "-r", str(FPS), "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709",
        "-c:a", "aac", "-profile:a", "aac_low", "-b:a", "192k", "-ar", str(SAMPLE_RATE), "-ac", "2",
        "-movflags", "+faststart", "-map_metadata", "-1", "-map_chapters", "-1",
        "-fflags", "+bitexact", "-flags:v", "+bitexact", "-flags:a", "+bitexact",
        "-t", "%.1f" % (EXPECT_TOTAL_MS / 1000.0), out_mp4])
    log = os.path.join(work, "encode.log")
    with open(log, "wb") as logf:
        # stderr goes to a file, never a pipe, so a chatty encoder can never block the frame writer.
        p = subprocess.Popen(argv, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=logf)
        try:
            for f0, f1, si, ci in runs:
                buf = frames[(si, ci)]
                for _ in range(f1 - f0):
                    p.stdin.write(buf)
        finally:
            p.stdin.close()
            rc = p.wait()
    with open(log, "rb") as f:
        err = f.read()
    if rc != 0:
        raise RenderFail("ffmpeg encode exited %d: %s" % (rc, err.decode("utf-8", "replace")[-300:]))
    return {"frames": frame_count(), "segments": len(runs), "unique_images": len(frames),
            "caption_box_bottom_max_y": max_bottom, "caption_backend": "pillow_burn_in",
            "fonts": [os.path.basename(FONT_SANS), os.path.basename(FONT_DISPLAY)]}


def _write_new(path, data):
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0), 0o644)
    with os.fdopen(fd, "wb") as f:
        f.write(data)


# ------------------------------------------------------------------------------------------- qa

def run_qa(tools, out_dir, plan, pack, ids_by_len=None, render_info=None):
    """Run every QA check on out_dir; writes the contact sheet and the QA JSON. Returns (ok, qa)."""
    mp4 = os.path.join(out_dir, OUT_MP4)
    srt_path = os.path.join(out_dir, OUT_SRT)
    sheet = os.path.join(out_dir, OUT_SHEET)
    checks = []

    def add(name, ok, detail):
        checks.append({"check": name, "status": "pass" if ok else "fail", "detail": detail})

    probe = tools.probe_json(mp4)
    pc, psum = check_probe(probe)
    checks += pc
    types, moov = mp4_atoms_file(mp4)
    add("faststart", faststart_ok(types), "top-level boxes %s" % ",".join(types))

    _, err = tools.ff("-i", mp4, "-map", "0:a:0", "-af", "ebur128=peak=true", "-f", "null", "-")
    eb = parse_ebur128(err)
    add("loudness_integrated", abs(eb["integrated_lufs"] - LUFS_TARGET) <= LUFS_TOL,
        "%.1f LUFS (target %.1f +/- %.1f)" % (eb["integrated_lufs"], LUFS_TARGET, LUFS_TOL))
    add("true_peak", eb["true_peak_dbtp"] <= TP_MAX, "%.1f dBTP (max %.1f)" % (eb["true_peak_dbtp"], TP_MAX))
    add("loudness_range", eb["lra_lu"] <= LRA_MAX, "%.1f LU (max %.1f)" % (eb["lra_lu"], LRA_MAX))
    _, err = tools.ff("-i", mp4, "-map", "0:a:0", "-af", "volumedetect", "-f", "null", "-")
    mv = parse_maxvol(err)
    add("no_clipping", mv < 0.0, "max_volume %.1f dB" % mv)
    _, err = tools.ff("-i", mp4, "-map", "0:a:0", "-af", "silencedetect=n=%ddB:d=%.1f" % (SILENCE_DB, SILENCE_MAX_S),
                      "-f", "null", "-")
    sil = parse_silence(err)
    add("silence", not sil, "%d runs >= %.1f s at %d dB" % (len(sil), SILENCE_MAX_S, SILENCE_DB))
    _, err = tools.ff("-i", mp4, "-map", "0:v:0", "-vf", "blackdetect=d=%.1f:pix_th=0.10" % BLACK_MAX_S,
                      "-an", "-f", "null", "-")
    blk = parse_black(err)
    add("black_frames", not blk, "%d black runs > %.1f s" % (len(blk), BLACK_MAX_S))

    with open(srt_path, "rb") as f:
        srt_bytes = f.read()
    s12 = sha256_hex(srt_bytes)[:12]
    add("srt_sidecar_pin", s12 == EXPECT_SRT12 and srt_bytes.decode("utf-8") == plan["srt"],
        "%s (expect %s)" % (s12, EXPECT_SRT12))
    bad = validate_cues(pack.parse_srt(srt_bytes.decode("utf-8")), plan["slots"])
    add("srt_cues", not bad, "; ".join(bad[:4]) or "%d cues aligned to shot starts within %d ms" % (
        EXPECT_CUES, CUE_ALIGN_MS))

    tools.ff("-i", mp4, "-map", "0:v:0", "-vf", "fps=1/6,scale=%d:-2,tile=%dx%d" % (SHEET_W, SHEET_COLS, SHEET_ROWS),
             "-frames:v", "1", "-map_metadata", "-1", "-fflags", "+bitexact", "-flags:v", "+bitexact", sheet)
    with open(sheet, "rb") as f:
        png = f.read()
    w, h, ptexts = png_info(png)
    add("contact_sheet", (w, h) == (SHEET_W * SHEET_COLS, SHEET_W * 9 // 16 * SHEET_ROWS),
        "%sx%s, %dx%d tiles" % (w, h, SHEET_COLS, SHEET_ROWS))
    add("caption_layout", render_info is None or render_info["video"]["caption_box_bottom_max_y"]
        <= CAPTION_BOTTOM_MAX, "box bottom <= y %d, footer from y %d" % (CAPTION_BOTTOM_MAX, FOOTER_TOP))

    moov_text = "".join(chr(b) if 32 <= b < 127 else "\n" for b in moov)
    surfaces = {
        "mp4_tags": probe_text(probe),
        "mp4_moov_strings": "\n".join(t for t in moov_text.split("\n") if len(t) >= 6),
        "srt": srt_bytes.decode("utf-8"),
        "manifest": pack.canonical_json(plan["manifest"]),
        "contact_sheet_text_chunks": "\n".join(ptexts),
    }
    qa = {
        "schema": SCHEMA,
        "artifacts": {},
        "audio_backend": AUDIO_BACKEND,
        "upload_gate": {
            "status": "HOLD_OWNER_REVIEW",
            "reasons": [
                "narration uses the offline macOS say fallback voice; the end card text names the Kokoro-82M voice "
                "from the sealed script, so re-voice with Kokoro or amend the disclosure before any upload",
                "human end-to-end listening pass pending (ASR_SKIPPED_NOT_CACHED)",
                "system voice terms for public video not verified",
            ],
        },
        "ffprobe": psum,
        "ebur128": eb,
        "volumedetect_max_db": mv,
        "silencedetect": {"noise_db": SILENCE_DB, "min_s": SILENCE_MAX_S, "runs": len(sil)},
        "blackdetect": {"min_s": BLACK_MAX_S, "runs": len(blk)},
        "mp4_top_level_boxes": types,
        "srt": {"sha12": s12, "cues": EXPECT_CUES, "max_line_chars": MAX_LINE, "max_lines": MAX_LINES},
        "manifest_sha12": plan["manifest12"],
        "render": render_info,
        "ffmpeg_version": tools.version(),
    }
    for name in (OUT_MP4, OUT_SRT, OUT_SHEET):
        p = os.path.join(out_dir, name)
        with open(p, "rb") as f:
            data = f.read()
        qa["artifacts"][name] = {"bytes": len(data), "sha256": sha256_hex(data)}
    commercial = tuple(pack._COMMERCIAL)
    leak_rows = {k: leak_hits(v, ids_by_len, commercial) for k, v in surfaces.items()}
    qa["checks"] = checks
    qa["leak_scan"] = {"id_scan": "run" if ids_by_len else "not_run", "surfaces": leak_rows}
    draft = json.dumps(qa, sort_keys=True, indent=1, ensure_ascii=True)
    leak_rows["qa_json"] = leak_hits(draft, ids_by_len, commercial)
    leaks = sum(sum(r.values()) for r in leak_rows.values())
    add("leak_scan", leaks == 0, "%d hits across %d surfaces%s" % (
        leaks, len(leak_rows), "" if ids_by_len else " (id scan not run: no --train-csv)"))
    if ids_by_len is None:
        checks.append({"check": "id_scan", "status": "not_run", "detail": "pass --train-csv to scan ids"})
    counts = {k: sum(1 for c in checks if c["status"] == k) for k in ("pass", "fail", "not_run")}
    ok = counts["fail"] == 0
    qa["counts"] = counts
    qa["verdict"] = "V521_RENDER_QA_GO" if ok and not counts["not_run"] else (
        "V521_RENDER_QA_INCOMPLETE" if ok else "V521_RENDER_QA_HOLD")
    text = json.dumps(qa, sort_keys=True, indent=1, ensure_ascii=True) + "\n"
    final_hits = leak_hits(text, ids_by_len, commercial)
    if sum(final_hits.values()):
        raise RenderFail("QA JSON itself would leak: %s" % final_hits)
    _write_new(os.path.join(out_dir, OUT_QA), text.encode("ascii"))
    return ok and not counts["not_run"], qa


def render(comp, out_dir, pack, ids_by_len, voice):
    ok, rep, plan = preflight(comp, pack, ids_by_len)
    if not ok:
        raise RenderFail("preflight: " + "; ".join(c["detail"] for c in rep["checks"] if c["status"] == "fail"))
    tools = Tools(need_say=True)
    _pil()
    if not os.path.isdir(out_dir):
        os.mkdir(out_dir, 0o755)
    work = tempfile.mkdtemp(prefix="v521r-")
    try:
        narr, timings = synth_audio(tools, plan["slots"], work, voice)
        audio, loud = normalise_audio(tools, narr, work)
        vinfo = encode_video(tools, plan, audio, os.path.join(out_dir, OUT_MP4), work)
        _write_new(os.path.join(out_dir, OUT_SRT), plan["srt"].encode("utf-8"))
        speech = sum(t["speech_ms"] for t in timings)
        info = {
            "voice": {"backend": AUDIO_BACKEND, "engine": "macOS say", "name": voice},
            "audio_timing": {"lead_ms": LEAD_MS, "margin_ms": SLOT_MARGIN_MS, "shots": timings,
                             "total_speech_ms": speech, "narrated_window_ms": EXPECT_NARRATED_MS,
                             "all_within_slot_minus_margin": not check_fit(timings)},
            "loudness_passes": loud,
            "video": vinfo,
            "encode": {"video": "libx264 High yuv420p 30 fps crf 20 preset medium", "audio": "AAC-LC 48 kHz stereo "
                       "192k", "flags": "+faststart, map_metadata -1, bitexact, -t 172.5"},
        }
        return run_qa(tools, out_dir, plan, pack, ids_by_len, info)
    finally:
        shutil.rmtree(work, ignore_errors=True)


# ------------------------------------------------------------------------------------------- cli

class _Parser(argparse.ArgumentParser):
    def error(self, message):
        raise Unsafe(message)


def build_parser():
    p = _Parser(prog="v521_render_demo_video.py")
    sub = p.add_subparsers(dest="cmd")
    for name in ("preflight", "render", "qa"):
        s = sub.add_parser(name)
        s.add_argument("--repo-root", required=True)
        s.add_argument("--train-csv", default=None)
        if name != "preflight":
            s.add_argument("--out-dir", required=True)
        if name == "render":
            s.add_argument("--voice", default=DEFAULT_VOICE)
    return p


def _abs_input(v, flag):
    if not v or any(ord(c) < 32 for c in v) or ".." in v.split(os.sep):
        raise Unsafe("%s: bad path" % flag)
    return os.path.abspath(v)


def main(argv=None):
    bad_input = (Unsafe, OSError, UnicodeError, ValueError)
    try:
        a = build_parser().parse_args(sys.argv[1:] if argv is None else argv)
        if a.cmd not in ("preflight", "render", "qa"):
            raise Unsafe("command required: preflight, render or qa")
        comp = _abs_input(a.repo_root, "--repo-root")
        if not os.path.isdir(comp):
            raise Unsafe("--repo-root is not a directory")
        pack = load_pack()
        bad_input = bad_input + (pack.Unsafe, pack.ScriptError)
        out_dir = None
        if a.cmd == "render":
            out_dir = check_out_dir(a.out_dir, comp, pack)
            if not re.fullmatch(r"[A-Za-z][A-Za-z ]{0,31}", a.voice or ""):
                raise Unsafe("--voice must be a plain voice name")
        elif a.cmd == "qa":
            out_dir = check_qa_dir(a.out_dir, comp, pack)
        ids = pack.load_train_ids(_abs_input(a.train_csv, "--train-csv")) if a.train_csv else None
        if a.cmd == "preflight":
            ok, rep, _ = preflight(comp, pack, ids)
            sys.stdout.write(json.dumps(rep, sort_keys=True) + "\n")
            return 0 if ok else 1
        try:
            if a.cmd == "render":
                ok, qa = render(comp, out_dir, pack, ids, a.voice)
            else:
                pok, rep, plan = preflight(comp, pack, ids)
                if not pok:
                    raise RenderFail("preflight failed")
                ok, qa = run_qa(Tools(need_say=False), out_dir, plan, pack, ids, None)
        except RenderFail as e:
            sys.stderr.write("fail closed: %s\n" % (str(e)[:400],))
            return 1
        sys.stdout.write(json.dumps({"verdict": qa["verdict"], "counts": qa["counts"],
                                     "artifacts": qa["artifacts"]}, sort_keys=True) + "\n")
        return 0 if ok else 1
    except Exception as e:  # only bad-input classes map to exit 2; anything else is re-raised
        if not isinstance(e, bad_input):
            raise
        sys.stderr.write("error: %s\n" % (str(e)[:200],))
        return 2


if __name__ == "__main__":
    sys.exit(main())
