#!/usr/bin/env python3
"""v5.2.1 zero-retrain judge-leap verifier (pure stdlib, Python 3.9+, 0 network, 0 subprocess, academic entry).

It reads, and never writes, the v5.2.1 default-off candidate files and the frozen v5.2 launch surfaces, and checks:

  new_files        the six staged files exist (Writeup draft, walkthrough, poster_v521.js, this script, two tests).
  writeup          WRITEUP_V521_DRAFT.md has exactly WRITEUP_WORDS (1,490) and at most 1,500 words (\\S+ runs, as
                   check_writeup_v52.py counts); its header says the v5.2 Writeup in the repository (97dedcfb770a) is
                   unchanged (never "launched"), and carries the demo-video line and the code-commit placeholder
                   exactly once each (Item 536 I-2/I-3); it opens
                   with "flag the top 20%, catch 42.3% of 100+ day waits", keeps teacher/student AUC out of the
                   opening, has the 3-row "Tried and held back" table (Track A, HOLD_CV_GATE, HOLD_V531_GATE, 0 export
                   bytes), a 50-70 word pilot protocol (stepped, days to adoption, no personal data, shelter-reported),
                   the unchanged bundle bf84f90a4bc8 and the synthetic-examples disclaimer.
  walkthrough      docs/v521_before_after_walkthrough.md carries the composite disclaimer, 0 pixel-edit effect and a
                   parseable machine-checked JSON block (integer 0 pixel-edit effect, p30/p100 bounds, labels), and
                   its prose tables quote exactly those JSON values (tests/test_v521_poster.mjs re-scores the JSON on
                   the live bundle).
  leaks            0 of the 5,595 RescuerIDs and 0 of the 14,993 PetIDs as case-insensitive substrings of any new file
                   (with --train-csv, which must hold exactly 5,595 / 14,993 distinct ids or exit 2), and always 0 e-mail
                   addresses, home-directory paths and commercial-identity terms.
  i3_parity        the poster's EN / BM / ZH funding line is a care fund in all three languages, with no narrow
                   medical or treatment wording in any key of any language; every required key is present and
                   non-empty; the comment-stripped STRINGS table is parsed by a strict token grammar (exactly en/ms/zh,
                   unquoted unique keys, plain string values followed by , or }), so an escape, concatenation, call,
                   quoted or duplicate key or extra language fails closed; BM and ZH are marked needsNativeReview in
                   metadata only.
  i4_a11y          in the comment-stripped renderSvg body, the one <svg> (any case or quote style; one in the whole
                   file) is role="img" with a localised <title id> named by aria-labelledby and no duplicate lang/role/
                   aria-label, every <text> tag ends in lang and xml:lang, the mount container label is localised, and
                   neither the poster
                   nor the Writeup draft nor the walkthrough uses the staged-release word the v5.2 preflight forbids.
                   The STRINGS, COLORS and renderSvg headers are located on the masked code (string, template and
                   regex contents blanked) and must each occur exactly once; <title> is the exact untagged template
                   `<title id="${tid}" ${lng}>${title}</title>`, no <svg>/<title>/<text> template is tagged, `lng`
                   and `tid` are declared once at depth 1 of renderSvg, <text> attributes are unique, and the whole
                   module holds exactly 2 <text>, 1 <title> and 0 foreign/script/set/animate/use elements.
  n5_contrast      exact WCAG 2.1 relative-luminance ratios of the poster colours (COLORS parsed by a strict token
                   grammar: exactly bg/ink/accent/bar/fill/muted/photo, each a lowercase #rrggbb): track on page
                   >= 3.0:1 (1.4.11), fill on track and every text pair >= 4.5:1; every fill in the module is one of
                   the renderSvg sites fill="${color(e.fill | e.fillColor | COLORS.<one of the 7 keys>)}", with no
                   colour literal, style attribute, opacity/stroke/stop-color or CSS colour function anywhere.
  i5_layout        offline deterministic layout audit at 360x800, 390x844 and 1440x900 from the shipped /v52/
                   stylesheets (breakpoints, paddings, grid minimums, fixed widths, wrapped tables) and the poster's
                   PAGE_GEOMETRY; this is an offline check, not a measurement on a real phone.
  frozen           web/ (46 files), WRITEUP_V52.md 97dedcfb770a, the launch card, the preflight, the bundle
                   bf84f90a4bc8 (249,087 B) and nothing under web/ imports the v5.2.1 poster.
  preflight        with the three sealed kits, scripts/v52_launch_preflight.py (imported, run in-process) still
                   exits 5 HOLD_H0_AND_H1 with 65 pass / 2 warn / 0 fail.
  hygiene          the new Python files contain 0 assert statements and import no process, socket or HTTP module;
                   the poster module has no URL scheme (http, https, ws, wss or any ://, apart from one SVG namespace)
                   and its comment-stripped code names no network, storage or code-loading API (fetch, eval, Function,
                   static or dynamic import, global, process, ...); `constructor` appears only as a class method
                   header. The JS lexer runs once per check (strip_js_comments_pair) and is capped at JS_MAX_TOKENS
                   literals/comments/braces/opening parentheses.

  v521_judge_leap_verify.py verify --repo-root <competitions/petfinder-ai-fur-good> [--train-csv <train.csv>]
        [--item458-kit <dir> --item429-kit <dir> --item446-kit <dir>] [--out <new.json>]
  v521_judge_leap_verify.py redos [--kib 72]

Exit codes: 0 every check ran and passed; 1 a check failed; 2 bad command line or unreadable input; 3 no check
failed but some did not run (no --train-csv or no kits). `redos` exits 0 when every scanner stays under 40 ms CPU and wall (best of 3 per probe, worst probe).
"""

from __future__ import annotations

import argparse
import ast
import contextlib
import csv
import hashlib
import importlib.util
import io
import json
import os
import re
import sys
import time

sys.dont_write_bytecode = True

SCHEMA = "petfinder-v521-judge-leap-verify/1"
MAX_WORDS = 1500
WRITEUP_WORDS = 1490  # v5.2.2 P0 successor draft (Item 560 B-1/I-1/I-2); 1,489 before
MAX_FILE_BYTES = 4 * 1024 * 1024
REDOS_LIMIT_MS = 40.0

NEW_FILES = (
    "writeup/WRITEUP_V521_DRAFT.md",
    "docs/v521_before_after_walkthrough.md",
    "src/web_v521/poster_v521.js",
    "scripts/v521_judge_leap_verify.py",
    "tests/test_v521_judge_leap.py",
    "tests/test_v521_poster.mjs",
)

# Frozen at 83e04d538173 (full SHA-256).
FROZEN_FILES = {
    "writeup/WRITEUP_V52.md": "97dedcfb770a03d6becd702c066949cb5db5553c2488b069962c98e4259f3a19",
    "docs/v52_launch_card.md": "56448072e12e1e5928dcb6909db4791bfd4dbe0ba8fab2aeca13d833ce580f12",
    "scripts/v52_launch_preflight.py": "dee3abfa5cddbf7d986ae457c8e1b47edb6f201ee4b31bba9f72aa2dc1cc7306",
    "scripts/check_writeup_v52.py": "ecfe5151bedfdaa94a855bef6a3fa5a19f00d4451eff69117b04fa3d0376fcc7",
    "src/launch_guard_io.py": "0b92921ebc354e5a3455166bdd27d6f27a057489fa89a2e695eed7b730853345",
    "web/data/model_weights_v51.json": "bf84f90a4bc824d05e155852c7420daefa850ff3cb8451462ad149305fd6a06d",
}
BUNDLE_REL = "web/data/model_weights_v51.json"
BUNDLE_BYTES = 249087
WEB_TREE_FILES = 46
WEB_TREE_DIGEST = "8364287b61cf2ba574244e0da5cab5826acd63a79d358936155d06c8d3d9b0ef"
PREFLIGHT_EXPECT = {"exit": 5, "verdict": "HOLD_H0_AND_H1", "pass": 65, "warn": 2, "fail": 0}

VIEWPORTS = ((360, 800), (390, 844), (1440, 900))
POSTER_SIZES = {"square": (1080, 1080), "story": (1080, 1920)}
POSTER_MIN_FONT = 28

# Built from pieces so this file does not itself contain the terms it scans for.
_COMMERCIAL = tuple("".join(p) for p in (
    ("xuluo", "hu-alt"), ("fiv", "err"), ("up", "work"), ("free", "lancer.com"), ("contra", ".com"),
    ("xian", "yu"), ("\u95f2", "\u9c7c"), ("gum", "road"), ("pay", "pal"), ("stri", "pe.com"),
))
_STAGED_WORD = "pre" + "view"
_DRIFT_TERMS = ("medical", "treatment", "rawatan", "perubatan", "\u533b\u7597", "\u6cbb\u7597", "\u533b\u836f")
_HOME_MARKERS = ("/" + "Users/", "/" + "home/", "C:\\" + "Users\\", "~" + "/")


class Unsafe(Exception):
    """Bad input: exit 2."""


# ------------------------------------------------------------------------------------------- io

def _read_bytes(path, limit=MAX_FILE_BYTES):
    if os.path.islink(path):
        raise Unsafe("refusing symlink: %s" % os.path.basename(path))
    with open(path, "rb") as f:
        data = f.read(limit + 1)
    if len(data) > limit:
        raise Unsafe("file too large: %s" % os.path.basename(path))
    return data


def _read_text(path, limit=MAX_FILE_BYTES):
    return _read_bytes(path, limit).decode("utf-8")


def sha256_hex(data):
    return hashlib.sha256(data).hexdigest()


def _check(name, ok, detail, status=None):
    return {"check": name, "status": status or ("pass" if ok else "fail"), "detail": detail}


# ------------------------------------------------------------------------------------------- text helpers

def word_count(text):
    """Number of \\S+ runs (the same rule as check_writeup_v52.py), counted in one linear pass."""
    n = 0
    in_word = False
    for ch in text:
        if ch.isspace():
            in_word = False
        elif not in_word:
            in_word = True
            n += 1
    return n


def sections(md):
    """Split Markdown into [(heading, body)] on '## ' lines (the part before the first one has heading '')."""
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


def fold(s):
    return s.casefold()


# ------------------------------------------------------------------------------------------- writeup

OPENING = "flag the top 20%, catch 42.3% of 100+ day waits"
WALK_CLAIM = "illustrative composite, not a real pet or shelter outcome"
HEADER_REPO_LINE = "The v5.2 Writeup in the repository (`97dedcfb770a`) is unchanged."
HEADER_VIDEO_LINE = "> Demo video: [[PENDING_V521_VIDEO_URL]]"
HEADER_COMMIT = "commit `[[PENDING_V521_CODE_COMMIT]]`"


def check_writeup(text):
    res = []
    words = word_count(text)
    res.append(_check("writeup_words", words == WRITEUP_WORDS and words <= MAX_WORDS,
                      "%d words (pinned %d, max %d)" % (words, WRITEUP_WORDS, MAX_WORDS)))
    lines = text.split("\n")
    head = []
    for line in lines[1:]:
        if line.startswith("## "):
            break
        if line.startswith(">"):
            head.append(line)
    head_text = "\n".join(head)
    hdr = [head_text.count(HEADER_REPO_LINE) == 1, head.count(HEADER_VIDEO_LINE) == 1,
           head_text.count(HEADER_COMMIT) == 1, text.count("[[PENDING_V521_VIDEO_URL]]") == 1,
           text.count("[[PENDING_V521_CODE_COMMIT]]") == 1, "launched v5.2 writeup" not in fold(text)]
    res.append(_check("writeup_header", all(hdr), "repo-unchanged/video-line/commit/video-once/commit-once/"
                      "no-launched-claim = %s" % hdr))
    secs = sections(text)
    named = [s for s in secs if s[0]]
    first = named[0] if named else ("", "")
    opening_ok = OPENING in fold(first[0]) or OPENING in fold(first[1].strip().split("\n")[0] if first[1].strip() else "")
    res.append(_check("writeup_opening", opening_ok, "first section: %r" % first[0][:80]))
    # Teacher/student AUC belongs in section 3, not in the header, opening or walkthrough sections.
    early = "\n".join(s[0] + "\n" + s[1] for s in secs[:3])
    auc_sec = [i for i, s in enumerate(secs) if "0.7072" in s[1]]
    auc_ok = all(a not in early for a in ("0.7072", "0.7038", "0.6954")) and auc_sec[:1] == [3]
    res.append(_check("writeup_auc_in_section3", auc_ok, "teacher AUC 0.7072 in section index %s" % auc_sec))
    held = [s for s in secs if fold(s[0]).startswith("4. tried and held back")]
    if held:
        rows = [ln for ln in held[0][1].split("\n") if ln.startswith("|") and not ln.startswith("|---")]
        body_rows = rows[1:]
        need = ("Track A", "HOLD_CV_GATE", "HOLD_V531_GATE")
        hits = [sum(1 for r in body_rows if k in r) for k in need]
        zero_export = sum(1 for r in body_rows if "0 export bytes" in r)
        ok = len(body_rows) == 3 and hits == [1, 1, 1] and zero_export == 2
        detail = "%d rows, Track A/HOLD_CV_GATE/HOLD_V531_GATE hits %s, '0 export bytes' x%d" % (len(body_rows), hits, zero_export)
    else:
        ok, detail = False, "section '4. Tried and held back' missing"
    res.append(_check("writeup_held_back_table", ok, detail))
    pilot = ""
    for line in text.split("\n"):
        if line.startswith("**Pilot protocol"):
            pilot = line
            break
    pw = word_count(pilot)
    pf = fold(pilot)
    keys = ("stepped", "days to adoption", "no personal data", "shelter-reported", "pre-registered")
    missing = [k for k in keys if k not in pf]
    res.append(_check("writeup_pilot_protocol", bool(pilot) and 50 <= pw <= 70 and not missing,
                      "%d words, missing %s" % (pw, missing)))
    ft = fold(text)
    restate = ["bf84f90a4bc8" in text, "byte-identical" in ft or "unchanged" in ft, "synthetic" in ft,
               "we claim no partners" in ft, WALK_CLAIM in ft]
    res.append(_check("writeup_restatements", all(restate),
                      "bundle/unchanged/synthetic/no-partners/composite = %s" % restate))
    return res


# ------------------------------------------------------------------------------------------- walkthrough

_JSON_FENCE = "```json\n"


def walkthrough_json(text):
    start = text.find(_JSON_FENCE)
    if start < 0:
        raise ValueError("no ```json block")
    end = text.find("\n```", start + len(_JSON_FENCE))
    if end < 0:
        raise ValueError("unterminated ```json block")
    return json.loads(text[start + len(_JSON_FENCE):end])


def check_walkthrough(text):
    ft = fold(text)
    try:
        data = walkthrough_json(text)
    except ValueError as e:
        return [_check("walkthrough_json", False, str(e))]
    st = data.get("states") if isinstance(data, dict) else None
    if not isinstance(st, dict) or not all(isinstance(st.get(k), dict) for k in WALK_STATES):
        return [_check("walkthrough_json", False, "states %s missing or not objects" % (WALK_STATES,)),
                _check("walkthrough_prose_matches_json", False, "not checked: no states")]
    a, b = st["a"], st["b"]
    pixel = data.get("pixel_edit_effect_pp")
    probs_ok = all(_is_prob(st[k].get(f)) for k in WALK_STATES for f in ("p30", "p100"))
    bounds_ok = probs_ok and a["p100"] >= 0.60 and 0.45 <= b["p100"] < 0.60 and b["p100"] < a["p100"]
    labels_ok = probs_ok and all(st[k].get(lab) == _pct_label(st[k][p]) for k in ("a", "b")
                                 for lab, p in (("label30", "p30"), ("label100", "p100")))
    ok = (data.get("schema") == "furgood-v521-walkthrough/1"
          and data.get("bundle_sha256_12") == "bf84f90a4bc8" and type(pixel) is int and pixel == 0
          and data.get("claim") == WALK_CLAIM and a.get("band") == "R3"
          and b.get("band") == "R2" and isinstance(b.get("overrides"), dict)
          and b["overrides"].get("PhotoAmt") == "3" and a.get("overrides") == {}
          and bounds_ok and labels_ok)
    res = [_check("walkthrough_json", ok, "%d states, a=%s -> b=%s, pixel_edit_effect_pp %r, bounds %s, labels %s" % (
        len(st), a.get("band"), b.get("band"), pixel, bounds_ok, labels_ok))]
    res.append(_check_walk_prose(text, st, probs_ok))
    prose = [WALK_CLAIM in ft, "photo **count**" in text, "**0** adoption effect from pixel edits" in text,
             "bf84f90a4bc8" in text]
    res.append(_check("walkthrough_disclaimers", all(prose), "composite/count/0-pixel/bundle = %s" % prose))
    return res


WALK_STATES = ("a", "photos_only", "health_only", "health_described", "b")


def _is_prob(v):
    return type(v) is float and 0.0 < v < 1.0


def _pct_label(p):
    return "%d%%" % int(p * 100 + 0.5)


def _pp_close(cell, value, suffix):
    """`cell` is a signed one-decimal number (then `suffix`) within 0.06 of `value`, with the same sign."""
    m = re.fullmatch(r"([+-])(\d{1,2}\.\d)" + re.escape(suffix), cell or "")
    if not m:
        return False
    got = float(m.group(2)) * (1 if m.group(1) == "+" else -1)
    return abs(got - value) <= 0.06 and (got > 0) == (value > 0)


def _table_row(text, prefix):
    """The single Markdown table row that starts with `prefix`, split into stripped cells (None unless exactly one)."""
    rows = [ln for ln in text.split("\n") if ln.startswith(prefix)]
    if len(rows) != 1:
        return None
    return [c.strip() for c in rows[0].strip().strip("|").split("|")]


def _check_walk_prose(text, st, probs_ok):
    """The prose tables quote exactly the formatted JSON values (labels, p30/p100 to 4 places, goals, bands)."""
    if not probs_ok:
        return _check("walkthrough_prose_matches_json", False, "not checked: p30/p100 are not probabilities")
    a, b = st["a"], st["b"]
    bad = []
    for key, prefix in (("a", "| (a) "), ("b", "| (b) ")):
        s = st[key]
        cells = _table_row(text, prefix)
        want = ["%s (%.4f)" % (s.get("label30"), s["p30"]), "%s (%.4f)" % (s.get("label100"), s["p100"])]
        if cells is None or len(cells) != 5 or cells[2:4] != want or not cells[4].startswith(str(s.get("band"))):
            bad.append("row %s: want %s / %s" % (key, want, s.get("band")))
    c_row = _table_row(text, "| (c) ")
    if c_row is None or len(c_row) < 2 or "goal %s" % b.get("goal") not in c_row[1]:
        bad.append("row c: want goal %s" % b.get("goal"))
    captions = [ln for ln in text.split("\n") if ln.startswith('3. "(c) ')]
    if len(captions) != 1 or ", %s, illustrative)" % b.get("goal") not in captions[0]:
        bad.append("caption 3: want goal %s" % b.get("goal"))
    for key, prefix in (("photos_only", "| Photos 1 -> 3 only "), ("health_only", "| Vaccination and deworming recorded, "),
                        ("health_described", "| Vaccination and deworming recorded and described "),
                        ("b", "| All of state (b) ")):
        cells = _table_row(text, prefix)
        # The JSON keeps 4 decimals and the page rounds the exact live change to 0.1 pp, so the quoted change
        # must agree with the JSON values to within that rounding (0.06 pp), with the same sign.
        delta = (st[key]["p100"] - a["p100"]) * 100
        if (cells is None or len(cells) != 3 or cells[1] != "%.4f" % st[key]["p100"]
                or not _pp_close(cells[2], delta, " pp")):
            bad.append("edit %s: want %.4f / %+.1f pp" % (key, st[key]["p100"], delta))
    flat = " ".join(text.split())
    drop = (a["p100"] - b["p100"]) * 100
    m = re.search(r"falls by (\d{1,2}\.\d) percentage points " + re.escape("(%.4f -> %.4f)" % (a["p100"], b["p100"])), flat)
    if not m or not _pp_close("-" + m.group(1), -drop, ""):
        bad.append("drop: want %.1f percentage points (%.4f -> %.4f)" % (drop, a["p100"], b["p100"]))
    for phrase in ("(%.4f -> %.4f)" % (a["p30"], b["p30"]), "foster care: %s" % a.get("goal"),
                   "%s chance of a 100+ day wait" % a.get("label100"), "%s, band %s" % (b.get("label100"), b.get("band"))):
        if phrase not in flat:
            bad.append("phrase %r" % phrase)
    return _check("walkthrough_prose_matches_json", not bad, "mismatches %s" % bad)


# ------------------------------------------------------------------------------------------- leaks

TRAIN_ID_COUNTS = (5595, 14993)  # distinct RescuerID, distinct PetID in the competition train.csv


def load_ids(train_csv, expect_counts=TRAIN_ID_COUNTS):
    """Distinct RescuerIDs and PetIDs. With expect_counts (the default for `verify`), an empty, truncated or
    padded file is refused (Unsafe, exit 2) unless it holds exactly that many distinct ids of each kind; pass
    expect_counts=None only for small synthetic fixtures."""
    rescuers, pets = _read_ids(train_csv)
    if expect_counts is not None and (len(rescuers), len(pets)) != tuple(expect_counts):
        raise Unsafe("--train-csv: %d RescuerIDs / %d PetIDs, expected exactly %d / %d" % (
            len(rescuers), len(pets), expect_counts[0], expect_counts[1]))
    return rescuers, pets


def _read_ids(train_csv):
    data = _read_bytes(train_csv, 64 * 1024 * 1024).decode("utf-8-sig")
    reader = csv.reader(io.StringIO(data))
    header = next(reader, None)
    if header is None:
        raise Unsafe("--train-csv: empty file")
    try:
        ri, pi = header.index("RescuerID"), header.index("PetID")
    except ValueError:
        raise Unsafe("--train-csv: RescuerID/PetID columns missing") from None
    rescuers, pets = set(), set()
    for row in reader:
        if len(row) > max(ri, pi):
            if row[ri]:
                rescuers.add(row[ri])
            if row[pi]:
                pets.add(row[pi])
    return rescuers, pets


def id_hits(text, ids):
    """Case-insensitive substring hits of any id (text and ids are case-folded, so an upper-case hex id is
    found too): one sliding window per distinct id length, set lookups only."""
    if not ids:
        return 0
    ids = {fold(i) for i in ids}
    text = fold(text)
    lengths = sorted({len(i) for i in ids})
    found = set()
    n = len(text)
    for L in lengths:
        for k in range(0, n - L + 1):
            w = text[k:k + L]
            if w in ids:
                found.add(w)
    return len(found)


_EMAIL_LOCAL = frozenset("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789._%+-")
_EMAIL_DOMAIN = frozenset("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789.-")


def email_hits(text):
    """Count e-mail shapes (local part, at sign, dotted domain) by scanning around each '@' (bounded windows, linear in the text)."""
    hits = 0
    pos = text.find("@")
    while pos >= 0:
        a = pos
        while a > 0 and pos - a < 64 and text[a - 1] in _EMAIL_LOCAL:
            a -= 1
        b = pos + 1
        while b < len(text) and b - pos < 255 and text[b] in _EMAIL_DOMAIN:
            b += 1
        dom = text[pos + 1:b].strip(".-")
        if a < pos and "." in dom and dom.rsplit(".", 1)[1].isalpha() and len(dom.rsplit(".", 1)[1]) >= 2:
            hits += 1
        pos = text.find("@", pos + 1)
    return hits


def identity_hits(text):
    ft = fold(text)
    home = sum(ft.count(fold(m)) for m in _HOME_MARKERS)
    commercial = sum(ft.count(t) for t in _COMMERCIAL)
    return {"email": email_hits(text), "home_path": home, "commercial": commercial}


def check_leaks(texts, rescuers=None, pets=None):
    res = []
    if (rescuers is None) != (pets is None):
        # one id set without the other cannot prove anything: fail closed, never raise
        res.append(_check("leak_ids", False, "only one of RescuerID / PetID sets given"))
    elif rescuers is not None:
        rh = sum(id_hits(t, rescuers) for t in texts.values())
        ph = sum(id_hits(t, pets) for t in texts.values())
        # An empty id set proves nothing, so it fails rather than passing as "0/0".
        res.append(_check("leak_ids", rh == 0 and ph == 0 and bool(rescuers) and bool(pets), "RescuerID %d/%d, PetID %d/%d across %d files" % (
            rh, len(rescuers), ph, len(pets), len(texts))))
    else:
        res.append(_check("leak_ids", False, "not run: pass --train-csv", status="not_run"))
    tot = {"email": 0, "home_path": 0, "commercial": 0}
    for t in texts.values():
        for k, v in identity_hits(t).items():
            tot[k] += v
    res.append(_check("leak_identity", sum(tot.values()) == 0, json.dumps(tot, sort_keys=True)))
    return res


# ------------------------------------------------------------------------------------------- poster source

STRING_KEYS = ("headline", "goal", "raised", "cta", "watermark", "photo", "title", "region")
POSTER_LANGS = ("en", "ms", "zh")
_STRINGS_HEAD = "export const STRINGS = deepFreeze("
# The only keys a language block may hold: the eight rendered strings, the species table and the two age forms.
_STRINGS_LANG_KEYS = frozenset(STRING_KEYS) | {"species", "age", "ageYears"}

# Characters after which a '/' starts a regular-expression literal rather than a division.
_REGEX_PREV = frozenset("(,=:[!&|?{};+-*%<>~^")
_REGEX_KEYWORDS = frozenset(("return", "typeof", "case", "do", "else", "in", "of", "new", "delete", "void",
                             "throw", "instanceof", "yield", "await", "default", "debugger", "break", "continue"))


def strip_js_comments(src, mask=False):
    """The code (mask=False) or masked (mask=True) half of strip_js_comments_pair(src); see there."""
    code, masked = strip_js_comments_pair(src)
    return masked if mask else code


def strip_js_comments_pair(src):
    """(code, masked) for `src`, both built in the same single lexing pass.

    `code` is `src` with every `//...` and `/*...*/` comment removed, in one linear left-to-right pass that never
    backtracks: compiled searches jump from one special character to the next, and each string, template piece
    or regex literal is consumed by one anchored match whose alternatives start with distinct characters.

    Comment markers inside '...', "..." and `...` literals (including `${...}` code nested in templates, to any
    depth) and inside regular-expression literals are kept, so a URL in a string stays visible and a comment can
    never hide code. A line comment keeps its newline and a block comment keeps one space plus its newlines, so
    line structure is preserved. An unterminated comment, string, template or regex, or more than
    JS_MAX_TOKENS literals/comments/braces/opening parentheses (the shipped poster has about 2,100), raises
    ValueError, so a flood of balanced `()` pairs is cut off after JS_MAX_TOKENS of them.

    Any line terminator other than LF (CR, U+2028, U+2029) is refused outright: ECMAScript ends a `//` comment
    at each of them, so accepting them would let a comment here hide code that a browser runs. A `/` right after
    the `)` that closes an `if (...)`, `while (...)`, `for (...)`, `for await (...)` or `with (...)` header starts
    a regex literal, as after `;` or a keyword such as `return`, `export default`, `debugger`, `break` or
    `continue`; parentheses are tracked with one boolean per open `(` (depth at most JS_MAX_TOKENS).

    `masked` is `code` with every string, template text piece and regex literal keeping its delimiters (and the
    `${` / `}` of template code regions) but with its contents replaced by spaces (newlines kept). It has exactly
    the length of `code`, so offsets line up, and every character left outside spaces is code.
    """
    bad_eol = _JS_BAD_EOL.search(src)
    if bad_eol:
        raise ValueError("non-LF line terminator refused (U+%04X at %d)" % (ord(bad_eol.group()), bad_eol.start()))
    out = []
    mout = []
    n = len(src)
    i = 0
    steps = 0
    stack = []   # one entry per open `${`: the brace depth inside that code region
    parens = []  # one entry per open `(`: True when it opens an if/while/for/for await/with header
    prev = ""    # last significant code character (for regex-vs-division)
    word = ""    # the identifier that ends at `prev` (a keyword such as `return` may precede a regex)
    dotted = False  # that identifier is a property name (`x.if`), never a keyword
    ctrl = False    # `prev` is the `)` closing a control header: a following `/` starts a regex
    for_await = False  # `word` is the `await` of `for await`, so the next `(` opens a control header
    while i < n:
        m = (_JS_SPECIAL_IN_EXPR if stack else _JS_SPECIAL).search(src, i)
        j = m.start() if m else n
        if j > i:
            chunk = src[i:j]
            out.append(chunk)
            mout.append(chunk)
            sig = chunk.rstrip()
            if sig:
                old_prev, old_word = prev, word
                prev = sig[-1]
                tail = sig[-24:]
                wm = _JS_TAIL_WORD.search(tail)
                before = ""
                if wm:
                    pre = sig[:len(sig) - len(tail) + wm.start()].rstrip()
                    if pre:
                        dotted = pre.endswith(".")
                        pm = _JS_TAIL_WORD.search(pre[-24:])
                        # `for` must itself be a keyword, not a property name (`x.for await (...)`)
                        if pm and not pre[:len(pre) - len(pm.group())].rstrip().endswith("."):
                            before = pm.group()
                    else:  # the word opens this chunk: what precedes it ended the previous code (comments skipped)
                        dotted = old_prev == "."
                        before = old_word
                    word = wm.group()
                else:
                    word, dotted = "", False
                for_await = word == "await" and not dotted and before == "for"
                ctrl = False
            if not m:
                break
            i = j
        ch = src[i]
        if ch == "(":
            steps += 1
            if steps > JS_MAX_TOKENS:
                raise ValueError("more than %d literals, comments, braces or parentheses" % JS_MAX_TOKENS)
            parens.append((word in _JS_CTRL_WORDS and not dotted) or for_await)
            out.append(ch)
            mout.append(ch)
            i += 1
            prev, word, dotted, ctrl, for_await = ch, "", False, False, False
            continue
        if ch == ")":
            if not parens:
                raise ValueError("unbalanced ')'")
            is_ctrl = parens.pop()
            out.append(ch)
            mout.append(ch)
            i += 1
            prev, word, dotted, ctrl, for_await = ch, "", False, is_ctrl, False
            continue
        steps += 1
        if steps > JS_MAX_TOKENS:
            raise ValueError("more than %d literals, comments, braces or parentheses" % JS_MAX_TOKENS)
        nx = src[i + 1] if i + 1 < n else ""
        if ch == "/" and nx == "/":
            j = src.find("\n", i)
            i = n if j < 0 else j
            continue
        if ch == "/" and nx == "*":
            j = src.find("*/", i + 2)
            if j < 0:
                raise ValueError("unterminated block comment")
            blank = " " + "\n" * src.count("\n", i, j)
            out.append(blank)
            mout.append(blank)
            i = j + 2
            continue
        if ch in "'\"":
            m = (_JS_SQ if ch == "'" else _JS_DQ).match(src, i)
            if not m:
                raise ValueError("unterminated string literal or newline in it")
            g = m.group()
            out.append(g)
            mout.append(g[0] + _mask(g[1:-1]) + g[-1])
            i = m.end()
        elif ch == "`":
            i = _template_tail(src, i, out, mout, stack)
        elif ch == "/" and (prev == "" or prev in _REGEX_PREV or ctrl or (word in _REGEX_KEYWORDS and not dotted)):
            m = _JS_RX.match(src, i)
            if not m:
                raise ValueError("unterminated regex literal")
            g = m.group()
            out.append(g)
            mout.append("/" + _mask(g[1:-1]) + "/")
            i = m.end()
        elif ch == "{":
            stack[-1] += 1
            out.append(ch)
            mout.append(ch)
            i += 1
        elif ch == "}":
            if stack[-1] == 0:
                stack.pop()
                i = _template_tail(src, i, out, mout, stack)
                ch = "`"  # the template continues; whatever follows it is an operand position
            else:
                stack[-1] -= 1
                out.append(ch)
                mout.append(ch)
                i += 1
        else:  # "/" as division
            out.append(ch)
            mout.append(ch)
            i += 1
        prev, word, dotted, ctrl, for_await = ch, "", False, False, False
    if stack:
        raise ValueError("unterminated template expression")
    if parens:
        raise ValueError("unbalanced '('")
    return "".join(out), "".join(mout)


JS_MAX_TOKENS = 4096
_JS_BAD_EOL = re.compile("[\r\u2028\u2029]")
_JS_CTRL_WORDS = frozenset(("if", "while", "for", "with"))
_JS_SPECIAL = re.compile(r"[/'\"`()]")
_JS_SPECIAL_IN_EXPR = re.compile(r"[/'\"`{}()]")
_JS_TAIL_WORD = re.compile(r"[A-Za-z_$][\w$]*\Z")
_JS_MASK_RE = re.compile(r"[^\n]")


def _mask(text):
    """`text` with every character except newlines replaced by a space (same length)."""
    return _JS_MASK_RE.sub(" ", text)
_JS_SQ = re.compile(r"'(?:[^'\\\n]|\\[^\n])*'")
_JS_DQ = re.compile(r'"(?:[^"\\\n]|\\[^\n])*"')
_JS_RX = re.compile(r"/(?:[^/\\\n\[]|\\[^\n]|\[(?:[^\]\\\n]|\\[^\n])*\])+/")
# A template piece: from '`' (start) or '}' (end of a ${...} region) up to the closing '`' or the next '${'.
_JS_TPL = re.compile(r"[`}](?:[^`\\$]|\\[\s\S]|\$(?!\{))*(?:`|\$\{)")


def _template_tail(src, i, out, mout, stack):
    """Copy one template piece starting at src[i] ('`' or the '}' closing a ${...} region) through its closing
    backtick, or through the next `${` (pushing a new code region onto `stack`), to `out` as is and to `mout`
    with its text masked; returns the index after it."""
    m = _JS_TPL.match(src, i)
    if not m:
        raise ValueError("unterminated template literal")
    g = m.group()
    opens = g.endswith("${")
    tail = "${" if opens else "`"
    out.append(g)
    mout.append(g[0] + _mask(g[1:len(g) - len(tail)]) + tail)
    if opens:
        stack.append(0)
    return m.end()


def _lex(src, pair=None):
    """(code, masked) of `src` (raises ValueError when it does not tokenise); `pair` reuses an earlier lex."""
    return pair if pair is not None else strip_js_comments_pair(src)


def _unique_header(masked, head, what):
    """Offset of `head` in the masked code, which must hold it exactly once (a header spelled inside a string,
    template or regex literal is masked out and never counts); otherwise ValueError."""
    k = masked.count(head)
    if k != 1:
        raise ValueError("%s header found %d times in code (want exactly 1)" % (what, k))
    return masked.find(head)


def _strings_span(code, masked):
    """(start, end) of the STRINGS table in `code`: from its unique header to the `\\n});` that closes it, both
    located on the masked code."""
    start = _unique_header(masked, _STRINGS_HEAD + "{", "STRINGS")
    end = masked.find("\n});", start)
    if end < 0:
        raise ValueError("STRINGS table not found")
    return start, end


def strings_block(src, pair=None):
    """Comment-stripped text of the STRINGS table (raw or stripped input: stripping is idempotent)."""
    code, masked = _lex(src, pair)
    start, end = _strings_span(code, masked)
    return code[start:end]


STRINGS_MAX_TOKENS = 1024  # the shipped table has about 120 tokens
_STRINGS_TOKEN_RE = re.compile(r'\s+|([{}(),:.;])|"([^"\\\n]*)"|([A-Za-z_$][A-Za-z0-9_$]*)|([\s\S])')


def _strings_tokens(text):
    """Tokens of the STRINGS literal: ('id', name), ('str', value) or ('p', char). One compiled scan whose
    alternatives start with distinct characters; anything else (an operator, a number, a quote other than '"', an
    escape, a newline inside a string), or more than STRINGS_MAX_TOKENS tokens, raises ValueError."""
    toks = []
    for m in _STRINGS_TOKEN_RE.finditer(text):
        p, st, ident, other = m.groups()
        if other is not None:
            raise ValueError("unexpected %r in STRINGS table (escape, operator, number or unterminated string)" % other)
        if p is not None:
            toks.append(("p", p))
        elif st is not None:
            toks.append(("str", st))
        elif ident is not None:
            toks.append(("id", ident))
        else:
            continue
        if len(toks) > STRINGS_MAX_TOKENS:
            raise ValueError("STRINGS table has more than %d tokens" % STRINGS_MAX_TOKENS)
    return toks


class _Toks:
    def __init__(self, toks):
        self.t = toks
        self.i = 0

    def peek(self):
        return self.t[self.i] if self.i < len(self.t) else ("eof", "")

    def take(self, kind, value=None):
        tok = self.peek()
        if tok[0] != kind or (value is not None and tok[1] != value):
            raise ValueError("STRINGS table: expected %s %r, got %s %r" % (kind, value, tok[0], tok[1]))
        self.i += 1
        return tok[1]


def _strings_object(tk, keys_allowed=None, nested_ok=True, what="STRINGS"):
    """Parse `{ key: "value", ... }` (unquoted identifier keys, no duplicates, every value a plain string
    immediately followed by ',' or '}'; only `species` may hold a nested `{ dog, cat }` object, bare or wrapped
    in Object.freeze(...))."""
    tk.take("p", "{")
    out = {}
    while tk.peek() != ("p", "}"):
        key = tk.take("id")
        if key in out:
            raise ValueError("duplicate %s key %s" % (what, key))
        if keys_allowed is not None and key not in keys_allowed:
            raise ValueError("unexpected %s key %s" % (what, key))
        tk.take("p", ":")
        kind = tk.peek()
        if kind[0] == "str":
            out[key] = tk.take("str")
        elif nested_ok and key == "species":
            out[key] = _strings_wrapped(tk, ("dog", "cat"), False)
            if sorted(out[key]) != ["cat", "dog"]:
                raise ValueError("STRINGS species must hold exactly dog and cat")
        else:
            raise ValueError("unparsed %s value for key %s" % (what, key))
        if tk.peek() == ("p", ","):
            tk.take("p", ",")
        elif tk.peek() != ("p", "}"):
            raise ValueError("%s value for key %s is not followed by ',' or '}'" % (what, key))
    tk.take("p", "}")
    return out


def _strings_wrapped(tk, keys_allowed, nested_ok):
    """`Object.freeze({ ... })` or a bare `{ ... }`."""
    if tk.peek() == ("id", "Object"):
        tk.take("id", "Object")
        tk.take("p", ".")
        tk.take("id", "freeze")
        tk.take("p", "(")
        obj = _strings_object(tk, keys_allowed, nested_ok)
        tk.take("p", ")")
        return obj
    return _strings_object(tk, keys_allowed, nested_ok)


def poster_strings(src, pair=None):
    """{lang: {key: value}} for the STRINGS table of poster_v521.js (source parse, no JS execution).

    A strict linear token grammar over the comment-stripped table: exactly the three `en` / `ms` / `zh`
    `Object.freeze({ ... })` blocks, unquoted identifier keys, no duplicate key anywhere, every value a plain
    double-quoted string immediately followed by ',' or '}' (so no '+', call or other expression), and no nested
    object except `species: { dog, cat }`. Anything else (an escape, a single-quoted or template value, a quoted
    key, an extra language, a stray token) fails closed with ValueError. The header is located on the masked code
    and must occur there exactly once, so a decoy header inside a string or template cannot shadow the table.
    """
    code, masked = _lex(src, pair)
    start, end = _strings_span(code, masked)
    tk = _Toks(_strings_tokens(code[start + len(_STRINGS_HEAD):end + 4]))
    tk.take("p", "{")
    out = {}
    while tk.peek() != ("p", "}"):
        lang = tk.take("id")
        if lang not in POSTER_LANGS:
            raise ValueError("unexpected STRINGS language %s" % lang)
        if lang in out:
            raise ValueError("duplicate STRINGS block %s" % lang)
        tk.take("p", ":")
        tk.take("id", "Object")
        tk.take("p", ".")
        tk.take("id", "freeze")
        tk.take("p", "(")
        obj = _strings_object(tk, _STRINGS_LANG_KEYS)
        tk.take("p", ")")
        # species names are scanned like every other value: flatten { dog, cat } into the language table
        species = obj.pop("species", {})
        if set(species) & set(obj):
            raise ValueError("STRINGS block %s: species name clashes with a key" % lang)
        obj.update(species)
        out[lang] = obj
        if tk.peek() == ("p", ","):
            tk.take("p", ",")
        elif tk.peek() != ("p", "}"):
            raise ValueError("STRINGS block %s is not followed by ',' or '}'" % lang)
    tk.take("p", "}")
    tk.take("p", ")")
    tk.take("p", ";")
    if tk.peek() != ("eof", ""):
        raise ValueError("trailing tokens after the STRINGS table")
    if sorted(out) != sorted(POSTER_LANGS):
        raise ValueError("STRINGS languages %s, expected exactly en/ms/zh" % sorted(out))
    return out


COLOR_KEYS = frozenset(("bg", "ink", "accent", "bar", "fill", "muted", "photo"))
_COLORS_HEAD = "export const COLORS = Object.freeze("
_COLOR_VALUE_RE = re.compile(r"#[0-9a-f]{6}")


def _colors_span(code, masked):
    """(start, end) of `export const COLORS = Object.freeze({ ... });` in `code`, end just past its `});`."""
    start = _unique_header(masked, _COLORS_HEAD + "{", "COLORS")
    end = masked.find("});", start)
    if end < 0:
        raise ValueError("COLORS table not found")
    return start, end + 3


def poster_colors(src, pair=None):
    """{key: "#rrggbb"} parsed from the comment-stripped COLORS table by the same strict token grammar as STRINGS:
    the header occurs exactly once in code, unquoted unique keys, exactly the seven audited keys, every value a
    plain lowercase #rrggbb string, no expression, comment shadow or trailing token; anything else is ValueError."""
    code, masked = _lex(src, pair)
    start, end = _colors_span(code, masked)
    tk = _Toks(_strings_tokens(code[start + len(_COLORS_HEAD):end]))
    cols = _strings_object(tk, COLOR_KEYS, nested_ok=False, what="COLORS")
    tk.take("p", ")")
    tk.take("p", ";")
    if tk.peek() != ("eof", ""):
        raise ValueError("trailing tokens after the COLORS table")
    if set(cols) != COLOR_KEYS:
        raise ValueError("COLORS keys %s, expected exactly %s" % (sorted(cols), sorted(COLOR_KEYS)))
    bad = sorted(k for k, v in cols.items() if not _COLOR_VALUE_RE.fullmatch(v))
    if bad:
        raise ValueError("COLORS values for %s are not lowercase #rrggbb" % bad)
    return cols


def check_i3(src):
    try:
        pair = strip_js_comments_pair(src)
        s = poster_strings(src, pair)
        table = strings_block(src, pair)  # comment-stripped, so a commented-out decoy header cannot shadow the table
    except ValueError as e:
        return [_check("i3_parity", False, str(e))]
    goals = {k: s.get(k, {}).get("goal", "") for k in POSTER_LANGS}
    missing = ["%s.%s" % (l, k) for l in POSTER_LANGS for k in STRING_KEYS if not s.get(l, {}).get(k, "").strip()]
    extra_langs = sorted(set(s) - set(POSTER_LANGS))
    # Every value of every language, plus the raw table text, is scanned for narrow medical/treatment wording.
    folded = [fold(v) for l in s.values() for v in l.values()] + [fold(table)]
    drift = sorted({t for t in _DRIFT_TERMS for v in folded if t in v})
    ok = (not missing and not extra_langs and goals["en"] == "Care fund goal: {goal}" and "dana penjagaan" in goals["ms"]
          and "\u5173\u7231\u57fa\u91d1" in goals["zh"] and not drift
          and "sebagai haiwan peliharaan" not in src)
    res = [_check("i3_parity", ok, "goals %s, drift terms %s, missing/empty keys %s, extra languages %s" % (
        json.dumps(goals, ensure_ascii=False), drift, missing, extra_langs))]
    meta_start = src.find("export const STRING_META = deepFreeze({")
    meta = src[meta_start:src.find("\n});", meta_start)] if meta_start >= 0 else ""
    flags = {l: bool(re.search(r"^  %s: \{ needsNativeReview: true\b" % l, meta, re.M)) for l in ("ms", "zh")}
    scope = 'fundScope: ["food", "foster", "care"]' in meta
    en_src = bool(re.search(r"^  en: \{ needsNativeReview: false\b", meta, re.M))
    res.append(_check("i3_native_review_metadata", all(flags.values()) and scope and en_src,
                      "needsNativeReview ms/zh %s, en false %s, fundScope %s" % (flags, en_src, scope)))
    return res


# The one <svg ...> root template: role, accessible name and lang/xml:lang must all sit on the root element itself.
_SVG_ROOT_RE = re.compile(r'`<svg xmlns="http://www\.w3\.org/2000/svg" ([^`\n>]{0,400})'
                          r' role="img" aria-labelledby="\$\{tid\}" aria-label="\$\{title\}" \$\{lng\}>`')
# Attributes that must appear only once, in the fixed tail of the root (never smuggled into the prefix).
_SVG_PREFIX_BANNED_RE = re.compile(r"(?i)\blang\s*=|xml:lang|\brole\s*=|aria-label|\baria-hidden\s*=|\$\{lng\}")
# One <text> start tag: lowercase, opening a backtick template, at most 400 attribute characters, closed by ${lng}.
_TEXT_TAG_RE = re.compile(r"`<text ([^`\n>]{1,400}) \$\{lng\}>")
# The attributes of one <text> tag: space-separated name="value" pairs and nothing else (names checked unique).
_TEXT_ATTRS_RE = re.compile(r'[A-Za-z_:][\w:.-]*="[^"]*"(?: [A-Za-z_:][\w:.-]*="[^"]*")*')
_ATTR_NAME_RE = re.compile(r'([A-Za-z_:][\w:.-]*)="[^"]*"')
# The one <title>: the whole element in an untagged backtick template, its id the one aria-labelledby names.
_TITLE_RE = re.compile(r'`<title id="\$\{tid\}" \$\{lng\}>\$\{title\}</title>`')
# Foreign content, script and declarative paint / reference elements (set, animate*, use) never belong in the poster.
_SVG_FOREIGN_RE = re.compile(r"(?i)<(?:foreignObject|script|set|animate\w*|use|iframe|embed|object)\b")
_LNG_DECL = 'const lng = `lang="${tag}" xml:lang="${tag}"`;'
_TID_DECL = "const tid = titleIdFor(layout, opts);"
_TAG_RECEIVER = re.compile(r"[\w$)\]]")


def _opens_template(masked, i):
    """True when masked[i] is the backtick that opens an untagged template literal: its first text character is
    masked and the code before it (whitespace and comments skipped) is not a tag expression (an identifier, `)` or
    `]`), so no tag function can rewrite or drop the interpolations."""
    if not (0 <= i < len(masked) - 1 and masked[i] == "`" and masked[i + 1] == " "):
        return False
    j = i - 1
    while j >= 0 and masked[j] in " \t\n":
        j -= 1
    return j < 0 or not _TAG_RECEIVER.match(masked[j])


def _decl_at_depth1(body, mbody, decl, name):
    """`decl` occurs exactly once in the renderSvg body, at brace depth 1 (directly in the function body, not in a
    nested block that could shadow it), and `name` is declared nowhere else in the body."""
    if body.count(decl) != 1:
        return False
    p = body.find(decl)
    depth = mbody.count("{", 0, p) - mbody.count("}", 0, p)
    decls = len(re.findall(r"(?<![\w$])(?:const|let|var)\s+%s(?![\w$])" % name, mbody))
    return depth == 1 and decls == 1


def _svg_file_problems(code):
    """File-wide SVG markup invariants on the comment-stripped module: exactly the two <text> tags and the one
    <title> that renderSvg emits, and no foreign / script / declarative-paint element anywhere (so a helper outside
    renderSvg cannot emit unaudited markup)."""
    bad = []
    texts = len(re.findall(r"(?i)<text\b", code))
    titles = len(re.findall(r"(?i)<title\b", code))
    foreign = len(_SVG_FOREIGN_RE.findall(code))
    if texts != 2:
        bad.append("<text> in file %d (want 2)" % texts)
    if titles != 1:
        bad.append("<title> in file %d (want 1)" % titles)
    if foreign:
        bad.append("foreign/script/set/animate/use elements in file %d" % foreign)
    return bad


STAGED_SCAN_FILES = ("src/web_v521/poster_v521.js", "writeup/WRITEUP_V521_DRAFT.md", "docs/v521_before_after_walkthrough.md")


def check_i4(src, others=None):
    """`others` maps exactly the other two STAGED_SCAN_FILES (the Writeup draft and the walkthrough) to their text;
    each must also be free of the staged-release word. verify() always passes both; with others=None only the
    poster is scanned (the detail says so), and any other mapping fails closed.

    The <svg>, <title> and <text> checks run on the comment-stripped renderSvg body, count every case-insensitive
    `<svg` / `<text` regardless of quote style, and require exactly one complete root (no duplicate lang, role or
    aria-label in its prefix) and ${lng} closing every <text> tag. Each of <svg>, <title> and <text> must open an
    untagged backtick template; `lng` and `tid` are declared once, directly in the renderSvg body; across the whole
    comment-stripped module there are exactly 2 <text>, 1 <title> and 0 foreign/declarative elements."""
    res = []
    missing = []
    try:
        pair = strip_js_comments_pair(src)
    except ValueError as e:
        pair = None
        missing.append("source does not tokenise: %s" % e)
    code = pair[0] if pair else ""
    body, mbody = _render_svg_span(src, pair) if pair else ("", "")
    req_body = ['<title id="${tid}" ${lng}>', _LNG_DECL, _TID_DECL]
    req_src = ['box.setAttribute("aria-label", STRINGS[l].region)', 'box.setAttribute("lang", LANG_TAGS[l])',
               'zh: "zh-Hans"']
    missing += [r for r in req_body if r not in body] + [r for r in req_src if r not in code]
    missing += _svg_file_problems(code) if pair else []
    for decl, name in ((_LNG_DECL, "lng"), (_TID_DECL, "tid")):
        if body and not _decl_at_depth1(body, mbody, decl, name):
            missing.append("%s declared once at depth 1 of renderSvg" % name)
    lng_uses = len(re.findall(r"(?<![\w$])lng(?![\w$])", mbody))
    if lng_uses != 5:
        missing.append("lng named %d times in renderSvg (want 5: declaration, root, title, 2 text)" % lng_uses)
    title_els = list(_TITLE_RE.finditer(body))
    if len(title_els) != 1 or not _opens_template(mbody, title_els[0].start()):
        missing.append("one <title id=${tid} ${lng}>${title}</title> in an untagged template (found %d)" % len(title_els))
    svg_all = len(re.findall(r"(?i)<svg\b", code))
    svg_body = len(re.findall(r"(?i)<svg\b", body))
    roots = list(_SVG_ROOT_RE.finditer(body))
    prefix_bad = [m.group(1) for m in roots if _SVG_PREFIX_BANNED_RE.search(m.group(1))]
    if not (svg_all == svg_body == len(roots) == 1) or prefix_bad:
        missing.append("one <svg> root with role/aria-labelledby/aria-label/${lng} (in file %d, in renderSvg %d, "
                       "complete %d, duplicate attributes in prefix %d)" % (svg_all, svg_body, len(roots), len(prefix_bad)))
    titles = len(re.findall(r"(?i)<title\b", body))
    if titles != 1:
        missing.append("<title> count %d" % titles)
    # The root must open a real template literal (its backtick survives masking and its text is masked).
    if any(not _opens_template(mbody, m.start()) for m in roots):
        missing.append("<svg> root outside a template literal")
    foreign = len(_SVG_FOREIGN_RE.findall(body))
    if foreign:
        missing.append("<foreignObject>/<script>/<set>/<animate>/<use> in renderSvg %d" % foreign)
    text_tags = 0
    text_lng = 0
    for m in re.finditer(r"(?i)<text\b", body):
        text_tags += 1
        # lowercase `<text ` opening a backtick template, attributes, then exactly ` ${lng}>`
        p = m.start()
        tm = _TEXT_TAG_RE.match(body, p - 1) if p >= 1 else None
        if tm and _opens_template(mbody, p - 1) and not _SVG_PREFIX_BANNED_RE.search(tm.group(1)):
            attrs = tm.group(1)
            names = _ATTR_NAME_RE.findall(attrs) if _TEXT_ATTRS_RE.fullmatch(attrs) else []
            if names and len(names) == len(set(names)):
                text_lng += 1
    res.append(_check("i4_svg_accessible_name_and_lang", not missing and text_tags == text_lng == 2,
                      "missing %s, <text> tags in renderSvg %d with lang %d" % (missing, text_tags, text_lng)))
    staged_by = {STAGED_SCAN_FILES[0]: fold(src).count(_STAGED_WORD)}
    others_ok = True
    if others is None:
        staged_by["others"] = "not given: poster only"
    elif (not isinstance(others, dict) or set(others) != set(STAGED_SCAN_FILES[1:])
          or not all(isinstance(t, str) for t in others.values())):
        others_ok = False
        staged_by["others"] = "invalid: want exactly %s as text" % (list(STAGED_SCAN_FILES[1:]),)
    else:
        for rel, t in sorted(others.items()):
            staged_by[rel] = fold(t).count(_STAGED_WORD)
    staged = sum(v for v in staged_by.values() if isinstance(v, int))
    try:
        regions = {k: v.get("region", "") for k, v in poster_strings(src, pair).items()} if pair else {}
    except ValueError:
        regions = {}
    labels_ok = len(regions) == 3 and all(regions.values()) and len(set(regions.values())) == 3
    res.append(_check("i4_no_staged_wording", staged == 0 and labels_ok and others_ok,
                      "staged word per file %s; localised region labels %s" % (
                          json.dumps(staged_by, sort_keys=True), json.dumps(regions, ensure_ascii=False))))
    return res


def _lin(c):
    v = c / 255.0
    return v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4


def luminance(hexcol):
    if not re.fullmatch(r"#[0-9a-f]{6}", hexcol or ""):
        raise ValueError("bad colour %r" % hexcol)
    r, g, b = (int(hexcol[i:i + 2], 16) for i in (1, 3, 5))
    return 0.2126 * _lin(r) + 0.7152 * _lin(g) + 0.0722 * _lin(b)


def contrast(a, b):
    la, lb = luminance(a), luminance(b)
    return (max(la, lb) + 0.05) / (min(la, lb) + 0.05)


WCAG_PAIRS = (("ink", "bg", 4.5), ("muted", "bg", 4.5), ("accent", "bg", 4.5), ("muted", "photo", 4.5),
              ("bar", "bg", 3.0), ("fill", "bar", 4.5))


def check_n5(src):
    try:
        pair = strip_js_comments_pair(src)
        cols = poster_colors(src, pair)
        ratios = {"%s/%s" % (f, b): round(contrast(cols[f], cols[b]), 3) for f, b, _ in WCAG_PAIRS}
    except (ValueError, KeyError) as e:
        return [_check("n5_contrast", False, "colours: %s" % e)], {}
    fails = ["%s/%s" % (f, b) for f, b, m in WCAG_PAIRS if contrast(cols[f], cols[b]) < m]
    old_track = "#f3d9c4" in src
    # Every fill in the module is one of the renderSvg sites, exactly fill="${color(<ref>)}" over a layout field or
    # one of the seven audited COLORS keys: no colour literal, no style attribute and no other fill= spelling may
    # reach the SVG unaudited, from renderSvg or from any helper. Outside the COLORS table the comment-stripped
    # module holds no hex colour at all, sets no opacity / stroke / stop-color, calls no CSS colour function and
    # holds no foreign or declarative-paint element; renderSvg builds no '#' string.
    code, masked = pair
    body = _render_svg_span(src, pair)[0]
    cstart, cend = _colors_span(code, masked)
    outside_hex = len(_HEX_RE.findall(code[:cstart] + code[cend:]))
    file_bad = _svg_file_problems(code)
    file_fills = len(_FILL_ANY_RE.findall(code))
    file_styles = len(_STYLE_RE.findall(code))
    file_paint = len(_PAINT_ATTR_RE.findall(code)) + len(_PAINT_FN_RE.findall(code))
    if body:
        good = len(_FILL_OK_RE.findall(body))
        any_fill = len(_FILL_ANY_RE.findall(body))
        hexes = len(_HEX_RE.findall(body))
        styles = len(_STYLE_RE.findall(body))
        paint = len(_PAINT_ATTR_RE.findall(body)) + len(_PAINT_FN_RE.findall(body)) + len(_HASH_STR_RE.findall(body))
    else:
        good, any_fill, hexes, styles, paint = 0, -1, -1, -1, -1
    fills_ok = (good >= 6 and any_fill == good == file_fills and hexes == 0 and styles == 0 == file_styles
                and paint == 0 == file_paint and outside_hex == 0 and not file_bad)
    return [_check("n5_contrast", not fails and not old_track and fills_ok,
                   "ratios %s, below minimum %s, old track present %s, renderSvg fills via color(ref) %d of %d "
                   "(fill= in file %d), colour literals %d, style attributes %d (in file %d), opacity/stroke/colour "
                   "functions/'#' strings %d (paint in file %d), hex colours outside COLORS %d, file markup %s" % (
                       json.dumps(ratios), fails, old_track, good, any_fill, file_fills, hexes, styles, file_styles,
                       paint, file_paint, outside_hex, file_bad))], ratios


_FILL_OK_RE = re.compile(r'fill="\$\{color\((?:e\.fill|e\.fillColor|COLORS\.(?:%s))\)\}"' % "|".join(sorted(COLOR_KEYS)))
_FILL_ANY_RE = re.compile(r"(?i)fill\s*=")
_HEX_RE = re.compile(r"#[0-9a-fA-F]{3,8}")
_STYLE_RE = re.compile(r"(?i)\bstyle\s*=|<style\b")
_PAINT_ATTR_RE = re.compile(r"(?i)\b(?:opacity|fill-opacity|stroke|stop-color)\s*=")
_PAINT_FN_RE = re.compile(r"(?i)\b(?:rgb|rgba|hsl|hsla|var|color-mix)\s*\(")
_HASH_STR_RE = re.compile(r"[\"'`]#")
_BRACE_RE = re.compile(r"[{}]")
_PAREN_RE = re.compile(r"[()]")
_OPEN_BODY_RE = re.compile(r"[ \t\n]*\{")
_RENDER_SVG_HEAD = "export function renderSvg("


def _render_svg_span(src, pair=None):
    """(body, masked body) of `export function renderSvg(...) { ... }` in the comment-stripped `src` (raw or
    already stripped: stripping is idempotent), through the `}` that closes its opening brace, or ('', '') when it
    is missing, untokenisable or unbalanced. Braces are matched on the masked code (string, template text and regex
    contents blanked, same length), so a `{` or `}` inside a literal, or an early unindented `}` line, cannot end
    the body early or hide statements after it.

    The header is located on the masked code and must occur there exactly once (a decoy header inside a string
    or template is masked out and cannot pull the audit onto dead code), and brace matching starts at the `{`
    that directly follows the `)` closing the parameter list (default values may hold braces)."""
    try:
        code, masked = _lex(src, pair)
        start = _unique_header(masked, _RENDER_SVG_HEAD, "renderSvg")
    except ValueError:
        return "", ""
    if len(masked) != len(code):
        return "", ""
    pdepth = 0
    open_brace = -1
    for m in _PAREN_RE.finditer(masked, start + len(_RENDER_SVG_HEAD) - 1):
        pdepth += 1 if m.group() == "(" else -1
        if pdepth == 0:
            ob = _OPEN_BODY_RE.match(masked, m.end())
            open_brace = ob.end() - 1 if ob else -1
            break
    if open_brace < 0:
        return "", ""
    depth = 0
    for m in _BRACE_RE.finditer(masked, open_brace):
        depth += 1 if m.group() == "{" else -1
        if depth == 0:
            end = m.end()
            return code[start:end], masked[start:end]
        if depth < 0:
            break
    return "", ""


def render_svg_body(src):
    """Source of `export function renderSvg(...) { ... }` (comment-stripped input) through its matching closing
    brace, or '' when it is missing or its braces do not balance."""
    return _render_svg_span(src)[0]


# ------------------------------------------------------------------------------------------- CSS layout audit

def strip_comments(css):
    out = []
    i = 0
    while True:
        j = css.find("/*", i)
        if j < 0:
            out.append(css[i:])
            break
        out.append(css[i:j])
        k = css.find("*/", j + 2)
        if k < 0:
            break
        i = k + 2
    return "".join(out)


def css_rules(css):
    """[(media or '', selector, {prop: value})] for flat rules and one level of @media nesting (linear scan)."""
    css = strip_comments(css)
    rules = []
    i = 0
    n = len(css)

    def parse_block(text, media):
        p = 0
        while True:
            o = text.find("{", p)
            if o < 0:
                return
            c = text.find("}", o)
            if c < 0:
                return
            sel = " ".join(text[p:o].split())
            decls = {}
            for d in text[o + 1:c].split(";"):
                if ":" in d:
                    k, v = d.split(":", 1)
                    decls[k.strip().lower()] = " ".join(v.split())
            rules.append((media, sel, decls))
            p = c + 1

    while i < n:
        o = css.find("{", i)
        if o < 0:
            break
        head = " ".join(css[i:o].split())
        if head.startswith("@media"):
            depth = 1
            k = o + 1
            while k < n and depth:
                if css[k] == "{":
                    depth += 1
                elif css[k] == "}":
                    depth -= 1
                k += 1
            parse_block(css[o + 1:k - 1], head[len("@media"):].strip())
            i = k
        else:
            c = css.find("}", o)
            if c < 0:
                break
            parse_block(css[i:c + 1], "")
            i = c + 1
    return rules


def media_applies(media, vw):
    if media == "":
        return True
    m = re.fullmatch(r"\(max-width: (\d{1,5})px\)", media)
    if m:
        return vw <= int(m.group(1))
    m = re.fullmatch(r"\(min-width: (\d{1,5})px\)", media)
    if m:
        return vw >= int(m.group(1))
    return False  # prefers-reduced-motion, forced-colors: no layout effect


def _px(v):
    return [int(x) for x in re.findall(r"(?<![\w.])(\d{1,5})px", v)]


def _pad_x(value):
    nums = _px(value)
    if len(nums) == 1:
        return nums[0]
    if len(nums) in (2, 3):
        return nums[1]
    if len(nums) == 4:
        return nums[1]
    raise ValueError("padding %r" % value)


def resolve(rules, selector, prop, vw):
    """Last matching declaration in cascade order (same specificity selectors only)."""
    val = None
    for media, sel, decls in rules:
        if prop in decls and media_applies(media, vw):
            if selector in [s.strip() for s in sel.split(",")]:
                val = decls[prop]
    return val


def check_layout(comp, poster_src):
    v52 = os.path.join(comp, "web", "v52")
    html = _read_text(os.path.join(v52, "index.html"))
    sheets = ["../v5/styles_v5.css", "../v51/styles_v51.css", "styles_v52.css"]
    order = [html.find('href="%s"' % s) for s in sheets]
    order_ok = all(p >= 0 for p in order) and order == sorted(order)
    viewport_ok = '<meta name="viewport" content="width=device-width, initial-scale=1.0" />' in html
    rules = []
    for s in sheets:
        rules += css_rules(_read_text(os.path.normpath(os.path.join(v52, s))))
    breakpoints = sorted({int(m) for media, _, _ in rules for m in re.findall(r"max-width: (\d{1,5})px", media)})
    grid_mins = sorted({(sel, int(x)) for media, sel, d in rules for k, v in d.items()
                        if k == "grid-template-columns" for x in re.findall(r"minmax\((\d{1,5})px", v)})
    fixed = sorted({(sel, k, w) for media, sel, d in rules for k, v in d.items()
                    if k in ("width", "min-width") for w in _px(v) if w > 1})
    max_body = _px(resolve(rules, "body", "max-width", 1440) or "")
    tables = html.count("<table")
    wrapped = len(re.findall(r'<div class="table-wrap">\s{0,40}<table', html))
    unwrapped_cols = []
    for m in re.finditer(r"<table([^>]{0,200})>", html):
        before = html[max(0, m.start() - 60):m.start()]
        if "table-wrap" not in before:
            table_end = html.find("</table>", m.end())
            head_end = html.find("</thead>", m.end(), table_end) if table_end >= 0 else -1
            if head_end < 0:
                unwrapped_cols.append(-1)  # no </thead>: the column count is unknown, so the check fails closed
                continue
            unwrapped_cols.append(len(re.findall(r"<th[\s>]", html[m.end():head_end])))
    rows = []
    geom_fail = []
    for vw, vh in VIEWPORTS:
        bmax = max_body[0] if max_body else vw
        body_pad = _pad_x(resolve(rules, "body", "padding", vw) or "0px")
        card_pad = _pad_x(resolve(rules, ".card", "padding", vw) or "0px")
        content = min(vw, bmax) - 2 * body_pad
        card_inner = content - 2 * card_pad - 2
        worst_grid = max([g for _, g in grid_mins] or [0])
        worst_fixed = max([w for _, _, w in fixed] or [0])
        posters = {}
        for name, (pw, ph) in POSTER_SIZES.items():
            shown = min(pw, card_inner)
            scale = shown / pw
            posters[name] = {"shown": [int(shown), int(ph * scale)], "min_text_px": int(POSTER_MIN_FONT * scale * 10) / 10.0,
                             "overflow": shown > card_inner}
        ok = worst_grid <= card_inner and worst_fixed <= card_inner and not any(p["overflow"] for p in posters.values())
        if not ok:
            geom_fail.append(vw)
        rows.append({"viewport": "%dx%d" % (vw, vh), "breakpoint_480_active": vw <= 480, "body_pad_x": body_pad,
                     "card_pad_x": card_pad, "content_px": content, "card_inner_px": card_inner,
                     "widest_grid_min_px": worst_grid, "widest_fixed_px": worst_fixed,
                     "tab_basis": resolve(rules, ".tabs [role=\"tab\"]", "flex", vw) or "auto",
                     "poster": posters, "ok": ok})
    # The poster's PAGE_GEOMETRY must equal what the CSS says.
    pg = {}
    for key, pat in (("bodyMaxWidth", r"bodyMaxWidth: (\d+)"), ("narrowBreakpoint", r"narrowBreakpoint: (\d+)"),
                     ("bodyPad", r"bodyPad: \{ wide: (\d+), narrow: (\d+) \}"),
                     ("cardPad", r"cardPad: \{ wide: (\d+), narrow: (\d+) \}"), ("cardBorder", r"cardBorder: (\d+)")):
        m = re.search(pat, poster_src)
        pg[key] = tuple(int(x) for x in m.groups()) if m else None
    css_geom = {"bodyMaxWidth": (max_body[0],) if max_body else None, "narrowBreakpoint": (480,) if 480 in breakpoints else None,
                "bodyPad": (_pad_x(resolve(rules, "body", "padding", 1440)), _pad_x(resolve(rules, "body", "padding", 360))),
                "cardPad": (_pad_x(resolve(rules, ".card", "padding", 1440)), _pad_x(resolve(rules, ".card", "padding", 360))),
                "cardBorder": (1,) if "1px solid" in (resolve(rules, ".card", "border", 1440) or "") else None}
    geom_match = pg == css_geom
    res = [
        _check("i5_page_shell", order_ok and viewport_ok,
               "viewport meta %s, stylesheet order v5 -> v51 -> v52 %s, breakpoints %s px" % (viewport_ok, order_ok, breakpoints)),
        _check("i5_tables", wrapped + len(unwrapped_cols) == tables and all(0 <= c <= 2 for c in unwrapped_cols),
               "%d tables, %d in overflow-x wrappers, unwrapped column counts %s" % (tables, wrapped, unwrapped_cols)),
        _check("i5_viewports", not geom_fail, "overflow at %s; grid minimums %s; fixed widths %s" % (
            geom_fail, [g for _, g in grid_mins], [w for _, _, w in fixed])),
        _check("i5_poster_geometry_matches_css", geom_match, "poster %s vs css %s" % (pg, css_geom)),
    ]
    return res, rows


# ------------------------------------------------------------------------------------------- frozen + preflight

def web_tree(comp):
    rows = []
    base = os.path.join(comp, "web")
    for root, dirs, files in os.walk(base):
        dirs.sort()
        for name in sorted(files):
            p = os.path.join(root, name)
            rows.append((os.path.relpath(p, comp).replace(os.sep, "/"), sha256_hex(_read_bytes(p, 8 * 1024 * 1024))))
    rows.sort()
    blob = "".join("%s  %s\n" % (h, r) for r, h in rows).encode("utf-8")
    return len(rows), sha256_hex(blob), rows


def check_frozen(comp):
    res = []
    bad = []
    for rel, want in sorted(FROZEN_FILES.items()):
        got = sha256_hex(_read_bytes(os.path.join(comp, rel), 8 * 1024 * 1024))
        if got != want:
            bad.append(rel)
    size = os.path.getsize(os.path.join(comp, BUNDLE_REL))
    res.append(_check("frozen_files", not bad and size == BUNDLE_BYTES,
                      "%d pinned files, changed %s, bundle %d B" % (len(FROZEN_FILES), bad, size)))
    n, digest, rows = web_tree(comp)
    res.append(_check("frozen_web_tree", n == WEB_TREE_FILES and digest == WEB_TREE_DIGEST,
                      "%d files, digest %s" % (n, digest[:12])))
    importers = [r for r, _ in rows if r.endswith((".js", ".html", ".json", ".css"))
                 and re.search(r"web_v521|poster_v521", _read_text(os.path.join(comp, r), 8 * 1024 * 1024))]
    res.append(_check("web_does_not_import_v521", not importers, "importers %s" % importers))
    return res


def run_preflight(comp, kits):
    path = os.path.join(comp, "scripts", "v52_launch_preflight.py")
    spec = importlib.util.spec_from_file_location("furgood_v52_preflight_ro", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    argv = ["preflight", "--repo-root", comp, "--item458-kit", kits[0], "--item429-kit", kits[1], "--item446-kit", kits[2]]
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = mod.main(argv)
    try:
        report = json.loads(out.getvalue())
    except ValueError:
        report = {}
    counts = report.get("counts", {})
    return code, report.get("verdict"), counts


def check_preflight(comp, kits):
    if not all(kits):
        return [_check("preflight_exit5", False, "not run: pass --item458-kit, --item429-kit and --item446-kit", status="not_run")]
    code, verdict, counts = run_preflight(comp, kits)
    e = PREFLIGHT_EXPECT
    ok = (code == e["exit"] and verdict == e["verdict"] and counts.get("pass") == e["pass"]
          and counts.get("warn") == e["warn"] and counts.get("fail") == e["fail"])
    return [_check("preflight_exit5", ok, "exit %s %s %s/%s/%s" % (code, verdict, counts.get("pass"),
                                                                     counts.get("warn"), counts.get("fail")))]


# ------------------------------------------------------------------------------------------- hygiene

_BANNED_IMPORTS = ("subprocess", "socket", "urllib", "http", "requests", "ftplib", "smtplib", "telnetlib", "asyncio")


def python_hygiene(src):
    tree = ast.parse(src)
    asserts = sum(1 for n in ast.walk(tree) if isinstance(n, ast.Assert))
    bad = []
    for n in ast.walk(tree):
        names = []
        if isinstance(n, ast.Import):
            names = [a.name for a in n.names]
        elif isinstance(n, ast.ImportFrom) and n.module:
            names = [n.module]
        bad += [x for x in names if x.split(".")[0] in _BANNED_IMPORTS]
    return asserts, bad


_SVG_NS = 'xmlns="http://www.w3.org/2000/svg"'
# Scanned in the lowercased file text (comments included), after removing at most one SVG namespace attribute.
_JS_URL_SCHEMES = ("http://", "https://", "ws://", "wss://", "://")
# Scanned as whole words in the comment-stripped code, case-sensitively (so the `function` keyword passes but
# `Function`, `eval`, a static `import` and `import(...)` with any spacing or comment in between are refused).
_JS_NET_WORDS = ("fetch", "XMLHttpRequest", "WebSocket", "sendBeacon", "EventSource", "importScripts", "child_process",
                 "localStorage", "sessionStorage", "indexedDB", "eval", "Function", "import", "require",
                 "globalThis", "window", "self", "Reflect", "Proxy", "global", "process")
_JS_NET_RE = re.compile(r"(?<![\w$])(%s)(?![\w$])" % "|".join(_JS_NET_WORDS))
# Also refused in the lowercased file text: script-capable or opaque URL schemes and protocol-relative URLs.
_JS_BAD_SCHEMES = ("javascript:", "vbscript:", "blob:", "data:text/", "data:image/svg", "data:application/xhtml")
_JS_PROTO_REL_RE = re.compile(r"""['"`]\s*//[a-z0-9.-]""")
# Prototype-chain access to a constructor (`x.constructor`, `x["constructor"]`); a class `constructor(...)` passes.
_JS_CTOR_RE = re.compile(r"""\.\s*constructor\b|\[\s*['"`]constructor['"`]\s*\]""")
# In the masked code every `constructor` word must be a class method header such as `constructor(msg) {`; any other
# use (a destructuring `{ constructor: F }`, a shorthand property, a bare reference) is refused.
_JS_CTOR_WORD_RE = re.compile(r"(?<![\w$])constructor(?![\w$])")
_JS_CTOR_HEADER_RE = re.compile(r"(?<![\w$.])constructor[ \t]*\([\w$ ,]*\)[ \t]*\{")


def check_hygiene(texts):
    res = []
    detail = {}
    ok = True
    for rel, t in sorted(texts.items()):
        if rel.endswith(".py"):
            a, bad = python_hygiene(t)
            detail[rel] = {"assert": a, "banned_imports": bad}
            ok = ok and a == 0 and not bad
    poster = texts.get("src/web_v521/poster_v521.js", "")
    # The SVG namespace URI (one occurrence) is a name, not a request; every other URL scheme is refused.
    scrubbed = poster.lower().replace(_SVG_NS, "", 1)
    js_hits = [k for k in _JS_URL_SCHEMES + _JS_BAD_SCHEMES if k in scrubbed]
    if _JS_PROTO_REL_RE.search(scrubbed):
        js_hits.append("protocol-relative URL")
    try:
        code, masked = strip_js_comments_pair(poster)
    except ValueError as e:
        code = masked = ""
        js_hits.append("untokenisable: %s" % e)
    js_hits += sorted(set(_JS_NET_RE.findall(code)))
    # Outside string / template / regex literals a backslash can only be an identifier escape (f\u0065tch).
    if "\\" in masked:
        js_hits.append("escape outside a literal")
    if _JS_CTOR_RE.search(code) or len(_JS_CTOR_WORD_RE.findall(masked)) != len(_JS_CTOR_HEADER_RE.findall(masked)):
        js_hits.append("constructor lookup")
    detail["poster_net_api"] = js_hits
    ok = ok and not js_hits
    res.append(_check("hygiene", ok, json.dumps(detail, sort_keys=True)))
    return res


# ------------------------------------------------------------------------------------------- verify

def verify(comp, train_csv=None, kits=(None, None, None), expect_counts=TRAIN_ID_COUNTS):
    if not os.path.isdir(comp):
        raise Unsafe("--repo-root is not a directory")
    checks = []
    missing = [r for r in NEW_FILES if not os.path.isfile(os.path.join(comp, r))]
    checks.append(_check("new_files", not missing, "%d/%d present, missing %s" % (len(NEW_FILES) - len(missing), len(NEW_FILES), missing)))
    texts = {r: _read_text(os.path.join(comp, r)) for r in NEW_FILES if r not in missing}
    writeup = texts.get("writeup/WRITEUP_V521_DRAFT.md", "")
    poster = texts.get("src/web_v521/poster_v521.js", "")
    checks += check_writeup(writeup)
    checks += check_walkthrough(texts.get("docs/v521_before_after_walkthrough.md", ""))
    rescuers = pets = None
    if train_csv:
        rescuers, pets = load_ids(train_csv, expect_counts)
    checks += check_leaks(texts, rescuers, pets)
    checks += check_i3(poster)
    checks += check_i4(poster, {r: texts.get(r, "") for r in STAGED_SCAN_FILES[1:]})
    n5, ratios = check_n5(poster)
    checks += n5
    layout, rows = check_layout(comp, poster)
    checks += layout
    checks += check_frozen(comp)
    checks += check_preflight(comp, kits)
    checks += check_hygiene(texts)
    counts = {s: sum(1 for c in checks if c["status"] == s) for s in ("pass", "fail", "not_run")}
    code = 1 if counts["fail"] else (3 if counts["not_run"] else 0)
    verdict = {0: "V521_JUDGE_LEAP_GO", 1: "V521_JUDGE_LEAP_FAIL", 3: "V521_JUDGE_LEAP_PARTIAL"}[code]
    return code, {"schema": SCHEMA, "verdict": verdict, "exit_code": code, "counts": counts,
                  "writeup_words": word_count(writeup), "wcag_ratios": ratios, "layout": rows,
                  "layout_method": "offline deterministic check from the shipped CSS, not a real-phone measurement",
                  "checks": checks}


# ------------------------------------------------------------------------------------------- redos

def redos_report(kib=72):
    n = kib * 1024
    probes = {
        "spaces": " " * n, "words": "a " * (n // 2), "at_signs": "@" * n, "local_run": "a" * (n - 1) + "@",
        "dots": "a@" + "." * (n - 2), "hex": "0123456789abcdef" * (n // 16), "braces": "{" * n,
        "comment_open": "/*" * (n // 2), "minmax": "minmax(" * (n // 7), "headings": "## x\n" * (n // 5),
        "quotes": 'goal: "' * (n // 7), "pipes": "|" * n, "cjk": "\u5173" * n,
        "svg_root": '`<svg xmlns="http://www.w3.org/2000/svg" ' * (n // 42),
        "string_keys": "  en: Object.freeze({ a: " * (n // 26),
        "table_rows": "| (a) x | 81% (0.8130) |\n" * (n // 26),
        "falls_by": "falls by 7.9 percentage points " * (n // 31),
        "json_fence": "```json\n{\"states\": {" + " " * (n - 22) + "\n```",
        "template_expr": "`${" * (n // 3), "regex_after_eq": "=/" * (n // 2), "line_comments": "//\n" * (n // 3),
        "strings_head": "export const STRINGS = deepFreeze({" + " en: Object.freeze({ a: \"b\"," * (n // 36),
        "fill_attrs": "export function renderSvg(\n" + "fill = #fff style= <svg <text " * (n // 32) + "\n}\n",
        "upper_hex": "0123456789ABCDEF" * (n // 16),
        "parens": "(" * n, "ctrl_regex": "if (a) /x/;" * (n // 11), "dotted_if": "x.if(a)/2;" * (n // 10),
        "svg_braces": "export function renderSvg(a) {" + "{`${'}'}`}/[}]/;" * (n // 16) + "\n}\n",
        "escapes": "f\\u0065tch;" * (n // 11),
        # Delta-4: balanced-paren flood (capped by JS_MAX_TOKENS) and the regex-start keyword contexts C1a-C1e
        "balanced_parens": "()" * (n // 2), "paren_words": "f(a)" * (n // 4),
        "export_default_rx": "export default /[/*]/;" * (n // 22), "debugger_rx": "debugger\n/[/*]/;" * (n // 16),
        "for_await_rx": "for await (a) /[/*]/;" * (n // 21), "break_rx": "break\n/x/;continue\n/y/;" * (n // 24),
        "for_await_comment": "for /*c*/ await " * (n // 16),
        "ctor_words": "constructor(a, b) {" * (n // 19), "colors_head": "export const COLORS = Object.freeze({" * (n // 38),
        "title_tags": '`<title id="${tid}" ${lng}>${title}</title>`' * (n // 45),
        "text_attrs": "`<text " + 'a="1" ' * (n // 6 - 2) + "${lng}>`",
        "proto_ws": '"' + " " * (n - 2) + "/",
        "svg_text_tags": "export function renderSvg(a) {\n" + ("parts.push(`<text " + 'a="1" ' * 60 + "${lng}>`);\n") * (n // 392) + "}\n",
    }
    ids = {"0123456789abcdef0123456789abcdef", "aBcDeFgHi"}
    fns = {
        "word_count": word_count, "email_hits": email_hits, "identity_hits": identity_hits,
        "id_hits": lambda t: id_hits(t, ids), "sections": sections, "check_writeup": check_writeup,
        "check_walkthrough": check_walkthrough, "css_rules": css_rules, "check_i3": check_i3, "check_i4": check_i4,
        "check_n5": check_n5, "walk_prose": _redos_walk_prose, "check_hygiene": _redos_hygiene,
        "strip_js_comments": _redos_strip, "poster_strings": _redos_poster_strings,
    }
    worst, worst_wall = {}, {}
    for fname, fn in fns.items():
        w = ww = 0.0
        for text in probes.values():
            # best of 3 per probe (scheduler noise), worst over probes (the adversarial input)
            cpu, wall = [], []
            for _ in range(3):
                t0, w0 = time.process_time(), time.perf_counter()
                fn(text)
                cpu.append((time.process_time() - t0) * 1000.0)
                wall.append((time.perf_counter() - w0) * 1000.0)
            w, ww = max(w, min(cpu)), max(ww, min(wall))
        worst[fname] = round(w, 3)
        worst_wall[fname] = round(ww, 3)
    mx, mxw = max(worst.values()), max(worst_wall.values())
    return (0 if mx < REDOS_LIMIT_MS and mxw < REDOS_LIMIT_MS else 1), {
        "schema": SCHEMA + "#redos", "kib": kib, "limit_ms": REDOS_LIMIT_MS, "max_ms": mx, "wall_max_ms": mxw,
        "probes": sorted(probes),
        "per_function_max_ms": worst, "per_function_wall_max_ms": worst_wall}


_REDOS_STATES = {k: {"p30": 0.8, "p100": 0.6 if k == "a" else 0.5, "label30": "80%", "label100": "60%", "band": "R2",
                     "goal": "RM250"} for k in WALK_STATES}


def _redos_walk_prose(text):
    return _check_walk_prose(text, _REDOS_STATES, True)


def _redos_strip(text):
    try:
        return strip_js_comments(text)
    except ValueError:
        return ""


def _redos_poster_strings(text):
    try:
        return poster_strings(text)
    except ValueError:
        return {}


def _redos_hygiene(text):
    return check_hygiene({"src/web_v521/poster_v521.js": text})


# ------------------------------------------------------------------------------------------- cli

class _Parser(argparse.ArgumentParser):
    def error(self, message):
        raise Unsafe(message)


def _path(v):
    if not v or any(ord(c) < 32 for c in v):
        raise argparse.ArgumentTypeError("bad path")
    return os.path.abspath(v)


def build_parser():
    p = _Parser(prog="v521_judge_leap_verify.py", add_help=True)
    sub = p.add_subparsers(dest="cmd")
    v = sub.add_parser("verify")
    v.add_argument("--repo-root", type=_path, required=True)
    v.add_argument("--train-csv", type=_path, default=None)
    v.add_argument("--item458-kit", type=_path, default=None)
    v.add_argument("--item429-kit", type=_path, default=None)
    v.add_argument("--item446-kit", type=_path, default=None)
    v.add_argument("--out", type=_path, default=None)
    r = sub.add_parser("redos")
    r.add_argument("--kib", type=int, default=72)
    return p


def main(argv=None):
    try:
        a = build_parser().parse_args(sys.argv[1:] if argv is None else argv)
        if a.cmd == "verify":
            code, report = verify(a.repo_root, a.train_csv, (a.item458_kit, a.item429_kit, a.item446_kit))
        elif a.cmd == "redos":
            if not 1 <= a.kib <= 1024:
                raise Unsafe("--kib must be 1..1024")
            code, report = redos_report(a.kib)
        else:
            raise Unsafe("command required: verify or redos")
        text = json.dumps(report, indent=1, sort_keys=True, ensure_ascii=False) + "\n"
        if a.cmd == "verify" and a.out:
            if os.path.lexists(a.out):
                raise Unsafe("--out exists; refusing to overwrite")
            fd = os.open(a.out, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644)
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                f.write(text)
        sys.stdout.write(text)
        return code
    except (Unsafe, OSError, UnicodeError, csv.Error) as e:
        sys.stderr.write("FAIL_CLOSED: %s: %s\n" % (type(e).__name__, e))
        return 2
    except SystemExit as e:  # --help
        return 0 if e.code in (0, None) else 2


if __name__ == "__main__":
    sys.exit(main())
