"""Unit tests for scripts/v56_cue33_trilingual_coherence.py (Item 744). Stdlib unittest, offline, no output."""

import io
import json
import os
import shutil
import signal
import struct
import sys
import tempfile
import time
import tracemalloc
import unittest
import zlib

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import v56_cue33_trilingual_coherence as m  # noqa: E402

TMP_BASE = "/private/tmp" if os.path.isdir("/private/tmp") else tempfile.gettempdir()
WEB_DIR = os.path.join(ROOT, "web", "v56")


def tmpdir():
    return os.path.realpath(tempfile.mkdtemp(prefix="i744.", dir=TMP_BASE))


def cli(argv):
    out, err = io.StringIO(), io.StringIO()
    rc = m.run_cli(argv, out, err)
    return rc, out.getvalue(), err.getvalue()


class SrtTests(unittest.TestCase):
    def test_roundtrip(self):
        cues = m.syn_cues()
        self.assertEqual(m.parse_srt(m.format_srt(cues)), cues)

    def test_timestamp_format(self):
        self.assertEqual(m.fmt_ts(168687), "00:02:48,687")
        self.assertEqual(m._ts("00:02:48,687"), 168687)

    def test_rejects_bad_forms(self):
        good = m.format_srt(m.syn_cues())
        for bad in (good.replace(b"\n", b"\r\n"), good[:-1], good + b"\n", b"\n" + good,
                    good.replace(b"runs.", b"r" * 43), good.replace(b"00:02:49,000 -->", b"00:02:49.000 -->"),
                    good.replace(b"\n\n3\n", b"\n\n4\n", 1), b"x" * (m.FILE_CAP + 1)):
            with self.assertRaises(m.Malformed):
                m.parse_srt(bad)

    def test_timing_findings(self):
        cues = m.syn_cues()
        self.assertEqual(m.timing_findings(cues, "SRT"), [])
        bad = list(cues)
        bad[3] = (4, bad[3][1], bad[4][1] + 1, bad[3][3])
        self.assertIn("SRT_OVERLAP", m._codes(m.timing_findings(bad, "SRT")))
        bad = list(cues)
        bad[-1] = (35, bad[-1][1], 175001, bad[-1][3])
        self.assertIn("SRT_DURATION", m._codes(m.timing_findings(bad, "SRT")))

    def test_wrap(self):
        self.assertEqual(m.wrap("a pilot runs.".split()), ("a pilot runs.",))
        self.assertIsNone(m.wrap(["x" * 43]))
        self.assertIsNone(m.wrap(("word " * 30).split()))


class PlanTests(unittest.TestCase):
    def test_plan_values(self):
        cues = m.syn_cues()
        patched, info = m.build_plan(cues, (163500, 171500))
        self.assertEqual(cues[32][2] - cues[32][1], m.CUE_BEFORE_MARGIN)
        self.assertEqual(patched[32][1:3], (168000, 169000))
        self.assertEqual(patched[32][3], ("a pilot runs.",))
        self.assertEqual(patched[31][3], ("Phone timings and shelter results are not",
                                          "measured yet. We report none until"))
        self.assertEqual(info["moved_words"], 2)
        self.assertEqual(info["margin_ms"], 1000)
        self.assertEqual(m.patch_findings(cues, patched, (163500, 171500)), [])
        self.assertEqual(m.words_of(patched), m.words_of(cues))
        self.assertEqual(sum(1 for a, b in zip(cues, patched) if a == b), 33)

    def test_plan_steps_down_margin(self):
        cues = m.syn_cues()
        cues[30] = (31, cues[30][1], 164300, cues[30][3])
        cues[31] = (32, 164300, 168687, cues[31][3])
        patched, info = m.build_plan(cues, (163500, 171500))
        self.assertEqual(info["margin_ms"], 900)
        self.assertLessEqual(m.cue_cps(patched[31]), m.MAX_CPS)

    def test_plan_infeasible(self):
        cues = m.syn_cues()
        cues[30] = (31, cues[30][1], 168600, cues[30][3])
        cues[31] = (32, 168600, 168687, cues[31][3])
        with self.assertRaises(m.Malformed) as cm:
            m.build_plan(cues, (163500, 171500))
        self.assertEqual(str(cm.exception), "PLAN_INFEASIBLE")

    def test_cue33_run_synthetic(self):
        blobs = m.syn_pack()
        findings, doc, srt = m.cue33_run(blobs, m.sha256(blobs[m.SUMS_NAME]))
        self.assertEqual(findings, [])
        self.assertEqual(doc["cue33"], {"before_ms": 313, "after_ms": 1000})
        self.assertEqual(doc["video"]["status"], m.HOLD_STATUS)
        self.assertIsNone(doc["video"]["video_link"])
        self.assertEqual(doc["totals"]["last_end_ms"], 174500)
        self.assertEqual(doc["patched_srt"]["sha256"], m.sha256(srt))

    def test_real_pin_refuses_synthetic(self):
        findings, _, _ = m.cue33_run(m.syn_pack())
        self.assertIn("PACK_SUMS_PIN", m._codes(findings))

    def test_emit_blobs_sorted_sums(self):
        blobs = m.syn_pack()
        _, doc, srt = m.cue33_run(blobs, m.sha256(blobs[m.SUMS_NAME]))
        files = m.emit_blobs(doc, srt)
        self.assertEqual(files, m.emit_blobs(doc, srt))
        lines = files[m.SUMS_NAME].decode("ascii").splitlines()
        self.assertEqual([ln[66:] for ln in lines], sorted([m.PLAN_NAME, m.PATCHED_NAME]))
        self.assertNotIn(b"\n\n", files[m.SUMS_NAME])
        self.assertTrue(files[m.PLAN_NAME].isascii())


class JsonTests(unittest.TestCase):
    def test_strict(self):
        self.assertEqual(m.strict_json(b'{"a": [1, 2]}'), {"a": [1, 2]})
        for bad in (b'{"a":1,"a":2}', b'[NaN]', b'[Infinity]', b"[" * 100 + b"]" * 100, b"[" + b"9" * 70 + b"]",
                    b"\xff", b"{", b'"\\"'):
            with self.assertRaises(m.Malformed):
                m.strict_json(bad)

    def test_depth_ignores_strings(self):
        self.assertEqual(m.strict_json(b'["' + b"[" * 200 + b'"]'), ["[" * 200])
        self.assertEqual(m.strict_json(b'["\\\\", "["]'), ["\\", "["])


class IdTests(unittest.TestCase):
    def setUp(self):
        self.ids = m.syn_ids(300)
        self.index = m.IdIndex(self.ids)

    def test_every_offset(self):
        for x in (self.ids[0], self.ids[-1]):
            for pad in range(0, 12):
                self.assertEqual(self.index.hits("-" * pad + x + "-"), [x])

    def test_views(self):
        x = self.ids[5]
        self.assertTrue(m.id_findings(self.index, [("a", "ref " + x.upper())]))
        fw = "".join(chr(ord(c) + 0xFEE0) for c in x)
        self.assertTrue(m.id_findings(self.index, [("a", "ref " + fw)]))
        self.assertEqual(m.id_findings(self.index, [("a", x[:-1] + " " + x[1:])]), [])

    def test_findings_never_echo_ids(self):
        x = self.ids[9]
        self.assertNotIn(x, json.dumps(m.id_findings(self.index, [("a", x)])))

    def test_load_train_ids(self):
        data = b"PetID,Name,RescuerID\nabc123def,x,aaaaabbbbbcccccdddddeeeeefffff12\n"
        self.assertEqual(sorted(m.load_train_ids(data)), ["aaaaabbbbbcccccdddddeeeeefffff12", "abc123def"])
        for bad in (b"Name\nx\n", b"PetID,RescuerID\n\xff\xfe,1\n", b"PetID,RescuerID\nab,cdefgh\n"):
            with self.assertRaises(m.Refused):
                m.load_train_ids(bad)


class TrilingualTests(unittest.TestCase):
    def test_real_web_i18n_coherent(self):
        with open(os.path.join(WEB_DIR, "core.js"), "rb") as f:
            core = f.read().decode("utf-8")
        d = m.split_i18n(core)
        findings, info = m.i18n_findings(d)
        self.assertEqual(findings, [])
        self.assertEqual(info["keys"], 80)
        self.assertEqual(info["english_sim_leftovers"], {"ms": ["sens_h", "sens_note"], "zh": ["sens_h", "sens_note"]})

    def test_real_web_pins(self):
        for name, size, h in m.WEB_FILES:
            with open(os.path.join(WEB_DIR, name), "rb") as f:
                b = f.read()
            self.assertEqual((len(b), m.sha12(b)), (size, h))
        sizes = dict((n, s) for n, s, _ in m.WEB_FILES)
        self.assertEqual(sum(sizes[n] for n in m.FIRST_LOAD), 42704)
        self.assertEqual(sum(sizes[n] for n in m.FULL_PAGE), 302448)

    def test_synthetic_valid(self):
        ids = m.syn_ids(200)
        web = m.syn_web()
        zb = m.syn_zip(web)
        wu = m.syn_writeup(web, zb, len(ids))
        findings, facts = m.trilingual_run(web, zb, wu, m.IdIndex(ids), len(ids), m.syn_pins(web, zb, wu))
        self.assertEqual(findings, [])
        self.assertEqual(facts["zip"]["entries"], 9)

    def test_numbers_and_placeholders(self):
        self.assertEqual(m.numbers("1080 x 1350, per 1,000 users"), ["1,000", "1080", "1350"])
        self.assertEqual(m.numbers("\u6bcf 1,000 \u7528\u6237"), ["1,000"])
        self.assertEqual(m.placeholders("{name} at {shelter}"), ["name", "shelter"])
        self.assertEqual(m.placeholders("{"), ["<malformed>"])

    def test_bare_phrase_views(self):
        bare = " " + m.D5_BARE + " "
        for t in ("No" + " Timers", "no-timers", "NO\u00a0TIMERS", "\uff2e\uff2f \uff34\uff29\uff2d\uff25\uff32\uff33",
                  "no\u2014timers", "(no" + " timers)"):
            self.assertIn(bare, m.norm_view(t))
        self.assertNotIn(bare, m.norm_view(m.D5_FIX))


class PathTests(unittest.TestCase):
    def setUp(self):
        self.d = tmpdir()

    def tearDown(self):
        shutil.rmtree(self.d)

    def test_lexical(self):
        for p in ("", "rel", "/", self.d + "/", self.d + "//x", self.d + "/../x", self.d + "/./x", self.d + "/\x00",
                  self.d + "/\u00e9"):
            with self.assertRaises(m.Refused):
                m.check_path(p, "--x")

    def test_case_and_symlink(self):
        os.mkdir(self.d + "/sub")
        self.assertEqual(m.check_path(self.d + "/sub", "--x"), self.d + "/sub")
        with self.assertRaises(m.Refused):
            m.check_path(self.d + "/SUB", "--x")
        os.symlink(self.d + "/sub", self.d + "/lnk")
        with self.assertRaises(m.Refused):
            m.check_path(self.d + "/lnk", "--x")

    def test_out_dir_rules(self):
        m.empty_out_dir(self.d, "--out-dir")
        os.mkdir(self.d + "/.git")
        os.mkdir(self.d + "/in")
        with self.assertRaises(m.Refused):
            m.empty_out_dir(self.d + "/in", "--out-dir")
        with self.assertRaises(m.Refused):
            m.empty_out_dir(self.d, "--out-dir")

    def test_emit_hold_on_synthetic_pack_writes_nothing(self):
        pack = self.d + "/pack"
        out = self.d + "/out"
        os.mkdir(pack)
        os.mkdir(out)
        for n, b in m.syn_pack().items():
            m.write_new(pack + "/" + n, b)
        rc, so, se = cli(["emit-cue33-patch", "--pack-dir", pack, "--out-dir", out])
        self.assertEqual(rc, 1)
        self.assertEqual(se, "")
        self.assertIn("PACK_SUMS_PIN", so)
        self.assertEqual(os.listdir(out), [])
        rc, so, _ = cli(["verify-cue33-plan", "--pack-dir", pack])
        self.assertEqual(rc, 1)
        self.assertEqual(json.loads(so)["status"], "CUE33_PLAN_HOLD")

    def test_pack_dir_wrong_case_file(self):
        pack = self.d + "/pack"
        os.mkdir(pack)
        for n, b in m.syn_pack().items():
            m.write_new(pack + "/" + (n.upper() if n == m.SRT_NAME else n), b)
        rc, so, _ = cli(["verify-cue33-plan", "--pack-dir", pack])
        self.assertEqual(rc, 1)
        self.assertIn("PACK_FILE_SET", so)


class CliTests(unittest.TestCase):
    def test_refusals(self):
        d = tmpdir()
        try:
            cases = ([], ["--help"], ["-h"], ["nope"], ["verify-cue33-plan"], ["verify-cue33-plan", "--pack-dir"],
                     ["verify-cue33-plan", "--pack-dir", "rel"], ["verify-cue33-plan", "--pack-dir", d + "/missing"],
                     ["emit-cue33-patch", "--pack-dir", d], ["redos-bench", "--x", "1"],
                     ["simulate-coherence-matrix", "--fs-dir", d + "/"],
                     ["check-trilingual-pack", "--web-dir", WEB_DIR],
                     ["verify-cue33-plan", "--pack-dir", d, "--pack-dir", d],
                     ["verify-cue33-plan", "--pack-dir", "-x"])
            for argv in cases:
                rc, so, se = cli(argv)
                self.assertEqual((rc, so), (2, ""), argv)
                self.assertTrue(se.startswith("error: ") and se.count("\n") == 1 and se.isascii(), argv)
                self.assertNotIn("Traceback", se)
        finally:
            shutil.rmtree(d)

    def test_matrix_deterministic(self):
        a = m.run_matrix()
        self.assertEqual(a, m.run_matrix())
        self.assertGreaterEqual(len(a), 60)
        self.assertEqual([r["name"] for r in a if not r["ok"]], [])

    def test_matrix_fs_dir_left_empty(self):
        d = tmpdir()
        try:
            rc, so, se = cli(["simulate-coherence-matrix", "--fs-dir", d])
            self.assertEqual((rc, se), (0, ""))
            rep = json.loads(so)
            self.assertEqual(rep["status"], "COHERENCE_MATRIX_GO")
            self.assertGreaterEqual(rep["fs_scenarios"], 8)
            self.assertEqual(os.listdir(d), [])
        finally:
            shutil.rmtree(d)

    def test_redos_probe_count(self):
        probes = m.redos_probes()
        self.assertGreaterEqual(len(probes), 45)
        graphs = ("srt_valid", "dag_", "chain_", "zip_forged", "md_writeup_zwsp", "big_int", "wide_list")
        self.assertTrue(all(64 * 1024 - 3 <= m.probe_bytes(a) <= 3 * 256 * 1024 for n, _, a in probes
                            if not n.startswith(graphs)))
        self.assertEqual([n for n, _, a in probes if n.startswith(("dag_", "chain_")) and m.probe_bytes(a)], [])


def _forged_bomb(unpacked, claimed=10):
    """Local copy of the forged-header DEFLATE bomb (so the test does not depend on the module helper)."""
    co = zlib.compressobj(9, zlib.DEFLATED, -15)
    piece = bytes(65536)
    data = b"".join([co.compress(piece) for _ in range(unpacked // 65536)] + [co.flush()])
    name = (m.ZIP_PREFIX + "index.html").encode("ascii")
    crc = zlib.crc32(bytes(claimed))
    local = struct.pack("<IHHHHHIIIHH", 0x04034B50, 20, 0, 8, 0, 0x21, crc, len(data), claimed, len(name), 0) + name
    central = struct.pack("<IHHHHHHIIIHHHHHII", 0x02014B50, 20, 20, 0, 8, 0, 0x21, crc, len(data), claimed,
                          len(name), 0, 0, 0, 0, 0, 0) + name
    eocd = struct.pack("<IHHHHIIH", 0x06054B50, 0, 0, 1, 1, len(central), len(local) + len(data), 0)
    return local + data + central + eocd


def _dag(depth):
    x = {}
    for _ in range(depth):
        x = {"a": x, "b": x}
    return x


class _Alarm(Exception):
    pass


class Delta1Tests(unittest.TestCase):
    """R0 blind review findings B-1, I-1..I-5 and N-1..N-3 (Item 744 Delta-1)."""

    def setUp(self):
        self.d = tmpdir()
        self.ids = m.syn_ids(300)
        self.index = m.IdIndex(self.ids)

    def tearDown(self):
        shutil.rmtree(self.d)

    # ---- B-1
    def test_b1_fifo_refused_without_hang(self):
        p = self.d + "/fifo"
        os.mkfifo(p)

        def boom(signum, frame):
            raise _Alarm()

        old = signal.signal(signal.SIGALRM, boom)
        signal.setitimer(signal.ITIMER_REAL, 2.0)
        try:
            with self.assertRaises(m.Refused):
                m.read_file(p, 1024, "--x")
        finally:
            signal.setitimer(signal.ITIMER_REAL, 0)
            signal.signal(signal.SIGALRM, old)

    def test_b1_hard_link_refused(self):
        m.write_new(self.d + "/a", b"abc")
        self.assertEqual(m.read_file(self.d + "/a", 1024, "--x"), b"abc")
        os.link(self.d + "/a", self.d + "/b")
        for p in (self.d + "/a", self.d + "/b"):
            with self.assertRaises(m.Refused):
                m.read_file(p, 1024, "--x")

    # ---- I-1
    def test_i1_strict_json_overflow_and_surrogates(self):
        for bad in (b"[-1e1000]", b"[1e1000]", b'{"a": 1E400}', b'{"a": "\\ud800"}', b'{"\\udc00": 1}',
                    b'["x\\uDBFFy"]', b'[["\\udfff"]]'):
            with self.assertRaises(m.Malformed):
                m.strict_json(bad)
        self.assertEqual(m.strict_json(b'["\\ud83d\\ude00", 1.5]'), ["\U0001F600", 1.5])

    def test_i1_qa_shapes_are_hold_findings(self):
        def setq(key, value):
            return lambda q: q.__setitem__(key, value)

        for edit, code in ((setq("checks", 123), "QA_MP4_HOLD"), (setq("checks", None), "QA_MP4_HOLD"),
                           (setq("honesty_labels", 123), "QA_LABELS"),
                           (setq("honesty_labels", dict.fromkeys(m.LABELS, 1)), "QA_LABELS"),
                           (lambda q: q["srt"].__setitem__("cues", 35.0), "QA_CUE_COUNT"),
                           (setq("duration_planned_s", True), "QA_DURATION")):
            blobs = m.syn_pack(qa_edit=edit)
            findings, _, _ = m.cue33_run(blobs, m.sha256(blobs[m.SUMS_NAME]))
            self.assertIn(code, m._codes(findings))
        qa = m.syn_qa(b"x", b"y")
        self.assertIsInstance(m.qa_findings(qa, {}, []), list)
        self.assertEqual(m._codes(m.qa_findings([1], {}, None)), ["QA_SCHEMA"])

    def test_i1_cli_overflow_is_hold_not_traceback(self):
        pack = self.d + "/pack"
        os.mkdir(pack)
        blobs = m.syn_pack()
        blobs[m.QA_NAME] = blobs[m.QA_NAME].replace(b"174.5", b"-1e1000")
        blobs[m.SUMS_NAME] = m.sums_bytes({n: b for n, b in blobs.items() if n != m.SUMS_NAME})
        for n, b in blobs.items():
            m.write_new(pack + "/" + n, b)
        rc, so, se = cli(["verify-cue33-plan", "--pack-dir", pack])
        self.assertEqual((rc, se), (1, ""))
        self.assertIn("QA_MALFORMED", so)

    def test_i1_run_cli_catches_arithmetic_errors(self):
        m.COMMANDS["zz-div"] = lambda args: 1 // 0
        try:
            rc, so, se = cli(["zz-div"])
        finally:
            del m.COMMANDS["zz-div"]
        self.assertEqual((rc, so), (2, ""))
        self.assertTrue(se.startswith("error: ") and se.count("\n") == 1)

    def test_i1_manifest_exact_types(self):
        web = m.syn_web()
        zb = m.syn_zip(web)
        n = len(self.ids)
        cases = ((lambda x: x["train_id_firewall"].__setitem__("hits", False), "MANIFEST_FIREWALL"),
                 (lambda x: x["train_id_firewall"].__setitem__("hits", 0.0), "MANIFEST_FIREWALL"),
                 (lambda x: x["video"]["n3"].__setitem__("cue", 33.0), "MANIFEST_N3"),
                 (lambda x: x["shelter_zip"].__setitem__("bytes", float(len(zb))), "MANIFEST_ZIP"),
                 (lambda x: x["live_page"]["files"].extend(["junk", 123, None]), "MANIFEST_WEB"),
                 (lambda x: x["live_page"]["files"][0].__setitem__("bytes", True), "MANIFEST_WEB"))
        for edit, code in cases:
            wu = m.syn_writeup(web, zb, n, manifest_edit=edit)
            f, _ = m.trilingual_run(web, zb, wu, self.index, n, m.syn_pins(web, zb, wu))
            self.assertIn(code, m._codes(f))

    def test_i1_api_exact_types(self):
        with self.assertRaises(m.Malformed):
            m.fmt_ts(True)
        f, info = m.i18n_findings({"en": 1, "ms": 2, "zh": 3})
        self.assertEqual(m._codes(f), ["I18N_PARSE"])
        with self.assertRaises(m.Malformed):
            m.parse_sums("0" * 64 + "  x\n")
        self.assertEqual(m._codes(m.seal_findings("str", {}, "Z")), ["Z_SUMS_FORMAT"])

    # ---- I-2
    def test_i2_forged_zip_bomb_is_bounded(self):
        bomb = _forged_bomb(16 * 1024 * 1024)
        self.assertLessEqual(len(bomb), m.ZIP_CAP)
        tracemalloc.start()
        try:
            f, entries, _ = m.zip_facts(bomb, (len(bomb), m.sha256(bomb)))
            peak = tracemalloc.get_traced_memory()[1]
        finally:
            tracemalloc.stop()
        self.assertLess(peak, 4 * 1024 * 1024)
        self.assertTrue(m._codes(f))
        self.assertLessEqual(sum(len(b) for b in entries.values()), m.ZIP_TOTAL_CAP)

    def test_i2_dag_and_chain_rejected_fast(self):
        for obj in (_dag(17), m.list_chain(2000) if hasattr(m, "list_chain") else None):
            if obj is None:
                obj = []
                for _ in range(2000):
                    obj = [obj]
            t0 = time.perf_counter()
            with self.assertRaises(m.Malformed):
                m.dumps(obj)
            self.assertLess(time.perf_counter() - t0, 0.05)
        self.assertIn("PLAN_MALFORMED", m._codes(m.plan_doc_findings(_dag(17))))
        cyc = []
        cyc.append(cyc)
        for bad in (cyc, {"a": float("nan")}, {1: 2}, {"a": (1, 2)}, ["\ud800"], {"\udfff": 1}):
            with self.assertRaises(m.Malformed):
                m.dumps(bad)
        self.assertEqual(m.dumps({"a": [1, 2.5, None, True, "x"]}),
                         '{\n "a": [\n  1,\n  2.5,\n  null,\n  true,\n  "x"\n ]\n}\n')

    def test_i2_depth_boundary_and_speed(self):
        def wave(depth, size):
            unit = b"[" * (depth - 1) + b"]" * (depth - 1)
            return b"[" + b",".join([unit] * ((size - 2) // (len(unit) + 1))) + b"]"

        ok = wave(64, 256 * 1024)
        self.assertIsInstance(m.strict_json(ok), list)
        with self.assertRaises(m.Malformed):
            m.strict_json(wave(65, 256 * 1024))
        w50 = wave(50, 256 * 1024)
        times = []
        for _ in range(3):
            t0 = time.perf_counter()
            m.strict_json(w50)
            times.append(time.perf_counter() - t0)
        self.assertLess(sorted(times)[1], 0.025)

    def test_i2_nfkc_expansion_is_capped_and_fast(self):
        t = "\ufdfa" * (128 * 1024 // 3)
        times = []
        for _ in range(3):
            t0 = time.perf_counter()
            v = m.norm_view(t)
            times.append(time.perf_counter() - t0)
        self.assertLess(sorted(times)[1], 0.025)
        self.assertLessEqual(len(v), m.NFKC_OUT_CAP + 2)
        f, _ = m.writeup_findings({m.WRITEUP_FILE: (m.BEGIN + t[:8000] + m.END).encode("utf-8")}, (), None)
        self.assertIn("WRITEUP_NFKC_EXPANSION", m._codes(f))

    # ---- I-3
    def test_i3_short_ids_every_alignment(self):
        for length in range(5, 10):
            ids = ["zq" + m.sha256(b"s%d-%d" % (length, i))[:length - 2] for i in range(50)]
            idx = m.IdIndex(ids)
            for x in ids[:5]:
                for pad in range(10):
                    self.assertEqual(idx.hits("-" * pad + x + "-"), [x], (length, pad))

    def test_i3_casefolded_table(self):
        idx = m.IdIndex(["ABC123DEF"])
        self.assertTrue(m.id_findings(idx, [("x", "ref abc123def")]))
        self.assertTrue(m.id_findings(idx, [("x", "ref ABC123DEF")]))

    def test_i3_zip_web_entry_scanned(self):
        web = m.syn_web()
        leak = self.ids[7]
        zb = m.syn_zip(web, override={"index.html": web["index.html"] + leak.encode("ascii")})
        wu = m.syn_writeup(web, zb, len(self.ids))
        f, facts = m.trilingual_run(web, zb, wu, self.index, len(self.ids), m.syn_pins(web, zb, wu))
        self.assertIn("TRAIN_ID", m._codes(f))
        self.assertNotIn(leak, json.dumps(f))

    # ---- I-4
    def test_i4_d5_testimonial_video_smuggling(self):
        web = m.syn_web()
        zb = m.syn_zip(web)
        n = len(self.ids)
        cases = (("no ti\u200bmers", "WRITEUP_D5"), ("no t\u00adimers", "WRITEUP_D5"),
                 ("no ti\u2060mers", "WRITEUP_D5"),
                 ("no\u30fbtimers", "WRITEUP_D5"), ("no\u2063timers", "WRITEUP_D5"), ("no\u2e3atimers", "WRITEUP_D5"),
                 ("no\u034ftimers", "WRITEUP_D5"), ("no\u200btimers", "WRITEUP_D5"),
                 ("A *volunteer* said", "WRITEUP_TESTIMONIAL"), ("A volunteer\u200b said", "WRITEUP_TESTIMONIAL"),
                 ("They told\u200bus", "WRITEUP_TESTIMONIAL"), ("a game\u2011changer", "WRITEUP_TESTIMONIAL"),
                 ("a game\u2013changer", "WRITEUP_TESTIMONIAL"), ("see the video-link", "WRITEUP_MP4_LINK"),
                 ("see the video\u2011link", "WRITEUP_MP4_LINK"), ("watch the *video*", "WRITEUP_MP4_LINK"),
                 ("see demo.mp4", "WRITEUP_MP4_LINK"), ("on youtu.be/x", "WRITEUP_MP4_LINK"))
        for text, code in cases:
            wu = m.syn_writeup(web, zb, n, body_edit=lambda b, t=text: b + "\n" + t + ".\n")
            f, _ = m.trilingual_run(web, zb, wu, self.index, n, m.syn_pins(web, zb, wu))
            self.assertIn(code, m._codes(f), text)
        wu = m.syn_writeup(web, zb, n)
        f, _ = m.trilingual_run(web, zb, wu, self.index, n, m.syn_pins(web, zb, wu))
        self.assertEqual(f, [])

    def test_i4_unique_markers(self):
        body = m.BEGIN + " a b " + m.END + " c " * 2000 + m.END
        self.assertIsNone(m.delta_body(body))
        self.assertIsNone(m.delta_body(m.BEGIN + m.BEGIN + "x" + m.END))
        self.assertEqual(m.delta_body(m.BEGIN + "x" + m.END), "x")

    # ---- I-5
    def test_i5_srt_control_bytes(self):
        good = m.format_srt(m.syn_cues())
        for ch in (b"\x00", b"\x0b", b"\x0c", b"\x1b", b"\x7f", b"\x01"):
            with self.assertRaises(m.Malformed):
                m.parse_srt(good.replace(b"runs.", b"ru" + ch + b"ns."))

    def test_i5_min_words(self):
        cues = m.syn_cues()
        cues[31] = (32, cues[31][1], cues[31][2], ("Two words",))
        with self.assertRaises(m.Malformed) as cm:
            m.build_plan(cues, (163500, 171500))
        self.assertEqual(str(cm.exception), "PLAN_INFEASIBLE")
        before = m.syn_cues()
        after = list(before)
        after[31] = (32, 163500, 168000, before[31][3])
        after[32] = (33, 168000, 169000, ("runs.",))
        self.assertIn("PATCH_ORPHAN", m._codes(m.patch_findings(before, after, (163500, 171500))))

    # ---- N-1..N-3
    def test_n1_train_csv_checked_up_front(self):
        pack = self.d + "/pack"
        out = self.d + "/out"
        os.mkdir(pack)
        os.mkdir(out)
        rc, so, se = cli(["emit-cue33-patch", "--pack-dir", pack, "--out-dir", out, "--train-csv", "rel/x.csv"])
        self.assertEqual((rc, so), (2, ""))
        self.assertIn("--train-csv", se)

    def test_n2_decimals_and_malformed_placeholders(self):
        self.assertNotEqual(m.numbers("AUC 0.85"), m.numbers("AUC 85.0"))
        self.assertEqual(m.numbers("v 1,000. and 0.5."), ["0.5", "1,000"])
        t = json.loads(json.dumps(m.SYN_I18N))
        for loc in m.LOCALES:
            t[loc]["title"] = "{"
        f, _ = m.i18n_findings(t)
        self.assertIn("I18N_PLACEHOLDER", m._codes(f))

    def test_n3_exact_str_path(self):
        class StrSub(str):
            pass

        with self.assertRaises(m.Refused):
            m.check_path(StrSub(self.d), "--x")
        self.assertEqual(m.check_path(self.d, "--x"), self.d)


def _best_ms(fn, arg, runs=3):
    best = None
    for _ in range(runs):
        t0 = time.perf_counter()
        try:
            fn(arg)
        except m.Malformed:
            pass
        ms = (time.perf_counter() - t0) * 1000.0
        best = ms if best is None or ms < best else best
    return best


class Delta2Tests(unittest.TestCase):
    """D1 blind re-review findings D1-I-1, D1-I-2, D1-N-1 and D1-N-2 (Item 744 Delta-2)."""

    def _writeup_codes(self, text):
        web = m.syn_web()
        zb = m.syn_zip(web)
        n = 300
        wu = m.syn_writeup(web, zb, n, body_edit=lambda b, t=text: b + "\n" + t + "\n")
        f, _ = m.trilingual_run(web, zb, wu, m.IdIndex(m.syn_ids(n)), n, m.syn_pins(web, zb, wu))
        return m._codes(f)

    # ---- D1-I-1
    def test_d1i1_big_ints_rejected_fast(self):
        for obj in (10 ** 5000, 10 ** 100000, [10 ** 4299] * 500, {"x": -(10 ** 5000)}):
            with self.assertRaises(m.Malformed) as cm:
                m.json_tree_check(obj)
            self.assertEqual(str(cm.exception), "integer too long")
            self.assertLess(_best_ms(m.json_tree_check, obj), 1.0)
        for x in (10 ** 5000, 10 ** 100000):
            doc = {"video": {"status": m.HOLD_STATUS, "video_link": None}, "x": x}
            self.assertEqual(m._codes(m.plan_doc_findings(doc)), ["PLAN_MALFORMED"])

    def test_d1i1_int_boundaries(self):
        for ok in (10 ** 64 - 1, -(10 ** 64 - 1), 0, [10 ** 64 - 1]):
            m.json_tree_check(ok)
        self.assertIn(str(10 ** 64 - 1), m.dumps([10 ** 64 - 1]))
        for bad in (10 ** 64, -(10 ** 64), [10 ** 64], {"a": -(10 ** 64)}):
            with self.assertRaises(m.Malformed):
                m.json_tree_check(bad)

    def test_d1i1_wide_containers_rejected_fast(self):
        for obj in ([[]] * 500000, [1] * 500000, {"a": [[]] * 500000, "b": [1] * 500000},
                    [[0] * 500000, [[]] * 500000], {"k%d" % i: i for i in range(20000)}):
            with self.assertRaises(m.Malformed) as cm:
                m.dumps(obj)
            self.assertEqual(str(cm.exception), "too many nodes")
            self.assertLess(_best_ms(m.json_tree_check, obj), 1.0)
        with self.assertRaises(m.Malformed):
            m.json_tree_check([[1] * 9000, [2] * 9000])
        # valid objects and DAGs right at the limit keep zero false positives
        self.assertEqual(m.json_tree_check([0] * (m.MAX_NODES - 1)), m.MAX_NODES)
        leaf = [0] * 99
        self.assertEqual(m.json_tree_check([leaf] * 100), 1 + 100 * 100)
        with self.assertRaises(m.Malformed):
            m.json_tree_check([0] * m.MAX_NODES)

    # ---- D1-I-2
    def test_d1i2_invisible_selectors_and_fillers(self):
        cases = (("no ti\ufe00mers", "WRITEUP_D5"), ("no ti\ufe0fmers", "WRITEUP_D5"),
                 ("no ti\U000e0100mers", "WRITEUP_D5"), ("no ti\u180bmers", "WRITEUP_D5"),
                 ("no\u3164timers", "WRITEUP_D5"), ("no\uffa0timers", "WRITEUP_D5"),
                 ("A volunteer\ufe00 said hi.", "WRITEUP_TESTIMONIAL"),
                 ("See the video\ufe00 link.", "WRITEUP_MP4_LINK"))
        for text, code in cases:
            self.assertIn(code, self._writeup_codes(text), ascii(text))

    def test_d1i2_markdown_underscores(self):
        cases = (("A _volunteer_ said it saved hours.", "WRITEUP_TESTIMONIAL"),
                 ("A __volunteer__ said it saved hours.", "WRITEUP_TESTIMONIAL"),
                 ("Please watch the _video_.", "WRITEUP_MP4_LINK"),
                 ("Please watch the __video__.", "WRITEUP_MP4_LINK"))
        for text, code in cases:
            self.assertIn(code, self._writeup_codes(text), text)
        # regression guard: the JSON key video_link stays one token (no 'video link' marker)
        self.assertEqual(self._writeup_codes("The key video_link is null."), [])
        wvs = m.text_views("x _a_ __b__ video_link _ __")[1]
        self.assertTrue(all(" a b video_link " in w for w in wvs))

    # ---- D1-N-1
    def test_d1n1_omitted_video_link(self):
        self.assertIn("PLAN_MP4_HOLD", m._codes(m.plan_doc_findings({"video": {"status": m.HOLD_STATUS}})))
        self.assertEqual(m.plan_doc_findings({"video": {"status": m.HOLD_STATUS, "video_link": None}}), [])

    # ---- D1-N-2
    def test_d1n2_normalised_testimonial_colon(self):
        for text in ("*Testimonial*: great tool.", "Testimonial : great tool.", "_Testimonial_: great tool."):
            self.assertIn("WRITEUP_TESTIMONIAL", self._writeup_codes(text), text)
        self.assertNotIn("WRITEUP_TESTIMONIAL", self._writeup_codes("No testimonials are claimed."))

    def test_d2_probe_names(self):
        names = [n for n, _, _ in m.redos_probes()]
        for n in ("big_int_100k", "big_int_list_500", "wide_list_500k_empty", "wide_list_500k_int",
                  "md_underscore_64k", "vs_hangul_filler_64k"):
            self.assertIn(n, names)
        self.assertEqual(len(names), 55)
        self.assertEqual(len(set(names)), 55)


if __name__ == "__main__":
    unittest.main()
