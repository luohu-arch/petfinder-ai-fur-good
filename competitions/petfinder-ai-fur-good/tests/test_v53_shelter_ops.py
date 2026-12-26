"""Tests for the default-OFF v5.3 shelter tools (src/v53_shelter_ops.py, scripts/v53_shelter_ops.py).

Stdlib only, synthetic fixtures only (never real data), 0 network: sockets are disabled for every test and
every CLI run goes through a wrapper that disables them before the script starts. Run with:
  python3 -B -W error -m unittest tests.test_v53_shelter_ops      (from competitions/petfinder-ai-fur-good)
"""

from __future__ import annotations

import ast
import contextlib
import importlib.util
import io
import json
import os
import random
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

sys.dont_write_bytecode = True

COMP = Path(__file__).resolve().parent.parent
SRC = COMP / "src" / "v53_shelter_ops.py"
CLI = COMP / "scripts" / "v53_shelter_ops.py"

_spec = importlib.util.spec_from_file_location("v53_shelter_ops_under_test", SRC)
ops = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ops)

WRAPPER = (
    "import runpy, socket, sys\n"
    "def _no_net(*a, **k):\n"
    "    raise OSError('network disabled in tests')\n"
    "socket.socket = _no_net\n"
    "socket.create_connection = _no_net\n"
    "script = sys.argv[1]\n"
    "sys.argv = [script] + sys.argv[2:]\n"
    "runpy.run_path(script, run_name='__main__')\n"
)


def run_cli(*args, optimize=False, timeout=60):
    flags = ["-B", "-W", "error"] + (["-O"] if optimize else [])
    env = {k: v for k, v in os.environ.items() if k != "PYTHONWARNINGS"}
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    return subprocess.run([sys.executable, *flags, "-c", WRAPPER, str(CLI), *args], env=env,
                          capture_output=True, text=True, timeout=timeout)


def synthetic_corpus(n, seed=7):
    """Deterministic synthetic listing texts (pseudo-words plus a few pair-list words). Never real data."""
    rng = random.Random(seed)
    syll = ["ka", "lo", "mi", "ra", "tu", "ne", "so", "pi", "da", "ve", "gu", "ze", "ho", "ba", "fe", "ri"]
    vocab = sorted({"".join(rng.choice(syll) for _ in range(rng.randint(2, 4))) for _ in range(3000)})
    extra = ["cat", "dog", "cute", "male", "female", "healthy", "active", "small", "white", "black"]
    texts = []
    for _ in range(n):
        words = [rng.choice(vocab) if rng.random() > 0.15 else rng.choice(extra) for _ in range(rng.randint(30, 80))]
        texts.append(" ".join(words))
    return texts


class _Sandbox(unittest.TestCase):
    def setUp(self):
        self._real_socket = socket.socket
        self._real_cc = socket.create_connection

        def _no_net(*a, **k):
            raise OSError("network disabled in tests")

        socket.socket = _no_net
        socket.create_connection = _no_net
        self.tmp = tempfile.mkdtemp(prefix="v53test-")

    def tearDown(self):
        socket.socket = self._real_socket
        socket.create_connection = self._real_cc
        shutil.rmtree(self.tmp, ignore_errors=True)

    def write(self, name, data):
        p = os.path.join(self.tmp, name)
        with open(p, "wb") as f:
            f.write(data.encode("utf-8") if isinstance(data, str) else data)
        return p


class DefaultOff(_Sandbox):
    def test_flags_default_off(self):
        self.assertEqual(ops.DEFAULT_FLAGS, {"capacity_planner": False, "dup_recall": False})

    def test_entry_points_refuse_without_explicit_true(self):
        rows = [{"risk": 0.5}]
        for enabled in (False, None, 1, "yes", "True"):
            with self.assertRaises(ops.FeatureDisabled):
                ops.plan_weekly_tickets(rows, 1, enabled=enabled)
            with self.assertRaises(ops.FeatureDisabled):
                ops.score_duplicates([{"text": "a b c d e f g h i j"}], enabled=enabled)
            with self.assertRaises(ops.FeatureDisabled):
                ops.injected_copy_benchmark(["x" * 100], enabled=enabled)

    def test_v52_app_and_build_never_reference_v53(self):
        hits = []
        for root, _dirs, files in os.walk(COMP / "web"):
            for f in files:
                p = os.path.join(root, f)
                with open(p, "rb") as fh:
                    if b"v53" in fh.read():
                        hits.append(os.path.relpath(p, COMP))
        self.assertEqual(hits, [])
        with open(COMP / "scripts" / "build_v52_preview.py", "rb") as fh:
            self.assertNotIn(b"v53", fh.read())

    def test_v52_build_check_still_passes(self):
        env = {k: v for k, v in os.environ.items() if k != "PYTHONWARNINGS"}
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        r = subprocess.run([sys.executable, "-B", "-W", "error", "-c", WRAPPER,
                            str(COMP / "scripts" / "build_v52_preview.py"), "--check"],
                           env=env, capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(json.loads(r.stdout)["check"], "OK")

    def test_cli_refuses_without_enable(self):
        p = self.write("r.csv", "risk\n0.5\n")
        for cmd, extra in (("plan", ["--capacity", "1"]), ("dupes", []), ("bench", [])):
            r = run_cli(cmd, "--input", p, *extra)
            self.assertEqual(r.returncode, 3, (cmd, r.stderr))
            self.assertEqual(r.stdout, "")


class CapacityPlanner(_Sandbox):
    def rows(self, n, seed=1, state=None, labels=False):
        rng = random.Random(seed)
        out = []
        for _ in range(n):
            r = {"risk": round(rng.random(), 6)}
            if state is not None:
                r["state"] = state
            if labels:
                r["long_wait"] = 1 if rng.random() < r["risk"] else 0
            out.append(r)
        return out

    def test_weekly_tickets_in_risk_order_with_row_tiebreak(self):
        rows = [{"risk": 0.2}, {"risk": 0.9}, {"risk": 0.9}, {"risk": 0.5}, {"risk": 0.1}]
        rep = ops.plan_weekly_tickets(rows, 2, weeks=3, n_boot=0, enabled=True)
        self.assertEqual([(t["week"], t["slot"], t["row"]) for t in rep["tickets"]],
                         [(1, 1, 2), (1, 2, 3), (2, 1, 4), (2, 2, 1), (3, 1, 5)])
        self.assertEqual(rep["tickets_issued"], 5)
        self.assertEqual([c["k"] for c in rep["weekly_curve"]], [2, 4, 5])
        self.assertEqual(rep["weekly_curve"][-1]["expected_share_of_long_waits"], 1.0)
        self.assertIsNone(rep["weekly_curve"][0]["observed_share_of_long_waits"])

    def test_rank_only_states_hide_probability(self):
        rows = [{"risk": 0.8, "state": 41326}, {"risk": 0.7, "state": 41401}]
        rep = ops.plan_weekly_tickets(rows, 2, weeks=1, rank_only_states=(41326,), n_boot=0, enabled=True)
        a, b = rep["tickets"]
        self.assertTrue(a["rank_only"])
        self.assertNotIn("risk", a)
        self.assertEqual(b["risk"], 0.7)
        self.assertNotIn("rank_only", b)

    def test_per_state_curves_only_from_500_rows(self):
        rows = self.rows(500, seed=2, state=10) + self.rows(499, seed=3, state=20)
        rep = ops.plan_weekly_tickets(rows, 50, weeks=1, n_boot=0, enabled=True)
        self.assertEqual(list(rep["per_state"]), ["10"])
        self.assertEqual(rep["per_state"]["10"]["rows"], 500)

    def test_observed_capture_and_deterministic_bootstrap(self):
        rows = self.rows(2000, seed=4, labels=True)
        r1 = ops.plan_weekly_tickets(rows, 100, weeks=4, n_boot=200, seed=9, enabled=True)
        r2 = ops.plan_weekly_tickets(rows, 100, weeks=4, n_boot=200, seed=9, enabled=True)
        self.assertEqual(json.dumps(r1, sort_keys=True), json.dumps(r2, sort_keys=True))
        ranked = sorted(range(2000), key=lambda i: (-rows[i]["risk"], i))
        pos = sum(r["long_wait"] for r in rows)
        top = sum(rows[i]["long_wait"] for i in ranked[:400])
        self.assertAlmostEqual(r1["top20_observed_capture"], round(top / pos, 6))
        lo, hi = r1["top20_capture_ci95_row_bootstrap"]
        self.assertLessEqual(lo, r1["top20_observed_capture"] + 0.02)
        self.assertGreaterEqual(hi, r1["top20_observed_capture"] - 0.02)
        self.assertLess(lo, hi)
        self.assertGreater(r1["top20_observed_capture"], 0.2)

    def test_input_validation(self):
        bad = [
            ([{"risk": True}], "boolean"), ([{"risk": 1.5}], "outside"), ([{"risk": "nan"}], "plain decimal"),
            ([{"risk": "0x1"}], "plain decimal"), ([{}], "missing risk"), ([{"risk": float("inf")}], "finite"),
            ([{"risk": 0.5, "long_wait": 2}], "out of range"), ([{"risk": 0.5, "state": True}], "boolean"),
            ([{"risk": 0.5, "long_wait": 1}, {"risk": 0.4}], "every row"), ([], "no data rows"),
        ]
        for rows, msg in bad:
            with self.assertRaises(ops.V53Error) as cm:
                ops.plan_weekly_tickets(rows, 1, n_boot=0, enabled=True)
            self.assertIn(msg, str(cm.exception), rows)
        for cap in (0, -1, True, 1.0, ops.MAX_CAPACITY + 1):
            with self.assertRaises(ops.V53Error):
                ops.plan_weekly_tickets([{"risk": 0.5}], cap, enabled=True)

    def test_refuses_id_and_free_text_columns(self):
        for header in ("PetID,risk", "risk,RescuerID", "risk,Name", "risk,Description", "risk,risk"):
            p = self.write("x.csv", header + "\n" + ",".join("0.5" for _ in header.split(",")) + "\n")
            with self.assertRaises(ops.V53Error):
                ops.load_rows(p, "csv", ops.CAPACITY_COLUMNS)
        p = self.write("x.json", json.dumps([{"risk": 0.5, "PetID": "abc123def"}]))
        with self.assertRaises(ops.V53Error) as cm:
            ops.load_rows(p, "json", ops.CAPACITY_COLUMNS)
        self.assertNotIn("abc123def", str(cm.exception))

    def test_cli_plan_csv_and_tickets_file(self):
        lines = ["risk,state,long_wait"] + [f"{(i * 37 % 101) / 100:.2f},{41326 if i % 2 else 41401},{i % 3 == 0:d}"
                                            for i in range(60)]
        p = self.write("risk.csv", "\n".join(lines) + "\n")
        out = os.path.join(self.tmp, "report.json")
        tix = os.path.join(self.tmp, "tickets.csv")
        r = run_cli("plan", "--enable", "--input", p, "--capacity", "5", "--weeks", "2", "--bootstrap", "50",
                    "--rank-only-state", "41326", "--out", out, "--tickets-csv", tix)
        self.assertEqual(r.returncode, 0, r.stderr)
        with open(out, encoding="utf-8") as f:
            rep = json.load(f)
        self.assertEqual(rep["schema"], ops.SCHEMA_CAPACITY)
        self.assertEqual(rep["tickets_issued"], 10)
        with open(tix, encoding="utf-8") as f:
            self.assertEqual(f.readline().strip(), "week,slot,rank,row,risk,rank_only")
            self.assertEqual(len(f.read().strip().splitlines()), 10)
        r2 = run_cli("plan", "--enable", "--input", p, "--capacity", "5", "--out", out)
        self.assertEqual(r2.returncode, 1)
        self.assertIn("already exists", r2.stderr)


class StrictJsonAndFiles(_Sandbox):
    def test_strict_json(self):
        for text, msg in (('[{"risk": NaN}]', "constant"), ('[{"risk": Infinity}]', "constant"),
                          ('{"rows": [], "rows": []}', "duplicate"), ("[" + "1" * 4301 + "]", "4300"),
                          ("[1e309]", "exponent"), ("[1e-400]", "exponent"), ("[1.0e0400]", "exponent"),
                          ("[[[[" * 300000 + "]]]]" * 300000, "deeper than 64")):
            with self.assertRaises(ops.V53Error) as cm:
                ops.strict_json_loads(text)
            self.assertIn(msg, str(cm.exception))
        self.assertEqual(ops.strict_json_loads("[1e308, " + "9" * 4300 + "]")[0], 1e308)

    def test_json_rows_wrapper_and_bool_risk(self):
        p = self.write("r.json", json.dumps({"rows": [{"risk": 0.3}, {"risk": False}]}))
        rows = ops.load_rows(p, "json", ops.CAPACITY_COLUMNS)
        with self.assertRaises(ops.V53Error):
            ops.plan_weekly_tickets(rows, 1, enabled=True)

    def test_path_checks(self):
        good = self.write("ok.csv", "risk\n0.5\n")
        self.assertEqual(len(ops.load_rows(good, "csv", ops.CAPACITY_COLUMNS)), 1)
        link = os.path.join(self.tmp, "link.csv")
        os.symlink(good, link)
        sub = os.path.join(self.tmp, "sub")
        os.mkdir(sub)
        shutil.copy(good, os.path.join(sub, "ok.csv"))
        sublink = os.path.join(self.tmp, "sublink")
        os.symlink(sub, sublink)
        fifo = os.path.join(self.tmp, "fifo")
        os.mkfifo(fifo)
        cases = [link, os.path.join(sublink, "ok.csv"), os.path.join(sub, "..", "ok.csv"), good + "\n",
                 "bad\x00name", "", fifo, sub, os.path.join(self.tmp, "missing.csv")]
        for c in cases:
            t0 = time.perf_counter()
            with self.assertRaises((ops.V53Error, OSError, ValueError), msg=repr(c)):
                ops.read_text(c)
            self.assertLess(time.perf_counter() - t0, 1.0)
        with self.assertRaises(ops.V53Error):
            ops.read_text(b"/etc/hosts")

    def test_size_cap_and_utf8(self):
        big = self.write("big.csv", "risk\n" + "0.5\n" * 1000)
        with self.assertRaises(ops.V53Error):
            ops.read_bytes(big, max_bytes=100)
        bad = self.write("bad.csv", b"risk\n\xff\xfe\n")
        with self.assertRaises(ops.V53Error):
            ops.read_text(bad)
        bom = self.write("bom.csv", b"\xef\xbb\xbfrisk\n0.5\n")
        self.assertEqual(len(ops.load_rows(bom, "csv", ops.CAPACITY_COLUMNS)), 1)

    def test_write_new_file_is_exclusive_and_no_follow(self):
        target = os.path.join(self.tmp, "victim.txt")
        self.write("victim.txt", "keep")
        link = os.path.join(self.tmp, "out.json")
        os.symlink(target, link)
        for p in (target, link):
            with self.assertRaises(OSError):
                ops.write_new_file(p, "x")
        with open(target, encoding="utf-8") as f:
            self.assertEqual(f.read(), "keep")
        n = ops.write_new_file(os.path.join(self.tmp, "fresh.json"), "{}\n")
        self.assertEqual(n, 3)


class CliHardening(_Sandbox):
    def test_usage_errors(self):
        p = self.write("r.csv", "risk\n0.5\n")
        cases = [
            ("plan", "--enable", "--enable", "--input", p, "--capacity", "1"),
            ("plan", "--enable", "--input", p, "--capacity", "1", "--capacity", "2"),
            ("plan", "--enable", "--input", p, "--input", p, "--capacity", "1"),
            ("plan", "--enab", "--input", p, "--capacity", "1"),
            ("plan", "--enable", "--inp", p, "--capacity", "1"),
            ("plan", "--enable", "--input", p, "--cap", "1"),
            ("plan", "--enable", "--input", p, "--capacity", "1.0"),
            ("plan", "--enable", "--input", p, "--capacity", "-1"),
            ("plan", "--enable", "--input", p, "--capacity", "0"),
            ("plan", "--enable=yes", "--input", p, "--capacity", "1"),
            ("plan", "--enable", "--input", p + "\x01", "--capacity", "1"),
            ("plan", "--enable", "--input", os.path.join(self.tmp, "a", "..", "r.csv"), "--capacity", "1"),
            ("dupes", "--enable", "--input", p, "--threshold", "nan"),
            ("dupes", "--enable", "--input", p, "--threshold", "0.4"),
            ("dupes", "--enable", "--input", p, "--threshold", "0.7", "--threshold", "0.8"),
            ("bench", "--enable", "--input", p, "--copies", "0"),
            ("pla", "--enable", "--input", p, "--capacity", "1"),
            ("plan", "--enable", "--input", p, "--capacity", "1", "extra"),
        ]
        for args in cases:
            for opt in (False, True):
                r = run_cli(*args, optimize=opt)
                self.assertEqual(r.returncode, 2, (args, opt, r.stderr))
                self.assertEqual(r.stdout, "")

    def test_bad_input_exit_1_without_echo(self):
        p = self.write("r.csv", "PetID,risk\nzz9secret,0.5\n")
        r = run_cli("plan", "--enable", "--input", p, "--capacity", "1")
        self.assertEqual(r.returncode, 1)
        self.assertNotIn("zz9secret", r.stderr + r.stdout)


class DuplicateScorer(_Sandbox):
    def test_normalise(self):
        self.assertEqual(ops.normalise_text("Kucing   COMEL!!  sihat"), "cat cute healthy")
        self.assertEqual(ops.normalise_text("Ｆｕｌｌ－width"), "full width")
        self.assertEqual(ops.normalise_text("..."), "")

    def test_flags_near_duplicates_and_not_distinct_texts(self):
        texts = synthetic_corpus(300, seed=11)
        a = texts[5]
        texts.append(a.replace(a[10], "q", 1))                 # one edit
        texts.append(a.replace("cat", "kucing").replace("dog", "anjing"))  # BM/EN swap (maybe no-op)
        texts.append("short dog")                               # too short to compare
        texts.append("short dog")
        rep = ops.score_duplicates([{"text": t} for t in texts], enabled=True)
        pairs = {(p["row_a"], p["row_b"]) for p in rep["pairs"]}
        self.assertIn((6, 301), pairs)
        self.assertIn((6, 302), pairs)
        self.assertNotIn((303, 304), pairs)
        involved = {r for pr in pairs for r in pr}
        self.assertLessEqual(involved, {6, 301, 302})
        self.assertEqual(rep["skipped_buckets"], 0)

    def test_deterministic_and_no_text_echo(self):
        texts = synthetic_corpus(200, seed=12)
        texts.append(texts[0] + " zz9secretmarker")
        r1 = ops.score_duplicates(texts, enabled=True)
        r2 = ops.score_duplicates(list(texts), enabled=True)
        self.assertEqual(r1, r2)
        blob = json.dumps(r1)
        self.assertNotIn("zz9secretmarker", blob)
        self.assertNotIn(texts[0][:20], blob)
        self.assertEqual(set(r1["pairs"][0]), {"row_a", "row_b", "jaccard"})

    def test_threshold_and_text_validation(self):
        for th in (0.49, 1.01, float("nan"), True, "0.7"):
            with self.assertRaises(ops.V53Error):
                ops.score_duplicates(["a"], threshold=th, enabled=True)
        with self.assertRaises(ops.V53Error):
            ops.score_duplicates([{"text": 5}], enabled=True)
        with self.assertRaises(ops.V53Error):
            ops.score_duplicates([{"text": "a" * (ops.MAX_TEXT_CELL + 1)}], enabled=True)

    def test_synthetic_benchmark_meets_preregistered_gate(self):
        texts = synthetic_corpus(3000, seed=13)
        rep = ops.injected_copy_benchmark(texts, n_copies=600, seed=42, n_random_pairs=20000, enabled=True)
        self.assertTrue(rep["gate"]["pass"], rep)
        self.assertGreaterEqual(rep["precision"], 0.975)
        self.assertGreaterEqual(rep["precision_wilson_lb95"], 0.9658)
        self.assertGreaterEqual(rep["recall"]["typo1"], 0.80)
        self.assertEqual(rep["random_distinct_pairs_flagged"], 0)
        self.assertEqual(rep["random_distinct_pairs_checked"], 20000)
        rep2 = ops.injected_copy_benchmark(texts, n_copies=600, seed=42, n_random_pairs=20000, enabled=True)
        self.assertEqual(rep, rep2)

    def test_benchmark_groups_are_never_reported(self):
        texts = synthetic_corpus(400, seed=14)
        groups = [f"grp-secret-{i % 7}" for i in range(400)]
        rep = ops.injected_copy_benchmark(texts, n_copies=60, n_random_pairs=500, groups=groups, enabled=True)
        self.assertNotIn("grp-secret", json.dumps(rep))
        self.assertEqual(rep["random_pairs_rule"], "different group, different text")
        with self.assertRaises(ops.V53Error):
            ops.injected_copy_benchmark(texts, groups=groups[:-1], enabled=True)

    def test_wilson(self):
        self.assertAlmostEqual(ops.wilson_lower(975, 1000), 0.9636, places=3)
        self.assertEqual(ops.wilson_lower(0, 0), 0.0)

    def test_cli_dupes_json(self):
        texts = synthetic_corpus(50, seed=15)
        texts.append(texts[3])
        p = self.write("t.json", json.dumps([{"text": t} for t in texts]))
        r = run_cli("dupes", "--enable", "--input", p, "--format", "json")
        self.assertEqual(r.returncode, 0, r.stderr)
        rep = json.loads(r.stdout)
        self.assertEqual([(x["row_a"], x["row_b"]) for x in rep["pairs"]], [(4, 51)])


class ReDoSAndAst(_Sandbox):
    LIMIT = 0.040
    SIZE = 72 * 1024

    def timed(self, fn, s):
        best = None
        for _ in range(3):
            t0 = time.perf_counter()
            fn(s)
            dt = time.perf_counter() - t0
            best = dt if best is None else min(best, dt)
        return best

    def test_regexes_linear_on_72k(self):
        payloads = ["1" * self.SIZE, "1" * (self.SIZE - 1) + "x", "." * self.SIZE, "1." + "1" * self.SIZE,
                    "1e" + "1" * self.SIZE, "+" * self.SIZE, ("1." * (self.SIZE // 2)), "9" * self.SIZE + "\n"]
        for pat in (ops.NUM_RE, ops.INT_RE):
            for s in payloads:
                self.assertLess(self.timed(pat.match, s), self.LIMIT, (pat.pattern, s[:8]))

    def test_cli_number_parsers_and_cells_fast_on_72k(self):
        for s in ("1" * self.SIZE, "0." + "5" * self.SIZE):
            with self.assertRaises(ops.V53Error):
                self.timed(lambda v: ops._num(v, "risk", 1), s)
            t0 = time.perf_counter()
            try:
                ops._num(s, "risk", 1)
            except ops.V53Error:
                pass
            self.assertLess(time.perf_counter() - t0, self.LIMIT)

    def test_no_assert_statements(self):
        for p in (SRC, CLI, Path(__file__).resolve()):
            with open(p, encoding="utf-8") as f:
                tree = ast.parse(f.read(), filename=str(p))
            self.assertEqual(sum(isinstance(n, ast.Assert) for n in ast.walk(tree)), 0, p)


class Delta1Findings(_Sandbox):
    """Item 457 Round-0 review: I-1 Unicode path categories, I-2 JSON depth cap, N-1 outputs, N-2 BOM."""

    # one character per forbidden category (Cn U+0378 is unassigned in Unicode 13 through 15.1)
    BAD_CHARS = {
        "Cc-C0": "\x01", "Cc-DEL": "\x7f", "Cc-C1-NEL": "\u0085", "Cc-C1-CSI": "\u009b",
        "Cf-ZWSP": "\u200b", "Cf-RLO": "\u202e", "Cf-BOM": "\ufeff", "Cs-high": "\ud800", "Cs-low": "\udcff",
        "Co": "\ue000", "Cn": "\u0378", "Zl": "\u2028", "Zp": "\u2029",
    }

    def load_cli(self):
        spec = importlib.util.spec_from_file_location("v53_cli_under_test", CLI)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod

    def test_i1_every_forbidden_category_refused_by_api(self):
        for name, ch in self.BAD_CHARS.items():
            self.assertIn(__import__("unicodedata").category(ch), ops.FORBIDDEN_PATH_CATEGORIES, name)
            p = os.path.join(self.tmp, "a" + ch + "b.json")
            for fn in (ops.check_path, ops.read_text, lambda x: ops.write_new_file(x, "{}")):
                with self.assertRaises(ops.V53Error, msg=name):
                    fn(p)
        self.assertEqual(sorted(os.listdir(self.tmp)), [])

    def test_i1_ordinary_unicode_paths_still_work(self):
        for name in ("kucing-猫.csv", "café.csv", "a b.csv"):
            p = self.write(name, "risk\n0.5\n")
            self.assertEqual(len(ops.load_rows(p, "csv", ops.CAPACITY_COLUMNS)), 1)

    def test_i1_cli_exit_2_for_every_category_without_traceback(self):
        cli = self.load_cli()
        good = self.write("r.csv", "risk\n0.5\n")
        for name, ch in self.BAD_CHARS.items():
            bad = os.path.join(self.tmp, "x" + ch + ".json")
            for argv in (["plan", "--enable", "--input", good, "--capacity", "1", "--out", bad],
                         ["plan", "--enable", "--input", bad, "--capacity", "1"],
                         ["plan", "--enable", "--input", good, "--capacity", "1", "--tickets-csv", bad]):
                err = io.StringIO()
                with self.assertRaises(SystemExit, msg=name) as cm, contextlib.redirect_stderr(err):
                    cli.build_parser().parse_args(argv)
                self.assertEqual(cm.exception.code, 2, name)
                self.assertIn("character in path", err.getvalue())
                self.assertNotIn("Traceback", err.getvalue())
        self.assertEqual(sorted(os.listdir(self.tmp)), ["r.csv"])

    def test_i1_cli_subprocess_bidi_and_surrogate(self):
        good = self.write("r.csv", "risk\n0.5\n")
        for ch in ("\u202e", "\u0085", "\u2028", "\udcff"):
            r = run_cli("plan", "--enable", "--input", good, "--capacity", "1",
                        "--out", os.path.join(self.tmp, "o" + ch + ".json"))
            self.assertEqual(r.returncode, 2, (repr(ch), r.stderr))
            self.assertNotIn("Traceback", r.stderr)
        self.assertEqual(sorted(os.listdir(self.tmp)), ["r.csv"])

    def test_i2_depth_cap_identical_on_every_python(self):
        for depth in (65, 1000, 5000, 20000):
            for text in ("[" * depth + "]" * depth, '{"a":' * depth + "1" + "}" * depth):
                with self.assertRaises(ops.V53Error) as cm:
                    ops.strict_json_loads(text)
                self.assertEqual(str(cm.exception), "JSON nesting deeper than 64", depth)
        expected = []
        for _ in range(63):
            expected = [expected]
        self.assertEqual(ops.strict_json_loads("[" * 64 + "]" * 64), expected)
        obj = ops.strict_json_loads('{"a":' * 63 + "1" + "}" * 63)
        for _ in range(62):
            obj = obj["a"]
        self.assertEqual(obj, {"a": 1})

    def test_i2_brackets_inside_strings_do_not_count(self):
        deep_str = json.dumps("[" * 5000 + '\\"{' * 100)
        self.assertEqual(ops.strict_json_loads("[" + deep_str + "]")[0], "[" * 5000 + '\\"{' * 100)
        self.assertEqual(ops.strict_json_loads('["\\\\", ["]"]]'), ["\\", ["]"]])
        with self.assertRaises(ops.V53Error):
            ops.strict_json_loads('["unterminated ' + "[" * 100)
        with self.assertRaises(ops.V53Error):
            ops.strict_json_loads('["a"]' + "[" * 65)

    def test_i2_depth_scan_linear_on_72k(self):
        n = 72 * 1024
        payloads = ["[" * n, "]" * n, '"' + "a" * n, '"' + '\\"' * (n // 2), '"\\' * (n // 2), '["' + "\\\\" * (n // 2),
                    ('"",' * (n // 3)), "{" * 64 + '"' * n]
        for s in payloads:
            best = None
            for _ in range(3):
                t0 = time.perf_counter()
                try:
                    ops.json_depth_ok(s)
                except ops.V53Error:
                    pass
                dt = time.perf_counter() - t0
                best = dt if best is None else min(best, dt)
            self.assertLess(best, 0.040, s[:6])

    def test_n1_outputs_preflighted_and_never_half_written(self):
        p = self.write("risk.csv", "risk\n0.5\n0.4\n")
        existing = self.write("exists.json", "keep")
        tix = os.path.join(self.tmp, "tickets.csv")
        r = run_cli("plan", "--enable", "--input", p, "--capacity", "1", "--tickets-csv", tix, "--out", existing)
        self.assertEqual(r.returncode, 1)
        self.assertFalse(os.path.lexists(tix))
        same = os.path.join(self.tmp, "same.out")
        r = run_cli("plan", "--enable", "--input", p, "--capacity", "1", "--tickets-csv", same, "--out", same)
        self.assertEqual(r.returncode, 1)
        self.assertIn("different files", r.stderr)
        self.assertFalse(os.path.lexists(same))
        with open(existing, encoding="utf-8") as f:
            self.assertEqual(f.read(), "keep")

    def test_n1_report_write_failure_removes_tickets(self):
        cli = self.load_cli()
        p = self.write("risk.csv", "risk\n0.5\n")
        tix = os.path.join(self.tmp, "t.csv")
        out = os.path.join(self.tmp, "o.json")
        args = cli.build_parser().parse_args(["plan", "--enable", "--input", p, "--capacity", "1",
                                              "--tickets-csv", tix, "--out", out])
        report = cli.run(args)
        self.write("o.json", "raced")   # appears after the preflight, before the report write
        with self.assertRaises(OSError):
            cli._write_outputs(args, report, "{}\n")
        self.assertFalse(os.path.lexists(tix))

    def test_n2_bom_symmetric_between_string_and_file(self):
        self.assertEqual(ops.strict_json_loads("\ufeff[1]"), [1])
        p = self.write("b.json", b"\xef\xbb\xbf" + json.dumps([{"risk": 0.5}]).encode("utf-8"))
        self.assertEqual(ops.load_rows(p, "json", ops.CAPACITY_COLUMNS), [{"risk": 0.5}])
        with self.assertRaises(ops.V53Error):
            ops.strict_json_loads("\ufeff\ufeff[1]")


if __name__ == "__main__":
    unittest.main()
