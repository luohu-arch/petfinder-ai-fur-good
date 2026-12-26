#!/usr/bin/env python3
"""Assert writeup/WRITEUP_V52.md stays within budget, cites only sealed numbers and keeps its placeholders honest.

Word count = whitespace-separated tokens (same rule as check_writeup_v51.py and tests/test_web_v51.mjs).
Before release only the three explicit placeholders below may remain; each is filled from a real artefact at
release time, never guessed:

* [[PENDING_V52_VIDEO_URL]]   the new narrated YouTube Unlisted link (11-character id).
* [[PENDING_V52_CODE_COMMIT]] the 12-character release commit that contains /v52/ with the Item 418 nit fixes.
* [[PENDING_V52_KEY_COUNT]]   the merged v5.2 string-table key count from the L13 run on the release commit.

Pass --launched to require that none remain and that a YouTube link besides the v5.1 fallback is present.

Fail-closed by design (Item 437 review I-1, I-2, N-2): the only accepted flag is --launched (no prefix
abbreviations, no values, no positional arguments; anything else exits 2); every gate is an explicit check
that also holds under `python -O`; the file is read once through a no-follow, non-blocking descriptor after
rejecting "..", NUL bytes, symlinks (the file or any parent, except the canonical macOS /tmp, /var and /etc
aliases), non-regular files and anything over 262,144 bytes, and it must be strict UTF-8.

Usage:  python -B -W error scripts/check_writeup_v52.py [--launched]
Exit codes: 0 all gates pass, 1 a gate or file check failed, 2 bad command line.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import stat
import sys
from pathlib import Path

WRITEUP = Path(__file__).resolve().parent.parent / "writeup" / "WRITEUP_V52.md"
MAX_WORDS = 1500
MAX_BYTES = 262_144
PRE_RELEASE_PLACEHOLDERS = ("[[PENDING_V52_VIDEO_URL]]", "[[PENDING_V52_CODE_COMMIT]]", "[[PENDING_V52_KEY_COUNT]]")
V51_VIDEO = "https://youtu.be/rQQIAKekwXc"
REQUIRED = (
    # sealed v5.1 numbers reused unchanged by v5.2 (Item 363 / WRITEUP_V51.md at 11b49a27979a)
    "0.7748", "[0.7571, 0.7934]", "0.7573", "[0.7443, 0.7696]", "0.7740 / 0.7434", "2.117x", "2.050x",
    "0.1630", "0.0176", "1.169", "0.0161", "0.0124", "249,087 bytes", "bf84f90a4bc8", "bb04c28c3c21", "5.0e-13",
    "0/5,595", "0/14,993", "0.7072", "0.7038", "0.6954", "AdoptionSpeed >= 3", "AdoptionSpeed == 4",
    "not comparable", "It did not pass", "byte-identical",
    # product / repro
    "English, Bahasa Melayu and Simplified Chinese", "R0–R3", "C1–C7", "L1–L8", "307 breeds", "93.64%",
    "Web Worker", "headless Chrome", "200 ms", "$0.0847", "0 GPU", "integer sen", "SimHash",
    "within 5e-4", "2.5e-3", "threadpoolctl 3.7.0",
    # v5.2 additions (Item 418 / Item 430)
    "https://luohu-arch.github.io/petfinder-ai-fur-good/v52/", "Judge evidence tab", "Twelve rows",
    "Offline copy (opt-in)", "even while offline", "6.65:1", V51_VIDEO,
)
YOUTUBE_PREFIX = "https://youtu.be/"
YOUTUBE = re.compile(r"https://youtu\.be/[A-Za-z0-9_-]{11}(?![A-Za-z0-9_-])")
PENDING = re.compile(r"\[\[PENDING_[A-Z0-9_]+\]\]")
# Built from fragments so this file never contains the literal strings it hunts for. No capturing groups, so
# findall() returns the offending substring itself.
FORBIDDEN = re.compile("|".join((re.escape("/" + "Users" + "/"), re.escape("/" + "home" + "/"),
                                 r"@[A-Za-z0-9.-]+\.(?:com|edu|net|org)", "xu" + "luohu",
                                 r"\bCl" + r"aude\b", r"\bAnth" + r"ropic\b", r"\bGPT-?\d", r"\bGem" + r"ini\b",
                                 r"\bsc" + r"am", r"\bfr" + r"aud", r"\bfa" + r"ke\b", r"\bche" + r"at")), re.I)
# Canonical macOS root aliases (e.g. /var -> private/var); any other symlinked parent is refused.
ROOT_ALIASES = {"/tmp": "/private/tmp", "/var": "/private/var", "/etc": "/private/etc"}


class GateError(ValueError):
    """A writeup gate or file-safety check failed."""


def _check_parents(abs_path: str) -> None:
    parts = Path(abs_path).parts
    for i in range(1, len(parts) - 1):
        parent = os.path.join(*parts[: i + 1])
        st = os.lstat(parent)
        if stat.S_ISLNK(st.st_mode):
            alias = ROOT_ALIASES.get(parent)
            if not (alias and os.path.realpath(parent) == alias):
                raise GateError(f"symlinked parent directory refused: {parent}")
        elif not stat.S_ISDIR(st.st_mode):
            raise GateError(f"parent is not a directory: {parent}")


def read_writeup(path) -> str:
    """Read one regular, non-symlinked, size-capped, strict UTF-8 file; raise GateError otherwise."""
    raw = os.fspath(path)
    if isinstance(raw, bytes):
        raise GateError("bytes paths are not accepted")
    if "\x00" in raw:
        raise GateError("NUL byte in path")
    if ".." in Path(raw).parts:
        raise GateError("'..' path component refused")
    abs_path = os.path.abspath(raw)
    _check_parents(abs_path)
    st = os.lstat(abs_path)
    if stat.S_ISLNK(st.st_mode):
        raise GateError("symlink refused")
    if not stat.S_ISREG(st.st_mode):
        raise GateError("not a regular file")
    if st.st_size > MAX_BYTES:
        raise GateError(f"file too large: {st.st_size} > {MAX_BYTES} bytes")
    fd = os.open(abs_path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0))
    try:
        fst = os.fstat(fd)
        if not stat.S_ISREG(fst.st_mode):
            raise GateError("opened descriptor is not a regular file")
        if (fst.st_dev, fst.st_ino) != (st.st_dev, st.st_ino):
            raise GateError("file changed between check and open")
        chunks, total = [], 0
        while total <= MAX_BYTES:
            chunk = os.read(fd, MAX_BYTES + 1 - total)
            if not chunk:
                break
            chunks.append(chunk)
            total += len(chunk)
    finally:
        os.close(fd)
    if total > MAX_BYTES:
        raise GateError(f"file too large: more than {MAX_BYTES} bytes read")
    try:
        return b"".join(chunks).decode("utf-8", errors="strict")
    except UnicodeDecodeError as e:
        raise GateError(f"not valid UTF-8 at byte {e.start}") from None


def evaluate(text: str, launched: bool = False) -> dict:
    """Run every gate on the text (all scans first, then the first failure raises GateError)."""
    words = len(re.findall(r"\S+", text))
    missing = [s for s in REQUIRED if s not in text]
    leaks = FORBIDDEN.findall(text)
    pending = PENDING.findall(text)
    videos = YOUTUBE.findall(text)
    youtube_refs = text.count(YOUTUBE_PREFIX)
    if words > MAX_WORDS:
        raise GateError(f"{words} words > {MAX_WORDS}")
    if missing:
        raise GateError(f"missing citations: {missing}")
    if leaks:
        raise GateError(f"forbidden content: {leaks}")
    if youtube_refs != len(videos):
        raise GateError(f"malformed YouTube link: {youtube_refs} links, {len(videos)} valid 11-character ids")
    if launched:
        if pending:
            raise GateError(f"pending placeholders left: {pending}")
        if not any(u != V51_VIDEO for u in videos):
            raise GateError("missing the new v5.2 YouTube link")
    else:
        extra = sorted(set(pending) - set(PRE_RELEASE_PLACEHOLDERS))
        if extra:
            raise GateError(f"unexpected placeholders: {extra}")
    return {"words": words, "max_words": MAX_WORDS, "required_citations": len(REQUIRED),
            "pending": sorted(set(pending)), "launched": launched, "ok": True}


def check(path=WRITEUP, launched: bool = False) -> dict:
    return evaluate(read_writeup(path), launched=launched)


def parse_args(argv):
    ap = argparse.ArgumentParser(prog="check_writeup_v52.py", allow_abbrev=False,
                                 description="Release gate for writeup/WRITEUP_V52.md (exit 0 pass, 1 fail, 2 usage).")
    ap.add_argument("--launched", action="store_true",
                    help="release mode: no [[PENDING_*]] placeholders and a new YouTube link are required")
    return ap.parse_args(argv)


def main(argv=None) -> int:
    args = parse_args(sys.argv[1:] if argv is None else argv)
    try:
        report = check(launched=args.launched)
    except (GateError, OSError) as e:
        print(json.dumps({"launched": args.launched, "ok": False, "error": f"{type(e).__name__}: {e}"},
                         sort_keys=True), file=sys.stderr)
        return 1
    print(json.dumps(report, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
