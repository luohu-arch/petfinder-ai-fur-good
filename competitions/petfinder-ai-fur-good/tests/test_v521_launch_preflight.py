"""Offline tests for scripts/v521_launch_preflight.py (stdlib unittest only, 0 network, 0 subprocess).

The repository surfaces (frozen v5.2 files, the v5.2.1 draft, the launch card, the renderer pin) are checked in
place. The render folder lives outside the repository: these tests build a synthetic folder in a temporary
directory and point the pins at it. With env V521_RENDER_DIR set, the real Kokoro render is checked too.
Every negative case mutates an in-memory copy or a temporary copy, never a repository file.
"""

import contextlib
import copy
import hashlib
import importlib.util
import io
import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

sys.dont_write_bytecode = True

COMP = Path(__file__).resolve().parent.parent
SCRIPT = COMP / "scripts" / "v521_launch_preflight.py"


def _load():
    spec = importlib.util.spec_from_file_location("t_v521_launch_preflight", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


L = _load()
DRAFT = (COMP / L.DRAFT_PATH).read_text(encoding="utf-8")
CARD = (COMP / L.CARD_PATH).read_text(encoding="utf-8")

GOOD_QA = {
    "schema": "petfinder-v521-demo-render-qa/1",
    "verdict": "V521_RENDER_QA_GO",
    "counts": {"pass": 22, "fail": 0, "not_run": 0},
    "audio_backend": "kokoro",
    "manifest_sha12": "f6d686fe0667",
    "asr": {"status": "ASR_PASS", "edits": 12, "ref_words": 461},
    "upload_gate": {"status": "UPLOAD_READY_AFTER_BLIND_REVIEW", "reasons": []},
}
GATES = ["--blind-review-pass", "ctx_review1", "--pages-v52-green", "--video-url", "https://youtu.be/abcdefghijk",
         "--code-commit", "0123456789ab"]


def _run(argv):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        rc = L.main(argv)
    return rc, out.getvalue(), err.getvalue()


class TestPins(unittest.TestCase):
    def test_pins_command(self):
        rc, out, _ = _run(["pins"])
        self.assertEqual(rc, 0)
        p = json.loads(out)
        self.assertEqual(p["draft"]["sha12"], "3a222087eca2")
        self.assertEqual(p["draft"]["words"], 1489)
        self.assertEqual(p["render"]["v521_demo.mp4"]["sha12"], "8e29b8774057")
        self.assertEqual(p["render"]["v521_demo.en.srt"]["sha12"], "ecaa5cdbbd94")
        self.assertEqual(p["manifest_sha12"], "f6d686fe0667")
        self.assertIn("ecbeb7cb2e03", p["superseded"])
        self.assertIn("7f131671d676", p["refused_commits"])

    def test_srt_pin_matches_renderer(self):
        text = (COMP / L.RENDERER_PATH).read_text(encoding="utf-8")
        self.assertEqual(L.renderer_srt_pin(text), L.RENDER_FILES["v521_demo.en.srt"][1][:12])

    def test_frozen_v52_surface_in_place(self):
        for rel, want in L.FROZEN_V52.items():
            self.assertEqual(hashlib.sha256((COMP / rel).read_bytes()).hexdigest(), want, rel)

    def test_draft_and_card_pins_in_place(self):
        self.assertEqual(hashlib.sha256((COMP / L.DRAFT_PATH).read_bytes()).hexdigest(), L.DRAFT_SHA)
        self.assertEqual(hashlib.sha256((COMP / L.CARD_PATH).read_bytes()).hexdigest(), L.CARD_SHA)
        self.assertEqual(L.count_words(DRAFT), L.DRAFT_WORDS)
        self.assertLessEqual(L.DRAFT_WORDS, 1500)


class TestDraftText(unittest.TestCase):
    def test_real_draft_clean(self):
        self.assertEqual(L.check_draft_text(DRAFT), [])

    def test_missing_repo_line(self):
        bad = DRAFT.replace(L.HEADER_REPO_LINE, "The launched v5.2 Writeup is unchanged.")
        self.assertTrue(any("unchanged v5.2" in p for p in L.check_draft_text(bad)))

    def test_video_placeholder_once(self):
        bad = DRAFT.replace(L.HEADER_VIDEO_LINE, "> Demo video: https://youtu.be/abcdefghijk")
        probs = L.check_draft_text(bad)
        self.assertTrue(any("video placeholder" in p for p in probs))
        twice = DRAFT + "\n" + L.VIDEO_PLACEHOLDER + "\n"
        self.assertTrue(any("exactly once" in p for p in L.check_draft_text(twice)))

    def test_commit_placeholder_once(self):
        bad = DRAFT.replace(L.COMMIT_PLACEHOLDER, "0123456789ab")
        self.assertTrue(L.check_draft_text(bad))

    def test_v52_placeholder_refused(self):
        self.assertTrue(L.check_draft_text(DRAFT + "\n[[PENDING_V52_VIDEO_URL]]\n"))

    def test_over_1500_words(self):
        bad = DRAFT + "\n" + "word " * 20
        self.assertTrue(any("over 1,500" in p for p in L.check_draft_text(bad)))

    def test_v53_needs_zero_export_bytes(self):
        self.assertTrue(L.check_draft_text(DRAFT + "\nThe v5.3 model helps.\n"))
        self.assertTrue(L.check_draft_text(DRAFT.replace("No; 0 export bytes", "Yes, shipped", 1)))

    def test_v53_shipped_refused_even_with_bytes(self):
        self.assertTrue(L.check_draft_text(DRAFT + "\nv5.3 shipped; 0 export bytes\n"))

    def test_v53_fold_bypass(self):
        # Zero-width and full-width forms still count as v5.3.
        self.assertTrue(L.check_draft_text(DRAFT + "\nv5\u200b.3 helps\n"))
        self.assertTrue(L.check_draft_text(DRAFT + "\n\uff56\uff15\uff0e\uff13 helps\n"))


class TestCardText(unittest.TestCase):
    def test_real_card_clean(self):
        self.assertEqual(L.check_card_text(CARD), [])

    def test_superseded_value_unmarked(self):
        bad = CARD + "\nThe old MP4 `ecbeb7cb2e03` is still fine.\n"
        self.assertTrue(any("ecbeb7cb2e03" in p for p in L.check_card_text(bad)))

    def test_current_pin_missing(self):
        bad = CARD.replace("8e29b8774057", "8e29b877XXXX")
        self.assertTrue(any("8e29b8774057" in p for p in L.check_card_text(bad)))

    def test_pages_gate_required(self):
        bad = CARD.replace("Pages /v52/ green", "Pages ok")
        self.assertTrue(any("pages /v52/ green" in p for p in L.check_card_text(bad)))

    def test_v53_default_on_refused(self):
        self.assertTrue(L.check_card_text(CARD + "\nv5.3 is default-on; 0 export bytes.\n"))
        self.assertTrue(L.check_card_text(CARD + "\nv5.3 helps too.\n"))

    def test_forbidden_wording(self):
        self.assertTrue(L.check_card_text(CARD + "\nA " + "pre" + "view build.\n"))

    def test_repo_line_required(self):
        bad = CARD.replace("is unchanged and stays", "was replaced and stays")
        self.assertTrue(L.check_card_text(bad))


class TestQa(unittest.TestCase):
    def test_good(self):
        probs, status = L.check_qa(GOOD_QA)
        self.assertEqual(probs, [])
        self.assertEqual(status, L.GATE_READY)

    def _bad(self, mutate):
        qa = copy.deepcopy(GOOD_QA)
        mutate(qa)
        return L.check_qa(qa)[0]

    def test_say_backend_refused(self):
        self.assertTrue(self._bad(lambda q: q.__setitem__("audio_backend", "macos_say_fallback")))

    def test_counts_and_verdict(self):
        self.assertTrue(self._bad(lambda q: q.__setitem__("counts", {"pass": 21, "fail": 0, "not_run": 1})))
        self.assertTrue(self._bad(lambda q: q.__setitem__("verdict", "V521_RENDER_QA_INCOMPLETE")))

    def test_wer_over_three_percent(self):
        self.assertTrue(self._bad(lambda q: q["asr"].__setitem__("edits", 14)))
        self.assertTrue(self._bad(lambda q: q["asr"].__setitem__("edits", True)))
        self.assertTrue(self._bad(lambda q: q["asr"].__setitem__("ref_words", 0)))

    def test_gate_must_match_asr(self):
        self.assertTrue(self._bad(lambda q: q["upload_gate"].__setitem__("status", "HOLD_OWNER_REVIEW")))
        self.assertTrue(self._bad(lambda q: q["upload_gate"].__setitem__("status", L.GATE_LISTEN)))

    def test_pending_listen_path(self):
        qa = copy.deepcopy(GOOD_QA)
        qa["asr"] = {"status": "ASR_PENDING_OWNER_LISTEN"}
        qa["upload_gate"]["status"] = L.GATE_LISTEN
        self.assertEqual(L.check_qa(qa), ([], L.GATE_LISTEN))

    def test_asr_fail(self):
        self.assertTrue(self._bad(lambda q: q.__setitem__("asr", {"status": "ASR_FAIL_WER"})))
        self.assertTrue(self._bad(lambda q: q.pop("asr")))

    def test_not_object(self):
        self.assertTrue(L.check_qa([])[0])


class TestPreflightFake(unittest.TestCase):
    """End to end on the real repository with a synthetic render folder."""

    def setUp(self):
        self.saved = dict(L.RENDER_FILES)
        self.tmp = tempfile.mkdtemp(prefix="v521lp")
        self.write(GOOD_QA)

    def tearDown(self):
        L.RENDER_FILES.clear()
        L.RENDER_FILES.update(self.saved)
        shutil.rmtree(self.tmp)

    def write(self, qa):
        blobs = {
            "v521_demo.mp4": b"\x00\x00\x00\x18ftypisom fake",
            "v521_demo.en.srt": b"1\n00:00:03,000 --> 00:00:05,000\nfake\n",
            "v521_render_qa.json": json.dumps(qa, sort_keys=True).encode(),
            "v521_contact_sheet.png": b"\x89PNG\r\n\x1a\nfake",
        }
        for name, data in blobs.items():
            (Path(self.tmp) / name).write_bytes(data)
            L.RENDER_FILES[name] = (len(data), hashlib.sha256(data).hexdigest())
        self.srt_full = L.RENDER_FILES["v521_demo.en.srt"]

    def preflight(self, extra=(), fix_srt=True):
        orig = L.renderer_srt_pin
        if fix_srt:
            L.renderer_srt_pin = lambda text: L.RENDER_FILES["v521_demo.en.srt"][1][:12]
        try:
            rc, out, err = _run(["preflight", "--repo-root", str(COMP), "--render-dir", self.tmp] + list(extra))
        finally:
            L.renderer_srt_pin = orig
        return rc, (json.loads(out) if out else None), err

    def test_hold_without_gates(self):
        rc, rep, _ = self.preflight()
        self.assertEqual(rc, 5)
        self.assertEqual(rep["verdict"], "HOLD")
        self.assertEqual(rep["failed"], [])
        self.assertEqual(len(rep["gates_missing"]), 4)
        self.assertTrue(any("Pages /v52/" in g for g in rep["gates_missing"]))

    def test_go_with_all_gates(self):
        rc, rep, _ = self.preflight(GATES)
        self.assertEqual((rc, rep["verdict"]), (0, "LAUNCH_GO"))

    def test_pages_gate_alone_missing_holds(self):
        g = [x for x in GATES if x != "--pages-v52-green"]
        rc, rep, _ = self.preflight(g)
        self.assertEqual(rc, 5)
        self.assertEqual(rep["gates_missing"], ["Pages /v52/ green not attested (hard gate)"])

    def test_refused_commits(self):
        for commit in ("7f131671d676", "fb9a08d6fccb", "7f131671d676b5b2d68fd7c11b0545bb71e2d6d0"):
            g = GATES[:-1] + [commit]
            rc, rep, _ = self.preflight(g)
            self.assertEqual(rc, 5, commit)

    def test_bad_video_url(self):
        for url in ("https://youtu.be/short", "http://youtu.be/abcdefghijk", "https://youtu.be/abcdefghijk?x"):
            g = list(GATES)
            g[g.index("--video-url") + 1] = url
            self.assertEqual(self.preflight(g)[0], 5, url)

    def test_unsafe_blind_ref(self):
        g = list(GATES)
        g[1] = "bad ref; rm"
        self.assertEqual(self.preflight(g)[0], 2)

    def test_listen_path_needs_signoff(self):
        qa = copy.deepcopy(GOOD_QA)
        qa["asr"] = {"status": "ASR_PENDING_OWNER_LISTEN"}
        qa["upload_gate"]["status"] = L.GATE_LISTEN
        self.write(qa)
        rc, rep, _ = self.preflight(GATES)
        self.assertEqual(rc, 5)
        mp4_12 = L.RENDER_FILES["v521_demo.mp4"][1][:12]
        rc, rep, _ = self.preflight(GATES + ["--owner-listen-signoff", mp4_12])
        self.assertEqual(rc, 0)

    def test_machine_fail_wins(self):
        (Path(self.tmp) / "v521_demo.mp4").write_bytes(b"changed")
        rc, rep, _ = self.preflight(GATES)
        self.assertEqual(rc, 1)
        self.assertIn("render:v521_demo.mp4", rep["failed"])

    def test_extra_file_fails(self):
        (Path(self.tmp) / "extra.wav").write_bytes(b"x")
        rc, rep, _ = self.preflight(GATES)
        self.assertEqual(rc, 1)
        self.assertIn("render:file_set", rep["failed"])

    def test_symlink_file_fails(self):
        p = Path(self.tmp) / "v521_demo.mp4"
        data = p.read_bytes()
        p.unlink()
        real = Path(self.tmp + "_real.mp4")
        real.write_bytes(data)
        try:
            os.symlink(str(real), str(p))
            rc, rep, _ = self.preflight(GATES)
            self.assertEqual(rc, 1)
        finally:
            real.unlink()

    def test_srt_pin_mismatch_fails(self):
        rc, rep, _ = self.preflight(GATES, fix_srt=False)
        self.assertEqual(rc, 1)
        self.assertIn("renderer:srt_pin", rep["failed"])

    def test_bad_qa_json_fails(self):
        (Path(self.tmp) / "v521_render_qa.json").write_bytes(b"{not json")
        L.RENDER_FILES["v521_render_qa.json"] = (9, hashlib.sha256(b"{not json").hexdigest())
        rc, rep, _ = self.preflight(GATES)
        self.assertEqual(rc, 1)
        self.assertIn("render:qa", rep["failed"])

    def test_out_written_once(self):
        out = os.path.join(self.tmp + "_o.json")
        try:
            rc, _, _ = self.preflight(["--out", out])
            self.assertEqual(rc, 5)
            self.assertEqual(json.loads(Path(out).read_text())["schema"], L.SCHEMA)
            rc, _, err = self.preflight(["--out", out])
            self.assertEqual(rc, 2)
        finally:
            if os.path.exists(out):
                os.unlink(out)

    def test_bad_cli(self):
        self.assertEqual(_run(["preflight"])[0], 2)
        self.assertEqual(_run([])[0], 2)
        self.assertEqual(_run(["preflight", "--repo-root", "/nonexistent-dir-v521", "--render-dir", self.tmp])[0],
                         2)


@unittest.skipUnless(os.environ.get("V521_RENDER_DIR"), "real render folder not given (V521_RENDER_DIR)")
class TestRealRender(unittest.TestCase):
    def test_real_render_hold_then_go(self):
        rdir = os.environ["V521_RENDER_DIR"]
        rc, out, _ = _run(["preflight", "--repo-root", str(COMP), "--render-dir", rdir])
        rep = json.loads(out)
        self.assertEqual((rc, rep["failed"]), (5, []))
        self.assertEqual(rep["upload_gate"], L.GATE_READY)
        rc, out, _ = _run(["preflight", "--repo-root", str(COMP), "--render-dir", rdir] + GATES)
        self.assertEqual(rc, 0)


if __name__ == "__main__":
    unittest.main()
