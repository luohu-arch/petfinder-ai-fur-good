"""Fail-closed, read-only gate for the PetFinder v5.5 shelter outreach addendum (ticket
PETFINDER-V55-SHELTER-OUTREACH). Stdlib only, Python 3.9+. Never writes anything and never opens a socket.

The hardened v5.4 poster scanners are reused, not copied: scripts/v54_poster_verify.py (and, for the GroupCV
verdict, scripts/v54_groupcv_ablation.py) are read with the same symlink-refusing reader, their bytes are
checked against SHA-256 pins, and exactly those verified bytes are executed as private modules. Every
external-URL, sink, privacy, entity/escape-decoding, JSON, CSP/HTML and train-ID scan below is a call into
that module; this file only adds the v5.5-specific gates:

- G1 exact file set: competitions/petfinder-ai-fur-good holds the tracked files of the base commit plus exactly
  the 8 allowed new files (no symlink, no other file, no .pyc or __pycache__); every one of the 183 files
  tracked at the base commit is byte-identical (aggregate SHA-256) and the named key files match their pins;
  web/v55/MANIFEST.json matches its pin and the bundle bytes.
- G2 train leak: --train-csv is required; 0 training PetID/RescuerID values in the 8 files, case-insensitive
  (v54 id_hits on raw and decoded views) and case-sensitive (original-case IDs on raw and decoded runs).
- G3 network: 0 external URLs (v54 URL tokens), 0 bare hosts or IPv4 literals (also on the folded and
  comment-stripped views of the web bundle), the exact CSP, the v54 HTML structure check, 0 network/storage
  APIs (dot and bracket notation) and the full v54 banned-API scan on the web bundle.
- G4 DOM sinks: 0 raw-HTML, dynamic-code and DOM-parsing sinks (dot and bracket notation) on the web bundle.
- G5 identity: 0 emails, home paths, secrets (v54), 0 phone numbers, 0 at-handles and 0 hashed denylisted
  identity or commercial tokens in the 8 files (whole tokens, and for the longer entries also inside glued,
  prefixed, suffixed, camelCase and separator-joined spans, on the folded web views too).
- G6 honesty: every money amount (any case, spaced, trailing code, entity-encoded) sits on a line or string
  carrying [simulated], in the docs, the page and the script; every field metric is UNMEASURED_PENDING_PILOT;
  the donor sensitivity rows are recomputed from the frozen cost summary and the 25-donor net equals 282.30;
  the reproducibility card quotes only pinned values.
- G7 i18n: EN/BM/ZH key parity and placeholders (v54 check_i18n), BM/ZH flagged NEEDS_NATIVE_REVIEW in the page
  and in the consent explainer, [C1]..[C8] parity across the three explainer sections, and exactly one
  markdown table (the count-only weekly sheet) with no personal or payment column anywhere.
- G8 performance: the deterministic part (in check) is that every scanner used here has a registered >= 72 KiB
  adversarial bench input; the live timing (every scanner <= 25.0 ms, best of 5 after one warmup, CPU and
  wall, cyclic GC disabled and enabled) runs only in the separate bench command, so that check is
  byte-for-byte deterministic.
- G9 hygiene: LF only, single trailing LF, 0 CR, 0 TAB; pure ASCII except the ZH section of the outreach kit,
  where only assigned CJK Unified Ideographs (U+4E00..U+9FFC) and a fixed list of Chinese punctuation are
  allowed (strict UTF-8; no full-width ASCII, no half-width forms, no unassigned code point).
  Wherever non-ASCII text is allowed, the G2/G3/G5/G6 scanners also read its NFKC-normalized view.

All regular expressions here are linear: bounded quantifiers, fixed-width lookarounds, no nested repetition of
overlapping classes.

Usage:
    python3 -I -B scripts/v55_verify.py check --train-csv P
    python3 -I -B scripts/v55_verify.py bench [--train-csv P]
    python3 -I -B scripts/v55_verify.py manifest

check prints one sorted ASCII JSON document. Exit 0 = V55_GO, 1 = V55_NO_GO. bench prints one sorted ASCII JSON
document with the worst CPU and wall milliseconds per case. Exit 0 = V55_BENCH_GO, 1 = V55_BENCH_NO_GO. Any
refusal (missing or empty argument, symlink, header-only CSV, pin mismatch of the reused verifier) prints
nothing on stdout, one line starting with REFUSED on stderr, and exits 2.
"""

import csv
import gc
import hashlib
import io
import json
import os
import re
import stat
import struct
import sys
import time
import types
import unicodedata
import zlib
from itertools import chain, compress, filterfalse, groupby
from operator import itemgetter, methodcaller
from pathlib import Path

sys.dont_write_bytecode = True

COMP = Path(__file__).resolve().parent.parent
ROOT = COMP.parent.parent
COMP_PREFIX = "competitions/" + COMP.name + "/"
KIT = "petfinder-v55-shelter-outreach"
VERSION = "1.0.0"
BUNDLE_REL = "web/v55"
BUNDLE_FILES = ("index.html", "app.css", "app.js")
NEW_FILES = (
    "web/v55/index.html",
    "web/v55/app.css",
    "web/v55/app.js",
    "web/v55/MANIFEST.json",
    "docs/v55_pilot_protocol.md",
    "docs/v55_outreach_kit.md",
    "scripts/v55_verify.py",
    "tests/test_v55_bundle.py",
)
WEB = frozenset(BUNDLE_REL + "/" + n for n in BUNDLE_FILES + ("MANIFEST.json",))
PROTOCOL_REL = "docs/v55_pilot_protocol.md"
KITDOC_REL = "docs/v55_outreach_kit.md"
V54_REL = "scripts/v54_poster_verify.py"
V54_SHA256 = "96e77394ffbb2677daf53fe1316d0f8e93109aa3add0953aa62d706ddaeb52e6"
ABL_REL = "scripts/v54_groupcv_ablation.py"
ABL_SHA256 = "856943879e4829642ffef546201f1cc1ffe7b800e53940a1f621bbfb1e650925"
MANIFEST_SHA256 = "4d22699591a4bafe6f156d8ce6fac0b00145e44592fd573e62b8a71f006cde9f"
SENS_FN_SHA256 = "ddbd7d904550effc7c7bd961a5b766aad8e5fab990bb287ca820245d56b73299"
COST_REL = "web/data/cost_summary.json"
BUNDLE_WEIGHTS_REL = "web/data/model_weights_v51.json"
WRITEUP_REL = "writeup/WRITEUP_V521_DRAFT.md"
REPORT_REL = "docs/v54_groupcv_ablation_report.json"
KEY_PINS = {
    BUNDLE_WEIGHTS_REL: "bf84f90a4bc824d05e155852c7420daefa850ff3cb8451462ad149305fd6a06d",
    COST_REL: "d7289c5fb717443c0f99e3498ada765246574966a0db43c10c9f1bfee8e5b229",
    REPORT_REL: "555321341d42d79e0a2490d5562aad3ddfa0a30436f5dabfa1a3e3f901a7132d",
    WRITEUP_REL: "c5b0608aeec8b99fcf49fda1d642a9da433493731d3408c625748784a11f055b",
    "docs/v521_launch_card.md": "93194a758c44ffd2199618b65f90d23a3a9ea3cf0607f1284fd04e9c4b02bf23",
    "scripts/v521_launch_preflight.py": "fff6afa847cc5c84fd11a6a285f709ad4f5fdd02d2fb9f7eee1ee541bf4512ff",
    V54_REL: V54_SHA256,
    ABL_REL: ABL_SHA256,
}
FROZEN_COUNT = 183
FROZEN_AGGREGATE = "f7bd03372ce2980a4959cdd35c7dc80c1aae67391f2c51c3fba757718e2d1bec"
# Repository-relative paths of every file tracked at the base commit (68b7bbcf5e6e). The aggregate is the
# SHA-256 of the lines "<sha256 of file>  <path>\n" in this (sorted) order.
FROZEN_PATHS = (
    ".github/workflows/pages.yml",
    ".gitignore",
    "AGENTS.md",
    "LICENSE",
    "README.md",
    "competitions/petfinder-ai-fur-good/ARCHITECTURE.md",
    "competitions/petfinder-ai-fur-good/assets/cover.png",
    "competitions/petfinder-ai-fur-good/assets/screenshots/01_sparse_high_urgency.png",
    "competitions/petfinder-ai-fur-good/assets/screenshots/02_edited_low_urgency.png",
    "competitions/petfinder-ai-fur-good/assets/screenshots/03_digital_care_pledge.png",
    "competitions/petfinder-ai-fur-good/assets/screenshots/04_anti_abuse_audit.png",
    "competitions/petfinder-ai-fur-good/assets/screenshots/05_cost_dashboard.png",
    "competitions/petfinder-ai-fur-good/docs/demo_video_script.md",
    "competitions/petfinder-ai-fur-good/docs/fairness_audit_v4.json",
    "competitions/petfinder-ai-fur-good/docs/fairness_audit_v4.md",
    "competitions/petfinder-ai-fur-good/docs/v2_cv_report.md",
    "competitions/petfinder-ai-fur-good/docs/v3_cv_report.md",
    "competitions/petfinder-ai-fur-good/docs/v41_release_checklist.md",
    "competitions/petfinder-ai-fur-good/docs/v4_cv_report.md",
    "competitions/petfinder-ai-fur-good/docs/v4_design_and_gate.md",
    "competitions/petfinder-ai-fur-good/docs/v4_promotion_gate.json",
    "competitions/petfinder-ai-fur-good/docs/v4_video_storyboard.md",
    "competitions/petfinder-ai-fur-good/docs/v4_writeup_draft.md",
    "competitions/petfinder-ai-fur-good/docs/v51_frontend_kit_README.md",
    "competitions/petfinder-ai-fur-good/docs/v521_before_after_walkthrough.md",
    "competitions/petfinder-ai-fur-good/docs/v521_demo_video_script.md",
    "competitions/petfinder-ai-fur-good/docs/v521_launch_card.md",
    "competitions/petfinder-ai-fur-good/docs/v521_render_qa_runbook.md",
    "competitions/petfinder-ai-fur-good/docs/v52_launch_card.md",
    "competitions/petfinder-ai-fur-good/docs/v54_groupcv_ablation_report.json",
    "competitions/petfinder-ai-fur-good/docs/v54_groupcv_poster_addendum.md",
    "competitions/petfinder-ai-fur-good/docs/v54_judge_killer_ux.md",
    "competitions/petfinder-ai-fur-good/docs/video/narration_script_v5.json",
    "competitions/petfinder-ai-fur-good/docs/writeup_draft.md",
    "competitions/petfinder-ai-fur-good/notebooks/petfinder_ai_fur_good_pipeline.ipynb",
    "competitions/petfinder-ai-fur-good/notebooks/petfinder_v4_micro_cnn_student_t4.ipynb",
    "competitions/petfinder-ai-fur-good/notebooks/petfinder_v51_cpu_repro.ipynb",
    "competitions/petfinder-ai-fur-good/notebooks/petfinder_v5_cpu_repro.ipynb",
    "competitions/petfinder-ai-fur-good/rules-check.md",
    "competitions/petfinder-ai-fur-good/scripts/DATA_SETUP.md",
    "competitions/petfinder-ai-fur-good/scripts/build_kaggle_notebook.py",
    "competitions/petfinder-ai-fur-good/scripts/build_v41_demo_video.py",
    "competitions/petfinder-ai-fur-good/scripts/build_v4_notebook.py",
    "competitions/petfinder-ai-fur-good/scripts/build_v52_preview.py",
    "competitions/petfinder-ai-fur-good/scripts/capture_v5_demo_clips.mjs",
    "competitions/petfinder-ai-fur-good/scripts/check_writeup_v5.py",
    "competitions/petfinder-ai-fur-good/scripts/check_writeup_v51.py",
    "competitions/petfinder-ai-fur-good/scripts/check_writeup_v52.py",
    "competitions/petfinder-ai-fur-good/scripts/export_v51_web_bundle.py",
    "competitions/petfinder-ai-fur-good/scripts/export_v5_web_bundle.py",
    "competitions/petfinder-ai-fur-good/scripts/gen_v5_unicode_tables.py",
    "competitions/petfinder-ai-fur-good/scripts/v521_asr_roundtrip.py",
    "competitions/petfinder-ai-fur-good/scripts/v521_demo_video_pack.py",
    "competitions/petfinder-ai-fur-good/scripts/v521_judge_leap_verify.py",
    "competitions/petfinder-ai-fur-good/scripts/v521_launch_preflight.py",
    "competitions/petfinder-ai-fur-good/scripts/v521_render_demo_video.py",
    "competitions/petfinder-ai-fur-good/scripts/v52_launch_preflight.py",
    "competitions/petfinder-ai-fur-good/scripts/v53_adoption_card.py",
    "competitions/petfinder-ai-fur-good/scripts/v53_shelter_ops.py",
    "competitions/petfinder-ai-fur-good/scripts/v54_groupcv_ablation.py",
    "competitions/petfinder-ai-fur-good/scripts/v54_poster_verify.py",
    "competitions/petfinder-ai-fur-good/scripts/v54_ux_verify.py",
    "competitions/petfinder-ai-fur-good/scripts/verify_v41_release.py",
    "competitions/petfinder-ai-fur-good/scripts/verify_v51_chrome.mjs",
    "competitions/petfinder-ai-fur-good/scripts/verify_v52_chrome.mjs",
    "competitions/petfinder-ai-fur-good/src/__init__.py",
    "competitions/petfinder-ai-fur-good/src/cost_model.py",
    "competitions/petfinder-ai-fur-good/src/export_weights.py",
    "competitions/petfinder-ai-fur-good/src/fairness_audit.py",
    "competitions/petfinder-ai-fur-good/src/image_quality.py",
    "competitions/petfinder-ai-fur-good/src/launch_guard_io.py",
    "competitions/petfinder-ai-fur-good/src/micro_cnn.py",
    "competitions/petfinder-ai-fur-good/src/model_pipeline.py",
    "competitions/petfinder-ai-fur-good/src/v2_features.py",
    "competitions/petfinder-ai-fur-good/src/v2_train.py",
    "competitions/petfinder-ai-fur-good/src/v3_features.py",
    "competitions/petfinder-ai-fur-good/src/v3_train.py",
    "competitions/petfinder-ai-fur-good/src/v4_distill.py",
    "competitions/petfinder-ai-fur-good/src/v51_cpu_model.py",
    "competitions/petfinder-ai-fur-good/src/v53_adoption_card.py",
    "competitions/petfinder-ai-fur-good/src/v53_shelter_ops.py",
    "competitions/petfinder-ai-fur-good/src/v5_cpu_model.py",
    "competitions/petfinder-ai-fur-good/src/vision_distill.py",
    "competitions/petfinder-ai-fur-good/src/web_v521/poster_v521.js",
    "competitions/petfinder-ai-fur-good/src/web_v53/adoption_card_v53.js",
    "competitions/petfinder-ai-fur-good/tests/__init__.py",
    "competitions/petfinder-ai-fur-good/tests/fixtures/v2_untrained_model_weights.json",
    "competitions/petfinder-ai-fur-good/tests/fixtures/v3_cover_deployed_model_weights.json",
    "competitions/petfinder-ai-fur-good/tests/fixtures/v3_csv_only_model_weights.json",
    "competitions/petfinder-ai-fur-good/tests/fixtures/v3_synthetic_album_model_weights.json",
    "competitions/petfinder-ai-fur-good/tests/fixtures/v4_synthetic_student_bundle.json",
    "competitions/petfinder-ai-fur-good/tests/fixtures/v51_fold1_parity_ref.json",
    "competitions/petfinder-ai-fur-good/tests/fixtures/v53_card_parity.json",
    "competitions/petfinder-ai-fur-good/tests/fixtures/v5_fold1_parity_ref.json",
    "competitions/petfinder-ai-fur-good/tests/js/dom_harness.js",
    "competitions/petfinder-ai-fur-good/tests/js/micro_cnn_bench.js",
    "competitions/petfinder-ai-fur-good/tests/js/v41_harness.js",
    "competitions/petfinder-ai-fur-good/tests/js/v4_harness.js",
    "competitions/petfinder-ai-fur-good/tests/test_check_writeup_v52.py",
    "competitions/petfinder-ai-fur-good/tests/test_cost_model.py",
    "competitions/petfinder-ai-fur-good/tests/test_gate3_v52_launch_v53.py",
    "competitions/petfinder-ai-fur-good/tests/test_model_pipeline.py",
    "competitions/petfinder-ai-fur-good/tests/test_v2.py",
    "competitions/petfinder-ai-fur-good/tests/test_v3.py",
    "competitions/petfinder-ai-fur-good/tests/test_v4.py",
    "competitions/petfinder-ai-fur-good/tests/test_v41.py",
    "competitions/petfinder-ai-fur-good/tests/test_v41_release.py",
    "competitions/petfinder-ai-fur-good/tests/test_v5.py",
    "competitions/petfinder-ai-fur-good/tests/test_v51.py",
    "competitions/petfinder-ai-fur-good/tests/test_v521_demo_video_pack.py",
    "competitions/petfinder-ai-fur-good/tests/test_v521_judge_leap.py",
    "competitions/petfinder-ai-fur-good/tests/test_v521_launch_preflight.py",
    "competitions/petfinder-ai-fur-good/tests/test_v521_poster.mjs",
    "competitions/petfinder-ai-fur-good/tests/test_v521_render_demo_video.py",
    "competitions/petfinder-ai-fur-good/tests/test_v52_launch_preflight.py",
    "competitions/petfinder-ai-fur-good/tests/test_v53_adoption_card.py",
    "competitions/petfinder-ai-fur-good/tests/test_v53_shelter_ops.py",
    "competitions/petfinder-ai-fur-good/tests/test_v54_poster_bundle.py",
    "competitions/petfinder-ai-fur-good/tests/test_v54_ux_bundle.py",
    "competitions/petfinder-ai-fur-good/tests/test_web_v5.mjs",
    "competitions/petfinder-ai-fur-good/tests/test_web_v51.mjs",
    "competitions/petfinder-ai-fur-good/tests/test_web_v52.mjs",
    "competitions/petfinder-ai-fur-good/tests/test_web_v53.mjs",
    "competitions/petfinder-ai-fur-good/tests/test_weeks2_3_deliverables.py",
    "competitions/petfinder-ai-fur-good/web/README.md",
    "competitions/petfinder-ai-fur-good/web/app.js",
    "competitions/petfinder-ai-fur-good/web/data/cost_summary.json",
    "competitions/petfinder-ai-fur-good/web/data/fallback_bundle.js",
    "competitions/petfinder-ai-fur-good/web/data/model_weights.json",
    "competitions/petfinder-ai-fur-good/web/data/model_weights_v4_1.json",
    "competitions/petfinder-ai-fur-good/web/data/model_weights_v5.json",
    "competitions/petfinder-ai-fur-good/web/data/model_weights_v51.json",
    "competitions/petfinder-ai-fur-good/web/fur_good_v2.js",
    "competitions/petfinder-ai-fur-good/web/fur_good_v3.js",
    "competitions/petfinder-ai-fur-good/web/index.html",
    "competitions/petfinder-ai-fur-good/web/judge_v41.js",
    "competitions/petfinder-ai-fur-good/web/micro_cnn.js",
    "competitions/petfinder-ai-fur-good/web/shelter_v4.js",
    "competitions/petfinder-ai-fur-good/web/styles.css",
    "competitions/petfinder-ai-fur-good/web/v5/app_v5.js",
    "competitions/petfinder-ai-fur-good/web/v5/canvas_enhancer.js",
    "competitions/petfinder-ai-fur-good/web/v5/canvas_enhancer_worker.js",
    "competitions/petfinder-ai-fur-good/web/v5/i18n_v5.js",
    "competitions/petfinder-ai-fur-good/web/v5/i18n_v5_app.js",
    "competitions/petfinder-ai-fur-good/web/v5/index.html",
    "competitions/petfinder-ai-fur-good/web/v5/poster_studio.js",
    "competitions/petfinder-ai-fur-good/web/v5/py_unicode_tables.js",
    "competitions/petfinder-ai-fur-good/web/v5/rm_campaigns_simhash.js",
    "competitions/petfinder-ai-fur-good/web/v5/styles_v5.css",
    "competitions/petfinder-ai-fur-good/web/v5/v5_engine.js",
    "competitions/petfinder-ai-fur-good/web/v51/app_v51.js",
    "competitions/petfinder-ai-fur-good/web/v51/breeds_v51.js",
    "competitions/petfinder-ai-fur-good/web/v51/i18n_v51_app.js",
    "competitions/petfinder-ai-fur-good/web/v51/i18n_v51_patch.js",
    "competitions/petfinder-ai-fur-good/web/v51/index.html",
    "competitions/petfinder-ai-fur-good/web/v51/ledger_v51.js",
    "competitions/petfinder-ai-fur-good/web/v51/reliability_plot_and_slider.js",
    "competitions/petfinder-ai-fur-good/web/v51/simhash_lsh_v51.js",
    "competitions/petfinder-ai-fur-good/web/v51/styles_v51.css",
    "competitions/petfinder-ai-fur-good/web/v51/urgent_rescue_tier.js",
    "competitions/petfinder-ai-fur-good/web/v51/v51_engine.js",
    "competitions/petfinder-ai-fur-good/web/v52/app_v52.js",
    "competitions/petfinder-ai-fur-good/web/v52/evidence_v52.js",
    "competitions/petfinder-ai-fur-good/web/v52/i18n_v52_app.js",
    "competitions/petfinder-ai-fur-good/web/v52/index.html",
    "competitions/petfinder-ai-fur-good/web/v52/offline.html",
    "competitions/petfinder-ai-fur-good/web/v52/offline_v52.js",
    "competitions/petfinder-ai-fur-good/web/v52/precache_v52.json",
    "competitions/petfinder-ai-fur-good/web/v52/styles_v52.css",
    "competitions/petfinder-ai-fur-good/web/v52/sw_v52.js",
    "competitions/petfinder-ai-fur-good/web/v54/MANIFEST.json",
    "competitions/petfinder-ai-fur-good/web/v54/app.css",
    "competitions/petfinder-ai-fur-good/web/v54/app.js",
    "competitions/petfinder-ai-fur-good/web/v54/index.html",
    "competitions/petfinder-ai-fur-good/web/v54_poster/MANIFEST.json",
    "competitions/petfinder-ai-fur-good/web/v54_poster/app.css",
    "competitions/petfinder-ai-fur-good/web/v54_poster/app.js",
    "competitions/petfinder-ai-fur-good/web/v54_poster/index.html",
    "competitions/petfinder-ai-fur-good/writeup/WRITEUP_V5.md",
    "competitions/petfinder-ai-fur-good/writeup/WRITEUP_V51.md",
    "competitions/petfinder-ai-fur-good/writeup/WRITEUP_V52.md",
    "competitions/petfinder-ai-fur-good/writeup/WRITEUP_V521_DRAFT.md",
    "prompts/cross-review.md",
)
MAX_FROZEN_READ = 8 * 1024 * 1024
MAX_WALK = 4096
CSP = ("default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' data: blob:; connect-src 'none'; "
       "font-src 'none'; object-src 'none'; media-src 'none'; frame-src 'none'; worker-src 'none'; "
       "manifest-src 'none'; base-uri 'none'; form-action 'none'")
LOCALES = ("en", "ms", "zh")
REVIEW_FLAG = "NEEDS_NATIVE_REVIEW"
UNMEASURED = "UNMEASURED_PENDING_PILOT"
SIM = "[simulated]"
METRIC_IDS = ("M7", "M8", "M9", "M10", "M11")
CONSENT_KEYS = tuple("[C%d]" % i for i in range(1, 9))
KIT_SECTIONS = ("### EN", "### BM (" + REVIEW_FLAG + ")", "### ZH (" + REVIEW_FLAG + ")")
SHEET_HEADER = ("| week | listings_flagged | posters_made | adoptions_reported | minutes_logged | "
                "gifts_linked_to_posters |")
DONOR_POINTS = (0, 1, 5, 25)
NET_25_MILLS = 282300
REPRO_EXPECTED = (
    ("repro_bundle", "bf84f90a4bc8 / 249087"),
    ("repro_teacher", "0.7072"),
    ("repro_student_batch", "0.7038"),
    ("repro_student_single", "0.6954"),
    ("repro_head4", "0.7748"),
    ("repro_groupcv", "KEEP_BASELINE_V522"),
)
STEP_EVENTS = frozenset(("change", "input", "click"))
M7_DOC = "| M7 | Offline flyer workflow step count | lab | MEASURED_LAB | %d required actions (%d with the optional"


def _bracket_keys(*names):
    """Receiver-agnostic bracket-notation member keys: ["name", ['name' and [`name` (lowercase, matched on the
    whitespace-compacted views, so any receiver or alias -- self, top, parent, frames, a local variable --
    is covered)."""
    return tuple(o + n + c for n in names for o, c in (('["', '"'), ("['", "'"), ("[`", "`")))


# Network / storage APIs (G3) and DOM / dynamic-code sinks (G4) on the web bundle; built by concatenation so
# this file stays clean under its own scans. The full v54 BANNED_BUNDLE scan runs as well.
NETWORK_TOKENS = _bracket_keys("coo" + "kie", "op" + "en", "dom" + "ain", "navig" + "ator", "cach" + "es") + (
    "`loca" + "tion`",) + (
    "fet" + "ch", "xmlhttp" + "request", "web" + "socket", "event" + "source", "send" + "beacon",
    "rtcpeer" + "connection", "work" + "er(", "work" + "er`", "sharedwork" + "er", "service" + "worker",
    "local" + "storage", "session" + "storage", "indexed" + "db", "document." + "cookie", "cook" + "iestore",
    "cach" + "es.", "opendata" + "base", "broadcast" + "channel", "requestfile" + "system", "storage" + "manager",
    "navig" + "ator.", "post" + "message", "import" + "scripts", "imp" + "ort(",
    # Bracket notation (matched on the lowercase whitespace-compacted views).
    'document["' + 'cookie"', "document['" + "cookie'", "cach" + "es[", 'window["' + 'open"', "window['" + "open'",
    '"work' + 'er"', "'work" + "er'", '"loca' + 'tion"', "'loca" + "tion'", "navig" + "ator[", "global" + "this",
    # Receiver-agnostic dot notation (any alias: var d = document; d.cookie), the window aliases that reach
    # open, and the Reflect API (Reflect.get / Reflect.set reach every bracket-protected member without "[").
    ".coo" + "kie", ".dom" + "ain", ".loca" + "tion", "self.op" + "en", "top.op" + "en", "parent.op" + "en",
    "frames.op" + "en", "ref" + "lect",
    # Any .open member, with or without a call (var o = w.open; w?.open; w.open?.(...); x.open.call(...)).
    ".op" + "en",
) + _bracket_keys("docu" + "ment", "win" + "dow", "ref" + "lect")
# setTimeout reaches eval only with a string argument, so the bundle's own setTimeout(function ...) stays
# allowed: every other use of the name is a sink (a string/template call, a member such as .call/.apply/.bind,
# an optional call, a bracket key, the name passed, stored or returned as a value). setInterval is not used
# by the bundle at all, so the bare name is a sink.
_TIMEOUT = "settime" + "out"
SINK_TOKENS = _bracket_keys("wri" + "te", "writ" + "eln", _TIMEOUT, "setinter" + "val") + (
    "inner" + "html", "outer" + "html", "insertadjacent" + "html", "document." + "write", "ev" + "al",
    "sethtml" + "unsafe", "dom" + "parser", "parsefrom" + "string", "createcontextual" + "fragment",
    "new" + "function", "src" + "doc", "java" + "script:", 'document["' + 'write', "document['" + "write",
    "setinter" + "val",
) + tuple(_TIMEOUT + c for c in ('("', "('", "(`", ".", "?", "[", ")", ",", ";", "}", "]", ":", "`", "|", "&")) + tuple(
    c + _TIMEOUT for c in ("=", "(", ",", "[", ":", "?", "|", "&", "return", "=>")) + (
    # Receiver-agnostic dot notation with or without a call (var d = document; d.write(...), d.write.call(d, x),
    # d.write`x`, d?.write?.(x), self["document"].writeln(...)).
    ".wri" + "te", ".writ" + "eln",
)
# The single-character contexts above cannot list every way to hand setTimeout a string (a parenthesised,
# variable, indexed, sequence, conditional, comment-led or String(...) argument, a call on the next line):
# timer_sink_hits counts every setTimeout on the lowercase whitespace-compacted views whose first argument is
# not one complete function expression: "(function(" + plain parameters + "){", a balanced body (strings and
# escapes skipped) and then "," or ")" (so an IIFE, a .call/.apply/.bind, a && / ?: / + operand that hands
# setTimeout a string is counted too). The body scan fails closed (the call is counted) on any "/" outside a
# string literal (a RegExp literal such as /[{]/ or /'/, a division or a comment can hold an unbalanced brace
# or quote) and on a template literal that holds a "${" substitution (a nested literal such as `${`{`}`).
_TIMER_FN_RE = re.compile(r"\(function\([a-z0-9_,$]*\)\{")
_TIMER_TOK_RE = re.compile("[{}'\"`\\\\/]")
_TIMER_STR = {q: re.compile(q + r"(?:[^" + q + r"\\]|\\.)*" + q, re.S) for q in "'\""}
_TIMER_STR["`"] = re.compile(r"`(?:[^`\\$]|\\.|\$(?!\{))*`", re.S)
# Hashed denylist (G5): lowercase identity handles and commercial platform terms, stored as (length, CRC-32,
# SHA-256 prefix, CRC-32 of the first 6 characters or 0, needs a right word boundary) so that no handle is
# spelled out in this repository. Includes one test canary. Every entry is matched as a whole token (as
# before). Entries with a non-zero prefix CRC (length >= 6, letters and digits only) are also matched inside
# any alphanumeric span, after joining spans split by single "-", "_" or "." (glued, prefixed, suffixed,
# camelCase, dotted or dashed compounds of any length). The one entry flagged True is a prefix of common
# English words, so inside a span it only counts where the span ends after it or a camelCase hump starts.
DENY = (
    (3, 10342300, "636396f02b6571e40d8fe91cba550515", 0, False),
    (4, 234845514, "f5cf54db6908c91965133489697f3606", 0, False),
    (5, 146920958, "98e4fc91dc0b82e5174872817c1bff31", 0, False),
    (5, 1412955242, "954f775230679543d69509c294e19c39", 0, False),
    (6, 1476896055, "ba94f3933307554e5edb84cc6ed8cfc3", 1476896055, False),
    (6, 1643473538, "c1e84f7c3e4f76b97c1a6b5c8c72a0cb", 1643473538, False),
    (6, 2163729524, "3de23188cf7378564413523a6b369aed", 2163729524, False),
    (6, 2340239053, "2270e73a86e507f7a99d98e739a62f96", 2340239053, True),
    (6, 2860197571, "01d7cf631cf0e0a821e5d9fe44fed3aa", 2860197571, False),
    (6, 3721398899, "af8ecfb3c77643e162f496d927efe095", 3721398899, False),
    (7, 1572116790, "7a94b114da6dd61ecf9beb7bc7fb03f3", 3555214520, False),
    (7, 3622305699, "296d897cc1dc7f2e9473b2b623f6c42e", 3846651314, False),
    (8, 659839829, "55affc5c14234e953c93c38f9def0061", 3436709986, False),
    (9, 3386104376, "0547ad6614c7bb0fdf2994167dd7013a", 2998575245, False),
    (10, 453870521, "f497996593b9e02c0ac35e80ad889eaf", 0, False),
    (10, 1278136808, "33cd8916347d25767df0e00578cf5ce2", 1566868948, False),
    (10, 1577091276, "114bd026e1d89d2253283c865db3c475", 3846651314, False),
    (10, 2552180758, "4383ba4689458ef1551880adc0f5498c", 0, False),
    (11, 1290221628, "4825b1466dcc56321208c79571c2e536", 0, False),
    (13, 1951476008, "5754ded116d90a956fd706aa0a826da5", 672557606, False),
    (17, 1480607570, "5e5685def79e3a222a1e5b4ea799dc17", 2993118469, False),
)
_DENY_LENS = frozenset(d[0] for d in DENY)
_DENY_CRC = frozenset(d[1] for d in DENY)
_DENY_SHA = frozenset(d[2] for d in DENY)
_SUB_FULL = {(d[0], d[1]): d[2] for d in DENY if d[3]}
_SUB_RB = frozenset((d[0], d[1]) for d in DENY if d[3] and d[4])
_SUB_PRE = {}
for _d in DENY:
    if _d[3]:
        _SUB_PRE[_d[3]] = tuple(sorted(set(_SUB_PRE.get(_d[3], ())) | {_d[0]}))
del _d
_SUB_MIN = 6
# Spans of at least this length are read in strided passes (_crc_stride), in blocks of _WIN_BLOCK windows.
_SUB_LONG = 24
_WIN_BLOCK = 512
_WIN_STRUCT = struct.Struct("%ds" % _SUB_MIN * _WIN_BLOCK)
_DENY_MAX = max(_DENY_LENS)
_RB_CRC = tuple((s, frozenset(k[1] for k in _SUB_RB if k[0] == s)) for s in sorted({k[0] for k in _SUB_RB}))
# Compounds with at least 3 characters or one separator (a lone 1-2 character run can never be or form an
# entry, so it is skipped without building a string). A match always starts at a run start: where it fails
# there, it fails at every later position of that run.
_CCOMP_RE = re.compile(r"[0-9A-Za-z]{3,}(?:[-_.][0-9A-Za-z]+)*|[0-9A-Za-z]{1,2}(?:[-_.][0-9A-Za-z]+)+")
_MARKUP_RE = re.compile(r"<[^<>\n]{0,256}>|[*`~]")
# HTML tags only: the tag pass of _strip_markup, and alone on the JS-folded views (a JS string holds no
# markdown emphasis, and "*" is an operator there).
_TAG_RE = re.compile(r"<[^<>\n]{0,256}>")
_EMPH_DEL = {ord("*"): None, ord("`"): None, ord("~"): None}
_DIGITS = "".join(map(chr, range(48, 58)))
_IGN_RE = re.compile(u"[\u00ad\u034f\u061c\u115f\u1160\u17b4\u17b5\u180b-\u180f\u200b-\u200f\u202a-\u202e"
                     u"\u2060-\u206f\u3164\ufe00-\ufe0f\ufeff\uffa0\ufff0-\ufff8\U0001bca0-\U0001bca3"
                     u"\U0001d173-\U0001d17a\U000e0000-\U000e0fff]")
_WIDE_TBL = str.maketrans({chr(c): " " for c in range(128) if not (chr(c).isalnum() or chr(c) in "-_.")})
# The same with every separator read as "-" (two adjacent separators: "--"), for the sub-run bounds.
_SEP_TBL = {**_WIDE_TBL, ord("_"): "-", ord("."): "-"}
_COMP_CHARS = frozenset("0123456789abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ-_.")
_SEP_DEL = {ord("-"): None, ord("_"): None, ord("."): None}
_SEP_NUL = {ord("-"): "\x00", ord("_"): "\x00", ord("."): "\x00"}
# The same two maps for ASCII bytes (C-level bytes.translate: a 256-byte table, and the deleted characters).
_SEP_NUL_B = bytes.maketrans(b"-_.", b"\x00\x00\x00")
_SEP_CHARS_B = b"-_."
_CASED_RUN_RE = re.compile(r"[0-9A-Za-z]+")
_PHONE_RE = re.compile(r"(?<![0-9A-Za-z+.])(?:\+?60[ -]?|0)[1-9][0-9]?[ -]?[0-9]{3,4}[ -]?[0-9]{4}(?![0-9A-Za-z])"
                       r"|(?<![0-9A-Za-z])\+[0-9]{1,3}[ -]?[0-9]{2,4}[ -]?[0-9]{3,4}[ -]?[0-9]{3,4}(?![0-9A-Za-z])")
_HANDLE_RE = re.compile(r"(?<![A-Za-z0-9._%+\-])@[A-Za-z0-9_]")
TLDS = ("com", "org", "net", "io", "my", "ai", "dev", "app", "co", "gov", "edu", "info", "me", "ly", "be", "gl", "to",
        "xyz", "site", "page", "link", "biz", "us", "uk", "sg", "cn", "tv")


def _word_trie(words):
    """Regex source matching exactly the given literal words, as a character trie (each attempt reads at
    most the longest word; no nested quantifier)."""
    trie = {}
    for w in words:
        node = trie
        for ch in w:
            node = node.setdefault(ch, {})
        node[""] = {}

    def build(node):
        alts = [re.escape(ch) + build(node[ch]) for ch in sorted(node) if ch]
        if not alts:
            return ""
        body = "(?:" + "|".join(alts) + ")"
        return body + "?" if "" in node else body

    return build(trie)


# Bare host names on LOWERCASE views: the literal dot comes first (fast search), then a fixed-width lookbehind
# for the label character before it, the TLD trie and the right boundary.
_HOST_RE = re.compile(r"\.(?<=[0-9a-z\-]\.)" + _word_trie(TLDS) + r"(?![0-9a-z\-])")
_IPV4_RE = re.compile(r"[0-9](?<![0-9A-Za-z.][0-9])[0-9]{0,2}\.[0-9]{1,3}\.[0-9]{1,3}\.[0-9]{1,3}(?![0-9A-Za-z.])")
_MONEY_RE = re.compile(r"(?:\$ ?|\b(?:USD|MYR|RM) {0,2})-?[0-9]|[0-9] {0,2}(?:USD|MYR|RM)\b", re.I)
# Adjacent JS string literals joined by "+" with any white space on each side ("a " + "b" -> "a b"; line
# breaks, indentation and blank lines next to the "+", as in a multiline concatenation or left by a stripped
# comment, are joined too); the spaces inside the literals are kept, so "USD " + "500" still reads "USD 500".
# The white space class is disjoint from the quotes and "+" (no backtracking: linear time).
_JS_CAT_RE = re.compile(r"['\"`][ \t\r\n]*\+[ \t\r\n]*['\"`]")
_CAT_WS = " \t\r\n"
_QUOTES = "'\"`"
_CAT_FAST = 64
# The earlier fold (at most 8 spaces or line feeds on each side) is still read by money_unlabelled: a wider
# fold can join a [simulated] label from a later line onto an amount line, so the narrower view is kept too.
_JS_CAT8_RE = re.compile(r"['\"`][ \n]{0,8}\+[ \n]{0,8}['\"`]")
# Escape and entity sites of the v54 decoder (every JS/CSS escape starts with a backslash, every HTML entity
# with an ampersand) and the slack around one site that any chained decode can reach.
_SITE_PAD = 64
_SITE_RES = {}
# A delta range longer than _DELTA_FINE is split at an anchor looked up in the base view (_delta_regions): at
# most max(_DELTA_ANCHORS, len(view) // _DELTA_FINE) anchors of _ANCHOR characters per view (at most
# _DELTA_PROBES probes per range), ranges taken first in first out, and at most _DELTA_ANCHORS lookups of a
# probe in the whole matching range of the base view. The trial pass of _delta_compounds splits only ranges
# longer than _DELTA_DIRECT, with at most _DELTA_TRIAL anchors; it is skipped for a view whose length differs
# from the base view by more than _DELTA_SKEW characters (more edits than its anchors, as a rule).
_DELTA_DIRECT = 1024
_DELTA_FINE = 256
_DELTA_ANCHORS = 32
_DELTA_TRIAL = 24
_DELTA_SKEW = 4 * _DELTA_TRIAL
_DELTA_PROBES = 5
_DELTA_NEAR = 1024
_ANCHOR = 64
# _delta_compounds cuts a changed sub-run longer than _CLIP_FINE at separators with _DENY_MAX letters or digits
# (at most _CLIP_MARGIN characters) around each range (a window of _DENY_MAX separator-free characters spans at
# most 2 * _DENY_MAX - 1 characters); _CLIP_RUN bounds the window searched for a cut or a sub-run boundary.
_CLIP_RUN = 1024
_CLIP_FINE = 64
_CLIP_MARGIN = 2 * _DENY_MAX
_CLIP_SPAN = 3 * _DENY_MAX
_RUN_WIN = _CLIP_RUN
# _delta_compounds reads a view by its new runs alone (C-level run set difference against the run set of the
# base view) when those hold at most _RUNDIFF_CHARS characters in total: at once when the base view has at
# most _RUNDIFF_RUNS runs (a cheap split), else when its trial delta pass runs out of anchors (a dense edit
# stream); otherwise by its delta regions.
_RUNDIFF_CHARS = 4 * _CLIP_RUN
_RUNDIFF_RUNS = 1024
# deny_hits reads a long compound of a plain view as subsumed when it occurs verbatim in a deep view (_subsumed):
# the _SUBSUME_MAX longest such compounds, looked up in the _SUBSUME_VIEWS deep views closest in length, with at
# most _SUBSUME_TRIES anchor finds each (a bounded C-level cost; a compound not found is window-scanned).
_SUBSUME_MAX = 4
_SUBSUME_VIEWS = 2
_SUBSUME_TRIES = 4
_ID_ATTR_RE = re.compile(r'<(input|select|button)\s[^<>]{0,300}?\bid="([a-z][a-z0-9\-]{0,30})"')
_NONASCII_RE = re.compile(r"[^\x00-\x7f]")
# G9: assigned CJK Unified Ideographs (U+4E00..U+9FFC, all assigned since Unicode 13 / Python 3.9) and a fixed
# list of Chinese punctuation; never full-width ASCII, half-width forms or an unassigned code point.
_CJK_CLASS = (u"\u4e00-\u9ffc\u3000-\u3002\u3008-\u3011\u3014\u3015\uff01\uff08\uff09\uff0c\uff1a\uff1b"
              u"\uff1f")
_CJK_OK_RE = re.compile("[" + _CJK_CLASS + "]")
_ZH_BAD_RE = re.compile("[^\x00-\x7f" + _CJK_CLASS + "]")
_TABLE_FORBIDDEN = ("name", "email", "phone", "address", "contact", "bank", "account", "card", "iban", "payment",
                    "donor", "handle")
LIMIT_S = 0.025
KIB72 = 72 * 1024
# G8: bench cases that must be registered (one or more per scanner of every gate) and the minimum case count.
BENCH_REQUIRED = (
    "Q1_5probe_markup_sep", "Q2_5probe_dblsep_markup", "Q4_mid_dblsep_markup", "Q5_33edit_dblsep_markup",
    "P2_shift1200_mid_sep", "D2_65edit_single_dash_mk", "D2_65edit_spacepair_mk", "D2_129edit_single_dash_mk",
    "D2_129edit_spacepair_mk", "ADV_200_pair", "ADV_257_pair", "ADV_257_dash", "timer_sink_flood",
    "ADV_1024_pair_mk", "ADV_1500_tag3_dash", "ADV_1500_36gap_tag3_dash", "slash_flood", "tpl_interp_flood",
    "timer_unclosed_paren_flood", "timer_unclosed_brace_flood", "timer_valid_fn_flood", "deny_js_multiline_cat_web",
    "money_js_multiline_cat",
    "F2_mid_markup_web", "F3_mid_sep_web", "F6_17edit_markup_web", "F7_17edit_sep_web", "handle_lit_comment_tag_web",
    "money_annexb_comments", "cased_syn_two_end_esc", "cased_syn_zeros_esc", "deny_camel_flood",
    "deny_comma_two_end_web", "deny_glued_hex", "deny_ignorables", "deny_markup", "deny_markup_two_end_web",
    "deny_prefix_flood", "deny_sep_one_end_web", "deny_uniq_js_multi_web", "deny_web_views", "handle_ignorables",
    "handle_web_views", "host_markup_ignorables", "host_web_views", "hygiene_zh", "hygiene_zh_punct", "ids_ci_zeros",
    "ids_cs_zeros_esc", "kit_sections", "kit_tables", "money_entities", "money_js_comment_cat", "money_js_escapes",
    "money_js_fold", "money_lines", "nfkc_view", "phone_digits", "scan_css_js", "v54_banned_comments", "v54_net_tokens",
    "v54_sink_tokens", "v54_urls_escapes",
)
BENCH_MIN_CASES = 50


class Refuse(Exception):
    pass


def _exec_verified(rel, pin, name):
    """Read rel with the symlink-refusing reader, check its SHA-256 pin and execute exactly those bytes."""
    path = COMP / rel
    p = Path(os.path.abspath(str(path)))
    cur = Path(p.anchor)
    for part in p.parts[1:]:
        cur = cur / part
        try:
            st = os.lstat(str(cur))
        except OSError:
            raise Refuse("missing " + rel)
        if stat.S_ISLNK(st.st_mode):
            raise Refuse("symlink " + rel)
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    try:
        fd = os.open(str(p), flags)
    except OSError:
        raise Refuse("open " + rel)
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode) or st.st_size > 1 << 20:
            raise Refuse("not regular " + rel)
        data = b""
        while True:
            b = os.read(fd, 1 << 20)
            if not b:
                break
            data += b
            if len(data) > 1 << 20:
                raise Refuse("oversize " + rel)
    except OSError:
        raise Refuse("read " + rel)
    finally:
        os.close(fd)
    if hashlib.sha256(data).hexdigest() != pin:
        raise Refuse("pin mismatch " + rel)
    mod = types.ModuleType(name)
    mod.__file__ = str(p)
    exec(compile(data, str(p), "exec"), mod.__dict__)
    return mod


P = None


def v54():
    """The verified v5.4 poster verifier module (loaded once)."""
    global P
    if P is None:
        P = _exec_verified(V54_REL, V54_SHA256, "v54_poster_verify_for_v55")
    return P


# ----------------------------------------------------------------------------------------------- readers


def read_comp(rel, max_bytes=None):
    m = v54()
    try:
        return m.read_regular(rel, max_bytes=max_bytes or m.MAX_READ)
    except m.Refuse as exc:
        raise Refuse("%s: %s" % (rel, exc))


def walk_comp():
    """(sorted regular-file paths under COMP relative to it, problems). Symlinks, non-regular entries and
    bytecode are problems (never followed); more than MAX_WALK entries is a problem."""
    files, problems = [], []
    stack = [""]
    seen = 0
    while stack:
        rel = stack.pop()
        try:
            with os.scandir(str(COMP / rel) if rel else str(COMP)) as it:
                entries = sorted(it, key=lambda e: e.name)
        except OSError:
            problems.append("unreadable:" + rel)
            continue
        for e in entries:
            seen += 1
            if seen > MAX_WALK:
                return sorted(files), problems + ["too_many_entries"]
            r = rel + "/" + e.name if rel else e.name
            if e.name == "__pycache__" or e.name.endswith((".pyc", ".pyo")):
                problems.append("bytecode:" + r)
            if e.is_symlink():
                problems.append("symlink:" + r)
            elif e.is_dir(follow_symlinks=False):
                stack.append(r)
            elif e.is_file(follow_symlinks=False):
                files.append(r)
            else:
                problems.append("special:" + r)
    return sorted(files), problems


def load_train_ids_cased(path):
    """Original-case PetID/RescuerID values; same refusals as v54 load_train_ids (empty path, symlinked
    ancestor, non-regular, oversize, NUL, invalid CSV, header only, missing or duplicate columns)."""
    m = v54()
    if not path:
        raise Refuse("train csv empty path")
    p = Path(os.path.abspath(str(path)))
    try:
        raw = m.read_regular(p.name, base=p.parent, max_bytes=m.MAX_TRAIN_READ)
    except m.Refuse as exc:
        raise Refuse("train csv: %s" % exc)
    if not raw or b"\x00" in raw:
        raise Refuse("train csv empty or NUL")
    try:
        rows = list(csv.reader(io.StringIO(raw.decode("utf-8-sig"), newline="")))
    except (UnicodeDecodeError, csv.Error):
        raise Refuse("train csv invalid")
    if len(rows) < 2:
        raise Refuse("train csv header only")
    head = rows[0]
    if len(set(head)) != len(head) or "PetID" not in head or "RescuerID" not in head:
        raise Refuse("train csv columns")
    ip, ir = head.index("PetID"), head.index("RescuerID")
    ids = set()
    for r in rows[1:]:
        for i in (ip, ir):
            if i < len(r) and r[i].strip():
                ids.add(r[i].strip())
    if not ids:
        raise Refuse("train csv has no IDs")
    return ids


# ---------------------------------------------------------------------------------------------- scanners


def _clean(text):
    """NFKC form of text without default-ignorable code points (soft hyphen, zero-width, BiDi controls,
    variation selectors, fillers, tags) and without NUL (a decoded "&#0;" or "\\u0000" never splits a token);
    text itself when ASCII and NUL-free."""
    if "\x00" in text:
        text = text.replace("\x00", "")
    if text.isascii():
        return text
    return unicodedata.normalize("NFKC", _IGN_RE.sub("", text))


def _strip_markup(text):
    """text without HTML tags and markdown emphasis (_MARKUP_RE); text itself when it holds none. Same result
    as _MARKUP_RE.sub("", text), computed as the tag pass (_TAG_RE, only when a "<" occurs; a deleted "*", "`"
    or "~" never creates or breaks a tag, and a tag that holds one is removed whole either way) followed by a
    C-level delete of the emphasis characters."""
    if "<" in text:
        text = _TAG_RE.sub("", text)
    if "*" in text or "`" in text or "~" in text:
        text = text.translate(_EMPH_DEL)
    return text


def nfkc_views(text):
    """[text] plus its NFKC-normalized form (default-ignorables removed) when that differs (only possible for
    non-ASCII text)."""
    nf = _clean(text)
    return [text] if nf == text else [text, nf]


def _plain_views(text, dec):
    """Raw text, its decoded view, the markup-stripped raw text (HTML tags and markdown emphasis removed, so
    "a<b>b</b>c" and "a**b**c" read "abc"), the cleaned decoded view (_clean: NUL and default-ignorables
    removed, NFKC) and the markup-stripped cleaned decoded view (decode, clean and strip composed, so
    "a<b>&#x62;</b>c", "a<b>\\u200bb</b>c" and "$<b>&#53;0</b>" read "abc", "abc" and "$50"), each once."""
    cd = _clean(dec)
    out = [text]
    for v in (dec, _strip_markup(text), cd, _strip_markup(cd)):
        if v not in out:
            out.append(v)
    return out


def _site_windows(text, margin):
    """Raw windows of text around its escape/entity sites: sites closer than 2 * (margin + _SITE_PAD) share
    one window, and each window reaches margin + _SITE_PAD characters past its first and last site. No decoder
    match (JS, CSS, numeric or named entity, chained) is longer than _SITE_PAD, so decoding a window gives the
    same characters as decoding the whole text at those positions."""
    pad = margin + _SITE_PAD
    rx = _SITE_RES.get(pad)
    if rx is None:
        rx = _SITE_RES[pad] = re.compile(r"[\\&](?:[^\\&]{0,%d}[\\&])*" % (2 * pad))
    n = len(text)
    return [text[max(0, mm.start() - pad):min(n, mm.end() + pad)] for mm in rx.finditer(text)]


def cased_id_hits(text, ids, lengths):
    """Distinct original-case training IDs inside raw or decoded alphanumeric runs (case-sensitive). The
    decoded text is only read around the actual escape/entity sites: each site window (_site_windows, which
    reaches max(lengths) - 1 characters plus the decoder slack past every site) is decoded on its own, so an
    ID that holds a decoded character is always inside one decoded window, however far apart the sites are
    (escapes at both ends of a long run no longer make the whole run a second time)."""
    m = v54()
    lengths = sorted(set(lengths))
    if not ids or not lengths:
        return 0
    mn, pref = m._id_index(ids, lengths)
    parts = [text]
    if "\\" in text or "&" in text:
        for w in _site_windows(text, max(lengths) - 1):
            d = m.decoded_view(w)
            if d != w:
                parts.append(d)
    seen = set()
    hits = 0
    for v in parts:
        for run in _CASED_RUN_RE.findall(v):
            if run not in seen:
                seen.add(run)
                hits += m._run_hits(run, ids, lengths, mn, pref)
    return hits


def _fn_body_end(v, i):
    """Index just past the "}" that closes the "{" at v[i] (nested braces counted; '...', "..." and
    `...` literals and backslash escapes skipped, C-level token and literal regexes), or -1 when it never
    closes, or when a "/" outside a literal or a template literal with a "${" substitution comes first (a
    RegExp literal, a comment or a nested template could hide a brace or a quote: fail closed)."""
    depth, pos, n = 0, i, len(v)
    while True:
        mm = _TIMER_TOK_RE.search(v, pos)
        if mm is None:
            return -1
        c, pos = mm.group(), mm.end()
        if c == "/":
            return -1
        if c == "{":
            depth += 1
        elif c == "}":
            depth -= 1
            if depth == 0:
                return pos
        elif c == "\\":
            pos += 1
        else:
            lit = _TIMER_STR[c].match(v, pos - 1)
            if lit is None:
                return -1
            pos = lit.end()
        if pos >= n:
            return -1


def _timer_view_hits(v):
    """setTimeout calls on one lowercase compacted view whose first argument is not exactly one function
    expression (_TIMER_FN_RE prefix, a body that closes (_fn_body_end), then "," or ")"). Fail closed and
    linear: once a body never closes, or the bodies read so far exceed 2 * len(v) + 4096 characters (deeply
    nested calls), every later setTimeout of the view is counted without a scan."""
    hits, pos, budget, fail_end = 0, 0, 2 * len(v) + 4096, -1
    while True:
        k = v.find(_TIMEOUT, pos)
        if k < 0:
            return hits
        pos = k + len(_TIMEOUT)
        mm = _TIMER_FN_RE.match(v, pos)
        if mm is None or fail_end >= 0:
            hits += 1
            continue
        end = _fn_body_end(v, mm.end() - 1)
        if end < 0:
            hits += 1
            fail_end = len(v)
            continue
        budget -= end - mm.end()
        if budget < 0:
            fail_end = len(v)
        if end >= len(v) or v[end] not in ",)":
            hits += 1


def timer_sink_hits(text):
    """setTimeout uses other than a complete setTimeout(function ...) call (_timer_view_hits) on every lowercase
    whitespace-compacted view of v54 all_views (raw, decoded, comment-stripped and folded, so a comment, an
    escape, a line break or a concatenation never hides one): setTimeout evaluates any string argument,
    however it is computed (an immediately invoked or bound function, an operand of &&, ?: or +), so only a
    literal function expression that is the whole first argument stays allowed."""
    return sum(map(_timer_view_hits, v54().all_views(text, True)[1]))


def phone_hits(text):
    return len(_PHONE_RE.findall(text))


def _add_new(out, vs):
    """Append to out every view of vs that it does not hold yet; returns out."""
    for v in vs:
        if v not in out:
            out.append(v)
    return out


def _has_comment(m, s):
    """True when s holds a JS comment opener: two slashes, slash-star or an Annex-B HTML-like comment (<!-- or
    -->)."""
    return m._C_OPEN in s or m.SL2 in s or "<!--" in s or "-->" in s


def _comment_views(m, s, memo):
    """The comment-stripped views of s when it holds a comment opener (else none): the JS-aware views of v54
    js_comment_views, which end with the literal-unaware strip (only that strip when the JS scan refuses the
    text). The JS-aware views keep a string literal that holds a comment opener from swallowing a real comment
    after it and the rest of the line. memo (one dict per scanner call) holds the views of every text already
    scanned, so the fold and the compacted views share one JS scan per distinct text."""
    return _js_views(m, s, memo)[0] if _has_comment(m, s) else ()


def _js_scan(m, text):
    """Exactly v54 js_scan(text), step for step, except that its labelled-jump regex (_JS_LABEL_JUMP_RE, which
    only matches at a literal "break" or "continue") is run only on a view that holds one of those words (a
    C-level substring test first): the same views and the same refusal, without a regex pass over every view."""
    if "\\u{" in text:
        return [], True
    s0, amb = m._js_strip(text)
    if amb >= m.JS_AMB_LIMIT:
        return [], True
    out = [s0]
    if amb:
        s1, amb1 = m._js_strip(text, True)
        if amb1 >= m.JS_AMB_LIMIT:
            return [], True
        out.append(s1)
    if any(("break" in s or "continue" in s) and m._JS_LABEL_JUMP_RE.search(s) for s in out):
        return [], True
    out.append(m.strip_comments_naive(text))
    return out, False


def _js_views(m, s, memo):
    """(comment-stripped views of s, refused): v54 js_scan (_js_scan) once per distinct s (memo); when the scan
    refuses s, the views are its literal-unaware strip alone."""
    got = memo.get(s)
    if got is None:
        views, refused = _js_scan(m, s)
        got = memo[s] = (tuple(views) or (m.strip_comments_naive(s),), refused)
    return got


def _tag_sources(m, cd, memo):
    """The tag-stripped cleaned decoded text (_TAG_RE) and its comment-stripped views, each once: the
    comment-stripped views of cd (_comment_views, the scan shared with cd) with their tags stripped, and the
    literal-unaware strip of the tag-stripped text (a tag that hid a comment opener); the comment-stripped views
    of the tag-stripped text itself when only that holds an opener. Built once per cd (memo, keyed by a tuple,
    never mistaken for a text key): the fold sources and the deep views share them."""
    key = ("tags", cd)
    got = memo.get(key)
    if got is not None:
        return got
    st = _TAG_RE.sub("", cd)
    out = [st]
    if _has_comment(m, cd):
        _add_new(out, [_TAG_RE.sub("", x) for x in _comment_views(m, cd, memo)])
        if _has_comment(m, st):
            _add_new(out, (m.strip_comments_naive(st),))
    else:
        _add_new(out, _comment_views(m, st, memo))
    memo[key] = out
    return out


def _fold_sources(text, dec, memo):
    """The texts the JS-folded views are built from, each once: the raw text, the decoded text and the cleaned
    decoded text (_clean: NUL and default-ignorables removed, NFKC), each followed by its comment-stripped views
    (_comment_views), and, when the cleaned decoded text holds a "<", its tag-stripped sources (_tag_sources).
    The unstripped text is kept as well, so a comment opener inside a string literal never hides a fold, and a
    literal ending in a comment opener never hides a fold across a real comment after it. Composing decode,
    clean, comment strip and tag strip BEFORE the fold makes "x" + "\\u200by", "x" + "&#8203;y", "x" + "\\uff59"
    and "x" + "<b>y</b>" read "xy"."""
    m = v54()
    cd = _clean(dec)
    srcs = []
    for s in (text, dec, cd):
        if s in srcs:
            continue
        srcs.append(s)
        _add_new(srcs, _comment_views(m, s, memo))
    if "<" in cd:
        _add_new(srcs, _tag_sources(m, cd, memo))
    return srcs


def _cat_sub(s, rx, ws):
    """Exactly rx.sub("", s) for rx = _JS_CAT_RE (ws: its white space class) or v54 _FOLD_RE (ws = ""), whose
    matches are a quote, optional white space, "+", optional white space and a quote: with at most _CAT_FAST
    plus signs, each match is the quote before the white space run left of one plus sign, that run, the plus
    sign, the white space run right of it and the quote after that, taken left to right without overlap (C-level
    finds, one splice per match; a white space run longer than _CAT_FAST falls back); otherwise the regex
    itself."""
    if s.count("+") > _CAT_FAST:
        return rx.sub("", s)
    out, last, n = [], 0, len(s)
    i = s.find("+")
    while i >= 0:
        j, k = i - 1, i + 1
        while j >= 0 and s[j] in ws:
            j -= 1
            if i - j > _CAT_FAST:
                return rx.sub("", s)
        while k < n and s[k] in ws:
            k += 1
            if k - i > _CAT_FAST:
                return rx.sub("", s)
        if j >= last and k < n and s[j] in _QUOTES and s[k] in _QUOTES:
            out.append(s[last:j])
            last = k + 1
        i = s.find("+", i + 1)
    if not out:
        return s
    out.append(s[last:])
    return "".join(out)


def _fold_exact(m, s):
    """Exactly v54 _fold(s): _cat_sub with its _FOLD_RE when s holds a "+", else s itself."""
    return _cat_sub(s, m._FOLD_RE, "") if "+" in s else s


def _js_fold_views(text, dec, memo=None):
    """Space-preserving JS fold views: every fold source (_fold_sources) that holds a "+" with adjacent string
    literals joined (_JS_CAT_RE; the spaces inside the literals are kept, so 'ab' + 'cd' + ' ' + 'x' reads
    'abcd x', not the compacted 'abcdx'), and its cleaned form, each once."""
    out = []
    for s in _fold_sources(text, dec, {} if memo is None else memo):
        if "+" in s:
            f = _cat_sub(s, _JS_CAT_RE, _CAT_WS)
            _add_new(out, (f, _clean(f)))
    return out


def _case_views(m, text, dec, memo, js_out=None):
    """Exactly the views of v54 case_views(text, dec, True), in the same order, with its one JS scan of the raw
    text taken from memo (_comment_views), so the fold views and these views share it: the compacted raw and
    decoded text, then, for the raw text and each of its comment-stripped views (only the literal-unaware strip
    when the text is not pure ASCII, holds a code-point escape or the scan refuses it; else, when only the
    decoded text holds a comment opener, the literal-unaware strip of that), the compacted fold and the
    compacted fold of its decoded view. js_out, when given, receives the views built from the JS-aware
    comment-stripped views (the scan itself, not its literal-unaware strip)."""
    out = []
    c0 = m._squeeze(text)
    _add_new(out, (c0,))
    if dec != text:
        _add_new(out, (m._squeeze(dec),))
    srcs = [text]
    aware = ()
    refused = not text.isascii() or "\\u{" in text
    if refused:
        srcs.append(m.strip_comments_naive(text))
    elif _has_comment(m, text):
        views, refused = _js_views(m, text, memo)
        srcs += views
        aware = views[:-1] if not refused else ()
    if not refused and dec != text and (m._C_OPEN in dec or m.SL2 in dec):
        srcs.append(m.strip_comments_naive(m._joined(dec)))
    for s in srcs:
        j = m._joined(s)
        c = _fold_exact(m, c0 if j is text else m._squeeze(j))
        got = [c]
        if dec != text and ("\\" in c or "&" in c):
            dc = m.decoded_view(c)
            if dc != c:
                got.append(_fold_exact(m, m._squeeze(dc)))
        _add_new(out, got)
        if js_out is not None and s in aware:
            _add_new(js_out, got)
    return out


def _deleted_at(s, rx):
    """The positions in rx.sub("", s) where a non-empty match of rx was deleted, ascending: every stretch of
    that result between two such positions (or a string end) is a stretch of s verbatim."""
    pts = []
    gone = 0
    for a, b in map(methodcaller("span"), rx.finditer(s)):
        if b > a:
            pts.append(a - gone)
            gone += b - a
    return pts


def _glue_points(s, rx):
    """The points of _deleted_at(s, rx) where t = rx.sub("", s) may hold a run of compound characters (ASCII
    letters, digits, "-", "_", ".") that s does not (deletions that touch read as one stretch d): the compound
    characters on both sides meet in t, or one that ends (starts) a run in t met the first (last) character of d
    in s. At every other point no run of t crosses it, and a run of t that ends or starts there is bounded on
    that side by a non-compound character in t and in s alike, so it is a run of s verbatim (and the compounds
    of a run depend on that run alone)."""
    spans = [ab for ab in map(methodcaller("span"), rx.finditer(s)) if ab[1] > ab[0]]
    if not spans:
        return []
    comp = _COMP_CHARS.__contains__
    out = []
    n, gone, first, end = len(s), 0, spans[0][0], spans[0][0]
    for a, b in spans + [(n + 1, n + 1)]:
        if a != end:
            # The stretch d = s[first:end] closes: its point in t is first minus what was deleted before it.
            right = end < n and comp(s[end])
            if (first > 0 and comp(s[first - 1]) and (right or comp(s[first]))) or (right and comp(s[end - 1])):
                out.append(first - gone)
            gone += end - first
            first = a
        end = b
    return out


def _deletion_of(m, base, v, memo=None):
    """The regex rx when v == rx.sub("", base) for the tag regex (_TAG_RE) or the literal-unaware comment
    regex of v54 (C-level substitution and comparison), else None. Every match of either regex starts with its
    key character, so nothing before the first key in base is deleted: v must start with that stretch (a
    C-level test first). memo (one dict per scanner call), when given, keeps each substitution."""
    if len(v) >= len(base):
        return None
    for rx, key in ((_TAG_RE, "<"), (m._NAIVE_COMMENT_RE, "/")):
        f = base.find(key)
        if f < 0 or not v.startswith(base[:f]):
            continue
        if memo is None:
            got = rx.sub("", base)
        else:
            got = memo.get(("del", key, base))
            if got is None:
                got = memo[("del", key, base)] = rx.sub("", base)
        if got == v:
            return rx
    return None


def _deep_views(text, dec, memo=None, prov=None):
    """The v54 case-preserving whitespace-compacted views (folded, comment-stripped, decoded) with their
    cleaned forms and, for every such view built from the JS-aware comment strip that holds a "<", its
    tag-stripped form (_TAG_RE, folded again, so the JS-aware comment strip composes with the tag strip: a real
    comment between two literals and a tag inside the second one both vanish; the compacted raw and decoded
    text and the literal-unaware strips are tag-stripped on the cleaned decoded text below), plus, when the
    cleaned decoded text holds a "<", the compacted fold of each of its tag-stripped sources (_tag_sources),
    each once. prov, when given, receives t -> v for a tag-stripped view t == _TAG_RE.sub("", v) that needs no
    fold (no "+" left), so deny_hits reads t against v at its glue points (_glue_points)."""
    m = v54()
    memo = {} if memo is None else memo
    out, aware = [], []
    for v in _case_views(m, text, dec, memo, aware):
        _add_new(out, (v, _clean(v)))
    for v in aware:
        if "<" in v:
            u = _TAG_RE.sub("", v)
            t = _fold_exact(m, u)
            if prov is not None and t is u and t not in out and t.isascii():
                prov[t] = v
            _add_new(out, (t, _clean(t)))
    cd = _clean(dec)
    if "<" in cd:
        for s in _tag_sources(m, cd, memo):
            _add_new(out, (_fold_exact(m, m._squeeze(m._joined(s))),))
    return out


def _web_views(text, dec):
    """With web=True: the space-preserving fold views (_js_fold_views) and the compacted views (_deep_views),
    sharing one JS scan per distinct text."""
    memo = {}
    return _add_new(_js_fold_views(text, dec, memo), _deep_views(text, dec, memo))


def handle_hits(text, web=False):
    """At-handles on the raw, decoded, markup-stripped and cleaned views; with web=True also on the
    case-preserving web views (_web_views: folds composed with decode, _clean and the tag strip; "@" + "someone",
    "@" + "\\u200bsomeone", "@" + "<b>someone</b>")."""
    m = v54()
    dec = m.decoded_view(text)
    vs = _plain_views(text, dec)
    if web:
        vs += [v for v in _web_views(text, dec) if v not in vs]
    return sum(len(_HANDLE_RE.findall(v)) for v in vs)


def host_hits(text, web=False):
    """Bare host names (label.tld) and IPv4 literals on the raw and decoded views; with web=True also on the
    lowercase web views (_web_views: folds composed with decode, _clean and the tag strip; "evil" + ".com",
    "evil" + "\\uff0ecom")."""
    m = v54()
    dec = m.decoded_view(text)
    vs = []
    for v in _plain_views(text, dec) + (_web_views(text, dec) if web else []):
        v = v.lower()
        if v not in vs:
            vs.append(v)
    n = 0
    for v in vs:
        n += len(_HOST_RE.findall(v)) + len(_IPV4_RE.findall(v))
    return n


def _crc_stride(buf, k):
    """CRC-32 of the _SUB_MIN-byte windows of buf that start at k, k + _SUB_MIN, k + 2 * _SUB_MIN, ... and lie
    inside buf (C-level: fixed-format struct unpacking, then zlib.crc32; no slice object per window)."""
    m = (len(buf) - k) // _SUB_MIN
    q, r = divmod(m, _WIN_BLOCK)
    end = k + _SUB_MIN * _WIN_BLOCK * q
    out = list(map(zlib.crc32, chain.from_iterable(_WIN_STRUCT.iter_unpack(buf[k:end]))))
    if r:
        out += map(zlib.crc32, struct.unpack("%ds" % _SUB_MIN * r, buf[end:end + _SUB_MIN * r]))
    return out


def _sub_hits(spans):
    """Denylist entries with a prefix CRC that occur inside the given case-preserving alphanumeric spans: the
    CRC-32 of every 6-character window is taken at C level, the windows whose CRC is an entry prefix give the
    candidate starts, and the full entry lengths for that prefix are confirmed there (CRC-32, then SHA-256).
    Long spans (>= _SUB_LONG characters) are joined first and read in _SUB_MIN strided passes (_crc_stride:
    every position once; the few windows that cross the NUL between two long spans never confirm). Short spans
    are grouped by length L, so each group is a run of fixed (L + 1)-byte records and the window at offset j of
    every record comes out of one fixed-format struct pass (at most L - 5 passes per length, below _SUB_LONG):
    only the windows that lie inside one span are built. Linear in the total span length; prefix floods only
    add C-level slices per candidate."""
    pre = _SUB_PRE
    if not spans or not pre:
        return set()
    longs = list(compress(spans, map((_SUB_LONG).__le__, map(len, spans))))
    shorts = sorted(compress(spans, map((_SUB_LONG).__gt__, map(len, spans))), key=len)
    s = "\x00".join(longs + shorts)
    low = s.lower().encode("ascii", "replace")
    if len(low) < _SUB_MIN:
        return set()
    get = low.__getitem__
    keys = frozenset(pre)
    groups = {}
    head = sum(map(len, longs)) + len(longs) - 1 if longs else -1
    if longs:
        buf = low[:head]
        for k in range(_SUB_MIN):
            crcs = _crc_stride(buf, k)
            if keys.isdisjoint(crcs):
                continue
            for i in compress(range(len(crcs)), map(pre.__contains__, crcs)):
                groups.setdefault(crcs[i], []).append(k + _SUB_MIN * i)
    pos = head + 1
    for size, grp in groupby(shorts, len):
        cnt = sum(1 for _ in grp)
        rec = size + 1
        buf = low[pos:pos + rec * cnt - 1] + b"\x00"
        for j in range(size - _SUB_MIN + 1):
            st = struct.Struct("%dx%ds%dx" % (j, _SUB_MIN, rec - j - _SUB_MIN))
            crcs = list(map(zlib.crc32, chain.from_iterable(st.iter_unpack(buf))))
            if keys.isdisjoint(crcs):
                continue
            for i in compress(range(len(crcs)), map(pre.__contains__, crcs)):
                groups.setdefault(crcs[i], []).append(pos + rec * i + j)
        pos += rec * cnt
    found = set()
    for c6, ps in sorted(groups.items()):
        for size in pre[c6]:
            ends = list(map(size.__add__, ps))
            for w in set(map(get, map(slice, ps, ends))):
                key = (size, zlib.crc32(w))
                if len(w) != size or key not in _SUB_FULL:
                    continue
                if hashlib.sha256(w).hexdigest()[:32] != _SUB_FULL[key]:
                    continue
                if key not in _SUB_RB:
                    found.add(w)
                    continue
                # Right boundary: the span ends, a non-letter follows, or a camelCase hump starts.
                for p in ps:
                    if low[p:p + size] != w:
                        continue
                    e = p + size
                    nxt = s[e] if e < len(s) else "\x00"
                    if not nxt.isalpha() or (s[e - 1].islower() and nxt.isupper()):
                        found.add(w)
                        break
    return found


def _runs(v):
    """Distinct maximal runs of letters, digits, "-", "_" and "." of ASCII v (C-level translate/split)."""
    return set(v.translate(_WIDE_TBL).split())


def _compounds(v, skip=None, runs=None):
    """Distinct _CCOMP_RE compounds of v. ASCII text is first cut (C-level translate/split) into its distinct
    maximal runs of letters, digits, "-", "_" and "."; compounds never cross those runs, so the regex then only
    reads the distinct runs that hold a separator (a run of only letters and digits is its own compound when it
    has 3 or more characters and holds none otherwise; repetitive input shrinks to a few characters). The
    compounds of a run depend on that run alone, so the runs in skip (the runs of a base view whose compounds
    are already counted) are subtracted first (C-level set difference) and never read again; runs may pass the
    precomputed run set of v."""
    if v.isascii():
        runs = _runs(v) if runs is None else runs
        if skip:
            runs = runs.difference(skip)
        alnum = list(filter(str.isalnum, runs))
        out = set(compress(alnum, map((3).__le__, map(len, alnum))))
        if len(alnum) < len(runs):
            out.update(_CCOMP_RE.findall(" ".join(runs.difference(alnum))))
        return out
    return set(_CCOMP_RE.findall(v))


def _match_len(x, i, y, j, n, step):
    """Length of the longest common stretch of x and y that ends at x[i] / y[j] (step -1: x[i - k:i] ==
    y[j - k:j]) or starts there (step 1: x[i:i + k] == y[j:j + k]), at most n: galloping C-level slice compares
    (_ANCHOR, 2 * _ANCHOR, ...) bracket the first difference, which is then located in one C-level pass
    (_diff_at) over the bracket."""
    lo, k = 0, _ANCHOR
    while True:
        hi = min(k, n)
        if step < 0:
            a, b = x[i - hi:i - lo], y[j - hi:j - lo]
        else:
            a, b = x[i + lo:i + hi], y[j + lo:j + hi]
        if a != b:
            return lo + _diff_at(a, b, step)
        if hi >= n:
            return n
        lo, k = hi, 2 * k


def _diff_at(a, b, step):
    """For equal-length different strings: the number of equal characters before the first difference (step
    1) or after the last one (step -1). Halving C-level slice compares first narrow the stretch that holds that
    difference to at most _ANCHOR characters; that stretch is then read as one little-endian integer of UTF-32
    code units, so the lowest (highest) set bit of the XOR is in the first (last) differing character (C-level
    encode, XOR and bit length)."""
    n = len(a)
    lo, hi = 0, n
    if step > 0:
        while hi - lo > _ANCHOR:
            mid = (lo + hi) // 2
            if a[lo:mid] == b[lo:mid]:
                lo = mid
            else:
                hi = mid
    else:
        while hi - lo > _ANCHOR:
            mid = (lo + hi) // 2
            if a[mid:hi] == b[mid:hi]:
                hi = mid
            else:
                lo = mid
    a, b = a[lo:hi], b[lo:hi]
    d = int.from_bytes(a.encode("utf-32-le"), "little") ^ int.from_bytes(b.encode("utf-32-le"), "little")
    if step > 0:
        return lo + (((d & -d).bit_length() - 1) >> 5)
    return n - 1 - lo - ((d.bit_length() - 1) >> 5)


def _delta_regions(base, v, trial=False):
    """Half-open ranges of v outside which v is made of stretches that occur in base verbatim: the common prefix
    and suffix, and, while a remaining range is longer than _DELTA_FINE (both ends of v differ from base: an
    escape, comment, tag or fold site near each end), up to max(_DELTA_ANCHORS, len(v) // _DELTA_FINE) anchors
    (one per _DELTA_FINE characters, so a dense stream of evenly spaced edits is split down to its edit sites
    and never leaves a long range whole): the _ANCHOR characters in the middle of the range (or, when those are
    not found, 2 * _ANCHOR characters before or after it, or at its first or third quarter: at most
    _DELTA_PROBES probes per range) are looked up in the matching range of base (C-level find) and the match
    is extended both ways (_match_len: galloping C-level slice compares, so extending a match costs about its
    own length). Ranges are split first in first out, so a budget that runs out leaves every part of v about
    equally split, never one unsplit half. Every matched stretch is bounded by ranges (an empty one where two
    matches touch), so a run of v that touches a match boundary always meets a range. At most _DELTA_ANCHORS
    midpoint lookups anywhere in range are made; past that a range whose probes are not found near their
    aligned positions is split at its midpoint without a match. With trial=True only ranges longer than
    _DELTA_DIRECT are split, with at most _DELTA_TRIAL anchors, and None is returned when that budget runs out
    (a dense edit stream: _delta_compounds then reads the view by its new runs, or splits it in full)."""
    m = v54()
    p, s = m._common_affix(base, v)
    regions = []
    # (a, b, c, d, o): range v[a:b], its matching range base[c:d], and the offset o of the aligned position in
    # base (v[i] is expected near base[i + o]).
    todo = [(p, max(p, len(v) - s), p, max(p, len(base) - s), 0)]
    direct = _DELTA_DIRECT if trial else _DELTA_FINE
    budget = _DELTA_TRIAL if trial else max(_DELTA_ANCHORS, len(v) // _DELTA_FINE)
    wide = _DELTA_ANCHORS
    h = _ANCHOR // 2
    t = 0
    while t < len(todo):
        a, b, c, d, o = todo[t]
        t += 1
        if b - a <= direct:
            regions.append((a, b))
            continue
        if budget <= 0:
            if trial:
                return None
            regions.append((a, b))
            continue
        # The midpoint first, then two anchors beside it and the two quarter points; a split spends one anchor.
        # Each probe is looked up near its aligned position (views differ from base by small edits), then the
        # midpoint anywhere in range (a shifted view). When no probe is found (edits on every probe point, or a
        # shift beyond _DELTA_NEAR) the range is still split at its midpoint, without a match: each half is
        # probed again, the left half aligned on the left end, the right half on the right end (C-level finds
        # only), so edits placed on one probe lattice never keep a long range whole.
        budget -= 1
        q = -1
        k = (a + b) // 2
        for mid in (k, k - 2 * _ANCHOR, k + 2 * _ANCHOR, (3 * a + b) // 4, (a + 3 * b) // 4)[:_DELTA_PROBES]:
            e = mid + o
            q = base.find(v[mid - h:mid + h], max(c, e - _DELTA_NEAR), min(d, e + _DELTA_NEAR))
            if q >= 0:
                break
        if q < 0 and wide > 0:
            wide -= 1
            mid = k
            q = base.find(v[mid - h:mid + h], c, d)
        if q < 0:
            todo.append((a, k, c, d, o))
            todo.append((k, b, c, d, d - b))
            continue
        ls = _match_len(base, q, v, mid - h, min(q - c, mid - h - a), -1)
        rp = _match_len(base, q + 2 * h, v, mid + h, min(d - q - 2 * h, b - mid - h), 1)
        o = q - mid + h
        todo.append((a, mid - h - ls, c, q - ls, o))
        todo.append((mid + h + rp, b, q + 2 * h + rp, d, o))
    return regions


def _clip_ok(v, w, cut, lo, hi):
    """True when the separator at cut sits inside one compound (letters or digits on both sides) and v[lo:hi]
    (the kept side next to it, inside the same run) holds no two adjacent separators (w: the _SEP_TBL view of
    v), so no compound starts or ends within _CLIP_SPAN characters of the cut: the compound that the cut
    shortens stays longer than any entry (also without its separators)."""
    return v[cut - 1].isalnum() and v[cut + 1].isalnum() and w.find("--", max(0, lo - 1), hi + 1) < 0


def _left_bound(w, i, j):
    """On a _SEP_TBL view w: the start of the sub-run that ends at j, when it starts in w[i:j] (just after a
    non-compound character, or just after two adjacent separators), else -1 (C-level rfind)."""
    s, d = w.rfind(" ", i, j), w.rfind("--", i, j)
    return max(s, d + 1) + 1 if s >= 0 or d >= 0 else -1


def _right_bound(w, i, j):
    """On a _SEP_TBL view w: the end of the sub-run that starts at i, when it ends in w[i:j] (just before a
    non-compound character, or just before two adjacent separators), else -1 (C-level find)."""
    s, d = w.find(" ", i, j), w.find("--", i, j)
    return min(s, d) if s >= 0 and d >= 0 else max(s, d)


def _run_bounds(w, a, b, win=_RUN_WIN):
    """(lo, hi): range [a, b) of the _SEP_TBL view w widened to whole sub-runs of compound characters, read
    from a window of win (default _RUN_WIN) characters on each side only (C-level find/rfind). A sub-run ends at a
    non-compound character or at two adjacent separators: _CCOMP_RE never matches across either, and the
    regex scan resumes on the far side of each exactly as on a fresh string, so the compounds of a run are the
    compounds of its sub-runs. A side that holds no sub-run boundary within its window is None: that sub-run
    reaches more than win - 2 characters past the range (a two-separator boundary must lie inside the window).
    With win = _CLIP_FINE + 2 the result is exact whenever the widened range is at most _CLIP_FINE long, and
    some side is None or the widened range is longer than _CLIP_FINE otherwise, as with the default window."""
    n = len(w)
    x = max(0, a - win)
    lo = _left_bound(w, x, a)
    lo = lo if lo >= 0 else (0 if x == 0 else None)
    y = min(n, b + win)
    hi = _right_bound(w, b, y)
    hi = hi if hi >= 0 else (n if y == n else None)
    return lo, hi


def _alnum_back(w, a):
    """The largest x <= a - _DENY_MAX such that w[x:a] holds at least _DENY_MAX letters or digits (w: the
    _SEP_TBL view, so every other character reads "-" or " "; C-level counts, a few steps), or 0: a window of
    _DENY_MAX separator-free characters that meets a range at a starts inside w[x:a] (at most _CLIP_MARGIN
    characters back over single separators, fewer where separators are sparse)."""
    x = a - _DENY_MAX
    while x > 0:
        got = a - x - w.count("-", x, a) - w.count(" ", x, a)
        if got >= _DENY_MAX:
            return x
        x -= _DENY_MAX - got
    return 0


def _alnum_fwd(w, b):
    """The mirror of _alnum_back: the smallest y >= b + _DENY_MAX such that w[b:y] holds at least _DENY_MAX
    letters or digits, or len(w)."""
    n = len(w)
    y = b + _DENY_MAX
    while y < n:
        got = y - b - w.count("-", b, y) - w.count(" ", b, y)
        if got >= _DENY_MAX:
            return y
        y += _DENY_MAX - got
    return n


def _clip_lo(v, w, a, lo):
    """Start of the kept piece left of a range at a whose sub-run starts at lo (None: more than _RUN_WIN
    characters before a). The last separator before a - _CLIP_MARGIN is searched in the window first; only
    when that gives no valid cut is the sub-run start located exactly (w: the _SEP_TBL view of v, every
    separator read as "-")."""
    x = _alnum_back(w, a)
    if lo is None:
        w0 = a - _RUN_WIN
        cut = w.rfind("-", w0, x)
        if cut > w0 and _clip_ok(v, w, cut, cut + 1, cut + 1 + _CLIP_SPAN):
            return cut + 1
        lo = max(0, _left_bound(w, 0, a))
    if x > lo:
        cut = w.rfind("-", lo, x)
        if cut > lo and _clip_ok(v, w, cut, cut + 1, cut + 1 + _CLIP_SPAN):
            return cut + 1
    return lo


def _cut_lo(v, w, a):
    """_clip_lo(v, w, a, lo) for the sub-run start lo that _run_bounds(w, a, a) gives, without locating lo
    first: the last separator before a - _CLIP_MARGIN within _RUN_WIN characters (C-level rfind) is the cut
    that _clip_lo takes whenever nothing between it and a ends the sub-run (no white space, no two adjacent
    separators) and _clip_ok holds there; otherwise lo is located and _clip_lo decides."""
    x = _alnum_back(w, a)
    w0 = max(0, a - _RUN_WIN)
    cut = w.rfind("-", w0, x) if x > w0 else -1
    if cut > w0 and _left_bound(w, cut, a) < 0 and _clip_ok(v, w, cut, cut + 1, cut + 1 + _CLIP_SPAN):
        return cut + 1
    return _clip_lo(v, w, a, _run_bounds(w, a, a)[0])


def _cut_hi(v, w, b):
    """_clip_hi(v, w, b, hi) for the sub-run end hi that _run_bounds(w, b, b) gives; the mirror of _cut_lo (the
    cut must leave a compound character before the sub-run end)."""
    y = _alnum_fwd(w, b)
    cut = w.find("-", y, b + _RUN_WIN - 1)
    if 0 <= cut < len(w) - 1 and w.find(" ", b, cut + 2) < 0 and w.find("--", b, cut + 3) < 0 and _clip_ok(
            v, w, cut, cut - _CLIP_SPAN, cut):
        return cut
    return _clip_hi(v, w, b, _run_bounds(w, b, b)[1])


def _clip_hi(v, w, b, hi):
    """End of the kept piece right of a range at b whose sub-run ends at hi (None: more than _RUN_WIN
    characters after b); the mirror of _clip_lo."""
    y = _alnum_fwd(w, b)
    if hi is None:
        w1 = b + _RUN_WIN - 1
        cut = w.find("-", y, w1)
        if cut >= 0 and _clip_ok(v, w, cut, cut - _CLIP_SPAN, cut):
            return cut
        hi = _right_bound(w, b, len(w))
        hi = len(w) if hi < 0 else hi
    if y < hi:
        cut = w.find("-", y, hi)
        cut = hi if cut < 0 else cut
        if cut < hi - 1 and _clip_ok(v, w, cut, cut - _CLIP_SPAN, cut):
            return cut
    return hi


def _delta_compounds(base, v, skip=None, regions=None):
    """_compounds(v) minus compounds that v shares with base: only the ranges of _delta_regions are read, each
    widened to whole sub-runs of compound characters (letters, digits, "-", "_", "."; two adjacent separators
    end a sub-run, see _run_bounds; C-level find/rfind on the _SEP_TBL view, translated once), so every
    compound left out lies inside a sub-run of v that sits strictly inside a stretch
    that occurs verbatim in base (with the same non-compound character on each side), which is a run of base,
    and its compounds are compounds of base too. skip, when given, is the run set of base (an ASCII base view):
    a run of those ranges that is also a run of base has only compounds of base and is dropped in C before
    the regex (so a range that still spans unchanged text costs one translate/split/set difference). ASCII v;
    a decoded, markup-stripped, comment-stripped or folded view of a long text costs its changed runs,
    wherever and however many they are. Ranges closer than 2 * _CLIP_MARGIN are read as one. A sub-run longer than
    _CLIP_FINE (a whitespace-compacted view glues a whole separated text into one run) is cut around each
    range instead: from just after the last separator ("-", "_" or ".") with at least _DENY_MAX letters or
    digits between it and the range (_alnum_back; at most _CLIP_MARGIN characters back over single separators)
    to just before the mirror separator after it (_alnum_fwd; the sub-run end where there is none, located in
    a narrow window first, see _cut_lo / _cut_hi). Every cut sits at a real separator, so
    each kept piece starts and ends at a real sub-run boundary (an entry that ends there is a right-boundary
    hit through the separated tails anyway) and is longer than any entry (no new whole token); every window
    of _DENY_MAX separator-free characters that meets a range lies inside the kept piece, and every other
    window lies inside a stretch that occurs verbatim in base, so it is a window of a base compound.
    When skip is given and the runs of v outside skip (C-level translate/split/set difference) hold at most
    _RUNDIFF_CHARS characters (each edit cuts or glues a short run), the result is the compounds of those new
    runs alone: the compounds of a run depend on that run only, so that is exactly _compounds(v) minus the
    compounds of the runs in skip, with no anchor per edit. That is tried at once when skip has at most
    _RUNDIFF_RUNS runs (a cheap split); otherwise a trial pass of _delta_regions (few anchors, long ranges)
    reads a view with few edits, and only a dense edit stream that runs it out of anchors tries the new runs
    (a view whose length differs from base by more than _DELTA_SKEW tries them at once: that many changed
    characters are, as a rule, more edits than the trial anchors; either way only the cost differs). A view
    whose edits glue long runs is split in full (_delta_regions down to _DELTA_FINE). regions, when given, are
    such ranges already known (the glue points of a view built from base by deletions alone, _glue_points).
    The result is a superset, not an exact difference: a kept piece may also hold a compound that lies wholly in
    unchanged text (1 of 1,008 clip-margin cases in the Delta-8 replay, the same as the parent), which can only
    add a hit, never drop one (0 false negatives)."""
    if regions is None:
        if skip is None or (len(skip) > _RUNDIFF_RUNS and abs(len(v) - len(base)) <= _DELTA_SKEW):
            regions = _delta_regions(base, v, True)
        if regions is None:
            if skip is not None:
                new = set(filterfalse(skip.__contains__, v.translate(_WIDE_TBL).split()))
                if sum(map(len, new)) <= _RUNDIFF_CHARS:
                    return _compounds(v, runs=new)
            regions = _delta_regions(base, v)
    # Ranges closer than 2 * _CLIP_MARGIN are read as one (a range may cover unchanged text; the pieces kept
    # around two such ranges reach up to _CLIP_MARGIN characters towards each other, so they would overlap or
    # nearly touch anyway), so each piece costs one widening and a dense edit stream costs a few widenings.
    spans = []
    for a, b in sorted(regions):
        if spans and a - spans[-1][1] < 2 * _CLIP_MARGIN:
            spans[-1][1] = max(spans[-1][1], b)
        else:
            spans.append([a, b])
    w = v.translate(_SEP_TBL) if spans else v
    pieces = []
    n, win = len(w), _CLIP_FINE + 2
    for a, b in spans:
        # _run_bounds(w, a, b, win), inline (one C-level find/rfind pair per side).
        x = a - win if a > win else 0
        s, d = w.rfind(" ", x, a), w.rfind("--", x, a)
        lo = max(s, d + 1) + 1 if s >= 0 or d >= 0 else (0 if x == 0 else None)
        y = b + win if b + win < n else n
        s, d = w.find(" ", b, y), w.find("--", b, y)
        hi = min(s, d) if s >= 0 and d >= 0 else max(s, d)
        hi = hi if hi >= 0 else (n if y == n else None)
        if lo is None or hi is None or hi - lo > _CLIP_FINE:
            # A side found within the narrow window is exact (its nearest boundary), else _cut_lo/_cut_hi.
            lo = _cut_lo(v, w, a) if lo is None else _clip_lo(v, w, a, lo)
            hi = _cut_hi(v, w, b) if hi is None else _clip_hi(v, w, b, hi)
        if pieces and lo <= pieces[-1][1]:
            pieces[-1][1] = max(pieces[-1][1], hi)
        else:
            pieces.append([lo, hi])
    return _compounds(" ".join(v[lo:hi] for lo, hi in pieces), skip)


def _subsumed(m, v, got, deep):
    """The compounds got of the plain view v that deny_hits may read as subsumed by the deep views (window-
    scanned anyway): got itself when the compacted v, or its v54 fold (which only deletes quote + quote
    sequences, never a compound character), is one of the deep views; else the compounds of got longer than
    _CLIP_RUN (the _SUBSUME_MAX longest) that occur verbatim in one of the _SUBSUME_VIEWS deep views closest in
    length to v, each located by its first _ANCHOR characters (at most _SUBSUME_TRIES C-level finds per
    compound and view, each confirmed by one C-level startswith); else an empty tuple. A compound holds no white
    space and no two adjacent separators, so a verbatim copy lies inside one sub-run of that deep view and its
    spans inside a span of it, exactly as for a compacted view that is a deep view."""
    sq = m._squeeze(v)
    if sq in deep or _fold_exact(m, sq) in deep:
        return got
    longs = sorted(compress(got, map(_CLIP_RUN.__lt__, map(len, got))), key=lambda c: (-len(c), c))
    if not longs:
        return ()
    n = len(v)
    near = sorted(deep, key=lambda d: abs(len(d) - n))[:_SUBSUME_VIEWS]
    out = set()
    for c in longs[:_SUBSUME_MAX]:
        head = c[:_ANCHOR]
        for d in near:
            p, k = d.find(head), 0
            while p >= 0 and k < _SUBSUME_TRIES and not d.startswith(c, p):
                p, k = d.find(head, p + 1), k + 1
            if p >= 0 and k < _SUBSUME_TRIES:
                out.add(c)
                break
    return out


def deny_hits(text, web=False):
    """Distinct denylisted strings. Whole tokens: every lowercase alphanumeric run, every dotted/dashed/
    underscored compound and its separator-free form (any length). Longer entries also inside the
    separator-joined spans of those compounds (_sub_hits). Views: raw, decoded, markup-stripped and cleaned
    (_plain_views; non-ASCII views also lowercased); with web=True also every v54 folded/comment-stripped/
    decoded view (string concatenation, comment-split tokens) and every space-preserving fold view
    (_js_fold_views: 'ab' + 'cd' + ' ' + 'x' reads 'abcd x'), both composed with decode, _clean and the
    tag strip (_fold_sources, _deep_views). One regex pass per view; everything after it works on the distinct
    compounds, joined by NUL (C-level). CRC-32 prefilter, SHA-256 confirmation. Right-boundary entries are also
    matched at the end of every separator-free sub-run of a separated compound (prefix + entry + "-", "_" or
    "." + word), where the separator is the boundary (one C-level suffix check; a boundary inside a sub-run is a
    boundary inside its span too and is read by _sub_hits)."""
    m = v54()
    dec = m.decoded_view(text)
    plain = _plain_views(text, dec)
    prov = {}
    if web:
        memo = {}
        plain += [v for v in _js_fold_views(text, dec, memo) if v not in plain]
    deep = [v for v in _deep_views(text, dec, memo, prov) if v not in plain] if web else []
    # With web=True the deep views hold the whitespace-compacted raw and decoded text, whose spans contain every
    # span of the raw and decoded views, so those two are not window-scanned twice; and a compound of any other
    # plain view (markup-stripped, cleaned) that is also a compound of the raw or decoded view has the very same
    # spans, so only the compounds that view adds are window-scanned (each span about once in total). Any plain
    # view (raw, decoded, markup-stripped, cleaned or space-preserving fold) whose compacted form really is one
    # of the deep views is subsumed the same way: compacting only glues its compounds to their neighbours, so
    # each of its spans lies inside a span of that deep view, which is window-scanned anyway (its compounds
    # still give whole tokens, and their separator-free tails are checked for right-boundary entries). When
    # the text holds no white space the compacted form IS that plain view and is scanned as such. A view that
    # adds no compound needs no such check (it is compacted only when it adds one).
    comps, span_comps, base = set(), set(), set()
    base_runs = {}
    np = len(plain)
    views = plain + deep
    for i, v in enumerate(views):
        # Secondary plain views (decoded, markup-stripped, cleaned, folded) and secondary deep views are
        # delta-sliced against a view already read in the same section: a compound they share with that base
        # view is already in comps and in span_comps (or subsumed), so only the compounds they add are read.
        # The run set of each ASCII base view is kept (base_runs), so a delta range that still spans unchanged
        # text (many scattered edits) drops the runs it shares with that base view in C before any regex pass.
        if i == 0 or i == np:
            runs = _runs(v) if v.isascii() else None
            base_runs[i] = runs
            got = _compounds(v, runs=runs)
        elif not v.isascii():
            got = _compounds(v)
        else:
            # Against the view already read in the same section that is closest in length (the latest on a tie):
            # views usually differ by one transform, and two views built by the same transforms from the raw and
            # the decoded text (or with and without one strip) differ only at those sites, so a near-equal
            # length finds them; every compound of every view already read is in comps and in span_comps, or
            # subsumed, so any of them is a valid base.
            # A tag-stripped deep view whose source view was already read in this section is read against that
            # source at its known deletion sites (_deep_views prov) instead, unless the closest view is within
            # _DELTA_SKEW characters (a near copy: its few differences are cheaper); so is a deep view that is
            # exactly the closest view with its tags or comments deleted (_deletion_of).
            lo = 0 if i < np else np
            n = len(v)
            bv = min(reversed(views[lo:i]), key=lambda x: abs(len(x) - n))
            src = rx = None
            if i > np and abs(len(bv) - n) > _DELTA_SKEW:
                src, rx = prov.get(v), _TAG_RE
                if src is None or src not in views[np:i]:
                    rx = _deletion_of(m, bv, v, memo)
                    src = bv if rx is not None else None
            if src is not None:
                pts = _glue_points(src, rx)
                if len(pts) * 8 * _CLIP_MARGIN < n:
                    got = _delta_compounds(src, v, base_runs[lo], [(p, p) for p in pts])
                else:
                    # Dense glue points: v is read in full instead, and every compound of src outside the
                    # deleted stretches (whose own compounds are those of the stretches read alone: each starts
                    # with "<" or "/" and ends with ">", "/", a line end or the text end) lies verbatim inside a
                    # run of v, so its spans lie inside a span of v: it leaves the window scan for the tail
                    # checks of base (as a subsumed compound), and each span is read about once.
                    got = _compounds(v)
                    inside = _compounds(" ".join(map(methodcaller("group"), rx.finditer(src))))
                    moved = span_comps.intersection(_compounds(src)).difference(inside)
                    span_comps -= moved
                    base |= moved
            else:
                got = _delta_compounds(bv, v, base_runs[lo])
        if not v.isascii():
            got |= _compounds(v.lower())
        comps |= got
        sub = _subsumed(m, v, got, deep) if i < np and deep and sum(map(len, got)) > _CLIP_RUN else ()
        if sub is got:
            base |= got
        elif sub:
            base |= sub
            span_comps |= got - base
        elif base and i < np:
            span_comps |= got - base
        else:
            span_comps |= got
    if not comps:
        return 0
    # Whole-token candidates: a compound without separators longer than every entry can neither be one nor
    # hold one as a whole token (its windows are read by _sub_hits), so it is not lowered and split again.
    # All filters below are C-level (map/compress/filterfalse). Compounds are ASCII (_CCOMP_RE), so the tokens
    # are built as ASCII bytes (C-level bytes translate/split, no str.encode per token), and only tokens of an
    # entry length are kept (one set of candidates).
    comps = list(comps)
    sep_comps = list(filterfalse(str.isalnum, comps))
    short = filter(str.isalnum, compress(comps, map(_DENY_MAX.__ge__, map(len, comps))))
    parts = ["\x00".join(short).encode("ascii").lower()]
    # A compound holding a separator is one separated run (every compound is letters/digits runs joined by
    # single separators, see _CCOMP_RE), so its tokens are the compound itself, its sub-runs and its
    # separator-free form: C-level translate/split, no regex pass.
    # Only a compound of at most 2 * _DENY_MAX - 1 characters can be an entry itself or without its separators
    # (a separator sits between two letters or digits), so longer ones give their sub-runs alone.
    if sep_comps:
        sep_low = "\x00".join(sep_comps).encode("ascii").lower()
        few = "\x00".join(compress(sep_comps, map((2 * _DENY_MAX - 1).__ge__, map(len, sep_comps))))
        few = few.encode("ascii").lower()
        parts += [few, sep_low.translate(_SEP_NUL_B), few.translate(None, _SEP_CHARS_B)]
    toks = b"\x00".join(parts).split(b"\x00")
    cands = list(set(compress(toks, map(_DENY_LENS.__contains__, map(len, toks)))))
    crcs = list(map(zlib.crc32, cands))
    hit = set()
    if not _DENY_CRC.isdisjoint(crcs):
        crc_ok = compress(cands, map(_DENY_CRC.__contains__, crcs))
        hit = {t for t in crc_ok if hashlib.sha256(t).hexdigest()[:32] in _DENY_SHA}
    # Separator-free spans of the compounds (only letters, digits and NUL remain: split, keep >= _SUB_MIN).
    spans = set("\x00".join(span_comps).translate(_SEP_DEL).split("\x00"))
    spans = list(compress(spans, map((_SUB_MIN).__le__, map(len, spans))))
    # A separator ends every sub-run of a separated compound: a right-boundary entry that ends there is an
    # entry-long suffix of that sub-run (prefix + entry + "-" + word). Compacting glues a subsumed compound to
    # the next word ("ab" + entry + " cd" -> one run), which only matters for a right-boundary entry at the very
    # end of that compound: its separator-free tail is checked the same way. Every other boundary (a digit or
    # camelCase hump after the entry) sits inside a span and is read by _sub_hits.
    separated = "\x00".join(filterfalse(str.isalnum, span_comps)).encode("ascii")
    tails = separated.lower().translate(_SEP_NUL_B).split(b"\x00") if separated else []
    if base:
        tails += "\x00".join(base).encode("ascii").translate(None, _SEP_CHARS_B).lower().split(b"\x00")
    return len(hit | _sub_hits(spans) | _rb_suffix_hits(tails))


def _rb_suffix_hits(words):
    """Right-boundary entries (_SUB_RB) that are the entry-long suffix of one of the given lowercase words
    (ASCII bytes; distinct C-level suffix slices, CRC-32, then SHA-256)."""
    hit = set()
    for size, crcs in _RB_CRC:
        longer = compress(words, map(size.__le__, map(len, words)))
        sfx = list(set(map(itemgetter(slice(-size, None)), longer)))
        got = list(map(zlib.crc32, sfx))
        if crcs.isdisjoint(got):
            continue
        for w in compress(sfx, map(crcs.__contains__, got)):
            if hashlib.sha256(w).hexdigest()[:32] == _SUB_FULL[(size, zlib.crc32(w))]:
                hit.add(w)
    return hit


def money_unlabelled(text, js=False):
    """Lines holding a money amount (any case, "$ 50", "USD  50", "50 RM") without [simulated] on the same line,
    on the raw, decoded ("&#36;50"), markup-stripped and cleaned (NFKC) views. With js=True the raw view has
    its JS escapes blanked first, so the hex digits of an escape never read as an amount (the decoded view still
    holds the decoded text), and the raw and decoded views are also read with JS comments stripped (the
    JS-aware views of v54 js_comment_views, including Annex-B HTML-like comments, so a [simulated] label inside
    a trailing comment opened by an HTML comment marker no longer labels the line) and then
    with adjacent string literals folded (_JS_CAT_RE: the spaces inside the literals are kept, so "cost USD " +
    "500", "price " + "50" + " RM only" and "$" /*c*/ + "500" read "cost USD 500", "price 50 RM only" and
    "$500", also across line breaks, indentation and blank lines next to the "+"). The earlier view (all spaces
    dropped, then folded) is still read as well, on the text with and without comments, so no amount found
    before is missed ("$" + "  500"), and so is that view folded across line breaks next to the "+"; the
    earlier narrow fold (_JS_CAT8_RE) is kept as well, so a label that the wide fold joins onto an amount line
    from a later line never hides an amount found before. The cleaned decoded view (_clean:
    NUL and default-ignorables removed, NFKC) is folded too, and every folded view holding a tag opener is also
    read tag-stripped, so "$" + "&#8203;500", "\\uff04" + "500" and "$" + "<b>500</b>" read "$500". Identical
    sources (escape-free text: raw, decoded and cleaned are the same) are stripped and folded once."""
    m = v54()
    dec = m.decoded_view(text)
    raw = m._JS_ESC_RE.sub(" ", text) if js else text
    vs = _plain_views(raw, dec)
    if js:
        srcs = []
        for v in (raw, dec, _clean(dec)):
            if v not in srcs:
                srcs.append(v)
        for v in list(srcs):
            if _has_comment(m, v):
                # JS-aware views only (js_scan ends with the literal-unaware strip, which could cut a label out
                # of a string literal); the default JS-aware strip when the scan refuses the text.
                jv = _js_scan(m, v)[0]
                _add_new(srcs, jv[:-1] if jv else (m.strip_comments(v),))
        for v in srcs:
            nosp = v.replace(" ", "")
            cat = "+" in nosp
            folds = (_JS_CAT8_RE.sub("", v), _JS_CAT_RE.sub("", v), _JS_CAT_RE.sub("", nosp)) if cat else ()
            for f in (v, m._fold(nosp)) + folds:
                for x in (f, _strip_markup(f) if "<" in f else f):
                    if x not in vs:
                        vs.append(x)
    n = 0
    for v in vs:
        if _money_possible(v):
            n += sum(1 for line in v.split("\n") if _MONEY_RE.search(line) and SIM not in line)
    return n


def _money_possible(v):
    """False only when _MONEY_RE cannot match anywhere in v: every match holds an ASCII digit and either "$" or
    a currency code, and under re.I a code letter only matches what case-folds to it (C-level containment
    checks on the lowercased, or for non-ASCII text the case-folded, view)."""
    if not any(map(v.__contains__, _DIGITS)):
        return False
    if "$" in v:
        return True
    f = v.lower() if v.isascii() else v.casefold()
    return "usd" in f or "myr" in f or "rm" in f


def hygiene(data, allow_zh=False):
    """(ok, reason). LF only, single trailing LF, 0 CR, 0 TAB, strict UTF-8; non-ASCII only when allow_zh and
    only inside the ZH explainer section, and there only assigned CJK Unified Ideographs or the fixed Chinese
    punctuation list (_CJK_CLASS)."""
    if b"\r" in data or b"\t" in data or not data.endswith(b"\n") or data.endswith(b"\n\n") or len(data) < 2:
        return False, "lf_cr_tab"
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        return False, "utf8"
    if text.isascii():
        return True, ""
    if not allow_zh:
        return False, "non_ascii"
    lo = text.find("\n" + KIT_SECTIONS[2] + "\n")
    hi = text.find("\n## ", lo + 1) if lo >= 0 else -1
    if lo < 0 or hi < 0:
        return False, "zh_section"
    if not (text[:lo].isascii() and text[hi:].isascii()):
        return False, "non_ascii_outside_zh"
    sect = text[lo:hi]
    bad = _ZH_BAD_RE.search(sect) is not None or any(
        unicodedata.category(ch) == "Cn" for ch in set(sect) if ord(ch) > 0x7F)
    return (not bad), ("zh_codepoints" if bad else "")


def cjk_ok(ch):
    """True for a non-ASCII character that G9 allows inside the ZH section."""
    return _CJK_OK_RE.fullmatch(ch) is not None and unicodedata.category(ch) != "Cn"


# ------------------------------------------------------------------------------------------ sensitivity


def sens_rows(cost):
    """Python mirror of app.js sensRows(): integer thousandths of a dollar."""
    gift = round(cost["avg_donation_usd"] * 1000)
    fee = round(cost["avg_donation_usd"] * cost["payment_fee_rate"] * 1000 + cost["payment_fee_fixed_usd"] * 1000)
    host = round(cost["hosting_usd"] * 1000)
    return [{"donors": n, "gross": n * gift, "fees": n * fee, "hosting": host, "net": n * (gift - fee) - host,
             "label": cost["label"]} for n in cost["donor_points"]]


def money(mills):
    """Python mirror of app.js money(): half-up to cents."""
    c = (abs(mills) + 5) // 10
    return ("-" if mills < 0 else "") + "%d.%02d" % (c // 100, c % 100)


def _usd(s):
    neg = s.startswith("-")
    return ("-$" + s[1:]) if neg else "$" + s


def check_sensitivity(js, cost_summary, protocol):
    """(ok, rows as strings, errors)."""
    errs = []
    m = v54()
    try:
        cost = m.extract_json_block(js, "COST")
    except ValueError:
        return False, [], ["cost_block"]
    want_keys = {"avg_donation_usd", "payment_fee_rate", "payment_fee_fixed_usd", "hosting_usd", "donor_points",
                 "label"}
    if not isinstance(cost, dict) or set(cost) != want_keys:
        return False, [], ["cost_keys"]
    try:
        a = cost_summary["assumptions"]
        arch = [x for x in cost_summary["architectures"] if x.get("key") == "static_cached_classical"]
        if len(arch) != 1:
            return False, [], ["cost_summary_arch"]
        arch = arch[0]
        if (cost["avg_donation_usd"] != a["avg_donation_usd"] or cost["payment_fee_rate"] != a["payment_fee_rate"]
                or cost["payment_fee_fixed_usd"] != a["payment_fee_fixed_usd"]
                or cost["hosting_usd"] != arch["monthly_infra_total_usd"]):
            errs.append("cost_constants")
        if tuple(cost["donor_points"]) != DONOR_POINTS or cost["label"] != SIM:
            errs.append("cost_points_or_label")
        rows = sens_rows(cost)
        r25 = [r for r in rows if r["donors"] == 25]
        if (len(r25) != 1 or r25[0]["net"] != NET_25_MILLS
                or r25[0]["net"] != round(arch["net_to_shelters_donor_only_usd"] * 1000)
                or r25[0]["gross"] != round(arch["gross_donations_usd"] * 1000)
                or r25[0]["fees"] != round(arch["donor_payment_processing_usd"] * 1000)
                or 25 != round(arch["expected_donors"])
                or round(a["donor_conversion_rate"] * a["mau"]) != 25):
            errs.append("net_25")
    except (KeyError, TypeError, AttributeError):
        return False, [], ["cost_summary_shape"]
    text_rows = [[str(r["donors"]), money(r["gross"]), money(r["fees"]), money(r["hosting"]), money(r["net"]),
                  r["label"]] for r in rows]
    # The JS formula is pinned: changing app.js sensRows()/money() without this mirror fails the gate.
    b, e = "/*SENS-FN-BEGIN*/", "/*SENS-FN-END*/"
    if js.count(b) != 1 or js.count(e) != 1 or js.index(b) > js.index(e):
        errs.append("sens_fn_marker")
    elif hashlib.sha256(js[js.index(b):js.index(e) + len(e)].encode("ascii")).hexdigest() != SENS_FN_SHA256:
        errs.append("sens_fn_pin")
    compact = v54().compact(js)
    if 'cell("td",r.label)' not in compact or "sensrows(cost)" not in compact.lower():
        errs.append("sens_render")
    for tr in text_rows:
        line = "| %s | %s | %s | %s | %s | %s |" % (tr[0], _usd(tr[1]), _usd(tr[2]), _usd(tr[3]), _usd(tr[4]), SIM)
        if protocol.count(line + "\n") != 1:
            errs.append("protocol_row_" + tr[0])
    return not errs, text_rows, errs


# -------------------------------------------------------------------------------------------- page checks


def check_steps(js, html):
    """(required steps, total steps, errors) for the M7 lab count: every scripted step names an interactive
    control present in index.html and wired in app.js for its event."""
    m = v54()
    try:
        steps = m.extract_json_block(js, "STEPS")
    except ValueError:
        return 0, 0, ["steps_block"]
    if not isinstance(steps, list) or not steps:
        return 0, 0, ["steps_shape"]
    controls = {mm.group(2): mm.group(1) for mm in _ID_ATTR_RE.finditer(html)}
    low = m.compact(js).lower()
    ids_loop = low.find("varids=[")
    ids_text = low[ids_loop:low.find("]", ids_loop)] if ids_loop >= 0 else ""
    errs = []
    seen = set()
    for st in steps:
        if not isinstance(st, dict) or set(st) != {"control", "event", "required"}:
            errs.append("step_shape")
            continue
        c, ev, req = st["control"], st["event"], st["required"]
        if not isinstance(c, str) or c in seen or c not in controls or ev not in STEP_EVENTS or req not in (True,
                                                                                                          False):
            errs.append("step_" + str(c))
            continue
        seen.add(c)
        wired = '$("%s").addeventlistener("%s"' % (c, ev) in low or (ev in ("input", "change") and
                                                                      '"%s"' % c in ids_text)
        if not wired:
            errs.append("unwired_" + c)
    req = sum(1 for st in steps if isinstance(st, dict) and st.get("required") is True)
    return req, len(steps), errs


def check_metrics(js, protocol, req, total):
    errs = []
    try:
        metrics = v54().extract_json_block(js, "METRICS")
    except ValueError:
        return ["metrics_block"]
    if not isinstance(metrics, list) or tuple(x.get("id") if isinstance(x, dict) else None
                                              for x in metrics) != METRIC_IDS:
        return ["metrics_ids"]
    for x in metrics:
        want = "MEASURED_LAB" if x["id"] == "M7" else UNMEASURED
        kind = "lab" if x["id"] == "M7" else "field"
        if x.get("status") != want or x.get("kind") != kind or x.get("key") != x["id"].lower():
            errs.append("metric_" + x["id"])
    rows = [ln for ln in protocol.split("\n") if ln.startswith("| M")]
    if tuple(r.split(" | ")[0][2:] for r in rows) != METRIC_IDS:
        errs.append("protocol_metric_rows")
    else:
        for r in rows[1:]:
            cells = [c.strip() for c in r.strip("|").split("|")]
            if len(cells) != 6 or cells[2] != "field" or cells[3] != UNMEASURED or cells[4] != "-":
                errs.append("protocol_" + cells[0])
        if not rows[0].startswith(M7_DOC % (req, total)):
            errs.append("protocol_M7")
    return errs


def check_repro(js, files):
    errs = []
    m = v54()
    try:
        repro = m.extract_json_block(js, "REPRO")
    except ValueError:
        return ["repro_block"]
    if not isinstance(repro, list) or tuple((x.get("key"), x.get("value")) if isinstance(x, dict) else None
                                            for x in repro) != REPRO_EXPECTED:
        return ["repro_values"]
    weights = files[BUNDLE_WEIGHTS_REL]
    pref, size = REPRO_EXPECTED[0][1].split(" / ")
    if not (m.sha256_bytes(weights).startswith(pref) and len(weights) == int(size)):
        errs.append("repro_bundle")
    writeup = files[WRITEUP_REL].decode("utf-8", "replace")
    for key, val in REPRO_EXPECTED[1:5]:
        if val not in writeup:
            errs.append(key)
    return errs


def groupcv_verdict(data):
    """Verdict of the GroupCV report from the bytes G1 already read and pinned (no second disk read), with the
    same byte rules and strict JSON parsing as the ablation script's load_report."""
    abl = _exec_verified(ABL_REL, ABL_SHA256, "v54_groupcv_ablation_for_v55")
    if not isinstance(data, bytes) or len(data) > abl.MAX_REPORT_BYTES:
        return None
    if (any(b > 127 for b in data) or b"\r" in data or b"\t" in data or not data.endswith(b"\n")
            or data.endswith(b"\n\n")):
        return None
    try:
        rep = abl.check_report(json.loads(data.decode("ascii"), parse_constant=abl._reject_constant,
                                          object_pairs_hook=abl._no_dupes))
        return rep["verdict"] if rep.get("ok") else None
    except (ValueError, KeyError, AttributeError, TypeError):
        return None


def check_i18n_review(js, html):
    m = v54()
    try:
        d = m.extract_json_block(js, "I18N")
    except ValueError:
        return ["i18n_parse"]
    errs = list(m.check_i18n(d, html))
    if errs:
        return errs
    if tuple(sorted(d)) != tuple(sorted(LOCALES)):
        return ["locales"]
    for loc in ("ms", "zh"):
        if not d[loc].get("review_status", "").startswith(REVIEW_FLAG):
            errs.append("review_flag_" + loc)
    if REVIEW_FLAG in d["en"].get("review_status", REVIEW_FLAG):
        errs.append("review_flag_en")
    if 'data-i18n="review_status"' not in html:
        errs.append("review_flag_visible")
    for loc in LOCALES:
        for k, v in d[loc].items():
            if _MONEY_RE.search(v) and SIM not in v:
                errs.append("money_%s_%s" % (loc, k))
    for loc in LOCALES:
        for k in ("m8", "m9", "m10", "m11"):
            if k not in d[loc]:
                errs.append("metric_key_%s_%s" % (loc, k))
        if not d[loc].get("status_unmeasured", "").startswith(UNMEASURED):
            errs.append("status_unmeasured_" + loc)
    return errs


def check_kit(kit):
    """EN/BM/ZH explainer sections with [C1]..[C8] each exactly once and in order, BM/ZH review flags, the
    count-only weekly sheet header and no payment or contact column."""
    errs = []
    pos = [kit.find("\n" + s + "\n") for s in KIT_SECTIONS]
    if any(p < 0 for p in pos) or pos != sorted(pos) or any(kit.count("\n" + s + "\n") != 1 for s in KIT_SECTIONS):
        return ["kit_sections"]
    end = kit.find("\n## ", pos[-1])
    if end < 0:
        return ["kit_sections_end"]
    bounds = pos + [end]
    for i, s in enumerate(KIT_SECTIONS):
        body = kit[bounds[i]:bounds[i + 1]]
        idx = [body.find("\n- " + k + " ") for k in CONSENT_KEYS]
        if any(x < 0 for x in idx) or idx != sorted(idx) or any(body.count(k) != 1 for k in CONSENT_KEYS):
            errs.append("consent_keys_" + s.split()[1])
        if body.count("[C") != len(CONSENT_KEYS):
            errs.append("consent_extra_" + s.split()[1])
    if kit.count("\n" + SHEET_HEADER + "\n") != 1:
        errs.append("sheet_header")
    return errs + kit_table_errors(kit)


def kit_table_errors(kit):
    """Exactly one markdown table (the weekly sheet), and no table-like line names a personal or payment
    field (N-1)."""
    errs = []
    lines = kit.split("\n")
    heads = [lines[i - 1] for i in range(1, len(lines)) if _is_table_sep(lines[i])]
    if heads != [SHEET_HEADER]:
        errs.append("kit_tables")
    for ln in lines:
        if ln.lstrip().startswith("|") or ln.rstrip().endswith("|"):
            low = ln.lower()
            if any(w in low for w in _TABLE_FORBIDDEN):
                errs.append("kit_table_forbidden_column")
                break
    return errs


def _is_table_sep(line):
    """A markdown table delimiter row: only |, -, : and spaces, with at least one - and one |."""
    t = line.strip()
    return bool(t) and "-" in t and "|" in t and not t.strip("|-: ")


# ------------------------------------------------------------------------------------------------ G8 bench


def _splice(s, ins, n):
    """s with ins inserted at the n evenly spaced cut points len(s) * k // (n + 1), k = 1..n (n = 1: the
    midpoint)."""
    cuts = [len(s) * k // (n + 1) for k in range(n + 2)]
    return ins.join(s[a:b] for a, b in zip(cuts, cuts[1:]))


def _probe5(s, ins):
    """s with ins at the 5 probe points of the first _delta_regions split of a view of s: the midpoint m, m -
    2 * _ANCHOR, m + 2 * _ANCHOR and the two quarter points."""
    n = len(s)
    m = n // 2
    cuts = [0] + sorted((m - 2 * _ANCHOR, n // 4, m, m + 2 * _ANCHOR, 3 * n // 4)) + [n]
    return ins.join(s[a:b] for a, b in zip(cuts, cuts[1:]))


def bench_cases(ids=None, lengths=None, cased=None):
    """name -> (scanner, >= 72 KiB adversarial input) for every scanner the gate uses."""
    m = v54()
    syn = {"%09x" % (i * 7919) for i in range(10294)} | {"%032x" % (i * 104729) for i in range(10294)}
    ids = ids if ids is not None else syn
    lengths = lengths if lengths is not None else [9, 32]
    syn_cased = {i.upper() for i in syn}
    cased = cased if cased is not None else syn_cased
    low_ids = {i.lower() for i in ids}
    uniq = "".join("%06x" % i for i in range(13000))[:KIB72]
    toks5 = " ".join("%05d" % i for i in range(13000))[:KIB72]
    canary6 = "zzv55c"
    js_mix = (("ab'+'cd/" + "*x*/ ") * KIB72)[:KIB72]
    uniq_sp = " ".join("%06x" % i for i in range(11000))[:KIB72]
    # Delta-2 review probes (D2-I-1): one-ended separated compounds, two-ended comma/markup JS views, and a JS
    # comment/concatenation flood for the money scanner.
    uniq_sep = " ".join("%06x-%06x" % (i, i + 1) for i in range(5500))[:KIB72]
    uniq_comma = ",".join("%06x" % i for i in range(11000))[:KIB72]
    js_open, js_close = "/" + "*x*/'\\u0061'+'b'", "'c'+'\\u0064'/" + "*y*/"
    # Delta-3 review probes (D3-I-1): one edit at the midpoint, or 17 evenly spaced edits, of the two-ended
    # markup and separated probes; (D3-I-2) a literal/comment/tag concatenation flood for the web views and an
    # Annex-B comment flood for the money scanner.
    mk, sp = "<i>/" + "*m*/</i>", " /" + "*m*/ "
    lit_cmt = (('"x" /' + '*c*/ + "<b>y</b>" + ') * 3000)[:KIB72]
    # Delta-4 review probes (D4-I-1): edits on all 5 probe points of the first split, a midpoint edit, 5 probe
    # edits or 33 evenly spaced edits (more than _DELTA_ANCHORS) of a double-separator run, and a leading
    # comment that shifts the view by more than _DELTA_NEAR; (D4-I-2) indented multiline concatenation floods.
    uniq_dbl = "--".join("%06x" % i for i in range(11000))[:KIB72]
    cat_nl = ('"$" +\n        "1" ' * 6000)[:KIB72]
    # Delta-5 review probes (D5-I-1): 65 or 129 evenly spaced markup edits (more than the trial anchors, gaps
    # shorter than _DELTA_DIRECT) of a single-separator run and of a space-separated pair run, exactly 72 KiB.
    dash = "-".join("%06x" % i for i in range(11000))
    pair = " ".join("%06x-%06x" % (i, i + 1) for i in range(5500))

    def dense(run, n, ins=mk, ends=(js_open, js_close)):
        head, tail = "<b>" + ends[0] + " ", " " + ends[1] + "</b>"
        return head + _splice(run[:KIB72 - len(head) - len(tail) - n * len(ins)], ins, n) + tail
    # Delta-7 review probes (D7-I-1): 1,024 markup edits of the space-pair run and 1,500 / 1,800 tag edits (gaps
    # 46 / 38) of the single-separator run inside a plain concatenation, exactly 72 KiB.
    cat = ("'a' + 'b'", "'c' + 'd'")
    return {
        "ADV_1024_pair_mk": (lambda s: deny_hits(s, True), dense(pair, 1024, mk, cat)),
        "ADV_1500_tag3_dash": (lambda s: deny_hits(s, True), dense(dash, 1500, "<b>", cat)),
        "ADV_1500_36gap_tag3_dash": (lambda s: deny_hits(s, True), dense(dash, 1800, "<b>", cat)),
        "D2_65edit_single_dash_mk": (lambda s: deny_hits(s, True), dense(dash, 65)),
        "D2_65edit_spacepair_mk": (lambda s: deny_hits(s, True), dense(pair, 65)),
        "D2_129edit_single_dash_mk": (lambda s: deny_hits(s, True), dense(dash, 129)),
        "D2_129edit_spacepair_mk": (lambda s: deny_hits(s, True), dense(pair, 129)),
        # Delta-6 review probes (D6-I-1): 200 and 257 evenly spaced markup edits (gaps near _DELTA_FINE) of the
        # space-pair and single-separator runs, exactly 72 KiB.
        "ADV_200_pair": (lambda s: deny_hits(s, True), dense(pair, 200)),
        "ADV_257_pair": (lambda s: deny_hits(s, True), dense(pair, 257)),
        "ADV_257_dash": (lambda s: deny_hits(s, True), dense(dash, 257)),
        "Q1_5probe_markup_sep": (lambda s: deny_hits(s, True),
                                 "<b>" + js_open + " " + _probe5(uniq_sep[:73680], mk) + " " + js_close + "</b>"),
        "Q2_5probe_dblsep_markup": (lambda s: deny_hits(s, True),
                                    "<b>" + js_open + " " + _probe5(uniq_dbl[:73680], mk) + " " + js_close + "</b>"),
        "Q4_mid_dblsep_markup": (lambda s: deny_hits(s, True),
                                 "<b>" + js_open + " " + _splice(uniq_dbl[:73660], mk, 1) + " " + js_close + "</b>"),
        "Q5_33edit_dblsep_markup": (lambda s: deny_hits(s, True), "<b>" + js_open + " " + _splice(
            uniq_dbl[:73400], mk, 33) + " " + js_close + "</b>"),
        "P2_shift1200_mid_sep": (lambda s: deny_hits(s, True), js_open + " /" + "*" + "z" * 1200 + "*/ " + _splice(
            uniq_sep[:72480], sp, 1) + " " + js_close),
        "deny_js_multiline_cat_web": (lambda s: deny_hits(s, True), cat_nl),
        "money_js_multiline_cat": (lambda s: money_unlabelled(s, True), cat_nl),
        "F2_mid_markup_web": (lambda s: deny_hits(s, True),
                              "<b>" + js_open + " " + _splice(uniq_comma[:73668], mk, 1) + " " + js_close + "</b>"),
        "F3_mid_sep_web": (lambda s: deny_hits(s, True),
                           js_open + " " + _splice(uniq_sep[:73680], sp, 1) + " " + js_close),
        "F6_17edit_markup_web": (lambda s: deny_hits(s, True),
                                 "<b>" + js_open + " " + _splice(uniq_comma[:73668], mk, 17) + " " + js_close + "</b>"),
        "F7_17edit_sep_web": (lambda s: deny_hits(s, True),
                              js_open + " " + _splice(uniq_sep[:73680], sp, 17) + " " + js_close),
        "handle_lit_comment_tag_web": (lambda s: handle_hits(s, True), lit_cmt),
        "money_annexb_comments": (lambda s: money_unlabelled(s, True), (('"$1" <' + '!-- c\n') * 7000)[:KIB72]),
        "deny_sep_one_end_web": (lambda s: deny_hits(s, True), js_open + " " + uniq_sep[:73700]),
        "deny_comma_two_end_web": (lambda s: deny_hits(s, True), js_open + "," + uniq_comma[:73690] + "," + js_close),
        "deny_markup_two_end_web": (lambda s: deny_hits(s, True),
                                    "<b>" + js_open + " " + uniq_comma[:73680] + " " + js_close + "</b>"),
        "money_js_comment_cat": (lambda s: money_unlabelled(s, True), (("/" + '*c*/"a " + "b " ') * 4500)[:KIB72]),
        "deny_uniq_js_multi_web": (lambda s: deny_hits(s, True), "/" + "*x*/'\\u0061'+'b' " + uniq_sp[:KIB72 - 18]),
        "cased_syn_two_end_esc": (lambda s: cased_id_hits(s, syn_cased, [9, 32]),
                                  "\\u0061" + "0" * KIB72 + "\\u0062"),
        "cased_syn_zeros_esc": (lambda s: cased_id_hits(s, syn_cased, [9, 32]), "\\u0061" + "0" * KIB72),
        "ids_cs_zeros_esc": (lambda s: cased_id_hits(s, cased, lengths), "\\u0061" + "0" * KIB72),
        "scan_css_js": (lambda s: m.scan_css_js(s, s), ((("/" + "*u*/'+'da") + "ta") * KIB72)[:KIB72]),
        "deny_glued_hex": (deny_hits, uniq),
        "deny_prefix_flood": (deny_hits, (canary6 * KIB72)[:KIB72]),
        "deny_camel_flood": (deny_hits, ((canary6[:5] + "C") * KIB72)[:KIB72]),
        "deny_web_views": (lambda s: deny_hits(s, True), js_mix),
        "deny_escaped": (deny_hits, ("\\u007a" * KIB72)[:KIB72]),
        "host_web_views": (lambda s: host_hits(s, True), (("a'+'.co/" + "*x*/") * KIB72)[:KIB72]),
        "handle_web_views": (lambda s: handle_hits(s, True), (("'@'+'a/" + "*x*/") * KIB72)[:KIB72]),
        "money_entities": (money_unlabelled, ("&#36;1\n" * KIB72)[:KIB72]),
        "money_js_escapes": (lambda s: money_unlabelled(s, True), ("\\u0024 1 usd" * KIB72)[:KIB72]),
        "money_spaced_lower": (money_unlabelled, ("1  rm usd  " * KIB72)[:KIB72]),
        "nfkc_view": (nfkc_views, ("\uff21\u4e2d" * KIB72)[:KIB72]),
        "hygiene_zh_punct": (lambda s: hygiene(s.encode("utf-8"), True),
                             "a\n" + KIT_SECTIONS[2] + "\n" + ("\u4e2d\uff0c\u3002" * KIB72)[:KIB72] + "\n## x\n"),
        "deny_markup": (deny_hits, ("ab<b>cd</b>**e`" * KIB72)[:KIB72]),
        "deny_ignorables": (deny_hits, ("ab\\u200bcd&#173;" * KIB72)[:KIB72]),
        "host_markup_ignorables": (host_hits, (("a<i>." + "co</i>\\u200b." + "my ") * KIB72)[:KIB72]),
        "handle_ignorables": (handle_hits, ((" \\u200b" + "@" + "a<b>" + "@" + "</b>") * KIB72)[:KIB72]),
        "money_js_fold": (lambda s: money_unlabelled(s, True), ("\"$\"+\"1\" \\uff04" * KIB72)[:KIB72]),
        "kit_tables": (kit_table_errors, ("| a |\n|---|\n" * KIB72)[:KIB72]),
        "v54_urls_escapes": (m.count_external_urls, ("\\u" * KIB72)[:KIB72]),
        "v54_urls_entities": (m.count_external_urls, ("&#x" * KIB72)[:KIB72]),
        "v54_banned_ws": (m.count_banned, (" \t\n" * KIB72)[:KIB72]),
        "v54_banned_comments": (m.count_banned, (("/" + "*") * KIB72)[:KIB72]),
        "v54_banned_fold": (m.count_banned, ("'+'" * KIB72)[:KIB72]),
        "v54_privacy_at": (m.count_privacy, (("a" + "@" + "b" * 62 + ".") * 2000)[:KIB72]),
        "v54_html_tags": (m.check_html, ("<a" * KIB72)[:KIB72]),
        "v54_decode_named": (m.decoded_view, ("&am" * KIB72)[:KIB72]),
        "v54_net_tokens": (lambda s: m.count_tokens(s, NETWORK_TOKENS), ("fe tc h" * KIB72)[:KIB72]),
        "v54_sink_tokens": (lambda s: m.count_tokens(s, SINK_TOKENS, m.BANNED_CASE), ("in ne r" * KIB72)[:KIB72]),
        "timer_sink_flood": (timer_sink_hits, ((_TIMEOUT + "(function (") * KIB72)[:KIB72]),
        # Delta-6 review probes (D6-I-2): unclosed calls, unclosed function bodies and complete callbacks.
        "timer_unclosed_paren_flood": (timer_sink_hits, ((_TIMEOUT + "(") * KIB72)[:KIB72]),
        "timer_unclosed_brace_flood": (timer_sink_hits, ((_TIMEOUT + "(function () {") * KIB72)[:KIB72]),
        "timer_valid_fn_flood": (timer_sink_hits, ((_TIMEOUT + "(function () {}, 1);") * KIB72)[:KIB72]),
        # Delta-7 review probes (D7-I-2): slash and template-interpolation floods inside function bodies.
        "slash_flood": (timer_sink_hits, ((_TIMEOUT + "(function () {/") * KIB72)[:KIB72]),
        "tpl_interp_flood": (timer_sink_hits, ((_TIMEOUT + "(function () {`${") * KIB72)[:KIB72]),
        "ids_ci_unique_hex": (lambda s: m.id_hits(s, low_ids, lengths), uniq),
        "ids_ci_zeros": (lambda s: m.id_hits(s, low_ids, lengths), "0" * KIB72),
        "ids_cs_unique_hex": (lambda s: cased_id_hits(s, cased, lengths), uniq.upper()),
        "ids_cs_mixed_runs": (lambda s: cased_id_hits(s, cased, lengths), ("aB3 " * KIB72)[:KIB72]),
        "phone_digits": (phone_hits, ("0" * KIB72)),
        "phone_plus_groups": (phone_hits, ("+60 12-" * KIB72)[:KIB72]),
        "phone_spaced": (phone_hits, ("012 345 " * KIB72)[:KIB72]),
        "handle_at_flood": (handle_hits, ((" @" + "a") * KIB72)[:KIB72]),
        "host_dots": (host_hits, (("a." + "co") * KIB72)[:KIB72]),
        "host_ipv4_like": (host_hits, ("1.2.3." * KIB72)[:KIB72]),
        "host_escaped": (host_hits, ("\\u002e" * KIB72)[:KIB72]),
        "deny_unique_tokens": (deny_hits, toks5),
        "deny_compounds": (deny_hits, ("ab-cd." * KIB72)[:KIB72]),
        "deny_long_run": (deny_hits, ("a1" * KIB72)[:KIB72]),
        "money_lines": (money_unlabelled, ("$1\n" * KIB72)[:KIB72]),
        "money_no_newline": (money_unlabelled, ("RM 1 USD " * KIB72)[:KIB72]),
        "hygiene_zh": (lambda s: hygiene(s.encode("utf-8"), True),
                       "a\n" + KIT_SECTIONS[2] + "\n" + "\u4e2d" * KIB72 + "\n## x\n"),
        "kit_sections": (check_kit, ("\n### EN\n- [C1] " * KIB72)[:KIB72]),
        "id_attrs": (lambda s: _ID_ATTR_RE.findall(s), ("<input " + "a" * 290) * (KIB72 // 297 + 1)),
    }


def timed(fn, arg):
    """(best CPU, best wall) seconds over 5 runs after one warmup call."""
    fn(arg)
    best_cpu = best_wall = float("inf")
    for _ in range(5):
        c0, w0 = time.process_time(), time.perf_counter()
        fn(arg)
        best_cpu = min(best_cpu, time.process_time() - c0)
        best_wall = min(best_wall, time.perf_counter() - w0)
    return best_cpu, best_wall


def run_bench(ids=None, lengths=None, cased=None):
    """{name: (worst of GC-off/GC-on best CPU, ditto wall)} over bench_cases."""
    out = {}
    cases = bench_cases(ids, lengths, cased)
    was = gc.isenabled()
    try:
        for name, (fn, arg) in sorted(cases.items()):
            worst = (0.0, 0.0)
            for enable in (False, True):
                (gc.enable if enable else gc.disable)()
                c, w = timed(fn, arg)
                worst = (max(worst[0], c), max(worst[1], w))
            out[name] = worst
    finally:
        (gc.enable if was else gc.disable)()
    return out


# ------------------------------------------------------------------------------------------------- manifest


def manifest_text(files):
    m = {"files": {n: {"bytes": len(files[n]), "sha256": hashlib.sha256(files[n]).hexdigest()}
                   for n in BUNDLE_FILES},
         "identity": "academic", "kit": KIT, "version": VERSION}
    return json.dumps(m, indent=2, sort_keys=True) + "\n"


# ---------------------------------------------------------------------------------------------------- check


def run_check(train_csv):
    m = v54()
    cased = load_train_ids_cased(train_csv)
    lower = {i.lower() for i in cased}
    lengths = sorted({len(i) for i in cased})
    gates, checks = {}, {}

    # G1 exact file set and frozen bytes.
    walked, problems = walk_comp()
    expected = sorted({p[len(COMP_PREFIX):] for p in FROZEN_PATHS if p.startswith(COMP_PREFIX)} | set(NEW_FILES))
    checks["file_set_exact"] = walked == expected and not problems
    checks["new_files_not_frozen"] = not ({COMP_PREFIX + r for r in NEW_FILES} & set(FROZEN_PATHS))
    agg = []
    frozen_bytes = {}
    frozen_ok = len(FROZEN_PATHS) == FROZEN_COUNT and list(FROZEN_PATHS) == sorted(FROZEN_PATHS)
    for path in FROZEN_PATHS:
        try:
            data = m.read_regular(path, base=ROOT, max_bytes=MAX_FROZEN_READ)
        except m.Refuse:
            frozen_ok = False
            continue
        agg.append("%s  %s\n" % (m.sha256_bytes(data), path))
        if path.startswith(COMP_PREFIX):
            frozen_bytes[path[len(COMP_PREFIX):]] = data
    checks["frozen_aggregate"] = frozen_ok and m.sha256_bytes("".join(agg).encode("ascii")) == FROZEN_AGGREGATE
    checks["key_pins"] = all(rel in frozen_bytes and m.sha256_bytes(frozen_bytes[rel]) == pin
                             for rel, pin in sorted(KEY_PINS.items()))
    new = {rel: read_comp(rel) for rel in NEW_FILES}
    files = {n: new[BUNDLE_REL + "/" + n] for n in BUNDLE_FILES}
    man_raw = new[BUNDLE_REL + "/MANIFEST.json"]
    checks["manifest_pinned"] = m.sha256_bytes(man_raw) == MANIFEST_SHA256
    try:
        man = m.strict_json(man_raw.decode("ascii"))
        checks["manifest_parity"] = man_raw.decode("ascii") == manifest_text(files) and set(man) == {
            "files", "identity", "kit", "version"}
    except (ValueError, UnicodeDecodeError):
        checks["manifest_parity"] = False
    gates["G1_file_set_and_frozen"] = all(checks[k] for k in ("file_set_exact", "new_files_not_frozen",
                                                              "frozen_aggregate", "key_pins", "manifest_pinned",
                                                              "manifest_parity"))

    # G9 hygiene first: everything below reads text.
    hyg = {rel: hygiene(b, rel == KITDOC_REL) for rel, b in new.items()}
    checks["hygiene_errors"] = sorted(rel + ":" + r for rel, (ok, r) in hyg.items() if not ok)
    gates["G9_hygiene"] = not checks["hygiene_errors"] and not problems
    texts = {rel: b.decode("utf-8", "replace") for rel, b in new.items()}
    html, css, js = (texts[BUNDLE_REL + "/" + n] for n in BUNDLE_FILES)

    # Every scanner of G2/G3/G5/G6 reads each text and, for non-ASCII text, also its NFKC form.
    nviews = {rel: nfkc_views(t) for rel, t in texts.items()}

    # G2 train leak (case-insensitive v54 id_hits and case-sensitive original-case runs).
    ci = sum(m.id_hits(v, lower, lengths) for vs in nviews.values() for v in vs)
    cs = sum(cased_id_hits(v, cased, lengths) for vs in nviews.values() for v in vs)
    gates["G2_train_ids_zero"] = ci == 0 and cs == 0

    # G3 network.
    urls = sum(m.count_external_urls(v, rel in WEB) for rel, vs in nviews.items() for v in vs)
    hosts = sum(host_hits(v, rel in WEB) for rel, vs in nviews.items() for v in vs)
    html_errs = m.check_html(html)
    csp_ok = m.CSP == CSP and html.count('<meta http-equiv="Content-Security-Policy" content="' + CSP + '">') == 1
    net = sum(m.count_tokens(texts[rel], NETWORK_TOKENS) for rel in sorted(WEB))
    banned = sum(m.count_banned(texts[rel]) for rel in sorted(WEB))
    css_errs = m.scan_css_js(css, js)
    checks["html_errors"] = html_errs
    checks["css_js_errors"] = css_errs
    gates["G3_network_zero"] = (urls == 0 and hosts == 0 and csp_ok and not html_errs and net == 0 and banned == 0
                                and not css_errs)

    # G4 DOM sinks.
    sinks = sum(m.count_tokens(texts[rel], SINK_TOKENS, m.BANNED_CASE) + timer_sink_hits(texts[rel])
                for rel in sorted(WEB))
    gates["G4_dom_sinks_zero"] = sinks == 0

    # G5 identity.
    priv = sum(m.count_privacy(v, rel in WEB) for rel, vs in nviews.items() for v in vs)
    phones = sum(phone_hits(v) + phone_hits(m.decoded_view(v)) for vs in nviews.values() for v in vs)
    handles = sum(handle_hits(v, rel in WEB) + handle_hits(m.decoded_view(v)) for rel, vs in nviews.items()
                  for v in vs)
    denied = sum(deny_hits(v, rel in WEB) for rel, vs in nviews.items() for v in vs)
    gates["G5_identity_zero"] = priv == 0 and phones == 0 and handles == 0 and denied == 0

    # G6 honesty.
    try:
        cost_summary = m.strict_json(frozen_bytes[COST_REL].decode("ascii"))
    except (KeyError, ValueError, UnicodeDecodeError):
        cost_summary = {}
    protocol, kit = texts[PROTOCOL_REL], texts[KITDOC_REL]
    sens_ok, sens_text, sens_errs = check_sensitivity(js, cost_summary, protocol)
    req, total, step_errs = check_steps(js, html)
    metric_errs = check_metrics(js, protocol, req, total)
    repro_errs = check_repro(js, frozen_bytes) if WRITEUP_REL in frozen_bytes and BUNDLE_WEIGHTS_REL in \
        frozen_bytes else ["repro_sources"]
    verdict = groupcv_verdict(frozen_bytes.get(REPORT_REL))
    if verdict != "KEEP_BASELINE_V522":
        repro_errs.append("repro_groupcv")
    unlabelled = sum(money_unlabelled(v, rel == BUNDLE_REL + "/app.js")
                     for rel in (PROTOCOL_REL, KITDOC_REL, BUNDLE_REL + "/index.html", BUNDLE_REL + "/app.js")
                     for v in nviews[rel])
    checks["honesty_errors"] = sorted(sens_errs + step_errs + metric_errs + repro_errs)
    gates["G6_honesty"] = sens_ok and not checks["honesty_errors"] and unlabelled == 0 and req == 4

    # G7 i18n.
    i18n_errs = check_i18n_review(js, html) + check_kit(kit)
    checks["i18n_errors"] = i18n_errs
    gates["G7_trilingual"] = not i18n_errs

    # G8 (deterministic part): every scanner has a registered >= 72 KiB bench input; the live timing runs only
    # in the bench command, so this document and the exit code never depend on the machine load.
    cases = bench_cases(cased, lengths, cased)
    short = sorted(k for k, (fn, arg) in cases.items() if len(arg) < KIB72 - 16)
    missing = sorted(set(BENCH_REQUIRED) - set(cases))
    checks["bench_cases"] = len(cases)
    checks["bench_inputs_short"] = short
    checks["bench_cases_missing"] = missing
    gates["G8_bench_cases_ge_72kib"] = not short and not missing and len(cases) >= BENCH_MIN_CASES

    counts = {"external_urls": urls, "bare_hosts_or_ipv4": hosts, "network_storage_api": net,
              "v54_banned_api": banned, "dom_sinks": sinks, "privacy": priv, "phones": phones,
              "at_handles": handles, "denylisted_tokens": denied, "money_without_simulated": unlabelled}
    ok = all(gates.values())
    out = {"kit": KIT, "version": VERSION, "status": "V55_GO" if ok else "V55_NO_GO", "gates": gates,
           "checks": checks, "counts": counts, "csp": CSP,
           "train_ids_checked": len(lower), "train_id_hits_case_insensitive": ci,
           "train_id_hits_case_sensitive": cs,
           "m7_lab_required_steps": req, "m7_lab_total_steps": total,
           "donor_sensitivity_simulated": sens_text, "groupcv_verdict": verdict,
           "frozen_files": len(FROZEN_PATHS), "new_files": len(NEW_FILES),
           "bytes": {rel: len(b) for rel, b in new.items()},
           "sha256": {rel: m.sha256_bytes(b) for rel, b in new.items()}}
    return ok, out


def run_bench_report(train_csv=None):
    """(ok, document) of the live G8 timing: every bench case on synthetic IDs and, with train_csv, every
    case again on the real training IDs (prefixed real_). Worst of GC-off/GC-on best-of-5, in milliseconds."""
    worst = {k: v for k, v in run_bench().items()}
    if train_csv is not None:
        cased = load_train_ids_cased(train_csv)
        lengths = sorted({len(i) for i in cased})
        worst.update({"real_" + k: v for k, v in run_bench(cased, lengths, cased).items()
                      if k.startswith("ids_")})
    slow = sorted(k for k, (c, w) in worst.items() if c > LIMIT_S or w > LIMIT_S)
    ms = {k: [round(c * 1000, 3), round(w * 1000, 3)] for k, (c, w) in sorted(worst.items())}
    top_cpu = max(ms, key=lambda k: (ms[k][0], k))
    top_wall = max(ms, key=lambda k: (ms[k][1], k))
    out = {"kit": KIT, "version": VERSION, "status": "V55_BENCH_NO_GO" if slow else "V55_BENCH_GO",
           "limit_ms": LIMIT_S * 1000, "cases": len(ms), "over_budget": slow, "worst_ms_cpu_wall": ms,
           "worst_cpu": [top_cpu, ms[top_cpu][0]], "worst_wall": [top_wall, ms[top_wall][1]],
           "min_input_chars": min(len(a) for _, a in bench_cases().values()),
           "gc_modes": ["disabled", "enabled"], "best_of": 5}
    return not slow, out


def refuse(msg):
    sys.stderr.write("REFUSED: %s\n" % " ".join(str(msg).split()))
    return 2


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    try:
        if argv == ["manifest"]:
            files = {n: read_comp(BUNDLE_REL + "/" + n) for n in BUNDLE_FILES}
            sys.stdout.write(manifest_text(files))
            return 0
        if argv == ["bench"]:
            ok, out = run_bench_report()
        elif len(argv) == 3 and argv[0] == "bench" and argv[1] == "--train-csv":
            if not argv[2].strip():
                return refuse("empty --train-csv")
            ok, out = run_bench_report(argv[2])
        elif len(argv) != 3 or argv[0] != "check" or argv[1] != "--train-csv":
            return refuse("usage: v55_verify.py check --train-csv P | bench [--train-csv P] | manifest")
        elif not argv[2].strip():
            return refuse("empty --train-csv")
        else:
            ok, out = run_check(argv[2])
    except Refuse as exc:
        return refuse(exc)
    except (OSError, ValueError, UnicodeError) as exc:
        return refuse(type(exc).__name__)
    sys.stdout.write(json.dumps(out, indent=1, sort_keys=True) + "\n")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
