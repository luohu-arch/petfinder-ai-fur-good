"""v2 tests: leak-free nested CV, compact export, Python-vs-JS parity, photo quality.

Stdlib-only tests (tokenizer, cues, committed-artifact checks, JS parity on the
committed artifact, image-quality math parity) run under any `python3`.
Training tests need numpy/scipy/scikit-learn (+ Pillow for the photo path) and
are skipped otherwise; run them with the repo `.venv/bin/python`.
"""

from __future__ import annotations

import csv
import json
import os
import random
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

COMPETITION_DIR = Path(__file__).resolve().parent.parent
if str(COMPETITION_DIR) not in sys.path:
    sys.path.insert(0, str(COMPETITION_DIR))

from src import image_quality as iq  # noqa: E402
from src import model_pipeline as mp  # noqa: E402
from src import v2_features as vf  # noqa: E402
from src import v2_train as vt  # noqa: E402

try:
    import PIL  # noqa: F401  # type: ignore

    PIL_AVAILABLE = True
except ImportError:  # pragma: no cover
    PIL_AVAILABLE = False

NODE = shutil.which("node")
WEB_DIR = COMPETITION_DIR / "web"
WEIGHTS_PATH = WEB_DIR / "data" / "model_weights.json"
FORBIDDEN_PATH_PATTERN = re.compile(r"(/Users/|/home/|/private/|/var/|/tmp/|/kaggle/|C:\\\\)")

MULTILINGUAL_DESCRIPTIONS = [
    "ADOPT中文 疫苗 已绝育 很亲人",
    "healthy狗狗很可爱",
    "short 🐶🐶🐶🐶🐶 😺",
    "adoptá Ã‰lan café crème",
    "  Kucing comel sihat dan manja, sudah divaksin & ubat cacing, sila hubungi saya! 🐱\u00A0",
    "",
    "VACCINATED. Dewormed!! Spayed; toilet-trained; WhatsApp me. constructor __proto__ toString",
    "Anjing jantan aktif, sudah mandul. Very friendly with kids.\nCall 0123.",
    "\u3000全角空格 猫砂 定点\t",
]


def _load_committed() -> dict:
    return json.loads(WEIGHTS_PATH.read_text(encoding="utf-8"))


def _write_csv(rows, path: Path) -> None:
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)


def _strip_img_cols(rows):
    for r in rows:
        for col in ("ImageBrightness", "ImageSharpness", "ImageAspectRatio"):
            r.pop(col, None)
    return rows


def _node_eval(script: str, payload) -> dict:
    proc = subprocess.run(
        [NODE, "-e", script],
        input=json.dumps(payload),
        text=True,
        capture_output=True,
        check=True,
        cwd=str(COMPETITION_DIR),
    )
    return json.loads(proc.stdout)


# ---------------------------------------------------------------------------
# Stdlib unit tests
# ---------------------------------------------------------------------------


class TestTokenizerAndCues(unittest.TestCase):
    def test_tokenizer_ascii_cjk_emoji(self) -> None:
        toks = vf.tokenize(vf.normalize_text("Hi DOG 狗狗好 🐶!"))
        self.assertIn("hi", toks)
        self.assertIn("dog", toks)
        self.assertIn("#_dog", toks)
        self.assertIn("狗狗", toks)
        self.assertIn("狗好", toks)
        self.assertIn("🐶", toks)
        self.assertNotIn("DOG", toks)

    def test_ascii_only_lowercasing(self) -> None:
        self.assertEqual(vf.normalize_text("  ÀB  "), "Àb")

    def test_care_cues_en_ms_zh(self) -> None:
        en = vf.care_cue_features(vf.normalize_text("Vaccinated, dewormed and spayed. Toilet trained, friendly. Call me."))
        ms = vf.care_cue_features(vf.normalize_text("Sudah divaksin, ubat cacing, mandul. Sangat manja, hubungi saya."))
        zh = vf.care_cue_features(vf.normalize_text("已打疫苗 已驱虫 已绝育 会用猫砂 很亲人 请联系"))
        for feats in (en, ms, zh):
            for cue in ("cue_vaccinated", "cue_dewormed", "cue_sterilized", "cue_personality", "cue_contact"):
                self.assertEqual(feats[cue], 1.0, cue)
        self.assertEqual(ms["text_has_malay"], 1.0)
        self.assertGreater(zh["text_cjk_log"], 0.0)
        self.assertGreaterEqual(en["care_completeness"], 6 / 7 - 1e-12)

    def test_feature_names_exclude_identifiers(self) -> None:
        for stage in ("v1", "interactions", "text", "full"):
            names = vf.feature_names_for(stage, image_trained=True)
            mp.AntiLeakageGuard.assert_no_leakage(names)
            lowered = {n.lower() for n in names}
            for bad in ("rescuerid", "petid", "name", "adoptionspeed", "state"):
                self.assertNotIn(bad, lowered)

    def test_dense_features_ignore_leaky_columns(self) -> None:
        row = mp.generate_synthetic_dataset(n_samples=20, seed=4)[0]
        a = dict(row, AdoptionSpeed=0, RescuerID="A")
        b = dict(row, AdoptionSpeed=4, RescuerID="B", post_outcome=1)
        self.assertEqual(vf.dense_features(a, 0.3, True), vf.dense_features(b, 0.3, True))


class TestGroupSplits(unittest.TestCase):
    def test_zero_rescuer_overlap_outer_and_inner(self) -> None:
        rows = mp.generate_synthetic_dataset(n_samples=200, seed=3)
        labels = [mp.adoption_speed_to_urgency(r["AdoptionSpeed"]) for r in rows]
        groups = [r["RescuerID"] for r in rows]
        for tr, va in vt.outer_splits(labels, groups, "group"):
            self.assertFalse({groups[i] for i in tr} & {groups[i] for i in va})
            for itr, iva in vt.inner_splits(tr, labels, groups, "group"):
                self.assertTrue(set(itr) | set(iva) <= set(tr))
                self.assertFalse({groups[i] for i in itr} & {groups[i] for i in iva})
                self.assertFalse(set(iva) & set(va))

    def test_overlap_guard_raises(self) -> None:
        with self.assertRaises(mp.LeakageError):
            vt.assert_zero_group_overlap([0, 1], [2], ["a", "b", "a"])


class TestCommittedV2Artifact(unittest.TestCase):
    def test_schema_size_honesty_and_no_paths(self) -> None:
        raw = WEIGHTS_PATH.read_bytes()
        self.assertLessEqual(len(raw), 350_000)
        text = raw.decode("utf-8")
        self.assertIsNone(FORBIDDEN_PATH_PATTERN.search(text))
        art = json.loads(text)
        self.assertTrue(str(art["schema_version"]).startswith("2"))
        mp.AntiLeakageGuard.assert_no_leakage(art["feature_names"])
        has_img = any(n.startswith("img_") for n in art["feature_names"])
        self.assertEqual(has_img, art["image_features_trained"])
        if art["image_features_trained"]:
            self.assertTrue(art["local_train_images_present"])
        if not art["is_synthetic"]:
            self.assertEqual(art["data_source"], "kaggle_historical_csv")
            self.assertIsNone(art["banner_message"])
            meta = art["metadata"]
            self.assertEqual(meta["group_overlap"]["max_shared_rescuers_between_train_and_val"], 0)
            abl = meta["ablation"]
            for stage in ("v1_baseline", "interactions", "text", "full"):
                for scheme in ("plain", "group"):
                    for k in ("roc_auc", "macro_f1", "accuracy", "brier_score", "calibration_ece"):
                        self.assertIn(k, abl[stage][scheme])
            self.assertAlmostEqual(abl["v1_baseline"]["plain"]["roc_auc"], 0.6465, places=4)
            self.assertAlmostEqual(abl["v1_baseline"]["group"]["roc_auc"], 0.6439, places=4)
            self.assertGreater(abl["full"]["plain"]["roc_auc"], abl["v1_baseline"]["plain"]["roc_auc"])
            self.assertGreater(abl["full"]["group"]["roc_auc"], abl["v1_baseline"]["group"]["roc_auc"])
            if not art["image_features_trained"]:
                self.assertEqual(abl["full_image"]["status"], "not_run_train_images_absent")
            self.assertLess(meta["native_vs_export_max_abs_prob_diff"], 1e-6)

    def test_fallback_bundle_mirrors_weights(self) -> None:
        js = (WEB_DIR / "data" / "fallback_bundle.js").read_text(encoding="utf-8")
        prefix = "window.__FUR_GOOD_FALLBACK__ = "
        payload = json.loads(js[js.index(prefix) + len(prefix) :].rstrip().rstrip(";"))
        self.assertEqual(payload["model_weights"], _load_committed())

    def test_counterfactual_tips_reduce_risk_and_are_sorted(self) -> None:
        art = _load_committed()
        row = {
            "Type": 1, "Age": 36, "Breed1": 307, "Breed2": 0, "Gender": 1, "Color1": 1, "Color2": 0,
            "Color3": 0, "MaturitySize": 2, "FurLength": 1, "Vaccinated": 2, "Dewormed": 2,
            "Sterilized": 2, "Health": 1, "Quantity": 1, "Fee": 150, "VideoAmt": 0, "PhotoAmt": 1,
            "Description": "dog for adoption",
        }
        res = vf.score_v2(row, art)
        tips = res["counterfactual_tips"]
        self.assertTrue(tips)
        deltas = [t["delta"] for t in tips]
        self.assertEqual(deltas, sorted(deltas))
        self.assertTrue(all(d < 0 for d in deltas))

    def test_photo_metrics_do_not_move_untrained_model(self) -> None:
        art = _load_committed()
        if art["image_features_trained"]:
            self.skipTest("committed artifact was trained with photos")
        row = mp.generate_synthetic_dataset(n_samples=20, seed=8)[0]
        bad = dict(row, image_quality={k: 0.0 for k in vf.IMAGE_METRIC_KEYS})
        self.assertEqual(vf.score_v2(row, art, False)["urgency_probability"], vf.score_v2(bad, art, False)["urgency_probability"])


class TestImageQualityMath(unittest.TestCase):
    @staticmethod
    def _buffers():
        rng = random.Random(7)
        cases = []
        for (w, h, ow, oh) in ((64, 48, 1024, 768), (9, 13, 90, 130), (8, 8, 8, 8), (64, 64, 3000, 3000)):
            cases.append({"rgb": [rng.randint(0, 255) for _ in range(w * h * 3)], "w": w, "h": h, "ow": ow, "oh": oh})
        flat = {"rgb": [128] * (16 * 16 * 3), "w": 16, "h": 16, "ow": 640, "oh": 480}
        cases.append(flat)
        return cases

    def test_ranges_and_flat_image(self) -> None:
        for case in self._buffers():
            m = iq.compute_quality_from_rgb(case["rgb"], case["w"], case["h"], case["ow"], case["oh"])
            for k, v in m.items():
                self.assertGreaterEqual(v, 0.0, k)
                self.assertLessEqual(v, 1.0, k)
        flat = self._buffers()[-1]
        m = iq.compute_quality_from_rgb(flat["rgb"], 16, 16, 640, 480)
        self.assertEqual(m["img_sharpness"], 0.0)
        self.assertEqual(m["img_dynamic_range"], 0.0)
        self.assertIn(iq.QUALITY_TIPS[4][1], iq.heuristic_retake_tips(m))

    @unittest.skipUnless(NODE, "Node.js not installed")
    def test_python_vs_js_image_parity(self) -> None:
        cases = self._buffers()
        py = [iq.compute_quality_from_rgb(c["rgb"], c["w"], c["h"], c["ow"], c["oh"]) for c in cases]
        js = _node_eval(
            "const fs=require('fs');const v2=require('./web/fur_good_v2.js');"
            "const p=JSON.parse(fs.readFileSync(0,'utf8'));"
            "console.log(JSON.stringify(p.map(c=>v2.computeImageQuality(Uint8Array.from(c.rgb),c.w,c.h,c.ow,c.oh))));",
            cases,
        )
        max_diff = max(abs(a[k] - b[k]) for a, b in zip(py, js) for k in a)
        self.assertLess(max_diff, 1e-6)


@unittest.skipUnless(NODE, "Node.js not installed")
class TestPythonVsJsV2Parity(unittest.TestCase):
    SCRIPT = (
        "const fs=require('fs');const v2=require('./web/fur_good_v2.js');"
        "const p=JSON.parse(fs.readFileSync(0,'utf8'));"
        "console.log(JSON.stringify({s:p.samples.map(r=>v2.scoreV2(r,p.art,true)),"
        "t:p.descs.map(d=>v2.tokenize(v2.normalizeText(d))),"
        "c:p.descs.map(d=>v2.careCueFeatures(v2.normalizeText(d)))}));"
    )

    def _check(self, art, samples) -> float:
        descs = MULTILINGUAL_DESCRIPTIONS
        out = _node_eval(self.SCRIPT, {"samples": samples, "art": art, "descs": descs})
        self.assertEqual(out["t"], [vf.tokenize(vf.normalize_text(d)) for d in descs])
        self.assertEqual(out["c"], [vf.care_cue_features(vf.normalize_text(d)) for d in descs])
        max_diff = 0.0
        for row, js in zip(samples, out["s"]):
            py = vf.score_v2(row, art)
            for k in ("urgency_probability", "text_logit", "z_linear", "z_gbdt", "z_calibrated"):
                max_diff = max(max_diff, abs(py[k] - js[k]))
            self.assertEqual(py["urgency_tier"], js["urgency_tier"])
            self.assertEqual([t["key"] for t in py["counterfactual_tips"]], [t["key"] for t in js["counterfactual_tips"]])
            for a, b in zip(py["counterfactual_tips"], js["counterfactual_tips"]):
                max_diff = max(max_diff, abs(a["delta"] - b["delta"]))
        self.assertLess(max_diff, 1e-6)
        return max_diff

    def test_committed_artifact_text_tree_parity(self) -> None:
        art = _load_committed()
        base = mp.generate_synthetic_dataset(n_samples=40, seed=77)
        samples = [dict(r) for r in base[:20]]
        for d in MULTILINGUAL_DESCRIPTIONS:
            samples.append(dict(base[0], Description=d))
        samples.append({"Type": "2", "Age": "", "Description": None, "PhotoAmt": "abc"})
        if mp.DEFAULT_RAW_TRAIN_PATH.exists():
            samples.extend(mp.load_csv_dataset(mp.DEFAULT_RAW_TRAIN_PATH)[:150])
        self._check(art, samples)


# ---------------------------------------------------------------------------
# Training tests (numpy / scipy / scikit-learn)
# ---------------------------------------------------------------------------


@unittest.skipUnless(vt.ML_STACK_AVAILABLE, "numpy/scipy/scikit-learn not installed")
class TestFoldInternalFitting(unittest.TestCase):
    def test_text_vocab_and_scaler_fit_on_training_fold_only(self) -> None:
        rows = mp.generate_synthetic_dataset(n_samples=160, seed=11)
        data = vt.PreparedData(rows)
        tr, va = vt.outer_splits(data.labels, data.groups, "group")[0]
        for i in va:
            data.docs[i] = dict(data.docs[i], zzvalonlytoken=3)
        _, _, model = vt.text_logits_for_fold(data, tr, va, "group")
        self.assertNotIn("zzvalonlytoken", model.vocab)
        names = vf.feature_names_for("interactions")
        lin = vt.LinearModel().fit(data.matrix(names, tr), data.y[tr])
        import numpy as np  # type: ignore

        np.testing.assert_allclose(lin.means, data.matrix(names, tr).mean(axis=0))
        self.assertFalse(np.allclose(lin.means, data.matrix(names, list(range(len(rows)))).mean(axis=0)))

    def test_rescuer_specific_terms_never_enter_vocabulary(self) -> None:
        rows = mp.generate_synthetic_dataset(n_samples=200, seed=13)
        data = vt.PreparedData(rows)
        target_group = data.groups[0]
        for i, g in enumerate(data.groups):
            if g == target_group:
                data.docs[i] = dict(data.docs[i], zzsignoffname=1)
        model = vt.TfidfTextModel(top_k=100000).fit(data.docs, data.labels, data.groups)
        self.assertNotIn("zzsignoffname", model.vocab)

    def test_committed_vocab_has_no_contact_like_tokens(self) -> None:
        vocab = _load_committed()["text_model"]["vocab"]
        self.assertFalse([t for t in vocab if re.search(r"\d{5,}|@", t)])

    def test_synthetic_run_export_parity_and_size(self) -> None:
        rows = mp.generate_synthetic_dataset(n_samples=220, seed=21)
        out = vt.run_v2(rows, is_synthetic=True, log=lambda *_: None)
        art = out["artifact"]
        self.assertTrue(art["is_synthetic"])
        self.assertIsNotNone(art["banner_message"])
        self.assertFalse(art["image_features_trained"])
        self.assertLessEqual(out["size_bytes"], 350_000)
        self.assertEqual(art["metadata"]["group_overlap"]["max_shared_rescuers_between_train_and_val"], 0)
        self.assertLess(art["metadata"]["native_vs_export_max_abs_prob_diff"], 1e-6)
        with tempfile.TemporaryDirectory() as tmp:
            from src import export_weights as ew

            summary = ew.write_v2_web_bundle(art, Path(tmp))
            self.assertTrue(summary["is_synthetic"])
            self.assertIsNone(FORBIDDEN_PATH_PATTERN.search((Path(tmp) / "model_weights.json").read_text(encoding="utf-8")))


def _make_fake_photos(rows, images_dir: Path) -> None:
    from PIL import Image  # type: ignore

    rng = random.Random(5)
    images_dir.mkdir(parents=True)
    for idx, row in enumerate(rows):
        if idx % 9 == 0:
            continue  # some listings without photos
        slow = mp.adoption_speed_to_urgency(row["AdoptionSpeed"])
        base = 60 if slow else 170
        w, h = (320, 240) if idx % 2 else (200, 300)
        img = Image.new("RGB", (w, h), (base, base // 2 + rng.randint(0, 40), 90))
        px = img.load()
        for y in range(0, h, 6):
            for x in range(0, w, 6):
                v = rng.randint(0, 255) if not slow else base
                px[x, y] = (v, v, 255 - v)
        img.save(images_dir / f"{row['PetID']}-1.jpg", quality=85)


@unittest.skipUnless(vt.ML_STACK_AVAILABLE and PIL_AVAILABLE and NODE, "needs numpy/scipy/sklearn, Pillow and Node.js")
class TestImageTrainedPath(unittest.TestCase):
    def test_train_images_enable_image_features_with_js_parity(self) -> None:
        rows = _strip_img_cols(mp.generate_synthetic_dataset(n_samples=160, seed=12))
        with tempfile.TemporaryDirectory() as tmp:
            images_dir = Path(tmp) / "train_images"
            _make_fake_photos(rows, images_dir)
            out = vt.run_v2(rows, is_synthetic=True, images_dir=images_dir, log=lambda *_: None)
        art = out["artifact"]
        self.assertTrue(art["image_features_trained"])
        self.assertTrue(art["local_train_images_present"])
        self.assertIn("img_sharpness", art["feature_names"])
        self.assertIn("plain", art["metadata"]["ablation"]["full_image"])
        samples = []
        for i, r in enumerate(rows[:12]):
            row = dict(r)
            if i % 3:
                row["image_quality"] = {k: (i * 0.07) % 1.0 for k in vf.IMAGE_METRIC_KEYS}
            samples.append(row)
        TestPythonVsJsV2Parity()._check(art, samples)


@unittest.skipUnless(vt.ML_STACK_AVAILABLE and PIL_AVAILABLE, "needs numpy/scipy/sklearn and Pillow")
class TestNotebookV2Smoke(unittest.TestCase):
    def test_standalone_notebook_trains_images_when_present(self) -> None:
        nb_path = COMPETITION_DIR / "notebooks" / "petfinder_ai_fur_good_pipeline.ipynb"
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            fake_input = tmp / "kaggle_input"
            fake_working = tmp / "kaggle_working"
            fake_working.mkdir(parents=True)
            comp = fake_input / "petfinder-adoption-prediction"
            (comp / "train").mkdir(parents=True)
            rows = _strip_img_cols(mp.generate_synthetic_dataset(n_samples=150, seed=41))
            _write_csv(rows, comp / "train" / "train.csv")
            _make_fake_photos(rows, comp / "train_images")
            for p in sorted(fake_input.rglob("*"), reverse=True):
                os.chmod(p, stat.S_IRUSR | stat.S_IXUSR if p.is_dir() else stat.S_IRUSR)
            os.chmod(fake_input, stat.S_IRUSR | stat.S_IXUSR)
            try:
                runner = (
                    "import json, sys; from pathlib import Path; "
                    "nb = json.loads(Path(sys.argv[1]).read_text(encoding='utf-8')); "
                    "ns = {}; "
                    "[exec(''.join(c['source']), ns) for c in nb['cells'] if c['cell_type'] == 'code']"
                )
                env = dict(os.environ, KAGGLE_INPUT_ROOT=str(fake_input), KAGGLE_WORKING_ROOT=str(fake_working), PYTHONDONTWRITEBYTECODE="1")
                proc = subprocess.run(
                    [sys.executable, "-c", runner, str(nb_path)],
                    cwd=str(fake_working), env=env, text=True, capture_output=True, check=True,
                )
                self.assertIn("mode=standalone_materialized", proc.stdout)
                self.assertIn("train_images_present=True", proc.stdout)
                self.assertIn("[V2] image_features_trained=True", proc.stdout)
                self.assertIsNone(FORBIDDEN_PATH_PATTERN.search(proc.stdout))
                parsed = json.loads((fake_working / "web_data" / "model_weights.json").read_text(encoding="utf-8"))
                self.assertTrue(parsed["schema_version"].startswith("2"))
                self.assertTrue(parsed["image_features_trained"])
                self.assertEqual(parsed["data_source"], "kaggle_historical_csv")
            finally:
                os.chmod(fake_input, stat.S_IRWXU)
                for p in fake_input.rglob("*"):
                    os.chmod(p, stat.S_IRWXU if p.is_dir() else stat.S_IRUSR | stat.S_IWUSR)


class TestWebShell(unittest.TestCase):
    def test_index_loads_v2_engine_locally_with_strict_csp(self) -> None:
        html = (WEB_DIR / "index.html").read_text(encoding="utf-8")
        self.assertIn('<script src="fur_good_v2.js"></script>', html)
        self.assertLess(html.index('src="app.js"'), html.index('src="fur_good_v2.js"'))
        self.assertIn("connect-src 'self'", html)
        self.assertIn('id="synthetic-banner" class="banner banner-warning"', html)
        self.assertNotRegex(html, r"<script[^>]+src=\"https?:")
        for js_name in ("app.js", "fur_good_v2.js"):
            js = (WEB_DIR / js_name).read_text(encoding="utf-8")
            self.assertNotRegex(js, r"https?://(?!spam-bot\.invalid)")
            self.assertNotIn("XMLHttpRequest", js)

    @unittest.skipUnless(NODE, "Node.js not installed")
    def test_node_check_all_js(self) -> None:
        for js in (WEB_DIR / "app.js", WEB_DIR / "fur_good_v2.js", WEB_DIR / "data" / "fallback_bundle.js"):
            subprocess.run([NODE, "--check", str(js)], check=True)


if __name__ == "__main__":
    unittest.main()
