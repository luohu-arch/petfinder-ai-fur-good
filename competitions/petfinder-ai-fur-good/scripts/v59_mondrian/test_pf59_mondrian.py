"""Item 873 W-PF59-MONDRIAN-CV unit tests (pure stdlib unittest, offline CPU only).

Run:  python3 -I -B -W error -m unittest test_pf59_mondrian.py
"""

import ast
import csv
import json
import math
import os
import re
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import mondrian_triage_calibrator as cal  # noqa: E402

CAL_PATH = os.path.join(HERE, "mondrian_triage_calibrator.py")
TEST_PATH = os.path.join(HERE, "test_pf59_mondrian.py")
NOTES_PATH = os.path.join(HERE, "V59_JUDGE_IMPACT_NOTES.md")
TRAIN_CSV = "/Users/luogu/orca/kaggle-ops/competitions/petfinder-ai-fur-good/data/raw/train.csv"
ALLOWED_CALIBRATOR_IMPORTS = frozenset((
    "argparse", "array", "collections", "csv", "hashlib", "json", "math", "os", "sys",
))
FORBIDDEN_IMPORTS = frozenset((
    "subprocess", "socket", "ssl", "urllib", "http", "ftplib", "smtplib", "requests",
    "numpy", "scipy", "sklearn", "pandas", "torch", "lightgbm", "xgboost",
))


def _run_cli(args):
    return subprocess.run(
        [sys.executable, "-I", "-B", "-W", "error", CAL_PATH] + args,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        cwd=HERE,
        check=False,
    )


def _scan_text_for_ids(text, id_set):
    """Linear-time scan of all 9-char and 32-char alphanumeric windows against train IDs."""
    hits = 0
    for token in re.findall(r"[A-Za-z0-9]{9,}", text):
        tlen = len(token)
        if tlen in (9, 32) and token in id_set:
            hits += 1
            continue
        if tlen >= 9:
            for i in range(tlen - 8):
                if token[i:i + 9] in id_set:
                    hits += 1
        if tlen >= 32:
            for i in range(tlen - 31):
                if token[i:i + 32] in id_set:
                    hits += 1
    return hits


class StaticAndHygieneTests(unittest.TestCase):
    def test_ast_python39_clean(self):
        for path in (CAL_PATH, TEST_PATH):
            with open(path, "r", encoding="ascii") as fh:
                src = fh.read()
            tree = ast.parse(src, filename=path, feature_version=(3, 9))
            self.assertIsInstance(tree, ast.Module)

    def test_zero_network_or_subprocess_imports(self):
        with open(CAL_PATH, "r", encoding="ascii") as fh:
            tree = ast.parse(fh.read(), filename=CAL_PATH, feature_version=(3, 9))
        found = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    found.add(alias.name.split(".")[0])
            elif isinstance(node, ast.ImportFrom) and node.module:
                found.add(node.module.split(".")[0])
        self.assertFalse(found & FORBIDDEN_IMPORTS, "forbidden imports: %s" % sorted(found & FORBIDDEN_IMPORTS))
        self.assertTrue(found.issubset(ALLOWED_CALIBRATOR_IMPORTS), "unexpected imports: %s" % sorted(found))

    def test_file_hygiene_ascii_lf_col120_no_at_no_heredoc(self):
        at_ch = chr(64)
        heredoc = "<" + "<"
        for path in (CAL_PATH, TEST_PATH, NOTES_PATH):
            if not os.path.isfile(path):
                continue
            with open(path, "rb") as fh:
                raw = fh.read()
            self.assertNotIn(b"\r", raw, path)
            self.assertNotIn(b"\x00", raw, path)
            self.assertTrue(raw.endswith(b"\n"), path)
            self.assertFalse(raw.endswith(b"\n\n"), path)
            text = raw.decode("ascii")
            self.assertNotIn(at_ch, text, path)
            self.assertNotIn(heredoc, text, path)
            for idx, line in enumerate(text.splitlines(), 1):
                self.assertLessEqual(len(line), 120, "%s:%d len=%d" % (os.path.basename(path), idx, len(line)))


class MathAndConformalUnitTests(unittest.TestCase):
    def test_shelter_tier_boundaries(self):
        self.assertEqual(cal.shelter_tier_for_count(0), "singleton")
        self.assertEqual(cal.shelter_tier_for_count(1), "singleton")
        self.assertEqual(cal.shelter_tier_for_count(2), "small")
        self.assertEqual(cal.shelter_tier_for_count(5), "small")
        self.assertEqual(cal.shelter_tier_for_count(6), "medium")
        self.assertEqual(cal.shelter_tier_for_count(20), "medium")
        self.assertEqual(cal.shelter_tier_for_count(21), "large")
        self.assertEqual(cal.shelter_tier_for_count(500), "large")

    def test_conformal_quantile_exact_and_edges(self):
        scores = [float(i) for i in range(19, 0, -1)]
        self.assertEqual(cal.conformal_quantile(scores, 0.10), 18.0)
        self.assertEqual(cal.conformal_quantile(scores, 0.20), 16.0)
        self.assertEqual(cal.conformal_quantile([2.0, 2.0, 2.0, 2.0, 2.0, 2.0, 2.0, 2.0, 2.0], 0.10), 2.0)
        self.assertTrue(math.isinf(cal.conformal_quantile([], 0.10)))
        self.assertTrue(math.isinf(cal.conformal_quantile([1.0, 2.0], 0.10)))
        self.assertTrue(math.isinf(cal.conformal_quantile([1.0] * 8, 0.10)))
        self.assertEqual(cal.conformal_quantile([1.0] * 9, 0.10), 1.0)

    def test_hierarchical_shrinkage_cases(self):
        # n=0 -> fallback to parent
        q, shrunk, fb = cal.hierarchical_conformal_quantile([], 0.10, 1.75, 30)
        self.assertEqual((q, shrunk, fb), (1.75, True, True))
        # tiny n (rank > n) -> fallback to parent
        q, shrunk, fb = cal.hierarchical_conformal_quantile([0.5, 0.9, 1.2], 0.10, 1.75, 30)
        self.assertEqual((q, shrunk, fb), (1.75, True, True))
        # 0 < n < min_group_n with finite rank -> convex blend w * q_sub + (1 - w) * parent
        scores = [float(i) for i in range(1, 16)]
        q, shrunk, fb = cal.hierarchical_conformal_quantile(scores, 0.10, 20.0, 30)
        self.assertAlmostEqual(q, 0.5 * 15.0 + 0.5 * 20.0, places=9)
        self.assertTrue(shrunk)
        self.assertFalse(fb)
        # n >= min_group_n -> exact subgroup quantile
        big = [float(i) for i in range(1, 31)]
        q, shrunk, fb = cal.hierarchical_conformal_quantile(big, 0.10, 99.0, 30)
        self.assertEqual(q, 28.0)
        self.assertFalse(shrunk)
        self.assertFalse(fb)

    def test_ridge_and_solve_linear(self):
        xs = [(float(i), float((i * 3) % 7)) for i in range(1, 41)]
        ys = [2.0 + 3.0 * x[0] - 1.5 * x[1] for x in xs]
        mdl = cal.RidgeModel().fit(xs, ys, lam=1e-6)
        self.assertAlmostEqual(mdl.predict((5.0, 2.0)), 2.0 + 15.0 - 3.0, places=4)
        with self.assertRaises(ValueError):
            cal.solve_linear([[1.0, 1.0], [1.0, 1.0]], [1.0, 2.0])

    def test_qwk_brier_ece_metrics(self):
        yt = [0, 1, 2, 3, 4] * 10
        self.assertAlmostEqual(cal.quadratic_weighted_kappa(yt, yt), 1.0, places=9)
        self.assertAlmostEqual(cal.quadratic_weighted_kappa(yt, [2] * len(yt)), 0.0, places=9)
        self.assertAlmostEqual(cal.brier_score([0.0, 1.0, 0.0, 1.0], [0.0, 1.0, 0.0, 1.0]), 0.0, places=9)
        self.assertAlmostEqual(cal.brier_score([0.5, 0.5], [0.0, 1.0]), 0.25, places=9)
        self.assertAlmostEqual(cal.expected_calibration_error([0.05, 0.95], [0.0, 1.0]), 0.05, places=9)
        self.assertAlmostEqual(cal.expected_calibration_error([0.5, 0.5], [0.0, 1.0]), 0.0, places=9)

    def test_group_kfold_synthetic_zero_overlap(self):
        counts = [1] * 40 + [3] * 20 + [10] * 10 + [25] * 6
        for seed in (1, 873, 2026):
            fold_of = cal.assign_group_kfold(counts, n_folds=5, seed=seed)
            self.assertEqual(len(fold_of), len(counts))
            fold_sets = [set() for _ in range(5)]
            for gidx, f in enumerate(fold_of):
                self.assertIn(f, (0, 1, 2, 3, 4))
                fold_sets[f].add(gidx)
            for i in range(5):
                for j in range(i + 1, 5):
                    self.assertFalse(fold_sets[i] & fold_sets[j])
            self.assertEqual(sum(len(s) for s in fold_sets), len(counts))

    def test_selftest_in_process_invariants(self):
        st = cal.run_selftest(alpha=0.10, seed=873, min_group_n=30)
        self.assertTrue(st["selftest_ok"], st["checks"])
        self.assertTrue(all(st["checks"].values()))
        self.assertGreater(
            st["synthetic_summary"]["mondrian_tier_worst_tier"],
            st["synthetic_summary"]["baseline_abs_worst_tier"],
        )

    def test_alpha_monotonicity_synthetic(self):
        recs, cnts = cal.make_synthetic_records(seed=873)
        r10 = cal.evaluate_records(recs, cnts, alpha=0.10, seed=873, source_label="syn")
        r20 = cal.evaluate_records(recs, cnts, alpha=0.20, seed=873, source_label="syn")
        for arm in cal.ARM_NAMES:
            self.assertGreaterEqual(
                r10["arms"][arm]["mean_interval_width_classes"],
                r20["arms"][arm]["mean_interval_width_classes"],
                arm,
            )
            self.assertGreaterEqual(
                r10["arms"][arm]["overall_coverage"],
                r20["arms"][arm]["overall_coverage"],
                arm,
            )

    def test_seed_sensitivity_synthetic(self):
        s1 = cal.run_selftest(alpha=0.10, seed=873)
        s2 = cal.run_selftest(alpha=0.10, seed=873)
        s3 = cal.run_selftest(alpha=0.10, seed=999)
        self.assertEqual(json.dumps(s1, sort_keys=True), json.dumps(s2, sort_keys=True))
        self.assertNotEqual(json.dumps(s1, sort_keys=True), json.dumps(s3, sort_keys=True))


class RealTrainCsvTests(unittest.TestCase):
    def setUpClass(cls):
        records, group_counts, meta = cal.load_train_csv(TRAIN_CSV, seed=873)
        cls.meta = meta
        cls.fold_of = cal.assign_group_kfold(group_counts, n_folds=5, seed=873)
        cls.n_groups = len(group_counts)
        cls.group_counts = group_counts
        cls.res = cal.evaluate_records(records, group_counts, alpha=0.10, seed=873, min_group_n=30)
        del records

    setUpClass = classmethod(setUpClass)

    def test_group_kfold_real_train_zero_overlap(self):
        self.assertEqual(self.meta["n_rows"], 14993)
        self.assertEqual(self.meta["n_unique_rescuers"], 5595)
        self.assertEqual(self.n_groups, 5595)
        fold_sets = [set() for _ in range(5)]
        fold_rows = [0] * 5
        for gidx, f in enumerate(self.fold_of):
            fold_sets[f].add(gidx)
            fold_rows[f] += self.group_counts[gidx]
        for i in range(5):
            for j in range(i + 1, 5):
                self.assertFalse(fold_sets[i] & fold_sets[j])
        self.assertEqual(sum(fold_rows), 14993)
        self.assertLessEqual(max(fold_rows) - min(fold_rows), 60)

    def test_real_csv_counts_and_zero_overlap(self):
        self.assertEqual(self.res["dataset"]["n_rows"], 14993)
        self.assertEqual(self.res["dataset"]["n_unique_rescuers"], 5595)
        self.assertEqual(self.res["protocol"]["group_overlap_pairs"], 0)
        self.assertEqual(len(self.res["folds"]), 5)
        self.assertEqual(sum(f["n_test"] for f in self.res["folds"]), 14993)
        self.assertEqual(sum(f["n_rescuers_test"] for f in self.res["folds"]), 5595)

    def test_real_csv_all_arms_bounded_and_finite(self):
        self.assertEqual(sorted(self.res["arms"].keys()), sorted(cal.ARM_NAMES))
        for arm, stats in self.res["arms"].items():
            cov = stats["overall_coverage"]
            wid = stats["mean_interval_width_classes"]
            ss = stats["mean_discrete_set_size"]
            self.assertTrue(math.isfinite(cov) and 0.85 <= cov <= 0.95, (arm, cov))
            self.assertTrue(math.isfinite(wid) and 0.5 <= wid <= 4.0, (arm, wid))
            self.assertTrue(math.isfinite(ss) and 1.0 <= ss <= 5.0, (arm, ss))
            self.assertEqual(sorted(stats["per_shelter_tier_coverage"].keys()), sorted(cal.SHELTER_TIERS))
            self.assertEqual(stats["worst_shelter_tier_coverage"], min(stats["per_shelter_tier_coverage"].values()))

    def test_real_csv_mondrian_worst_tier_gain(self):
        arms = self.res["arms"]
        base_abs_wt = arms["baseline_abs"]["worst_shelter_tier_coverage"]
        base_norm_wt = arms["baseline_norm"]["worst_shelter_tier_coverage"]
        for arm in ("mondrian_tier", "mondrian_tier_type_age", "mondrian_tier_photo_health", "mondrian_adaptive"):
            self.assertGreater(arms[arm]["worst_shelter_tier_coverage"], base_abs_wt, arm)
            self.assertGreater(arms[arm]["worst_shelter_tier_coverage"], base_norm_wt, arm)

    def test_real_csv_shrinkage_activates_on_small_groups(self):
        sh = self.res["arms"]["mondrian_tier_photo_health"]["shrinkage"]
        self.assertEqual(sh["total_cells"], 60)
        self.assertGreater(sh["shrinkage_activations"], 0)
        self.assertGreater(sh["fallback_only_activations"], 0)
        self.assertLessEqual(sh["fallback_only_activations"], sh["shrinkage_activations"])

    def test_real_csv_honest_subgroups_below_target(self):
        target = self.res["protocol"]["target_coverage"]
        for arm, stats in self.res["arms"].items():
            expected = {}
            for k, v in stats["per_shelter_tier_coverage"].items():
                if v < target:
                    expected["shelter_tier:" + k] = v
            for k, v in stats["per_type_age_coverage"].items():
                if v < target:
                    expected["type_age:" + k] = v
            for k, v in stats["per_photo_health_coverage"].items():
                if v < target:
                    expected["photo_health:" + k] = v
            self.assertEqual(stats["subgroups_below_target"], expected, arm)

    def test_real_csv_base_oof_metrics_valid(self):
        bm = self.res["base_predictor_oof"]
        self.assertTrue(-1.0 <= bm["ordinal_qwk_prior_matched"] <= 1.0)
        self.assertTrue(-1.0 <= bm["ordinal_qwk_rounded"] <= 1.0)
        self.assertGreater(bm["ordinal_qwk_prior_matched"], 0.20)
        self.assertTrue(0.0 < bm["mae_ordinal_classes"] < 2.0)
        for key in ("brier_long_stay_ridge", "brier_long_stay_logreg"):
            self.assertTrue(0.0 < bm[key] < 0.30, key)
        for key in ("ece_long_stay_ridge", "ece_long_stay_logreg"):
            self.assertTrue(0.0 <= bm[key] < 0.10, key)

    def test_real_csv_urgency_queue_invariants(self):
        uq = self.res["urgency_queue"]
        self.assertEqual(uq["long_stay_n"], 4197)
        for key in (
            "point_ranking",
            "baseline_norm_upper_ranking",
            "mondrian_tier_upper_ranking",
            "mondrian_adaptive_upper_ranking",
        ):
            q = uq[key]
            self.assertEqual(sum(q["tier_counts"].values()), 14993)
            self.assertTrue(0.0 <= q["critical_precision_long_stay"] <= 1.0)
            self.assertTrue(0.0 <= q["recall_long_stay_in_critical_high"] <= 1.0)


class CliAndLeakGateTests(unittest.TestCase):
    def test_cli_selftest_x2_byte_identical(self):
        r1 = _run_cli(["--selftest"])
        r2 = _run_cli(["--selftest"])
        self.assertEqual((r1.returncode, r2.returncode), (0, 0), r1.stderr)
        self.assertEqual(r1.stdout, r2.stdout)
        parsed = json.loads(r1.stdout.decode("ascii"))
        self.assertTrue(parsed["selftest_ok"])

    def test_cli_eval_x2_byte_identical(self):
        args = ["--eval", "--train-csv", TRAIN_CSV, "--alpha", "0.10", "--seed", "873"]
        r1 = _run_cli(args)
        r2 = _run_cli(args)
        self.assertEqual((r1.returncode, r2.returncode), (0, 0), r1.stderr)
        self.assertEqual(r1.stdout, r2.stdout)
        parsed = json.loads(r1.stdout.decode("ascii"))
        self.assertEqual(parsed["schema"], cal.SCHEMA_EVAL)
        self.assertEqual(parsed["dataset"]["n_rows"], 14993)

    def test_cli_rc2_refusal_matrix(self):
        bad_cases = (
            [],
            ["--eval", "--selftest"],
            ["--eval"],
            ["--selftest", "--train-csv", TRAIN_CSV],
            ["--eval", "--train-csv", os.path.join(HERE, "does_not_exist.csv")],
            ["--eval", "--train-csv", HERE],
            ["--selftest", "--alpha", "0.0"],
            ["--selftest", "--alpha", "0.5"],
            ["--selftest", "--alpha", "-0.1"],
            ["--selftest", "--alpha", "0.7"],
            ["--selftest", "--alpha", "nan"],
            ["--selftest", "--alpha", "abc"],
            ["--selftest", "--seed", "-1"],
            ["--selftest", "--min-group-n", "0"],
            ["--selftest", "--bogus-flag"],
        )
        for args in bad_cases:
            res = _run_cli(args)
            self.assertEqual(res.returncode, 2, args)
            self.assertEqual(res.stdout, b"", args)
            self.assertIn(b"REFUSED:", res.stderr, args)

    def test_cli_rc2_malformed_csv(self):
        with tempfile.TemporaryDirectory() as td:
            bad_cols = os.path.join(td, "bad_cols.csv")
            with open(bad_cols, "w", encoding="ascii") as fh:
                fh.write("Type,Age\n1,5\n")
            too_few = os.path.join(td, "too_few.csv")
            with open(too_few, "w", encoding="ascii") as fh:
                fh.write(",".join(cal.REQUIRED_CSV_COLUMNS) + "\n")
                fh.write("1,A,2,307,0,1,2,1,1,1,1,1,1,0,R1,0,desc,P1,2,2\n")
            bad_y = os.path.join(td, "bad_y.csv")
            with open(bad_y, "w", encoding="ascii") as fh:
                fh.write(",".join(cal.REQUIRED_CSV_COLUMNS) + "\n")
                for i in range(6):
                    fh.write("1,A,2,307,0,1,2,1,1,1,1,1,1,0,R%d,0,desc,P%d,2,9\n" % (i, i))
            for path in (bad_cols, too_few, bad_y):
                res = _run_cli(["--eval", "--train-csv", path, "--alpha", "0.10"])
                self.assertEqual(res.returncode, 2, path)
                self.assertEqual(res.stdout, b"", path)
                self.assertIn(b"REFUSED:", res.stderr, path)

    def test_zero_train_id_leakage_cli_and_pack(self):
        id_set = set()
        with open(TRAIN_CSV, "r", encoding="utf-8", newline="") as fh:
            for row in csv.DictReader(fh):
                id_set.add(row["PetID"])
                id_set.add(row["RescuerID"])
        self.assertEqual(len(id_set), 20588)

        # Scan CLI --eval JSON output.
        res = _run_cli(["--eval", "--train-csv", TRAIN_CSV, "--alpha", "0.10", "--seed", "873"])
        self.assertEqual(res.returncode, 0, res.stderr)
        cli_text = res.stdout.decode("ascii")
        self.assertEqual(_scan_text_for_ids(cli_text, id_set), 0)

        # Scan all deliverable files currently in the pack directory.
        for name in sorted(os.listdir(HERE)):
            fp = os.path.join(HERE, name)
            if os.path.isfile(fp):
                with open(fp, "r", encoding="ascii") as fh:
                    self.assertEqual(_scan_text_for_ids(fh.read(), id_set), 0, name)


if __name__ == "__main__":
    unittest.main(verbosity=1)
