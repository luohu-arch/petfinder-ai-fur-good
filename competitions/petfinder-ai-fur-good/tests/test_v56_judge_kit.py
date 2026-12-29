"""Tests for scripts/v56_judge_kit.py (stdlib unittest, offline, Python 3.9+).

Run: python3 -I -B -m unittest discover -s tests -p 'test_v56_judge_kit.py' (from the competition folder).
Every temp file lives in a private dir (prefix "i722.") that each test removes; nothing is written to stdout.
"""

from __future__ import annotations

import contextlib
import hashlib
import importlib.util
import io
import json
import os
import shutil
import stat
import sys
import tempfile
import unittest

sys.dont_write_bytecode = True

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(os.path.dirname(HERE), "scripts", "v56_judge_kit.py")
_spec = importlib.util.spec_from_file_location("v56_judge_kit", SCRIPT)
K = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(K)

FRESH_SRT = (
    "1\n00:00:00,000 --> 00:00:04,000\nThe page opens from local files.\n\n"
    "2\n00:00:04,000 --> 00:00:09,187\nPhone timings and shelter results are not\n"
    "measured yet. We report none until a pilot\n\n"
    "3\n00:00:09,187 --> 00:00:09,500\nruns.\n\n"
    "4\n00:00:09,500 --> 00:00:12,000\nNOT_YET_RUN | UNMEASURED_PENDING_PILOT\n")


def _tmp_base():
    return "/private/tmp" if os.path.isdir("/private/tmp") else tempfile.gettempdir()


def run_cli(argv):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        rc = K.main(argv)
    return rc, out.getvalue(), err.getvalue()


class TmpCase(unittest.TestCase):
    def setUp(self):
        self.tmp = os.path.realpath(tempfile.mkdtemp(prefix="i722.", dir=_tmp_base()))

    def tearDown(self):
        for root, dirs, _ in os.walk(self.tmp):
            for d in dirs:
                p = os.path.join(root, d)
                if not os.path.islink(p):
                    os.chmod(p, 0o755)
        shutil.rmtree(self.tmp)

    def write(self, rel, data):
        p = os.path.join(self.tmp, rel)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "wb") as f:
            f.write(data if type(data) is bytes else data.encode("utf-8"))
        return p

    def make_pack(self, srt=FRESH_SRT):
        files = {"v56_contact_sheet.png": b"\x89PNG\r\n\x1a\nfixture", "v56_demo.en.srt": srt.encode("ascii"),
                 "v56_render_qa.json": json.dumps({"verdict": "V56_PACK_HOLD_NO_MP4", "srt": {"cues": 4},
                                                   "kokoro": {"status": "KOKORO_MISSING_FAIL_CLOSED"}}).encode()}
        sums = "".join("%s  %s\n" % (hashlib.sha256(b).hexdigest(), n) for n, b in sorted(files.items()))
        for n, b in files.items():
            self.write("pack/" + n, b)
        self.write("pack/SHA256SUMS", sums)
        return os.path.join(self.tmp, "pack")


class MatrixTests(unittest.TestCase):
    def test_matrix_go_and_byte_identical_digest(self):
        a, b = K.simulate_kit_matrix(), K.simulate_kit_matrix()
        self.assertEqual(a["status"], "MATRIX_GO", a["failed"])
        self.assertGreaterEqual(a["cases"], 50)
        self.assertEqual(json.dumps(a, sort_keys=True), json.dumps(b, sort_keys=True))

    def test_cli_matrix_twice_identical(self):
        r1, o1, e1 = run_cli(["simulate-kit-matrix"])
        r2, o2, e2 = run_cli(["simulate-kit-matrix"])
        self.assertEqual((r1, r2, e1, e2), (0, 0, "", ""))
        self.assertEqual(o1, o2)

    def test_bench_probe_shapes(self):
        probes = K._bench_probes()
        self.assertGreaterEqual(len(probes), 24)
        for name, fn, arg in probes:
            self.assertTrue(64 * 1024 - 4096 <= len(arg) <= 256 * 1024 + 4096, name)
            self.assertTrue(callable(fn))


class WriteupTests(unittest.TestCase):
    def codes(self, text):
        return sorted({f.split(":")[0] for f in K.check_writeup_text(text)["findings"]})

    def test_baseline_go(self):
        r = K.check_writeup_text(K.BASE_WRITEUP)
        self.assertEqual(r["status"], "WRITEUP_GO", r["findings"])

    def test_markers_select_block(self):
        text = "0:42 outside\n" + K.WRITEUP_BEGIN + K.BASE_WRITEUP + K.WRITEUP_END + "\n12 seconds outside"
        self.assertEqual(K.check_writeup_text(text)["status"], "WRITEUP_GO")
        with self.assertRaises(K.KitError):
            K.check_writeup_text(K.WRITEUP_END + K.WRITEUP_BEGIN)
        with self.assertRaises(K.KitError):
            K.check_writeup_text(K.WRITEUP_BEGIN * 2 + K.WRITEUP_END)

    def test_word_limit_and_labels(self):
        self.assertEqual(self.codes(K.BASE_WRITEUP + " w" * 1500), ["WORD_LIMIT"])
        for lab in K.LABELS:
            self.assertEqual(self.codes(K.BASE_WRITEUP.replace(lab, "x")), ["MISSING_LABEL"], lab)

    def test_obfuscated_timing_claims(self):
        for t in ("12 seconds", "12\u2013seconds", "12\u2014 s", "12\u2212ms", "1e3 ms", "2.5E1 sec",
                  "12\u200bms", "12\u2060s", "12 s\u0301", "12 m\u0301s", "1\u03012 s", "\uff11\uff12 seconds",
                  "12\u00a0min", "12 \u33b3", "3 hours", "0:42", "1\u0323\u0301\u0302 s", "12\uff9e s"):
            self.assertIn("TIMING_CLAIM", self.codes(K.BASE_WRITEUP + " Ready in " + t + "."), repr(t))

    def test_no_false_timing_on_facts(self):
        self.assertEqual(K.timing_claims("v5.6 at 360 px, 44 px, 14 of 14, 0 matches, mode 0644"), [])

    def test_testimonials_counts_urls(self):
        for t in ("A volunteer told us it works.", "\u201cI love it\u201d, a rescuer wrote.", "Rated it 5 stars.",
                  "A game\u2011changer."):
            self.assertIn("TESTIMONIAL", self.codes(K.BASE_WRITEUP + " " + t), t)
        for t in ("Used by 14 shelters.", "120 adoptions so far.", "Three rescues use it.", "2,000+ users."):
            self.assertIn("SHELTER_COUNT", self.codes(K.BASE_WRITEUP + " " + t), t)
        for t in ("https://example.org/a", "http://u:p@luohu-arch.github.io/x", "www.example.org",
                  K.LIVE_URL + "?utm_source=wa"):
            self.assertIn("URL", self.codes(K.BASE_WRITEUP + " " + t + " ."), t)

    def test_stale_and_unknown_byte_figures(self):
        self.assertIn("STALE_FACT", self.codes(K.BASE_WRITEUP + " 302,402 B"))
        self.assertIn("UNKNOWN_BYTE_FIGURE", self.codes(K.BASE_WRITEUP + " 12,345 B"))

    def test_body_cap(self):
        with self.assertRaises(K.KitError):
            K.check_writeup_text("a" * (K.MAX_WRITEUP_CHARS + 1))


class SrtTests(unittest.TestCase):
    def test_n3_flash_cue_found(self):
        cues = K.parse_srt(FRESH_SRT)
        f = K.srt_findings(cues)
        self.assertEqual(sorted((x["cue"], x["code"]) for x in f),
                         [(3, "SRT_FLASH_CUE"), (3, "SRT_ORPHAN_WORD_SPLIT")])

    def test_exact_n3_cue(self):
        srt = ("33\n00:02:48,687 --> 00:02:49,000\nruns.\n")
        cues = K.parse_srt(srt)
        r = K.n3_status(cues, K.srt_findings(cues))
        self.assertTrue(r["exact_n3_cue_present"])
        self.assertEqual((r["status"], r["duration_ms"]), ("N3_OPEN_DEFERRED", 313))

    def test_rules(self):
        empty = K.parse_srt("1\n00:00:00,000 --> 00:00:04,000\n")
        self.assertEqual([x["code"] for x in K.srt_findings(empty)], ["SRT_EMPTY_CUE"])
        cues = K.parse_srt("1\n00:00:05,000 --> 00:00:04,000\nx\n\n2\n00:00:03,000 --> 00:00:09,000\n" +
                           "y" * 43 + "\na\nb\n")
        codes = {x["code"] for x in K.srt_findings(cues)}
        self.assertTrue({"SRT_NON_POSITIVE_DURATION", "SRT_NON_MONOTONIC", "SRT_LINE_TOO_LONG",
                         "SRT_TOO_MANY_LINES"} <= codes)

    def test_parse_guards(self):
        for t in ("1\r\n00:00:00,000 --> 00:00:01,000\nx\n", "x\n00:00:00,000 --> 00:00:01,000\nx\n",
                  "1\n00:00:00.000 --> 00:00:01,000\nx\n", "\u0661\n00:00:00,000 --> 00:00:01,000\nx\n",
                  "1\n00:00:00,000 --> 00:00:01,000\nx\n\n" * 600, "a" * (64 * 1024 + 1)):
            with self.assertRaises(K.KitError):
                K.parse_srt(t)


class JsonTests(unittest.TestCase):
    def test_strict(self):
        self.assertEqual(K.strict_json_loads(b'{"a": [1, 2.5, true, null]}'), {"a": [1, 2.5, True, None]})
        for b in (b"NaN", b"[Infinity]", b"1" * 40, b"1e999", b"[" * 40 + b"]" * 40, b"[" * 100000, b"\"ab",
                  b"\xff", b"[" + b"0," * 30000 + b"0]", b"x" * (256 * 1024 + 1)):
            with self.assertRaises(K.KitError):
                K.strict_json_loads(b)
        with self.assertRaises(K.KitError):
            K.strict_json_loads("{}")


class KokoroTests(TmpCase):
    def test_absent(self):
        self.assertEqual(K.kokoro_check(None)["status"], K.KOKORO_MISSING)
        os.mkdir(os.path.join(self.tmp, "m"))
        self.assertEqual(K.kokoro_check(os.path.join(self.tmp, "m"))["status"], K.KOKORO_MISSING)

    def test_corrupt_oversized_symlink(self):
        for name, _ in K.KOKORO_PINS:
            self.write("c/" + name, b"junk")
            self.write("o/" + name, b"")
            os.truncate(os.path.join(self.tmp, "o", name), K.KOKORO_MAX_BYTES + 1)
            os.makedirs(os.path.join(self.tmp, "s"), exist_ok=True)
            os.symlink(os.path.join(self.tmp, "c", name), os.path.join(self.tmp, "s", name))
        self.assertEqual(K.kokoro_check(os.path.join(self.tmp, "c"))["status"], "KOKORO_CORRUPT")
        r = K.kokoro_check(os.path.join(self.tmp, "o"))
        self.assertEqual(r["status"], "KOKORO_OVERSIZED")
        self.assertNotIn("chunks", r["files"][0])
        self.assertEqual(K.kokoro_check(os.path.join(self.tmp, "s"))["status"], "KOKORO_UNSAFE")

    def test_ready_with_fixture_pins(self):
        pins = []
        for name, _ in K.KOKORO_PINS:
            data = b"w-" + name.encode()
            self.write("r/" + name, data)
            pins.append((name, hashlib.sha256(data).hexdigest()))
        r = K.kokoro_check(os.path.join(self.tmp, "r"), pins=tuple(pins))
        self.assertEqual(r["status"], K.KOKORO_READY)
        self.assertEqual(r["plan"]["chunk_bytes"], 4 * 1024 * 1024)

    def test_bad_pins_and_cap(self):
        for pins in ([], (("a/b", "0" * 64),), (("a", "0" * 63),), ((b"a", "0" * 64),), "x"):
            with self.assertRaises(K.KitError):
                K.kokoro_check(None, pins=pins)
        for cap in (True, 0, -1, 1.5):
            with self.assertRaises(K.KitError):
                K.kokoro_check(None, cap=cap)

    def test_verify_plan_on_fixture_pack(self):
        pack = self.make_pack()
        rc, out, err = run_cli(["verify-kokoro-plan", "--pack-dir", pack])
        self.assertEqual((rc, err), (1, ""))
        r = json.loads(out)
        self.assertEqual(r["verdict"], "KOKORO_MISSING")
        self.assertTrue(r["pack"]["hashes_ok"])
        self.assertFalse(r["pack"]["sums_is_item709_pack"])
        self.assertEqual(r["srt"]["findings"][0]["cue"], 3)

    def test_verify_plan_hash_mismatch(self):
        pack = self.make_pack()
        with open(os.path.join(pack, "v56_contact_sheet.png"), "ab") as f:
            f.write(b"x")
        rc, out, _ = run_cli(["verify-kokoro-plan", "--pack-dir", pack])
        self.assertEqual((rc, json.loads(out)["verdict"]), (1, "PACK_HASH_MISMATCH"))


class SharePackTests(TmpCase):
    def test_parity_and_labels(self):
        p = K.share_pack()
        self.assertEqual(K.share_pack_findings(p), [])
        self.assertEqual(sorted(p["languages"]), ["en", "ms", "zh"])
        for k in ("ms", "zh"):
            self.assertIn("NEEDS_NATIVE_REVIEW", p["languages"][k]["labels"])
        self.assertTrue(any(ord(c) > 0x4E00 for c in p["languages"]["zh"]["poster_title"]))

    def test_emit_deterministic(self):
        outs = []
        for d in ("a", "b"):
            rc, out, err = run_cli(["emit-share-pack", "--out-dir", os.path.join(self.tmp, d)])
            self.assertEqual((rc, err), (0, ""))
            outs.append(json.loads(out)["written"])
        self.assertEqual(outs[0], outs[1])
        with open(os.path.join(self.tmp, "a", "v56_share_pack.json"), "rb") as f:
            self.assertTrue(f.read().isascii())

    def test_mutations_hold(self):
        p = K.share_pack()
        p["languages"]["en"]["whatsapp"] += " Call +6012-345 6789."
        self.assertTrue(any(f.startswith("PII") for f in K.share_pack_findings(p)))
        with self.assertRaises(K.KitError):
            K.share_pack_findings([])

    def test_out_dir_refusals(self):
        git = os.path.join(self.tmp, "wt")
        os.mkdir(git)
        self.write("wt/.git", "gitdir: /nowhere\n")
        os.mkdir(os.path.join(self.tmp, "real"))
        os.symlink(os.path.join(self.tmp, "real"), os.path.join(self.tmp, "link"))
        self.write("full/x", "x")
        os.mkdir(os.path.join(self.tmp, "ro"))
        os.chmod(os.path.join(self.tmp, "ro"), 0o555)
        self.write("afile", "x")
        for out in (os.path.join(git, "out"), git, os.path.join(self.tmp, "link"),
                    os.path.join(self.tmp, "link", "out"), os.path.join(self.tmp, "full"),
                    os.path.join(self.tmp, "ro", "out"), os.path.join(self.tmp, "afile"), "rel/out", "",
                    os.path.join(self.tmp, "a\nb"), os.path.join(self.tmp, "x", "..", "y"), "/"):
            rc, o, e = run_cli(["emit-share-pack", "--out-dir", out])
            self.assertEqual((rc, o), (2, ""), out)
            self.assertTrue(e.startswith("error: "), e)
            self.assertNotIn("Traceback", e)


class CliTests(TmpCase):
    def test_refusals_rc2_empty_stdout(self):
        pack = self.make_pack()
        wr = self.write("w.md", K.BASE_WRITEUP)
        os.symlink(wr, os.path.join(self.tmp, "wl.md"))
        self.write("bad.md", b"\xff\xfe")
        os.mkfifo(os.path.join(self.tmp, "fifo"))
        cases = ([], ["nope"], ["check-writeup"], ["check-writeup", "--writeup", "w.md"],
                 ["check-writeup", "--writeup", os.path.join(self.tmp, "wl.md")],
                 ["check-writeup", "--writeup", os.path.join(self.tmp, "bad.md")],
                 ["check-writeup", "--writeup", os.path.join(self.tmp, "fifo")],
                 ["check-writeup", "--writeup", os.path.join(self.tmp, "missing.md")],
                 ["check-writeup", "--writeup", wr, "--train-csv", wr],
                 ["check-writeup", "--write", wr], ["verify-kokoro-plan"],
                 ["verify-kokoro-plan", "--pack-dir", self.tmp],
                 ["verify-kokoro-plan", "--pack-dir", pack, "--kokoro-model-dir", wr],
                 ["verify-kokoro-plan", "--pack-dir", pack + "/"],
                 ["verify-kokoro-plan", "--pack-dir", pack + "\x7f"],
                 ["redos-bench", "--x"], ["simulate-kit-matrix", "extra"], ["-h"])
        for argv in cases:
            rc, out, err = run_cli(argv)
            self.assertEqual((rc, out), (2, ""), argv)
            self.assertNotIn("Traceback", err)
        self.assertGreaterEqual(len(cases), 15)

    def test_main_bad_argv_types(self):
        for argv in ("check-writeup", [b"x"], [1], None.__class__):
            rc, out, _ = run_cli(argv)
            self.assertEqual((rc, out), (2, ""))

    def test_check_writeup_cli(self):
        wr = self.write("w.md", K.BASE_WRITEUP)
        rc, out, err = run_cli(["check-writeup", "--writeup", wr])
        self.assertEqual((rc, err, json.loads(out)["status"]), (0, "", "WRITEUP_GO"))
        wr2 = self.write("w2.md", K.BASE_WRITEUP + " Ready in 9 s.")
        rc, out, _ = run_cli(["check-writeup", "--writeup", wr2])
        self.assertEqual((rc, json.loads(out)["status"]), (1, "WRITEUP_HOLD"))


class ApiGuardTests(unittest.TestCase):
    def test_exact_types(self):
        class S(str):
            pass
        for fn in (K.claim_view, K.timing_claims, K.testimonial_hits, K.shelter_count_claims, K.url_findings,
                   K.pii_hits, K.byte_figures, K.check_writeup_text, K.parse_srt, K.writeup_body):
            for bad in (None, 1, True, b"x", S("x"), ["x"]):
                with self.assertRaises(K.KitError, msg="%s %r" % (fn.__name__, bad)):
                    fn(bad)
        for bad in (None, {}, [{"index": True, "start_ms": 0, "end_ms": 1, "lines": ["a"]}],
                    [{"index": 1, "start_ms": 0, "end_ms": 1, "lines": [S("a")]}]):
            with self.assertRaises(K.KitError):
                K.srt_findings(bad)
        with self.assertRaises(K.KitError):
            K.url_findings("x", allowed=[K.LIVE_URL])
        with self.assertRaises(K.KitError):
            K.id_hits("x", {"cs": {9: {"abc"}}, "ci": {}, "n": True})

    def test_unsafe_paths(self):
        for p in (None, "", "rel", "/a/../b", "/a/./b", "/a//b", "/a/b/", "/a\tb", 5):
            with self.assertRaises(K.Unsafe):
                K.safe_file(p, "--x")


class HygieneTests(unittest.TestCase):
    def test_ascii_lf_cols(self):
        root = os.path.dirname(HERE)
        for rel in ("scripts/v56_judge_kit.py", "tests/test_v56_judge_kit.py", "docs/v56_judge_kit.md"):
            with open(os.path.join(root, rel), "rb") as f:
                data = f.read()
            self.assertTrue(data.isascii(), rel)
            self.assertNotIn(b"\r", data, rel)
            self.assertTrue(data.endswith(b"\n"), rel)
            self.assertLessEqual(max(len(x) for x in data.split(b"\n")), 120, rel)
            self.assertNotIn(b"\t", data, rel)

    def test_stdlib_only(self):
        import ast
        allowed = {"__future__", "argparse", "csv", "hashlib", "io", "json", "math", "os", "re", "shutil", "stat",
                   "sys", "tempfile", "time", "unicodedata"}
        with open(SCRIPT, "rb") as f:
            tree = ast.parse(f.read())
        names = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                names |= {a.name.split(".")[0] for a in node.names}
            elif isinstance(node, ast.ImportFrom):
                names.add((node.module or "").split(".")[0])
        self.assertLessEqual(names, allowed)


if __name__ == "__main__":
    unittest.main()
