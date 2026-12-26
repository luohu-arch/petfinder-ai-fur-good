"""Offline tests for src/v53_adoption_card.py and scripts/v53_adoption_card.py (stdlib only, 0 network)."""

import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

COMP = Path(__file__).resolve().parent.parent
SCRIPT = COMP / "scripts" / "v53_adoption_card.py"
FIXTURE = COMP / "tests" / "fixtures" / "v53_card_parity.json"


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


C = _load("t_v53_adoption_card", COMP / "src" / "v53_adoption_card.py")
ENV = dict(os.environ, PYTHONDONTWRITEBYTECODE="1", PYTHONIOENCODING="utf-8")
ENV.pop("PYTHONWARNINGS", None)
BASE = dict(C.PARITY_LISTINGS[0])


class TestDefaultOff(unittest.TestCase):
    def test_flags_and_refusals(self):
        self.assertEqual(C.DEFAULT_FLAGS, {"adoption_card": False, "photo_enhance": False})
        for enabled in (False, None, 1, "true"):
            with self.assertRaises(C.FeatureDisabled):
                C.build_card_spec(dict(BASE), "en", "wa_status", enabled=enabled)
            with self.assertRaises(C.FeatureDisabled):
                C.enhance_preview(4, 4, C.synthetic_image(4, 4, 1), "ig_square", enabled=enabled)

    def test_cli_needs_enable(self):
        tmp = Path(tempfile.mkdtemp(prefix="v53c-"))
        try:
            lf = tmp / "l.json"
            lf.write_text(json.dumps(BASE))
            p = subprocess.run([sys.executable, "-B", str(SCRIPT), "card", "--listing", str(lf)],
                               capture_output=True, text=True, env=ENV, timeout=60)
            self.assertEqual(p.returncode, 3)
            self.assertNotIn("Traceback", p.stderr)
        finally:
            shutil.rmtree(tmp)


class TestParity(unittest.TestCase):
    def test_fixture_is_current(self):
        want = json.loads(FIXTURE.read_text(encoding="utf-8"))
        got = json.loads(json.dumps(C.parity_fixture()))
        self.assertEqual(got, want)

    def test_amounts_match_v51_tier_rules(self):
        js = (COMP / "web" / "v51" / "urgent_rescue_tier.js").read_text(encoding="utf-8")
        v51 = sorted(int(x) for x in re.findall(r'\["[a-z_]{1,40}", ([0-9]{1,7})\]', js))
        v53 = sorted(a for _, _, _, items in C.TIER_RULES for _, a in items)
        self.assertEqual(v53, v51)


class TestCard(unittest.TestCase):
    def spec(self, lang="en", fmt="wa_status", **kw):
        return C.build_card_spec(dict(BASE, **kw), lang, fmt, enabled=True)

    def test_every_format_and_language_fits(self):
        for listing in C.PARITY_LISTINGS:
            for lang in C.LANGS:
                for fmt in C.FORMATS:
                    s = C.build_card_spec(dict(listing), lang, fmt, enabled=True)
                    self.assertLessEqual(s["bottom"], s["height"] - C.MARGIN)
                    self.assertGreaterEqual(s["photo"]["h"], C.PHOTO_MIN)
                    for b in s["blocks"]:
                        for ln in b["lines"]:
                            self.assertLessEqual(ln["w"], s["width"] - 2 * C.MARGIN)

    def test_string_tables_complete(self):
        for lang in ("ms", "zh"):
            self.assertEqual(set(C.STR[lang]), set(C.STR["en"]))
            same = [k for k in C.STR["en"] if C.STR[lang][k] == C.STR["en"][k] and "{" not in C.STR["en"][k]]
            self.assertEqual(same, [], lang)
        for code, names in C.STATES.items():
            self.assertEqual(len(names), 3)

    def test_campaign_rules(self):
        self.assertEqual(self.spec(risk_band="R0")["campaign"]["items"], [])
        self.assertEqual(self.spec(risk_band="R1")["campaign"]["total_sen"], 15000)
        self.assertEqual(self.spec(risk_band="R2", sterilised=False)["campaign"]["tier"], "spay_neuter")
        self.assertEqual(self.spec(risk_band="R2", sterilised=True, vaccinated=False)["campaign"]["total_sen"], 15000)
        self.assertEqual(self.spec(risk_band="R2", sterilised=True, vaccinated=True)["campaign"]["tier"], "food")
        self.assertEqual(self.spec(risk_band="R3")["campaign"]["total_sen"], 50000)
        s = self.spec(risk_band="R3")
        self.assertTrue(s["campaign"]["simulated"] and s["campaign"]["illustrative"])
        self.assertEqual(s["campaign"]["payment_fields"], 0)

    def test_disclaimer_and_watermark_in_every_language(self):
        for lang, word in (("en", "Simulated"), ("ms", "simulasi"), ("zh", "模拟")):
            s = self.spec(lang)
            self.assertIn(word, s["share_text"])
            self.assertIn(s["watermark"], s["share_text"])
            self.assertIsNone(re.search(r"https?://|www\.|wa\.me|[0-9a-f]{9}", s["share_text"], re.I))

    def test_age_text(self):
        self.assertIn("1 month", self.spec(age_months=1)["blocks"][2]["text"])
        self.assertIn("11 months", self.spec(age_months=11)["blocks"][2]["text"])
        self.assertIn("1 year", self.spec(age_months=23)["blocks"][2]["text"])
        self.assertIn("2岁", self.spec("zh", age_months=24)["blocks"][2]["text"])

    def test_listing_refusals(self):
        bad = [dict(BASE, PetID="x"), dict(BASE, age_months=True), dict(BASE, age_months=301),
               dict(BASE, age_months=1.0), dict(BASE, vaccinated=1), dict(BASE, state=1), dict(BASE, state=True),
               dict(BASE, risk_band="R4"), dict(BASE, species="bird"), dict(BASE, gender="x"),
               dict(BASE, nickname="abcdefabc"), dict(BASE, nickname="Bo1"), dict(BASE, nickname=""),
               dict(BASE, nickname="a" * 25), dict(BASE, nickname=" Bo"), dict(BASE, nickname="a\u202eb"),
               dict(BASE, nickname="a  b"), dict(BASE, nickname="\uff41\uff42\uff43\uff44\uff45\uff46\uff41\uff42\uff43"),
               {k: v for k, v in BASE.items() if k != "state"}, [], "x"]
        for listing in bad:
            with self.assertRaises(C.CardError, msg=repr(listing)[:60]):
                C.build_card_spec(listing, "en", "wa_status", enabled=True)
        for lang, fmt in (("fr", "wa_status"), ("en", "tiktok")):
            with self.assertRaises(C.CardError):
                C.build_card_spec(dict(BASE), lang, fmt, enabled=True)

    def test_rm_label(self):
        self.assertEqual(C.rm_label(0), "RM 0.00")
        self.assertEqual(C.rm_label(15005), "RM 150.05")
        for bad in (-1, 1.5, True, "1"):
            with self.assertRaises(C.CardError):
                C.rm_label(bad)

    def test_wrap(self):
        self.assertEqual(C.wrap_text("", 30, 100, 2), [])
        lines = C.wrap_text("word " * 40, 30, 300, 3)
        self.assertEqual(len(lines), 3)
        self.assertTrue(lines[-1].endswith(C.ELLIPSIS))
        for ln in lines:
            self.assertLessEqual(C.text_width(ln, 30), 300)


class TestEnhance(unittest.TestCase):
    def test_dark_image_brightens_and_lut_is_monotonic(self):
        img = C.synthetic_image(120, 90, 5)
        r = C.enhance_preview(120, 90, img, "ig_portrait", enabled=True)
        lut = r["lut"]
        self.assertEqual(len(lut), 256)
        self.assertTrue(all(a <= b for a, b in zip(lut, lut[1:])))
        self.assertTrue(0.67 <= r["params"]["gamma"] <= 1.5)
        self.assertLessEqual(r["params"]["gain"], 2.5)
        self.assertGreater(r["mean_after_approx"], r["params"]["mean_before"])
        crop = r["crop"]
        self.assertLessEqual(abs(crop["w"] * 5 - crop["h"] * 4), 5)
        self.assertTrue(0 <= crop["x"] <= 120 - crop["w"] and 0 <= crop["y"] <= 90 - crop["h"])
        self.assertEqual(r["ledger"]["gpu_hours"], 0)
        self.assertEqual(r["ledger"]["network_requests"], 0)
        self.assertEqual(r["ledger"]["usd"], 0)
        out = C.apply_lut(img, lut)
        self.assertEqual(out[3::4], img[3::4])

    def test_uniform_and_tiny_images(self):
        flat = bytearray(b"\x80\x80\x80\xff" * 100)
        r = C.enhance_preview(10, 10, flat, "ig_square", enabled=True)
        self.assertEqual(r["centroid"], {"x": 5, "y": 5})
        self.assertEqual(r["params"]["hi"] - r["params"]["lo"], 102)
        r = C.enhance_preview(1, 1, bytearray(b"\x00\x00\x00\xff"), "wa_status", enabled=True)
        self.assertEqual(r["crop"]["h"], 1)

    def test_crop_aspects(self):
        for target, (aw, ah) in (("ig_square", (1, 1)), ("ig_portrait", (4, 5)), ("wa_status", (9, 16))):
            r = C.enhance_preview(300, 200, C.synthetic_image(300, 200, 2), target, enabled=True)
            c = r["crop"]
            self.assertLessEqual(abs(c["w"] * ah - c["h"] * aw), max(aw, ah))
            self.assertEqual(c["aspect"], "%d:%d" % (aw, ah))

    def test_refusals(self):
        for w, h, data in ((0, 1, b""), (2, 2, b"\x00" * 15), (True, 1, b"\x00" * 4), (9000, 1, b"\x00" * 36000)):
            with self.assertRaises(C.CardError):
                C.enhance_preview(w, h, bytearray(data), "ig_square", enabled=True)
        with self.assertRaises(C.CardError):
            C.enhance_preview(2001, 2001, bytearray(2001 * 2001 * 4), "ig_square", enabled=True)
        with self.assertRaises(C.CardError):
            C.enhance_preview(1, 1, bytearray(4), "tiktok", enabled=True)


class TestCli(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="v53cli-"))

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def cli(self, *args):
        p = subprocess.run([sys.executable, "-B", str(SCRIPT)] + list(args), capture_output=True, text=True,
                           env=ENV, timeout=120)
        self.assertNotIn("Traceback", p.stderr)
        return p.returncode, p.stdout, p.stderr

    def test_card_and_enhance(self):
        lf = self.tmp / "l.json"
        lf.write_text(json.dumps(BASE))
        code, out, _ = self.cli("card", "--enable", "--listing", str(lf), "--lang", "ms", "--format", "ig_square")
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)["lang"], "ms")
        img = C.synthetic_image(40, 30, 3)
        rgb = bytearray(40 * 30 * 3)
        rgb[0::3], rgb[1::3], rgb[2::3] = img[0::4], img[1::4], img[2::4]
        ppm = self.tmp / "p.ppm"
        ppm.write_bytes(b"P6\n40 30\n255\n" + bytes(rgb))
        out_ppm = self.tmp / "o.ppm"
        code, out, _ = self.cli("enhance", "--enable", "--ppm", str(ppm), "--out-ppm", str(out_ppm))
        self.assertEqual(code, 0)
        rep = json.loads(out)
        self.assertEqual(rep, json.loads(json.dumps(C.enhance_preview(40, 30, img, "ig_portrait", enabled=True))))
        body = out_ppm.read_bytes()
        self.assertTrue(body.startswith(b"P6\n40 30\n255\n"))
        self.assertEqual(body[13], rep["lut"][rgb[0]])

    def test_refusals(self):
        lf = self.tmp / "l.json"
        lf.write_text(json.dumps(dict(BASE, nickname="abcdef123")))
        self.assertEqual(self.cli("card", "--enable", "--listing", str(lf))[0], 1)
        dup = self.tmp / "d.json"
        dup.write_text('{"species": "cat", "species": "dog"}')
        self.assertEqual(self.cli("card", "--enable", "--listing", str(dup))[0], 2)
        bad_ppm = self.tmp / "b.ppm"
        bad_ppm.write_bytes(b"P6\n# c\n2 2\n255\n" + b"\x00" * 12)
        self.assertEqual(self.cli("enhance", "--enable", "--ppm", str(bad_ppm))[0], 1)
        short = self.tmp / "s.ppm"
        short.write_bytes(b"P6\n2 2\n255\n" + b"\x00" * 11)
        self.assertEqual(self.cli("enhance", "--enable", "--ppm", str(short))[0], 1)
        for args in (["card", "--enable", "--enable", "--listing", str(lf)],
                     ["card", "--en", "--listing", str(lf)],
                     ["card", "--enable", "--listing", str(self.tmp / "missing.json")],
                     ["card", "--enable", "--listing", str(self.tmp) + "/../l.json"],
                     ["card", "--enable", "--listing", str(lf) + "\u200b"],
                     ["card", "--enable", "--listing", str(lf), "--out", str(lf)],
                     ["enhance", "--enable", "--ppm", str(short), "--out", str(self.tmp / "x"),
                      "--out-ppm", str(self.tmp / "x")],
                     ["parity-fixture"], []):
            code, _, err = self.cli(*args)
            self.assertEqual(code, 2, (args, err))

    def test_i4_alias_outputs_refused_without_files(self):
        """Item 464 I-4: /tmp vs /private/tmp style aliases of one destination are refused before any write."""
        alias = Path(os.path.realpath(self.tmp))
        self.assertNotEqual(str(alias), str(self.tmp))
        img = C.synthetic_image(4, 4, 1)
        rgb = bytearray(4 * 4 * 3)
        rgb[0::3], rgb[1::3], rgb[2::3] = img[0::4], img[1::4], img[2::4]
        ppm = self.tmp / "p.ppm"
        ppm.write_bytes(b"P6\n4 4\n255\n" + bytes(rgb))
        code, _, err = self.cli("enhance", "--enable", "--ppm", str(ppm), "--out", str(self.tmp / "x"),
                                "--out-ppm", str(alias / "x"))
        self.assertEqual(code, 2, err)
        self.assertEqual(sorted(p.name for p in self.tmp.iterdir()), ["p.ppm"])
        mod = _load("t_v53_cli_orphan", SCRIPT)

        def boom(obj):
            raise mod.gio.Unsafe("simulated report failure")

        mod._dump = boom
        import contextlib
        import io
        with contextlib.redirect_stderr(io.StringIO()):
            code = mod.main(["enhance", "--enable", "--ppm", str(ppm), "--out-ppm", str(self.tmp / "o.ppm")])
        self.assertEqual(code, 2)
        self.assertEqual(sorted(p.name for p in self.tmp.iterdir()), ["p.ppm"])


class TestDelta1(unittest.TestCase):
    def test_i5_fullwidth_hex_nickname_refused_as_id(self):
        for nick in ("\uff41\uff42\uff43\uff44\uff45\uff46\uff41\uff42\uff43", "\uff21\uff22\uff23\uff24\uff25\uff26\uff21\uff22\uff23"):
            with self.assertRaises(C.CardError) as cm:
                C.build_card_spec(dict(BASE, nickname=nick), "en", "wa_status", enabled=True)
            self.assertIn("ID", str(cm.exception))


if __name__ == "__main__":
    unittest.main()
