#!/usr/bin/env python3
"""v5 zero-GPU CPU modeling tests (synthetic fixtures only; never real data).

Skip under a bare system python without numpy / scikit-learn (expected).
"""

from __future__ import annotations

import json
import os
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
        """Real `te_block` out-of-fold isolation on training rows + unseen-key prior fallback."""
        tr, va = self.splits[0]
        inner = v5._inner(self.data, tr)
        pos = {g: k for k, g in enumerate(tr)}
        itr0, iva0 = inner[0]
        iva0_pos = [pos[i] for i in iva0]
        itr0_pos = [pos[i] for i in itr0]
        n_te = len(v5.TE_NAMES)
        before_tr, _, _ = v5.te_block(self.data, tr, va)
        saved = self.data.y.copy()
        try:
            # Flipping labels of inner fold iva0 must not alter iva0's own training TE columns
            self.data.y[np.asarray(iva0)] = 1 - self.data.y[np.asarray(iva0)]
            after_tr, _, _ = v5.te_block(self.data, tr, va)
        finally:
            self.data.y[:] = saved
        self.assertTrue(np.array_equal(before_tr[iva0_pos, :n_te], after_tr[iva0_pos, :n_te]))
        # Meanwhile rows outside iva0 (which use iva0 inside their inner train fold) must reflect the flip
        self.assertFalse(np.array_equal(before_tr[itr0_pos, :n_te], after_tr[itr0_pos, :n_te]))
        # Unseen key still maps to prior logit 0.0 when prior == 0.5
        tab, prior = v5.fit_te(["a"] * 10 + ["b"] * 10, np.asarray([1] * 10 + [0] * 10), m=0.0)
        self.assertAlmostEqual(tab["a"], 1.0)
        self.assertAlmostEqual(prior, 0.5)
        self.assertAlmostEqual(v5.apply_te(["zzz"], tab, prior)[0], 0.0)

    def test_shelter_features_are_label_free_and_fold_local(self):
        tr, va = self.splits[0]
        whole = v5.shelter_features(self.data.records, self.data.groups, list(range(len(self.records))))
        local = v5.shelter_features(self.data.records, self.data.groups, va)
        # rescuers never straddle folds, so fold-local == whole-dataset aggregates
        self.assertTrue(np.allclose(whole[np.asarray(va)], local))

    def test_mtext_detects_scripts_and_cues(self):
        f = dict(zip(v5.MTEXT_NAMES, v5.mtext_features({"Description": "Kucing comel, sudah vaksin! 很可爱 Call 012-345 6789"})))
        self.assertGreater(f["mt_cjk_frac"], 0)
        self.assertGreater(f["mt_ms_frac"], 0)
        self.assertEqual(f["mt_phone"], 1.0)
        self.assertEqual(f["mt_contact"], 1.0)
        self.assertGreaterEqual(f["mt_medical"], 1.0)
        self.assertEqual(len(v5.mtext_features({"Description": ""})), len(v5.MTEXT_NAMES))

    def test_mtext_ignores_name_and_passes_anti_leakage_guard(self):
        """I-1: `Name` (including NaN) must not affect mtext_features; no Name-derived features remain."""
        self.assertFalse(any("name" in col.lower() for col in v5.MTEXT_NAMES))
        all_names = (
            tuple(self.data.v2_names)
            + v5.TE_NAMES
            + v5.FREQ_NAMES
            + v5.MTEXT_NAMES
            + v5.SHELTER_NAMES
        )
        mp.AntiLeakageGuard.assert_no_leakage(all_names)
        base = {"Description": "Friendly vaccinated kitten looking for home", "Quantity": 2}
        f_none = v5.mtext_features(base)
        f_milo = v5.mtext_features({**base, "Name": "Milo", "PetID": "p1", "RescuerID": "r1"})
        f_generic = v5.mtext_features({**base, "Name": "No Name kitten 123"})
        f_nan = v5.mtext_features({**base, "Name": float("nan")})
        self.assertEqual(f_none, f_milo)
        self.assertEqual(f_none, f_generic)
        self.assertEqual(f_none, f_nan)

    def test_fold_text_handles_empty_and_stopword_only_docs(self):
        """N-4: FoldText.fit/transform must not raise on empty or stopword-only vocabularies."""
        groups = [f"r{i % 10}" for i in range(40)]
        for docs in (
            [""] * 40,
            ["   ", "!", "a", "I"] * 10,
            ["the"] * 40,
            ["the", "and", "is", "to"] * 10,
        ):
            ft = v5.FoldText(min_rescuers=25, dim=8).fit(docs, groups)
            Z = ft.transform(docs[:5])
            self.assertEqual(Z.shape, (5, 8))
            self.assertTrue(np.all(np.isfinite(Z)))

    def test_e2e_exported_parity_including_singletons(self):
        """I-2: End-to-end raw record -> exported tables + text_model + trees matches training, incl. c==1."""
        recs = [dict(r) for r in self.records]
        # Force a singleton Breed1 category (c == 1) in Fold 1 training and also present in Fold 1 val
        tr, va = self.splits[0]
        recs[tr[0]]["Breed1"] = 99991
        recs[va[0]]["Breed1"] = 99991
        data = v5.V5Data(recs, strict_privacy=False)
        text_tr, text_va, fold_tm = v2.text_logits_for_fold(data.base, list(tr), list(va), "group")
        blocks, te_tables = v5.build_blocks(data, tr, va, text_tr, text_va, log=lambda *_: None)
        # Singleton 99991 must be dropped from BOTH training/val lf_breed1 AND exported table
        lf_idx = len(v5.TE_NAMES) + v5.FREQ_KEYS.index("te_breed1")
        self.assertNotIn("99991", te_tables["lf_breed1"])
        self.assertEqual(blocks["te"][0][0, lf_idx], 0.0)
        self.assertEqual(blocks["te"][1][0, lf_idx], 0.0)

        pos = {g: k for k, g in enumerate(tr)}
        local_inner = [([pos[i] for i in itr], [pos[i] for i in iva]) for itr, iva in v5._inner(data, tr)]
        val_recs = [data.records[i] for i in va]
        val_groups = [data.groups[i] for i in va]
        for fams, mode in (
            (v5.STUDENT_BATCH_BLOCKS, "batch_csv_triage"),
            (v5.STUDENT_LISTING_BLOCKS, "single_listing"),
        ):
            Xtr = v5._stack(blocks, fams, 0)
            Xva = v5._stack(blocks, fams, 1)
            teacher = v5.fit_teacher(data, tr, Xtr)
            sp = v5.fit_student(Xtr, teacher["oof_z"], data.y[np.asarray(tr)], inner_folds=local_inner)
            art = v5._build_student_artifact(sp, v5.block_feature_names(data, fams), te_tables, fold_tm.to_artifact(), mode)
            native = v5.student_z(sp, Xva)
            exported = v5.score_exported_artifact(
                art, val_recs, groups=val_groups if mode == "batch_csv_triage" else None
            )
            self.assertLessEqual(float(np.max(np.abs(native - exported))), v5.E2E_PARITY_MAX_DZ)

    def test_determinism_and_thread_pinning(self):
        """I-3: Thread env vars are pinned to 1 and repeated student fits are bit-identical."""
        cfg = v5.thread_config()
        self.assertEqual(cfg["pinned_threads"], 1)
        for var in v5.THREAD_ENV_VARS:
            self.assertEqual(os.environ.get(var), "1")
        fin1 = v5.final_student_artifact(self.data, log=lambda *_: None)
        fin2 = v5.final_student_artifact(self.data, log=lambda *_: None)
        self.assertEqual(fin1["students"]["v5_student"]["sha256"], fin2["students"]["v5_student"]["sha256"])
        self.assertEqual(
            fin1["students"]["v5_student_listing_only"]["sha256"],
            fin2["students"]["v5_student_listing_only"]["sha256"],
        )
        self.assertEqual(fin1["combined_bundle"]["sha256"], fin2["combined_bundle"]["sha256"])

    def test_dual_student_export_parity_size_and_privacy(self):
        """N-5: Both batch and listing-only students export cleanly, pass parity, budget, and privacy checks."""
        fin = v5.final_student_artifact(self.data, log=lambda *_: None)
        self.assertIn("v5_student", fin["students"])
        self.assertIn("v5_student_listing_only", fin["students"])
        self.assertTrue(fin["combined_bundle"]["under_1mb"])
        sample_rescuers = sorted(set(self.data.groups))[:50]
        sample_pet_ids = [str(r.get("PetID", "")) for r in self.records[:50] if r.get("PetID")]
        for name, expect_shelter in (("v5_student", True), ("v5_student_listing_only", False)):
            meta = fin["students"][name]
            self.assertEqual(meta["uses_shelter_features"], expect_shelter)
            self.assertTrue(meta["under_1mb"])
            self.assertLessEqual(meta["native_vs_export_max_abs_dz"], v5.E2E_PARITY_MAX_DZ)
            self.assertTrue(meta["e2e_parity"]["pass_le_1e4"])
            raw_js = meta["artifact_json"]
            for rid in sample_rescuers:
                self.assertNotIn(rid, raw_js)
            for pid in sample_pet_ids:
                self.assertNotIn(pid, raw_js)
            parsed = json.loads(raw_js)
            self.assertEqual(parsed["model"]["compare"], "float32(x) <= threshold")
            self.assertEqual(
                any(f in v5.SHELTER_NAMES for f in parsed["model"]["features"]),
                expect_shelter,
            )

    def test_student_export_parity_and_size(self):
        rng = np.random.default_rng(0)
        X = rng.normal(size=(400, 6))
        z = X[:, 0] - 0.5 * X[:, 1] + 0.1 * rng.normal(size=400)
        sp = v5.fit_student(X, z, (z > 0).astype(int))
        art = v5.export_student(sp, [f"f{i}" for i in range(6)])
        native = v5.student_z(sp, X[:100])
        exported = np.asarray([v5.exported_student_z(art, x) for x in X[:100]])
        self.assertLess(float(np.max(np.abs(native - exported))), 1e-6)
        self.assertLess(len(json.dumps(art, separators=(",", ":"))), v5.STUDENT_BUDGET_BYTES)
        self.assertEqual(json.loads(json.dumps(art))["features"][0], "f0")

    def test_serving_cost_static(self):
        c = v5.serving_cost(500_000)
        self.assertAlmostEqual(c["egress_gb_per_month"], 2.0)
        self.assertEqual(c["assumptions"]["server_compute"], "none (client-side inference)")


if __name__ == "__main__":
    unittest.main()
