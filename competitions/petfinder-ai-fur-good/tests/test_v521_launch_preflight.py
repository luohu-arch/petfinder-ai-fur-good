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
COST = json.loads((COMP / L.COST_PATH).read_text(encoding="utf-8"))

GOOD_QA = {
    "schema": "petfinder-v521-demo-render-qa/1",
    "verdict": "V521_RENDER_QA_GO",
    "counts": {"pass": 22, "fail": 0, "not_run": 0},
    "audio_backend": "kokoro",
    "manifest_sha12": "f6d686fe0667",
    "asr": {"status": "ASR_PASS", "edits": 12, "ref_words": 461, "wer": 0.026},
    "upload_gate": {"status": "UPLOAD_READY_AFTER_BLIND_REVIEW", "reasons": []},
    "render": {"voice": {"backend": "kokoro", "license": "Apache-2.0", "name": "am_michael",
                         "model_sha256": dict(L.KOKORO_SHA256)}},
    "artifacts": {k: {"bytes": v[0], "sha256": v[1]} for k, v in L.RENDER_FILES.items()
                  if k != "v521_render_qa.json"},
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
        self.assertEqual(p["draft"]["sha12"], "c5b0608aeec8")
        self.assertEqual(p["draft"]["words"], 1490)
        self.assertEqual(p["cost_summary"]["sha12"], "d7289c5fb717")
        self.assertIn("3a222087eca2", p["superseded"])
        self.assertIn("50f6e47e07eb", p["refused_commits"])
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


class _FakeRender:
    """Synthetic render folder (mixin): setUp/tearDown, write() and preflight() helpers, no tests of its own."""

    def setUp(self):
        self.saved = dict(L.RENDER_FILES)
        self.tmp = tempfile.mkdtemp(prefix="v521lp")
        self.write(GOOD_QA)

    def tearDown(self):
        L.RENDER_FILES.clear()
        L.RENDER_FILES.update(self.saved)
        shutil.rmtree(self.tmp)

    def write(self, qa, raw=None, fill_artifacts=True):
        blobs = {
            "v521_demo.mp4": b"\x00\x00\x00\x18ftypisom fake",
            "v521_demo.en.srt": b"1\n00:00:03,000 --> 00:00:05,000\nfake\n",
            "v521_contact_sheet.png": b"\x89PNG\r\n\x1a\nfake",
        }
        if fill_artifacts:
            qa = copy.deepcopy(qa)
            qa["artifacts"] = {k: {"bytes": len(v), "sha256": hashlib.sha256(v).hexdigest()}
                               for k, v in blobs.items()}
        blobs["v521_render_qa.json"] = raw if raw is not None else json.dumps(qa, sort_keys=True).encode()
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


class TestPreflightFake(_FakeRender, unittest.TestCase):
    """End to end on the real repository with a synthetic render folder."""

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


class TestDelta1PathGuards(_FakeRender, unittest.TestCase):
    """R0 I-1: every path bypass exits 2 with empty stdout and no traceback; nothing is written."""

    def setUp(self):
        super().setUp()
        self.base = tempfile.mkdtemp(prefix="v521lpp")

    def tearDown(self):
        shutil.rmtree(self.base)
        super().tearDown()

    def run_paths(self, repo_root, render_dir, extra=()):
        orig = L.renderer_srt_pin
        L.renderer_srt_pin = lambda text: L.RENDER_FILES["v521_demo.en.srt"][1][:12]
        try:
            return _run(["preflight", "--repo-root", repo_root, "--render-dir", render_dir] + GATES + list(extra))
        finally:
            L.renderer_srt_pin = orig

    def assert_unsafe(self, res):
        rc, out, err = res
        self.assertEqual(rc, 2, err)
        self.assertEqual(out, "")
        self.assertTrue(err.startswith("UNSAFE:"), err)
        self.assertNotIn("Traceback", err)

    def test_baseline_go(self):
        self.assertEqual(self.run_paths(str(COMP), self.tmp)[0], 0)

    def test_render_dir_symlink_trailing_slash(self):
        link = os.path.join(self.base, "sym_render")
        os.symlink(self.tmp, link)
        self.assert_unsafe(self.run_paths(str(COMP), link + "/"))
        self.assert_unsafe(self.run_paths(str(COMP), link + "//"))
        self.assert_unsafe(self.run_paths(str(COMP), link))

    def test_repo_root_symlink_trailing_slash(self):
        link = os.path.join(self.base, "sym_repo_leaf")
        os.symlink(str(COMP), link)
        self.assert_unsafe(self.run_paths(link + "/", self.tmp))
        self.assert_unsafe(self.run_paths(link, self.tmp))

    def test_render_dir_symlinked_parent(self):
        link = os.path.join(self.base, "sym_parent")
        os.symlink(os.path.dirname(self.tmp), link)
        self.assert_unsafe(self.run_paths(str(COMP), os.path.join(link, os.path.basename(self.tmp))))

    def test_repo_root_symlinked_parent(self):
        link = os.path.join(self.base, "sym_repo_parent")
        os.symlink(str(COMP.parent), link)
        self.assert_unsafe(self.run_paths(os.path.join(link, COMP.name), self.tmp))

    def test_render_dir_dotdot(self):
        trav = os.path.join(self.tmp, "..", os.path.basename(self.tmp))
        self.assert_unsafe(self.run_paths(str(COMP), trav))
        self.assert_unsafe(self.run_paths(str(COMP), os.path.join(self.tmp, ".")))
        self.assert_unsafe(self.run_paths(str(COMP) + "/../" + COMP.name, self.tmp))

    def test_relative_dirs(self):
        self.assert_unsafe(self.run_paths("competitions/petfinder-ai-fur-good", self.tmp))
        self.assert_unsafe(self.run_paths(str(COMP), os.path.basename(self.tmp)))

    def test_ctrl_in_dirs(self):
        self.assert_unsafe(self.run_paths(str(COMP), self.tmp + "\x7f"))
        self.assert_unsafe(self.run_paths(str(COMP) + "\x01", self.tmp))

    def test_out_dotdot(self):
        os.mkdir(os.path.join(self.base, "sub"))
        out = os.path.join(self.base, "sub", "..", "trav_out.json")
        self.assert_unsafe(self.run_paths(str(COMP), self.tmp, ["--out", out]))
        self.assertFalse(os.path.lexists(os.path.join(self.base, "trav_out.json")))

    def test_out_symlinked_parent(self):
        real = os.path.join(self.base, "real_out_dir")
        os.mkdir(real)
        link = os.path.join(self.base, "sym_out_parent")
        os.symlink(real, link)
        self.assert_unsafe(self.run_paths(str(COMP), self.tmp, ["--out", os.path.join(link, "via_sym.json")]))
        self.assertEqual(os.listdir(real), [])

    def test_out_del_and_ctrl(self):
        for name in ("bad\x7fdel.json", "bad\x01ctrl.json", "bad\nnl.json"):
            self.assert_unsafe(self.run_paths(str(COMP), self.tmp, ["--out", os.path.join(self.base, name)]))
        self.assertEqual(os.listdir(self.base), [])

    def test_out_relative(self):
        cwd = os.getcwd()
        os.chdir(self.base)
        try:
            self.assert_unsafe(self.run_paths(str(COMP), self.tmp, ["--out", "rel.json"]))
        finally:
            os.chdir(cwd)
        self.assertEqual(os.listdir(self.base), [])

    def test_out_missing_parent(self):
        self.assert_unsafe(self.run_paths(str(COMP), self.tmp,
                                          ["--out", os.path.join(self.base, "no_such_dir", "out.json")]))
        self.assertEqual(os.listdir(self.base), [])

    def test_out_symlink_leaf_and_trailing_slash(self):
        target = os.path.join(self.base, "target.json")
        link = os.path.join(self.base, "leaf.json")
        os.symlink(target, link)
        self.assert_unsafe(self.run_paths(str(COMP), self.tmp, ["--out", link]))
        self.assertFalse(os.path.lexists(target))
        self.assert_unsafe(self.run_paths(str(COMP), self.tmp, ["--out", os.path.join(self.base, "x.json/")]))

    def test_out_inside_git_checkout(self):
        out = str(COMP / "v521_lp_out_test.json")
        try:
            self.assert_unsafe(self.run_paths(str(COMP), self.tmp, ["--out", out]))
            self.assertFalse(os.path.lexists(out))
        finally:
            if os.path.lexists(out):
                os.unlink(out)

    def test_out_ok(self):
        out = os.path.join(self.base, "ok.json")
        rc, _, _ = self.run_paths(str(COMP), self.tmp, ["--out", out])
        self.assertEqual(rc, 0)
        self.assertEqual(json.loads(Path(out).read_text())["verdict"], "LAUNCH_GO")

    def test_check_helpers_direct(self):
        with self.assertRaises(L.Unsafe):
            L.check_input_dir("/", "--x")
        with self.assertRaises(L.Unsafe):
            L.check_input_dir(None, "--x")
        with self.assertRaises(L.Unsafe):
            L.check_out_file("", str(COMP))
        self.assertEqual(L.check_input_dir(self.tmp + "/", "--x"), self.tmp)


class TestDelta1StrictQa(_FakeRender, unittest.TestCase):
    """R0 I-2: strict QA JSON and nested voice / artifact / wer checks."""

    def assert_qa_fail(self, qa=None, raw=None):
        self.write(qa if qa is not None else GOOD_QA, raw=raw)
        rc, rep, _ = self.preflight(GATES)
        self.assertEqual(rc, 1)
        self.assertIn("render:qa", rep["failed"])

    def good_text(self):
        qa = copy.deepcopy(GOOD_QA)
        self.write(qa)
        return (Path(self.tmp) / "v521_render_qa.json").read_bytes()

    def test_duplicate_audio_backend(self):
        good = self.good_text()
        raw = b'{"audio_backend": "macos_say_fallback", ' + good[1:]
        self.assertIn(b'"audio_backend": "kokoro"', raw)
        self.assert_qa_fail(raw=raw)

    def test_nan_infinity_wer(self):
        for tok in (b"NaN", b"Infinity", b"-Infinity", b"1e999", b"-1e999"):
            raw = self.good_text().replace(b'"wer": 0.026', b'"wer": ' + tok)
            self.assertIn(tok, raw)
            self.assert_qa_fail(raw=raw)

    def test_negative_zero_wer(self):
        for tok in (b"-0.0", b"-0e0", b"-0.000"):
            raw = self.good_text().replace(b'"wer": 0.026', b'"wer": ' + tok)
            self.assert_qa_fail(raw=raw)

    def test_contradictory_voice_backend(self):
        qa = copy.deepcopy(GOOD_QA)
        qa["render"]["voice"]["backend"] = "macos_say_fallback"
        self.assert_qa_fail(qa)

    def test_wrong_artifact_sha(self):
        good = self.good_text()
        qa = json.loads(good)
        qa["artifacts"]["v521_demo.mp4"]["sha256"] = "0" * 64
        self.assert_qa_fail(raw=json.dumps(qa, sort_keys=True).encode())

    def test_go_still_passes(self):
        self.write(GOOD_QA)
        self.assertEqual(self.preflight(GATES)[0], 0)

    def test_loader_direct(self):
        self.assertEqual(L.load_qa_json(b'{"a": 0.0, "b": -1.5}'), {"a": 0.0, "b": -1.5})
        for bad in (b'{"a": 1, "a": 1}', b'{"a": NaN}', b'{"a": -0.0}', b'{"a": [Infinity]}',
                    b'{"a": {"b": 1, "b": 2}}',
                    b'\xff{}'):
            with self.assertRaises(ValueError, msg=bad):
                L.load_qa_json(bad)


class TestDelta1QaFields(unittest.TestCase):
    """R0 I-2: check_qa on nested fields (real RENDER_FILES pins)."""

    def bad(self, mutate):
        qa = copy.deepcopy(GOOD_QA)
        mutate(qa)
        return L.check_qa(qa)[0]

    def test_good(self):
        self.assertEqual(L.check_qa(GOOD_QA), ([], L.GATE_READY))

    def test_wer_values(self):
        for wer in (float("nan"), float("inf"), -0.0, -0.01, 0.031, True, "0.026", None, 0.0261, 0.03):
            self.assertTrue(self.bad(lambda q: q["asr"].__setitem__("wer", wer)), wer)
        self.assertTrue(self.bad(lambda q: q["asr"].pop("wer")))

    def test_wer_agrees_exactly(self):
        qa = copy.deepcopy(GOOD_QA)
        qa["asr"].update({"edits": 0, "wer": 0.0})
        self.assertEqual(L.check_qa(qa)[0], [])
        qa["asr"].update({"edits": 13, "wer": round(13 / 461.0, 4)})
        self.assertEqual(L.check_qa(qa)[0], [])

    def test_pending_with_wer_refused(self):
        qa = copy.deepcopy(GOOD_QA)
        qa["asr"] = {"status": "ASR_PENDING_OWNER_LISTEN", "wer": 0.01}
        qa["upload_gate"]["status"] = L.GATE_LISTEN
        self.assertTrue(L.check_qa(qa)[0])

    def test_voice_fields(self):
        self.assertTrue(self.bad(lambda q: q["render"]["voice"].__setitem__("backend", "macos_say_fallback")))
        self.assertTrue(self.bad(lambda q: q["render"]["voice"].__setitem__("license", "proprietary")))
        self.assertTrue(self.bad(lambda q: q["render"]["voice"]["model_sha256"].__setitem__("config.json", "0" * 64)))
        self.assertTrue(self.bad(lambda q: q["render"]["voice"]["model_sha256"].pop("voices-v1.0.bin")))
        self.assertTrue(self.bad(lambda q: q["render"].pop("voice")))
        self.assertTrue(self.bad(lambda q: q.pop("render")))

    def test_voice_pins_match_renderer(self):
        spec = importlib.util.spec_from_file_location("t_v521_render_for_lp", COMP / L.RENDERER_PATH)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        self.assertEqual(dict(mod.KOKORO_FILES), L.KOKORO_SHA256)

    def test_artifacts(self):
        self.assertTrue(self.bad(lambda q: q["artifacts"]["v521_demo.mp4"].__setitem__("sha256", "0" * 64)))
        self.assertTrue(self.bad(lambda q: q["artifacts"]["v521_demo.en.srt"].__setitem__("bytes", 1)))
        self.assertTrue(self.bad(lambda q: q["artifacts"]["v521_demo.en.srt"].__setitem__("bytes", True)))
        self.assertTrue(self.bad(lambda q: q["artifacts"].pop("v521_contact_sheet.png")))
        self.assertTrue(self.bad(lambda q: q["artifacts"].__setitem__("extra.wav", {})))
        self.assertTrue(self.bad(lambda q: q.__setitem__("artifacts", [])))


class TestDelta1Wording(unittest.TestCase):
    """R0 I-3: v5.3 export byte counts and negated superseded markers."""

    def test_draft_ten_export_bytes(self):
        self.assertTrue(L.check_draft_text(DRAFT + "\nv5.3 has 10 export bytes.\n"))
        self.assertTrue(L.check_draft_text(DRAFT + "\nv5.3 has 0 export bytes, then 249,087 export bytes.\n"))
        self.assertTrue(L.check_draft_text(DRAFT + "\nv5.3 has 0.5 export bytes.\n"))

    def test_card_ten_export_bytes(self):
        self.assertTrue(L.check_card_text(CARD + "\nv5.3 has 10 export bytes.\n"))

    def test_card_held_back_nonzero(self):
        self.assertTrue(L.check_card_text(CARD + "\nv5.3 is held back with 249,087 export bytes.\n"))
        self.assertTrue(L.check_card_text(CARD + "\nv5.3 is held back.\n"))

    def test_not_superseded(self):
        for prefix in ("not superseded: ", "never superseded `", "non-superseded: ", "unsuperseded: ",
                       "is not yet superseded: "):
            bad = CARD + "\n" + prefix + "`ecbeb7cb2e03`\n"
            self.assertTrue(any("ecbeb7cb2e03" in p for p in L.check_card_text(bad)), prefix)

    def test_plain_superseded_still_ok(self):
        self.assertEqual(L.check_card_text(CARD + "\nOld video: superseded: `ecbeb7cb2e03`.\n"), [])
        self.assertEqual(L.check_draft_text(DRAFT), [])
        self.assertEqual(L.check_card_text(CARD), [])


class TestDelta1Commits(_FakeRender, unittest.TestCase):
    """R0 I-4: refused commits and negative blind-review references."""

    def gates(self, ref="ctx_review1", commit="0123456789ab"):
        g = list(GATES)
        g[1] = ref
        g[-1] = commit
        return g

    def test_refused(self):
        for commit in ("83e04d538173", "df2341600000", "84719e9582f4", "fbcc0a9a7945",
                       "fbcc0a9a794508c201ca7014d489e6011a2ec9dc"):
            rc, rep, _ = self.preflight(self.gates(commit=commit))
            self.assertEqual(rc, 5, commit)
            self.assertTrue(any("code commit" in g for g in rep["gates_missing"]), commit)

    def test_every_refused_commit(self):
        for want in ("83e04d538173", "df2341600ed1", "d31ffe259296", "06a1b4a1d950", "84719e9582f4", "aa481b489e93",
                     "242c6a72228f", "3d94909c0976", "35e70a3067fa", "830963d00782", "6c90e0f78778", "50bcb2d7ff40",
                     "18ad8315df0e", "56073de35f3a", "fbcc0a9a7945", "7f131671d676"):
            self.assertIn(want, L.REFUSED_COMMITS)
            self.assertEqual(self.preflight(self.gates(commit=want))[0], 5, want)

    def test_negative_refs(self):
        for ref in ("FAIL", "NO-GO", "PASS_WITH_FIXES", "nogo", "no_go", "HOLD_x", "REJECTED", "blocked1", "error",
                    "ctx_fail", "PASS-NOGO"):
            rc, out, err = _run(["preflight", "--repo-root", str(COMP), "--render-dir", self.tmp]
                                + self.gates(ref=ref))
            self.assertEqual((rc, out), (2, ""), ref)

    def test_positive_ref(self):
        self.assertEqual(self.preflight(self.gates(ref="PASS_ctx_2b3c"))[0], 0)


def _fold_reference(text):
    """The R0 fold() (per-character generator), kept as an oracle for the linear version."""
    import re
    import unicodedata
    t = unicodedata.normalize("NFKC", text)
    t = "".join(" " if c in "\t\n\r" else c for c in t
                if c in "\t\n\r" or unicodedata.category(c) not in {"Cf", "Cc", "Zl", "Zp"})
    t = re.sub(r"[\u2010-\u2015\u2212\ufe58\ufe63\uff0d]", "-", t)
    return re.sub(r"[ \u00a0]+", " ", t).lower()


class TestDelta1Fold(unittest.TestCase):
    """R0 I-5: fold() is equivalent to the R0 version and linear on 72 KiB adversarial input."""

    SAMPLES = ("", "abc", "A  B\t\tC\r\nD", "v5\u200b.3", "\uff56\uff15\uff0e\uff13", "a\u00a0\u00a0b", "x\x00y\x7fz",
               "\ufdfa", "\u2028\u2029x", "\u2014\u2212\uff0d-", " \u200b \u200b ", "\u00bd\u2163\u2460", "e\u0301",
               "\ufeffBOM", "a\u0085b\u000bc", "\u3000\u3000x", "\u00ad\u061c\u180e", "\ufdfa e\u0301",
               "\u1100\u1161\u11a8", "\u0b47\u0b3e", "A\u030a\u0301\u0323", "\u2126\u212b", "\u0627\u0654",
               "\uff76\uff9e", "\u1e9b\u0323", "x\u200b\u0301y")

    def test_equivalent(self):
        for s in self.SAMPLES:
            self.assertEqual(L.fold(s), _fold_reference(s), repr(s))

    def test_equivalent_fuzz(self):
        import random
        rnd = random.Random(20261227)
        pool = [chr(c) for c in list(range(0, 0x80)) + list(range(0xa0, 0x250)) + list(range(0x2000, 0x2070))
                + list(range(0xfdf0, 0xfe70)) + list(range(0xff00, 0xffa0)) + list(range(0x300, 0x370))
                + list(range(0x1100, 0x1176)) + list(range(0x11a8, 0x11c3)) + [0x200b, 0x2060, 0xfeff, 0x1d173, 0x0b47,
                                                                                0x0b3e, 0x0654, 0xac00, 0x212b]]
        for _ in range(1500):
            s = "".join(rnd.choice(pool) for _ in range(rnd.randint(0, 40)))
            self.assertEqual(L.fold(s), _fold_reference(s), repr(s))

    def test_72kib_timing(self):
        import time
        n = 72 * 1024
        for text in ("\ufdfa" * (n // 3), "\u200b" * (n // 3), " \t" * (n // 2), "a" * n, "\u2014 " * (n // 4),
                     "".join(chr(0x4e00 + i) for i in range(n // 3)), "\u00a0" * (n // 2),
                     "\ufdfa" * (n // 3 - 3) + "e\u0301", ("\ufdfa\u200b" * (n // 6))):
            best = None
            for _ in range(5):  # best of 5 (was 3): the same 40 ms bound, less noise on a loaded host
                t0 = time.process_time()
                L.fold(text)
                dt = (time.process_time() - t0) * 1000.0
                best = dt if best is None else min(best, dt)
            self.assertLess(best, 40.0, (text[:2], best))


def _section(text, heading):
    """Raw body of one '## ' section of the draft (for targeted mutations)."""
    start = text.index("## " + heading)
    end = text.find("\n## ", start + 3)
    return text[start:end if end >= 0 else len(text)]


class TestV522P0(unittest.TestCase):
    """v5.2.2 P0 (Item 560 B-1, I-1, I-2) on the real draft and the frozen cost model."""

    def p0(self, text=None, cost=None):
        return L.check_p0_text(DRAFT if text is None else text, COST if cost is None else cost)

    def assert_p0_fail(self, text=None, cost=None, needle=None):
        probs = self.p0(text, cost)
        self.assertTrue(probs, "expected a P0 problem")
        if needle is not None:
            self.assertTrue(any(needle in p for p in probs), probs)

    # --- the real surfaces

    def test_real_draft_clean(self):
        self.assertEqual(self.p0(), [])

    def test_word_budget(self):
        self.assertEqual(L.count_words(DRAFT), 1490)
        self.assertLessEqual(L.count_words(DRAFT), 1500)
        self.assertLessEqual(L.DRAFT_WORDS, 1500)

    def test_cost_pin_in_place(self):
        self.assertEqual(hashlib.sha256((COMP / L.COST_PATH).read_bytes()).hexdigest(), L.COST_SHA)

    def test_only_placeholders_remain(self):
        self.assertEqual(DRAFT.count(L.VIDEO_PLACEHOLDER), 1)
        self.assertEqual(DRAFT.count(L.COMMIT_PLACEHOLDER), 1)
        self.assertNotIn("youtu.be", DRAFT)
        self.assertEqual(L.check_draft_text(DRAFT), [])

    # --- cost model reconciliation (I-2 single source, B-1 figures)

    def test_cost_facts_reconcile(self):
        probs, tokens, per_1k = L.cost_facts(COST)
        self.assertEqual(probs, [])
        self.assertEqual(per_1k, 1.5)
        for tok in ("25 donors", "$12", "$300", "$16.20", "$1.50", "$282.30", "94.1%", "break-even at 1 donor",
                    "15%", "$325.69", "94.4%"):
            self.assertIn(tok, tokens)
            self.assertIn(tok, _section(DRAFT, "8. Money flow"))

    def test_cost_facts_detect_drift(self):
        def arch(c):
            return [a for a in c["architectures"] if a["key"] == L.COST_TARGET_KEY][0]

        for key, val in (("net_to_shelters_donor_only_usd", 283.3), ("net_margin_donor_only_pct", 95.0),
                         ("net_to_shelters_with_match_usd", 330.0), ("monthly_hosting_usd", 0.0847),
                         ("gross_donations_usd", 350.0), ("expected_donors", 30.0)):
            c = copy.deepcopy(COST)
            arch(c)[key] = val
            self.assertTrue(L.cost_facts(c)[0], key)
        for bad in (float("nan"), float("inf"), True, None, "1.5"):
            c = copy.deepcopy(COST)
            arch(c)["monthly_infra_total_usd"] = bad
            self.assertTrue(L.cost_facts(c)[0], repr(bad))
        self.assertTrue(L.cost_facts([])[0])
        self.assertTrue(L.cost_facts({"architectures": []})[0])

    def test_draft_disagrees_with_mutated_cost(self):
        c = copy.deepcopy(COST)
        a = [x for x in c["architectures"] if x["key"] == L.COST_TARGET_KEY][0]
        a["net_to_shelters_donor_only_usd"] = 283.3
        a["donor_payment_processing_usd"] = 15.2
        self.assert_p0_fail(cost=c, needle="cost-model figure")

    # --- B-1 money flow and abuse controls

    def test_money_section_required(self):
        self.assert_p0_fail(DRAFT.replace("## 8. Money flow and abuse controls", "## 8. Money"), needle="missing")

    def test_money_figures_exact(self):
        self.assert_p0_fail(DRAFT.replace("$282.30", "$283.30"), needle="$282.30")
        self.assert_p0_fail(DRAFT.replace("$282.30", "$282.305"), needle="$282.30")
        self.assert_p0_fail(DRAFT.replace("$300 gross", "$3000 gross"), needle="$300")
        self.assert_p0_fail(DRAFT.replace("(94.1% margin)", "(94.15% margin)"), needle="94.1%")
        self.assert_p0_fail(DRAFT.replace("break-even at 1 donor", "break-even soon"), needle="break-even")

    def test_sponsor_match_labelled_simulated(self):
        bad = DRAFT.replace("| A sponsor adds 15% on top of donations | [simulated] |",
                            "| A sponsor adds 15% on top of donations | Live |")
        self.assertNotEqual(bad, DRAFT)
        self.assert_p0_fail(bad, needle="sponsor match row")

    def test_money_rows_count(self):
        row = "| Duplicate and link abuse |"
        i = DRAFT.index(row)
        j = DRAFT.index("\n", i)
        self.assert_p0_fail(DRAFT[:i] + DRAFT[j + 1:], needle="5 rows")
        self.assert_p0_fail(DRAFT[:j + 1] + "| Extra | x | y |\n" + DRAFT[j + 1:], needle="5 rows")

    def test_abuse_controls_required(self):
        for term, repl in (("04_anti_abuse_audit.png", "a screenshot"), ("no payment payload", "a payload"),
                           ("Similar-text duplicate flag", "Text flag"), ("C1\u2013C7", "rules"),
                           ("existing payment page", "page"), ("money never passes through the app", "money flows"),
                           ("no payment fields", "fields")):
            self.assertIn(term, DRAFT)
            self.assert_p0_fail(DRAFT.replace(term, repl), needle="lacks")

    # --- I-1 real awards only

    def test_banned_tracks(self):
        for name in ("Responsible AI", "Reproducibility / open", "Reproducibility/Open", "Grand / overall",
                     "Budget / low cost", "Community / local impact", "Prize-track map", "open track"):
            self.assert_p0_fail(DRAFT + "\n" + name + "\n", needle="does not exist")
        self.assert_p0_fail(DRAFT.replace("Malaysian breeds", "Responsible\u200b AI, Malaysian breeds"),
                            needle="does not exist")
        for name in L.BANNED_TRACKS:
            self.assertNotIn(name, L.fold(DRAFT))

    def test_award_rows_exact(self):
        sec = _section(DRAFT, "9. Award map")
        self.assert_p0_fail(DRAFT.replace(sec, sec.replace("| Premium Feature Award |", "| Premium |")),
                            needle="award map")
        self.assert_p0_fail(DRAFT.replace(sec, sec + "| Responsible use | x | y |\n"), needle="award map")
        self.assert_p0_fail(DRAFT.replace("| Main |", "| Grand prize |"), needle="award map")

    def test_premium_scope_honest(self):
        sec = _section(DRAFT, "9. Award map")
        for term in ("shipped", "[simulated]", "rm_sponsorship"):
            self.assertIn(term, sec)
            self.assert_p0_fail(DRAFT.replace(sec, sec.replace(term, "x")), needle="Premium Feature row")

    # --- I-2 one cost source

    def test_cost_table_rows(self):
        sec = _section(DRAFT, "7. Cost, speed")
        self.assert_p0_fail(DRAFT.replace(sec, sec.replace("| 1.50 |", "| 1.20 |")), needle="3 rows")
        self.assert_p0_fail(DRAFT.replace(sec, sec.replace("| GitHub Pages (live today) | 0 |\n", "")),
                            needle="3 rows")
        self.assert_p0_fail(DRAFT.replace(sec, sec.replace("| 1.50 |\n", "| 1.50 |\n| Other | 9 |\n")),
                            needle="3 rows")

    def test_cost_driver_sentence(self):
        self.assert_p0_fail(DRAFT.replace("uses the conservative $1.50 budget line", "uses a budget line"),
                            needle="margin uses")

    def test_single_per_1000_figure(self):
        self.assert_p0_fail(DRAFT + "\nHosting is $1.50 per 1,000 monthly users.\n", needle="per-1,000")

    def test_duplicate_sections(self):
        sec = _section(DRAFT, "9. Award map")
        self.assert_p0_fail(DRAFT + "\n" + sec, needle="duplicate")

    # --- preflight wiring

    def test_branch_base_refused(self):
        for commit in ("50f6e47e07eb", "50f6e47e07eb47dd7b68b0a63060b72a83a0a2a6", "50f6e47000000"):
            args = L.build_parser().parse_args(["preflight", "--repo-root", "/x", "--render-dir", "/y"]
                                               + GATES[:-1] + [commit])
            self.assertTrue(any("code commit" in g for g in L.gate_problems(args, L.GATE_READY)), commit)

    def test_preflight_checks_present(self):
        with tempfile.TemporaryDirectory(prefix="v522p0") as tmp:
            rc, rep = L.run_preflight(L.build_parser().parse_args(
                ["preflight", "--repo-root", str(COMP), "--render-dir", tmp]))
        self.assertEqual(rc, 1)
        ids = [c["id"] for c in rep["checks"]]
        for cid in ("draft:p0", "cost:sha"):
            self.assertIn(cid, ids)
            self.assertNotIn(cid, rep["failed"])

    # --- ReDoS / linear time

    def test_72kib_p0_timing(self):
        import time
        n = 72 * 1024
        cases = ("|" * n, "| a |\n" * (n // 6), "## x\n" * (n // 5), "|---|---|\n" * (n // 10),
                 "## 8. Money flow and abuse controls\n|" + "$300" * (n // 4),
                 "## 8. Money flow and abuse controls\n" + "$282.30" * (n // 7), "$1 per 1,000 " * (n // 13),
                 "-" * n, " " * n, DRAFT + "x " * ((n - len(DRAFT)) // 2), "\ufdfa" * (n // 3))
        for text in cases:
            best = None
            for _ in range(5):
                t0 = time.process_time()
                L.check_p0_text(text, COST)
                dt = (time.process_time() - t0) * 1000.0
                best = dt if best is None else min(best, dt)
            self.assertLess(best, 25.0, (text[:12], best))


def _arch(c):
    return [a for a in c["architectures"] if a["key"] == L.COST_TARGET_KEY][0]


_H8 = "## 8. Money flow and abuse controls\n"
_N72 = 72 * 1024
# Item 562 R0 I-1 / N-1: the 8 adversarial 72 KiB draft:p0 inputs (R0 measured 27-106 ms).
P0_ADVERSARIAL_72K = (
    ("root fdfa + e0301", "\ufdfa" * (_N72 // 3 - 3) + "e\u0301"),
    ("sec 8 fdfa200b row", _H8 + "| a | b | c |\n|---|---|---|\n| " + "\ufdfa\u200b" * (_N72 // 6 - 50)
     + " | x | y |\n"),
    ("sec 7 | fdfa | 0 | rows", "## 7. Cost, speed and reproducibility\n" + "| \ufdfa | 0 |\n" * (_N72 // 12)),
    ("sec 9 prem fdfa + e0301", "## 9. Award map\n| Award | Why | Ev |\n|---|---|---|\n| Premium Feature Award | "
     + "\ufdfa" * (_N72 // 3 - 60) + "e\u0301 | x |\n"),
    ("sec 8 | fdfa | a | b | rows", _H8 + "| \ufdfa | a | b |\n" * (_N72 // 18)),
    ("sec 8 body fdfa + e0301", _H8 + "\ufdfa" * (_N72 // 3 - 30) + "e\u0301\n"),
    ("10,532 ## fdfa headings", "## \ufdfa\n" * 10532),
    ("sec 8 row fdfa + e0301", _H8 + "| a | b | c |\n|---|---|---|\n| " + "\ufdfa" * (_N72 // 3 - 80)
     + "e\u0301 | x | y |\n"),
)


class TestDelta1V522(unittest.TestCase):
    """Item 562 R0 (PASS_WITH_FIXES / NO-GO 0B/5I/3N): I-1..I-5, N-1 and N-3 regressions."""

    def p0(self, text=None, cost=None):
        return L.check_p0_text(DRAFT if text is None else text, COST if cost is None else cost)

    def assert_p0_fail(self, text=None, cost=None, needle=None):
        probs = self.p0(text, cost)
        self.assertTrue(probs, "expected a P0 problem")
        if needle is not None:
            self.assertTrue(any(needle in p for p in probs), probs)

    def mutate(self, old, new):
        self.assertEqual(DRAFT.count(old), 1, old)
        return DRAFT.replace(old, new, 1)

    # --- R0 NO-GO commit refused

    def test_r0_commit_refused(self):
        self.assertIn("a9eecb6349b0", L.REFUSED_COMMITS)
        rc, out, _ = _run(["pins"])
        self.assertEqual(rc, 0)
        self.assertIn("a9eecb6349b0", json.loads(out)["refused_commits"])
        for commit in ("a9eecb6349b0", "a9eecb6349b0beb24fcc1c3eaaf62ada33c9b55e", "a9eecb6000000"):
            args = L.build_parser().parse_args(["preflight", "--repo-root", "/x", "--render-dir", "/y"]
                                               + GATES[:-1] + [commit])
            self.assertTrue(any("code commit" in g for g in L.gate_problems(args, L.GATE_READY)), commit)

    # --- I-1 single fold, linear time (N-1: the adversarial probes)

    def test_72kib_p0_adversarial_timing(self):
        import time
        L.fold("\ufdfa e\u0301")  # build the composition table outside the timed calls
        for name, text in P0_ADVERSARIAL_72K:
            self.assertGreaterEqual(len(text.encode("utf-8")), 64 * 1024, name)
            self.assertTrue(L.check_p0_text(text, COST), name)
            best = None
            for _ in range(5):
                t0 = time.process_time()
                L.check_p0_text(text, COST)
                dt = (time.process_time() - t0) * 1000.0
                best = dt if best is None else min(best, dt)
            self.assertLess(best, 25.0, (name, best))

    def test_fold_72kib_combining_runs(self):
        import time
        for text in ("\ufdfa e\u0301" * (_N72 // 7), "a\u0301" * (_N72 // 3), "\u0301" * (_N72 // 2),
                     "\uac00\u11a8" * (_N72 // 6), "\ufdfa" * (_N72 // 3 - 80) + "e\u0301 | x | y |"):
            best = None
            for _ in range(5):
                t0 = time.process_time()
                L.fold(text)
                dt = (time.process_time() - t0) * 1000.0
                best = dt if best is None else min(best, dt)
            self.assertLess(best, 25.0, (text[:3], best))

    def test_fold_runs_equivalent(self):
        for s in ("\ufdfae\u0301", "e\u0301\ufdfa", "x\u0323\u0301y\u0301", "\uac00\u11a8\u1100\u1161",
                  "\u0f73\u0f71\u0f72", "\u0344a\u0344", "\u1e9b\u0323\ufdfa\u0301", "a\u0301\u0301\u0327b",
                  "\n\u0301\n", "\u00e9\u0323", "\u212b\u0323", "\u0b47\u0b3e\u0b57", "x\u200b\u0301y"):
            self.assertEqual(L.fold(s), _fold_reference(s), repr(s))

    def test_fold_lines_structure(self):
        import random
        rnd = random.Random(562)
        pool = ["a", "B", " ", "\t", "\n", "\r", "\u0301", "\u0323", "\ufdfa", "\u200b", "\u00a0", "\u2014", "|",
                "\uff5c", "\uac00", "\u11a8", "\u1161", "\u0b3e", "#", "\u0130", "\u03a3"]
        for _ in range(800):
            s = "".join(rnd.choice(pool) for _ in range(rnd.randint(0, 30)))
            fl = L.fold_lines(s)
            self.assertEqual(fl.count("\n"), s.count("\n"), repr(s))
            self.assertEqual(L._collapse(fl), L.fold(s), repr(s))
            self.assertEqual(L.fold(s), _fold_reference(s), repr(s))
            for raw, fline in zip(s.split("\n"), fl.split("\n")):
                self.assertEqual(fline, L.fold_lines(raw), repr(s))

    def test_collapse_matches_space_regex(self):
        for s in ("", " ", "  ", "a \t\r\n b", " " * 1000, "\n\n", "a\tb", "x  y   z", "\t \t", "\u3000  a"):
            self.assertEqual(L._collapse(s), L._SPACE_RE.sub(" ", s), repr(s))

    # --- I-2 left boundary and the [simulated] status of the 1,000 MAU row and the prose

    def test_left_boundary_mutations(self):
        for old, new in (("25 donors", "125 donors"), ("94.1%", "194.1%"), ("15%", "115%"), ("94.4%", "194.4%"),
                         ("$282.30", "-$282.30"), ("$325.69", "-$325.69"), ("$16.20", "-$16.20")):
            bad = DRAFT.replace(old, new, 1)
            self.assertNotEqual(bad, DRAFT)
            self.assert_p0_fail(bad, needle="cost-model figure")

    def test_has_token_boundaries(self):
        ht = L._has_token
        self.assertTrue(ht("x 25 donors y", "25 donors"))
        self.assertFalse(ht("x 125 donors y", "25 donors"))
        self.assertFalse(ht("x -25 donors y", "25 donors"))
        self.assertFalse(ht("x 1.25 donors y", "25 donors"))
        self.assertFalse(ht("x 1,25 donors y", "25 donors"))
        self.assertTrue(ht("(94.1% margin)", "94.1%"))
        self.assertFalse(ht("194.1% and 94.15%", "94.1%"))
        self.assertTrue(ht("x 194.1% then (94.1%)", "94.1%"))
        self.assertTrue(ht("$282.30 net", "$282.30"))
        self.assertFalse(ht("-$282.30 net", "$282.30"))
        self.assertTrue(ht("-$282.30 or $282.30", "$282.30"))
        self.assertTrue(ht("break-even at 1 donor", "break-even at 1 donor"))
        self.assertFalse(ht("", "15%"))
        self.assertFalse(ht("15%", ""))

    def test_mau_row_status_simulated(self):
        bad = self.mutate("With the match: $325.69 net (94.4%) | [simulated] |",
                          "With the match: $325.69 net (94.4%) | Real; live |")
        self.assert_p0_fail(bad, needle="1,000 MAU economics row")

    def test_prose_disclosure_simulated(self):
        bad = self.mutate("Every money figure is a [simulated] assumption",
                          "Every money figure is a verified assumption")
        self.assert_p0_fail(bad, needle="prose after the money flow table")

    # --- I-3 cost_facts: no ZeroDivisionError, MAU 1,000, fees and break-even reconcile

    def cost_with(self, arch=None, asm=None):
        c = copy.deepcopy(COST)
        _arch(c).update(arch or {})
        c["assumptions"].update(asm or {})
        return c

    def test_cost_facts_never_raises(self):
        for arch, asm in (({"mau": 0}, None), ({"mau": 0.0}, None), (None, {"mau": 0}),
                          ({"gross_donations_usd": 0.0, "expected_donors": 0.0}, {"donor_conversion_rate": 0.0}),
                          ({"sponsor_match_usd": -300.0}, {"sponsor_match_ratio": -1.0}),
                          (None, {"avg_donation_usd": 0.0}), ({"monthly_hosting_usd": -1.5,
                                                               "monthly_infra_total_usd": -1.5}, None),
                          (None, {"payment_fee_rate": 1.0}), (None, {"payment_fee_fixed_usd": 50.0}),
                          ({"donor_payment_processing_usd": -1.0}, None), ({"gross_donations_usd": 1e300}, None),
                          ({"break_even_donors_no_match": 10 ** 400}, None), (None, {"payment_fee_rate": -0.1})):
            c = self.cost_with(arch, asm)
            probs, tokens, per_1k = L.cost_facts(c)
            self.assertTrue(probs, (arch, asm))
            self.assertTrue(self.p0(cost=c), (arch, asm))

    def test_cost_facts_mau_1000(self):
        self.assertTrue(L.cost_facts(self.cost_with(None, {"mau": 500}))[0])
        half = self.cost_with({"mau": 500, "expected_donors": 12.5, "gross_donations_usd": 150.0,
                               "donor_payment_processing_usd": 8.1, "monthly_hosting_usd": 0.75,
                               "monthly_infra_total_usd": 0.75}, {"mau": 500})
        probs = L.cost_facts(half)[0]
        self.assertTrue(any("MAU must be 1000" in p for p in probs), probs)
        c = copy.deepcopy(COST)
        del c["assumptions"]["mau"]
        self.assertTrue(L.cost_facts(c)[0])

    def test_cost_facts_break_even(self):
        for be in (1.9, -5, 2, 0, True, "1", None):
            probs = L.cost_facts(self.cost_with({"break_even_donors_no_match": be}))[0]
            self.assertTrue(probs, repr(be))

    def test_cost_facts_fee_reconciliation(self):
        probs = L.cost_facts(self.cost_with({"donor_payment_processing_usd": 0.0,
                                             "net_to_shelters_donor_only_usd": 298.5,
                                             "net_margin_donor_only_pct": 99.5}))[0]
        self.assertTrue(any("donor payment processing" in p for p in probs), probs)
        probs = L.cost_facts(self.cost_with({"total_payment_processing_with_match_usd": 16.2,
                                             "net_to_shelters_with_match_usd": 327.3,
                                             "net_margin_with_match_pct": 94.9}))[0]
        self.assertTrue(any("processing with match" in p for p in probs), probs)
        for asm in ({"payment_fee_rate": 0.035}, {"payment_fee_fixed_usd": 0.5}):
            self.assertTrue(L.cost_facts(self.cost_with(None, asm))[0], asm)
        for k in ("payment_fee_rate", "payment_fee_fixed_usd"):
            c = copy.deepcopy(COST)
            del c["assumptions"][k]
            self.assertTrue(L.cost_facts(c)[0], k)

    def test_main_reports_cost_arithmetic_cleanly(self):
        with tempfile.TemporaryDirectory(prefix="v522d1") as tmp:
            root = os.path.join(tmp, "comp")
            os.makedirs(os.path.join(root, "writeup"))
            os.makedirs(os.path.join(root, "web", "data"))
            rdir = os.path.join(tmp, "render")
            os.mkdir(rdir)
            shutil.copyfile(str(COMP / L.DRAFT_PATH), os.path.join(root, L.DRAFT_PATH))
            c = self.cost_with({"mau": 0})
            with open(os.path.join(root, L.COST_PATH), "w", encoding="utf-8") as f:
                json.dump(c, f)
            rc, out, err = _run(["preflight", "--repo-root", root, "--render-dir", rdir])
        self.assertEqual(rc, 1, err)
        self.assertNotIn("Traceback", err)
        self.assertIn("draft:p0", json.loads(out)["failed"])

    # --- I-4 one table per section, section 7 header, section 9 column count

    def test_second_tables_refused(self):
        for sec, extra in (("9. Award map",
                            "\n| Extra Track | Desc | s1 |\n|---|---|---|\n| Secret Award | Bonus | s1 |\n"),
                           ("7. Cost, speed", "\n| Alt Hosting | USD |\n|---|---:|\n| GPU Cluster | 450.00 |\n"),
                           ("8. Money flow", "\n| Extra | x | y |\n|---|---|---|\n| a | b | c |\n")):
            s = _section(DRAFT, sec)
            self.assert_p0_fail(DRAFT.replace(s, s.rstrip("\n") + "\n" + extra + "\n"), needle="exactly one table")

    def test_cost_header_units(self):
        head = "| Hosting line (1,000 MAU, one month) | USD |"
        bad = self.mutate(head, "| Hosting line (10,000 MAU, one year) | MYR |")
        self.assert_p0_fail(bad, needle="cost table header")
        self.assert_p0_fail(self.mutate(head, head + " x |"), needle="cost table header")

    def test_award_column_count(self):
        i = DRAFT.index("| Main |")
        j = DRAFT.index("\n", i)
        self.assert_p0_fail(DRAFT[:i] + "| Main |" + DRAFT[j:], needle="award map")
        self.assert_p0_fail(DRAFT[:i] + "| Main | | \u00a71\u2013\u00a78 |" + DRAFT[j:], needle="award map")
        self.assert_p0_fail(DRAFT[:i] + "| Main | a | b | c |" + DRAFT[j:], needle="award map")

    def test_empty_cells_refused(self):
        self.assert_p0_fail(self.mutate("| GitHub Pages (live today) | 0 |", "| GitHub Pages (live today) |  |"),
                            needle="3 rows")
        self.assert_p0_fail(self.mutate("| Similar-text duplicate flag; QR plate and WhatsApp link carry text only, "
                                        "no payment payload | Shipped |",
                                        "| Similar-text duplicate flag; QR plate and WhatsApp link carry text only, "
                                        "no payment payload | ** |"), needle="non-empty")

    def test_pipe_lookalike_cell(self):
        bad = self.mutate("| Sponsor match |", "| Sponsor \uff5c match |")
        self.assert_p0_fail(bad, needle="changes under folding")

    # --- I-5 banned track and per-1,000 variants

    def test_banned_track_variants(self):
        for name in ("Grand/overall", "Budget/low cost", "Community/local impact", "Prize track", "Responsible-AI",
                     "Responsible\u2014AI", "Reproducibility & open", "Reproducibility and open", "Prize tracks",
                     "Budget\u2013low-cost", "Community & local & impact", "Open-track", "ResponsibleAI",
                     "Grand\u00a0/\u00a0Overall", "Responsible\u200b AI"):
            self.assert_p0_fail(DRAFT + "\n" + name + "\n", needle="does not exist")
        for label in L.BANNED_TRACKS:
            self.assertFalse(any(r.search(L.fold(DRAFT)) for r in L._BANNED_RES), label)

    def test_per_1000_variants(self):
        for s in ("Hosting is $1.50 per 1000 monthly users.", "Hosting is USD 1.50 per 1,000 monthly users.",
                  "Hosting is $1.50 / 1,000 MAU.", "Hosting is $1.50 per 1k MAU.", "Hosting is $1.50/1k MAU.",
                  "Hosting is \uff041.50 per 1,000 users."):
            self.assert_p0_fail(DRAFT + "\n" + s + "\n", needle="per-1,000")
        self.assertEqual([m.group(1) for m in L._PER_1000_RE.finditer(L.fold(DRAFT))], ["0.0847"])
        self.assertEqual(self.p0(DRAFT + "\n$0.0847 per 1k users.\n"), [])

    def test_72kib_banned_and_per_1000_timing(self):
        import time
        for text in (("responsible" + "/" * 50) * (_N72 // 61), "responsible and " * (_N72 // 16),
                     "$" + "1" * (_N72 - 1), ("usd " + "1," * 40 + " per ") * (_N72 // 90), "prize " * (_N72 // 6)):
            best = None
            for _ in range(5):
                t0 = time.process_time()
                L.check_p0_text(text, COST)
                dt = (time.process_time() - t0) * 1000.0
                best = dt if best is None else min(best, dt)
            self.assertLess(best, 25.0, (text[:12], best))

    # --- N-3 signed money

    def test_money_sign(self):
        self.assertEqual(L._money(-12.5), "-$12.50")
        self.assertEqual(L._money(-12), "-$12")
        self.assertEqual(L._money(-0.05), "-$0.05")
        self.assertEqual(L._money(12.5), "$12.50")
        self.assertEqual(L._money(300), "$300")
        self.assertEqual(L._money(16.2), "$16.20")
        self.assertEqual(L._money(0), "$0")

    def test_real_surfaces_still_clean(self):
        self.assertEqual(self.p0(), [])
        self.assertEqual(L.cost_facts(COST)[0], [])


class TestDelta2V522(unittest.TestCase):
    """Item 562 D1 addendum (NO-GO): D1-I-1 collapse cost, D1-I-2 token boundaries, D1-N-1 ZWSP-only cells."""

    def p0(self, text):
        return L.check_p0_text(text, COST)

    def assert_p0_fail(self, text, needle):
        probs = self.p0(text)
        self.assertTrue(any(needle in p for p in probs), probs)

    def mutate(self, old, new):
        self.assertEqual(DRAFT.count(old), 1, old)
        return DRAFT.replace(old, new, 1)

    def test_d1_commit_refused(self):
        self.assertIn("2079cb28cdc0", L.REFUSED_COMMITS)
        rc, out, _ = _run(["pins"])
        self.assertEqual(rc, 0)
        self.assertIn("2079cb28cdc0", json.loads(out)["refused_commits"])
        for commit in ("2079cb28cdc0", "2079cb28cdc0d330250179f91b82be5b880e2174", "2079cb2000000"):
            args = L.build_parser().parse_args(["preflight", "--repo-root", "/x", "--render-dir", "/y"]
                                               + GATES[:-1] + [commit])
            self.assertTrue(any("code commit" in g for g in L.gate_problems(args, L.GATE_READY)), commit)

    # --- D1-I-1 single-pass collapse

    def test_sec8_row_fdfa19k_sp15k_timing(self):
        import time
        text = _H8 + "| a | b | c |\n|---|---|---|\n| " + "\ufdfa" * 19500 + " " * 15000 + " | x | y |\n"
        L.fold("\ufdfa e\u0301")  # build the composition table outside the timed calls
        self.assertTrue(L.check_p0_text(text, COST))
        best = None
        for _ in range(5):
            t0 = time.process_time()
            L.check_p0_text(text, COST)
            dt = (time.process_time() - t0) * 1000.0
            best = dt if best is None else min(best, dt)
        self.assertLess(best, 25.0, best)

    def test_collapse_still_matches_space_regex(self):
        for s in ("", " ", "  ", "   ", "a" + " " * 15000 + "b", " \t \n\r  x", "\ufdfa" * 50 + " " * 4097):
            self.assertEqual(L._collapse(s), L._SPACE_RE.sub(" ", s), repr(s[:8]))

    # --- D1-I-2 and D1-N-1 boundaries

    def test_cost_header_scope_whole_token(self):
        head = "| Hosting line (1,000 MAU, one month) | USD |"
        for scope in ("11,000 MAU", "21,000 MAU", ".1,000 MAU", "-1,000 MAU"):
            bad = self.mutate(head, head.replace("1,000 MAU", scope))
            self.assert_p0_fail(bad, "cost table header")

    def test_bare_leading_dot(self):
        self.assert_p0_fail(self.mutate("adds 15% on top", "adds .15% on top"), "cost-model figure")
        self.assert_p0_fail(self.mutate("25 donors x", ".25 donors x"), "cost-model figure")
        self.assertFalse(L._has_token("x .15% y", "15%"))
        self.assertFalse(L._has_token("x .25 donors y", "25 donors"))

    def test_trailing_letter_after_digit(self):
        self.assert_p0_fail(self.mutate("$300 gross", "$300k gross"), "cost-model figure")
        self.assert_p0_fail(self.mutate("$282.30 net", "$282.30m net"), "cost-model figure")
        self.assertFalse(L._has_token("x $12k y", "$12"))
        self.assertFalse(L._has_token("x $300k gross", "$300"))
        self.assertFalse(L._has_token("x $282.30m net", "$282.30"))
        self.assertTrue(L._has_token("x $12 = y", "$12"))
        self.assertTrue(L._has_token("(94.1% margin)", "94.1%"))

    def test_dollar_left_boundary(self):
        for prefix in ("RM", "S", "- ", "1"):
            for tok in ("$282.30", "$16.20"):
                self.assertFalse(L._has_token("x %s%s y" % (prefix, tok), tok), prefix + tok)
        self.assert_p0_fail(self.mutate("$282.30 net", "RM$282.30 net"), "cost-model figure")
        self.assert_p0_fail(self.mutate("$282.30 net", "S$282.30 net"), "cost-model figure")
        self.assert_p0_fail(self.mutate("$282.30 net", "- $282.30 net"), "cost-model figure")
        self.assert_p0_fail(self.mutate("$16.20 fees", "1$16.20 fees"), "cost-model figure")
        self.assertTrue(L._has_token("x: $282.30 net", "$282.30"))
        self.assertTrue(L._has_token("(-) $282.30", "$282.30"))

    def test_zwsp_only_cells(self):
        self.assert_p0_fail(self.mutate("| Shipped |\n| Duplicate", "| \u200b |\n| Duplicate"), "non-empty")
        self.assert_p0_fail(self.mutate("| Full product with honest metrics |", "| \u200b |"), "award map")
        self.assert_p0_fail(self.mutate("| GitHub Pages (live today) | 0 |", "| \u200b | 0 |"), "3 rows")

    def test_real_surfaces_still_clean(self):
        self.assertEqual(self.p0(DRAFT), [])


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
