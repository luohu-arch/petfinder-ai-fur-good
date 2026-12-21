"""Tests for Weeks 2-3 deliverables & cross-review fixes (export, Unicode JS parity, read-only Kaggle dry-run, docs)."""

from __future__ import annotations

import csv
import json
import os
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
from src import model_pipeline as mp  # noqa: E402

FORBIDDEN_PATH_PATTERN = re.compile("|".join(re.escape(m) for m in ew.FORBIDDEN_PATH_MARKERS))


class TestWeightExportAndParity(unittest.TestCase):
    def test_export_synthetic_flags_data_source_and_zero_abs_paths(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            out_dir = Path(tmpdir)
            summary = ew.export_all(web_data_dir=out_dir, force_synthetic=True, n_samples=120)
            self.assertEqual(summary["data_source"], "synthetic_fixture")
            self.assertTrue(summary["is_synthetic"])
            self.assertIn("SYNTHETIC_VERIFICATION_ONLY", summary["verification_tag"])

            for fname in ("model_weights.json", "cost_summary.json", "fallback_bundle.js"):
                text = (out_dir / fname).read_text(encoding="utf-8")
                self.assertIsNone(
                    FORBIDDEN_PATH_PATTERN.search(text),
                    f"Absolute path leaked in {fname}",
                )

            weights = json.loads((out_dir / "model_weights.json").read_text(encoding="utf-8"))
            self.assertEqual(weights["data_source"], "synthetic_fixture")
            self.assertTrue(weights["is_synthetic"])
            self.assertIsNotNone(weights["banner_message"])
            self.assertIn("image_features_trained", weights)

    def test_export_real_csv_clears_synthetic_banner_and_leaks_no_paths(self) -> None:
        rows = mp.generate_synthetic_dataset(n_samples=80, seed=19)
        for r in rows:
            for col in ("ImageBrightness", "ImageSharpness", "ImageAspectRatio"):
                r.pop(col, None)
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            csv_path = tmp / "train.csv"
            with csv_path.open("w", encoding="utf-8-sig", newline="") as handle:
                writer = csv.DictWriter(handle, fieldnames=list(rows[0].keys()))
                writer.writeheader()
                writer.writerows(rows)

            out_dir = tmp / "web_data"
            summary = ew.export_all(web_data_dir=out_dir, data_path=csv_path, n_splits=4)
            self.assertEqual(summary["data_source"], "kaggle_historical_csv")
            self.assertFalse(summary["is_synthetic"])
            self.assertFalse(summary["image_features_trained"])

            raw_weights = (out_dir / "model_weights.json").read_text(encoding="utf-8")
            raw_fallback = (out_dir / "fallback_bundle.js").read_text(encoding="utf-8")
            self.assertIsNone(FORBIDDEN_PATH_PATTERN.search(raw_weights))
            self.assertIsNone(FORBIDDEN_PATH_PATTERN.search(raw_fallback))
            self.assertNotIn("train.csv", raw_weights)

            weights = json.loads(raw_weights)
            self.assertEqual(weights["data_source"], "kaggle_historical_csv")
            self.assertFalse(weights["is_synthetic"])
            self.assertFalse(weights["image_features_trained"])
            self.assertIsNone(weights["banner_message"])

            max_diff = ew.verify_python_export_parity(rows, weights, backend="auto", atol=1e-5)
            self.assertLessEqual(max_diff, 1e-5)

    def test_committed_web_data_bundles_valid_for_either_synthetic_or_real(self) -> None:
        weights_path = COMPETITION_DIR / "web" / "data" / "model_weights.json"
        cost_path = COMPETITION_DIR / "web" / "data" / "cost_summary.json"
        fallback_path = COMPETITION_DIR / "web" / "data" / "fallback_bundle.js"
        for p in (weights_path, cost_path, fallback_path):
            self.assertTrue(p.exists())
            text = p.read_text(encoding="utf-8")
            self.assertIsNone(
                FORBIDDEN_PATH_PATTERN.search(text), f"Absolute path found in {p.name}"
            )

        raw_bytes = weights_path.read_bytes()
        # v2 compact ensemble budget (static JSON, $0 per-inference server cost)
        self.assertLessEqual(len(raw_bytes), 350_000)

        weights = json.loads(raw_bytes.decode("utf-8"))
        self.assertIn("image_features_trained", weights)
        if weights["is_synthetic"]:
            self.assertEqual(weights["data_source"], "synthetic_fixture")
            self.assertIn("SYNTHETIC_VERIFICATION_ONLY", weights["verification_tag"])
            self.assertIsNotNone(weights["banner_message"])
        else:
            self.assertEqual(weights["data_source"], "kaggle_historical_csv")
            if weights.get("deployable_stage") == "v4_student":
                # A v4 bundle carries its own tag and may ship only behind a passed T4 gate.
                self.assertEqual(weights["verification_tag"], "KAGGLE_HISTORICAL_CSV_TRAINED_V4_CANDIDATE")
                gate = weights["metadata"]["v4_gate"]
                self.assertIs(gate["promoted"], True)
                self.assertEqual(gate["decision"], "PROMOTE_V4_STUDENT")
                self.assertGreater(gate["group_auc"], gate["threshold_group_auc"])
            else:
                self.assertEqual(weights["verification_tag"], "KAGGLE_HISTORICAL_CSV_TRAINED")
            self.assertIsNone(weights["banner_message"])

        if str(weights.get("schema_version", "1")).startswith(("2", "3")):
            self.assertEqual(len(weights["linear"]["coef"]), len(weights["feature_names"]))
            has_img = any(n.startswith("img_") for n in weights["feature_names"])
            self.assertEqual(has_img, weights["image_features_trained"])
        else:
            expected_len = (
                len(mp.FEATURE_NAMES)
                if weights["image_features_trained"]
                else len(mp.TABULAR_AND_TEXT_FEATURE_NAMES)
            )
            self.assertEqual(len(weights["weights"]), expected_len)

        cost = json.loads(cost_path.read_text(encoding="utf-8"))
        self.assertEqual(cost["assumptions"]["mau"], 1000)
        self.assertEqual(len(cost["architectures"]), 4)


class TestJavaScriptParityAndAntiAbuse(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "Node.js not installed")
    def test_node_syntax_unicode_parity_image_guard_and_anti_abuse(self) -> None:
        app_js = COMPETITION_DIR / "web" / "app.js"
        fallback_js = COMPETITION_DIR / "web" / "data" / "fallback_bundle.js"
        subprocess.run(["node", "--check", str(app_js)], check=True)
        subprocess.run(["node", "--check", str(fallback_js)], check=True)

        # v1 scoreListing parity is checked on a freshly trained v1 artifact (the
        # committed model_weights.json is the v2 ensemble, covered in test_v2.py).
        artifact = mp.run_pipeline(
            mp.generate_synthetic_dataset(n_samples=120, seed=31),
            is_synthetic=True,
            data_source="synthetic_fixture",
            n_splits=4,
            seed=31,
            backend="stdlib",
        )["exportable_artifact"]

        # Build test cases including ASCII, CJK, accented, emoji, Malay, and missing image/text
        base_rows = mp.generate_synthetic_dataset(n_samples=30, seed=77)[:6]
        unicode_descriptions = [
            "ADOPT中文",
            "healthy狗",
            "short 🐶🐶🐶🐶🐶",
            "adoptá",
            "  Kucing comel sihat dan manja, sudah divaksin, sila adopt hari ini! 🐱\u00A0",
            "",
        ]
        samples = list(base_rows)
        for desc in unicode_descriptions:
            row = dict(base_rows[0])
            row["Description"] = desc
            samples.append(row)

        no_img_case = dict(base_rows[1])
        for k in ("ImageBrightness", "ImageSharpness", "ImageAspectRatio"):
            no_img_case.pop(k, None)
        no_img_case["PhotoAmt"] = 0
        samples.append(no_img_case)

        py_scores = [mp.score_single_record(row, artifact) for row in samples]

        # Also build a tabular-only artifact to verify JS ignores image sliders cleanly
        tab_rows = mp.generate_synthetic_dataset(n_samples=100, seed=13)
        for r in tab_rows:
            for col in ("ImageBrightness", "ImageSharpness", "ImageAspectRatio"):
                r.pop(col, None)
        tab_artifact = mp.run_pipeline(
            tab_rows,
            is_synthetic=True,
            data_source="synthetic_fixture",
            n_splits=4,
            seed=13,
            backend="stdlib",
        )["exportable_artifact"]

        node_script = r"""
const fs = require("fs");
const app = require(process.argv[1]);
const payload = JSON.parse(fs.readFileSync(0, "utf8"));
const scores = payload.samples.map((r) => app.scoreListing(r, payload.artifact));

// Verify tabular-only artifact produces 0.0 change when image sliders vary
const tabBase = Object.assign({}, payload.tabSample);
delete tabBase.ImageBrightness;
delete tabBase.ImageSharpness;
delete tabBase.ImageAspectRatio;
const tabP0 = app.scoreListing(tabBase, payload.tabArtifact).urgency_probability;
const tabP1 = app.scoreListing(
  Object.assign({}, tabBase, { ImageBrightness: 0.9, ImageSharpness: 0.05, ImageAspectRatio: 2.0 }),
  payload.tabArtifact
).urgency_probability;

// AntiAbuseGuard tests including explicit 0 option and non-XSS "script" prose
const guard = new app.AntiAbuseGuard({ maxRequestsPerWindow: 2, windowMs: 30000 });
const vHoney = guard.evaluatePledge({ honeypot: "bot", amountUsd: 10, careTier: "vaccination", note: "hi" }, 1000);
const vOk = guard.evaluatePledge({ honeypot: "", amountUsd: 12, careTier: "vaccination", note: "Vet prescription script ready for this sweet pup!" }, 1001);
const vDup = guard.evaluatePledge({ honeypot: "", amountUsd: 12, careTier: "vaccination", note: "Vet prescription script ready for this sweet pup!" }, 1002);
const vXss = guard.evaluatePledge({ honeypot: "", amountUsd: 15, careTier: "vaccination", note: "<script>x</script>safe" }, 1003);
const vRate = guard.evaluatePledge({ honeypot: "", amountUsd: 20, careTier: "vaccination", note: "third" }, 1004);

const guardNoDup = new app.AntiAbuseGuard({ duplicateWindowMs: 0, maxRequestsPerWindow: 5 });
const nd1 = guardNoDup.evaluatePledge({ honeypot: "", amountUsd: 10, careTier: "vaccination", note: "same" }, 2000);
const nd2 = guardNoDup.evaluatePledge({ honeypot: "", amountUsd: 10, careTier: "vaccination", note: "same" }, 2001);

console.log(JSON.stringify({
  scores,
  tabDiff: Math.abs(tabP0 - tabP1),
  guardResults: { vHoney, vOk, vDup, vXss, vRate, nd1, nd2 }
}));
"""
        proc = subprocess.run(
            ["node", "-e", node_script, str(app_js)],
            input=json.dumps(
                {
                    "samples": samples,
                    "artifact": artifact,
                    "tabArtifact": tab_artifact,
                    "tabSample": tab_rows[0],
                }
            ),
            text=True,
            capture_output=True,
            check=True,
        )
        out = json.loads(proc.stdout)
        js_scores = out["scores"]
        for idx, (py_res, js_res) in enumerate(zip(py_scores, js_scores)):
            self.assertEqual(py_res["urgency_tier"], js_res["urgency_tier"], f"Tier mismatch at {idx}")
            self.assertAlmostEqual(
                py_res["urgency_probability"],
                js_res["urgency_probability"],
                delta=1e-9,
                msg=f"Parity mismatch at sample {idx}: desc={samples[idx]['Description']!r}",
            )

        self.assertEqual(out["tabDiff"], 0.0)

        g = out["guardResults"]
        self.assertEqual(g["vHoney"]["status"], "blocked")
        # Plain prose containing the word "script" must NOT be falsely flagged as XSS
        self.assertEqual(g["vOk"]["status"], "allowed")
        self.assertEqual(g["vDup"]["status"], "blocked")
        self.assertEqual(g["vXss"]["status"], "flagged")
        self.assertEqual(g["vXss"]["sanitizedNote"], "safe")
        self.assertEqual(g["vRate"]["status"], "blocked")
        # Explicit duplicateWindowMs: 0 honored via nullish coalescing
        self.assertEqual(g["nd1"]["status"], "allowed")
        self.assertEqual(g["nd2"]["status"], "allowed")

    def test_index_html_fail_closed_banner_pill_and_csp(self) -> None:
        html = (COMPETITION_DIR / "web" / "index.html").read_text(encoding="utf-8")
        # Fail-closed: #synthetic-banner must NOT carry hidden class in HTML
        self.assertIn('id="synthetic-banner" class="banner banner-warning"', html)
        self.assertIn('id="score-synthetic-pill" class="pill pill-sim">SYNTHETIC DEMO WEIGHTS<', html)
        # Strict CSP meta tag present
        self.assertIn('http-equiv="Content-Security-Policy"', html)
        self.assertIn("script-src 'self'", html)


class TestNotebookAndDocs(unittest.TestCase):
    def test_notebook_valid_nbformat_v4_and_cleared_outputs(self) -> None:
        nb_path = COMPETITION_DIR / "notebooks" / "petfinder_ai_fur_good_pipeline.ipynb"
        self.assertTrue(nb_path.exists())
        nb = json.loads(nb_path.read_text(encoding="utf-8"))
        self.assertEqual(nb.get("nbformat"), 4)
        cells = nb.get("cells", [])
        self.assertGreaterEqual(len(cells), 8)

        for cell in cells:
            if cell.get("cell_type") == "code":
                self.assertEqual(cell.get("outputs"), [])
                self.assertIsNone(cell.get("execution_count"))

        joined_source = "\n".join("".join(c.get("source", [])) for c in cells)
        self.assertIn("/kaggle/input", joined_source)
        self.assertIn("/kaggle/working", joined_source)
        self.assertIn("CORE_REQUIRED_COLUMNS", joined_source)
        self.assertIn("GroupCV", joined_source)

    def test_notebook_dry_run_against_readonly_kaggle_input_with_pawpularity_decoy(self) -> None:
        nb_path = COMPETITION_DIR / "notebooks" / "petfinder_ai_fur_good_pipeline.ipynb"
        nb = json.loads(nb_path.read_text(encoding="utf-8"))

        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            fake_input = tmp / "kaggle_input"
            fake_working = tmp / "kaggle_working"
            fake_working.mkdir(parents=True)

            # 1. Attached read-only repo copy inside /kaggle/input/kaggle-ops-repo/
            repo_src = fake_input / "kaggle-ops-repo" / "src"
            shutil.copytree(COMPETITION_DIR / "src", repo_src)

            # 2. Pawpularity decoy train.csv (alphabetically earlier! Must be skipped!)
            decoy_dir = fake_input / "petfinder-pawpularity-score"
            decoy_dir.mkdir(parents=True)
            (decoy_dir / "train.csv").write_text(
                "Id,Subject Focus,Eyes,Pawpularity\nabc,1,1,42\n", encoding="utf-8"
            )

            # 3. Valid historical PetFinder train.csv (tabular-only, BOM-prefixed)
            valid_dir = fake_input / "petfinder-adoption-prediction"
            valid_dir.mkdir(parents=True)
            rows = mp.generate_synthetic_dataset(n_samples=60, seed=9)
            for r in rows:
                for col in ("ImageBrightness", "ImageSharpness", "ImageAspectRatio"):
                    r.pop(col, None)
            with (valid_dir / "train.csv").open("w", encoding="utf-8-sig", newline="") as handle:
                writer = csv.DictWriter(handle, fieldnames=list(rows[0].keys()))
                writer.writeheader()
                writer.writerows(rows)

            # Mark fake_input tree read-only (0o555 dirs, 0o444 files)
            for p in sorted(fake_input.rglob("*"), reverse=True):
                os.chmod(p, stat.S_IRUSR | stat.S_IXUSR if p.is_dir() else stat.S_IRUSR)
            os.chmod(fake_input, stat.S_IRUSR | stat.S_IXUSR)

            try:
                runner = (
                    "import json, os, sys; from pathlib import Path; "
                    "nb = json.loads(Path(sys.argv[1]).read_text(encoding='utf-8')); "
                    "ns = {}; "
                    "[exec(''.join(c['source']), ns) for c in nb['cells'] if c['cell_type'] == 'code']"
                )
                env = dict(os.environ)
                env["KAGGLE_INPUT_ROOT"] = str(fake_input)
                env["KAGGLE_WORKING_ROOT"] = str(fake_working)
                env["PYTHONDONTWRITEBYTECODE"] = "1"
                proc = subprocess.run(
                    [sys.executable, "-c", runner, str(nb_path)],
                    cwd=str(fake_working),
                    env=env,
                    text=True,
                    capture_output=True,
                    check=True,
                )
                self.assertIn("[REAL DATA MODE]", proc.stdout)
                self.assertIn("image_features_trained=False", proc.stdout)
                self.assertIsNone(FORBIDDEN_PATH_PATTERN.search(proc.stdout))

                exported_weights = fake_working / "web_data" / "model_weights.json"
                self.assertTrue(exported_weights.exists())
                parsed = json.loads(exported_weights.read_text(encoding="utf-8"))
                self.assertEqual(parsed["data_source"], "kaggle_historical_csv")
                self.assertFalse(parsed["is_synthetic"])
                self.assertFalse(parsed["image_features_trained"])
            finally:
                # Restore write permissions so TemporaryDirectory cleans up cleanly
                os.chmod(fake_input, stat.S_IRWXU)
                for p in fake_input.rglob("*"):
                    os.chmod(p, stat.S_IRWXU if p.is_dir() else stat.S_IRUSR | stat.S_IWUSR)

    def test_notebook_standalone_offline_without_repo_src(self) -> None:
        """Runs notebook in isolated temp dir with NO repo src/ and ONLY mock Kaggle train.csv."""
        nb_path = COMPETITION_DIR / "notebooks" / "petfinder_ai_fur_good_pipeline.ipynb"
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            fake_input = tmp / "kaggle_input"
            fake_working = tmp / "kaggle_working"
            fake_working.mkdir(parents=True)

            # ONLY mock /kaggle/input/petfinder-adoption-prediction/train/train.csv (NO src/ anywhere!)
            train_dir = fake_input / "petfinder-adoption-prediction" / "train"
            train_dir.mkdir(parents=True)
            rows = mp.generate_synthetic_dataset(n_samples=60, seed=29)
            for r in rows:
                for col in ("ImageBrightness", "ImageSharpness", "ImageAspectRatio"):
                    r.pop(col, None)
            with (train_dir / "train.csv").open("w", encoding="utf-8-sig", newline="") as handle:
                writer = csv.DictWriter(handle, fieldnames=list(rows[0].keys()))
                writer.writeheader()
                writer.writerows(rows)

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
                env = dict(os.environ)
                env["KAGGLE_INPUT_ROOT"] = str(fake_input)
                env["KAGGLE_WORKING_ROOT"] = str(fake_working)
                env["PYTHONDONTWRITEBYTECODE"] = "1"
                proc = subprocess.run(
                    [sys.executable, "-c", runner, str(nb_path)],
                    cwd=str(fake_working),
                    env=env,
                    text=True,
                    capture_output=True,
                    check=True,
                )
                self.assertIn("mode=standalone_materialized", proc.stdout)
                self.assertIn("[REAL DATA MODE]", proc.stdout)
                self.assertIsNone(FORBIDDEN_PATH_PATTERN.search(proc.stdout))
                self.assertTrue((fake_working / "petfinder_src" / "src" / "model_pipeline.py").exists())
                exported = fake_working / "web_data" / "model_weights.json"
                self.assertTrue(exported.exists())
                parsed = json.loads(exported.read_text(encoding="utf-8"))
                self.assertEqual(parsed["data_source"], "kaggle_historical_csv")
                self.assertFalse(parsed["is_synthetic"])
                self.assertFalse(parsed["image_features_trained"])
            finally:
                os.chmod(fake_input, stat.S_IRWXU)
                for p in fake_input.rglob("*"):
                    os.chmod(p, stat.S_IRWXU if p.is_dir() else stat.S_IRUSR | stat.S_IWUSR)

    def test_writeup_word_count_and_compliance_markers(self) -> None:
        writeup_path = COMPETITION_DIR / "docs" / "writeup_draft.md"
        self.assertTrue(writeup_path.exists())
        text = writeup_path.read_text(encoding="utf-8")
        word_count = len(text.split())
        self.assertLessEqual(
            word_count, 1500, f"Writeup exceeds 1,500-word limit: {word_count} words"
        )
        self.assertGreaterEqual(word_count, 500)
        weights = json.loads(
            (COMPETITION_DIR / "web" / "data" / "model_weights.json").read_text(encoding="utf-8")
        )
        placeholder_re = re.compile(r"\[F" + r"ILL_[A-Z0-9_]+\]")
        if not weights["is_synthetic"]:
            self.assertIsNone(placeholder_re.search(text))
            self.assertIn("14,993", text)
            self.assertIn("0.6465", text)
            self.assertIn("0.6439", text)
        self.assertIn("https://luohu-arch.github.io/petfinder-ai-fur-good/", text)
        self.assertIn("https://github.com/luohu-arch/petfinder-ai-fur-good", text)
        self.assertIn(
            "https://www.kaggle.com/code/kaee0088/petfinder-my-ai-fur-good-classical-ml-dual-cv",
            text,
        )
        self.assertIn("https://youtu.be/JlrDgPLC3Mo", text)
        self.assertIn("## 6. Writeup & Demo Video (10%)", text)
        self.assertIn("CC BY 4.0", text)
        self.assertIn("MIT", text)
        self.assertIn("SIMULATED PAYMENT HOOK", text)

    def test_docs_consistency_and_demo_script(self) -> None:
        script_text = (COMPETITION_DIR / "docs" / "demo_video_script.md").read_text(encoding="utf-8")
        self.assertIn("<= 3:00", script_text)
        self.assertIn("sliding-window", script_text)

        data_setup = (COMPETITION_DIR / "scripts" / "DATA_SETUP.md").read_text(encoding="utf-8")
        self.assertIn("kaggle_historical_csv", data_setup)
        self.assertNotIn("data_source: real_csv", data_setup)

        arch_text = (COMPETITION_DIR / "ARCHITECTURE.md").read_text(encoding="utf-8")
        self.assertNotIn("cached_scores.json", arch_text)
        self.assertIn("$100.88", arch_text)
        self.assertIn("$10.36", arch_text)


if __name__ == "__main__":
    unittest.main()
