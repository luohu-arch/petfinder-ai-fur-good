#!/usr/bin/env python3
"""Builds the PetFinder.my v4.1 judge demo video (<= 180 s, 1280x720, H.264 yuv420p).

The video is a screen capture of the real static app in `web/`, driven by headless
Google Chrome (Playwright, `channel="chrome"`) against a local HTTP server bound to
127.0.0.1. Every number on screen comes from one of two places:

* the live page itself (score, photo status, action card, CSV table, calculator), read
  back from the DOM after each scripted interaction, or
* the committed real-run artifacts (`docs/v4_promotion_gate.json`, `docs/v4_cv_report.md`,
  `docs/fairness_audit_v4.json`, `web/data/model_weights.json`), parsed at build time.

Nothing is typed from memory. Title cards and burned-in captions are drawn with Pillow,
and ffmpeg encodes H.264 High / yuv420p / 30 fps with `+faststart` and a silent stereo
AAC track (no voice-over, no paid TTS). Test photos are procedurally drawn by this
script (no real pet, no person, no EXIF), so the run needs no external asset.

The timeline (shots, durations, captions) is fixed in `TIMELINE`, the browser clock is
frozen, inputs are generated deterministically and the encoder runs single-threaded
with bitexact flags. The only run-to-run variation is real measured timing text that
the page prints (for example "Analyzed locally in 10.1 ms").

Usage:
    python3 scripts/build_v41_demo_video.py --plan            # print the timeline JSON (no Chrome)
    python3 scripts/build_v41_demo_video.py --out-dir DIR     # capture + render + encode

Outputs in DIR: petfinder_v41_judge_demo.mp4, petfinder_v41_keyframes.png, SHA256SUMS.
Requires: Pillow, Playwright (python package only; it drives the installed Chrome),
ffmpeg/ffprobe on PATH. Nothing is uploaded anywhere.
"""

from __future__ import annotations

import argparse
import functools
import hashlib
import http.server
import io
import json
import re
import shutil
import socketserver
import subprocess
import sys
import threading
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

COMPETITION_DIR = Path(__file__).resolve().parent.parent
WEB_DIR = COMPETITION_DIR / "web"
DOCS_DIR = COMPETITION_DIR / "docs"

WIDTH, HEIGHT, FPS = 1280, 720, 30
CAPTION_H = 90
SHOT_H = HEIGHT - CAPTION_H  # 630
# 1024 x 504 CSS px at device scale 1.25 -> 1280 x 630 device px (125 % zoom, crisp text)
VIEWPORT = {"width": 1024, "height": 504}
DEVICE_SCALE = 1.25
FADE_S = 0.4
MAX_SECONDS = 180.0
FROZEN_CLOCK = "2026-12-22T09:00:00Z"

MP4_NAME = "petfinder_v41_judge_demo.mp4"
SHEET_NAME = "petfinder_v41_keyframes.png"
SUMS_NAME = "SHA256SUMS"

TEAL = (15, 118, 110)
DARK = (12, 38, 36)
INK = (24, 32, 33)
PAPER = (246, 248, 247)
AMBER = (180, 83, 9)

# ---------------------------------------------------------------------------
# Timeline: (shot id, seconds, chapter, caption, subtitle). Captions may use
# {placeholders} filled from the live DOM read-back or the parsed artifacts.
# ---------------------------------------------------------------------------
TIMELINE: List[Dict[str, Any]] = [
    {"id": "title", "seconds": 7.0, "chapter": "PetFinder.my - AI Fur Good v4.1",
     "caption": "Before you publish: will this listing be slow to adopt?",
     "sub": "A static web page that scores a shelter listing in the browser. No server, no upload."},
    {"id": "sparse", "seconds": 9.0, "chapter": "1 / 10  Live listing score",
     "caption": "A late-night listing: one line, \"URGENT FREE DOG\". Live estimate {sparse_prob} slow-adoption risk.",
     "sub": "Real page served from web/ on 127.0.0.1, headless Chrome. Every number below is read from the page."},
    {"id": "edited", "seconds": 9.0, "chapter": "1 / 10  Live listing score",
     "caption": "Care fields set to Yes and a fuller description: the estimate re-scores to {edited_prob}.",
     "sub": "Deployed v4_student bundle: GroupCV ROC-AUC {v4_auc} on real Kaggle data, scored client-side."},
    {"id": "upload", "seconds": 12.0, "chapter": "2 / 10  Live photo upload",
     "caption": "Photo Count 0 -> 1: {edited_prob} -> {pre_upload_prob}. Three local photos, night shot first: {upload_prob}.",
     "sub": "Cover photo int8 Micro-CNN logit {upload_logit} feeds the model. Test photos are drawn by the build script; nothing is uploaded."},
    {"id": "makecover", "seconds": 12.0, "chapter": "2 / 10  Make cover",
     "caption": "\"Make cover\" on {promoted_why} photo #{promoted}: score, photo status and action-card risk refresh together.",
     "sub": "#score-prob {upload_prob} -> {cover_prob}   |   #ac-risk follows   |   #local-photo-status follows"},
    {"id": "bcp", "seconds": 10.0, "chapter": "3 / 10  Best Cover Picker",
     "caption": "Drop 2-5 photos of one pet: each is scored as the cover and ranked. Photos never leave this device.",
     "sub": "{bcp_status_short}"},
    {"id": "bm1", "seconds": 7.0, "chapter": "4 / 10  EN / BM",
     "caption": "One click switches labels, tips and photo warnings to Bahasa Melayu.",
     "sub": "EN / BM toggle, same model, same estimate."},
    {"id": "bm2", "seconds": 6.0, "chapter": "4 / 10  EN / BM",
     "caption": "Best Cover Picker and CSV triage in Bahasa Melayu.",
     "sub": "EN / BM toggle; captions stay in English."},
    {"id": "csv", "seconds": 12.0, "chapter": "5 / 10  Batch CSV triage",
     "caption": "A shelter scores a whole CSV in the tab: {csv_rows} rows, {csv_high} flagged high retention risk.",
     "sub": "Synthetic sample data. RescuerID / PetID ignored; the download is guarded against formula injection."},
    {"id": "calc100", "seconds": 3.5, "chapter": "6 / 10  $0/mo cost calculator",
     "caption": "100 pets / month: edge {calc100_edge}, server GPU {calc100_gpu}, cloud VLM {calc100_vlm}.",
     "sub": "Illustrative prices, shown line by line on the page."},
    {"id": "calc1000", "seconds": 3.5, "chapter": "6 / 10  $0/mo cost calculator",
     "caption": "1,000 pets / month: edge {calc1000_edge}, server GPU {calc1000_gpu}, cloud VLM {calc1000_vlm}.",
     "sub": "Illustrative prices, shown line by line on the page."},
    {"id": "calc5000", "seconds": 3.5, "chapter": "6 / 10  $0/mo cost calculator",
     "caption": "5,000 pets / month: edge {calc5000_edge}, server GPU {calc5000_gpu}, cloud VLM {calc5000_vlm}.",
     "sub": "Illustrative prices, shown line by line on the page."},
    {"id": "calc10000", "seconds": 5.0, "chapter": "6 / 10  $0/mo cost calculator",
     "caption": "10,000 pets / month: edge inference still {calc10000_edge}. GPU {calc10000_gpu}, VLM {calc10000_vlm}.",
     "sub": "Inference runs on the shelter's own device, Micro-CNN included."},
    {"id": "card", "seconds": 8.0, "chapter": "7 / 10  Shelter Action Card",
     "caption": "A one-page staff checklist for this pet: care steps, photo and description targets, top 3 model tips.",
     "sub": "{ac_risk}"},
    {"id": "pdf", "seconds": 8.0, "chapter": "7 / 10  Save as PDF (A4)",
     "caption": "Print layout: the browser saves exactly {pdf_pages} A4 page. Nothing uploaded, no print service.",
     "sub": "Rendered with Chrome print media; page count checked with Chrome's own PDF export."},
    {"id": "gate", "seconds": 16.0, "chapter": "8 / 10  Real Kaggle T4 x2 run",
     "caption": "{student_kb} KB int8 student, {v4_auc} vs {v3_auc} GroupCV on the same folds: a small, gated gain.",
     "sub": "Numbers parsed from docs/v4_promotion_gate.json, docs/v4_cv_report.md and web/data/model_weights.json."},
    {"id": "fairness", "seconds": 15.0, "chapter": "9 / 10  Subgroup fairness audit",
     "caption": "Species, breed group, age and rescuer volume: 0 flags. Flags sit in rare breeds and small states.",
     "sub": "A score is an estimate, never a verdict on a pet. Groups under 50 listings are not scored."},
    {"id": "close", "seconds": 8.0, "chapter": "10 / 10  PetFinder.my - AI Fur Good",
     "caption": "Free to run, private by design, honest about its limits.",
     "sub": "Code MIT, writeup CC BY 4.0, donations simulated."},
]


# Values capture() reads back from the live DOM (captions may use any of them).
LIVE_KEYS = (
    "ac_risk",
    "ac_risk_after",
    "ac_risk_before",
    "bcp_reco",
    "bcp_status",
    "bcp_status_short",
    "bm_pressed",
    "calc10000_edge",
    "calc10000_gpu",
    "calc10000_vlm",
    "calc1000_edge",
    "calc1000_gpu",
    "calc1000_vlm",
    "calc100_edge",
    "calc100_gpu",
    "calc100_vlm",
    "calc5000_edge",
    "calc5000_gpu",
    "calc5000_vlm",
    "cover_prob",
    "cover_status",
    "csv_high",
    "csv_rows",
    "csv_status",
    "edited_prob",
    "pdf_pages",
    "pre_upload_prob",
    "promoted",
    "promoted_why",
    "sparse_prob",
    "upload_logit",
    "upload_prob",
    "upload_reco",
    "upload_status",
)


def total_seconds(timeline: Optional[List[Dict[str, Any]]] = None) -> float:
    return round(sum(float(s["seconds"]) for s in (timeline or TIMELINE)), 3)


# ---------------------------------------------------------------------------
# Real-run artifacts (parsed, never typed)
# ---------------------------------------------------------------------------
def load_artifact_metrics(competition_dir: Path = COMPETITION_DIR) -> Dict[str, Any]:
    docs = competition_dir / "docs"
    weights_path = competition_dir / "web" / "data" / "model_weights.json"
    gate = json.loads((docs / "v4_promotion_gate.json").read_text(encoding="utf-8"))
    fair = json.loads((docs / "fairness_audit_v4.json").read_text(encoding="utf-8"))
    report = (docs / "v4_cv_report.md").read_text(encoding="utf-8")
    weights = json.loads(weights_path.read_text(encoding="utf-8"))
    meta = weights["metadata"]
    rows = re.findall(r"\| group \| (0\.\d{4}) \| (0\.\d{4}) \| (0\.\d{4}) \| (0\.\d{4}) \|", report)
    if len(rows) != 2:
        raise ValueError("v4_cv_report.md must hold exactly two GroupCV rows")
    m = re.search(r"Student: (\d+) bytes int8 JSON; bundle (\d+) bytes", report)
    if not m:
        raise ValueError("v4_cv_report.md lacks the student/bundle byte line")
    teacher = re.search(r"server-only teacher (0\.\d{4})", report)
    student_bytes, bundle_bytes = int(m.group(1)), int(m.group(2))
    if bundle_bytes != weights_path.stat().st_size:
        raise ValueError("bundle size in the report differs from web/data/model_weights.json")
    v3, v4 = meta["ablation"]["v3_cover"]["group"], meta["ablation"]["v4_student"]["group"]
    if f"{v4['roc_auc']:.4f}" != rows[1][0] or f"{v3['roc_auc']:.4f}" != rows[0][0]:
        raise ValueError("bundle metadata and v4_cv_report.md disagree")
    dims = fair["dimensions"]
    return {
        "decision": gate["decision"],
        "checks_passed": sum(1 for c in gate["checks"] if c["passed"]),
        "checks_total": len(gate["checks"]),
        "threshold": f"{gate['threshold_group_auc']:.4f}",
        "v3_auc": rows[0][0], "v3_f1": rows[0][1], "v3_brier": rows[0][2], "v3_ece5": rows[0][3],
        "v4_auc": rows[1][0], "v4_f1": rows[1][1], "v4_brier": rows[1][2], "v4_ece5": rows[1][3],
        "teacher_auc": teacher.group(1) if teacher else None,
        "student_bytes": student_bytes,
        "student_kb": round(student_bytes / 1000),
        "bundle_bytes": bundle_bytes,
        "covers": meta["photo_stats"]["rows_with_cover"],
        "n_records": fair["n_records"],
        "ece10": f"{fair['overall']['ece']:.4f}",
        "fair_auc": f"{fair['overall']['roc_auc']:.4f}",
        "dims": {
            name: {
                "auc_gap": f"{d['auc_gap']:.4f}",
                "flagged": list(d["flagged_groups"]),
                "scored": sum(1 for g in d["groups"] if g["status"] == "ok"),
                "suppressed": [g["group"] for g in d["groups"] if g["status"] == "insufficient_sample"],
            }
            for name, d in dims.items()
        },
        "min_samples": fair["guards"]["min_samples"],
        "auc_gap_flag": f"{fair['guards']['auc_gap_flag']:.2f}",
        "ece_flag": f"{fair['guards']['ece_flag']:.2f}",
        "ece_bins": fair["guards"]["ece_bins"],
        "fold_auc": meta["fold_auc"]["group"],
    }


def caption_problems(timeline: Optional[List[Dict[str, Any]]] = None) -> List[str]:
    """Static caption rules (checked by --plan, the release gate and the tests)."""
    problems = []
    for shot in timeline or TIMELINE:
        text = shot["caption"] + " " + shot["sub"]
        if "0.0063" in text and "5 bins" not in text and "5-bin" not in text:
            problems.append(f"{shot['id']}: 0.0063 shown without '5 bins'")
        if re.search(r"\[PENDING|TODO|TBD", text):
            problems.append(f"{shot['id']}: placeholder")
        if re.search(r"/Users/|/home/|@[A-Za-z0-9-]+\.[A-Za-z]{2,}", text):
            problems.append(f"{shot['id']}: path or email")
    return problems


def fill(template: str, values: Dict[str, Any]) -> str:
    def rep(m: "re.Match[str]") -> str:
        key = m.group(1)
        if key not in values:
            raise KeyError(f"caption placeholder {{{key}}} has no captured value")
        return str(values[key])

    return re.sub(r"\{([a-z0-9_]+)\}", rep, template)


# ---------------------------------------------------------------------------
# Deterministic test photos (procedural drawing, no real pet, no metadata)
# ---------------------------------------------------------------------------
def draw_test_photo(variant: str) -> bytes:
    from PIL import Image, ImageDraw, ImageEnhance, ImageFilter

    spec = {
        # brightness, blur, x offset, sky, ground, fur
        "night": (0.24, 3.0, -60, (60, 60, 70), (30, 30, 35), (120, 90, 60)),
        "daylight": (1.05, 0.0, 0, (170, 210, 235), (120, 170, 90), (200, 150, 90)),
        "indoor": (0.70, 1.2, 90, (150, 140, 130), (110, 100, 90), (90, 70, 50)),
        "porch": (0.90, 0.6, -20, (200, 190, 170), (150, 130, 110), (60, 50, 45)),
    }[variant]
    bright, blur, off, sky, ground, fur = spec
    w, h = 480, 360
    im = Image.new("RGB", (w, h))
    d = ImageDraw.Draw(im)
    for y in range(h):
        t = y / h
        d.line([(0, y), (w, y)], fill=tuple(int(sky[i] * (1 - t) + ground[i] * t) for i in range(3)))
    cx, cy = 240 + off, 200
    shade = tuple(max(0, c - 40) for c in fur)
    d.ellipse([cx - 120, cy - 30, cx + 90, cy + 110], fill=fur)
    d.ellipse([cx + 40, cy - 110, cx + 170, cy + 10], fill=fur)
    d.polygon([(cx + 50, cy - 90), (cx + 70, cy - 150), (cx + 100, cy - 95)], fill=shade)
    d.polygon([(cx + 120, cy - 95), (cx + 150, cy - 150), (cx + 165, cy - 85)], fill=shade)
    d.ellipse([cx + 80, cy - 70, cx + 95, cy - 55], fill=(20, 20, 20))
    d.ellipse([cx + 125, cy - 70, cx + 140, cy - 55], fill=(20, 20, 20))
    d.ellipse([cx + 100, cy - 40, cx + 120, cy - 25], fill=(30, 20, 20))
    for lx in (-100, -50, 20, 60):
        d.rectangle([cx + lx, cy + 90, cx + lx + 25, cy + 150], fill=fur)
    d.arc([cx - 190, cy - 60, cx - 100, cy + 40], 200, 320, fill=fur, width=14)
    if blur:
        im = im.filter(ImageFilter.GaussianBlur(blur))
    im = ImageEnhance.Brightness(im).enhance(bright)
    buf = io.BytesIO()
    im.save(buf, "PNG", optimize=False)
    return buf.getvalue()


def _file_payload(name: str, variant: str) -> Dict[str, Any]:
    return {"name": name, "mimeType": "image/png", "buffer": draw_test_photo(variant)}


# ---------------------------------------------------------------------------
# Local HTTP server (127.0.0.1 only, quiet)
# ---------------------------------------------------------------------------
class _QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *args: Any) -> None:  # noqa: D401 - silence access logs
        return


class _Server(socketserver.TCPServer):
    allow_reuse_address = True


def start_server(root: Path) -> Tuple[_Server, int]:
    handler = functools.partial(_QuietHandler, directory=str(root))
    srv = _Server(("127.0.0.1", 0), handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, srv.server_address[1]


# ---------------------------------------------------------------------------
# Capture
# ---------------------------------------------------------------------------
def _png(data: bytes):
    from PIL import Image

    return Image.open(io.BytesIO(data)).convert("RGB")


def capture(chrome_channel: str = "chrome") -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """Drives the real page. Returns (images by shot id, live values read from the DOM)."""
    from playwright.sync_api import sync_playwright  # imported lazily: tests never need it

    shots: Dict[str, Any] = {}
    live: Dict[str, Any] = {}
    srv, port = start_server(WEB_DIR)
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(channel=chrome_channel, headless=True, args=["--hide-scrollbars", "--lang=en-US"])
            ctx = browser.new_context(viewport=VIEWPORT, device_scale_factor=DEVICE_SCALE, locale="en-US",
                                      timezone_id="UTC", color_scheme="light", reduced_motion="reduce")
            page = ctx.new_page()
            page.clock.set_fixed_time(FROZEN_CLOCK)
            errors: List[str] = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.goto(f"http://127.0.0.1:{port}/index.html", wait_until="networkidle")

            def wait_js(expr: str, timeout_ms: int = 15000) -> None:
                # Polled from Python: the page CSP forbids the string eval wait_for_function uses.
                for _ in range(timeout_ms // 100):
                    if page.evaluate(f"() => Boolean({expr})"):
                        return
                    page.wait_for_timeout(100)
                raise RuntimeError(f"timed out waiting for {expr}")

            wait_js("document.getElementById('score-prob').textContent.trim() !== '--%'")
            # Native <input type=file> buttons are drawn in the OS UI language, which macOS
            # Chrome ignores --lang for. Hide just those native widgets (CSSOM, allowed by the
            # page CSP); files are still set on the real inputs and their labels stay visible.
            page.evaluate("() => document.querySelectorAll('input[type=file]').forEach(e => { e.style.display = 'none'; })")
            # The page's CSP forbids injected styles; blur the focused field instead so no caret shows.

            def text(sel: str) -> str:
                return page.eval_on_selector(sel, "e => e.textContent.replace(/\\s+/g, ' ').trim()")

            def scroll_to(sel: str, pad: int = 10) -> None:
                page.eval_on_selector(sel, f"e => {{ e.scrollIntoView({{block: 'start'}}); window.scrollBy(0, -{pad}); }}")
                page.wait_for_timeout(150)

            def snap() -> Any:
                page.evaluate("() => document.activeElement && document.activeElement.blur()")
                return _png(page.screenshot())

            def elem(sel: str) -> Any:
                return _png(page.locator(sel).first.screenshot())

            def settle(ms: int = 400) -> None:
                page.wait_for_timeout(ms)

            def set_value(sel: str, value: str) -> None:
                page.eval_on_selector(
                    sel,
                    "(e, v) => { e.value = v; e.dispatchEvent(new Event('input', {bubbles: true}));"
                    " e.dispatchEvent(new Event('change', {bubbles: true})); }",
                    value,
                )
                settle(250)

            if not page.eval_on_selector("#synthetic-banner", "e => e.classList.contains('hidden')"):
                raise RuntimeError("synthetic banner is visible: the real bundle did not load")
            live["bcp_status"] = text("#bcp-model-status")
            if "Micro-CNN student active" not in live["bcp_status"]:
                raise RuntimeError("Best Cover Picker status does not read 'Micro-CNN student active'")

            # 1. sparse listing (page default: "URGENT FREE DOG")
            page.evaluate("window.scrollTo(0, 0)")
            scroll_to("#h-optimizer", 8)
            live["sparse_prob"] = text("#score-prob")
            shots["sparse"] = snap()

            # 1b. care fields + fuller description
            for sel in ("#pet-vaccinated", "#pet-dewormed", "#pet-sterilized"):
                page.select_option(sel, "1")
                settle(150)
            page.fill(
                "#pet-desc",
                "Bobo is a calm, house-trained adult dog who walks well on a leash and loves gentle play. "
                "Vaccinated, dewormed and sterilized. Good with kids and other dogs. "
                "Please contact the shelter to arrange a visit and meet him.",
            )
            page.dispatch_event("#pet-desc", "input")
            settle(500)
            live["edited_prob"] = text("#score-prob")
            scroll_to("#h-optimizer", 8)
            shots["edited"] = snap()

            # 2. Photo Count 1, then upload three local (procedural) photos
            set_value("#pet-photos", "1")
            settle(300)
            live["pre_upload_prob"] = text("#score-prob")
            page.set_input_files("#local-photo-input", [
                _file_payload("photo_night.png", "night"),
                _file_payload("photo_indoor.png", "indoor"),
                _file_payload("photo_porch.png", "porch"),
            ])
            wait_js("document.querySelectorAll('#album-list > li').length === 3")
            settle(800)
            live["upload_prob"] = text("#score-prob")
            live["upload_status"] = text("#local-photo-status")
            m = re.search(r"cover logit (-?\d+\.\d+)", live["upload_status"])
            live["upload_logit"] = m.group(1) if m else "n/a"
            live["upload_reco"] = text("#cover-reco")
            scroll_to("label[for='local-photo-input']", 8)
            shots["upload"] = snap()
            shots["pip_upload"] = elem(".score-box")
            before = {"score": elem(".score-box"), "status": elem("#local-photo-status"), "risk": elem("#ac-risk")}
            live["ac_risk_before"] = text("#ac-risk")

            # 2b. "Make cover" on the recommended photo (or photo #2 if #1 is already best)
            items = page.locator("#album-list > li")
            promote, why = 2, "comparison"
            for k in range(items.count()):
                if "recommended cover" in (items.nth(k).text_content() or "") and k > 0:
                    promote, why = k + 1, "the recommended"
            live["promoted"], live["promoted_why"] = promote, why
            items.nth(promote - 1).locator("button").click()
            settle(800)
            live["cover_prob"] = text("#score-prob")
            live["cover_status"] = text("#local-photo-status")
            live["ac_risk_after"] = text("#ac-risk")
            after = {"score": elem(".score-box"), "status": elem("#local-photo-status"), "risk": elem("#ac-risk")}
            shots["makecover_parts"] = (before, after)

            # 3. Best Cover Picker
            page.set_input_files("#bcp-input", [
                _file_payload("cover_a.png", "night"),
                _file_payload("cover_b.png", "porch"),
                _file_payload("cover_c.png", "daylight"),
            ])
            wait_js("document.querySelectorAll('#bcp-list > li').length === 3")
            settle(800)
            live["bcp_reco"] = text("#bcp-reco")
            scroll_to("#h-bcp", 8)
            shots["bcp"] = snap()

            # 4. EN -> BM
            page.click("#lang-bm")
            settle(500)
            live["bm_pressed"] = page.get_attribute("#lang-bm", "aria-pressed")
            page.evaluate("window.scrollTo(0, 0)")
            settle(150)
            page.eval_on_selector(".lang-toggle", "e => { e.scrollIntoView({block: 'start'}); window.scrollBy(0, -230); }")
            settle(150)
            shots["bm1"] = snap()
            scroll_to("#h-bcp", 8)
            shots["bm2"] = snap()
            page.click("#lang-en")
            settle(500)

            # 5. CSV triage (synthetic sample shipped with the page)
            page.click("#csv-sample")
            wait_js("document.querySelectorAll('#csv-tbody > tr').length > 0")
            settle(600)
            rows = page.locator("#csv-tbody tr")
            live["csv_rows"] = rows.count()
            live["csv_high"] = sum(1 for k in range(rows.count()) if "HIGH" in (rows.nth(k).text_content() or ""))
            live["csv_status"] = text("#csv-status")
            # Below the 900 px breakpoint the grid is one column, so the triage table gets the
            # full width (1100 x 630 device px, centred in the frame).
            page.set_viewport_size({"width": 880, "height": VIEWPORT["height"]})
            settle(300)
            scroll_to("#csv-status", 90)
            shots["csv"] = snap()
            page.set_viewport_size(VIEWPORT)
            settle(300)

            # 6. cost calculator (range slider)
            for pets in (100, 1000, 5000, 10000):
                set_value("#calc-pets-range", str(pets))
                cells = page.eval_on_selector_all(
                    "#calc-tbody tr", "rs => rs.map(r => Array.from(r.cells).map(c => c.textContent.trim()))")
                if len(cells) < 3:
                    raise RuntimeError("calculator table did not render")
                live[f"calc{pets}_edge"], live[f"calc{pets}_gpu"], live[f"calc{pets}_vlm"] = (r[-1] for r in cells[:3])
                scroll_to("#h-calc", 8)
                shots[f"calc{pets}"] = snap()

            # 7. action card + A4 print layout
            page.click("#action-build")
            settle(500)
            live["ac_risk"] = text("#ac-risk")
            scroll_to("#h-action", 8)
            shots["card"] = snap()
            page.emulate_media(media="print")
            pdf = page.pdf(format="A4", print_background=True, prefer_css_page_size=True)
            live["pdf_pages"] = len(re.findall(rb"/Type\s*/Page(?!s)", pdf))
            a4 = browser.new_page(viewport={"width": 794, "height": 1123}, device_scale_factor=1)
            a4.clock.set_fixed_time(FROZEN_CLOCK)
            a4.set_content("<html><body style='margin:0'></body></html>")
            page.set_viewport_size({"width": 718, "height": 1000})  # A4 minus 14 mm margins, CSS px
            settle(300)
            shots["pdf_card"] = _png(page.screenshot(full_page=True))
            a4.close()
            page.emulate_media(media="screen")
            page.set_viewport_size(VIEWPORT)
            live["page_errors"] = errors
            browser.close()
    finally:
        srv.shutdown()
        srv.server_close()
    if live["page_errors"]:
        raise RuntimeError(f"page errors during capture: {live['page_errors']}")
    if live["pdf_pages"] != 1:
        raise RuntimeError(f"action card PDF has {live['pdf_pages']} pages, expected 1")
    if live["bm_pressed"] != "true":
        raise RuntimeError("BM toggle did not switch")
    m = re.search(r"AUC (0\.\d{4}) > (0\.\d{4})", live["bcp_status"])
    live["bcp_status_short"] = (f"Status line: Micro-CNN student active (gate AUC {m.group(1)} > {m.group(2)})."
                                if m else "Status line: Micro-CNN student active.")
    missing = [k for k in LIVE_KEYS if k not in live]
    if missing:
        raise RuntimeError(f"capture did not read back {missing}")
    return shots, live


# ---------------------------------------------------------------------------
# Rendering (Pillow)
# ---------------------------------------------------------------------------
_FONT_CANDIDATES = {
    "regular": [("/System/Library/Fonts/Helvetica.ttc", 0), ("/System/Library/Fonts/Supplemental/Arial.ttf", 0),
                ("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 0)],
    "bold": [("/System/Library/Fonts/Helvetica.ttc", 1), ("/System/Library/Fonts/Supplemental/Arial Bold.ttf", 0),
             ("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 0)],
    "mono": [("/System/Library/Fonts/Menlo.ttc", 0), ("/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf", 0)],
}


@functools.lru_cache(maxsize=None)
def font(kind: str, size: int):
    from PIL import ImageFont

    for path, index in _FONT_CANDIDATES[kind]:
        if Path(path).exists():
            return ImageFont.truetype(path, size, index=index)
    return ImageFont.load_default()


def _wrap(draw, text: str, fnt, width: int) -> List[str]:
    lines: List[str] = []
    cur = ""
    for word in text.split():
        trial = (cur + " " + word).strip()
        if draw.textlength(trial, font=fnt) <= width or not cur:
            cur = trial
        else:
            lines.append(cur)
            cur = word
    if cur:
        lines.append(cur)
    return lines


def _fit_text(draw, text: str, kind: str, size: int, width: int, max_lines: int) -> Tuple[Any, List[str]]:
    while size > 12:
        fnt = font(kind, size)
        lines = _wrap(draw, text, fnt, width)
        if len(lines) <= max_lines:
            return fnt, lines
        size -= 1
    fnt = font(kind, size)
    return fnt, _wrap(draw, text, fnt, width)[:max_lines]


def caption_bar(chapter: str, caption: str, sub: str):
    from PIL import Image, ImageDraw

    bar = Image.new("RGB", (WIDTH, CAPTION_H), DARK)
    d = ImageDraw.Draw(bar)
    d.rectangle([0, 0, WIDTH, 3], fill=TEAL)
    chip_font = font("bold", 15)
    chip_w = int(d.textlength(chapter, font=chip_font)) + 22
    d.rounded_rectangle([18, 12, 18 + chip_w, 36], radius=12, fill=TEAL)
    d.text((29, 15), chapter, font=chip_font, fill=(255, 255, 255))
    cap_font, cap_lines = _fit_text(d, caption, "bold", 23, WIDTH - chip_w - 60, 1)
    d.text((chip_w + 34, 12), cap_lines[0], font=cap_font, fill=(255, 255, 255))
    sub_font, sub_lines = _fit_text(d, sub, "regular", 18, WIDTH - 40, 2)
    y = 44 if len(sub_lines) == 1 else 41
    for line in sub_lines:
        d.text((20, y), line, font=sub_font, fill=(196, 224, 220))
        y += 21
    return bar


def compose(shot_img, chapter: str, caption: str, sub: str, pip=None):
    from PIL import Image, ImageDraw

    frame = Image.new("RGB", (WIDTH, HEIGHT), PAPER)
    img = shot_img
    if img.size != (WIDTH, SHOT_H):
        img = img.copy()
        img.thumbnail((WIDTH, SHOT_H), Image.LANCZOS)
    frame.paste(img, ((WIDTH - img.width) // 2, (SHOT_H - img.height) // 2))
    if pip is not None:
        p = pip.copy()
        p.thumbnail((430, 200), Image.LANCZOS)
        x, y = WIDTH - p.width - 22, 44
        d = ImageDraw.Draw(frame)
        d.rounded_rectangle([x - 8, y - 30, x + p.width + 8, y + p.height + 8], radius=10, fill=(255, 255, 255),
                            outline=TEAL, width=3)
        d.text((x, y - 25), "Live score (same page)", font=font("bold", 15), fill=TEAL)
        frame.paste(p, (x, y))
    frame.paste(caption_bar(chapter, caption, sub), (0, SHOT_H))
    return frame


def _card_canvas():
    from PIL import Image, ImageDraw

    img = Image.new("RGB", (WIDTH, SHOT_H), PAPER)
    d = ImageDraw.Draw(img)
    for y in range(SHOT_H):
        t = y / SHOT_H
        d.line([(0, y), (WIDTH, y)], fill=(int(15 + 8 * t), int(118 - 60 * t), int(110 - 50 * t)))
    return img, d


def title_card(m: Dict[str, Any]):
    img, d = _card_canvas()
    d.text((70, 70), "PetFinder.my - AI Fur Good", font=font("bold", 54), fill=(255, 255, 255))
    d.text((72, 140), "v4.1: a shelter listing coach that runs in the browser", font=font("regular", 30),
           fill=(214, 240, 236))
    tiles = [
        (m["v4_auc"], "GroupCV ROC-AUC (RescuerID)"),
        (m["v4_f1"], "Macro-F1"),
        (m["v4_brier"], "Brier score"),
        (m["v4_ece5"], "ECE (5 bins)"),
        (f"{m['student_bytes']:,} B", f"int8 Micro-CNN in a {m['bundle_bytes']:,} B bundle"),
        ("$0 / mo", "zero-server inference"),
    ]
    x0, y0, tw, th = 70, 230, 360, 150
    for i, (big, small) in enumerate(tiles):
        x, y = x0 + (i % 3) * (tw + 25), y0 + (i // 3) * (th + 22)
        d.rounded_rectangle([x, y, x + tw, y + th], radius=16, fill=(255, 255, 255))
        d.text((x + 24, y + 22), big, font=font("bold", 46), fill=TEAL)
        d.text((x + 24, y + 96), small, font=font("regular", 19), fill=INK)
    d.text((72, SHOT_H - 50), f"Real Kaggle GPU T4 x2 run, {m['covers']:,} real covers, gate {m['decision']} "
           f"({m['checks_passed']}/{m['checks_total']} checks).", font=font("regular", 20), fill=(214, 240, 236))
    return img


def gate_card(m: Dict[str, Any]):
    img, d = _card_canvas()
    d.text((60, 40), f"Fail-closed promotion gate: {m['decision']}  ({m['checks_passed']}/{m['checks_total']} checks)",
           font=font("bold", 30), fill=(255, 255, 255))
    d.rounded_rectangle([60, 100, 760, 560], radius=16, fill=(255, 255, 255))
    hdr = font("bold", 21)
    body = font("regular", 21)
    d.text((84, 120), "RescuerID GroupCV, 5-fold OOF", font=hdr, fill=INK)
    d.text((430, 120), "v3_cover", font=hdr, fill=INK)
    d.text((580, 120), "v4_student", font=hdr, fill=TEAL)
    rows = [("ROC-AUC", m["v3_auc"], m["v4_auc"]), ("Macro-F1", m["v3_f1"], m["v4_f1"]),
            ("Brier", m["v3_brier"], m["v4_brier"]), ("ECE (5 bins)", m["v3_ece5"], m["v4_ece5"]),
            ("ECE (10 bins, audit)", "", m["ece10"]), ("Covers decoded", f"{m['covers']:,}", f"{m['covers']:,}"),
            ("Student bytes (int8)", "n/a", f"{m['student_bytes']:,}"),
            ("Bundle bytes", "n/a", f"{m['bundle_bytes']:,}")]
    y = 165
    for label, a, b in rows:
        d.line([(84, y - 6), (736, y - 6)], fill=(222, 230, 228), width=1)
        d.text((84, y), label, font=body, fill=INK)
        d.text((430, y), a, font=body, fill=INK)
        d.text((580, y), b, font=font("bold", 21), fill=TEAL)
        y += 44
    if m["teacher_auc"]:
        d.text((84, y + 4), f"Server-only teacher reference: {m['teacher_auc']} (not deployable in 250 KB).",
               font=font("regular", 17), fill=(90, 100, 100))
    d.rounded_rectangle([790, 100, 1220, 560], radius=16, fill=(255, 255, 255))
    d.text((812, 120), "Per-fold GroupCV AUC", font=hdr, fill=INK)
    folds_v3, folds_v4 = m["fold_auc"]["v3_cover"], m["fold_auc"]["v4_student"]
    lo, hi = min(folds_v3 + folds_v4) - 0.01, max(folds_v3 + folds_v4) + 0.01
    base_y, top_y = 520, 190
    for k, (a, b) in enumerate(zip(folds_v3, folds_v4)):
        x = 820 + k * 78
        for j, (v, col) in enumerate(((a, (148, 163, 160)), (b, TEAL))):
            h = (v - lo) / (hi - lo) * (base_y - top_y)
            d.rectangle([x + j * 28, base_y - h, x + j * 28 + 24, base_y], fill=col)
        d.text((x + 6, base_y + 8), f"F{k + 1}", font=font("regular", 15), fill=INK)
    d.text((812, 152), f"grey v3_cover, teal v4_student (axis {lo:.2f}-{hi:.2f})", font=font("regular", 14),
           fill=(90, 100, 100))
    wins = sum(1 for a, b in zip(folds_v3, folds_v4) if b > a)
    d.text((60, 585), f"Student leads on {wins} of {len(folds_v3)} folds. Threshold: GroupCV AUC strictly above "
           f"{m['threshold']} on real data with 0 shared rescuers.", font=font("regular", 20), fill=(255, 255, 255))
    return img


def fairness_card(m: Dict[str, Any]):
    img, d = _card_canvas()
    d.text((60, 36), f"Subgroup audit on {m['n_records']:,} out-of-fold v4_student predictions",
           font=font("bold", 30), fill=(255, 255, 255))
    d.text((62, 80), f"Overall ROC-AUC {m['fair_auc']}, ECE {m['ece10']} ({m['ece_bins']} bins). Flag: AUC more than "
           f"{m['auc_gap_flag']} below overall or ECE above {m['ece_flag']}. Groups under {m['min_samples']} rows not scored.",
           font=font("regular", 18), fill=(214, 240, 236))
    d.rounded_rectangle([60, 118, 1220, 600], radius=16, fill=(255, 255, 255))
    hdr = font("bold", 20)
    body = font("regular", 21)
    cols = (84, 330, 470, 600)
    for x, h in zip(cols, ("Dimension", "AUC gap", "Flagged", "Groups flagged / not scored")):
        d.text((x, 136), h, font=hdr, fill=INK)
    names = [("species", "Species"), ("breed_group", "Breed group"), ("age_band", "Age band"),
             ("rescuer_volume", "Rescuer volume"), ("breed1", "Top breeds"), ("state", "State")]
    y = 180
    for key, label in names:
        dim = m["dims"][key]
        flagged = dim["flagged"]
        d.line([(84, y - 8), (1196, y - 8)], fill=(222, 230, 228), width=1)
        col = AMBER if flagged else TEAL
        d.text((cols[0], y), label, font=body, fill=INK)
        d.text((cols[1], y), dim["auc_gap"], font=body, fill=INK)
        d.text((cols[2], y), f"{len(flagged)} of {dim['scored']}", font=font("bold", 21), fill=col)
        detail = ", ".join(flagged) if flagged else "none"
        if dim["suppressed"]:
            detail += f"; not scored (n < {m['min_samples']}): " + ", ".join(dim["suppressed"])
        _, lines = _fit_text(d, detail, "regular", 18, 590, 3)
        yy = y
        for line in lines:
            d.text((cols[3], yy), line, font=font("regular", 18) if len(lines) < 3 else _fit_text(
                d, detail, "regular", 18, 590, 3)[0], fill=col if flagged else INK)
            yy += 22
        y += max(56, 22 * len(lines) + 16)
    d.text((84, y + 6), "Not scored means no claim either way: we cannot vouch for the model in East Malaysia or the "
           "smaller states.", font=font("regular", 18), fill=INK)
    d.text((84, y + 32), "Shelters should never deprioritize an animal because of a score.", font=font("bold", 18),
           fill=INK)
    return img


def closing_card(m: Dict[str, Any]):
    img, d = _card_canvas()
    d.text((70, 90), "Free to run, private by design,", font=font("bold", 48), fill=(255, 255, 255))
    d.text((70, 150), "honest about its limits.", font=font("bold", 48), fill=(255, 255, 255))
    lines = [
        "Static page: competitions/petfinder-ai-fur-good/web (GitHub Pages)",
        "Kaggle notebook: notebooks/petfinder_v4_micro_cnn_student_t4.ipynb (GPU T4 x2, Internet off)",
        f"Gate {m['decision']}: GroupCV ROC-AUC {m['v4_auc']} vs {m['v3_auc']} on the same folds",
        "Estimates from 2018-2019 PetFinder.my data; never a verdict on a pet.",
        "Code MIT  |  Writeup CC BY 4.0  |  Donations and sponsor matches are simulated",
    ]
    y = 260
    for line in lines:
        d.text((72, y), line, font=font("regular", 24), fill=(222, 244, 240))
        y += 48
    return img


def makecover_composite(parts, live: Dict[str, Any]):
    from PIL import Image, ImageDraw

    before, after = parts
    img = Image.new("RGB", (WIDTH, SHOT_H), PAPER)
    d = ImageDraw.Draw(img)
    col_w = 600
    for c, (title, part) in enumerate((("Before (photo #1 = night shot)", before),
                                       (f"After \"Make cover\" on photo #{live['promoted']}", after))):
        x0 = 27 + c * (col_w + 26)
        d.rounded_rectangle([x0, 14, x0 + col_w, SHOT_H - 12], radius=14, fill=(255, 255, 255),
                            outline=TEAL if c else (190, 200, 198), width=3)
        d.text((x0 + 18, 26), title, font=font("bold", 22), fill=TEAL if c else INK)
        y = 64
        for key, label, max_h in (("score", "#score-prob (score box)", 190), ("status", "#local-photo-status", 170),
                                  ("risk", "#ac-risk (Section 9 action card)", 80)):
            d.text((x0 + 18, y), label, font=font("mono", 15), fill=(90, 100, 100))
            y += 22
            p = part[key].copy()
            p.thumbnail((col_w - 36, max_h), Image.LANCZOS)
            img.paste(p, (x0 + 18, y))
            y += p.height + 14
    return img


def pdf_preview(card_img):
    from PIL import Image, ImageDraw

    img = Image.new("RGB", (WIDTH, SHOT_H), (82, 86, 89))
    d = ImageDraw.Draw(img)
    page_h = SHOT_H - 40
    page_w = int(page_h * 210 / 297)
    x0, y0 = 300, 20
    d.rectangle([x0 + 6, y0 + 6, x0 + page_w + 6, y0 + page_h + 6], fill=(50, 52, 54))
    d.rectangle([x0, y0, x0 + page_w, y0 + page_h], fill=(255, 255, 255))
    margin = int(page_w * 14 / 210)
    content = card_img.copy()
    content.thumbnail((page_w - 2 * margin, page_h - 2 * margin), Image.LANCZOS)
    img.paste(content, (x0 + margin, y0 + margin))
    d.text((40, 30), "Save as PDF preview", font=font("bold", 24), fill=(255, 255, 255))
    d.text((40, 64), "A4, 14 mm margins;", font=font("regular", 18), fill=(220, 224, 226))
    d.text((40, 88), "print media shows only the card", font=font("regular", 18), fill=(220, 224, 226))
    # Readable inset: the printed card itself, cropped to its content, at a larger scale.
    from PIL import ImageChops

    bbox = ImageChops.difference(card_img, Image.new("RGB", card_img.size, (255, 255, 255))).getbbox()
    crop = card_img.crop(bbox) if bbox else card_img
    inset_x = x0 + page_w + 30
    inset = crop.copy()
    inset.thumbnail((WIDTH - inset_x - 30, SHOT_H - 80), Image.LANCZOS)
    d.rectangle([inset_x - 6, 34, inset_x + inset.width + 6, 34 + inset.height + 12], fill=(255, 255, 255))
    img.paste(inset, (inset_x, 40))
    d.text((inset_x, 34 + inset.height + 20), "Zoomed: the printed card", font=font("regular", 16), fill=(220, 224, 226))
    return img


def build_frames(shots: Dict[str, Any], live: Dict[str, Any], metrics: Dict[str, Any]) -> List[Tuple[str, Any, float]]:
    values = dict(metrics)
    values.update({k: v for k, v in live.items() if isinstance(v, (str, int, float))})
    base = {
        "title": title_card(metrics),
        "upload": (shots.get("upload"), shots.get("pip_upload")),
        "makecover": makecover_composite(shots["makecover_parts"], live) if "makecover_parts" in shots else None,
        "gate": gate_card(metrics),
        "fairness": fairness_card(metrics),
        "close": closing_card(metrics),
        "pdf": pdf_preview(shots["pdf_card"]) if "pdf_card" in shots else None,
    }
    out = []
    for shot in TIMELINE:
        src = base.get(shot["id"], shots.get(shot["id"]))
        pip = None
        if isinstance(src, tuple):
            src, pip = src
        if src is None:
            raise RuntimeError(f"no image captured for shot {shot['id']}")
        frame = compose(src, fill(shot["chapter"], values), fill(shot["caption"], values), fill(shot["sub"], values), pip)
        out.append((shot["id"], frame, float(shot["seconds"])))
    return out


# ---------------------------------------------------------------------------
# Encoding
# ---------------------------------------------------------------------------
def frame_sequence(frames: List[Tuple[str, Any, float]]):
    """Yields RGB frames: holds, FADE_S crossfades, and a thin progress bar."""
    from PIL import Image, ImageDraw

    total = sum(int(round(s * FPS)) for _, _, s in frames)
    n = 0
    fade_n = int(round(FADE_S * FPS))
    for i, (_, img, secs) in enumerate(frames):
        count = int(round(secs * FPS))
        nxt = frames[i + 1][1] if i + 1 < len(frames) else None
        for k in range(count):
            if nxt is not None and k >= count - fade_n:
                alpha = (k - (count - fade_n) + 1) / (fade_n + 1)
                fr = Image.blend(img, nxt, alpha)
            else:
                fr = img.copy()
            d = ImageDraw.Draw(fr)
            d.rectangle([0, HEIGHT - 4, int(WIDTH * (n + 1) / total), HEIGHT], fill=(94, 234, 212))
            n += 1
            yield fr


def encode(frames: List[Tuple[str, Any, float]], mp4: Path) -> None:
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise RuntimeError("ffmpeg not found on PATH")
    cmd = [ffmpeg, "-hide_banner", "-loglevel", "error", "-y",
           "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{WIDTH}x{HEIGHT}", "-r", str(FPS), "-i", "-",
           "-f", "lavfi", "-i", "anullsrc=channel_layout=stereo:sample_rate=48000",
           "-map", "0:v", "-map", "1:a", "-shortest",
           "-c:v", "libx264", "-preset", "slow", "-crf", "18", "-tune", "stillimage", "-profile:v", "high",
           "-level", "4.0", "-pix_fmt", "yuv420p", "-g", str(FPS * 2), "-threads", "1",
           "-x264-params", "threads=1:lookahead-threads=1",
           "-c:a", "aac", "-b:a", "96k", "-ac", "2",
           "-movflags", "+faststart", "-map_metadata", "-1", "-map_chapters", "-1",
           "-fflags", "+bitexact", "-flags:v", "+bitexact", "-flags:a", "+bitexact",
           str(mp4)]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    assert proc.stdin is not None
    try:
        for fr in frame_sequence(frames):
            proc.stdin.write(fr.tobytes())
    finally:
        proc.stdin.close()
    if proc.wait() != 0:
        raise RuntimeError("ffmpeg failed")


def contact_sheet(frames: List[Tuple[str, Any, float]], path: Path) -> None:
    from PIL import Image, ImageDraw

    cols, tw, th, pad, label_h = 4, 400, 225, 16, 26
    rows = (len(frames) + cols - 1) // cols
    sheet = Image.new("RGB", (cols * (tw + pad) + pad, rows * (th + label_h + pad) + pad + 50), (255, 255, 255))
    d = ImageDraw.Draw(sheet)
    d.text((pad, 14), "PetFinder.my - AI Fur Good v4.1 judge demo: one keyframe per shot", font=font("bold", 22),
           fill=INK)
    t = 0.0
    for i, (sid, img, secs) in enumerate(frames):
        x = pad + (i % cols) * (tw + pad)
        y = 50 + pad + (i // cols) * (th + label_h + pad)
        thumb = img.copy()
        thumb.thumbnail((tw, th), Image.LANCZOS)
        sheet.paste(thumb, (x, y))
        d.text((x, y + th + 4), f"{int(t // 60)}:{int(t % 60):02d}  {sid}", font=font("regular", 16), fill=INK)
        t += secs
    sheet.save(path, "PNG", optimize=True)


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def plan() -> Dict[str, Any]:
    t = 0.0
    shots = []
    for s in TIMELINE:
        shots.append({"id": s["id"], "start": round(t, 3), "seconds": s["seconds"], "chapter": s["chapter"],
                      "caption": s["caption"], "sub": s["sub"]})
        t += float(s["seconds"])
    return {"width": WIDTH, "height": HEIGHT, "fps": FPS, "total_seconds": total_seconds(),
            "max_seconds": MAX_SECONDS, "shots": shots, "caption_problems": caption_problems(),
            "metrics": load_artifact_metrics()}


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--out-dir", type=Path, help="where the MP4, keyframe sheet and SHA256SUMS are written")
    ap.add_argument("--plan", action="store_true", help="print the timeline JSON and exit (no browser)")
    ap.add_argument("--chrome-channel", default="chrome", help="Playwright channel of the installed browser")
    args = ap.parse_args(argv)
    if args.plan:
        print(json.dumps(plan(), indent=2))
        return 0 if not caption_problems() and total_seconds() <= MAX_SECONDS else 1
    if not args.out_dir:
        ap.error("--out-dir is required unless --plan")
    if caption_problems() or total_seconds() > MAX_SECONDS:
        print("timeline fails its own rules:", caption_problems(), total_seconds(), file=sys.stderr)
        return 1
    metrics = load_artifact_metrics()
    shots, live = capture(args.chrome_channel)
    frames = build_frames(shots, live, metrics)
    out = args.out_dir
    out.mkdir(parents=True, exist_ok=True)
    mp4, sheet = out / MP4_NAME, out / SHEET_NAME
    encode(frames, mp4)
    contact_sheet(frames, sheet)
    (out / SUMS_NAME).write_text("".join(f"{sha256(p)}  {p.name}\n" for p in (mp4, sheet)), encoding="utf-8")
    summary = {k: v for k, v in live.items() if isinstance(v, (str, int, float))}
    print(json.dumps({"mp4": mp4.name, "bytes": mp4.stat().st_size, "sha256": sha256(mp4),
                      "seconds": total_seconds(), "live": summary}, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
