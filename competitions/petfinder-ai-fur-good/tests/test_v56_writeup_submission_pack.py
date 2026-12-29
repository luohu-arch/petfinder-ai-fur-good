"""Tests for scripts/v56_writeup_submission_pack.py (stdlib unittest, offline, Python 3.9+).

Run: python3 -I -B -m unittest discover -s tests -p 'test_v56_writeup_submission_pack.py' (from the competition
folder). Every temp file lives in a private dir (prefix "i734.") that each test removes; nothing is written to stdout.
The tests need no network and no train.csv (a synthetic ID table stands in).
"""

from __future__ import annotations

import contextlib
import hashlib
import importlib.util
import io
import json
import os
import shutil
import sys
import tempfile
import unittest

sys.dont_write_bytecode = True

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(os.path.dirname(HERE), "scripts", "v56_writeup_submission_pack.py")
_spec = importlib.util.spec_from_file_location("v56_writeup_submission_pack", SCRIPT)
P = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(P)
K = P.judge_kit()
IDS = P.synthetic_ids()


def _tmp_base():
    return "/private/tmp" if os.path.isdir("/private/tmp") else tempfile.gettempdir()


def _run(argv):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        rc = P.main(argv)
    return rc, out.getvalue(), err.getvalue()


class TempCase(unittest.TestCase):
    def setUp(self):
        self.tmp = os.path.realpath(tempfile.mkdtemp(prefix="i734.", dir=_tmp_base()))

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)


class CanonicalWriteupTest(unittest.TestCase):
    def test_d5_fixed_and_item701_tokens_preserved(self):
        body = P.WRITEUP_BODY
        self.assertEqual(P.item701_tokens_sha256(body), P.ITEM701_TOKENS_SHA256)
        self.assertTrue(P.d5_fix_present(body))
        self.assertEqual(P.d5_findings(body), [])
        self.assertNotIn(P.D5_OLD, " ".join(body.casefold().split()))

    def test_word_count_pins_and_labels(self):
        body = P.WRITEUP_BODY
        self.assertEqual(len(body.split()), 702)
        self.assertEqual(P.missing_pins(body), [])
        self.assertEqual(P._label_counts(body), {"NOT_YET_RUN": 1, "UNMEASURED_PENDING_PILOT": 2,
                                                 "NEEDS_NATIVE_REVIEW": 2, "[simulated]": 2})
        self.assertTrue(body.isascii())
        self.assertLessEqual(max(len(x) for x in body.split("\n")), 120)

    def test_frozen_kit_writeup_go(self):
        r = K.check_writeup_text(P.writeup_text())
        self.assertEqual(r["status"], "WRITEUP_GO", r["findings"])
        self.assertEqual(r["words"], 702)

    def test_no_video_link_and_hold(self):
        m = P.build_manifest(P.writeup_text().encode("ascii"))
        self.assertEqual(m["video"]["status"], "MP4_HOLD_PENDING_KOKORO")
        self.assertIsNone(m["video"]["video_link"])
        self.assertEqual(P.video_link_hits(P.WRITEUP_BODY), [])

    def test_pack_deterministic_and_clean(self):
        a, b = P.pack_blobs(), P.pack_blobs()
        self.assertEqual(a, b)
        self.assertEqual(sorted(a), sorted(P.PACK_FILES))
        self.assertEqual(P.verify_blobs(a, IDS), [])
        for n, data in a.items():
            self.assertTrue(data.isascii(), n)
            self.assertNotIn(b"/" + b"Users/", data)
            self.assertNotIn(b"/private/", data)


class ScannerTest(unittest.TestCase):
    def test_bare_phrase_forms(self):
        for t in (P.D5_OLD, "No  Timers", "no-timers", "no\u2010timers", "\uff4e\uff4f timers", "no\ntimers"):
            self.assertTrue(P.d5_findings(t), t)
        for t in ("no background timers", P.D5_OLD + "x", "piano timers", "no timer"):
            self.assertEqual(P.d5_findings(t), [], t)

    def test_video_markers(self):
        self.assertTrue(P.video_link_hits("see demo.MP4"))
        self.assertTrue(P.video_link_hits("https://www.youtube.com/watch"))
        self.assertEqual(P.video_link_hits("video on hold"), [])

    def test_parse_sums(self):
        rows = P.parse_sums(P.pack_blobs()[P.SUMS_FILE])
        self.assertEqual([n for _, n in rows], list(P.SEALED))
        for bad in (b"", b"x\n", b"0" * 64 + b" v56_writeup_delta.md\n", b"0" * 64 + b"  other.md\n",
                    b"0" * 64 + b"  v56_writeup_delta.md", ("\u00e9" * 3).encode("utf-8"), b"0" * 5000):
            with self.assertRaises(P.PackError):
                P.parse_sums(bad)

    def test_view_cap(self):
        with self.assertRaises(P.PackError):
            P.norm_view("a" * (P.FILE_CAP + 1))
        with self.assertRaises(P.PackError):
            P.file_id_hits("a" * (P.FILE_CAP + 1), IDS)
        self.assertEqual(P.file_id_hits("ref zq0000007 ZQ0000008", IDS), {"cs": 1, "ci": 2, "nfkc": 2})

    def test_type_guards(self):
        for fn, args in ((P.emit_writeup_pack, (b"/x",)), (P.verify_blobs, ([],)), (P.parse_sums, ("x",)),
                         (P.build_manifest, ("x",)), (P.norm_view, (1,)), (P.missing_pins, (None,)),
                         (P.copy_findings, ("P", 3)), (P.item701_tokens_sha256, (b"x",)),
                         (P.verify_blobs, ({"a": "b"},)), (P.file_id_hits, (1, IDS))):
            with self.assertRaises(P.PackError):
                fn(*args)
        with self.assertRaises(P.PackError):
            P.simulate_pack_matrix(1)
        with self.assertRaises(K.KitError):
            P.verify_blobs(P.pack_blobs(), {"cs": [], "ci": {}, "n": 0})


class FrozenKitPinTest(unittest.TestCase):
    def test_pin_mismatch_refused(self):
        saved, pin = list(P._JK), P.JUDGE_KIT_SHA256
        try:
            del P._JK[:]
            P.JUDGE_KIT_SHA256 = "0" * 64
            with self.assertRaises(P.Refused):
                P.judge_kit()
        finally:
            P.JUDGE_KIT_SHA256 = pin
            P._JK[:] = saved


class EmitVerifyTest(TempCase):
    def test_emit_twice_identical_and_verify(self):
        a, b = os.path.join(self.tmp, "a"), os.path.join(self.tmp, "b")
        self.assertEqual(P.emit_writeup_pack(a, IDS)["status"], "WRITEUP_PACK_GO")
        self.assertEqual(P.emit_writeup_pack(b)["status"], "WRITEUP_PACK_GO")
        for n in P.PACK_FILES:
            with open(os.path.join(a, n), "rb") as fa, open(os.path.join(b, n), "rb") as fb:
                self.assertEqual(fa.read(), fb.read())
        r = P.verify_writeup_pack(a, IDS)
        self.assertEqual((r["status"], r["findings"]), ("WRITEUP_PACK_GO", []))

    def test_tampered_writeup(self):
        a = os.path.join(self.tmp, "a")
        P.emit_writeup_pack(a)
        p = os.path.join(a, P.WRITEUP_FILE)
        with open(p, "rb") as f:
            data = f.read()
        with open(p, "wb") as f:
            f.write(data.replace(b"no background timers", P.D5_OLD.encode("ascii") + b"  "))
        codes = P._codes(P.verify_writeup_pack(a, IDS)["findings"])
        for c in ("SEAL_MISMATCH", "BARE_NO_TIMERS", "D5_FIX_MISSING", "PACK_NOT_CANONICAL"):
            self.assertIn(c, codes)

    def test_refusals(self):
        a = os.path.join(self.tmp, "a")
        P.emit_writeup_pack(a)
        os.symlink(a, os.path.join(self.tmp, "ln"))
        for bad in (a, "rel", a + "/", os.path.join(self.tmp, "ln"), os.path.join(self.tmp, "x", "..", "y"),
                    "/"):
            with self.assertRaises(P.Refused):
                P.emit_writeup_pack(bad)
        for bad in (os.path.join(self.tmp, "ln"), os.path.join(self.tmp, "none"), "rel", a + "//x"):
            with self.assertRaises(P.Refused):
                P.verify_writeup_pack(bad, IDS)


class MatrixTest(TempCase):
    def test_matrix_go_and_stable_digest(self):
        r1 = P.simulate_pack_matrix()
        r2 = P.simulate_pack_matrix(self.tmp)
        self.assertEqual(r1["status"], "PACK_MATRIX_GO", r1["failed"])
        self.assertEqual(r1["digest"], r2["digest"])
        self.assertGreaterEqual(r1["cases"], 40)
        self.assertEqual(os.listdir(self.tmp), [])

    def test_fs_dir_refusals(self):
        with open(os.path.join(self.tmp, "x"), "wb") as f:
            f.write(b"x")
        for bad in (self.tmp, "rel", self.tmp + "/", os.path.join(self.tmp, "x"), os.path.join(self.tmp, "no")):
            with self.assertRaises(P.Refused):
                P.simulate_pack_matrix(bad)


class BenchTest(unittest.TestCase):
    def test_redos_bench(self):
        r = P.redos_bench()
        self.assertGreaterEqual(r["probes"], 24)
        self.assertEqual(r["status"], "REDOS_OK", r["over_limit"])
        self.assertTrue(all(60000 <= x["chars"] <= 256 * 1024 for x in r["rows"]), r["rows"])


class CliTest(TempCase):
    def test_cli_refusals_rc2(self):
        a = os.path.join(self.tmp, "a")
        os.mkdir(a)
        with open(os.path.join(a, "f"), "wb") as f:
            f.write(b"x")
        csv_bad = os.path.join(self.tmp, "bad.csv")
        with open(csv_bad, "wb") as f:
            f.write(b"PetID\nabc\n")
        os.symlink(csv_bad, os.path.join(self.tmp, "ln.csv"))
        g = os.path.join(self.tmp, "g")
        os.mkdir(g)
        os.mkdir(os.path.join(g, ".git"))
        cases = [[], ["nope"], ["emit-writeup-pack"], ["emit-writeup-pack", "--out-dir", "rel"],
                 ["emit-writeup-pack", "--out-dir", a], ["emit-writeup-pack", "--out-dir", a + "/"],
                 ["emit-writeup-pack", "--out-dir", os.path.join(g, "p")],
                 ["emit-writeup-pack", "--out", os.path.join(self.tmp, "o")],
                 ["emit-writeup-pack", "--out-dir", os.path.join(self.tmp, "o\x07")],
                 ["emit-writeup-pack", "--out-dir", os.path.join(self.tmp, "o"), "--train-csv", csv_bad],
                 ["emit-writeup-pack", "--out-dir", os.path.join(self.tmp, "o"), "--train-csv",
                  os.path.join(self.tmp, "ln.csv")],
                 ["verify-writeup-pack", "--pack-dir", a],
                 ["verify-writeup-pack", "--pack-dir", "rel", "--train-csv", csv_bad],
                 ["verify-writeup-pack", "--pack-dir", os.path.join(self.tmp, "none"), "--train-csv", csv_bad],
                 ["verify-writeup-pack", "--pack-dir", a, "--train-csv", "rel.csv"],
                 ["verify-writeup-pack", "--pack-dir", a, "--train-csv", csv_bad],
                 ["simulate-pack-matrix", "--fs-dir", a], ["simulate-pack-matrix", "--fs-dir", "rel"],
                 ["simulate-pack-matrix", "--fs-dir", g], ["simulate-pack-matrix", "extra"],
                 ["redos-bench", "--fast"], ["--help"], ["emit-writeup-pack", "-h"], ["x\x00"]]
        for argv in cases:
            rc, out, err = _run(argv)
            self.assertEqual((rc, out), (2, ""), argv)
            self.assertTrue(err.startswith("error: "), argv)
            self.assertEqual(err.count("\n"), 1, argv)
        self.assertGreaterEqual(len(cases), 20)
        self.assertEqual(_run(["x", 1])[0], 2)

    def test_cli_emit_verify(self):
        o = os.path.join(self.tmp, "o")
        rc, out, err = _run(["emit-writeup-pack", "--out-dir", o])
        self.assertEqual((rc, err), (0, ""))
        self.assertEqual(json.loads(out)["status"], "WRITEUP_PACK_GO")
        with open(os.path.join(o, P.SUMS_FILE), "rb") as f:
            self.assertEqual(hashlib.sha256(f.read()).hexdigest(),
                             hashlib.sha256(P.pack_blobs()[P.SUMS_FILE]).hexdigest())


def _dual_gc_median_ms(fn, arg):
    """The larger of the 3-run medians with the garbage collector on and off (the redos-bench rule)."""
    import gc
    import time
    meds = []
    was = gc.isenabled()
    try:
        for on in (True, False):
            if on:
                gc.enable()
            else:
                gc.disable()
            runs = []
            for _ in range(3):
                t0 = time.perf_counter()
                fn(arg)
                runs.append((time.perf_counter() - t0) * 1000.0)
            meds.append(sorted(runs)[1])
    finally:
        if was:
            gc.enable()
        else:
            gc.disable()
    return max(meds)


def _old_copy_findings(prefix, text):
    """The Item 734 R0 composition (7 claim views) as the reference for the single-view rewrite."""
    out = ["%s_TIMING_CLAIM: %s" % (prefix, c) for c in K.timing_claims(text)]
    out += ["%s_TESTIMONIAL: %s" % (prefix, c) for c in K.testimonial_hits(text)]
    out += ["%s_SHELTER_COUNT: %s" % (prefix, c) for c in K.shelter_count_claims(text)]
    out += ["%s_URL: %s" % (prefix, c) for c in K.url_findings(text)]
    out += ["%s_PII: %s" % (prefix, c) for c, n in sorted(K.pii_hits(text).items()) if n]
    return out


class Delta1Tests(TempCase):
    """Item 734 Delta-1: I-1..I-4 and N-1..N-3 of the R0 blind review."""

    # I-1 ---------------------------------------------------------------------------------------------------
    def test_i1_copy_findings_single_view_matches_frozen_scans(self):
        samples = ("plain ascii", "A poster takes 3 seconds and 12 shelters said it is a game changer.",
                   "\uff15 \uff53\uff45\uff43 at https://evil.example/x?utm_x=1 mail a@b.co +60 12-345 6789",
                   "\"We love it\" \u4e00\u4e8c e\u0301 www.x.y", "no\u200b timers \u00e9" * 50)
        for t in samples:
            got = [x for x in P.copy_findings("P", t) if not x.split(":")[0].endswith(
                ("BARE_NO_TIMERS", "MP4_LINK_WHILE_HOLD", "MP4_READY_CLAIM"))]
            self.assertEqual(got, _old_copy_findings("P", t), t[:40])

    def test_i1_copy_findings_64k_non_ascii_under_budget(self):
        cap = P.FILE_CAP
        for unit in ("\uff41", "\uff15 \uff53\uff45\uff43\uff4f\uff4e\uff44\uff53 ",
                     "\uff4e\uff4f \uff54\uff49\uff4d\uff45\uff52 ", "\u00e9", "\u4e00"):
            text = (unit * (cap // len(unit) + 1))[:cap]
            ms = _dual_gc_median_ms(lambda t: P.copy_findings("P", t), text)
            self.assertLessEqual(ms, P.REDOS_MAX_MS, (unit, ms))

    def test_i1_verify_blobs_60000b_markdown_under_budget(self):
        canon = P.pack_blobs()
        md = ("\u00e9" * 30000).encode("utf-8")
        self.assertLessEqual(len(md), P.FILE_CAP)
        blobs = P._reseal(dict(canon, **{P.MANIFEST_MD: md}))
        ms = _dual_gc_median_ms(lambda b: P.verify_blobs(b, IDS), blobs)
        self.assertLessEqual(ms, P.REDOS_MAX_MS, ms)

    def test_i1_bench_has_non_ascii_probes(self):
        names = [p[0] for p in P._bench_probes()]
        d1 = [n for n in names if n.startswith("d1_")]
        self.assertGreaterEqual(len(d1), 6, names)
        self.assertIn("d1_verify_blobs_md_latin1_60000b", d1)
        for n in ("d1_copy_fullwidth_a_64k", "d1_copy_fullwidth_timing_64k", "d1_copy_fullwidth_d5_near_64k",
                  "d1_copy_latin1_64k", "d1_copy_cjk_64k"):
            self.assertIn(n, d1)

    def test_i1_id_scan_matches_frozen_id_hits(self):
        pf = K._prefix_filter(IDS["ci"])
        for t in ("ref zq0000007 ZQ0000008", "\uff5a\uff51\uff10000042 \u00e9", "x" * 100, "\u4e00zq0000001"):
            self.assertEqual(P._id_scan(t, IDS, pf), K.id_hits(t, IDS), t)

    # I-2 ---------------------------------------------------------------------------------------------------
    def test_i2_public_api_raises_pack_error_only(self):
        class StrSub(str):
            pass

        m = json.loads(P.pack_blobs()[P.MANIFEST_JSON].decode("ascii"))
        bad_calls = [
            (P.manifest_md, (None,)), (P.manifest_md, ({},)), (P.manifest_md, (dict(m, item="x"),)),
            (P.manifest_md, (dict(m, live_page=dict(m["live_page"], files=[1])),)), (P.manifest_md, ([],)),
            (P.sums_bytes, (None,)), (P.sums_bytes, ({},)), (P.sums_bytes, ({n: "x" for n in P.SEALED},)),
            (P.build_manifest, (b"\xff\xfe",)), (P.build_manifest, (b"<!-- WRITEUP-V56-DELTA-END -->",)),
            (P.copy_findings, (123, "hello")), (P.copy_findings, (StrSub("P"), "hello")),
            (P.copy_findings, (None, "hello")), (P.missing_pins, (" " * 262144,)),
            (P.missing_pins, ("a" * (P.FILE_CAP + 1),)), (P.item701_tokens_sha256, ("a" * 262144,)),
        ]
        for fn, args in bad_calls:
            with self.assertRaises(P.PackError, msg=fn.__name__):
                fn(*args)
        self.assertEqual(P.manifest_md(m), P.pack_blobs()[P.MANIFEST_MD].decode("ascii"))

    def test_i2_simulate_read_only_fs_dir_refused(self):
        ro = os.path.join(self.tmp, "ro")
        os.mkdir(ro, 0o555)
        try:
            with self.assertRaises(P.Refused):
                P.simulate_pack_matrix(ro)
            rc, out, err = _run(["simulate-pack-matrix", "--fs-dir", ro])
            self.assertEqual((rc, out, err.count("\n")), (2, "", 1))
        finally:
            os.chmod(ro, 0o755)

    # I-3 ---------------------------------------------------------------------------------------------------
    def test_i3_wrong_case_dirs_refused(self):
        a = os.path.join(self.tmp, "pack_a")
        self.assertEqual(P.emit_writeup_pack(a)["status"], "WRITEUP_PACK_GO")
        self.assertEqual(P.verify_writeup_pack(a, IDS)["status"], "WRITEUP_PACK_GO")
        fe = os.path.join(self.tmp, "fs_empty")
        os.mkdir(fe)
        for fn, arg in ((lambda d: P.verify_writeup_pack(d, IDS), os.path.join(self.tmp, "PACK_A")),
                        (lambda d: P.verify_writeup_pack(d, IDS), "/"),
                        (P.simulate_pack_matrix, os.path.join(self.tmp, "FS_EMPTY")), (P.simulate_pack_matrix, "/")):
            with self.assertRaises(P.Refused, msg=arg):
                fn(arg)
        self.assertEqual(os.listdir(fe), [])

    def test_i3_matrix_has_wrong_case_rows(self):
        rows = {r["case"]: r for r in P.simulate_pack_matrix()["rows"]}
        for n in ("d1_verify_wrong_case_dir", "d1_fs_dir_wrong_case", "d1_fs_dir_read_only", "d1_verify_root_dir",
                  "d1_fs_dir_root"):
            self.assertTrue(rows[n]["ok"], n)
            self.assertEqual(rows[n]["status"], "REFUSED", n)

    # I-4 ---------------------------------------------------------------------------------------------------
    def test_i4_d5_inline_punctuation_caught(self):
        for t in ("no/timers", "no_timers", "no, timers", "no: timers", "no; timers", "**no** timers",
                  "`no` `timers`", "no (timers)", "no \"timers\"", "no'timers", "No.Timers",
                  "\uff4e\uff4f\uff0ftimers"):
            self.assertTrue(P.d5_findings(t), t)
            self.assertTrue([x for x in P.copy_findings("P", t) if "BARE_NO_TIMERS" in x], t)
        for t in ("no background timers", "piano/timers", "no timer", "nothing, timers", P.WRITEUP_BODY):
            self.assertEqual(P.d5_findings(t), [], t[:40])

    def test_i4_mp4_ready_flagged_everywhere(self):
        for t in ("MP4_READY", "mp4 ready", "Mp4-Ready", "MP4READY", "`MP4`: ready", "\uff2d\uff30\uff14_READY"):
            self.assertTrue(P.mp4_ready_hits(t), t)
            self.assertTrue([x for x in P.copy_findings("MANIFEST_MD", t) if "MP4_READY_CLAIM" in x], t)
        for t in ("MP4_HOLD_PENDING_KOKORO", "mp4 not ready", "mp4s ready", P.WRITEUP_BODY):
            self.assertEqual(P.mp4_ready_hits(t), [], t[:40])
        w = P.writeup_text().replace(P.END, "Video: MP4_READY.\n" + P.END)
        self.assertIn("MP4_READY_CLAIM", P._codes(P._writeup_findings(w)))
        m = json.loads(P.pack_blobs()[P.MANIFEST_JSON].decode("ascii"))
        m["owner_steps"].append("the MP4_READY build")
        data = json.dumps(m).encode("ascii")
        self.assertIn("MANIFEST_MP4_READY_CLAIM", P._codes(P._manifest_findings(data, P.pack_blobs()[P.WRITEUP_FILE])))

    def test_i4_markdown_manifest_must_state_hold(self):
        canon = P.pack_blobs()
        md = canon[P.MANIFEST_MD].replace(P.HOLD_STATUS.encode("ascii"), b"ON_HOLD")
        codes = P._codes(P.verify_blobs(P._reseal(dict(canon, **{P.MANIFEST_MD: md}))))
        self.assertIn("MANIFEST_MD_HOLD_MISSING", codes)

    def test_i4_json_keys_scanned(self):
        m = json.loads(P.pack_blobs()[P.MANIFEST_JSON].decode("ascii"))
        m["https://youtu.be/evil_key"] = 1
        m[P.D5_OLD] = 1
        m["MP4_READY"] = 1
        codes = P._codes(P._manifest_findings(json.dumps(m).encode("ascii"), P.pack_blobs()[P.WRITEUP_FILE]))
        for c in ("MANIFEST_URL", "MANIFEST_BARE_NO_TIMERS", "MANIFEST_MP4_READY_CLAIM", "MANIFEST_KEYS"):
            self.assertIn(c, codes)
        self.assertEqual(P._manifest_findings(P.pack_blobs()[P.MANIFEST_JSON], P.pack_blobs()[P.WRITEUP_FILE]), [])

    def test_i4_text_outside_markers(self):
        w = P.writeup_text()
        self.assertEqual(P._writeup_findings(w), [])
        for extra in ("https://youtu.be/evil", P.D5_OLD, "Used by 99 shelters", "5 seconds"):
            for t in (extra + "\n" + w, w + extra + "\n"):
                self.assertIn("WRITEUP_OUTSIDE_MARKERS", P._codes(P._writeup_findings(t)), extra)
        self.assertEqual(P._writeup_findings("\n  " + w + "\n\n"), [])

    # N-1..N-3 ----------------------------------------------------------------------------------------------
    def test_n1_item701_tokens_and_manifest_fields(self):
        w = P.writeup_text().replace("three taps?", "four taps?")
        self.assertIn("WRITEUP_ITEM701_TOKENS", P._codes(P._writeup_findings(w)))
        canon = P.pack_blobs()
        base = json.loads(canon[P.MANIFEST_JSON].decode("ascii"))
        edits = (lambda m: m.update(identity="x"), lambda m: m["judge_kit"].update(bytes=1),
                 lambda m: m["live_page"]["files"][0].update(bytes=1), lambda m: m["live_page"].update(gate="X"),
                 lambda m: m["shelter_zip"].update(entries=8), lambda m: m["shelter_zip"].update(unpacked_bytes=1),
                 lambda m: m["writeup"].update(words=701), lambda m: m["writeup"]["labels"].update(NOT_YET_RUN=2),
                 lambda m: m["writeup"].update(item701_tokens_sha256="0" * 64),
                 lambda m: m["writeup"]["d5"].update(status="OPEN"), lambda m: m["video"]["n3"].update(cue=34),
                 lambda m: m["train_id_firewall"].update(hits=1))
        for i, fn in enumerate(edits):
            m = json.loads(json.dumps(base))
            fn(m)
            f = P._manifest_findings(json.dumps(m).encode("ascii"), canon[P.WRITEUP_FILE])
            self.assertTrue([x for x in f if x.startswith(("MANIFEST_FIELD", "MANIFEST_N3"))], i)

    def test_n2_train_csv_exact_case(self):
        path = os.path.join(self.tmp, "train.csv")
        rows = ["RescuerID,PetID"] + ["zq%030d,zq%07d" % (i % 5595, i) for i in range(14993)]
        with open(path, "w") as f:
            f.write("\n".join(rows) + "\n")
        self.assertEqual(P._ids(path)["n"], 20588)
        with self.assertRaises(P.Refused):
            P._ids(os.path.join(self.tmp, "TRAIN.CSV"))
        rc, out, err = _run(["verify-writeup-pack", "--pack-dir", self.tmp, "--train-csv",
                             os.path.join(self.tmp, "TRAIN.CSV")])
        self.assertEqual((rc, out, err.count("\n")), (2, "", 1))

    def test_n3_item701_tokens_cap(self):
        with self.assertRaises(P.PackError):
            P.item701_tokens_sha256("a " * 131072)
        self.assertEqual(P.item701_tokens_sha256(P.WRITEUP_BODY), P.ITEM701_TOKENS_SHA256)

    # Canonical pins and CLI --------------------------------------------------------------------------------
    def test_canonical_pack_pins_unchanged(self):
        want = {P.WRITEUP_FILE: (4594, "6c705026fcbb"), P.MANIFEST_JSON: (4269, "217e5e937401"),
                P.MANIFEST_MD: (2718, "06dae81fe4c3"), P.SUMS_FILE: (277, "5d0e835bf427")}
        got = {n: (len(b), hashlib.sha256(b).hexdigest()[:12]) for n, b in P.pack_blobs().items()}
        self.assertEqual(got, want)

    def test_cli_delta1_refusals_rc2(self):
        a = os.path.join(self.tmp, "pack_a")
        P.emit_writeup_pack(a)
        fe = os.path.join(self.tmp, "fs_empty")
        os.mkdir(fe)
        csv_ok = os.path.join(self.tmp, "ids.csv")
        with open(csv_ok, "w") as f:
            f.write("\n".join(["RescuerID,PetID"] + ["zq%030d,zq%07d" % (i % 5595, i) for i in range(14993)]) + "\n")
        cases = [["verify-writeup-pack", "--pack-dir", os.path.join(self.tmp, "PACK_A"), "--train-csv", csv_ok],
                 ["verify-writeup-pack", "--pack-dir", "/", "--train-csv", csv_ok],
                 ["verify-writeup-pack", "--pack-dir", a, "--train-csv", os.path.join(self.tmp, "IDS.CSV")],
                 ["emit-writeup-pack", "--out-dir", os.path.join(self.tmp, "o"), "--train-csv",
                  os.path.join(self.tmp, "Ids.csv")],
                 ["simulate-pack-matrix", "--fs-dir", os.path.join(self.tmp, "FS_EMPTY")],
                 ["simulate-pack-matrix", "--fs-dir", "/"],
                 ["verify-writeup-pack", "--pack-dir", a, "--train-csv", "/"]]
        for argv in cases:
            rc, out, err = _run(argv)
            self.assertEqual((rc, out), (2, ""), argv)
            self.assertTrue(err.startswith("error: "), argv)
            self.assertEqual(err.count("\n"), 1, argv)
        rc, out, err = _run(["verify-writeup-pack", "--pack-dir", a, "--train-csv", csv_ok])
        self.assertEqual((rc, err, json.loads(out)["status"]), (0, "", "WRITEUP_PACK_GO"))
        self.assertEqual(os.listdir(fe), [])


# Delta-2 corpora: every script the claim table and NFKC treat differently.
D2_UNITS = ("plain ascii 42", "\u00e9", "caf\u00e9 \u00df", "\u4e00\u4e8c", "\u0436\u0418", "\U0001f436",
            "e\u0301", "a\u0308\u0301", "\u200bzw\u200d", "\uff41\uff15", "\uff4e\uff4f\uff0f", "\ufdfa",
            "\u1100\u1161\u11a8", "\uac00", "\u00ad\u2010\u2212:", "\u2236\ua789", "\u3164\u2800", "\u2126\u212b",
            "\u1e9b\u0323", "\u0390", "\ufb01", "\u2460", "\u00bd", "\u3000\u3001", "x\u0338", "\u0915\u093c",
            "\U0001d400", "\u2018no\u2019", "\u00b7\u2022")


def _d2_corpus():
    import random
    rnd = random.Random(734)
    pool = "".join(D2_UNITS) + "abc 0123 :-./@\n"
    out = [u * n for u in D2_UNITS for n in (1, 7, 4500)]
    out += ["".join(rnd.choice(pool) for _ in range(n)) for n in (5, 50, 500, 5000, 9000)]
    out += ["\u1100" * 4100 + "\u1161" * 30, "a" * 4095 + "\u1100\u1161" + "\u00e9" * 10, "\u00e9" * 65537]
    return out


def _outcome(fn, *args):
    try:
        return "ok", fn(*args)
    except Exception as e:  # noqa: BLE001 - the exact type and message are compared
        return type(e).__name__, str(e)


class Delta2Tests(TempCase):
    """Item 734 Delta-2: D1-I-1, D1-I-2 and D1-N-1..D1-N-3 of the Delta-1 blind re-review."""

    # D1-I-1 --------------------------------------------------------------------------------------------------
    def test_d1_i1_huge_ints_raise_pack_error(self):
        m = json.loads(P.pack_blobs()[P.MANIFEST_JSON].decode("ascii"))
        big = 10 ** 5000
        repros = (dict(m, item=big), dict(m, live_page=dict(m["live_page"], first_load_bytes=big)),
                  dict(m, writeup=dict(m["writeup"], words=big)),
                  dict(m, shelter_zip=dict(m["shelter_zip"], bytes=big)),
                  dict(m, writeup=dict(m["writeup"], labels=dict(m["writeup"]["labels"], NOT_YET_RUN=big))))
        for i, bad in enumerate(repros):
            with self.assertRaises(P.PackError, msg=i):
                P.manifest_md(bad)
        self.assertEqual(P.manifest_md(dict(m, item=2 ** 1023)).count("Item %d" % 2 ** 1023), 1)
        files = m["live_page"]["files"]
        for bad in (dict(m, live_page=dict(m["live_page"], files=files * 5000)),
                    dict(m, owner_steps=["x" * 70000]), dict(m, owner_steps=["x" * 30000] * 3)):
            with self.assertRaises(P.PackError):
                P.manifest_md(bad)
        self.assertEqual(P.manifest_md(m), P.pack_blobs()[P.MANIFEST_MD].decode("ascii"))

    # D1-I-2 --------------------------------------------------------------------------------------------------
    def test_d1_i2_claim_view_bit_identical(self):
        for t in _d2_corpus():
            self.assertEqual(_outcome(P._claim_view, t), _outcome(K.claim_view, t), ascii(t[:24]))
        for bad in (None, 1, b"x"):
            self.assertEqual(_outcome(P._claim_view, bad), _outcome(K.claim_view, bad))

    def test_d1_i2_writeup_checks_match_frozen_kit(self):
        texts = [P.writeup_text(), P.writeup_text().replace("42,704 B", "42,658 B"), "no markers \u00e9 3 seconds"]
        texts += [P.BEGIN + u * 50 + " 12 shelters https://x.y a@b.co " + P.END for u in D2_UNITS]
        texts += [P.BEGIN + "\U0001f436" * 65536 + P.END, P.BEGIN + "\ufdfa" * 4000 + P.END, P.BEGIN * 2]
        for t in texts:
            want = _outcome(K.check_writeup_text, t)
            want = (want[0], ["WRITEUP_" + x for x in want[1]["findings"]]) if want[0] == "ok" else \
                ("ok", ["WRITEUP_UNSCANNABLE: %s" % want[1]])
            got = P._writeup_findings(t)
            mine = [x for x in got if x.startswith("WRITEUP_") and not x.startswith(
                ("WRITEUP_MARKERS", "WRITEUP_OUTSIDE_MARKERS", "WRITEUP_ITEM701_TOKENS"))]
            if want[1] and want[1][0].startswith("WRITEUP_UNSCANNABLE"):
                self.assertEqual(got, want[1], ascii(t[:30]))
            else:
                self.assertEqual(mine, want[1], ascii(t[:30]))
        # The whole-file view handed to the train-ID scan equals the frozen claim view of the whole file.
        for u in D2_UNITS:
            for t in (P.BEGIN + u * 40 + P.END + "\n", u * 3 + P.BEGIN + u * 40 + P.END + u * 5, u * 30):
                self.assertEqual(P._writeup_scan(t)[1], K.claim_view(t), ascii(t[:30]))

    def test_d1_i2_scan_helpers_match_frozen_kit(self):
        pf = P._prefix_filter(IDS["ci"])
        self.assertEqual(pf[:2], K._prefix_filter(IDS["ci"]))
        self.assertEqual(P._prefix_filter({}), (0, frozenset(), frozenset()))
        for t in _d2_corpus()[:60] + ["zq0000042 \u00e9zq00000", "0123456789abcdef" * 300, "zq" * 4000]:
            low = t.casefold()
            self.assertEqual(P._candidates(low, pf[0], pf[1], pf[2]), K._candidates(low, pf[0], pf[1]))
            self.assertEqual(P._claim_translate(t), t.translate(K._CLAIM_TABLE))
            st, v = _outcome(K.claim_view, t)
            if st != "ok":
                continue
            lw = K._low(v)
            self.assertEqual(P._timing(v, lw), K._timing_view(v, lw))
            self.assertEqual(P._count(lw), K._count_low(lw))
            self.assertEqual(P._urls(v), K._url_view(v, (K.LIVE_URL,)))
            self.assertEqual(P._pii(t, v), K._pii_view(t, v))
            self.assertEqual(P._byte_figs(v), K._byte_view(v))
            n = P._norm_low(lw)
            self.assertEqual(P._punct_view(n), " ".join(n.translate(P._PUNCT_TABLE).split()))
            if len(t) <= 65536 and _outcome(K.id_hits, t, IDS)[0] == "ok":
                self.assertEqual(P._id_scan(t, IDS, pf), K.id_hits(t, IDS), ascii(t[:20]))
                self.assertEqual(P._id_scan(t, IDS, pf, v), K.id_hits(t, IDS), ascii(t[:20]))

    def test_d1_i2_check_id_table_matches_frozen_kit(self):
        good = P.synthetic_ids()
        bads = [None, {}, dict(good, n=-1), dict(good, n=True), dict(good, cs=[]),
                dict(good, cs={32: ["zq"]}), dict(good, cs={0: frozenset()}), dict(good, cs={True: frozenset()}),
                dict(good, cs={9: frozenset({"zq0000001", "zq1"})}), dict(good, ci={9: frozenset({b"x"})}),
                dict(good, cs={9: frozenset({"ZZ0000001"})}), dict(good, cs={2: {"\u00df\u00df"}}, ci={4: {"ssss"}}),
                dict(good, cs={2: {"\u00dfa"}}, ci={3: {"ssa"}}), dict(good, cs={1: {"\u00df"}}, ci={1: {"s"}})]
        for ids in [good] + bads:
            self.assertEqual(_outcome(P._check_id_table, ids), _outcome(K._check_id_table, ids), ascii(ids)[:60])

    def test_d1_i2_one_claim_view_per_scanned_text(self):
        calls = []
        real = K._nfkc_capped

        def counting(pre, cap):
            calls.append(len(pre))
            return real(pre, cap)

        canon = P.pack_blobs()
        blobs = P._reseal(dict(canon, **{P.WRITEUP_FILE: (P.BEGIN + "\uff41" * 20000 + P.END).encode("utf-8"),
                                         P.MANIFEST_MD: ("\uff41" * 20000).encode("utf-8")}))
        K._nfkc_capped = counting
        try:
            P.verify_blobs(blobs, IDS)
        finally:
            K._nfkc_capped = real
        self.assertEqual(len(calls), 2, calls)  # writeup and Markdown manifest: one NFKC pass each (was 5)

    def test_d1_i2_bench_probes_under_budget(self):
        probes = {p[0]: p for p in P._bench_probes()}
        for n in ("p01_writeup_cjk_65536c", "p03_writeup_emoji_65536c", "p04_vb_writeup_latin1_65536b",
                  "p10_vb_2files_latin1_120kb", "r07_vb_all3_latin1_180kb", "r08_vb_all3_cjk_195kb",
                  "p09_vb_all3_latin1_65536bx3"):
            _, fn, arg = probes[n]
            if type(arg) is dict:
                self.assertTrue(all(len(arg[f]) <= P.FILE_CAP for f in P.SEALED), n)
            self.assertLessEqual(_dual_gc_median_ms(fn, arg), P.REDOS_MAX_MS, n)
        b = probes["p09_vb_all3_latin1_65536bx3"][2]
        self.assertEqual([len(b[f]) for f in P.SEALED], [65536, 65536, 65536])

    # D1-N-1 --------------------------------------------------------------------------------------------------
    def test_d1_n1_typographic_punctuation(self):
        d5 = ("no\u2019timers", "\u201cno\u201d timers", "\u2018no\u2019 timers", "no\u00b7timers", "no\u2022timers",
              "no\u2044timers", "no\u2215timers", "no\u3001timers", "no\u3002timers", "no\u00abtimers\u00bb")
        mp4 = ("MP4\u2019READY", "MP4\u00b7READY", "MP4\u2044READY", "\u201cMP4\u201d ready")
        for t in d5:
            self.assertTrue(P.d5_findings(t), ascii(t))
            self.assertTrue([x for x in P.copy_findings("P", t) if "BARE_NO_TIMERS" in x], ascii(t))
        for t in mp4:
            self.assertTrue(P.mp4_ready_hits(t), ascii(t))
            self.assertTrue([x for x in P.copy_findings("P", t) if "MP4_READY_CLAIM" in x], ascii(t))
        self.assertEqual((P.D2_D5_TYPO_FORMS, P.D2_MP4_TYPO_FORMS), (d5, mp4))
        canon = P.pack_blobs()
        for n in P.SEALED:
            t = canon[n].decode("ascii")
            self.assertEqual((P.d5_findings(t), P.mp4_ready_hits(t)), ([], []), n)
        self.assertEqual(P.verify_blobs(canon, IDS), [])

    # D1-N-2 --------------------------------------------------------------------------------------------------
    def test_d1_n2_build_manifest_no_kit_error(self):
        for data in (("\ufdfa" * 4000).encode("utf-8"), (P.BEGIN + "\ufdfa" * 4000 + P.END).encode("utf-8")):
            with self.assertRaises(P.PackError):
                P.build_manifest(data)
            try:
                P.build_manifest(data)
            except K.KitError:
                self.fail("KitError leaked")
            except P.PackError:
                pass

    # D1-N-3 --------------------------------------------------------------------------------------------------
    def test_d1_n3_wrong_case_ancestors_refused(self):
        sd = os.path.join(self.tmp, "sub_dir")
        os.mkdir(sd)
        a = os.path.join(sd, "pack_a")
        self.assertEqual(P.emit_writeup_pack(a)["status"], "WRITEUP_PACK_GO")
        os.mkdir(os.path.join(sd, "fs_e"))
        csv_ok = os.path.join(sd, "train.csv")
        with open(csv_ok, "w") as f:
            f.write("\n".join(["RescuerID,PetID"] + ["zq%030d,zq%07d" % (i % 5595, i) for i in range(14993)]) + "\n")
        self.assertEqual(P.verify_writeup_pack(a, P._ids(csv_ok))["status"], "WRITEUP_PACK_GO")
        wrong = os.path.join(self.tmp, "SUB_DIR")
        for fn, arg in ((lambda d: P.verify_writeup_pack(d, IDS), os.path.join(wrong, "pack_a")),
                        (P.simulate_pack_matrix, os.path.join(wrong, "fs_e")),
                        (P._ids, os.path.join(wrong, "train.csv"))):
            with self.assertRaises(P.Refused, msg=arg):
                fn(arg)
        cases = [["verify-writeup-pack", "--pack-dir", os.path.join(wrong, "pack_a"), "--train-csv", csv_ok],
                 ["verify-writeup-pack", "--pack-dir", a, "--train-csv", os.path.join(wrong, "train.csv")],
                 ["simulate-pack-matrix", "--fs-dir", os.path.join(wrong, "fs_e")],
                 ["emit-writeup-pack", "--out-dir", os.path.join(sd, "o"), "--train-csv",
                  os.path.join(wrong, "train.csv")]]
        for argv in cases:
            rc, out, err = _run(argv)
            self.assertEqual((rc, out, err.count("\n")), (2, "", 1), argv)
        self.assertEqual(os.listdir(os.path.join(sd, "fs_e")), [])
        rows = {r["case"]: r for r in P.simulate_pack_matrix()["rows"]}
        for n in ("d2_verify_wrong_case_ancestor", "d2_fs_dir_wrong_case_ancestor",
                  "d2_train_csv_wrong_case_ancestor"):
            self.assertEqual((rows[n]["status"], rows[n]["ok"]), ("REFUSED", True), n)
        for n in ("d2_verify_exact_ancestor", "d2_train_csv_exact_ancestor"):
            self.assertEqual((rows[n]["status"], rows[n]["ok"]), ("WRITEUP_PACK_GO", True), n)


if __name__ == "__main__":
    unittest.main()
