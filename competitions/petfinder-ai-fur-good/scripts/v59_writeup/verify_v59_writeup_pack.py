#!/usr/bin/env python3
"""PetFinder v5.9 Kaggle Writeup pack verifier (Item 908). Python 3.9+, stdlib only, offline, text only.

Loads the frozen v5.6 judge kit (scripts/v56_judge_kit.py) read-only: its bytes are read once through an
O_NOFOLLOW descriptor, checked against the pinned size and full SHA-256 and executed from memory (no bytecode is
written). A missing, symlinked, non-regular (FIFO) or changed kit is refused with exit code 2. The kit scanners
are reused unchanged: writeup body and word limit, claim view, timing claims, testimonials, shelter counts, URLs,
PII, byte figures, whole-token facts and train-ID windows.

  --verify      Full pack gate: exact file set, SHA256SUMS seal (4/4), byte hygiene, the writeup and walkthrough
                content gates, and a train-ID scan of every pack file against train.csv when it is available.
  --selftest    In-memory fixture matrix (positive pack plus fail-closed mutations) with a synthetic ID table.
  --word-count  Whitespace and regex word counts of the writeup and the walkthrough (cap 1,500).

Options: --pack-dir <abs dir> (default: this file's directory), --kit <abs file> (default: the repo kit),
--train-csv <abs file> (default: the repo train.csv; skipped with a note when absent and not given).
Output is one deterministic JSON document on stdout. Exit codes: 0 pass, 1 a check failed, 2 refused (bad
command line, unsafe path, changed or missing judge kit, unreadable input; stdout empty, one line on stderr).
"""

import argparse
import hashlib
import json
import os
import re
import stat
import sys
import types

sys.dont_write_bytecode = True

SCHEMA = "petfinder-v59-writeup-pack/1"
REPO = "/Users/luogu/orca/kaggle-ops/competitions/petfinder-ai-fur-good"
KIT_PATH = REPO + "/scripts/v56_judge_kit.py"
KIT_SHA256 = "7b423561714a47cd2d97fbe2b5cf0b240e678f33be35a2d57df5770bbb320faa"
KIT_BYTES = 93716
TRAIN_CSV = REPO + "/data/raw/train.csv"
PAGES_URL = "https://luohu-arch.github.io/petfinder-ai-fur-good/"

WRITEUP = "KAGGLE_WRITEUP_V59_FINAL.md"
WALKTHROUGH = "JUDGE_60S_WALKTHROUGH_V59.md"
TESTS = "test_v59_writeup_pack.py"
VERIFIER = "verify_v59_writeup_pack.py"
SUMS = "SHA256SUMS"
SEALED = tuple(sorted((WALKTHROUGH, WRITEUP, TESTS, VERIFIER)))
PACK_FILES = tuple(sorted(SEALED + (SUMS,)))
DOCS = (WRITEUP, WALKTHROUGH)
FILE_CAP = 256 * 1024
SUMS_CAP = 4096

WORD_CAP = 1500
WORD_TARGET = (1300, 1480)
MAX_COL = 119
REQUIRED_FACTS = ("cef48668f8c1", "52971726325", "0.8713", "0.8929", "3.1040", "0.8731", "no_photo",
                  "no_photo 0.8731", "MP4_HOLD_PENDING_KOKORO", "HOLD_KOKORO_WEIGHTS_MISSING", "75/5",
                  "LIVE_GO V59 cef48668f8c1", "0/20,588", "N=14993", "0.3061", "0.9449", "0.1735", "0.0098",
                  "staged_only=false")
WRITEUP_ONLY_FACTS = ("C-DEM-1", "643cf05f4aff", "4dd9b9043f62", "7b423561714a", "1ec16ddd8acc")
ROUTES = ("/", "/v5/", "/v51/", "/v52/", "/v56/", "/v56_photo_enhancer/", "/v56_portal/", "/v56_share_studio/",
          "/v58_shelter_posters/", "/v59_mondrian_triage/")
VIDEO_MARKERS = (".mp4", ".mov", ".webm", ".mkv", ".m4v", "youtube", "youtu.be", "vimeo", "loom.com",
                 "drive.google", "dropbox")
VIDEO_CLAIMS = ("video is ready", "video is live", "video is complete", "video is done", "video completed",
                "video now available", "watch the video", "watch the demo", "watch our video", "mp4 ready",
                "mp4_ready", "mp4ready", "kokoro_ready")
# The pinned C-DEM-1 baseline token contains the kit's "5/5" testimonial marker. Only that exact whole token
# (no digit or '/' on either side) is masked before the testimonial scan; any other "5/5" is still a finding.
CDEM_TOKEN_RE = re.compile(r"(?<![0-9/])75/5(?![0-9/])")
CDEM_MASK = "c-dem-1 baseline"
REGEX_WORD_RE = re.compile(r"[A-Za-z0-9]+(?:['./,:_\-][A-Za-z0-9]+)*")
AT_SIGN = bytes((64,))
DOUBLE_LT = bytes((60, 60))
HEX = frozenset("0123456789abcdef")


class Refused(Exception):
    """Unsafe path, missing or changed judge kit, or unreadable input: the CLI exits 2."""


# ------------------------------------------------------------------------------------------- safe reads

def _safe_abs(path, what):
    if type(path) is not str or not path or not os.path.isabs(path) or os.path.normpath(path) != path or \
            path.startswith("//") or any(ord(c) < 32 or ord(c) == 127 for c in path):
        raise Refused("%s must be an absolute normalised path" % what)
    part = "/"
    for name in path.split("/")[1:]:
        part = os.path.join(part, name)
        try:
            st = os.lstat(part)
        except OSError:
            raise Refused("%s does not exist" % what) from None
        if stat.S_ISLNK(st.st_mode):
            raise Refused("%s has a symlink component" % what)
    return path


def read_regular(path, cap, what):
    """Bytes of a regular file (at most cap) read through an O_NOFOLLOW, O_NONBLOCK descriptor; the lstat and
    fstat identities must agree, so a symlink, FIFO, device or swapped file is refused."""
    _safe_abs(path, what)
    st = os.lstat(path)
    if not stat.S_ISREG(st.st_mode):
        raise Refused("%s is not a regular file" % what)
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    try:
        fd = os.open(path, flags)
    except OSError:
        raise Refused("%s cannot be opened" % what) from None
    with os.fdopen(fd, "rb") as f:
        fst = os.fstat(f.fileno())
        if not stat.S_ISREG(fst.st_mode) or (fst.st_dev, fst.st_ino) != (st.st_dev, st.st_ino):
            raise Refused("%s changed while opening" % what)
        data = f.read(cap + 1)
    if len(data) > cap:
        raise Refused("%s is larger than %d B" % (what, cap))
    return data


# ------------------------------------------------------------------------------------------- frozen judge kit

def check_kit_bytes(data):
    if type(data) is not bytes or len(data) != KIT_BYTES or hashlib.sha256(data).hexdigest() != KIT_SHA256:
        raise Refused("judge kit does not match its pin %s" % KIT_SHA256[:12])
    return data


def load_kit(path=KIT_PATH):
    """The frozen judge kit module, executed from the pin-checked bytes (no second read, no bytecode)."""
    data = check_kit_bytes(read_regular(path, KIT_BYTES, "judge kit"))
    mod = types.ModuleType("v56_judge_kit")
    mod.__file__ = path
    sys.modules.setdefault("v56_judge_kit", mod)
    exec(compile(data, path, "exec", dont_inherit=True), mod.__dict__)
    return mod


# ------------------------------------------------------------------------------------------- checks

def word_counts(kit, text):
    body = kit.writeup_body(text)
    return {"whitespace": len(body.split()), "regex": len(REGEX_WORD_RE.findall(body))}


def hygiene_findings(name, data):
    out = []
    if not data.isascii():
        out.append("HYGIENE_NON_ASCII: %s" % name)
    if b"\r" in data:
        out.append("HYGIENE_CR: %s" % name)
    if not data.endswith(b"\n") or data.endswith(b"\n\n"):
        out.append("HYGIENE_TRAILING_LF: %s" % name)
    if any(b < 32 and b != 10 for b in data):
        out.append("HYGIENE_CONTROL: %s" % name)
    if max((len(x) for x in data.split(b"\n")), default=0) > MAX_COL:
        out.append("HYGIENE_MAX_COL: %s" % name)
    if AT_SIGN in data:
        out.append("HYGIENE_AT_SIGN: %s" % name)
    if DOUBLE_LT in data:
        out.append("HYGIENE_DOUBLE_LT: %s" % name)
    return out


def id_findings(kit, name, text, ids):
    if ids is None:
        return [], 0
    h = kit.id_hits(text, ids)
    n = max(h["cs"], h["ci"], h["nfkc"])
    return (["TRAIN_ID: %s=%d" % (name, n)] if n else []), n


def doc_findings(kit, name, text, ids=None):
    """Content gate for one Markdown document (writeup or walkthrough), using the frozen kit scanners."""
    out = hygiene_findings(name, text.encode("utf-8"))
    words = word_counts(kit, text)
    cap = min(WORD_CAP, kit.WRITEUP_WORD_LIMIT)
    for k in ("whitespace", "regex"):
        if words[k] > cap:
            out.append("WORD_LIMIT: %s %s %d > %d" % (name, k, words[k], cap))
    body = kit.writeup_body(text)
    view = kit.claim_view(body)
    facts = REQUIRED_FACTS + (WRITEUP_ONLY_FACTS if name == WRITEUP else ())
    out += ["MISSING_FACT: %s %s" % (name, f) for f in facts if not kit.has_token(view, f)]
    out += ["MISSING_LABEL: %s %s" % (name, lab) for lab in kit.LABELS if not kit.has_token(body, lab)]
    out += ["MISSING_ROUTE: %s %s" % (name, r) for r in ROUTES if ("`%s`" % r) not in view]
    if PAGES_URL not in view:
        out.append("MISSING_PAGES_URL: %s" % name)
    out += ["TIMING_CLAIM: %s %s" % (name, c) for c in kit.timing_claims(body)]
    out += ["TESTIMONIAL: %s %s" % (name, t) for t in kit.testimonial_hits(CDEM_TOKEN_RE.sub(CDEM_MASK, view))]
    out += ["SHELTER_COUNT: %s %s" % (name, c) for c in kit.shelter_count_claims(body)]
    out += ["URL: %s %s" % (name, u) for u in kit.url_findings(body, (PAGES_URL,))]
    out += ["PII: %s %s=%d" % (name, k, v) for k, v in sorted(kit.pii_hits(body).items()) if v]
    known, unknown, stale = kit.byte_figures(body)
    out += ["BYTE_FIGURE: %s %s" % (name, b) for b in unknown + stale]
    low = " ".join(view.casefold().split())
    out += ["VIDEO_LINK: %s %s" % (name, m) for m in VIDEO_MARKERS if m in low]
    out += ["VIDEO_CLAIM: %s %s" % (name, m) for m in VIDEO_CLAIMS if m in low]
    out += id_findings(kit, name, text, ids)[0]
    return out


def parse_sums(data):
    rows = {}
    try:
        text = data.decode("ascii")
    except UnicodeDecodeError:
        return None
    if not text.endswith("\n"):
        return None
    lines = text[:-1].split("\n")
    for line in lines:
        h, sep, name = line.partition("  ")
        if not sep or len(h) != 64 or not set(h) <= HEX or name in rows:
            return None
        rows[name] = h
    if [ln.partition("  ")[2] for ln in lines] != sorted(rows):
        return None
    return rows


def verify_pack(kit, pack_dir, ids, id_source):
    findings = []
    _safe_abs(pack_dir, "--pack-dir")
    if not stat.S_ISDIR(os.lstat(pack_dir).st_mode):
        raise Refused("--pack-dir is not a directory")
    names = sorted(os.listdir(pack_dir))
    if names != list(PACK_FILES):
        findings.append("PACK_FILE_SET: %s" % ",".join(names))
    blobs = {}
    for n in PACK_FILES:
        if n in names:
            blobs[n] = read_regular(os.path.join(pack_dir, n), SUMS_CAP if n == SUMS else FILE_CAP, n)
    files = {n: {"bytes": len(b), "sha256": hashlib.sha256(b).hexdigest()} for n, b in sorted(blobs.items())}
    rows = parse_sums(blobs.get(SUMS, b""))
    seal_ok = 0
    if rows is None or sorted(rows) != list(SEALED):
        findings.append("SEAL_FORMAT: %s" % SUMS)
    else:
        for n in SEALED:
            if n in files and files[n]["sha256"] == rows[n]:
                seal_ok += 1
            else:
                findings.append("SEAL_MISMATCH: %s" % n)
    words = {}
    id_total = 0
    for n in PACK_FILES:
        if n not in blobs:
            continue
        data = blobs[n]
        try:
            text = data.decode("utf-8")
        except UnicodeDecodeError:
            findings.append("NOT_UTF8: %s" % n)
            continue
        if n in DOCS:
            findings += doc_findings(kit, n, text, ids)
            wc = word_counts(kit, text)
            wc["cap"] = WORD_CAP
            if n == WRITEUP:
                wc["in_target"] = WORD_TARGET[0] <= wc["whitespace"] <= WORD_TARGET[1]
            words[n] = wc
            id_total += id_findings(kit, n, text, ids)[1]
        else:
            findings += hygiene_findings(n, data)
            f, k = id_findings(kit, n, text, ids)
            findings += f
            id_total += k
    return {
        "schema": SCHEMA,
        "mode": "verify",
        "status": "V59_WRITEUP_PACK_GO" if not findings else "V59_WRITEUP_PACK_HOLD",
        "findings": findings,
        "files": files,
        "seal": {"ok": seal_ok, "total": len(SEALED)},
        "words": words,
        "required_facts": list(REQUIRED_FACTS),
        "labels": list(kit.LABELS),
        "routes": list(ROUTES),
        "pages_url": PAGES_URL,
        "judge_kit": {"bytes": KIT_BYTES, "sha256": KIT_SHA256, "load": "O_NOFOLLOW read once, exec in memory"},
        "train_ids": {"source": id_source, "ids_checked": ids["n"] if ids is not None else 0,
                      "files_scanned": len(blobs) if ids is not None else 0, "hits": id_total},
    }


# ------------------------------------------------------------------------------------------- selftest

def synthetic_ids(n=20588):
    """A train-ID table in the kit's format whose IDs start with 'zq' (no hex train ID can)."""
    cs, ci = {}, {}
    for i in range(n):
        s = "zq" + hashlib.sha256(b"i908-%d" % i).hexdigest()[:(7 if i % 4 else 30)]
        cs.setdefault(len(s), set()).add(s)
        ci.setdefault(len(s), set()).add(s.casefold())
    return {"cs": cs, "ci": ci, "n": sum(len(g) for g in cs.values())}


def _pad_to(kit, text, total):
    need = total - word_counts(kit, text)["whitespace"]
    lines = []
    while need > 0:
        k = min(need, 20)
        lines.append(" ".join(["pad"] * k))
        need -= k
    return text + "\n" + "\n".join(lines) + "\n"


def selftest_cases(kit, base):
    leak = sorted(synthetic_ids()["cs"][9])[0]
    at = chr(64)
    return (
        ("base_pack_passes", base, None),
        ("words_1500_pass", _pad_to(kit, base, 1500), None),
        ("words_1501_fail", _pad_to(kit, base, 1501), "WORD_LIMIT"),
        ("missing_no_photo_0_8731", base.replace("0.8731", "0.87"), "MISSING_FACT"),
        ("removed_mp4_hold", base.replace("MP4_HOLD_PENDING_KOKORO", "MP4_HOLD_LIFTED"), "MISSING_FACT"),
        ("broken_cdem1_75_5", base.replace("75/5", "74/5"), "MISSING_FACT"),
        ("missing_label", base.replace("NEEDS_NATIVE_REVIEW", "NEEDS_REVIEW"), "MISSING_LABEL"),
        ("missing_route", base.replace("`/v52/`", "`v52`"), "MISSING_ROUTE"),
        ("missing_pages_url", base.replace(PAGES_URL, "the site"), "MISSING_PAGES_URL"),
        ("video_link_url", base + "Demo: https://youtu.be/abc\n", "VIDEO_LINK"),
        ("video_file", base + "See demo_v59.mp4 for the tour.\n", "VIDEO_LINK"),
        ("video_done_claim", base + "The demo video is ready.\n", "VIDEO_CLAIM"),
        ("testimonial", base + "A volunteer said it was a lifesaver.\n", "TESTIMONIAL"),
        ("bare_5_of_5", base + "Rescuers rated it 5/5.\n", "TESTIMONIAL"),
        ("timing_claim", base + "Triage of one listing takes 3 seconds.\n", "TIMING_CLAIM"),
        ("spelled_timing", base + "Setup takes about five minutes.\n", "TIMING_CLAIM"),
        ("shelter_count", base + "It is already used by 12 shelters.\n", "SHELTER_COUNT"),
        ("adoption_count", base + "It led to forty adoptions.\n", "SHELTER_COUNT"),
        ("off_list_url", base + "More at https://example.org/x\n", "URL"),
        ("pii_email", base + "Mail rescue" + at + "example.org today.\n", "PII"),
        ("unknown_byte_figure", base + "The page weighs 12,345 B.\n", "BYTE_FIGURE"),
        ("train_id_leak", base + "Listing " + leak + " stays long.\n", "TRAIN_ID"),
        ("train_id_upper", base + "Listing " + leak.upper() + " stays long.\n", "TRAIN_ID"),
        ("non_ascii", base + "Caf\u00e9 note.\n", "HYGIENE_NON_ASCII"),
        ("crlf", base.replace("\n", "\r\n", 1), "HYGIENE_CR"),
        ("long_line", base + "x" * (MAX_COL + 1) + "\n", "HYGIENE_MAX_COL"),
        ("double_lt", base + "a " + chr(60) * 2 + " b\n", "HYGIENE_DOUBLE_LT"),
        ("double_trailing_lf", base + "\n", "HYGIENE_TRAILING_LF"),
    )


def run_selftest(kit, pack_dir):
    base = read_regular(os.path.join(_safe_abs(pack_dir, "--pack-dir"), WRITEUP), FILE_CAP, WRITEUP)
    base = base.decode("ascii")
    ids = synthetic_ids()
    results = []
    for name, text, expect in selftest_cases(kit, base):
        codes = sorted({f.split(":", 1)[0] for f in doc_findings(kit, WRITEUP, text, ids)})
        ok = (not codes) if expect is None else (expect in codes)
        results.append({"case": name, "expect": expect or "GO", "codes": codes, "ok": ok})
    try:
        check_kit_bytes(b"x" + b"\0" * (KIT_BYTES - 1))
        pin = False
    except Refused:
        pin = True
    results.append({"case": "kit_pin_refuses_tampered_bytes", "expect": "REFUSED", "codes": [], "ok": pin})
    passed = sum(1 for r in results if r["ok"])
    digest = hashlib.sha256(json.dumps(results, sort_keys=True).encode("ascii")).hexdigest()
    return {"schema": SCHEMA, "mode": "selftest", "status": "SELFTEST_GO" if passed == len(results) else
            "SELFTEST_HOLD", "passed": passed, "total": len(results), "cases": results, "digest": digest,
            "synthetic_ids": ids["n"]}


def run_word_count(kit, pack_dir):
    _safe_abs(pack_dir, "--pack-dir")
    out = {}
    for n in DOCS:
        text = read_regular(os.path.join(pack_dir, n), FILE_CAP, n).decode("utf-8")
        wc = word_counts(kit, text)
        wc["cap"] = WORD_CAP
        wc["ok"] = wc["whitespace"] <= WORD_CAP and wc["regex"] <= WORD_CAP
        if n == WRITEUP:
            wc["in_target"] = WORD_TARGET[0] <= wc["whitespace"] <= WORD_TARGET[1]
        out[n] = wc
    ok = all(v["ok"] for v in out.values())
    return {"schema": SCHEMA, "mode": "word-count", "status": "WORDS_OK" if ok else "WORDS_OVER_CAP",
            "target": list(WORD_TARGET), "words": out}


# ------------------------------------------------------------------------------------------- CLI

def main(argv=None):
    p = argparse.ArgumentParser(prog=VERIFIER, description="PetFinder v5.9 Kaggle Writeup pack verifier")
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument("--verify", action="store_true")
    g.add_argument("--selftest", action="store_true")
    g.add_argument("--word-count", action="store_true")
    p.add_argument("--pack-dir", default=os.path.dirname(os.path.abspath(__file__)))
    p.add_argument("--kit", default=KIT_PATH)
    p.add_argument("--train-csv", default=None)
    a = p.parse_args(argv)
    try:
        kit = load_kit(a.kit)
        if a.selftest:
            rep = run_selftest(kit, a.pack_dir)
            ok = rep["status"] == "SELFTEST_GO"
        elif a.word_count:
            rep = run_word_count(kit, a.pack_dir)
            ok = rep["status"] == "WORDS_OK"
        else:
            if a.train_csv is not None:
                ids, src = kit.load_train_ids(_safe_abs(a.train_csv, "--train-csv")), "train.csv"
            elif os.path.lexists(TRAIN_CSV):
                ids, src = kit.load_train_ids(_safe_abs(TRAIN_CSV, "train.csv")), "train.csv"
            else:
                ids, src = None, "unavailable"
            rep = verify_pack(kit, a.pack_dir, ids, src)
            ok = rep["status"] == "V59_WRITEUP_PACK_GO"
    except (Refused, OSError) as e:
        sys.stderr.write("error: %s\n" % e)
        return 2
    except Exception as e:  # the kit raises KitError / Unsafe for unsafe or malformed input
        if type(e).__name__ in ("KitError", "Unsafe"):
            sys.stderr.write("error: %s\n" % e)
            return 2
        raise
    sys.stdout.write(json.dumps(rep, sort_keys=True, indent=1) + "\n")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
