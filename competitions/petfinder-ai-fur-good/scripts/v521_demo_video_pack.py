#!/usr/bin/env python3
"""v5.2.1 demo video pack: script checker, SRT and storyboard manifest builder (pure stdlib, Python 3.9+).

Academic entry. 0 network, 0 subprocess, 0 GPU. It reads, and never writes, the repository. Output goes to stdout,
or with --out to a new file whose directory must lie outside the repository (a caller temp dir).

Source of truth: the single ```json block in docs/v521_demo_video_script.md
(schema petfinder-v521-demo-video-script/1). `check` runs these checks and prints one canonical JSON report:

  script_parse       exactly one JSON block (fences counted case-insensitively), no \\u escapes, every decoded string
                     printable ASCII, exact keys and types, a title of at most 200 characters, shot ids S00, S01, ...
                     in order, times "N.N" without leading zeros; at most 40 shots, 300 characters per visual /
                     on-screen field, 1,024 characters of narration per shot and 4,096 in total (these caps bound
                     every later scan).
  shot_timing        the first shot starts at 0.0, every shot ends after it starts and every later shot starts exactly
                     where the previous one ends (no gap, no overlap).
  duration           the cut ends at or before 180.0 s and the shot durations sum to it; the H1 title and the "-t" of
                     the final ffmpeg command (the one writing v521_demo.mp4) match the cut length.
  wpm                every narrated shot and the narration as a whole stay within 120-165 words per minute (\\S+ runs
                     over the narrated shots' duration); silent shots last at most 5.0 s.
  chapters           the required chapters appear, contiguous and in order.
  doc_mirror         every line of the storyboard table and the per-shot narration / on-screen blocks equal the JSON
                     exactly (no extra rows).
  metric_pins        every pinned metric appears verbatim in the spoken or on-screen text and in its source file.
  numbers_sourced    every number spoken, shown or described is a number of WRITEUP_V521_DRAFT.md or of the
                     before/after walkthrough (identifiers such as R3, v5 or HOLD_V531_GATE are not numbers).
  phrases            required phrases per chapter (pilot protocol, pixel claim, voice disclosure, ...) are present and
                     forbidden ones (a stated rubric score, narrow medical wording, staged-release word) are absent.
  judge_leap         the internal rubric note is exactly 79 -> 86-89, labelled self-assessed, and never shown.
  urls               every "://" in the script is one of the two https links of the Writeup draft (more than 50 fails);
                     no other scheme (javascript, vbscript, file, data, blob, mailto, ftp, also split by spaces) and no
                     protocol-relative "//"; the title and the rendered SRT and manifest carry no other link either.
  writeup            WRITEUP_V521_DRAFT.md: pinned SHA-256, exactly 1,490 words (at most 1,500), and the word-level
                     diff from the launched v5.2 Writeup is at most 1,500 words (exact value pinned). The draft is the
                     v5.2.2 P0 successor (money flow, award map, one cost source); the release manifest still records
                     the render-time draft (RENDER_RECORD_*), because the frozen renderer and render QA pin it.
  frozen             the v5.2 launch surface (web/ 46-file tree, Writeup, launch card, preflight, bundle 249,087 B)
                     and the v5.2.1 files (poster, Writeup draft, judge-leap verifier, walkthrough, tests)
                     are byte-pinned.
  hygiene            the added Python files: 0 assert statements, no process/socket/HTTP import, no os.system/popen/
                     exec/spawn/fork; the added files are ASCII only.
  leaks              0 e-mail addresses, home-directory paths and commercial-identity terms in the added files and the
                     rendered SRT and manifest (which hygiene also keeps ASCII only); with
                     --train-csv (exactly 5,595 RescuerIDs / 14,993 PetIDs or exit 2) 0 ids as case-insensitive
                     substrings. Without --train-csv this check is not_run.
  captions           the SRT and manifest build deterministically and the SRT parses back: cues numbered from 1,
                     monotonic, valid HH:MM:SS,mmm times, at most 2 lines of at most 42 characters (single long words
                     included), the last cue ending with the last narrated shot,
                     every narration word kept.

  v521_demo_video_pack.py check    --repo-root <competitions/petfinder-ai-fur-good> [--train-csv <train.csv>]
  v521_demo_video_pack.py srt      --repo-root <dir> [--out <new file outside the repo>]
  v521_demo_video_pack.py manifest --repo-root <dir> [--out <new file outside the repo>]
  v521_demo_video_pack.py scan     --train-csv <train.csv> <file> [<file> ...]
  v521_demo_video_pack.py redos    [--kib 72]

Exit codes: 0 pass (V521_DEMO_PACK_GO); 1 a check failed (V521_DEMO_PACK_HOLD), or srt/manifest refused because the
script fails a check; 2 bad command line or unreadable input; 3 no failure but leaks was not run (no --train-csv).
`redos` exits 0 when every scanner stays under 40 ms CPU on every 72 KiB probe (best of 3 per probe, worst probe);
the caption and phrase/number checks, which only ever see a parsed script, get the largest script the caps allow.
"""

from __future__ import annotations

import argparse
import ast
import csv
import difflib
import io
import hashlib
import json
import os
import re
import stat
import sys
import time
import unicodedata

sys.dont_write_bytecode = True

SCHEMA = "petfinder-v521-demo-video-pack/1"
SCRIPT_SCHEMA = "petfinder-v521-demo-video-script/1"
MANIFEST_SCHEMA = "petfinder-v521-demo-video-manifest/1"
SCRIPT_REL = "docs/v521_demo_video_script.md"
WRITEUP_REL = "writeup/WRITEUP_V521_DRAFT.md"
WRITEUP_V52_REL = "writeup/WRITEUP_V52.md"
WALK_REL = "docs/v521_before_after_walkthrough.md"
ADDED_FILES = (SCRIPT_REL, "scripts/v521_demo_video_pack.py", "tests/test_v521_demo_video_pack.py")
ADDED_PY = ADDED_FILES[1:]
RENDERED_SRT = "rendered:captions.srt"
RENDERED_MANIFEST = "rendered:manifest.json"

MAX_TOTAL_TENTHS = 1800
WPM_LO, WPM_HI = 120, 165
MAX_SILENT_TENTHS = 50
MAX_LINE = 42
MAX_SHOTS = 40
MAX_FIELD_CHARS = 300
MAX_SHOT_NARRATION = 1024
MAX_NARRATION_CHARS = 4096
MAX_DOC_BYTES = 256 * 1024
MAX_FILE_BYTES = 8 * 1024 * 1024
MAX_CSV_BYTES = 64 * 1024 * 1024
REDOS_LIMIT_MS = 40.0
MAX_WORDS = 1500

WRITEUP_WORDS = 1490

REQUIRED_CHAPTERS = ("title", "hook", "live_scoring", "poster", "edge_photo", "held_back", "cost_ledger",
                     "judge_leap", "pilot", "close")
SHOT_KEYS = ("chapter", "end", "id", "narration", "onscreen", "start", "visual")
TOP_KEYS = ("judge_leap", "schema", "shots", "title")
JUDGE_LEAP = {"rubric_before": 79, "rubric_after_low": 86, "rubric_after_high": 89,
              "kind": "internal self-assessed rubric estimate, not a measured metric", "shown_in_video": False}
PINNED_URLS = ("https://luohu-arch.github.io/petfinder-ai-fur-good/v52/",
               "https://www.kaggle.com/code/kaee0088/petfinder-v51-cpu-repro")

# (text that must appear verbatim in the spoken/on-screen text, file it is quoted from)
METRIC_PINS = (
    ("28%", WRITEUP_REL), ("4,197", WRITEUP_REL), ("14,993", WRITEUP_REL), ("42.3%", WRITEUP_REL),
    ("2.117", WRITEUP_REL), ("100+ day", WRITEUP_REL), ("61%", WRITEUP_REL), ("53%", WRITEUP_REL),
    ("RM250", WRITEUP_REL), ("Track A", WRITEUP_REL), ("1.169", WRITEUP_REL), ("0.0161", WRITEUP_REL),
    ("4/5", WRITEUP_REL), ("2/5", WRITEUP_REL), ("3/5", WRITEUP_REL), ("HOLD_CV_GATE", WRITEUP_REL),
    ("HOLD_V531_GATE", WRITEUP_REL), ("0 export bytes", WRITEUP_REL), ("42 and 20261227", WRITEUP_REL),
    ("$0.0847 per 1,000 monthly users", WRITEUP_REL), ("15,000 synthetic listings", WRITEUP_REL),
    ("119.8", WRITEUP_REL), ("bf84f90a4bc8", WRITEUP_REL), ("Kokoro-82M, Apache-2.0", WRITEUP_REL),
    ("offline synthetic voice", WRITEUP_REL), ("days to adoption", WRITEUP_REL),
    ("No personal data leaves the shelter", WRITEUP_REL), ("not yet run", WRITEUP_REL),
    ("-4.7 pp", WALK_REL), ("Photos 1 -> 3", WALK_REL),
)

# Phrases each chapter must carry (case-insensitive, in that chapter's narration + on-screen text).
CHAPTER_PHRASES = {
    "title": ("synthetic",),
    "hook": ("42.3%", "100+ day"),
    "live_scoring": ("synthetic", "illustrative composite, not a real pet", "61%", "53%", "rm250",
                     "nothing is published automatically"),
    "poster": ("english", "bahasa melayu", "simplified chinese", "care fund", "accessible", "native-speaker review"),
    "edge_photo": ("never sees pixels", "zero effect from photo edits", "pixel-edit effect: 0"),
    "held_back": ("track a", "hold_cv_gate", "hold_v531_gate", "0 export bytes"),
    "cost_ledger": ("per 1,000 listings", "0 gpu hours", "$0.0847"),
    "judge_leap": ("v5.2.1", "zero retraining", "bf84f90a4bc8"),
    "pilot": ("pre-registered", "not yet run", "stepped rollout", "days to adoption", "shelter-reported",
              "no personal data leaves the shelter"),
    "close": ("synthetic", "offline synthetic voice", "kokoro-82m"),
}
# Built from pieces so this file does not itself contain the terms it scans for.
_STAGED_WORD = "pre" + "view"
FORBIDDEN_PHRASES = ("out of 100", "judge score", "rubric", "medical", "treatment", "guarantee",
                     "real shelter outcome", _STAGED_WORD)
_SLASH_100_RE = re.compile(r"/\s*100(?![0-9])")
FORBIDDEN_NUMBERS = ("79", "86", "89")
BAD_SCHEMES = ("javascript:", "vbscript:", "file:", "data:", "blob:", "mailto:", "ftp:")
MAX_TITLE_CHARS = 200
STORYBOARD_HEADER = "| Shot | Start (s) | End (s) | Chapter | Visual |"
STORYBOARD_RULE = "|---|---:|---:|---|---|"
MAX_URLS = 50

# Frozen at 83e04d538173 / 84719e9582f4 (full SHA-256).
FROZEN_V52 = {
    "writeup/WRITEUP_V52.md": "97dedcfb770a03d6becd702c066949cb5db5553c2488b069962c98e4259f3a19",
    "docs/v52_launch_card.md": "56448072e12e1e5928dcb6909db4791bfd4dbe0ba8fab2aeca13d833ce580f12",
    "scripts/v52_launch_preflight.py": "dee3abfa5cddbf7d986ae457c8e1b47edb6f201ee4b31bba9f72aa2dc1cc7306",
    "web/data/model_weights_v51.json": "bf84f90a4bc824d05e155852c7420daefa850ff3cb8451462ad149305fd6a06d",
}
# Render-time record (the v5.2.1 Kokoro render, manifest f6d686fe0667): the release manifest keeps these values
# byte for byte, because the frozen renderer (EXPECT_MANIFEST12) and the render QA JSON pin that manifest.
RENDER_RECORD_V521 = {
    "src/web_v521/poster_v521.js": "4eafb787a6892044e13f3af6780ef3c11916070d05ff7a06849dd318406656f5",
    "writeup/WRITEUP_V521_DRAFT.md": "3a222087eca260460265e558617b5c02b56d381738a50ae20d07e85d04be5ad0",
    "scripts/v521_judge_leap_verify.py": "4301a02d781dfc4acf0f24c2e20fa71554162231701c824d62065f47b0fe13e1",
    "docs/v521_before_after_walkthrough.md": "42c8b3c929974bb4c1c5a6cb7d7551ce8883c6a5870e468290c5e2edf8e717b5",
    "tests/test_v521_judge_leap.py": "4eeb50911cd3d7cff519e39097c29cf43d15a49c1e9da02401cb8dac6d970c2a",
    "tests/test_v521_poster.mjs": "776706dd35bd17a9f3369c1733b60f00987a00450fa464960a148799c99add45",
}
RENDER_RECORD_WRITEUP = {"words": 1489, "diff_words": 1039}
# Current pins: the v5.2.2 P0 Writeup successor (Item 560 B-1/I-1/I-2) and the verifier pins it bumps. The video
# does not narrate the changed text; numbers_sourced and metric_pins still check the video against this draft.
FROZEN_V521 = dict(RENDER_RECORD_V521)
FROZEN_V521.update({
    "writeup/WRITEUP_V521_DRAFT.md": "c5b0608aeec8b99fcf49fda1d642a9da433493731d3408c625748784a11f055b",
    "scripts/v521_judge_leap_verify.py": "54f0ce5d0d852118629a3e87706979da7e74d2d08d0219c2389bf584abcc0005",
    "tests/test_v521_judge_leap.py": "558d9534a50852e7426b869c7216806ebf6342e2ac0bb368322171e5c6a32a31",
})
BUNDLE_REL = "web/data/model_weights_v51.json"
BUNDLE_BYTES = 249087
WEB_TREE_FILES = 46
WEB_TREE_DIGEST = "8364287b61cf2ba574244e0da5cab5826acd63a79d358936155d06c8d3d9b0ef"
TRAIN_ID_COUNTS = (5595, 14993)

_COMMERCIAL = tuple("".join(p) for p in (
    ("xuluo", "hu-alt"), ("fiv", "err"), ("up", "work"), ("free", "lancer"), ("contra", ".com"),
    ("xian", "yu"), ("\u95f2", "\u9c7c"), ("gum", "road"), ("pay", "pal"), ("stri", "pe.com"),
    ("tao", "bao"), ("bri", "x-"),
))
_HOME_MARKERS = ("/" + "Users/", "/" + "home/", "C:\\" + "Users\\", "~" + "/")
_BANNED_MODULES = ("subprocess", "socket", "http", "urllib", "ftplib", "smtplib", "asyncio", "multiprocessing",
                   "ssl", "requests", "telnetlib", "xmlrpc", "webbrowser", "ctypes", "pty", "select", "selectors",
                   "concurrent", "imaplib", "poplib", "nntplib", "socketserver")
_BANNED_ATTRS = ("system", "popen", "execv", "execve", "execl", "execle", "execlp", "execvp", "execvpe", "spawnv",
                 "spawnve", "spawnl", "spawnle", "fork", "forkpty", "startfile")

_TIME_RE = re.compile(r"(?:0|[1-9][0-9]{0,3})\.[0-9]")
_ID_RE = re.compile(r"S[0-9]{2}")
# A digit run glued to a letter, digit or '_' on its left is not a new number (R3, HOLD_V531_GATE, a hash), nor is a
# digit run after "<digit>." (the 2 and 1 of v5.2.1). A leading dot or a comma does not hide a number: .999,
# accuracy.999, score,99.9 and R3,79 all yield numbers. The one exception is the currency prefix RM (RM250), which is
# not itself glued to a letter.
_NUM_RE = re.compile(r"(?:(?<![A-Za-z0-9_])(?<![0-9]\.)|(?<=(?<![A-Za-z])RM))[0-9]+(?:[.,][0-9]+)*")
_FENCE_RE = re.compile(r"^```[ \t]*json[ \t]*\r?$", re.IGNORECASE | re.MULTILINE)
_HWS_RE = re.compile(r"[^\S\n]+")
_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]{1,64}@[A-Za-z0-9-]{1,63}(?:\.[A-Za-z0-9-]{1,63}){1,8}")
_SRT_T = r"([0-9]{2}):([0-9]{2}):([0-9]{2}),([0-9]{3})"
_SRT_TIME_RE = re.compile(_SRT_T + " --> " + _SRT_T)


class Unsafe(Exception):
    """Bad input: exit 2."""


class ScriptError(Exception):
    """The script JSON block is malformed."""


# ------------------------------------------------------------------------------------------- io

def _system_alias(d):
    """True for a top-level system symlink such as macOS /tmp -> private/tmp or /var -> private/var."""
    if os.path.dirname(d) != os.sep:
        return False
    try:
        target = os.readlink(d)
    except OSError:
        return False
    name = os.path.basename(d)
    return target in ("private/" + name, "/private/" + name)


def check_parent_dirs(path):
    """Refuse a path any of whose existing parent directories is a symlink (system aliases such as /tmp and /var on
    macOS excepted). The path must be absolute and free of '.' / '..' segments."""
    if not os.path.isabs(path):
        raise Unsafe("path must be absolute")
    parts = path.split(os.sep)
    if any(p in (".", "..") for p in parts):
        raise Unsafe("path must not contain '.' or '..' segments")
    d = os.path.dirname(path)
    chain = []
    while True:
        chain.append(d)
        up = os.path.dirname(d)
        if up == d:
            break
        d = up
    for d in reversed(chain):
        try:
            st = os.lstat(d)
        except FileNotFoundError:
            return
        if stat.S_ISLNK(st.st_mode) and not _system_alias(d):
            raise Unsafe("refusing symlinked directory in path: %s" % os.path.basename(d))


def _read_bytes(path, limit=MAX_FILE_BYTES):
    """Read a regular file: no symlink leaf or symlinked parent, no FIFO / device / directory (checked by lstat before
    opening and by fstat after a non-blocking, no-follow open, so a FIFO can never block)."""
    check_parent_dirs(path)
    st = os.lstat(path)
    if stat.S_ISLNK(st.st_mode):
        raise Unsafe("refusing symlink: %s" % os.path.basename(path))
    if not stat.S_ISREG(st.st_mode):
        raise Unsafe("refusing non-regular file: %s" % os.path.basename(path))
    fd = os.open(path, os.O_RDONLY | getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_NOFOLLOW", 0)
                 | getattr(os, "O_CLOEXEC", 0))
    with os.fdopen(fd, "rb") as f:
        fst = os.fstat(f.fileno())
        if not stat.S_ISREG(fst.st_mode) or (fst.st_dev, fst.st_ino) != (st.st_dev, st.st_ino):
            raise Unsafe("file changed while opening: %s" % os.path.basename(path))
        data = f.read(limit + 1)
    if len(data) > limit:
        raise Unsafe("file too large: %s" % os.path.basename(path))
    return data


def _read_text(path, limit=MAX_FILE_BYTES):
    return _read_bytes(path, limit).decode("utf-8")


def sha256_hex(data):
    return hashlib.sha256(data).hexdigest()


def canonical_json(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True) + "\n"


def _check(name, ok, detail, status=None):
    return {"check": name, "status": status or ("pass" if ok else "fail"), "detail": detail}


# ------------------------------------------------------------------------------------------- text helpers

def _cf_to_space(text):
    if text.isascii():
        return text
    return "".join(" " if unicodedata.category(c) == "Cf" else c for c in text)


def word_count(text):
    """Number of \\S+ runs (str.split uses the same whitespace rule); Unicode format characters (Cf, such as a
    zero-width space) also separate words."""
    return len(_cf_to_space(text).split())


def cf_count(text):
    if text.isascii():
        return 0
    return sum(1 for c in text if unicodedata.category(c) == "Cf")


def number_tokens(text):
    """Numbers in prose. A digit run glued to a preceding letter or underscore is an identifier (R3, v5, C1,
    HOLD_V531_GATE, a hash) and is skipped, except a currency prefix RM. Thousands commas and decimals stay."""
    return _NUM_RE.findall(text)


def email_hits(text):
    """E-mail-like strings. Every quantifier is bounded and separators are unambiguous, so a scan is linear."""
    hits = []
    for m in _EMAIL_RE.finditer(text):
        hits.append(m.group(0))
        if len(hits) >= 50:
            break
    return hits


def _home_view(low):
    """Casefolded text with JSON-style escapes undone for path matching: runs of backslashes collapse to one and an
    escaped slash becomes a plain slash, so a raw JSON file shows the same home marker as its decoded string."""
    while "\\\\" in low:
        low = low.replace("\\\\", "\\")
    return low.replace("\\/", "/")


def identity_hits(text):
    low = text.casefold()
    found = [t for t in _COMMERCIAL if t in low]
    view = _home_view(low)
    found += [m for m in _HOME_MARKERS if m.casefold() in view]
    return found


def string_leaves(obj):
    """Every decoded string key and value inside nested dicts and lists, in a stable order."""
    out = []
    stack = [obj]
    while stack:
        o = stack.pop()
        if isinstance(o, str):
            out.append(o)
        elif isinstance(o, dict):
            for k in sorted(o, key=str, reverse=True):
                stack.append(o[k])
                stack.append(k)
        elif isinstance(o, list):
            stack.extend(reversed(o))
    return out


def id_hits(text, ids_by_len):
    """Case-insensitive substring hits of any id; ids_by_len maps length -> set of casefolded ids."""
    low = text.casefold()
    hits = set()
    for n, ids in ids_by_len.items():
        if n <= 0 or n > len(low):
            continue
        for i in range(len(low) - n + 1):
            w = low[i:i + n]
            if w in ids:
                hits.add(w)
                if len(hits) >= 50:
                    return sorted(hits)
    return sorted(hits)


def non_ascii_count(text):
    return sum(1 for c in text if ord(c) > 126 or (ord(c) < 32 and c not in "\n\t"))


def url_hits(text, cap=MAX_URLS):
    """Every '://' occurrence expanded to the surrounding URL token (bounded scans). At most cap + 1 tokens are
    returned: a caller seeing more than cap must fail closed rather than trust a truncated list."""
    out = []
    i = text.find("://")
    stop = " \t\r\n<>()[]{}`\"'|"
    while i != -1:
        a = i
        while a > 0 and i - a < 32 and text[a - 1] not in stop:
            a -= 1
        b = i + 3
        while b < len(text) and b - i < 2048 and text[b] not in stop:
            b += 1
        out.append(text[a:b].rstrip(".,;:"))
        if len(out) > cap:
            break
        i = text.find("://", i + 3)
    return out


def sections(md):
    """[(heading, body)] split on '## ' lines (text before the first one has heading '')."""
    out = []
    head = ""
    buf = []
    for line in md.split("\n"):
        if line.startswith("## "):
            out.append((head, "\n".join(buf)))
            head = line[3:].strip()
            buf = []
        else:
            buf.append(line)
    out.append((head, "\n".join(buf)))
    return out


def section(md, name):
    found = [b for h, b in sections(md) if h == name]
    return found[0] if len(found) == 1 else None


def split_sentences(text):
    """Sentences end at . ! ? followed by whitespace or the end; '5.2.1' and '42.3%' do not end one."""
    out = []
    start = 0
    n = len(text)
    for i, c in enumerate(text):
        if c in ".!?" and (i + 1 == n or text[i + 1].isspace()):
            s = text[start:i + 1].strip()
            if s:
                out.append(s)
            start = i + 1
    tail = text[start:].strip()
    if tail:
        out.append(tail)
    return out


def wrap_lines(words, width=MAX_LINE):
    lines = []
    cur = ""
    for w in words:
        if not cur:
            cur = w
        elif len(cur) + 1 + len(w) <= width:
            cur += " " + w
        else:
            lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines


def sentence_cues(words, width=MAX_LINE):
    """Split one sentence into the fewest cues of at most two wrapped lines, with word counts as even as possible."""
    if not words:
        return []
    lines = wrap_lines(words, width)
    k = max(1, (len(lines) + 1) // 2)
    for _ in range(8):
        if k >= len(words):
            break
        base, extra = divmod(len(words), k)
        groups, i = [], 0
        for g in range(k):
            n = base + (1 if g < extra else 0)
            groups.append(wrap_lines(words[i:i + n], width))
            i += n
        if all(len(g) <= 2 for g in groups):
            return groups
        k += 1
    return [lines[i:i + 2] for i in range(0, len(lines), 2)]


# ------------------------------------------------------------------------------------------- script parsing

def _no_dupes(pairs):
    d = {}
    for k, v in pairs:
        if k in d:
            raise ScriptError("duplicate JSON key %r" % k)
        d[k] = v
    return d


def _bad_constant(name):
    raise ScriptError("non-finite JSON number %s" % name)


def extract_json_block(md):
    """The single ```json fence. Fences are counted case-insensitively and with optional spaces (```JSON, ```json  ,
    ``` json); there must be exactly one and it must be the plain lower-case ```json line."""
    fences = []
    for m in _FENCE_RE.finditer(md):
        fences.append(m)
        if len(fences) > 1:
            raise ScriptError("more than one ```json block")
    if not fences:
        raise ScriptError("no ```json block")
    if fences[0].group(0) != "```json":
        raise ScriptError("the ```json fence line must be exactly ```json")
    body_start = fences[0].end() + 1
    if md[fences[0].end():body_start] != "\n":
        raise ScriptError("unterminated ```json block")
    end = md.find("\n```", body_start)
    if end == -1:
        raise ScriptError("unterminated ```json block")
    return md[body_start:end]


def _printable(s):
    return all(32 <= ord(c) <= 126 for c in s)


def _first_unprintable(data):
    """The first decoded JSON string (key or value, at any depth) holding a character outside printable ASCII
    32-126, as an ASCII-escaped repr; None when every string is printable. Iterative, so depth cannot recurse."""
    stack = [data]
    while stack:
        v = stack.pop()
        if isinstance(v, str):
            if not _printable(v):
                return ascii(v)
        elif isinstance(v, dict):
            for k, x in v.items():
                stack.append(k)
                stack.append(x)
        elif isinstance(v, list):
            stack.extend(v)
    return None


def _tenths(s, where):
    if not isinstance(s, str) or not _TIME_RE.fullmatch(s):
        raise ScriptError("%s: time must be a string like \"12.5\"" % where)
    whole, frac = s.split(".")
    return int(whole) * 10 + int(frac)


def fmt_tenths(t):
    return "%d.%d" % (t // 10, t % 10)


def parse_script(md):
    """Parse and type-check the JSON block. Returns a dict with shots carrying integer tenths."""
    raw = extract_json_block(md)
    if "\\u" in raw:
        raise ScriptError("JSON block must not use \\u escapes (write printable ASCII directly)")
    try:
        data = json.loads(raw, object_pairs_hook=_no_dupes, parse_constant=_bad_constant)
    except (ValueError, RecursionError) as e:
        raise ScriptError("JSON block does not parse: %s" % str(e)[:120]) from None
    if not isinstance(data, dict) or tuple(sorted(data)) != TOP_KEYS:
        raise ScriptError("top-level keys must be exactly %s" % (TOP_KEYS,))
    bad = _first_unprintable(data)
    if bad is not None:
        raise ScriptError("JSON string %r has a character outside printable ASCII" % bad[:40])
    if data["schema"] != SCRIPT_SCHEMA:
        raise ScriptError("schema must be %s" % SCRIPT_SCHEMA)
    t = data["title"]
    if not isinstance(t, str) or not t or t != t.strip() or len(t) > MAX_TITLE_CHARS:
        raise ScriptError("title must be a non-empty string of at most %d characters without outer spaces"
                          % MAX_TITLE_CHARS)
    shots = data["shots"]
    if not isinstance(shots, list) or not shots or len(shots) > MAX_SHOTS:
        raise ScriptError("shots must be a list of 1-%d shots" % MAX_SHOTS)
    out = []
    for n, s in enumerate(shots):
        where = "shot %d" % n
        if not isinstance(s, dict) or tuple(sorted(s)) != SHOT_KEYS:
            raise ScriptError("%s: keys must be exactly %s" % (where, SHOT_KEYS))
        for k in ("id", "chapter", "visual", "onscreen", "narration"):
            if not isinstance(s[k], str):
                raise ScriptError("%s: %s must be a string" % (where, k))
        if s["id"] != "S%02d" % n or not _ID_RE.fullmatch(s["id"]):
            raise ScriptError("%s: id must be S%02d" % (where, n))
        for k in ("visual", "onscreen"):
            if not s[k].strip():
                raise ScriptError("%s: %s must be non-empty" % (where, k))
        for k in ("visual", "onscreen", "narration", "chapter"):
            if any(c in s[k] for c in "\n\r\t") or s[k] != s[k].strip():
                raise ScriptError("%s: %s has control characters or outer spaces" % (where, k))
        if "|" in s["visual"]:
            raise ScriptError("%s: visual must not contain '|'" % where)
        for k, cap in (("visual", MAX_FIELD_CHARS), ("onscreen", MAX_FIELD_CHARS), ("narration", MAX_SHOT_NARRATION)):
            if len(s[k]) > cap:
                raise ScriptError("%s: %s longer than %d characters" % (where, k, cap))
        out.append({"id": s["id"], "chapter": s["chapter"], "start": _tenths(s["start"], where),
                    "end": _tenths(s["end"], where), "visual": s["visual"], "onscreen": s["onscreen"],
                    "narration": s["narration"]})
    if sum(len(s["narration"]) for s in out) > MAX_NARRATION_CHARS:
        raise ScriptError("narration longer than %d characters in total" % MAX_NARRATION_CHARS)
    if not isinstance(data["judge_leap"], dict):
        raise ScriptError("judge_leap must be an object")
    return {"title": data["title"], "shots": out, "judge_leap": data["judge_leap"]}


# ------------------------------------------------------------------------------------------- script checks

def total_tenths(shots):
    return shots[-1]["end"]


def wpm_tenths(words, tenths):
    """Words per minute x 10, rounded half up (integer arithmetic only)."""
    if tenths <= 0:
        return 0
    return (words * 6000 * 2 + tenths) // (2 * tenths)


def fmt_wpm(w10):
    return "%d.%d" % (w10 // 10, w10 % 10)


def check_timing(shots):
    res = []
    bad = []
    prev_start = prev_end = None
    for s in shots:
        if s["end"] <= s["start"]:
            bad.append("%s ends at or before its start" % s["id"])
        if prev_start is None:
            if s["start"] != 0:
                bad.append("%s must start at 0.0" % s["id"])
        else:
            if s["start"] < prev_start:
                bad.append("%s starts before the previous shot (non-monotonic)" % s["id"])
            elif s["start"] < prev_end:
                bad.append("%s overlaps the previous shot" % s["id"])
            elif s["start"] != prev_end:
                bad.append("%s leaves a %s s gap after the previous shot" % (
                    s["id"], fmt_tenths(s["start"] - prev_end)))
        prev_start, prev_end = s["start"], s["end"]
    res.append(_check("shot_timing", not bad, "; ".join(bad[:5]) or "%d shots, contiguous: no gap, no overlap"
                      % len(shots)))
    tot = max(s["end"] for s in shots)
    covered = sum(s["end"] - s["start"] for s in shots)
    ok = tot <= MAX_TOTAL_TENTHS and tot == total_tenths(shots) and covered == total_tenths(shots)
    res.append(_check("duration", ok, "%s s (max %s s), shot durations sum to %s s" % (
        fmt_tenths(tot), fmt_tenths(MAX_TOTAL_TENTHS), fmt_tenths(covered) if covered >= 0 else "-")))
    return res


def narration_stats(shots):
    words = sum(word_count(s["narration"]) for s in shots)
    tenths = sum(s["end"] - s["start"] for s in shots if s["narration"])
    return words, tenths


def check_wpm(shots):
    bad = []
    for s in shots:
        d = s["end"] - s["start"]
        w = word_count(s["narration"])
        if w == 0:
            if d > MAX_SILENT_TENTHS:
                bad.append("%s silent for %s s (max %s s)" % (s["id"], fmt_tenths(d), fmt_tenths(MAX_SILENT_TENTHS)))
        elif d <= 0:
            bad.append("%s has %d words in %s s" % (s["id"], w, "0.0" if d == 0 else "negative time"))
        elif not (WPM_LO * d <= w * 600 <= WPM_HI * d):
            bad.append("%s %s wpm" % (s["id"], fmt_wpm(wpm_tenths(w, d))))
    words, tenths = narration_stats(shots)
    if words == 0 or tenths == 0 or not (WPM_LO * tenths <= words * 600 <= WPM_HI * tenths):
        bad.append("overall %s wpm" % fmt_wpm(wpm_tenths(words, tenths)))
    return [_check("wpm", not bad, "; ".join(bad[:5]) or "%d words over %s s narrated, %s wpm (bounds %d-%d)" % (
        words, fmt_tenths(tenths), fmt_wpm(wpm_tenths(words, tenths)), WPM_LO, WPM_HI))]


def check_chapters(shots):
    order = []
    for s in shots:
        if not order or order[-1] != s["chapter"]:
            order.append(s["chapter"])
    ok = tuple(order) == REQUIRED_CHAPTERS
    return [_check("chapters", ok, "order %s" % order if not ok else "%d chapters in order" % len(order))]


def _corpus(shots, chapter=None, keys=("narration", "onscreen")):
    return "\n".join(s[k] for s in shots if chapter is None or s["chapter"] == chapter for k in keys)


def check_doc_mirror(md, script):
    shots = script["shots"]
    bad = []
    tot = fmt_tenths(total_tenths(shots))
    title = "# AI Fur Good v5.2.1 demo video script (%s s, under 3:00)" % tot
    if md.split("\n", 1)[0] != title:
        bad.append("H1 must be %r" % title)
    recipe = section(md, "Offline assembly recipe") or ""
    cmds = [ln for ln in recipe.split("\n") if ln.lstrip().startswith("ffmpeg ")]
    final = cmds[-1] if cmds else ""
    if (not final.endswith(' "$WORK/v521_demo.mp4"') or final.count(" -t ") != 1
            or (" -t %s " % tot) not in final):
        bad.append("the final ffmpeg command must write v521_demo.mp4 capped with -t %s" % tot)
    board = section(md, "Storyboard")
    rows = [] if board is None else [ln for ln in board.split("\n") if ln.strip()]
    want = [STORYBOARD_HEADER, STORYBOARD_RULE]
    want += ["| %s | %s | %s | %s | %s |" % (s["id"], fmt_tenths(s["start"]), fmt_tenths(s["end"]), s["chapter"],
                                              s["visual"]) for s in shots]
    if rows != want:
        diff = [w for r, w in zip(rows, want) if r != w][:1] or ["row count %d vs %d" % (len(rows), len(want))]
        bad.append("storyboard table differs from JSON (%s)" % diff[0][:60])
    nar = section(md, "Narration and on-screen text")
    lines = [] if nar is None else [ln for ln in nar.split("\n") if ln.strip()]
    want = []
    for s in shots:
        want.append("### %s (%s-%s s, %s)" % (s["id"], fmt_tenths(s["start"]), fmt_tenths(s["end"]), s["chapter"]))
        want.append("Narration: " + (s["narration"] or "(silent)"))
        want.append("On screen: " + s["onscreen"])
    if lines != want:
        diff = [w for r, w in zip(lines, want) if r != w][:1] or ["line count %d vs %d" % (len(lines), len(want))]
        bad.append("narration blocks differ from JSON (%s)" % diff[0][:60])
    return [_check("doc_mirror", not bad, "; ".join(bad) or "storyboard table and %d shot blocks match" % len(shots))]


def check_metric_pins(shots, sources):
    corpus = _corpus(shots)
    missing = []
    for text, rel in METRIC_PINS:
        if text not in corpus:
            missing.append("%r not in script" % text)
        elif text not in sources.get(rel, ""):
            missing.append("%r not in %s" % (text, os.path.basename(rel)))
    return [_check("metric_pins", not missing, "; ".join(missing[:6]) or "%d pins present" % len(METRIC_PINS))]


def source_numbers(sources):
    nums = set()
    for rel in (WRITEUP_REL, WALK_REL):
        nums.update(number_tokens(sources.get(rel, "")))
    return nums


def _shown_text(shots, title=""):
    """Everything spoken, shown or described, plus the title."""
    return title + "\n" + _corpus(shots, keys=("narration", "onscreen", "visual"))


def _norm_ws(text):
    """Casefolded, with every whitespace run collapsed to one ASCII space."""
    return " ".join(text.split()).casefold()


def check_numbers(shots, sources, title=""):
    allowed = source_numbers(sources)
    corpus = _shown_text(shots, title)
    toks = number_tokens(corpus)
    unsourced = sorted(set(t for t in toks if t not in allowed))
    return [_check("numbers_sourced", bool(toks) and not unsourced,
                   "unsourced %s" % unsourced[:8] if unsourced else "%d numbers, all quoted from the Writeup draft "
                   "or walkthrough" % len(toks))]


def check_phrases(shots, title=""):
    bad = []
    for ch, phrases in sorted(CHAPTER_PHRASES.items()):
        text = _norm_ws(_corpus(shots, ch))
        for p in phrases:
            if p not in text:
                bad.append("%s lacks %r" % (ch, p))
    shown = _shown_text(shots, title)
    all_text = _norm_ws(shown)
    for p in FORBIDDEN_PHRASES:
        if p in all_text:
            bad.append("forbidden %r" % p)
    if _SLASH_100_RE.search(all_text):
        bad.append("forbidden '/100'")
    toks = set(number_tokens(shown))
    for n in FORBIDDEN_NUMBERS:
        if n in toks:
            bad.append("rubric number %s shown" % n)
    return [_check("phrases", not bad, "; ".join(bad[:6]) or "required phrases present, forbidden absent")]


def check_judge_leap(jl):
    ok = isinstance(jl, dict) and sorted(jl) == sorted(JUDGE_LEAP) and all(
        type(jl[k]) is type(v) and jl[k] == v for k, v in JUDGE_LEAP.items())
    return [_check("judge_leap", ok, "79 -> 86-89 internal self-assessed estimate, shown_in_video=false" if ok
                   else "judge_leap must equal %s" % canonical_json(JUDGE_LEAP).strip())]


def url_problems(text, where=""):
    """Unpinned '://' links (failing closed past MAX_URLS), forbidden schemes (also when split by spaces or tabs, as
    in 'java script:' or 'data :x') and protocol-relative '//' links. Returns (problems, urls)."""
    bad = []
    urls = url_hits(text)
    if len(urls) > MAX_URLS:
        bad.append("%smore than %d '://' links" % (where, MAX_URLS))
    for u in urls[:MAX_URLS]:
        if u not in PINNED_URLS:
            bad.append("%sunpinned url %r" % (where, u[:80]))
    squeezed = _HWS_RE.sub("", text).casefold()
    for s in BAD_SCHEMES:
        if s in squeezed:
            bad.append("%sscheme %r" % (where, s))
    i = text.find("//")
    while i != -1:
        if i == 0 or text[i - 1] != ":":
            bad.append("%sprotocol-relative or stray '//'" % where)
            break
        i = text.find("//", i + 2)
    return bad, urls


def check_urls(md, writeup, extra=()):
    """The script must carry both pinned links and nothing else; extra texts (the title, the rendered SRT and
    manifest) may carry only pinned links."""
    bad, urls = url_problems(md)
    for u in PINNED_URLS:
        if u not in writeup:
            bad.append("pinned url not in Writeup draft")
        if u not in urls:
            bad.append("pinned url missing from script")
    for name, text in extra:
        bad += url_problems(text, "%s: " % name)[0]
    return [_check("urls", not bad, "; ".join(bad[:5]) or "%d urls, all pinned https links" % len(urls))]


def writeup_diff_words(old, new):
    sm = difflib.SequenceMatcher(None, old.split(), new.split(), autojunk=False)
    n = 0
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag != "equal":
            n += (i2 - i1) + (j2 - j1)
    return n


WRITEUP_DIFF_WORDS = 1470


def check_writeup(sources, digests):
    w = word_count(sources[WRITEUP_REL])
    d = writeup_diff_words(sources[WRITEUP_V52_REL], sources[WRITEUP_REL])
    ok = (digests[WRITEUP_REL] == FROZEN_V521[WRITEUP_REL] and w == WRITEUP_WORDS and w <= MAX_WORDS
          and d == WRITEUP_DIFF_WORDS and d <= MAX_WORDS)
    return [_check("writeup", ok, "%d words (pinned %d, max %d); diff from v5.2 %d words (pinned %d, max %d)" % (
        w, WRITEUP_WORDS, MAX_WORDS, d, WRITEUP_DIFF_WORDS, MAX_WORDS))], {"words": w, "diff_words": d}


def web_tree(comp):
    rows = []
    base = os.path.join(comp, "web")
    for root, dirs, files in os.walk(base):
        dirs.sort()
        for name in sorted(files):
            p = os.path.join(root, name)
            rows.append((os.path.relpath(p, comp).replace(os.sep, "/"), sha256_hex(_read_bytes(p))))
    rows.sort()
    blob = "".join("%s  %s\n" % (h, r) for r, h in rows).encode("utf-8")
    return len(rows), sha256_hex(blob)


def check_frozen(comp, digests):
    bad = [rel for rel, want in sorted(list(FROZEN_V52.items()) + list(FROZEN_V521.items())) if digests[rel] != want]
    size = os.path.getsize(os.path.join(comp, BUNDLE_REL))
    n, tree = web_tree(comp)
    ok = not bad and size == BUNDLE_BYTES and n == WEB_TREE_FILES and tree == WEB_TREE_DIGEST
    return [_check("frozen", ok, "%d v5.2 + %d v5.2.1 pins, changed %s, bundle %d B, web/ %d files %s" % (
        len(FROZEN_V52), len(FROZEN_V521), bad, size, n, tree[:12]))], {"files": n, "digest": tree}


def py_hygiene(rel, text):
    bad = []
    try:
        tree = ast.parse(text, filename=rel)
    except SyntaxError as e:
        return ["%s: syntax error line %s" % (rel, e.lineno)]
    for node in ast.walk(tree):
        if isinstance(node, ast.Assert):
            bad.append("%s:%d assert" % (rel, node.lineno))
        elif isinstance(node, ast.Import):
            for a in node.names:
                if a.name.split(".")[0] in _BANNED_MODULES:
                    bad.append("%s:%d import %s" % (rel, node.lineno, a.name))
        elif isinstance(node, ast.ImportFrom):
            if (node.module or "").split(".")[0] in _BANNED_MODULES:
                bad.append("%s:%d from %s" % (rel, node.lineno, node.module))
        elif isinstance(node, ast.Attribute) and node.attr in _BANNED_ATTRS:
            bad.append("%s:%d .%s" % (rel, node.lineno, node.attr))
        elif isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "__import__":
            bad.append("%s:%d __import__" % (rel, node.lineno))
    return bad


def check_hygiene(texts):
    bad = []
    for rel in ADDED_PY:
        if rel in texts:
            bad += py_hygiene(rel, texts[rel])
    for rel, t in sorted(texts.items()):
        n = non_ascii_count(t)
        if n:
            bad.append("%s: %d non-ASCII/control characters (%d format)" % (rel, n, cf_count(t)))
        if rel == RENDERED_MANIFEST and "\\u" in t:
            bad.append("%s: escaped non-ASCII character" % rel)
    return [_check("hygiene", not bad, "; ".join(bad[:6]) or "%d Python files: 0 assert, 0 process/network "
                   "imports; %d files ASCII only" % (len([r for r in ADDED_PY if r in texts]), len(texts)))]


def check_leaks(texts, ids_by_len, decoded=None):
    """Leak scan over the files in texts plus, when given, decoded JSON string values (name -> text). The decoded
    texts are scanned with the same rules but are not counted as files in the detail."""
    bad = []
    scanned = sorted(texts.items()) + sorted((decoded or {}).items())
    for rel, t in scanned:
        e = email_hits(t)
        h = identity_hits(t)
        if e:
            bad.append("%s: %d e-mail" % (rel, len(e)))
        if h:
            bad.append("%s: %d identity/home terms" % (rel, len(h)))
    res = [_check("leaks_text", not bad, "; ".join(bad[:5]) or "0 e-mail, 0 home paths, 0 commercial terms in %d "
                  "files" % len(texts))]
    if ids_by_len is None:
        res.append(_check("leaks_ids", False, "not run: pass --train-csv", status="not_run"))
    else:
        hits = []
        for rel, t in scanned:
            if id_hits(t, ids_by_len):
                hits.append(rel)
        res.append(_check("leaks_ids", not hits, "hits in %s" % hits if hits else "0/%d RescuerID, 0/%d PetID in %d "
                          "files" % (TRAIN_ID_COUNTS[0], TRAIN_ID_COUNTS[1], len(texts))))
    return res


# ------------------------------------------------------------------------------------------- train ids

def load_train_ids(path, expect=TRAIN_ID_COUNTS):
    data = _read_bytes(path, MAX_CSV_BYTES).decode("utf-8")
    if not data:
        raise Unsafe("--train-csv: empty file")
    csv.field_size_limit(1 << 20)
    rows = csv.DictReader(io.StringIO(data, newline=""))
    resc, pets = set(), set()
    try:
        for r in rows:
            rid, pid = r["RescuerID"], r["PetID"]
            if not isinstance(rid, str) or not isinstance(pid, str):
                raise Unsafe("--train-csv: short row")
            resc.add(rid.strip())
            pets.add(pid.strip())
    except KeyError:
        raise Unsafe("--train-csv: RescuerID/PetID columns missing") from None
    resc.discard("")
    pets.discard("")
    if (len(resc), len(pets)) != tuple(expect):
        raise Unsafe("--train-csv: %d RescuerIDs / %d PetIDs, expected exactly %d / %d" % (
            len(resc), len(pets), expect[0], expect[1]))
    by_len = {}
    for i in resc | pets:
        by_len.setdefault(len(i), set()).add(i.casefold())
    return by_len


# ------------------------------------------------------------------------------------------- captions + manifest

def caption_cues(shots):
    """[(start_ms, end_ms, [lines])] for every narrated shot; time split by words, integer arithmetic."""
    cues = []
    for s in shots:
        if not s["narration"]:
            continue
        chunks = []
        for sent in split_sentences(s["narration"]):
            chunks += sentence_cues(sent.split())
        words = [word_count(" ".join(c)) for c in chunks]
        total = sum(words)
        a, b = s["start"] * 100, s["end"] * 100
        dur = b - a
        cum = 0
        prev = a
        for c, w in zip(chunks, words):
            cum += w
            end = a + (dur * cum * 2 + total) // (2 * total)
            cues.append((prev, end, c))
            prev = end
    return cues


SRT_MAX_MS = 100 * 3600000


def fmt_ms(ms):
    if isinstance(ms, bool) or not isinstance(ms, int) or not 0 <= ms < SRT_MAX_MS:
        raise ScriptError("srt time %r out of range" % (ms,))
    h, rem = divmod(ms, 3600000)
    m, rem = divmod(rem, 60000)
    s, ms = divmod(rem, 1000)
    return "%02d:%02d:%02d,%03d" % (h, m, s, ms)


def build_srt(shots):
    parts = []
    for n, (a, b, lines) in enumerate(caption_cues(shots), 1):
        parts.append("%d\n%s --> %s\n%s\n" % (n, fmt_ms(a), fmt_ms(b), "\n".join(lines)))
    return "\n".join(parts)


def parse_srt(text):
    cues = []
    for n, block in enumerate(text.split("\n\n"), 1):
        lines = block.strip("\n").split("\n")
        if len(lines) < 3 or lines[0] != str(n):
            raise ScriptError("srt cue %d malformed" % n)
        m = _SRT_TIME_RE.fullmatch(lines[1])
        if not m:
            raise ScriptError("srt cue %d bad time line" % n)
        g = [int(x) for x in m.groups()]
        if g[1] >= 60 or g[2] >= 60 or g[5] >= 60 or g[6] >= 60:
            raise ScriptError("srt cue %d minutes or seconds out of range" % n)
        a = ((g[0] * 60 + g[1]) * 60 + g[2]) * 1000 + g[3]
        b = ((g[4] * 60 + g[5]) * 60 + g[6]) * 1000 + g[7]
        cues.append((a, b, lines[2:]))
    return cues


def check_captions(shots, srt):
    bad = []
    try:
        cues = parse_srt(srt)
    except ScriptError as e:
        return [_check("captions", False, str(e))]
    prev = 0
    for n, (a, b, lines) in enumerate(cues, 1):
        if b <= a or a < prev:
            bad.append("cue %d not monotonic" % n)
        prev = b
        for ln in lines:
            if len(ln) > MAX_LINE:
                bad.append("cue %d line over %d chars" % (n, MAX_LINE))
        if len(lines) > 2:
            bad.append("cue %d has %d lines" % (n, len(lines)))
    last_narrated = max(s["end"] for s in shots if s["narration"]) * 100 if any(s["narration"] for s in shots) else 0
    if not cues or cues[-1][1] != last_narrated:
        bad.append("last cue does not end with the last narrated shot")
    kept = sum(word_count(" ".join(c[2])) for c in cues)
    want = narration_stats(shots)[0]
    if kept != want:
        bad.append("captions keep %d of %d words" % (kept, want))
    return [_check("captions", not bad, "; ".join(bad[:5]) or "%d cues, %d words, max %d chars per line" % (
        len(cues), kept, MAX_LINE))]


def build_manifest(script, srt, digests, writeup_info, tree):
    shots = script["shots"]
    words, tenths = narration_stats(shots)
    out_shots = []
    for s in shots:
        d = s["end"] - s["start"]
        w = word_count(s["narration"])
        out_shots.append({
            "id": s["id"], "chapter": s["chapter"], "start": fmt_tenths(s["start"]), "end": fmt_tenths(s["end"]),
            "duration": fmt_tenths(d), "words": w, "wpm": fmt_wpm(wpm_tenths(w, d)) if w else "0.0",
            "visual": s["visual"], "onscreen": s["onscreen"], "narration": s["narration"],
            "narration_sha256": sha256_hex(s["narration"].encode("utf-8")),
        })
    return {
        "schema": MANIFEST_SCHEMA,
        "title": script["title"],
        "total_s": fmt_tenths(total_tenths(shots)),
        "max_total_s": fmt_tenths(MAX_TOTAL_TENTHS),
        "narration": {"words": words, "narrated_s": fmt_tenths(tenths), "wpm": fmt_wpm(wpm_tenths(words, tenths)),
                      "wpm_bounds": [WPM_LO, WPM_HI], "voice": "offline synthetic voice (Kokoro-82M, Apache-2.0)"},
        "chapters": list(REQUIRED_CHAPTERS),
        "shots": out_shots,
        "captions": {"format": "srt", "sha256": sha256_hex(srt.encode("utf-8")), "cues": len(caption_cues(shots)),
                     "max_line_chars": MAX_LINE},
        "judge_leap": script["judge_leap"],
        "links": list(PINNED_URLS),
        "release_pack": {
            "script": {"path": SCRIPT_REL, "sha256": digests[SCRIPT_REL]},
            "frozen_v52": {k: FROZEN_V52[k] for k in sorted(FROZEN_V52)},
            "frozen_v521": {k: RENDER_RECORD_V521[k] for k in sorted(RENDER_RECORD_V521)},
            "bundle_bytes": BUNDLE_BYTES,
            "web_tree": {"files": tree["files"], "sha256": tree["digest"]},
            "writeup_v521": {"words": RENDER_RECORD_WRITEUP["words"],
                             "diff_words_from_v52": RENDER_RECORD_WRITEUP["diff_words"], "max_words": MAX_WORDS},
            "video_binary_committed": False,
        },
    }


# ------------------------------------------------------------------------------------------- run

def load_repo(comp):
    if not os.path.isdir(comp):
        raise Unsafe("--repo-root is not a directory")
    rels = sorted(set((SCRIPT_REL, WRITEUP_REL, WRITEUP_V52_REL, WALK_REL) + ADDED_FILES
                      + tuple(FROZEN_V52) + tuple(FROZEN_V521)))
    raw = {}
    for rel in rels:
        raw[rel] = _read_bytes(os.path.join(comp, rel), MAX_DOC_BYTES if rel == SCRIPT_REL else MAX_FILE_BYTES)
    digests = {rel: sha256_hex(b) for rel, b in raw.items()}
    texts = {rel: raw[rel].decode("utf-8") for rel in rels if not rel.endswith(".json")}
    return texts, digests


def check_script_doc(md, texts, rendered=()):
    """Every check that reads only the script and its two sources (and, for the url scan, the rendered outputs).
    Returns (checks, parsed script or None)."""
    checks = []
    script = None
    try:
        script = parse_script(md)
        checks.append(_check("script_parse", True, "%d shots" % len(script["shots"])))
    except ScriptError as e:
        checks.append(_check("script_parse", False, str(e)))
    if script is not None:
        shots = script["shots"]
        checks += check_timing(shots)
        checks += check_wpm(shots)
        checks += check_chapters(shots)
        checks += check_doc_mirror(md, script)
        checks += check_metric_pins(shots, texts)
        checks += check_numbers(shots, texts, script["title"])
        checks += check_phrases(shots, script["title"])
        checks += check_judge_leap(script["judge_leap"])
    extra = list(rendered)
    if script is not None:
        extra.insert(0, ("title", script["title"]))
    checks += check_urls(md, texts[WRITEUP_REL], extra)
    return checks, script


def run(comp, ids_by_len=None):
    """Returns (exit_code, report, srt_text_or_None, manifest_or_None)."""
    texts, digests = load_repo(comp)
    md = texts[SCRIPT_REL]
    srt = manifest = None
    w_checks, w_info = check_writeup(texts, digests)
    f_checks, tree = check_frozen(comp, digests)
    checks, script = check_script_doc(md, texts)
    rendered = {}
    cap_checks = []
    if script is not None:
        try:
            srt = build_srt(script["shots"])
        except ScriptError as e:
            cap_checks = [_check("captions", False, str(e))]
        else:
            cap_checks = check_captions(script["shots"], srt)
            manifest = build_manifest(script, srt, digests, w_info, tree)
            rendered = {RENDERED_SRT: srt, RENDERED_MANIFEST: canonical_json(manifest)}
            # Second pass of the script checks with the url scan also reading the rendered outputs.
            checks, script = check_script_doc(md, texts, sorted(rendered.items()))
    checks += w_checks
    checks += f_checks
    added = {rel: texts[rel] for rel in ADDED_FILES}
    added.update(rendered)
    checks += check_hygiene(added)
    decoded = {}
    if script is not None:
        decoded["decoded:script"] = "\n".join(string_leaves(script))
    if manifest is not None:
        decoded["decoded:manifest"] = "\n".join(string_leaves(manifest))
    checks += check_leaks(added, ids_by_len, decoded)
    checks += cap_checks
    counts = {k: sum(1 for c in checks if c["status"] == k) for k in ("pass", "fail", "not_run")}
    code = 1 if counts["fail"] else (3 if counts["not_run"] else 0)
    verdict = {0: "V521_DEMO_PACK_GO", 1: "V521_DEMO_PACK_HOLD", 3: "V521_DEMO_PACK_INCOMPLETE"}[code]
    report = {"schema": SCHEMA, "verdict": verdict, "exit_code": code, "counts": counts, "checks": checks}
    if script is not None and manifest is not None:
        words, tenths = narration_stats(script["shots"])
        report["video"] = {"total_s": manifest["total_s"], "shots": len(script["shots"]), "words": words,
                           "narrated_s": fmt_tenths(tenths), "wpm": manifest["narration"]["wpm"],
                           "srt_sha256": manifest["captions"]["sha256"], "srt_cues": manifest["captions"]["cues"],
                           "manifest_sha256": sha256_hex(canonical_json(manifest).encode("utf-8"))}
    report["writeup"] = w_info
    return code, report, srt, manifest


# ------------------------------------------------------------------------------------------- redos

def _redos_parse(text):
    try:
        return parse_script(text)
    except ScriptError:
        return None


def _redos_mirror(text):
    shots = [{"id": "S00", "chapter": "x", "start": 0, "end": 10, "visual": "v", "onscreen": "o", "narration": "n"}]
    return check_doc_mirror(text, {"shots": shots})


def _max_shots(text, chapter="hook"):
    """The largest script parse_script accepts, filled from a probe: MAX_SHOTS shots with full visual/on-screen
    fields and MAX_NARRATION_CHARS of narration spread over the first shots."""
    shots = []
    per = MAX_NARRATION_CHARS // MAX_SHOT_NARRATION
    for i in range(MAX_SHOTS):
        a = (i * MAX_FIELD_CHARS) % max(1, len(text))
        field = text[a:a + MAX_FIELD_CHARS]
        nar = text[i * MAX_SHOT_NARRATION:(i + 1) * MAX_SHOT_NARRATION] if i < per else ""
        shots.append({"id": "S%02d" % i, "chapter": chapter, "start": i * 45, "end": (i + 1) * 45,
                      "visual": field, "onscreen": field, "narration": nar})
    return shots


def _redos_srt(text):
    return parse_srt_safe(build_srt(_max_shots(text)))


def parse_srt_safe(text):
    try:
        return parse_srt(text)
    except ScriptError:
        return []


def _redos_phrases(text):
    shots = _max_shots(text)
    return check_phrases(shots) + check_numbers(shots, {WRITEUP_REL: text[:16384], WALK_REL: text[16384:32768]})


def redos_report(kib=72):
    n = kib * 1024
    probes = {
        "spaces": " " * n, "words": "a " * (n // 2), "at_signs": "@" * n, "local_run": "a" * (n - 1) + "@",
        "dots": "a@" + "." * (n - 2), "digits": "1" * n, "digit_dots": "1." * (n // 2), "digit_commas": "1," * (n // 2),
        "rm_digits": "RM1 " * (n // 4), "letters_digits": "a1" * (n // 2), "scheme_run": "://" * (n // 3),
        "url_long": "https://" + "a" * (n - 8), "fences": "```json\n" * (n // 8),
        "fence_open": "```json\n" + "{" * (n - 8),
        "json_nest": "```json\n" + "[" * (n - 16) + "\n```", "headings": "## Storyboard\n" * (n // 14),
        "table_rows": "| S00 | 0.0 | 1.0 | x | y |\n" * (n // 27), "periods": ". " * (n // 2), "dot_run": "." * n,
        "long_word": "x" * n, "srt_like": "1\n00:00:00,000 --> 00:00:01,000\nx\n\n" * (n // 40),
        "newlines": "\n" * n, "pipes": "|" * n, "home": "/" + "Users/" * (n // 7), "nonascii": "\u00e9" * n,
        "colons": ":" * n, "time_like": "12.5" * (n // 4), "hash_like": "bf84f90a4bc8 " * (n // 13),
        "zero_width": "a\u200b" * (n // 2), "slashes": "/" * n, "slash_space": "/ " * (n // 2),
        "slash_100": "/ 100" * (n // 5), "tabs": "\t" * n, "dot_digits": ".9" * (n // 2),
        "fence_upper": "```JSON \n" * (n // 9), "split_scheme": "java\tscript :" * (n // 13),
    }
    ids = {32: {"0123456789abcdef0123456789abcdef"}, 9: {"abcdefghi"}}
    fns = {
        "word_count": word_count, "number_tokens": number_tokens, "email_hits": email_hits,
        "identity_hits": identity_hits, "id_hits": lambda t: id_hits(t, ids), "url_hits": url_hits,
        "non_ascii_count": non_ascii_count, "sections": sections, "split_sentences": split_sentences,
        "wrap_lines": lambda t: wrap_lines(t.split()), "parse_script": _redos_parse, "doc_mirror": _redos_mirror,
        "check_urls": lambda t: check_urls(t, ""), "srt_roundtrip": _redos_srt, "parse_srt": parse_srt_safe,
        "phrases_numbers": _redos_phrases,
    }
    worst = {}
    for fname, fn in fns.items():
        w = 0.0
        for text in probes.values():
            cpu = []
            for _ in range(3):
                t0 = time.process_time()
                fn(text)
                cpu.append((time.process_time() - t0) * 1000.0)
            w = max(w, min(cpu))
        worst[fname] = round(w, 3)
    mx = max(worst.values())
    return (0 if mx < REDOS_LIMIT_MS else 1), {
        "schema": SCHEMA + "#redos", "kib": kib, "limit_ms": REDOS_LIMIT_MS, "max_ms": mx, "probes": sorted(probes),
        "per_function_max_ms": worst}


# ------------------------------------------------------------------------------------------- cli

class _Parser(argparse.ArgumentParser):
    def error(self, message):
        raise Unsafe(message)


def _path(v):
    if not v or any(ord(c) < 32 for c in v):
        raise argparse.ArgumentTypeError("bad path")
    if ".." in v.replace("\\", "/").split("/"):
        raise argparse.ArgumentTypeError("path must not contain '..' segments")
    return os.path.abspath(v)


def build_parser():
    p = _Parser(prog="v521_demo_video_pack.py", add_help=True)
    sub = p.add_subparsers(dest="cmd")
    c = sub.add_parser("check")
    c.add_argument("--repo-root", type=_path, required=True)
    c.add_argument("--train-csv", type=_path, default=None)
    for name in ("srt", "manifest"):
        s = sub.add_parser(name)
        s.add_argument("--repo-root", type=_path, required=True)
        s.add_argument("--out", type=_path, default=None)
    sc = sub.add_parser("scan")
    sc.add_argument("--train-csv", type=_path, required=True)
    sc.add_argument("files", nargs="+", type=_path)
    r = sub.add_parser("redos")
    r.add_argument("--kib", type=int, default=72)
    return p


def repo_top(comp):
    """The enclosing checkout (nearest ancestor holding .git), or the competition dir itself."""
    d = os.path.realpath(comp)
    while True:
        if os.path.lexists(os.path.join(d, ".git")):
            return d
        parent = os.path.dirname(d)
        if parent == d:
            return os.path.realpath(comp)
        d = parent


def safe_out(out, comp):
    check_parent_dirs(out)
    if os.path.lexists(out):
        raise Unsafe("--out exists; refusing to overwrite")
    parent = os.path.realpath(os.path.dirname(out))
    if not os.path.isdir(parent):
        raise Unsafe("--out directory does not exist")
    top = repo_top(comp)
    if parent == top or parent.startswith(top.rstrip(os.sep) + os.sep):
        raise Unsafe("--out must be outside the repository (use a temp dir)")
    return os.path.join(parent, os.path.basename(out))


def _write_new(path, text):
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644)
    with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)


def scan_files(paths, ids_by_len):
    rows = []
    for p in paths:
        t = _read_text(p)
        rows.append({"file": os.path.basename(p), "ids": len(id_hits(t, ids_by_len)), "emails": len(email_hits(t)),
                     "identity": len(identity_hits(t)), "non_ascii": non_ascii_count(t)})
    bad = sum(r["ids"] + r["emails"] + r["identity"] for r in rows)
    return (0 if not bad else 1), {"schema": SCHEMA + "#scan", "files": rows, "hits": bad,
                                   "id_universe": list(TRAIN_ID_COUNTS)}


def main(argv=None):
    try:
        a = build_parser().parse_args(sys.argv[1:] if argv is None else argv)
        if a.cmd == "check":
            ids = load_train_ids(a.train_csv) if a.train_csv else None
            code, report, _, _ = run(a.repo_root, ids)
            sys.stdout.write(canonical_json(report))
            return code
        if a.cmd in ("srt", "manifest"):
            out = safe_out(a.out, a.repo_root) if a.out else None
            code, report, srt, manifest = run(a.repo_root, None)
            if code not in (0, 3) or srt is None:
                failed = [c["check"] for c in report["checks"] if c["status"] == "fail"]
                sys.stderr.write("refusing to build: failed checks %s\n" % failed)
                return 1
            text = srt if a.cmd == "srt" else canonical_json(manifest)
            if out:
                _write_new(out, text)
            else:
                sys.stdout.write(text)
            return 0
        if a.cmd == "scan":
            code, report = scan_files(a.files, load_train_ids(a.train_csv))
            sys.stdout.write(canonical_json(report))
            return code
        if a.cmd == "redos":
            if not 1 <= a.kib <= 1024:
                raise Unsafe("--kib must be 1..1024")
            code, report = redos_report(a.kib)
            sys.stdout.write(canonical_json(report))
            return code
        raise Unsafe("command required: check, srt, manifest, scan or redos")
    except (Unsafe, OSError, UnicodeError, csv.Error) as e:
        sys.stderr.write("error: %s\n" % (str(e)[:200],))
        return 2


if __name__ == "__main__":
    sys.exit(main())
