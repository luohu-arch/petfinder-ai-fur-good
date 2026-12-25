#!/usr/bin/env python3
"""Assert writeup/WRITEUP_V5.md stays within budget and cites the verified v5 metrics.

Word count = whitespace-separated tokens (same rule as tests/test_web_v5.mjs).
Usage:  python -B -W error scripts/check_writeup_v5.py
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

WRITEUP = Path(__file__).resolve().parent.parent / "writeup" / "WRITEUP_V5.md"
MAX_WORDS = 1500
REQUIRED = (
    "0.6849", "0.7072", "0.7038", "0.6954", "0.6907", "202,500 B", "197.8 KB", "$0.0689", "per 1,000 MAU",
    "1.49e-08", "English, Bahasa Melayu and Simplified Chinese", "5 posters", "integer sen", "SimHash",
    "C1–C7", "Web Worker", "6c277f7df1ca", "3776db3b2430", "0/5,595", "0/14,993",
    "Live site: https://luohu-arch.github.io/petfinder-ai-fur-good/v5/ (v4.1 classic page at the site root for rollback)",
    "/petfinder-ai-fur-good/v5/", "fa6d00c9670a", "https://www.kaggle.com/code/kaee0088/petfinder-v5-cpu-repro",
    "Demo video (1080p, offline TTS): https://youtu.be/", "1347.6s", "0.00 h GPU", "Python 3.13.18",
    "AdoptionSpeed >= 3", "== 4", "not directly comparable",
    "OOF ECE is 0.0124", "0.0122 listing-only", "0.7496", "0.7350", "prioritization guide", "nested calibration",
    "offline text-to-speech voice", "within 5e-4", "0.0025", "Python 3.9.6 / numpy 2.0.2 / scipy 1.13.1 / scikit-learn 1.6.1",
    "FURGOOD_STRICT_SHA=1",
)
# Built from fragments so this file never contains the literal strings it hunts for.
YOUTUBE = re.compile(r"https://youtu\.be/[A-Za-z0-9_-]{11}")
FORBIDDEN = re.compile("|".join((re.escape("/" + "Users" + "/"), r"@[A-Za-z0-9.-]+\.(com|edu|net)", "xu" + "luohu", r"\bCl" + r"aude\b")), re.I)


def check(path: Path = WRITEUP) -> dict:
    text = path.read_text(encoding="utf-8")
    words = len(re.findall(r"\S+", text))
    missing = [s for s in REQUIRED if s not in text]
    leaks = FORBIDDEN.findall(text)
    assert words <= MAX_WORDS, f"{words} words > {MAX_WORDS}"
    assert not missing, f"missing citations: {missing}"
    assert not leaks, f"forbidden content: {leaks}"
    assert "[[PENDING_" not in text, "pending placeholder left in the write-up"
    assert YOUTUBE.search(text), "missing live YouTube link"
    return {"words": words, "max_words": MAX_WORDS, "required_citations": len(REQUIRED), "pending": 0, "ok": True}


if __name__ == "__main__":
    print(json.dumps(check(), sort_keys=True))
    sys.exit(0)
