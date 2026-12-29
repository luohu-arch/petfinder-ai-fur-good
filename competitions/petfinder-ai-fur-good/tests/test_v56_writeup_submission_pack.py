"""Tests for scripts/v56_writeup_submission_pack.py (stdlib unittest, offline, Python 3.9+).

Run: python3 -I -B -m unittest discover -s tests -p 'test_v56_writeup_submission_pack.py' (from the competition
folder). Every temp file lives in a private dir (prefix "i734.") that each test removes; nothing is written to stdout.
The tests need no network and no train.csv (a synthetic ID table stands in).
"""

from __future__ import annotations

import contextlib
import hashlib
import importlib.util
import io
import json
import os
import shutil
import sys
import tempfile
import unittest

sys.dont_write_bytecode = True

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(os.path.dirname(HERE), "scripts", "v56_writeup_submission_pack.py")
_spec = importlib.util.spec_from_file_location("v56_writeup_submission_pack", SCRIPT)
P = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(P)
K = P.judge_kit()
IDS = P.synthetic_ids()


def _tmp_base():
    return "/private/tmp" if os.path.isdir("/private/tmp") else tempfile.gettempdir()


def _run(argv):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        rc = P.main(argv)
    return rc, out.getvalue(), err.getvalue()


class TempCase(unittest.TestCase):
    def setUp(self):
        self.tmp = os.path.realpath(tempfile.mkdtemp(prefix="i734.", dir=_tmp_base()))

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)


class CanonicalWriteupTest(unittest.TestCase):
    def test_d5_fixed_and_item701_tokens_preserved(self):
        body = P.WRITEUP_BODY
        self.assertEqual(P.item701_tokens_sha256(body), P.ITEM701_TOKENS_SHA256)
        self.assertTrue(P.d5_fix_present(body))
        self.assertEqual(P.d5_findings(body), [])
        self.assertNotIn(P.D5_OLD, " ".join(body.casefold().split()))

    def test_word_count_pins_and_labels(self):
        body = P.WRITEUP_BODY
        self.assertEqual(len(body.split()), 702)
        self.assertEqual(P.missing_pins(body), [])
        self.assertEqual(P._label_counts(body), {"NOT_YET_RUN": 1, "UNMEASURED_PENDING_PILOT": 2,
                                                 "NEEDS_NATIVE_REVIEW": 2, "[simulated]": 2})
        self.assertTrue(body.isascii())
        self.assertLessEqual(max(len(x) for x in body.split("\n")), 120)

    def test_frozen_kit_writeup_go(self):
        r = K.check_writeup_text(P.writeup_text())
        self.assertEqual(r["status"], "WRITEUP_GO", r["findings"])
        self.assertEqual(r["words"], 702)

    def test_no_video_link_and_hold(self):
        m = P.build_manifest(P.writeup_text().encode("ascii"))
        self.assertEqual(m["video"]["status"], "MP4_HOLD_PENDING_KOKORO")
        self.assertIsNone(m["video"]["video_link"])
        self.assertEqual(P.video_link_hits(P.WRITEUP_BODY), [])

    def test_pack_deterministic_and_clean(self):
        a, b = P.pack_blobs(), P.pack_blobs()
        self.assertEqual(a, b)
        self.assertEqual(sorted(a), sorted(P.PACK_FILES))
        self.assertEqual(P.verify_blobs(a, IDS), [])
        for n, data in a.items():
            self.assertTrue(data.isascii(), n)
            self.assertNotIn(b"/" + b"Users/", data)
            self.assertNotIn(b"/private/", data)


class ScannerTest(unittest.TestCase):
    def test_bare_phrase_forms(self):
        for t in (P.D5_OLD, "No  Timers", "no-timers", "no\u2010timers", "\uff4e\uff4f timers", "no\ntimers"):
            self.assertTrue(P.d5_findings(t), t)
        for t in ("no background timers", P.D5_OLD + "x", "piano timers", "no timer"):
            self.assertEqual(P.d5_findings(t), [], t)

    def test_video_markers(self):
        self.assertTrue(P.video_link_hits("see demo.MP4"))
        self.assertTrue(P.video_link_hits("https://www.youtube.com/watch"))
        self.assertEqual(P.video_link_hits("video on hold"), [])

    def test_parse_sums(self):
        rows = P.parse_sums(P.pack_blobs()[P.SUMS_FILE])
        self.assertEqual([n for _, n in rows], list(P.SEALED))
        for bad in (b"", b"x\n", b"0" * 64 + b" v56_writeup_delta.md\n", b"0" * 64 + b"  other.md\n",
                    b"0" * 64 + b"  v56_writeup_delta.md", ("\u00e9" * 3).encode("utf-8"), b"0" * 5000):
            with self.assertRaises(P.PackError):
                P.parse_sums(bad)

    def test_view_cap(self):
        with self.assertRaises(P.PackError):
            P.norm_view("a" * (P.FILE_CAP + 1))
        with self.assertRaises(P.PackError):
            P.file_id_hits("a" * (P.FILE_CAP + 1), IDS)
        self.assertEqual(P.file_id_hits("ref zq0000007 ZQ0000008", IDS), {"cs": 1, "ci": 2, "nfkc": 2})

    def test_type_guards(self):
        for fn, args in ((P.emit_writeup_pack, (b"/x",)), (P.verify_blobs, ([],)), (P.parse_sums, ("x",)),
                         (P.build_manifest, ("x",)), (P.norm_view, (1,)), (P.missing_pins, (None,)),
                         (P.copy_findings, ("P", 3)), (P.item701_tokens_sha256, (b"x",)),
                         (P.verify_blobs, ({"a": "b"},)), (P.file_id_hits, (1, IDS))):
            with self.assertRaises(P.PackError):
                fn(*args)
        with self.assertRaises(P.PackError):
            P.simulate_pack_matrix(1)
        with self.assertRaises(K.KitError):
            P.verify_blobs(P.pack_blobs(), {"cs": [], "ci": {}, "n": 0})


class FrozenKitPinTest(unittest.TestCase):
    def test_pin_mismatch_refused(self):
        saved, pin = list(P._JK), P.JUDGE_KIT_SHA256
        try:
            del P._JK[:]
            P.JUDGE_KIT_SHA256 = "0" * 64
            with self.assertRaises(P.Refused):
                P.judge_kit()
        finally:
            P.JUDGE_KIT_SHA256 = pin
            P._JK[:] = saved


class EmitVerifyTest(TempCase):
    def test_emit_twice_identical_and_verify(self):
        a, b = os.path.join(self.tmp, "a"), os.path.join(self.tmp, "b")
        self.assertEqual(P.emit_writeup_pack(a, IDS)["status"], "WRITEUP_PACK_GO")
        self.assertEqual(P.emit_writeup_pack(b)["status"], "WRITEUP_PACK_GO")
        for n in P.PACK_FILES:
            with open(os.path.join(a, n), "rb") as fa, open(os.path.join(b, n), "rb") as fb:
                self.assertEqual(fa.read(), fb.read())
        r = P.verify_writeup_pack(a, IDS)
        self.assertEqual((r["status"], r["findings"]), ("WRITEUP_PACK_GO", []))

    def test_tampered_writeup(self):
        a = os.path.join(self.tmp, "a")
        P.emit_writeup_pack(a)
        p = os.path.join(a, P.WRITEUP_FILE)
        with open(p, "rb") as f:
            data = f.read()
        with open(p, "wb") as f:
            f.write(data.replace(b"no background timers", P.D5_OLD.encode("ascii") + b"  "))
        codes = P._codes(P.verify_writeup_pack(a, IDS)["findings"])
        for c in ("SEAL_MISMATCH", "BARE_NO_TIMERS", "D5_FIX_MISSING", "PACK_NOT_CANONICAL"):
            self.assertIn(c, codes)

    def test_refusals(self):
        a = os.path.join(self.tmp, "a")
        P.emit_writeup_pack(a)
        os.symlink(a, os.path.join(self.tmp, "ln"))
        for bad in (a, "rel", a + "/", os.path.join(self.tmp, "ln"), os.path.join(self.tmp, "x", "..", "y"),
                    "/"):
            with self.assertRaises(P.Refused):
                P.emit_writeup_pack(bad)
        for bad in (os.path.join(self.tmp, "ln"), os.path.join(self.tmp, "none"), "rel", a + "//x"):
            with self.assertRaises(P.Refused):
                P.verify_writeup_pack(bad, IDS)


class MatrixTest(TempCase):
    def test_matrix_go_and_stable_digest(self):
        r1 = P.simulate_pack_matrix()
        r2 = P.simulate_pack_matrix(self.tmp)
        self.assertEqual(r1["status"], "PACK_MATRIX_GO", r1["failed"])
        self.assertEqual(r1["digest"], r2["digest"])
        self.assertGreaterEqual(r1["cases"], 40)
        self.assertEqual(os.listdir(self.tmp), [])

    def test_fs_dir_refusals(self):
        with open(os.path.join(self.tmp, "x"), "wb") as f:
            f.write(b"x")
        for bad in (self.tmp, "rel", self.tmp + "/", os.path.join(self.tmp, "x"), os.path.join(self.tmp, "no")):
            with self.assertRaises(P.Refused):
                P.simulate_pack_matrix(bad)


class BenchTest(unittest.TestCase):
    def test_redos_bench(self):
        r = P.redos_bench()
        self.assertGreaterEqual(r["probes"], 24)
        self.assertEqual(r["status"], "REDOS_OK", r["over_limit"])
        self.assertTrue(all(60000 <= x["chars"] <= 256 * 1024 for x in r["rows"]), r["rows"])


class CliTest(TempCase):
    def test_cli_refusals_rc2(self):
        a = os.path.join(self.tmp, "a")
        os.mkdir(a)
        with open(os.path.join(a, "f"), "wb") as f:
            f.write(b"x")
        csv_bad = os.path.join(self.tmp, "bad.csv")
        with open(csv_bad, "wb") as f:
            f.write(b"PetID\nabc\n")
        os.symlink(csv_bad, os.path.join(self.tmp, "ln.csv"))
        g = os.path.join(self.tmp, "g")
        os.mkdir(g)
        os.mkdir(os.path.join(g, ".git"))
        cases = [[], ["nope"], ["emit-writeup-pack"], ["emit-writeup-pack", "--out-dir", "rel"],
                 ["emit-writeup-pack", "--out-dir", a], ["emit-writeup-pack", "--out-dir", a + "/"],
                 ["emit-writeup-pack", "--out-dir", os.path.join(g, "p")],
                 ["emit-writeup-pack", "--out", os.path.join(self.tmp, "o")],
                 ["emit-writeup-pack", "--out-dir", os.path.join(self.tmp, "o\x07")],
                 ["emit-writeup-pack", "--out-dir", os.path.join(self.tmp, "o"), "--train-csv", csv_bad],
                 ["emit-writeup-pack", "--out-dir", os.path.join(self.tmp, "o"), "--train-csv",
                  os.path.join(self.tmp, "ln.csv")],
                 ["verify-writeup-pack", "--pack-dir", a],
                 ["verify-writeup-pack", "--pack-dir", "rel", "--train-csv", csv_bad],
                 ["verify-writeup-pack", "--pack-dir", os.path.join(self.tmp, "none"), "--train-csv", csv_bad],
                 ["verify-writeup-pack", "--pack-dir", a, "--train-csv", "rel.csv"],
                 ["verify-writeup-pack", "--pack-dir", a, "--train-csv", csv_bad],
                 ["simulate-pack-matrix", "--fs-dir", a], ["simulate-pack-matrix", "--fs-dir", "rel"],
                 ["simulate-pack-matrix", "--fs-dir", g], ["simulate-pack-matrix", "extra"],
                 ["redos-bench", "--fast"], ["--help"], ["emit-writeup-pack", "-h"], ["x\x00"]]
        for argv in cases:
            rc, out, err = _run(argv)
            self.assertEqual((rc, out), (2, ""), argv)
            self.assertTrue(err.startswith("error: "), argv)
            self.assertEqual(err.count("\n"), 1, argv)
        self.assertGreaterEqual(len(cases), 20)
        self.assertEqual(_run(["x", 1])[0], 2)

    def test_cli_emit_verify(self):
        o = os.path.join(self.tmp, "o")
        rc, out, err = _run(["emit-writeup-pack", "--out-dir", o])
        self.assertEqual((rc, err), (0, ""))
        self.assertEqual(json.loads(out)["status"], "WRITEUP_PACK_GO")
        with open(os.path.join(o, P.SUMS_FILE), "rb") as f:
            self.assertEqual(hashlib.sha256(f.read()).hexdigest(),
                             hashlib.sha256(P.pack_blobs()[P.SUMS_FILE]).hexdigest())


if __name__ == "__main__":
    unittest.main()
