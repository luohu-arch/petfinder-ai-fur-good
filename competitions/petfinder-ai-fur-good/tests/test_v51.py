#!/usr/bin/env python3
"""v5.1 tests: nested outer-safe calibration (Track A) + AdoptionSpeed == 4 head (Track B).

Synthetic fixtures only (never real data). Skips under a bare python without numpy / scikit-learn.
"""

from __future__ import annotations

import hashlib
import json
import sys
import unittest
from pathlib import Path

COMPETITION_DIR = Path(__file__).resolve().parent.parent
if str(COMPETITION_DIR) not in sys.path:
    sys.path.insert(0, str(COMPETITION_DIR))

from src import model_pipeline as mp  # noqa: E402

try:
    import numpy as np  # noqa: F401
    import sklearn  # noqa: F401

    from src import v2_train as v2  # noqa: E402
    from src import v5_cpu_model as v5  # noqa: E402
    from src import v51_cpu_model as v51  # noqa: E402

    HAVE_ML = True
except ImportError:  # pragma: no cover
    HAVE_ML = False

V5_SHA = "6c277f7df1cab4df4076f5c7a87d723cf0617b59af6f55f989b06bc5a2a912aa"
V41_SHA = "3776db3b243031c0a13760643f04d962824168796914a2af5abed78470df556b"


class RollbackTests(unittest.TestCase):
    def test_sealed_bundles_untouched(self):
        d = COMPETITION_DIR / "web" / "data"
        self.assertEqual(hashlib.sha256((d / "model_weights_v5.json").read_bytes()).hexdigest(), V5_SHA)
        self.assertEqual(hashlib.sha256((d / "model_weights_v4_1.json").read_bytes()).hexdigest(), V41_SHA)
        self.assertEqual(hashlib.sha256((d / "model_weights.json").read_bytes()).hexdigest(), V41_SHA)


@unittest.skipUnless(HAVE_ML, "numpy / scikit-learn not installed")
class V51Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.records = mp.generate_synthetic_dataset(n_samples=300, seed=7)
        cls.data = v5.V5Data(cls.records, strict_privacy=False)
        cls.splits = v2.outer_splits(cls.data.labels, cls.data.groups, "group")
        cls.y4 = v51.eq4_labels(cls.data.records)

    def test_eq4_labels(self):
        speeds = [int(float(r[mp.TARGET_COLUMN])) for r in self.data.records]
        self.assertEqual(self.y4.tolist(), [int(s == 4) for s in speeds])
        self.assertTrue(np.all(self.y4 <= self.data.y), "== 4 implies >= 3")

    def test_cal_split_is_rescuer_disjoint_and_independent_of_inner(self):
        g = self.data.groups
        tr, va = self.splits[0]
        cal = v51.cal_splits(self.data, tr)
        inner = v5._inner(self.data, tr)
        self.assertEqual(len(cal), v51.CAL_FOLDS)
        self.assertEqual(sorted(i for _, b in cal for i in b), sorted(tr))
        for a, b in cal:
            self.assertEqual({g[i] for i in a} & {g[i] for i in b}, set())
            self.assertFalse(set(b) & set(va), "outer validation never enters calibration")
        self.assertNotEqual([sorted(b) for _, b in cal], [sorted(b) for _, b in inner])

    def test_target_view_reproduces_v5_teacher_and_shares_folds(self):
        tr, va = self.splits[0]
        text_tr, text_va, _ = v2.text_logits_for_fold(self.data.base, list(tr), list(va), "group")
        blocks, _ = v5.build_blocks(self.data, tr, va, text_tr, text_va, log=lambda m: None)
        X = v5._stack(blocks, ("v2", "te"), 0)
        a = v5.fit_teacher(self.data, tr, X)
        b = v5.fit_teacher(v51.target_view(self.data, self.data.y), tr, X)
        np.testing.assert_array_equal(a["oof_z"], b["oof_z"])
        c = v5.fit_teacher(v51.target_view(self.data, self.y4), tr, X)
        self.assertEqual(c["oof_z"].shape, a["oof_z"].shape)

    def test_selection_prefers_identity_when_calibrated(self):
        rng = np.random.default_rng(0)
        z = rng.normal(0, 1, 4000)
        y = (rng.random(4000) < 1 / (1 + np.exp(-z))).astype(int)
        sel = v51.select_calibration(z, y, np.arange(4000) % 5)
        self.assertEqual(sel["chosen"], "identity")
        self.assertEqual((sel["a"], sel["b"]), (0.0, 1.0))

    def test_selection_picks_scaling_when_overconfident(self):
        rng = np.random.default_rng(1)
        z = rng.normal(0, 1, 4000)
        y = (rng.random(4000) < 1 / (1 + np.exp(-z))).astype(int)
        sel = v51.select_calibration(2.5 * z + 0.8, y, np.arange(4000) % 5)
        self.assertIn(sel["chosen"], ("temperature", "platt"))
        self.assertLess(sel["b"], 0.7)
        self.assertEqual(set(sel["candidates"]), set(v51.CANDIDATES))

    def test_ece10_matches_pipeline_binning(self):
        rng = np.random.default_rng(2)
        p = rng.random(500)
        y = (rng.random(500) < p).astype(int)
        m = mp.compute_binary_metrics(y.tolist(), p.tolist(), threshold=0.5)
        self.assertAlmostEqual(round(v51.ece10(y, p), 4), m["calibration_ece"], places=4)

    def test_top_lift_and_bootstrap(self):
        y = np.array([1, 1, 0, 0, 0, 0, 0, 0, 0, 0])
        p = np.linspace(1, 0, 10)
        self.assertAlmostEqual(v51.top_lift(y, p), 5.0)
        lo, hi = v51.rescuer_bootstrap_auc(self.data.y, np.asarray(self.data.y, float) * 0.5 + 0.25,
                                           self.data.groups, n_boot=20)
        self.assertLessEqual(lo, hi)

    def test_final_bundle_export_parity_and_privacy(self):
        out = v51.final_bundle(self.data, self.records, strict_privacy=False, workers=1, log=lambda m: None)
        js = out["bundle_json"]
        bundle = json.loads(js)
        self.assertEqual(bundle["schema"], v51.BUNDLE_SCHEMA)
        self.assertEqual(set(bundle["models"]), set(v51.HEAD_NAMES))
        self.assertLessEqual(len(bundle["models"]["v51_s4_student"]["trees"]), 160)
        self.assertEqual(len(bundle["models"]["v51_student"]["trees"]), v5.STUDENT_PARAMS["n_estimators"])
        for name in ("v51_student_listing_only", "v51_s4_student_listing_only"):
            self.assertFalse(any(f.startswith("sh_") for f in bundle["models"][name]["features"]))
        checks = v51.bundle_checks(js, out["final"], self.data)
        for name, c in checks.items():
            self.assertLessEqual(c["native_vs_export_max_abs_dz"], 1e-6, name)
            self.assertTrue(c["e2e_parity"]["pass_le_1e4"], name)
        for r in self.records:
            for key in ("RescuerID", "PetID"):
                v = mp._trim_text(r.get(key))
                if v:
                    self.assertNotIn(v, js)
        self.assertEqual(out["bundle_json"], v51.final_bundle(self.data, self.records, False, workers=1,
                                                              log=lambda m: None)["bundle_json"])


if __name__ == "__main__":
    unittest.main()
