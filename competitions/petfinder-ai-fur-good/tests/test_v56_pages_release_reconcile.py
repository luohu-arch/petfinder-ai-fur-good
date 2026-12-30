"""Unit tests for scripts/v56_pages_release_reconcile.py (Item 776). Offline; temp dirs only under /private/tmp."""

import importlib.util
import io
import json
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SCRIPT = os.path.join(ROOT, "scripts", "v56_pages_release_reconcile.py")


def _load():
    spec = importlib.util.spec_from_file_location("v56_pages_release_reconcile", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


M = _load()
SYN = M.build_id_table({"zq" + "%07x" % i for i in range(256)})


def run_main(argv):
    out, err = io.StringIO(), io.StringIO()
    old = sys.stdout, sys.stderr
    sys.stdout, sys.stderr = out, err
    try:
        rc = M.main(argv)
    finally:
        sys.stdout, sys.stderr = old
    return rc, out.getvalue(), err.getvalue()


class TmpCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="i776.", dir="/private/tmp")

    def tearDown(self):
        M._rmtree(self.tmp)

    def write(self, rel, data):
        M._wr(self.tmp + "/" + rel, data)
        return self.tmp + "/" + rel


class CliTests(TmpCase):
    def refused(self, argv):
        rc, out, err = run_main(argv)
        self.assertEqual(rc, 2, argv)
        self.assertEqual(out, "", argv)
        self.assertTrue(err.startswith("error: "), argv)

    def test_usage_refusals(self):
        for argv in ([], ["--help"], ["nope"], ["verify"], ["verify", "--train-csv"],
                     ["verify", "--bogus", "x"], ["simulate-matrix", "--x", "y"], ["redos-bench", "extra"],
                     ["verify", "--train-csv", "/a", "--train-csv", "/b"], ["verify", "--train-csv", "--out"]):
            self.refused(argv)

    def test_bad_paths(self):
        for p in ("relative.csv", "/private/tmp/../tmp/x.csv", "/private/tmp//x.csv", "/private/tmp/x\n.csv",
                  self.tmp + "/missing.csv", "/tmp/train.csv"):
            self.refused(["verify", "--train-csv", p])

    def test_symlink_fifo_dir_refused(self):
        real = self.write("t.csv", b"PetID,RescuerID\nzq0000001,zq0000002\n")
        os.symlink(real, self.tmp + "/link.csv")
        os.mkfifo(self.tmp + "/fifo.csv")
        os.mkdir(self.tmp + "/dir.csv")
        for p in ("/link.csv", "/fifo.csv", "/dir.csv"):
            self.refused(["verify", "--train-csv", self.tmp + p])
        os.symlink(self.tmp, self.tmp + "/ldir")
        self.refused(["verify", "--train-csv", self.tmp + "/ldir/t.csv"])

    def test_unpinned_train_csv_refused(self):
        real = self.write("t.csv", b"PetID,RescuerID\nzq0000001,zq0000002\n")
        self.refused(["verify", "--train-csv", real])

    def test_out_refusals(self):
        real = self.write("t.csv", b"PetID,RescuerID\nzq0000001,zq0000002\n")
        exists = self.write("exists.json", b"{}")
        os.symlink(self.tmp, self.tmp + "/ldir")
        for out in (exists, "rel.json", self.tmp + "/ldir/o.json", ROOT + "/o.json", self.tmp + "/no/o.json"):
            self.refused(["verify", "--train-csv", real, "--out", out])
        self.assertFalse(os.path.exists(ROOT + "/o.json"))

    def test_fifo_read_regular(self):
        os.mkfifo(self.tmp + "/p")
        with self.assertRaises(M.Refusal) as cm:
            M.read_regular(self.tmp + "/p", 10, "p")
        self.assertEqual(cm.exception.code, "NON_REGULAR")

    def test_load_train_ids_synthetic(self):
        p = self.write("t.csv", b"RescuerID,PetID\nzq0000001,zq0000002\n")
        self.assertEqual(M.load_train_ids(p, pin=None), {"zq0000001", "zq0000002"})
        bad = self.write("b.csv", b"RescuerID,PetID\nzq0000001\n")
        with self.assertRaises(M.Refusal):
            M.load_train_ids(bad, pin=None)


class ScannerTests(unittest.TestCase):
    def test_at_sign_forms(self):
        for t in ("a" + M.AT + "b", "a\uff20b", "a\ufe6bb", "a&#" + "64;b", "A%" + "40B", "&COM" + "MAT;"):
            self.assertGreater(M.at_sign_hits(t), 0, t)
        self.assertEqual(M.at_sign_hits("plain text 40 percent"), 0)

    def test_commercial(self):
        self.assertTrue(M.commercial_hits("see " + "rrevif"[::-1].upper()))
        self.assertTrue(M.commercial_hits("krow.pu"[::-1]))
        self.assertTrue(M.commercial_hits("\uff26\uff49\uff56\uff45\uff52\uff52"))
        self.assertTrue(M.commercial_hits("on " + "yfipa"[::-1] + " today"))
        self.assertEqual(M.commercial_hits("gap if y; contract; contrast"), [])

    def test_video_and_pending_and_words(self):
        self.assertEqual(M.video_marker_hits("watch YOUTU.BE/x"), ["youtu.be"])
        self.assertEqual(M.pending_count("[[PENDING_A]] [[PENDING_B]]"), 2)
        self.assertEqual(M.word_count(" a  b\nc "), 3)
        self.assertEqual(M.text_hygiene("ab\ncde\n"), (True, True, 3))

    def test_id_hits(self):
        self.assertEqual(M.id_hits("none here", SYN), 0)
        self.assertEqual(M.id_hits("zq0000001", SYN), 1)
        self.assertEqual(M.id_hits("xxZQ0000002yy", SYN), 1)
        self.assertEqual(M.id_hits("\uff5a\uff510000003", SYN), 1)
        self.assertEqual(M.id_hits("zq0000004zq0000005", SYN), 2)
        with self.assertRaises(M.Refusal):
            M.id_hits("x", ({"a"}, (1,)))
        with self.assertRaises(M.Refusal):
            M.id_hits("x" * (M.SCAN_CAP + 1), SYN)

    def test_build_id_table_refusals(self):
        for bad in (["a"], {"a b"}, {1}, {"\u00e9"}):
            with self.assertRaises(M.Refusal):
                M.build_id_table(bad)

    def test_json_strict(self):
        self.assertEqual(M.load_json_strict(b'{"a":[1,"[[["]}'), {"a": [1, "[[["]})
        for bad in (b'{"a":1,"a":2}', b"[NaN]", b"[" * 40 + b"]" * 40, b"{", "x", b"[" + b" " * M.JSON_CAP):
            with self.assertRaises(M.Refusal):
                M.load_json_strict(bad)


class MediaTests(unittest.TestCase):
    def test_media_block_clean(self):
        mb = M.media_block()
        self.assertEqual(M.check_media(mb), [])
        self.assertEqual(mb["v522_baseline"]["tag"], "v5.2.2")
        self.assertEqual(mb["v522_baseline"]["mp4_sha12"], "8e29b8774057")
        self.assertIsNone(mb["v56"]["video_url"])
        self.assertEqual(mb["v56"]["video_status"], "MP4_HOLD_PENDING_KOKORO")
        self.assertEqual(mb["v56"]["translation_status"], "NEEDS_NATIVE_REVIEW")

    def test_hold_fail_closed(self):
        for key, val in (("video_status", "READY"), ("translation_status", "OK"), ("video_url", "x"),
                         ("kokoro_mp4_rendered", True), ("kokoro_mp4_uploaded", 1)):
            mb = M.media_block()
            mb["v56"][key] = val
            self.assertIn("HOLD_CLEARED_WITHOUT_OVERRIDE", M.check_media(mb), key)

    def test_override(self):
        rec = {"kind": "hold-override", "item": "1", "clears": ["MP4_HOLD_PENDING_KOKORO"],
               "evidence_sha256": "a" * 64, "signer": "luohu-arch", "seal": ""}
        rec["seal"] = M.override_seal(rec)
        self.assertEqual(M.check_override(rec), [])
        mb = M.media_block()
        mb["v56"]["video_status"] = "READY"
        self.assertEqual(M.check_media(mb, rec), [])
        self.assertIn("OVERRIDE_SEAL", M.check_override(dict(rec, item="2")))
        self.assertIn("OVERRIDE_EVIDENCE", M.check_override(dict(rec, evidence_sha256="A" * 64)))
        self.assertEqual(M.check_override([]), ["OVERRIDE_SHAPE"])

    def test_invented_url(self):
        mb = M.media_block()
        mb["v56"]["note"] = "https://youtu.be/" + "C" * 11
        self.assertIn("INVENTED_VIDEO_URL", M.check_media(mb))


class PagesTests(TmpCase):
    def test_fixture_ok_and_refusals(self):
        os.mkdir(self.tmp + "/a")
        routes, keep = M._fixture(self.tmp + "/a")
        man, f, blobs = M.build_pages(self.tmp + "/a", routes, keep, pinned=False)
        self.assertEqual(f, [])
        self.assertEqual(man["preserve"][0]["mutate"], False)
        self.assertEqual(man["deploy"][0]["files"][1]["name"], "a.txt")
        os.symlink(self.tmp + "/a/web/root.txt", self.tmp + "/a/web/site/s")
        with self.assertRaises(M.Refusal) as cm:
            M.build_pages(self.tmp + "/a", routes, keep, pinned=False)
        self.assertEqual(cm.exception.code, "SYMLINK")

    def test_real_manifest_deterministic(self):
        root = M.competition_root()
        a = M.build_pages(root)
        b = M.build_pages(root)
        self.assertEqual(a[1], [])
        self.assertEqual(M.canon(a[0]), M.canon(b[0]))
        routes = [r["route"] for r in a[0]["deploy"]]
        self.assertEqual(routes, ["/v56/", "/v56_share_studio/", "/v56_portal/"])
        self.assertEqual([p["route"] for p in a[0]["preserve"]], ["/", "/v5/", "/v51/", "/v52/"])


class WriteupTests(unittest.TestCase):
    def test_extract_matches_pack_pin(self):
        root = M.competition_root()
        src = M.read_regular(root + "/" + M.PACK_SCRIPT[0], M.FILE_CAP, "pack")
        b, body, e = M.extract_v56_delta(src)
        delta = (b + body + e + "\n").encode("utf-8")
        self.assertEqual(len(delta), M.V56_DELTA_BYTES)
        self.assertEqual(M._sha(delta)[:12], M.V56_DELTA_SHA12)

    def test_extract_refuses_other_source(self):
        with self.assertRaises(M.Refusal):
            M.extract_v56_delta(b"WRITEUP_BODY = make()\n")
        with self.assertRaises(M.Refusal):
            M.extract_v56_delta(b"def (:\n")


class EndToEndTests(unittest.TestCase):
    def test_verify_synthetic_table_go(self):
        # Own files carry the zq fixtures on purpose, so the end-to-end table uses generated IDs found nowhere.
        table = M.build_id_table({"qj" + "%07x" % (i + 0x5000000) for i in range(20588)})
        r1 = M.verify(M.competition_root(), table)
        r2 = M.verify(M.competition_root(), table)
        self.assertEqual(r1["findings"], [])
        self.assertEqual(r1["status"], "RELEASE_RECONCILE_GO")
        self.assertEqual(M.render(r1), M.render(r2))
        self.assertLessEqual(r1["writeup"]["diff"]["v56_words"], 1500)
        self.assertEqual(r1["writeup"]["diff"]["v56_pending"], 0)

    def test_simulate_matrix(self):
        a, b = M.simulate_matrix(), M.simulate_matrix()
        self.assertEqual(a["status"], "MATRIX_GO")
        self.assertEqual(M.render(a), M.render(b))
        self.assertGreaterEqual(a["cases"], 40)

    def test_redos_probe_set(self):
        probes = M._probes()
        self.assertGreaterEqual(len(probes), 16)
        self.assertEqual(len({n for n, _ in probes}), len(probes))
        json.dumps([n for n, _ in probes])


if __name__ == "__main__":
    unittest.main()
