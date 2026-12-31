"""Item 847 W-PF58-IMPACT unit tests (stdlib unittest, offline, synthetic data only).

Run:  python3 -I -B -W error test_pf58_impact.py
"""

import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import shelter_triage_uncertainty_calibrator as cal  # noqa: E402
import trilingual_shelter_poster_gen as gen  # noqa: E402

GEN = os.path.join(HERE, "trilingual_shelter_poster_gen.py")
CAL = os.path.join(HERE, "shelter_triage_uncertainty_calibrator.py")
NS = "{http://www.w3.org/2000/svg}"
XSS_NAME = "<script>alert(1)</script>"
XSS_ZONE = "\"><svg onload=alert('x')>&amp;"


def _run(args):
    return subprocess.run([sys.executable, "-I", "-B"] + args, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                          cwd=HERE, check=False)


def _profile(**kw):
    p = dict(gen.DEMO_PROFILES[0])
    p.update(kw)
    return p


def _tree_digest(path):
    h = hashlib.sha256()
    for name in sorted(os.listdir(path)):
        with open(os.path.join(path, name), "rb") as fh:
            h.update(name.encode("ascii") + b"\0" + fh.read() + b"\0")
    return h.hexdigest()


class PosterRenderTests(unittest.TestCase):
    def test_nine_lang_format_svg_and_html(self):
        seen = 0
        for p in gen.validate_batch(gen.DEMO_PROFILES):
            for lang in gen.LANG_ORDER:
                for fmt in gen.FORMAT_ORDER:
                    w, h = gen.FORMATS[fmt]
                    svg = gen.render_svg(p, lang, fmt)
                    root = ET.fromstring(svg.encode("utf-8"))
                    self.assertEqual(root.tag, NS + "svg")
                    self.assertEqual((root.get("width"), root.get("height")), (str(w), str(h)))
                    texts = "".join(el.text or "" for el in root.iter(NS + "text"))
                    self.assertIn(gen.TEXT[lang]["title_" + p["mode"]], texts)
                    self.assertIn(gen.TEXT[lang]["qr"], texts)
                    self.assertIn("%d-%d" % (p["days_lo"], p["days_hi"]), texts)
                    page = gen.render_html(p, lang, fmt)
                    self.assertTrue(page.startswith("<!DOCTYPE html>\n"))
                    self.assertIn('<html lang="%s">' % gen.HTML_LANG[lang], page)
                    frag = page[page.index("<svg "):page.index("</svg>") + len("</svg>")]
                    self.assertEqual(ET.fromstring(frag.encode("utf-8")).get("width"), str(w))
                    seen += 1
        self.assertEqual(seen, 27)

    def test_bm_and_zh_text_is_real_utf8(self):
        p = gen.validate_profile(gen.DEMO_PROFILES[0])
        zh = gen.render_svg(p, "zh", "xiaohongshu").encode("utf-8")
        self.assertIn("\u9886\u517b".encode("utf-8"), zh)
        bm = gen.render_svg(p, "bm", "whatsapp")
        self.assertIn("Ambil Saya Pulang", bm)
        self.assertIn("hari", bm)

    def test_xss_payload_is_escaped(self):
        p = gen.validate_profile(_profile(name=XSS_NAME, zone=XSS_ZONE))
        for lang in gen.LANG_ORDER:
            for fmt in gen.FORMAT_ORDER:
                for out in (gen.render_svg(p, lang, fmt), gen.render_html(p, lang, fmt)):
                    self.assertNotIn("<script", out)
                    self.assertNotIn("<svg onload", out)
                    self.assertNotIn("'x'", out)
                    self.assertIn("&lt;script&gt;alert(1)&lt;/script&gt;", out)
                    self.assertIn("&quot;&gt;&lt;svg onload=alert(&#39;x&#39;)&gt;&amp;amp;", out)
                ET.fromstring(gen.render_svg(p, lang, "whatsapp").encode("utf-8"))

    def test_long_text_shrinks_font_not_overflow(self):
        p = gen.validate_profile(_profile(zone="Z" * 64))
        root = ET.fromstring(gen.render_svg(p, "en", "whatsapp").encode("utf-8"))
        zone = [el for el in root.iter(NS + "text") if (el.text or "").startswith("Shelter zone")][0]
        self.assertLess(int(zone.get("font-size")), 30)
        self.assertGreaterEqual(int(zone.get("font-size")), 10)

    def test_escape_function(self):
        self.assertEqual(gen.esc("<a href=\"x\">'&'</a>"),
                         "&lt;a href=&quot;x&quot;&gt;&#39;&amp;&#39;&lt;/a&gt;")

    def test_zero_external_urls_or_assets(self):
        p = gen.validate_profile(gen.DEMO_PROFILES[1])
        for lang in gen.LANG_ORDER:
            for fmt in gen.FORMAT_ORDER:
                for out in (gen.render_svg(p, lang, fmt), gen.render_html(p, lang, fmt)):
                    rest = out.replace('xmlns="' + gen.SVG_NS + '"', "")
                    self.assertIsNone(re.search(r"(?i)(https?:|//[a-z0-9]|www\.|url\(|src=|href=|<img|<link"
                                                r"|<script|font-face|" + chr(64) + "import)", rest), lang + fmt)
                    self.assertEqual(out.count("http://"), 1)

    def test_validation_refusals(self):
        bad = [
            _profile(id="ABC-1"),
            _profile(name="see https://example.invalid"),
            _profile(name="www.example"),
            _profile(zone="a" + chr(64) + "b.example"),
            _profile(name="call 012-345 6789"),
            _profile(species="rabbit"),
            _profile(days_lo=50, days_hi=10),
            _profile(coverage=95),
            _profile(vaccinated="yes"),
            _profile(name="tab\there"),
            _profile(name="x" * 65),
            dict(gen.DEMO_PROFILES[0], extra=1),
        ]
        for p in bad:
            with self.assertRaises(gen.Refused):
                gen.validate_batch([p])
        with self.assertRaises(gen.Refused):
            gen.validate_batch([gen.DEMO_PROFILES[0], gen.DEMO_PROFILES[0]])
        with self.assertRaises(gen.Refused):
            gen.validate_batch([])


class PosterCliTests(unittest.TestCase):
    def test_demo_cli_twice_byte_identical(self):
        with tempfile.TemporaryDirectory() as td:
            a, b = os.path.join(td, "a"), os.path.join(td, "b")
            r1 = _run([GEN, "--demo", "--out-dir", a])
            r2 = _run([GEN, "--demo", "--out-dir", b])
            self.assertEqual((r1.returncode, r2.returncode), (0, 0), r1.stderr)
            self.assertEqual(r1.stdout, r2.stdout)
            self.assertEqual(len(os.listdir(a)), 3 * 9 * 2 + 1)
            self.assertEqual(_tree_digest(a), _tree_digest(b))
            with open(os.path.join(a, "manifest.json"), "rb") as fh:
                man = json.loads(fh.read().decode("ascii"))
            self.assertTrue(man["synthetic_only"])
            self.assertTrue(all(re.match(r"^SYN-MY-[0-9]{4}$", i) for i in man["profiles"]))

    def test_batch_subset_cli(self):
        with tempfile.TemporaryDirectory() as td:
            src = os.path.join(td, "batch.json")
            with open(src, "w", encoding="utf-8") as fh:
                json.dump({"profiles": [_profile(name=XSS_NAME)]}, fh)
            out = os.path.join(td, "o")
            r = _run([GEN, "--batch-json", src, "--out-dir", out, "--formats", "instagram", "--langs", "zh,bm"])
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertEqual(sorted(os.listdir(out)), sorted(
                ["manifest.json"] + ["SYN-MY-0001_%s_instagram.%s" % (lg, ext)
                                     for lg in ("bm", "zh") for ext in ("svg", "html")]))

    def test_cli_rc2(self):
        with tempfile.TemporaryDirectory() as td:
            bad = os.path.join(td, "bad.json")
            with open(bad, "w", encoding="utf-8") as fh:
                fh.write("{not json")
            url = os.path.join(td, "url.json")
            with open(url, "w", encoding="utf-8") as fh:
                json.dump([_profile(zone="http://x.invalid")], fh)
            out = os.path.join(td, "o")
            for args in ([GEN, "--batch-json", bad, "--out-dir", out],
                         [GEN, "--batch-json", url, "--out-dir", out],
                         [GEN, "--batch-json", os.path.join(td, "missing.json"), "--out-dir", out],
                         [GEN, "--demo", "--out-dir", out, "--formats", "tiktok"],
                         [GEN, "--demo", "--out-dir", out, "--langs", "fr"],
                         [GEN, "--out-dir", out]):
                r = _run(args)
                self.assertEqual(r.returncode, 2, args)
                self.assertEqual(r.stdout, b"")
            self.assertFalse(os.path.exists(out))


class ConformalTests(unittest.TestCase):
    def setUpClass(cls):
        cls.res = cal.run(847, (0.10, 0.20), 8, 60)

    setUpClass = classmethod(setUpClass)

    def _row(self, alpha, method):
        for t in self.res["intervals"]:
            if t["alpha"] == alpha and t["method"] == method:
                return t
        raise KeyError(alpha + method)

    def test_quantile_rule(self):
        scores = [float(i) for i in range(19, 0, -1)]
        self.assertEqual(cal.conformal_quantile(scores, 0.10), 18.0)
        self.assertEqual(cal.conformal_quantile(scores, 0.20), 16.0)
        self.assertEqual(cal.conformal_quantile([1.0, 2.0], 0.10), float("inf"))

    def test_coverage_bounds(self):
        for alpha, target in (("0.10", 0.90), ("0.20", 0.80)):
            for m in ("abs", "norm"):
                cov = self._row(alpha, m)["coverage"]
                self.assertGreaterEqual(cov, target - 0.05, (alpha, m))
                self.assertLessEqual(cov, target + 0.08, (alpha, m))

    def test_width_monotone_in_alpha(self):
        for m in ("abs", "norm", "naive"):
            self.assertGreater(self._row("0.10", m)["mean_width_days"], self._row("0.20", m)["mean_width_days"])
            self.assertGreaterEqual(self._row("0.10", m)["coverage"], self._row("0.20", m)["coverage"])

    def test_worst_group_reported(self):
        for t in self.res["intervals"]:
            self.assertEqual(len(t["per_shelter_coverage"]), 8)
            self.assertEqual(t["worst_shelter_coverage"], min(t["per_shelter_coverage"].values()))

    def test_groupcv_shelter_disjoint(self):
        tested = []
        for f in self.res["folds"]:
            tr, ca, te = set(f["shelters_train"]), set(f["shelters_cal"]), set(f["shelters_test"])
            self.assertFalse(tr & ca or tr & te or ca & te)
            self.assertEqual(len(tr | ca | te), 8)
            tested.extend(te)
        self.assertEqual(sorted(tested), ["SYN-SH-%02d" % i for i in range(1, 9)])
        for seed in (1, 2, 3):
            for plan in cal.group_folds(["S%d" % i for i in range(11)], seed):
                self.assertFalse(set(plan["train"]) & set(plan["cal"]) or set(plan["train"]) & set(plan["test"]))

    def test_urgency_tiers(self):
        u = self.res["urgency"]
        for key in ("point_ranking", "conformal_upper_ranking"):
            self.assertEqual(u[key]["tier_counts"], {"CRITICAL": 48, "HIGH": 96, "STANDARD": 336})
        self.assertEqual(u["long_stay_n"], 144)
        self.assertEqual(len(u["top5_conformal_queue"]), 5)

    def test_deterministic_in_process(self):
        self.assertEqual(json.dumps(cal.run(847, (0.10, 0.20), 8, 60), sort_keys=True),
                         json.dumps(self.res, sort_keys=True))

    def test_cli_twice_byte_identical(self):
        for fmt in ("json", "md"):
            args = [CAL, "--demo-cohort", "--seed", "847", "--alpha", "0.10,0.20", "--format", fmt]
            r1, r2 = _run(args), _run(args)
            self.assertEqual((r1.returncode, r2.returncode), (0, 0), r1.stderr)
            self.assertEqual(r1.stdout, r2.stdout)
        r1.stdout.decode("ascii")

    def test_cli_rc2(self):
        for args in ([CAL], [CAL, "--demo-cohort", "--alpha", "1.5"], [CAL, "--demo-cohort", "--alpha", "abc"],
                     [CAL, "--demo-cohort", "--alpha", "0.01"], [CAL, "--demo-cohort", "--shelters", "3"],
                     [CAL, "--demo-cohort", "--seed", "-1"], [CAL, "--demo-cohort", "--alpha", "0.1,0.1"],
                     [CAL, "--demo-cohort", "--format", "xml"]):
            r = _run(args)
            self.assertEqual(r.returncode, 2, args)
            self.assertEqual(r.stdout, b"")


if __name__ == "__main__":
    unittest.main(verbosity=1)
