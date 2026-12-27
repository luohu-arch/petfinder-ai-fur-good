"""Offline tests for scripts/v521_demo_video_pack.py (stdlib unittest only, 0 network, 0 subprocess).

The real checkout is checked in place. The competition train.csv lives outside the repository and is optional
(env V521_TRAIN_CSV): without it the id leak check must report `not_run`, never `pass`. Every negative case mutates an
in-memory copy of the script or writes under a temporary directory, never a repository file.
"""

import contextlib
import importlib.util
import io
import json
import os
import tempfile
import time
import sys
import unittest
from pathlib import Path

sys.dont_write_bytecode = True

COMP = Path(__file__).resolve().parent.parent
SCRIPT = COMP / "scripts" / "v521_demo_video_pack.py"


def _load():
    spec = importlib.util.spec_from_file_location("v521_demo_video_pack_ut", str(SCRIPT))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


P = _load()
TEXTS, DIGESTS = P.load_repo(str(COMP))
MD = TEXTS[P.SCRIPT_REL]


def _status(checks, name):
    for c in checks:
        if c["check"] == name:
            return c["status"]
    raise KeyError(name)


def _detail(checks, name):
    for c in checks:
        if c["check"] == name:
            return c["detail"]
    raise KeyError(name)


def _doc(md):
    checks, _ = P.check_script_doc(md, TEXTS)
    return checks


def _json_sub(md, old, new):
    """Replace text inside the JSON block only (so the prose mirror is untouched unless the test wants it)."""
    start = md.index("```json\n")
    end = md.index("\n```", start + 8)
    block = md[start:end]
    if old not in block:
        raise ValueError("probe text not in JSON block: %r" % old)
    return md[:start] + block.replace(old, new, 1) + md[end:]


def _main(argv):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = P.main(argv)
    return code, out.getvalue(), err.getvalue()


class HappyPath(unittest.TestCase):
    def test_real_checkout(self):
        train = os.environ.get("V521_TRAIN_CSV")
        ids = P.load_train_ids(train) if train else None
        code, rep, srt, manifest = P.run(str(COMP), ids)
        failed = [c for c in rep["checks"] if c["status"] == "fail"]
        self.assertEqual(failed, [])
        if train:
            self.assertEqual((code, rep["verdict"]), (0, "V521_DEMO_PACK_GO"))
            self.assertEqual(_status(rep["checks"], "leaks_ids"), "pass")
        else:
            self.assertEqual((code, rep["verdict"]), (3, "V521_DEMO_PACK_INCOMPLETE"))
            self.assertEqual(_status(rep["checks"], "leaks_ids"), "not_run")
        self.assertEqual(rep["video"]["total_s"], "172.5")
        self.assertEqual(rep["video"]["words"], 409)
        self.assertEqual(rep["video"]["wpm"], "144.8")
        self.assertEqual(rep["writeup"], {"words": 1481, "diff_words": 1039})
        self.assertIsNotNone(srt)
        self.assertEqual(manifest["captions"]["sha256"], P.sha256_hex(srt.encode("utf-8")))

    def test_doc_checks_all_pass(self):
        checks = _doc(MD)
        self.assertEqual([c for c in checks if c["status"] != "pass"], [])
        names = [c["check"] for c in checks]
        for n in ("script_parse", "shot_timing", "duration", "wpm", "chapters", "doc_mirror", "metric_pins",
                  "numbers_sourced", "phrases", "judge_leap", "urls"):
            self.assertIn(n, names)

    def test_deterministic_outputs(self):
        a = P.run(str(COMP))
        b = P.run(str(COMP))
        self.assertEqual(a[2], b[2])
        self.assertEqual(P.canonical_json(a[3]), P.canonical_json(b[3]))
        self.assertEqual(P.canonical_json(a[1]), P.canonical_json(b[1]))

    def test_srt_shape(self):
        script = P.parse_script(MD)
        srt = P.build_srt(script["shots"])
        cues = P.parse_srt(srt)
        self.assertEqual(len(cues), 41)
        self.assertEqual(cues[0][0], 3000)
        self.assertEqual(cues[-1][1], 172500)
        prev = 0
        for a, b, lines in cues:
            self.assertGreater(b, a)
            self.assertGreaterEqual(a, prev)
            prev = b
            self.assertLessEqual(len(lines), 2)
            for ln in lines:
                self.assertLessEqual(len(ln), P.MAX_LINE)
        words = sum(len(" ".join(c[2]).split()) for c in cues)
        self.assertEqual(words, 409)
        self.assertTrue(srt.startswith("1\n00:00:03,000 --> "))
        self.assertEqual(P.check_captions(script["shots"], srt)[0]["status"], "pass")

    def test_manifest_release_pack(self):
        _, _, _, manifest = P.run(str(COMP))
        rp = manifest["release_pack"]
        self.assertEqual(rp["frozen_v52"], P.FROZEN_V52)
        self.assertEqual(rp["frozen_v521"], P.FROZEN_V521)
        self.assertEqual(rp["web_tree"], {"files": 46, "sha256": P.WEB_TREE_DIGEST})
        self.assertEqual(rp["writeup_v521"]["words"], 1481)
        self.assertFalse(rp["video_binary_committed"])
        self.assertFalse(manifest["judge_leap"]["shown_in_video"])
        self.assertEqual([s["id"] for s in manifest["shots"]], ["S%02d" % i for i in range(11)])
        self.assertEqual(manifest["total_s"], "172.5")


class DurationAndTiming(unittest.TestCase):
    def test_over_180_seconds(self):
        md = _json_sub(MD, '"start": "161.5", "end": "172.5"', '"start": "161.5", "end": "181.0"')
        checks = _doc(md)
        self.assertEqual(_status(checks, "duration"), "fail")

    def test_exactly_180_is_allowed_by_duration(self):
        shots = P.parse_script(MD)["shots"]
        shots[-1] = dict(shots[-1], end=1800)
        self.assertEqual(P.check_timing(shots)[1]["status"], "pass")
        shots[-1] = dict(shots[-1], end=1801)
        self.assertEqual(P.check_timing(shots)[1]["status"], "fail")

    def test_overlapping_shot(self):
        md = _json_sub(MD, '"start": "69.5"', '"start": "68.0"')
        checks = _doc(md)
        self.assertEqual(_status(checks, "shot_timing"), "fail")
        self.assertIn("overlaps", _detail(checks, "shot_timing"))

    def test_non_monotonic_shot(self):
        md = _json_sub(MD, '"start": "69.5"', '"start": "10.0"')
        checks = _doc(md)
        self.assertEqual(_status(checks, "shot_timing"), "fail")
        self.assertIn("non-monotonic", _detail(checks, "shot_timing"))

    def test_end_before_start(self):
        md = _json_sub(MD, '"start": "0.0", "end": "3.0"', '"start": "0.0", "end": "0.0"')
        self.assertEqual(_status(_doc(md), "shot_timing"), "fail")

    def test_first_shot_must_start_at_zero(self):
        md = _json_sub(MD, '"start": "0.0", "end": "3.0"', '"start": "1.0", "end": "3.0"')
        self.assertEqual(_status(_doc(md), "shot_timing"), "fail")

    def test_bad_time_format(self):
        for bad in ('"3"', '"3.00"', '3.0', '"-1.0"', '"3.0 "'):
            md = _json_sub(MD, '"end": "3.0"', '"end": %s' % bad)
            self.assertEqual(_status(_doc(md), "script_parse"), "fail", bad)


class Wpm(unittest.TestCase):
    def test_too_fast(self):
        md = _json_sub(MD, '"end": "36.5"', '"end": "30.0"')
        md = _json_sub(md, '"start": "36.5"', '"start": "30.0"')
        checks = _doc(md)
        self.assertEqual(_status(checks, "wpm"), "fail")
        self.assertIn("S02", _detail(checks, "wpm"))

    def test_too_slow(self):
        md = _json_sub(MD, '"end": "36.5"', '"end": "46.5"')
        md = _json_sub(md, '"start": "36.5"', '"start": "46.5"')
        self.assertEqual(_status(_doc(md), "wpm"), "fail")

    def test_long_silence(self):
        shots = P.parse_script(MD)["shots"]
        shots[0] = dict(shots[0], end=60)
        self.assertEqual(P.check_wpm(shots)[0]["status"], "fail")

    def test_bounds_are_inclusive(self):
        shot = {"id": "S00", "chapter": "x", "start": 0, "end": 600, "visual": "v", "onscreen": "o",
                "narration": " ".join(["w"] * 120)}
        self.assertEqual(P.check_wpm([shot])[0]["status"], "pass")
        shot["narration"] = " ".join(["w"] * 165)
        self.assertEqual(P.check_wpm([shot])[0]["status"], "pass")
        shot["narration"] = " ".join(["w"] * 166)
        self.assertEqual(P.check_wpm([shot])[0]["status"], "fail")
        shot["narration"] = " ".join(["w"] * 119)
        self.assertEqual(P.check_wpm([shot])[0]["status"], "fail")


class Chapters(unittest.TestCase):
    def test_missing_chapter(self):
        md = _json_sub(MD, '"chapter": "poster"', '"chapter": "hook"')
        self.assertEqual(_status(_doc(md), "chapters"), "fail")

    def test_out_of_order(self):
        md = _json_sub(MD, '"chapter": "pilot"', '"chapter": "held_back"')
        self.assertEqual(_status(_doc(md), "chapters"), "fail")

    def test_prose_mirror_drift(self):
        row = "| S06 | 89.5 | 112.5 | held_back | "
        md = MD.replace(row + "Evidence tab:", row + "Impact tab:")
        self.assertNotEqual(md, MD)
        self.assertEqual(_status(_doc(md), "doc_mirror"), "fail")
        md = MD.replace("Narration: Every entry shown is synthetic.", "Narration: Every entry is synthetic.")
        self.assertNotEqual(md, MD)
        self.assertEqual(_status(_doc(md), "doc_mirror"), "fail")

    def test_title_and_recipe_follow_duration(self):
        md = MD.replace("(172.5 s, under 3:00)", "(170.0 s, under 3:00)", 1)
        self.assertEqual(_status(_doc(md), "doc_mirror"), "fail")
        md = MD.replace("-t 172.5 ", "-t 179.0 ")
        self.assertEqual(_status(_doc(md), "doc_mirror"), "fail")


class Metrics(unittest.TestCase):
    def test_metric_drift(self):
        md = _json_sub(MD, "holds 42.3% of all", "holds 43.2% of all")
        checks = _doc(md)
        self.assertEqual(_status(checks, "numbers_sourced"), "fail")
        self.assertIn("43.2", _detail(checks, "numbers_sourced"))

    def test_pin_removed(self):
        md = _json_sub(MD, "slope 1.169, ECE 0.0161", "slope 1.169, ECE low")
        self.assertEqual(_status(_doc(md), "metric_pins"), "fail")

    def test_pin_must_be_in_source(self):
        texts = dict(TEXTS)
        texts[P.WRITEUP_REL] = texts[P.WRITEUP_REL].replace("119.8", "120.0")
        checks, _ = P.check_script_doc(MD, texts)
        self.assertEqual(_status(checks, "metric_pins"), "fail")

    def test_fabricated_number_in_visual(self):
        md = _json_sub(MD, "Evidence tab: the three-row", "Evidence tab: the 9,876-row")
        self.assertEqual(_status(_doc(md), "numbers_sourced"), "fail")

    def test_number_tokens(self):
        toks = P.number_tokens("v5.2.1 RM250 xRM5 R3 (28%) $0.0847 1,000 2.117x bf84f90a4bc8 HOLD_V531_GATE "
                               "-4.7 pp 4/5 Kokoro-82M 20261227.")
        self.assertEqual(toks, ["250", "28", "0.0847", "1,000", "2.117", "4.7", "4", "5", "82", "20261227"])

    def test_rubric_score_never_shown(self):
        md = _json_sub(MD, "What changed in v5.2.1, with zero retraining:", "From 79 to 89, with zero retraining:")
        checks = _doc(md)
        self.assertEqual(_status(checks, "phrases"), "fail")
        md = _json_sub(MD, '"onscreen": "v5.2.1: 0 retraining', '"onscreen": "v5.2.1: 0 retraining, 86/100')
        self.assertEqual(_status(_doc(md), "phrases"), "fail")

    def test_judge_leap_block(self):
        md = _json_sub(MD, '"shown_in_video": false', '"shown_in_video": true')
        self.assertEqual(_status(_doc(md), "judge_leap"), "fail")
        md = _json_sub(MD, '"rubric_after_high": 89', '"rubric_after_high": 92')
        self.assertEqual(_status(_doc(md), "judge_leap"), "fail")
        md = _json_sub(MD, '"rubric_before": 79', '"rubric_before": 79.0')
        self.assertEqual(_status(_doc(md), "judge_leap"), "fail")

    def test_pilot_phrases_required(self):
        md = _json_sub(MD, "in a stepped rollout, so earlier", "gradually, so earlier")
        md = _json_sub(md, "Stepped rollout | Primary", "Rollout | Primary")
        checks = _doc(md)
        self.assertEqual(_status(checks, "phrases"), "fail")
        self.assertIn("stepped rollout", _detail(checks, "phrases"))

    def test_voice_disclosure_required(self):
        md = _json_sub(MD, "The narration is an offline synthetic voice.", "The narration is a voice.")
        md = _json_sub(md, "Narration: offline synthetic voice (Kokoro", "Narration: voice (Kokoro")
        self.assertEqual(_status(_doc(md), "phrases"), "fail")

    def test_narrow_funding_wording_forbidden(self):
        md = _json_sub(MD, "with a care fund line in all three.", "with a care fund line for medical bills.")
        self.assertEqual(_status(_doc(md), "phrases"), "fail")


class Urls(unittest.TestCase):
    def test_http_scheme(self):
        md = MD + "\nSee http" + "://example.org/x\n"
        checks = _doc(md)
        self.assertEqual(_status(checks, "urls"), "fail")

    def test_unpinned_https(self):
        md = MD.replace("/petfinder-v51-cpu-repro", "/petfinder-v51-cpu-repro-v2")
        self.assertEqual(_status(_doc(md), "urls"), "fail")

    def test_other_schemes(self):
        for s in ("java" + "script:alert(1)", "file:" + "///etc/passwd", "da" + "ta:text/html,x", "vb" + "script:x"):
            self.assertEqual(_status(_doc(MD + "\n" + s + "\n"), "urls"), "fail", s)

    def test_url_hits(self):
        self.assertEqual(P.url_hits("a https" + "://x.org/a). b"), ["https" + "://x.org/a"])


class ScriptParse(unittest.TestCase):
    def test_duplicate_key(self):
        md = _json_sub(MD, '"title": "AI Fur Good v5.2.1 demo",', '"title": "a", "title": "b",')
        self.assertEqual(_status(_doc(md), "script_parse"), "fail")

    def test_two_json_blocks(self):
        md = MD + "\n```json\n{}\n```\n"
        self.assertEqual(_status(_doc(md), "script_parse"), "fail")

    def test_no_json_block(self):
        md = MD.replace("```json\n", "```text\n")
        self.assertEqual(_status(_doc(md), "script_parse"), "fail")

    def test_nan_and_extra_keys(self):
        md = _json_sub(MD, '"rubric_before": 79', '"rubric_before": NaN')
        self.assertEqual(_status(_doc(md), "script_parse"), "fail")
        md = _json_sub(MD, '"id": "S03", ', '"id": "S03", "extra": 1, ')
        self.assertEqual(_status(_doc(md), "script_parse"), "fail")

    def test_id_sequence(self):
        md = _json_sub(MD, '"id": "S03"', '"id": "S04"')
        self.assertEqual(_status(_doc(md), "script_parse"), "fail")

    def test_deep_nesting(self):
        start = MD.index("```json\n") + 8
        end = MD.index("\n```", start)
        md = MD[:start] + "[" * 100000 + MD[end:]
        self.assertEqual(_status(_doc(md), "script_parse"), "fail")

    def test_field_caps(self):
        md = _json_sub(MD, '"narration": "Every entry shown is synthetic.', '"narration": "' + "x " * 600 + 'Every')
        self.assertEqual(_status(_doc(md), "script_parse"), "fail")
        md = _json_sub(MD, '"onscreen": "AI Fur Good v5.2.1 |', '"onscreen": "' + "y" * 400 + ' |')
        self.assertEqual(_status(_doc(md), "script_parse"), "fail")

    def test_control_characters(self):
        md = _json_sub(MD, '"narration": "Every entry', '"narration": "\\tEvery entry')
        self.assertEqual(_status(_doc(md), "script_parse"), "fail")


class WriteupAndFrozen(unittest.TestCase):
    def test_writeup_over_1500_words(self):
        texts = dict(TEXTS)
        texts[P.WRITEUP_REL] = texts[P.WRITEUP_REL] + " word" * 100
        checks, info = P.check_writeup(texts, DIGESTS)
        self.assertEqual(checks[0]["status"], "fail")
        self.assertEqual(info["words"], 1581)

    def test_writeup_word_count_exact(self):
        texts = dict(TEXTS)
        texts[P.WRITEUP_REL] = texts[P.WRITEUP_REL].replace("Long waits are common:", "Long waits are very common:")
        self.assertEqual(P.check_writeup(texts, DIGESTS)[0][0]["status"], "fail")

    def test_frozen_digest_drift(self):
        for rel in list(P.FROZEN_V52) + list(P.FROZEN_V521):
            d = dict(DIGESTS)
            d[rel] = "0" * 64
            checks, _ = P.check_frozen(str(COMP), d)
            self.assertEqual(checks[0]["status"], "fail", rel)

    def test_frozen_real(self):
        checks, tree = P.check_frozen(str(COMP), DIGESTS)
        self.assertEqual(checks[0]["status"], "pass")
        self.assertEqual(tree, {"files": 46, "digest": P.WEB_TREE_DIGEST})


class LeaksAndHygiene(unittest.TestCase):
    def test_email(self):
        t = "contact " + "jo" + "@" + "example.org" + " now"
        self.assertEqual(len(P.email_hits(t)), 1)
        checks = P.check_leaks({"x.md": t}, None)
        self.assertEqual(_status(checks, "leaks_text"), "fail")
        self.assertEqual(_status(checks, "leaks_ids"), "not_run")

    def test_home_and_commercial(self):
        for t in ("/" + "Users/someone/x", "/" + "home/x", "~" + "/x", "fiv" + "err gig", "UP" + "WORK",
                  "xuluo" + "hu-alt"):
            self.assertEqual(_status(P.check_leaks({"x.md": t}, None), "leaks_text"), "fail", t)

    def test_id_hits(self):
        ids = {9: {"abcdefghi"}, 32: {"0123456789abcdef0123456789abcdef"}}
        self.assertEqual(P.id_hits("xx ABCDEFGHI yy", ids), ["abcdefghi"])
        self.assertEqual(P.id_hits("nothing here", ids), [])
        checks = P.check_leaks({"x.md": "id 0123456789ABCDEF0123456789abcdef"}, ids)
        self.assertEqual(_status(checks, "leaks_ids"), "fail")

    def test_added_files_clean(self):
        added = {rel: TEXTS[rel] for rel in P.ADDED_FILES}
        checks = P.check_leaks(added, None)
        self.assertEqual(_status(checks, "leaks_text"), "pass")
        self.assertEqual(P.check_hygiene(added)[0]["status"], "pass")

    def test_hygiene_probes(self):
        for src in ("assert x\n", "import sub" + "process\n", "from soc" + "ket import socket\n",
                    "import os\nos.sys" + "tem('x')\n", "import urllib.request\n", "__imp" + "ort__('os')\n"):
            self.assertTrue(P.py_hygiene("scripts/v521_demo_video_pack.py", src), src)
        self.assertEqual(P.py_hygiene("scripts/v521_demo_video_pack.py", "import json\nx = 1\n"), [])

    def test_non_ascii(self):
        self.assertEqual(P.non_ascii_count("caf\u00e9 \u5173"), 2)
        texts = {P.SCRIPT_REL: "caf\u00e9"}
        self.assertEqual(P.check_hygiene(texts)[0]["status"], "fail")

    def test_train_csv_loader(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "train.csv")
            with open(p, "w", encoding="utf-8", newline="") as f:
                f.write('PetID,RescuerID,Description\nabcdefghi,r1,"multi\nline"\nbcdefghij,r1,x\n')
            ids = P.load_train_ids(p, expect=(1, 2))
            self.assertEqual(ids[9], {"abcdefghi", "bcdefghij"})
            with self.assertRaises(P.Unsafe):
                P.load_train_ids(p)
            q = os.path.join(d, "bad.csv")
            with open(q, "w", encoding="utf-8") as f:
                f.write("A,B\n1,2\n")
            with self.assertRaises(P.Unsafe):
                P.load_train_ids(q, expect=(1, 1))


class Cli(unittest.TestCase):
    def test_check_cli(self):
        code, out, _ = _main(["check", "--repo-root", str(COMP)])
        rep = json.loads(out)
        self.assertEqual(code, 3)
        self.assertEqual(rep["verdict"], "V521_DEMO_PACK_INCOMPLETE")
        self.assertEqual(out, P.canonical_json(rep))

    def test_srt_and_manifest_stdout_match_out(self):
        with tempfile.TemporaryDirectory() as d:
            for cmd in ("srt", "manifest"):
                code, out, _ = _main([cmd, "--repo-root", str(COMP)])
                self.assertEqual(code, 0)
                path = os.path.join(d, cmd + ".out")
                code2, out2, _ = _main([cmd, "--repo-root", str(COMP), "--out", path])
                self.assertEqual((code2, out2), (0, ""))
                with open(path, encoding="utf-8", newline="") as f:
                    self.assertEqual(f.read(), out)
                code3, _, err = _main([cmd, "--repo-root", str(COMP), "--out", path])
                self.assertEqual(code3, 2)
                self.assertIn("exists", err)

    def test_out_inside_repo_refused(self):
        for target in (COMP / "docs" / "new_v521.srt", COMP / "x.srt", COMP.parent.parent / "y.srt"):
            code, out, err = _main(["srt", "--repo-root", str(COMP), "--out", str(target)])
            self.assertEqual((code, out), (2, ""))
            self.assertIn("outside the repository", err)
            self.assertFalse(target.exists())

    def test_bad_command_line(self):
        self.assertEqual(_main([])[0], 2)
        self.assertEqual(_main(["redos", "--kib", "0"])[0], 2)
        self.assertEqual(_main(["check"])[0], 2)

    def test_scan(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "train.csv")
            with open(p, "w", encoding="utf-8") as f:
                f.write("PetID,RescuerID\nabcdefghi,r1\n")
            msg = os.path.join(d, "msg.txt")
            with open(msg, "w", encoding="utf-8") as f:
                f.write("clean text\n")
            code, out, err = _main(["scan", "--train-csv", p, msg])
            self.assertEqual(code, 2)
            self.assertIn("expected exactly", err)


class Redos(unittest.TestCase):
    def test_redos_report(self):
        code, rep = P.redos_report(72)
        self.assertEqual(code, 0, rep["per_function_max_ms"])
        self.assertLess(rep["max_ms"], P.REDOS_LIMIT_MS)

    def test_targeted_72kib(self):
        n = 72 * 1024
        probes = ("a" * (n - 1) + "@", "1." * (n // 2), "a1" * (n // 2), "RM1 " * (n // 4), "://" * (n // 3),
                  "```json\n" * (n // 8))
        for text in probes:
            for fn in (P.email_hits, P.number_tokens, P.url_hits, P.split_sentences, P.word_count):
                best = None
                for _ in range(3):
                    t0 = time.process_time()
                    fn(text)
                    dt = (time.process_time() - t0) * 1000.0
                    best = dt if best is None else min(best, dt)
                self.assertLess(best, P.REDOS_LIMIT_MS, (fn.__name__, text[:12]))


if __name__ == "__main__":
    unittest.main()
