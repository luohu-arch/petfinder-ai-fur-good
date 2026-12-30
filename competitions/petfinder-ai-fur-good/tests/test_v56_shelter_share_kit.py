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


def _old_wrap_en(text, size, max_w, max_lines):
    lines, cur = [], ""
    for w in text.split(" "):
        if K.text_width(w, size) > max_w:
            return None
        cand = w if not cur else cur + " " + w
        if K.text_width(cand, size) <= max_w:
            cur = cand
            continue
        lines.append(cur)
        if len(lines) >= max_lines:
            return None
        cur = w
    if cur:
        lines.append(cur)
    return lines if len(lines) <= max_lines else None


def _ms(fn):
    best = None
    for _i in range(3):
        t0 = K.time.perf_counter()
        fn()
        t = (K.time.perf_counter() - t0) * 1000.0
        best = t if best is None else min(best, t)
    return best


INVISIBLE = ("\u034f", "\ufe0e", "\u3164", "\u2800", "\u115f", "\u1160", "\u180b", "\uffa0", "\U000e0100",
             "\u200b", "\u202e", "\ufeff", "\x07", "\x7f")


class Delta1Tests(_TmpCase):
    # I-1 ----------------------------------------------------------------------------------------------------
    def test_i1_invisible_refused_on_render(self):
        pet = K.sha256(b"p7")[:9]
        for ch in INVISIBLE:
            f, files = K.render_pack(pb(pet_name=pet[:4] + ch + pet[4:]))
            self.assertIsNone(files, repr(ch))
            self.assertIn("TEXT_CHARS", K.codes(f), repr(ch))
            self.assertEqual(K.text_codes("Mi" + ch + "lo", 10), {"TEXT_CHARS"}, repr(ch))

    def test_i1_verifier_runs_text_codes(self):
        files = pack()
        for new, code in (("Milo\x07", "TEXT_CHARS"), ("Milo\u202e", "TEXT_CHARS"), ("Mi\u200blo", "TEXT_CHARS"),
                          ("Mi\u034flo", "TEXT_CHARS"), ("Mi\ufe0elo", "TEXT_CHARS"), ("Mi\u3164lo", "TEXT_CHARS"),
                          ("Mi  lo", "TEXT_SPACING"), ("Milo\ufeff", "TEXT_CHARS")):
            rep = K.verify_files(K._forge(files, "Milo", new))
            self.assertEqual(rep["status"], "SHARE_KIT_HOLD", repr(new))
            self.assertIn(code, K.codes(rep), repr(new))
            got = set((x["code"], x["file"]) for x in rep["findings"])
            self.assertIn((code, K.DECK), got, repr(new))
            self.assertIn((code, "card_zh_whatsapp_1x1.svg"), got, repr(new))

    def test_i1_check_svg_text_chars(self):
        files = pack()
        en = "card_en_whatsapp_1x1.svg"
        for ch in ("\x07", "\u202e", "\u200b", "\u034f", "\u2800"):
            f, _r, _m = K.check_svg(en, files[en].replace(b">Milo<", (">Mi" + ch + "lo<").encode("utf-8")))
            self.assertIn("TEXT_CHARS", K.codes(f), repr(ch))

    def test_i1_invisible_split_train_id(self):
        ids = K._synthetic_ids()
        leak = K.sha256(b"p7")[:9]
        files = pack()
        for ch in ("\u200b", "\u034f", "\ufe0e", "\u3164", "\u2800", "\U000e0100", "\u180b", "\uffa0", "\x07"):
            rep = K.verify_files(K._forge(files, "Milo", leak[:4] + ch + leak[4:]), ids)
            self.assertIn("TRAIN_ID_LEAK", K.codes(rep), repr(ch))
            self.assertGreater(rep["train_ids"]["nf"], 0, repr(ch))
            self.assertEqual(K.id_hits("x" + leak[:3] + ch + leak[3:] + "x", ids)[2], 1, repr(ch))
        self.assertEqual(K.id_hits(leak.upper()[:4] + "\u200b" + leak[4:], ids), (0, 0, 1))

    # I-2 ----------------------------------------------------------------------------------------------------
    def test_i2_pii_bypasses(self):
        for s in ("\uff48\uff54\uff54\uff50\uff53\uff1a\uff0f\uff0f\uff50\uff41\uff57\uff53\uff0e\uff4d\uff59",
                  "\uff57\uff57\uff57\uff0epaws\uff0ecom", "Visit paws\uff0emy today", "Visit paws\u3002my today",
                  "Visit paws\uff61my today", "Visit shelter1.my today", "Visit pet99.com today",
                  "See rescue24.org now", "tel:999999", "sms:999", "TEL:1"):
            self.assertIn("PII_URL", K.pii_codes(s), s)
        for s in ("Call 012_345_6789 now", "Call 012,345,6789 now", "Call 012:345:6789 now", "Call 012;345;6789",
                  "\uff08012\uff09345-678", "012\uff0d345\uff0e6789", "012\uff3f345\uff3f6789",
                  "012\uff0c345\uff0c6789", "012\uff1a345\uff1a6789", "012\u3001345\u30016789"):
            self.assertIn("PII_NUMBER", K.pii_codes(s), s)
        for s in ("Milo is 2 years old.", "v5.6 demo", "\u732b\u54aa\u3002\u6b22\u8fce", "Since 2019, we help"):
            self.assertEqual(K.pii_codes(s), set(), s)
        f, files = K.render_pack(pb(copy__en__cta="Visit pet99.com today"))
        self.assertEqual((K.codes(f), files), (["PII_URL"], None))

    def test_i2_verifier_pii_view(self):
        files = pack()
        rep = K.verify_files(K._forge(files, "Milo", "pet99.com"))
        self.assertIn("PII_URL", K.codes(rep))

    # I-3 ----------------------------------------------------------------------------------------------------
    def test_i3_ufdfa_bounded(self):
        ids = K._synthetic_ids()
        t = "\ufdfa" * 21800
        self.assertEqual(len(t.translate(K._ID_MAP)), 21800)
        self.assertEqual(len(K.pii_view(t)), 21800)
        self.assertLess(_ms(lambda: K.id_hits(t, ids)), 25.0)
        self.assertLess(_ms(lambda: K.pii_codes(t * 4)), 25.0)
        self.assertLessEqual(max(len(K._id_char(chr(o))) for o in range(0x10000) if not 0xD800 <= o < 0xE000), 8)
        self.assertLessEqual(max(len(K._pii_char(chr(o))) for o in range(0x10000) if not 0xD800 <= o < 0xE000), 8)

    def test_i3_wrap_linear_and_unchanged(self):
        t = "a " * 1999 + "a"
        self.assertLess(_ms(lambda: K.wrap(t, 1, 100000, "en", 2)), 25.0)
        self.assertEqual(K.wrap(t, 1, 100000, "en", 2), [t])
        words = ["Milo", "", "a", "Supercat", "\u00e9t\u00e9", "x" * 20, "ab cd", "\u4e2d\u6587"]
        for i in range(400):
            text = " ".join(words[(i * 7 + j * 3) % len(words)] for j in range(i % 13 + 1))
            for size, mw, ml in ((32, 300, 4), (64, 600, 2), (12, 90, 9)):
                self.assertEqual(K.wrap(text, size, mw, "en", ml), _old_wrap_en(text, size, mw, ml), text)

    def test_i3_bench_probes(self):
        names = [p[0] for p in K._probes()]
        for n in ("nfkc_ufdfa_21800_id_hits", "nfkc_ufdfa_64k_svg_verify", "wrap_en_2k_words_wide"):
            self.assertIn(n, names)

    # I-4 ----------------------------------------------------------------------------------------------------
    def test_i4_rect_over_text(self):
        files = pack()
        en = "card_en_whatsapp_1x1.svg"
        rep = K.verify_files(K._svg_edit(files, en, "</svg>", "<rect x=\"72\" y=\"72\" width=\"936\" height=\"936\" "
                                                             "fill=\"#ffffff\"/>\n</svg>"))
        self.assertIn("SVG_CONTRAST", K.codes(rep))

    def test_i4_partial_rect(self):
        files = pack()
        en = "card_en_whatsapp_1x1.svg"
        x, y, s, body = K._line_of(files, en, "pet")
        r = "<rect x=\"%d\" y=\"%d\" width=\"%d\" height=\"%d\" fill=\"#ffffff\"/>" % (
            x, y - s, K.text_width(body, s) - 1, s + s // 4)
        anchor = "<text x=\"%d\" y=\"%d\"" % (x, y)
        rep = K.verify_files(K._svg_edit(files, en, anchor, r + "\n" + anchor))
        self.assertIn("SVG_CONTRAST", K.codes(rep))

    def test_i4_forbidden_words_in_text_render_and_verify(self):
        for body in ("Mention href at the shelter desk today", "See curl(1) shelter demo guide",
                     "Ask about xlink: label at front desk", "Say url( and xlink: href at desk"):
            files = pack(copy__en__body=body, copy__en__headline=body[:40])
            rep = K.verify_files(files)
            self.assertEqual(rep["status"], "SHARE_KIT_GO", (body, rep["findings"]))
        files = pack()
        en = "card_en_whatsapp_1x1.svg"
        for old, new in (("<rect x=\"72\"", "<rect href=\"x\" x=\"72\""), ("</svg>", "<use href=\"#a\"/>\n</svg>"),
                         ("<rect x=\"72\"", "<rect fill2=\"url(#a)\" x=\"72\""),
                         ("</svg>", "<a xlink:href=\"x\">x</a>\n</svg>")):
            self.assertIn("SVG_FORBIDDEN", K.codes(K.verify_files(K._svg_edit(files, en, old, new))), new)

    def test_i4_zh_closing_run(self):
        z = "\u732b" * 23 + "\uff09\u3002\u732b\u54aa"
        ls = K.wrap(z, 38, 936, "zh", 6)
        self.assertEqual("".join(ls), z)
        self.assertFalse(any(x[0] in K._NO_LINE_START for x in ls), ls)
        ls = K.wrap(z, 40, 960, "zh", 6)
        self.assertEqual("".join(ls), z)
        self.assertFalse(any(x[0] in K._NO_LINE_START for x in ls), ls)
        self.assertIsNone(K.wrap("\uff09" * 40, 40, 400, "zh", 9))
        files = pack(copy__zh__body=z)
        self.assertEqual(K.verify_files(files)["status"], "SHARE_KIT_GO")
        zh = "card_zh_instagram_4x5.svg"
        bad = K._svg_edit(K._svg_edit(files, zh, "\u732b" * 22 + "</text>", "\u732b" * 23 + "\uff09</text>"), zh,
                          ">\u732b\uff09\u3002", ">\u3002")
        self.assertIn("SVG_LINE_BREAK", K.codes(K.verify_files(bad)))

    # I-5 ----------------------------------------------------------------------------------------------------
    def test_i5_exact_types(self):
        files = pack()
        for fn in (lambda d: d.update(synthetic=1), lambda d: d.update(synthetic=1.0),
                   lambda d: d.update(item=754.0)):
            self.assertIn("DECK_MALFORMED", K.codes(K.verify_files(K._deck_edit(files, fn))))
        for fn in (lambda d: d["files"][K.DECK].update(bytes=float(d["files"][K.DECK]["bytes"])),
                   lambda d: d["cards"][0].update(width=1080.0), lambda d: d.update(item=754.0),
                   lambda d: d["native_review"].update(bm=1), lambda d: d.update(network=0.0),
                   lambda d: d.update(margin_px=72.0)):
            self.assertIn("MANIFEST_MISMATCH", K.codes(K.verify_files(K._man_edit(files, fn))))
        bw = pack(palette={"background": "#000000", "foreground": "#ffffff", "accent": "#ffffff"})
        rep = K.verify_files(K._man_edit(bw, lambda d: d.update(contrast={"text_on_background": 21,
                                                                           "cta_on_accent": 21})))
        self.assertIn("MANIFEST_MISMATCH", K.codes(rep))

    def test_i5_unrounded_manifest_contrast(self):
        self.assertLess(K.contrast("#617d6e", "#ffffff"), 4.5)
        self.assertEqual(round(K.contrast("#617d6e", "#ffffff"), 3), 4.5)

        def fn(d):
            d["palette"] = {"background": "#ffffff", "foreground": "#617d6e", "accent": "#000000"}
            d["contrast"] = K._contrast_summary(d["palette"])
        rep = K.verify_files(K._man_edit(pack(), fn))
        self.assertIn(("SVG_CONTRAST", K.MANIFEST), [(x["code"], x["file"]) for x in rep["findings"]])

    def test_i5_pack_listing_not_suppressed(self):
        files = pack()
        d = self.sub("p")
        for n, b in files.items():
            self.put("p/" + n, b)
        os.unlink(os.path.join(d, K.SUMS))
        os.symlink(os.path.join(d, K.DECK), os.path.join(d, K.SUMS))
        self.assertEqual(K.codes(K.verify_pack(d)), ["FILE_UNSAFE"])
        self.put("p/evil.exe", b"x")
        self.assertEqual(K.codes(K.verify_pack(d)), ["FILE_UNSAFE", "PACK_LISTING"])
        os.unlink(os.path.join(d, "evil.exe"))
        os.unlink(os.path.join(d, K.MANIFEST))
        self.assertEqual(K.codes(K.verify_pack(d)), ["FILE_UNSAFE", "PACK_LISTING"])

    # I-6 ----------------------------------------------------------------------------------------------------
    def test_i6_api_fail_closed(self):
        files = pack()
        en = "card_en_whatsapp_1x1.svg"
        ids = K._synthetic_ids()
        calls = (
            lambda: K.verify_files(None), lambda: K.verify_files({1: b"x", "a": b"y"}),
            lambda: K.verify_files(files, {}), lambda: K.verify_files(files, {"cs": 1}),
            lambda: K.verify_files(dict(("f%d" % i, b"") for i in range(65))),
            lambda: K.check_svg(None, files[en]), lambda: K.check_svg(en, files[en], palette="bad"),
            lambda: K.check_svg(en, files[en], palette={"background": "#0b3d2e", "foreground": []}),
            lambda: K.check_svg(en, files[en], palette={"background": "#0b3d2e", "foreground": "#ffffff",
                                                        "accent": "#FFD166"}),
            lambda: K.contrast("nothex", "#ffffff"), lambda: K.luminance(None), lambda: K.luminance("#ABCDEF"),
            lambda: K.pii_codes(None), lambda: K.pii_codes(b"x"), lambda: K.text_codes(123, 10),
            lambda: K.text_codes("a", None), lambda: K.text_codes("a", -1), lambda: K.text_codes("a", True),
            lambda: K.wrap(None, 1, 1, "en", 1), lambda: K.wrap("abc", 0, 100, "en", 1),
            lambda: K.wrap("abc", 1, 0, "en", 1), lambda: K.wrap("abc", 1, 100, "en", 0),
            lambda: K.wrap("abc", 1, 100, "fr", 1), lambda: K.wrap("abc", True, 100, "en", 1),
            lambda: K.wrap("abc", 1.0, 100, "en", 1), lambda: K.id_hits(None, ids),
            lambda: K.id_hits("abc", {}), lambda: K.id_hits("abc", None), lambda: K.esc(None),
            lambda: K.esc(5), lambda: K.escape_ok(None),
        )
        for i, c in enumerate(calls):
            with self.assertRaises(K.Refusal, msg=str(i)):
                c()
        self.assertEqual(K.check_svg(en, files[en], dict(K.sample_profile()["palette"]))[0], [])

    # N-1 / N-2 ----------------------------------------------------------------------------------------------
    def test_n1_docs_width_and_counts(self):
        doc = os.path.join(os.path.dirname(HERE), "docs", "v56_shelter_share_kit.md")
        with open(doc, "rb") as f:
            text = f.read()
        self.assertTrue(text.isascii())
        self.assertLessEqual(max(len(x) for x in text.split(b"\n")), 120)
        pure, _rc = K.simulate_matrix()
        full, _rc = K.simulate_matrix(self.sub("fs"))
        n_fs = full["scenarios"] - pure["scenarios"]
        flat = b" ".join(text.split())
        self.assertIn(b"%d pure scenarios (+%d file-system" % (pure["scenarios"], n_fs), flat)
        self.assertIn(b"%d dual-GC timing probes" % len(K._probes()), flat)
        self.assertIn(b"rc=2", flat)
        self.assertIn(b"_listing_has", flat)


COMBINING = ("\u0307", "\u0301", "\u20dd")
D2_URLS = ("Visit paws\u0307.my today", "Visit paws.\u0307my today", "Ring te\u0307l:9999", "Msg whatsapp:milo",
           "MSG WHATSAPP:MILO")
D2_NUMBERS = ("Call 012\u0307345\u03076789", "Call 012\u2212345\u22126789", "Call 012\u2015345\u20156789")


class Delta2Tests(_TmpCase):
    # D1-I-1 -------------------------------------------------------------------------------------------------
    def test_d1_i1_tables(self):
        self.assertIn("\U0001d159", K._INVISIBLE)
        self.assertTrue({"\u2212", "\u2015"} <= K._NUM_SEP)
        self.assertIn("whatsapp:", K._URL_TOKENS)
        for ch in COMBINING + ("\u0300", "\u20de"):
            self.assertEqual((K._pii_char(ch), K._id_char(ch)), ("", ""), repr(ch))
        self.assertEqual(K.pii_view("paws\u0307.my"), "paws.my")
        self.assertEqual(K.text_codes("Mi\U0001d159lo", 10), {"TEXT_CHARS"})

    def test_d1_i1_pii_end_to_end(self):
        for s in D2_URLS:
            self.assertIn("PII_URL", K.pii_codes(s), repr(s))
            f, files = K.render_pack(pb(copy__en__cta=s))
            self.assertEqual((K.codes(f), files), (["PII_URL"], None), repr(s))
        for s in D2_NUMBERS:
            self.assertIn("PII_NUMBER", K.pii_codes(s), repr(s))
            f, files = K.render_pack(pb(copy__en__cta=s))
            self.assertEqual((K.codes(f), files), (["PII_NUMBER"], None), repr(s))
        files = pack()
        for new, code in (("paws\u0307.my", "PII_URL"), ("paws.\u0307my", "PII_URL"), ("te\u0307l:9999", "PII_URL"),
                          ("whatsapp:milo", "PII_URL"), ("012\u0307345\u03076789", "PII_NUMBER"),
                          ("012\u2212345\u22126789", "PII_NUMBER"), ("012\u2015345\u20156789", "PII_NUMBER")):
            rep = K.verify_files(K._forge(files, "Milo", new))
            self.assertEqual(rep["status"], "SHARE_KIT_HOLD", repr(new))
            self.assertIn(code, K.codes(rep), repr(new))
        # Accented user text keeps rendering and verifying GO: marks are dropped from the scan views only.
        f, ok = K.render_pack(pb(copy__en__cta="Caf\u00e9 cre\u0300me at the desk"))
        self.assertEqual(f, [])
        self.assertEqual(K.verify_files(ok, K._synthetic_ids())["status"], "SHARE_KIT_GO")

    def test_d1_i1_combining_split_train_id(self):
        ids = K._synthetic_ids()
        leak = K.sha256(b"p7")[:9]
        rsc = K.sha256(b"r3")[:32]
        for ch in COMBINING:
            f, files = K.render_pack(pb(pet_name=leak[:4] + ch + leak[4:]))
            self.assertEqual(f, [], repr(ch))
            rep = K.verify_files(files, ids)
            self.assertEqual(rep["status"], "SHARE_KIT_HOLD", repr(ch))
            self.assertIn("TRAIN_ID_LEAK", K.codes(rep), repr(ch))
            self.assertGreater(rep["train_ids"]["nf"], 0, repr(ch))
            self.assertEqual(K.id_hits("x" + leak[:3] + ch + leak[3:] + "x", ids), (0, 0, 1), repr(ch))
            self.assertEqual(K.id_hits(rsc[:10] + ch + rsc[10:], ids), (0, 0, 1), repr(ch))
        f, files = K.render_pack(pb(pet_name=leak[:4] + "\U0001d159" + leak[4:]))
        self.assertIn("TEXT_CHARS", K.codes(f))
        rep = K.verify_files(K._forge(pack(), "Milo", leak[:4] + "\U0001d159" + leak[4:]), ids)
        self.assertIn("TRAIN_ID_LEAK", K.codes(rep))
        self.assertIn("TEXT_CHARS", K.codes(rep))
        self.assertEqual(K.id_hits(leak[:4] + "\U0001d159" + leak[4:], ids), (0, 0, 1))

    # D1-I-2 -------------------------------------------------------------------------------------------------
    def _zh_bad(self):
        z = "\u732b" * 23 + "\uff09\u3002\u732b\u54aa"
        files = pack(copy__zh__body=z)
        zh = "card_zh_instagram_4x5.svg"
        bad = K._svg_edit(K._svg_edit(files, zh, "\u732b" * 22 + "</text>", "\u732b" * 23 + "\uff09</text>"), zh,
                          ">\u732b\uff09\u3002", ">\u3002")
        return bad, zh

    def test_d1_i2_rect_between_lines(self):
        bad, zh = self._zh_bad()
        second = "<text x=\"72\" y=\"526\""
        r = "<rect x=\"72\" y=\"72\" width=\"1\" height=\"1\" fill=\"#ffd166\"/>"
        rep = K.verify_files(K._svg_edit(bad, zh, second, r + "\n" + second))
        self.assertEqual(K.codes(rep), ["SVG_LINE_BREAK"])

    def test_d1_i2_reordered_text(self):
        bad, zh = self._zh_bad()
        lines = bad[zh].decode("utf-8").split("\n")
        pet = [i for i, x in enumerate(lines) if x.endswith("class=\"pet\">Milo</text>")][0]
        b2 = [i for i, x in enumerate(lines) if x.startswith("<text x=\"72\" y=\"526\"")][0]
        moved = lines[:pet] + lines[pet + 1:b2] + [lines[pet]] + lines[b2:]
        rep = K.verify_files(K._reseal(dict(bad, **{zh: "\n".join(moved).encode("utf-8")})))
        self.assertEqual(K.codes(rep), ["SVG_LINE_BREAK"])
        f, _r, _m = K.check_svg(zh, K._reseal(dict(bad, **{zh: "\n".join(moved).encode("utf-8")}))[zh])
        self.assertEqual(K.codes(f), ["SVG_LINE_BREAK"])

    # D1-I-3 -------------------------------------------------------------------------------------------------
    def test_d1_i3_forged_ids_refused_fast(self):
        leak = K.sha256(b"p7")[:9]
        forged = K._forged_ids()
        self.assertEqual(len(forged), 9)
        files = pack()
        for i, bad in enumerate(forged):
            self.assertFalse(K.ids_ok(bad), str(i))
            with self.assertRaises(K.Refusal, msg=str(i)):
                K.id_hits(leak, bad)
            with self.assertRaises(K.Refusal, msg=str(i)):
                K.verify_files(files, bad)
            self.assertLess(_ms(lambda: K._swallow(K.id_hits, "abc", bad)), 0.1, str(i))
        self.assertTrue(K.ids_ok(K._synthetic_ids()))
        self.assertTrue(K.ids_ok(K.build_ids([], [])))
        self.assertTrue(K.ids_ok(K.build_ids(["A" * 32], ["abc123def"])))

    # D1-N-1 -------------------------------------------------------------------------------------------------
    def test_d1_n1_helpers_refuse(self):
        class MyStr(str):
            pass
        calls = (
            lambda: K.pii_view(None), lambda: K.pii_view(b"x"), lambda: K.pii_view(MyStr("x")),
            lambda: K.chars_spacing_codes(None), lambda: K.chars_spacing_codes(5),
            lambda: K.text_width(None, 12), lambda: K.text_width("a", 1.0), lambda: K.text_width("a", True),
            lambda: K.text_width("a", -1), lambda: K.unesc(None), lambda: K.unesc(b"&amp;"),
            lambda: K.build_ids(None, []), lambda: K.build_ids([], None), lambda: K.build_ids([1], []),
            lambda: K.build_ids([""], []), lambda: K.build_ids("abc", []), lambda: K.build_ids({"a": 1}, []),
        )
        for i, c in enumerate(calls):
            with self.assertRaises(K.Refusal, msg=str(i)):
                c()
        self.assertEqual(K.text_width("ab", 100), 144)
        self.assertEqual(K.unesc("&lt;&amp;"), "<&")

    def test_d1_n1_verify_pack_ids_first(self):
        d = self.sub("p")
        for n, b in pack().items():
            self.put("p/" + n, b)
        for target in ("/nonexistent/i754/p", d):
            for bad in ({}, {"cs": 1}, K._forged_ids()[1]):
                with self.assertRaises(K.Refusal):
                    K.verify_pack(target, bad)
        self.assertEqual(K.verify_pack(d, K._synthetic_ids())["status"], "SHARE_KIT_GO")

    # D1-N-2 -------------------------------------------------------------------------------------------------
    def test_d1_n2_line_cap_before_markup_view(self):
        data = b"\n" * 65530 + b"href\n"
        en = "card_en_whatsapp_1x1.svg"
        f, _r, _m = K.check_svg(en, data)
        self.assertEqual(K.codes(f), ["SVG_FORBIDDEN", "SVG_SYNTAX"])
        self.assertLess(_ms(lambda: K.check_svg(en, data)), 1.0)

    # matrix / bench / docs ----------------------------------------------------------------------------------
    def test_d2_matrix_bench_docs(self):
        names = [r[0] for r in K._pure_scenarios()]
        for n in ("pii_combining_dot_before_dot", "pii_whatsapp", "pii_number_minus_sign", "go_text_accented",
                  "train_leak_combining_u0307", "train_leak_invisible_null_notehead",
                  "tamper_zh_line_start_rect_between", "tamper_zh_line_start_reordered", "ids_forged_refused",
                  "helpers_refuse_non_str", "verify_pack_ids_first", "svg_65k_newlines_href"):
            self.assertIn(n, names)
        probes = [p[0] for p in K._probes()]
        for n in ("markup_view_65k_newlines_href", "pii_64k_combining_flood", "id_hits_64k_combining_flood",
                  "ids_ok_forged_pf_minus_500000"):
            self.assertIn(n, probes)
        doc = os.path.join(os.path.dirname(HERE), "docs", "v56_shelter_share_kit.md")
        with open(doc, "rb") as f:
            flat = b" ".join(f.read().split())
        for word in (b"Delta2Tests", b"U+1D159", b"whatsapp:", b"`Mn`/`Me`", b"ids_ok"):
            self.assertIn(word, flat)


if __name__ == "__main__":
    unittest.main(verbosity=0)
