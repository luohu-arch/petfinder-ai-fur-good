"""Tests for scripts/v56_kokoro_recovery_preflight.py (Item 751; stdlib unittest, offline, /private/tmp/i751.*).

Run: python3 -I -B -W error tests/test_v56_kokoro_recovery_preflight.py  (no output on success)
"""

import hashlib
import io
import json
import os
import shutil
import stat
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "scripts"))

import v56_kokoro_recovery_preflight as K  # noqa: E402

TMP_ROOT = "/private/tmp" if os.path.isdir("/private/tmp") else os.path.realpath(tempfile.gettempdir())


def run(argv):
    o, e = io.StringIO(), io.StringIO()
    rc = K.run_cli(list(argv), o, e)
    return rc, o.getvalue(), e.getvalue()


class _TmpCase(unittest.TestCase):
    def setUp(self):
        self.d = os.path.realpath(tempfile.mkdtemp(prefix="i751.", dir=TMP_ROOT))

    def tearDown(self):
        for root, dirs, _files in os.walk(self.d):
            for n in dirs:
                p = os.path.join(root, n)
                if not os.path.islink(p):
                    os.chmod(p, 0o755)
        for root, _dirs, files in os.walk(self.d):
            for n in files:
                p = os.path.join(root, n)
                if not os.path.islink(p):
                    os.chmod(p, 0o644)
        shutil.rmtree(self.d)

    def put(self, rel, data):
        p = os.path.join(self.d, rel)
        with open(p, "wb") as f:
            f.write(data)
        return p

    def stubs(self, rel="m", skip=(), override=None):
        p = os.path.join(self.d, rel)
        os.mkdir(p)
        for n, data in K._STUB.items():
            if n not in skip:
                self.put(rel + "/" + n, (override or {}).get(n, data))
        return p


class ProbeTests(_TmpCase):
    def verdict(self, p, pins=K.STUB_PINS):
        r = K.probe_model_dir(p, pins)
        return r["verdict"], r["causes"]

    def test_valid_stubs_verified(self):
        p = self.stubs()
        r = K.probe_model_dir(p, K.STUB_PINS)
        self.assertEqual(r["verdict"], K.V_VERIFIED)
        self.assertEqual(r["weights_bytes"], sum(len(v) for v in K._STUB.values()))
        self.assertEqual([f["state"] for f in r["files"]], ["FILE_OK"] * 3)

    def test_stubs_never_pass_frozen_pins(self):
        self.assertEqual(self.verdict(self.stubs(), K.FROZEN_PINS), (K.V_MISMATCH, ["FILE_HASH_MISMATCH"]))

    def test_missing_dir(self):
        self.assertEqual(self.verdict(os.path.join(self.d, "nope")), (K.V_MISSING, ["MODEL_DIR_MISSING"]))

    def test_empty_dir_all_missing(self):
        os.mkdir(os.path.join(self.d, "m"))
        r = K.probe_model_dir(os.path.join(self.d, "m"))
        self.assertEqual(r["verdict"], K.V_MISSING)
        self.assertEqual([f["state"] for f in r["files"]], ["FILE_MISSING"] * 3)

    def test_file_as_dir(self):
        p = self.put("f", b"x")
        self.assertEqual(self.verdict(p), (K.V_UNREADABLE, ["MODEL_DIR_NOT_A_DIRECTORY"]))
        self.assertEqual(self.verdict(p + "/sub"), (K.V_UNREADABLE, ["MODEL_DIR_NOT_A_DIRECTORY"]))

    def test_symlink_dir_and_parent(self):
        good = self.stubs()
        os.symlink(good, os.path.join(self.d, "ln"))
        self.assertEqual(self.verdict(os.path.join(self.d, "ln")), (K.V_UNREADABLE, ["MODEL_DIR_SYMLINK"]))
        self.assertEqual(self.verdict(os.path.join(self.d, "ln", "x")), (K.V_UNREADABLE, ["MODEL_DIR_SYMLINK"]))

    def test_wrong_case_dir(self):
        self.stubs("good")
        up = os.path.join(self.d, "GOOD")
        want = ((K.V_UNREADABLE, ["MODEL_DIR_WRONG_CASE"]) if os.path.lexists(up)
                else (K.V_MISSING, ["MODEL_DIR_MISSING"]))
        self.assertEqual(self.verdict(up), want)

    def test_fifo_never_blocks(self):
        p = self.stubs(skip=(K.KOKORO_VOICES,))
        os.mkfifo(os.path.join(p, K.KOKORO_VOICES))
        self.assertEqual(self.verdict(p), (K.V_UNREADABLE, ["FILE_NOT_REGULAR"]))

    def test_hardlink(self):
        p = self.stubs()
        os.link(os.path.join(p, K.KOKORO_CONFIG), os.path.join(self.d, "twin"))
        self.assertEqual(self.verdict(p), (K.V_UNREADABLE, ["FILE_HARDLINK"]))

    def test_symlink_file(self):
        good = self.stubs("good")
        p = self.stubs("m", skip=(K.KOKORO_ONNX,))
        os.symlink(os.path.join(good, K.KOKORO_ONNX), os.path.join(p, K.KOKORO_ONNX))
        self.assertEqual(self.verdict(p), (K.V_UNREADABLE, ["FILE_SYMLINK"]))

    @unittest.skipIf(hasattr(os, "geteuid") and os.geteuid() == 0, "root reads mode 000")
    def test_mode_000_file_and_dir(self):
        p = self.stubs()
        os.chmod(os.path.join(p, K.KOKORO_ONNX), 0)
        self.assertEqual(self.verdict(p), (K.V_UNREADABLE, ["FILE_UNREADABLE"]))
        os.chmod(os.path.join(p, K.KOKORO_ONNX), 0o644)
        os.chmod(p, 0)
        try:
            self.assertEqual(self.verdict(p), (K.V_UNREADABLE, ["MODEL_DIR_UNREADABLE"]))
        finally:
            os.chmod(p, 0o755)

    def test_wrong_name_and_case(self):
        p = self.stubs(skip=(K.KOKORO_VOICES, K.KOKORO_CONFIG))
        self.put("m/voices-v1.0.npz", b"x")
        self.put("m/Config.json", b"x")
        r = K.probe_model_dir(p, K.STUB_PINS)
        self.assertEqual(r["verdict"], K.V_MISSING)
        self.assertEqual(r["causes"], ["FILE_MISSING", "FILE_WRONG_CASE"])
        self.assertEqual(r["unexpected"], ["Config.json", "voices-v1.0.npz"])

    def test_corrupt_hash(self):
        p = self.stubs(override={K.KOKORO_ONNX: b"corrupt"})
        self.assertEqual(self.verdict(p), (K.V_MISMATCH, ["FILE_HASH_MISMATCH"]))

    def test_oversize_refused_before_read(self):
        p = self.stubs()
        pins = tuple((n, h, 2) for n, h, _c in K.STUB_PINS)
        self.assertEqual(self.verdict(p, pins), (K.V_UNREADABLE, ["FILE_OVERSIZE"]))

    def test_streaming_large_file(self):
        p = self.stubs(override={K.KOKORO_ONNX: b"a" * (K.READ_CHUNK + 17)})
        pins = tuple((n, hashlib.sha256(b"a" * (K.READ_CHUNK + 17)).hexdigest() if n == K.KOKORO_ONNX else h, c)
                     for n, h, c in K.STUB_PINS)
        self.assertEqual(self.verdict(p, pins), (K.V_VERIFIED, []))

    def test_missing_beats_mismatch(self):
        p = self.stubs(skip=(K.KOKORO_ONNX,), override={K.KOKORO_CONFIG: b"bad"})
        self.assertEqual(self.verdict(p), (K.V_MISSING, ["FILE_HASH_MISMATCH", "FILE_MISSING"]))

    def test_budget(self):
        self.assertEqual(sum(c for _n, _h, c in K.FROZEN_PINS) < K.WEIGHTS_BUDGET_BYTES, True)
        self.assertEqual(K._verdict([], [], [], K.WEIGHTS_BUDGET_BYTES + 1)["causes"], ["WEIGHTS_OVER_BUDGET"])


class CliTests(_TmpCase):
    def test_refusals(self):
        n = 0
        for name, argv in K._REFUSALS:
            rc, out, err = run(argv)
            self.assertEqual((name, rc, out), (name, 2, ""))
            self.assertTrue(err.startswith("error: ") and err.count("\n") == 1 and err.isascii(), name)
            n += 1
        self.assertGreaterEqual(n, 20)

    def test_diagnose_missing_is_hold_json(self):
        rc, out, err = run(["diagnose-kokoro-dir", "--model-dir", os.path.join(self.d, "none")])
        self.assertEqual((rc, err), (1, ""))
        self.assertTrue(out.endswith("\n") and out.count("\n") == 1)
        d = json.loads(out)
        self.assertEqual(out[:-1], json.dumps(d, sort_keys=True, separators=(",", ":"), ensure_ascii=True))
        self.assertEqual((d["status"], d["video"], d["downloads"]), (K.V_MISSING, K.MP4_HOLD, 0))
        self.assertEqual(d["online_weights"], K.ONLINE_WEIGHTS)
        self.assertEqual(d["doc_findings"], [])
        self.assertFalse(d["render_eligible"])

    def test_diagnose_expected_sums_stub_go(self):
        p = self.stubs()
        sums = self.put("sums.json", json.dumps(dict((n, h) for n, h, _c in K.STUB_PINS)).encode("ascii"))
        rc, out, _err = run(["diagnose-kokoro-dir", "--model-dir", p, "--expected-sums", sums])
        d = json.loads(out)
        self.assertEqual((rc, d["status"], d["pins"], d["render_eligible"]),
                         (0, K.V_VERIFIED, "EXPECTED_SUMS_CUSTOM", False))

    def test_expected_sums_malformed_refused(self):
        p = self.stubs()
        for body in (b"{\"a\":1,\"a\":2}", b"[]", b"{}", b"{\"x\": NaN}"):
            sums = self.put("s.json", body)
            self.assertEqual(run(["diagnose-kokoro-dir", "--model-dir", p, "--expected-sums", sums])[:2],
                             (2, ""))
            os.unlink(sums)

    def test_input_file_guards(self):
        p = self.stubs()
        real = self.put("plan.json", b"{}")
        os.symlink(real, os.path.join(self.d, "plan_ln.json"))
        os.link(real, os.path.join(self.d, "plan_hl.json"))
        os.mkfifo(os.path.join(self.d, "plan_fifo.json"))
        srt = self.put("s.srt", b"")
        for bad in ("plan_ln.json", "plan_hl.json", "plan_fifo.json", "nope.json"):
            rc, out, _e = run(["verify-rerender-readiness", "--model-dir", p, "--plan", os.path.join(self.d, bad),
                               "--srt", srt])
            self.assertEqual((bad, rc, out), (bad, 2, ""))

    def test_readiness_synthetic_inputs_hold(self):
        srt = K._synthetic_srt()
        plan = json.dumps(K._synthetic_plan(hashlib.sha256(srt).hexdigest())).encode("ascii")
        rc, out, _e = run(["verify-rerender-readiness", "--model-dir", self.stubs(),
                           "--plan", self.put("p.json", plan), "--srt", self.put("s.srt", srt)])
        d = json.loads(out)
        self.assertEqual((rc, d["status"], d["video"]), (1, K.R_HOLD_CUE33, K.MP4_HOLD))
        self.assertIn("PLAN_PIN", d["findings"])
        self.assertIn("SRT_PIN", d["findings"])

    def test_readiness_logic_with_stubs(self):
        good = self.stubs()
        self.assertEqual(K.readiness_synthetic(good, json.dumps(K._synthetic_plan(
            hashlib.sha256(K._synthetic_srt()).hexdigest())).encode("ascii"), K._synthetic_srt()),
            [K.R_READY, "MP4_NOT_RENDERED_OWNER_RENDER_PENDING"])
        plan = json.dumps(K._synthetic_plan(hashlib.sha256(K._synthetic_srt()).hexdigest())).encode("ascii")
        self.assertEqual(K.readiness_synthetic(os.path.join(self.d, "x"), plan, K._synthetic_srt()),
                         [K.R_HOLD_KOKORO, K.MP4_HOLD])

    def test_doc_drift_detected(self):
        self.assertEqual(K.doc_findings(), [])
        out = K.doc_findings(read=lambda rel: b"nothing pinned here")
        self.assertEqual(len(out), sum(len(n) for _r, n in K.DOC_NEEDLES))
        self.assertEqual(K.doc_findings(read=lambda rel: b"\xff")[0]["detail"], "unreadable")


class HygieneTests(unittest.TestCase):
    def test_strict_json(self):
        ok = K.strict_json(b"{\"a\": [1, -2.5, \"x\", null, true]}", 100)
        self.assertEqual(ok, {"a": [1, -2.5, "x", None, True]})
        for bad in (b"{\"a\":1,\"a\":1}", b"[NaN]", b"[Infinity]", b"[-1e1000]", b"[\"\\ud800\"]",
                    b"{\"\\udfff\":0}", b"[" + b"1" * 65 + b"]", b"[" * 65 + b"]" * 65, b"[1,]", b"\xff",
                    b"[" * 5000):
            with self.assertRaises(K.Malformed):
                K.strict_json(bad, 65536)
        with self.assertRaises(K.Malformed):
            K.strict_json("[]", 10)
        with self.assertRaises(K.Malformed):
            K.strict_json(b"[1]", 2)

    def test_check_tree_types_and_ints(self):
        self.assertEqual(K.check_tree([10 ** 64 - 1, -(10 ** 64 - 1)]), 3)
        for bad in ([10 ** 64], [-(10 ** 64)], [10 ** 100000], [float("nan")], [type("S", (str,), {})("x")],
                    [type("I", (int,), {})(1)], [type("L", (list,), {})()], {1: 1}, (1,), [b"x"], ["\udc80"]):
            with self.assertRaises(K.Malformed):
                K.check_tree(bad)

    def test_check_tree_width_depth_dag_cycle(self):
        for bad in ([[]] * 500000, [1] * 16384, K._dag(17), K._cycle()):
            with self.assertRaises(K.Malformed):
                K.check_tree(bad)
        chain = []
        for _i in range(2000):
            chain = [chain]
        with self.assertRaises(K.Malformed):
            K.check_tree(chain)
        self.assertEqual(K.check_tree(K._dag(10)), 2 ** 11 - 1)

    def test_check_path(self):
        self.assertEqual(K.check_path("/a/b", "--x"), "/a/b")
        for bad in ("", "a", "/", "/a/", "//a", "/a/./b", "/a/../b", "/a\x00", "/\u00e9", "/" + "a" * 1100, b"/a",
                    None):
            with self.assertRaises(K.Refusal):
                K.check_path(bad, "--x")

    def test_parse_srt_and_findings(self):
        srt = K._synthetic_srt()
        cues = K.parse_srt(srt)
        self.assertEqual((len(cues), K.srt_findings(cues)), (35, []))
        self.assertEqual(K.srt_findings(K.parse_srt(K._synthetic_srt(c33=(168687, 169000)))),
                         ["CUE33_MARGIN", "CUE33_NOT_PATCHED"])
        self.assertEqual(K.srt_findings(K.parse_srt(K._synthetic_srt(total=180500))), ["SRT_DURATION"])
        for bad in (srt.replace(b"\n", b"\r\n"), srt[:-1], srt + b"\n", b"\x00" + srt, b"a" * 70000):
            with self.assertRaises(K.Malformed):
                K.parse_srt(bad)

    def test_plan_findings_exact_types(self):
        sha = "0" * 64
        good = K._synthetic_plan(sha)
        self.assertEqual(K.plan_findings(good, sha, sha), [])
        bad = K._synthetic_plan(sha, cue33__after_ms=True)
        self.assertEqual(K.plan_findings(bad, sha, sha), ["PLAN_CUE33"])
        bad = K._synthetic_plan(sha, video={"status": K.MP4_HOLD})
        self.assertEqual(K.plan_findings(bad, sha, sha), ["PLAN_MP4_HOLD"])
        self.assertEqual(K.plan_findings(good, sha), ["PLAN_SRT_SHA"])

    def test_dumps_canonical(self):
        self.assertEqual(K.dumps({"b": 1, "a": [True, None]}), "{\"a\":[true,null],\"b\":1}")
        with self.assertRaises(K.Malformed):
            K.dumps({"a": float("inf")})


class MatrixAndBenchTests(_TmpCase):
    def test_matrix_pure_deterministic(self):
        a, rc_a = K.simulate_matrix()
        b, rc_b = K.simulate_matrix()
        self.assertEqual((rc_a, a["failed"], a["status"]), (0, [], "RECOVERY_MATRIX_GO"))
        self.assertGreaterEqual(a["scenarios"], 48)
        self.assertEqual(a["digest"], b["digest"])

    def test_matrix_fs_left_empty(self):
        fs = os.path.join(self.d, "fs")
        os.mkdir(fs)
        a, rc = K.simulate_matrix(fs)
        self.assertEqual((rc, a["failed"], os.listdir(fs)), (0, [], []))
        b, _rc = K.simulate_matrix(fs)
        self.assertEqual(a["digest"], b["digest"])
        self.assertGreater(a["scenarios"], K.simulate_matrix()[0]["scenarios"])

    def test_matrix_fs_refusals(self):
        fs = os.path.join(self.d, "fs")
        os.mkdir(fs)
        self.put("fs/x", b"x")
        self.assertEqual(run(["simulate-recovery-matrix", "--fs-dir", fs])[:2], (2, ""))
        self.assertEqual(run(["simulate-recovery-matrix", "--fs-dir", os.path.join(self.d, "nope")])[:2], (2, ""))

    def test_redos_bench(self):
        rep, rc = K.redos_bench()
        self.assertGreaterEqual(rep["probes"], 24)
        self.assertEqual((rc, rep["status"]), (0, "REDOS_OK"))
        self.assertLessEqual(rep["worst_ms"], 25.0)


class Delta1Tests(_TmpCase):
    """Item 751 Delta-1: R0 blind review I-1..I-4 and N-1..N-2."""

    def one_line_refusal(self, argv):
        rc, out, err = run(argv)
        self.assertEqual((rc, out), (2, ""), argv)
        self.assertTrue(err.startswith("error: ") and err.count("\n") == 1 and err.isascii(), err)

    def inputs(self):
        srt = K._synthetic_srt()
        plan = json.dumps(K._synthetic_plan(hashlib.sha256(srt).hexdigest())).encode("ascii")
        sums = json.dumps(dict((n, h) for n, h, _c in K.STUB_PINS)).encode("ascii")
        return self.put("plan.json", plan), self.put("patched.srt", srt), self.put("sums.json", sums)

    # I-1
    def test_i1_wrong_case_sums_refused(self):
        good = self.stubs()
        _p, _s, sums = self.inputs()
        rc, _o, _e = run(["diagnose-kokoro-dir", "--model-dir", good, "--expected-sums", sums])
        self.assertEqual(rc, 0)
        self.one_line_refusal(["diagnose-kokoro-dir", "--model-dir", good, "--expected-sums",
                               os.path.join(self.d, "SUMS.JSON")])

    def test_i1_wrong_case_plan_and_srt_refused(self):
        good = self.stubs()
        plan, srt, _sums = self.inputs()
        self.one_line_refusal(["verify-rerender-readiness", "--model-dir", good, "--plan",
                               os.path.join(self.d, "PLAN.JSON"), "--srt", srt])
        self.one_line_refusal(["verify-rerender-readiness", "--model-dir", good, "--plan", plan,
                               "--srt", os.path.join(self.d, "PATCHED.SRT")])

    def test_i1_wrong_case_parent_component_refused(self):
        os.mkdir(os.path.join(self.d, "sub"))
        self.put("sub/plan.json", b"{}")
        with self.assertRaises(K.Refusal):
            K.read_input(os.path.join(self.d, "SUB", "plan.json"), "--plan", K.PLAN_CAP)
        self.assertEqual(K.read_input(os.path.join(self.d, "sub", "plan.json"), "--plan", K.PLAN_CAP), b"{}")

    def test_i1_wrong_case_fs_dir_refused_not_hold(self):
        os.mkdir(os.path.join(self.d, "fs_case_test"))
        self.one_line_refusal(["simulate-recovery-matrix", "--fs-dir", os.path.join(self.d, "FS_CASE_TEST")])
        self.assertEqual(os.listdir(os.path.join(self.d, "fs_case_test")), [])

    # I-2
    @unittest.skipIf(hasattr(os, "geteuid") and os.geteuid() == 0, "root bypasses directory search bits")
    def test_i2_mode_444_dir_is_unreadable(self):
        p = self.stubs()
        os.chmod(p, 0o444)
        try:
            r = K.probe_model_dir(p, K.STUB_PINS)
            rc, out, _e = run(["diagnose-kokoro-dir", "--model-dir", p])
        finally:
            os.chmod(p, 0o700)
        self.assertEqual((r["verdict"], r["causes"]), (K.V_UNREADABLE, ["FILE_UNREADABLE"]))
        self.assertEqual([f["state"] for f in r["files"]], ["FILE_UNREADABLE"] * 3)
        d = json.loads(out)
        self.assertEqual((rc, d["status"], d["probe"]["causes"]), (1, K.V_UNREADABLE, ["FILE_UNREADABLE"]))

    @unittest.skipIf(hasattr(os, "geteuid") and os.geteuid() == 0, "root bypasses directory search bits")
    def test_i2_fs_matrix_row(self):
        fs = os.path.join(self.d, "fs")
        os.mkdir(fs)
        rows = dict((n, (w, g)) for n, w, g in K._fs_scenarios(fs))
        self.assertEqual(rows["fs_mode_444_dir"], ([K.V_UNREADABLE, "FILE_UNREADABLE"],) * 2)
        self.assertEqual(os.listdir(fs), [])

    # I-3
    def test_i3_char_budget_pocs(self):
        cjk = "\u4e2d" * 65536
        pocs = ([cjk] * 16382, dict(("k%d" % i, cjk) for i in range(2000)), K._dag(12, [cjk]),
                ["a" * 65536] * 16382)
        for obj in pocs:
            with self.assertRaises(K.Malformed):
                K.check_tree(obj)
            self.assertLessEqual(K._time(lambda: K._swallow(K.check_tree, obj)), 25.0)
        self.assertEqual(K.check_tree(["a" * 65536] * 4), 5)
        self.assertEqual(K.check_tree([cjk] * 4), 5)
        with self.assertRaises(K.Malformed):
            K.check_tree({"k": ["a" * 65536] * 4})
        with self.assertRaises(K.Malformed):
            K.dumps(K._dag(12, [cjk]))
        with self.assertRaises(K.Malformed):
            K.check_tree(["\u4e2d\udc80"])
        self.assertEqual(K.MAX_TOTAL_STR_CHARS, 262144)

    def test_i3_redos_bench_has_probes(self):
        names = set(n for n, _f in K._probes())
        for n in ("tree_shared_64k_cjk_x16382", "tree_dict_2k_shared_64k_cjk", "tree_dag_12_over_64k_cjk",
                  "tree_shared_64k_ascii_x16382"):
            self.assertIn(n, names)

    # I-4
    def test_i4_probe_and_synthetic_api_refusals(self):
        s_cls = type("S", (str,), {})
        for bad in (None, "", "/", "rel/dir", s_cls("/private/tmp/x"), "/private/tmp/x\x07", b"/x"):
            with self.assertRaises(K.Refusal):
                K.probe_model_dir(bad)
            with self.assertRaises(K.Refusal):
                K.readiness_synthetic(bad, b"", b"")
        nx = os.path.join(self.d, "absent")
        self.assertEqual(K.probe_model_dir(nx)["causes"], ["MODEL_DIR_MISSING"])
        self.assertEqual(K.readiness_synthetic(nx, b"{}", b"")[1], K.MP4_HOLD)
        with self.assertRaises(K.Refusal):
            K.readiness_synthetic(nx, "{}", b"")

    def test_i4_readiness_bytes_and_frozen_pins(self):
        good = self.stubs()
        for plan, srt in (("{}", b""), (b"{}", None), (bytearray(b"{}"), b""), (b"{}", memoryview(b""))):
            with self.assertRaises(K.Refusal):
                K.readiness(good, plan, srt)
        with self.assertRaises(K.Refusal):
            K.readiness(good, b"{}", b"", pins=K.STUB_PINS)
        with self.assertRaises(K.Refusal):
            K.readiness(good, b"{}", b"", list(K.FROZEN_PINS))
        srt = K._synthetic_srt()
        plan = json.dumps(K._synthetic_plan(hashlib.sha256(srt).hexdigest())).encode("ascii")
        rep, rc = K.readiness(good, plan, srt, pins=K.FROZEN_PINS)
        self.assertEqual((rc, rep["video"], rep["kokoro"]), (1, K.MP4_HOLD, K.V_MISMATCH))
        self.assertNotEqual(rep["status"], K.R_READY)

    def test_i4_plan_findings_exact_str(self):
        s_cls = type("S", (str,), {})
        sha = "0" * 64
        cases = ((dict(kind=s_cls("cue33-patch-plan")), ["PLAN_SCHEMA"]),
                 (dict(video__status=s_cls(K.MP4_HOLD)), ["PLAN_MP4_HOLD"]),
                 (dict(source__pack_sums_sha12=s_cls(K.PACK_SUMS_SHA12)), ["PLAN_SOURCE"]),
                 (dict(patched_srt__sha256=s_cls(sha)), ["PLAN_SRT_SHA"]))
        for over, want in cases:
            self.assertEqual(K.plan_findings(K._synthetic_plan(sha, **over), sha, sha), want)

    # N-1
    def test_n1_diagnose_doc_drift_status(self):
        good = self.stubs()
        sums = json.dumps(dict((n, h) for n, h, _c in K.STUB_PINS)).encode("ascii")
        rep, rc = K.diagnose(good, sums, lambda rel: b"drifted")
        self.assertEqual((rep["status"], rc, rep["render_eligible"]), (K.V_DOC_DRIFT, 1, False))
        rep, rc = K.diagnose(good, sums)
        self.assertEqual((rep["status"], rc), (K.V_VERIFIED, 0))

    # N-2
    def test_n2_hash_fd_and_bounded_reads(self):
        self.assertEqual(K._hash_fd.__code__.co_argcount, 2)
        r, w = os.pipe()
        try:
            os.write(w, b"0123456789")
            os.close(w)
            w = -1
            self.assertEqual(K._read_capped(r, 4), b"01234")
        finally:
            os.close(r)
            if w >= 0:
                os.close(w)
        r, w = os.pipe()
        try:
            os.write(w, b"abc")
            os.close(w)
            self.assertEqual(K._read_capped(r, 10), b"abc")
        finally:
            os.close(r)


class _BoomEq(object):
    def __eq__(self, other):
        raise RuntimeError("__eq__ invoked")

    __hash__ = object.__hash__


class _AlwaysEq(object):
    def __eq__(self, other):
        return True

    def __ne__(self, other):
        return False

    __hash__ = object.__hash__


class Delta2Tests(_TmpCase):
    """Item 751 Delta-2: D1 blind review D1-I-1, D1-I-2 and D1-N-1."""

    def real_inputs(self):
        srt = K._synthetic_srt()
        plan = json.dumps(K._synthetic_plan(hashlib.sha256(srt).hexdigest())).encode("ascii")
        return plan, srt

    # D1-I-1
    def test_d1_i1_falsy_and_non_callable_read_doc_refused(self):
        good = self.stubs()
        plan, srt = self.real_inputs()
        sums = json.dumps(dict((n, h) for n, h, _c in K.STUB_PINS)).encode("ascii")
        for bad in (False, "", 0, [], 123):
            with self.assertRaises(K.Refusal, msg=repr(bad)):
                K.doc_findings(bad)
            with self.assertRaises(K.Refusal, msg=repr(bad)):
                K.doc_findings(read=bad)
            with self.assertRaises(K.Refusal, msg=repr(bad)):
                K.diagnose(good, sums, bad)
            with self.assertRaises(K.Refusal, msg=repr(bad)):
                K.readiness(good, plan, srt, read_doc=bad)

    def test_d1_i1_bad_hook_results_fail_closed(self):
        fb = type("FakeBytes", (bytes,), {})
        big = b"a" * (K.DOC_CAP + 1)

        def raise_value(rel):
            raise ValueError(rel)

        def raise_runtime(rel):
            raise RuntimeError(rel)

        def raise_os(rel):
            raise OSError(rel)

        hooks = (lambda rel: fb(b"x"), lambda rel: "text", lambda rel: None, lambda rel: bytearray(b"x"),
                 lambda rel: 7, lambda rel: big, lambda rel: memoryview(b"x"), raise_value, raise_runtime,
                 raise_os, lambda rel: b"\xff")
        n_docs = len(K.DOC_NEEDLES)
        good = self.stubs()
        plan, srt = self.real_inputs()
        sums = json.dumps(dict((n, h) for n, h, _c in K.STUB_PINS)).encode("ascii")
        for hook in hooks:
            out = K.doc_findings(hook)
            self.assertEqual([d["detail"] for d in out], ["unreadable"] * n_docs)
            rep, rc = K.diagnose(good, sums, hook)
            self.assertEqual((rep["status"], rc, rep["render_eligible"]), (K.V_DOC_DRIFT, 1, False))
            self.assertEqual(len(rep["doc_findings"]), n_docs)
            rep, rc = K.readiness(good, plan, srt, read_doc=hook)
            self.assertIn("DOC_DRIFT", rep["findings"])
            self.assertEqual((rc, rep["video"]), (1, K.MP4_HOLD))

    def test_d1_i1_exact_bytes_at_cap_is_read(self):
        out = K.doc_findings(lambda rel: b"a" * K.DOC_CAP)
        self.assertTrue(out and all(d["detail"].startswith("missing pinned text: ") for d in out))
        self.assertEqual(K.doc_findings(None), [])

    # D1-I-2
    def test_d1_i2_pins_exact_types_before_eq(self):
        good = self.stubs()
        plan, srt = self.real_inputs()
        s_cls = type("StrSub", (str,), {})
        i_cls = type("IntSub", (int,), {})
        t_cls = type("TupleSub", (tuple,), {})
        n = len(K.FROZEN_PINS)
        bad_pins = (
            (_BoomEq(),) * n,
            _AlwaysEq(),
            (_AlwaysEq(),) * n,
            tuple((_AlwaysEq(), _AlwaysEq(), _AlwaysEq()) for _ in range(n)),
            tuple((s_cls(a), b, c) for a, b, c in K.FROZEN_PINS),
            tuple((a, s_cls(b), c) for a, b, c in K.FROZEN_PINS),
            tuple((a, b, i_cls(c)) for a, b, c in K.FROZEN_PINS),
            t_cls(K.FROZEN_PINS),
            tuple(t_cls(r) for r in K.FROZEN_PINS),
            K.FROZEN_PINS[:-1],
            K.FROZEN_PINS + K.FROZEN_PINS[:1],
            tuple(r + (0,) for r in K.FROZEN_PINS),
            tuple((a, b, float(c)) for a, b, c in K.FROZEN_PINS),
            tuple((a, b, True) for a, b, _c in K.FROZEN_PINS),
            list(K.FROZEN_PINS),
            K.STUB_PINS,
            None,
        )
        for pins in bad_pins:
            with self.assertRaises(K.Refusal):
                K.readiness(good, plan, srt, pins)
        clone = tuple((str(a), str(b), int(c)) for a, b, c in K.FROZEN_PINS)
        self.assertIsNot(clone, K.FROZEN_PINS)
        for pins in (K.FROZEN_PINS, clone):
            rep, rc = K.readiness(good, plan, srt, pins)
            self.assertEqual((rc, rep["video"], rep["kokoro"]), (1, K.MP4_HOLD, K.V_MISMATCH))
            self.assertNotEqual(rep["status"], K.R_READY)

    # D1-N-1
    def test_d1_n1_plan_findings_exact_str_keys(self):
        s_cls = type("StrSub", (str,), {})
        sha = "0" * 64
        self.assertEqual(K.plan_findings(K._synthetic_plan(sha), sha, sha), [])
        cases = ((dict(source={s_cls("pack_sums_sha12"): K.PACK_SUMS_SHA12}), ["PLAN_SOURCE"]),
                 (dict(patched_srt={s_cls("sha256"): sha}), ["PLAN_SRT_SHA"]),
                 (dict(video={s_cls("status"): K.MP4_HOLD, "video_link": None}), ["PLAN_MP4_HOLD"]),
                 (dict(video={"status": K.MP4_HOLD, s_cls("video_link"): None}), ["PLAN_MP4_HOLD"]),
                 (dict(cue33={s_cls("before_ms"): 313, "after_ms": 1000}), ["PLAN_CUE33"]))
        for over, want in cases:
            self.assertEqual(K.plan_findings(K._synthetic_plan(sha, **over), sha, sha), want, over)
        plan = K._synthetic_plan(sha)
        top = dict((s_cls(k) if k == "kind" else k, v) for k, v in plan.items())
        self.assertIn("PLAN_SCHEMA", K.plan_findings(top, sha, sha))
        self.assertNotEqual(K.plan_findings(top, sha, sha), [])

    def test_d2_matrix_rows_present(self):
        names = set(r[0] for r in K._pure_scenarios())
        for n in ("api_readiness_read_doc_false", "api_diagnose_read_doc_int", "api_doc_findings_read_empty_list",
                  "doc_hook_raises_unreadable", "doc_hook_str_unreadable", "api_readiness_pins_boom_eq",
                  "api_readiness_pins_str_subclass", "plan_str_subclass_key"):
            self.assertIn(n, names)


if __name__ == "__main__":
    unittest.main(verbosity=0)
