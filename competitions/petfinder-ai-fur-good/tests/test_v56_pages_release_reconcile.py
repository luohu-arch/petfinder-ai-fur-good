"""Unit tests for scripts/v56_pages_release_reconcile.py (Item 776). Offline; temp dirs only under /private/tmp."""

import gc
import importlib.util
import io
import json
import os
import sys
import tempfile
import time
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
        self.assertEqual(routes, ["/v56/", "/v56_share_studio/", "/v56_portal/", "/v56_photo_enhancer/"])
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


def worst_ms(fn):
    """max(GC on, GC off) of the median of 3 runs, after one warm-up run."""
    fn()
    res = []
    was = gc.isenabled()
    try:
        for on in (True, False):
            gc.enable() if on else gc.disable()
            ts = []
            for _ in range(3):
                t0 = time.perf_counter()
                fn()
                ts.append((time.perf_counter() - t0) * 1000.0)
            res.append(sorted(ts)[1])
    finally:
        gc.enable() if was else gc.disable()
    return max(res)


class AlwaysEq(object):
    def __eq__(self, other):
        return True

    def __ne__(self, other):
        return False

    __hash__ = object.__hash__


def good_override(**kw):
    rec = {"kind": "hold-override", "item": "7", "clears": [M.HOLD], "evidence_sha256": "b" * 64,
           "signer": "luohu-arch", "seal": ""}
    rec["seal"] = M.override_seal(rec)
    rec.update(kw)
    return rec


def refused(test, code, fn):
    with test.assertRaises(M.Refusal) as cm:
        fn()
    test.assertEqual(cm.exception.code, code)


BIG = M.build_id_table({"zq" + "%07x" % i for i in range(20588)} | {"zq%030x" % i for i in range(64)})
W0, W1 = M.COMMERCIAL_WORD
BODY = "Model bundle bf84f90a4bc8 stays; copy carries NEEDS_NATIVE_REVIEW.\n"
BASE = "Draft [[PENDING_V521_CODE_COMMIT]] [[PENDING_V521_VIDEO_URL]] bf84f90a4bc8\n"


class Delta1Tests(TmpCase):
    """One test per Item 776 R0 blind-review finding (I-1..I-5, N-1..N-3); each fails on the R0 commit."""

    def test_i1_json_empty_strings_fast(self):
        data = b"[" + b'"",' * 21840 + b'""]'
        self.assertEqual(len(data), 65524)
        self.assertEqual(len(M.load_json_strict(data)), 21841)
        self.assertLessEqual(worst_ms(lambda: M.load_json_strict(data)), M.REDOS_MAX_MS)

    def test_i1_json_long_numbers_refused_on_every_python(self):
        for data in (b"[" + b"9" * 65530 + b"]", b"[" + b"1" * 33 + b"]", b"[1." + b"5" * 40 + b"]",
                     b'{"a":-' + b"7" * 40 + b"}"):
            refused(self, "MALFORMED", lambda: M.load_json_strict(data))
        self.assertEqual(M.load_json_strict(b"[" + b"9" * 32 + b", 1.5]"), [int("9" * 32), 1.5])

    def test_i2_check_abs_path_exact_case(self):
        os.mkdir(self.tmp + "/RealCase")
        self.write("RealCase/File.csv", b"x\n")
        self.assertIsNotNone(M.check_abs_path(self.tmp + "/RealCase/File.csv", "t"))
        for p in ("/realcase/file.csv", "/RealCase/file.csv", "/REALCASE/File.csv", "/realcase/new.csv"):
            refused(self, "BAD_PATH", lambda: M.check_abs_path(self.tmp + p, "t"))
        self.assertIsNone(M.check_abs_path(self.tmp + "/RealCase/new.csv", "t"))

    def test_i2_prepare_out_case_and_inode_alias(self):
        os.mkdir(self.tmp + "/CompDir")
        root = self.tmp + "/CompDir"
        refused(self, "BAD_PATH", lambda: M._prepare_out(self.tmp + "/compdir/escaped.json", root))
        refused(self, "BAD_PATH", lambda: M._prepare_out(root + "/escaped.json", self.tmp + "/compdir"))
        alias = "/tmp" + root[len("/private/tmp"):]
        self.assertTrue(os.path.samefile(alias, root))
        refused(self, "BAD_PATH", lambda: M._prepare_out(root + "/escaped.json", alias))
        self.assertEqual(M._prepare_out(self.tmp + "/ok.json", root), self.tmp + "/ok.json")

    def fixture(self):
        d = self.tmp + "/fx"
        os.mkdir(d)
        routes, keep = M._fixture(d)
        return d, routes, keep

    def test_i3_preserved_hard_link_refused(self):
        d, routes, keep = self.fixture()
        os.link(d + "/web/keep/b.txt", d + "/web/keep/b_hardlink.txt")
        refused(self, "NON_REGULAR", lambda: M.build_pages(d, routes, keep, pinned=False))

    def test_i3_empty_subdir_in_preserved_route_drifts(self):
        d, routes, keep = self.fixture()
        dig = M.build_pages(d, routes, keep, pinned=False)[0]["preserve"][0]["tree_sha256"]
        pinned = ((keep[0][0], keep[0][1], True, 1, dig),)
        self.assertNotIn("PRESERVE_DRIFT: /keep/", M.build_pages(d, routes, pinned, pinned=True)[1])
        os.mkdir(d + "/web/keep/injected_empty_dir")
        self.assertIn("PRESERVE_DRIFT: /keep/", M.build_pages(d, routes, pinned, pinned=True)[1])

    def test_i3_route_overlaps_and_duplicates(self):
        d, routes, keep = self.fixture()
        os.mkdir(d + "/web/keep/sub")
        os.mkdir(d + "/web/other")

        def mk(route, src):
            return routes + ((route, src) + routes[0][2:],)

        bad = (
            (mk("/keep/sub/", "web/keep/sub"), keep),
            (mk("/SITE/", "web/other"), keep),
            (mk("/site", "web/other"), keep),
            (mk("/other/", "web/site/x"), keep),
            (mk("/site/x/", "web/other"), keep),
            (routes, keep + keep),
            (routes, keep + (("/KEEP", "web/other", False, 0, ""),)),
            (routes, keep + (("/keep/sub/", "web/keep/sub", True, 0, ""),)),
            (routes, keep + (("/z/", "web/keep/sub", False, 0, ""),)),
        )
        for r, k in bad:
            refused(self, "DUPLICATE_ROUTE", lambda: M.build_pages(d, r, k, pinned=False))

    def test_i4_format_chars_fail_closed(self):
        self.assertEqual(M.video_marker_hits("https://you\u200btu.be/abc12345678"), ["youtu.be"])
        self.assertEqual(M.video_marker_hits("https://you\u00adtu\u202e.be/x"), ["youtu.be"])
        for sep in ("\u200b", "\u00ad", "\u202e", "\u2060", "\ufeff"):
            self.assertEqual(M.id_hits("zq00" + sep + "00003", SYN), 1, repr(sep))
            self.assertTrue(M.commercial_hits(W0[:2] + sep + W0[2:]), repr(sep))
            self.assertTrue(M.commercial_hits(W1[:3] + sep + W1[3:] + ".com"), repr(sep))
            self.assertEqual(M.pending_count("[[PEN" + sep + "DING_URL]]"), 1, repr(sep))
        mb = M.media_block()
        mb["v56"]["note"] = "you\u200btube"
        self.assertIn("INVENTED_VIDEO_URL", M.check_media(mb))

    def test_i4_placeholder_bypasses(self):
        for extra in ("[[pending_url]]", "\uff3b\uff3bPENDING_URL\uff3d\uff3d", "[ [PENDING_URL]]",
                      "[[PEN\u200bDING_URL]]"):
            self.assertIn("V56_PENDING_PLACEHOLDER", M.writeup_contract(BODY + extra, BASE, None)[1], extra)
        many = ("[[PENDING_V521_CODE_COMMIT]] " * 63) + "[[PENDING_V521_VIDEO_URL]] [[PENDING_EVIL_65TH]] " \
            + "bf84f90a4bc8\n"
        for v522 in (many, BASE + "[[PENDING_OPEN", BASE + "[[pending_x]]", BASE + "[[PENDING_V521_VIDEO_URL]]"):
            self.assertIn("V522_PLACEHOLDER_SET", M.writeup_contract(BODY, v522, None)[1])
        self.assertEqual(M.writeup_contract(BODY, BASE, None)[1], [])

    def test_i4_at_sign_obfuscations(self):
        e = "&" + "#"
        forms = (e + "064;", e + "0064;", e + "64", e + "x0040;", e + "X40;", e + "x040", "\\" + "u0040",
                 "\\" + "x40", "[" + "at]", "(" + "at)", "[ " + "at ]", "( " + "AT )", "{" + "at}")
        for f in forms:
            self.assertGreater(M.at_sign_hits("user" + f + "-host.net"), 0, f)
        for clean in (e + "640;", e + "x400;", e + "x4;", "chat at noon", "(a)t", "data [atlas]", e + "6;4"):
            self.assertEqual(M.at_sign_hits(clean), 0, clean)

    def test_i4_control_bytes_in_strict_text(self):
        for b in (b"hello\x00world\n", b"a\x1bb\n", b"a\x7fb\n", b"a\x0bb\n", b"a\x0cb\n"):
            self.assertIn("OWN_HYGIENE: x.txt", M.scan_blob("x.txt", b, None, True), b)
            self.assertFalse(M.text_hygiene(b.decode("ascii"))[0])
        self.assertEqual(M.scan_blob("x.txt", b"tab\tok\n", None, True), [])

    def test_i4_commercial_split_and_glued(self):
        for t in ("-".join(W0), "-".join(W1), W0 + "store", W0 + "2", W1 + "hire", "_".join(W1),
                  "\u2013".join(W0), "see " + W0.upper() + "-STORE today", W1 + "123"):
            self.assertTrue(M.commercial_hits(t), t)
        for t in ("gap if y", "contract", "contrast", "contrary", "contraption", "contralto",
                  "contradict", "contraindicated", "a-p-i", "x = gap if y else z"):
            self.assertEqual(M.commercial_hits(t), [], t)

    def test_i5_check_override_types(self):
        self.assertEqual(M.check_override(good_override()), [])
        for kw in ({"seal": AlwaysEq()}, {"kind": AlwaysEq()}, {"signer": AlwaysEq()}, {"item": AlwaysEq()},
                   {"item": ""}, {"item": "1a"}, {"item": "\uff11"}, {"item": 7}, {"clears": [AlwaysEq()]},
                   {"clears": [M.HOLD, AlwaysEq()]}):
            self.assertTrue(M.check_override(good_override(**kw)), kw)
        mb = M.media_block()
        mb["v56"]["video_status"] = "READY"
        self.assertEqual(M.check_media(mb, good_override()), [])
        self.assertIn("HOLD_CLEARED_WITHOUT_OVERRIDE", M.check_media(mb, good_override(seal=AlwaysEq())))
        self.assertEqual(M.check_override({1: 2, "a": 3}), ["OVERRIDE_SHAPE"])

    def test_i5_check_media_depth_and_override(self):
        obj = "x"
        for _ in range(1200):
            obj = [obj]
        mb = M.media_block()
        mb["v56"]["video_url"] = obj
        refused(self, "MALFORMED", lambda: M.check_media(mb))
        self.assertEqual(M.check_media(M.media_block(), {"bad": 1}), ["OVERRIDE_SHAPE"])
        self.assertIn("OVERRIDE_SEAL", M.check_media(M.media_block(), good_override(seal="0" * 64)))
        self.assertEqual(M.check_media(M.media_block(), good_override()), [])

    def test_i5_id_hits_and_extract_bad_input(self):
        for t in ((frozenset({"abcdefghi"}), ("bad",)), (frozenset({"abcdefghi"}), (9.0,)),
                  (frozenset({"abcdefghi"}), (9, 9)), (frozenset({7}), (9,)), (frozenset({"ABCDEFGHI"}), (9,))):
            refused(self, "BAD_INPUT", lambda: M.id_hits("abcdefghi", t))
        for src in ("BEGIN = 'a'", None, bytearray(b"x"), b"#" * (M.FILE_CAP + 1)):
            refused(self, "BAD_INPUT", lambda: M.extract_v56_delta(src))

    def test_n1_nfkc_expanding_input_fast(self):
        text = "\u3389" * 65536
        self.assertEqual(len(text.encode("utf-8")), 196608)
        self.assertEqual(M.id_hits(text, BIG), 0)
        self.assertLessEqual(worst_ms(lambda: M.id_hits(text, BIG)), M.REDOS_MAX_MS)

    def test_n2_manifest_exact_types_and_status_keys(self):
        d, routes, keep = self.fixture()
        sha = M._sha(b"alpha\n")
        st = {"video_status": M.HOLD, "translation_status": M.NATIVE}
        for man, code in ((dict(st, files={"a.txt": {"bytes": 6.0, "sha256": sha}}), "PAGES_MANIFEST_MISMATCH: /site/"),
                          ({"files": {"a.txt": {"bytes": 6, "sha256": sha}}, "video_status": M.HOLD},
                           "PAGES_STATUS_MISSING: /site/"),
                          ({"files": {"a.txt": {"bytes": 6, "sha256": sha}}, "translation_status": M.NATIVE},
                           "PAGES_STATUS_MISSING: /site/")):
            M._wr(d + "/web/site/MANIFEST.json", M.canon(man).encode("ascii"))
            self.assertIn(code, M.build_pages(d, routes, keep, pinned=False)[1])
        M._wr(d + "/web/site/a.txt", b"\x01")
        M._wr(d + "/web/site/MANIFEST.json", M.canon(dict(st, files={"a.txt": {"bytes": True, "sha256": M._sha(
            b"\x01")}})).encode("ascii"))
        self.assertIn("PAGES_MANIFEST_MISMATCH: /site/", M.build_pages(d, routes, keep, pinned=False)[1])

    def test_n3_short_write_and_asset_at_signs(self):
        real = os.write
        try:
            os.write = lambda fd, b: real(fd, bytes(b[:3]))
            M._write_out(self.tmp + "/o.json", b"0123456789" * 7)
        finally:
            os.write = real
        with open(self.tmp + "/o.json", "rb") as fh:
            self.assertEqual(fh.read(), b"0123456789" * 7)
        blob = ("a" + M.AT + "b\n").encode("ascii")
        for name in ("web/x/index.html", "web/x/MANIFEST.json", "web/x/app.js"):
            self.assertIn("AT_SIGN: " + name, M.scan_blob(name, blob, None, False))
        self.assertEqual(M.scan_blob("web/x/app.css", blob, None, False), [])
        esc = ("x\\" + "u0040y\n").encode("ascii")
        self.assertIn("AT_SIGN: web/x/index.html", M.scan_blob("web/x/index.html", esc, None, False))


BS = "\\"
ES6 = BS + "u{"
JS_FILE = "web/v56_share_studio/share_studio.js"
JS_CONST = "const AT_SIGNS = Object.freeze([\"" + BS + "u0040\", \"" + BS + "uff20\", \"" + BS + "ufe6b\"]);"
JS_ESCAPES = (BS + "u0040", BS + "x40", ES6 + "40}", ES6 + "0040}")


def media_with(extra):
    mb = M.media_block()
    mb["v56"] = dict(mb["v56"], extra=extra)
    return mb


class Delta2Tests(TmpCase):
    """One test per Item 776 Delta-1 blind re-review finding (D1-I-1..D1-I-3, D1-N-1..D1-N-2) and its fresh probes
    f01..f11; each fails on the Delta-1 commit aedd3a347caa."""

    def test_d1_i1_f06_spaced_bracket_tokens(self):
        for s in ("user [ a" + " t ] example.org", "user [a" + " t] example.org", "user (a\tt) example.org",
                  "user {\na" + "\nt\n} example.org", "user < a" + " t > example.org"):
            self.assertGreaterEqual(M.at_sign_hits(s), 1, repr(s))
        self.assertEqual(M.at_sign_hits("chat [ a" + " t ] x"), 1)
        for s in ("a cat sat on the mat", "[ab] (tt) {x} <y>", "attic"):
            self.assertEqual(M.at_sign_hits(s), 0, s)

    def test_d1_i1_f07_f08_cf_and_fullwidth_forms(self):
        for s in ("user [a\u200bt] x", "user &\u200b#64; x", "user %\u200b40 x", "user &com\u200bmat; x",
                  "user " + BS + "u00\u200b40 x", "user \uff3bat\uff3d x", "user [\uff41\uff54] x",
                  "user \uff05\uff14\uff10 x", "user \uff06\uff03\uff16\uff14\uff1b x", "user \u00ad[a\u00adt] x",
                  "user &#\uff10\uff10\uff16\uff14; x", "user \uff3c\uff55\uff10\uff10\uff14\uff10 x"):
            self.assertGreaterEqual(M.at_sign_hits(s), 1, repr(s))

    def test_d1_i1_f05_es6_zero_padded(self):
        for s in ("x" + ES6 + "40}y", "x" + ES6 + "0040}y", "x" + ES6 + "000000040}y",
                  "x" + ES6.upper() + "0040}y"):
            self.assertEqual(M.at_sign_hits(s), 1, s)
            self.assertEqual(M.at_sign_hits(s, escapes=False), 0, s)
        for s in ("x" + ES6 + "400}y", "x" + ES6 + "4}y", "x" + ES6 + "0041}y", ES6 * 5):
            self.assertEqual(M.at_sign_hits(s), 0, s)
        body = ("x" + ES6 + "0040}\n").encode("ascii")
        for name in ("web/x/index.html", "web/x/MANIFEST.json"):
            self.assertIn("AT_SIGN: " + name, M.scan_blob(name, body, None, False))
        self.assertIn("AT_SIGN: x.md", M.scan_blob("x.md", body, None, True))

    def test_d1_i1_f01_f04_js_escapes_and_exact_constant(self):
        for esc in JS_ESCAPES:
            blob = ('const m = "alice' + esc + 'example.com";\n').encode("ascii")
            for name in ("web/v56/evil.js", "web/v56/core.js", JS_FILE, "web/x/index.html",
                         "web/x/MANIFEST.json"):
                self.assertIn("AT_SIGN: " + name, M.scan_blob(name, blob, None, False), (esc, name))
            self.assertIn("AT_SIGN: x.md", M.scan_blob("x.md", blob, None, True), esc)
        with open(os.path.join(ROOT, JS_FILE), "rb") as fh:
            real = fh.read()
        self.assertEqual(real.count(JS_CONST.encode("ascii")), 1)
        self.assertIn(b"\n  " + JS_CONST.encode("ascii") + b"\n", real)
        self.assertEqual(M.scan_blob(JS_FILE, real, None, False), [])
        self.assertEqual((M.JS_AT_FILE, M.JS_AT_CONSTANT, M.AT_ES6), (JS_FILE, JS_CONST, ES6))
        line = ("  " + JS_CONST + "\n").encode("ascii")
        self.assertEqual(M.scan_blob(JS_FILE, b"var a = 1;\n" + line + b"var b = 2;\n", None, False), [])
        for blob, name in ((line, "web/v56/other.js"), (line * 2, JS_FILE),
                           (("x = 1; " + JS_CONST + "\n").encode("ascii"), JS_FILE),
                           (("  " + JS_CONST + " y();\n").encode("ascii"), JS_FILE),
                           (line + ('s = "alice' + BS + 'x40b";\n').encode("ascii"), JS_FILE),
                           (line, "web/v56_share_studio/Share_Studio.js")):
            self.assertIn("AT_SIGN: " + name, M.scan_blob(name, blob, None, False), blob[:40])
        self.assertIn("AT_SIGN: x.md", M.scan_blob("x.md", line, None, True))

    def test_d1_i2_f09_json_non_finite_overflow(self):
        for raw in (b"[1e309]", b"[-1e309]", b'{"a": 1e400}', b"[1.5e308, 2e308]", b"[-9.9e999]"):
            refused(self, "MALFORMED", lambda raw=raw: M.load_json_strict(raw))
        self.assertEqual(M.load_json_strict(b"[1.5e308, -1e-400, 0.5]"), [1.5e308, -0.0, 0.5])

    def test_d1_i3_f10_wide_containers_refused_before_push(self):
        # 12x the node budget (the parent pushes every item first: 9-20 ms); the 500,000-item case runs in the
        # separate Gate 3 process, so this process does not keep a 4 MiB block resident.
        wide = {"v522_baseline": {}, "v56": {"x": [0] * 120000}}
        self.assertEqual(len(wide["v56"]["x"]), 120000)
        refused(self, "OVERSIZE", lambda: M.check_media(wide))
        self.assertLessEqual(worst_ms(lambda: refused(self, "OVERSIZE", lambda: M.check_media(wide))), 2.0)
        refused(self, "OVERSIZE", lambda: M._strings(dict.fromkeys(range(10001), 0)))
        refused(self, "OVERSIZE", lambda: M._strings([[0] * 6000, [0] * 6000]))
        self.assertEqual(len(M._strings([[0] * 4000, [0] * 4000])), 0)
        self.assertLessEqual(worst_ms(lambda: refused(self, "OVERSIZE", lambda: M._strings(
            [[0] * 6000, [0] * 6000]))), 10.0)

    def test_d1_i3_f11_check_media_scans_once(self):
        many_str = media_with(["s%04d" % i for i in range(9900)])
        many_key = media_with({"k%04d" % i: 0 for i in range(4500)})
        self.assertEqual(M.check_media(many_str), ["MEDIA_SHAPE"])
        self.assertEqual(M.check_media(many_key), ["MEDIA_SHAPE"])
        self.assertLessEqual(worst_ms(lambda: M.check_media(many_str)), 8.0)
        self.assertLessEqual(worst_ms(lambda: M.check_media(many_key)), 8.0)
        items, keys = many_str["v56"]["extra"], many_key["v56"]["extra"]
        for bad, code in (("clip.mp4", "INVENTED_VIDEO_URL"), ("a" + M.AT + "b", "MEDIA_TEXT"),
                          ("x " + W1 + " y", "MEDIA_TEXT"), ("[a\u200bt]", "MEDIA_TEXT")):
            old, items[4321] = items[4321], bad
            self.assertIn(code, M.check_media(many_str), bad)
            items[4321] = old
            keys[bad] = 0
            self.assertIn(code, M.check_media(many_key), bad)
            del keys[bad]
        self.assertEqual(M.check_media(M.media_block()), [])
        self.assertIn("INVENTED_VIDEO_URL", M.check_media(media_with([M.V522_URL])))
        self.assertIn("INVENTED_VIDEO_URL", M.check_media(media_with({M.V522_URL: 0})))
        drift = M.media_block()
        drift["v522_baseline"]["unlisted_demo_link"] = M.V522_URL + "x"
        self.assertIn("INVENTED_VIDEO_URL", M.check_media(drift))
        refused(self, "OVERSIZE", lambda: M.check_media(media_with(["y" * 200000] * 3)))

    def test_d1_n1_fold_fast_path_exact_and_fast(self):
        self.assertLessEqual(worst_ms(lambda: M.id_hits("\ufdfa" * 29127, BIG)), 15.0)
        import unicodedata
        mism = 0
        for c in range(0x30000):
            ch = chr(c)
            if M.fold(ch) != unicodedata.normalize("NFKC", ch.translate(M._CF_TABLE)).casefold():
                mism += 1
        self.assertEqual(mism, 0)
        for s in ("e\u0301\ufdfa", "\u1100\u1161\u11a8", "\uac00\u11a8", "\u0dd9\u0dcf", "A\u030a\u212b",
                  "\ufb01\u0301", "x\u200by\ufdfa", "\u3389\u0308", "\u1e9b\u0323", "\u0b47\u0b3e"):
            self.assertEqual(M.fold(s), unicodedata.normalize("NFKC", s.translate(M._CF_TABLE)).casefold(), s)
        # Chunked fast path: non-composing marks (ccc 1 and 234) and long non-starter runs across chunk cuts.
        for s in (("\ufdfa\u0360\u0335" * 3000), ("\u00b5" * 4095 + "\u0360" * 40 + "\u03a3" * 9000),
                  ("\u2163" * 4090 + "\u0335\u0360" * 9 + "\uff21" * 5000), ("\u0335" * 30000),
                  ("\u3389\u0360" * 2047 + "\u0360\u0335" + "\u3389" * 4100)):
            self.assertIsNone(M._COMPOSE_RE.search(s))
            self.assertEqual(M.fold(s), unicodedata.normalize("NFKC", s).casefold())
        s = "\u00df\u0130\u03a3\u1e9e\u0149x" * 30000
        self.assertEqual(M._casefold(s), s.casefold())

    def test_d1_n2_bench_exercises_squeeze_and_new_probes(self):
        names = dict(M._probes())
        for n in ("at_token_spaced", "at_token_cf_fullwidth", "at_es6_zero_pad", "json_inf_refused",
                  "media_wide_list_refused", "media_9900_strings", "media_4500_keys", "id_hits_ufdfa_18x_cap"):
            self.assertIn(n, names)
        self.assertEqual(names["at_token_spaced"](), 65536 // 8)
        self.assertEqual(names["at_token_cf_fullwidth"](), 65532 // 6)
        self.assertEqual(names["at_es6_zero_pad"](), 1)
        self.assertEqual(names["json_inf_refused"](), ["REFUSED_MALFORMED"])
        self.assertEqual(names["media_wide_list_refused"](), ["REFUSED_OVERSIZE"])
        with open(os.path.join(ROOT, "docs", "v56_pages_release_reconcile.md"), "r", encoding="ascii") as fh:
            doc = fh.read()
        for token in ("JS_AT_CONSTANT", "share_studio.js", "line 79", "math.isfinite", "NFKD"):
            self.assertIn(token, doc)


def _preflight_frozen():
    """FROZEN from the layer-3 preflight source, read with ast (never imported or run)."""
    import ast
    with open(os.path.join(ROOT, "scripts", "v56_pages_preflight.py"), "rb") as f:
        tree = ast.parse(f.read().decode("ascii"))
    for node in tree.body:
        if isinstance(node, ast.Assign) and [getattr(t, "id", None) for t in node.targets] == ["FROZEN"]:
            return ast.literal_eval(node.value)
    return {}


class Item801Tests(unittest.TestCase):
    """Item 801 DAG layer 4: a fourth deploy route for the photo enhancer and a resealed portal route."""

    PE = ("/v56_photo_enhancer/", "web/v56_photo_enhancer")
    PRESERVE = (
        ("/", "web", False, 9, "72eddc2b7afaa1e54cf0eab0262bff4120b9410c327e031e6cc8c42d6d6b902c"),
        ("/v5/", "web/v5", True, 11, "0de1413a7583f4949e58de00d5900e31478a5cd4bfb71c0def3d57f950e93758"),
        ("/v51/", "web/v51", True, 11, "65b4a56c51f891b262868cde1c2d35a16f1a4a4b51c5ef3519a57dc85b709c0a"),
        ("/v52/", "web/v52", True, 9, "9df8d64521e5ff03971d442dd0656d747df64c5c334dd58a162380bbf2a0f23f"),
    )

    def test_fourth_route_and_preserve_locks_unchanged(self):
        self.assertEqual(len(M.DEPLOY_ROUTES), 4)
        route, src, files, need = M.DEPLOY_ROUTES[3]
        self.assertEqual((route, src, need), self.PE + (True,))
        self.assertEqual([f[0] for f in files], ["MANIFEST.json", "app.css", "enhancer.js", "index.html"])
        self.assertEqual(M.PRESERVE_ROUTES, self.PRESERVE)
        self.assertEqual(M.JS_AT_FILE, "web/v56_share_studio/share_studio.js")

    def test_portal_route_resealed_with_third_link(self):
        man, findings, blobs = M.build_pages(M.competition_root())
        self.assertEqual(findings, [])
        html = blobs["web/v56_portal/index.html"].decode("ascii")
        self.assertEqual(html.count('<a href="../v56_photo_enhancer/index.html">'), 1)
        self.assertEqual(html.count('<a href="../v58_shelter_posters/index.html">'), 1)  # Item 863 (Item 860 panel)
        self.assertEqual(html.count('<a href="../v59_mondrian_triage/index.html">'), 1)  # Item 890 (v5.9 panel)
        portal = dict((f[0], f[1:]) for f in M.DEPLOY_ROUTES[2][2])
        self.assertEqual(portal["index.html"], (5050, M._sha(blobs["web/v56_portal/index.html"])))  # PR1
        self.assertEqual(portal["MANIFEST.json"][1][:12], "1580877503fd")  # PR1 (Item 989)

    def test_enhancer_pins_agree_with_layer3(self):
        frozen = _preflight_frozen()
        for name, size, digest in M.DEPLOY_ROUTES[3][2]:
            self.assertEqual(frozen["web/v56_photo_enhancer/" + name], digest)
        self.assertNotIn("scripts/v56_pages_release_reconcile.py", frozen)

    def test_unified_writeup_budget_and_gate(self):
        path = os.path.join(ROOT, "writeup", "WRITEUP_V56_UNIFIED.md")
        with open(path, "rb") as f:
            raw = f.read()
        text = raw.decode("ascii")
        self.assertNotIn(b"\r", raw)
        self.assertNotIn(M.AT, text)
        self.assertLessEqual(max(map(len, text.split("\n"))), 120)
        self.assertTrue(1380 <= len(text.split()) <= 1460, len(text.split()))
        self.assertLessEqual(len(text.split()), M.WORD_LIMIT)
        for fact in ("0.7072", "0.7038", "0.6954", "0.7748", "[0.7571, 0.7934]", "2.117x", "0.1630", "0.0176",
                     "0.7573", "[0.7443, 0.7696]", "2.050x", "0.1675", "0.0182", "0.7740 / 0.7434", "Track A",
                     "HOLD_CV_GATE", "HOLD_V531_GATE", "0 export bytes", "bf84f90a4bc8", "/v56_portal/", "/v56/",
                     "/v56_share_studio/", "/v56_photo_enhancer/", "42,704 B", "302,448 B", "103,183 B",
                     "42522554dc85", "249,087", "$0", "$0.0847", "$1.50", "MP4_HOLD_PENDING_KOKORO",
                     "NEEDS_NATIVE_REVIEW", "NOT_YET_RUN", "UNMEASURED_PENDING_PILOT", "[simulated]"):
            self.assertIn(fact, text)
        spec = importlib.util.spec_from_file_location("v56_judge_kit_801", os.path.join(ROOT, "scripts",
                                                                                        "v56_judge_kit.py"))
        kit = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(kit)
        rep = kit.check_writeup_text(text)
        self.assertEqual((rep["status"], rep["findings"]), ("WRITEUP_GO", []))
        self.assertEqual((text.count(kit.WRITEUP_BEGIN), text.count(kit.WRITEUP_END)), (1, 1))


if __name__ == "__main__":
    unittest.main()
