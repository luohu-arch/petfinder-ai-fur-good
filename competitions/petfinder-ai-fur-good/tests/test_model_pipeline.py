"""Unit tests for the offline classical ML pipeline (src/model_pipeline.py)."""

from __future__ import annotations

import csv
import json
import math
import sys
import tempfile
import unittest
from pathlib import Path

COMPETITION_DIR = Path(__file__).resolve().parent.parent
if str(COMPETITION_DIR) not in sys.path:
    sys.path.insert(0, str(COMPETITION_DIR))

from src import model_pipeline as mp  # noqa: E402


class TestSchemaAndLeakage(unittest.TestCase):
    def test_validate_schema_accepts_synthetic_fixture(self) -> None:
        rows = mp.generate_synthetic_dataset(n_samples=30, seed=7)
        mp.validate_schema(rows, require_target=True)

    def test_validate_schema_rejects_empty_dataset(self) -> None:
        with self.assertRaises(mp.SchemaValidationError):
            mp.validate_schema([], require_target=True)

    def test_validate_schema_rejects_missing_required_column(self) -> None:
        rows = mp.generate_synthetic_dataset(n_samples=20, seed=1)
        del rows[0]["PhotoAmt"]
        with self.assertRaises(mp.SchemaValidationError):
            mp.validate_schema(rows, require_target=True)

    def test_validate_schema_rejects_invalid_target_value(self) -> None:
        rows = mp.generate_synthetic_dataset(n_samples=20, seed=2)
        rows[0]["AdoptionSpeed"] = 9
        with self.assertRaises(mp.SchemaValidationError):
            mp.validate_schema(rows, require_target=True)

    def test_validate_schema_rejects_non_numeric_field(self) -> None:
        rows = mp.generate_synthetic_dataset(n_samples=20, seed=3)
        rows[0]["Age"] = "unknown_age"
        with self.assertRaises(mp.SchemaValidationError):
            mp.validate_schema(rows, require_target=True)

    def test_anti_leakage_guard_blocks_ids_targets_and_post_columns(self) -> None:
        for bad_col in (
            "PetID",
            "RescuerID",
            "Name",
            "AdoptionSpeed",
            "post_adoption_funds",
            "target_urgency",
            "leak_signal",
            "actual_payout_usd",
        ):
            self.assertTrue(
                mp.AntiLeakageGuard.is_forbidden(bad_col),
                f"Expected {bad_col} to be blocked",
            )
            with self.assertRaises(mp.LeakageError):
                mp.AntiLeakageGuard.assert_no_leakage(["age_months_log", bad_col])

    def test_feature_names_pass_anti_leakage_guard(self) -> None:
        mp.AntiLeakageGuard.assert_no_leakage(mp.FEATURE_NAMES)

    def test_extract_raw_features_ignores_injected_leaky_fields(self) -> None:
        row = mp.generate_synthetic_dataset(n_samples=20, seed=4)[0]
        row_with_leak = dict(row)
        row_with_leak["AdoptionSpeed"] = 4
        row_with_leak["post_donation_total"] = 99999
        row_other_target = dict(row)
        row_other_target["AdoptionSpeed"] = 0

        f1 = mp.extract_raw_features(row_with_leak)
        f2 = mp.extract_raw_features(row_other_target)
        self.assertEqual(f1, f2)


class TestStratifiedKFold(unittest.TestCase):
    def test_zero_overlap_full_coverage_and_balance(self) -> None:
        labels = [0] * 60 + [1] * 40
        splits = mp.stratified_kfold_indices(labels, n_splits=5, seed=123)
        self.assertEqual(len(splits), 5)

        seen_val = []
        for train_idx, val_idx in splits:
            train_set = set(train_idx)
            val_set = set(val_idx)
            self.assertEqual(len(train_set & val_set), 0)
            self.assertEqual(len(train_set | val_set), len(labels))
            val_pos = sum(labels[i] for i in val_idx)
            self.assertEqual(val_pos, 8)
            seen_val.extend(val_idx)

        self.assertEqual(sorted(seen_val), list(range(len(labels))))

    def test_deterministic_for_same_seed(self) -> None:
        labels = [0, 1] * 30
        s1 = mp.stratified_kfold_indices(labels, n_splits=5, seed=99)
        s2 = mp.stratified_kfold_indices(labels, n_splits=5, seed=99)
        self.assertEqual(s1, s2)

    def test_raises_when_class_too_small_for_splits(self) -> None:
        labels = [0] * 10 + [1] * 2
        with self.assertRaises(ValueError):
            mp.stratified_kfold_indices(labels, n_splits=5, seed=42)

    def test_stratified_group_kfold_zero_group_overlap(self) -> None:
        rows = mp.generate_synthetic_dataset(n_samples=150, seed=31)
        labels = [mp.adoption_speed_to_urgency(r["AdoptionSpeed"]) for r in rows]
        groups = [r["RescuerID"] for r in rows]
        splits = mp.stratified_group_kfold_indices(labels, groups, n_splits=5, seed=31)
        self.assertEqual(len(splits), 5)

        seen_val = []
        for train_idx, val_idx in splits:
            self.assertGreater(len(val_idx), 0)
            self.assertEqual(len(set(train_idx) & set(val_idx)), 0)
            train_groups = {groups[i] for i in train_idx}
            val_groups = {groups[i] for i in val_idx}
            self.assertEqual(len(train_groups & val_groups), 0)
            seen_val.extend(val_idx)
        self.assertEqual(sorted(seen_val), list(range(len(rows))))

        # Deterministic for same seed
        splits_again = mp.stratified_group_kfold_indices(
            labels, groups, n_splits=5, seed=31
        )
        self.assertEqual(splits, splits_again)


class TestEndToEndPipeline(unittest.TestCase):
    def test_synthetic_end_to_end_stdlib_beats_baseline(self) -> None:
        rows = mp.generate_synthetic_dataset(n_samples=260, seed=42)
        report = mp.run_pipeline(
            rows,
            is_synthetic=True,
            data_source="synthetic_unit_test",
            n_splits=5,
            seed=42,
            backend="stdlib",
        )

        self.assertTrue(report["is_synthetic"])
        self.assertEqual(report["disclaimer"], mp.SYNTHETIC_DISCLAIMER)
        self.assertEqual(report["resolved_backend"], "stdlib")
        self.assertEqual(len(report["fold_metrics"]), 5)

        base = report["baseline_oof_metrics"]
        mod = report["model_oof_metrics"]
        self.assertGreater(mod["roc_auc"], base["roc_auc"] + 0.15)
        self.assertLess(mod["brier_score"], base["brier_score"])
        self.assertGreater(mod["macro_f1"], base["macro_f1"])
        self.assertGreaterEqual(mod["calibration_ece"], 0.0)
        self.assertLessEqual(mod["calibration_ece"], 1.0)

        # Error analysis structure
        subgroups = report["error_analysis"]["subgroups"]
        self.assertIn("photo_presence", subgroups)
        self.assertIn("description_quality", subgroups)
        self.assertIn("age_group", subgroups)
        self.assertIn("species", subgroups)
        self.assertIn("adoption_speed_bucket", subgroups)

    def test_export_artifact_and_score_single_unseen_record(self) -> None:
        rows = mp.generate_synthetic_dataset(n_samples=160, seed=17)
        report = mp.run_pipeline(
            rows,
            is_synthetic=True,
            data_source="synthetic_unit_test",
            n_splits=4,
            seed=17,
            backend="stdlib",
        )
        artifact = report["exportable_artifact"]
        # Verify compact JSON serializability (<50 KB budget)
        encoded = json.dumps(artifact)
        self.assertLess(len(encoded.encode("utf-8")), 50_000)

        unseen_listing = {
            "Type": 1,
            "Age": 84,
            "Breed1": 307,
            "Breed2": 0,
            "Gender": 1,
            "MaturitySize": 3,
            "FurLength": 2,
            "Vaccinated": 2,
            "Dewormed": 2,
            "Sterilized": 2,
            "Health": 2,
            "Quantity": 1,
            "Fee": 100,
            "VideoAmt": 0,
            "PhotoAmt": 0,
            "Description": "",
        }
        scored = mp.score_single_record(unseen_listing, artifact)
        self.assertGreaterEqual(scored["urgency_probability"], 0.0)
        self.assertLessEqual(scored["urgency_probability"], 1.0)
        self.assertIn(scored["urgency_tier"], ("low", "medium", "high"))
        self.assertTrue(len(scored["actionable_tips"]) >= 1)

    def test_real_csv_loading_sets_non_synthetic_flag(self) -> None:
        rows = mp.generate_synthetic_dataset(n_samples=60, seed=5)
        with tempfile.TemporaryDirectory() as tmpdir:
            csv_path = Path(tmpdir) / "train.csv"
            fieldnames = list(rows[0].keys())
            with csv_path.open("w", encoding="utf-8", newline="") as handle:
                writer = csv.DictWriter(handle, fieldnames=fieldnames)
                writer.writeheader()
                writer.writerows(rows)

            loaded = mp.load_csv_dataset(csv_path)
            self.assertEqual(len(loaded), 60)
            report = mp.run_pipeline(
                loaded,
                is_synthetic=False,
                data_source=str(csv_path),
                n_splits=3,
                seed=5,
                backend="stdlib",
            )
            self.assertFalse(report["is_synthetic"])
            self.assertIsNone(report["disclaimer"])

    def test_report_formatters_markdown_and_json(self) -> None:
        rows = mp.generate_synthetic_dataset(n_samples=100, seed=11)
        report = mp.run_pipeline(
            rows,
            is_synthetic=True,
            data_source="synthetic_unit_test",
            n_splits=4,
            seed=11,
            backend="stdlib",
        )
        md = mp.format_report_markdown(report)
        self.assertIn(mp.SYNTHETIC_DISCLAIMER, md)
        self.assertIn("Out-of-Fold Evaluation vs Majority Prior Baseline", md)
        self.assertIn("Subgroup Error Analysis", md)

        raw_json = mp.format_report_json(report)
        parsed = json.loads(raw_json)
        self.assertTrue(parsed["is_synthetic"])
        self.assertIn("model_oof_metrics", parsed)
        self.assertNotIn("exportable_artifact", parsed)

    def test_feature_extraction_handles_missing_image_columns(self) -> None:
        row = mp.generate_synthetic_dataset(n_samples=20, seed=8)[0]
        row.pop("ImageBrightness", None)
        row.pop("ImageSharpness", None)
        row.pop("ImageAspectRatio", None)
        feats = mp.extract_raw_features(row)
        self.assertEqual(feats["has_image_metrics"], 0.0)
        for val in feats.values():
            self.assertTrue(math.isfinite(val))

    def test_auto_and_stdlib_backends_agree(self) -> None:
        rows = mp.generate_synthetic_dataset(n_samples=120, seed=21)
        r_stdlib = mp.run_pipeline(
            rows,
            is_synthetic=True,
            data_source="synthetic_fixture",
            n_splits=4,
            seed=21,
            backend="stdlib",
        )
        r_auto = mp.run_pipeline(
            rows,
            is_synthetic=True,
            data_source="synthetic_fixture",
            n_splits=4,
            seed=21,
            backend="auto",
        )
        self.assertIsNotNone(r_auto["group_cv"])
        self.assertEqual(r_auto["group_cv"]["group_column"], "RescuerID")
        # "auto" resolves to numpy gradient descent (same algorithm as stdlib) or,
        # when scikit-learn is installed (e.g. the repo .venv), to a fully
        # converged lbfgs solver, which legitimately differs by ~1e-3.
        tol = 0.01 if r_auto["resolved_backend"] == "sklearn" else 0.0005
        self.assertAlmostEqual(
            r_stdlib["model_oof_metrics"]["roc_auc"],
            r_auto["model_oof_metrics"]["roc_auc"],
            delta=tol,
        )
        self.assertAlmostEqual(
            r_stdlib["model_oof_metrics"]["brier_score"],
            r_auto["model_oof_metrics"]["brier_score"],
            delta=tol,
        )

    def test_tabular_only_training_excludes_image_features_zero_drift(self) -> None:
        rows = mp.generate_synthetic_dataset(n_samples=180, seed=55)
        for row in rows:
            for col in ("ImageBrightness", "ImageSharpness", "ImageAspectRatio"):
                row.pop(col, None)

        report = mp.run_pipeline(
            rows,
            is_synthetic=True,
            data_source="synthetic_fixture",
            n_splits=4,
            seed=55,
            backend="stdlib",
        )
        self.assertFalse(report["image_features_trained"])
        artifact = report["exportable_artifact"]
        self.assertFalse(artifact["image_features_trained"])
        for img_feat in mp.IMAGE_FEATURE_NAMES:
            self.assertNotIn(img_feat, artifact["preprocessor"]["feature_names"])

        base_record = dict(rows[0])
        p_none = mp.score_single_record(base_record, artifact)["urgency_probability"]
        for b, s, a in [(0.55, 0.90, 1.0), (0.22, 0.25, 1.5), (0.90, 0.05, 2.0)]:
            probe = dict(base_record)
            probe["ImageBrightness"] = b
            probe["ImageSharpness"] = s
            probe["ImageAspectRatio"] = a
            p_img = mp.score_single_record(probe, artifact)["urgency_probability"]
            self.assertEqual(p_none, p_img)

    def test_load_csv_dataset_handles_utf8_bom(self) -> None:
        rows = mp.generate_synthetic_dataset(n_samples=20, seed=6)
        with tempfile.TemporaryDirectory() as tmpdir:
            csv_path = Path(tmpdir) / "train_bom.csv"
            with csv_path.open("w", encoding="utf-8-sig", newline="") as handle:
                writer = csv.DictWriter(handle, fieldnames=list(rows[0].keys()))
                writer.writeheader()
                writer.writerows(rows)
            loaded = mp.load_csv_dataset(csv_path)
            self.assertIn("PetID", loaded[0])
            self.assertNotIn("\ufeffPetID", loaded[0])
            mp.validate_schema(loaded, require_target=True)


if __name__ == "__main__":
    unittest.main()
