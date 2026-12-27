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
import signal
import tempfile
import time
import sys
import unittest
from pathlib import Path
from unittest import mock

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
        self.assertEqual(rep["video"]["words"], 394)
        self.assertEqual(rep["video"]["wpm"], "139.5")
        self.assertEqual(rep["writeup"], {"words": 1490, "diff_words": 1470})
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
        self.assertEqual(len(cues), 40)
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
        self.assertEqual(words, 394)
        self.assertTrue(srt.startswith("1\n00:00:03,000 --> "))
        self.assertEqual(P.check_captions(script["shots"], srt)[0]["status"], "pass")

    def test_manifest_release_pack(self):
        _, _, _, manifest = P.run(str(COMP))
        rp = manifest["release_pack"]
        self.assertEqual(rp["frozen_v52"], P.FROZEN_V52)
        self.assertEqual(rp["frozen_v521"], P.RENDER_RECORD_V521)
        self.assertEqual(rp["web_tree"], {"files": 46, "sha256": P.WEB_TREE_DIGEST})
        self.assertEqual(rp["writeup_v521"]["words"], 1489)
        self.assertFalse(rp["video_binary_committed"])
        self.assertFalse(manifest["judge_leap"]["shown_in_video"])
        self.assertEqual([s["id"] for s in manifest["shots"]], ["S%02d" % i for i in range(11)])
        self.assertEqual(manifest["total_s"], "172.5")


class DurationAndTiming(unittest.TestCase):
    def test_over_180_seconds(self):
        md = _json_sub(MD, '"start": "161.0", "end": "172.5"', '"start": "161.0", "end": "181.0"')
        checks = _doc(md)
        self.assertEqual(_status(checks, "duration"), "fail")

    def test_exactly_180_is_allowed_by_duration(self):
        shots = P.parse_script(MD)["shots"]
        shots[-1] = dict(shots[-1], end=1800)
        self.assertEqual(P.check_timing(shots)[1]["status"], "pass")
        shots[-1] = dict(shots[-1], end=1801)
        self.assertEqual(P.check_timing(shots)[1]["status"], "fail")

    def test_overlapping_shot(self):
        md = _json_sub(MD, '"start": "69.2"', '"start": "68.0"')
        checks = _doc(md)
        self.assertEqual(_status(checks, "shot_timing"), "fail")
        self.assertIn("overlaps", _detail(checks, "shot_timing"))

    def test_non_monotonic_shot(self):
        md = _json_sub(MD, '"start": "69.2"', '"start": "10.0"')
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
        md = _json_sub(MD, '"end": "35.0"', '"end": "30.0"')
        md = _json_sub(md, '"start": "35.0"', '"start": "30.0"')
        checks = _doc(md)
        self.assertEqual(_status(checks, "wpm"), "fail")
        self.assertIn("S02", _detail(checks, "wpm"))

    def test_too_slow(self):
        md = _json_sub(MD, '"end": "35.0"', '"end": "46.5"')
        md = _json_sub(md, '"start": "35.0"', '"start": "46.5"')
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
        row = "| S06 | 86.7 | 110.5 | held_back | "
        md = MD.replace(row + "Evidence tab:", row + "Impact tab:")
        self.assertNotEqual(md, MD)
        self.assertEqual(_status(_doc(md), "doc_mirror"), "fail")
        md = MD.replace("Narration: Every entry is synthetic.", "Narration: Every entry shown is synthetic.")
        self.assertNotEqual(md, MD)
        self.assertEqual(_status(_doc(md), "doc_mirror"), "fail")

    def test_title_and_recipe_follow_duration(self):
        md = MD.replace("(172.5 s, under 3:00)", "(170.0 s, under 3:00)", 1)
        self.assertEqual(_status(_doc(md), "doc_mirror"), "fail")
        md = MD.replace("-t 172.5 ", "-t 179.0 ")
        self.assertEqual(_status(_doc(md), "doc_mirror"), "fail")


class Metrics(unittest.TestCase):
    def test_metric_drift(self):
        md = _json_sub(MD, "catches 42.3% of all", "catches 43.2% of all")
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
        md = _json_sub(MD, "What changed in this release, with zero retraining:", "From 79 to 89, with zero retraining:")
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
        md = _json_sub(MD, "The voice is offline and synthetic.", "The voice is synthetic.")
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
        md = _json_sub(MD, '"narration": "Every entry is synthetic.', '"narration": "' + "x " * 600 + 'Every')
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
        self.assertEqual(info["words"], P.WRITEUP_WORDS + 100)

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


# ------------------------------------------------------------------------------------------- Delta-1 regressions

def _run_md(md, ids=None, **patches):
    """P.run on the real checkout with the script text replaced in memory (no repository write)."""
    texts = dict(TEXTS)
    texts[P.SCRIPT_REL] = md
    digests = dict(DIGESTS)
    digests[P.SCRIPT_REL] = P.sha256_hex(md.encode("utf-8"))
    with mock.patch.object(P, "load_repo", lambda comp: (texts, digests)):
        with contextlib.ExitStack() as stack:
            for name, fn in patches.items():
                stack.enter_context(mock.patch.object(P, name, fn))
            return P.run(str(COMP), ids)


def _both(md, old, new):
    """Replace text in the JSON block and its prose mirror (exactly two occurrences)."""
    if md.count(old) != 2:
        raise ValueError("expected 2 occurrences of %r" % old)
    return md.replace(old, new)


def _shift(md, delta, first=1):
    """Shift shots first.. by delta tenths, mirrored in the JSON, storyboard, shot headings, H1 and recipe."""
    shots = P.parse_script(md)["shots"]
    f = P.fmt_tenths
    for s in reversed(shots[first:]):
        a, b = f(s["start"]), f(s["end"])
        a2, b2 = f(s["start"] + delta), f(s["end"] + delta)
        pairs = (('"id": "%s", "chapter": "%s", "start": "%s", "end": "%s"' % (s["id"], s["chapter"], a, b),
                  '"id": "%s", "chapter": "%s", "start": "%s", "end": "%s"' % (s["id"], s["chapter"], a2, b2)),
                 ("| %s | %s | %s |" % (s["id"], a, b), "| %s | %s | %s |" % (s["id"], a2, b2)),
                 ("### %s (%s-%s s," % (s["id"], a, b), "### %s (%s-%s s," % (s["id"], a2, b2)))
        for old, new in pairs:
            if md.count(old) != 1:
                raise ValueError(old)
            md = md.replace(old, new)
    tot, tot2 = f(shots[-1]["end"]), f(shots[-1]["end"] + delta)
    md = md.replace("(%s s, under 3:00)" % tot, "(%s s, under 3:00)" % tot2, 1)
    return md.replace("-t %s " % tot, "-t %s " % tot2)


def _escape_all(s):
    return "".join("\\u%04x" % ord(c) for c in s)


class _Alarm:
    """Fail (never hang) if a blocking open slips through: SIGALRM after a few seconds where available."""

    def __enter__(self):
        self.old = None
        if hasattr(signal, "SIGALRM"):
            def boom(signum, frame):
                raise TimeoutError("blocked opening a FIFO")
            self.old = signal.signal(signal.SIGALRM, boom)
            signal.alarm(5)
        return self

    def __exit__(self, *exc):
        if hasattr(signal, "SIGALRM"):
            signal.alarm(0)
            signal.signal(signal.SIGALRM, self.old)
        return False


class DeltaI1Timeline(unittest.TestCase):
    def test_small_gap(self):
        md = _shift(MD, 5, first=5)
        checks = _doc(md)
        self.assertEqual(_status(checks, "doc_mirror"), "pass")
        self.assertEqual(_status(checks, "shot_timing"), "fail")
        self.assertIn("S05 leaves a 0.5 s gap", _detail(checks, "shot_timing"))
        self.assertEqual(_status(checks, "duration"), "fail")

    def test_r0_seven_second_shift_is_held(self):
        md = _shift(MD, 70)
        self.assertIn("(179.5 s, under 3:00)", md)
        code, rep, _, _ = _run_md(md)
        self.assertEqual((code, rep["verdict"]), (1, "V521_DEMO_PACK_HOLD"))
        self.assertEqual(_status(rep["checks"], "doc_mirror"), "pass")
        self.assertIn("S01 leaves a 7.0 s gap", _detail(rep["checks"], "shot_timing"))
        self.assertEqual(_status(rep["checks"], "duration"), "fail")
        self.assertIn("sum to 172.5 s", _detail(rep["checks"], "duration"))

    def test_real_script_is_contiguous(self):
        shots = P.parse_script(MD)["shots"]
        res = P.check_timing(shots)
        self.assertEqual([c["status"] for c in res], ["pass", "pass"])
        self.assertIn("contiguous", res[0]["detail"])
        self.assertIn("sum to 172.5 s", res[1]["detail"])

    def test_gap_hidden_by_overlap_elsewhere(self):
        shots = P.parse_script(MD)["shots"]
        shots[3] = dict(shots[3], start=shots[3]["start"] + 10)
        self.assertEqual(P.check_timing(shots)[0]["status"], "fail")
        self.assertEqual(P.check_timing(shots)[1]["status"], "fail")


class DeltaI2TitleAndEscapes(unittest.TestCase):
    TITLE = '"title": "AI Fur Good v5.2.1 demo"'

    def _title(self, raw):
        return _json_sub(MD, self.TITLE, '"title": "%s"' % raw)

    def test_r0_escaped_payload_in_title(self):
        payload = ("abcdefghi " + "jo" + "@" + "example.org " + "/" + "Users/x " + "fiv" + "err " + "http" +
                   "://evil.example/x " + "java" + "script:alert(1) 79/100 rub" + "ric \u202e\u200b\u0000\u0007")
        md = self._title(_escape_all(payload))
        line = [ln for ln in md.split("\n") if ln.startswith(' "title": ')][0]
        self.assertTrue(all(32 <= ord(c) <= 126 for c in line))
        self.assertGreater(len(line), 6 * len(payload))
        ids = {9: {"abcdefghi"}}
        code, rep, srt, manifest = _run_md(md, ids)
        self.assertEqual((code, rep["verdict"]), (1, "V521_DEMO_PACK_HOLD"))
        self.assertEqual(_status(rep["checks"], "script_parse"), "fail")
        self.assertIn("\\u escapes", _detail(rep["checks"], "script_parse"))
        self.assertIsNone(srt)
        self.assertIsNone(manifest)

    def test_decoded_unprintable_anywhere(self):
        for raw in ("\\u200b", "\\u0000", "\\u00e9", "\\u202e"):
            md = _json_sub(MD, '"narration": "Every entry', '"narration": "%sEvery entry' % raw)
            self.assertEqual(_status(_doc(md), "script_parse"), "fail", raw)
        self.assertIsNotNone(P._first_unprintable({"k": [{"x\u200by": 1}]}))
        self.assertIsNotNone(P._first_unprintable({"k": ["\x7f"]}))
        self.assertIsNone(P._first_unprintable({"k": ["plain ~ text"]}))

    def test_title_shape(self):
        for raw in (" AI Fur Good", "AI Fur Good ", "x" * 201):
            self.assertEqual(_status(_doc(self._title(raw)), "script_parse"), "fail", raw[:8])
        self.assertEqual(_status(_doc(self._title("x" * 200)), "script_parse"), "pass")

    def test_title_in_phrase_number_url_checks(self):
        checks = _doc(self._title("AI Fur Good 79/100 rub" + "ric"))
        self.assertEqual(_status(checks, "phrases"), "fail")
        self.assertIn("rubric number 79", _detail(checks, "phrases"))
        checks = _doc(self._title("AI Fur Good 9,876 listings"))
        self.assertIn("9,876", _detail(checks, "numbers_sourced"))
        checks = _doc(self._title("AI Fur Good judge  score"))
        self.assertEqual(_status(checks, "phrases"), "fail")
        checks = P.check_urls(MD, TEXTS[P.WRITEUP_REL], [("title", "see http" + "://evil.example/x")])
        self.assertEqual(checks[0]["status"], "fail")
        self.assertIn("title: unpinned", checks[0]["detail"])

    def test_rendered_outputs_are_scanned(self):
        real = P.build_manifest

        def dirty(*a, **k):
            m = real(*a, **k)
            m["extra"] = ["jo" + "@" + "example.org", "http" + "://evil.example/x", "/" + "home/x"]
            return m

        code, rep, _, manifest = _run_md(MD, build_manifest=dirty)
        self.assertEqual(code, 1)
        self.assertIn("extra", manifest)
        self.assertEqual(_status(rep["checks"], "leaks_text"), "fail")
        self.assertIn(P.RENDERED_MANIFEST, _detail(rep["checks"], "leaks_text"))
        self.assertEqual(_status(rep["checks"], "urls"), "fail")
        self.assertIn(P.RENDERED_MANIFEST, _detail(rep["checks"], "urls"))
        ids = {9: {"abcdefghi"}}
        real_srt = P.build_srt
        code, rep, _, _ = _run_md(MD, ids, build_srt=lambda shots: real_srt(shots).replace("Thank you.",
                                                                                          "abcdefghi you."))
        self.assertEqual(_status(rep["checks"], "leaks_ids"), "fail")
        self.assertIn(P.RENDERED_SRT, _detail(rep["checks"], "leaks_ids"))

    def test_rendered_hygiene(self):
        texts = {P.RENDERED_MANIFEST: '{"title":"a\\u200bb"}\n', P.RENDERED_SRT: "1\nx\u200by\n"}
        detail = P.check_hygiene(texts)[0]
        self.assertEqual(detail["status"], "fail")
        self.assertIn("escaped non-ASCII", detail["detail"])
        self.assertIn("1 format", detail["detail"])

    def test_real_run_scans_five_texts(self):
        code, rep, _, _ = P.run(str(COMP))
        self.assertIn("in 5 files", _detail(rep["checks"], "leaks_text"))
        self.assertIn("5 files ASCII only", _detail(rep["checks"], "hygiene"))
        self.assertEqual(rep["counts"]["pass"] + rep["counts"]["not_run"], 17)


class DeltaI3NumbersUrlsPhrases(unittest.TestCase):
    def test_number_tokens_leading_dot_and_comma(self):
        self.assertEqual(P.number_tokens(".999"), ["999"])
        self.assertEqual(P.number_tokens("accuracy.999"), ["999"])
        self.assertEqual(P.number_tokens("score,99.9%"), ["99.9"])
        self.assertEqual(P.number_tokens("foo,79 band,86 score.89"), ["79", "86", "89"])
        self.assertEqual(P.number_tokens("R3,79"), ["79"])
        self.assertEqual(P.number_tokens("v5.2.1 R3 HOLD_V531_GATE bf84f90a4bc8 xRM5 S01"), [])
        self.assertEqual(P.number_tokens("RM250, 1,000 and 2.117x"), ["250", "1,000", "2.117"])

    def test_r0_leading_dot_comma_numbers(self):
        md = _both(MD, "(2.117x random)", "(2.117x random) | AUC .999,79")
        code, rep, _, _ = _run_md(md)
        self.assertEqual(code, 1)
        self.assertEqual(_status(rep["checks"], "doc_mirror"), "pass")
        self.assertIn("999,79", _detail(rep["checks"], "numbers_sourced"))
        md = _both(MD, "(2.117x random)", "(2.117x random) | AUC accuracy.999 band,86 score.89")
        checks = _doc(md)
        self.assertEqual(_status(checks, "numbers_sourced"), "fail")
        self.assertIn("rubric number 86", _detail(checks, "phrases"))

    def test_r0_url_past_fifty(self):
        md = MD + "\n" + (" " + P.PINNED_URLS[0]) * 50 + " http" + "://evil.example/exfil\n"
        code, rep, _, _ = _run_md(md)
        self.assertEqual(code, 1)
        self.assertEqual(_status(rep["checks"], "urls"), "fail")
        self.assertIn("more than 50", _detail(rep["checks"], "urls"))
        self.assertEqual(len(P.url_hits(("x https" + "://a.b ") * 200)), P.MAX_URLS + 1)
        md = MD + "\n" + (" " + P.PINNED_URLS[0]) * 40
        self.assertEqual(_status(_doc(md), "urls"), "pass")

    def test_r0_whitespace_phrases(self):
        md = _both(MD, "poster, walkthrough", "poster, walkthrough | 4 / 100 | real  shelter  outcome | judge  score")
        code, rep, _, _ = _run_md(md)
        self.assertEqual(code, 1)
        self.assertEqual(_status(rep["checks"], "doc_mirror"), "pass")
        d = _detail(rep["checks"], "phrases")
        for p in ("'/100'", "real shelter outcome", "judge score"):
            self.assertIn(p, d)
        for frag in ("4/  100", "out  of  100", "/100", "4 /100."):
            md = _json_sub(MD, "poster, walkthrough", "poster, walkthrough %s" % frag)
            self.assertEqual(_status(_doc(md), "phrases"), "fail", frag)
        md = _json_sub(MD, "poster, walkthrough", "poster, walkthrough 4/1000")
        self.assertNotIn("/100", _detail(_doc(md), "phrases"))
        self.assertEqual(P.check_phrases(P.parse_script(MD)["shots"])[0]["status"], "pass")


class DeltaI4Paths(unittest.TestCase):
    def test_symlinked_parent_out(self):
        with tempfile.TemporaryDirectory() as d:
            real = os.path.join(d, "real_sub")
            os.mkdir(real)
            os.symlink(real, os.path.join(d, "sym_sub"))
            out = os.path.join(d, "sym_sub", "out.srt")
            with self.assertRaises(P.Unsafe):
                P.safe_out(out, str(COMP))
            code, so, err = _main(["srt", "--repo-root", str(COMP), "--out", out])
            self.assertEqual((code, so), (2, ""))
            self.assertIn("symlinked directory", err)
            self.assertEqual(os.listdir(real), [])
            ok = os.path.join(real, "ok.srt")
            self.assertEqual(P.safe_out(ok, str(COMP)), os.path.join(os.path.realpath(real), "ok.srt"))

    def test_raw_dotdot_out(self):
        with tempfile.TemporaryDirectory() as d:
            os.mkdir(os.path.join(d, "real_sub"))
            raw = os.path.join(d, "real_sub", "nonexistent", "..", "trav1.srt")
            with self.assertRaises(P.Unsafe):
                P.safe_out(raw, str(COMP))
            code, so, err = _main(["srt", "--repo-root", str(COMP), "--out", raw])
            self.assertEqual((code, so), (2, ""))
            self.assertIn("'..'", err)
            self.assertFalse(os.path.lexists(os.path.join(d, "real_sub", "trav1.srt")))
            self.assertEqual(_main(["check", "--repo-root", str(COMP) + "/../" + COMP.name])[0], 2)

    def test_fifo_never_blocks(self):
        if not hasattr(os, "mkfifo"):
            self.skipTest("no mkfifo")
        with tempfile.TemporaryDirectory() as d:
            fifo = os.path.join(d, "train.csv")
            os.mkfifo(fifo)
            with _Alarm():
                with self.assertRaises(P.Unsafe):
                    P._read_bytes(fifo)
                code, so, err = _main(["check", "--repo-root", str(COMP), "--train-csv", fifo])
                self.assertEqual((code, so), (2, ""))
                self.assertIn("non-regular", err)
                code, so, _ = _main(["scan", "--train-csv", fifo, fifo])
                self.assertEqual((code, so), (2, ""))

    def test_read_refuses_symlinks_and_dirs(self):
        with tempfile.TemporaryDirectory() as d:
            real = os.path.join(d, "real_sub")
            os.mkdir(real)
            f = os.path.join(real, "a.txt")
            with open(f, "w", encoding="utf-8") as h:
                h.write("x\n")
            os.symlink(real, os.path.join(d, "sym_sub"))
            os.symlink(f, os.path.join(d, "leaf.txt"))
            self.assertEqual(P._read_bytes(f), b"x\n")
            for bad in (os.path.join(d, "sym_sub", "a.txt"), os.path.join(d, "leaf.txt"), real):
                with self.assertRaises(P.Unsafe):
                    P._read_bytes(bad)
            with self.assertRaises(P.Unsafe):
                P._read_bytes("relative.txt")


class DeltaI5Captions(unittest.TestCase):
    def test_single_long_token(self):
        tok = "x" * 49
        md = _both(MD, "and honest numbers.", "and honest numbers %s." % tok)
        code, rep, srt, _ = _run_md(md)
        self.assertEqual(code, 1)
        self.assertEqual(_status(rep["checks"], "doc_mirror"), "pass")
        self.assertIn("over 42 chars", _detail(rep["checks"], "captions"))
        srt = "1\n00:00:00,000 --> 00:00:01,000\n%s\n" % tok
        shot = {"id": "S00", "chapter": "x", "start": 0, "end": 10, "visual": "v", "onscreen": "o", "narration": tok}
        self.assertEqual(P.check_captions([shot], srt)[0]["status"], "fail")

    def test_bad_srt_times(self):
        with self.assertRaises(P.ScriptError):
            P.parse_srt("1\n00:99:99,000 --> 01:99:99,500\nhello\n")
        for line in ("00:60:00,000 --> 00:61:00,000", "00:00:60,000 --> 00:01:00,000",
                     "00:00:00,000 --> 00:00:60,000"):
            with self.assertRaises(P.ScriptError):
                P.parse_srt("1\n%s\nhello\n" % line)
        self.assertEqual(P.parse_srt("1\n00:59:59,000 --> 01:00:00,500\nhello\n"),
                         [(3599000, 3600500, ["hello"])])
        for ms in (-1, 360000000, 1.5, True, False):
            with self.assertRaises(P.ScriptError):
                P.fmt_ms(ms)
        self.assertEqual(P.fmt_ms(359999999), "99:59:59,999")
        self.assertEqual(P.fmt_ms(0), "00:00:00,000")


# ------------------------------------------------------------------------------------------- Delta-2 regressions

BS2 = "\\" * 2


class Delta2DecodedHomePaths(unittest.TestCase):
    TITLE = '"title": "AI Fur Good v5.2.1 demo"'

    def _md(self, drive):
        # JSON text with escaped backslashes: the decoded title holds a Windows home path.
        raw = "AI Fur Good " + drive + BS2 + "Users" + BS2 + "victim"
        return _json_sub(MD, self.TITLE, '"title": "%s"' % raw)

    def _cli(self, md, argv):
        texts = dict(TEXTS)
        texts[P.SCRIPT_REL] = md
        digests = dict(DIGESTS)
        digests[P.SCRIPT_REL] = P.sha256_hex(md.encode("utf-8"))
        with mock.patch.object(P, "load_repo", lambda comp: (texts, digests)):
            return _main(argv)

    def test_d1_i1_poc_check_and_manifest_fail_closed(self):
        for drive in ("C:", "c:"):
            md = self._md(drive)
            self.assertNotIn(P._HOME_MARKERS[2], md)
            code, rep, _, manifest = _run_md(md, {9: {"abcdefghi"}})
            self.assertEqual((code, rep["verdict"]), (1, "V521_DEMO_PACK_HOLD"), drive)
            self.assertEqual(_status(rep["checks"], "leaks_text"), "fail")
            detail = _detail(rep["checks"], "leaks_text")
            self.assertIn("decoded:script", detail)
            self.assertIn("decoded:manifest", detail)
            self.assertIn(P.RENDERED_MANIFEST, detail)
            self.assertIn(P.SCRIPT_REL, detail)
            self.assertIn(drive + "\\Users\\victim", manifest["title"])
            code, out, _ = self._cli(md, ["check", "--repo-root", str(COMP)])
            self.assertEqual(code, 1)
            self.assertEqual(json.loads(out)["verdict"], "V521_DEMO_PACK_HOLD")
            with tempfile.TemporaryDirectory() as d:
                path = os.path.join(d, "m.json")
                code, out, err = self._cli(md, ["manifest", "--repo-root", str(COMP), "--out", path])
                self.assertEqual((code, out), (1, ""))
                self.assertIn("leaks_text", err)
                self.assertFalse(os.path.exists(path))

    def test_d1_i1_poc_scan_fails_on_raw_and_decoded_files(self):
        for drive in ("C:", "c:"):
            md = self._md(drive)
            manifest_text = P.canonical_json({"title": "AI Fur Good " + drive + "\\Users\\victim"})
            self.assertIn(BS2, manifest_text)
            with tempfile.TemporaryDirectory() as d:
                paths = []
                for name, text in (("script.md", md), ("m.json", manifest_text),
                                   ("decoded.txt", "x " + drive + "\\Users\\victim\n")):
                    p = os.path.join(d, name)
                    with open(p, "w", encoding="utf-8", newline="") as f:
                        f.write(text)
                    paths.append(p)
                code, rep = P.scan_files(paths, {})
                self.assertEqual(code, 1, drive)
                self.assertGreater(rep["hits"], 0)
                self.assertEqual([r["identity"] for r in rep["files"]], [1, 1, 1])
                train = os.environ.get("V521_TRAIN_CSV")
                if train:
                    code, out, _ = _main(["scan", "--train-csv", train] + paths)
                    self.assertEqual(code, 1)
                    self.assertGreater(json.loads(out)["hits"], 0)

    def test_d1_n3_home_markers_case_and_escapes(self):
        for t in ("/" + "USERS/x", "/" + "Home/x", "c:" + "\\users\\x", "C:" + BS2 + "USERS" + BS2 + "x",
                  "C:" + BS2 * 2 + "Users" + BS2 * 2, "\\/" + "Users\\/x", "\\/" + "home\\/x"):
            self.assertEqual(len(P.identity_hits(t)), 1, t)
            self.assertEqual(_status(P.check_leaks({"x.md": t}, None), "leaks_text"), "fail", t)
        for t in ("C: Users x", "users home", "c:\\data\\x", "v5.2.1 demo"):
            self.assertEqual(P.identity_hits(t), [], t)

    def test_decoded_texts_scanned_not_counted(self):
        checks = P.check_leaks({"x.md": "clean"}, {9: {"abcdefghi"}}, {"decoded:manifest": "id ABCDEFGHI"})
        self.assertEqual(_status(checks, "leaks_ids"), "fail")
        self.assertIn("decoded:manifest", _detail(checks, "leaks_ids"))
        checks = P.check_leaks({"x.md": "clean"}, None, {"decoded:script": "/" + "home/x"})
        self.assertIn("decoded:script", _detail(checks, "leaks_text"))
        checks = P.check_leaks({"x.md": "clean"}, None, {"decoded:script": "clean too"})
        self.assertIn("in 1 files", _detail(checks, "leaks_text"))

    def test_string_leaves(self):
        obj = {"b": ["x", {"k": "y", "n": 3}], "a": "z", "t": True, "f": 1.5}
        self.assertEqual(P.string_leaves(obj), ["a", "z", "b", "x", "k", "y", "n", "f", "t"])
        self.assertEqual(P.string_leaves("s"), ["s"])
        self.assertEqual(P.string_leaves([1, None]), [])

    def test_real_manifest_decoded_clean(self):
        code, rep, _, manifest = P.run(str(COMP))
        self.assertEqual(code, 3)
        leaves = P.string_leaves(manifest)
        self.assertIn(manifest["title"], leaves)
        self.assertEqual(P.identity_hits("\n".join(leaves)), [])
        self.assertEqual(_status(rep["checks"], "leaks_text"), "pass")


class DeltaNits(unittest.TestCase):
    def test_n1_extra_storyboard_row(self):
        row = "| S10 | 161.0 | 172.5 | close |"
        i = MD.index(row)
        j = MD.index("\n", i)
        md = MD[:j] + "\n| Extra | 0.0 | 999.0 | fake | 99.9% AUC |" + MD[j:]
        self.assertEqual(_status(_doc(md), "doc_mirror"), "fail")
        md = MD.replace("| Shot | Start (s) |", "| Shots | Start (s) |")
        self.assertEqual(_status(_doc(md), "doc_mirror"), "fail")

    def test_n1_recipe_final_command(self):
        md = MD.replace('-c:a aac -t 172.5 "$WORK/v521_demo.mp4"',
                        '-c:a aac -t 240.0 "$WORK/v521_demo.mp4"\n# -t 172.5 ')
        self.assertEqual(_status(_doc(md), "doc_mirror"), "fail")
        md = MD.replace('-c:a aac -t 172.5 "$WORK/v521_demo.mp4"', '-c:a aac -t 240.0 "$WORK/v521_demo.mp4"')
        md = md.replace("# 3. Join", "# -t 172.5 \n# 3. Join")
        self.assertEqual(_status(_doc(md), "doc_mirror"), "fail")
        md = MD.replace('-c:a aac -t 172.5 "$WORK/v521_demo.mp4"',
                        '-c:a aac -t 172.5 -t 240.0 "$WORK/v521_demo.mp4"')
        self.assertEqual(_status(_doc(md), "doc_mirror"), "fail")

    def test_n2_fences_and_leading_zero(self):
        for fence in ("```JSON\n{}\n```", "```json  \n{}\n```", "``` json\n{}\n```", "```Json\t\n{}\n```"):
            md = MD + "\n" + fence + "\n"
            self.assertEqual(_status(_doc(md), "script_parse"), "fail", fence)
        md = MD.replace("```json\n", "```JSON\n")
        self.assertEqual(_status(_doc(md), "script_parse"), "fail")
        md = _json_sub(MD, '"start": "0.0", "end": "3.0"', '"start": "00.0", "end": "3.0"')
        self.assertEqual(_status(_doc(md), "script_parse"), "fail")
        md = _json_sub(MD, '"start": "3.0", "end": "16.5"', '"start": "03.0", "end": "16.5"')
        self.assertEqual(_status(_doc(md), "script_parse"), "fail")

    def test_n3_more_schemes(self):
        for s in ("//evil.example/x", "blob:evil", "da" + "ta :text/html,x", "java\tscript:alert(1)",
                  "mail" + "to:x", "ft" + "p:x", "see: //evil", "File :x"):
            self.assertEqual(_status(_doc(MD + "\n" + s + "\n"), "urls"), "fail", s)

    def test_n4_format_chars_and_zero_duration(self):
        self.assertEqual(P.word_count("\u200b".join(["word"] * 2000)), 2000)
        self.assertEqual(P.word_count("a\u2060b c"), 3)
        self.assertEqual(P.cf_count("a\u200bb\u00e9"), 1)
        self.assertEqual(P.check_hygiene({"x.md": "a\u200bb"})[0]["status"], "fail")
        shot = {"id": "S00", "chapter": "x", "start": 10, "end": 10, "visual": "v", "onscreen": "o",
                "narration": "two words"}
        c = P.check_wpm([shot])[0]
        self.assertEqual(c["status"], "fail")
        self.assertIn("S00 has 2 words in 0.0 s", c["detail"])


class TestDelta1Docstring(unittest.TestCase):
    """R0 N-1: the module docstring states the pinned Writeup word count."""

    def test_word_count(self):
        doc = " ".join(P.__doc__.split())
        self.assertIn("exactly {:,} words".format(P.WRITEUP_WORDS), doc)
        self.assertNotIn("1,481", doc)


class TestV522Successor(unittest.TestCase):
    """v5.2.2 P0: the Writeup pin moves, the render-time manifest record does not."""

    def test_record_vs_current(self):
        self.assertEqual(P.RENDER_RECORD_V521["writeup/WRITEUP_V521_DRAFT.md"][:12], "3a222087eca2")
        self.assertEqual(P.RENDER_RECORD_WRITEUP, {"words": 1489, "diff_words": 1039})
        self.assertNotEqual(P.FROZEN_V521["writeup/WRITEUP_V521_DRAFT.md"],
                            P.RENDER_RECORD_V521["writeup/WRITEUP_V521_DRAFT.md"])
        self.assertEqual(sorted(P.FROZEN_V521), sorted(P.RENDER_RECORD_V521))
        self.assertLessEqual(P.WRITEUP_WORDS, P.MAX_WORDS)
        self.assertLessEqual(P.WRITEUP_DIFF_WORDS, P.MAX_WORDS)

    def test_manifest_keeps_render_record(self):
        _, _, _, manifest = P.run(str(COMP))
        rp = manifest["release_pack"]
        self.assertEqual(rp["frozen_v521"], P.RENDER_RECORD_V521)
        self.assertEqual(rp["writeup_v521"], {"words": 1489, "diff_words_from_v52": 1039, "max_words": 1500})
        self.assertEqual(P.sha256_hex(P.canonical_json(manifest).encode("utf-8"))[:12], "f6d686fe0667")


if __name__ == "__main__":
    unittest.main()
