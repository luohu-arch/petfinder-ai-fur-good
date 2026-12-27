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
import time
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

    def test_word_count_pinned_exactly(self):
        self.assertEqual(V.WRITEUP_WORDS, 1489)
        self.assertEqual(V.word_count(WRITEUP), 1489)
        self._fails(WRITEUP + "\nword", "writeup_words")
        self._fails(WRITEUP.replace("Long waits are common: ", "Long waits: ", 1), "writeup_words")

    def test_header_repo_wording_and_placeholders(self):
        self.assertEqual(_status(V.check_writeup(WRITEUP), "writeup_header"), "pass")
        self._fails(WRITEUP.replace("The v5.2 Writeup in the repository (`97dedcfb770a`) is unchanged.",
                                    "The launched v5.2 Writeup (`97dedcfb770a`) is unchanged."), "writeup_header")
        self._fails(WRITEUP.replace("> Demo video: [[PENDING_V521_VIDEO_URL]]\n", ""), "writeup_header")
        self._fails(WRITEUP.replace("commit `[[PENDING_V521_CODE_COMMIT]]` ", ""), "writeup_header")
        self._fails(WRITEUP + "\nSee [[PENDING_V521_VIDEO_URL]].", "writeup_header")
        self._fails(WRITEUP + "\nThe launched v5.2 Writeup.", "writeup_header")

    def test_opening(self):
        self._fails(WRITEUP.replace("Flag the top 20%, catch 42.3%", "Flag the top 30%, catch 50%"), "writeup_opening")

    def test_auc_must_not_lead(self):
        moved = WRITEUP.replace("Everything runs on the volunteer's own device.",
                                "Everything runs on the volunteer's own device. Teacher AUC 0.7072.")
        self._fails(moved, "writeup_auc_in_section3")

    def test_n4_single_listing_auc_must_not_lead(self):
        moved = WRITEUP.replace("Everything runs on the volunteer's own device.",
                                "Everything runs on the volunteer's own device. Student AUC 0.6954.")
        self.assertNotEqual(moved, WRITEUP)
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

    def _mut(self, old, new, name):
        bad = WALK.replace(old, new, 1)
        self.assertNotEqual(bad, WALK, old)
        self.assertEqual(_status(V.check_walkthrough(bad), name), "fail", (old, new))

    def test_m13_pixel_effect_must_be_integer_zero(self):
        for new in ("false", "0.0", "null", '"0"', "[]"):
            self._mut('"pixel_edit_effect_pp": 0', '"pixel_edit_effect_pp": ' + new, "walkthrough_json")
        self._mut('  "pixel_edit_effect_pp": 0,\n', "", "walkthrough_json")

    def test_numeric_bounds_and_labels(self):
        self._mut('"p100": 0.6089, "label30"', '"p100": 0.5900, "label30"', "walkthrough_json")   # a.p100 < 0.60
        self._mut('"p100": 0.5298', '"p100": 0.4400', "walkthrough_json")                         # b.p100 < 0.45
        self._mut('"p100": 0.5298', '"p100": 0.6200', "walkthrough_json")                         # b >= 0.60
        self._mut('"p30": 0.8130', '"p30": true', "walkthrough_json")
        self._mut('"p30": 0.8130', '"p30": 1', "walkthrough_json")
        self._mut('"label100": "61%"', '"label100": "60%"', "walkthrough_json")
        self._mut('"photos_only": {"overrides": {"PhotoAmt": "3"}, "p30": 0.8010, "p100": 0.5614, "band": "R2"},',
                  "", "walkthrough_json")

    def test_m11_prose_table_must_quote_json(self):
        name = "walkthrough_prose_matches_json"
        self._mut("61% (0.6089) | R3", "99% (0.9900) | R3", name)
        self._mut("81% (0.8130) | 61%", "81% (0.8131) | 61%", name)
        self._mut("| 53% (0.5298) | R2", "| 53% (0.5299) | R2", name)
        self._mut("| 53% (0.5298) | R2", "| 53% (0.5298) | R3", name)
        self._mut("goal RM250", "goal RM300", name)
        self._mut("| 0.5614 | -4.7 pp |", "| 0.5614 | -9.7 pp |", name)
        self._mut("| 0.6112 | +0.2 pp |", "| 0.6112 | -0.2 pp |", name)
        self._mut("| 0.5563 | -5.3 pp |", "| 0.5564 | -5.3 pp |", name)
        self._mut("falls by 7.9 percentage points", "falls by 9.9 percentage points", name)
        self._mut("(0.8130 -> 0.8053)", "(0.8130 -> 0.8000)", name)
        self._mut("foster care: RM500", "foster care: RM900", name)
        self._mut("R3: 61% chance", "R3: 71% chance", name)
        self._mut("53%, band R2", "55%, band R2", name)
        dup = WALK.replace("| (b) Gaps fixed", "| (a) Copy | x | 81% (0.8130) | 61% (0.6089) | R3 |\n| (b) Gaps fixed", 1)
        self.assertEqual(_status(V.check_walkthrough(dup), name), "fail")
        # A JSON value and its 4-decimal quote moved together still fail: the label and the changes no longer agree.
        both = WALK.replace("0.6089", "0.9900").replace('"label100": "61%"', '"label100": "99%"')
        self.assertEqual(_status(V.check_walkthrough(both), "walkthrough_json"), "pass")
        self.assertEqual(_status(V.check_walkthrough(both), name), "fail")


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
            r, pt = V.load_ids(p, expect_counts=None)
            self.assertEqual((r, pt), ({self.RESC}, {self.PET, "zzzzzzzzz"}))
            self.assertEqual(V.load_ids(p, expect_counts=(1, 2)), (r, pt))
            bad = os.path.join(d, "bad.csv")
            with open(bad, "w", encoding="utf-8") as f:
                f.write("Type,Name\n1,a\n")
            with self.assertRaises(V.Unsafe):
                V.load_ids(bad, expect_counts=None)

    def test_m15_empty_or_truncated_train_csv_fails_closed(self):
        self.assertEqual(V.TRAIN_ID_COUNTS, (5595, 14993))
        with tempfile.TemporaryDirectory() as d:
            files = {"header_only.csv": "RescuerID,PetID\n", "empty.csv": "",
                     "truncated.csv": "Type,RescuerID,PetID\n1,%s,%s\n" % (self.RESC, self.PET)}
            for name, body in files.items():
                p = os.path.join(d, name)
                with open(p, "w", encoding="utf-8", newline="") as f:
                    f.write(body)
                with self.assertRaises(V.Unsafe, msg=name):
                    V.load_ids(p)
                with self.assertRaises(V.Unsafe, msg=name):
                    V.verify(str(COMP), p)
                code, out, err = Cli()._run(["verify", "--repo-root", str(COMP), "--train-csv", p])
                self.assertEqual((code, out), (2, ""), name)
                self.assertIn("FAIL_CLOSED", err)
            with self.assertRaises(V.Unsafe):
                V.load_ids(os.path.join(d, "truncated.csv"), expect_counts=(1, 2))
        # An empty id set never passes as 0/0, even when handed to check_leaks directly.
        self.assertEqual(_status(V.check_leaks({"f": "clean"}, set(), set()), "leak_ids"), "fail")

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

    def test_m08_escaped_or_unparsed_strings_fail_closed(self):
        zh_title = 'title: "{name}\u7684\u9886\u517b\u6d77\u62a5'
        self.assertIn(zh_title, POSTER)
        for new in ('title: "{name}\\u533b\\u7597', 'title: "{name}\\x41', "title: '{name}\u7684\u9886\u517b\u6d77\u62a5",
                    "title: `{name}\u7684\u9886\u517b\u6d77\u62a5"):
            bad = POSTER.replace(zh_title, new, 1)
            self.assertNotEqual(bad, POSTER)
            self.assertEqual(_status(V.check_i3(bad), "i3_parity"), "fail", new)
            self.assertEqual(_status(V.check_i4(bad), "i4_no_staged_wording"), "fail", new)
            with self.assertRaises(ValueError):
                V.poster_strings(bad)
        bad = POSTER.replace('cta: "Ask the shelter to meet me"', "cta: CTA_EN", 1)
        self.assertNotEqual(bad, POSTER)
        self.assertEqual(_status(V.check_i3(bad), "i3_parity"), "fail")

    def test_required_keys_present_and_non_empty(self):
        for key in V.STRING_KEYS:
            for lang_marker in ("  en: Object.freeze({", "  ms: Object.freeze({", "  zh: Object.freeze({"):
                start = POSTER.index(lang_marker)
                seg_end = POSTER.index("}),", start)
                seg = POSTER[start:seg_end]
                i = seg.find(" %s: \"" % key)
                self.assertGreaterEqual(i, 0, (key, lang_marker))
                j = seg.index('"', i + len(key) + 4)
                emptied = seg[:i + len(key) + 4] + seg[j:]
                bad = POSTER[:start] + emptied + POSTER[seg_end:]
                self.assertEqual(_status(V.check_i3(bad), "i3_parity"), "fail", (key, lang_marker, "empty"))
                renamed = seg[:i] + " x" + key + seg[i + 1 + len(key):]
                bad = POSTER[:start] + renamed + POSTER[seg_end:]
                self.assertEqual(_status(V.check_i3(bad), "i3_parity"), "fail", (key, lang_marker, "missing"))

    def test_m09_drift_scanned_in_every_key(self):
        cases = (('raised: "Terkumpul setakat ini', 'raised: "Terkumpul untuk rawatan'),
                 ('cta: "Ask the shelter to meet me"', 'cta: "Ask about medical help"'),
                 ('watermark: "\u6a21\u62df\u6f14\u793a', 'watermark: "\u6cbb\u7597\u6f14\u793a'),
                 ('photo: "Foto"', 'photo: "Foto perubatan"'),
                 ('region: "Adoption poster maker"', 'region: "Treatment poster maker"'),
                 ('cat: "Kucing"', 'cat: "Kucing rawatan"'),
                 ('headline: "\u9886\u517b{name}"', 'headline: "\u533b\u836f{name}"'))
        for old, new in cases:
            bad = POSTER.replace(old, new, 1)
            self.assertNotEqual(bad, POSTER, old)
            self.assertEqual(_status(V.check_i3(bad), "i3_parity"), "fail", new)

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

    def test_m06c_svg_root_needs_lang_and_name_together(self):
        name = "i4_svg_accessible_name_and_lang"
        root_tail = 'role="img" aria-labelledby="${tid}" aria-label="${title}" ${lng}>`,'
        self.assertEqual(POSTER.count(root_tail), 1)
        for new in ('role="img" aria-labelledby="${tid}" aria-label="${title}">`,',
                    'role="img" aria-labelledby="${tid}" ${lng}>`,',
                    'aria-labelledby="${tid}" aria-label="${title}" ${lng}>`,',
                    'role="img" aria-label="${title}" ${lng}>`,'):
            bad = POSTER.replace(root_tail, new, 1)
            self.assertEqual(_status(V.check_i4(bad), name), "fail", new)
        # The attributes moved off the root (into a decoy string elsewhere) do not count.
        decoy = POSTER.replace(root_tail, 'aria-label="${title}">`,', 1) + (
            '\nconst decoy = `<svg xmlns="http://www.w3.org/2000/svg" role="img" aria-labelledby="${tid}" '
            'aria-label="${title}" ${lng}>`;\n')
        self.assertEqual(_status(V.check_i4(decoy), name), "fail")
        twice = POSTER + '\nconst again = `<svg xmlns="http://www.w3.org/2000/svg" x role="img" ' \
            'aria-labelledby="${tid}" aria-label="${title}" ${lng}>`;\n'
        self.assertEqual(_status(V.check_i4(twice), name), "fail")

    def test_m04b_staged_word_in_writeup_or_walkthrough(self):
        word = "Pre" + "view"
        others = {"writeup/WRITEUP_V521_DRAFT.md": WRITEUP, "docs/v521_before_after_walkthrough.md": WALK}
        self.assertEqual(_status(V.check_i4(POSTER, others), "i4_no_staged_wording"), "pass")
        for rel in others:
            bad = dict(others)
            bad[rel] = others[rel] + "\nA " + word + " build.\n"
            self.assertEqual(_status(V.check_i4(POSTER, bad), "i4_no_staged_wording"), "fail", rel)
        self.assertEqual(V.STAGED_SCAN_FILES, ("src/web_v521/poster_v521.js", "writeup/WRITEUP_V521_DRAFT.md",
                                               "docs/v521_before_after_walkthrough.md"))

    def _verify_copy(self, rel, suffix):
        """Run verify() on a temporary copy of the competition tree with `suffix` appended to `rel`."""
        with tempfile.TemporaryDirectory() as d:
            for sub in ("web", "writeup", "docs", "scripts", "src", "tests"):
                shutil.copytree(str(COMP / sub), os.path.join(d, sub))
            code, rep = V.verify(d)
            self.assertEqual([c["check"] for c in rep["checks"] if c["status"] == "fail"], [])
            with open(os.path.join(d, rel), "a", encoding="utf-8") as f:
                f.write(suffix)
            return V.verify(d)

    def test_m04b_verify_scans_writeup_and_walkthrough(self):
        word = "pre" + "view"
        for rel in ("writeup/WRITEUP_V521_DRAFT.md", "docs/v521_before_after_walkthrough.md"):
            code, rep = self._verify_copy(rel, "\nSee the " + word.title() + ".\n")
            self.assertEqual(code, 1, rel)
            self.assertEqual(_status(rep["checks"], "i4_no_staged_wording"), "fail", rel)

    def test_m16_verify_refuses_https_and_dynamic_import(self):
        for suffix in ('\nconst u = "https://evil.example/x";\n', "\nconst m = await import (\"./x.js\");\n"):
            code, rep = self._verify_copy("src/web_v521/poster_v521.js", suffix)
            self.assertEqual(code, 1, suffix)
            self.assertEqual(_status(rep["checks"], "hygiene"), "fail", suffix)

    def test_m12_literal_fill_in_render_svg(self):
        bad = POSTER.replace('fill="${color(e.fill)}"/>`);', 'fill="#f0e8e0"/>`);', 1)
        self.assertNotEqual(bad, POSTER)
        self.assertEqual(V.check_n5(bad)[0][0]["status"], "fail")
        bad = POSTER.replace("export function renderSvg(", "export function renderSvgOld(", 1)
        self.assertEqual(V.check_n5(bad)[0][0]["status"], "fail")
        self.assertEqual(V.render_svg_body(POSTER).count('fill="${color('), 6)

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
        self.assertEqual(V.check_hygiene({"src/web_v521/poster_v521.js": POSTER})[0]["status"], "pass")
        for extra in ('\n"https://evil.example/x"', "\nimport(x)", "\nimport  (x)", "\nimport\n(x)"):
            res = V.check_hygiene({"src/web_v521/poster_v521.js": POSTER + extra})
            self.assertEqual(res[0]["status"], "fail", extra)


SVG_ROOT_LINE = ('const parts = [`<svg xmlns="http://www.w3.org/2000/svg" width="${dim(layout.w)}" height="${dim(layout.h)}" '
                 'viewBox="0 0 ${dim(layout.w)} ${dim(layout.h)}" role="img" aria-labelledby="${tid}" '
                 'aria-label="${title}" ${lng}>`,')


class TestDelta2(unittest.TestCase):
    """Delta-1 blind-review probes (D1-I-1..4, D1-N-1..4): each one slipped past 18ad8315df0e and fails closed now."""

    def _poster(self, old, new):
        bad = POSTER.replace(old, new, 1)
        self.assertNotEqual(bad, POSTER, old)
        return bad

    # ---- shared helper: string-literal-aware comment stripper
    def test_strip_js_comments(self):
        S = V.strip_js_comments
        self.assertEqual(S('a = "http://x" // c\nb'), 'a = "http://x" \nb')
        self.assertEqual(S("a = 'x /* y */' /* z\n */ + 1"), "a = 'x /* y */'  \n + 1")
        self.assertEqual(S("t = `u ${ `v ${w /* c */}` } //x` // c"), "t = `u ${ `v ${w  }` } //x` ")
        self.assertEqual(S("r = /\\/\\/[/*]/g; // c"), "r = /\\/\\/[/*]/g; ")
        self.assertEqual(S("q = a / b // c\n"), "q = a / b \n")
        self.assertEqual(S("return /'/.test(x) // c"), "return /'/.test(x) ")
        for bad in ('"open', "'a\nb'", "/* open", "`open", "`${ open", "x = /open"):
            with self.assertRaises(ValueError, msg=bad):
                S(bad)
        with self.assertRaises(ValueError):
            S('"" ' * (V.JS_MAX_TOKENS + 1))
        code = S(POSTER)
        self.assertEqual(code.count("\n"), POSTER.count("\n"))
        self.assertNotIn("Pure ES module", code)
        self.assertIn(SVG_ROOT_LINE, code)

    # ---- D1-I-1: strict STRINGS grammar
    def test_a2_strings_grammar_fails_closed(self):
        cases = {
            "A2a": ('goal: "Care fund goal: {goal}",', 'goal: "Care fund goal: {goal}" + " (medi" + "cal)",'),
            "A2b": ('goal: "Care fund goal: {goal}",', 'goal: "Care fund goal: {goal}", "goal": "Wrong fund: {goal}",'),
            "A2b2": ('goal: "Care fund goal: {goal}",', 'goal: "Care fund goal: {goal}", goal: "Wrong fund: {goal}",'),
            "A2d": ("  zh: Object.freeze({", '  fr: { note: "hi" },\n  zh: Object.freeze({'),
            "A2e": ('cta: "Ask the shelter to meet me",', 'cta: "Ask " + String.fromCharCode(109, 101),'),
            "call": ('cta: "Ask the shelter to meet me",', 'cta: "Ask the shelter to meet me".trim(),'),
            "nested": ('photo: "Photo",', 'photo: { a: "Photo" },'),
            "species3": ('species: { dog: "Dog", cat: "Cat" }', 'species: { dog: "Dog", cat: "Cat", fox: "Fox" }'),
            "dupe_lang": ("  zh: Object.freeze({", '  en: Object.freeze({ a: "b" }),\n  zh: Object.freeze({'),
            "number": ('photo: "Photo",', 'photo: "Photo", n: 1,'),
        }
        for probe, (old, new) in cases.items():
            bad = self._poster(old, new)
            with self.assertRaises(ValueError, msg=probe):
                V.poster_strings(bad)
            self.assertEqual(_status(V.check_i3(bad), "i3_parity"), "fail", probe)
        # A commented-out decoy key is not part of the table, and Object.freeze-wrapped species is accepted.
        ok = self._poster('goal: "Care fund goal: {goal}",', 'goal: "Care fund goal: {goal}", /* goal: "x", */')
        self.assertEqual(V.poster_strings(ok)["en"]["goal"], "Care fund goal: {goal}")
        ok = self._poster('species: { dog: "Dog", cat: "Cat" }', 'species: Object.freeze({ dog: "Dog", cat: "Cat" })')
        self.assertEqual(V.poster_strings(ok)["en"]["cat"], "Cat")
        self.assertEqual(sorted(V.poster_strings(POSTER)), ["en", "ms", "zh"])

    # ---- D1-I-2: network/API scan
    def test_a4_hygiene_scans_schemes_and_code_words(self):
        probes = {
            "A4a": '\nconst u = "wss://evil.example/ws";\n', "A4b": '\nconst u = "ws://127.0.0.1:8080";\n',
            "A4c": '\nconst u = "HTTPS://evil.example/x";\n', "A4d": '\nconst u = "HTTP://evil.example/x";\n',
            "A4e": '\nglobalThis.fetch ("x");\n', "A4f": '\n(0, eval)("1");\n', "A4g": '\nFunction("return 1")();\n',
            "A4h": '\nnew  Function("return 1")();\n', "A4i": '\nimport x from "./evil.js";\n',
            "A4j": '\nsessionStorage.setItem("a", "b");\n', "A4k": '\nimport/*c*/("./evil.js");\n',
            "ftp": '\nconst u = "ftp://evil.example/x";\n', "xmlns2": '\nconst n = \'xmlns="http://www.w3.org/2000/svg"\';\n',
            "require": '\nconst cp = require("child" + "_process");\n', "unterminated": '\nconst s = "open;\n',
        }
        name = "src/web_v521/poster_v521.js"
        self.assertEqual(V.check_hygiene({name: POSTER})[0]["status"], "pass")
        for probe, extra in probes.items():
            self.assertEqual(V.check_hygiene({name: POSTER + extra})[0]["status"], "fail", probe)
        # words inside comments and the lowercase `function` keyword are not API use
        for extra in ("\n// we never fetch or eval anything\n", "\n/* import nothing */\n", "\nfunction f() { return 1; }\n"):
            self.assertEqual(V.check_hygiene({name: POSTER + extra})[0]["status"], "pass", extra)

    # ---- D1-I-3: renderSvg fill guard
    def test_a6_fill_guard(self):
        probes = {
            "A6a": ('fill="${color(e.fill)}"/>`);', 'fill="${color("#f0e8e0")}"/>`);'),
            "A6c": ('rx="24" fill="${color(e.fill)}"', 'rx="24" style="fill:#f0e8e0" fill="${color(e.fill)}"'),
            "style_ref": ('rx="24" fill="${color(e.fill)}"', 'rx="24" style="${e.css}" fill="${color(e.fill)}"'),
            "spaced": ('rx="24" fill="${color(e.fill)}"', 'rx="24" fill = "${color(e.fill)}"'),
            "single": ('rx="24" fill="${color(e.fill)}"', "rx=\"24\" fill='${color(e.fill)}'"),
            "upper": ('rx="24" fill="${color(e.fill)}"', 'rx="24" FILL="${color(e.fill)}"'),
            "ref": ('fill="${color(e.fill)}"/>`);', 'fill="${color(e.fill || "#f0e8e0")}"/>`);'),
            "other_ref": ('fill="${color(e.fill)}"/>`);', 'fill="${color(window.c)}"/>`);'),
            "hex_elsewhere": ('rx="24" fill="${color(e.fill)}"', 'rx="24" stroke="#f0e8e0" fill="${color(e.fill)}"'),
        }
        self.assertEqual(V.check_n5(POSTER)[0][0]["status"], "pass")
        for probe, (old, new) in probes.items():
            self.assertEqual(V.check_n5(self._poster(old, new))[0][0]["status"], "fail", probe)
        # a commented-out literal in code does not count, but the same text inside a template literal is markup
        ok = self._poster('parts.push("</svg>");', '/* fill="#fff" style="x" */ parts.push("</svg>");')
        self.assertEqual(V.check_n5(ok)[0][0]["status"], "pass")
        bad = self._poster("fill=\"${color(COLORS.muted)}\" ${lng}>", "fill=\"${color(COLORS.muted)}\" ${lng}> /* fill=\"#fff\" */")
        self.assertEqual(V.check_n5(bad)[0][0]["status"], "fail")

    # ---- D1-I-4: <svg> root and <text> checks scoped to the comment-stripped renderSvg body
    def test_a1_svg_root_and_text_tags(self):
        name = "i4_svg_accessible_name_and_lang"
        self.assertEqual(POSTER.count(SVG_ROOT_LINE), 1)
        probes = {
            "A1a": (SVG_ROOT_LINE, "// " + SVG_ROOT_LINE + '\n  const parts = ["<svg xmlns=\\"http://www.w3.org/2000/svg\\">",'),
            "A1b": (' role="img" aria-labelledby="${tid}"', ' lang="fr" role="img" aria-labelledby="${tid}"'),
            "A1b2": (' role="img" aria-labelledby="${tid}"', ' role="presentation" role="img" aria-labelledby="${tid}"'),
            "A1c": ('parts.push("</svg>");', 'parts.push("<text>untagged</text>");\n  parts.push("</svg>");'),
            "A1c2": ('parts.push("</svg>");', "parts.push('<TEXT x=\"1\" ${lng}>x</TEXT>');\n  parts.push(\"</svg>\");"),
            "svg2": ('parts.push("</svg>");', 'parts.push("<svg>");\n  parts.push("</svg>");'),
            "title2": ('parts.push("</svg>");', 'parts.push("<title>x</title>");\n  parts.push("</svg>");'),
        }
        for probe, (old, new) in probes.items():
            self.assertEqual(_status(V.check_i4(self._poster(old, new)), name), "fail", probe)

    # ---- D1-N-1: walkthrough caption 3 and malformed (c) row
    def test_a5_walkthrough_caption_and_c_row(self):
        name = "walkthrough_prose_matches_json"
        a5b = WALK.replace("(spay/neuter, RM250, illustrative)", "(spay/neuter, RM999, illustrative)", 1)
        self.assertNotEqual(a5b, WALK)
        self.assertEqual(_status(V.check_walkthrough(a5b), name), "fail")
        lines = WALK.split("\n")
        idx = [i for i, ln in enumerate(lines) if ln.startswith("| (c) ")]
        self.assertEqual(len(idx), 1)
        lines[idx[0]] = "| (c) broken |"
        a5c = "\n".join(lines)
        self.assertEqual(_status(V.check_walkthrough(a5c), name), "fail")

    # ---- D1-N-3: case-folded id scan and partial id sets
    def test_a3b_uppercase_ids_and_partial_sets(self):
        resc, pet = LeakScan.RESC, "0a1b2c3d4"
        text = "x " + resc.upper() + " y " + pet.upper()
        self.assertEqual(V.id_hits(text, {resc}), 1)
        self.assertEqual(V.id_hits(text, {pet}), 1)
        self.assertEqual(_status(V.check_leaks({"f": text}, {resc}, {pet}), "leak_ids"), "fail")
        for r, p in (({resc}, None), (None, {pet})):
            self.assertEqual(_status(V.check_leaks({"f": "clean"}, r, p), "leak_ids"), "fail")

    # ---- D1-N-4: others mapping validated
    def test_check_i4_others_validated(self):
        name = "i4_no_staged_wording"
        good = {"writeup/WRITEUP_V521_DRAFT.md": WRITEUP, "docs/v521_before_after_walkthrough.md": WALK}
        self.assertEqual(_status(V.check_i4(POSTER, good), name), "pass")
        self.assertEqual(_status(V.check_i4(POSTER), name), "pass")
        self.assertIn("poster only", V.check_i4(POSTER)[1]["detail"])
        for bad in ({}, {"writeup/WRITEUP_V521_DRAFT.md": WRITEUP}, dict(good, extra="x"),
                    {"writeup/WRITEUP_V521_DRAFT.md": WRITEUP, "docs/v521_before_after_walkthrough.md": None}, ["x"]):
            self.assertEqual(_status(V.check_i4(POSTER, bad), name), "fail", repr(bad)[:60])


class TestDelta3(unittest.TestCase):
    """Delta-2 blind-review probes (D2-I-1..4, D2-N-1..4): each one slipped past 50bcb2d7ff40 and fails closed now,
    while the unmodified shipped poster still passes every check (0 false positives)."""

    NAME = "src/web_v521/poster_v521.js"
    I4 = "i4_svg_accessible_name_and_lang"
    END = 'parts.push("</svg>");'
    BAD_MARKUP = "parts.push('<rect x=\"0\" y=\"0\" width=\"1080\" height=\"1080\" fill=\"#f0e8e0\" style=\"fill:#f0e8e0\"/><text>untagged</text>');"

    def _poster(self, old, new):
        bad = POSTER.replace(old, new, 1)
        self.assertNotEqual(bad, POSTER, old)
        return bad

    def _hyg(self, text):
        return V.check_hygiene({self.NAME: text})[0]["status"]

    def _n5(self, text):
        return V.check_n5(text)[0][0]["status"]

    def _i4(self, text):
        return _status(V.check_i4(text), self.I4)

    def _i3(self, text):
        return _status(V.check_i3(text), "i3_parity")

    def test_shipped_poster_zero_false_positives(self):
        self.assertEqual(self._hyg(POSTER), "pass")
        self.assertEqual(self._n5(POSTER), "pass")
        self.assertEqual(self._i4(POSTER), "pass")
        self.assertEqual(self._i3(POSTER), "pass")
        code = V.strip_js_comments(POSTER)
        masked = V.strip_js_comments(POSTER, mask=True)
        self.assertEqual(len(masked), len(code))
        self.assertNotIn("\\", masked)
        body = V.render_svg_body(POSTER)
        self.assertEqual(body, V.render_svg_body(code))
        self.assertTrue(body.startswith("export function renderSvg(") and body.endswith(self.END + '\n  return parts.join("");\n}'))
        self.assertEqual(body.count('fill="${color('), 6)

    # ---- D2-I-1: CR / LS / PS line terminators and regex after a control-header ')'
    def test_b1_non_lf_line_terminators_refused(self):
        for eol in ("\r", "\u2028", "\u2029"):
            with self.assertRaises(ValueError, msg=repr(eol)):
                V.strip_js_comments("a = 1;" + eol + "b = 2;\n")
        hidden = {
            "B1a": "\n// note\u2028export const _b = () => fetch(\"x\");\n",
            "B1b": "\n// note\u2029export const _b = () => fetch(\"x\");\n",
            "B1c": "\n// note\rexport const _b = () => eval(\"2+2\");\n",
            "B1c_crlf": "\r\nconst ok = 1;\r\n",
        }
        for probe, extra in hidden.items():
            self.assertEqual(self._hyg(POSTER + extra), "fail", probe)
        b1d = self._poster('goal: "Care fund goal: {goal}",', 'goal: "Care fund goal: {goal}", // c\r goal: "Wrong fund: {goal}",')
        b1e = self._poster('goal: "\u5173\u7231\u57fa\u91d1\u76ee\u6807\uff1a{goal}",',
                           '// c\u2028goal: "\u533b\u7597\u57fa\u91d1\u76ee\u6807\uff1a{goal}",\n    goal: "\u5173\u7231\u57fa\u91d1\u76ee\u6807\uff1a{goal}",')
        for probe, bad in (("B1d", b1d), ("B1e", b1e)):
            self.assertEqual(self._i3(bad), "fail", probe)
        b1f = self._poster(self.END, "// c\r" + self.BAD_MARKUP + "\n  " + self.END)
        self.assertEqual(self._n5(b1f), "fail")
        self.assertEqual(self._i4(b1f), "fail")
        self.assertEqual(self._hyg(b1f), "fail")

    def test_b2_regex_after_control_header(self):
        S = V.strip_js_comments
        for kw in ("if", "while", "for", "with"):
            src = "%s (1) /[/*]/; fetch(\"x\"); //*/\n" % kw
            self.assertIn('fetch("x")', S(src), kw)
        self.assertEqual(S("if (a) /x/.test(b); // c\n"), "if (a) /x/.test(b); \n")
        # an ordinary call, a parenthesised expression or a property named like a keyword is still division
        self.assertEqual(S("q = f(a) / g(b) / 2; // c\n"), "q = f(a) / g(b) / 2; \n")
        self.assertEqual(S("q = (a) / 2 // c\n"), "q = (a) / 2 \n")
        self.assertEqual(S("q = x.if(a) / 2 // c\n"), "q = x.if(a) / 2 \n")
        for bad in ("f(a", "f(a))", "(" * (V.JS_MAX_TOKENS + 1)):
            with self.assertRaises(ValueError, msg=bad[:12]):
                S(bad)
        self.assertEqual(self._hyg(POSTER + '\nif (1) /[/*]/; fetch("x"); //*/\n'), "fail")      # B2a
        self.assertEqual(self._hyg(POSTER + '\nwhile (0) /[/*]/; eval("1"); //*/\n'), "fail")    # B2b
        b2c = self._poster(self.END, "if (1) /[/*]/; " + self.BAD_MARKUP + " //*/\n  " + self.END)
        self.assertEqual(self._n5(b2c), "fail")                                                  # B2c
        self.assertEqual(self._i4(b2c), "fail")

    # ---- D2-I-2: renderSvg body ends at its matching brace, not at the first "\n}\n"
    def test_b3_render_svg_body_brace_matched(self):
        b3a = self._poster(self.END, "if (false) {\n}\n  " + self.BAD_MARKUP + "\n  " + self.END)
        self.assertIn("untagged", V.render_svg_body(b3a))
        self.assertEqual(self._n5(b3a), "fail")
        self.assertEqual(self._i4(b3a), "fail")
        # braces inside strings, templates and regex literals do not count; unbalanced bodies fail closed
        ok = self._poster(self.END, 'const z = "}{" + `}${"{"}` + /[}]/.source;\n  ' + self.END)
        self.assertIn("return parts.join", V.render_svg_body(ok))
        self.assertEqual(V.render_svg_body("export function renderSvg(a) {\n  if (a) {\n"), "")
        self.assertEqual(V.render_svg_body("no function here"), "")

    # ---- D2-I-3: identifier escapes, global lookups, dangerous schemes
    def test_b4_hygiene_escapes_globals_and_schemes(self):
        probes = {
            "B4a": '\nconst u = "//evil.example/p.js";\n', "B4a2": "\nconst u = '//cdn.example/x';\n",
            "B4a3": "\nconst u = `//evil.example`;\n",
            "B4b": '\nconst u = "javascript:alert(1)";\n', "B4i": '\nconst u = "data:text/html,<b>x</b>";\n',
            "blob": '\nconst u = "blob:abc";\n', "svgdata": '\nconst u = "DATA:image/svg+xml,<svg/>";\n',
            "B4c": '\nconst g = f\\u0065tch;\n', "B4d": '\nconst r = ev\\u0061l("2+2");\n',
            "B4c2": '\nconst g = \\u{66}etch;\n',
            "B4e": '\nglobalThis["fet" + "ch"]("x");\n', "B4f": '\nglobalThis["Func" + "tion"]("return 1")();\n',
            "B4h": '\nglobalThis["\\x66etch"]("x");\n', "window": '\nwindow["fet" + "ch"]("x");\n',
            "self": '\nself["fet" + "ch"]("x");\n', "Reflect": '\nReflect.get(Object, "x");\n',
            "Proxy": '\nconst p = new Proxy({}, {});\n',
            "B4g": '\nconst F = (() => 0).constructor;\n', "B4g2": '\nconst F = (() => 0)["constructor"];\n',
            "B4g3": "\nconst F = [][ 'constructor' ][`constructor`];\n", "B4g4": "\nconst F = x. constructor;\n",
        }
        self.assertEqual(self._hyg(POSTER), "pass")
        for probe, extra in probes.items():
            self.assertEqual(self._hyg(POSTER + extra), "fail", probe)
        # escapes inside string / regex literals, a class constructor and the words inside comments are fine
        for extra in ('\nconst s = "\\u2026\\x41";\n', "\nconst r = /\\u0041\\x41/;\n",
                      "\nclass B { constructor(m) { this.m = m; } }\n", "\n// window self Proxy\n",
                      '\nconst n = "a//b";\n'):
            self.assertEqual(self._hyg(POSTER + extra), "pass", extra)

    # ---- D2-I-4: hex outside COLORS, opacity / stroke / colour functions, <text> must be a backtick template
    def test_b5_paint_guards(self):
        rx = 'rx="24" fill="${color(e.fill)}"'
        probes = {
            "B5a": (rx, 'rx="24" fill-opacity="0.05" fill="${color(e.fill)}"'),
            "B5b": (rx, 'rx="24" opacity="0.05" fill="${color(e.fill)}"'),
            "B5c": (rx, 'rx="24" stroke="${color(e.fill)}" fill="${color(e.fill)}"'),
            "B5c2": (rx, 'rx="24" filter="rgb(255,248,239)" fill="${color(e.fill)}"'),
            "B5c3": (rx, 'rx="24" fill="${color(e.fill)}" data-x="${var (1)}"'),
            "stop": (rx, 'rx="24" stop-color="${color(e.fill)}" fill="${color(e.fill)}"'),
            "B5d": ("fill: COLORS.bar,", 'fill: "#f0e8e0",'),
            "B5d2": ("const LANG_INDEX", 'const SHADE = "#F0E8E0";\nconst LANG_INDEX'),
            "B5f": (self.END, 'const c2 = "#" + "f0e8e0";\n  ' + self.END),
            "B5g": (self.END, "const c2 = '#' + 'f0e8e0';\n  " + self.END),
        }
        self.assertEqual(self._n5(POSTER), "pass")
        for probe, (old, new) in probes.items():
            self.assertEqual(self._n5(self._poster(old, new)), "fail", probe)

    def test_b6_b8_text_tags_and_foreign_content(self):
        lines = POSTER.split("\n")
        idx = [i for i, ln in enumerate(lines) if ln.lstrip().startswith("parts.push(`<text x=\"${num(e.x)}\" y=\"${num(e.y)}\" font-family")]
        self.assertEqual(len(idx), 1)
        b6a_lines = list(lines)
        b6a_lines[idx[0]] = b6a_lines[idx[0]].replace("`", "'")
        b6a = "\n".join(b6a_lines)
        self.assertNotEqual(b6a, POSTER)
        probes = {
            "B6a": b6a,
            "B6a2": self._poster(self.END, "parts.push(\"`<text x=\\\"1\\\" ${lng}>x</text>`\");\n  " + self.END),
            "B8c": self._poster('<text x="${num(e.x)}" y="${num(e.y)}" font-family', '<TEXT x="${num(e.x)}" y="${num(e.y)}" font-family'),
            "B6b": self._poster(self.END, "parts.push(`<foreignObject><div>untagged</div></foreignObject>`);\n  " + self.END),
            "script": self._poster(self.END, "parts.push(`<script>1</script>`);\n  " + self.END),
            "B6d": self._poster(' role="img" aria-labelledby="${tid}"', ' aria-hidden="true" role="img" aria-labelledby="${tid}"'),
            "B6d2": self._poster('<text x="${num(e.x)}" y="${num(e.y)}" font-family',
                                 '<text aria-hidden="true" x="${num(e.x)}" y="${num(e.y)}" font-family'),
        }
        self.assertEqual(self._i4(POSTER), "pass")
        for probe, bad in probes.items():
            self.assertEqual(self._i4(bad), "fail", probe)

    # ---- D2-N-1: only the declared keys per language
    def test_b7_strings_extra_keys_refused(self):
        for probe, key in (("B7a", "__proto__"), ("B7b", "extra"), ("story", "story")):
            bad = self._poster('photo: "Photo",', 'photo: "Photo", %s: "x",' % key)
            with self.assertRaises(ValueError, msg=probe):
                V.poster_strings(bad)
            self.assertEqual(self._i3(bad), "fail", probe)
        self.assertEqual(V.poster_strings(POSTER)["en"]["ageYears"], "{n} years old")

    # ---- D2-N-3: the raw table text is read from the comment-stripped code
    def test_n3_strings_block_from_stripped_code(self):
        decoy = "/* export const STRINGS = deepFreeze({ en: {} \n}); */\n"
        bad = self._poster("export const STRINGS = deepFreeze({", decoy + "export const STRINGS = deepFreeze({")
        table = V.strings_block(V.strip_js_comments(bad))
        self.assertIn("Care fund goal", table)
        self.assertEqual(self._i3(bad), "pass")
        drift = self._poster('photo: "Photo",', 'photo: "Photo", /* medical */')
        self.assertEqual(self._i3(drift), "pass")  # a comment is not shipped text
        self.assertEqual(self._i3(self._poster('photo: "Photo",', 'photo: "Medical photo",')), "fail")


class TestDelta4(unittest.TestCase):
    """Delta-3 blind-review probes (D3-I-1..4, D3-N-1..4): each one slipped past 6c90e0f78778 and fails closed now,
    while the unmodified shipped poster still passes every check (0 false positives)."""

    NAME = "src/web_v521/poster_v521.js"
    I4 = "i4_svg_accessible_name_and_lang"
    END = 'parts.push("</svg>");'
    HEAD = "/** Self-contained SVG string: escaped text, generic font, no external references. */"
    BAD_MARKUP = TestDelta3.BAD_MARKUP
    TITLE = '`<title id="${tid}" ${lng}>${title}</title>`]'
    LNG = 'const lng = `lang="${tag}" xml:lang="${tag}"`;'
    TEXT = 'parts.push(`<text x="${num(e.x)}" y="${num(e.y)}" font-family'

    def _poster(self, old, new):
        self.assertEqual(POSTER.count(old), 1, old)
        return POSTER.replace(old, new, 1)

    def _hyg(self, text):
        return V.check_hygiene({self.NAME: text})[0]["status"]

    def _n5(self, text):
        return V.check_n5(text)[0][0]["status"]

    def _i4(self, text):
        return _status(V.check_i4(text), self.I4)

    def _i3(self, text):
        return _status(V.check_i3(text), "i3_parity")

    def _all(self, text):
        return {"hygiene": self._hyg(text), "n5": self._n5(text), "i4": self._i4(text), "i3": self._i3(text)}

    def test_shipped_poster_zero_false_positives(self):
        self.assertEqual(set(self._all(POSTER).values()), {"pass"})
        code, masked = V.strip_js_comments_pair(POSTER)
        self.assertEqual((code, masked), (V.strip_js_comments(POSTER), V.strip_js_comments(POSTER, mask=True)))
        self.assertEqual(len(code), len(masked))
        for head in ("export function renderSvg(", "export const STRINGS = deepFreeze({", "export const COLORS = Object.freeze({"):
            self.assertEqual(masked.count(head), 1, head)
        self.assertEqual(V.poster_colors(POSTER), {"bg": "#fff8ef", "ink": "#2b2118", "accent": "#c2410c", "bar": "#b48563",
                                                   "fill": "#052e16", "muted": "#6b5b4d", "photo": "#e7ddd3"})
        self.assertLess(POSTER.count("("), V.JS_MAX_TOKENS)
        self.assertEqual(V._svg_file_problems(code), [])

    # ---- D3-I-1: regex after default / debugger / break / continue / for await (...), balanced-paren flood
    def test_c1_regex_start_keywords(self):
        S = V.strip_js_comments
        tail = '/[/*]/; fetch("x"); //*/\n'
        for pre in ("export default ", "debugger\n", "for await (const _ of [1]) ", "if (0) for (;;) { break\n",
                    "if (0) for (;;) { continue\n", "for /*c*/ await (const _ of [1]) ", "x = 1; default: "):
            self.assertIn('fetch("x")', S(pre + tail), pre)
        probes = {
            "C1a": "\nexport default /[/*]/; fetch(\"x\"); //*/\n",
            "C1b": "\ndebugger\n/[/*]/; fetch(\"x\"); //*/\n",
            "C1c": "\nasync function _f() { for await (const _ of [1]) /[/*]/; fetch(\"x\"); //*/\n}\n",
            "C1d": "\nif (0) for (;;) { break\n/[/*]/; } fetch(\"x\"); //*/\n",
            "C1d2": "\nif (0) for (;;) { continue\n/[/*]/; } fetch(\"x\"); //*/\n",
        }
        for probe, extra in probes.items():
            self.assertEqual(self._hyg(POSTER + extra), "fail", probe)
        c1e = self._poster(self.END, "debugger\n/[/*]/; " + self.BAD_MARKUP + " //*/\n  " + self.END)
        self.assertIn("untagged", V.render_svg_body(c1e))
        self.assertEqual(self._n5(c1e), "fail")
        self.assertEqual(self._i4(c1e), "fail")
        # still division: a property named like a keyword, and `await (...)` that is not a for-await header
        self.assertEqual(S("q = x.default / 2 // c\n"), "q = x.default / 2 \n")
        self.assertEqual(S("q = x.break / 2 // c\n"), "q = x.break / 2 \n")
        self.assertEqual(S("q = await (a) / 2 // c\n"), "q = await (a) / 2 \n")
        self.assertEqual(S("q = x.for await (a) / 2 // c\n"), "q = x.for await (a) / 2 \n")

    def test_c1_balanced_paren_flood_capped(self):
        flood = "()" * (72 * 1024 // 2)
        with self.assertRaises(ValueError):
            V.strip_js_comments_pair(flood)
        ok = "()" * (V.JS_MAX_TOKENS // 2)
        self.assertEqual(V.strip_js_comments(ok), ok)
        fns = (V.strip_js_comments_pair, V.check_i4, V.check_n5, V.check_i3,
               lambda t: V.check_hygiene({self.NAME: t}))
        for fn in fns:
            best = None
            for _ in range(3):
                t0 = time.process_time()
                try:
                    fn(flood)
                except ValueError:
                    pass
                dt = (time.process_time() - t0) * 1000.0
                best = dt if best is None else min(best, dt)
            self.assertLess(best, 40.0, fn)
        self.assertEqual(self._hyg(POSTER + "\n" + flood + "\n"), "fail")

    # ---- D3-I-2: headers located on masked code and unique; file-wide SVG invariants
    def test_c2_headers_on_masked_code(self):
        decoy_rs = 'const _decoy_rs = "export function renderSvg(";\nfunction _stopper() {}\n'
        c2a = self._poster(self.HEAD, decoy_rs + self.HEAD).replace(self.END, self.BAD_MARKUP + "\n  " + self.END, 1)
        self.assertIn("untagged", V.render_svg_body(c2a))
        self.assertEqual(self._n5(c2a), "fail")
        self.assertEqual(self._i4(c2a), "fail")
        self.assertEqual(set(self._all(self._poster(self.HEAD, decoy_rs + self.HEAD)).values()), {"pass"})
        # a second real header is ambiguous: refused
        dup = self._poster(self.HEAD, "export function renderSvg(a) { return a; }\n" + self.HEAD)
        self.assertEqual(V.render_svg_body(dup), "")
        self.assertEqual(self._i4(dup), "fail")
        self.assertEqual(self._n5(dup), "fail")
        # default parameter values may hold braces: matching starts after the parameter list
        dflt = self._poster("export function renderSvg(layout, opts) {", "export function renderSvg(layout, opts = {}) {")
        self.assertTrue(V.render_svg_body(dflt).endswith('return parts.join("");\n}'))
        # C2c: a template decoy STRINGS header before a drifted real table
        sh = "export const STRINGS = deepFreeze({"
        decoy = "const _d = `" + sh + ' en: Object.freeze({ goal: "Care fund goal: {goal}" }) });`;\n'
        c2c = self._poster(sh, decoy + sh).replace('goal: "Care fund goal: {goal}",', 'goal: "Medical fund goal: {goal}",', 1)
        self.assertEqual(self._i3(c2c), "fail")
        self.assertEqual(self._i3(self._poster(sh, decoy + sh)), "pass")
        with self.assertRaises(ValueError):
            V.poster_strings(self._poster(sh, "export const STRINGS = deepFreeze({ en: {} });\n" + sh))

    def test_c2b_helper_outside_render_svg(self):
        helpers = {
            "white_fill": "'<rect fill=\"white\"/>'", "opacity": "'<rect fill-opacity=\"0.05\"/>'",
            "style": "'<rect style=\"x\"/>'", "untagged_text": "'<text>untagged</text>'",
            "foreign": "'<foreignObject></foreignObject>'", "title": "'<title>x</title>'",
            "rgb": "'<rect filter=\"rgb(1,2,3)\"/>'",
        }
        for probe, lit in helpers.items():
            bad = self._poster(self.HEAD, "function _extraBadge() { return %s; }\n%s" % (lit, self.HEAD))
            bad = bad.replace(self.END, "parts.push(_extraBadge());\n  " + self.END, 1)
            self.assertIn("fail", (self._n5(bad), self._i4(bad)), probe)
        for probe, lit in (("white_fill", helpers["white_fill"]), ("opacity", helpers["opacity"]),
                           ("style", helpers["style"]), ("rgb", helpers["rgb"]), ("foreign", helpers["foreign"])):
            bad = self._poster(self.HEAD, "function _extraBadge() { return %s; }\n%s" % (lit, self.HEAD))
            self.assertEqual(self._n5(bad), "fail", probe)
        for probe in ("untagged_text", "foreign", "title"):
            bad = self._poster(self.HEAD, "function _extraBadge() { return %s; }\n%s" % (helpers[probe], self.HEAD))
            self.assertEqual(self._i4(bad), "fail", probe)

    # ---- D3-I-3: COLORS parsed from comment-stripped code, exact key set, audited COLORS.<key> fills
    def test_c4_colors_strict(self):
        c4a = self._poster('bar: "#b48563",', 'bar: "#f0e8e0", /* bar: "#b48563", */')
        self.assertEqual(V.poster_colors(c4a)["bar"], "#f0e8e0")
        self.assertEqual(self._n5(c4a), "fail")
        bad_tables = {
            "C4b": ('photo: "#e7ddd3" });', 'photo: "#e7ddd3", sneak: "#f0e8e0" });'),
            "dup": ('photo: "#e7ddd3" });', 'photo: "#e7ddd3", bar: "#b48563" });'),
            "missing": ('muted: "#6b5b4d", photo: "#e7ddd3" });', 'muted: "#6b5b4d" });'),
            "expr": ('bar: "#b48563",', 'bar: "#b4" + "8563",'),
            "upper": ('bar: "#b48563",', 'bar: "#B48563",'),
            "short": ('bar: "#b48563",', 'bar: "#b48",'),
            "quoted_key": ('bar: "#b48563",', '"bar": "#b48563",'),
            "trailing": ('photo: "#e7ddd3" });', 'photo: "#e7ddd3" }), x;'),
            "decoy_dup_header": ("export const COLORS = Object.freeze({",
                                 'export const COLORS = Object.freeze({ bg: "#fff8ef" });\nexport const COLORS = Object.freeze({'),
        }
        for probe, (old, new) in bad_tables.items():
            bad = self._poster(old, new)
            with self.assertRaises(ValueError, msg=probe):
                V.poster_colors(bad)
            self.assertEqual(self._n5(bad), "fail", probe)
        c4b2 = self._poster('fill="${color(COLORS.muted)}"', 'fill="${color(COLORS.sneak)}"')
        self.assertEqual(self._n5(c4b2), "fail")
        c4b3 = self._poster('photo: "#e7ddd3" });', 'photo: "#e7ddd3", sneak: "#f0e8e0" });')
        c4b3 = c4b3.replace("fill: COLORS.bar,", "fill: COLORS.sneak,", 1)
        self.assertIn("fill: COLORS.sneak,", c4b3)
        self.assertEqual(self._n5(c4b3), "fail")
        # a COLORS header spelled inside a string is masked out and does not count
        decoy = self._poster(self.HEAD, 'const _c = "export const COLORS = Object.freeze({";\n' + self.HEAD)
        self.assertEqual(self._n5(decoy), "pass")

    def test_c4e_declarative_paint_elements(self):
        for el in ('<set attributeName="fill" to="white"/>', '<animate attributeName="fill" to="white"/>',
                   '<animateColor attributeName="fill"/>', '<use href="#a"/>', "<iframe></iframe>",
                   "<SET attributeName=\"fill\"/>"):
            bad = self._poster(self.END, "parts.push(`%s`);\n  %s" % (el, self.END))
            self.assertEqual(self._n5(bad), "fail", el)
            self.assertEqual(self._i4(bad), "fail", el)

    # ---- D3-I-4: <title> exact and untagged, lng declared once at depth 1, no tagged templates
    def test_c5_title_lng_and_tagged_templates(self):
        probes = {
            "C5a": (self.TITLE, "'<title id=\"${tid}\" ${lng}>${title}</title>']"),
            "C5a2": (self.TITLE, '`<title id="${tid}" ${lng}>${title}</title>`, `<title>x</title>`]'),
            "C5a3": (self.TITLE, '_raw`<title id="${tid}" ${lng}>${title}</title>`]'),
            "C5a4": (self.TITLE, '"<title id=\\"${tid}\\" ${lng}>" + title + "</title>"]'),
            "C5b": (self.LNG, 'const lng = ""; if (false) { ' + self.LNG + " }"),
            "C5b2": (self.LNG, "{ " + self.LNG + " }"),
            "C5b3": (self.LNG, self.LNG + " let lng2 = 1; { let lng = 0; }"),
            "C5c": (self.TEXT, 'parts.push(_raw`<text x="${num(e.x)}" y="${num(e.y)}" font-family'),
            "C5c2": (self.TEXT, 'parts.push(String.raw /* c */ `<text x="${num(e.x)}" y="${num(e.y)}" font-family'),
            "C5c3": ("const parts = [`<svg", "const parts = [_raw`<svg"),
            "C5c4": (self.TEXT, 'parts.push((t)\n`<text x="${num(e.x)}" y="${num(e.y)}" font-family'),
            "C5d": ('font-family="sans-serif" font-size="${dim(e.size)}"',
                    'font-family="sans-serif" font-size="1" font-size="${dim(e.size)}"'),
            "C5d2": ('font-family="sans-serif" font-size="${dim(e.size)}"', "font-family=sans-serif font-size=\"${dim(e.size)}\""),
            "C5g": ("const tid = titleIdFor(layout, opts);", 'const tid = "x";'),
            "C5g2": ("const tid = titleIdFor(layout, opts);", "const tid = titleIdFor(layout, opts); { const tid = 1; }"),
            "lng_param": (self.END, "[1].map((lng) => lng);\n  " + self.END),
        }
        self.assertEqual(self._i4(POSTER), "pass")
        for probe, (old, new) in probes.items():
            self.assertEqual(self._i4(self._poster(old, new)), "fail", probe)
        # an untagged template after `(`, `[` or `,` is fine; whitespace and comments before the backtick are skipped
        self.assertTrue(V._opens_template("x(` a`", 2))
        self.assertTrue(V._opens_template("[ /**/ ` a`".replace("/**/", "    "), 7))
        self.assertFalse(V._opens_template("f ` a`", 2))
        self.assertFalse(V._opens_template("a] ` a`", 3))
        self.assertFalse(V._opens_template("a)\n` a`", 3))

    # ---- D3-N-1 / D3-N-2: constructor words, Node globals, spaced protocol-relative URLs, more schemes
    def test_c3_hygiene_nits(self):
        probes = {
            "C3a": "\nconst { constructor: F } = () => 0;\n", "C3a2": "\nconst o = { constructor };\n",
            "C3a3": "\nconst F = constructor;\n",
            "C3c": '\nglobal.fetch2("x");\n', "C3d": '\nprocess.getBuiltinModule("x");\n',
            "C3g": '\nconst u = " //evil.example/p.js";\n', "C3g2": "\nconst u = `\n//evil.example`;\n",
            "C3g3": "\nconst u = '\t//cdn.example';\n",
            "C3h": '\nconst u = "data:application/xhtml+xml,<b>x</b>";\n', "vbs": '\nconst u = "VBScript:msgbox(1)";\n',
        }
        for probe, extra in probes.items():
            self.assertEqual(self._hyg(POSTER + extra), "fail", probe)
        for extra in ("\nclass B { constructor(m) { this.m = m; } }\n", "\nclass C {\n  constructor() {}\n}\n",
                      "\n// constructor global process\n",
                      "\nconst globalish = 1; const processed = 2;\n"):
            self.assertEqual(self._hyg(POSTER + extra), "pass", extra)

    def test_redos_report_has_delta4_probes(self):
        code, rep = V.redos_report(8)
        self.assertEqual(code, 0, rep)
        for probe in ("balanced_parens", "export_default_rx", "debugger_rx", "for_await_rx", "break_rx", "svg_text_tags"):
            self.assertIn(probe, rep["probes"])
        for f in ("strip_js_comments", "check_i4", "check_n5", "check_hygiene", "poster_strings"):
            self.assertIn(f, rep["per_function_max_ms"])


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

    def test_n3_unwrapped_table_without_thead_fails(self):
        with tempfile.TemporaryDirectory() as d:
            self._copy(d)
            p = os.path.join(d, "web", "v52", "index.html")
            with open(p, encoding="utf-8") as f:
                html = f.read()
            # inserted before the first table, so a later table's </thead> cannot be borrowed
            i = html.index('<p id="urgent-status">')
            for extra in ("<table><tr><td>a</td></tr></table>\n",
                          "<table><thead><tr><th>a</th><th>b</th><th>c</th></tr></thead></table>\n"):
                with open(p, "w", encoding="utf-8") as f:
                    f.write(html[:i] + extra + html[i:])
                res, _ = V.check_layout(d, POSTER)
                self.assertEqual(_status(res, "i5_tables"), "fail", extra)
            with open(p, "w", encoding="utf-8") as f:
                f.write(html[:i] + "<table><thead><tr><th>a</th></tr></thead></table>\n" + html[i:])
            res, _ = V.check_layout(d, POSTER)
            self.assertEqual(_status(res, "i5_tables"), "pass")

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
        self.assertLess(rep["wall_max_ms"], 40.0)
        self.assertEqual(rep["kib"], 72)
        for f in ("check_i3", "check_i4", "check_walkthrough", "walk_prose", "check_hygiene"):
            self.assertIn(f, rep["per_function_max_ms"])
            self.assertIn(f, rep["per_function_wall_max_ms"])


if __name__ == "__main__":
    unittest.main()
