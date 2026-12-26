"""Offline tests for scripts/v521_judge_leap_verify.py (stdlib unittest only, 0 network, 0 subprocess).

The real checkout is verified in place. Two inputs live outside the repository and are optional here: the
competition train.csv (env V521_TRAIN_CSV) and the directory holding the three sealed kits 429/446/458
(env V521_KITS_ROOT). Without them the matching checks must report `not_run`, never `pass`; with them they must
pass. Every negative case mutates an in-memory copy or a temporary copy, never a repository file.
"""

import contextlib
import io
import importlib.util
import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

sys.dont_write_bytecode = True

COMP = Path(__file__).resolve().parent.parent
SCRIPT = COMP / "scripts" / "v521_judge_leap_verify.py"


def _load():
    spec = importlib.util.spec_from_file_location("t_v521_judge_leap_verify", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


V = _load()
WRITEUP = (COMP / "writeup" / "WRITEUP_V521_DRAFT.md").read_text(encoding="utf-8")
WALK = (COMP / "docs" / "v521_before_after_walkthrough.md").read_text(encoding="utf-8")
POSTER = (COMP / "src" / "web_v521" / "poster_v521.js").read_text(encoding="utf-8")
KIT_NAMES = ("petfinder-v52-v10-coherence-video-and-pin-kit", "petfinder-v52-kokoro-video-kit",
             "petfinder-v52-launch-bundle-kit")


def _status(checks, name):
    for c in checks:
        if c["check"] == name:
            return c["status"]
    raise KeyError(name)


def _kits():
    root = os.environ.get("V521_KITS_ROOT")
    if not root:
        return (None, None, None)
    return tuple(os.path.join(root, k) for k in KIT_NAMES)


class RealCheckout(unittest.TestCase):
    def test_verify_real_checkout(self):
        train = os.environ.get("V521_TRAIN_CSV")
        kits = _kits()
        code, rep = V.verify(str(COMP), train, kits)
        failed = [c for c in rep["checks"] if c["status"] == "fail"]
        self.assertEqual(failed, [])
        not_run = sorted(c["check"] for c in rep["checks"] if c["status"] == "not_run")
        expect = sorted(([] if train else ["leak_ids"]) + ([] if all(kits) else ["preflight_exit5"]))
        self.assertEqual(not_run, expect)
        self.assertEqual(code, 0 if not expect else 3)
        self.assertEqual(rep["verdict"], "V521_JUDGE_LEAP_GO" if not expect else "V521_JUDGE_LEAP_PARTIAL")
        self.assertLessEqual(rep["writeup_words"], 1500)
        self.assertGreaterEqual(rep["writeup_words"], 1450)
        self.assertEqual([r["viewport"] for r in rep["layout"]], ["360x800", "390x844", "1440x900"])
        self.assertTrue(all(r["ok"] for r in rep["layout"]))
        self.assertIn("not a real-phone measurement", rep["layout_method"])

    def test_word_count_matches_checker_rule(self):
        import re
        for text in (WRITEUP, "", "  a\tb\n\nc  ", "\u5173\u7231 x\u3000y"):
            self.assertEqual(V.word_count(text), len(re.findall(r"\S+", text)))

    def test_frozen_and_web_isolation(self):
        res = V.check_frozen(str(COMP))
        self.assertEqual([c["status"] for c in res], ["pass", "pass", "pass"])
        n, digest, _ = V.web_tree(str(COMP))
        self.assertEqual((n, digest), (V.WEB_TREE_FILES, V.WEB_TREE_DIGEST))

    def test_wcag_ratios_exact(self):
        res, ratios = V.check_n5(POSTER)
        self.assertEqual(res[0]["status"], "pass")
        self.assertEqual(ratios, {"ink/bg": 14.943, "muted/bg": 6.171, "accent/bg": 4.913, "muted/photo": 4.857,
                                  "bar/bg": 3.077, "fill/bar": 4.597})
        self.assertAlmostEqual(V.contrast("#ffffff", "#000000"), 21.0, places=9)
        self.assertAlmostEqual(V.contrast("#777777", "#777777"), 1.0, places=12)
        self.assertGreaterEqual(V.contrast("#b48563", "#fff8ef"), 3.0)
        self.assertLess(V.contrast("#f3d9c4", "#fff8ef"), 3.0)  # the v5.3 track (N-5)

    def test_preflight_gate(self):
        kits = _kits()
        res = V.check_preflight(str(COMP), kits)
        if all(kits):
            self.assertEqual(res[0]["status"], "pass")
            self.assertIn("exit 5 HOLD_H0_AND_H1 65/2/0", res[0]["detail"])
        else:
            self.assertEqual(res[0]["status"], "not_run")


class WriteupMutations(unittest.TestCase):
    def _fails(self, text, name):
        self.assertEqual(_status(V.check_writeup(text), name), "fail")

    def test_baseline_passes(self):
        self.assertTrue(all(c["status"] == "pass" for c in V.check_writeup(WRITEUP)))

    def test_word_limit(self):
        self._fails(WRITEUP + "\n" + "word " * 30, "writeup_words")

    def test_opening(self):
        self._fails(WRITEUP.replace("Flag the top 20%, catch 42.3%", "Flag the top 30%, catch 50%"), "writeup_opening")

    def test_auc_must_not_lead(self):
        moved = WRITEUP.replace("Everything runs on the volunteer's own device.",
                                "Everything runs on the volunteer's own device. Teacher AUC 0.7072.")
        self._fails(moved, "writeup_auc_in_section3")

    def test_held_back_rows(self):
        lines = [ln for ln in WRITEUP.split("\n") if "HOLD_V531_GATE" not in ln]
        self._fails("\n".join(lines), "writeup_held_back_table")
        self._fails(WRITEUP.replace("No; 0 export bytes", "No", 1), "writeup_held_back_table")

    def test_pilot_protocol(self):
        self._fails(WRITEUP.replace("stepped rollout", "rollout"), "writeup_pilot_protocol")
        self._fails(WRITEUP.replace("**Pilot protocol", "**Plan"), "writeup_pilot_protocol")
        self._fails(WRITEUP.replace("No personal data leaves the shelter;",
                                    "No personal data leaves the shelter; " + "really " * 20), "writeup_pilot_protocol")

    def test_restatements(self):
        self._fails(WRITEUP.replace("We claim no partners", "We have partners"), "writeup_restatements")
        self._fails(WRITEUP.replace("not a real pet or shelter outcome", "a real pet"), "writeup_restatements")


class WalkthroughMutations(unittest.TestCase):
    def test_baseline(self):
        self.assertTrue(all(c["status"] == "pass" for c in V.check_walkthrough(WALK)))
        data = V.walkthrough_json(WALK)
        self.assertEqual((data["states"]["a"]["band"], data["states"]["b"]["band"]), ("R3", "R2"))

    def test_pixel_claim_and_json(self):
        bad = WALK.replace('"pixel_edit_effect_pp": 0', '"pixel_edit_effect_pp": 1.5')
        self.assertEqual(_status(V.check_walkthrough(bad), "walkthrough_json"), "fail")
        self.assertEqual(_status(V.check_walkthrough(WALK.replace("```json\n", "```\n")), "walkthrough_json"), "fail")
        self.assertEqual(_status(V.check_walkthrough(WALK.replace("**0** adoption effect", "some adoption effect")),
                                 "walkthrough_disclaimers"), "fail")


class LeakScan(unittest.TestCase):
    RESC = "0f1e2d3c4b5a69788796a5b4c3d2e1f0"
    PET = "q1w2e3r4t"

    def test_ids_glued_inside_longer_runs(self):
        text = "x" + self.RESC + "y and zz" + self.PET + "9"
        self.assertEqual(V.id_hits(text, {self.RESC, "a" * 32}), 1)
        self.assertEqual(V.id_hits(text, {self.PET}), 1)
        res = V.check_leaks({"f": text}, {self.RESC}, {self.PET})
        self.assertEqual(_status(res, "leak_ids"), "fail")
        self.assertEqual(_status(V.check_leaks({"f": "clean"}, {self.RESC}, {self.PET}), "leak_ids"), "pass")

    def test_train_csv_loader(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "train.csv")
            with open(p, "w", encoding="utf-8", newline="") as f:
                f.write("Type,RescuerID,PetID\n1,%s,%s\n2,%s,zzzzzzzzz\n" % (self.RESC, self.PET, self.RESC))
            r, pt = V.load_ids(p)
            self.assertEqual((r, pt), ({self.RESC}, {self.PET, "zzzzzzzzz"}))
            bad = os.path.join(d, "bad.csv")
            with open(bad, "w", encoding="utf-8") as f:
                f.write("Type,Name\n1,a\n")
            with self.assertRaises(V.Unsafe):
                V.load_ids(bad)

    def test_identity_terms(self):
        home = "/" + "Users" + "/someone/x"
        mail = "volunteer" + "@" + "example.org"
        term = "fiv" + "err"
        self.assertEqual(V.identity_hits(home)["home_path"], 1)
        self.assertEqual(V.identity_hits(mail)["email"], 1)
        self.assertEqual(V.identity_hits("A " + term.upper() + " gig")["commercial"], 1)
        self.assertEqual(V.identity_hits("regex /:\\/\\/|www\\.|@|\\.com\\b/ and @media"), {"email": 0, "home_path": 0, "commercial": 0})
        self.assertEqual(_status(V.check_leaks({"f": mail}), "leak_identity"), "fail")
        self.assertEqual(_status(V.check_leaks({"f": "ok"}), "leak_ids"), "not_run")


class PosterSourceMutations(unittest.TestCase):
    def test_baseline(self):
        for c in V.check_i3(POSTER) + V.check_i4(POSTER):
            self.assertEqual(c["status"], "pass", c)
        s = V.poster_strings(POSTER)
        self.assertEqual(s["en"]["goal"], "Care fund goal: {goal}")
        self.assertEqual(s["ms"]["headline"], "Bawa {name} pulang")

    def test_i3_drift_refused(self):
        for old, new in (("Sasaran dana penjagaan", "Sasaran dana rawatan"), ('goal: "\u5173\u7231\u57fa\u91d1\u76ee\u6807',
                         'goal: "\u533b\u7597\u57fa\u91d1\u76ee\u6807'), ("Care fund goal: {goal}", "Medical fund goal: {goal}"),
                         ('headline: "Bawa {name} pulang"', 'headline: "Ambil {name} sebagai haiwan peliharaan"')):
            bad = POSTER.replace(old, new, 1)
            self.assertNotEqual(bad, POSTER)
            self.assertEqual(_status(V.check_i3(bad), "i3_parity"), "fail", old)

    def test_i3_metadata(self):
        bad = POSTER.replace("ms: { needsNativeReview: true", "ms: { needsNativeReview: false", 1)
        self.assertEqual(_status(V.check_i3(bad), "i3_native_review_metadata"), "fail")
        bad = POSTER.replace('fundScope: ["food", "foster", "care"]', 'fundScope: ["medical"]', 1)
        self.assertEqual(_status(V.check_i3(bad), "i3_native_review_metadata"), "fail")

    def test_i4_refusals(self):
        bad = POSTER.replace('region: "Adoption poster maker"', 'region: "Adoption poster ' + "Pre" + 'view"', 1)
        self.assertEqual(_status(V.check_i4(bad), "i4_no_staged_wording"), "fail")
        bad = POSTER.replace('fill="${color(e.fill)}" ${lng}>', 'fill="${color(e.fill)}">', 1)
        self.assertEqual(_status(V.check_i4(bad), "i4_svg_accessible_name_and_lang"), "fail")
        bad = POSTER.replace('aria-labelledby="${tid}"', "", 1)
        self.assertEqual(_status(V.check_i4(bad), "i4_svg_accessible_name_and_lang"), "fail")

    def test_n5_refusals(self):
        bad = POSTER.replace('bar: "#b48563"', 'bar: "#f3d9c4"', 1)
        self.assertEqual(V.check_n5(bad)[0][0]["status"], "fail")
        bad = POSTER.replace('fill: "#052e16"', 'fill: "#15803d"', 1)
        self.assertEqual(V.check_n5(bad)[0][0]["status"], "fail")
        self.assertEqual(V.check_n5("no colours")[0][0]["status"], "fail")

    def test_hygiene(self):
        self.assertEqual(V.python_hygiene("assert 1\nimport subprocess\nfrom urllib import request\n"),
                         (1, ["subprocess", "urllib"]))
        src = (COMP / "tests" / "test_v521_judge_leap.py").read_text(encoding="utf-8")
        self.assertEqual(V.python_hygiene(src), (0, []))
        res = V.check_hygiene({"src/web_v521/poster_v521.js": POSTER + "\nfetch(x)"})
        self.assertEqual(res[0]["status"], "fail")


class LayoutAudit(unittest.TestCase):
    FILES = ("web/v52/index.html", "web/v5/styles_v5.css", "web/v51/styles_v51.css", "web/v52/styles_v52.css")

    def _copy(self, d):
        for rel in self.FILES:
            dst = os.path.join(d, rel)
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            shutil.copyfile(str(COMP / rel), dst)

    def test_css_parser(self):
        rules = V.css_rules("/* c */ a { width: 10px; } @media (max-width: 480px) { a { width: 5px; } }")
        self.assertEqual(rules, [("", "a", {"width": "10px"}), ("(max-width: 480px)", "a", {"width": "5px"})])
        self.assertEqual(V.resolve(rules, "a", "width", 360), "5px")
        self.assertEqual(V.resolve(rules, "a", "width", 481), "10px")
        self.assertFalse(V.media_applies("(prefers-reduced-motion: reduce)", 360))
        self.assertEqual(V._pad_x("16px 18px 48px"), 18)
        self.assertEqual(V._pad_x("12px"), 12)

    def test_real_layout_rows(self):
        res, rows = V.check_layout(str(COMP), POSTER)
        self.assertEqual([c["status"] for c in res], ["pass"] * 4)
        got = [(r["viewport"], r["card_inner_px"], r["poster"]["square"]["shown"][0], r["poster"]["story"]["min_text_px"]) for r in rows]
        self.assertEqual(got, [("360x800", 314, 314, 8.1), ("390x844", 344, 344, 8.9), ("1440x900", 1110, 1080, 28.0)])

    def test_overflow_detected(self):
        with tempfile.TemporaryDirectory() as d:
            self._copy(d)
            p = os.path.join(d, "web", "v52", "styles_v52.css")
            with open(p, "a", encoding="utf-8") as f:
                f.write("\n.wide-grid { grid-template-columns: repeat(auto-fill, minmax(400px, 1fr)); }\n")
            res, rows = V.check_layout(d, POSTER)
            self.assertEqual(_status(res, "i5_viewports"), "fail")
            self.assertEqual([r["ok"] for r in rows], [False, False, True])

    def test_geometry_drift_detected(self):
        bad = POSTER.replace("cardPad: { wide: 16, narrow: 12 }", "cardPad: { wide: 16, narrow: 8 }", 1)
        res, _ = V.check_layout(str(COMP), bad)
        self.assertEqual(_status(res, "i5_poster_geometry_matches_css"), "fail")


class Cli(unittest.TestCase):
    def _run(self, argv):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = V.main(argv)
        return code, out.getvalue(), err.getvalue()

    def test_usage_errors(self):
        self.assertEqual(self._run([])[0], 2)
        self.assertEqual(self._run(["verify"])[0], 2)
        self.assertEqual(self._run(["redos", "--kib", "0"])[0], 2)
        self.assertEqual(self._run(["verify", "--repo-root", "/nonexistent-v521-dir"])[0], 2)

    def test_out_never_overwrites(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "r.json")
            with open(p, "w", encoding="utf-8") as f:
                f.write("keep")
            code, out, err = self._run(["verify", "--repo-root", str(COMP), "--out", p])
            self.assertEqual((code, out), (2, ""))
            self.assertIn("FAIL_CLOSED", err)
            with open(p, encoding="utf-8") as f:
                self.assertEqual(f.read(), "keep")
            q = os.path.join(d, "new.json")
            code, out, _ = self._run(["verify", "--repo-root", str(COMP), "--out", q])
            self.assertIn(code, (0, 3))
            with open(q, encoding="utf-8") as f:
                self.assertEqual(json.load(f)["schema"], V.SCHEMA)

    def test_redos_under_40ms(self):
        code, out, _ = self._run(["redos", "--kib", "72"])
        rep = json.loads(out)
        self.assertEqual(code, 0, rep)
        self.assertLess(rep["max_ms"], 40.0)
        self.assertEqual(rep["kib"], 72)


if __name__ == "__main__":
    unittest.main()
