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

from src import export_weights as ew  # noqa: E402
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
# I4 golden values for TestGoldenImagePipeline._procedural(300, 200) -> 64x43 area downsample.
GOLDEN_METRICS = {
    "img_res_adequacy": 0.166666666667,
    "img_aspect_balance": 0.630929753571,
    "img_luminance": 0.508984598723,
    "img_exposure": 0.982030802554,
    "img_contrast": 0.221436566894,
    "img_dynamic_range": 0.358780392157,
    "img_sharpness": 0.591228501849,
    "img_edge_density": 0.520738685724,
    "img_center_vibrancy": 0.696650738077,
}
WEB_DIR = COMPETITION_DIR / "web"
WEIGHTS_PATH = WEB_DIR / "data" / "model_weights.json"
# The real v3_cover bundle that web/data shipped until the v4_student promotion,
# byte-identical to `main` (same git blob). The v2/v3 engine regression tests below
# keep auditing it at full strength; the shipped v4 bundle is covered in test_v4.py.
V3_COVER_FIXTURE = COMPETITION_DIR / "tests" / "fixtures" / "v3_cover_deployed_model_weights.json"
# Real v2 bundle trained WITHOUT historical photos (image_features_trained: false);
# keeps the heuristic-only (B1) regression path covered after the shipped bundle
# became photo-trained.
UNTRAINED_FIXTURE = COMPETITION_DIR / "tests" / "fixtures" / "v2_untrained_model_weights.json"
FORBIDDEN_PATH_PATTERN = re.compile("|".join(re.escape(m) for m in ew.FORBIDDEN_PATH_MARKERS))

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
    """The real photo-trained v3_cover bundle (historically web/data, now a fixture)."""
    return json.loads(V3_COVER_FIXTURE.read_text(encoding="utf-8"))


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


DOM_HARNESS = COMPETITION_DIR / "tests" / "js" / "dom_harness.js"
# Form defaults used by tests/js/dom_harness.js, mapped exactly as web/app.js collectFormRecord().
HARNESS_RECORD = {
    "Type": 1, "Age": 24, "Breed1": 307, "Breed2": 307, "Gender": 1, "MaturitySize": 2, "FurLength": 2,
    "Color1": 1, "Color2": 2, "Color3": 0, "Vaccinated": 2, "Dewormed": 2, "Sterilized": 2, "Health": 1,
    "Quantity": 1, "Fee": 0, "VideoAmt": 0, "PhotoAmt": 0, "Description": "Friendly dog looking for a home.",
}


def _run_dom_harness(
    mode: str, weights_path: str = "", fallback_path: str = "", photos: str = "0", photos_after: str = ""
) -> dict:
    args = [NODE, str(DOM_HARNESS), str(WEB_DIR), mode, weights_path] + ([fallback_path] if fallback_path else [])
    env = dict(os.environ, FG_PHOTOS=photos)
    env.pop("FG_PHOTOS_AFTER", None)
    if photos_after:
        env["FG_PHOTOS_AFTER"] = photos_after
    return json.loads(subprocess.run(args, capture_output=True, text=True, check=True, env=env).stdout)


def _harness_photo_metrics() -> dict:
    """Python replica of the harness canvas: 320x240 RGBA pattern -> area downsample -> metrics."""
    w, h = 320, 240
    rgb = []
    for i in range(w * h):
        rgb += [(i * 37) % 256, (i * 91) % 256, (i * 13) % 256]
    small, tw, th = iq.area_downsample_rgb(rgb, w, h)
    return iq.compute_quality_from_rgb(small, tw, th, w, h)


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
        raw = V3_COVER_FIXTURE.read_bytes()
        self.assertLessEqual(len(raw), 350_000)
        text = raw.decode("utf-8")
        self.assertIsNone(FORBIDDEN_PATH_PATTERN.search(text))
        art = json.loads(text)
        schema = str(art["schema_version"])
        self.assertTrue(schema.startswith(("2", "3")))
        if schema.startswith("3"):
            self.assertLessEqual(len(raw), 250_000)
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
            if schema.startswith("3"):
                req_stages = ("v1_baseline", "v2_full", "v3_text", art["deployable_stage"])
                cmp_stage = art["deployable_stage"]
            else:
                req_stages = ("v1_baseline", "interactions", "text", "full")
                cmp_stage = "full"
            for stage in req_stages:
                for scheme in ("plain", "group"):
                    for k in ("roc_auc", "macro_f1", "accuracy", "brier_score", "calibration_ece"):
                        self.assertIn(k, abl[stage][scheme])
            self.assertAlmostEqual(abl["v1_baseline"]["plain"]["roc_auc"], 0.6465, places=4)
            self.assertAlmostEqual(abl["v1_baseline"]["group"]["roc_auc"], 0.6439, places=4)
            self.assertGreater(abl[cmp_stage]["plain"]["roc_auc"], abl["v1_baseline"]["plain"]["roc_auc"])
            self.assertGreater(abl[cmp_stage]["group"]["roc_auc"], abl["v1_baseline"]["group"]["roc_auc"])
            if not art["image_features_trained"] and "full_image" in abl:
                self.assertEqual(abl["full_image"]["status"], "not_run_train_images_absent")
            self.assertLess(meta["native_vs_export_max_abs_prob_diff"], 1e-6)

    def test_fallback_bundle_mirrors_weights(self) -> None:
        js = (WEB_DIR / "data" / "fallback_bundle.js").read_text(encoding="utf-8")
        prefix = "window.__FUR_GOOD_FALLBACK__ = "
        payload = json.loads(js[js.index(prefix) + len(prefix) :].rstrip().rstrip(";"))
        self.assertEqual(payload["model_weights"], json.loads(WEIGHTS_PATH.read_text(encoding="utf-8")))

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
        art = json.loads(UNTRAINED_FIXTURE.read_text(encoding="utf-8"))
        self.assertFalse(art["image_features_trained"])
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
                env = dict(
                    os.environ, KAGGLE_INPUT_ROOT=str(fake_input), KAGGLE_WORKING_ROOT=str(fake_working),
                    PYTHONDONTWRITEBYTECODE="1", FUR_GOOD_PARALLEL_SCHEMES="0",
                )
                proc = subprocess.run(
                    [sys.executable, "-c", runner, str(nb_path)],
                    cwd=str(fake_working), env=env, text=True, capture_output=True, check=True,
                )
                self.assertIn("mode=standalone_materialized", proc.stdout)
                self.assertIn("train_images_present=True", proc.stdout)
                # Section 7 now runs v3 (it includes the v2 stages); photo features still train from -1.jpg.
                self.assertIn("[V3] local_train_images_present=True | image_features_trained=", proc.stdout)
                self.assertIsNone(FORBIDDEN_PATH_PATTERN.search(proc.stdout))
                parsed = json.loads((fake_working / "web_data" / "model_weights.json").read_text(encoding="utf-8"))
                self.assertTrue(parsed["schema_version"].startswith("3"))
                self.assertTrue(parsed["local_train_images_present"])
                if parsed["deployable_stage"] != "v3_text":
                    self.assertTrue(parsed["image_features_trained"])
                self.assertEqual(parsed["data_source"], "kaggle_historical_csv")
            finally:
                os.chmod(fake_input, stat.S_IRWXU)
                for p in fake_input.rglob("*"):
                    os.chmod(p, stat.S_IRWXU if p.is_dir() else stat.S_IRUSR | stat.S_IWUSR)


class TestReviewFixes(unittest.TestCase):
    """Regression tests for the v2 cross-review findings (B1, I1-I5, N1-N13)."""

    HARNESS = COMPETITION_DIR / "tests" / "js" / "dom_harness.js"

    def _harness(self, mode: str, weights_path: str = "", fallback_path: str = "", photos: str = "0") -> dict:
        return _run_dom_harness(mode, weights_path, fallback_path, photos)

    @unittest.skipUnless(NODE, "Node.js not installed")
    def test_b1_photo_upload_never_changes_heuristic_estimate(self) -> None:
        art = json.loads(UNTRAINED_FIXTURE.read_text(encoding="utf-8"))
        self.assertFalse(art["image_features_trained"])
        with tempfile.TemporaryDirectory() as tmp:
            fb = Path(tmp) / "fallback_bundle.js"
            cost = json.loads((WEB_DIR / "data" / "cost_summary.json").read_text(encoding="utf-8"))
            ew.write_fallback_bundle(art, cost, fb)
            runs = {(m, ph): self._harness(m, str(UNTRAINED_FIXTURE), str(fb), ph) for m in ("ok", "fail") for ph in ("0", "3")}
        for (mode, photos), out in runs.items():
            self.assertTrue(out["before"].endswith("%"))
            self.assertFalse(out["advisoryHidden"], mode)
            self.assertTrue(out["trainedNoteHidden"], mode)
            self.assertIn("heuristic coaching only", out["scoreMeta"])
            self.assertEqual(out["injectedScripts"], ["data/fallback_bundle.js"] if mode == "fail" else [])
            self.assertEqual(out["before"], out["after"], mode)
            self.assertEqual(out["photosBefore"], out["photosAfter"], mode)
            self.assertIn("estimate unchanged", out["status"])
            self.assertEqual(out["meters"], 6)

    @unittest.skipUnless(NODE, "Node.js not installed")
    def test_n8_fallback_bundle_injected_only_when_fetch_fails(self) -> None:
        self.assertEqual(self._harness("ok")["injectedScripts"], [])
        self.assertEqual(self._harness("fail")["injectedScripts"], ["data/fallback_bundle.js"])
        html = (WEB_DIR / "index.html").read_text(encoding="utf-8")
        self.assertNotIn('<script src="data/fallback_bundle.js">', html)

    def test_n1_csp_has_no_unsafe_inline_and_no_inline_styles(self) -> None:
        html = (WEB_DIR / "index.html").read_text(encoding="utf-8")
        self.assertNotIn("unsafe-inline", html)
        self.assertNotRegex(html, r"\sstyle=")
        self.assertIn("style-src 'self';", html)

    def test_i1_i2_calibration_metadata_and_blend_floor(self) -> None:
        art = _load_committed()
        meta = art["metadata"]
        self.assertGreaterEqual(art["blend"]["w_linear"], 0.25)
        self.assertEqual(min(meta["blend_grid"]), 0.25)
        if art["is_synthetic"]:
            return
        if "fold_calibration" in meta:
            for scheme in ("plain", "group"):
                folds = meta["fold_calibration"][scheme]
                self.assertEqual(len(folds), 5)
                for f in folds:
                    self.assertGreaterEqual(f["w_linear"], 0.25)
                    for k in ("ece", "calibration_slope", "platt_used", "n_trees"):
                        self.assertIn(k, f)
                    if not f["platt_used"]:
                        self.assertEqual((f["platt_a"], f["platt_b"]), (0.0, 1.0))
        else:
            stage = art["deployable_stage"]
            for scheme in ("plain", "group"):
                w_folds = meta["cv_blend_weights"][scheme][stage]
                t_folds = meta["cv_tree_counts"][scheme][stage]
                self.assertEqual(len(w_folds), 5)
                self.assertEqual(len(t_folds), 5)
                self.assertTrue(all(w >= 0.25 for w in w_folds))
                self.assertTrue(all(t > 0 for t in t_folds))
                self.assertIn(scheme, meta["pooled_calibration_slope"][stage])
            # Also verify v2 fold_calibration regression invariant on the real v2 fixture.
            v2_meta = json.loads(UNTRAINED_FIXTURE.read_text(encoding="utf-8"))["metadata"]
            for scheme in ("plain", "group"):
                folds = v2_meta["fold_calibration"][scheme]
                self.assertEqual(len(folds), 5)
                for f in folds:
                    self.assertGreaterEqual(f["w_linear"], 0.25)
                    for k in ("ece", "calibration_slope", "platt_used", "n_trees"):
                        self.assertIn(k, f)
        if not meta["final_platt_used"]:
            self.assertEqual((art["blend"]["platt_a"], art["blend"]["platt_b"]), (0.0, 1.0))
        # Subgroup calibration: no_photo mean prediction within 0.05 of observed.
        sg_stages = [k for k in meta["subgroups"] if k != "v1_baseline"]
        self.assertTrue(sg_stages)
        cmp_stage = "full" if "full" in meta["subgroups"] else sg_stages[-1]
        for scheme in ("plain", "group"):
            sg = meta["subgroups"][cmp_stage][scheme]["no_photo"]
            self.assertLess(abs(sg["mean_pred_prob"] - sg["positive_rate"]), 0.05, scheme)
        self.assertIn("sklearn_version", meta)  # N13

    def test_i3_care_status_only_from_true_fields(self) -> None:
        art = _load_committed()
        base = {"Type": 1, "Age": 24, "Breed1": 307, "Gender": 1, "Health": 2, "Quantity": 1, "Fee": 0,
                "PhotoAmt": 2, "VideoAmt": 0, "Description": "Lovely dog."}
        none_yes = dict(base, Vaccinated=2, Dewormed=3, Sterilized=2)
        self.assertEqual(vf.care_status_sentence(none_yes, art), "")
        self.assertNotIn("care_status", [k for k, _ in vf.counterfactual_edits(none_yes, art)])
        vacc_only = dict(base, Vaccinated=1, Dewormed=2, Sterilized=2)
        self.assertEqual(vf.care_status_sentence(vacc_only, art), "Status: vaccinated.")
        all_yes_healthy = dict(base, Vaccinated=1, Dewormed=1, Sterilized=1, Health=1)
        sent = vf.care_status_sentence(all_yes_healthy, art)
        self.assertIn("healthy", sent)
        self.assertNotIn("healthy", vf.care_status_sentence(dict(all_yes_healthy, Health=2), art))
        already = dict(vacc_only, Description="Already vaccinated.")
        self.assertEqual(vf.care_status_sentence(already, art), "")
        rich = art["counterfactual_templates"]["rich_description"]
        cues = vf.care_cue_features(vf.normalize_text(rich))
        for cue in ("cue_personality", "cue_house_trained", "cue_vaccinated", "cue_sterilized", "cue_medical"):
            self.assertEqual(cues[cue], 0.0, cue)

    @unittest.skipUnless(NODE, "Node.js not installed")
    def test_i3_n3_n11_js_python_parity_on_edge_inputs(self) -> None:
        art = _load_committed()
        weird = [
            {"Type": " 1", "Age": "0x1A", "Fee": "1_000", "PhotoAmt": True, "Quantity": "1e400", "Description": 0},
            {"Type": "2", "Age": "nan", "Fee": "-5", "PhotoAmt": "3.0", "Vaccinated": "1", "Dewormed": 1.0,
             "Sterilized": "2", "Health": "1", "Description": "kucing comel"},
            {"Type": 1, "Age": "1E2", "Fee": "+50", "PhotoAmt": "", "Vaccinated": 1, "Health": 1,
             "Description": ["not", "a", "string"]},
        ]
        script = (
            "const fs=require('fs');const v2=require('./web/fur_good_v2.js');"
            "const p=JSON.parse(fs.readFileSync(0,'utf8'));"
            "console.log(JSON.stringify({s:p.rows.map(r=>v2.sanitizeRecord(r)),"
            "c:p.rows.map(r=>v2.careStatusSentence(r,p.art)),"
            "r:p.rows.map(r=>v2.scoreV2(r,p.art,true))}));"
        )
        out = _node_eval(script, {"rows": weird, "art": art})
        for row, js_s, js_c, js_r in zip(weird, out["s"], out["c"], out["r"]):
            self.assertEqual(vf.sanitize_record(row), js_s)
            self.assertEqual(vf.care_status_sentence(row, art), js_c)
            py = vf.score_v2(row, art)
            self.assertLess(abs(py["urgency_probability"] - js_r["urgency_probability"]), 1e-12)
            self.assertEqual([t["key"] for t in py["counterfactual_tips"]], [t["key"] for t in js_r["counterfactual_tips"]])
            self.assertEqual(py["is_synthetic"], js_r["is_synthetic"])
        fake = dict(art, data_source="synthetic_fixture", is_synthetic=False)
        self.assertTrue(vf.score_v2(weird[1], fake, False)["is_synthetic"])

    def test_n5_inner_splits_reraises_leakage_error(self) -> None:
        original = vt.outer_splits

        def boom(*_a, **_k):
            raise mp.LeakageError("overlap")

        vt.outer_splits = boom
        try:
            with self.assertRaises(mp.LeakageError):
                vt.inner_splits(list(range(20)), [0, 1] * 10, [str(i) for i in range(20)], "group")
        finally:
            vt.outer_splits = original

    @unittest.skipUnless(vt.ML_STACK_AVAILABLE, "numpy/scipy/scikit-learn not installed")
    def test_n6_real_mode_requires_rescuer_and_hard_floor(self) -> None:
        rows = mp.generate_synthetic_dataset(n_samples=60, seed=3)
        bad = [dict(r) for r in rows]
        bad[5]["RescuerID"] = ""
        with self.assertRaises(mp.SchemaValidationError):
            vt.PreparedData(bad, strict_privacy=True)
        data = vt.PreparedData(rows, strict_privacy=True)
        keep = sorted(set(data.groups))[:10]  # 10 rescuers < the 25-rescuer hard floor
        idx = [i for i, g in enumerate(data.groups) if g in keep]
        docs = [dict(data.docs[i], zzcommon=1) for i in idx]  # term used by every rescuer in the slice
        labels = [data.labels[i] for i in idx]
        groups = [data.groups[i] for i in idx]
        strict = data.text_model().fit(docs, labels, groups)
        lax = vt.TfidfTextModel().fit(docs, labels, groups)
        self.assertEqual(len(set(groups)), 10)
        self.assertNotIn("zzcommon", strict.vocab)
        self.assertIn("zzcommon", lax.vocab)  # lax floor = min(25, n_groups // 4) = 2
        self.assertEqual(strict.min_rescuers, 25)
        self.assertTrue(strict.strict_privacy)
        self.assertFalse(lax.strict_privacy)


@unittest.skipUnless(NODE, "Node.js not installed")
class TestPhotoTrainedShippedBundle(unittest.TestCase):
    """Shipped bundle trained on real historical photos (public Kaggle Notebook Version 2)."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.art = _load_committed()
        if not cls.art["image_features_trained"]:  # pragma: no cover - guards a future untrained re-export
            raise unittest.SkipTest("shipped bundle is not photo-trained")
        # The DOM harness loads this bundle both via fetch() and via the file:// fallback.
        cls._tmp = tempfile.TemporaryDirectory()
        cls.fallback = Path(cls._tmp.name) / "fallback_bundle.js"
        cost = json.loads((WEB_DIR / "data" / "cost_summary.json").read_text(encoding="utf-8"))
        ew.write_fallback_bundle(cls.art, cost, cls.fallback)

    @classmethod
    def tearDownClass(cls) -> None:
        cls._tmp.cleanup()

    def test_shipped_bundle_audit(self) -> None:
        art = self.art
        schema = str(art["schema_version"])
        self.assertIn(schema, ("2.0", "3.0"))
        self.assertFalse(art["is_synthetic"])
        self.assertEqual(art["data_source"], "kaggle_historical_csv")
        self.assertTrue(art["local_train_images_present"])
        self.assertEqual(art["gbdt"]["n_trees"], len(art["gbdt"]["trees"]))
        self.assertGreaterEqual(art["blend"]["w_linear"], 0.25)

        def depth(tree, i=0):
            node = tree[i]
            return 0 if not isinstance(node, list) else 1 + max(depth(tree, node[2]), depth(tree, node[3]))

        self.assertLessEqual(max(depth(t) for t in art["gbdt"]["trees"]), 3)
        meds = art["image_medians"]
        self.assertEqual(set(meds), set(vf.IMAGE_METRIC_KEYS))
        self.assertTrue(all(isinstance(v, float) and 0.0 <= v <= 1.0 for v in meds.values()))
        stage_key = art["deployable_stage"] if schema.startswith("3") else "full_image"
        abl = art["metadata"]["ablation"][stage_key]
        self.assertGreater(abl["group"]["roc_auc"], art["metadata"]["ablation"]["v1_baseline"]["group"]["roc_auc"])
        pii = re.compile(r"@|https?://|www\.|\d{7,}|\b[0-9a-fA-F]{32}\b")
        for term in art["text_model"]["vocab"]:
            self.assertIsNone(pii.search(str(term[0] if isinstance(term, list) else term)))

    def test_upload_updates_estimate_exactly_and_never_edits_photo_count(self) -> None:
        metrics = _harness_photo_metrics()
        pct = lambda p: f"{p * 100:.1f}%"  # noqa: E731
        for photos in ("0", "3"):
            rec = dict(HARNESS_RECORD, PhotoAmt=int(photos))
            p_before = vf.score_v2(rec, self.art, False)["urgency_probability"]
            p_after = vf.score_v2(dict(rec, image_quality=metrics), self.art, False)["urgency_probability"]
            if photos == "0":
                # I1: Photo Count 0 ignores uploaded metrics (all PhotoAmt == 0 training rows had no photo).
                self.assertEqual(p_before, p_after)
            else:
                self.assertNotEqual(pct(p_before), pct(p_after))
            p_count1 = vf.score_v2(dict(rec, PhotoAmt=1, image_quality=metrics), self.art, False)["urgency_probability"]
            for mode in ("ok", "fail"):
                out = _run_dom_harness(mode, str(V3_COVER_FIXTURE), str(self.fallback), photos=photos,
                                       photos_after="1" if photos == "0" else "")
                key = (mode, photos)
                self.assertEqual(out["photosBefore"], photos, key)
                self.assertEqual(out["photosAfter"], photos, key)
                self.assertEqual(out["before"], pct(p_before), key)
                self.assertEqual(out["after"], pct(p_after), key)
                if photos == "0":
                    self.assertIn(
                        "Photo quality meters updated; set Photo Count >= 1 to score this photo with the "
                        "photo-trained model.",
                        out["status"],
                    )
                    self.assertNotIn("->", out["status"])
                    # Setting Photo Count >= 1 immediately scores the already-uploaded photo.
                    self.assertEqual(out["afterCountChange"], pct(p_count1), key)
                    self.assertNotEqual(out["afterCountChange"], out["after"], key)
                else:
                    self.assertIn(f"{pct(p_before)} -> {pct(p_after)}", out["status"])
                    self.assertIsNone(out["afterCountChange"])
                self.assertEqual(out["meters"], 6, key)
                self.assertTrue(out["advisoryHidden"], key)
                self.assertFalse(out["trainedNoteHidden"], key)
                self.assertIn("Photo ML: trained", out["scoreMeta"])
                self.assertIn("no Platt", out["scoreMeta"])
                self.assertEqual(out["injectedScripts"], ["data/fallback_bundle.js"] if mode == "fail" else [], key)

    def test_photo_count_zero_ignores_upload_python_js(self) -> None:
        art = self.art
        rows = [dict(HARNESS_RECORD, PhotoAmt=v, image_quality=_harness_photo_metrics()) for v in (0, "0", -1, None, "", 1)]
        for r in rows[:5]:
            feats = vf.image_feature_values(r, art["image_medians"])
            self.assertEqual(feats["img_present"], 0.0)
            self.assertTrue(all(v == 0.0 for v in feats.values()))
        js = _node_eval(
            "const fs=require('fs');const v2=require('./web/fur_good_v2.js');"
            "const p=JSON.parse(fs.readFileSync(0,'utf8'));"
            "console.log(JSON.stringify(p.rows.map(r=>[v2.imageFeatureValues(r,p.art.image_medians),"
            "v2.scoreV2(r,p.art,false).urgency_probability])));",
            {"rows": rows, "art": art},
        )
        for r, (js_feats, js_p) in zip(rows, js):
            self.assertEqual(vf.image_feature_values(r, art["image_medians"]), js_feats)
            self.assertLess(abs(vf.score_v2(r, art, False)["urgency_probability"] - js_p), 1e-12)
        self.assertEqual(js[5][0]["img_present"], 1.0)

    def test_n3_healthy_clause_has_no_vet_claim_python_js(self) -> None:
        art = self.art
        rec = dict(HARNESS_RECORD, Vaccinated=1, Dewormed=1, Sterilized=1, Health=1, Description="Cute dog.")
        py = vf.care_status_sentence(rec, art)
        js = _node_eval(
            "const fs=require('fs');const v2=require('./web/fur_good_v2.js');"
            "const p=JSON.parse(fs.readFileSync(0,'utf8'));"
            "console.log(JSON.stringify(v2.careStatusSentence(p.rec,p.art)));",
            {"rec": rec, "art": art},
        )
        self.assertEqual(py, js)
        self.assertEqual(py, "Status: vaccinated, dewormed, spayed/neutered, healthy.")
        self.assertNotIn("vet", py)
        self.assertEqual(vt.COUNTERFACTUAL_TEMPLATES["care_clauses"]["healthy"], "healthy")

    def test_trained_note_text_matches_shipped_provenance(self) -> None:
        html = (WEB_DIR / "index.html").read_text(encoding="utf-8")
        self.assertIn('id="img-trained-note"', html)
        self.assertIn("14,652 of 14,993", html)
        self.assertEqual(self.art["metadata"]["n_samples"], 14993)

    def test_cv_report_renders_for_photo_trained_and_untrained_bundles(self) -> None:
        if str(self.art["schema_version"]).startswith("3"):
            from src import v3_train as v3t

            trained = v3t.format_v3_report(self.art, len(V3_COVER_FIXTURE.read_bytes()), ["provenance line"])
            self.assertIn("- provenance line", trained)
            self.assertIn("`image_features_trained: true`", trained)
            self.assertIn("`vision_distill_enabled: true`", trained)
            self.assertIn("| + cover photo quality (`-1.jpg`, v2.1 photo features) | 0.7080 |", trained)
            self.assertIn(f"{len(V3_COVER_FIXTURE.read_bytes()):,} bytes", trained)
            shipped_v3_doc = (COMPETITION_DIR / "docs" / "v3_cv_report.md").read_text(encoding="utf-8")
            self.assertEqual(
                shipped_v3_doc.split("\n- `local_train_images_present")[1],
                trained.split("\n- `local_train_images_present")[1],
            )
            historical_v2_doc = (COMPETITION_DIR / "docs" / "v2_cv_report.md").read_text(encoding="utf-8")
            self.assertIn("| + real historical image-quality features | 0.7074 |", historical_v2_doc)
        else:
            trained = vt.format_cv_report(self.art, len(V3_COVER_FIXTURE.read_bytes()), ["provenance line"])
            self.assertIn("- provenance line", trained)
            self.assertIn("`image_features_trained: true`", trained)
            self.assertIn("v2 columns use the photo (`full_image`) stage.", trained)
            self.assertIn("| + real historical image-quality features | 0.7074 |", trained)
            self.assertIn(f"{len(V3_COVER_FIXTURE.read_bytes()):,} bytes", trained)
            shipped_doc = (COMPETITION_DIR / "docs" / "v2_cv_report.md").read_text(encoding="utf-8")
            self.assertEqual(shipped_doc.split("\n- `local_train_images_present")[1], trained.split("\n- `local_train_images_present")[1])
        untrained = vt.format_cv_report(json.loads(UNTRAINED_FIXTURE.read_text(encoding="utf-8")), 118983)
        self.assertIn("`image_features_trained: false`", untrained)
        self.assertIn("n/a (no local `train_images/`)", untrained)

    def test_i5_median_imputation_python_js_identical(self) -> None:
        art = self.art
        meds = art["image_medians"]
        rows = []
        for photos in (0, 1, 4):
            rows.append(dict(HARNESS_RECORD, PhotoAmt=photos))
            rows.append(dict(HARNESS_RECORD, PhotoAmt=photos, image_quality=dict(meds)))
            rows.append(dict(HARNESS_RECORD, PhotoAmt=photos, image_quality=_harness_photo_metrics()))
        js = _node_eval(
            "const fs=require('fs');const v2=require('./web/fur_good_v2.js');"
            "const p=JSON.parse(fs.readFileSync(0,'utf8'));"
            "console.log(JSON.stringify(p.rows.map(r=>v2.scoreV2(r,p.art,false).urgency_probability)));",
            {"rows": rows, "art": art},
        )
        py = [vf.score_v2(r, art, False)["urgency_probability"] for r in rows]
        self.assertLess(max(abs(a - b) for a, b in zip(py, js)), 1e-12)
        # PhotoAmt > 0 without upload == explicit training medians; PhotoAmt == 0 -> img_present 0.
        self.assertEqual(py[3], py[4])
        self.assertEqual(py[6], py[7])
        # I1: PhotoAmt == 0 ignores medians AND uploaded metrics.
        self.assertEqual(py[0], py[1])
        self.assertEqual(py[0], py[2])
        self.assertNotEqual(py[3], py[5])
        self.assertEqual(vf.image_feature_values(rows[2], meds)["img_present"], 0.0)


class TestNotebookSourceSync(unittest.TestCase):
    """The standalone notebook embeds src/ modules; they must match the repo byte for byte."""

    def test_embedded_src_matches_repo(self) -> None:
        import ast
        import base64
        import zlib

        nb = json.loads((COMPETITION_DIR / "notebooks" / "petfinder_ai_fur_good_pipeline.ipynb").read_text(encoding="utf-8"))
        embedded = None
        for cell in nb["cells"]:
            if cell["cell_type"] != "code":
                continue
            tree = ast.parse("".join(cell["source"]))
            for node in tree.body:
                if isinstance(node, ast.Assign) and any(getattr(t, "id", "") == "EMBEDDED_SRC_B64" for t in node.targets):
                    embedded = ast.literal_eval(node.value)
        self.assertIsNotNone(embedded)
        for name in (
            "model_pipeline.py", "v2_train.py", "v2_features.py", "image_quality.py", "export_weights.py",
            "v3_features.py", "v3_train.py", "vision_distill.py",
        ):
            self.assertIn(name, embedded)
        for name, blob in embedded.items():
            self.assertEqual(zlib.decompress(base64.b64decode(blob)), (COMPETITION_DIR / "src" / name).read_bytes(), name)


class TestGoldenImagePipeline(unittest.TestCase):
    """I4: deterministic area downsample + metrics, Python vs JS, plus EXIF handling."""

    @staticmethod
    def _procedural(w: int, h: int) -> list:
        buf = []
        for y in range(h):
            for x in range(w):
                r = (x * 7 + y * 3) % 256
                g = (x * x + 2 * y) % 256
                b = 255 - ((x // 9 + y // 7) % 2) * 200
                buf += [r, g, b]
        return buf

    def test_golden_values_and_no_saturation(self) -> None:
        full = self._procedural(300, 200)
        small, tw, th = iq.area_downsample_rgb(full, 300, 200)
        self.assertEqual((tw, th), (64, 43))
        m = iq.compute_quality_from_rgb(small, tw, th, 300, 200)
        golden = GOLDEN_METRICS
        for k, v in golden.items():
            self.assertAlmostEqual(m[k], v, places=9, msg=k)
        self.assertLess(m["img_sharpness"], 1.0)
        self.assertLess(m["img_edge_density"], 1.0)
        noise_rng = random.Random(1)
        noise = [noise_rng.randint(0, 255) for _ in range(64 * 64 * 3)]
        mn = iq.compute_quality_from_rgb(noise, 64, 64, 640, 640)
        self.assertLess(mn["img_sharpness"], 1.0)
        self.assertLess(mn["img_edge_density"], 1.0)

    @unittest.skipUnless(NODE, "Node.js not installed")
    def test_python_vs_js_downsample_and_metrics(self) -> None:
        cases = [(300, 200), (64, 64), (65, 129), (1000, 37), (13, 9)]
        payload = [{"rgb": self._procedural(w, h), "w": w, "h": h} for w, h in cases]
        js = _node_eval(
            "const fs=require('fs');const v2=require('./web/fur_good_v2.js');"
            "const p=JSON.parse(fs.readFileSync(0,'utf8'));"
            "console.log(JSON.stringify(p.map(c=>{const s=v2.areaDownsampleRgb(Uint8Array.from(c.rgb),c.w,c.h,64);"
            "return {rgb:Array.from(s.rgb),w:s.width,h:s.height,m:v2.computeImageQuality(s.rgb,s.width,s.height,c.w,c.h)};})));",
            payload,
        )
        for c, j in zip(payload, js):
            small, tw, th = iq.area_downsample_rgb(c["rgb"], c["w"], c["h"])
            self.assertEqual((tw, th), (j["w"], j["h"]))
            self.assertEqual(list(small), j["rgb"])
            m = iq.compute_quality_from_rgb(small, tw, th, c["w"], c["h"])
            self.assertLess(max(abs(m[k] - j["m"][k]) for k in m), 1e-6)

    @unittest.skipUnless(PIL_AVAILABLE, "Pillow not installed")
    def test_exif_orientation_applied(self) -> None:
        from PIL import Image  # type: ignore

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "rotated.jpg"
            img = Image.new("RGB", (80, 40), (200, 30, 30))
            exif = Image.Exif()
            exif[0x0112] = 6  # rotate 90 CW on display
            img.save(path, exif=exif.tobytes(), quality=95)
            _, tw, th, ow, oh = iq.load_downsampled_rgb(path)
            self.assertEqual((ow, oh), (40, 80))
            self.assertEqual((tw, th), (32, 64))  # portrait after transpose, longest side 64


@unittest.skipUnless(vt.ML_STACK_AVAILABLE and PIL_AVAILABLE, "needs numpy/scipy/sklearn and Pillow")
class TestImageImputationAndTreeCount(unittest.TestCase):
    """I5: median imputation when PhotoAmt > 0 without an upload; independent image n_trees."""

    @classmethod
    def setUpClass(cls) -> None:
        rows = _strip_img_cols(mp.generate_synthetic_dataset(n_samples=160, seed=12))
        with tempfile.TemporaryDirectory() as tmp:
            images_dir = Path(tmp) / "train_images"
            _make_fake_photos(rows, images_dir)
            cls.out = vt.run_v2(rows, is_synthetic=True, images_dir=images_dir, log=lambda *_: None)
        cls.rows = rows

    def test_missing_upload_imputes_training_medians(self) -> None:
        art = self.out["artifact"]
        meds = art["image_medians"]
        self.assertEqual(set(meds), set(vf.IMAGE_METRIC_KEYS))
        row = dict(self.rows[1], PhotoAmt=3)
        row.pop("image_quality", None)
        p_missing = vf.score_v2(row, art, False)["urgency_probability"]
        p_median = vf.score_v2(dict(row, image_quality=dict(meds)), art, False)["urgency_probability"]
        self.assertEqual(p_missing, p_median)
        feats = vf.image_feature_values(dict(row, PhotoAmt=0), meds)
        self.assertEqual(feats["img_present"], 0.0)

    def test_image_model_tree_count_is_its_own(self) -> None:
        art = self.out["artifact"]
        meta = art["metadata"]
        import statistics

        self.assertEqual(len(meta["cv_tree_counts_image"]["group"]), 5)
        self.assertEqual(art["gbdt"]["n_trees"], int(statistics.median(meta["cv_tree_counts_image"]["group"])))


class TestWebShell(unittest.TestCase):
    def test_index_loads_v2_engine_locally_with_strict_csp(self) -> None:
        html = (WEB_DIR / "index.html").read_text(encoding="utf-8")
        self.assertIn('<script src="fur_good_v2.js"></script>', html)
        self.assertLess(html.index('src="app.js"'), html.index('src="fur_good_v2.js"'))
        self.assertIn("connect-src 'self'", html)
        self.assertIn('id="synthetic-banner" class="banner banner-warning"', html)
        self.assertNotRegex(html, r"<script[^>]+src=\"https?:")
        for js_name in ("app.js", "fur_good_v2.js", "fur_good_v3.js"):
            js = (WEB_DIR / js_name).read_text(encoding="utf-8")
            self.assertNotRegex(js, r"https?://(?!spam-bot\.invalid)")
            self.assertNotIn("XMLHttpRequest", js)

    @unittest.skipUnless(NODE, "Node.js not installed")
    def test_node_check_all_js(self) -> None:
        for js in (WEB_DIR / "app.js", WEB_DIR / "fur_good_v2.js", WEB_DIR / "fur_good_v3.js", WEB_DIR / "data" / "fallback_bundle.js"):
            subprocess.run([NODE, "--check", str(js)], check=True)


if __name__ == "__main__":
    unittest.main()
