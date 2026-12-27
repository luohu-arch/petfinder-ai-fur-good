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
            for _ in range(3):
                t0 = time.process_time()
                L.fold(text)
                dt = (time.process_time() - t0) * 1000.0
                best = dt if best is None else min(best, dt)
            self.assertLess(best, 40.0, (text[:2], best))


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
