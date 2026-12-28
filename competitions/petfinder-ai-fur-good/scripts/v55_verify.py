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
- G3 network: 0 external URLs (v54 URL tokens), 0 bare hosts or IPv4 literals, the exact CSP, the v54 HTML
  structure check, 0 network/storage APIs and the full v54 banned-API scan on the web bundle.
- G4 DOM sinks: 0 raw-HTML, dynamic-code and DOM-parsing sinks on the web bundle.
- G5 identity: 0 emails, home paths, secrets (v54), 0 phone numbers, 0 at-handles and 0 hashed denylisted
  identity or commercial tokens in the 8 files.
- G6 honesty: every money amount sits on a line or string carrying [simulated]; every field metric is
  UNMEASURED_PENDING_PILOT; the donor sensitivity rows are recomputed from the frozen cost summary and the
  25-donor net equals 282.30; the reproducibility card quotes only pinned values.
- G7 i18n: EN/BM/ZH key parity and placeholders (v54 check_i18n), BM/ZH flagged NEEDS_NATIVE_REVIEW in the page
  and in the consent explainer, and [C1]..[C8] parity across the three explainer sections.
- G8 performance: every scanner used here runs in <= 25.0 ms (best of 5 after one warmup, CPU and wall) on
  >= 72 KiB adversarial inputs, with the cyclic GC both disabled and enabled.
- G9 hygiene: LF only, single trailing LF, 0 CR, 0 TAB; pure ASCII except the ZH section of the outreach kit,
  where only CJK ideographs and CJK/full-width punctuation are allowed (strict UTF-8).

All regular expressions here are linear: bounded quantifiers, fixed-width lookarounds, no nested repetition of
overlapping classes.

Usage:
    python3 -I -B scripts/v55_verify.py check --train-csv P
    python3 -I -B scripts/v55_verify.py manifest

Prints one sorted ASCII JSON document. Exit 0 = V55_GO, 1 = V55_NO_GO. Any refusal (missing or empty argument,
symlink, header-only CSV, pin mismatch of the reused verifier) prints nothing on stdout, one line starting
with REFUSED on stderr, and exits 2.
"""

import csv
import gc
import hashlib
import io
import json
import os
import re
import stat
import sys
import time
import types
import zlib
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
# Network / storage APIs (G3) and DOM / dynamic-code sinks (G4) on the web bundle; built by concatenation so
# this file stays clean under its own scans. The full v54 BANNED_BUNDLE scan runs as well.
NETWORK_TOKENS = (
    "fet" + "ch", "xmlhttp" + "request", "web" + "socket", "event" + "source", "send" + "beacon",
    "rtcpeer" + "connection", "work" + "er(", "work" + "er`", "sharedwork" + "er", "service" + "worker",
    "local" + "storage", "session" + "storage", "indexed" + "db", "document." + "cookie", "cook" + "iestore",
    "cach" + "es.", "opendata" + "base", "broadcast" + "channel", "requestfile" + "system", "storage" + "manager",
    "navig" + "ator.", "post" + "message", "import" + "scripts", "imp" + "ort(",
)
SINK_TOKENS = (
    "inner" + "html", "outer" + "html", "insertadjacent" + "html", "document." + "write", "ev" + "al",
    "sethtml" + "unsafe", "dom" + "parser", "parsefrom" + "string", "createcontextual" + "fragment",
    "new" + "function", "src" + "doc", "java" + "script:", "settimeout(" + '"', "settimeout(" + "'",
    "setinterval(",
)
# Hashed denylist (G5): lowercase identity handles and commercial platform terms, stored as (length, CRC-32,
# SHA-256 prefix) so that no handle is spelled out in this repository. Includes one test canary.
DENY = (
    (3, 10342300, "636396f02b6571e40d8fe91cba550515"),
    (4, 234845514, "f5cf54db6908c91965133489697f3606"),
    (5, 146920958, "98e4fc91dc0b82e5174872817c1bff31"),
    (5, 1412955242, "954f775230679543d69509c294e19c39"),
    (6, 1476896055, "ba94f3933307554e5edb84cc6ed8cfc3"),
    (6, 1643473538, "c1e84f7c3e4f76b97c1a6b5c8c72a0cb"),
    (6, 2163729524, "3de23188cf7378564413523a6b369aed"),
    (6, 2340239053, "2270e73a86e507f7a99d98e739a62f96"),
    (6, 2860197571, "01d7cf631cf0e0a821e5d9fe44fed3aa"),
    (6, 3721398899, "af8ecfb3c77643e162f496d927efe095"),
    (7, 1572116790, "7a94b114da6dd61ecf9beb7bc7fb03f3"),
    (7, 3622305699, "296d897cc1dc7f2e9473b2b623f6c42e"),
    (8, 659839829, "55affc5c14234e953c93c38f9def0061"),
    (9, 3386104376, "0547ad6614c7bb0fdf2994167dd7013a"),
    (10, 453870521, "f497996593b9e02c0ac35e80ad889eaf"),
    (10, 1278136808, "33cd8916347d25767df0e00578cf5ce2"),
    (10, 1577091276, "114bd026e1d89d2253283c865db3c475"),
    (10, 2552180758, "4383ba4689458ef1551880adc0f5498c"),
    (11, 1290221628, "4825b1466dcc56321208c79571c2e536"),
    (13, 1951476008, "5754ded116d90a956fd706aa0a826da5"),
    (17, 1480607570, "5e5685def79e3a222a1e5b4ea799dc17"),
)
_DENY_LENS = frozenset(d[0] for d in DENY)
_DENY_CRC = frozenset(d[1] for d in DENY)
_DENY_SHA = frozenset(d[2] for d in DENY)
_TOKEN_RE = re.compile(r"[a-z0-9]+(?:[-_.][a-z0-9]+)*")
_CASED_RUN_RE = re.compile(r"[0-9A-Za-z]+")
_PHONE_RE = re.compile(r"(?<![0-9A-Za-z+.])(?:\+?60[ -]?|0)[1-9][0-9]?[ -]?[0-9]{3,4}[ -]?[0-9]{4}(?![0-9A-Za-z])"
                       r"|(?<![0-9A-Za-z])\+[0-9]{1,3}[ -]?[0-9]{2,4}[ -]?[0-9]{3,4}[ -]?[0-9]{3,4}(?![0-9A-Za-z])")
_HANDLE_RE = re.compile(r"(?<![A-Za-z0-9._%+\-])@[A-Za-z0-9_]")
_HOST_RE = re.compile(r"(?<=[0-9A-Za-z\-])\.(?:com|org|net|io|my|ai|dev|app|co|gov|edu|info|me|ly|be|gl|to|xyz|"
                      r"site|page|link|biz|us|uk|sg|cn|tv)(?![0-9A-Za-z\-])", re.I)
_IPV4_RE = re.compile(r"(?<![0-9A-Za-z.])[0-9]{1,3}\.[0-9]{1,3}\.[0-9]{1,3}\.[0-9]{1,3}(?![0-9A-Za-z.])")
_MONEY_RE = re.compile(r"(?:\$|\bUSD ?|\bMYR ?|\bRM ?)-?[0-9]|[0-9] ?(?:USD|MYR)\b")
_ID_ATTR_RE = re.compile(r'<(input|select|button)\s[^<>]{0,300}?\bid="([a-z][a-z0-9\-]{0,30})"')
_NONASCII_RE = re.compile(r"[^\x00-\x7f]")
_CJK_OK_RE = re.compile(r"[\u3000-\u303f\u4e00-\u9fff\uff00-\uffef]")
LIMIT_S = 0.025
KIB72 = 72 * 1024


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


def cased_id_hits(text, ids, lengths):
    """Distinct original-case training IDs inside raw or decoded alphanumeric runs (case-sensitive)."""
    m = v54()
    lengths = sorted(set(lengths))
    if not ids or not lengths:
        return 0
    mn, pref = m._id_index(ids, lengths)
    seen = set()
    hits = 0
    for v in (text, m.decoded_view(text)):
        for run in _CASED_RUN_RE.findall(v):
            if run not in seen:
                seen.add(run)
                hits += m._run_hits(run, ids, lengths, mn, pref)
    return hits


def phone_hits(text):
    return len(_PHONE_RE.findall(text))


def handle_hits(text):
    return len(_HANDLE_RE.findall(text))


def host_hits(text):
    """Bare host names (label.tld) and IPv4 literals on the raw and decoded views."""
    dec = v54().decoded_view(text)
    n = 0
    for v in ((text,) if dec == text else (text, dec)):
        n += len(_HOST_RE.findall(v)) + len(_IPV4_RE.findall(v))
    return n


def deny_hits(text):
    """Denylisted tokens: every lowercase alphanumeric run, every dotted/dashed/underscored compound and its
    separator-free form, on the raw and decoded views; CRC-32 prefilter, SHA-256 confirmation."""
    m = v54()
    low = text.lower()
    dec = m.decoded_view(text).lower()
    toks = set()
    for v in ((low,) if dec == low else (low, dec)):
        toks.update(m._RUN_RE.findall(v))
        for c in _TOKEN_RE.findall(v):
            if len(c) <= 64 and ("-" in c or "_" in c or "." in c):
                toks.add(c)
                toks.add(c.replace("-", "").replace("_", "").replace(".", ""))
    cands = [t for t in toks if len(t) in _DENY_LENS]
    hit = [t for t in cands if zlib.crc32(t.encode("ascii", "replace")) in _DENY_CRC]
    return sum(1 for t in hit if hashlib.sha256(t.encode("ascii", "replace")).hexdigest()[:32] in _DENY_SHA)


def money_unlabelled(text):
    """Lines holding a money amount without [simulated] on the same line."""
    return sum(1 for line in text.split("\n") if _MONEY_RE.search(line) and SIM not in line)


def hygiene(data, allow_zh=False):
    """(ok, reason). LF only, single trailing LF, 0 CR, 0 TAB, strict UTF-8; non-ASCII only when allow_zh and
    only inside the ZH explainer section, and there only CJK ideographs or CJK/full-width punctuation."""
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
    bad = [ch for ch in _NONASCII_RE.findall(text[lo:hi]) if not _CJK_OK_RE.fullmatch(ch)]
    return (not bad), ("zh_codepoints" if bad else "")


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


def groupcv_verdict():
    abl = _exec_verified(ABL_REL, ABL_SHA256, "v54_groupcv_ablation_for_v55")
    try:
        rep = abl.check_report(abl.load_report(str(COMP / REPORT_REL)))
        return rep["verdict"] if rep.get("ok") else None
    except (OSError, ValueError, KeyError, AttributeError, TypeError):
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
    return errs


# ------------------------------------------------------------------------------------------------ G8 bench


def bench_cases(ids=None, lengths=None, cased=None):
    """name -> (scanner, >= 72 KiB adversarial input) for every scanner the gate uses."""
    m = v54()
    syn = {"%09x" % (i * 7919) for i in range(10294)} | {"%032x" % (i * 104729) for i in range(10294)}
    ids = ids if ids is not None else syn
    lengths = lengths if lengths is not None else [9, 32]
    cased = cased if cased is not None else {i.upper() for i in syn}
    low_ids = {i.lower() for i in ids}
    uniq = "".join("%06x" % i for i in range(13000))[:KIB72]
    toks5 = " ".join("%05d" % i for i in range(13000))[:KIB72]
    return {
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

    # G2 train leak (case-insensitive v54 id_hits and case-sensitive original-case runs).
    ci = sum(m.id_hits(t, lower, lengths) for t in texts.values())
    cs = sum(cased_id_hits(t, cased, lengths) for t in texts.values())
    gates["G2_train_ids_zero"] = ci == 0 and cs == 0

    # G3 network.
    urls = sum(m.count_external_urls(t, rel in WEB) for rel, t in texts.items())
    hosts = sum(host_hits(t) for t in texts.values())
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
    sinks = sum(m.count_tokens(texts[rel], SINK_TOKENS, m.BANNED_CASE) for rel in sorted(WEB))
    gates["G4_dom_sinks_zero"] = sinks == 0

    # G5 identity.
    priv = sum(m.count_privacy(t, rel in WEB) for rel, t in texts.items())
    phones = sum(phone_hits(t) + phone_hits(m.decoded_view(t)) for t in texts.values())
    handles = sum(handle_hits(t) + handle_hits(m.decoded_view(t)) for t in texts.values())
    denied = sum(deny_hits(t) for t in texts.values())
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
    verdict = groupcv_verdict()
    if verdict != "KEEP_BASELINE_V522":
        repro_errs.append("repro_groupcv")
    unlabelled = sum(money_unlabelled(texts[rel]) for rel in (PROTOCOL_REL, KITDOC_REL, BUNDLE_REL + "/index.html"))
    checks["honesty_errors"] = sorted(sens_errs + step_errs + metric_errs + repro_errs)
    gates["G6_honesty"] = sens_ok and not checks["honesty_errors"] and unlabelled == 0 and req == 4

    # G7 i18n.
    i18n_errs = check_i18n_review(js, html) + check_kit(kit)
    checks["i18n_errors"] = i18n_errs
    gates["G7_trilingual"] = not i18n_errs

    # G8 performance on the real training IDs and on synthetic IDs.
    worst = run_bench(cased, lengths, cased)
    worst.update({"syn_" + k: v for k, v in run_bench().items() if k.startswith("ids_")})
    slow = sorted(k for k, (c, w) in worst.items() if c > LIMIT_S or w > LIMIT_S)
    checks["bench_cases"] = len(worst)
    checks["bench_over_budget"] = slow
    gates["G8_scanners_72kib_le_25ms"] = not slow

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
        if len(argv) != 3 or argv[0] != "check" or argv[1] != "--train-csv":
            return refuse("usage: v55_verify.py check --train-csv P | manifest")
        if not argv[2].strip():
            return refuse("empty --train-csv")
        ok, out = run_check(argv[2])
    except Refuse as exc:
        return refuse(exc)
    except (OSError, ValueError, UnicodeError) as exc:
        return refuse(type(exc).__name__)
    sys.stdout.write(json.dumps(out, indent=1, sort_keys=True) + "\n")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
