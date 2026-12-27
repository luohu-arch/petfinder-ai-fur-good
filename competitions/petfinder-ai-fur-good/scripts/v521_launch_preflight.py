#!/usr/bin/env python3
"""v5.2.1 launch preflight: Kokoro re-voice, final Writeup draft and hard gates (pure stdlib, 0 network).

It reads, and never writes, the v5.2.1 launch surfaces and checks that they agree:

  frozen v5.2   writeup/WRITEUP_V52.md, docs/v52_launch_card.md, scripts/v52_launch_preflight.py and the model
                bundle web/data/model_weights_v51.json are byte-pinned (the v5.2 record stays unchanged).
  draft         writeup/WRITEUP_V521_DRAFT.md is byte-pinned; its header names the unchanged v5.2 Writeup, the
                demo video placeholder and the code commit placeholder, each placeholder exactly once; every line
                that names v5.3 also says "0 export bytes" (no other export byte count) and none calls it
                shipped or on.
  p0            v5.2.2 P0 (Item 560): web/data/cost_summary.json is byte-pinned and its target architecture must
                reconcile (MAU 1,000, donors, gross, fee rate and fixed fee, break-even, hosting, net, margin,
                match; every divisor positive); the draft's section 8 is its only table, a 5-row money flow and
                abuse table quoting those figures as whole numbers, labelling the sponsor match and the 1,000 MAU
                row [simulated] (and the prose after it) and naming the three abuse controls (B-1); section 9 holds
                one 3-column table mapping only to Main, Budget Deployment, Community Engagement and Premium Feature
                Award, and no non-existent track is named anywhere in any punctuation (I-1); section 7 holds one
                (1,000 MAU, USD) table with the 3 rows (GitHub Pages 0, paid CDN 0.0847, cost_summary.json 1.50),
                says the margin uses the $1.50 line and no other dollar figure per 1,000 users appears (I-2).
  card          docs/v521_launch_card.md is byte-pinned; each superseded value follows the word "superseded"
                (never negated: "not superseded" fails); v5.3 appears only as held back with 0 export bytes
                and no other export byte count; "Pages /v52/ green" is a hard gate.
  render        the render folder holds exactly the 4 pinned files (MP4, SRT, QA JSON, contact sheet), each
                re-hashed; the QA JSON (strict: no duplicate keys, NaN/Infinity or -0.0) says V521_RENDER_QA_GO
                22/0/0, audio backend kokoro, render.voice kokoro / Apache-2.0 with the verified Kokoro model pins,
                artifacts equal to the pinned bytes and SHA-256, ASR WER <= 3% (wer == round(edits / ref_words, 4))
                and an upload_gate of UPLOAD_READY_*; the SRT pin equals the renderer's EXPECT_SRT12.

Launch gates (fail closed, all required for exit 0):
  --blind-review-pass <ref>        a cross-model blind review of this delta and the MP4 passed (a reference naming a
                                   fail / no-go / hold / fixes / reject / blocked / error verdict exits 2)
  --pages-v52-green                Pages /v52/ is green (hard gate before any paste or link)
  --video-url https://youtu.be/<11 chars>
  --code-commit <12-40 hex>        not the branch base, a v5.2 commit, a superseded v5.2.1 commit or the R0 NO-GO
                                   commit (nor one sharing its first 7 hex digits)
  --owner-listen-signoff <sha12>   only when upload_gate is UPLOAD_READY_PENDING_OWNER_LISTEN

Exit codes: 0 LAUNCH_GO; 1 a machine check failed; 2 bad command line or unsafe input; 5 HOLD (a launch gate is
missing or invalid). A machine failure (1) wins over 5.

Paths: --repo-root, --render-dir and --out must be absolute, free of control/DEL characters and raw '.'/'..'
segments, with no symlinked leaf (trailing '/' stripped) or parent directory (the macOS /tmp and /var aliases
excepted); --out must be a new file outside every git checkout, created with O_EXCL | O_NOFOLLOW. Any unsafe path
or OS error exits 2 with empty stdout.

  v521_launch_preflight.py pins
  v521_launch_preflight.py preflight --repo-root <competitions/petfinder-ai-fur-good> --render-dir <dir>
        [--blind-review-pass <ref>] [--pages-v52-green] [--video-url <url>] [--code-commit <hex>]
        [--owner-listen-signoff <sha12>] [--out <new.json>]

Nothing here pushes, deploys, uploads or opens a connection.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import re
import stat
import sys
import unicodedata

SCHEMA = "petfinder-v521-launch-preflight/1"

FROZEN_V52 = {
    "writeup/WRITEUP_V52.md": "97dedcfb770a03d6becd702c066949cb5db5553c2488b069962c98e4259f3a19",
    "docs/v52_launch_card.md": "56448072e12e1e5928dcb6909db4791bfd4dbe0ba8fab2aeca13d833ce580f12",
    "scripts/v52_launch_preflight.py": "dee3abfa5cddbf7d986ae457c8e1b47edb6f201ee4b31bba9f72aa2dc1cc7306",
    "web/data/model_weights_v51.json": "bf84f90a4bc824d05e155852c7420daefa850ff3cb8451462ad149305fd6a06d",
}
DRAFT_PATH = "writeup/WRITEUP_V521_DRAFT.md"
DRAFT_SHA = "c5b0608aeec8b99fcf49fda1d642a9da433493731d3408c625748784a11f055b"
DRAFT_WORDS = 1490
CARD_PATH = "docs/v521_launch_card.md"
CARD_SHA = "93194a758c44ffd2199618b65f90d23a3a9ea3cf0607f1284fd04e9c4b02bf23"
RENDERER_PATH = "scripts/v521_render_demo_video.py"

RENDER_FILES = {
    "v521_demo.mp4": (6514193, "8e29b87740574c55508137cff74c6f3ef8adea8cdb9f602bc820c4768ade1bfa"),
    "v521_demo.en.srt": (3696, "ecaa5cdbbd9444f477e379d6ff331c0407a472bff0ad49e02409a45f5a6cd86d"),
    "v521_render_qa.json": (15681, "254c719f5f0f70762613feb7adcd5ae3fb0777fffef89f35c5ce181f67cb6bc5"),
    "v521_contact_sheet.png": (769359, "f53d911de353440aa655ab2b4f1e03ffa370ac571d05758040093013b0fe85c7"),
}
MANIFEST12 = "f6d686fe0667"
QA_COUNTS = {"pass": 22, "fail": 0, "not_run": 0}
ASR_WER_MAX = 0.03
GATE_READY = "UPLOAD_READY_AFTER_BLIND_REVIEW"
GATE_LISTEN = "UPLOAD_READY_PENDING_OWNER_LISTEN"

HEADER_REPO_LINE = "The v5.2 Writeup in the repository (`97dedcfb770a`) is unchanged."
VIDEO_PLACEHOLDER = "[[PENDING_V521_VIDEO_URL]]"
COMMIT_PLACEHOLDER = "[[PENDING_V521_CODE_COMMIT]]"
HEADER_VIDEO_LINE = "> Demo video: " + VIDEO_PLACEHOLDER

# Values replaced by this release; on the card each may appear only right after the word "superseded".
# (The v5.2 Writeup 97dedcfb770a is not superseded in the repository: it stays the v5.2 record.)
SUPERSEDED = ("ecbeb7cb2e03", "897b10162eab", "1b13d02b16ee", "7f437249da4e", "3a222087eca2")
# Current pins the card must name.
CARD_CURRENT = ("c5b0608aeec8", "8e29b8774057", "ecaa5cdbbd94", "254c719f5f0f", "f53d911de353", "f6d686fe0667",
                "bf84f90a4bc8")
CARD_REQUIRED_PHRASES = ("the v5.2 writeup in the repository (`97dedcfb770a`) is unchanged",
                         "pages /v52/ green", "this is a hard gate", "kokoro-82m (apache-2.0",
                         "0 export bytes", "blind review")
# Commits that may not fill [[PENDING_V521_CODE_COMMIT]]: the branch base (Item 530), the v5.2 commits, every
# superseded pre-Kokoro v5.2.1 commit and the Kokoro commit that failed its R0 blind review.
REFUSED_COMMITS = (
    # branch base and earlier v5.2 commits
    "7f131671d676", "fb9a08d6fccb", "98bddabe2d60", "11b49a27979a", "7c36f0e1dc9c", "f77461eeaa53", "bb04c28c3c21",
    "83e04d538173", "df2341600ed1", "d31ffe259296", "06a1b4a1d950",
    # superseded pre-Kokoro v5.2.1 commits
    "84719e9582f4", "aa481b489e93", "242c6a72228f", "3d94909c0976", "35e70a3067fa", "830963d00782",
    "6c90e0f78778", "50bcb2d7ff40", "18ad8315df0e", "56073de35f3a",
    # Kokoro re-voice commit with an R0 NO-GO
    "fbcc0a9a7945",
    # v5.2.2 branch base: its Writeup draft (3a222087eca2) is superseded by the P0 successor
    "50f6e47e07eb",
    # v5.2.2 P0 commit with an R0 NO-GO (Item 562: draft:p0 verifier hardening required)
    "a9eecb6349b0",
    # v5.2.2 P0 Delta-1 commit with a D1 NO-GO (Item 562: D1-I-1, D1-I-2, D1-N-1)
    "2079cb28cdc0",
)
# A candidate sharing this many leading hex digits with a refused commit is refused too (git short-hash length).
REFUSED_PREFIX = 7
V53_BAD = re.compile(r"\b(shipped|default-on|enabled|is on|turned on|exported to|now live)\b")
ZERO_EXPORT_RE = re.compile(r"(?<![0-9.,])0 export bytes\b")
EXPORT_NUM_RE = re.compile(r"(?<![0-9.,])([0-9][0-9.,]*) ?export bytes\b")
NEGATIONS = ("not", "never", "no", "non", "nor", "isn't", "wasn't", "aren't", "un", "longer", "neither", "without")

# Verified Kokoro-82M v1.0 pins (the renderer's KOKORO_FILES).
KOKORO_SHA256 = {
    "kokoro-v1.0.int8.onnx": "6e742170d309016e5891a994e1ce1559c702a2ccd0075e67ef7157974f6406cb",
    "voices-v1.0.bin": "bca610b8308e8d99f32e6fe4197e7ec01679264efed0cac9140fe9c29f1fbf7d",
    "config.json": "5abb01e2403b072bf03d04fde160443e209d7a0dad49a423be15196b9b43c17f",
}
VOICE_BACKEND = "kokoro"
VOICE_LICENSE = "Apache-2.0"
QA_FILE = "v521_render_qa.json"

YOUTU_RE = re.compile(r"\Ahttps://youtu\.be/[A-Za-z0-9_-]{11}\Z")
COMMIT_RE = re.compile(r"\A[0-9a-f]{12,40}\Z")
REF_RE = re.compile(r"\A[A-Za-z0-9][A-Za-z0-9_.:-]{3,63}\Z")
# A blind-review reference naming a negative or conditional verdict is refused (exit 2).
REF_NEGATIVE_RE = re.compile(r"fail|no[-_.:]?go|hold|fix|reject|block|error|deny|denied|refus|abort|pending|wip",
                             re.I)
SHA12_RE = re.compile(r"\A[0-9a-f]{12}\Z")
_INVISIBLE = {"Cf", "Cc", "Zl", "Zp"}

MAX_TEXT = 1 << 20
MAX_QA = 1 << 20

# v5.2.2 P0 (Item 560 B-1, I-1, I-2): the Writeup quotes the frozen cost model, which stays byte-pinned.
COST_PATH = "web/data/cost_summary.json"
COST_SHA = "d7289c5fb717443c0f99e3498ada765246574966a0db43c10c9f1bfee8e5b229"
COST_TARGET_KEY = "static_cached_classical"
SEC_COST = "7. cost, speed and reproducibility"
SEC_MONEY = "8. money flow and abuse controls"
SEC_AWARDS = "9. award map"
MONEY_ROWS = 5
# B-1 terms (folded) the money-flow section must carry besides the cost-model numbers.
MONEY_TERMS = ("existing payment page", "never passes through the app", "sponsor match", "c1-c7", "demo watermark",
               "no payment fields", "similar-text duplicate flag", "qr", "whatsapp", "no payment payload",
               "04_anti_abuse_audit.png", "no donation has been processed")
# I-1: only the real cash awards, in this order; the Premium Feature row names shipped vs simulated scope.
AWARDS = ("Main", "Budget Deployment", "Community Engagement", "Premium Feature Award")
PREMIUM_TERMS = ("shipped", "rm_sponsorship", "[simulated]")
# Tracks that do not exist (and the old prize-track labels); none may appear anywhere in the folded draft. Each
# label is matched with any run of space, slash, hyphen/dash (folded to '-'), ampersand, plus, underscore or the
# word "and" between its words ("Grand/overall", "Responsible-AI", "Reproducibility & open", "Prize track").
BANNED_TRACKS = ("responsible ai", "reproducibility / open", "grand / overall", "budget / low cost",
                 "community / local impact", "prize track", "open track")
_BANNED_SEP = r"(?:[\s/&+_\\-]|\band\b)*"
_BANNED_RES = tuple(re.compile(_BANNED_SEP.join(re.escape(w) for w in label.replace("/", " ").split()))
                    for label in BANNED_TRACKS)
_BANNED_ANY_RE = re.compile("|".join(r.pattern for r in _BANNED_RES))
# I-2: one cost source, three rows (label term, USD value as written), and the sentence naming the margin driver.
COST_ROWS = (("github pages", "0"), ("paid cdn", "0.0847"), ("cost_summary.json", "1.50"))
COST_DRIVER = "the margin in section 8 uses the conservative $1.50 budget line"
COST_HEADER_UNIT = "usd"
COST_HEADER_SCOPE = "1,000 mau"
MONEY_MAU_ROW = "1,000 mau"
COST_MAU = 1000
# Every dollar figure quoted per 1,000 users ($x per 1,000 / per 1000 / per 1k / / 1,000, or USD x per ...).
_PER_1000_RE = re.compile(r"(?:\$|usd\s+)([0-9][0-9.,]*)\s*(?:per|/)\s*(?:1,?000|1k)\b")
_TABLE_RULE_RE = re.compile(r"\A\|[ :|-]*\Z")
# Cost model numbers above this magnitude are refused before any arithmetic (no overflow in round/ceil).
COST_MAX_ABS = 1e9


class Unsafe(Exception):
    """Bad command line or unsafe input (exit 2)."""


_ASCII_INVISIBLE_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]+")
_DASH_RE = re.compile(r"[\u2010-\u2015\u2212\ufe58\ufe63\uff0d]")
_SPACE_RE = re.compile(r"[ \t\n\r]{2,}|[\t\n\r]")
_SP2_RE = re.compile(r"  +")


def _collapse(t):
    """_SPACE_RE.sub(" ", t) (every run of space, tab, CR or LF becomes one space): str.replace for tab, CR and LF,
    then one linear pass of _SP2_RE (D1-I-1: no repeated whole-text halving passes), skipped when no double space."""
    t = t.replace("\t", " ").replace("\r", " ").replace("\n", " ")
    return _SP2_RE.sub(" ", t) if "  " in t else t


_SECONDS = []


def _composition_seconds():
    """Characters that can be the second half of a canonical composition (built once from this Python's
    unicodedata: the second code point of every two-element canonical decomposition, plus the Hangul V and T jamo)."""
    if not _SECONDS:
        found = {chr(c) for c in range(0x1161, 0x1176)} | {chr(c) for c in range(0x11a8, 0x11c3)}
        for cp in range(0x30000):
            d = unicodedata.decomposition(chr(cp))
            if d and d[0] != "<":
                parts = d.split()
                if len(parts) == 2:
                    found.add(chr(int(parts[1], 16)))
        _SECONDS.append(frozenset(found))
    return _SECONDS[0]


def _nfkc_runs(text, chars):
    """NFKC of text with unicodedata.normalize applied only to the runs that need it.

    A character is "joining" when the first piece of its NFKD can reorder (non-zero combining class) or compose
    backwards (the second half of a canonical pair). Every other character starts with a starter that nothing before
    it can reach, so NFKC splits in front of it. Each maximal run of joining characters, together with the one
    character before it (whose last starter the run may compose with), is normalized as a unit; everything else is
    the plain per-character mapping applied by str.translate. Equal runs are normalized once."""
    seconds = _composition_seconds()
    joining = set()
    for c in chars:
        first = unicodedata.normalize("NFKD", c)[0] if unicodedata.decomposition(c) else c
        if unicodedata.combining(first) or first in seconds:
            joining.add(c)
    table = {ord(c): unicodedata.normalize("NFKC", c) for c in chars if c not in joining}
    if not joining:
        return text.translate(table)
    cls = "".join(re.escape(c) for c in sorted(joining))
    out, last, memo = [], 0, {}
    for m in re.finditer("[^%s]?[%s]+" % (cls, cls), text):
        if m.start() > last:
            out.append(text[last:m.start()].translate(table))
        run = m.group()
        norm = memo.get(run)
        if norm is None:
            norm = memo[run] = unicodedata.normalize("NFKC", run)
        out.append(norm)
        last = m.end()
    out.append(text[last:].translate(table))
    return "".join(out)


def fold_lines(text):
    """fold() without the whitespace collapse: line breaks (and so the line count) are kept, each line folded.

    fold(text) == _collapse(fold_lines(text)): NFKC never creates or removes a line feed, and a line
    feed is a starter that nothing composes with, so line i of fold_lines(text) is fold_lines(line i)."""
    if text.isascii():
        return _ASCII_INVISIBLE_RE.sub("", text).lower()
    chars = set(text)
    pieces = set(unicodedata.normalize("NFKD", "".join(chars)))
    t = text if unicodedata.is_normalized("NFKC", text) else _nfkc_runs(text, chars)
    cand = chars | pieces
    bad = sorted(c for c in cand if c not in "\t\n\r" and unicodedata.category(c) in _INVISIBLE)
    if bad:
        t = re.sub("[%s]+" % "".join(re.escape(c) for c in bad), "", t)
    return _DASH_RE.sub("-", t).lower()


def fold(text):
    """NFKC, invisible characters removed, dash look-alikes folded, whitespace collapsed, lower case.

    No per-character Python loop over the (up to 18x NFKC-expanded) text and no whole-text normalize: ASCII text
    skips NFKC, already-NFKC text is kept, otherwise _nfkc_runs maps per character with one str.translate and
    normalizes only the short runs that can reorder or compose. Invisible characters are looked up only among the
    distinct input characters and their NFKD pieces (a composite built by NFKC is never Cf/Cc/Zl/Zp) and removed by
    one class. NFKC already maps U+00A0 to a space; tabs and line breaks become one space, space runs collapse."""
    return _collapse(fold_lines(text))


def _read_regular(path, limit):
    try:
        st = os.lstat(path)
    except OSError:
        return None
    if not stat.S_ISREG(st.st_mode) or st.st_size > limit:
        return None
    with open(path, "rb") as fh:
        data = fh.read(limit + 1)
    return data if len(data) <= limit else None


def sha256_file(path):
    try:
        st = os.lstat(path)
    except OSError:
        return None, None
    if not stat.S_ISREG(st.st_mode):
        return None, None
    h = hashlib.sha256()
    n = 0
    with open(path, "rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            h.update(block)
            n += len(block)
    return n, h.hexdigest()


def _check(checks, cid, ok, detail):
    checks.append({"id": cid, "ok": bool(ok), "detail": detail})


def count_words(text):
    """Runs of non-whitespace (the rule of the judge-leap verifier)."""
    return len(re.findall(r"\S+", text))


def check_draft_text(text):
    """Return a list of problems with the draft header, placeholders and v5.3 lines (empty when clean)."""
    problems = []
    lines = text.split("\n")
    header = []
    for line in lines[1:]:
        if line.startswith(">") or not line.strip():
            if line.startswith(">"):
                header.append(line)
            elif header:
                break
        else:
            break
    if sum(HEADER_REPO_LINE in h for h in header) != 1:
        problems.append("header must name the unchanged v5.2 Writeup once")
    if sum(h == HEADER_VIDEO_LINE for h in header) != 1:
        problems.append("header must carry the demo video placeholder line once")
    if sum(COMMIT_PLACEHOLDER in h for h in header) != 1:
        problems.append("header must carry the code commit placeholder once")
    for ph in (VIDEO_PLACEHOLDER, COMMIT_PLACEHOLDER):
        if text.count(ph) != 1:
            problems.append("placeholder %s must appear exactly once" % ph)
    if re.search(r"\[\[PENDING_V52_", text):
        problems.append("v5.2 placeholder found")
    words = count_words(text)
    if words > 1500:
        problems.append("draft has %d words, over 1,500" % words)
    for i, line in enumerate(lines, 1):
        f = fold(line)
        if "v5.3" in f:
            problems.extend(_v53_export_problems(f, i))
            if V53_BAD.search(f):
                problems.append("line %d calls v5.3 shipped or on" % i)
    return problems


def _v53_export_problems(fl, i):
    """A folded v5.3 line must say "0 export bytes" (not 10, not 0.5) and may give no other export byte count."""
    problems = []
    if not ZERO_EXPORT_RE.search(fl):
        problems.append("line %d names v5.3 without 0 export bytes" % i)
    if any(m.group(1) != "0" for m in EXPORT_NUM_RE.finditer(fl)):
        problems.append("line %d gives v5.3 a non-zero export byte count" % i)
    return problems


def _money(v):
    """USD as the Writeup writes it: whole dollars without cents ($300), otherwise two decimals ($16.20); a negative
    amount keeps its sign in front (-$12.50, never $-13.50 from floor division)."""
    cents = int(round(v * 100))
    sign, c = ("-" if cents < 0 else ""), abs(cents)
    return "%s$%d" % (sign, c // 100) if c % 100 == 0 else "%s$%d.%02d" % (sign, c // 100, c % 100)


def _pct(v):
    return "%.1f%%" % v


def _num(v):
    """A finite int or float (not bool); an int too large for a float is not a number here (no OverflowError)."""
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        return False
    try:
        return math.isfinite(v)
    except OverflowError:
        return False


def cost_facts(cost):
    """Reconcile the target architecture of cost_summary.json; return (problems, required Writeup tokens,
    hosting USD per 1,000 MAU or None).

    The arithmetic is re-derived, not trusted: donors = MAU x conversion, gross = donors x average gift,
    net = gross - fees - hosting, margin = net / gross, and the same with the sponsor match added."""
    if not isinstance(cost, dict) or not isinstance(cost.get("architectures"), list):
        return ["cost summary is not an object with architectures"], (), None
    arch = [a for a in cost["architectures"] if isinstance(a, dict) and a.get("key") == COST_TARGET_KEY]
    asm = cost.get("assumptions")
    if len(arch) != 1 or not isinstance(asm, dict):
        return ["cost summary target architecture or assumptions missing"], (), None
    a = arch[0]
    keys = ("mau", "expected_donors", "gross_donations_usd", "donor_payment_processing_usd", "monthly_hosting_usd",
            "monthly_infra_total_usd", "infra_cost_per_1k_mau_usd", "net_to_shelters_donor_only_usd",
            "net_margin_donor_only_pct", "break_even_donors_no_match", "sponsor_match_usd",
            "total_payment_processing_with_match_usd", "net_to_shelters_with_match_usd", "net_margin_with_match_pct")
    akeys = ("mau", "donor_conversion_rate", "avg_donation_usd", "sponsor_match_ratio", "payment_fee_rate",
             "payment_fee_fixed_usd")
    if not all(_num(a.get(k)) for k in keys) or not all(_num(asm.get(k)) for k in akeys):
        return ["cost summary has a missing or non-finite number"], (), None
    if any(abs(a[k]) > COST_MAX_ABS for k in keys) or any(abs(asm[k]) > COST_MAX_ABS for k in akeys):
        return ["cost summary has a number out of range"], (), None
    # Guards before any division: the section 8 row is "1,000 MAU, one month" and every divisor is positive.
    pre = []
    if a["mau"] != COST_MAU or asm["mau"] != COST_MAU:
        pre.append("cost summary MAU must be %d in the target architecture and the assumptions" % COST_MAU)
    for what, v in (("gross", a["gross_donations_usd"]), ("gross with match",
                                                           a["gross_donations_usd"] + a["sponsor_match_usd"]),
                    ("expected donors", a["expected_donors"]), ("average donation", asm["avg_donation_usd"])):
        if not v > 0:
            pre.append("cost summary %s must be positive" % what)
    for k in ("donor_payment_processing_usd", "monthly_hosting_usd", "monthly_infra_total_usd",
              "infra_cost_per_1k_mau_usd", "sponsor_match_usd", "total_payment_processing_with_match_usd"):
        if a[k] < 0:
            pre.append("cost summary %s must not be negative" % k)
    for k in ("donor_conversion_rate", "sponsor_match_ratio", "payment_fee_rate", "payment_fee_fixed_usd"):
        if asm[k] < 0:
            pre.append("cost summary %s must not be negative" % k)
    be = a["break_even_donors_no_match"]
    if not _is_int(be) or be < 0:
        pre.append("cost summary break_even_donors_no_match must be a non-negative integer")
    if pre:
        return pre, (), None
    problems = []

    def same(x, y, what, tol=0.005):
        if abs(x - y) > tol:
            problems.append("cost summary does not reconcile: %s" % what)

    gross, fees, infra = a["gross_donations_usd"], a["donor_payment_processing_usd"], a["monthly_infra_total_usd"]
    avg, rate, fixed = asm["avg_donation_usd"], asm["payment_fee_rate"], asm["payment_fee_fixed_usd"]
    same(a["expected_donors"], a["mau"] * asm["donor_conversion_rate"], "donors")
    same(gross, a["expected_donors"] * avg, "gross")
    same(fees, a["expected_donors"] * (avg * rate + fixed), "donor payment processing (fee rate and fixed fee)")
    net_per_donor = avg - avg * rate - fixed
    if not net_per_donor > 0:
        problems.append("cost summary does not reconcile: a donor nets nothing after fees (no break-even)")
    else:
        need = infra / net_per_donor
        if not math.isfinite(need) or be != math.ceil(need):
            problems.append("cost summary does not reconcile: break-even donors")
    match_fee = a["sponsor_match_usd"] * rate + fixed if a["sponsor_match_usd"] > 0 else 0.0
    # The model rounds the match transfer fee to cents on its own (1.605 -> 1.61), so allow one more half cent.
    same(a["total_payment_processing_with_match_usd"], fees + match_fee,
         "payment processing with match (fee rate and fixed fee)", tol=0.0101)
    same(infra, a["monthly_hosting_usd"], "hosting is the whole infra line")
    same(a["infra_cost_per_1k_mau_usd"], infra * 1000.0 / a["mau"], "cost per 1,000 MAU")
    same(a["net_to_shelters_donor_only_usd"], gross - fees - infra, "net")
    same(a["net_margin_donor_only_pct"], round(100.0 * a["net_to_shelters_donor_only_usd"] / gross, 1), "margin")
    same(a["sponsor_match_usd"], gross * asm["sponsor_match_ratio"], "match")
    gross_m = gross + a["sponsor_match_usd"]
    same(a["net_to_shelters_with_match_usd"], gross_m - a["total_payment_processing_with_match_usd"] - infra,
         "net with match")
    same(a["net_margin_with_match_pct"], round(100.0 * a["net_to_shelters_with_match_usd"] / gross_m, 1),
         "margin with match")
    tokens = ("%d donors" % int(round(a["expected_donors"])), _money(asm["avg_donation_usd"]), _money(gross),
              _money(fees), _money(infra), _money(a["net_to_shelters_donor_only_usd"]),
              _pct(a["net_margin_donor_only_pct"]), "break-even at %d donor" % a["break_even_donors_no_match"],
              "%d%%" % int(round(asm["sponsor_match_ratio"] * 100)), _money(a["net_to_shelters_with_match_usd"]),
              _pct(a["net_margin_with_match_pct"]))
    return problems, tokens, a["infra_cost_per_1k_mau_usd"]


def _sections(lines, flines):
    """Folded '## ' heading -> (first body line, end line) over the parallel raw / fold_lines() line lists (first
    occurrence wins; later duplicates are reported by the caller). Headings come from the already folded lines."""
    out, dup, head, start = {}, [], None, 0

    def close(end):
        if head in out:
            dup.append(head)
        else:
            out[head] = (start, end)

    for i, line in enumerate(lines):
        if line.startswith("## "):
            if head is not None:
                close(i)
            fh = flines[i]
            head = (_collapse(fh[3:]) if fh.startswith("## ") else fold(line[3:])).strip()
            start = i + 1
    if head is not None:
        close(len(lines))
    return out, dup


def _cells(line):
    return [c.strip().strip("*").strip() for c in line.strip().strip("|").split("|")]


def _tables(lines, flines, span, limit):
    """Every pipe-table block in lines[span[0]:span[1]]: a list with, per block, either None (the block has more
    than limit lines, so it cannot be the expected table and its cells are never split) or its non-rule rows as
    (raw cells, folded cells) pairs, header row first. A row whose cell count changes under folding (a pipe
    look-alike such as U+FF5C) gets folded cells None."""
    blocks, cur = [], None
    for i in range(span[0], span[1]):
        if lines[i].strip().startswith("|"):
            if cur is None:
                cur = [i, i]
                blocks.append(cur)
            cur[1] = i + 1
        else:
            cur = None
    tables = []
    for b0, b1 in blocks:
        if b1 - b0 > limit:
            tables.append(None)
            continue
        rows = []
        for i in range(b0, b1):
            s = lines[i].strip()
            if _TABLE_RULE_RE.match(s):
                continue
            raw = _cells(s)
            fc = [_collapse(c).strip().strip("*").strip() for c in flines[i].strip().strip("|").split("|")]
            rows.append((raw, fc if len(fc) == len(raw) else None))
        tables.append(rows)
    return tables


def _one_table(tables, what, problems):
    """Body rows (without the header) of the section's single table, and its header; ([], None) on a problem."""
    if len(tables) != 1:
        problems.append("%s must hold exactly one table, got %d" % (what, len(tables)))
        return [], None
    rows = tables[0]
    if rows is None or not rows:
        return [], None
    if any(fc is None for _raw, fc in rows):
        problems.append("%s table has a cell that changes under folding" % what)
        return [], None
    return rows[1:], rows[0]


def _has_token(ftext, token):
    """token (folded) occurs as a whole figure: no digit glued on its right ($300 is not $3000, 94.1% is not
    94.15%) and, for a token starting with a digit or '$', none glued on its left (25 donors is not 125 donors,
    15% is not 115%, $282.30 is not -$282.30, 94.1% is not 1.94.1%)."""
    t = fold(token)
    if not t:
        return False
    i = ftext.find(t)
    while i >= 0:
        j = i + len(t)
        right_ok = True
        if j < len(ftext):
            n = ftext[j]
            # D1-I-2: a figure ending in a digit takes no letter either ($300k, $282.30m)
            right_ok = not (n.isalnum() if t[-1].isdigit() else n.isdigit()) and not (
                t[-1].isdigit() and n in ".," and j + 1 < len(ftext) and ftext[j + 1].isdigit())
        left_ok = True
        if i > 0:
            p = ftext[i - 1]
            if t[0].isdigit():  # D1-I-2: a bare leading "." (.15%, .25 donors) is refused too
                left_ok = not (p.isdigit() or p in "-." or (p == "," and i > 1 and ftext[i - 2].isdigit()))
            elif t[0] == "$":  # D1-I-2: RM$, S$, 1$ and "- $" are refused too
                left_ok = not (p.isalnum() or p == "-" or (p == " " and i > 1 and ftext[i - 2] == "-"))
        if right_ok and left_ok:
            return True
        i = ftext.find(t, i + 1)
    return False


def check_p0_text(text, cost):
    """Item 560 P0: B-1 money flow and abuse table, I-1 real award map, I-2 one cost source (empty when clean).

    The draft is folded once (fold_lines keeps the lines); the whole-text, section and table-cell comparisons slice
    that one folded copy, so the cost stays linear in the draft size."""
    problems, tokens, per_1k = cost_facts(cost)
    lines = text.split("\n")
    fl = fold_lines(text)
    flines = fl.split("\n")
    if len(flines) != len(lines):  # cannot happen (see fold_lines); fail closed rather than misalign
        return problems + ["draft line structure changes under folding"]
    ft = _collapse(fl)
    secs, dup = _sections(lines, flines)
    if dup:
        problems.append("duplicate section headings: %s" % ", ".join(sorted(set(dup)))[:120])
    hits = set(m.group() for m in _BANNED_ANY_RE.finditer(ft))
    for label, rx in zip(BANNED_TRACKS, _BANNED_RES):
        if any(rx.search(h) for h in hits):
            problems.append("names a track that does not exist: %s" % label)

    def folded(span):
        return _collapse("\n".join(flines[span[0]:span[1]]))

    money = secs.get(SEC_MONEY)
    if money is None:
        problems.append("section '8. Money flow and abuse controls' missing")
    else:
        fm = folded(money)
        tables = _tables(lines, flines, money, MONEY_ROWS + 2)
        rows, _head = _one_table(tables, "money flow section", problems)
        if len(rows) != MONEY_ROWS or any(len(r) != 3 or not all(r) or not all(f) for r, f in rows):
            problems.append("money flow table must have %d rows of 3 non-empty cells" % MONEY_ROWS)
            rows = []
        for term in MONEY_TERMS:
            if term not in fm:
                problems.append("money flow section lacks: %s" % term)
        if fm.count("[simulated]") < 2:
            problems.append("money flow must label the sponsor match and the economics [simulated]")
        match_rows = [f for _r, f in rows if "sponsor match" in f[0]]
        if len(match_rows) != 1 or match_rows[0][-1] != "[simulated]":
            problems.append("the sponsor match row must be labelled [simulated]")
        mau_rows = [f for _r, f in rows if MONEY_MAU_ROW in f[0]]
        if len(mau_rows) != 1 or mau_rows[0][-1] != "[simulated]":
            problems.append("the 1,000 MAU economics row must be labelled [simulated]")
        last = max([i for i in range(money[0], money[1]) if lines[i].strip().startswith("|")] or [money[0] - 1])
        if not any("[simulated]" in fline for fline in flines[last + 1:money[1]]):
            problems.append("the prose after the money flow table must call the money figures [simulated]")
        for tok in tokens:
            if not _has_token(fm, tok):
                problems.append("money flow section lacks cost-model figure %s" % tok)
    awards = secs.get(SEC_AWARDS)
    if awards is None:
        problems.append("section '9. Award map' missing")
    else:
        rows, _head = _one_table(_tables(lines, flines, awards, len(AWARDS) + 2), "award map section", problems)
        if len(rows) != len(AWARDS) or not all(len(r) == 3 and all(r) and all(f) for r, f in rows) \
                or tuple(r[0] for r, _f in rows) != AWARDS:
            problems.append("award map must list exactly: %s (3 non-empty cells each)" % ", ".join(AWARDS))
            rows = [x for x in rows if len(x[0]) == 3]
        prem = [" ".join(f[1:]) for r, f in rows if r[0] == AWARDS[-1]]
        if len(prem) != 1 or any(t not in prem[0] for t in PREMIUM_TERMS):
            problems.append("Premium Feature row must name shipped scope and the [simulated] match")
    costs = secs.get(SEC_COST)
    if costs is None:
        problems.append("section '7. Cost, speed and reproducibility' missing")
    else:
        fc = folded(costs)
        rows, head = _one_table(_tables(lines, flines, costs, len(COST_ROWS) + 2), "cost section", problems)
        got = tuple((f[0], r[1]) for r, f in rows if len(r) == 2 and all(r) and all(f))
        if len(rows) != len(COST_ROWS) or len(got) != len(COST_ROWS) \
                or any(k not in g[0] or v != g[1] for (k, v), g in zip(COST_ROWS, got)):
            problems.append("cost table must have exactly 3 rows: GitHub Pages 0, paid CDN 0.0847, "
                            "cost_summary.json 1.50")
        if head is None or len(head[1]) != 2 or not _has_token(head[1][0], COST_HEADER_SCOPE) \
                or head[1][1] != COST_HEADER_UNIT:
            problems.append("cost table header must be (... 1,000 MAU ..., USD)")
        if COST_DRIVER not in fc:
            problems.append("cost section must say the margin uses the $1.50 budget line")
        if "cost_summary.json" not in fc:
            problems.append("cost section must name cost_summary.json as its source")
        if per_1k is not None and "%.2f" % per_1k != COST_ROWS[2][1]:
            problems.append("cost table budget line disagrees with the cost model")
    per_k = sorted(set(m.group(1) for m in _PER_1000_RE.finditer(ft)))
    if per_k != ["0.0847"]:
        problems.append("per-1,000 dollar figures must be the paid CDN line only, got %s" % per_k[:6])
    return problems


def _negated(before):
    """True when one of the (up to) three words before "superseded" negates it ("not superseded", "non-")."""
    words = re.findall(r"[a-z']+", before[-32:])
    return any(w in NEGATIONS for w in words[-3:])


def check_card_text(text):
    """Return a list of problems with the launch card wording (empty when clean)."""
    problems = []
    f = fold(text)
    for value in SUPERSEDED:
        for m in re.finditer(re.escape(value), f):
            before = f[max(0, m.start() - 80):m.start()]
            mark = re.search(r"([a-z'-]*)superseded:? `?\Z", before)
            if not mark or mark.group(1) or _negated(before[:mark.start()]):
                problems.append("superseded value %s not marked superseded" % value)
                break
    for value in CARD_CURRENT:
        if value not in f:
            problems.append("current pin %s missing" % value)
    for phrase in CARD_REQUIRED_PHRASES:
        if phrase not in f:
            problems.append("required phrase missing: %s" % phrase)
    for i, line in enumerate(text.split("\n"), 1):
        fl = fold(line)
        if "v5.3" in fl and not fl.startswith("#"):
            # "held back" never excuses an export byte count: every v5.3 line says 0 export bytes and no other count.
            problems.extend(_v53_export_problems(fl, i))
            if V53_BAD.search(fl):
                problems.append("line %d calls v5.3 shipped or on" % i)
    if "held back" not in f:
        problems.append("v5.3 must be described as held back")
    if re.search(r"pre" + r"view", f):
        problems.append("forbidden wording")
    return problems


def check_qa(qa):
    """Return (problems, upload_gate_status) for a parsed render QA JSON."""
    problems = []
    if not isinstance(qa, dict):
        return ["QA JSON is not an object"], None
    if qa.get("schema") != "petfinder-v521-demo-render-qa/1":
        problems.append("QA schema mismatch")
    if qa.get("verdict") != "V521_RENDER_QA_GO":
        problems.append("QA verdict is not V521_RENDER_QA_GO")
    if qa.get("counts") != QA_COUNTS:
        problems.append("QA counts are not 22/0/0")
    if qa.get("audio_backend") != "kokoro":
        problems.append("audio backend is not kokoro")
    if qa.get("manifest_sha12") != MANIFEST12:
        problems.append("manifest pin mismatch")
    asr = qa.get("asr")
    gate = qa.get("upload_gate")
    status = gate.get("status") if isinstance(gate, dict) else None
    if not isinstance(asr, dict):
        problems.append("ASR record missing")
    elif asr.get("status") == "ASR_PASS":
        edits, ref = asr.get("edits"), asr.get("ref_words")
        ok_nums = _is_int(edits) and _is_int(ref) and ref > 0 and edits >= 0
        if not ok_nums or edits / ref > ASR_WER_MAX:
            problems.append("ASR WER above 3% or malformed")
        wer = asr.get("wer")
        if not _is_num(wer) or wer < 0 or wer > ASR_WER_MAX:
            problems.append("ASR wer missing, non-finite, negative or above 3%")
        elif ok_nums and wer != round(edits / float(ref), 4):
            problems.append("ASR wer disagrees with edits / ref_words")
        if status != GATE_READY:
            problems.append("ASR passed but upload_gate is not %s" % GATE_READY)
    elif asr.get("status") == "ASR_PENDING_OWNER_LISTEN":
        if "wer" in asr and asr["wer"] is not None:
            problems.append("ASR pending but a wer is recorded")
        if status != GATE_LISTEN:
            problems.append("ASR pending but upload_gate is not %s" % GATE_LISTEN)
    else:
        problems.append("ASR status is not a pass")
    if status not in (GATE_READY, GATE_LISTEN):
        problems.append("upload_gate is not ready")
    problems.extend(_voice_problems(qa.get("render")))
    problems.extend(_artifact_problems(qa.get("artifacts")))
    return problems, status


def _is_int(v):
    return isinstance(v, int) and not isinstance(v, bool)


def _is_num(v):
    return (isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)
            and math.copysign(1.0, v) > 0)


def _voice_problems(render):
    """render.voice must name the Apache-2.0 Kokoro backend with exactly the verified model pins."""
    voice = render.get("voice") if isinstance(render, dict) else None
    if not isinstance(voice, dict):
        return ["render.voice record missing"]
    problems = []
    if voice.get("backend") != VOICE_BACKEND:
        problems.append("render.voice.backend is not kokoro")
    if voice.get("license") != VOICE_LICENSE:
        problems.append("render.voice.license is not Apache-2.0")
    if voice.get("model_sha256") != KOKORO_SHA256:
        problems.append("render.voice.model_sha256 does not match the verified Kokoro pins")
    return problems


def _artifact_problems(arts):
    """artifacts must list every pinned render file except the QA JSON itself, with the pinned bytes and SHA-256."""
    want = {k: v for k, v in RENDER_FILES.items() if k != QA_FILE}
    if not isinstance(arts, dict) or sorted(arts) != sorted(want):
        return ["artifacts must list exactly %s" % ", ".join(sorted(want))]
    problems = []
    for name, (size, sha) in sorted(want.items()):
        rec = arts[name]
        if not isinstance(rec, dict) or not _is_int(rec.get("bytes")) or rec.get("bytes") != size \
                or rec.get("sha256") != sha:
            problems.append("artifacts %s does not match its pin" % name)
    return problems


def _no_dup_keys(pairs):
    out = {}
    for k, v in pairs:
        if k in out:
            raise ValueError("duplicate JSON key")
        out[k] = v
    return out


def _no_constant(name):
    raise ValueError("non-finite JSON constant %s" % name[:12])


def _strict_float(tok):
    v = float(tok)
    if not math.isfinite(v) or (v == 0.0 and tok.lstrip().startswith("-")):
        raise ValueError("non-finite or negative-zero JSON number")
    return v


def load_qa_json(data):
    """Strict QA JSON: UTF-8, no duplicate keys, no NaN/Infinity, no -0.0 (ValueError otherwise)."""
    return json.loads(data.decode("utf-8"), object_pairs_hook=_no_dup_keys, parse_constant=_no_constant,
                      parse_float=_strict_float)


def renderer_srt_pin(text):
    m = re.search(r'^EXPECT_SRT12 = "([0-9a-f]{12})"$', text, re.M)
    return m.group(1) if m else None


def gate_problems(args, upload_status):
    """Launch gate problems (exit 5 when non-empty); raises Unsafe on malformed values."""
    missing = []
    if args.blind_review_pass is None:
        missing.append("blind review pass not attested")
    elif not REF_RE.match(args.blind_review_pass):
        raise Unsafe("--blind-review-pass must be a short reference")
    elif REF_NEGATIVE_RE.search(args.blind_review_pass):
        raise Unsafe("--blind-review-pass names a negative or conditional verdict")
    if not args.pages_v52_green:
        missing.append("Pages /v52/ green not attested (hard gate)")
    if args.video_url is None:
        missing.append("video URL missing")
    elif not YOUTU_RE.match(args.video_url):
        missing.append("video URL must be https://youtu.be/<11 chars>")
    if args.code_commit is None:
        missing.append("code commit missing")
    elif not COMMIT_RE.match(args.code_commit):
        missing.append("code commit must be 12-40 lower-case hex")
    elif any(len(os.path.commonprefix([args.code_commit, r])) >= REFUSED_PREFIX for r in REFUSED_COMMITS):
        missing.append("code commit is the branch base, a v5.2 commit or a superseded v5.2.1 commit")
    if upload_status == GATE_LISTEN:
        mp4_12 = RENDER_FILES["v521_demo.mp4"][1][:12]
        if args.owner_listen_signoff != mp4_12:
            missing.append("owner listen sign-off must be %s" % mp4_12)
    elif args.owner_listen_signoff is not None and not SHA12_RE.match(args.owner_listen_signoff):
        raise Unsafe("--owner-listen-signoff must be 12 hex")
    return missing


def _system_alias(d):
    """True for a top-level system symlink such as macOS /tmp -> private/tmp or /var -> private/var."""
    if os.path.dirname(d) != os.sep:
        return False
    try:
        target = os.readlink(d)
    except OSError:
        return False
    name = os.path.basename(d)
    return name in ("tmp", "var") and target in ("private/" + name, "/" + "private/" + name)


def _path_text(path, flag):
    """Absolute, no control/DEL characters, no raw '.'/'..' segments, not the root. Returns it without trailing '/'."""
    if not isinstance(path, str) or not path or any(ord(c) < 0x20 or ord(c) == 0x7f for c in path):
        raise Unsafe("%s: bad path" % flag)
    if not os.path.isabs(path):
        raise Unsafe("%s must be absolute" % flag)
    if any(p in (".", "..") for p in path.split(os.sep)):
        raise Unsafe("%s must not contain '.' or '..' segments" % flag)
    p = path.rstrip(os.sep)
    if not p:
        raise Unsafe("%s must not be the filesystem root" % flag)
    return p


def _check_ancestors(p, flag):
    """Every ancestor directory must exist and be a real directory (no symlink but the macOS /tmp and /var aliases)."""
    chain = []
    d = os.path.dirname(p)
    while True:
        chain.append(d)
        up = os.path.dirname(d)
        if up == d:
            break
        d = up
    for d in reversed(chain):
        try:
            st = os.lstat(d)
        except OSError:
            raise Unsafe("%s: a parent directory does not exist" % flag) from None
        if stat.S_ISLNK(st.st_mode):
            if not _system_alias(d):
                raise Unsafe("%s: refusing a symlinked parent directory" % flag)
        elif not stat.S_ISDIR(st.st_mode):
            raise Unsafe("%s: a parent is not a directory" % flag)


def check_input_dir(path, flag):
    """A real existing directory: strict path text, no symlinked leaf (trailing '/' stripped) or parent."""
    p = _path_text(path, flag)
    _check_ancestors(p, flag)
    try:
        st = os.lstat(p)
    except OSError:
        raise Unsafe("%s must be a real directory" % flag) from None
    if stat.S_ISLNK(st.st_mode) or not stat.S_ISDIR(st.st_mode):
        raise Unsafe("%s must be a real directory" % flag)
    return p


def repo_top(path):
    """Nearest ancestor of a real path holding .git, or None."""
    d = os.path.realpath(path)
    while True:
        if os.path.lexists(os.path.join(d, ".git")):
            return d
        up = os.path.dirname(d)
        if up == d:
            return None
        d = up


def check_out_file(path, root):
    """--out: a new file, absolute, strict path text, no trailing '/', real parent chain, outside every git checkout
    (and outside --repo-root). Returns the path."""
    p = _path_text(path, "--out")
    if p != path:
        raise Unsafe("--out must name a file")
    _check_ancestors(p, "--out")
    parent = os.path.realpath(os.path.dirname(p))
    real = os.path.join(parent, os.path.basename(p))
    rroot = os.path.realpath(root)
    if real == rroot or real.startswith(rroot.rstrip(os.sep) + os.sep) or repo_top(parent) is not None:
        raise Unsafe("--out must lie outside any git checkout")
    if os.path.lexists(p):
        raise Unsafe("--out must not exist")
    return p


def run_preflight(args):
    root = check_input_dir(args.repo_root, "--repo-root")
    rdir = check_input_dir(args.render_dir, "--render-dir")
    if args.out is not None:
        check_out_file(args.out, root)
    checks = []
    for rel, want in sorted(FROZEN_V52.items()):
        _n, got = sha256_file(os.path.join(root, rel))
        _check(checks, "frozen:" + rel, got == want, (got or "missing")[:12])
    draft_bytes = _read_regular(os.path.join(root, DRAFT_PATH), MAX_TEXT)
    _n, draft_sha = sha256_file(os.path.join(root, DRAFT_PATH))
    _check(checks, "draft:sha", draft_sha == DRAFT_SHA, (draft_sha or "missing")[:12])
    if draft_bytes is None:
        _check(checks, "draft:text", False, "unreadable")
        _check(checks, "draft:words", False, "unreadable")
    else:
        text = draft_bytes.decode("utf-8", "replace")
        probs = check_draft_text(text)
        _check(checks, "draft:text", not probs, probs or "ok")
        words = count_words(text)
        _check(checks, "draft:words", words == DRAFT_WORDS and words <= 1500, words)
    cost_bytes = _read_regular(os.path.join(root, COST_PATH), MAX_TEXT)
    _n, cost_sha = sha256_file(os.path.join(root, COST_PATH))
    _check(checks, "cost:sha", cost_sha == COST_SHA, (cost_sha or "missing")[:12])
    try:
        cost = load_qa_json(cost_bytes) if cost_bytes is not None else None
    except (ValueError, RecursionError):
        cost = None
    if draft_bytes is None or cost is None:
        _check(checks, "draft:p0", False, "draft or cost summary unreadable")
    else:
        try:
            probs = check_p0_text(draft_bytes.decode("utf-8", "replace"), cost)
        except (ArithmeticError, RecursionError) as exc:  # cost_facts guards first; never a traceback from main()
            probs = ["cost summary arithmetic failed: %s" % type(exc).__name__]
        _check(checks, "draft:p0", not probs, probs or "ok")
    card_bytes = _read_regular(os.path.join(root, CARD_PATH), MAX_TEXT)
    _n, card_sha = sha256_file(os.path.join(root, CARD_PATH))
    _check(checks, "card:sha", card_sha == CARD_SHA, (card_sha or "missing")[:12])
    if card_bytes is None:
        _check(checks, "card:text", False, "unreadable")
    else:
        probs = check_card_text(card_bytes.decode("utf-8", "replace"))
        _check(checks, "card:text", not probs, probs or "ok")
    rend = _read_regular(os.path.join(root, RENDERER_PATH), MAX_TEXT)
    srt_pin = renderer_srt_pin(rend.decode("utf-8", "replace")) if rend is not None else None
    _check(checks, "renderer:srt_pin", srt_pin == RENDER_FILES["v521_demo.en.srt"][1][:12], srt_pin)
    names = sorted(os.listdir(rdir))
    _check(checks, "render:file_set", names == sorted(RENDER_FILES), names)
    for name, (size, sha) in sorted(RENDER_FILES.items()):
        n, got = sha256_file(os.path.join(rdir, name))
        _check(checks, "render:" + name, n == size and got == sha, [n, (got or "missing")[:12]])
    qa_bytes = _read_regular(os.path.join(rdir, QA_FILE), MAX_QA)
    status = None
    try:
        qa = load_qa_json(qa_bytes) if qa_bytes is not None else None
    except (ValueError, RecursionError):
        qa = None
    if qa is None:
        _check(checks, "render:qa", False, "unreadable")
    else:
        probs, status = check_qa(qa)
        _check(checks, "render:qa", not probs, probs or "ok")
    failed = [c["id"] for c in checks if not c["ok"]]
    missing = gate_problems(args, status)
    if failed:
        rc, verdict = 1, "MACHINE_FAIL"
    elif missing:
        rc, verdict = 5, "HOLD"
    else:
        rc, verdict = 0, "LAUNCH_GO"
    report = {
        "schema": SCHEMA,
        "verdict": verdict,
        "exit_code": rc,
        "counts": {"pass": len(checks) - len(failed), "fail": len(failed)},
        "failed": failed,
        "gates_missing": missing,
        "upload_gate": status,
        "checks": checks,
    }
    return rc, report


def pins():
    return {
        "schema": SCHEMA,
        "frozen_v52": {k: v[:12] for k, v in sorted(FROZEN_V52.items())},
        "draft": {"path": DRAFT_PATH, "sha12": DRAFT_SHA[:12], "words": DRAFT_WORDS},
        "card": {"path": CARD_PATH, "sha12": CARD_SHA[:12]},
        "cost_summary": {"path": COST_PATH, "sha12": COST_SHA[:12]},
        "p0": {"money_rows": MONEY_ROWS, "awards": list(AWARDS), "cost_rows": [list(r) for r in COST_ROWS]},
        "render": {k: {"bytes": v[0], "sha12": v[1][:12]} for k, v in sorted(RENDER_FILES.items())},
        "manifest_sha12": MANIFEST12,
        "superseded": list(SUPERSEDED),
        "refused_commits": list(REFUSED_COMMITS),
    }


def _write_new(path, payload, root):
    """Create --out exclusively without following a symlink (re-validated just before the open)."""
    p = check_out_file(path, root)
    try:
        fd = os.open(p, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o644)
    except OSError as e:
        raise Unsafe("--out could not be created (%s)" % type(e).__name__) from None
    with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(payload)


def build_parser():
    p = argparse.ArgumentParser(prog="v521_launch_preflight.py", description="v5.2.1 launch preflight")
    sub = p.add_subparsers(dest="cmd")
    sub.add_parser("pins")
    q = sub.add_parser("preflight")
    q.add_argument("--repo-root", required=True)
    q.add_argument("--render-dir", required=True)
    q.add_argument("--blind-review-pass")
    q.add_argument("--pages-v52-green", action="store_true")
    q.add_argument("--video-url")
    q.add_argument("--code-commit")
    q.add_argument("--owner-listen-signoff")
    q.add_argument("--out")
    return p


def main(argv=None):
    parser = build_parser()
    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:
        return 2 if exc.code else 0
    try:
        if args.cmd == "pins":
            print(json.dumps(pins(), sort_keys=True))
            return 0
        if args.cmd != "preflight":
            parser.print_usage(sys.stderr)
            return 2
        rc, report = run_preflight(args)
        payload = json.dumps(report, sort_keys=True, indent=1) + "\n"
        if args.out is not None:
            _write_new(args.out, payload, args.repo_root.rstrip(os.sep))
        summary = {k: report[k] for k in ("verdict", "exit_code", "counts", "failed", "gates_missing",
                                          "upload_gate")}
        print(json.dumps(summary, sort_keys=True))
        return rc
    except Unsafe as exc:
        print("UNSAFE: %s" % exc, file=sys.stderr)
        return 2
    except (OSError, ValueError) as exc:
        print("UNSAFE: %s" % type(exc).__name__, file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
