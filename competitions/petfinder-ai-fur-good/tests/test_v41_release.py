#!/usr/bin/env python3
"""v4.1 release tests: the fail-closed release gate (`scripts/verify_v41_release.py`),
the writeup / storyboard gates it applies, and the offline parts of the demo video
builder (`scripts/build_v41_demo_video.py`: timeline, captions, artifact parsing, test
photos, card rendering and a tiny real ffmpeg encode).

Stdlib + Node only, except the rendering tests, which need Pillow (and ffmpeg for the
encode). Nothing here starts a browser or touches the network.
"""

from __future__ import annotations

import hashlib
import importlib
import io
import json
import re
import shutil
import struct
import sys
import tempfile
import unittest
from pathlib import Path

COMPETITION_DIR = Path(__file__).resolve().parent.parent
SCRIPTS = COMPETITION_DIR / "scripts"
DOCS = COMPETITION_DIR / "docs"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

vr = importlib.import_module("verify_v41_release")
bv = importlib.import_module("build_v41_demo_video")

try:
    import PIL  # noqa: F401

    HAVE_PIL = True
except ImportError:  # bare system python
    HAVE_PIL = False
HAVE_FFMPEG = bool(shutil.which("ffmpeg") and shutil.which("ffprobe"))

PINNED = "3776db3b243031c0a13760643f04d962824168796914a2af5abed78470df556b"
# Built from parts so this file never holds the literal tokens the gate hunts for.
PLACEHOLDER = "[PENDING_" + "REAL_T4_RUN]"


def _copy_tree() -> Path:
    """A throwaway competition tree (docs, web/data, scripts) the mutation tests may edit."""
    tmp = Path(tempfile.mkdtemp(prefix="v41rel_"))
    shutil.copytree(DOCS, tmp / "docs")
    shutil.copytree(COMPETITION_DIR / "web" / "data", tmp / "web" / "data")
    (tmp / "scripts").mkdir()
    for name in ("build_v41_demo_video.py", "verify_v41_release.py", "build_v4_notebook.py"):
        shutil.copy2(SCRIPTS / name, tmp / "scripts" / name)
    shutil.copytree(COMPETITION_DIR / "notebooks", tmp / "notebooks")
    for d in ("src", "tests"):
        (tmp / d).mkdir(exist_ok=True)
    return tmp


def _edit(path: Path, old: str, new: str) -> None:
    text = path.read_text(encoding="utf-8")
    assert old in text, old
    path.write_text(text.replace(old, new, 1), encoding="utf-8")


class TestReleaseGateOnTheRealRepo(unittest.TestCase):
    def test_pinned_weights_are_untouched(self) -> None:
        self.assertEqual(vr.PINNED_WEIGHTS_SHA256, PINNED)
        r = vr.check_weights_sha()
        self.assertTrue(r.ok, r.problems)
        h = hashlib.sha256((COMPETITION_DIR / "web" / "data" / "model_weights.json").read_bytes()).hexdigest()
        self.assertEqual(h, PINNED)

    def test_every_static_gate_passes(self) -> None:
        results = vr.run_all(video=None)
        self.assertEqual([r.name for r in results if not r.ok], [], [r.problems for r in results if not r.ok])
        names = {r.name for r in results}
        self.assertEqual(names, {"weights_sha256", "fallback_parity", "writeup_words", "writeup_numbers",
                                 "placeholders", "links", "pii", "storyboard_video", "js_syntax", "notebook"})
        js = next(r for r in results if r.name == "js_syntax")
        self.assertEqual(js.info["files"], 11)
        nb = next(r for r in results if r.name == "notebook")
        self.assertEqual(nb.info["undefined_names"], 0)

    def test_writeup_is_at_most_1500_words_and_has_no_placeholder(self) -> None:
        text = (DOCS / "v4_writeup_draft.md").read_text(encoding="utf-8")
        r = vr.check_writeup_words()
        self.assertTrue(r.ok)
        self.assertEqual(r.info["words"], len(text.split()))
        self.assertLessEqual(r.info["words"], 1500)
        self.assertLessEqual(r.info["words_excluding_markdown_symbols"], r.info["words"])
        self.assertNotIn(PLACEHOLDER, text)
        self.assertNotRegex(text, r"DRAFT|\[TODO")

    def test_writeup_links_are_https_allowlisted_and_paths_exist(self) -> None:
        r = vr.check_links()
        self.assertTrue(r.ok, r.problems)
        self.assertGreaterEqual(r.info["repo_paths"], 5)
        for url in r.info["urls"]:
            self.assertTrue(url.startswith("https://"), url)

    def test_checklist_covers_pages_youtube_and_kaggle(self) -> None:
        text = (DOCS / "v41_release_checklist.md").read_text(encoding="utf-8")
        for needle in ("luohu-arch/petfinder-ai-fur-good", "GitHub Pages", "Unlisted", "Kaggle Writeup",
                       "verify_v41_release.py --video", "shasum -a 256 -c SHA256SUMS", PINNED):
            self.assertIn(needle, text)
        self.assertNotRegex(text, r"\bgit push\b|\bgh\s")  # the owner pushes by hand; no CLI recipe for it


class TestReleaseGateFailsClosed(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = _copy_tree()

    def tearDown(self) -> None:
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_copy_starts_clean(self) -> None:
        for fn in (vr.check_weights_sha, vr.check_fallback_parity, vr.check_writeup_words, vr.check_writeup_numbers):
            r = fn(self.tmp)
            self.assertTrue(r.ok, (r.name, r.problems))

    def test_tampered_weights_fail_sha_and_parity(self) -> None:
        w = self.tmp / "web" / "data" / "model_weights.json"
        w.write_bytes(w.read_bytes() + b"\n")  # one byte: same JSON, different file
        self.assertFalse(vr.check_weights_sha(self.tmp).ok)
        self.assertTrue(vr.check_fallback_parity(self.tmp).ok)
        data = json.loads(w.read_text(encoding="utf-8"))
        data["threshold"] = 0.6
        w.write_text(json.dumps(data), encoding="utf-8")
        self.assertFalse(vr.check_weights_sha(self.tmp).ok)
        self.assertFalse(vr.check_fallback_parity(self.tmp).ok)

    def test_broken_fallback_fails(self) -> None:
        (self.tmp / "web" / "data" / "fallback_bundle.js").write_text("window.x = 1;", encoding="utf-8")
        self.assertFalse(vr.check_fallback_parity(self.tmp).ok)

    def test_a_changed_metric_in_the_writeup_fails(self) -> None:
        _edit(self.tmp / "docs" / "v4_writeup_draft.md", "| ROC-AUC | 0.6895 | 0.6907 |", "| ROC-AUC | 0.6895 | 0.6917 |")
        r = vr.check_writeup_numbers(self.tmp)
        self.assertFalse(r.ok)
        self.assertTrue(any("ROC-AUC" in p or "0.6917" in p for p in r.problems), r.problems)

    def test_a_dropped_flagged_group_fails(self) -> None:
        wp = self.tmp / "docs" / "v4_writeup_draft.md"
        wp.write_text(wp.read_text(encoding="utf-8").replace("Labuan", "the islands"), encoding="utf-8")
        self.assertFalse(vr.check_writeup_numbers(self.tmp).ok)

    def test_an_invented_metric_fails(self) -> None:
        wp = self.tmp / "docs" / "v4_writeup_draft.md"
        wp.write_text(wp.read_text(encoding="utf-8") + "\nIt also scores 0.7777 on a secret set.\n", encoding="utf-8")
        r = vr.check_writeup_numbers(self.tmp)
        self.assertIn("4-decimal metric 0.7777 is not printed by any real artifact", r.problems)

    def test_report_and_bundle_metadata_must_agree(self) -> None:
        _edit(self.tmp / "docs" / "v4_cv_report.md", "| group | 0.6907 |", "| group | 0.6908 |")
        self.assertFalse(vr.check_writeup_numbers(self.tmp).ok)

    def test_word_limit(self) -> None:
        wp = self.tmp / "docs" / "v4_writeup_draft.md"
        base = wp.read_text(encoding="utf-8")
        wp.write_text(base + " word" * (vr.MAX_WORDS + 1 - vr.count_words(base)), encoding="utf-8")
        self.assertFalse(vr.check_writeup_words(self.tmp).ok)
        self.assertTrue(vr.check_writeup_words(self.tmp, limit=10 ** 6).ok)

    def test_placeholder_fails(self) -> None:
        p = self.tmp / "docs" / "v41_release_checklist.md"
        p.write_text(p.read_text(encoding="utf-8") + "\n" + PLACEHOLDER + "\n", encoding="utf-8")
        self.assertFalse(vr.check_placeholders([p]).ok)
        q = self.tmp / "docs" / "todo.md"
        q.write_text("Fill in " + "[TO" + "DO: link] later", encoding="utf-8")
        self.assertFalse(vr.check_placeholders([q]).ok)
        self.assertFalse(vr.check_placeholders([self.tmp / "docs" / "missing.md"]).ok)

    def test_bad_links_fail(self) -> None:
        wp = self.tmp / "docs" / "v4_writeup_draft.md"
        base = wp.read_text(encoding="utf-8")
        for extra in ("See http://luohu-arch.github.io/petfinder-ai-fur-good/ .",
                      "See https://example.com/x .",
                      "See `docs/does_not_exist.md`.",
                      "See [the gate](docs/nope.json)."):
            wp.write_text(base + "\n" + extra + "\n", encoding="utf-8")
            self.assertFalse(vr.check_links(self.tmp).ok, extra)
        wp.write_text(base, encoding="utf-8")
        self.assertTrue(vr.check_links(self.tmp).ok)

    def test_pii_scan(self) -> None:
        f = self.tmp / "docs" / "pii.md"
        for bad in ("mail me: someone" + "@" + "example.org", "/Users/" + "someone/notes", "/home/" + "someone/x",
                    "rescuer " + "0123456789abcdef" * 2, "built by Zed" + "kowski"):
            f.write_text(bad, encoding="utf-8")
            self.assertFalse(vr.check_pii([f], local_user="zedkowski").ok, bad)
        f.write_text("@media print { } and @page A4; contact via the Kaggle discussion.", encoding="utf-8")
        self.assertTrue(vr.check_pii([f], local_user="zedkowski").ok)

    def test_storyboard_5_bin_rule_and_runtime(self) -> None:
        sb = self.tmp / "docs" / "v4_video_storyboard.md"
        self.assertTrue(vr.check_storyboard_and_video_plan(self.tmp).ok)
        base = sb.read_text(encoding="utf-8")
        sb.write_text(base + "\n- Calibration is 0.0063.\n", encoding="utf-8")
        self.assertFalse(vr.check_storyboard_and_video_plan(self.tmp).ok)
        sb.write_text(base.replace("| 2:22-2:30 |", "| 2:22-3:30 |"), encoding="utf-8")
        self.assertFalse(vr.check_storyboard_and_video_plan(self.tmp).ok)


class TestVideoProbe(unittest.TestCase):
    GOOD = {
        "streams": [
            {"codec_type": "video", "codec_name": "h264", "profile": "High", "pix_fmt": "yuv420p", "width": 1280,
             "height": 720, "avg_frame_rate": "30/1"},
            {"codec_type": "audio", "codec_name": "aac", "channels": 2},
        ],
        "format": {"duration": "154.500000"},
    }

    def _probe(self, **video):
        p = json.loads(json.dumps(self.GOOD))
        p["streams"][0].update(video)
        return p

    def test_good_probe_passes(self) -> None:
        self.assertEqual(vr.evaluate_probe(self.GOOD), [])

    def test_each_violation_fails(self) -> None:
        self.assertTrue(vr.evaluate_probe(self._probe(codec_name="hevc")))
        self.assertTrue(vr.evaluate_probe(self._probe(pix_fmt="yuv444p")))
        self.assertTrue(vr.evaluate_probe(self._probe(width=1920, height=1080)))
        self.assertTrue(vr.evaluate_probe(self._probe(avg_frame_rate="25/1")))
        long = json.loads(json.dumps(self.GOOD))
        long["format"]["duration"] = "180.5"
        self.assertTrue(vr.evaluate_probe(long))
        mono = json.loads(json.dumps(self.GOOD))
        mono["streams"][1]["channels"] = 1
        self.assertTrue(vr.evaluate_probe(mono))
        self.assertTrue(vr.evaluate_probe({"streams": [], "format": {}}))

    def test_faststart_atom_order(self) -> None:
        def atom(kind: bytes, payload: bytes = b"") -> bytes:
            return struct.pack(">I4s", 8 + len(payload), kind) + payload

        with tempfile.TemporaryDirectory() as tmp:
            fast, slow = Path(tmp) / "fast.mp4", Path(tmp) / "slow.mp4"
            fast.write_bytes(atom(b"ftyp", b"isom") + atom(b"moov", b"x" * 20) + atom(b"mdat", b"y" * 50))
            slow.write_bytes(atom(b"ftyp", b"isom") + atom(b"mdat", b"y" * 50) + atom(b"moov", b"x" * 20))
            self.assertEqual(vr.top_level_atoms(fast), ["ftyp", "moov", "mdat"])
            self.assertEqual(vr.top_level_atoms(slow), ["ftyp", "mdat", "moov"])

    def test_sha256sums(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            a = Path(tmp) / "a.bin"
            a.write_bytes(b"abc")
            sums = Path(tmp) / "SHA256SUMS"
            sums.write_text(f"{hashlib.sha256(b'abc').hexdigest()}  a.bin\n", encoding="utf-8")
            self.assertEqual(vr.check_sums_file(sums), [])
            a.write_bytes(b"abd")
            self.assertTrue(vr.check_sums_file(sums))
            sums.write_text("nonsense\n", encoding="utf-8")
            self.assertTrue(vr.check_sums_file(sums))

    def test_missing_video_fails(self) -> None:
        self.assertFalse(vr.check_video(Path(tempfile.gettempdir()) / "no_such_video_v41.mp4").ok)


class TestVideoBuilderPlan(unittest.TestCase):
    def test_timeline_is_judge_length_and_covers_every_storyboard_beat(self) -> None:
        secs = bv.total_seconds()
        self.assertLessEqual(secs, 180)
        self.assertGreaterEqual(secs, 120)
        self.assertLessEqual(secs, 165)
        ids = [s["id"] for s in bv.TIMELINE]
        self.assertEqual(len(ids), len(set(ids)))
        for beat in ("title", "sparse", "edited", "upload", "makecover", "bcp", "bm1", "csv", "calc10000", "sponsor",
                     "abuse", "mau", "card", "pdf", "gate", "notebook", "fairness", "close"):
            self.assertIn(beat, ids)
        # storyboard order: score -> photos -> EN/BM -> CSV -> calculator -> money flow -> anti-abuse -> 1,000 MAU
        # -> action card -> gate -> notebook -> fairness -> close
        order = [ids.index(b) for b in ("sparse", "upload", "bcp", "bm1", "csv", "calc10000", "sponsor", "abuse", "mau",
                                        "card", "gate", "notebook", "fairness", "close")]
        self.assertEqual(order, sorted(order))
        self.assertTrue(all(s["seconds"] >= 3 for s in bv.TIMELINE))

    def test_captions_pass_their_own_rules_and_use_only_known_values(self) -> None:
        self.assertEqual(bv.caption_problems(), [])
        metrics = bv.load_artifact_metrics()
        known = set(metrics) | set(bv.LIVE_KEYS)
        for shot in bv.TIMELINE:
            for field in ("chapter", "caption", "sub"):
                for key in re.findall(r"\{([a-z0-9_]+)\}", shot[field]):
                    self.assertIn(key, known, (shot["id"], key))
        bad = [{"id": "x", "caption": "ECE 0.0063", "sub": ""}]
        self.assertTrue(bv.caption_problems(bad))
        self.assertEqual(bv.caption_problems([{"id": "x", "caption": "ECE 0.0063 (5 bins)", "sub": ""}]), [])
        self.assertTrue(bv.caption_problems([{"id": "x", "caption": "see /Users/" + "a/b", "sub": ""}]))

    def test_no_metric_is_typed_into_a_caption(self) -> None:
        for shot in bv.TIMELINE:
            text = shot["caption"] + shot["sub"]
            self.assertNotRegex(text, r"(?<![\d.$])0\.\d{4}", shot["id"])
            self.assertNotRegex(text, r"\d+(\.\d)?%", shot["id"])

    def test_filled_captions_fit_the_bar_and_reading_speed(self) -> None:
        values = dict(bv.load_artifact_metrics())
        # values the frozen v4.1 render read back from the live page (keyframe sheet) and cost_summary.json
        values.update({"sparse_prob": "85.1%", "edited_prob": "81.8%", "pre_upload_prob": "64.9%", "upload_prob": "64.4%",
                       "cover_prob": "63.4%", "promoted": 3, "csv_rows": 5, "csv_high": 2, "calc10000_edge": "$0.00",
                       "calc10000_gpu": "$255.50", "calc10000_vlm": "$54.80", "care_tiers": "$12, $25 or $40",
                       "match_pct": "+15%", "abuse_blocked": 5, "abuse_flagged": 1, "mau_infra": "$1.50",
                       "mau_net": "94.10%", "mau_net_match": "94.40%", "prem_infra": "$100.88", "prem_net": "60.98%",
                       "pdf_pages": 1})
        self.assertEqual(bv.resolved_caption_problems(values), [])
        self.assertTrue(bv.caption_problems([{"id": "x", "caption": "y" * 85, "sub": ""}]))
        self.assertTrue(bv.caption_problems([{"id": "x", "caption": "", "sub": "y" * 71}]))

    def test_closing_card_source_links_the_live_pages_demo(self) -> None:
        import inspect

        src = inspect.getsource(bv.closing_card)
        self.assertIn("\"Live demo: https://luohu-arch.github.io/petfinder-ai-fur-good/\"", src)
        self.assertNotIn("competitions/petfinder-ai-fur-good/web", src)

    def test_fill_refuses_unknown_placeholders(self) -> None:
        self.assertEqual(bv.fill("a {x} b", {"x": 1}), "a 1 b")
        with self.assertRaises(KeyError):
            bv.fill("a {missing}", {})

    def test_artifact_metrics_match_the_real_run(self) -> None:
        m = bv.load_artifact_metrics()
        gate = json.loads((DOCS / "v4_promotion_gate.json").read_text(encoding="utf-8"))
        fair = json.loads((DOCS / "fairness_audit_v4.json").read_text(encoding="utf-8"))
        self.assertEqual((m["decision"], m["checks_passed"], m["checks_total"]),
                         (gate["decision"], len(gate["checks"]), len(gate["checks"])))
        self.assertEqual((m["v4_auc"], m["v4_f1"], m["v4_brier"], m["v4_ece5"]), ("0.6907", "0.6449", "0.2227", "0.0063"))
        self.assertEqual((m["v3_auc"], m["threshold"]), ("0.6895", "0.6895"))
        self.assertEqual((m["student_bytes"], m["bundle_bytes"]), (27072, 157912))
        self.assertEqual(m["bundle_bytes"], (COMPETITION_DIR / "web" / "data" / "model_weights.json").stat().st_size)
        self.assertEqual((m["n_records"], m["ece10"]), (fair["n_records"], f"{fair['overall']['ece']:.4f}"))
        for dim in ("species", "breed_group", "age_band", "rescuer_volume"):
            self.assertEqual(m["dims"][dim]["flagged"], [])
        self.assertEqual(m["dims"]["breed1"]["flagged"], ["Domestic Long Hair", "Siamese", "Persian"])
        self.assertEqual(len(m["dims"]["state"]["suppressed"]), 5)

    def test_plan_cli_is_offline_and_clean(self) -> None:
        buf = io.StringIO()
        old = sys.stdout
        sys.stdout = buf
        try:
            rc = bv.main(["--plan"])
        finally:
            sys.stdout = old
        self.assertEqual(rc, 0)
        plan = json.loads(buf.getvalue())
        self.assertEqual((plan["width"], plan["height"], plan["fps"]), (1280, 720, 30))
        self.assertEqual(plan["caption_problems"], [])
        self.assertEqual(plan["shots"][-1]["start"] + plan["shots"][-1]["seconds"], plan["total_seconds"])

    def test_builder_never_writes_into_the_repo_or_commits_mp4(self) -> None:
        src = (SCRIPTS / "build_v41_demo_video.py").read_text(encoding="utf-8")
        self.assertIn('channel=chrome_channel, headless=True', src)
        self.assertIn('("127.0.0.1", 0)', src)
        self.assertNotRegex(src, r"api_key|openai|elevenlabs|tts", "no paid API / TTS")
        tracked_mp4 = [p for p in COMPETITION_DIR.rglob("*.mp4")]
        self.assertEqual(tracked_mp4, [])


@unittest.skipUnless(HAVE_PIL, "Pillow not installed")
class TestVideoBuilderRendering(unittest.TestCase):
    def test_test_photos_are_deterministic_and_metadata_free(self) -> None:
        from PIL import Image

        for v in ("night", "daylight", "indoor", "porch"):
            a, b = bv.draw_test_photo(v), bv.draw_test_photo(v)
            self.assertEqual(a, b)
            im = Image.open(io.BytesIO(a))
            self.assertEqual(im.size, (480, 360))
            self.assertFalse(im.info.get("exif"))
        self.assertLess(sum(Image.open(io.BytesIO(bv.draw_test_photo("night"))).convert("L").getdata()),
                        sum(Image.open(io.BytesIO(bv.draw_test_photo("daylight"))).convert("L").getdata()))

    def test_cards_and_frames_have_the_video_geometry(self) -> None:
        m = bv.load_artifact_metrics()
        self.assertEqual((bv.CAPTION_H, bv.SHOT_H), (140, 580))
        for card in (bv.title_card(m), bv.gate_card(m), bv.fairness_card(m), bv.notebook_card(m), bv.closing_card(m)):
            self.assertEqual(card.size, (1280, 580))
        frame = bv.compose(bv.title_card(m), "chapter", "caption", "sub")
        self.assertEqual(frame.size, (1280, 720))
        frames = [("a", frame, 1.0), ("b", bv.compose(bv.gate_card(m), "c", "d", "e"), 1.0)]
        seq = list(bv.frame_sequence(frames))
        self.assertEqual(len(seq), 60)
        self.assertTrue(all(f.size == (1280, 720) for f in seq))

    def test_closing_card_shows_the_live_pages_url_not_a_repo_path(self) -> None:
        from PIL import ImageDraw

        drawn: list = []
        orig = ImageDraw.ImageDraw.text

        def spy(self_, xy, text, *a, **k):
            drawn.append(str(text))
            return orig(self_, xy, text, *a, **k)

        ImageDraw.ImageDraw.text = spy
        try:
            bv.closing_card(bv.load_artifact_metrics())
        finally:
            ImageDraw.ImageDraw.text = orig
        joined = "\n".join(drawn)
        self.assertIn("Live demo: https://luohu-arch.github.io/petfinder-ai-fur-good/", drawn)
        self.assertNotIn("competitions/petfinder-ai-fur-good/web", joined)
        self.assertNotIn("Static page", joined)

    @unittest.skipUnless(HAVE_FFMPEG, "ffmpeg/ffprobe not installed")
    def test_tiny_encode_passes_the_video_gate(self) -> None:
        m = bv.load_artifact_metrics()
        frames = [("title", bv.compose(bv.title_card(m), "t", "c", "s"), 1.0),
                  ("gate", bv.compose(bv.gate_card(m), "t", "c", "s"), 1.0)]
        with tempfile.TemporaryDirectory() as tmp:
            mp4 = Path(tmp) / "tiny.mp4"
            bv.encode(frames, mp4)
            bv.contact_sheet(frames, Path(tmp) / "sheet.png")
            (Path(tmp) / "SHA256SUMS").write_text(f"{bv.sha256(mp4)}  tiny.mp4\n", encoding="utf-8")
            r = vr.check_video(mp4)
            self.assertTrue(r.ok, r.problems)
            self.assertEqual((r.info["size"], r.info["pix_fmt"]), ("1280x720", "yuv420p"))
            self.assertLessEqual(r.info["duration_s"], 2.2)
            self.assertEqual(r.info["audio"], ["aac/2ch"])


if __name__ == "__main__":
    unittest.main()
