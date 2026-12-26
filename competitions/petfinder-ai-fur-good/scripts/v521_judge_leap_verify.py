#!/usr/bin/env python3
"""v5.2.1 zero-retrain judge-leap verifier (pure stdlib, Python 3.9+, 0 network, 0 subprocess, academic entry).

It reads, and never writes, the v5.2.1 default-off candidate files and the frozen v5.2 launch surfaces, and checks:

  new_files        the six staged files exist (Writeup draft, walkthrough, poster_v521.js, this script, two tests).
  writeup          WRITEUP_V521_DRAFT.md has at most 1,500 words (\\S+ runs, as check_writeup_v52.py counts), opens
                   with "flag the top 20%, catch 42.3% of 100+ day waits", keeps teacher/student AUC out of the
                   opening, has the 3-row "Tried and held back" table (Track A, HOLD_CV_GATE, HOLD_V531_GATE, 0 export
                   bytes), a 50-70 word pilot protocol (stepped, days to adoption, no personal data, shelter-reported),
                   the unchanged bundle bf84f90a4bc8 and the synthetic-examples disclaimer.
  walkthrough      docs/v521_before_after_walkthrough.md carries the composite disclaimer, 0 pixel-edit effect and a
                   parseable machine-checked JSON block (integer 0 pixel-edit effect, p30/p100 bounds, labels), and
                   its prose tables quote exactly those JSON values (tests/test_v521_poster.mjs re-scores the JSON on
                   the live bundle).
  leaks            0 of the 5,595 RescuerIDs and 0 of the 14,993 PetIDs as substrings of any new file (with
                   --train-csv, which must hold exactly 5,595 / 14,993 distinct ids or exit 2), and always 0 e-mail
                   addresses, home-directory paths and commercial-identity terms.
  i3_parity        the poster's EN / BM / ZH funding line is a care fund in all three languages, with no narrow
                   medical or treatment wording in any key of any language; every required key is present and
                   non-empty, and an escape or unparsed value fails closed; BM and ZH are marked needsNativeReview in
                   metadata only.
  i4_a11y          the SVG root is role="img" with a localised <title id> named by aria-labelledby, root and every
                   <text> carry lang and xml:lang, the mount container label is localised, and neither the poster
                   nor the Writeup draft nor the walkthrough uses the staged-release word the v5.2 preflight forbids.
  n5_contrast      exact WCAG 2.1 relative-luminance ratios of the poster colours: track on page >= 3.0:1 (1.4.11),
                   fill on track and every text pair >= 4.5:1; renderSvg takes every fill from color(...).
  i5_layout        offline deterministic layout audit at 360x800, 390x844 and 1440x900 from the shipped /v52/
                   stylesheets (breakpoints, paddings, grid minimums, fixed widths, wrapped tables) and the poster's
                   PAGE_GEOMETRY; this is an offline check, not a measurement on a real phone.
  frozen           web/ (46 files), WRITEUP_V52.md 97dedcfb770a, the launch card, the preflight, the bundle
                   bf84f90a4bc8 (249,087 B) and nothing under web/ imports the v5.2.1 poster.
  preflight        with the three sealed kits, scripts/v52_launch_preflight.py (imported, run in-process) still
                   exits 5 HOLD_H0_AND_H1 with 65 pass / 2 warn / 0 fail.
  hygiene          the new Python files contain 0 assert statements and import no process, socket or HTTP module;
                   the poster module uses no network API, http(s) URL or dynamic import().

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


def check_writeup(text):
    res = []
    words = word_count(text)
    res.append(_check("writeup_words", words <= MAX_WORDS, "%d words (max %d)" % (words, MAX_WORDS)))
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
    if c_row is None or "goal %s" % b.get("goal") not in c_row[1]:
        bad.append("row c: want goal %s" % b.get("goal"))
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
    """Exact substring hits of any id: one sliding window per distinct id length, set lookups only."""
    if not ids:
        return 0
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
    if rescuers is not None:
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

_STR_RE = re.compile(r'\b([A-Za-z]\w{0,23}): "([^"\\\n]{0,400})"')
_KEY_RE = re.compile(r"\b([A-Za-z]\w{0,23}):[ ]{0,4}(.)")
STRING_KEYS = ("headline", "goal", "raised", "cta", "watermark", "photo", "title", "region")
POSTER_LANGS = ("en", "ms", "zh")


def strings_block(src):
    start = src.find("export const STRINGS = deepFreeze({")
    end = src.find("\n});", start) if start >= 0 else -1
    if start < 0 or end < 0:
        raise ValueError("STRINGS table not found")
    return src[start:end]


def poster_strings(src):
    """{lang: {key: value}} for the STRINGS table of poster_v521.js (source parse, no JS execution).

    Fails closed (ValueError) on anything this simple parser could misread: a backslash escape, a single-quoted
    or template value, a key whose value is not a plain double-quoted string or a nested object, a duplicate
    language block, or a key outside a language block.
    """
    block = strings_block(src)
    if "\\" in block or "'" in block or "`" in block:
        raise ValueError("STRINGS table holds an escape, single quote or template literal")
    out = {}
    cur = None
    for line in block.split("\n")[1:]:
        m = re.match(r"^  (en|ms|zh): Object\.freeze\(\{", line)
        if m:
            if m.group(1) in out:
                raise ValueError("duplicate STRINGS block %s" % m.group(1))
            cur = m.group(1)
            out[cur] = {}
            line = line[m.end():]
        parsed = dict(_STR_RE.findall(line))
        for k, nxt in _KEY_RE.findall(line):
            if nxt == "{":
                continue
            if nxt != '"' or k not in parsed:
                raise ValueError("unparsed STRINGS value for key %s" % k)
        if parsed and cur is None:
            raise ValueError("STRINGS key outside a language block")
        for k, v in parsed.items():
            if cur is not None:
                out[cur][k] = v
    return out


def poster_colors(src):
    start = src.find("export const COLORS = Object.freeze({")
    end = src.find("});", start)
    if start < 0 or end < 0:
        raise ValueError("COLORS table not found")
    return dict(re.findall(r'\b(\w{1,12}): "(#[0-9a-f]{6})"', src[start:end]))


def check_i3(src):
    try:
        s = poster_strings(src)
    except ValueError as e:
        return [_check("i3_parity", False, str(e))]
    goals = {k: s.get(k, {}).get("goal", "") for k in POSTER_LANGS}
    missing = ["%s.%s" % (l, k) for l in POSTER_LANGS for k in STRING_KEYS if not s.get(l, {}).get(k, "").strip()]
    extra_langs = sorted(set(s) - set(POSTER_LANGS))
    # Every value of every language, plus the raw table text, is scanned for narrow medical/treatment wording.
    folded = [fold(v) for l in s.values() for v in l.values()] + [fold(strings_block(src))]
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
_SVG_ROOT_RE = re.compile(r'`<svg xmlns="http://www\.w3\.org/2000/svg" [^`\n>]{0,400}'
                          r' role="img" aria-labelledby="\$\{tid\}" aria-label="\$\{title\}" \$\{lng\}>`')
STAGED_SCAN_FILES = ("src/web_v521/poster_v521.js", "writeup/WRITEUP_V521_DRAFT.md", "docs/v521_before_after_walkthrough.md")


def check_i4(src, others=None):
    """`others` maps further repo-relative paths (the Writeup draft and the walkthrough) to their text; each must
    also be free of the staged-release word."""
    res = []
    req = ['<title id="${tid}" ${lng}>',
           'const lng = `lang="${tag}" xml:lang="${tag}"`', 'box.setAttribute("aria-label", STRINGS[l].region)',
           'box.setAttribute("lang", LANG_TAGS[l])', 'zh: "zh-Hans"']
    missing = [r for r in req if r not in src]
    svg_tpl = src.count("`<svg ")
    svg_root = len(_SVG_ROOT_RE.findall(src))
    if not (svg_tpl == svg_root == 1):
        missing.append("<svg> root with role/aria-labelledby/aria-label/${lng} (templates %d, complete %d)" % (svg_tpl, svg_root))
    text_tpl = src.count("parts.push(`<text ")
    text_lng = len(re.findall(r"parts\.push\(`<text [^`\n]{0,400}\$\{lng\}>", src))
    res.append(_check("i4_svg_accessible_name_and_lang", not missing and text_tpl == text_lng == 2,
                      "missing %s, <text> templates %d with lang %d" % (missing, text_tpl, text_lng)))
    staged_by = {STAGED_SCAN_FILES[0]: fold(src).count(_STAGED_WORD)}
    for rel, t in sorted((others or {}).items()):
        staged_by[rel] = fold(t).count(_STAGED_WORD)
    staged = sum(staged_by.values())
    try:
        regions = {k: v.get("region", "") for k, v in poster_strings(src).items()}
    except ValueError:
        regions = {}
    labels_ok = len(regions) == 3 and all(regions.values()) and len(set(regions.values())) == 3
    res.append(_check("i4_no_staged_wording", staged == 0 and labels_ok,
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
        cols = poster_colors(src)
        ratios = {"%s/%s" % (f, b): round(contrast(cols[f], cols[b]), 3) for f, b, _ in WCAG_PAIRS}
    except (ValueError, KeyError) as e:
        return [_check("n5_contrast", False, "colours: %s" % e)], {}
    fails = ["%s/%s" % (f, b) for f, b, m in WCAG_PAIRS if contrast(cols[f], cols[b]) < m]
    old_track = "#f3d9c4" in src
    # Every fill in renderSvg goes through color(...) over COLORS; a literal fill="#..." would bypass the audit.
    body = render_svg_body(src)
    literal_fills = len(re.findall(r'fill="(?!\$\{color\()', body)) if body else -1
    color_fills = body.count('fill="${color(') if body else 0
    fills_ok = literal_fills == 0 and color_fills >= 6
    return [_check("n5_contrast", not fails and not old_track and fills_ok,
                   "ratios %s, below minimum %s, old track present %s, renderSvg fills via color() %d, literal %d" % (
                       json.dumps(ratios), fails, old_track, color_fills, literal_fills))], ratios


def render_svg_body(src):
    """Source of `export function renderSvg(...) { ... }` up to its closing line, or '' when it is missing."""
    start = src.find("export function renderSvg(")
    end = src.find("\n}\n", start) if start >= 0 else -1
    return src[start:end] if start >= 0 and end >= 0 else ""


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


_JS_NET = ("fetch(", "XMLHttpRequest", "WebSocket", "sendBeacon", "EventSource", "importScripts", "child_process",
           "localStorage", "indexedDB", "http://", "https://", "import(", "eval(", "new Function(")
_JS_DYNAMIC_IMPORT_RE = re.compile(r"\bimport\s{0,16}\(")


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
    # The SVG namespace URI is a name, not a request; every other http:// is refused.
    scrubbed = poster.replace('xmlns="http://www.w3.org/2000/svg"', "")
    js_hits = [k for k in _JS_NET if scrubbed.count(k)]
    if _JS_DYNAMIC_IMPORT_RE.search(scrubbed) and "import(" not in js_hits:
        js_hits.append("import(")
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
    }
    ids = {"0123456789abcdef0123456789abcdef", "aBcDeFgHi"}
    fns = {
        "word_count": word_count, "email_hits": email_hits, "identity_hits": identity_hits,
        "id_hits": lambda t: id_hits(t, ids), "sections": sections, "check_writeup": check_writeup,
        "check_walkthrough": check_walkthrough, "css_rules": css_rules, "check_i3": check_i3, "check_i4": check_i4,
        "check_n5": check_n5, "walk_prose": _redos_walk_prose, "check_hygiene": _redos_hygiene,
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
        "per_function_max_ms": worst, "per_function_wall_max_ms": worst_wall}


_REDOS_STATES = {k: {"p30": 0.8, "p100": 0.6 if k == "a" else 0.5, "label30": "80%", "label100": "60%", "band": "R2",
                     "goal": "RM250"} for k in WALK_STATES}


def _redos_walk_prose(text):
    return _check_walk_prose(text, _REDOS_STATES, True)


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
