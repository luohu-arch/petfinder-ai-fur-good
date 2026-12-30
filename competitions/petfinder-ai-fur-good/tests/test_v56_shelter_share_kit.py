"""Tests for scripts/v56_shelter_share_kit.py (Item 754; stdlib unittest, offline, temp dirs /private/tmp/i754.*).

Run: python3 -I -B -W error tests/test_v56_shelter_share_kit.py  (no output on success)
"""

import ast
import hashlib
import io
import json
import os
import shutil
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(os.path.dirname(HERE), "scripts", "v56_shelter_share_kit.py")
sys.path.insert(0, os.path.dirname(SCRIPT))

import v56_shelter_share_kit as K  # noqa: E402

TMP_ROOT = "/private/tmp" if os.path.isdir("/private/tmp") else os.path.realpath(tempfile.gettempdir())


def run(argv):
    o, e = io.StringIO(), io.StringIO()
    rc = K.run_cli(list(argv), o, e)
    return rc, o.getvalue(), e.getvalue()


def pb(**over):
    return K._pb(K.sample_profile(**over))


def pack(**over):
    f, files = K.render_pack(pb(**over))
    if files is None:
        raise AssertionError(f)
    return files


class _TmpCase(unittest.TestCase):
    def setUp(self):
        self.d = os.path.realpath(tempfile.mkdtemp(prefix="i754.", dir=TMP_ROOT))

    def tearDown(self):
        shutil.rmtree(self.d)

    def put(self, rel, data):
        p = os.path.join(self.d, rel)
        with open(p, "wb") as f:
            f.write(data)
        return p

    def sub(self, rel):
        p = os.path.join(self.d, rel)
        os.mkdir(p)
        return p


class SourceTests(unittest.TestCase):
    def setUp(self):
        with open(SCRIPT, "rb") as f:
            self.src = f.read()
        self.tree = ast.parse(self.src, feature_version=(3, 9))

    def test_no_regex_and_no_dynamic_code(self):
        mods = set()
        names = set()
        for node in ast.walk(self.tree):
            if isinstance(node, ast.Import):
                mods.update(a.name.split(".")[0] for a in node.names)
            elif isinstance(node, ast.ImportFrom):
                mods.add((node.module or "").split(".")[0])
            elif isinstance(node, ast.Name):
                names.add(node.id)
            elif isinstance(node, ast.Attribute):
                names.add(node.attr)
        self.assertNotIn("re", mods)
        self.assertLessEqual(mods, {"csv", "gc", "hashlib", "io", "itertools", "json", "os", "stat", "sys", "time",
                                    "unicodedata"})
        for bad in ("eval", "exec", "compile", "__import__", "import_module", "subprocess", "socket", "urllib"):
            self.assertNotIn(bad, names)

    def test_ascii_lf_and_no_main_package(self):
        self.assertTrue(self.src.isascii())
        self.assertNotIn(b"\r", self.src)
        self.assertLessEqual(max(len(x) for x in self.src.split(b"\n")), 120)
        self.assertFalse(os.path.exists(os.path.join(os.path.dirname(SCRIPT), "__main__.py")))


class PolicyTests(unittest.TestCase):
    def test_pii_codes(self):
        self.assertEqual(K.pii_codes("Milo is ready"), set())
        self.assertEqual(K.pii_codes("a@b"), {"PII_EMAIL"})
        self.assertEqual(K.pii_codes("x\uff20y"), {"PII_EMAIL"})
        self.assertEqual(K.pii_codes("call 012-345 6789"), {"PII_NUMBER"})
        self.assertEqual(K.pii_codes("IC 900101-14-5678"), {"PII_NUMBER"})
        self.assertEqual(K.pii_codes("\uff11\uff12\uff13\uff14\uff15\uff16\uff17"), {"PII_NUMBER"})
        self.assertEqual(K.pii_codes("123456 and 7"), set())
        self.assertEqual(K.pii_codes("Since 2019 we help"), set())
        self.assertEqual(K.pii_codes("go to paws.my"), {"PII_URL"})
        self.assertEqual(K.pii_codes("Hello. World"), set())
        for s in ("http x", "HTTPS", "www.x", "javascript:x", "Data:x", "a://b"):
            self.assertEqual(K.pii_codes(s), {"PII_URL"}, s)

    def test_text_codes(self):
        self.assertEqual(K.text_codes("", 10), {"TEXT_LENGTH"})
        self.assertEqual(K.text_codes("a" * 11, 10), {"TEXT_LENGTH"})
        self.assertEqual(K.text_codes("a\u200bb", 10), {"TEXT_CHARS"})
        self.assertEqual(K.text_codes("a\u202eb", 10), {"TEXT_CHARS"})
        self.assertEqual(K.text_codes("a\tb", 10), {"TEXT_CHARS"})
        self.assertEqual(K.text_codes(" a", 10), {"TEXT_SPACING"})
        self.assertEqual(K.text_codes("a  b", 10), {"TEXT_SPACING"})
        self.assertEqual(K.text_codes("\u4e2d\u6587 & <b>", 20), set())

    def test_contrast_math(self):
        self.assertAlmostEqual(K.contrast("#000000", "#ffffff"), 21.0, places=9)
        self.assertAlmostEqual(K.contrast("#ffffff", "#ffffff"), 1.0, places=9)
        self.assertGreaterEqual(K.contrast("#767676", "#ffffff"), 4.5)
        self.assertLess(K.contrast("#777777", "#ffffff"), 4.5)
        self.assertEqual(K.contrast("#123456", "#abcdef"), K.contrast("#abcdef", "#123456"))
        self.assertTrue(K.color_ok("#0b3d2e"))
        for c in ("#0B3D2E", "#fff", "0b3d2e0", "#0b3d2g", 5, None):
            self.assertFalse(K.color_ok(c))

    def test_escape_roundtrip(self):
        s = "<script>&\"'</script> &amp;"
        e = K.esc(s)
        for ch in "<>\"'":
            self.assertNotIn(ch, e)
        self.assertTrue(K.escape_ok(e))
        self.assertEqual(K.unesc(e), s)
        self.assertFalse(K.escape_ok("a&b"))
        self.assertFalse(K.escape_ok("a&#60;"))
        self.assertFalse(K.escape_ok("a>b"))

    def test_wrap_rejoins(self):
        t = "Gentle two-year-old cat, vaccinated and litter trained."
        ls = K.wrap(t, 64, 600, "en", 9)
        self.assertGreater(len(ls), 1)
        self.assertEqual(" ".join(ls), t)
        self.assertTrue(all(K.text_width(x, 64) <= 600 for x in ls))
        z = "\u4e24\u5c81\u7684\u6e29\u67d4\u732b\u54aa\uff0c\u5df2\u63a5\u79cd\u75ab\u82d7\u3002" * 3
        zl = K.wrap(z, 40, 300, "zh", 20)
        self.assertEqual("".join(zl), z)
        self.assertFalse(any(x[0] in K._NO_LINE_START for x in zl))
        self.assertIsNone(K.wrap("a" * 100, 64, 300, "en", 3))
        self.assertIsNone(K.wrap("a b " * 100, 64, 300, "en", 3))
        self.assertIsNone(K.wrap("\u4e2d" * 1000, 40, 300, "zh", 3))


class ProfileTests(unittest.TestCase):
    def codes(self, data):
        return K.codes(K.validate_profile(data)[0])

    def test_sample_ok(self):
        f, p = K.validate_profile(pb())
        self.assertEqual(f, [])
        self.assertEqual(p["pet_name"], "Milo")

    def test_findings_sorted_and_field_named(self):
        f, p = K.validate_profile(pb(copy__en__cta="a@b", copy__bm__body="012-3456789"))
        self.assertIsNone(p)
        self.assertEqual([(x["code"], x["field"]) for x in f],
                         [("PII_EMAIL", "copy.en.cta"), ("PII_NUMBER", "copy.bm.body")])

    def test_exact_types(self):
        self.assertEqual(self.codes(pb(synthetic=1)), ["SYNTHETIC_FLAG"])
        self.assertEqual(self.codes(pb(pet_name=["Milo"])), ["SCHEMA_TYPE"])
        self.assertEqual(self.codes(pb(campaign=0)), ["SCHEMA_VALUE"])
        self.assertEqual(self.codes(b"{\"a\": 1.0e999}"), ["PROFILE_MALFORMED"])
        self.assertEqual(self.codes(b"\"x\""), ["SCHEMA_TYPE"])

    def test_lang_parity(self):
        self.assertEqual(self.codes(pb(copy__bm=K._DROP)), ["LANG_MISSING"])
        self.assertEqual(self.codes(pb(copy__ms={"headline": "a", "body": "b", "cta": "c"})), ["LANG_EXTRA"])

    def test_matrix_cases_hold_and_write_nothing(self):
        f, files = K.render_pack(pb(palette__foreground="#0c3e2f"))
        self.assertIsNone(files)
        self.assertEqual(K.codes(f), ["CONTRAST_TEXT"])


class RenderTests(unittest.TestCase):
    def test_pack_shape_and_determinism(self):
        a, b = pack(), pack()
        self.assertEqual(a, b)
        self.assertEqual(sorted(a), list(K.PACK_NAMES))
        self.assertEqual(len([n for n in a if n.endswith(".svg")]), 6)
        sums = a[K.SUMS].decode("ascii")
        self.assertTrue(sums.endswith("\n") and "\r" not in sums)
        self.assertEqual([x.split("  ")[1] for x in sums.splitlines()], sorted(n for n in a if n != K.SUMS))
        for line in sums.splitlines():
            h, n = line.split("  ")
            self.assertEqual(hashlib.sha256(a[n]).hexdigest(), h)

    def test_svg_dimensions_and_safety(self):
        files = pack(copy__en__headline="<script> x </script> & 'q'")
        for n in K.SVG_NAMES:
            s = files[n].decode("utf-8")
            lang, fmt = n[5:-4].split("_", 1)
            w, h = K.FORMAT_SIZE[fmt]
            self.assertIn('width="%d" height="%d" viewBox="0 0 %d %d"' % (w, h, w, h), s)
            low = s.lower()
            for t in ("<script", "javascript:", "<foreignobject", "<iframe", "<image", "https://", " onload"):
                self.assertNotIn(t, low)
            self.assertEqual(low.count("http://"), 1)
            self.assertIn(K.DISCLAIMER[lang][:6], s)
        self.assertIn("&lt;script&gt; x &lt;/script&gt; &amp; &apos;q&apos;", files["card_en_instagram_4x5.svg"]
                      .decode("utf-8"))

    def test_manifest_and_deck(self):
        files = pack()
        man = json.loads(files[K.MANIFEST])
        deck = json.loads(files[K.DECK])
        self.assertEqual(man["video_status"], K.MP4_HOLD)
        self.assertEqual(deck["video_status"], K.MP4_HOLD)
        self.assertEqual(man["native_review"], {"bm": K.NATIVE_REVIEW, "zh": K.NATIVE_REVIEW})
        self.assertGreaterEqual(man["contrast"]["text_on_background"], 4.5)
        self.assertGreaterEqual(man["contrast"]["cta_on_accent"], 4.5)
        self.assertEqual(sorted(deck["langs"]), sorted(K.LANGS))
        for lang in K.LANGS:
            self.assertEqual(deck["langs"][lang]["disclaimer"], K.DISCLAIMER[lang])
        self.assertTrue(files[K.MANIFEST].isascii() and files[K.DECK].isascii())

    def test_overflow_is_hold(self):
        f, files = K.render_pack(pb(copy__zh__body="\u5e7f" * 200))
        self.assertIsNone(files)
        self.assertEqual(K.codes(f), ["TEXT_OVERFLOW"])


class VerifyTests(unittest.TestCase):
    def test_go(self):
        rep = K.verify_files(pack())
        self.assertEqual(rep["status"], "SHARE_KIT_GO", rep["findings"])

    def test_tampers(self):
        files = pack()
        en = "card_en_whatsapp_1x1.svg"
        cases = (
            ("</svg>", "<script>x</script>\n</svg>", "SVG_ELEMENT"),
            ('<rect x="72"', '<rect onclick="x" x="72"', "SVG_ATTR"),
            ('class="pet">Milo<', 'class="pet">M\'ilo<', "SVG_ESCAPE"),
            ('<text x="72"', '<text x="0"', "SVG_MARGIN"),
            ('fill="#ffffff" class="body"', 'fill="#0b3d2e" class="body"', "SVG_CONTRAST"),
            ('height="1080" viewBox', 'height="1350" viewBox', "SVG_DIMENSIONS"),
        )
        for old, new, code in cases:
            got = K.codes(K.verify_files(K._svg_edit(files, en, old, new)))
            self.assertIn(code, got, old)

    def test_sums_and_listing(self):
        files = pack()
        bad = dict(files)
        bad[K.DECK] = bad[K.DECK].replace(b"Milo", b"Mila")
        self.assertIn("SUMS_MISMATCH", K.codes(K.verify_files(bad)))
        less = dict(files)
        less.pop(K.MANIFEST)
        self.assertIn("PACK_LISTING", K.codes(K.verify_files(less)))

    def test_train_ids(self):
        ids = K._synthetic_ids()
        rep = K.verify_files(pack(), ids)
        self.assertEqual(rep["train_ids"], {"checked": ids["n"], "cs": 0, "ci": 0, "nf": 0})
        leak = K.sha256(b"p3")[:9]
        rep = K.verify_files(pack(pet_name=leak.upper()), ids)
        self.assertEqual(K.codes(rep), ["TRAIN_ID_LEAK"])
        self.assertEqual((rep["train_ids"]["cs"], rep["train_ids"]["nf"]), (0, 0))
        self.assertGreater(rep["train_ids"]["ci"], 0)

    def test_id_hits_views(self):
        ids = K.build_ids(["A" * 32], ["abc123def"])
        self.assertEqual(K.id_hits("xxabc123defxx", ids), (1, 1, 0))
        self.assertEqual(K.id_hits("ABC123DEF", ids), (0, 1, 0))
        self.assertEqual(K.id_hits("\uff41bc123def", ids), (0, 0, 1))
        self.assertEqual(K.id_hits("a" * 32, ids), (0, 1, 0))
        self.assertEqual(K.id_hits("", ids), (0, 0, 0))


class CliTests(_TmpCase):
    def test_help_refused(self):
        for argv in (["--help"], ["-h"], ["redos-bench", "--help"], []):
            rc, out, err = run(argv)
            self.assertEqual((rc, out), (2, ""))
            self.assertEqual(err.count("\n"), 1)
            self.assertTrue(err.isascii() and err.startswith("error: "))

    def test_round_trip(self):
        prof = self.put("p.json", pb())
        out = self.sub("pack")
        rc, so, se = run(["render-share-kit", "--input", prof, "--out-dir", out])
        self.assertEqual((rc, se), (0, ""))
        rep = json.loads(so)
        self.assertEqual(so, K.dumps(rep) + "\n")
        self.assertEqual(rep["written"], 9)
        self.assertEqual(sorted(os.listdir(out)), list(K.PACK_NAMES))
        rc, so, se = run(["verify-share-kit", "--pack-dir", out])
        self.assertEqual(rc, 0, so)
        rc, so, se = run(["render-share-kit", "--input", prof, "--out-dir", out])
        self.assertEqual((rc, so), (2, ""))

    def test_hold_writes_nothing(self):
        prof = self.put("p.json", pb(copy__en__body="mail milo@x"))
        out = self.sub("pack")
        rc, so, _se = run(["render-share-kit", "--input", prof, "--out-dir", out])
        self.assertEqual(rc, 1)
        self.assertEqual(json.loads(so)["status"], "SHARE_KIT_HOLD")
        self.assertEqual(os.listdir(out), [])

    def test_fs_refusals(self):
        prof = self.put("p.json", pb())
        out = self.sub("pack")
        os.symlink(prof, os.path.join(self.d, "l.json"))
        os.mkfifo(os.path.join(self.d, "f.json"))
        os.link(prof, os.path.join(self.d, "h.json"))
        for rel in ("l.json", "f.json", "h.json", "P.json"):
            rc, so, _se = run(["render-share-kit", "--input", os.path.join(self.d, rel), "--out-dir", out])
            self.assertEqual((rc, so), (2, ""), rel)

    def test_verify_fs_findings(self):
        files = pack()
        d = self.sub("pack")
        for n, b in files.items():
            self.put("pack/" + n, b)
        os.unlink(os.path.join(d, K.SUMS))
        os.mkfifo(os.path.join(d, K.SUMS))
        self.assertEqual(K.codes(K.verify_pack(d)), ["FILE_UNSAFE"])
        self.assertEqual(K.codes(K.verify_pack(d + "x")), ["PACK_DIR_UNSAFE"])

    def test_train_csv_counts(self):
        p = self.put("t.csv", b"RescuerID,PetID\n" + b"a" * 32 + b",abc123def\n")
        self.assertEqual(K.load_train_ids(p, (1, 1))["n"], 2)
        with self.assertRaises(K.Refusal):
            K.load_train_ids(p)


class MatrixTests(_TmpCase):
    def test_matrix_go_and_stable(self):
        a, rc = K.simulate_matrix()
        self.assertEqual((rc, a["failed"]), (0, []))
        self.assertGreaterEqual(a["scenarios"], 60)
        b, _rc = K.simulate_matrix()
        self.assertEqual(a["digest"], b["digest"])

    def test_matrix_fs_left_empty(self):
        fs = self.sub("fs")
        a, rc = K.simulate_matrix(fs)
        self.assertEqual((rc, a["failed"]), (0, []))
        self.assertEqual(os.listdir(fs), [])
        b, _rc = K.simulate_matrix(fs)
        self.assertEqual(a["digest"], b["digest"])
        self.sub("fs/x")
        with self.assertRaises(K.Refusal):
            K.simulate_matrix(fs)

    def test_bench_probe_count(self):
        self.assertGreaterEqual(len(K._probes()), 24)


if __name__ == "__main__":
    unittest.main(verbosity=0)
