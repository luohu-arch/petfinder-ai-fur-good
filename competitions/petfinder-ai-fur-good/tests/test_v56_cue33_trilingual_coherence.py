"""Unit tests for scripts/v56_cue33_trilingual_coherence.py (Item 744). Stdlib unittest, offline, no output."""

import io
import json
import os
import shutil
import sys
import tempfile
import unittest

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
        self.assertGreaterEqual(len(probes), 30)
        self.assertTrue(all(64 * 1024 <= len(a) <= 256 * 1024 + 64 for n, _, a in probes
                            if not n.startswith("srt_valid")))


if __name__ == "__main__":
    unittest.main()
