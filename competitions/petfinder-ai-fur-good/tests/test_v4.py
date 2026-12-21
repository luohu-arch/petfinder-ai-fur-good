#!/usr/bin/env python3
"""v4 tests: int8 Micro-CNN student, GroupCV distillation pipeline, fail-closed
promotion gate, T4 notebook builder, and the shelter-impact browser UX
(Best Cover Picker, EN / BM toggle, Batch CSV Triage) on a stubbed DOM.

numpy / scikit-learn tests skip under a bare system python (expected); the
Node + stdlib tests (JS parity of the scoring engine, DOM regressions, CSV
formula guard, CSP, privacy) run everywhere Node is installed.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import random
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

COMPETITION_DIR = Path(__file__).resolve().parent.parent
if str(COMPETITION_DIR) not in sys.path:
    sys.path.insert(0, str(COMPETITION_DIR))
TESTS_DIR = Path(__file__).resolve().parent
if str(TESTS_DIR) not in sys.path:
    sys.path.insert(0, str(TESTS_DIR))

from src import micro_cnn as mc  # noqa: E402
from src import model_pipeline as mp  # noqa: E402
from src import v2_features as vf  # noqa: E402
from src import v3_features as v3f  # noqa: E402
from src import v4_distill as v4  # noqa: E402

import test_v3 as t3  # noqa: E402  (shared parity helpers, stdlib only)

NODE = shutil.which("node")
WEB_DIR = COMPETITION_DIR / "web"
FIXTURES = COMPETITION_DIR / "tests" / "fixtures"
V4_FIXTURE = FIXTURES / "v4_synthetic_student_bundle.json"
SHIPPED = WEB_DIR / "data" / "model_weights.json"
NOTEBOOK = COMPETITION_DIR / "notebooks" / "petfinder_v4_micro_cnn_student_t4.ipynb"
BUILDER = COMPETITION_DIR / "scripts" / "build_v4_notebook.py"
V4_HARNESS = COMPETITION_DIR / "tests" / "js" / "v4_harness.js"
BENCH = COMPETITION_DIR / "tests" / "js" / "micro_cnn_bench.js"
NEW_FILES = [
    "src/micro_cnn.py", "src/v4_distill.py", "scripts/build_v4_notebook.py", "web/micro_cnn.js", "web/shelter_v4.js",
    "tests/js/v4_harness.js", "tests/js/micro_cnn_bench.js", "tests/test_v4.py", "docs/v4_design_and_gate.md",
    "notebooks/petfinder_v4_micro_cnn_student_t4.ipynb", "tests/fixtures/v4_synthetic_student_bundle.json",
]
NUMPY = mc.NUMPY_AVAILABLE
ML = v4.ML_STACK_AVAILABLE
if NUMPY:
    import numpy as np  # type: ignore

try:
    import PIL  # noqa: F401  # type: ignore

    PIL_AVAILABLE = True
except ImportError:  # pragma: no cover
    PIL_AVAILABLE = False

def _harness(steps, photos: str = "3", weights: str = "") -> list:
    with tempfile.TemporaryDirectory() as tmp:
        scen = Path(tmp) / "s.json"
        scen.write_text(json.dumps({"photos": photos, "steps": steps, **({"weights": weights} if weights else {})}), encoding="utf-8")
        out = subprocess.run([NODE, str(V4_HARNESS), str(WEB_DIR), str(scen)], capture_output=True, text=True, check=True)
    return json.loads(out.stdout)


def _auc(y, s) -> float:
    pos = [b for a, b in zip(y, s) if a == 1]
    neg = [b for a, b in zip(y, s) if a == 0]
    wins = sum((p > n) + 0.5 * (p == n) for p in pos for n in neg)
    return wins / max(1, len(pos) * len(neg))


# ---------------------------------------------------------------------------
# Micro-CNN
# ---------------------------------------------------------------------------


@unittest.skipUnless(NUMPY, "numpy not installed")
class TestMicroCNN(unittest.TestCase):
    def test_architecture_is_tiny_depthwise_separable(self) -> None:
        kinds = [k for _n, k, _a, _b in mc.LAYERS]
        self.assertEqual(kinds, ["conv", "dw", "pw", "dw", "pw", "dw", "pw"])
        self.assertEqual(mc.count_params(), 12_673)  # exported layers incl. logit head
        self.assertLess(mc.macs_per_image(), 1_000_000)

    def test_gradients_match_finite_differences(self) -> None:
        rng = np.random.default_rng(0)
        P = mc.init_params(4, seed=1, dtype="float64")
        for k in P:
            if k.endswith(".b"):
                P[k] = rng.normal(size=P[k].shape) * 0.1  # move pre-activations off the ReLU kink
        x = rng.normal(size=(2, 64, 64, 3))
        y = np.array([1.0, 0.0])
        t = rng.normal(size=(2, 4))
        _l, _b, g = mc.loss_and_grads(P, x, y, t)
        worst = 0.0
        for key in P:
            for _ in range(4):
                idx = tuple(int(rng.integers(0, s)) for s in P[key].shape)
                old = P[key][idx]
                P[key][idx] = old + 1e-6
                lp = mc.loss_and_grads(P, x, y, t)[0]
                P[key][idx] = old - 1e-6
                lm = mc.loss_and_grads(P, x, y, t)[0]
                P[key][idx] = old
                num = (lp - lm) / 2e-6
                worst = max(worst, abs(num - g[key][idx]) / max(1e-4, abs(num) + abs(g[key][idx])))
        self.assertLess(worst, 1e-4)

    def test_training_learns_a_visual_signal(self) -> None:
        recs = [{"AdoptionSpeed": a} for a in [0, 1, 2, 3, 4] * 40]
        y = [mp.adoption_speed_to_urgency(r["AdoptionSpeed"]) for r in recs]
        X = np.stack([mc.squash_area_rgb(v4.synthetic_pet_photo(lab, 1000 + i)) for i, lab in enumerate(y)])
        P, hist = mc.train_student_numpy(X, y, None, epochs=4, batch_size=32, seed=3)
        self.assertLess(hist["bce"][-1], hist["bce"][0])
        art = mc.export_student(P)
        _e, z = mc.reference_forward(art, X)
        self.assertGreater(_auc(y, z.tolist()), 0.8)

    def test_int8_per_channel_export_and_budget(self) -> None:
        P = mc.init_params(16, seed=5)
        art = mc.export_student(P)
        self.assertEqual(art["schema"], mc.SCHEMA)
        self.assertNotIn("proj", [layer["name"] for layer in art["layers"]])  # training-only head never ships
        self.assertLess(mc.student_bytes(art), mc.MAX_STUDENT_BYTES)
        deq = mc.dequantize(art)
        for layer in art["layers"]:
            q = np.frombuffer(__import__("base64").b64decode(layer["q"]), dtype=np.int8)
            self.assertLessEqual(int(np.abs(q.astype(int)).max()), 127)
            w = P[f"{layer['name']}.w"].astype(np.float64).reshape(-1, layer["shape"][-1])
            err = np.abs(deq[f"{layer['name']}.w"].reshape(w.shape) - w).max(axis=0)
            self.assertTrue(np.all(err <= np.asarray(layer["scale"]) / 2 + 1e-12))
        self.assertTrue(re.fullmatch(r"[A-Za-z0-9+/=]+", art["layers"][0]["q"]))

    def test_dequantize_rejects_tampered_artifacts(self) -> None:
        art = mc.export_student(mc.init_params(0, seed=2))
        bad_schema = dict(art, schema="other")
        bad_shape = json.loads(json.dumps(art))
        bad_shape["layers"][0]["shape"] = [3, 3, 3, 8]
        bad_payload = json.loads(json.dumps(art))
        bad_payload["layers"][1]["q"] = bad_payload["layers"][1]["q"][:-8]
        missing = json.loads(json.dumps(art))
        missing["layers"].pop()
        for broken in (bad_schema, bad_shape, bad_payload, missing):
            with self.assertRaises(Exception):
                mc.dequantize(broken)

    def test_squash_numpy_equals_pure_python_reference(self) -> None:
        rng = np.random.default_rng(9)
        for h, w in ((64, 64), (100, 77), (480, 640), (31, 90), (5, 3)):
            img = rng.integers(0, 256, size=(h, w, 3), dtype=np.uint8)
            ref = np.asarray(mc.squash_area_rgb_py(img.reshape(-1).tolist(), w, h), dtype=np.uint8).reshape(64, 64, 3)
            self.assertTrue(np.array_equal(mc.squash_area_rgb(img), ref), (h, w))

    @unittest.skipUnless(NODE, "Node.js not installed")
    def test_python_vs_js_forward_parity_and_latency(self) -> None:
        rng = np.random.default_rng(3)
        recs = [0, 1] * 40
        X = np.stack([mc.squash_area_rgb(v4.synthetic_pet_photo(lab, 50 + i)) for i, lab in enumerate(recs)])
        P, _h = mc.train_student_numpy(X, recs, rng.normal(size=(len(X), 8)), epochs=2, batch_size=16)
        art = mc.export_student(P)
        px = np.concatenate([X[:10], rng.integers(0, 256, size=(6, 64, 64, 3), dtype=np.uint8)])
        emb, z = mc.reference_forward(art, px)
        sq = [{"buf": rng.integers(0, 256, size=(37 * 101 * 4)).tolist(), "w": 101, "h": 37, "stride": 4},
              {"buf": rng.integers(0, 256, size=(200 * 150 * 3)).tolist(), "w": 150, "h": 200, "stride": 3}]
        with tempfile.TemporaryDirectory() as tmp:
            payload = Path(tmp) / "p.json"
            payload.write_text(json.dumps({"artifact": art, "pixels": px.reshape(len(px), -1).tolist(), "squash": sq, "iters": 300}))
            out = json.loads(subprocess.run([NODE, str(BENCH), str(WEB_DIR), str(payload)], capture_output=True, text=True, check=True).stdout)
        logit_err = float(np.abs(np.asarray(out["logits"]) - z).max())
        emb_err = float(np.abs(np.asarray(out["embeddings0"]) - emb[0]).max())
        self.assertLess(logit_err, 1e-5)
        self.assertLess(emb_err, 1e-5)
        for s, js in zip(sq, out["squash"]):
            b = np.asarray(s["buf"], dtype=np.uint8).reshape(s["h"], s["w"], s["stride"])
            self.assertEqual(js, mc.squash_area_rgb(b).reshape(-1).tolist())
        self.assertLess(out["ms"]["mean"], 25.0)
        self.assertLess(out["ms"]["p95"], 25.0)
        print(f"\n[v4 micro-cnn] bytes={mc.student_bytes(art):,} js_mean_ms={out['ms']['mean']:.3f} "
              f"js_p95_ms={out['ms']['p95']:.3f} py_js_max_abs_logit_err={logit_err:.3e}")


# ---------------------------------------------------------------------------
# GroupCV distillation pipeline
# ---------------------------------------------------------------------------


@unittest.skipUnless(ML, "numpy / scikit-learn not installed")
class TestV4DistillPipeline(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.records = mp.generate_synthetic_dataset(n_samples=240, seed=42)
        cls.photos = v4.synthetic_photo_set(cls.records)
        cls.res = v4.run_v4(cls.records, cls.photos, is_synthetic=True, cfg={"epochs": 2, "batch_size": 32}, log=lambda *_: None)

    def test_pipeline_ran_with_zero_rescuer_overlap(self) -> None:
        ab = self.res["ablation"]
        self.assertEqual(ab["group_overlap"]["max_shared_rescuers_between_train_and_val"], 0)
        for s in ("v3_cover", "v4_student"):
            self.assertIn("group", ab["stages"][s])
        self.assertEqual(ab["trainer_runs"]["numpy"], 30)  # 5 outer x (5 inner + 1 full-fold) students

    def test_student_training_rows_never_touch_validation_rescuers(self) -> None:
        data = self.res["data"]
        seen = []
        real_job = v4._student_job

        def spy(d, rows, cfg, seed):
            seen.append(list(rows))
            return real_job(d, rows, cfg, seed)

        splits = v4.vt.outer_splits(data.labels, data.groups, "group")
        tr, va = splits[0]
        trainer = v4.StudentTrainer(v4.make_config(epochs=1, batch_size=32), log=lambda *_: None)
        with mock.patch.object(v4, "_student_job", spy):
            out = v4.student_logits_for_fold(data, tr, va, "group", trainer, 7)
        val_groups = {data.groups[i] for i in va}
        inner = v4.vt.inner_splits(list(tr), data.labels, data.groups, "group")
        self.assertEqual(len(seen), len(inner) + 1)
        for rows, (itr, iva) in zip(seen[:-1], inner):
            self.assertEqual(sorted(rows), sorted(itr))
            self.assertFalse({data.groups[i] for i in rows} & {data.groups[i] for i in iva})
        for rows in seen:
            self.assertFalse({data.groups[i] for i in rows} & val_groups)
            owners = set(data.photos.owner[data.photos.photos_of(rows)].tolist())
            self.assertTrue(owners <= set(rows))
        self.assertEqual(len(out["train"]), len(tr))
        self.assertEqual(len(out["val"]), len(va))

    def test_teacher_pca_target_fit_on_training_photos_only(self) -> None:
        data = self.res["data"]
        sizes = []
        real = v4.fit_teacher_targets

        def spy(rows, k):
            sizes.append(len(rows))
            return real(rows, k)

        rows = list(range(0, len(data.records), 2))
        with mock.patch.object(v4, "fit_teacher_targets", spy):
            px, _y, targets, _s = v4._student_job(data, rows, v4.make_config(), 1)
        self.assertEqual(sizes, [len(px)])
        self.assertEqual(len(targets), len(px))
        self.assertEqual(len(px), len(data.photos.photos_of([r for r in rows if data.photo_pos[r]])))

    def test_photo_count_zero_rows_never_use_photos(self) -> None:
        data = self.res["data"]
        zero = [i for i in range(len(data.records)) if not data.photo_pos[i]]
        self.assertTrue(zero)
        self.assertFalse(set(zero) & set(data.photos.owner.tolist()))
        col = v4.student_column(data, zero, np.full(len(zero), 3.0), 1.5)
        self.assertTrue(np.all(col == 0.0))
        for photo_amt in (0, "0", -1, None, "x"):
            self.assertEqual(v4.student_feature_value({"PhotoAmt": photo_amt, v4.STUDENT_COL: 5.0}, {}), 0.0)
        self.assertEqual(v4.student_feature_value({"PhotoAmt": 2}, {"student_cnn": {"median_logit": -0.25}}), -0.25)
        self.assertEqual(v4.student_feature_value({"PhotoAmt": 2, v4.STUDENT_COL: 99}, {}), 20.0)

    def test_logits_come_from_the_exported_int8_model(self) -> None:
        data = self.res["data"]
        art = self.res["student"]
        rows = [i for i in range(len(data.records)) if data.has_cover[i]][:12]
        z = v4.cover_logits(data, art, rows)
        _e, ref = mc.reference_forward(art, data.photos.pixels[data.photos.cover[rows]])
        self.assertTrue(np.allclose(z, ref, atol=0, rtol=0))

    def test_candidate_export_parity_and_budgets(self) -> None:
        s = self.res["summary"]
        self.assertLessEqual(s["parity"], v4.PARITY_TOL)
        self.assertLess(s["student_bytes"], mc.MAX_STUDENT_BYTES)
        self.assertLess(s["bundle_bytes"], v4.MAX_BUNDLE_BYTES)
        b = self.res["bundle"]
        self.assertIn(v4.STUDENT_COL, b["feature_names"])
        self.assertNotIn("vision_teacher_logit", b["feature_names"])
        self.assertEqual(b["schema_version"][0], "3")
        self.assertTrue(b["is_synthetic"])
        self.assertFalse(b["metadata"]["v4_gate"]["promoted"])

    def test_synthetic_run_never_promotes_or_writes_a_bundle(self) -> None:
        gate = self.res["gate"]
        self.assertFalse(gate["promoted"])
        self.assertEqual(gate["decision"], "KEEP_V3_COVER")
        failed = {c["check"] for c in gate["checks"] if not c["passed"]}
        self.assertIn("real_kaggle_data", failed)
        with tempfile.TemporaryDirectory() as tmp:
            out = v4.write_outputs(Path(tmp), self.res)
            self.assertFalse(out["promoted"])
            self.assertTrue((Path(tmp) / "v4_candidate" / "v4_promotion_gate.json").exists())
            self.assertFalse((Path(tmp) / "web_data_v4").exists())
            forged = dict(self.res, gate=dict(gate, promoted=True))  # gate JSON says yes, bundle metadata says no
            with self.assertRaises(ValueError):
                v4.write_outputs(Path(tmp), forged)
        self.assertIn("SYNTHETIC_VERIFICATION_ONLY", self.res["report"])

    def test_pipeline_error_fails_closed(self) -> None:
        with mock.patch.object(v4, "run_ablation_v4", side_effect=RuntimeError("boom")):
            res = v4.run_v4(self.records, self.photos, is_synthetic=False, log=lambda *_: None)
        self.assertFalse(res["gate"]["promoted"])
        self.assertIn("boom", res["gate"]["error"])
        self.assertIsNone(res["bundle"])

    def test_torch_failure_falls_back_to_numpy_reference(self) -> None:
        trainer = v4.StudentTrainer(v4.make_config(epochs=1, batch_size=16, trainer="torch"), log=lambda *_: None)
        self.assertTrue(trainer.use_torch)
        px = self.photos.pixels[:20]
        with mock.patch.object(v4, "train_student_torch", side_effect=ImportError("no torch")):
            params = trainer.train(px, np.arange(20) % 2, None, seed=1)
        self.assertEqual(trainer.runs, {"torch": 0, "numpy": 1, "torch_fallbacks": 1})
        self.assertIn("stem.w", params)

    def test_unknown_config_keys_are_rejected(self) -> None:
        with self.assertRaises(ValueError):
            v4.make_config(epoch=3)

    @unittest.skipUnless(PIL_AVAILABLE, "Pillow not installed")
    def test_jpeg_extraction_end_to_end_with_mock_teacher(self) -> None:
        recs = self.records[:40]
        with tempfile.TemporaryDirectory() as tmp:
            n = v4.write_synthetic_images(recs, Path(tmp))
            ps = v4.extract_photo_set(recs, Path(tmp), embed_fn=v4.mock_teacher_embed(dim=12), batch_size=7)
        zero = [i for i, r in enumerate(recs) if (vf.strict_number(r.get("PhotoAmt")) or 0) <= 0]
        self.assertGreater(n, len(ps.owner))  # stray `-1.jpg` files of Photo Count 0 rows were ignored
        self.assertEqual(ps.stats["rows_skipped_photo_count_zero"], len(zero))
        self.assertEqual(ps.teacher.shape, (len(ps.owner), 12))
        self.assertEqual(ps.pixels.shape[1:], (64, 64, 3))
        for i in set(ps.owner.tolist()):
            self.assertEqual(int(ps.slot[ps.cover[i]]), 1)
            self.assertIsNotNone(ps.cover_metrics[i])
        self.assertNotIn("SYN_", json.dumps(ps.public_stats()))


class TestPromotionGate(unittest.TestCase):
    """Pure-python gate logic (runs everywhere)."""

    def passing(self) -> dict:
        return {
            "is_synthetic": False, "data_source": "kaggle_historical_csv", "rows_with_cover": 14_652,
            "teacher_present": True, "group_overlap": 0,
            "group": {"roc_auc": 0.6950, "brier_score": 0.2220, "calibration_ece": 0.0090},
            "group_v3_cover": {"roc_auc": 0.6895, "brier_score": 0.2230, "calibration_ece": 0.0089},
            "student_bytes": 27_000, "bundle_bytes": 170_000, "parity": 1e-9, "trainer_ok": True,
        }

    def test_all_checks_pass_promotes(self) -> None:
        gate = v4.promotion_gate(self.passing())
        self.assertTrue(gate["promoted"], gate)
        self.assertEqual(gate["decision"], "PROMOTE_V4_STUDENT")

    def test_any_failure_or_missing_value_rejects(self) -> None:
        def mutate(path, value):
            s = json.loads(json.dumps(self.passing()))
            if path[0] not in s:
                return s
            if len(path) == 1:
                if value is KeyError:
                    del s[path[0]]
                else:
                    s[path[0]] = value
            else:
                s[path[0]][path[1]] = value
            return s

        cases = [
            (("group", "roc_auc"), 0.6895),  # equal is NOT strictly above
            (("group", "roc_auc"), 0.6894),
            (("group", "roc_auc"), float("nan")),
            (("group", "roc_auc"), True),
            (("group", "roc_auc"), "0.75"),
            (("group", "brier_score"), 0.2231),  # worse than same-run v3_cover
            (("group_v3_cover", "roc_auc"), 0.6960),  # paired baseline higher
            (("is_synthetic",), True),
            (("is_synthetic",), None),
            (("data_source",), "synthetic_fixture"),
            (("teacher_present",), False),
            (("rows_with_cover",), 300),
            (("group_overlap",), 1),
            (("student_bytes",), 200_000),
            (("bundle_bytes",), 250_000),
            (("parity",), 1e-3),
            (("trainer_ok",), False),
            (("group",), KeyError),
            (("parity",), KeyError),
        ]
        for path, value in cases:
            gate = v4.promotion_gate(mutate(path, value))
            self.assertFalse(gate["promoted"], (path, value))
        self.assertFalse(v4.promotion_gate({})["promoted"])
        self.assertFalse(v4.promotion_gate({"error": "x"})["promoted"])

    def test_threshold_is_the_deployed_v3_cover_number(self) -> None:
        self.assertEqual(v4.V3_COVER_GROUP_AUC, 0.6895)
        self.assertEqual(v4.V3_COVER_BYTES, len(SHIPPED.read_bytes()))


# ---------------------------------------------------------------------------
# Notebook builder
# ---------------------------------------------------------------------------


class TestV4NotebookBuilder(unittest.TestCase):
    def test_check_mode_is_clean(self) -> None:
        proc = subprocess.run([sys.executable, str(BUILDER), "--check"], capture_output=True, text=True, cwd=str(COMPETITION_DIR))
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        info = json.loads(proc.stdout)
        self.assertEqual(info["undefined_names"], 0)
        self.assertEqual(info["problems"], [])
        self.assertEqual(info["embedded_files"], 12)

    def test_undefined_name_detector_and_staleness(self) -> None:
        sys.path.insert(0, str(BUILDER.parent))
        try:
            import build_v4_notebook as b4  # type: ignore
        finally:
            sys.path.pop(0)
        self.assertEqual(b4.undefined_names(["import os\nx = os.sep\ndef f():\n    return x + y\n"]), ["y"])
        self.assertEqual(b4.undefined_names(["a = 1", "print(a, len([a]))"]), [])
        self.assertEqual(b4.undefined_names(["def g():\n    return missing_thing\n"]), ["missing_thing"])
        nb = b4.build_notebook_dict()
        nb["cells"][3]["source"] = ["print(undefined_variable_xyz)"]
        problems, _info = b4.audit(nb)
        self.assertTrue(any("undefined_variable_xyz" in p for p in problems))
        with tempfile.TemporaryDirectory() as tmp:
            stale = Path(tmp) / "nb.ipynb"
            stale.write_text(NOTEBOOK.read_text(encoding="utf-8").replace("KEEP_V3_COVER", "KEEP"), encoding="utf-8")
            proc = subprocess.run([sys.executable, str(BUILDER), "--check", "--out", str(stale)], capture_output=True, text=True)
            self.assertEqual(proc.returncode, 1)

    def test_notebook_is_offline_and_gated(self) -> None:
        text = NOTEBOOK.read_text(encoding="utf-8")
        nb = json.loads(text)
        code = "\n".join("".join(c["source"]) for c in nb["cells"] if c["cell_type"] == "code")
        self.assertIn("v4.write_outputs(OUT_ROOT, RESULT)", code)
        self.assertIn("KEEP_V3_COVER", code)
        self.assertNotIn("web/data", code)
        self.assertNotIn("pretrained=True", text)
        self.assertNotRegex(code, r"https?://")
        self.assertFalse(nb["metadata"]["kaggle"]["isInternetEnabled"])
        self.assertTrue(all(not c.get("outputs") for c in nb["cells"] if c["cell_type"] == "code"))

    @unittest.skipUnless(ML and PIL_AVAILABLE, "numpy / scikit-learn / Pillow not installed")
    def test_notebook_runs_offline_and_never_touches_web_data(self) -> None:
        before = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in (WEB_DIR / "data").iterdir()}
        with tempfile.TemporaryDirectory() as tmp:
            runner = (
                "import json,sys\n"
                f"nb=json.load(open({str(NOTEBOOK)!r}))\n"
                "g={'__name__':'__main__'}\n"
                "for c in nb['cells']:\n"
                "    if c['cell_type']=='code': exec(compile(''.join(c['source']),'cell','exec'),g)\n"
                "print('ROOT=' + str(g['OUT_ROOT']))\n"
            )
            env = dict(os.environ, KAGGLE_INPUT_ROOT=str(Path(tmp) / "none"), KAGGLE_WORKING_ROOT=str(Path(tmp) / "work"))
            (Path(tmp) / "work").mkdir()
            proc = subprocess.run([sys.executable, "-W", "ignore", "-c", runner], capture_output=True, text=True, cwd=tmp, env=env, timeout=900)
            self.assertEqual(proc.returncode, 0, proc.stderr[-3000:])
            self.assertIn("[SYNTHETIC_VERIFICATION_ONLY]", proc.stdout)
            self.assertIn("Gate decision: KEEP_V3_COVER", proc.stdout)
            work = Path(tmp) / "work"
            self.assertTrue((work / "v4_candidate" / "v4_promotion_gate.json").exists())
            self.assertFalse((work / "web_data_v4").exists())
            gate = json.loads((work / "v4_candidate" / "v4_promotion_gate.json").read_text())
            self.assertFalse(gate["promoted"])
        after = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in (WEB_DIR / "data").iterdir()}
        self.assertEqual(before, after)


# ---------------------------------------------------------------------------
# Scoring engine parity with the student column (stdlib + Node)
# ---------------------------------------------------------------------------


@unittest.skipUnless(NODE, "Node.js not installed")
class TestV4BundleParity(unittest.TestCase):
    def test_fixture_is_synthetic_and_never_promoted(self) -> None:
        art = json.loads(V4_FIXTURE.read_text(encoding="utf-8"))
        self.assertTrue(art["is_synthetic"])
        self.assertIn("SYNTHETIC_VERIFICATION_ONLY", art["verification_tag"])
        self.assertFalse(art["metadata"]["v4_gate"]["promoted"])
        self.assertEqual(art["feature_names"][-1], v4.STUDENT_COL)
        self.assertLess(len(V4_FIXTURE.read_bytes()), v4.MAX_BUNDLE_BYTES)
        self.assertLess(len(json.dumps(art["student_cnn"]["model"], separators=(",", ":"), sort_keys=True)), mc.MAX_STUDENT_BYTES)

    def test_python_js_scores_match_with_student_logits(self) -> None:
        art = json.loads(V4_FIXTURE.read_text(encoding="utf-8"))
        rng = random.Random(41)
        rows = []
        for i, r in enumerate(t3.parity_records()):
            r = dict(r)
            choice = i % 5
            if choice == 0:
                r[v4.STUDENT_COL] = rng.uniform(-3, 3)
            elif choice == 1:
                r[v4.STUDENT_COL] = "x"  # invalid -> training median
            elif choice == 2:
                r[v4.STUDENT_COL] = 99.0  # clamped
            elif choice == 3:
                r[v4.STUDENT_COL] = str(rng.uniform(-1, 1))
            rows.append(r)
        out = t3._node(
            "const fs=require('fs');const v2=require('./web/fur_good_v2.js');const v3=require('./web/fur_good_v3.js');"
            "const p=JSON.parse(fs.readFileSync(0,'utf8'));"
            "console.log(JSON.stringify({c:p.rows.map(r=>{const c=v3.scoreComponents(r,p.art);return [c.probability,c.z_linear,c.z_gbdt,c.text_logit];}),"
            "s:p.rows.map(r=>v3.studentFeatureValue(v2.sanitizeRecord(r),p.art)),"
            "t:p.rows.slice(0,20).map(r=>v3.scoreV3(r,p.art,true).counterfactual_tips.map(t=>t.key))}));",
            {"rows": rows, "art": art},
        )
        worst = 0.0
        for row, js in zip(rows, out["c"]):
            py = v4.score_components_v4(row, art)
            for a, b in zip((py["probability"], py["z_linear"], py["z_gbdt"], py["text_logit"]), js):
                worst = max(worst, abs(a - b))
        self.assertLessEqual(worst, 1e-12)
        self.assertEqual(out["s"], [v4.student_feature_value(vf.sanitize_record(r), art) for r in rows])
        self.assertTrue(all(isinstance(k, list) for k in out["t"]))
        # The student column actually moves the score for Photo Count > 0 and never for Photo Count 0.
        base = dict(rows[2], PhotoAmt=2)
        p_lo = v4.score_components_v4(dict(base, **{v4.STUDENT_COL: -5.0}), art)["probability"]
        p_hi = v4.score_components_v4(dict(base, **{v4.STUDENT_COL: 5.0}), art)["probability"]
        self.assertNotEqual(p_lo, p_hi)
        zero = dict(base, PhotoAmt=0)
        self.assertEqual(v4.score_components_v4(dict(zero, **{v4.STUDENT_COL: -5.0}), art)["probability"],
                         v4.score_components_v4(dict(zero, **{v4.STUDENT_COL: 5.0}), art)["probability"])

    def test_v3_bundles_ignore_the_student_logit(self) -> None:
        shipped = json.loads(SHIPPED.read_text(encoding="utf-8"))
        rec = dict(t3.parity_records()[2])
        p0 = v3f.probability(rec, shipped)
        rec[v4.STUDENT_COL] = 5.0
        self.assertEqual(v3f.probability(rec, shipped), p0)
        self.assertEqual(v4.score_components_v4(rec, shipped)["probability"], p0)
        self.assertNotIn(v4.STUDENT_COL, shipped["feature_names"])


# ---------------------------------------------------------------------------
# Browser UX (stubbed DOM)
# ---------------------------------------------------------------------------


@unittest.skipUnless(NODE, "Node.js not installed")
class TestV4ShelterUX(unittest.TestCase):
    def test_index_keeps_strict_csp_and_loads_v4_scripts_in_order(self) -> None:
        html = (WEB_DIR / "index.html").read_text(encoding="utf-8")
        self.assertIn(
            "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data: blob:; connect-src 'self'; "
            "object-src 'none'; base-uri 'self'; form-action 'self';",
            html,
        )
        self.assertNotIn("unsafe-inline", html)
        self.assertNotIn("unsafe-eval", html)
        self.assertNotRegex(html, r"\sstyle=")
        self.assertNotRegex(html, r"\son[a-z]+=")  # no inline event handlers
        order = [html.index(f'src="{f}"') for f in ("app.js", "fur_good_v2.js", "fur_good_v3.js", "micro_cnn.js", "shelter_v4.js")]
        self.assertEqual(order, sorted(order))
        self.assertEqual(len(re.findall(r"<script\b", html)), 5)
        self.assertNotRegex(html, r"<script>[^<]")  # no inline script bodies
        for el in ("lang-en", "lang-bm", "bcp-drop", "bcp-input", "bcp-list", "bcp-reco", "bcp-model-status",
                   "csv-input", "csv-sample", "csv-download", "csv-tbody", "csv-status"):
            self.assertIn(f'id="{el}"', html)
        self.assertRegex(html, r'id="bcp-input" type="file" accept="image/\*" multiple')
        for js in ("micro_cnn.js", "shelter_v4.js"):
            src = (WEB_DIR / js).read_text(encoding="utf-8")
            self.assertNotRegex(src, r"https?://")
            for banned in ("fetch(", "XMLHttpRequest", "eval(", "new Function", "document.write", "insertAdjacentHTML", "outerHTML", "localStorage", "sendBeacon", "WebSocket"):
                self.assertNotIn(banned, src, (js, banned))
            for m in re.finditer(r"\.innerHTML\s*=\s*([^;]+);", src):
                self.assertEqual(m.group(1).strip(), '""', js)

    def test_best_cover_picker_ranks_and_recommends_honestly(self) -> None:
        snaps = _harness([{"do": "picker", "files": ["a_dark.jpg", "b.jpg", "c_bright.jpg"]}], photos="3")
        before, after = snaps
        self.assertIn("pending the Kaggle T4 RescuerID GroupCV gate", after["modelStatus"])
        self.assertIn("0.6895", after["modelStatus"])
        rk = after["ranking"]
        self.assertTrue(rk["scoring_active"])
        self.assertFalse(rk["student_used"])
        self.assertEqual(sorted(rk["order"]), [0, 1, 2])
        self.assertEqual(rk["probs"], sorted(rk["probs"]))
        p_first = rk["probs"][rk["order"].index(0)]
        for p, lift in zip(rk["probs"], rk["lifts"]):
            self.assertAlmostEqual(lift, p_first - p, places=12)
        self.assertEqual(len(after["bcpItems"]), 3)
        self.assertIn("Recommended cover", after["bcpItems"][0])
        self.assertTrue(after["bcpReco"].startswith("Best cover:") or after["bcpReco"].startswith("Photo #1"))
        self.assertTrue(all(str(u).startswith("blob:local-photo/") for u in after["bcpThumbs"]))
        self.assertEqual(before["scoreProb"], after["scoreProb"])  # the picker never edits the main listing

    def test_picker_needs_two_caps_five_and_skips_corrupt(self) -> None:
        one = _harness([{"do": "picker", "files": ["only.jpg"]}])[-1]
        self.assertIn("at least 2 photos", one["bcpReco"])
        self.assertEqual(one["bcpItems"], [])
        many = _harness([{"do": "drop", "files": ["a.jpg", "corrupt.jpg", "c.jpg", "d.jpg", "e.jpg", "f.jpg", "g.jpg"]}])[-1]
        self.assertEqual(len(many["bcpItems"]), 4)
        self.assertIn("2 extra file(s) ignored (max 5 photos)", many["bcpReco"])
        self.assertIn("1 file(s) could not be decoded", many["bcpReco"])
        self.assertIn("blob:local-photo/corrupt.jpg", many["revoked"])

    def test_photo_count_zero_guard_in_picker(self) -> None:
        snaps = _harness([{"do": "picker", "files": ["a_dark.jpg", "b.jpg"]}, {"do": "setPhotos", "value": "0"},
                          {"do": "setPhotos", "value": "2"}], photos="3")
        zero = snaps[2]
        self.assertFalse(zero["ranking"]["scoring_active"])
        self.assertEqual(zero["ranking"]["reason"], "photo_count_zero")
        self.assertEqual(zero["ranking"]["probs"], [None, None])
        self.assertIn("Photo Count is 0, so the model ignores photos", zero["bcpReco"])
        self.assertTrue(snaps[3]["ranking"]["scoring_active"])
        # Main estimate with Photo Count 0 is identical with or without picker photos.
        plain = _harness([{"do": "setPhotos", "value": "0"}], photos="3")[-1]
        self.assertEqual(plain["scoreProb"], zero["scoreProb"])

    def test_en_bm_toggle_switches_labels_tips_and_photo_warnings(self) -> None:
        snaps = _harness([
            {"do": "mainUpload", "files": ["pet_dark.jpg"]},
            {"do": "picker", "files": ["a_dark.jpg", "b.jpg"]},
            {"do": "lang", "to": "bm"},
            {"do": "lang", "to": "en"},
        ], photos="3")
        en0, bm, en1 = snaps[2], snaps[3], snaps[4]
        self.assertEqual(bm["lang"], "bm")
        self.assertEqual(bm["htmlLang"], "ms")
        self.assertEqual(bm["langPressed"], {"en": "false", "bm": "true"})
        self.assertEqual(bm["labels"]["age"], "Umur (bulan)")
        self.assertEqual(bm["labels"]["photos"], "Bilangan Foto")
        self.assertIn("Pemilih Foto Muka Depan Terbaik", bm["labels"]["bcp"])
        self.assertIn("mata risiko (anggaran)", bm["tips"][0])
        self.assertTrue(all(t.startswith("[Semakan heuristik]") for t in bm["photoTips"]))
        self.assertIn("Ambil semula dalam cahaya siang", " ".join(bm["photoTips"]))
        self.assertIn("Kedudukan 1", bm["bcpItems"][0])
        self.assertIn("menunggu ujian GroupCV RescuerID", bm["modelStatus"])
        self.assertTrue(any(m.startswith("Pendedahan cahaya") for m in bm["meters"]))
        # Back to English restores the original English text exactly.
        self.assertEqual(en1["tips"], en0["tips"])
        self.assertEqual(en1["photoTips"], en0["photoTips"])
        self.assertEqual(en1["meters"], en0["meters"])
        self.assertEqual(en1["labels"]["age"], "Age (months)")
        self.assertEqual(en1["htmlLang"], "en")
        self.assertTrue(all(t.startswith("[Heuristic check]") for t in en1["photoTips"]))
        self.assertEqual(bm["scoreProb"], en0["scoreProb"])  # language never changes a score

    def test_bm_dictionary_covers_every_tip_and_photo_warning_key(self) -> None:
        shipped = json.loads(SHIPPED.read_text(encoding="utf-8"))
        out = t3._node("const v=require('./web/shelter_v4.js');console.log(JSON.stringify({bm:v.STRINGS.bm,en:v.STRINGS.en,ui:v.UI_TEXT}));", {})
        for key in shipped["counterfactual_labels"]:
            self.assertIn("cf." + key, out["bm"])
        for key in shipped["image_quality_tips"]["tips"]:
            self.assertIn("photo." + key, out["bm"])
            self.assertIn("meter." + key, out["bm"])
        missing = sorted(k for k in out["en"] if k not in out["bm"])
        self.assertEqual(missing, [])
        html = (WEB_DIR / "index.html").read_text(encoding="utf-8")
        for el_id, (en, _bm) in out["ui"].items():
            self.assertIn(f'id="{el_id}"', html)
            self.assertIn(en.replace("&", "&amp;").replace("'", "'"), html.replace("&#39;", "'"))
        banned = re.compile(r"\b(terbaik di dunia|nombor satu|paling hebat)\b", re.I)
        self.assertIsNone(banned.search(json.dumps(out["bm"], ensure_ascii=False)))

    def test_csv_triage_flags_risk_and_ignores_identifiers(self) -> None:
        rescuer = "f" * 31 + "0"
        csv = (
            "Name,Type,Age,Gender,Vaccinated,Fee,PhotoAmt,Description,RescuerID,PetID,AdoptionSpeed\n"
            f"Old Boy,1,96,1,2,200,0,URGENT,{rescuer},PET0001,4\n"
            f"Kitty,2,2,2,1,0,5,\"Playful, vaccinated kitten. Visit to adopt.\",{rescuer},PET0002,0\n"
        )
        snaps = _harness([{"do": "csvFile", "text": csv}], photos="3")
        s = snaps[-1]
        self.assertEqual(len(s["csvRows"]), 2)
        self.assertEqual(s["csvRows"][0][0], "Old Boy")  # sorted by risk, highest first
        self.assertGreater(float(s["csvRows"][0][1]), float(s["csvRows"][1][1]))
        self.assertIn("Ignored identifier column(s): RescuerID, PetID, AdoptionSpeed.", s["csvStatus"])
        self.assertIn("Add more photos", s["csvRows"][0][4])
        self.assertFalse(s["csvDownloadDisabled"])
        dump = json.dumps(s)
        self.assertNotIn(rescuer, dump)
        self.assertNotIn("PET0001", dump)

    def test_csv_triage_xss_and_formula_injection_probes(self) -> None:
        probes = ["=1+2", "+SUM(A1)", "-2+3", "@cmd", "\tTAB", "\rCR", "  =lead", '=HYPERLINK("http://x")']
        lines = ["Name,Type,Age,PhotoAmt,Description"]
        for k, p in enumerate(probes):
            name = '"' + p.replace('"', '""') + '"'
            lines.append(f"{name},1,{12 + k},{k % 3},\"<img src=x onerror=alert({k})><script>alert(1)</script>\"")
        lines.append("\"<svg onload=alert(9)>\",2,5,1,\"=cmd|' /C calc'!A0\"")
        snaps = _harness([{"do": "csv", "text": "\n".join(lines) + "\n"}, {"do": "download"},
                          {"do": "lang", "to": "bm"}, {"do": "download"}], photos="3")
        shown, en_dl, bm_dl = snaps[1], snaps[2], snaps[4]
        self.assertEqual(shown["nonEmptyInnerHtml"], [])
        self.assertEqual(shown["createdImgCount"], 0)  # no element is ever created from CSV content
        self.assertEqual(shown["createdScriptCount"], 0)
        labels = [r[0] for r in shown["csvRows"]]
        self.assertIn("<svg onload=alert(9)>", labels)  # rendered as literal text via textContent
        text = en_dl["download"]
        self.assertTrue(text.startswith("\ufeffPet,Slow-adoption risk (%),Tier,Flag,Improvement checklist\r\n"))
        rows = self._parse_csv(text.lstrip("\ufeff"))
        self.assertEqual(len(rows), len(probes) + 2)
        for row in rows:
            for cell in row:
                stripped = cell.lstrip(" \u00a0")
                self.assertFalse(stripped[:1] in ("=", "+", "-", "@", "\t", "\r"), repr(cell))
                self.assertNotIn("\t", cell)
                self.assertNotIn("\r", cell)
        names = {r[0] for r in rows[1:]}
        # Labels are trimmed on import (so "\tTAB" -> "TAB", "  =lead" -> "'=lead"); every formula lead is quoted.
        for p in ("'=1+2", "'+SUM(A1)", "'-2+3", "'@cmd", "TAB", "CR", "'=lead", "'=HYPERLINK(\"http://x\")"):
            self.assertIn(p, names)
        self.assertTrue(bm_dl["download"].startswith("\ufeffHaiwan,Risiko lambat diambil (%),Tahap,Tanda,Senarai semak penambahbaikan\r\n"))
        self.assertTrue(any(c.startswith("blob:download/") for c in bm_dl["revoked"]))
        self.assertEqual(bm_dl["clicks"][-1]["download"], "saringan_pusat_perlindungan.csv")

    @staticmethod
    def _parse_csv(text: str):
        import csv
        import io

        return list(csv.reader(io.StringIO(text, newline="")))

    def test_guard_cell_unit(self) -> None:
        out = t3._node(
            "const v=require('./web/shelter_v4.js');const p=JSON.parse(require('fs').readFileSync(0,'utf8'));"
            "console.log(JSON.stringify(p.map(v.guardCell)));",
            ["=x", "+x", "-x", "@x", "\tx", "\rx", " =x", "plain", "a,b", 'q"uote', "line\nbreak", "12.5", "", None],
        )
        self.assertEqual(out, ["'=x", "'+x", "'-x", "'@x", "' x", "' x", "' =x", "plain", '"a,b"', '"q""uote"', '"line\nbreak"', "12.5", "", ""])

    def test_csv_rejects_bad_header_and_big_files(self) -> None:
        bad = _harness([{"do": "csv", "text": "foo,bar\n1,2\n"}])[-1]
        self.assertIn("needs a header row", bad["csvStatus"])
        self.assertEqual(bad["csvRows"], [])
        big = _harness([{"do": "csvFile", "text": "Type,Age,PhotoAmt\n1,2,3\n", "size": 3 * 1024 * 1024}])[-1]
        self.assertIn("larger than 2 MB", big["csvStatus"])
        sample = _harness([{"do": "csvSample"}])[-1]
        self.assertEqual(len(sample["csvRows"]), 5)
        self.assertIn("SYNTHETIC sample", sample["csvStatus"])
        self.assertIn("HIGH RETENTION RISK", [r[3] for r in sample["csvRows"]])

    def test_student_only_activates_for_a_promoted_real_bundle(self) -> None:
        base = json.loads(V4_FIXTURE.read_text(encoding="utf-8"))
        cases = {
            "synthetic_fixture": (base, False),
            "forged_promoted": (dict(base, is_synthetic=False, data_source="kaggle_historical_csv", banner_message=None,
                                     metadata=dict(base["metadata"], v4_gate={"promoted": True, "group_auc": 0.7012})), True),
            "auc_equal_threshold": (dict(base, is_synthetic=False, data_source="kaggle_historical_csv",
                                         metadata=dict(base["metadata"], v4_gate={"promoted": True, "group_auc": 0.6895})), False),
            "not_promoted": (dict(base, is_synthetic=False, data_source="kaggle_historical_csv",
                                  metadata=dict(base["metadata"], v4_gate={"promoted": False, "group_auc": 0.7012})), False),
        }
        with tempfile.TemporaryDirectory() as tmp:
            for name, (bundle, active) in cases.items():
                path = Path(tmp) / f"{name}.json"
                path.write_text(json.dumps(bundle), encoding="utf-8")
                s = _harness([{"do": "picker", "files": ["a_dark.jpg", "b.jpg", "c_bright.jpg"]}], photos="3", weights=str(path))[-1]
                self.assertEqual(s["ranking"]["student_used"], active, name)
                if active:
                    self.assertIn("Micro-CNN student active", s["modelStatus"])
                    self.assertIn("0.7012", s["modelStatus"])
                else:
                    self.assertIn("pending the Kaggle T4", s["modelStatus"])

    def test_existing_v3_flows_still_work_with_v4_scripts_loaded(self) -> None:
        snaps = _harness([{"do": "mainUpload", "files": ["a.jpg", "b_bright.jpg"]}], photos="3")
        s = snaps[-1]
        self.assertEqual(s["albumItems"], 2)
        self.assertIn("2 photos; #1 is the cover", s["localPhotoStatus"])
        self.assertEqual(len(s["meters"]), 6)
        self.assertTrue(s["tips"])
        self.assertEqual(s["nonEmptyInnerHtml"], [])


# ---------------------------------------------------------------------------
# Deployed bundle + privacy
# ---------------------------------------------------------------------------


class TestV4DeploymentGuards(unittest.TestCase):
    def test_deployed_v3_cover_bundle_untouched(self) -> None:
        raw = SHIPPED.read_bytes()
        self.assertEqual(len(raw), 137_596)
        shipped = json.loads(raw)
        self.assertEqual(shipped["deployable_stage"], "v3_cover")
        self.assertNotIn("student_cnn", shipped)
        git = shutil.which("git")
        if git:
            proc = subprocess.run([git, "show", "main:competitions/petfinder-ai-fur-good/web/data/model_weights.json"],
                                  capture_output=True, cwd=str(COMPETITION_DIR))
            if proc.returncode == 0:
                self.assertEqual(proc.stdout, raw)

    def test_any_deployed_student_requires_a_passed_gate(self) -> None:
        for path in (WEB_DIR / "data").glob("*.json"):
            art = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(art, dict) and "student_cnn" in art:
                gate = art.get("metadata", {}).get("v4_gate", {})
                self.assertTrue(gate.get("promoted") is True and float(gate.get("group_auc", 0)) > 0.6895, path.name)
                self.assertFalse(art.get("is_synthetic", True))

    def test_new_files_have_no_pii_or_rescuer_ids(self) -> None:
        email = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+\.[A-Za-z.]{2,}")
        home = re.compile(r"/(?:Users|home)/[A-Za-z0-9_.-]+/")
        hex32 = re.compile(r"\b[0-9a-f]{32}\b")
        for rel in NEW_FILES:
            path = COMPETITION_DIR / rel
            self.assertTrue(path.exists(), rel)
            text = path.read_text(encoding="utf-8")
            if rel.endswith(".ipynb"):
                text = re.sub(r'"[A-Za-z0-9+/=]{96}"', "", text)  # base64 payload lines (decoded src is audited by --check)
            self.assertIsNone(email.search(text), rel)
            self.assertIsNone(home.search(text), rel)
            self.assertIsNone(hex32.search(text), rel)


if __name__ == "__main__":
    unittest.main()
