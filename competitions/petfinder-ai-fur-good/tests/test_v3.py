"""v3 tests: multi-photo album gate, text families, cover recommender, rewrite coach,
Python-vs-JS parity (<= 1e-12), nested text-family gate, vision-teacher leakage,
soft-label distillation, offline/CPU fail-safe and the standalone notebook.

Stdlib tests run under any `python3` (Node.js for parity). Training tests need
numpy/scipy/scikit-learn (+ Pillow) and run with the repo `.venv/bin/python`.
Every model in this file is trained on SYNTHETIC fixtures or MOCK embeddings
and is never a real-image or GPU result.
"""

from __future__ import annotations

import json
import os
import random
import re
import shutil
import socket
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Optional

COMPETITION_DIR = Path(__file__).resolve().parent.parent
if str(COMPETITION_DIR) not in sys.path:
    sys.path.insert(0, str(COMPETITION_DIR))

from src import export_weights as ew  # noqa: E402
from src import image_quality as iq  # noqa: E402
from src import model_pipeline as mp  # noqa: E402
from src import v2_features as vf  # noqa: E402
from src import v3_features as v3f  # noqa: E402
from src import v3_train as v3t  # noqa: E402
from src import vision_distill as vd  # noqa: E402

try:
    import PIL  # noqa: F401  # type: ignore

    PIL_AVAILABLE = True
except ImportError:  # pragma: no cover
    PIL_AVAILABLE = False

NODE = shutil.which("node")
WEB_DIR = COMPETITION_DIR / "web"
FIXTURES = COMPETITION_DIR / "tests" / "fixtures"
# web/data now ships the promoted v4_student bundle (audited in test_v4.py). The real
# v3_cover bundle shipped until that promotion, byte-identical to
# `main`; every v3 engine / model-card regression below keeps auditing it unchanged.
V3_COVER = FIXTURES / "v3_cover_deployed_model_weights.json"
UNTRAINED_V2 = FIXTURES / "v2_untrained_model_weights.json"
V3_ALBUM_FIXTURE = FIXTURES / "v3_synthetic_album_model_weights.json"
V3_CSV_FIXTURE = FIXTURES / "v3_csv_only_model_weights.json"
FORBIDDEN_PATH_PATTERN = re.compile("|".join(re.escape(m) for m in ew.FORBIDDEN_PATH_MARKERS))
PARITY_TOL = 1e-12

DESCRIPTIONS = [
    "ADOPT中文 疫苗 已绝育 很亲人",
    "healthy狗狗很可爱",
    "short 🐶🐶🐶🐶🐶 😺",
    "adoptá Ã‰lan café crème",
    "  Kucing comel sihat dan manja, sudah divaksin & ubat cacing, sila hubungi saya! 🐱\u00A0",
    "",
    "VACCINATED. Dewormed!! Spayed; toilet-trained; WhatsApp me. constructor __proto__ toString",
    "Anjing jantan aktif, sudah mandul. Very friendly with kids.\nCall 0123.",
    "\u3000全角空格 猫砂 定点\t",
    "Found as a stray 3 months ago, FIV+ but healthy. Good with other cats and kids!!!! Fee RM50 incl. deposit?",
    "流浪猫 3个月 很乖 和其他猫相处好 小孩 胆小",
    "Owner moving overseas, no time. Leash trained, knows commands, eats kibble twice a day.\n\nPlease adopt",
    "soooo cute 😍😍 a a a a",
]


def _metrics(rng: random.Random) -> dict:
    return {k: rng.random() for k in iq.METRIC_KEYS}


def parity_records() -> list:
    """ASCII / CJK / Malay / emoji descriptions x PhotoAmt 0 / single / multi / invalid photo inputs."""
    rng = random.Random(17)
    rows = []
    for i, d in enumerate(DESCRIPTIONS):
        base = {
            "Type": 1 + i % 2, "Age": [2, 5, 14, 40, 96][i % 5], "Breed1": 307 if i % 3 else 265, "Breed2": 0,
            "Gender": 1 + i % 3, "MaturitySize": 1 + i % 4, "FurLength": 1 + i % 3, "Color1": 1, "Color2": 2 * (i % 2),
            "Color3": 0, "Vaccinated": 1 + i % 3, "Dewormed": 1 + (i + 1) % 3, "Sterilized": 1 + (i + 2) % 3,
            "Health": 1 + i % 2, "Quantity": 1 + i % 2, "Fee": [0, 50, 150][i % 3], "VideoAmt": i % 2, "Description": d,
        }
        rows.append(dict(base, PhotoAmt=0, photo_album=[_metrics(rng) for _ in range(3)]))  # PhotoAmt 0 gate
        rows.append(dict(base, PhotoAmt="0", image_quality=_metrics(rng)))
        rows.append(dict(base, PhotoAmt=1, photo_album=[_metrics(rng)]))  # single photo
        rows.append(dict(base, PhotoAmt=4, photo_album=[_metrics(rng) for _ in range(4)]))  # multi photo
        rows.append(dict(base, PhotoAmt=7, photo_album=[_metrics(rng) for _ in range(7)]))  # capped at 5
        rows.append(dict(base, PhotoAmt=2))  # count > 0, no upload -> training medians
        rows.append(dict(base, PhotoAmt=3, photo_album=[None, {"img_sharpness": "x"}, _metrics(rng), "bad"]))
    rows.append({"Type": " 1", "Age": "0x1A", "Fee": "1_000", "PhotoAmt": True, "Description": 0, "photo_album": "no"})
    rows.append({"Type": "2", "Age": "nan", "PhotoAmt": "3.0", "Vaccinated": "1", "Health": "1", "Description": ["x"]})
    return rows


JS_SCORE = (
    "const fs=require('fs');const v3=require('./web/fur_good_v3.js');"
    "const p=JSON.parse(fs.readFileSync(0,'utf8'));"
    "console.log(JSON.stringify({s:p.rows.map(r=>v3.scoreV3(r,p.art,true)),"
    "f:p.descs.map(d=>v3.textFamilyFeatures(d)),"
    "a:p.rows.map(r=>v3.albumFeatureValues(v3.validAlbum(r).length?Object.assign({},r,{image_quality:v3.validAlbum(r)[0]}):r,p.art.album_medians||null)),"
    "l:p.descs.map(d=>v3.detectLanguage(require('./web/fur_good_v2.js').normalizeText(d)))}));"
)


def _node(script: str, payload) -> dict:
    proc = subprocess.run(
        [NODE, "-e", script], input=json.dumps(payload), text=True, capture_output=True, check=True, cwd=str(COMPETITION_DIR)
    )
    return json.loads(proc.stdout)


def score_parity(test: unittest.TestCase, art: dict, rows=None) -> float:
    """Asserts Python == JS for scores, tips, rewrites, cover recommendations; returns max |diff|."""
    rows = rows if rows is not None else parity_records()
    out = _node(JS_SCORE, {"rows": rows, "art": art, "descs": DESCRIPTIONS})
    test.assertEqual(out["f"], [v3f.text_family_features(d) for d in DESCRIPTIONS])
    test.assertEqual(out["l"], [v3f.detect_language(vf.normalize_text(d)) for d in DESCRIPTIONS])
    max_diff = 0.0
    for row, js, js_alb in zip(rows, out["s"], out["a"]):
        py = v3f.score_v3(row, art)
        for k in ("urgency_probability", "text_logit", "z_linear", "z_gbdt", "z_calibrated"):
            max_diff = max(max_diff, abs(py[k] - js[k]))
        test.assertEqual(py["urgency_tier"], js["urgency_tier"])
        test.assertEqual(py["album_features_trained"], js["album_features_trained"])
        test.assertEqual([t["key"] for t in py["counterfactual_tips"]], [t["key"] for t in js["counterfactual_tips"]])
        for a, b in zip(py["counterfactual_tips"], js["counterfactual_tips"]):
            max_diff = max(max_diff, abs(a["delta"] - b["delta"]))
        test.assertEqual(
            [(t["key"], t["lang"], t["text"]) for t in py["rewrite_suggestions"]],
            [(t["key"], t["lang"], t["text"]) for t in js["rewrite_suggestions"]],
        )
        for a, b in zip(py["rewrite_suggestions"], js["rewrite_suggestions"]):
            max_diff = max(max_diff, abs(a["delta"] - b["delta"]), abs(a["new_probability"] - b["new_probability"]))
        ca, cb = py["cover_recommendation"], js["cover_recommendation"]
        test.assertEqual(ca is None, cb is None)
        if ca is not None:
            test.assertEqual((ca["best_index"], ca["scoring_active"]), (cb["best_index"], cb["scoring_active"]))
            max_diff = max(max_diff, abs(ca["quality_lift"] - cb["quality_lift"]))
            for x, y in zip(ca["candidates"], cb["candidates"]):
                max_diff = max(max_diff, abs(x["quality"] - y["quality"]))
                test.assertEqual(x["probability"] is None, y["probability"] is None)
                if x["probability"] is not None:
                    max_diff = max(max_diff, abs(x["probability"] - y["probability"]))
        rec = v3f.normalize_photo_inputs(row) if isinstance(row, dict) else row
        py_alb = v3f.album_feature_values(vf.sanitize_record(rec), art.get("album_medians"))
        max_diff = max(max_diff, max(abs(py_alb[k] - js_alb[k]) for k in v3f.ALBUM_FEATURE_NAMES))
    test.assertLessEqual(max_diff, PARITY_TOL)
    return max_diff


# ---------------------------------------------------------------------------
# Stdlib: album aggregation and the Photo Count 0 gate
# ---------------------------------------------------------------------------


class TestAlbumAggregation(unittest.TestCase):
    def test_single_and_multi_photo_values(self) -> None:
        rng = random.Random(3)
        m1 = _metrics(rng)
        one = iq.album_aggregate([m1])
        self.assertEqual(one["alb_cover_gap"], 0.0)
        self.assertEqual(one["alb_aspect_consistency"], 1.0)
        self.assertEqual(one["alb_sharpness_max"], one["alb_sharpness_mean"])
        self.assertEqual(one["alb_quality_max"], iq.quality_composite(m1))
        photos = [dict(m1, img_sharpness=0.2, img_aspect_balance=0.5), dict(m1, img_sharpness=0.8, img_aspect_balance=0.9)]
        agg = iq.album_aggregate(photos)
        self.assertAlmostEqual(agg["alb_sharpness_max"], 0.8)
        self.assertAlmostEqual(agg["alb_sharpness_mean"], 0.5)
        self.assertAlmostEqual(agg["alb_aspect_consistency"], 0.6)
        self.assertGreater(agg["alb_cover_gap"], 0.0)  # the sharper second photo beats the cover
        self.assertIsNone(iq.album_aggregate([]))
        many = [_metrics(rng) for _ in range(8)]
        self.assertEqual(iq.album_aggregate(many), iq.album_aggregate(many[:5]))  # capped at 5
        self.assertEqual(tuple(iq.album_aggregate(many)), iq.ALBUM_FEATURE_NAMES)

    def test_photo_count_zero_gate_and_imputation(self) -> None:
        rng = random.Random(4)
        album = [_metrics(rng) for _ in range(3)]
        meds = {k: 0.5 for k in v3f.ALBUM_FEATURE_NAMES}
        for photo in (0, "0", -1, None, "", "abc"):
            feats = v3f.album_feature_values({"PhotoAmt": photo, "photo_album": album}, meds)
            self.assertTrue(all(v == 0.0 for v in feats.values()), photo)
        self.assertEqual(v3f.album_feature_values({"PhotoAmt": 2}, meds), meds)
        self.assertTrue(all(v == 0.0 for v in v3f.album_feature_values({"PhotoAmt": 2}, None).values()))
        self.assertEqual(v3f.album_feature_values({"PhotoAmt": 3, "photo_album": album}, meds), iq.album_aggregate(album))
        cover_only = v3f.album_feature_values({"PhotoAmt": 3, "image_quality": album[1]}, meds)
        self.assertEqual(cover_only, iq.album_aggregate([album[1]]))
        bad = v3f.album_feature_values({"PhotoAmt": 3, "photo_album": [None, {"img_sharpness": 1}, album[2]]}, meds)
        self.assertEqual(bad, iq.album_aggregate([album[2]]))

    def test_first_album_photo_is_the_cover(self) -> None:
        rng = random.Random(5)
        album = [_metrics(rng) for _ in range(2)]
        rec = v3f.normalize_photo_inputs({"PhotoAmt": 2, "image_quality": album[1], "photo_album": album})
        self.assertEqual(rec["image_quality"], album[0])

    @unittest.skipUnless(PIL_AVAILABLE, "Pillow not installed")
    def test_dataset_album_extraction_reads_minus1_to_minus5(self) -> None:
        from PIL import Image  # type: ignore

        rows = [{"PetID": "aa"}, {"PetID": "bb"}, {"PetID": ""}]
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            for k in (1, 3, 6):
                Image.new("RGB", (80, 60), (40 * k, 90, 200)).save(d / f"aa-{k}.jpg")
            Image.new("RGB", (64, 64), (10, 200, 30)).save(d / "bb-2.jpg")
            (d / "bb-4.jpg").write_bytes(b"not a jpeg")
            out, stats = iq.extract_dataset_album_quality(rows, d)
        self.assertEqual([p is not None for p in out[0]], [True, False, True, False, False])  # -6 ignored (cap 5)
        self.assertEqual([p is not None for p in out[1]], [False, True, False, False, False])
        self.assertEqual(out[2], [None] * 5)
        self.assertEqual(stats, {"rows_with_any_photo": 2, "photos_loaded": 3, "photos_failed": 1, "covers_loaded": 1})


# ---------------------------------------------------------------------------
# Stdlib: text families, scoring compatibility, coach and recommender
# ---------------------------------------------------------------------------


class TestTextFamiliesAndScoring(unittest.TestCase):
    def test_multilingual_family_cues(self) -> None:
        en = v3f.text_family_features("Found as a stray. Good with other cats and kids! FIV+ but fine. Fee RM50?")
        for k in ("rd_rescue_story", "rd_pet_friendly", "rd_child_friendly", "rd_medical_need", "rd_adoption_terms"):
            self.assertEqual(en[k], 1.0, k)
        self.assertEqual(en["st_has_question"], 1.0)
        self.assertEqual(en["lg_cjk_present"], 0.0)
        ms = v3f.text_family_features("Kucing ini dibuang, sangat manja dan mesra dengan budak")
        for k in ("rd_rescue_story", "rd_pet_friendly", "rd_child_friendly"):
            self.assertEqual(ms[k], 1.0, k)
        self.assertGreater(ms["lg_malay_density"], 0.3)
        zh = v3f.text_family_features("流浪猫 3个月 和其他猫相处好 小孩 胆小")
        for k in ("rd_rescue_story", "rd_pet_friendly", "rd_child_friendly", "rd_shy_or_fierce", "rd_age_detail"):
            self.assertEqual(zh[k], 1.0, k)
        self.assertEqual(zh["lg_mixed_script"], 1.0)
        self.assertEqual(v3f.text_family_features("five cats")["rd_medical_need"], 0.0)  # " fiv " is word-bounded
        empty = v3f.text_family_features("")
        self.assertEqual(set(empty), set(v3f.ALL_TEXT_FAMILY_NAMES))
        self.assertTrue(all(v == 0.0 for v in empty.values()))

    def test_feature_names_are_leak_free_and_ordered(self) -> None:
        names = v3f.feature_names_v3(["lang", "readiness"], image_trained=True, album_trained=True)
        mp.AntiLeakageGuard.assert_no_leakage(names)
        self.assertEqual(names[: len(vf.feature_names_for("full", True))], vf.feature_names_for("full", True))
        tail = names[len(vf.feature_names_for("full", True)):]
        self.assertEqual(tail, v3f.READINESS_FEATURE_NAMES + v3f.LANG_FEATURE_NAMES + v3f.ALBUM_FEATURE_NAMES)
        for n in names:
            self.assertNotIn(n.lower(), ("petid", "rescuerid", "name", "adoptionspeed"))

    def test_v3_engine_scores_v2_bundles_exactly(self) -> None:
        for path in (V3_COVER, UNTRAINED_V2):
            art = json.loads(path.read_text(encoding="utf-8"))
            for row in parity_records():
                if "photo_album" in row:
                    continue
                self.assertEqual(v3f.score_components(row, art)["probability"], vf.score_components(row, art)["probability"])
                self.assertEqual(
                    [t["key"] for t in v3f.counterfactual_tips(row, art)], [t["key"] for t in vf.counterfactual_tips(row, art)]
                )

    def test_rewrite_coach_language_truthfulness_and_exact_deltas(self) -> None:
        art = json.loads(V3_COVER.read_text(encoding="utf-8"))
        self.assertEqual(v3f.detect_language(vf.normalize_text("Kucing comel dan manja")), "ms")
        self.assertEqual(v3f.detect_language(vf.normalize_text("很亲人的小猫 cat")), "zh")
        self.assertEqual(v3f.detect_language(vf.normalize_text("Friendly dog")), "en")
        rec = {"Type": 2, "Age": 3, "PhotoAmt": 2, "Vaccinated": 1, "Dewormed": 2, "Sterilized": 1, "Health": 1,
               "Description": "Kucing comel dan manja"}
        self.assertEqual(v3f.localized_care_sentence(rec, "ms", art), "Status: sudah divaksin, sudah dimandulkan, sihat.")
        self.assertEqual(v3f.localized_care_sentence(rec, "zh", art), "状态：已接种疫苗、已绝育、健康。")
        self.assertEqual(v3f.localized_care_sentence(dict(rec, Health=2), "en", art), "Status: vaccinated, spayed/neutered.")
        self.assertEqual(v3f.localized_care_sentence(dict(rec, Vaccinated=2, Sterilized=3), "en", art), "")
        tpl = v3f.REWRITE_TEMPLATES
        for lang in ("en", "ms", "zh"):
            full = dict(rec, Vaccinated=1, Dewormed=1, Sterilized=1)
            cues = vf.care_cue_features(vf.normalize_text(v3f.localized_care_sentence(full, lang, art)))
            for cue in ("cue_vaccinated", "cue_dewormed", "cue_sterilized"):
                self.assertEqual(cues[cue], 1.0, (lang, cue))
            self.assertEqual(vf.care_cue_features(vf.normalize_text(tpl["adoption_steps"][lang]))["cue_contact"], 1.0, lang)
            rich = vf.care_cue_features(vf.normalize_text(tpl["rich_details"][lang]))
            for cue in ("cue_personality", "cue_house_trained", "cue_vaccinated", "cue_sterilized", "cue_medical"):
                self.assertEqual(rich[cue], 0.0, (lang, cue))  # neutral filler claims no trait
        self.assertEqual(tpl["rich_details"]["en"], v3t.vt.COUNTERFACTUAL_TEMPLATES["rich_description"])
        base = v3f.probability(rec, art)
        for sug in v3f.rewrite_suggestions(rec, art):
            edited = dict(rec, Description=rec["Description"] + " " + sug["text"])
            self.assertEqual(sug["new_probability"], v3f.probability(edited, art))
            self.assertEqual(sug["delta"], sug["new_probability"] - base)
            self.assertLess(sug["delta"], -0.001)

    def test_cover_recommender_semantics(self) -> None:
        art = json.loads(V3_COVER.read_text(encoding="utf-8"))
        self.assertTrue(art["image_features_trained"])
        rng = random.Random(9)
        album = [_metrics(rng) for _ in range(4)]
        rec = {"Type": 1, "Age": 12, "PhotoAmt": 4, "Description": "Friendly dog.", "photo_album": album}
        reco = v3f.cover_photo_recommendation(rec, art)
        self.assertTrue(reco["scoring_active"])
        probs = [c["probability"] for c in reco["candidates"]]
        self.assertEqual(probs[reco["best_index"]], min(probs))
        self.assertEqual(probs[0], v3f.probability(rec, art))
        best = reco["best_index"]
        promoted = dict(rec, photo_album=[album[best]] + [m for j, m in enumerate(album) if j != best])
        self.assertEqual(v3f.probability(promoted, art), probs[best])
        self.assertEqual(reco["probability_delta"], probs[best] - probs[0])
        zero = v3f.cover_photo_recommendation(dict(rec, PhotoAmt=0), art)
        self.assertFalse(zero["scoring_active"])
        qual = [iq.quality_composite(m) for m in album]
        self.assertEqual(zero["best_index"], qual.index(max(qual)))
        self.assertTrue(all(c["probability"] is None for c in zero["candidates"]))
        p0 = v3f.probability(dict(rec, PhotoAmt=0), art)
        self.assertEqual(p0, v3f.probability({k: v for k, v in rec.items() if k != "photo_album"} | {"PhotoAmt": 0}, art))
        untrained = json.loads(UNTRAINED_V2.read_text(encoding="utf-8"))
        self.assertFalse(v3f.cover_photo_recommendation(rec, untrained)["scoring_active"])
        self.assertIsNone(v3f.cover_photo_recommendation({"PhotoAmt": 3}, art))


@unittest.skipUnless(NODE, "Node.js not installed")
class TestPythonVsJsV3Parity(unittest.TestCase):
    """max |Python - JS| <= 1e-12 on ASCII, CJK, Malay, emoji, PhotoAmt 0, single- and multi-photo inputs."""

    def test_shipped_v2_bundle(self) -> None:
        score_parity(self, json.loads(V3_COVER.read_text(encoding="utf-8")))

    def test_untrained_v2_bundle(self) -> None:
        score_parity(self, json.loads(UNTRAINED_V2.read_text(encoding="utf-8")))

    def test_v3_synthetic_album_bundle(self) -> None:
        art = json.loads(V3_ALBUM_FIXTURE.read_text(encoding="utf-8"))
        self.assertTrue(art["album_features_trained"])
        self.assertTrue(set(v3f.ALBUM_FEATURE_NAMES) <= set(art["feature_names"]))
        self.assertTrue(set(v3f.ALL_TEXT_FAMILY_NAMES) <= set(art["feature_names"]))
        score_parity(self, art)

    def test_v3_real_csv_bundle(self) -> None:
        score_parity(self, json.loads(V3_CSV_FIXTURE.read_text(encoding="utf-8")))

    def test_js_constants_match_python(self) -> None:
        out = _node(
            "const v3=require('./web/fur_good_v3.js');console.log(JSON.stringify({t:v3.REWRITE_TEMPLATES,"
            "l:v3.REWRITE_LABELS,a:v3.ALBUM_FEATURE_NAMES,m:v3.MAX_PHOTOS_PER_PET}));",
            {},
        )
        self.assertEqual(out["t"], json.loads(json.dumps(v3f.REWRITE_TEMPLATES)))
        self.assertEqual(out["l"], v3f.REWRITE_LABELS)
        self.assertEqual(tuple(out["a"]), iq.ALBUM_FEATURE_NAMES)
        self.assertEqual(out["m"], iq.MAX_PHOTOS_PER_PET)

    def test_dom_harness_album_coach_and_photo_count_gate(self) -> None:
        for photos in ("0", "3"):
            env = dict(os.environ, FG_PHOTOS=photos)
            env.pop("FG_PHOTOS_AFTER", None)
            out = json.loads(
                subprocess.run(
                    [NODE, str(COMPETITION_DIR / "tests" / "js" / "dom_harness.js"), str(WEB_DIR), "ok", ""],
                    capture_output=True, text=True, check=True, env=env,
                ).stdout
            )
            self.assertEqual(out["photosAfter"], photos)  # uploads never edit Photo Count
            self.assertGreaterEqual(out["albumItems"], 1)
            self.assertGreaterEqual(out["rewrites"], 1)
            self.assertIn("v3 engine", out["scoreMeta"])
            if photos == "0":
                self.assertEqual(out["before"], out["after"])
                self.assertIn("heuristic quality", out["coverReco"])
            else:
                self.assertIn("best cover for this model", out["coverReco"])


class TestV3WebShellAndArtifacts(unittest.TestCase):
    def test_index_loads_v3_after_v2_with_strict_csp(self) -> None:
        html = (WEB_DIR / "index.html").read_text(encoding="utf-8")
        self.assertLess(html.index('src="fur_good_v2.js"'), html.index('src="fur_good_v3.js"'))
        self.assertNotIn("unsafe-inline", html)
        self.assertNotRegex(html, r"\sstyle=")
        self.assertIn('id="local-photo-input" type="file" accept="image/*" multiple', html)
        for el in ('id="album-list"', 'id="cover-reco"', 'id="rewrite-list"'):
            self.assertIn(el, html)
        js = (WEB_DIR / "fur_good_v3.js").read_text(encoding="utf-8")
        self.assertNotRegex(js, r"https?://")
        self.assertNotIn("fetch(", js)
        self.assertNotIn("XMLHttpRequest", js)
        app = (WEB_DIR / "app.js").read_text(encoding="utf-8")
        self.assertNotIn(".innerHTML = sug", app)
        self.assertIn("quote.textContent = sug.text", app)

    @unittest.skipUnless(NODE, "Node.js not installed")
    def test_node_check_all_web_js(self) -> None:
        for js in sorted(WEB_DIR.rglob("*.js")):
            subprocess.run([NODE, "--check", str(js)], check=True)

    def test_shipped_bundle_unchanged_and_v3_fixtures_audited(self) -> None:
        shipped_raw = V3_COVER.read_bytes()
        shipped_text = shipped_raw.decode("utf-8")
        shipped = json.loads(shipped_text)
        self.assertEqual(shipped["schema_version"], "3.0")
        self.assertEqual(shipped["deployable_stage"], "v3_cover")
        self.assertEqual(len(shipped_raw), 137_596)  # promoted T4 x2 v3_cover bundle
        self.assertLess(len(shipped_raw), v3t.MAX_V3_WEIGHTS_BYTES)
        self.assertIsNone(FORBIDDEN_PATH_PATTERN.search(shipped_text))
        self.assertFalse(shipped["is_synthetic"])
        self.assertEqual(shipped["data_source"], "kaggle_historical_csv")
        self.assertTrue(shipped["local_train_images_present"])
        self.assertTrue(shipped["image_features_trained"])
        self.assertFalse(shipped["album_features_trained"])
        self.assertTrue(shipped["vision_distill_enabled"])
        self.assertEqual(shipped["text_families"], [])
        self.assertFalse(shipped["vision_distill"]["browser_neural_weights"])
        self.assertNotIn(v3t.VISION_COL, shipped["feature_names"])
        self.assertLessEqual(shipped["metadata"]["native_vs_export_max_abs_prob_diff"], 1e-7)
        self.assertIsNone(re.search(r"\b[0-9a-f]{32}\b", shipped_text))
        pii = re.compile(r"@|https?://|www\.|\d{7,}|\b[0-9a-fA-F]{32}\b")
        for term in shipped["text_model"]["vocab"]:
            self.assertIsNone(pii.search(term))
        csv_art = json.loads(V3_CSV_FIXTURE.read_text(encoding="utf-8"))
        text = V3_CSV_FIXTURE.read_text(encoding="utf-8")
        self.assertLess(len(text.encode("utf-8")), v3t.MAX_V3_WEIGHTS_BYTES)
        self.assertIsNone(FORBIDDEN_PATH_PATTERN.search(text))
        self.assertEqual(csv_art["schema_version"], "3.0")
        self.assertFalse(csv_art["is_synthetic"])
        self.assertEqual(csv_art["data_source"], "kaggle_historical_csv")
        self.assertEqual(csv_art["metadata"]["n_samples"], 14993)
        self.assertEqual(csv_art["metadata"]["n_distinct_rescuers"], 5595)
        self.assertFalse(csv_art["local_train_images_present"])
        self.assertFalse(csv_art["image_features_trained"])
        self.assertFalse(csv_art["album_features_trained"])
        self.assertFalse(csv_art["vision_distill_enabled"])
        self.assertEqual(csv_art["metadata"]["group_overlap"]["max_shared_rescuers_between_train_and_val"], 0)
        self.assertNotIn(v3t.VISION_COL, csv_art["feature_names"])
        pii = re.compile(r"@|https?://|www\.|\d{7,}|\b[0-9a-fA-F]{32}\b")
        for term in csv_art["text_model"]["vocab"]:
            self.assertIsNone(pii.search(term))
        self.assertIsNone(re.search(r"\b[0-9a-f]{32}\b", text))  # no RescuerID-like hashes anywhere
        album = json.loads(V3_ALBUM_FIXTURE.read_text(encoding="utf-8"))
        self.assertTrue(album["is_synthetic"])
        self.assertIsNotNone(album["banner_message"])
        self.assertLess(len(V3_ALBUM_FIXTURE.read_bytes()), v3t.MAX_V3_WEIGHTS_BYTES)

    def test_vision_probe_fails_safe_without_network(self) -> None:
        original = socket.socket

        def no_net(*_a, **_k):
            raise AssertionError("network access attempted")

        socket.socket = no_net  # type: ignore[assignment]
        try:
            st = vd.probe_vision_stack("mobilenet_v3_small", None, None, [])
            self.assertFalse(st["vision_distill_enabled"])
            self.assertTrue(st["reasons"])
            self.assertIn("train_images/ not present", st["reasons"])
            off = vd.probe_vision_stack("none")
            self.assertFalse(off["vision_distill_enabled"])
            self.assertEqual(off["backbone"], "none")
            bad = vd.probe_vision_stack("resnet152")
            self.assertFalse(bad["vision_distill_enabled"])
            with tempfile.TemporaryDirectory() as tmp:
                (Path(tmp) / "sub").mkdir()
                (Path(tmp) / "sub" / "mobilenet_v3_small-weights.pth").write_bytes(b"x")
                self.assertEqual(vd.find_local_weights("mobilenet_v3_small", [Path(tmp)]).name, "mobilenet_v3_small-weights.pth")
                self.assertIsNone(vd.find_local_weights("efficientnet_b0", [Path(tmp)]))
                st2 = vd.probe_vision_stack("mobilenet_v3_small", None, Path(tmp), [Path(tmp)])
                self.assertTrue(st2["weights_found"])
                self.assertNotIn("_weights_path", vd.public_status(st2))
                self.assertIsNone(FORBIDDEN_PATH_PATTERN.search(json.dumps(vd.public_status(st2))))
        finally:
            socket.socket = original  # type: ignore[assignment]


# ---------------------------------------------------------------------------
# Training tests (numpy / scipy / scikit-learn [+ Pillow])
# ---------------------------------------------------------------------------


def make_album_photos(rows, images_dir: Path) -> None:
    """Synthetic -1..-4.jpg albums whose quality depends on the label (SYNTHETIC ONLY)."""
    from PIL import Image  # type: ignore

    rng = random.Random(8)
    images_dir.mkdir(parents=True)
    for idx, row in enumerate(rows):
        if idx % 9 == 0:
            continue  # listings without any photo file
        slow = mp.adoption_speed_to_urgency(row["AdoptionSpeed"])
        for j in range(1, 2 + idx % 4):
            w, h = [(320, 240), (200, 300), (256, 256)][(idx + j) % 3]
            base = (60 if slow else 170) + rng.randint(-20, 20)
            img = Image.new("RGB", (w, h), (base, base // 2 + rng.randint(0, 40), 90 + 10 * j))
            px = img.load()
            step = 4 + j
            for y in range(0, h, step):
                for x in range(0, w, step):
                    v = rng.randint(0, 255) if (not slow or j > 1) else base
                    px[x, y] = (v, v, 255 - v)
            img.save(images_dir / f"{row['PetID']}-{j}.jpg", quality=85)


def synthetic_rows(n: int = 160, seed: int = 12) -> list:
    rows = mp.generate_synthetic_dataset(n_samples=n, seed=seed)
    for r in rows:
        for col in ("ImageBrightness", "ImageSharpness", "ImageAspectRatio"):
            r.pop(col, None)
    return rows


def build_album_fixture() -> dict:
    """Regenerates tests/fixtures/v3_synthetic_album_model_weights.json (SYNTHETIC ONLY)."""
    rows = synthetic_rows()
    with tempfile.TemporaryDirectory() as tmp:
        d = Path(tmp) / "train_images"
        make_album_photos(rows, d)
        out = v3t.run_v3(
            rows, is_synthetic=True, images_dir=d, vision_backbone="none", families=list(v3f.TEXT_FAMILY_ORDER),
            schemes=("group",), deploy_stage="v3_multiphoto", log=lambda *_: None,
        )
    return out["artifact"]


@unittest.skipUnless(v3t.ML_STACK_AVAILABLE, "numpy/scipy/scikit-learn not installed")
class TestNestedGateAndSoftLabels(unittest.TestCase):
    def test_gate_never_reads_validation_rows(self) -> None:
        import numpy as np  # type: ignore

        rows = synthetic_rows(180, 31)
        data = v3t.PreparedDataV3(rows)
        tr, va = v3t.vt.outer_splits(data.labels, data.groups, "group")[0]
        t_tr = np.random.default_rng(0).normal(size=len(tr))
        fams, rep = v3t.gate_text_families(data, tr, t_tr)
        noisy = v3t.PreparedDataV3(rows)
        rng = np.random.default_rng(1)
        noisy.X_all[np.asarray(va)] = rng.normal(size=(len(va), noisy.X_all.shape[1]))
        noisy.y = noisy.y.copy()
        noisy.y[np.asarray(va)] = 1 - noisy.y[np.asarray(va)]
        noisy.labels = noisy.y.tolist()
        fams2, rep2 = v3t.gate_text_families(noisy, tr, t_tr)
        self.assertEqual(fams, fams2)
        self.assertEqual(rep["base"], rep2["base"])
        self.assertEqual(rep["single"], rep2["single"])
        self.assertIn("promoted", rep)
        for f in fams:
            self.assertTrue(v3t.passes_gate(rep["single"][f], rep["base"]))

    def test_passes_gate_rule(self) -> None:
        ref = {"roc_auc": 0.7, "brier_score": 0.22, "calibration_ece": 0.01}
        self.assertTrue(v3t.passes_gate(dict(ref), ref))
        self.assertTrue(v3t.passes_gate(dict(ref, calibration_ece=0.0119), ref))
        self.assertFalse(v3t.passes_gate(dict(ref, calibration_ece=0.0121), ref))
        self.assertFalse(v3t.passes_gate(dict(ref, roc_auc=0.6999), ref))
        self.assertFalse(v3t.passes_gate(dict(ref, brier_score=0.2201), ref))

    def test_soft_labels_reduce_to_hard_labels(self) -> None:
        import numpy as np  # type: ignore

        rng = np.random.default_rng(3)
        X = rng.normal(size=(300, 5))
        y = (X[:, 0] + 0.5 * rng.normal(size=300) > 0).astype(int)
        X2, y2, w2 = v3t.vt.soft_label_design(X, y.astype(float))
        self.assertEqual(len(X2), 300)
        self.assertTrue(np.all(w2 == 1.0))
        hard = v3t.vt.LinearModel().fit(X, y)
        soft = v3t.vt.LinearModel().fit(X2, y2, sample_weight=w2, stats_X=X)
        np.testing.assert_allclose(hard.decision_function(X), soft.decision_function(X), atol=1e-5)
        X3, y3, w3 = v3t.vt.soft_label_design(X, np.full(300, 0.3))
        self.assertEqual(len(X3), 600)
        self.assertAlmostEqual(float(w3[y3 == 1].sum() / w3.sum()), 0.3)

    def test_v2_full_stack_unchanged_without_soft_targets(self) -> None:
        import numpy as np  # type: ignore

        rows = synthetic_rows(140, 5)
        data = v3t.PreparedDataV3(rows)
        base = v3t.vt.PreparedData(rows)
        idx = list(range(len(rows)))
        t = np.zeros(len(idx))
        names = v3t.vf.feature_names_for("full")
        a = v3t.vt.fit_full_stack(data, names, idx, t, "group", n_trees=40)
        b = v3t.vt.fit_full_stack(base, names, idx, t, "group", n_trees=40)
        np.testing.assert_array_equal(
            v3t.vt.predict_full_stack(a, data.matrix(names, idx, t)), v3t.vt.predict_full_stack(b, base.matrix(names, idx, t))
        )


@unittest.skipUnless(v3t.ML_STACK_AVAILABLE, "numpy/scipy/scikit-learn not installed")
class TestVisionTeacherLeakage(unittest.TestCase):
    def test_teacher_head_is_fold_local_and_group_disjoint(self) -> None:
        import numpy as np  # type: ignore

        rows = synthetic_rows(200, 44)
        data = v3t.PreparedDataV3(rows)
        E, mask = vd.mock_embeddings(data.labels, photo_mask=[i % 7 != 0 for i in range(len(rows))])
        tr, va = v3t.vt.outer_splits(data.labels, data.groups, "group")[1]
        inner = v3t.vt.inner_splits(tr, data.labels, data.groups, "group")
        calls = []

        def check(a, b):
            calls.append(1)
            return v3t.vt.assert_zero_group_overlap(a, b, data.groups)

        oof1, val1, head1 = vd.teacher_logits_for_fold(E, mask, data.labels, tr, va, inner, check)
        self.assertEqual(len(calls), len(inner))
        E2 = E.copy()
        E2[np.asarray(va)] = np.random.default_rng(9).normal(size=(len(va), E.shape[1])) * 50
        labels2 = list(data.labels)
        for i in va:
            labels2[i] = 1 - labels2[i]
        oof2, val2, head2 = vd.teacher_logits_for_fold(E2, mask, labels2, tr, va, inner, check)
        np.testing.assert_array_equal(oof1, oof2)  # validation rows never touch training logits
        np.testing.assert_array_equal(head1.clf.coef_, head2.clf.coef_)  # nor the fitted head
        # Training-fold logits are out-of-fold: each inner validation part comes from a head without it.
        for itr, iva in inner:
            h = vd.VisionTeacherHead().fit(E[np.asarray(itr)], mask[np.asarray(itr)], np.asarray(data.labels)[np.asarray(itr)])
            pos = {g: k for k, g in enumerate(tr)}
            np.testing.assert_allclose(oof1[[pos[i] for i in iva]], h.decision_function(E[np.asarray(iva)], mask[np.asarray(iva)]))
        nophoto = np.nonzero(~mask[np.asarray(va)])[0]
        if nophoto.size:
            self.assertTrue(np.all(val1[nophoto] == head1.no_photo_logit))

    def test_pooling_is_l2_normalized_mean_max(self) -> None:
        import numpy as np  # type: ignore

        pooled = vd.pool_album([[3.0, 4.0], [0.0, 2.0]])
        np.testing.assert_allclose(pooled, [0.3, 0.9, 0.6, 1.0])
        calls = []

        def fake_embed(batch):
            calls.append(batch.shape)
            return batch.reshape(batch.shape[0], -1)[:, :4]

        if PIL_AVAILABLE:
            from PIL import Image  # type: ignore

            with tempfile.TemporaryDirectory() as tmp:
                for k in (1, 2):
                    Image.new("RGB", (30, 20), (50 * k, 10, 10)).save(Path(tmp) / f"zz-{k}.jpg")
                E, m, st = vd.extract_pet_embeddings(
                    [{"PetID": "zz", "PhotoAmt": 2}, {"PetID": "missing", "PhotoAmt": 1}], Path(tmp), fake_embed,
                    preprocess=lambda p: np.full((3, 2, 2), float(p.stem[-1])),
                )
            self.assertEqual(list(m), [True, False])
            self.assertEqual(st["photos"], 2)
            self.assertEqual(E.shape, (2, 8))
            self.assertTrue(np.all(E[1] == 0.0))


def _dom(weights_path: str = "", photos: str = "3", files: Optional[list] = None) -> dict:
    env = dict(os.environ, FG_PHOTOS=photos)
    env.pop("FG_PHOTOS_AFTER", None)
    env.pop("FG_FILES", None)
    if files is not None:
        env["FG_FILES"] = json.dumps(files)
    args = [NODE, str(COMPETITION_DIR / "tests" / "js" / "dom_harness.js"), str(WEB_DIR), "ok", weights_path]
    return json.loads(subprocess.run(args, capture_output=True, text=True, check=True, env=env).stdout)


VISION_DISABLED_TEXT = "not run: vision distillation disabled"
PHOTOS_ABSENT_TEXT = "not run: no historical photos available locally"


@unittest.skipUnless(NODE, "Node.js not installed")
class TestModelCardV2V3(unittest.TestCase):
    """Cross-review I1: the Model Card renders v2 AND v3 ablation/subgroup tables."""

    BUNDLES = {
        "v3_cover_deployed": str(V3_COVER),
        "v2_untrained": str(UNTRAINED_V2),
        "v3_csv_only": str(V3_CSV_FIXTURE),
        "v3_synth_album": str(V3_ALBUM_FIXTURE),
    }

    def test_ablation_and_subgroup_rows_for_every_bundle(self) -> None:
        for name, path in self.BUNDLES.items():
            out = _dom(path)
            art = json.loads(Path(path).read_text(encoding="utf-8"))
            with self.subTest(bundle=name):
                self.assertGreaterEqual(out["ablationRows"], 3)
                self.assertEqual(out["ablationRows"], len(art["metadata"]["ablation"]))
                self.assertEqual(out["subgroupRows"], 5)
                self.assertEqual([r[0] for r in out["subgroupTexts"]], ["speed_3", "speed_4", "no_photo", "dog", "cat"])
                labels = [r[0] for r in out["ablationTexts"]]
                self.assertTrue(all("`" not in lbl for lbl in labels))
                self.assertEqual(labels, [st["label"].replace("`", "") for st in art["metadata"]["ablation"].values()])
                self.assertIn("rescuers disjoint", out["modelCardNote"])

    def test_v2_bundle_rows_unchanged(self) -> None:
        v2_out = _dom(str(UNTRAINED_V2))
        self.assertEqual(v2_out["ablationRows"], 5)
        self.assertEqual(v2_out["subgroupRows"], 5)
        deployed = _dom(str(V3_COVER))
        self.assertEqual(deployed["ablationRows"], 7)
        self.assertEqual(deployed["subgroupRows"], 5)
        self.assertTrue(all(PHOTOS_ABSENT_TEXT not in " ".join(r) for r in deployed["ablationTexts"]))
        self.assertTrue(all(VISION_DISABLED_TEXT not in " ".join(r) for r in deployed["ablationTexts"]))
        by_label = {r[0]: r for r in deployed["ablationTexts"]}
        cover_row = by_label["+ cover photo quality (-1.jpg, v2.1 photo features)"]
        self.assertEqual(cover_row[1:5], ["0.7080", "0.6509", "0.2173", "0.0040"])
        self.assertEqual(cover_row[5:9], ["0.6895", "0.6398", "0.2230", "0.0089"])
        teacher_row = by_label["+ OOF frozen-vision teacher logit as a feature (reference only, not browser-deployable)"]
        self.assertEqual(teacher_row[1], "0.7152")
        self.assertEqual(teacher_row[5], "0.7001")
        self.assertIn("v3_distilled", deployed["subgroupNote"])
        self.assertIn("last v3 ablation stage (not deployed)", deployed["subgroupNote"])
        self.assertIn("v3_cover", deployed["subgroupNote"])

    def test_subgroup_headers_reflect_compared_stage(self) -> None:
        # The real v3_cover bundle compares v3_distilled subgroups -> headers must NOT say "Deployed".
        with tempfile.TemporaryDirectory() as tmp:
            fb = Path(tmp) / "fallback_bundle.js"
            cost = json.loads((WEB_DIR / "data" / "cost_summary.json").read_text(encoding="utf-8"))
            ew.write_fallback_bundle(json.loads(V3_COVER.read_text(encoding="utf-8")), cost, fb)
            outs = {}
            for mode in ("ok", "fail"):
                args = [NODE, str(COMPETITION_DIR / "tests" / "js" / "dom_harness.js"), str(WEB_DIR), mode, str(V3_COVER), str(fb)]
                outs[mode] = json.loads(subprocess.run(args, capture_output=True, text=True, check=True).stdout)
        for mode, out in outs.items():
            self.assertEqual(out["injectedScripts"], ["data/fallback_bundle.js"] if mode == "fail" else [], mode)
            self.assertEqual(out["subgroupErrHeader"], "v3_distilled Error", mode)
            self.assertEqual(out["subgroupPredHeader"], "v3_distilled Mean Pred", mode)
            self.assertNotEqual(out["subgroupErrHeader"], "Deployed Error", mode)
            self.assertNotEqual(out["subgroupPredHeader"], "Deployed Mean Pred", mode)
            self.assertIn("last v3 ablation stage (not deployed)", out["subgroupNote"], mode)
        # Bundles where cmpKey === deployed (or v2) keep "Deployed Error" / "Deployed Mean Pred".
        for path in (str(V3_CSV_FIXTURE), str(V3_ALBUM_FIXTURE), str(UNTRAINED_V2)):
            out = _dom(path)
            self.assertEqual(out["subgroupErrHeader"], "Deployed Error", path)
            self.assertEqual(out["subgroupPredHeader"], "Deployed Mean Pred", path)

    def test_not_run_statuses_are_distinct(self) -> None:
        csv_rows = {r[0]: r for r in _dom(str(V3_CSV_FIXTURE))["ablationTexts"]}
        album = _dom(str(V3_ALBUM_FIXTURE))
        album_rows = {r[0]: r for r in album["ablationTexts"]}
        csv_art = json.loads(V3_CSV_FIXTURE.read_text(encoding="utf-8"))["metadata"]["ablation"]
        album_art = json.loads(V3_ALBUM_FIXTURE.read_text(encoding="utf-8"))["metadata"]["ablation"]
        for key in ("v3_cover", "v3_multiphoto", "v3_vision_teacher", "v3_distilled"):
            self.assertEqual(csv_art[key]["status"], "not_run_train_images_absent")
            self.assertEqual(csv_rows[csv_art[key]["label"].replace("`", "")][1], PHOTOS_ABSENT_TEXT)
        for key in ("v3_vision_teacher", "v3_distilled"):
            self.assertEqual(album_art[key]["status"], "not_run_vision_distill_disabled")
            self.assertIn(VISION_DISABLED_TEXT, album_rows[album_art[key]["label"].replace("`", "")][1])
            self.assertNotIn("photos", album_rows[album_art[key]["label"].replace("`", "")][1])
        # group-only fixture: PlainCV cells say so instead of crashing or vanishing
        mp_row = album_rows[album_art["v3_multiphoto"]["label"].replace("`", "")]
        self.assertEqual(mp_row[1], "PlainCV not run")
        self.assertRegex(mp_row[5], r"^0\.\d{4}$")

    def test_subgroup_compare_key_follows_deployable_stage(self) -> None:
        for path in (V3_CSV_FIXTURE, V3_ALBUM_FIXTURE):
            art = json.loads(path.read_text(encoding="utf-8"))
            stage = art["deployable_stage"]
            sg = art["metadata"]["subgroups"][stage]["group"]
            out = _dom(str(path))
            for row in out["subgroupTexts"]:
                self.assertEqual(row[1], str(sg[row[0]]["count"]))
                self.assertEqual(row[3], f"{sg[row[0]]['error_rate']:.4f}")

    def test_index_copy_is_schema_neutral(self) -> None:
        html = (WEB_DIR / "index.html").read_text(encoding="utf-8")
        for stale in ("v2 ensemble", "calibrated v2 blend", "v1 &rarr; v2 Ablation", ">v2 Error<", ">v2 Mean Pred<"):
            self.assertNotIn(stale, html)
        self.assertIn("v1 → v2/v3 → v4_student Ablation", html)
        self.assertNotIn("v2/v3 ensemble engine", html)
        self.assertNotIn("(v2/v3 bundles).", html)


@unittest.skipUnless(NODE, "Node.js not installed")
class TestLocalPhotoBatchFeedback(unittest.TestCase):
    """Cross-review N1 (onload throw settles + revokes) and N5 (capped/skipped counts)."""

    def test_capped_and_skipped_counts_reported(self) -> None:
        files = ["a.jpg", "corrupt.jpg", "throw.jpg", "b.jpg", "c.jpg", "d.jpg", "e.jpg"]
        out = _dom("", photos="3", files=files)
        self.assertEqual(out["albumItems"], 3)
        self.assertIn("3 photos; #1 is the cover", out["status"])
        self.assertIn("2 extra files ignored (max 5 photos)", out["status"])
        self.assertIn("2 files skipped (could not decode)", out["status"])
        self.assertIn("blob:local-photo/throw.jpg", out["revoked"])
        self.assertIn("blob:local-photo/corrupt.jpg", out["revoked"])
        self.assertNotIn("blob:local-photo/a.jpg", out["revoked"])

    def test_all_files_undecodable_settles_without_rescoring(self) -> None:
        out = _dom("", photos="3", files=["throw.jpg", "corrupt.jpg"])
        self.assertTrue(out["status"].startswith("Could not decode this image locally"))
        self.assertIn("2 files skipped (could not decode)", out["status"])
        self.assertEqual(out["before"], out["after"])
        self.assertEqual(out["albumItems"], 0)

    def test_single_clean_upload_has_no_batch_note(self) -> None:
        out = _dom("", photos="3")
        self.assertNotIn("ignored", out["status"])
        self.assertNotIn("skipped", out["status"])


class TestCoverAndVisionRootFixes(unittest.TestCase):
    """Cross-review N2 (cover = first valid photo everywhere) and N3 (nested competitions mount)."""

    def test_valid_photo_list_skips_broken_first_slot(self) -> None:
        rng = random.Random(23)
        m2, m3 = _metrics(rng), _metrics(rng)
        broken = dict(_metrics(rng), img_sharpness=float("nan"))
        for first in (None, broken, {"img_sharpness": 0.5}):
            album = [first, m2, m3]
            self.assertEqual(v3f.valid_photo_list(album), [m2, m3])
            rec = v3f.normalize_photo_inputs({"PhotoAmt": 3, "photo_album": album})
            self.assertEqual(rec["image_quality"], m2)

    @unittest.skipUnless(NODE, "Node.js not installed")
    def test_js_cover_matches_python_on_broken_first_slot(self) -> None:
        rng = random.Random(29)
        m2 = _metrics(rng)
        album = [None, {"img_sharpness": "x"}, m2]
        out = _node(
            "const v3=require('./web/fur_good_v3.js');const a=JSON.parse(require('fs').readFileSync(0,'utf8')).album;"
            "console.log(JSON.stringify({v:v3.validAlbum({photo_album:a}),"
            "c:v3.denseFeaturesV3({PhotoAmt:3,photo_album:a,Description:''},0,true,null,true,null)}));",
            {"album": album},
        )
        self.assertEqual(out["v"], [m2])
        py = v3f.dense_features_v3({"PhotoAmt": 3, "photo_album": album, "Description": ""}, 0.0, True, None, True, None)
        for k, v in py.items():
            self.assertAlmostEqual(out["c"][k], v, places=12, msg=k)

    @unittest.skipUnless(v3t.ML_STACK_AVAILABLE, "numpy/scipy/scikit-learn not installed")
    def test_training_cover_is_first_valid_photo(self) -> None:
        rows = synthetic_rows(24, seed=3)
        rng = random.Random(31)
        m2 = _metrics(rng)
        broken = dict(_metrics(rng), img_exposure=float("inf"))
        album_metrics = [[_metrics(rng)] for _ in rows]
        rows[0]["PhotoAmt"] = 3
        album_metrics[0] = [None, m2, None]
        rows[1]["PhotoAmt"] = 2
        album_metrics[1] = [broken, m2]
        data = v3t.PreparedDataV3(rows, album_metrics)
        for i in (0, 1):
            self.assertEqual(data.records[i]["image_quality"], m2)
            self.assertFalse(bool(data.impute_mask[i]))
            self.assertFalse(bool(data.album_impute_mask[i]))
            # train-side cover features == inference-side (Python) cover features
            infer = v3f.dense_features_v3(
                dict(rows[i], photo_album=album_metrics[i]), 0.0, True, data.image_medians(range(len(rows))), False, None
            )
            for name in ("img_sharpness", "img_exposure", "img_present"):
                if name in infer and name in data.col:
                    self.assertAlmostEqual(float(data.X_all[i, data.col[name]]), infer[name], places=12, msg=name)

    def test_vision_search_roots_exclude_nested_competition_mount(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "input"
            comp = "petfinder-adoption-prediction"
            for d in (comp, f"competitions/{comp}/train_images", "competitions/other-comp", "mnv3-weights", "zz-data"):
                (root / d).mkdir(parents=True)
            (root / "loose.txt").write_text("x", encoding="utf-8")
            planted = root / "competitions" / comp / "train_images" / "mobilenet_v3_small_planted.pth"
            planted.write_bytes(b"0")
            (root / comp / "mobilenet_v3_small_top.pth").write_bytes(b"0")
            roots = vd.vision_search_roots(root, comp)
            self.assertEqual(
                [p.relative_to(root).as_posix() for p in roots], ["competitions/other-comp", "mnv3-weights", "zz-data"]
            )
            self.assertIsNone(vd.find_local_weights("mobilenet_v3_small", roots))
            good = root / "mnv3-weights" / "mobilenet_v3_small.pth"
            good.write_bytes(b"0")
            self.assertEqual(vd.find_local_weights("mobilenet_v3_small", roots), good)
            self.assertEqual(vd.vision_search_roots(Path(tmp) / "absent", comp), [])
        src = (COMPETITION_DIR / "scripts" / "build_kaggle_notebook.py").read_text(encoding="utf-8")
        self.assertIn("vd.vision_search_roots(KAGGLE_INPUT_ROOT, COMPETITION_INPUT_NAME)", src)
        self.assertIn('KAGGLE_INPUT_ROOT / "competitions" / COMPETITION_INPUT_NAME / "train_images"', src)

    @unittest.skipUnless(v3t.ML_STACK_AVAILABLE, "numpy/scipy/scikit-learn not installed")
    def test_extract_pet_embeddings_gates_photo_count_zero(self) -> None:
        """Cross-review I2: a stray `-1.jpg` on a PhotoAmt <= 0 row never reaches the teacher."""
        import numpy as np  # type: ignore

        rows = [
            {"PetID": "p1", "PhotoAmt": 2},
            {"PetID": "p0", "PhotoAmt": 0},
            {"PetID": "pn", "PhotoAmt": -1},
            {"PetID": "pm"},
            {"PetID": "ps", "PhotoAmt": "nan"},
            {"PetID": "pt", "PhotoAmt": "1"},
        ]
        with tempfile.TemporaryDirectory() as tmp:
            for pid in ("p1", "p0", "pn", "pm", "ps", "pt"):
                (Path(tmp) / f"{pid}-1.jpg").write_bytes(b"stub")
            (Path(tmp) / "p1-2.jpg").write_bytes(b"stub")
            seen = []

            def prep(path):
                seen.append(path.name)
                return np.full((3, 2, 2), 1.0 + len(seen))

            E, mask, st = vd.extract_pet_embeddings(rows, Path(tmp), lambda b: b.reshape(b.shape[0], -1)[:, :4], preprocess=prep)
        self.assertEqual(list(mask), [True, False, False, False, False, True])
        self.assertEqual(sorted(seen), ["p1-1.jpg", "p1-2.jpg", "pt-1.jpg"])
        self.assertEqual(st, {"photos": 3, "failed": 0, "rows": 2})
        self.assertTrue(np.all(E[1:5] == 0.0))


@unittest.skipUnless(v3t.ML_STACK_AVAILABLE and PIL_AVAILABLE and NODE, "needs numpy/scipy/sklearn, Pillow and Node.js")
class TestMockEmbeddingDistillationEndToEnd(unittest.TestCase):
    """Synthetic multi-photo tree + MOCK embeddings: full v3 path, distilled export, JS parity."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.rows = synthetic_rows(170, 21)
        labels = [mp.adoption_speed_to_urgency(r["AdoptionSpeed"]) for r in cls.rows]
        cls.E, cls.mask = vd.mock_embeddings(labels, photo_mask=[i % 9 != 0 for i in range(len(labels))])
        original = socket.socket

        def no_net(*_a, **_k):
            raise AssertionError("network access attempted")

        socket.socket = no_net  # type: ignore[assignment]
        try:
            with tempfile.TemporaryDirectory() as tmp:
                d = Path(tmp) / "train_images"
                make_album_photos(cls.rows, d)
                cls.out = v3t.run_v3(
                    cls.rows, is_synthetic=True, images_dir=d, embeddings=cls.E, embedding_mask=cls.mask,
                    families=["readiness"], deploy_stage="v3_distilled", log=lambda *_: None,
                )
        finally:
            socket.socket = original  # type: ignore[assignment]

    def test_all_stages_ran_with_zero_group_overlap(self) -> None:
        abl = self.out["ablation"]
        self.assertEqual(
            abl["stages_run"],
            ["v1_baseline", "v2_full", "v3_text", "v3_cover", "v3_multiphoto", "v3_vision_teacher", "v3_distilled"],
        )
        for s in abl["stages_run"]:
            for scheme in ("plain", "group"):
                self.assertIn("roc_auc", abl["stages"][s][scheme])
        self.assertEqual(abl["group_overlap"]["max_shared_rescuers_between_train_and_val"], 0)

    def test_distilled_student_export_is_neural_free_and_small(self) -> None:
        art = self.out["artifact"]
        text = v3t.vt.dump_artifact(art)
        self.assertEqual(art["deployable_stage"], "v3_distilled")
        self.assertTrue(art["vision_distill"]["student_distilled"])
        self.assertFalse(art["vision_distill"]["browser_neural_weights"])
        self.assertNotIn(v3t.VISION_COL, art["feature_names"])
        self.assertTrue(art["album_features_trained"])
        self.assertLess(len(text.encode("utf-8")), v3t.MAX_V3_WEIGHTS_BYTES)
        self.assertIsNone(FORBIDDEN_PATH_PATTERN.search(text))
        for r in self.rows:
            self.assertNotIn(str(r["PetID"]), text)
            self.assertNotIn(str(r["RescuerID"]), text)
        self.assertLess(art["metadata"]["native_vs_export_max_abs_prob_diff"], 1e-6)
        with tempfile.TemporaryDirectory() as tmp:
            summary = v3t.write_v3_bundle(art, Path(tmp))
            self.assertTrue(summary["album_features_trained"])
            self.assertLess(summary["weights_bytes"], v3t.MAX_V3_WEIGHTS_BYTES)

    def test_distilled_bundle_js_parity(self) -> None:
        score_parity(self, self.out["artifact"])

    def test_report_renders(self) -> None:
        rep = v3t.format_v3_report(self.out["artifact"], self.out["size_bytes"], ["synthetic + mock embeddings"])
        self.assertIn("`vision_distill_enabled: true`", rep)
        self.assertIn("SYNTHETIC fixture data", rep)
        self.assertIn("v3_distilled", rep)


@unittest.skipUnless(v3t.ML_STACK_AVAILABLE and PIL_AVAILABLE, "needs numpy/scipy/sklearn and Pillow")
class TestCsvOnlyFailSafeAndFixture(unittest.TestCase):
    def test_csv_only_run_without_torch_or_images(self) -> None:
        rows = synthetic_rows(120, 2)
        original = socket.socket

        def no_net(*_a, **_k):
            raise AssertionError("network access attempted")

        socket.socket = no_net  # type: ignore[assignment]
        try:
            out = v3t.run_v3(rows, is_synthetic=True, images_dir=None, families=[], log=lambda *_: None)
        finally:
            socket.socket = original  # type: ignore[assignment]
        art = out["artifact"]
        self.assertFalse(art["vision_distill_enabled"])
        self.assertFalse(art["image_features_trained"])
        self.assertFalse(art["album_features_trained"])
        self.assertEqual(out["ablation"]["stages_run"], ["v1_baseline", "v2_full", "v3_text"])
        self.assertEqual(out["ablation"]["stages"]["v3_multiphoto"]["status"], "not_run_train_images_absent")
        self.assertEqual(art["deployable_stage"], "v3_text")
        self.assertTrue(out["vision_status"]["reasons"])
        # Nothing promoted -> the v3 text stage IS the v2 full stage (paired, identical OOF).
        self.assertEqual(out["ablation"]["oof"]["v3_text"], out["ablation"]["oof"]["v2_full"])

    def test_album_fixture_matches_generator_schema(self) -> None:
        fresh = build_album_fixture()
        committed = json.loads(V3_ALBUM_FIXTURE.read_text(encoding="utf-8"))
        for k in ("schema_version", "feature_names", "image_features_trained", "album_features_trained", "text_families",
                  "deployable_stage", "is_synthetic"):
            self.assertEqual(fresh[k], committed[k], k)
        self.assertEqual(set(fresh["album_medians"]), set(v3f.ALBUM_FEATURE_NAMES))


@unittest.skipUnless(v3t.ML_STACK_AVAILABLE and PIL_AVAILABLE, "needs numpy/scipy/sklearn and Pillow")
class TestNotebookV3MultiPhoto(unittest.TestCase):
    def test_standalone_notebook_trains_album_features_offline(self) -> None:
        nb_path = COMPETITION_DIR / "notebooks" / "petfinder_ai_fur_good_pipeline.ipynb"
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            fake_input = tmp / "kaggle_input"
            fake_working = tmp / "kaggle_working"
            fake_working.mkdir(parents=True)
            comp = fake_input / "petfinder-adoption-prediction"
            (comp / "train").mkdir(parents=True)
            rows = synthetic_rows(150, 41)
            import csv

            with (comp / "train" / "train.csv").open("w", encoding="utf-8-sig", newline="") as handle:
                writer = csv.DictWriter(handle, fieldnames=list(rows[0].keys()))
                writer.writeheader()
                writer.writerows(rows)
            make_album_photos(rows, comp / "train_images")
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
                self.assertIn("[V3] local_train_images_present=True | image_features_trained=", proc.stdout)
                self.assertIn("album_features_trained=", proc.stdout)
                self.assertIn("vision_distill_enabled=False", proc.stdout)
                self.assertIsNone(FORBIDDEN_PATH_PATTERN.search(proc.stdout))
                parsed = json.loads((fake_working / "web_data" / "model_weights.json").read_text(encoding="utf-8"))
                self.assertEqual(parsed["schema_version"], "3.0")
                self.assertTrue(parsed["local_train_images_present"])
                self.assertFalse(parsed["vision_distill_enabled"])
                self.assertLess(len((fake_working / "web_data" / "model_weights.json").read_bytes()), v3t.MAX_V3_WEIGHTS_BYTES)
                self.assertTrue((fake_working / "web_data" / "v3_cv_report.md").exists())
            finally:
                os.chmod(fake_input, stat.S_IRWXU)
                for p in fake_input.rglob("*"):
                    os.chmod(p, stat.S_IRWXU if p.is_dir() else stat.S_IRUSR | stat.S_IWUSR)


if __name__ == "__main__":
    unittest.main()
