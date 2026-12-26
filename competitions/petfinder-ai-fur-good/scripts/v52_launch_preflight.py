#!/usr/bin/env python3
"""v5.2 four-surface launch coherence preflight and rollback planner (pure stdlib, 0 network, academic entry).

It reads, and never writes, the four public surfaces of the v5.2 launch as they exist on disk, and checks that
they say the same thing:

  Pages /v52/      the 9 web/v52 files pinned at the Item 457 head fb9a08d6fccb, VERSION 5.2, the rollback banner
                   pointing at /v51/ in all three languages, no stale "not deployed" / "judged version stays"
                   wording, 28 offline files, the bundle bf84f90a4bc8 and the 27 /v51/ rollback pins.
  Kaggle notebook  the one canonical notebook is the public v5.1 CPU notebook (Item 473 I-4): it is the only
                   Kaggle code URL in the Writeup and in docs/v52_launch_card.md, and it equals the one on the
                   video's closing card; the local copy parses as strict JSON and names the bundle. The sealed
                   Item 446 v5.2 dataset/notebook were built from the older RC 98bddabe2d60 with the old banner;
                   they are superseded by the `stage` output (Item 473 I-2) and are a hard failure with
                   --publish-kit446-v52-artefacts.
  WRITEUP_V52.md   byte-pinned (97dedcfb770a, line 5 "model bundle bf84f90a4bc8 unchanged since v5.1", Item 473
                   I-3; the superseded e9031e4d5e4d is refused), each of the three placeholders exactly once,
                   header links equal the video closing-card URLs; the filled text must pass the sha-pinned
                   check_writeup_v52.py in launched mode.
  YouTube video    the sealed Item 458 v1.1.0 kit (SHA256SUMS 0c757cf55a38, 29 entries, exact file set, every entry
                   re-hashed), MP4 ecbeb7cb2e03 and its launch_pin_v10.json (all machine gates true).

Two human gates are required and fail closed:
  H0  --owner-audio-signoff must be exactly ecbeb7cb2e03 (the owner listened to that whole MP4).
  H1  --youtube-url must be https://youtu.be/<11 chars> and not a retired v5/v5.1 video id.

Exit codes: 0 launch GO; 1 a machine gate failed; 2 bad command line or unsafe input; 3 H0 missing or invalid;
4 H1 missing or invalid; 5 both H0 and H1 missing or invalid. A machine-gate failure (1) wins over 3/4/5.

  v52_launch_preflight.py pins
  v52_launch_preflight.py preflight --repo-root <competitions/petfinder-ai-fur-good> --item458-kit <kit>
        [--item429-kit <kit>] [--item446-kit <kit>] [--owner-audio-signoff ecbeb7cb2e03]
        [--youtube-url https://youtu.be/<id>] [--code-commit <12-40 hex>] [--key-count 402]
        [--publish-kit446-v52-artefacts] [--out <new.json>] [--filled-writeup-out <new.md>]
  v52_launch_preflight.py stage     --repo-root <competitions/petfinder-ai-fur-good> --out-zip <new.zip>
        [--out <new.json>]
  v52_launch_preflight.py rollback  --repo-root <competitions/petfinder-ai-fur-good> [--out <new.json>]
  v52_launch_preflight.py scan      --train-csv <train.csv> --path <file-or-dir> [--path ...] [--out <new.json>]

The pinned values form the successor pin set of the sealed Item 446 v1.1.0 kit (Item 473 I-1): RC 98bddabe2d60 ->
fb9a08d6fccb, MP4 707a92c7775b -> ecbeb7cb2e03, video kit ace0ea99109b -> Item 458 v1.1.0 0c757cf55a38, Writeup
e9031e4d5e4d -> 97dedcfb770a. The launch commit cannot pin itself; it is passed with --code-commit and must not be
the live v5.1 commit, the superseded RC or a commit of the RC lineage whose Writeup line 5 is still false.

`stage` writes a deterministic launch staging zip (stored, fixed timestamps) of the pinned web/v52 tree, the
bundle, the Writeup and the canonical v5.1 CPU notebook, then re-reads it and checks the /v51/ rollback banner in
three languages and zero preview or stale wording. v5.3 files are never staged (v5.3 stays default-off).

Free text (the Writeup and docs/v52_launch_card.md, which is byte-pinned too) is compared in folded form: NFKC,
%XX escapes decoded, zero-width and bidi characters removed, dash look-alikes folded, lower case. Every Kaggle
reference must be the canonical notebook URL verbatim, the unpublished v5.2 slugs are refused in any spelling, each
superseded value on the card must follow the word "superseded", and the card may not call v5.3 default-on.

Nothing here pushes, deploys, uploads or opens a connection; the rollback command prints a plan for the owner.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import importlib.util
import io
import json
import os
import re
import sys
import types
import unicodedata
import zipfile
from pathlib import Path

sys.dont_write_bytecode = True

_SRC = Path(__file__).resolve().parent.parent / "src" / "launch_guard_io.py"
_spec = importlib.util.spec_from_file_location("furgood_launch_guard_io", _SRC)
gio = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(gio)
Unsafe = gio.Unsafe

SCHEMA = "petfinder-v52-launch-preflight/1"
ROLLBACK_SCHEMA = "petfinder-v52-rollback-plan/2"
SCAN_SCHEMA = "petfinder-v52-leak-scan/1"

# ------------------------------------------------------------------------------------------------------ pins
ITEM457_COMMIT = "fb9a08d6fccb3909b1cc40e46a777d4e6a3bea67"
ITEM458_SUMS = "0c757cf55a383068255b6ace50345f6613a9a3687818d8db95da1fc5d25c7339"
ITEM458_ENTRIES = 29
ITEM458_VERSION = "1.1.0"
ITEM429_SUMS = "ace0ea99109b08601ff060d1d04cedcc07b5070d6c5a44a487a373f17cb949de"
ITEM429_ENTRIES = 26
ITEM446_SUMS = "c788718c98e1c7d82bc99a27870e7ba85346bb3e9134a9de4fbd32cc3457faca"
ITEM446_ENTRIES = 19
MP4_REL = "out/petfinder_v52_v10_coherence_1080p.mp4"
MP4_SHA256 = "ecbeb7cb2e03e684a67c9f430019039901483d74e03f5fc3ef8c1ad6399681a2"
MP4_BYTES = 9_974_660
H0_SIGNOFF = MP4_SHA256[:12]
SUPERSEDED_SIGNOFFS = ("707a92c7775b",)
ROLLBACK_COMMIT = "11b49a27979a6cf1efd2c1dba9defa20dfc0e754"
V51_VIDEO_ID = "rQQIAKekwXc"
RETIRED_VIDEO_IDS = ("rQQIAKekwXc", "d-c_Busf5Fs", "Y35bec1mdpA")
KEY_COUNT = 402
PAGES_BASE = "https://luohu-arch.github.io/petfinder-ai-fur-good"
LIVE_V52 = PAGES_BASE + "/v52/"
LIVE_V51 = PAGES_BASE + "/v51/"
SOURCE_URL = "https://github.com/luohu-arch/petfinder-ai-fur-good"
CPU_NOTEBOOK = "https://www.kaggle.com/code/kaee0088/petfinder-v51-cpu-repro"
PLACEHOLDER_VIDEO = "[[PENDING_V52_VIDEO_URL]]"
PLACEHOLDER_COMMIT = "[[PENDING_V52_CODE_COMMIT]]"
PLACEHOLDER_KEYS = "[[PENDING_V52_KEY_COUNT]]"

#: Item 473 I-1: the zero-contradiction RC lineage. The Item 457 head, then the launch-preflight commits whose
#: Writeup line 5 still said "later commits docs only". The launch commit descends from them and is given with
#: --code-commit (a commit cannot pin its own hash).
RC_LINEAGE = (ITEM457_COMMIT, "7c36f0e1dc9c36eb9a92d86a79a316ab44088b26",
              "f77461eeaa5327ff3a9f7321a9a0d3869c7cbdf0")
#: The superseded Item 446 v1.1.0 pins (pins.py) and outputs; read-only history, never launchable.
ITEM446_RC_COMMIT = "98bddabe2d60ba0664371a75de170c4e6e320dd3"
ITEM429_MP4_SHA256 = "707a92c7775b37759dce47b12f7a5a6b365eb849c99d452e0d47fa43475afbc8"
ITEM446_ZIP_SHA256 = "7e57a97d8253adf41f8c593f9579568198cc4973214315153a090cecaa28a1af"
ITEM446_NOTEBOOK_SHA256 = "561f769fc56566f909d294e457189f7be34091b4b4255a4ae3a76a1e3d458050"
#: No [[PENDING_V52_CODE_COMMIT]] fill may name these: live v5.1, the superseded RC, or the pre-fix lineage.
NON_LAUNCH_COMMITS = (ROLLBACK_COMMIT, ITEM446_RC_COMMIT) + RC_LINEAGE

WRITEUP_REL = "writeup/WRITEUP_V52.md"
#: Item 473 I-3: line 5 reads "(model bundle `bf84f90a4bc8` unchanged since v5.1 `bb04c28c3c21`)".
WRITEUP_SHA256 = "97dedcfb770a03d6becd702c066949cb5db5553c2488b069962c98e4259f3a19"
WRITEUP_WORDS = 1484
#: The fb9a08d6fccb Writeup whose line 5 is false at the launch commit.
SUPERSEDED_WRITEUP_SHA256 = "e9031e4d5e4d5b74e9ada871636d55e19c59bbd99badb2127e917913b12fcb2b"
LINE5_CLAIM = "(model bundle `bf84f90a4bc8` unchanged since v5.1 `bb04c28c3c21`)"
LAUNCH_CARD_REL = "docs/v52_launch_card.md"
#: Item 476 I-1: the launch card bytes (UTF-8 text as read; a BOM is stripped before hashing).
LAUNCH_CARD_SHA256 = "56448072e12e1e5928dcb6909db4791bfd4dbe0ba8fab2aeca13d833ce580f12"
WRITEUP_V51_REL = "writeup/WRITEUP_V51.md"
CHECKER_REL = "scripts/check_writeup_v52.py"
CHECKER_SHA256 = "ecfe5151bedfdaa94a855bef6a3fa5a19f00d4451eff69117b04fa3d0376fcc7"
NOTEBOOK_REL = "notebooks/petfinder_v51_cpu_repro.ipynb"
NOTEBOOK_SHA256 = "c13b2b0bd570b719deda3005c14018ab59564d0e81fedbe70a05406d348fcb40"
BUNDLE_REL = "web/data/model_weights_v51.json"
BUNDLE_SHA256 = "bf84f90a4bc824d05e155852c7420daefa850ff3cb8451462ad149305fd6a06d"
BUNDLE_BYTES = 249_087

#: web/v52 at the Item 457 head fb9a08d6fccb (web-relative path, bytes, sha256).
V52_PINS = (
    ("v52/app_v52.js", 46667, "47e56fafa8acc1c663c35dc78a6dbf2b4aa8af0476545e5099eb3654a3e3762f"),
    ("v52/evidence_v52.js", 7671, "3e56c81a5a3c73cfdd2b020046b0c9a7ac942f77f1057b77cd64edd8360157ad"),
    ("v52/i18n_v52_app.js", 18944, "3fc580cf80e4ffb05e36b649fd4fa0e886f51495b8965d3ab557d64c223e6acc"),
    ("v52/index.html", 21060, "88cb66e2add70575de0a22f80bab461e9b24b2c1a9d0d3a0c72200adbae1b287"),
    ("v52/offline.html", 4766, "fdc17fbfd704a4b1b69d86d2010f0c750c9e21aa75dbff79ac5513e9291e5d9e"),
    ("v52/offline_v52.js", 6881, "b6161d035ec6323d2bc838a43e5c691e278a8fffa3680ab608c9058e206a686d"),
    ("v52/precache_v52.json", 941, "e0a3d666f439db3349e7b06c1f5701cbf3564ec86f1a47294a3edea26a0f06e7"),
    ("v52/styles_v52.css", 2938, "e4d2702f6d077abd4375fdfaaf74f5121d13589b18f2a9b069b27c84c3583dd6"),
    ("v52/sw_v52.js", 1795, "d58f4d32001343b4912a2e026bca42f4b3417ac722cd68490f930698422499df"),
)

#: The 27 byte pins of the live v5.1 deploy (rollback target), web-relative; copied from the Item 446 pins.
V51_PINS = (
    ("index.html", 29175, "e4507f0c02d660e2f275cc86531e2715b5474ee1af931b4b77e99fbdf2ec7de0"),
    ("data/model_weights.json", 157912, "3776db3b243031c0a13760643f04d962824168796914a2af5abed78470df556b"),
    ("data/model_weights_v4_1.json", 157912, "3776db3b243031c0a13760643f04d962824168796914a2af5abed78470df556b"),
    ("data/model_weights_v5.json", 202500, "6c277f7df1cab4df4076f5c7a87d723cf0617b59af6f55f989b06bc5a2a912aa"),
    ("data/model_weights_v51.json", 249087, "bf84f90a4bc824d05e155852c7420daefa850ff3cb8451462ad149305fd6a06d"),
    ("v5/app_v5.js", 29854, "562384ffd325db6e127f67445e007cdd86d8990237a29e144b7607eba5dcddc3"),
    ("v5/canvas_enhancer.js", 26285, "7b496492fe8bc4b4c20c42f4bf94d3756536ae0e52aed70486f85464e66b0651"),
    ("v5/canvas_enhancer_worker.js", 2740, "4a4037c42f384a46731b548ee6a40abada1d132dc3ccf88f3de8a271325c3f1f"),
    ("v5/i18n_v5.js", 36679, "c40ee776ffb84fa0994642ac9ccef07d821134966365effa5f311055559a921a"),
    ("v5/i18n_v5_app.js", 22229, "ed879bdeb5bc5fa789234c0ac20008dd35c3783cb17833f1edc5dfd3205899a9"),
    ("v5/index.html", 15554, "8cd718ed7645a98602db64d97c6076c4c28c6eca46d3e95a02ad04d553e180f9"),
    ("v5/poster_studio.js", 33909, "a9bdc7781da889c355e66fe17e7adcec715420fdbd1219e7d2be6f7e63161c1e"),
    ("v5/py_unicode_tables.js", 8615, "b3240b7355051ded7e559b15035016f007bbda4fac173e44a705a8fe9753d71e"),
    ("v5/rm_campaigns_simhash.js", 20251, "5efabed51bee8a7890981c6fd72c857fbb6d665b7cdbae16c28f1227c3c431bf"),
    ("v5/styles_v5.css", 5810, "ee3890a0a35d4afc6afa667b3d785614016ed1c45618d6438689098f8d91a552"),
    ("v5/v5_engine.js", 30343, "776ae025300edff10313b466148838343960bbb91030e00ebedafd7c55f15aa3"),
    ("v51/app_v51.js", 44855, "05e646e127458edc03458d8e49888cb7210350b3f68c10c80ed6fb5c6f246afd"),
    ("v51/breeds_v51.js", 16484, "df927bd3c8d97b137730cf855507f651a4368366285642ac7ae7bed6f041b615"),
    ("v51/i18n_v51_app.js", 10860, "ecda92ab91a35ae4de7f9e9959654afe080fe170fed45dab7dbb322e23646de5"),
    ("v51/i18n_v51_patch.js", 8638, "77e6f6f9cd9dd4f9780a25ffcbb58d9e2f1d490dde0b8301f66d24f1d405c3fc"),
    ("v51/index.html", 19564, "0b6e26b3aae487d72cda7d834059f4d47b53d98e1dd677f55fb85d78d15c89b7"),
    ("v51/ledger_v51.js", 21257, "69a5762c8e941b872f4f92ff8faa9d963cbfb7db3af78309af8e335c0cb30c11"),
    ("v51/reliability_plot_and_slider.js", 14533, "fb718531c4a7d9358483ab93574ae3c7d3366efb98dd043cffa052912b5d0e86"),
    ("v51/simhash_lsh_v51.js", 30437, "9e52a884ad4c08bde79d23a73072ab9b57f9f20166d00af64c0171d13468d33f"),
    ("v51/styles_v51.css", 3067, "81a9b91d6f94b9c7ccee2ab2dc56c884a44ecb24cd3f1249345a0b27218f8390"),
    ("v51/urgent_rescue_tier.js", 9477, "804f8547b98bbb2c6d596634614b1ffda2ccddc8731719e560b125546f242c9a"),
    ("v51/v51_engine.js", 5611, "7335e5b4186299437be6e2a23ea31031d6b9019e212d372e60fed0a178530a0b"),
)

#: Non-documentation files (competition-relative) changed in 11b49a27979a..HEAD: the v5.2 app and its tests and
#: tools (11b49a27979a..fb9a08d6fccb, from `git diff --name-only`, *.md excluded) and the files this branch adds.
NON_DOC_SINCE_ROLLBACK = (
    "scripts/build_v52_preview.py", "scripts/check_writeup_v52.py", "scripts/v53_shelter_ops.py",
    "scripts/verify_v52_chrome.mjs", "src/v53_shelter_ops.py", "tests/test_check_writeup_v52.py",
    "tests/test_v53_shelter_ops.py", "tests/test_web_v52.mjs",
    "web/v52/app_v52.js", "web/v52/evidence_v52.js", "web/v52/i18n_v52_app.js", "web/v52/index.html",
    "web/v52/offline.html", "web/v52/offline_v52.js", "web/v52/precache_v52.json", "web/v52/styles_v52.css",
    "web/v52/sw_v52.js",
    "scripts/v52_launch_preflight.py", "scripts/v53_adoption_card.py", "src/launch_guard_io.py",
    "src/v53_adoption_card.py", "src/web_v53/adoption_card_v53.js", "tests/fixtures/v53_card_parity.json",
    "tests/test_gate3_v52_launch_v53.py", "tests/test_v52_launch_preflight.py", "tests/test_v53_adoption_card.py",
    "tests/test_web_v53.mjs",
)

#: Item 473 I-1: the successor pin set of the sealed Item 446 v1.1.0 kit, as (name, superseded, current).
SUCCESSOR_PINS = (
    ("rc_commit", ITEM446_RC_COMMIT, ITEM457_COMMIT),
    ("mp4_sha256", ITEM429_MP4_SHA256, MP4_SHA256),
    ("owner_audio_signoff", ITEM429_MP4_SHA256[:12], H0_SIGNOFF),
    ("video_kit_sha256sums", ITEM429_SUMS, ITEM458_SUMS),
    ("writeup_sha256", SUPERSEDED_WRITEUP_SHA256, WRITEUP_SHA256),
)

#: Item 476 I-2: every superseded value the launch card may only name next to the word "superseded" (12 hex).
SUPERSEDED_VALUES = tuple((name, old[:12]) for name, old, _new in SUCCESSOR_PINS) + (
    ("item446_zip_sha256", ITEM446_ZIP_SHA256[:12]), ("item446_notebook_sha256", ITEM446_NOTEBOOK_SHA256[:12]))

#: Item 473 I-2: the launch staging zip (stored, so the bytes are the same on every Python and zlib).
STAGE_SCHEMA = "petfinder-v52-launch-staging/1"
STAGE_PREFIX = "competitions/petfinder-ai-fur-good/"
STAGE_DATE = (1980, 1, 1, 0, 0, 0)
#: The staged zip from the pinned inputs above (same bytes on Python 3.9, 3.12 and 3.13).
STAGE_ZIP_SHA256 = "a2fe02195812563aac4bfa4d39119da724b0f27abe24b852f93229bf565b087a"
STAGE_ZIP_BYTES = 389_961
STAGE_COMMENT = b"petfinder-v52-launch-staging/1 rollback=/v51/ supersedes item446 zip 7e57a97d8253"

# ---------------------------------------------------------------------------------------------- patterns
#: Item 476 I-1: every Kaggle reference (any scheme or none, apex or www host, any path such as /code/ or
#: /datasets/, plus query, fragment and trailing slash), matched on fold_text() output. The match starts at the
#: literal host (a linear search); kaggle_refs() then extends it left to the start of its token (scheme and
#: subdomains), and each reference must equal CPU_NOTEBOOK exactly once edge punctuation is trimmed.
KAGGLE_URL_RE = re.compile(r"kaggle\.com(?:[/?#:][^\s<>()\[\]{}\"'`|\\]{0,200})?")
URL_STOP_CHARS = frozenset("<>()[]{}\"'`|\\")
URL_PREFIX_MAX = 100
KAGGLE_URL_TRAILING = ".,;:!?*_~"
KAGGLE_URL_LEADING = "*_~"
#: Item 476 N-2: matched on fold_text() output (format characters removed, dashes folded to "-").
DOCS_ONLY_RE = re.compile(r"later[\s_-]{0,16}commits?[\s_-]{0,16}"
                          r"(?:(?:are|were|is|was|have[\s_-]{1,16}been|has[\s_-]{1,16}been|been)[\s_-]{1,16})?"
                          r"(?:docs?|documentation)[\s_-]{0,16}only")
#: Item 476 I-1/I-2: Unicode format characters (zero-width space/joiners, bidi controls, soft hyphen, BOM) and
#: the dash look-alikes NFKC leaves alone.
FORMAT_CHARS_RE = re.compile("[\u00ad\u061c\u180e\u200b-\u200f\u202a-\u202e\u2060-\u2064\u2066-\u206f\ufeff]")
DASHES_RE = re.compile("[\u2010-\u2015\u2212\ufe58\ufe63]")
PERCENT_RE = re.compile(r"%[0-9a-fA-F]{2}")
NON_ALNUM_RE = re.compile(r"[^a-z0-9]")
#: Item 476 I-2: a v5.3 "on" statement contradicts "default-off".
DEFAULT_ON_RE = re.compile(r"default[\s_-]{0,4}on(?![a-z])|on[\s_-]{1,4}by[\s_-]{1,4}default"
                           r"|enabled[\s_-]{1,4}by[\s_-]{1,4}default")
#: Item 476 I-2: the word "superseded" must stand at most this many characters before each superseded value.
SUPERSEDED_WINDOW = 48
#: Item 476 N-4: user-visible HTML attribute values (screen readers and tooltips read them).
VISIBLE_ATTR_RE = re.compile(r"(?<![a-z0-9_-])(?:aria-label|aria-description|title|placeholder|alt|value|content)"
                             r"\s{0,4}=\s{0,4}(?:\"([^\"<>]{0,400})\"|'([^'<>]{0,400})')", re.I)
#: All bounded and linear (no nested quantifiers over overlapping classes).
YOUTU_BE_RE = re.compile(r"\Ahttps://youtu\.be/([A-Za-z0-9_-]{11})\Z")
COMMIT_RE = re.compile(r"\A[0-9a-f]{12,40}\Z")
STALE_RE = re.compile(r"not\s{1,4}(?:yet\s{1,4})?deployed|judged\s{1,4}version\s{1,4}stays|reviewed\s{1,4}locally"
                      r"|belum\s{1,4}dilancarkan|尚未部署", re.I)
VERSION_RE = re.compile(r'export const VERSION = "([0-9.]{1,8})";')
BANNER_CALL = 't("v52.preview_banner", { path: "/v51/" })'
BANNER_KEY_RE = re.compile(r'"v52\.preview_banner": "([^"\\\n]{1,200})"')
ROLLBACK_WORDS = ("rollback", "pemulihan", "回退")
#: Item 473 I-2: user-visible "preview" wording in EN/BM/ZH (key names and element ids are not visible text).
PREVIEW_WORD_RE = re.compile(r"preview|pratonton|预览|預覽", re.I)
#: Anywhere in a file (keys and ids never contain these): the old banner phrases in all three languages.
PREVIEW_ANYWHERE_RE = re.compile(r"preview\s{1,4}build|pratonton|预览|預覽", re.I)
I18N_VALUE_RE = re.compile(r'^\s{0,16}"[A-Za-z0-9_.]{1,80}": "((?:[^"\\\n]|\\.){0,2000})",?\s{0,4}$', re.M)
TAG_RE = re.compile(r"<[^<>]{0,8192}>")
#: The Kaggle notebook and dataset slugs Item 446 assumed would go public; this launch links neither (I-4).
NON_CANONICAL_KAGGLE_SLUGS = ("petfinder-v52-cpu-repro", "petfinder-fur-good-v52-src")
#: Item 476 I-1: the same slugs with every separator removed ("petfinder_v52 cpu repro" is caught too).
NON_CANONICAL_KAGGLE_LOOSE = tuple(s.replace("-", "") for s in NON_CANONICAL_KAGGLE_SLUGS)
PIN_RC_RE = re.compile(r'RC_COMMIT = "([0-9a-f]{40})"')
PIN_MP4_RE = re.compile(r'MP4_SHA256 = "([0-9a-f]{64})"')
HEXRUN_B_RE = re.compile(rb"[0-9a-fA-F]{9,}")
# Built from fragments so this file never holds the literal strings it hunts for.
HOME_RE = re.compile(re.escape("/" + "Users" + "/") + "|" + re.escape("/" + "home" + "/") + "|" + re.escape("~" + "/"))
EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]{1,64}@[A-Za-z0-9-]{1,63}(?:\.[A-Za-z0-9-]{1,63}){1,8}")
ALLOWED_EMAIL = "72773552+luohu-arch@users.noreply.github.com"
#: Whole words only, so a term embedded in a longer camelCase identifier is not counted.
IDENTITY_RE = re.compile(r"(?<![A-Za-z0-9])(?:" + "|".join((
    "xu" + "luohu", "fiv" + "err", "up" + "work", "con" + r"tra\.com", "xian" + "yu", "go" + "ofish"))
    + r")(?![A-Za-z0-9])|" + "闲" + "鱼", re.I)
TEXT_SUFFIXES = (".py", ".js", ".mjs", ".json", ".md", ".html", ".css", ".csv", ".txt", ".ipynb", ".srt")

MAX_ZIP_MEMBER = 4 * 1024 * 1024
MAX_TRAIN_BYTES = 64 * 1024 * 1024


# ------------------------------------------------------------------------------------------------- report rows

class Rows:
    def __init__(self):
        self.rows = []

    def add(self, gate, check, ok, detail="", warn=False):
        status = "pass" if ok else ("warn" if warn else "fail")
        self.rows.append({"gate": gate, "check": check, "status": status, "detail": str(detail)})
        return ok

    def failed(self):
        return [r for r in self.rows if r["status"] == "fail"]

    def warnings(self):
        return [r for r in self.rows if r["status"] == "warn"]


def _percent_decode(m):
    ch = chr(int(m.group(0)[1:], 16))
    return ch if ch.isprintable() else m.group(0)


def fold_text(text):
    """Item 476 I-1/I-2/N-2: the comparison form of free text: NFKC, printable %XX escapes decoded (up to 3
    nested levels, so %252D is caught), NFKC again, format characters removed, dash look-alikes folded to "-",
    lower-cased. Linear in the input."""
    t = unicodedata.normalize("NFKC", text)
    for _ in range(3):
        t = PERCENT_RE.sub(_percent_decode, t)
    t = unicodedata.normalize("NFKC", t)
    t = FORMAT_CHARS_RE.sub("", t)
    t = DASHES_RE.sub("-", t)
    return t.lower()


def kaggle_refs(text):
    """Item 476 I-1: every Kaggle reference in the folded text, trailing sentence punctuation trimmed."""
    folded = fold_text(text)
    refs = []
    for m in KAGGLE_URL_RE.finditer(folded):
        start, low = m.start(), max(0, m.start() - URL_PREFIX_MAX)
        while start > low and not folded[start - 1].isspace() and folded[start - 1] not in URL_STOP_CHARS:
            start -= 1
        refs.append(folded[start:m.end()].lstrip(KAGGLE_URL_LEADING).rstrip(KAGGLE_URL_TRAILING))
    return refs


def v52_kaggle_slug_hits(text):
    """Item 476 I-1: the unlinked v5.2 Kaggle slugs, in any case, width, %XX escape or separator spelling."""
    folded = fold_text(text)
    loose = NON_ALNUM_RE.sub("", folded)
    hits = [s for s in NON_CANONICAL_KAGGLE_SLUGS if s in folded]
    hits += [s for s, compact in zip(NON_CANONICAL_KAGGLE_SLUGS, NON_CANONICAL_KAGGLE_LOOSE)
             if compact in loose and s not in hits]
    return hits


def _join(root, rel):
    return os.path.join(root, *rel.split("/"))


def _pin_file(rows, gate, root, rel, size, sha):
    try:
        got, n = gio.sha256_file(_join(root, rel), what=rel)
    except Unsafe as e:
        return rows.add(gate, "pin:" + rel, False, e)
    return rows.add(gate, "pin:" + rel, got == sha and n == size, "%d B %s" % (n, got[:12]))


# ----------------------------------------------------------------------------------------------- human gates

def check_h0(value):
    """Return (ok, detail) for the owner audio sign-off."""
    if value is None:
        return False, "missing: listen to the whole MP4 %s, then pass --owner-audio-signoff %s" % (H0_SIGNOFF, H0_SIGNOFF)
    if value in SUPERSEDED_SIGNOFFS:
        return False, "sign-off %s is for the superseded Item 429 MP4; the launch MP4 is %s" % (value, H0_SIGNOFF)
    if value != H0_SIGNOFF:
        return False, "sign-off does not name the launch MP4 %s" % H0_SIGNOFF
    return True, H0_SIGNOFF


def check_h1(value):
    """Return (ok, detail, video_id) for the owner-supplied YouTube Unlisted URL."""
    if value is None:
        return False, "missing: upload the MP4 as Unlisted, then pass --youtube-url https://youtu.be/<11 chars>", None
    m = YOUTU_BE_RE.match(value)
    if m is None:
        return False, "not of the form https://youtu.be/<11 characters>", None
    vid = m.group(1)
    if vid in RETIRED_VIDEO_IDS:
        return False, "video id %s belongs to a retired v5/v5.1 video" % vid, None
    return True, vid, vid


# ---------------------------------------------------------------------------------------------- surface gates

def gate_video(rows, kit):
    g = "youtube_video"
    for check, ok, detail in gio.verify_sealed_kit(kit, ITEM458_SUMS, ITEM458_ENTRIES, "item458"):
        rows.add(g, check, ok, detail)
    base = gio.check_dir(kit, "item458")
    got, n = gio.sha256_file(_join(base, MP4_REL), what="item458 MP4")
    rows.add(g, "mp4_sha256", got == MP4_SHA256 and n == MP4_BYTES, "%d B %s" % (n, got[:12]))
    pin = gio.loads_strict(gio.read_text(_join(base, "launch_pin_v10.json"), 1 << 20, "launch_pin_v10.json"))
    if not isinstance(pin, dict):
        raise Unsafe("launch_pin_v10.json: not an object")
    mp4 = pin.get("mp4") if isinstance(pin.get("mp4"), dict) else {}
    rows.add(g, "pin_schema", pin.get("schema") == "petfinder-v52-v10-launch-pin/1", pin.get("schema"))
    rows.add(g, "pin_mp4_sha256", mp4.get("sha256") == MP4_SHA256 and mp4.get("sha12") == H0_SIGNOFF,
             mp4.get("sha12"))
    dur = mp4.get("duration_s")
    rows.add(g, "pin_duration_le_175s", gio.is_number(dur) and 0 < dur <= 175.0, dur)
    gates = pin.get("av_gates") if isinstance(pin.get("av_gates"), dict) else {}
    good = [k for k, v in gates.items() if v is True]
    rows.add(g, "pin_av_gates_all_true", len(gates) == 10 and len(good) == 10, "%d/%d" % (len(good), len(gates)))
    ready = pin.get("readiness") if isinstance(pin.get("readiness"), dict) else {}
    rows.add(g, "pin_machine_gates_pass", ready.get("machine_gates_pass") is True, ready.get("machine_gates_pass"))
    bump = pin.get("item446_pin_bump") if isinstance(pin.get("item446_pin_bump"), dict) else {}
    rows.add(g, "pin_owner_audio_signoff_value", bump.get("owner_audio_signoff_value") == H0_SIGNOFF,
             bump.get("owner_audio_signoff_value"))
    urls = pin.get("public_urls_on_closing_card") if isinstance(pin.get("public_urls_on_closing_card"), dict) else {}
    want = {"live_v52": LIVE_V52, "live_v51": LIVE_V51, "source": SOURCE_URL, "cpu_notebook": CPU_NOTEBOOK}
    rows.add(g, "closing_card_urls_pinned", urls == want, ",".join(sorted(urls)))
    return urls


#: web-relative files whose wording is checked (stale launch claims everywhere, visible "preview" in i18n values
#: and HTML text).
WORDING_FILES = ("v52/i18n_v52_app.js", "v52/index.html", "v52/offline.html", "v52/offline_v52.js",
                 "v52/evidence_v52.js", "v52/app_v52.js")


def visible_preview_hits(rel, text):
    """User-visible "preview" wording: i18n string values and HTML text (not keys or ids), plus the old banner
    phrases anywhere in the file."""
    hits = [rel + ":" + m for m in PREVIEW_ANYWHERE_RE.findall(text)]
    if rel.endswith("i18n_v52_app.js"):
        visible = I18N_VALUE_RE.findall(text)
    elif rel.endswith(".html"):
        # Item 476 N-4: text between tags and the visible attribute values (aria-label, title, placeholder, ...).
        visible = [TAG_RE.sub(" ", text)] + [a or b for a, b in VISIBLE_ATTR_RE.findall(text)]
    else:
        return hits
    return hits + [rel + ":" + m for v in visible for m in PREVIEW_WORD_RE.findall(v)]


def wording_rows(rows, g, texts):
    """Rollback banner in 3 languages, 0 stale launch claims, 0 visible preview wording (Item 473 I-2)."""
    banners = BANNER_KEY_RE.findall(texts.get("v52/i18n_v52_app.js", ""))
    ok = len(banners) == 3 and all("{path}" in b for b in banners) and all(
        any(w in b for b in banners) for w in ROLLBACK_WORDS)
    rows.add(g, "banner_rollback_wording_3_languages", ok, "%d banners" % len(banners))
    stale, preview = [], []
    for rel in WORDING_FILES:
        text = texts.get(rel, "")
        stale += [rel + ":" + s for s in STALE_RE.findall(text)]
        preview += visible_preview_hits(rel, text)
    rows.add(g, "no_stale_launch_claims", not stale, ";".join(stale[:4]) or "0")
    rows.add(g, "no_visible_preview_wording", not preview and len(banners) == 3, ";".join(preview[:4]) or "0")


def gate_pages(rows, root):
    g = "pages_v52"
    web = _join(root, "web")
    for rel, size, sha in V52_PINS:
        _pin_file(rows, g, web, rel, size, sha)
    app = gio.read_text(_join(web, "v52/app_v52.js"), 1 << 20, "app_v52.js")
    m = VERSION_RE.search(app)
    rows.add(g, "version_5_2", bool(m) and m.group(1) == "5.2", m.group(1) if m else None)
    rows.add(g, "banner_points_at_v51", BANNER_CALL in app, "/v51/")
    texts = {rel: gio.read_text(_join(web, rel), 1 << 20, rel) for rel in WORDING_FILES}
    wording_rows(rows, g, texts)
    pre = gio.loads_strict(gio.read_text(_join(web, "v52/precache_v52.json"), 1 << 20, "precache_v52.json"))
    files = pre.get("files") if isinstance(pre, dict) else None
    rows.add(g, "offline_files_28", isinstance(files, list) and len(files) == 28 and len(set(files)) == 28,
             len(files) if isinstance(files, list) else None)
    rows.add(g, "offline_bundle_path", isinstance(pre, dict) and pre.get("bundle") == "../data/model_weights_v51.json",
             pre.get("bundle") if isinstance(pre, dict) else None)
    _pin_file(rows, g, root, BUNDLE_REL, BUNDLE_BYTES, BUNDLE_SHA256)
    bad = 0
    for rel, size, sha in V51_PINS:
        try:
            got, n = gio.sha256_file(_join(web, rel), what=rel)
        except Unsafe:
            bad += 1
            continue
        if got != sha or n != size:
            bad += 1
    rows.add(g, "rollback_v51_pins_27", bad == 0, "%d/%d" % (len(V51_PINS) - bad, len(V51_PINS)))


def gate_writeup(rows, root, urls):
    g = "writeup_v52"
    path = _join(root, WRITEUP_REL)
    raw = gio.read_bytes(path, 262_144, "WRITEUP_V52.md")
    digest = hashlib.sha256(raw).hexdigest()
    # Item 473 I-1/I-3: the launch Writeup is byte-pinned again (line 5 fixed); any other bytes fail.
    rows.add(g, "writeup_sha256_pinned", digest == WRITEUP_SHA256,
             digest[:12] if digest == WRITEUP_SHA256 else
             ("%s is the superseded fb9a08d6fccb Writeup (false line 5)" % digest[:12]
              if digest == SUPERSEDED_WRITEUP_SHA256 else "%s != pinned %s" % (digest[:12], WRITEUP_SHA256[:12])))
    try:
        text = raw.decode("utf-8", errors="strict")
    except UnicodeDecodeError:
        raise Unsafe("WRITEUP_V52.md: not UTF-8") from None
    gate_docs_only_claim(rows, root, text)
    lines = text.split("\n")
    rows.add(g, "line5_model_bundle_claim", len(lines) > 4 and LINE5_CLAIM in lines[4],
             "model bundle %s unchanged since v5.1" % BUNDLE_SHA256[:12])
    for ph in (PLACEHOLDER_VIDEO, PLACEHOLDER_COMMIT, PLACEHOLDER_KEYS):
        rows.add(g, "placeholder_once:" + ph, text.count(ph) == 1, text.count(ph))
    header = "\n".join(text.split("\n")[:8])
    rows.add(g, "header_live_v52_matches_video", LIVE_V52 in header and urls.get("live_v52") == LIVE_V52, LIVE_V52)
    rows.add(g, "header_rollback_v51", "`/v51/`" in header and "rollback" in header, "/v51/ rollback")
    owner_repo = SOURCE_URL.split("github.com/", 1)[1]
    rows.add(g, "header_source_matches_video", owner_repo in header and urls.get("source") == SOURCE_URL, owner_repo)
    rows.add(g, "header_notebook_matches_video", CPU_NOTEBOOK in header and urls.get("cpu_notebook") == CPU_NOTEBOOK,
             CPU_NOTEBOOK.rsplit("/", 1)[1])
    rows.add(g, "header_keeps_v51_video", ("https://youtu.be/" + V51_VIDEO_ID) in header, V51_VIDEO_ID)
    rows.add(g, "no_stale_launch_claims", not STALE_RE.search(text), "0")
    return text


def gate_docs_only_claim(rows, root, text):
    """Item 464 I-1: the Writeup must not say "later commits docs only" while code changed after the bundle.

    Pure stdlib (no git): NON_DOC_SINCE_ROLLBACK lists the non-documentation files that changed in
    11b49a27979a..HEAD; any of them present under --repo-root proves the claim false, and the gate fails.
    """
    g = "writeup_v52"
    claim = DOCS_ONLY_RE.search(fold_text(text))
    present = [rel for rel in NON_DOC_SINCE_ROLLBACK if os.path.lexists(_join(root, rel))]
    ok = claim is None or not present
    detail = ("no docs-only claim" if claim is None else
              "line says 'later commits docs only' but %d non-doc files changed in %s..HEAD (e.g. %s); "
              "update WRITEUP_V52.md line 5 in a launch-prep commit" % (len(present), ROLLBACK_COMMIT[:12],
                                                                        ", ".join(present[:3])))
    rows.add(g, "no_false_docs_only_claim", ok, detail)


def load_checker(root):
    """Load check_writeup_v52.py from the exact bytes whose sha256 is pinned (no second open, no .pyc)."""
    raw = gio.read_bytes(_join(root, CHECKER_REL), 1 << 20, "check_writeup_v52.py")
    if hashlib.sha256(raw).hexdigest() != CHECKER_SHA256:
        return None
    mod = types.ModuleType("furgood_check_writeup_v52_pinned")
    mod.__file__ = _join(root, CHECKER_REL)
    code = compile(raw, "check_writeup_v52.py", "exec", dont_inherit=True)
    exec(code, mod.__dict__)  # noqa: S102 - sha-pinned repository file
    return mod


def fill_writeup(text, commit, key_count, video_url):
    return (text.replace(PLACEHOLDER_VIDEO, video_url).replace(PLACEHOLDER_COMMIT, commit)
            .replace(PLACEHOLDER_KEYS, str(key_count)))


def non_launch_hits(commit):
    """Item 473 I-1 / Item 476 N-5: the non-launch commits that commit may name: it is a prefix of one, or
    it shares one's 12-character abbreviation (a longer hash colliding on the first 12 hex digits is ambiguous)."""
    return [c[:12] for c in NON_LAUNCH_COMMITS if c.startswith(commit) or commit.startswith(c[:12])]


def commit_row(rows, commit):
    """Item 473 I-1: the fill must be the reviewed zero-contradiction launch commit, not live v5.1, the
    superseded Item 446 RC or a pre-fix lineage commit whose Writeup line 5 is still false."""
    bad = non_launch_hits(commit)
    return rows.add("writeup_v52", "code_commit_is_launch_commit", not bad,
                    "%s is not a launch commit (%s)" % (commit, ",".join(bad)) if bad else commit)


def gate_filled(rows, root, text, commit, key_count, video_url):
    g = "writeup_v52"
    checker = load_checker(root)
    rows.add(g, "checker_sha256_pinned", checker is not None, CHECKER_SHA256[:12])
    if checker is None:
        return None
    try:
        rep = checker.evaluate(text, launched=False)
        rows.add(g, "checker_pre_release_mode", rep.get("ok") is True, "%d words" % rep.get("words", -1))
    except checker.GateError as e:
        rows.add(g, "checker_pre_release_mode", False, e)
    # Item 476 N-3: a forbidden --code-commit fails at once (exit 1), even before H1 is given.
    if commit is not None and not commit_row(rows, commit):
        return None
    if video_url is None:
        rows.add(g, "checker_launched_mode", False, "needs H1 YouTube URL", warn=True)
        return None
    # Item 464 N-4: no default commit; the filled Writeup must name the pushed launch HEAD.
    if not rows.add(g, "code_commit_given", commit is not None,
                    commit if commit is not None else "pass --code-commit <pushed launch HEAD>"):
        return None
    filled = fill_writeup(text, commit, key_count, video_url)
    try:
        rep = checker.evaluate(filled, launched=True)
        rows.add(g, "checker_launched_mode", rep.get("ok") is True, "%d words" % rep.get("words", -1))
    except checker.GateError as e:
        rows.add(g, "checker_launched_mode", False, e)
        return None
    rows.add(g, "filled_video_link_once", filled.count(video_url) == 1, video_url)
    return filled


def writeup_notebook_urls(text):
    """Every Kaggle reference in the Writeup header (first 8 lines), in order (Item 476 I-1 matching)."""
    return kaggle_refs("\n".join(text.split("\n")[:8]))


def gate_kaggle(rows, root, kit446, publish_446, text, urls):
    g = "kaggle_notebook"
    # Item 464 I-3: computed from both surfaces, never assumed.
    found = writeup_notebook_urls(text)
    card = urls.get("cpu_notebook")
    agree = found == [CPU_NOTEBOOK] and card == CPU_NOTEBOOK
    rows.add(g, "writeup_and_video_notebook_agree", agree,
             "writeup=%s card=%s" % (",".join(u.rsplit("/", 1)[1] for u in found) or "none",
                                     card.rsplit("/", 1)[1] if isinstance(card, str) else None))
    # Item 473 I-4: one canonical notebook across the Writeup (whole text) and the launch card; no v5.2
    # notebook or dataset is linked or announced for this launch.
    card_text = gio.read_text(_join(root, LAUNCH_CARD_REL), 262_144, "v52_launch_card.md")
    # Item 476 I-1: every Kaggle reference (any case, width, scheme, host, path, query, fragment or trailing
    # slash) must be the canonical URL verbatim, and no v5.2 slug may appear in either text in any spelling.
    for name, body in (("writeup", text), ("launch_card", card_text)):
        refs = kaggle_refs(body)
        off = sorted({u for u in refs if u != CPU_NOTEBOOK})
        rows.add(g, "single_canonical_notebook:" + name, bool(refs) and not off,
                 ("non-canonical: " + " ".join(u[:120] for u in off[:3])) if off else
                 ("%d x %s" % (len(refs), CPU_NOTEBOOK.rsplit("/", 1)[1]) if refs else "none"))
    for check, body in (("writeup_names_no_v52_kaggle_artefact", text),
                        ("launch_card_names_no_v52_kaggle_artefact", card_text)):
        hits = v52_kaggle_slug_hits(body)
        rows.add(g, check, not hits, ",".join(hits) or "0")
    gate_launch_card(rows, card_text)
    raw = gio.read_bytes(_join(root, NOTEBOOK_REL), 4 << 20, "v5.1 CPU notebook")
    rows.add(g, "local_notebook_sha256", hashlib.sha256(raw).hexdigest() == NOTEBOOK_SHA256,
             hashlib.sha256(raw).hexdigest()[:12])
    try:
        nb = gio.loads_strict(raw.decode("utf-8", errors="strict"), allow_text_whitespace=True)
    except UnicodeDecodeError:
        raise Unsafe("notebook: not UTF-8") from None
    cells = nb.get("cells") if isinstance(nb, dict) else None
    rows.add(g, "notebook_strict_json_cells", isinstance(cells, list) and len(cells) > 0,
             len(cells) if isinstance(cells, list) else None)
    rows.add(g, "notebook_names_bundle", BUNDLE_SHA256[:12].encode() in raw, BUNDLE_SHA256[:12])
    if kit446 is None:
        return
    for check, ok, detail in gio.verify_sealed_kit(kit446, ITEM446_SUMS, ITEM446_ENTRIES, "item446"):
        rows.add(g, check, ok, detail)
    base = gio.check_dir(kit446, "item446")
    pins = gio.read_text(_join(base, "pins.py"), 1 << 20, "item446 pins.py")
    rc = PIN_RC_RE.search(pins)
    mp4 = PIN_MP4_RE.search(pins)
    stale = []
    if not rc or rc.group(1) != ITEM457_COMMIT:
        stale.append("RC %s != %s" % (rc.group(1)[:12] if rc else None, ITEM457_COMMIT[:12]))
    if not mp4 or mp4.group(1) != MP4_SHA256:
        stale.append("MP4 %s != %s" % (mp4.group(1)[:12] if mp4 else None, H0_SIGNOFF))
    zbytes = gio.read_bytes(_join(base, "out/petfinder-fur-good-v52-src.zip"), 64 << 20, "item446 zip")
    member = "competitions/petfinder-ai-fur-good/web/v52/i18n_v52_app.js"
    with zipfile.ZipFile(io.BytesIO(zbytes)) as zf:
        try:
            info = zf.getinfo(member)
        except KeyError:
            info = None
        if info is None:
            stale.append("zip lacks web/v52/i18n_v52_app.js")
        elif info.file_size > MAX_ZIP_MEMBER or info.compress_size > MAX_ZIP_MEMBER:
            stale.append("zip web/v52/i18n_v52_app.js larger than %d bytes" % MAX_ZIP_MEMBER)
        else:
            data = zf.read(info)
            if hashlib.sha256(data).hexdigest() != dict((r, s) for r, _, s in V52_PINS)["v52/i18n_v52_app.js"]:
                stale.append("zip web/v52 differs from fb9a08d6fccb")
            if STALE_RE.search(data.decode("utf-8", errors="replace")):
                stale.append("zip banner has stale wording")
    rows.add(g, "item446_v52_artefacts_current", not stale,
             "; ".join(stale) + ("" if publish_446 else " (superseded by the `stage` launch zip; never publish "
                                 "the Item 446 v5.2 dataset/notebook)") if stale else "current",
             warn=not publish_446)


def gate_launch_card(rows, card):
    """Item 473 I-1/I-4: docs/v52_launch_card.md names every current successor pin, marks every superseded value
    as superseded, and names the single canonical notebook."""
    g = "launch_card"
    # Item 476 I-1: the card is byte-pinned too, so any later edit is a reviewed pin bump.
    digest = hashlib.sha256(card.encode("utf-8")).hexdigest()
    rows.add(g, "launch_card_sha256_pinned", digest == LAUNCH_CARD_SHA256,
             digest[:12] if digest == LAUNCH_CARD_SHA256 else
             "%s != pinned %s" % (digest[:12], LAUNCH_CARD_SHA256[:12]))
    folded = fold_text(card)
    missing = [name for name, _old, new in SUCCESSOR_PINS if new[:12] not in folded]
    rows.add(g, "names_current_successor_pins", not missing, ",".join(missing) or "%d/%d" % (
        len(SUCCESSOR_PINS), len(SUCCESSOR_PINS)))
    # Item 476 I-2: case/width-folded, the Item 446 outputs included, and "superseded" must precede each
    # occurrence (within SUPERSEDED_WINDOW characters, line breaks read as spaces).
    flat = folded.replace("\n", " ")
    unmarked = []
    for name, old in SUPERSEDED_VALUES:
        start = flat.find(old)
        while start != -1:
            if "superseded" not in flat[max(0, start - SUPERSEDED_WINDOW):start]:
                unmarked.append(name)
            start = flat.find(old, start + 1)
    rows.add(g, "superseded_values_marked", not unmarked, ",".join(sorted(set(unmarked))) or "0")
    rows.add(g, "names_rc_lineage", all(c[:12] in folded for c in RC_LINEAGE),
             ",".join(c[:7] for c in RC_LINEAGE))
    on = DEFAULT_ON_RE.search(folded)
    rows.add(g, "v53_default_off", "default-off" in folded and on is None,
             "v5.3 default-off" if on is None else "contradicted by '%s'" % on.group(0))


def gate_sealed(rows, kit, sums, entries, what):
    for check, ok, detail in gio.verify_sealed_kit(kit, sums, entries, what):
        rows.add("sealed_inputs", check, ok, detail)


# ------------------------------------------------------------------------------------------------- commands

def pins_report():
    return {"schema": SCHEMA, "item457_commit": ITEM457_COMMIT, "item458_kit_version": ITEM458_VERSION,
            "item458_sha256sums": ITEM458_SUMS, "item458_entries": ITEM458_ENTRIES,
            "item429_sha256sums": ITEM429_SUMS, "item446_sha256sums": ITEM446_SUMS,
            "mp4": {"rel": MP4_REL, "sha256": MP4_SHA256, "bytes": MP4_BYTES},
            "h0_owner_audio_signoff": H0_SIGNOFF, "retired_video_ids": list(RETIRED_VIDEO_IDS),
            "rollback_commit": ROLLBACK_COMMIT, "key_count": KEY_COUNT,
            "writeup_sha256": WRITEUP_SHA256, "checker_sha256": CHECKER_SHA256, "bundle_sha256": BUNDLE_SHA256,
            "v52_pins": [list(p) for p in V52_PINS], "v51_rollback_pins": len(V51_PINS),
            "urls": {"live_v52": LIVE_V52, "live_v51": LIVE_V51, "source": SOURCE_URL,
                     "cpu_notebook": CPU_NOTEBOOK},
            "writeup_words": WRITEUP_WORDS, "line5_claim": LINE5_CLAIM,
            "rc_lineage": list(RC_LINEAGE), "launch_commit": "given with --code-commit (descends from rc_lineage)",
            "non_launch_commits": list(NON_LAUNCH_COMMITS),
            "successor_pins": {name: {"superseded": old, "current": new} for name, old, new in SUCCESSOR_PINS},
            "superseded_item446_outputs": {"zip_sha256": ITEM446_ZIP_SHA256,
                                           "notebook_sha256": ITEM446_NOTEBOOK_SHA256, "replaced_by": "stage"},
            "stage_zip": {"sha256": STAGE_ZIP_SHA256, "bytes": STAGE_ZIP_BYTES},
            "canonical_notebook": CPU_NOTEBOOK, "v53": "default-off; never staged, linked or mentioned"}


# ------------------------------------------------------------------------------------------------ staging

def stage_members(rows, root):
    """The pinned launch files as (archive name, bytes); a pin mismatch is a failed row and stops staging."""
    g = "stage_inputs"
    wanted = [("web/" + rel, size, sha) for rel, size, sha in V52_PINS]
    wanted += [(BUNDLE_REL, BUNDLE_BYTES, BUNDLE_SHA256), (WRITEUP_REL, None, WRITEUP_SHA256),
               (NOTEBOOK_REL, None, NOTEBOOK_SHA256)]
    members = []
    for rel, size, sha in sorted(wanted):
        data = gio.read_bytes(_join(root, rel), 4 << 20, rel)
        got = hashlib.sha256(data).hexdigest()
        ok = got == sha and (size is None or len(data) == size)
        rows.add(g, "pin:" + rel, ok, "%d B %s" % (len(data), got[:12]))
        members.append((STAGE_PREFIX + rel, data))
    return members


def build_stage_zip(members):
    """Deterministic: sorted names, stored entries, fixed time, Unix 0644 mode, fixed comment."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_STORED) as zf:
        for name, data in sorted(members):
            info = zipfile.ZipInfo(name, date_time=STAGE_DATE)
            info.compress_type = zipfile.ZIP_STORED
            info.create_system = 3
            info.external_attr = 0o100644 << 16
            zf.writestr(info, data)
        zf.comment = STAGE_COMMENT
    return buf.getvalue()


def verify_stage_zip(rows, blob):
    """Re-read the staged zip: rollback banner, 0 stale or visible preview wording, no v5.3 files, exact set."""
    g = "stage_output"
    with zipfile.ZipFile(io.BytesIO(blob)) as zf:
        infos = zf.infolist()
        names = [i.filename for i in infos]
        want = sorted([STAGE_PREFIX + "web/" + r for r, _, _ in V52_PINS]
                      + [STAGE_PREFIX + r for r in (BUNDLE_REL, WRITEUP_REL, NOTEBOOK_REL)])
        rows.add(g, "exact_member_set", names == want, "%d members" % len(names))
        rows.add(g, "no_v53_files", not any("v53" in n for n in names), "v5.3 default-off")
        texts = {}
        for info in infos:
            if info.file_size > MAX_ZIP_MEMBER:
                raise Unsafe("staged member larger than %d bytes" % MAX_ZIP_MEMBER)
            rel = info.filename[len(STAGE_PREFIX):]
            if rel.startswith("web/") and rel[4:] in WORDING_FILES:
                texts[rel[4:]] = zf.read(info).decode("utf-8", errors="strict")
        wording_rows(rows, g, texts)
        rows.add(g, "banner_call_points_at_v51", BANNER_CALL in texts.get("v52/app_v52.js", ""), "/v51/")
        rows.add(g, "zip_comment", zf.comment == STAGE_COMMENT, zf.comment.decode("ascii", errors="replace"))
    digest = hashlib.sha256(blob).hexdigest()
    rows.add(g, "zip_sha256_pinned", digest == STAGE_ZIP_SHA256 and len(blob) == STAGE_ZIP_BYTES,
             "%d B %s" % (len(blob), digest[:12]))
    rows.add(g, "supersedes_item446_zip", digest != ITEM446_ZIP_SHA256, "%s replaces %s" % (
        digest[:12], ITEM446_ZIP_SHA256[:12]))
    return digest


def run_stage(a):
    rows = Rows()
    root = gio.check_dir(a.repo_root, "--repo-root")
    members = stage_members(rows, root)
    blob = None
    if not rows.failed():
        blob = build_stage_zip(members)
        digest = verify_stage_zip(rows, blob)
    code = 1 if rows.failed() else 0
    report = {"schema": STAGE_SCHEMA, "verdict": "STAGE_READY" if code == 0 else "STAGE_REFUSED",
              "exit_code": code, "zip": None,
              "supersedes": {"item446_zip_sha256": ITEM446_ZIP_SHA256,
                             "item446_notebook_sha256": ITEM446_NOTEBOOK_SHA256},
              "canonical_notebook": CPU_NOTEBOOK, "rollback_banner_path": "/v51/",
              "members": [{"name": n, "bytes": len(d), "sha256": hashlib.sha256(d).hexdigest()}
                          for n, d in sorted(members)],
              "rows": rows.rows}
    if code == 0:
        report["zip"] = {"name": os.path.basename(a.out_zip), "bytes": len(blob), "sha256": digest}
    return code, report, (blob if code == 0 else None)


def run_preflight(a):
    rows = Rows()
    root = gio.check_dir(a.repo_root, "--repo-root")
    if a.item429_kit:
        gate_sealed(rows, a.item429_kit, ITEM429_SUMS, ITEM429_ENTRIES, "item429")
    urls = gate_video(rows, a.item458_kit)
    gate_pages(rows, root)
    text = gate_writeup(rows, root, urls)
    gate_kaggle(rows, root, a.item446_kit, a.publish_kit446_v52_artefacts, text, urls)
    h0_ok, h0_detail = check_h0(a.owner_audio_signoff)
    h1_ok, h1_detail, _vid = check_h1(a.youtube_url)
    filled = gate_filled(rows, root, text, a.code_commit, a.key_count, a.youtube_url if h1_ok else None)
    failed = rows.failed()
    code = 1 if failed else (0 if h0_ok and h1_ok else (3 if h1_ok else (4 if h0_ok else 5)))
    verdict = {0: "LAUNCH_GO", 1: "NO_GO_MACHINE_GATE", 3: "HOLD_H0_AUDIO_SIGNOFF", 4: "HOLD_H1_YOUTUBE_URL",
               5: "HOLD_H0_AND_H1"}[code]
    report = {"schema": SCHEMA, "verdict": verdict, "exit_code": code,
              "pins": {"item457_commit": ITEM457_COMMIT[:12], "item458_sums": ITEM458_SUMS[:12],
                       "mp4": H0_SIGNOFF, "code_commit_fill": a.code_commit, "key_count_fill": a.key_count},
              "human_gates": {"H0_owner_audio_signoff": {"ok": h0_ok, "detail": h0_detail},
                              "H1_youtube_url": {"ok": h1_ok, "detail": h1_detail}},
              "counts": {"pass": sum(r["status"] == "pass" for r in rows.rows), "fail": len(failed),
                         "warn": len(rows.warnings())},
              "launch_order": ["L-1 push the launch commit; /v52/ must return HTTP 200 first",
                               "L-2 publish nothing on YouTube or the Media Gallery before L-1 is live",
                               "L-3 YouTube Unlisted upload of MP4 %s (H1)" % H0_SIGNOFF,
                               "L-4 paste the filled WRITEUP_V52 and swap the Media Gallery video",
                               "L-5 Kaggle: no change; %s stays the one canonical notebook (no v5.2 notebook "
                               "or dataset is linked)" % CPU_NOTEBOOK,
                               "L-6 post-launch leak scan of the live pages and the Writeup"],
              "rows": rows.rows}
    return code, report, filled


def run_rollback(a):
    rows = Rows()
    root = gio.check_dir(a.repo_root, "--repo-root")
    web = _join(root, "web")
    for rel, size, sha in V51_PINS:
        _pin_file(rows, "rollback_target", web, rel, size, sha)
    try:
        gio.read_bytes(_join(root, WRITEUP_V51_REL), 262_144, "WRITEUP_V51.md")
        rows.add("rollback_target", "writeup_v51_present", True, WRITEUP_V51_REL)
    except Unsafe as e:
        rows.add("rollback_target", "writeup_v51_present", False, e)
    code = 1 if rows.failed() else 0
    plan = [
        {"id": "R-0", "when": "before push", "do": "nothing to undo; /v51/ stays the live release",
         "cmd": "git rev-parse origin/main"},
        {"id": "R-1", "when": "after push, /v52/ regression",
         "do": "revert every commit since the live v5.1 docs commit so the tree equals %s again (this removes "
         "/v52/; /v51/, /v5/ and / were never changed)" % ROLLBACK_COMMIT[:12],
         "cmd": "git revert --no-edit %s..HEAD  # never force-push" % ROLLBACK_COMMIT,
         "verify": "git diff --stat %s HEAD  # expect empty" % ROLLBACK_COMMIT},
        {"id": "R-2", "when": "Writeup", "do": "paste the saved v5.1 Writeup (%s) and set the Media Gallery "
         "video back to https://youtu.be/%s" % (WRITEUP_V51_REL, V51_VIDEO_ID)},
        {"id": "R-3", "when": "YouTube", "do": "set the v5.2 video (MP4 %s) to Private; keep the v5.1 video "
         "Unlisted" % H0_SIGNOFF},
        {"id": "R-4", "when": "Kaggle", "do": "keep kaee0088/petfinder-v51-cpu-repro public (the one canonical "
         "notebook); no v5.2 notebook or dataset is part of this launch, so nothing else changes"},
        {"id": "R-5", "when": "verify", "do": "27/27 rollback pins byte-match on Pages; %s returns 200 in EN, "
         "BM and ZH" % LIVE_V51, "cmd": "v52_launch_preflight.py rollback --repo-root <dir>"},
    ]
    return code, {"schema": ROLLBACK_SCHEMA, "restores": LIVE_V51, "rollback_commit": ROLLBACK_COMMIT,
                  "verdict": "ROLLBACK_TARGET_INTACT" if code == 0 else "ROLLBACK_TARGET_DRIFTED",
                  "exit_code": code, "plan": plan, "rows": rows.rows}


def load_ids(train_csv):
    text = gio.read_text(train_csv, MAX_TRAIN_BYTES, "--train-csv")
    reader = csv.reader(io.StringIO(text, newline=""), strict=True)
    try:
        header = next(reader)
    except (StopIteration, csv.Error):
        raise Unsafe("--train-csv: no header") from None
    try:
        ri, pi = header.index("RescuerID"), header.index("PetID")
    except ValueError:
        raise Unsafe("--train-csv: RescuerID/PetID columns missing") from None
    rescuers, pets = set(), set()
    try:
        for rec in reader:
            if len(rec) != len(header):
                raise Unsafe("--train-csv: ragged row")
            rescuers.add(rec[ri].strip().lower())
            pets.add(rec[pi].strip().lower())
    except csv.Error as e:
        raise Unsafe("--train-csv: %s" % e) from None
    return rescuers, pets


def scan_blob(data, rescuers, pets, text_file):
    """Count exact RescuerID / PetID hits (sliding windows over hex runs) and, for text, identity leaks."""
    hits = {"rescuer_id": 0, "pet_id": 0, "home_path": 0, "email": 0, "identity_term": 0}
    text = None
    if text_file:
        # Item 464 I-5: NFKC folds fullwidth Latin letters and digits to ASCII (ASCII itself is unchanged), so
        # fullwidth-encoded IDs and terms are found too; the ID windows then run over the folded text.
        text = unicodedata.normalize("NFKC", data.decode("utf-8", errors="replace"))
        data = text.encode("utf-8")
    for m in HEXRUN_B_RE.finditer(data):
        run = m.group(0).decode("ascii").lower()
        n = len(run)
        if n >= 32:
            for i in range(n - 31):
                if run[i:i + 32] in rescuers:
                    hits["rescuer_id"] += 1
        for i in range(n - 8):
            if run[i:i + 9] in pets:
                hits["pet_id"] += 1
    if text is not None:
        hits["home_path"] = len(HOME_RE.findall(text))
        hits["email"] = sum(1 for e in EMAIL_RE.findall(text) if e != ALLOWED_EMAIL)
        hits["identity_term"] = len(IDENTITY_RE.findall(text))
    return hits


def run_scan(a):
    rescuers, pets = load_ids(a.train_csv)
    if not rescuers or not pets:
        raise Unsafe("--train-csv: no IDs")
    totals = {"rescuer_id": 0, "pet_id": 0, "home_path": 0, "email": 0, "identity_term": 0}
    files = []
    for p in a.path:
        absolute = gio.check_path(p, "--path")
        if os.path.isdir(absolute) and not os.path.islink(absolute):
            base = gio.check_dir(absolute, "--path")
            files += [(_join(base, rel), rel) for rel in gio.walk_exact(base, "--path")]
        else:
            files.append((absolute, os.path.basename(absolute)))
    flagged = []
    for path, rel in files:
        data = gio.read_bytes(path, gio.MAX_FILE_BYTES, rel)
        hits = scan_blob(data, rescuers, pets, rel.lower().endswith(TEXT_SUFFIXES))
        for k, v in hits.items():
            totals[k] += v
        if any(hits.values()):
            flagged.append({"file": rel, "hits": hits})
    clean = bool(files) and not any(totals.values())
    return (0 if clean else 1), {"schema": SCAN_SCHEMA, "files": len(files), "rescuer_ids": len(rescuers),
                                  "pet_ids": len(pets), "hits": totals, "flagged": flagged[:50],
                                  "verdict": "CLEAN" if clean else "LEAK"}


# ------------------------------------------------------------------------------------------------------ CLI

class _Parser(argparse.ArgumentParser):
    def error(self, message):
        self.print_usage(sys.stderr)
        sys.stderr.write("%s: error: %s\n" % (self.prog, message))
        raise SystemExit(2)


class _Once(argparse.Action):
    """Store an option, refusing a second occurrence (also for flags)."""

    def __call__(self, parser, namespace, values, option_string=None):
        seen = getattr(namespace, "_seen_once", None)
        if seen is None:
            seen = set()
            setattr(namespace, "_seen_once", seen)
        if self.dest in seen:
            parser.error("%s may be given only once" % option_string)
        seen.add(self.dest)
        setattr(namespace, self.dest, True if self.nargs == 0 else values)


def _text_arg(s):
    try:
        gio.check_text(s, "argument")
    except Unsafe as e:
        raise argparse.ArgumentTypeError(str(e)) from None
    if len(s) > 4096:
        raise argparse.ArgumentTypeError("argument too long")
    return s


def _path_arg(s):
    _text_arg(s)
    try:
        gio.check_path(s)
    except Unsafe as e:
        raise argparse.ArgumentTypeError(str(e)) from None
    return s


def _commit_arg(s):
    _text_arg(s)
    if not COMMIT_RE.match(s):
        raise argparse.ArgumentTypeError("must be 12-40 lowercase hex characters")
    return s


def _key_count_arg(s):
    _text_arg(s)
    if not re.fullmatch(r"[0-9]{1,4}", s):
        raise argparse.ArgumentTypeError("must be a whole number")
    n = int(s)
    if n != KEY_COUNT:
        raise argparse.ArgumentTypeError("must be the measured key count %d" % KEY_COUNT)
    return n


def build_parser():
    ap = _Parser(prog="v52_launch_preflight.py", allow_abbrev=False,
                 description="v5.2 launch coherence preflight and rollback planner (0 network).")
    sub = ap.add_subparsers(dest="cmd", required=True, parser_class=_Parser)

    def sp(name, help_text):
        return sub.add_parser(name, allow_abbrev=False, help=help_text)

    p = sp("pins", "print the pinned launch values")
    p.add_argument("--out", action=_Once, type=_path_arg, default=None)
    f = sp("preflight", "check the four launch surfaces and the two human gates")
    f.add_argument("--repo-root", action=_Once, type=_path_arg, required=True)
    f.add_argument("--item458-kit", action=_Once, type=_path_arg, required=True)
    f.add_argument("--item429-kit", action=_Once, type=_path_arg, default=None)
    f.add_argument("--item446-kit", action=_Once, type=_path_arg, default=None)
    f.add_argument("--owner-audio-signoff", action=_Once, type=_text_arg, default=None)
    f.add_argument("--youtube-url", action=_Once, type=_text_arg, default=None)
    f.add_argument("--code-commit", action=_Once, type=_commit_arg, default=None,
                   help="the pushed launch HEAD that fills [[PENDING_V52_CODE_COMMIT]] (required for LAUNCH_GO)")
    f.add_argument("--key-count", action=_Once, type=_key_count_arg, default=KEY_COUNT)
    f.add_argument("--publish-kit446-v52-artefacts", action=_Once, nargs=0, default=False)
    f.add_argument("--out", action=_Once, type=_path_arg, default=None)
    f.add_argument("--filled-writeup-out", action=_Once, type=_path_arg, default=None)
    st = sp("stage", "write the deterministic launch staging zip and re-check its wording")
    st.add_argument("--repo-root", action=_Once, type=_path_arg, required=True)
    st.add_argument("--out-zip", action=_Once, type=_path_arg, required=True)
    st.add_argument("--out", action=_Once, type=_path_arg, default=None)
    r = sp("rollback", "check the /v51/ rollback target and print the rollback plan")
    r.add_argument("--repo-root", action=_Once, type=_path_arg, required=True)
    r.add_argument("--out", action=_Once, type=_path_arg, default=None)
    s = sp("scan", "exact RescuerID / PetID and identity leak scan")
    s.add_argument("--train-csv", action=_Once, type=_path_arg, required=True)
    s.add_argument("--path", action="append", type=_path_arg, required=True)
    s.add_argument("--out", action=_Once, type=_path_arg, default=None)
    return ap


def _outputs(a):
    """Item 464 I-4: compare canonical destinations (/tmp and /private/tmp are the same place) before any write."""
    outs = [p for p in (getattr(a, "out", None), getattr(a, "filled_writeup_out", None),
                        getattr(a, "out_zip", None)) if p]
    canon = [gio.canonical_output(p, "output") for p in outs]
    if len(set(canon)) != len(canon):
        raise Unsafe("output paths must differ")
    for p in canon:
        if os.path.lexists(p):
            raise Unsafe("output already exists (outputs are never overwritten)")


def _emit(report, out):
    text = json.dumps(report, sort_keys=True, indent=1, ensure_ascii=True) + "\n"
    if out:
        gio.write_new_file(out, text)
        sys.stdout.write(json.dumps({"out": os.path.basename(out), "bytes": len(text),
                                     "verdict": report.get("verdict")}, sort_keys=True) + "\n")
    else:
        sys.stdout.write(text)


def main(argv=None):
    try:
        a = build_parser().parse_args(sys.argv[1:] if argv is None else argv)
    except SystemExit as e:
        return 2 if e.code not in (0, None) else 0
    written = []
    try:
        _outputs(a)
        if a.cmd == "pins":
            code, report = 0, pins_report()
        elif a.cmd == "preflight":
            code, report, filled = run_preflight(a)
            if a.filled_writeup_out:
                if code == 0 and filled is not None:
                    gio.write_new_file(a.filled_writeup_out, filled)
                    written.append(gio.canonical_output(a.filled_writeup_out))
                    report["filled_writeup"] = os.path.basename(a.filled_writeup_out)
                else:
                    report["filled_writeup"] = None
        elif a.cmd == "stage":
            code, report, blob = run_stage(a)
            if blob is not None:
                gio.write_new_file(a.out_zip, blob, "--out-zip")
                written.append(gio.canonical_output(a.out_zip))
        elif a.cmd == "rollback":
            code, report = run_rollback(a)
        else:
            code, report = run_scan(a)
        _emit(report, a.out)
        return code
    except (Unsafe, OSError, UnicodeError, csv.Error, zipfile.BadZipFile, RecursionError) as e:
        for p in written:  # no orphan output on exit 2
            try:
                os.unlink(p)
            except OSError:
                pass
        sys.stderr.write("FAIL_CLOSED: %s: %s\n" % (type(e).__name__, e))
        return 2


if __name__ == "__main__":
    sys.exit(main())
