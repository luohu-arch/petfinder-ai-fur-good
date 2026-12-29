#!/usr/bin/env python3
"""v5.6 Writeup submission pack (Item 734): D-5 wording fix and offline judge-repro verifier (Python 3.9+, stdlib).

Academic entry. Offline and text-only: 0 network, 0 downloads, 0 ffmpeg, 0 GPU, USD 0, 0 binary outputs. The frozen
judge kit (scripts/v56_judge_kit.py, commit fb0e3ea36b42) is loaded read-only after its SHA-256 is checked, and its
scanners are reused unchanged.

  emit-writeup-pack --out-dir <abs dir> [--train-csv <abs file>]
      Writes v56_writeup_delta.md (the Item 701 Writeup delta with the Item 730 D-5 wording fixed), the offline
      judge-repro manifest (v56_judge_repro_manifest.json and .md) and SHA256SUMS into a new or empty directory
      outside every git checkout. Output bytes are identical on every run.
  verify-writeup-pack --pack-dir <abs dir> --train-csv <abs file>
      Checks the seal, the exact file set, canonical bytes, the frozen kit's WRITEUP_GO, the D-5 fix (and that the
      bare two-word timer phrase is gone), pinned facts, the 4 honesty labels, MP4_HOLD_PENDING_KOKORO honesty (no
      video link), and 0 of the 20,588 train IDs (case-sensitive, casefolded, NFKC) in every file.
  simulate-pack-matrix [--fs-dir <abs empty dir>]
      Deterministic fixture matrix; one JSON report whose digest is identical across runs. Fixtures live in a
      private temp dir (prefix "i734.") that is removed at the end.
  redos-bench
      >= 24 adversarial 64-256 KiB probes (Delta-1 adds 11 non-ASCII copy-scan, writeup, manifest and 60,000 B
      Markdown-manifest probes; Delta-2 adds 7 FILE_CAP writeup and multi-file non-ASCII verify probes), 3 runs
      with the garbage collector on and 3 off; pass when the larger median is <= 25 ms for every probe.

Delta-1 (Item 734 R0 review I-1..I-4, N-1..N-3): one claim view per copy scan; exact shapes and PackError on every
public entry point; exact-case --pack-dir, --fs-dir and --train-csv; D-5 punctuation view, MP4_READY claims, JSON
keys and text outside the delta markers scanned; the Item 701 token hash and every manifest field checked.

Delta-2 (Item 734 Delta-1 review D1-I-1, D1-I-2, D1-N-1..D1-N-3): bounded manifest shapes (int bits, nodes, string
characters); one claim view per scanned text, shared by the writeup checks, copy scans and the train-ID scan, from a
claim_view equivalent that skips NFKC on NFKC text; typographic punctuation in the D-5 / MP4_READY view; no KitError
from build_manifest; exact case on every ancestor of --pack-dir, --fs-dir and --train-csv.

Exit codes: 0 pass; 1 a check failed (JSON report on stdout); 2 bad command line, unsafe path or unreadable input
(stdout stays empty, one line on stderr).
"""

from __future__ import annotations

import argparse
import gc
import hashlib
import json
import operator
import os
import shutil
import stat
import sys
import tempfile
import time
import types
import unicodedata

sys.dont_write_bytecode = True

SCHEMA = "petfinder-v56-writeup-submission-pack/1"
ITEM = 734
JUDGE_KIT_FILE = "v56_judge_kit.py"
JUDGE_KIT_COMMIT = "fb0e3ea36b42"
JUDGE_KIT_BYTES = 93716
JUDGE_KIT_SHA256 = "7b423561714a47cd2d97fbe2b5cf0b240e678f33be35a2d57df5770bbb320faa"
RELEASE_COMMIT = "6cf78f7cd051"
LIVE_URL = "https://luohu-arch.github.io/petfinder-ai-fur-good/v56/"
ZIP_NAME = "petfinder-v56-offline.zip"
ZIP_BYTES = 103183
ZIP_SHA256 = "42522554dc85312796c212f736961fdf981c95029ce8166418f756a1382c4956"
MODEL_INNER_SHA12 = "bf84f90a4bc8"
HOLD_STATUS = "MP4_HOLD_PENDING_KOKORO"
LABELS = ("NOT_YET_RUN", "UNMEASURED_PENDING_PILOT", "NEEDS_NATIVE_REVIEW", "[simulated]")
WORD_LIMIT = 1500
BEGIN = "<!-- WRITEUP-V56-DELTA-BEGIN -->"
END = "<!-- WRITEUP-V56-DELTA-END -->"
D5_OLD = "no " + "timers"  # the bare phrase; spelled in two parts so this file does not carry it as one string
D5_NEW = ("no background timers (an opt-in manual stopwatch shows minutes on screen only and stores "
          "nothing)")
# SHA-256 of the whitespace-collapsed Item 701 Writeup delta block (689 words): the D-5 fix reverted must give it.
ITEM701_TOKENS_SHA256 = "71a5fb9e7394deacd87993ebfa22cbef8cdd9b27e1cfc63f905d405c5356e80d"
PINS = ("42,704 B", "65,536 B", "302,448 B", "327,680 B", "103,183 B", "42522554dc85", "306,071 B", "249,117 B",
        MODEL_INNER_SHA12, "connect-src 'none'", "SIM-0001", "SIM-0003", "20,588", "14 of 14", LIVE_URL)
VIDEO_MARKERS = (".mp4", ".mov", ".webm", ".mkv", "youtube", "youtu.be", "vimeo", "video link", "watch the video")
WRITEUP_FILE = "v56_writeup_delta.md"
MANIFEST_JSON = "v56_judge_repro_manifest.json"
MANIFEST_MD = "v56_judge_repro_manifest.md"
SUMS_FILE = "SHA256SUMS"
SEALED = (WRITEUP_FILE, MANIFEST_JSON, MANIFEST_MD)
PACK_FILES = SEALED + (SUMS_FILE,)
FILE_CAP = 64 * 1024  # every pack file; text views are capped at 65,536 characters like the frozen kit
SUMS_CAP = 4096
MAX_HITS = 64
REDOS_MAX_MS = 25.0
TMP_PREFIX = "i734."

LIVE_FILES = (("index.html", 5144, "48d1a526424b"), ("app.css", 2030, "c7dda71f5b6b"),
              ("core.js", 35530, "9c63d09140d4"), ("triage.js", 4966, "00760dd3a8af"),
              ("model_v51.js", 249117, "99b4f367d64c"), ("extras.js", 5661, "e6a47b4503b6"),
              ("MANIFEST.json", 823, "1dd9ac582f8a"))

WRITEUP_BODY = "\n".join((
    "",
    "### v5.6 Update: An Offline Shelter Workflow on a 360 px Phone",
    "",
    "**What changed since v5.1.** v5.1 proved the model and the editor. v5.6 asks a narrower question: can a small",
    "Malaysian rescue shelter, with one volunteer, one phone and no reliable internet, go from \"this listing needs",
    "help\" to \"a poster is saved on the phone\" in three taps? v5.6 adds three things on top of the frozen v5.5 page",
    "(which is unchanged).",
    "",
    "**K1: Fast first load, lazy everything else.** The page now opens with three files: `index.html`, `app.css`",
    "and `core.js`, `42,704 B` in total (budget `65,536 B`). The triage list (`triage.js`), the frozen v5.1 model",
    "(`model_v51.js`, `249,117 B`) and optional tools (`extras.js`) load only when asked, through one loader with a",
    "frozen allowlist of three names. The full page is `302,448 B` (budget `327,680 B`). The model is the same v5.1",
    "bundle, byte-identical (inner SHA-256 `bf84f90a4bc8`), wrapped as a script because the page CSP sets",
    "`connect-src 'none'`, so nothing can be fetched. If the model has not loaded, triage falls back to a simple",
    "synthetic age rule and says so.",
    "",
    "**K2: Triage to poster in three required actions.** From \"Open triage\": (1) \"Make poster\" on a card copies",
    "the pet name, shelter and badge into the poster studio, with a banner such as \"Prefilled from SIM-0003",
    "[simulated]\"; (2) choose a photo, or a placeholder is drawn; (3) \"Download poster (PNG)\". The hand-off is a",
    "single in-memory call: no URL hash, no storage, no messaging. Layout targets a 360 px phone: one column below",
    "400 px, 44 px touch targets, no fixed width above 336 px and no hidden horizontal overflow. Copy is available",
    "in English, Bahasa Malaysia and Chinese; the BM and ZH strings carry `NEEDS_NATIVE_REVIEW` because no native",
    "speaker has checked them yet.",
    "",
    "**K3: A deterministic offline ZIP for shelters.** Many shelters cannot rely on a download link. v5.6 ships one",
    "file, `petfinder-v56-offline.zip` (`103,183 B`, SHA-256 `42522554dc85`), that travels by USB cable, SD card or",
    "Bluetooth and opens from local files. It has 9 entries (`306,071 B` unpacked): the 7 web files, a plain-text",
    "`README_SHELTER.txt` quick start, and `SHA256SUMS` so anyone can check the files with `sha256sum -c`. Two",
    "builds produce identical bytes (sorted entries, fixed date, fixed compression, mode 0644). The builder refuses",
    "to run unless the page gate is green, and the verifier refuses symlinks, path traversal, duplicate or extra",
    "entries, header smuggling, oversize files, hash mismatches and any training-ID leak.",
    "",
    "**Privacy and safety by construction.** No network code, no background timers (an opt-in manual stopwatch",
    "shows minutes on screen only and stores nothing), no storage, no cookies, no `innerHTML` or `eval`, no",
    "external URL. Posters are saved on the device only. All listings are synthetic (`SIM-0001` to `SIM-0012`, plus",
    "one typed listing). We check every page file, the ZIP and this writeup against all 20,588 PetFinder training",
    "identifiers (case-sensitive, case-insensitive and Unicode-normalized views): 0 matches.",
    "",
    "**How we tested it.** A fail-closed gate (`V56_GO`, 14 of 14 checks) pins file sizes, hashes, the CSP, the",
    "lazy allowlist, touch-target rules and the honesty labels. The ZIP kit has its own builder and verifier with",
    "unit tests on three Python versions and adversarial ZIP fixtures. Every change went through independent blind",
    "review rounds before being frozen.",
    "",
    "**What we have not measured (and will not guess).**",
    "",
    "- `NOT_YET_RUN`: opening the extracted folder on a real 360 px Android phone, the real-phone scroll check, and",
    "  poster render time on a phone. Some Android file managers do not open local HTML; whether every browser",
    "  runs the lazy scripts from a local folder under this CSP is also not yet run.",
    "- `UNMEASURED_PENDING_PILOT`: shelter outcomes such as minutes saved per poster and native-speaker copy",
    "  acceptance. We have a one-shelter, one-week pilot outline, but no shelter has used the kit yet.",
    "- `NEEDS_NATIVE_REVIEW`: Bahasa Malaysia and Chinese copy.",
    "- `[simulated]`: money figures, donor sensitivity, triage bands, listings and the showcase.",
    "",
    "We report no phone timings and no shelter trial numbers because none exist yet. When a pilot runs, every",
    "figure will be labeled measured or `UNMEASURED_PENDING_PILOT`, and simulated and measured numbers will never be",
    "mixed.",
    "",
    "**Try it.** Live page: `https://luohu-arch.github.io/petfinder-ai-fur-good/v56/`. Offline kit: the attached",
    "`petfinder-v56-offline.zip`; unzip, open `index.html`, tap \"Open triage\", then \"Make poster\".",
    ""))


class PackError(Exception):
    """A domain failure of the public API (bad argument type or value, malformed input)."""


class Refused(PackError):
    """Unsafe path, unreadable or oversized input; the CLI exits 2."""


# ------------------------------------------------------------------------------------------- frozen judge kit

_JK = []


def judge_kit():
    """The frozen v56_judge_kit module, loaded once from this directory after its size and SHA-256 are checked on an
    O_NOFOLLOW descriptor; the checked bytes are what runs (no second read, no bytecode written)."""
    if _JK:
        return _JK[0]
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), JUDGE_KIT_FILE)
    try:
        fd = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
    except OSError:
        raise Refused("frozen judge kit cannot be opened") from None
    with os.fdopen(fd, "rb") as f:
        if not stat.S_ISREG(os.fstat(f.fileno()).st_mode):
            raise Refused("frozen judge kit is not a regular file")
        data = f.read(JUDGE_KIT_BYTES + 1)
    if len(data) != JUDGE_KIT_BYTES or hashlib.sha256(data).hexdigest() != JUDGE_KIT_SHA256:
        raise Refused("frozen judge kit does not match its pin %s" % JUDGE_KIT_SHA256[:12])
    mod = types.ModuleType("v56_judge_kit")
    mod.__file__ = path
    sys.modules.setdefault("v56_judge_kit", mod)
    exec(compile(data, path, "exec", dont_inherit=True), mod.__dict__)
    _JK.append(mod)
    return mod


def _need(x, t, what):
    if type(x) is not t:
        raise PackError("%s must be a %s" % (what, t.__name__))
    return x


# ------------------------------------------------------------------------------------------- canonical pack

def writeup_text():
    return BEGIN + WRITEUP_BODY + END + "\n"


def item701_tokens_sha256(body):
    """SHA-256 of the whitespace-collapsed body with the D-5 fix reverted (the Item 701 block it came from). The body
    is refused above FILE_CAP characters before any work."""
    if len(_need(body, str, "body")) > FILE_CAP:
        raise PackError("body exceeds %d characters" % FILE_CAP)
    return hashlib.sha256(" ".join(body.split()).replace(D5_NEW, D5_OLD).encode("utf-8")).hexdigest()


def _label_counts(body):
    k = judge_kit()
    out = {}
    for lab in LABELS:
        n, i = 0, body.find(lab)
        while i >= 0:
            n += 1
            i = body.find(lab, i + len(lab))
        out[lab] = n if k.has_token(body, lab) else 0
    return out


def build_manifest(writeup_bytes):
    """The judge-repro manifest for a writeup (bytes). Durations are integers (never prose), and no string holds a
    video link: the video stays MP4_HOLD_PENDING_KOKORO."""
    k = judge_kit()
    _need(writeup_bytes, bytes, "writeup_bytes")
    try:  # Delta-2 (D1-N-2): every frozen-kit call on the body is wrapped, so a KitError never leaks
        body = k.writeup_body(writeup_bytes.decode("utf-8"))
        words, labels = len(body.split()), _label_counts(body)
        tokens, bare = item701_tokens_sha256(body), _bare_count(body)
    except UnicodeDecodeError:
        raise PackError("writeup_bytes is not UTF-8") from None
    except k.KitError as e:
        raise PackError(str(e)) from None
    cmd = "python3 -I -B scripts/"
    return {
        "schema": SCHEMA, "item": ITEM, "kind": "judge-repro-manifest", "identity": "luohu-arch",
        "release_commit": RELEASE_COMMIT,
        "judge_kit": {"commit": JUDGE_KIT_COMMIT, "script": "scripts/" + JUDGE_KIT_FILE, "bytes": JUDGE_KIT_BYTES,
                      "sha12": JUDGE_KIT_SHA256[:12]},
        "live_page": {"url": LIVE_URL, "files_matching": 7, "files_total": 7, "pages_run": "52541267055",
                      "files": [{"name": n, "bytes": b, "sha12": h} for n, b, h in LIVE_FILES],
                      "first_load_bytes": 42704, "first_load_cap": 65536, "full_page_bytes": 302448,
                      "full_page_cap": 327680, "model_inner_sha12": MODEL_INNER_SHA12, "gate": "V56_GO",
                      "gate_green": 14, "gate_total": 14},
        "shelter_zip": {"name": ZIP_NAME, "bytes": ZIP_BYTES, "sha256": ZIP_SHA256, "sha12": ZIP_SHA256[:12],
                        "entries": 9, "unpacked_bytes": 306071, "in_git": False},
        "video": {"status": HOLD_STATUS, "video_link": None, "demo_pack_sums_sha12": "aa2e6424b81c",
                  "n3": {"cue": 33, "status": "N3_OPEN_DEFERRED", "codes": ["SRT_FLASH_CUE", "SRT_ORPHAN_WORD_SPLIT"],
                         "start_ms": 168687, "end_ms": 169000,
                         "fix": "rebalance the S12 caption wrap in the Kokoro re-render"}},
        "writeup": {"file": WRITEUP_FILE, "sha256": hashlib.sha256(writeup_bytes).hexdigest(),
                    "words": words, "word_limit": WORD_LIMIT, "labels": labels,
                    "item701_tokens_sha256": tokens,
                    "d5": {"source_item": 730, "status": "CLOSED", "replacement": D5_NEW,
                           "bare_phrase_count": bare},
                    "testimonials": 0, "timing_claims": 0, "shelter_counts": 0},
        "train_id_firewall": {"ids": 20588, "hits": 0, "views": ["cs", "ci", "nfkc"]},
        "repro": [
            {"step": "verify this pack", "expect": "WRITEUP_PACK_GO, rc 0",
             "command": cmd + "v56_writeup_submission_pack.py verify-writeup-pack --pack-dir <PACK_DIR> "
                              "--train-csv <TRAIN_CSV>"},
            {"step": "frozen judge kit writeup gate", "expect": "WRITEUP_GO, rc 0",
             "command": cmd + JUDGE_KIT_FILE + " check-writeup --writeup <PACK_DIR>/" + WRITEUP_FILE +
                        " --train-csv <TRAIN_CSV>"},
            {"step": "Kokoro preflight (video on hold)", "expect": "KOKORO_MISSING, rc 1, cue 33 deferred",
             "command": cmd + JUDGE_KIT_FILE + " verify-kokoro-plan --pack-dir <DEMO_PACK_DIR>"},
            {"step": "judge kit fixture matrix", "expect": "MATRIX_GO, rc 0",
             "command": cmd + JUDGE_KIT_FILE + " simulate-kit-matrix"},
            {"step": "pack fixture matrix", "expect": "PACK_MATRIX_GO, rc 0",
             "command": cmd + "v56_writeup_submission_pack.py simulate-pack-matrix"},
            {"step": "shelter ZIP hash", "expect": ZIP_SHA256, "command": "shasum -a 256 " + ZIP_NAME},
            {"step": "shelter ZIP integrity", "expect": "rc 0", "command": "unzip -tq " + ZIP_NAME},
            {"step": "unpacked file hashes", "expect": "8 of 8 OK",
             "command": "cd petfinder-v56-offline && shasum -a 256 -c SHA256SUMS"}],
        "owner_steps": ["attach the shelter ZIP to the Kaggle Writeup",
                        "paste the Writeup delta with the 4 honesty labels verbatim",
                        "add a video only after the Kokoro re-render passes blind review"],
    }


def _same_shape(x, tmpl):
    """True when x has exactly the builtin types and dict keys of tmpl at every level; list items follow the shape of
    tmpl's first item. Iterative and bounded by tmpl's depth (x may be any object). Delta-2 (D1-I-1): like the frozen
    kit's _check_pack_shape, PackError for more than JSON_MAX_NODES walked nodes, an int longer than MAX_INT_BITS
    bits (10**5000 can not be formatted on Python 3.11+), or more than FILE_CAP string characters in total."""
    k = judge_kit()
    stack, nodes, chars = [(x, tmpl)], 0, 0
    while stack:
        a, t = stack.pop()
        nodes += 1
        if nodes > k.JSON_MAX_NODES:
            raise PackError("m has more than %d nodes" % k.JSON_MAX_NODES)
        if type(a) is not type(t):
            return False
        if type(t) is dict:
            if a.keys() != t.keys():
                return False
            stack.extend((a[key], t[key]) for key in t)
        elif type(t) is list and t:
            if len(a) > k.JSON_MAX_NODES - nodes:
                raise PackError("m has more than %d nodes" % k.JSON_MAX_NODES)
            stack.extend((item, t[0]) for item in a)
        elif type(t) is int:
            if a.bit_length() > k.MAX_INT_BITS:
                raise PackError("m holds an integer longer than %d bits" % k.MAX_INT_BITS)
        elif type(t) is str:
            chars += len(a)
            if chars > FILE_CAP:
                raise PackError("m holds more than %d string characters" % FILE_CAP)
    return True


def manifest_md(m):
    """Markdown view of a manifest dict (ASCII). PackError unless m has exactly the build_manifest shape (same keys
    and builtin types at every level)."""
    if type(m) is not dict or not _same_shape(m, _canon()[1]):
        raise PackError("m must have the build_manifest shape")
    return _md(m)


def _md(m):
    lp, z, v, w = m["live_page"], m["shelter_zip"], m["video"], m["writeup"]
    rows = ["# v5.6 judge reproduction manifest (Item %d)" % m["item"], "",
            "- Identity: `%s` (academic). Release commit `%s`; judge kit `%s` at `%s` (`%s`)." % (
                m["identity"], m["release_commit"], m["judge_kit"]["script"], m["judge_kit"]["commit"],
                m["judge_kit"]["sha12"]),
            "- Live page: `%s` (%d of %d files match, Pages run `%s`, gate `%s` %d of %d)." % (
                lp["url"], lp["files_matching"], lp["files_total"], lp["pages_run"], lp["gate"], lp["gate_green"],
                lp["gate_total"]),
            "- First load `{:,} B` (cap `{:,} B`); full page `{:,} B` (cap `{:,} B`); model inner `{}`.".format(
                lp["first_load_bytes"], lp["first_load_cap"], lp["full_page_bytes"], lp["full_page_cap"],
                lp["model_inner_sha12"]),
            "- Shelter ZIP `{}`: `{:,} B`, SHA-256 `{}`, {} entries, `{:,} B` unpacked, kept outside git.".format(
                z["name"], z["bytes"], z["sha256"], z["entries"], z["unpacked_bytes"]),
            "- Video: `%s`; nothing is linked yet. Cue %d stays `%s` (`%s`); fix: %s." % (
                v["status"], v["n3"]["cue"], v["n3"]["status"], "`, `".join(v["n3"]["codes"]), v["n3"]["fix"]),
            "- Writeup `%s`: %d words (cap `{:,}`), D-5 `%s` from Item %d, labels %s.".format(w["word_limit"]) % (
                w["file"], w["words"], w["d5"]["status"], w["d5"]["source_item"],
                ", ".join("`%s` x%d" % (k, n) for k, n in sorted(w["labels"].items()))),
            "- Train-ID firewall: 0 of `20,588` IDs (cs, ci, NFKC).", "",
            "## Live files", "", "| File | Bytes | SHA-256 (12) |", "|---|---:|---|"]
    rows += ["| `{}` | {:,} | `{}` |".format(f["name"], f["bytes"], f["sha12"]) for f in lp["files"]]
    rows += ["", "## Reproduce (from `competitions/petfinder-ai-fur-good`)", ""]
    for i, r in enumerate(m["repro"], 1):
        rows += ["%d. %s: `%s` -> %s" % (i, r["step"], r["command"], r["expect"])]
    rows += ["", "## Owner steps", ""] + ["- [ ] %s" % s for s in m["owner_steps"]]
    return "\n".join(rows) + "\n"


_CANON = []


def _manifest_keys(m):
    """Every dict key of a manifest tree (iterative)."""
    out, stack = set(), [m]
    while stack:
        x = stack.pop()
        if type(x) is dict:
            out.update(x)
            stack.extend(x.values())
        elif type(x) is list:
            stack.extend(x)
    return frozenset(out)


def _canon():
    """(canonical blobs, canonical manifest, canonical manifest key names), built once (deterministic). Internal:
    callers never mutate them; pack_blobs() hands out a copy."""
    if not _CANON:
        wb = writeup_text().encode("ascii")
        m = build_manifest(wb)
        blobs = {WRITEUP_FILE: wb,
                 MANIFEST_JSON: (json.dumps(m, ensure_ascii=True, sort_keys=True, indent=1, allow_nan=False) +
                                 "\n").encode("ascii"),
                 MANIFEST_MD: _md(m).encode("ascii")}
        blobs[SUMS_FILE] = sums_bytes(blobs)
        _CANON.append((blobs, m, _manifest_keys(m)))
    return _CANON[0]


def pack_blobs():
    """{file name: bytes} of the canonical pack (deterministic)."""
    return dict(_canon()[0])


def sums_bytes(blobs):
    """SHA256SUMS bytes for the SEALED files of blobs (an exact dict holding exact bytes for each SEALED name; other
    keys are ignored). PackError otherwise."""
    if type(blobs) is not dict or not all(type(blobs.get(n)) is bytes for n in SEALED):
        raise PackError("blobs must be a dict holding bytes for %s" % ", ".join(SEALED))
    return "".join("%s  %s\n" % (hashlib.sha256(blobs[n]).hexdigest(), n) for n in SEALED).encode("ascii")


# ------------------------------------------------------------------------------------------- scanners

_ALNUM = frozenset("abcdefghijklmnopqrstuvwxyz0123456789")
# D-5 and MP4_READY scanner view: every ASCII character that is not a letter, digit or space reads as a space, so
# inline separators and Markdown ('no/timers', 'no_timers', '**no** timers', '`no` `timers`', 'no (timers)',
# "no'timers") collapse to the bare phrase. One str.translate pass (NFKC already folded fullwidth punctuation).
_PUNCT_TABLE = {c: " " for c in range(0x21, 0x7F) if not chr(c).isalnum()}
# Delta-2 (D1-N-1): typographic quotes, middle dot, bullet, fraction and division slashes, CJK comma and full stop,
# and guillemets survive NFKC unchanged, so they are read as a space too ('no\u2019timers', '\u201cMP4\u201d ready').
TYPO_PUNCT = (0x2018, 0x2019, 0x201C, 0x201D, 0x00B7, 0x2022, 0x2044, 0x2215, 0x3001, 0x3002, 0x00AB, 0x00BB,
              0x201A, 0x201E, 0x2039, 0x203A)
_PUNCT_TABLE.update((c, " ") for c in TYPO_PUNCT)
_PUNCT_CHARS = tuple(chr(c) for c in sorted(_PUNCT_TABLE))
MP4_READY_PHRASES = ("mp4 ready", "mp4ready")


_L1_CLAIM = []


def _latin1_claim_table():
    """(256-byte translate table, bytes to delete) equal to the frozen claim table on U+0000..U+00FF, or None when
    that table maps a Latin-1 character to anything other than None or one Latin-1 character. Built once."""
    if not _L1_CLAIM:
        table = judge_kit()._CLAIM_TABLE
        tbl, dele, ok = bytearray(range(256)), bytearray(), True
        for c in range(256):
            if c in table:
                v = table[c]
                if v is None:
                    dele.append(c)
                elif type(v) is str and len(v) == 1 and ord(v) < 256:
                    tbl[c] = ord(v)
                else:
                    ok = False
        _L1_CLAIM.append((bytes(tbl), bytes(dele)) if ok else None)
    return _L1_CLAIM[0]


def _claim_translate(s):
    """s.translate(the frozen claim table), exactly. Delta-2 (D1-I-2): a str whose characters are all <= U+00FF
    (Latin-1) goes through bytes.translate with the equal 256-byte table (one C pass, no per-character dict
    lookup)."""
    lt = _latin1_claim_table()
    if lt is not None:
        try:
            b = s.encode("latin-1")
        except UnicodeEncodeError:
            b = None
        if b is not None:
            return b.translate(lt[0], lt[1]).decode("latin-1")
    return s.translate(judge_kit()._CLAIM_TABLE)


def _claim_view(text):
    """Bit-identical to the frozen kit's claim_view(text) (same refusals), with less work: the claim table is applied
    once, and NFKC runs (chunked and capped by the frozen kit) only when unicodedata.is_normalized says the
    mark-free text is not already NFKC; the second table pass runs only when NFKC changed the text. When the
    mark-free text is NFKC, the frozen chunked NFKC returns it unchanged (no marks or other non-starters remain to
    reorder or compose across a chunk) and the table maps no character of its output ('-' and ':' are not keys)."""
    k = judge_kit()
    k._need_str(text, "text")
    if len(text) > k.MAX_TEXT_BYTES:
        raise k.KitError("text exceeds %d characters" % k.MAX_TEXT_BYTES)
    if text.isascii():
        return text
    pre = _claim_translate(text)
    if pre.isascii():
        return pre
    if unicodedata.is_normalized("NFKC", pre):
        if len(pre) > k.MAX_VIEW_CHARS:
            raise k.KitError("normalised text exceeds %d characters" % k.MAX_VIEW_CHARS)
        return pre
    nf = k._nfkc_capped(pre, k.MAX_VIEW_CHARS)
    return pre if nf == pre else _claim_translate(nf)


def norm_view(text):
    """Casefolded claim view of the frozen kit (NFKC, zero-width and marks removed, dashes to '-'; capped at 65,536
    characters with a refusal) with '-' read as a space and every whitespace run collapsed. Linear."""
    _need(text, str, "text")
    if len(text) > FILE_CAP:
        raise PackError("text exceeds %d characters" % FILE_CAP)
    return _norm_low(judge_kit()._low(_claim_view(text)))


def _norm_low(low):
    """norm view from the frozen kit's _low(view) (casefolded, whitespace-collapsed): '-' read as a space."""
    return " ".join(low.replace("-", " ").split())


_PV_LAST = [None, None]  # (norm, its punctuation view): the D-5 and MP4_READY scans of one norm share one pass


def _punct_view(norm):
    if _PV_LAST[0] is norm:  # the same immutable str object (held here, so its identity is not reused)
        return _PV_LAST[1]
    t = norm
    for c in _PUNCT_CHARS:  # == norm.translate(_PUNCT_TABLE): every key maps to ' ', which is not a key
        if c in t:
            t = t.replace(c, " ")
    pv = " ".join(t.split())
    _PV_LAST[:] = [norm, pv]
    return pv


def _bounded_count(view, phrase):
    n, i, size = 0, view.find(phrase), len(phrase)
    while i >= 0 and n < MAX_HITS:
        if (i == 0 or view[i - 1] not in _ALNUM) and (i + size == len(view) or view[i + size] not in _ALNUM):
            n += 1
        i = view.find(phrase, i + 1)
    return n


def _bare_norm(norm):
    # The punctuation view only turns characters into spaces, so its 'timers' (or 'mp4') letters are adjacent in
    # norm too: without them in norm there is no hit and the translate pass is skipped (Delta-2, D1-I-2).
    if "timers" not in norm:
        return 0
    return _bounded_count(_punct_view(norm), D5_OLD)


def _bare_count(text):
    return _bare_norm(norm_view(text))


def _d5_norm(norm):
    n = _bare_norm(norm)
    return ["BARE_NO_TIMERS: %d" % n] if n else []


def d5_findings(text):
    """BARE_NO_TIMERS when the bare phrase is present (any case, dash, NFKC, whitespace or inline punctuation and
    Markdown form)."""
    return _d5_norm(norm_view(text))


def _d5_fix_norm(norm):
    return " ".join(D5_NEW.casefold().replace("-", " ").split()) in norm


def d5_fix_present(text):
    return _d5_fix_norm(norm_view(text))


def _video_norm(norm):
    return [m for m in VIDEO_MARKERS if m in norm]


def video_link_hits(text):
    """Video-link markers (MP4/MOV/WebM file names, video hosts) in the normalised view; at most 64 distinct."""
    return _video_norm(norm_view(text))


def _mp4_ready_norm(norm):
    if "mp4" not in norm:
        return []
    pv = _punct_view(norm)
    return [p for p in MP4_READY_PHRASES if _bounded_count(pv, p)]


def mp4_ready_hits(text):
    """'MP4_READY' in any case, dash, NFKC, whitespace or punctuation form ('mp4 ready', 'MP4-Ready', 'MP4READY'):
    the video is MP4_HOLD_PENDING_KOKORO, so no file may call it ready."""
    return _mp4_ready_norm(norm_view(text))


def missing_pins(text):
    """Pins (whole tokens) absent from the whitespace-collapsed text; refused above FILE_CAP characters before any
    split."""
    if len(_need(text, str, "text")) > FILE_CAP:
        raise PackError("text exceeds %d characters" % FILE_CAP)
    k = judge_kit()
    flat = " ".join(text.split())
    return [p for p in PINS if not k.has_token(flat, p)]


def copy_findings(prefix, text):
    """Frozen-kit copy scans (timing, testimonial, shelter count, URL, PII) plus the D-5, video and MP4_READY checks.
    One claim view (one NFKC pass) feeds every scan: the frozen kit's single-view helpers run on it."""
    _need(prefix, str, "prefix")
    if len(_need(text, str, "text")) > FILE_CAP:
        raise PackError("text exceeds %d characters" % FILE_CAP)
    return _copy_view(prefix, text, _claim_view(text))


# Delta-2 (D1-I-2): the frozen kit's scan helpers behind exact literal pre-checks. Each frozen pattern needs the
# checked literal to match at all, so a text without it has no match and the regex pass is skipped: _TIMING_RE,
# _SCI_RE, _CLOCK_RE and _BYTE_FIG_RE need an ASCII digit, _COUNT_RE a character of its leading lookahead set,
# _URL_RE '://', _WWW_RE '.', _EMAIL_RE '@' and _PHONE_RE '0'. Results are identical to the frozen helpers.
_DIGITS = "0123456789"


def _has_any(s, chars):
    return any(c in s for c in chars)


def _timing(view, low):
    k = judge_kit()
    if _has_any(view, _DIGITS):
        return k._timing_view(view, low)
    return [m.group(0) for m in k._first(k._WORD_TIMING_RE, low)]


_COUNT_LEAD = []


def _count(low):
    k = judge_kit()
    if not _COUNT_LEAD:
        _COUNT_LEAD.append(_DIGITS + "".join(sorted({w[0] for w in k._NUMBER_WORDS})))
    return k._count_low(low) if _has_any(low, _COUNT_LEAD[0]) else []


def _urls(view):
    k = judge_kit()
    return k._url_view(view, (k.LIVE_URL,)) if "://" in view or "." in view else []


def _pii(raw, view):
    """The frozen kit's _pii_view(raw, view): a view equal to the raw text is scanned once (same counts)."""
    k = judge_kit()

    def n(rx, lit, s):
        return len(k._first(rx, s)) if lit in s else 0

    if view == raw:
        return {"emails": n(k._EMAIL_RE, "@", view), "phones": n(k._PHONE_RE, "0", view)}
    return {"emails": max(n(k._EMAIL_RE, "@", raw), n(k._EMAIL_RE, "@", view)),
            "phones": max(n(k._PHONE_RE, "0", raw), n(k._PHONE_RE, "0", view))}


def _byte_figs(view):
    return judge_kit()._byte_view(view) if _has_any(view, _DIGITS) else ([], [], [])


def _copy_view(prefix, text, view):
    """copy_findings on a claim view already computed for text (Delta-2: verify_blobs shares it with the ID scan)."""
    k = judge_kit()
    low = k._low(view)
    norm = _norm_low(low)
    out = ["%s_TIMING_CLAIM: %s" % (prefix, c) for c in _timing(view, low)]
    out += ["%s_TESTIMONIAL: %s" % (prefix, c) for c in k._testimonial_low(low)]
    out += ["%s_SHELTER_COUNT: %s" % (prefix, c) for c in _count(low)]
    out += ["%s_URL: %s" % (prefix, c) for c in _urls(view)]
    out += ["%s_PII: %s" % (prefix, c) for c, n in sorted(_pii(text, view).items()) if n]
    out += ["%s_%s" % (prefix, f) for f in _d5_norm(norm)]
    out += ["%s_MP4_LINK_WHILE_HOLD: %s" % (prefix, c) for c in _video_norm(norm)]
    out += ["%s_MP4_READY_CLAIM: %s" % (prefix, c) for c in _mp4_ready_norm(norm)]
    return out


def _strings(obj, skip_keys=frozenset()):
    """Every str in a strict-JSON tree, iteratively: values and dict keys (keys in skip_keys, the canonical manifest
    key names, are not scanned; any other key is, so text smuggled into a key is still caught)."""
    out, stack = [], [obj]
    while stack:
        x = stack.pop()
        if type(x) is dict:
            out.extend(key for key in x if type(key) is str and key not in skip_keys)
            stack.extend(x.values())
        elif type(x) is list:
            stack.extend(x)
        elif type(x) is str:
            out.append(x)
    return out


def parse_sums(data):
    """[(sha256 hex, name)] from SHA256SUMS bytes: ASCII, LF-terminated '<64 hex>  <name>' lines only."""
    _need(data, bytes, "data")
    if len(data) > SUMS_CAP:
        raise PackError("SHA256SUMS larger than %d B" % SUMS_CAP)
    try:
        text = data.decode("ascii")
    except UnicodeDecodeError:
        raise PackError("SHA256SUMS is not ASCII") from None
    if not text.endswith("\n"):
        raise PackError("SHA256SUMS must end with a newline")
    rows = []
    for line in text[:-1].split("\n"):
        h, sep, name = line[:64], line[64:66], line[66:]
        if len(line) < 67 or sep != "  " or h.strip("0123456789abcdef") or name not in PACK_FILES:
            raise PackError("SHA256SUMS line malformed")
        rows.append((h, name))
    return rows


# ------------------------------------------------------------------------------------------- verify

def verify_blobs(blobs, ids=None):
    """Findings for a pack given as {file name: bytes} (exact types). ids: None or a frozen-kit train-ID table."""
    k = judge_kit()
    if type(blobs) is not dict or not all(type(n) is str and type(b) is bytes for n, b in blobs.items()):
        raise PackError("blobs must be a dict of str to bytes")
    if ids is not None:
        _check_id_table(ids)
    names = sorted(blobs)
    if names != sorted(PACK_FILES):
        return ["PACK_FILE_SET: %s" % ",".join(n.encode("ascii", "backslashreplace").decode("ascii")[:64]
                                              for n in names)]
    f = []
    for n in PACK_FILES:
        if len(blobs[n]) > (SUMS_CAP if n == SUMS_FILE else FILE_CAP):
            return ["OVERSIZE: %s" % n]
    try:
        rows = parse_sums(blobs[SUMS_FILE])
    except PackError as e:
        rows = None
        f.append("SEAL_FORMAT: %s" % e)
    if rows is not None:
        if [r[1] for r in rows] != list(SEALED):
            f.append("SEAL_FORMAT: names or order")
        else:
            f += ["SEAL_MISMATCH: %s" % n for h, n in rows if hashlib.sha256(blobs[n]).hexdigest() != h]
    canon = pack_blobs()
    f += ["PACK_NOT_CANONICAL: %s" % n for n in PACK_FILES if blobs[n] != canon[n]]
    texts = {}
    for n in SEALED:
        try:
            texts[n] = blobs[n].decode("utf-8")
        except UnicodeDecodeError:
            f.append("NOT_UTF8: %s" % n)
    # Delta-2 (D1-I-2): one claim view per scanned text, shared by the copy scans and the train-ID scan. The
    # writeup's view is composed from its pieces around the ASCII delta markers (the body view is the one the
    # writeup checks use); the JSON manifest's copy scan reads its decoded strings, a different text from the file.
    views = {}
    if WRITEUP_FILE in texts:
        wf, views[WRITEUP_FILE] = _writeup_scan(texts[WRITEUP_FILE])
        f += wf
    if MANIFEST_JSON in texts:
        f += _manifest_findings(blobs[MANIFEST_JSON], blobs[WRITEUP_FILE])
    if MANIFEST_MD in texts:
        mf, views[MANIFEST_MD] = _scan_view("MANIFEST_MD", texts[MANIFEST_MD])
        f += mf
        if not k.has_token(texts[MANIFEST_MD], HOLD_STATUS):
            f.append("MANIFEST_MD_HOLD_MISSING: the Markdown manifest must state %s" % HOLD_STATUS)
    if ids is not None:
        pf = _prefix_filter(ids["ci"])
        for n in SEALED:
            if n not in texts:
                continue
            try:
                h = _id_scan(texts[n], ids, pf, views.get(n))
            except (PackError, k.KitError):
                f.append("TRAIN_ID_UNSCANNABLE: %s" % n)
                continue
            if h["cs"] or h["ci"] or h["nfkc"]:
                f.append("TRAIN_ID: %s %d/%d/%d" % (n, h["cs"], h["ci"], h["nfkc"]))
    return f


def file_id_hits(text, ids):
    """Frozen-kit id_hits (cs, casefolded, NFKC; prefix-filtered on ASCII) on a pack file view, refused above the
    65,536-character view cap before any scan."""
    if len(_need(text, str, "text")) > FILE_CAP:
        raise PackError("text exceeds %d characters" % FILE_CAP)
    return judge_kit().id_hits(text, ids)


def _check_id_table(ids):
    """The frozen kit's _check_id_table (same checks in the same order, same KitError messages) with the per-ID
    checks run as C-level map and set passes: exact str type and length for every ID of both tables, then every
    case-sensitive ID casefolds to a listed casefolded ID (Delta-2, D1-I-2: 20,588 IDs per verify_blobs call)."""
    k = judge_kit()
    bad = "train-ID table malformed"
    if type(ids) is not dict or type(ids.get("cs")) is not dict or type(ids.get("ci")) is not dict or \
            type(ids.get("n")) is not int or ids["n"] < 0:
        raise k.KitError(bad)
    for key in ("cs", "ci"):
        for ln, group in ids[key].items():
            if type(ln) is not int or ln < 1 or type(group) not in (set, frozenset):
                raise k.KitError(bad)
            if group and (set(map(type, group)) != {str} or set(map(len, group)) != {ln}):
                raise k.KitError(bad)
    ci = ids["ci"]
    for group in ids["cs"].values():
        folded = set(map(str.casefold, group))
        lens = set(map(len, folded))
        if len(lens) == 1:
            ok = folded.issubset(ci.get(lens.pop(), ()))
        else:
            ok = all(f in ci.get(len(f), ()) for f in folded)
        if not ok:
            raise k.KitError(bad + ": a case-sensitive ID has no casefolded entry")


def _prefix_filter(by_len):
    """(m, prefixes, firsts): the frozen kit's _prefix_filter(by_len) (m the shortest ID length, the set of the first m
    characters of every ID; (0, empty) for no IDs) built with C-level map passes, plus the set of their first
    characters (Delta-2, D1-I-2)."""
    if not by_len:
        return 0, frozenset(), frozenset()
    m = min(by_len)
    cut = operator.itemgetter(slice(0, m))
    prefixes = frozenset().union(*(map(cut, group) for group in by_len.values()))
    return m, prefixes, frozenset(map(operator.itemgetter(0), prefixes))


def _candidates(text, m, prefixes, firsts):
    """The frozen kit's _candidates(text, m, prefixes): the same positions in the same order. Delta-2 (D1-I-2): a
    window can only start where its first character starts some prefix (firsts); when such characters are sparse
    (at most 1 in 8 positions, counted with C str.count passes) only their positions are sliced, else the frozen
    helper scans every position."""
    size = len(text)
    if not prefixes or size < m:
        return []
    end = size - m + 1
    if sum(text.count(c, 0, end) for c in firsts) * 8 > end:
        return judge_kit()._candidates(text, m, prefixes)
    pos = []
    for c in firsts:
        i = text.find(c, 0, end)
        while i >= 0:
            pos.append(i)
            i = text.find(c, i + 1, end)
    pos.sort()
    return [i for i in pos if text[i:i + m] in prefixes]


def _id_scan(text, ids, pf, view=None):
    """file_id_hits for a table already validated by the frozen kit's _check_id_table, with its prefix filter pf
    (_prefix_filter(ids['ci'])) computed once per pack: the same steps as the frozen kit's id_hits (built from its
    helpers, unchanged), without re-validating the 20,588-ID table for every file. view: None or the claim view of
    text already computed by the caller (Delta-2: no second NFKC pass); its casefold is the NFKC ID view."""
    k = judge_kit()
    if len(_need(text, str, "text")) > FILE_CAP:
        raise PackError("text exceeds %d characters" % FILE_CAP)
    m, prefixes = pf[0], pf[1]
    firsts = pf[2] if len(pf) > 2 else frozenset(p[0] for p in prefixes)
    if text.isascii():
        low = text.casefold()
        pos = _candidates(low, m, prefixes, firsts)
        ci = k._count_at(low, ids["ci"], pos)
        return {"cs": k._count_at(text, ids["cs"], pos), "ci": ci, "nfkc": ci}
    if len(text) > k.MAX_VIEW_CHARS:
        raise PackError("non-ASCII text exceeds %d characters" % k.MAX_VIEW_CHARS)
    view = (_claim_view(text) if view is None else _need(view, str, "view")).casefold()
    low = text.casefold()
    if len(low) > k.MAX_VIEW_CHARS or len(view) > k.MAX_VIEW_CHARS:
        raise PackError("casefolded text exceeds %d characters" % k.MAX_VIEW_CHARS)
    ci = k._count_at(low, ids["ci"], _candidates(low, m, prefixes, firsts))
    # Delta-2 (D1-I-2): an NFKC view equal to the casefolded text has the casefolded count (no second scan).
    nfkc = ci if view == low else k._count_at(view, ids["ci"], _candidates(view, m, prefixes, firsts))
    return {"cs": k._windows(text, ids["cs"]) if ci else 0, "ci": ci, "nfkc": nfkc}


def _scan_or_flag(prefix, text):
    return _scan_view(prefix, text)[0]


def _scan_view(prefix, text):
    """(copy findings or one UNSCANNABLE finding, the claim view of text or None)."""
    k = judge_kit()
    try:
        if len(_need(text, str, "text")) > FILE_CAP:
            raise PackError("text exceeds %d characters" % FILE_CAP)
        view = _claim_view(text)
        return _copy_view(prefix, text, view), view
    except (PackError, k.KitError) as e:
        return ["%s_UNSCANNABLE: %s" % (prefix, e)], None


def _writeup_kit_findings(body, view, low):
    """The findings of the frozen kit's check_writeup_text for a writeup whose body is body, computed on one claim
    view (view = claim_view(body), low = _low(view)): the same steps, helpers and order (findings are identical)."""
    k = judge_kit()
    findings = []
    words = len(body.split())
    if words > k.WRITEUP_WORD_LIMIT:
        findings.append("WORD_LIMIT: %d > %d" % (words, k.WRITEUP_WORD_LIMIT))
    labels = {lab: k.has_token(body, lab) for lab in k.LABELS}
    findings += ["MISSING_LABEL: %s" % lab for lab, ok in labels.items() if not ok]
    facts = {f: k._has_fact(f, view) for f in k.REQUIRED_FACTS}
    findings += ["MISSING_FACT: %s" % f for f, ok in facts.items() if not ok]
    known, unknown, stale = _byte_figs(view)
    findings += ["STALE_FACT: %s" % s for s in stale] + ["UNKNOWN_BYTE_FIGURE: %s" % u for u in unknown]
    findings += ["TIMING_CLAIM: %s" % c for c in _timing(view, low)]
    findings += ["TESTIMONIAL: %s" % t for t in k._testimonial_low(low)]
    findings += ["SHELTER_COUNT: %s" % c for c in _count(low)]
    findings += ["URL: %s" % u for u in _urls(view)]
    pii = _pii(body, view)
    findings += ["PII: %s=%d" % (key, v) for key, v in sorted(pii.items()) if v]
    return findings


def _writeup_findings(text):
    return _writeup_scan(text)[0]


def _writeup_scan(text):
    """(writeup findings, the claim view of the whole text for the train-ID scan, or None). Delta-2 (D1-I-2): one
    claim view of the body feeds the frozen kit's writeup checks (check_writeup_text parity) and the D-5, video,
    MP4_READY scans; the whole-text view is that body view joined with the views of the (normally empty) text around
    the ASCII markers, so the file costs one pass."""
    k = judge_kit()
    f = []
    try:
        body = k.writeup_body(text)
        if len(body) > k.MAX_WRITEUP_CHARS:
            raise k.KitError("writeup body exceeds %d characters" % k.MAX_WRITEUP_CHARS)
        view = _claim_view(body)
        low = k._low(view)
        kit = _writeup_kit_findings(body, view, low)
    except k.KitError as e:
        return ["WRITEUP_UNSCANNABLE: %s" % e], None
    full = None
    if text.count(BEGIN) != 1:
        f.append("WRITEUP_MARKERS: the delta block markers are missing")
        full = view if body is text else None
    else:
        head, tail = text[:text.index(BEGIN)], text[text.index(END) + len(END):]
        if (head + tail).strip():
            f.append("WRITEUP_OUTSIDE_MARKERS: text outside the delta block markers")
        try:
            full = _claim_view(head) + BEGIN + view + END + _claim_view(tail)
        except k.KitError:
            full = None
    f += ["WRITEUP_" + x for x in kit]
    try:
        f += ["MISSING_PIN: %s" % p for p in missing_pins(body)]
        norm = _norm_low(low)
        f += _d5_norm(norm)
        if not _d5_fix_norm(norm):
            f.append("D5_FIX_MISSING")
        f += ["MP4_LINK_WHILE_HOLD: %s" % c for c in _video_norm(norm)]
        f += ["MP4_READY_CLAIM: %s" % c for c in _mp4_ready_norm(norm)]
        if item701_tokens_sha256(body) != ITEM701_TOKENS_SHA256:
            f.append("WRITEUP_ITEM701_TOKENS: the delta differs from the Item 701 block beyond the D-5 fix")
    except (PackError, k.KitError) as e:
        f.append("WRITEUP_UNSCANNABLE: %s" % e)
    return f, full


def _manifest_findings(data, writeup_bytes):
    k = judge_kit()
    try:
        m = k.strict_json_loads(data)
    except k.KitError as e:
        return ["MANIFEST_MALFORMED: %s" % e]
    if type(m) is not dict:
        return ["MANIFEST_MALFORMED: top level must be an object"]
    cm, ckeys = _canon()[1], _canon()[2]
    f = []
    if m.keys() != cm.keys():
        f.append("MANIFEST_KEYS: top-level keys differ")
    for key, want in (("schema", SCHEMA), ("item", ITEM), ("kind", "judge-repro-manifest"),
                      ("release_commit", RELEASE_COMMIT)):
        if not k._exact_eq(m.get(key), want):
            f.append("MANIFEST_FIELD: %s" % key)
    for key in ("identity", "judge_kit", "live_page", "shelter_zip", "video", "train_id_firewall", "repro",
                "owner_steps"):
        if not k._exact_eq(m.get(key), cm[key]):
            f.append("MANIFEST_FIELD: %s" % key)
    v = m.get("video")
    if type(v) is not dict or not k._exact_eq(v.get("status"), HOLD_STATUS):
        f.append("MANIFEST_MP4_STATUS: the video must stay %s" % HOLD_STATUS)
    if type(v) is not dict or "video_link" not in v or v.get("video_link") is not None:
        f.append("MANIFEST_MP4_LINK: no video link while %s" % HOLD_STATUS)
    if type(v) is not dict or not k._exact_eq(v.get("n3"), cm["video"]["n3"]):
        f.append("MANIFEST_N3: cue 33 must stay N3_OPEN_DEFERRED with its pinned bounds")
    z = m.get("shelter_zip")
    if type(z) is not dict or not k._exact_eq(z.get("bytes"), ZIP_BYTES) or \
            not k._exact_eq(z.get("sha256"), ZIP_SHA256):
        f.append("MANIFEST_ZIP: shelter ZIP facts differ")
    lp = m.get("live_page")
    if type(lp) is not dict or not k._exact_eq(lp.get("url"), LIVE_URL):
        f.append("MANIFEST_LIVE_URL")
    w = m.get("writeup")
    if type(w) is not dict or not k._exact_eq(w.get("sha256"), hashlib.sha256(writeup_bytes).hexdigest()):
        f.append("MANIFEST_WRITEUP_SHA")
    cw = cm["writeup"]
    if type(w) is not dict or w.keys() != cw.keys() or \
            not all(k._exact_eq(w[key], cw[key]) for key in cw if key != "sha256"):
        f.append("MANIFEST_FIELD: writeup")
    text = "\n".join(_strings(m, ckeys))
    if len(text) > FILE_CAP:
        return f + ["MANIFEST_UNSCANNABLE: strings exceed %d characters" % FILE_CAP]
    return f + _scan_or_flag("MANIFEST", text)


def _exact_path(k, p, flag):
    """Every component of p (absolute and normalised by the frozen kit's safe_dir/safe_file) must be listed in its
    parent with this exact spelling (APFS is case-insensitive, so lstat also finds 'SUB_DIR/PACK_A' for
    'sub_dir/pack_a'); Delta-2 (D1-N-3) checks every ancestor, not only the last component. An ancestor that cannot
    be listed is refused (fail closed); the root directory is refused."""
    if p == "/":
        raise Refused("%s must not be the root directory" % flag)
    parent = "/"
    for part in p.split("/")[1:]:
        k._exact_names(parent, (part,), flag)
        parent = os.path.join(parent, part)
    return p


def _exact_dir(k, d, flag):
    return _exact_path(k, d, flag)


def read_pack(pack_dir):
    """{file name: bytes} from a pack dir: absolute, normalised, symlink-free, listed in its parent with this exact
    spelling; the dir must list exactly the 4 pack file names (exact case); each file is a regular file opened with
    O_NOFOLLOW and size-capped. A file-set mismatch returns the names found (verify_blobs reports PACK_FILE_SET)."""
    k = judge_kit()
    try:
        d = _exact_dir(k, k.safe_dir(_need(pack_dir, str, "pack_dir"), "--pack-dir"), "--pack-dir")
        try:
            names = sorted(os.listdir(d))
        except OSError:
            raise Refused("--pack-dir cannot be listed") from None
        if names != sorted(PACK_FILES):
            return {n: b"" for n in names[:MAX_HITS]} or {"(empty)": b""}
        return {n: k.read_capped(k.safe_file(os.path.join(d, n), "--pack-dir/" + n),
                                 SUMS_CAP if n == SUMS_FILE else FILE_CAP, "--pack-dir/" + n) for n in PACK_FILES}
    except k.KitError as e:
        raise Refused(str(e)) from None


def verify_writeup_pack(pack_dir, ids):
    k = judge_kit()
    blobs = read_pack(pack_dir)
    findings = verify_blobs(blobs, ids)
    return {"schema": SCHEMA, "command": "verify-writeup-pack",
            "status": "WRITEUP_PACK_GO" if not findings else "WRITEUP_PACK_HOLD", "findings": findings,
            "train_ids_checked": ids["n"] if ids is not None else 0, "judge_kit_sha12": JUDGE_KIT_SHA256[:12],
            "files": [{"name": n, "bytes": len(blobs[n]), "sha12": hashlib.sha256(blobs[n]).hexdigest()[:12]}
                      for n in sorted(blobs)], "labels": list(LABELS), "video": HOLD_STATUS,
            "kit_schema": k.SCHEMA}


# ------------------------------------------------------------------------------------------- emit

def emit_writeup_pack(out_dir, ids=None):
    """Self-check the canonical pack in memory (with ids when given), then write it into a new or empty directory
    (frozen-kit prepare_out_dir rules: absolute, symlink-free, writable, outside every git checkout)."""
    k = judge_kit()
    _need(out_dir, str, "out_dir")
    blobs = pack_blobs()
    findings = verify_blobs(blobs, ids)
    if findings:
        return {"schema": SCHEMA, "command": "emit-writeup-pack", "status": "WRITEUP_PACK_HOLD",
                "findings": findings, "written": []}
    try:
        d = k.prepare_out_dir(out_dir)
        for n in PACK_FILES:
            k._write_new(os.path.join(d, n), blobs[n])
    except k.KitError as e:
        raise Refused(str(e)) from None
    return {"schema": SCHEMA, "command": "emit-writeup-pack", "status": "WRITEUP_PACK_GO", "findings": [],
            "train_ids_checked": ids["n"] if ids is not None else 0,
            "written": [{"name": n, "bytes": len(blobs[n]), "sha12": hashlib.sha256(blobs[n]).hexdigest()[:12]}
                        for n in PACK_FILES]}


# ------------------------------------------------------------------------------------------- matrix

def synthetic_ids():
    """A table with the train.csv shape (5,595 IDs of 32 characters, 14,993 of 9). Every ID starts with 'zq', which
    no hex train ID does, so none is a real train ID."""
    cs = {32: frozenset("zq%030d" % i for i in range(5595)), 9: frozenset("zq%07d" % i for i in range(14993))}
    return {"cs": cs, "ci": {n: frozenset(i.casefold() for i in g) for n, g in cs.items()}, "n": 5595 + 14993}


def _reseal(blobs):
    b = dict(blobs)
    b[SUMS_FILE] = sums_bytes(b)
    return b


def _with_writeup(blobs, fn):
    b = dict(blobs)
    b[WRITEUP_FILE] = fn(blobs[WRITEUP_FILE].decode("ascii")).encode("utf-8")
    return _reseal(b)


def _with_manifest(blobs, fn):
    m = json.loads(blobs[MANIFEST_JSON].decode("ascii"))
    fn(m)
    b = dict(blobs)
    b[MANIFEST_JSON] = (json.dumps(m, ensure_ascii=True, sort_keys=True, indent=1) + "\n").encode("ascii")
    return _reseal(b)


def _codes(findings):
    return sorted({x.split(":", 1)[0] for x in findings})


D2_D5_TYPO_FORMS = ("no\u2019timers", "\u201cno\u201d timers", "\u2018no\u2019 timers", "no\u00b7timers",
                    "no\u2022timers", "no\u2044timers", "no\u2215timers", "no\u3001timers", "no\u3002timers",
                    "no\u00abtimers\u00bb")
D2_MP4_TYPO_FORMS = ("MP4\u2019READY", "MP4\u00b7READY", "MP4\u2044READY", "\u201cMP4\u201d ready")


def _blob_cases(canon, ids):
    w = WRITEUP_BODY
    words = len(w.split())
    pad = lambda n: (lambda t: t.replace(END, " kit" * n + "\n" + END))  # noqa: E731
    cases = [
        ("valid", canon, [], ["PACK_NOT_CANONICAL"]),
        ("bare_phrase_regression",
         _with_writeup(canon, lambda t: t.replace(D5_NEW.replace(" shows", "\nshows"), D5_OLD)),
         ["BARE_NO_TIMERS", "D5_FIX_MISSING"], []),
        ("bare_phrase_caps_spaces",
         _with_writeup(canon, lambda t: t.replace("no storage,", "No   Timers, no storage,")),
         ["BARE_NO_TIMERS"], ["D5_FIX_MISSING"]),
        ("bare_phrase_dash_fullwidth", _with_writeup(
            canon, lambda t: t.replace("no storage,", "no\u2010\uff54imers, no storage,")), ["BARE_NO_TIMERS"], []),
        ("word_cap_1500_ok", _with_writeup(canon, pad(WORD_LIMIT - words)), ["PACK_NOT_CANONICAL"],
         ["WRITEUP_WORD_LIMIT"]),
        ("word_cap_1501", _with_writeup(canon, pad(WORD_LIMIT + 1 - words)), ["WRITEUP_WORD_LIMIT"], []),
        ("fake_testimonial", _with_writeup(canon, lambda t: t.replace(END, "A volunteer told us it helps.\n" + END)),
         ["WRITEUP_TESTIMONIAL"], []),
        ("fake_quote", _with_writeup(canon, lambda t: t.replace(END, "\"We love the poster tool.\"\n" + END)),
         ["WRITEUP_TESTIMONIAL"], []),
        ("fake_timing", _with_writeup(canon, lambda t: t.replace(END, "A poster takes 3 seconds.\n" + END)),
         ["WRITEUP_TIMING_CLAIM"], []),
        ("fake_timing_words", _with_writeup(canon, lambda t: t.replace(END, "Posters take two minutes.\n" + END)),
         ["WRITEUP_TIMING_CLAIM"], []),
        ("fake_shelter_count", _with_writeup(canon, lambda t: t.replace(END, "Used by 12 shelters.\n" + END)),
         ["WRITEUP_SHELTER_COUNT"], []),
        ("fake_mp4_url", _with_writeup(canon, lambda t: t.replace(END, "Video: https://youtu.be/abc\n" + END)),
         ["MP4_LINK_WHILE_HOLD", "WRITEUP_URL"], []),
        ("fake_mp4_file", _with_writeup(canon, lambda t: t.replace(END, "Watch `v56_demo.mp4`.\n" + END)),
         ["MP4_LINK_WHILE_HOLD"], []),
        ("missing_pin_14_of_14", _with_writeup(canon, lambda t: t.replace("14 of 14", "all")), ["MISSING_PIN"], []),
        ("stale_first_load", _with_writeup(canon, lambda t: t.replace("`42,704 B` in", "`42,658 B` in")),
         ["WRITEUP_STALE_FACT", "MISSING_PIN"], []),
        ("train_id_leak", _with_writeup(canon, lambda t: t.replace(END, "Ref zq0000042.\n" + END)), ["TRAIN_ID"], []),
        ("train_id_leak_nfkc", _with_writeup(canon, lambda t: t.replace(END, "Ref \uff5a\uff51\uff10000042.\n" + END)),
         ["TRAIN_ID"], []),
        ("train_id_leak_case", _with_writeup(canon, lambda t: t.replace(END, "Ref ZQ0000042.\n" + END)),
         ["TRAIN_ID"], []),
        ("manifest_video_link", _with_manifest(canon, lambda m: m["video"].update(video_link="https://youtu.be/x")),
         ["MANIFEST_MP4_LINK", "MANIFEST_MP4_LINK_WHILE_HOLD", "MANIFEST_URL"], []),
        ("manifest_status_ready", _with_manifest(canon, lambda m: m["video"].update(status="MP4_READY")),
         ["MANIFEST_MP4_STATUS"], []),
        ("manifest_testimonial", _with_manifest(canon, lambda m: m["owner_steps"].append("a shelter said it works")),
         ["MANIFEST_TESTIMONIAL"], []),
        ("manifest_timing", _with_manifest(canon, lambda m: m["owner_steps"].append("takes 90 sec")),
         ["MANIFEST_TIMING_CLAIM"], []),
        ("manifest_zip_bytes", _with_manifest(canon, lambda m: m["shelter_zip"].update(bytes=103184)),
         ["MANIFEST_ZIP"], []),
        ("manifest_dup_key", _reseal(dict(canon, **{MANIFEST_JSON: b'{"item": 734, "item": 734}\n'})),
         ["MANIFEST_MALFORMED"], []),
        ("manifest_md_bare_phrase", _reseal(dict(canon, **{MANIFEST_MD: canon[MANIFEST_MD] + b"No " + b"timers.\n"})),
         ["MANIFEST_MD_BARE_NO_TIMERS"], []),
        ("seal_mismatch", dict(canon, **{WRITEUP_FILE: canon[WRITEUP_FILE] + b"\n"}), ["SEAL_MISMATCH"], []),
        ("seal_format", dict(canon, **{SUMS_FILE: canon[SUMS_FILE].upper()}), ["SEAL_FORMAT"], []),
        ("file_set_extra", dict(canon, **{"notes.txt": b""}), ["PACK_FILE_SET"], []),
    ]
    for i, form in enumerate(("no/timers", "no_timers", "no, timers", "no: timers", "no; timers", "**no** timers",
                              "`no` `timers`", "no (timers)", "no \"timers\"", "no'timers")):
        cases.append(("d1_bare_phrase_punct_%02d" % i, _with_writeup(
            canon, lambda t, form=form: t.replace("no storage,", form + ", no storage,")), ["BARE_NO_TIMERS"], []))
    cases += [
        ("d1_writeup_mp4_ready", _with_writeup(canon, lambda t: t.replace(END, "Status: MP4_READY.\n" + END)),
         ["MP4_READY_CLAIM"], []),
        ("d1_writeup_outside_markers", _with_writeup(canon, lambda t: "Used by 99 shelters.\n" + t),
         ["WRITEUP_OUTSIDE_MARKERS"], []),
        ("d1_writeup_outside_url", _with_writeup(canon, lambda t: t + "https://youtu.be/evil\n"),
         ["WRITEUP_OUTSIDE_MARKERS"], []),
        ("d1_writeup_word_edit", _with_writeup(canon, lambda t: t.replace("three taps?", "four taps?")),
         ["WRITEUP_ITEM701_TOKENS"], []),
        ("d1_manifest_key_smuggle", _with_manifest(canon, lambda m: m["video"].update(
            {"https://youtu.be/evil_key": 1, D5_OLD: 1, "MP4_READY": 1})),
         ["MANIFEST_URL", "MANIFEST_BARE_NO_TIMERS", "MANIFEST_MP4_READY_CLAIM", "MANIFEST_FIELD"], []),
        ("d1_manifest_owner_ready", _with_manifest(canon, lambda m: m["owner_steps"].append("mark it mp4-ready")),
         ["MANIFEST_MP4_READY_CLAIM", "MANIFEST_FIELD"], []),
        ("d1_manifest_identity", _with_manifest(canon, lambda m: m.update(identity="someone-else")),
         ["MANIFEST_FIELD"], []),
        ("d1_manifest_words", _with_manifest(canon, lambda m: m["writeup"].update(words=701)), ["MANIFEST_FIELD"], []),
        ("d1_manifest_n3", _with_manifest(canon, lambda m: m["video"]["n3"].update(status="N3_CLOSED")),
         ["MANIFEST_N3"], []),
        ("d1_manifest_extra_key", _with_manifest(canon, lambda m: m.update(extra=1)), ["MANIFEST_KEYS"], []),
        ("d1_manifest_md_ready", _reseal(dict(canon, **{MANIFEST_MD: canon[MANIFEST_MD] + b"MP4 ready.\n"})),
         ["MANIFEST_MD_MP4_READY_CLAIM"], []),
        ("d1_manifest_md_no_hold", _reseal(dict(canon, **{MANIFEST_MD: canon[MANIFEST_MD].replace(
            HOLD_STATUS.encode("ascii"), b"ON_HOLD")})), ["MANIFEST_MD_HOLD_MISSING"], []),
    ]
    # Delta-2 (D1-N-1): typographic punctuation that NFKC keeps.
    for i, form in enumerate(D2_D5_TYPO_FORMS):
        cases.append(("d2_bare_phrase_typo_%02d" % i, _with_writeup(
            canon, lambda t, form=form: t.replace("no storage,", form + ", no storage,")), ["BARE_NO_TIMERS"], []))
    for i, form in enumerate(D2_MP4_TYPO_FORMS):
        cases.append(("d2_mp4_ready_typo_%02d" % i, _with_writeup(
            canon, lambda t, form=form: t.replace(END, "Status: " + form + ".\n" + END)), ["MP4_READY_CLAIM"], []))
    for lab in LABELS:
        cases.append(("missing_label_" + lab.strip("[]").lower(),
                      _with_writeup(canon, lambda t, lab=lab: t.replace(lab, "LABEL")), ["WRITEUP_MISSING_LABEL"], []))
    out = []
    for name, blobs, want, absent in cases:
        codes = _codes(verify_blobs(blobs, ids))
        ok = all(c in codes for c in want) and not any(c in codes for c in absent) and (want or not codes)
        out.append({"case": name, "codes": codes, "ok": bool(ok)})
    return out


def _outcome(fn):
    k = judge_kit()
    try:
        r = fn()
    except (Refused, k.Unsafe):
        return "REFUSED", []
    except (PackError, k.KitError):
        return "ERROR", []
    return r["status"], _codes(r["findings"])


def _fs_cases(root, ids):
    """Filesystem fixtures under root (a private temp dir); results never contain a path."""
    out = []

    def case(name, fn, want_status, want_codes=()):
        st, codes = _outcome(fn)
        out.append({"case": name, "status": st, "codes": codes,
                    "ok": st == want_status and all(c in codes for c in want_codes)})

    a, b = os.path.join(root, "pack_a"), os.path.join(root, "pack_b")
    case("emit_a", lambda: emit_writeup_pack(a, ids), "WRITEUP_PACK_GO")
    case("emit_b", lambda: emit_writeup_pack(b, ids), "WRITEUP_PACK_GO")
    same = all(_read(os.path.join(a, n)) == _read(os.path.join(b, n)) for n in PACK_FILES) and \
        sorted(os.listdir(a)) == sorted(PACK_FILES)
    out.append({"case": "emit_byte_identical_x2", "status": "SAME" if same else "DIFF", "codes": [], "ok": same})
    case("verify_a", lambda: verify_writeup_pack(a, ids), "WRITEUP_PACK_GO")
    case("emit_non_empty_dir", lambda: emit_writeup_pack(a, ids), "REFUSED")
    case("emit_relative", lambda: emit_writeup_pack("pack_c", ids), "REFUSED")
    case("emit_trailing_slash", lambda: emit_writeup_pack(os.path.join(root, "pack_d") + "/", ids), "REFUSED")
    case("emit_dotdot", lambda: emit_writeup_pack(os.path.join(root, "x", "..", "pack_e"), ids), "REFUSED")
    case("emit_control_char", lambda: emit_writeup_pack(os.path.join(root, "pack\x01"), ids), "REFUSED")
    g = os.path.join(root, "gitrepo")
    os.mkdir(g)
    os.mkdir(os.path.join(g, ".git"))
    case("emit_inside_git", lambda: emit_writeup_pack(os.path.join(g, "pack"), ids), "REFUSED")
    os.symlink(a, os.path.join(root, "link_pack"))
    case("emit_into_symlink", lambda: emit_writeup_pack(os.path.join(root, "link_pack"), ids), "REFUSED")
    case("verify_symlink_dir", lambda: verify_writeup_pack(os.path.join(root, "link_pack"), ids), "REFUSED")
    case("verify_missing_dir", lambda: verify_writeup_pack(os.path.join(root, "nope"), ids), "REFUSED")
    case("verify_relative", lambda: verify_writeup_pack("pack_a", ids), "REFUSED")
    sl = os.path.join(root, "pack_symfile")
    os.mkdir(sl)
    for n in PACK_FILES:
        if n == WRITEUP_FILE:
            os.symlink(os.path.join(a, n), os.path.join(sl, n))
        else:
            shutil.copyfile(os.path.join(a, n), os.path.join(sl, n))
    case("verify_symlinked_file", lambda: verify_writeup_pack(sl, ids), "REFUSED")
    up = os.path.join(root, "pack_upper")
    os.mkdir(up)
    for n in PACK_FILES:
        shutil.copyfile(os.path.join(a, n), os.path.join(up, n.upper() if n == WRITEUP_FILE else n))
    case("verify_upper_case_name", lambda: verify_writeup_pack(up, ids), "WRITEUP_PACK_HOLD", ["PACK_FILE_SET"])
    os.remove(os.path.join(b, MANIFEST_MD))
    case("verify_missing_file", lambda: verify_writeup_pack(b, ids), "WRITEUP_PACK_HOLD", ["PACK_FILE_SET"])
    with open(os.path.join(b, MANIFEST_MD), "wb") as f:
        f.write(_read(os.path.join(a, MANIFEST_MD)))
    with open(os.path.join(b, "extra.txt"), "wb") as f:
        f.write(b"x\n")
    case("verify_extra_file", lambda: verify_writeup_pack(b, ids), "WRITEUP_PACK_HOLD", ["PACK_FILE_SET"])
    os.remove(os.path.join(b, "extra.txt"))
    os.mkdir(os.path.join(b, "sub"))
    case("verify_extra_dir", lambda: verify_writeup_pack(b, ids), "WRITEUP_PACK_HOLD", ["PACK_FILE_SET"])
    # Delta-1: exact-case dirs (refused on a case-insensitive volume; missing, so refused, on a case-sensitive one),
    # the root directory, and a read-only --fs-dir.
    case("d1_verify_wrong_case_dir", lambda: verify_writeup_pack(os.path.join(root, "PACK_A"), ids), "REFUSED")
    case("d1_verify_root_dir", lambda: verify_writeup_pack("/", ids), "REFUSED")
    fe = os.path.join(root, "fs_empty")
    os.mkdir(fe)
    case("d1_fs_dir_wrong_case", lambda: simulate_pack_matrix(os.path.join(root, "FS_EMPTY")), "REFUSED")
    case("d1_fs_dir_root", lambda: simulate_pack_matrix("/"), "REFUSED")
    ro = os.path.join(root, "fs_ro")
    os.mkdir(ro, 0o555)
    try:
        case("d1_fs_dir_read_only", lambda: simulate_pack_matrix(ro), "REFUSED")
    finally:
        os.chmod(ro, 0o755)
    # Delta-2 (D1-N-3): a wrong-case ancestor (refused on a case-insensitive volume; missing, so refused, on a
    # case-sensitive one), while the exact spelling still passes.
    sd = os.path.join(root, "sub_dir")
    os.mkdir(sd)
    os.mkdir(os.path.join(sd, "fs_e"))
    with open(os.path.join(sd, "train.csv"), "w") as f:  # the synthetic table as a train.csv (no real ID)
        f.write("\n".join(["RescuerID,PetID"] + ["zq%030d,zq%07d" % (i % 5595, i) for i in range(14993)]) + "\n")
    wrong = os.path.join(root, "SUB_DIR")
    case("d2_emit_sub_dir", lambda: emit_writeup_pack(os.path.join(sd, "pack_a"), ids), "WRITEUP_PACK_GO")
    case("d2_verify_exact_ancestor", lambda: verify_writeup_pack(os.path.join(sd, "pack_a"), ids),
         "WRITEUP_PACK_GO")
    case("d2_verify_wrong_case_ancestor", lambda: verify_writeup_pack(os.path.join(wrong, "pack_a"), ids), "REFUSED")
    case("d2_fs_dir_wrong_case_ancestor", lambda: simulate_pack_matrix(os.path.join(wrong, "fs_e")), "REFUSED")
    case("d2_train_csv_wrong_case_ancestor",
         lambda: verify_writeup_pack(os.path.join(sd, "pack_a"), _ids(os.path.join(wrong, "train.csv"))), "REFUSED")
    case("d2_train_csv_exact_ancestor",
         lambda: verify_writeup_pack(os.path.join(sd, "pack_a"), _ids(os.path.join(sd, "train.csv"))),
         "WRITEUP_PACK_GO")
    return out


def _read(path):
    with open(path, "rb") as f:
        return f.read()


def _tmp_base():
    return "/private/tmp" if os.path.isdir("/private/tmp") else tempfile.gettempdir()


def simulate_pack_matrix(fs_dir=None):
    """Deterministic matrix (blob cases and filesystem cases); the digest covers every case result. fs_dir: None (a
    private dir under /private/tmp) or an absolute, existing, empty, symlink-free dir outside git, left empty."""
    k = judge_kit()
    base = _tmp_base()
    if fs_dir is not None:
        try:
            base = _exact_dir(k, k.safe_dir(_need(fs_dir, str, "fs_dir"), "--fs-dir"), "--fs-dir")
            if k._git_marker_above(base):
                raise Refused("--fs-dir must not lie inside a git checkout or worktree")
            if os.listdir(base):
                raise Refused("--fs-dir must be empty")
            if not os.access(base, os.W_OK | os.X_OK):
                raise Refused("--fs-dir is not writable")
        except k.KitError as e:
            raise Refused(str(e)) from None
        except OSError:
            raise Refused("--fs-dir cannot be listed") from None
    ids = synthetic_ids()
    rows = _blob_cases(pack_blobs(), ids)
    try:
        root = tempfile.mkdtemp(prefix=TMP_PREFIX, dir=base)
    except OSError:
        raise Refused("cannot create a private fixture dir") from None
    try:
        rows += _fs_cases(os.path.realpath(root) if fs_dir is None else root, ids)
    finally:
        shutil.rmtree(root, ignore_errors=True)
    left = os.listdir(base) if fs_dir is not None else []
    canon = {n: hashlib.sha256(b).hexdigest()[:12] for n, b in sorted(pack_blobs().items())}
    body = json.dumps({"rows": rows, "pack": canon}, sort_keys=True, ensure_ascii=True).encode("ascii")
    ok = all(r["ok"] for r in rows) and not left
    return {"schema": SCHEMA, "command": "simulate-pack-matrix", "cases": len(rows),
            "failed": [r["case"] for r in rows if not r["ok"]], "fs_dir_left": len(left), "pack": canon,
            "digest": hashlib.sha256(body).hexdigest(), "rows": rows,
            "status": "PACK_MATRIX_GO" if ok else "PACK_MATRIX_HOLD"}


# ------------------------------------------------------------------------------------------- ReDoS bench

def _bench_probes():
    k = judge_kit()
    ids = synthetic_ids()
    kb = 1024
    cap = FILE_CAP  # 65,536 characters: the view cap of the frozen kit

    def fill(unit, n=cap):
        return (unit * (n // len(unit) + 1))[:n]

    canon = pack_blobs()

    def copy(t):
        return copy_findings("P", t)

    def vb(b):
        return verify_blobs(b, ids)

    sums_flood = ("0" * 64 + "  " + WRITEUP_FILE + "\n") * 760
    deep = b"[" * 30000 + b"]" * 30000
    return (
        ("bare_phrase_flood", d5_findings, fill(D5_OLD + " ")),
        ("bare_phrase_glued", d5_findings, fill(D5_OLD + "x")),
        ("bare_phrase_near", d5_findings, fill("no timer ")),
        ("bare_phrase_dash", d5_findings, fill("no-timers-")),
        ("bare_phrase_spaces", d5_findings, fill("no" + " " * 30)),
        ("bare_phrase_zw", d5_findings, fill("no\u200b timers ", cap - 64)),
        ("bare_phrase_fullwidth", d5_findings, fill("\uff4e\uff4f timers ", cap - 64)),
        ("bare_phrase_marks", d5_findings, fill("n\u0301o\u0301 ", cap - 64)),
        ("bare_phrase_over_cap", d5_findings, fill(D5_OLD + " ", 256 * kb)),
        ("d5_fix_flood", d5_fix_present, fill("no background timers (an opt in ")),
        ("video_marker_flood", video_link_hits, fill(".mp ")),
        ("video_host_near", video_link_hits, fill("youtu youtub vime ")),
        ("pins_flood", missing_pins, fill("42,704 B 14 of 1 SIM-000 ")),
        ("pins_digits", missing_pins, fill("4")),
        ("pins_spaces", missing_pins, fill(" \n\t")),
        ("pins_url_near", missing_pins, fill("https://luohu-arch.github.io/petfinder-ai-fur-good/v5 ")),
        ("copy_scan_timing", lambda t: copy_findings("P", t), fill("1 2 3 ")),
        ("copy_scan_words", lambda t: copy_findings("P", t), fill("no no no ")),
        ("copy_scan_quotes", lambda t: copy_findings("P", t), fill("\"w ")),
        ("sums_flood", lambda t: _sums_probe(t), sums_flood),
        ("sums_garbage", lambda t: _sums_probe(t), fill("a", cap)),
        ("manifest_nesting", lambda t: _manifest_findings(deep, b""), "x" * len(deep)),
        ("manifest_strings", lambda t: _manifest_findings(t.encode("ascii"), b""),
         '{"a": [' + ",".join(['"no tim"'] * 7000) + "]}"),
        ("manifest_unclosed", lambda t: _manifest_findings(t.encode("ascii"), b""), '{"a": "' + "x" * (cap - 16)),
        ("id_hits_ascii_64k", lambda t: k.id_hits(t, ids), fill("zq", 64 * kb)),
        ("id_hits_pack_64k", lambda t: file_id_hits(t, ids), fill("zq00", 64 * kb)),
        ("id_hits_pack_64k_hex", lambda t: file_id_hits(t, ids), fill("0123456789abcdef", 64 * kb)),
        ("id_hits_pack_128k_capped", lambda t: file_id_hits(t, ids), fill("a", 128 * kb)),
        ("id_hits_pack_256k_capped", lambda t: file_id_hits(t, ids), fill("zq000", 256 * kb)),
        ("norm_view_ascii", norm_view, fill("ab- \n")),
        # Delta-1: 64 KiB non-ASCII copy scans (one claim view per call) and the 60,000 B non-ASCII Markdown manifest.
        ("d1_copy_fullwidth_a_64k", copy, fill("\uff41")),
        ("d1_copy_fullwidth_timing_64k", copy, fill("\uff15 \uff53\uff45\uff43\uff4f\uff4e\uff44\uff53 ")),
        ("d1_copy_fullwidth_d5_near_64k", copy, fill("\uff4e\uff4f \uff54\uff49\uff4d\uff45\uff52 ")),
        ("d1_copy_latin1_64k", copy, fill("\u00e9")),
        ("d1_copy_cjk_64k", copy, fill("\u4e00")),
        ("d1_copy_combining_64k", copy, fill("e\u0301")),
        ("d1_copy_punct_d5_64k", copy, fill("**no** `timer` (no) 'mp4' ")),
        ("d1_writeup_latin1_60k", _writeup_findings, BEGIN + "\u00e9" * 60000 + END),
        ("d1_manifest_latin1_60k", lambda t: _manifest_findings(t.encode("utf-8"), b""),
         '{"a": "' + "\u00e9" * 60000 + '"}'),
        ("d1_verify_blobs_md_latin1_60000b", lambda b: verify_blobs(_reseal(dict(canon, **{MANIFEST_MD: b})), ids),
         ("\u00e9" * 30000).encode("utf-8")),
        ("d1_verify_blobs_md_cjk_60000b", lambda b: verify_blobs(_reseal(dict(canon, **{MANIFEST_MD: b})), ids),
         ("\u4e00" * 20000).encode("utf-8")),
        # Delta-2 (D1-I-2): FILE_CAP writeups and multi-file non-ASCII packs (one claim view per scanned text).
        ("p01_writeup_cjk_65536c", _writeup_findings, BEGIN + "\u4e00" * cap + END),
        ("p03_writeup_emoji_65536c", _writeup_findings, BEGIN + "\U0001f436" * cap + END),
        ("p04_vb_writeup_latin1_65536b", vb, _d2_pack(canon, "\u00e9", 32730, None, 0, None, 0)),
        ("p10_vb_2files_latin1_120kb", vb, _d2_pack(canon, "\u00e9", 29900, None, 0, "\u00e9", 30000)),
        ("r07_vb_all3_latin1_180kb", vb, _d2_pack(canon, "\u00e9", 29900, "\u00e9", 29990, "\u00e9", 30000)),
        ("r08_vb_all3_cjk_195kb", vb, _d2_pack(canon, "\u4e00", 21824, "\u4e00", 21842, "\u4e00", 21845)),
        ("p09_vb_all3_latin1_65536bx3", vb, _d2_pack(canon, "\u00e9", 32737, "\u00e9", 32764, "\u00e9", 32768)),
    )


def _d2_pack(canon, wu, wn, ju, jn, mu, mn):
    """A resealed pack whose writeup body, JSON manifest string and Markdown manifest are runs of a non-ASCII unit
    (None keeps the canonical file); every file stays <= FILE_CAP bytes."""
    b = dict(canon)
    b[WRITEUP_FILE] = (BEGIN + wu * wn + END).encode("utf-8")
    if ju is not None:
        b[MANIFEST_JSON] = ('{"a":"' + ju * jn + '"}').encode("utf-8")
    if mu is not None:
        b[MANIFEST_MD] = (mu * mn).encode("utf-8")
    if any(len(b[n]) > FILE_CAP for n in SEALED):
        raise PackError("bench pack file over FILE_CAP")
    return _reseal(b)


def _arg_size(arg):
    """Characters of a probe argument; a pack dict counts the bytes of its files."""
    return sum(len(v) for v in arg.values()) if type(arg) is dict else len(arg)


def _sums_probe(t):
    try:
        return parse_sums(t.encode("ascii"))
    except PackError:
        return None


def _time_once(fn, arg, gc_on):
    k = judge_kit()
    was = gc.isenabled()
    if gc_on:
        gc.enable()
    else:
        gc.disable()
    t0 = time.perf_counter()
    try:
        fn(arg)
        outcome = "ok"
    except (PackError, k.KitError):
        outcome = "rejected"
    finally:
        if was:
            gc.enable()
        else:
            gc.disable()
    return (time.perf_counter() - t0) * 1000.0, outcome


def redos_bench():
    rows = []
    for name, fn, arg in _bench_probes():
        on = [_time_once(fn, arg, True) for _ in range(3)]
        off = [_time_once(fn, arg, False) for _ in range(3)]
        m_on, m_off = sorted(r[0] for r in on), sorted(r[0] for r in off)
        med = max(m_on[1], m_off[1])
        rows.append({"probe": name, "chars": _arg_size(arg), "median_ms": round(med, 3), "outcome": on[0][1],
                     "ok": med <= REDOS_MAX_MS})
    return {"schema": SCHEMA, "command": "redos-bench", "probes": len(rows), "limit_ms": REDOS_MAX_MS,
            "worst_median_ms": max(r["median_ms"] for r in rows), "over_limit": [r["probe"] for r in rows if not
                                                                                 r["ok"]],
            "python": "%d.%d.%d" % sys.version_info[:3], "rows": rows,
            "status": "REDOS_OK" if all(r["ok"] for r in rows) else "REDOS_HOLD"}


# ------------------------------------------------------------------------------------------- CLI

class _Parser(argparse.ArgumentParser):
    def error(self, message):
        raise Refused("bad command line: %s" % message.split("\n")[0][:200])

    def exit(self, status=0, message=None):
        raise Refused("bad command line")


def build_parser():
    p = _Parser(prog="v56_writeup_submission_pack.py", add_help=False, allow_abbrev=False)
    sub = p.add_subparsers(dest="cmd")
    a = sub.add_parser("emit-writeup-pack", add_help=False, allow_abbrev=False)
    a.add_argument("--out-dir", required=True)
    a.add_argument("--train-csv")
    b = sub.add_parser("verify-writeup-pack", add_help=False, allow_abbrev=False)
    b.add_argument("--pack-dir", required=True)
    b.add_argument("--train-csv", required=True)
    c = sub.add_parser("simulate-pack-matrix", add_help=False, allow_abbrev=False)
    c.add_argument("--fs-dir")
    sub.add_parser("redos-bench", add_help=False, allow_abbrev=False)
    return p


def _ids(path):
    k = judge_kit()
    if path is None:
        return None
    try:
        p = _exact_path(k, k.safe_file(path, "--train-csv"), "--train-csv")
        return k.load_train_ids(p)
    except k.KitError as e:
        raise Refused(str(e)) from None


def _run(argv):
    if type(argv) is not list or not all(type(a) is str for a in argv):
        raise Refused("argv must be a list of str")
    if any(ord(c) < 0x20 or ord(c) == 0x7F for a in argv for c in a):
        raise Refused("argument contains a control character")
    ns = build_parser().parse_args(argv)
    if ns.cmd is None:
        raise Refused("bad command line: a subcommand is required")
    judge_kit()
    if ns.cmd == "emit-writeup-pack":
        r = emit_writeup_pack(ns.out_dir, _ids(ns.train_csv))
        return r, 0 if r["status"] == "WRITEUP_PACK_GO" else 1
    if ns.cmd == "verify-writeup-pack":
        r = verify_writeup_pack(ns.pack_dir, _ids(ns.train_csv))
        return r, 0 if r["status"] == "WRITEUP_PACK_GO" else 1
    if ns.cmd == "simulate-pack-matrix":
        r = simulate_pack_matrix(ns.fs_dir)
        return r, 0 if r["status"] == "PACK_MATRIX_GO" else 1
    r = redos_bench()
    return r, 0 if r["status"] == "REDOS_OK" else 1


def main(argv=None):
    """CLI entry; returns 0/1/2 and never raises (except SystemExit/KeyboardInterrupt from the caller's side)."""
    try:
        r, rc = _run(sys.argv[1:] if argv is None else argv)
    except Refused as e:
        sys.stderr.write("error: %s\n" % str(e)[:300])
        return 2
    except Exception:  # frozen-kit, OS and decoding errors: refuse with rc 2, never crash
        sys.stderr.write("error: unreadable or malformed input\n")
        return 2
    sys.stdout.write(json.dumps(r, ensure_ascii=True, sort_keys=True, indent=1, allow_nan=False) + "\n")
    return rc


if __name__ == "__main__":
    sys.exit(main())
