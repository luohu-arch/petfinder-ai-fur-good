#!/usr/bin/env python3
"""v4.1 tests: subgroup fairness & calibration audit (stdlib), cost-sensitivity
calculator and Save-as-PDF shelter action card (Node, stubbed DOM), favicon / mobile
overflow nits, and the fail-closed v4 writeup + storyboard drafts.

Everything here is stdlib + Node, so it runs under a bare system python too.
"""

from __future__ import annotations

import csv
import json
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

COMPETITION_DIR = Path(__file__).resolve().parent.parent
if str(COMPETITION_DIR) not in sys.path:
    sys.path.insert(0, str(COMPETITION_DIR))

from src import fairness_audit as fa  # noqa: E402
from src import model_pipeline as mp  # noqa: E402

NODE = shutil.which("node")
WEB_DIR = COMPETITION_DIR / "web"
DOCS = COMPETITION_DIR / "docs"
JUDGE_JS = WEB_DIR / "judge_v41.js"
V41_HARNESS = COMPETITION_DIR / "tests" / "js" / "v41_harness.js"
# Built from parts so this file itself never contains the literal placeholder token.
PLACEHOLDER = "[PENDING_" + "REAL_T4_RUN]"
T4_ARTIFACTS = ("v4_cv_report.md", "v4_promotion_gate.json", "fairness_audit_v4.json", "fairness_audit_v4.md")


def _artifact_numbers() -> set:
    """Every decimal printed by the real T4 artifacts (plus the v3 report for the old bundle)."""
    nums = set()
    for name in T4_ARTIFACTS + ("v3_cv_report.md",):
        nums.update(re.findall(r"\d+\.\d+", (DOCS / name).read_text(encoding="utf-8")))
    return nums


def _rows(spec):
    """spec: list of (Type, Breed1, Breed2, Age, State, RescuerID, AdoptionSpeed)."""
    out = []
    for i, (typ, b1, b2, age, state, rid, speed) in enumerate(spec):
        out.append({"PetID": f"P{i:04d}", "Type": typ, "Breed1": b1, "Breed2": b2, "Age": age,
                    "State": state, "RescuerID": rid, "AdoptionSpeed": speed})
    return out


class TestFairnessAuditUnits(unittest.TestCase):
    def test_subgroup_keys_cover_every_dimension_and_hide_rescuer_ids(self) -> None:
        recs = _rows([(1, 307, 0, 2, 41326, "secret_r1", 4), (2, 266, 0, 10, 41401, "secret_r2", 1),
                      (1, 179, 307, 30, 41326, "secret_r2", 2), (2, 0, 0, 100, 99, "secret_r3", 3)])
        keys = fa.subgroup_keys(recs, state_names={41326: "Selangor"}, breed_names={266: "Domestic Short Hair"})
        self.assertEqual(set(keys), set(fa.DIMENSIONS))
        self.assertEqual(keys["species"], ["Dog", "Cat", "Dog", "Cat"])
        self.assertEqual(keys["breed_group"], ["mixed_or_cross", "single_breed", "mixed_or_cross", "unknown"])
        self.assertEqual(keys["age_band"], ["00-03m", "04-12m", "13-72m", "73m+"])
        self.assertEqual(keys["state"], ["Selangor", "State=41401", "Selangor", "State=99"])
        self.assertEqual(keys["rescuer_volume"], ["1 listing", "2-5 listings", "2-5 listings", "1 listing"])
        self.assertIn("Domestic Short Hair", keys["breed1"])
        self.assertNotIn("secret", json.dumps(keys))

    def test_rescuer_volume_buckets(self) -> None:
        self.assertEqual([fa.rescuer_volume_bucket(c) for c in (1, 2, 5, 6, 20, 21, 100, 101)],
                         ["1 listing", "2-5 listings", "2-5 listings", "6-20 listings", "6-20 listings",
                          "21-100 listings", "21-100 listings", "101+ listings"])

    def test_ece_and_perfect_separation(self) -> None:
        self.assertAlmostEqual(fa.expected_calibration_error([0, 1], [0.0, 1.0]), 0.0)
        self.assertAlmostEqual(fa.expected_calibration_error([0, 0, 1, 1], [0.9, 0.9, 0.9, 0.9]), 0.4)
        self.assertAlmostEqual(fa.expected_calibration_error([1], [1.0]), 0.0)  # p == 1 lands in the last bin
        m = fa.group_metrics([0, 0, 1, 1], [0.1, 0.2, 0.8, 0.9], min_samples=1, min_class=1)
        self.assertEqual((m["roc_auc"], m["macro_f1"]), (1.0, 1.0))
        self.assertAlmostEqual(m["brier"], 0.025, places=4)

    def test_minimum_sample_guard_suppresses_metrics(self) -> None:
        small = fa.group_metrics([0, 1, 1], [0.2, 0.7, 0.9], min_samples=5, min_class=1)
        self.assertEqual(small["status"], "insufficient_sample")
        for k in ("roc_auc", "macro_f1", "brier", "ece", "observed_slow_rate", "mean_pred"):
            self.assertIsNone(small[k])
        one_class = fa.group_metrics([1] * 10, [0.6] * 10, min_samples=5, min_class=2)
        self.assertEqual(one_class["status"], "auc_suppressed_single_class")
        self.assertIsNone(one_class["roc_auc"])
        self.assertIsNotNone(one_class["brier"])

    def test_audit_flags_a_miscalibrated_subgroup(self) -> None:
        spec, probs = [], []
        for i in range(200):
            dog = i < 100
            y = i % 2
            spec.append((1 if dog else 2, 307, 0, 24, 41326, f"r{i}", 4 if y else 1))
            # dogs: well ranked + calibrated; cats: always predicted 0.95
            probs.append((0.95 if y else 0.05) if dog else 0.95)
        recs = _rows(spec)
        labels = [mp.adoption_speed_to_urgency(r["AdoptionSpeed"]) for r in recs]
        rep = fa.audit_predictions(recs, labels, probs, min_samples=20, min_class=5)
        sp = {g["group"]: g for g in rep["dimensions"]["species"]["groups"]}
        self.assertEqual(sp["Dog"]["roc_auc"], 1.0)
        self.assertEqual(sp["Cat"]["roc_auc"], 0.5)
        self.assertIn("Cat", rep["dimensions"]["species"]["flagged_groups"])
        self.assertNotIn("Dog", rep["dimensions"]["species"]["flagged_groups"])
        self.assertAlmostEqual(sp["Cat"]["ece"], 0.45, places=4)
        self.assertEqual(rep["dimensions"]["species"]["auc_gap"], 0.5)

    def test_audit_rejects_bad_inputs(self) -> None:
        recs = _rows([(1, 307, 0, 2, 41326, "r", 4), (2, 307, 0, 2, 41326, "r", 1)])
        for probs in ([0.5, float("nan")], [0.5, 1.5], [0.5, -0.1], [0.5]):
            with self.assertRaises(ValueError):
                fa.audit_predictions(recs, [1, 0][: len(recs)], probs)
        with self.assertRaises(ValueError):
            fa.audit_predictions(recs, [1, 2], [0.5, 0.5])
        with self.assertRaises(ValueError):  # bool is an int subclass (True == 1); reject it explicitly
            fa.audit_predictions(recs, [True, False], [0.5, 0.5])
        with self.assertRaises(ValueError):
            fa.audit_predictions(recs, [1, 0], [0.5, 0.5], min_samples=0)

    def test_groupcv_oof_is_deterministic_and_rescuer_disjoint(self) -> None:
        recs = mp.generate_synthetic_dataset(n_samples=240, seed=7)
        a = fa.groupcv_baseline_oof(recs, seed=7)
        b = fa.groupcv_baseline_oof(recs, seed=7)
        self.assertEqual(a, b)
        self.assertEqual(len(a), 240)
        self.assertTrue(all(0.0 <= p <= 1.0 for p in a))
        labels = [mp.adoption_speed_to_urgency(r["AdoptionSpeed"]) for r in recs]
        for tr, va in mp.stratified_group_kfold_indices(labels, [r["RescuerID"] for r in recs], n_splits=5, seed=7):
            self.assertFalse({recs[i]["RescuerID"] for i in tr} & {recs[i]["RescuerID"] for i in va})

    def test_run_audit_tags_synthetic_and_markdown(self) -> None:
        recs = mp.generate_synthetic_dataset(n_samples=240, seed=3)
        rep = fa.run_audit(recs, is_synthetic=True, min_samples=30)
        self.assertEqual(rep["tag"], fa.SYNTHETIC_TAG)
        self.assertEqual(rep["data_source"], "synthetic_fixture")
        self.assertEqual(set(rep["dimensions"]), set(fa.DIMENSIONS))
        md = fa.format_markdown(rep)
        self.assertIn("SYNTHETIC VERIFICATION ONLY", md)
        self.assertNotIn("SYN_RESC_", md + json.dumps(rep))

    def test_external_oof_csv_join(self) -> None:
        recs = mp.generate_synthetic_dataset(n_samples=60, seed=1)
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "oof.csv"
            with p.open("w", newline="", encoding="utf-8") as fh:
                w = csv.writer(fh)
                w.writerow(["PetID", "prob"])
                for r in reversed(recs):
                    w.writerow([r["PetID"], 0.25])
            self.assertEqual(fa.load_oof_csv(p, recs), [0.25] * 60)
            p.write_text("PetID,prob\nSYN_00001,0.5\n", encoding="utf-8")
            with self.assertRaises(ValueError):
                fa.load_oof_csv(p, recs)
            p.write_text("PetID,score\nSYN_00001,0.5\n", encoding="utf-8")
            with self.assertRaises(ValueError):
                fa.load_oof_csv(p, recs)


class TestFairnessAuditCli(unittest.TestCase):
    def test_cli_smoke_synthetic(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            j, m = Path(tmp) / "a.json", Path(tmp) / "a.md"
            out = subprocess.run([sys.executable, "-m", "src.fairness_audit", "--synthetic", "--n", "300",
                                  "--min-samples", "30", "--json-out", str(j), "--md-out", str(m)],
                                 cwd=COMPETITION_DIR, capture_output=True, text=True, check=True)
            line = json.loads(out.stdout.strip().splitlines()[-1])
            self.assertEqual(line["tag"], fa.SYNTHETIC_TAG)
            rep = json.loads(j.read_text(encoding="utf-8"))
            self.assertEqual(rep["schema"], fa.SCHEMA)
            self.assertEqual(rep["n_records"], 300)
            self.assertIn("## rescuer_volume", m.read_text(encoding="utf-8"))
            again = subprocess.run([sys.executable, "-m", "src.fairness_audit", "--synthetic", "--n", "300",
                                    "--min-samples", "30"], cwd=COMPETITION_DIR, capture_output=True, text=True, check=True)
            self.assertEqual(out.stdout, again.stdout)

    def test_cli_errors_fail_closed(self) -> None:
        bad = subprocess.run([sys.executable, "-m", "src.fairness_audit", "--csv", "no/such/train.csv"],
                             cwd=COMPETITION_DIR, capture_output=True, text=True)
        self.assertEqual(bad.returncode, 2)
        self.assertNotIn("/Users/", bad.stderr)
        zero = subprocess.run([sys.executable, "-m", "src.fairness_audit", "--synthetic", "--min-samples", "0"],
                              cwd=COMPETITION_DIR, capture_output=True, text=True)
        self.assertEqual(zero.returncode, 2)


def _judge(steps):
    with tempfile.TemporaryDirectory() as tmp:
        scen = Path(tmp) / "s.json"
        scen.write_text(json.dumps({"steps": steps}), encoding="utf-8")
        out = subprocess.run([NODE, str(V41_HARNESS), str(WEB_DIR), str(scen)], capture_output=True, text=True, check=True)
    return json.loads(out.stdout)


@unittest.skipUnless(NODE, "node not installed")
class TestCostCalculator(unittest.TestCase):
    def _costs(self, pets):
        out = subprocess.run([NODE, "-e", "const j=require(process.argv[1]);"
                              "console.log(JSON.stringify(JSON.parse(process.argv[2]).map(p=>j.computeCosts(p))));",
                              str(JUDGE_JS), json.dumps(pets)], capture_output=True, text=True, check=True)
        return json.loads(out.stdout)

    def test_formula_and_clamping(self) -> None:
        a = self._costs([100, 1000, 10000])
        for r in a:
            self.assertEqual(r["edge"]["total"], 0)
        lo, mid, hi = a
        self.assertEqual(lo["pets"], 100)
        self.assertEqual(hi["inferences"], 10000 * hi["assumptions"]["inferences_per_pet"])
        per_call = hi["assumptions"]["vlm_usd_per_call"]
        self.assertAlmostEqual(per_call, 1800 / 1e6 * 0.15 + 600 / 1e6 * 0.60 + 0.0002, places=12)
        self.assertAlmostEqual(hi["vlm"]["total"], hi["inferences"] * per_call + hi["assumptions"]["vlm_backend_usd_month"], places=9)
        self.assertGreater(hi["vlm"]["total"], mid["vlm"]["total"])
        self.assertEqual(lo["gpu"]["total"], hi["gpu"]["total"])  # always-on GPU is a flat monthly bill
        self.assertGreater(lo["gpu"]["total"], 0)

    def test_clamp_rejects_non_finite(self) -> None:
        out = subprocess.run([NODE, "-e", "const j=require(process.argv[1]);console.log(JSON.stringify("
                              "['50','100','2500.7','10000','99999','-5','abc','',null,'Infinity','NaN','1e3','0x10']"
                              ".map(v=>j.clampPets(v))));", str(JUDGE_JS)], capture_output=True, text=True, check=True)
        got = json.loads(out.stdout)
        vals = [g["value"] for g in got]
        self.assertEqual(vals, [100, 100, 2501, 10000, 10000, 100, 1000, 1000, 1000, 1000, 1000, 1000, 1000])
        self.assertEqual([g["note"] for g in got][:2], ["clamped_low", None])
        self.assertEqual(got[6]["note"], "invalid")
        self.assertEqual(got[4]["note"], "clamped_high")

    def test_dom_en_bm_slider_sync_and_no_inner_html(self) -> None:
        snaps = _judge([{"do": "pets", "id": "calc-pets-input", "value": "250"},
                        {"do": "pets", "id": "calc-pets-range", "value": "10000"},
                        {"do": "pets", "id": "calc-pets-input", "value": "abc"},
                        {"do": "lang", "to": "bm"},
                        {"do": "pets", "id": "calc-pets-input", "value": "99999"}])
        self.assertEqual(snaps[0]["input"], "250")
        self.assertEqual(snaps[0]["range"], "250")
        self.assertEqual(snaps[1]["input"], "10000")
        self.assertEqual(snaps[2]["input"], "1000")
        self.assertIn("Invalid", snaps[2]["note"])
        self.assertIn("$0.00", snaps[0]["edge"])
        bm = snaps[3]
        self.assertIn("sebulan", bm["formula"])
        self.assertIn("Dihadkan", snaps[4]["note"])
        self.assertEqual(snaps[4]["input"], "10000")
        for s in snaps:
            self.assertEqual(s["innerHtml"], [])

    def test_card_refreshes_when_async_photo_scoring_finishes(self) -> None:
        snaps = _judge([{"do": "card"}, {"do": "photoScored", "prob": "41.0%", "tip": "Promote photo #2 to cover (-4.0 pts)"}])
        self.assertIn("62.5%", snaps[0]["card"]["risk"])
        self.assertIn("41.0%", snaps[1]["card"]["risk"])
        self.assertEqual(snaps[1]["card"]["tips"][0], "Promote photo #2 to cover (-4.0 pts)")
        app = (WEB_DIR / "app.js").read_text(encoding="utf-8")
        # Both the upload and the "Make cover" paths re-render first, then notify the hooks.
        for fn in ("async function analyzeLocalPhotos", "function promoteCover"):
            body = app[app.index(fn):]
            body = body[: body.index("\n  }\n")]
            self.assertLess(body.rindex("renderPrediction();"), body.index("notifyPhotoScored();"), fn)
        notify = app[app.index("function notifyPhotoScored"):]
        notify = notify[: notify.index("\n  }\n")]
        self.assertIn("for (const fn of window.FurGoodApp.onPhotoScored)", notify)
        self.assertIn("onPhotoScored: [],", app)

    def test_section9_is_save_as_pdf_copy_and_calc_row_names_deployed_bundle(self) -> None:
        html = (WEB_DIR / "index.html").read_text(encoding="utf-8")
        self.assertIn('<h2 id="h-action">9. Shelter Action Card (Save as PDF)</h2>', html)
        self.assertIn('id="action-save-pdf">Save as PDF</button>', html)
        out = subprocess.run([NODE, "-e", "const j=require(process.argv[1]);console.log(JSON.stringify({ui:j.UI_TEXT,s:j.STRINGS}));",
                              str(JUDGE_JS)], capture_output=True, text=True, check=True)
        d = json.loads(out.stdout)
        self.assertEqual(d["ui"]["h-action"], ["9. Shelter Action Card (Save as PDF)", "9. Kad Tindakan Perlindungan (Simpan sebagai PDF)"])
        self.assertEqual(d["ui"]["action-save-pdf"], ["Save as PDF", "Simpan sebagai PDF"])
        self.assertNotIn("action-print", d["ui"])
        for text in [html] + [v for pair in d["ui"].values() for v in pair] + list(d["s"]["en"].values()):
            self.assertNotRegex(text, r"\bPrintable\b|\bPrint /|Boleh Cetak|Cetak /")
        self.assertIn("no print service, merchandise, warehousing or shipping", d["ui"]["action-intro"][0])
        for doc in ("v4_writeup_draft.md", "v4_video_storyboard.md"):
            self.assertNotRegex((DOCS / doc).read_text(encoding="utf-8"), r"Printable|[Pp]rint or save|print preview")
        self.assertIn("v4_student deployed", d["s"]["en"]["calc.edge"])
        self.assertIn("Micro-CNN gate passed", d["s"]["en"]["calc.edge"])
        self.assertIn("v4_student", d["s"]["bm"]["calc.edge"])
        self.assertIn("lulus get", d["s"]["bm"]["calc.edge"])

    def test_action_card_builds_from_form_en_bm(self) -> None:
        snaps = _judge([{"do": "card"}, {"do": "lang", "to": "bm"}, {"do": "card"}, {"do": "savePdf"}])
        en, bm = snaps[0]["card"], snaps[2]["card"]
        self.assertIn("Shelter Dog #104", en["title"])
        self.assertIn("62.5%", en["risk"])
        self.assertTrue(any("vaccinat" in x.lower() for x in en["todo"]))
        self.assertTrue(any("Add a clearer photo" in x for x in en["tips"]))
        self.assertIn("Kad Tindakan", bm["heading"])
        self.assertIn("(high urgency)", en["risk"])
        self.assertIn("(keutamaan tinggi)", bm["risk"])
        self.assertTrue(any("vaksin" in x.lower() for x in bm["todo"]))
        self.assertEqual(snaps[3]["printed"], 1)  # Save as PDF opens the browser dialog once
        self.assertFalse(snaps[0]["cardHidden"])
        for s in snaps:
            self.assertEqual(s["innerHtml"], [])


class TestV41WebHygiene(unittest.TestCase):
    def test_favicon_is_data_uri_and_csp_unchanged(self) -> None:
        html = (WEB_DIR / "index.html").read_text(encoding="utf-8")
        self.assertRegex(html, r'<link rel="icon" href="data:image/svg\+xml,[^"]+"')
        self.assertIn("img-src 'self' data: blob:", html)
        self.assertNotIn("unsafe-inline", html)
        self.assertNotRegex(html, r"\sstyle=")
        self.assertNotRegex(html, r"https?://(?!www\.w3\.org/2000/svg)")
        self.assertIn('src="judge_v41.js"', html)
        self.assertGreater(html.index('src="judge_v41.js"'), html.index('src="shelter_v4.js"'))

    def test_judge_js_is_offline_and_textcontent_only(self) -> None:
        src = JUDGE_JS.read_text(encoding="utf-8")
        self.assertNotRegex(src, r"https?://")
        for banned in ("fetch(", "XMLHttpRequest", "eval(", "new Function", "document.write", "innerHTML",
                       "insertAdjacentHTML", "outerHTML", "localStorage", "sessionStorage", "sendBeacon", "WebSocket"):
            self.assertNotIn(banned, src, banned)

    def test_card_min_width_and_print_css(self) -> None:
        css = (WEB_DIR / "styles.css").read_text(encoding="utf-8")
        card = re.search(r"\n\.card \{([^}]*)\}", css).group(1)
        self.assertIn("min-width: 0", card)
        self.assertRegex(css, r"\.grid-2 > \*,[^{]*\{[^}]*min-width: 0")
        self.assertIn("@media print", css)
        self.assertIn("@page", css)
        self.assertIn("size: A4", css)


class TestV41Docs(unittest.TestCase):
    def test_no_placeholder_left_anywhere_in_the_competition(self) -> None:
        for path in COMPETITION_DIR.rglob("*"):
            if path.is_file() and path.suffix in {".md", ".py", ".js", ".html", ".json", ".ipynb", ".css", ".txt"}:
                self.assertNotIn(PLACEHOLDER, path.read_text(encoding="utf-8", errors="replace"), str(path.name))

    def test_synced_t4_artifacts_agree_and_hold_no_private_data(self) -> None:
        fair = json.loads((DOCS / "fairness_audit_v4.json").read_text(encoding="utf-8"))
        report = (DOCS / "v4_cv_report.md").read_text(encoding="utf-8")
        ov = fair["overall"]
        self.assertEqual((fair["n_records"], fair["data_source"], fair["schema"]), (14993, "kaggle_historical_csv", fa.SCHEMA))
        # Same OOF predictions: the audit's overall AUC / Macro-F1 / Brier equal the report's v4 row.
        self.assertIn(f"| group | {ov['roc_auc']:.4f} | {ov['macro_f1']:.4f} | {ov['brier']:.4f} |", report)
        md = (DOCS / "fairness_audit_v4.md").read_text(encoding="utf-8")
        self.assertIn(f"Overall: ROC-AUC {ov['roc_auc']:.4f}, Macro-F1 {ov['macro_f1']:.4f}, Brier {ov['brier']:.4f}, "
                      f"ECE {ov['ece']:.4f}", md)
        self.assertEqual(fair["guards"]["ece_bins"], 10)
        for name in T4_ARTIFACTS:
            text = (DOCS / name).read_text(encoding="utf-8")
            self.assertNotRegex(text, r"/Users/|/home/|/kaggle/|C:\\", name)
            self.assertNotRegex(text, r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+\.[A-Za-z]{2,}", name)
            self.assertNotRegex(text, r"\b[0-9a-f]{32}\b", name)  # RescuerID / PetID hashes
        git = shutil.which("git")
        if git:
            tracked = subprocess.run([git, "ls-files"], cwd=str(COMPETITION_DIR), capture_output=True, text=True, check=True).stdout
            for banned in ("oof_predictions.csv", "train.csv"):
                self.assertNotIn(banned, [Path(p).name for p in tracked.splitlines()])

    def test_writeup_quotes_the_real_t4_run_verbatim_and_is_under_1500_words(self) -> None:
        text = (DOCS / "v4_writeup_draft.md").read_text(encoding="utf-8")
        words = len(re.findall(r"\S+", text))
        self.assertLessEqual(words, 1500)
        self.assertNotIn(PLACEHOLDER, text)
        gate = json.loads((DOCS / "v4_promotion_gate.json").read_text(encoding="utf-8"))
        fair = json.loads((DOCS / "fairness_audit_v4.json").read_text(encoding="utf-8"))
        report = (DOCS / "v4_cv_report.md").read_text(encoding="utf-8")
        rows = re.findall(r"\| group \| (0\.\d{4}) \| (0\.\d{4}) \| (0\.\d{4}) \| (0\.\d{4}) \|", report)
        self.assertEqual(len(rows), 2)
        (v3_auc, v3_f1, v3_brier, v3_ece), (v4_auc, v4_f1, v4_brier, v4_ece) = rows
        # The paired table is copied cell for cell from the report.
        for label, a, b in (("ROC-AUC", v3_auc, v4_auc), ("Macro-F1", v3_f1, v4_f1), ("Brier", v3_brier, v4_brier),
                            ("ECE (5 bins, report)", v3_ece, v4_ece)):
            self.assertIn(f"| {label} | {a} | {b} |", text)
        self.assertIn(f"**{gate['decision']}**", text)
        self.assertIn(f"{sum(c['passed'] for c in gate['checks'])} of {len(gate['checks'])} checks passed", text)
        self.assertIn("| Listings with a decoded cover | 14,652 | 14,652 |", text)
        self.assertIn("| Exported student bytes | n/a | 27,072 |", text)
        self.assertIn("| Full bundle bytes | n/a | 157,912 |", text)
        # The audit's 10-bin ECE and the report's 5-bin ECE are both stated and explained.
        ov = fair["overall"]
        self.assertIn(f"| Overall GroupCV ROC-AUC / ECE (10 bins) | {ov['roc_auc']:.4f} / {ov['ece']:.4f} |", text)
        self.assertIn("5 equal-width bins", text)
        # Every flagged and every suppressed subgroup is named honestly.
        for dim in fair["dimensions"].values():
            for g in dim["flagged_groups"]:
                self.assertIn(g, text)
            for g in dim["groups"]:
                if g["status"] == "insufficient_sample":
                    self.assertIn(g["group"], text)
        # Every 4-decimal metric in the writeup is printed by a real artifact (or is the
        # paired AUC difference); nothing is typed from memory.
        allowed = _artifact_numbers() | {f"{float(v4_auc) - float(v3_auc):.4f}"}
        for num in re.findall(r"(?<![\d.$])0\.\d{4}(?!\d)", text):  # $ prices are not metrics
            self.assertIn(num, allowed, num)

    def test_storyboard_is_150_seconds_and_quotes_the_real_run(self) -> None:
        text = (DOCS / "v4_video_storyboard.md").read_text(encoding="utf-8")
        self.assertNotIn(PLACEHOLDER, text)
        gate = json.loads((DOCS / "v4_promotion_gate.json").read_text(encoding="utf-8"))
        fair = json.loads((DOCS / "fairness_audit_v4.json").read_text(encoding="utf-8"))
        self.assertIn(gate["decision"], text)
        self.assertIn(f"{fair['overall']['roc_auc']:.4f} GroupCV ROC-AUC against {gate['threshold_group_auc']:.4f}", text)
        self.assertIn(f"10-bin ECE {fair['overall']['ece']:.4f}", text)
        for dim in fair["dimensions"].values():
            for g in dim["flagged_groups"]:
                self.assertIn(g, text)
        allowed = _artifact_numbers()
        for num in re.findall(r"(?<![\d.$])0\.\d{4}(?!\d)", text):  # $ prices are not metrics
            self.assertIn(num, allowed, num)
        ends = [int(a) * 60 + int(b) for a, b in re.findall(r"\| \d+:\d\d-(\d+):(\d\d) \|", text)]
        self.assertTrue(ends)
        self.assertEqual(max(ends), 150)

    def test_no_pii_or_local_paths_in_new_files(self) -> None:
        files = [DOCS / "v4_writeup_draft.md", DOCS / "v4_video_storyboard.md", JUDGE_JS, DOCS / "v4_cv_report.md",
                 DOCS / "fairness_audit_v4.md", DOCS / "fairness_audit_v4.json", DOCS / "v4_promotion_gate.json",
                 COMPETITION_DIR / "src" / "fairness_audit.py", V41_HARNESS]
        for f in files:
            text = f.read_text(encoding="utf-8")
            self.assertNotRegex(text, r"/Users/|/home/|C:\\\\Users", f.name)
            self.assertNotRegex(text, r"[A-Za-z0-9._%+-]+@(?!media|page|keyframes)[A-Za-z0-9-]+\.[A-Za-z]{2,}", f.name)


if __name__ == "__main__":
    unittest.main()
