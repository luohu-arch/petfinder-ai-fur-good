"""AI Fur Good v5.3 incremental shelter tools: pure CPU, stdlib only, deterministic, default OFF.

Two tools from the Item 455 v5.3 ranking (priorities 1 and 2). Neither is wired into the v5.2 app, its
bundle or its build: nothing under web/ imports this file, and every public entry point refuses to run
unless the caller passes ``enabled=True`` (the CLI maps that to an explicit ``--enable`` flag). With the
switches off the module only defines functions.

1. Weekly volunteer capacity ticket planner (``plan_weekly_tickets``).
   Input: one row per listing with a model risk score (``risk`` in [0, 1]), an optional numeric ``state``
   code and an optional observed label ``long_wait`` (0/1, only for checking the curve on out-of-fold
   data). The volunteer says how many listings the team can act on per week (``capacity``); the planner
   hands out weekly tickets in risk order and reports which share of long waits each cumulative worklist
   is expected to cover. Listings are referred to only by their 1-based data-row number in the input,
   so no listing ID, rescuer ID, name or free text is read or written. Any other column is refused.
   States named in ``rank_only_states`` (where calibration is known to drift) get rank-only tickets
   with no probability shown.

2. Duplicate-listing recall candidate scorer (``score_duplicates``).
   Input: one free-text ``text`` column. Text is normalised (NFKC, case-folded, punctuation folded to
   spaces, a small fixed Bahasa Melayu -> English pair list so "kucing" and "cat" compare equal), cut into
   character 4-grams, sketched with one-permutation MinHash (32 bins) and indexed with 8 LSH bands of 4
   bins. Candidate pairs are confirmed by the exact 4-gram Jaccard similarity; a pair is flagged when the
   Jaccard is at least ``threshold`` (default 0.70). Output is row-number pairs and scores only; no text
   is echoed. ``injected_copy_benchmark`` measures recall and precision (with a Wilson lower bound) on
   deterministic injected copies, and the pre-registered gate requires precision LB >= 0.9658 and point
   precision >= 0.975 before anything ships.

Hardening (Gate 3): strict JSON (no NaN/Infinity, duplicate keys refused, integers at most 4,300 digits,
float exponents at most 308, nesting at most 64 levels, booleans never accepted as numbers); file reads go
through a no-follow, non-blocking descriptor after refusing "..", control, format, surrogate, private-use,
unassigned and separator characters, symlinked files or parents, non-regular
files and oversize files; output files are created exclusively with O_NOFOLLOW. All regular expressions
are bounded and linear; numeric cells are length-capped before matching.
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
import math
import os
import random
import re
import stat
import unicodedata
from pathlib import Path

SCHEMA_CAPACITY = "furgood-v53-capacity/1"
SCHEMA_DUPES = "furgood-v53-dupes/1"

#: Both v5.3 tools are OFF unless a caller opts in explicitly. Nothing in this table is ever flipped at
#: import time; it documents the defaults and is checked by the tests.
DEFAULT_FLAGS = {"capacity_planner": False, "dup_recall": False}

MAX_INPUT_BYTES = 64 * 1024 * 1024
MAX_ROWS = 200_000
MAX_NUM_CELL = 64
MAX_TEXT_CELL = 65_536
MAX_INT_DIGITS = 4300
MAX_EXP = 308
MAX_JSON_DEPTH = 64
#: Unicode categories never allowed in a path (Item 457 I-1).
FORBIDDEN_PATH_CATEGORIES = frozenset(("Cc", "Cf", "Cs", "Co", "Cn", "Zl", "Zp"))
MAX_CAPACITY = 10_000
MAX_WEEKS = 52
MIN_STATE_ROWS = 500
MAX_BOOTSTRAP = 5000

CAPACITY_COLUMNS = ("risk", "state", "long_wait")
DUPES_COLUMNS = ("text",)

#: Bounded, linear: at most 30 integer digits, 30 fraction digits and a 3-digit exponent.
NUM_RE = re.compile(r"\A[+-]?(?:[0-9]{1,30}(?:\.[0-9]{0,30})?|\.[0-9]{1,30})(?:[eE][+-]?[0-9]{1,3})?\Z")
INT_RE = re.compile(r"\A[0-9]{1,9}\Z")
#: JSON depth scan (linear): next structural character, and the rest of a string literal after its quote.
_JSON_STRUCT_RE = re.compile(r'[\[\]{}"]')
_JSON_STRING_TAIL_RE = re.compile(r'[^"\\]*(?:\\.[^"\\]*)*"', re.S)

#: Canonical macOS root aliases; any other symlinked parent directory is refused.
ROOT_ALIASES = {"/tmp": "/private/tmp", "/var": "/private/var", "/etc": "/private/etc"}

#: Small fixed Bahasa Melayu -> English token pairs (listing vocabulary only).
BM_EN_PAIRS = {
    "kucing": "cat", "anjing": "dog", "comel": "cute", "jantan": "male", "betina": "female",
    "sihat": "healthy", "manja": "affectionate", "vaksin": "vaccinated", "mandul": "neutered",
    "putih": "white", "hitam": "black", "kecil": "small", "besar": "big", "aktif": "active",
}

N_GRAM = 4
OPH_BINS = 32
LSH_BANDS = 8
LSH_ROWS = OPH_BINS // LSH_BANDS
MIN_GRAMS = 8
MAX_BUCKET = 500
DEFAULT_THRESHOLD = 0.70
PRECISION_TARGET = 0.975
PRECISION_LB_GATE = 0.9658
_HASH_KEY = b"furgood-v53-dup"
_EMPTY_BIN = (1 << 64) - 1


class V53Error(ValueError):
    """Input, safety or gate failure in a v5.3 tool."""


class FeatureDisabled(V53Error):
    """A v5.3 tool was called without its explicit opt-in."""


def _require(enabled, name):
    if enabled is not True:
        raise FeatureDisabled(f"v5.3 {name} is off by default; pass enabled=True (CLI: --enable)")


# --------------------------------------------------------------------------------------------- safe file I/O

def check_path(raw) -> str:
    """Validate a user-supplied path string and return its absolute form (no I/O on the file itself)."""
    if not isinstance(raw, str):
        raise V53Error("path must be a str")
    if raw == "":
        raise V53Error("empty path")
    # Item 457 I-1: refuse every control (C0, DEL, C1), format (bidi overrides, zero-width, BOM), surrogate,
    # private-use, unassigned and line/paragraph-separator character, not just ASCII controls. Checking the
    # category first also means a lone surrogate never reaches os.fsencode (no UnicodeEncodeError).
    if any(unicodedata.category(c) in FORBIDDEN_PATH_CATEGORIES for c in raw):
        raise V53Error("control, format, surrogate, private-use, unassigned or separator character in path")
    if ".." in Path(raw).parts:
        raise V53Error("'..' path component refused")
    abs_path = os.path.abspath(raw)
    parts = Path(abs_path).parts
    for i in range(1, len(parts) - 1):
        parent = os.path.join(*parts[: i + 1])
        st = os.lstat(parent)
        if stat.S_ISLNK(st.st_mode):
            alias = ROOT_ALIASES.get(parent)
            if not (alias and os.path.realpath(parent) == alias):
                raise V53Error(f"symlinked parent directory refused: {parent}")
        elif not stat.S_ISDIR(st.st_mode):
            raise V53Error(f"parent is not a directory: {parent}")
    return abs_path


def read_bytes(raw, max_bytes=MAX_INPUT_BYTES) -> bytes:
    """Read one regular, non-symlinked, size-capped file through an O_NOFOLLOW | O_NONBLOCK descriptor."""
    abs_path = check_path(raw)
    st = os.lstat(abs_path)
    if stat.S_ISLNK(st.st_mode):
        raise V53Error("symlink refused")
    if not stat.S_ISREG(st.st_mode):
        raise V53Error("not a regular file")
    if st.st_size > max_bytes:
        raise V53Error(f"file too large: {st.st_size} > {max_bytes} bytes")
    fd = os.open(abs_path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0))
    try:
        fst = os.fstat(fd)
        if not stat.S_ISREG(fst.st_mode):
            raise V53Error("opened descriptor is not a regular file")
        if (fst.st_dev, fst.st_ino) != (st.st_dev, st.st_ino):
            raise V53Error("file changed between check and open")
        chunks, total = [], 0
        while total <= max_bytes:
            chunk = os.read(fd, max_bytes + 1 - total)
            if not chunk:
                break
            chunks.append(chunk)
            total += len(chunk)
    finally:
        os.close(fd)
    if total > max_bytes:
        raise V53Error(f"file too large: more than {max_bytes} bytes read")
    return b"".join(chunks)


def read_text(raw, max_bytes=MAX_INPUT_BYTES) -> str:
    data = read_bytes(raw, max_bytes)
    if data.startswith(b"\xef\xbb\xbf"):
        data = data[3:]
    try:
        return data.decode("utf-8", errors="strict")
    except UnicodeDecodeError as e:
        raise V53Error(f"not valid UTF-8 at byte {e.start}") from None


def write_new_file(raw, text: str) -> int:
    """Create a new file exclusively (never follows or overwrites anything) and write UTF-8 text."""
    abs_path = check_path(raw)
    flags = (os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0))
    fd = os.open(abs_path, flags, 0o644)
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise V53Error("output descriptor is not a regular file")
        data = text.encode("utf-8")
        view = memoryview(data)
        while view:
            n = os.write(fd, view)
            view = view[n:]
    finally:
        os.close(fd)
    return len(data)


# ------------------------------------------------------------------------------------------------ strict JSON

def _parse_int(s: str) -> int:
    digits = s[1:] if s[:1] == "-" else s
    if len(digits) > MAX_INT_DIGITS:
        raise V53Error(f"JSON integer longer than {MAX_INT_DIGITS} digits")
    return int(s)


def _parse_float(s: str) -> float:
    if len(s) > MAX_INT_DIGITS + 32:
        raise V53Error("JSON number too long")
    low = s.lower()
    if "e" in low:
        exp = low.split("e", 1)[1].lstrip("+-").lstrip("0")
        if len(exp) > 3 or (exp and int(exp) > MAX_EXP):
            raise V53Error(f"JSON exponent beyond {MAX_EXP}")
    v = float(s)
    if not math.isfinite(v):
        raise V53Error("non-finite JSON number")
    return v


def _parse_constant(name: str):
    raise V53Error(f"JSON constant {name} refused")


def _no_dupes(pairs):
    out = {}
    for k, v in pairs:
        if k in out:
            raise V53Error(f"duplicate JSON key: {k!r}")
        out[k] = v
    return out


def json_depth_ok(text: str, max_depth: int = MAX_JSON_DEPTH) -> None:
    """Raise V53Error if arrays/objects nest deeper than ``max_depth`` (Item 457 I-2).

    One linear pass: a C-level scan finds the next bracket or quote; each string literal is skipped with an
    anchored, unambiguous pattern, and an unterminated string ends the scan (json.loads then rejects it), so
    no position is ever rescanned. The same cap applies on every Python version, instead of relying on the
    interpreter's recursion limit (which differs between 3.9 and 3.12+).
    """
    depth = 0
    pos = 0
    n = len(text)
    while pos < n:
        m = _JSON_STRUCT_RE.search(text, pos)
        if m is None:
            return
        ch = m.group(0)
        if ch == '"':
            s = _JSON_STRING_TAIL_RE.match(text, m.end())
            if s is None:
                return
            pos = s.end()
            continue
        if ch in "[{":
            depth += 1
            if depth > max_depth:
                raise V53Error(f"JSON nesting deeper than {max_depth}")
        elif depth:
            depth -= 1
        pos = m.end()


def strict_json_loads(text: str):
    """Strict JSON parse. A single leading U+FEFF (BOM) is ignored, the same as ``read_text`` does for files
    (Item 457 N-2), so the file and direct-string paths accept and reject exactly the same documents."""
    if not isinstance(text, str):
        raise V53Error("JSON input must be str")
    if text.startswith("\ufeff"):
        text = text[1:]
    json_depth_ok(text)
    try:
        return json.loads(text, parse_int=_parse_int, parse_float=_parse_float,
                          parse_constant=_parse_constant, object_pairs_hook=_no_dupes)
    except (json.JSONDecodeError, RecursionError) as e:
        raise V53Error(f"invalid JSON: {type(e).__name__}") from None


# ----------------------------------------------------------------------------------------------- row loading

def _rows_from_csv(text: str, allowed):
    reader = csv.reader(io.StringIO(text, newline=""), strict=True)
    try:
        header = next(reader)
    except StopIteration:
        raise V53Error("empty CSV") from None
    except csv.Error as e:
        raise V53Error(f"bad CSV header: {e}") from None
    header = [h.strip() for h in header]
    _check_columns(header, allowed)
    rows = []
    try:
        for rec in reader:
            if not rec or rec == [""]:
                continue
            if len(rec) != len(header):
                raise V53Error(f"data row {len(rows) + 1}: {len(rec)} cells, header has {len(header)}")
            rows.append(dict(zip(header, rec)))
            if len(rows) > MAX_ROWS:
                raise V53Error(f"more than {MAX_ROWS} rows")
    except csv.Error as e:
        raise V53Error(f"bad CSV at data row {len(rows) + 1}: {e}") from None
    return rows


def _rows_from_json(text: str, allowed):
    data = strict_json_loads(text)
    if isinstance(data, dict):
        if set(data) != {"rows"}:
            raise V53Error('JSON object input must be {"rows": [...]}')
        data = data["rows"]
    if not isinstance(data, list):
        raise V53Error("JSON input must be a list of row objects")
    if len(data) > MAX_ROWS:
        raise V53Error(f"more than {MAX_ROWS} rows")
    for i, r in enumerate(data, 1):
        if not isinstance(r, dict):
            raise V53Error(f"data row {i}: not an object")
        _check_columns(list(r), allowed)
    return data


def _check_columns(cols, allowed):
    bad = [c for c in cols if c not in allowed]
    if bad:
        raise V53Error(f"only columns {list(allowed)} are accepted (export without IDs, names or other fields);"
                       f" refused {len(bad)} column(s)")
    if len(set(cols)) != len(cols):
        raise V53Error("duplicate column")


def load_rows(path, fmt, allowed):
    if fmt not in ("csv", "json"):
        raise V53Error("format must be csv or json")
    text = read_text(path)
    return _rows_from_csv(text, allowed) if fmt == "csv" else _rows_from_json(text, allowed)


# ------------------------------------------------------------------------------------ 1. capacity planner

def _num(v, what, row):
    if isinstance(v, bool):
        raise V53Error(f"data row {row}: {what} must be a number, not a boolean")
    if isinstance(v, int):
        f = float(v)
    elif isinstance(v, float):
        f = v
    elif isinstance(v, str):
        s = v.strip()
        if len(s) > MAX_NUM_CELL or not NUM_RE.match(s):
            raise V53Error(f"data row {row}: {what} is not a plain decimal number")
        f = float(s)
    else:
        raise V53Error(f"data row {row}: {what} has an unsupported type")
    if not math.isfinite(f):
        raise V53Error(f"data row {row}: {what} is not finite")
    return f


def _opt_int(v, what, row, lo, hi):
    if v is None or (isinstance(v, str) and v.strip() == ""):
        return None
    if isinstance(v, bool):
        raise V53Error(f"data row {row}: {what} must be an integer, not a boolean")
    if isinstance(v, int):
        n = v
    elif isinstance(v, str) and INT_RE.match(v.strip()):
        n = int(v.strip())
    else:
        raise V53Error(f"data row {row}: {what} must be a whole number")
    if not lo <= n <= hi:
        raise V53Error(f"data row {row}: {what} out of range [{lo}, {hi}]")
    return n


def normalise_capacity_rows(rows):
    out = []
    for i, r in enumerate(rows, 1):
        if "risk" not in r:
            raise V53Error(f"data row {i}: missing risk")
        risk = _num(r["risk"], "risk", i)
        if not 0.0 <= risk <= 1.0:
            raise V53Error(f"data row {i}: risk outside [0, 1]")
        out.append({"row": i, "risk": risk,
                    "state": _opt_int(r.get("state"), "state", i, 0, 999_999_999),
                    "long_wait": _opt_int(r.get("long_wait"), "long_wait", i, 0, 1)})
    if not out:
        raise V53Error("no data rows")
    return out


def _check_int_param(v, name, lo, hi):
    if isinstance(v, bool) or not isinstance(v, int) or not lo <= v <= hi:
        raise V53Error(f"{name} must be an integer in [{lo}, {hi}]")


def capture_share(ranked, k):
    """Observed share of all positives that fall in the first k ranked rows (None if no labels)."""
    pos = sum(1 for r in ranked if r["long_wait"] == 1)
    if pos == 0:
        return None
    return sum(1 for r in ranked[:k] if r["long_wait"] == 1) / pos


def _bootstrap_ci(labels_sorted, frac, n_boot, seed):
    """Row-bootstrap 95% interval of the top-``frac`` capture share. labels_sorted is in risk-rank order."""
    n = len(labels_sorted)
    rng = random.Random(seed)
    vals = []
    for _ in range(n_boot):
        draw = sorted(rng.choices(range(n), k=n))
        k = max(1, int(round(frac * n)))
        pos_all = sum(labels_sorted[j] for j in draw)
        if pos_all == 0:
            continue
        vals.append(sum(labels_sorted[j] for j in draw[:k]) / pos_all)
    if not vals:
        return None
    vals.sort()
    lo = vals[int(0.025 * (len(vals) - 1))]
    hi = vals[int(math.ceil(0.975 * (len(vals) - 1)))]
    return [round(lo, 6), round(hi, 6)]


def _rank(rows):
    return sorted(rows, key=lambda r: (-r["risk"], r["row"]))


def _curve(ranked, points):
    total_risk = sum(r["risk"] for r in ranked) or 1.0
    out, acc, j = [], 0.0, 0
    for k in points:
        while j < k:
            acc += ranked[j]["risk"]
            j += 1
        obs = capture_share(ranked, k)
        out.append({"k": k, "share_of_listings": round(k / len(ranked), 6),
                    "expected_share_of_long_waits": round(acc / total_risk, 6),
                    "observed_share_of_long_waits": None if obs is None else round(obs, 6)})
    return out


def plan_weekly_tickets(rows, capacity, weeks=4, rank_only_states=(), n_boot=1000, seed=20261226,
                        enabled=False):
    """Hand out ``capacity`` tickets per week for ``weeks`` weeks in risk order (default OFF)."""
    _require(enabled, "capacity planner")
    _check_int_param(capacity, "capacity", 1, MAX_CAPACITY)
    _check_int_param(weeks, "weeks", 1, MAX_WEEKS)
    _check_int_param(n_boot, "n_boot", 0, MAX_BOOTSTRAP)
    _check_int_param(seed, "seed", 0, 2**31 - 1)
    rank_only = set()
    for s in rank_only_states:
        _check_int_param(s, "rank_only_states entry", 0, 999_999_999)
        rank_only.add(s)
    norm = normalise_capacity_rows(rows)
    ranked = _rank(norm)
    n = len(ranked)
    tickets = []
    for w in range(1, weeks + 1):
        for slot, r in enumerate(ranked[(w - 1) * capacity: w * capacity], 1):
            t = {"week": w, "slot": slot, "row": r["row"], "rank": (w - 1) * capacity + slot,
                 "actions": ["fix_gaps", "urgent_poster", "campaign_draft"]}
            if r["state"] is not None and r["state"] in rank_only:
                t["rank_only"] = True
            else:
                t["risk"] = round(r["risk"], 4)
            tickets.append(t)
    weekly = sorted({min(w * capacity, n) for w in range(1, weeks + 1)})
    labelled = all(r["long_wait"] is not None for r in ranked)
    any_label = any(r["long_wait"] is not None for r in ranked)
    if any_label and not labelled:
        raise V53Error("long_wait must be given for every row or for none")
    report = {
        "schema": SCHEMA_CAPACITY, "rows": n, "capacity_per_week": capacity, "weeks": weeks,
        "tickets_issued": len(tickets), "tickets": tickets,
        "weekly_curve": _curve(ranked, weekly),
        "fraction_curve": _curve(ranked, sorted({max(1, int(round(f * n))) for f in (0.05, 0.10, 0.20, 0.30, 0.50)})),
        "per_state": {},
        "rank_only_states": sorted(rank_only),
        "notes": [
            "Rows are referred to by their 1-based data-row number in the input file; no IDs are read or written.",
            "expected_share_of_long_waits is model-implied (sum of risk); observed_share needs long_wait labels.",
            f"Per-state curves are shown only for states with at least {MIN_STATE_ROWS} rows.",
            "Tickets in rank_only states show rank only, because calibration is known to shift there.",
        ],
    }
    if labelled:
        labels = [r["long_wait"] for r in ranked]
        report["top20_observed_capture"] = round(capture_share(ranked, max(1, int(round(0.2 * n)))), 6) \
            if sum(labels) else None
        report["top20_capture_ci95_row_bootstrap"] = (
            _bootstrap_ci(labels, 0.2, n_boot, seed) if n_boot and sum(labels) else None)
    states = {}
    for r in ranked:
        if r["state"] is not None:
            states.setdefault(r["state"], []).append(r)
    for s in sorted(states):
        if len(states[s]) >= MIN_STATE_ROWS:
            sub = states[s]
            report["per_state"][str(s)] = {
                "rows": len(sub), "rank_only": s in rank_only,
                "fraction_curve": _curve(sub, sorted({max(1, int(round(f * len(sub)))) for f in (0.10, 0.20, 0.50)}))}
    return report


def tickets_csv(report) -> str:
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(["week", "slot", "rank", "row", "risk", "rank_only"])
    for t in report["tickets"]:
        w.writerow([t["week"], t["slot"], t["rank"], t["row"], t.get("risk", ""), "1" if t.get("rank_only") else "0"])
    return buf.getvalue()


# --------------------------------------------------------------------------------- 2. duplicate recall

def normalise_text(s: str) -> str:
    """NFKC + casefold, punctuation/whitespace folded to single spaces, BM -> EN pair list applied."""
    s = unicodedata.normalize("NFKC", s).casefold()
    tokens, cur = [], []
    for ch in s:
        if ch.isalnum():
            cur.append(ch)
        elif cur:
            tokens.append("".join(cur))
            cur = []
    if cur:
        tokens.append("".join(cur))
    return " ".join(BM_EN_PAIRS.get(t, t) for t in tokens)


def _h64(b: bytes) -> int:
    return int.from_bytes(hashlib.blake2b(b, digest_size=8, key=_HASH_KEY).digest(), "big")


def gram_hashes(norm: str):
    if len(norm) < N_GRAM:
        return frozenset()
    enc = norm.encode("utf-8")
    if len(enc) == len(norm):
        grams = {enc[i:i + N_GRAM] for i in range(len(enc) - N_GRAM + 1)}
    else:
        grams = {norm[i:i + N_GRAM].encode("utf-8") for i in range(len(norm) - N_GRAM + 1)}
    return frozenset(_h64(g) for g in grams)


def oph_sketch(hashes):
    """One-permutation MinHash: minimum hash per bin (bin = h mod OPH_BINS), empty bins densified."""
    bins = [_EMPTY_BIN] * OPH_BINS
    for h in hashes:
        b = h % OPH_BINS
        if h < bins[b]:
            bins[b] = h
    # rotation densification: copy the next non-empty bin to the right, with its offset mixed in
    filled = [i for i in range(OPH_BINS) if bins[i] != _EMPTY_BIN]
    if not filled:
        return tuple(bins)
    out = list(bins)
    for i in range(OPH_BINS):
        if bins[i] == _EMPTY_BIN:
            j = next((f for f in filled if f > i), filled[0])
            out[i] = _h64(bins[j].to_bytes(8, "big") + ((j - i) % OPH_BINS).to_bytes(1, "big"))
    return tuple(out)


def jaccard(a, b) -> float:
    if not a and not b:
        return 0.0
    inter = len(a & b)
    return inter / (len(a) + len(b) - inter)


def _candidates(sketches, eligible):
    pairs, skipped = set(), 0
    for band in range(LSH_BANDS):
        buckets = {}
        lo = band * LSH_ROWS
        for i in eligible:
            key = sketches[i][lo:lo + LSH_ROWS]
            buckets.setdefault(key, []).append(i)
        for members in buckets.values():
            if len(members) < 2:
                continue
            if len(members) > MAX_BUCKET:
                skipped += 1
                continue
            for x in range(len(members)):
                a = members[x]
                for b in members[x + 1:]:
                    pairs.add((a, b) if a < b else (b, a))
    return pairs, skipped


def _check_threshold(threshold):
    if isinstance(threshold, bool) or not isinstance(threshold, (int, float)) or not math.isfinite(threshold) \
            or not 0.5 <= threshold <= 1.0:
        raise V53Error("threshold must be a number in [0.5, 1.0]")


def _prepare_texts(texts):
    out = []
    for i, t in enumerate(texts, 1):
        if not isinstance(t, str):
            raise V53Error(f"data row {i}: text must be a string")
        if len(t) > MAX_TEXT_CELL:
            raise V53Error(f"data row {i}: text longer than {MAX_TEXT_CELL} characters")
        out.append(t)
    return out


def _flag_pairs(texts, threshold):
    gram_sets = [gram_hashes(normalise_text(t)) for t in texts]
    eligible = [i for i, g in enumerate(gram_sets) if len(g) >= MIN_GRAMS]
    sketches = {i: oph_sketch(gram_sets[i]) for i in eligible}
    cands, skipped = _candidates(sketches, eligible)
    flagged = []
    for a, b in sorted(cands):
        j = jaccard(gram_sets[a], gram_sets[b])
        if j >= threshold:
            flagged.append((a, b, j))
    return flagged, len(cands), skipped, len(eligible)


def score_duplicates(rows, threshold=DEFAULT_THRESHOLD, enabled=False):
    """Flag near-duplicate listing texts (default OFF). Output carries row numbers and scores only."""
    _require(enabled, "duplicate recall scorer")
    _check_threshold(threshold)
    texts = _prepare_texts([r.get("text", "") if isinstance(r, dict) else r for r in rows])
    if not texts:
        raise V53Error("no data rows")
    flagged, n_cand, skipped, n_elig = _flag_pairs(texts, threshold)
    return {
        "schema": SCHEMA_DUPES, "rows": len(texts), "eligible_rows": n_elig, "threshold": threshold,
        "candidate_pairs": n_cand, "skipped_buckets": skipped, "flagged_pairs": len(flagged),
        "pairs": [{"row_a": a + 1, "row_b": b + 1, "jaccard": round(j, 6)} for a, b, j in flagged],
        "notes": ["Rows are 1-based data-row numbers; no text or ID is echoed.",
                  f"Texts shorter than {MIN_GRAMS} distinct 4-grams after normalisation are not compared."],
    }


def wilson_lower(successes: int, n: int, z: float = 1.959963984540054) -> float:
    if n <= 0:
        return 0.0
    p = successes / n
    den = 1 + z * z / n
    centre = p + z * z / (2 * n)
    margin = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return (centre - margin) / den


def _typo(text, rng, k):
    chars = list(text)
    letters = "abcdefghijklmnopqrstuvwxyz"
    for _ in range(k):
        idx = [i for i, c in enumerate(chars) if c.isalpha()]
        if not idx:
            break
        i = rng.choice(idx)
        op = rng.randrange(3)
        if op == 0:
            chars[i] = rng.choice([c for c in letters if c != chars[i].lower()])
        elif op == 1:
            del chars[i]
        else:
            chars.insert(i, rng.choice(letters))
    return "".join(chars)


_EN_BM = {v: k for k, v in BM_EN_PAIRS.items()}


def _swap(text, rng, k):
    words = text.split(" ")
    idx = [i for i, w in enumerate(words) if w.lower() in _EN_BM or w.lower() in BM_EN_PAIRS]
    rng.shuffle(idx)
    for i in idx[:k]:
        w = words[i].lower()
        words[i] = _EN_BM.get(w) or BM_EN_PAIRS[w]
    return " ".join(words)


def injected_copy_benchmark(texts, n_copies=2000, seed=42, threshold=DEFAULT_THRESHOLD, n_random_pairs=200_000,
                            groups=None, enabled=False):
    """Inject deterministic edited copies of eligible texts and measure recall per edit kind and precision.

    Positives: each injected copy and its source row. A flagged pair (copy, other) is scored two ways:

    * strict: correct only if ``other`` is the copy's own source (or another copy of that source);
    * cluster: also correct if ``other`` is itself a near-duplicate of the source under the same rule
      (4-gram Jaccard(source, other) >= threshold), i.e. the copy joined its source's existing duplicate
      group. This is the precision the gate uses; the strict figure is always reported next to it.

    Separately, ``n_random_pairs`` random pairs of original rows whose normalised texts differ are checked;
    the gate requires 0 flags there. ``groups`` (optional, one opaque label per text, held in memory only and
    never written to the report) restricts that random set to pairs from different groups, e.g. different
    listers, so one lister's shared boilerplate does not count as a distinct-listing false flag.
    Pairs among the original rows that the scorer flags are reported as unlabelled (real reposts and shared
    shelter boilerplate both land there).
    """
    _require(enabled, "duplicate recall benchmark")
    _check_threshold(threshold)
    _check_int_param(n_copies, "n_copies", 1, 50_000)
    _check_int_param(seed, "seed", 0, 2**31 - 1)
    _check_int_param(n_random_pairs, "n_random_pairs", 0, 2_000_000)
    base = _prepare_texts(list(texts))
    if groups is not None:
        groups = list(groups)
        if len(groups) != len(base):
            raise V53Error("groups must have one label per text")
    base_grams = [gram_hashes(normalise_text(t)) for t in base]
    pool = [i for i, g in enumerate(base_grams) if len(g) >= 40]
    if not pool:
        raise V53Error("no texts long enough to inject copies")
    rng = random.Random(seed)
    kinds = ("typo1", "typo3", "swap2")
    injected, truth = [], {}
    for c in range(n_copies):
        src = pool[rng.randrange(len(pool))]
        kind = kinds[c % 3]
        t = base[src]
        if kind == "typo1":
            t = _typo(t, rng, 1)
        elif kind == "typo3":
            t = _typo(t, rng, 3)
        else:
            t = _swap(t, rng, 2)
        truth[len(base) + c] = (src, kind)
        injected.append(t)
    flagged, n_cand, skipped, _ = _flag_pairs(base + injected, threshold)
    tot = {k: 0 for k in kinds}
    for _, k in truth.values():
        tot[k] += 1
    strict_tp = cluster_tp = fp = orig_pairs = 0
    found = set()
    for a, b, _ in flagged:
        ia, ib = a in truth, b in truth
        if not ia and not ib:
            orig_pairs += 1
            continue
        copy, other = (b, a) if ib else (a, b)
        src = truth[copy][0]
        osrc = truth[other][0] if other in truth else other
        if osrc == src:
            strict_tp += 1
            if other == src:
                found.add(copy)
        elif jaccard(base_grams[src], base_grams[osrc]) >= threshold:
            cluster_tp += 1
        else:
            fp += 1
    hit = {k: 0 for k in kinds}
    for c in found:
        hit[truth[c][1]] += 1
    n_inj = strict_tp + cluster_tp + fp
    precision = (strict_tp + cluster_tp) / n_inj if n_inj else 1.0
    lb = wilson_lower(strict_tp + cluster_tp, n_inj) if n_inj else 0.0
    strict_precision = strict_tp / n_inj if n_inj else 1.0
    recall = {k: round(hit[k] / tot[k], 6) if tot[k] else None for k in kinds}
    macro = sum(hit[k] / tot[k] for k in kinds if tot[k]) / sum(1 for k in kinds if tot[k])
    # truly distinct random pairs among the original rows
    flagged_orig = {(a, b) for a, b, _ in flagged if a < len(base) and b < len(base)}
    rng2 = random.Random(seed + 1)
    checked = flagged_random = 0
    n = len(base)
    attempts = 0
    while checked < n_random_pairs and n > 1 and attempts < 4 * n_random_pairs + 100:
        attempts += 1
        a, b = rng2.randrange(n), rng2.randrange(n)
        if a == b:
            continue
        a, b = (a, b) if a < b else (b, a)
        ga, gb = base_grams[a], base_grams[b]
        if len(ga) < MIN_GRAMS or len(gb) < MIN_GRAMS or ga == gb:
            continue
        if groups is not None and groups[a] == groups[b]:
            continue
        checked += 1
        if (a, b) in flagged_orig:
            flagged_random += 1
    gate_pass = (precision >= PRECISION_TARGET and lb >= PRECISION_LB_GATE and flagged_random == 0
                 and recall["typo1"] is not None and recall["typo1"] >= 0.80)
    return {
        "schema": SCHEMA_DUPES + "+bench", "base_rows": len(base), "copies": n_copies, "seed": seed,
        "threshold": threshold, "candidate_pairs": n_cand, "skipped_buckets": skipped,
        "recall": recall, "macro_recall": round(macro, 6),
        "flagged_involving_copies": n_inj, "strict_true_pairs": strict_tp, "cluster_true_pairs": cluster_tp,
        "false_positive_pairs": fp, "precision": round(precision, 6), "precision_wilson_lb95": round(lb, 6),
        "strict_precision": round(strict_precision, 6),
        "random_distinct_pairs_checked": checked, "random_distinct_pairs_flagged": flagged_random,
        "random_pairs_rule": "different group, different text" if groups is not None else "different text",
        "flagged_original_pairs_unlabelled": orig_pairs,
        "gate": {"precision_target": PRECISION_TARGET, "precision_lb_gate": PRECISION_LB_GATE,
                 "typo1_recall_min": 0.80, "random_distinct_flags_max": 0, "pass": gate_pass},
    }
