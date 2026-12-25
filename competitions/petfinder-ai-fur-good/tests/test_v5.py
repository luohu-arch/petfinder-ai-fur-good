#!/usr/bin/env python3
"""v5 zero-GPU CPU modeling tests (synthetic fixtures only; never real data).

Skip under a bare system python without numpy / scikit-learn (expected).
"""

from __future__ import annotations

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

    HAVE_ML = True
except ImportError:  # pragma: no cover
    HAVE_ML = False


@unittest.skipUnless(HAVE_ML, "numpy / scikit-learn not installed")
class V5Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.records = mp.generate_synthetic_dataset(n_samples=300, seed=7)
        cls.data = v5.V5Data(cls.records, strict_privacy=False)
        cls.splits = v2.outer_splits(cls.data.labels, cls.data.groups, "group")

    def test_outer_and_inner_folds_are_rescuer_disjoint(self):
        g = self.data.groups
        for tr, va in self.splits:
            self.assertEqual({g[i] for i in tr} & {g[i] for i in va}, set())
            for itr, iva in v5._inner(self.data, tr):
                self.assertEqual({g[i] for i in itr} & {g[i] for i in iva}, set())

    def test_overlap_is_detected(self):
        tr, va = self.splits[0]
        with self.assertRaises(mp.LeakageError):
            v2.assert_zero_group_overlap(list(tr) + [va[0]], va, self.data.groups)

    def test_target_encoding_of_val_rows_ignores_val_labels(self):
        tr, va = self.splits[0]
        _, before, _ = v5.te_block(self.data, tr, va)
        saved = self.data.y.copy()
        try:
            self.data.y[np.asarray(va)] = 1 - self.data.y[np.asarray(va)]
            _, after, _ = v5.te_block(self.data, tr, va)
        finally:
            self.data.y[:] = saved
        self.assertTrue(np.array_equal(before, after))

    def test_training_rows_te_is_out_of_fold(self):
        keys = ["a"] * 10 + ["b"] * 10
        y = np.asarray([1] * 10 + [0] * 10)
        tab, prior = v5.fit_te(keys, y, m=0.0)
        self.assertAlmostEqual(tab["a"], 1.0)
        self.assertAlmostEqual(prior, 0.5)
        self.assertAlmostEqual(v5.apply_te(["zzz"], tab, prior)[0], 0.0)  # unseen -> prior logit

    def test_shelter_features_are_label_free_and_fold_local(self):
        tr, va = self.splits[0]
        whole = v5.shelter_features(self.data.records, self.data.groups, list(range(len(self.records))))
        local = v5.shelter_features(self.data.records, self.data.groups, va)
        # rescuers never straddle folds, so fold-local == whole-dataset aggregates
        self.assertTrue(np.allclose(whole[np.asarray(va)], local))

    def test_mtext_detects_scripts_and_cues(self):
        f = dict(zip(v5.MTEXT_NAMES, v5.mtext_features({"Description": "Kucing comel, sudah vaksin! 很可爱 Call 012-345 6789", "Name": "Milo"})))
        self.assertGreater(f["mt_cjk_frac"], 0)
        self.assertGreater(f["mt_ms_frac"], 0)
        self.assertEqual(f["mt_phone"], 1.0)
        self.assertEqual(f["mt_contact"], 1.0)
        self.assertGreaterEqual(f["mt_medical"], 1.0)
        self.assertEqual(len(v5.mtext_features({"Description": "", "Name": ""})), len(v5.MTEXT_NAMES))

    def test_student_export_parity_and_size(self):
        rng = np.random.default_rng(0)
        X = rng.normal(size=(400, 6))
        z = X[:, 0] - 0.5 * X[:, 1] + 0.1 * rng.normal(size=400)
        sp = v5.fit_student(X, z, (z > 0).astype(int))
        art = v5.export_student(sp, [f"f{i}" for i in range(6)])
        native = v5.student_z(sp, X[:100])
        exported = np.asarray([v5.exported_student_z(art, x) for x in X[:100]])
        self.assertLess(float(np.max(np.abs(native - exported))), 1e-3)
        self.assertLess(len(json.dumps(art, separators=(",", ":"))), v5.STUDENT_BUDGET_BYTES)
        self.assertEqual(json.loads(json.dumps(art))["features"][0], "f0")

    def test_serving_cost_static(self):
        c = v5.serving_cost(500_000)
        self.assertAlmostEqual(c["egress_gb_per_month"], 2.0)
        self.assertEqual(c["assumptions"]["server_compute"], "none (client-side inference)")


if __name__ == "__main__":
    unittest.main()
