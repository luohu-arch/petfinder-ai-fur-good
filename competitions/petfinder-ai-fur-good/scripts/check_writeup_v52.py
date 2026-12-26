#!/usr/bin/env python3
"""Assert writeup/WRITEUP_V52.md stays within budget, cites only sealed numbers and keeps its placeholders honest.

Word count = whitespace-separated tokens (same rule as check_writeup_v51.py and tests/test_web_v51.mjs).
Before release only the three explicit placeholders below may remain; each is filled from a real artefact at
release time, never guessed:

* [[PENDING_V52_VIDEO_URL]]   the new narrated YouTube Unlisted link (11-character id).
* [[PENDING_V52_CODE_COMMIT]] the 12-character release commit that contains /v52/ with the Item 418 nit fixes.
* [[PENDING_V52_KEY_COUNT]]   the merged v5.2 string-table key count from the L13 run on the release commit.

Pass --launched to require that none remain and that a YouTube link besides the v5.1 fallback is present.
Usage:  python -B -W error scripts/check_writeup_v52.py [--launched]
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

WRITEUP = Path(__file__).resolve().parent.parent / "writeup" / "WRITEUP_V52.md"
MAX_WORDS = 1500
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
YOUTUBE = re.compile(r"https://youtu\.be/[A-Za-z0-9_-]{11}")
PENDING = re.compile(r"\[\[PENDING_[A-Z0-9_]+\]\]")
# Built from fragments so this file never contains the literal strings it hunts for.
FORBIDDEN = re.compile("|".join((re.escape("/" + "Users" + "/"), re.escape("/" + "home" + "/"),
                                 r"@[A-Za-z0-9.-]+\.(com|edu|net|org)", "xu" + "luohu",
                                 r"\bCl" + r"aude\b", r"\bAnth" + r"ropic\b", r"\bGPT-?\d", r"\bGem" + r"ini\b",
                                 r"\bsc" + r"am", r"\bfr" + r"aud", r"\bfa" + r"ke\b", r"\bche" + r"at")), re.I)


def check(path: Path = WRITEUP, launched: bool = False) -> dict:
    text = path.read_text(encoding="utf-8")
    words = len(re.findall(r"\S+", text))
    missing = [s for s in REQUIRED if s not in text]
    leaks = FORBIDDEN.findall(text)
    pending = PENDING.findall(text)
    assert words <= MAX_WORDS, f"{words} words > {MAX_WORDS}"
    assert not missing, f"missing citations: {missing}"
    assert not leaks, f"forbidden content: {leaks}"
    if launched:
        assert not pending, f"pending placeholders left: {pending}"
        assert any(u != V51_VIDEO for u in YOUTUBE.findall(text)), "missing the new v5.2 YouTube link"
    else:
        extra = sorted(set(pending) - set(PRE_RELEASE_PLACEHOLDERS))
        assert not extra, f"unexpected placeholders: {extra}"
    return {"words": words, "max_words": MAX_WORDS, "required_citations": len(REQUIRED),
            "pending": sorted(set(pending)), "launched": launched, "ok": True}


if __name__ == "__main__":
    print(json.dumps(check(launched="--launched" in sys.argv[1:]), sort_keys=True))
    sys.exit(0)
