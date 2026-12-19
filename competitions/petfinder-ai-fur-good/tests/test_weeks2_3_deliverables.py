"""Tests for Weeks 2-3 deliverables: weight export, JS parity, web data, notebook, and docs."""

from __future__ import annotations

import csv
import json
import shutil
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


class TestWeightExportAndParity(unittest.TestCase):
    def test_export_synthetic_flags_data_source_and_banner(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            out_dir = Path(tmpdir)
            summary = ew.export_all(web_data_dir=out_dir, force_synthetic=True, n_samples=120)
            self.assertEqual(summary["data_source"], "synthetic_fixture")
            self.assertTrue(summary["is_synthetic"])
            self.assertIn("SYNTHETIC_VERIFICATION_ONLY", summary["verification_tag"])

            weights = json.loads((out_dir / "model_weights.json").read_text(encoding="utf-8"))
            cost = json.loads((out_dir / "cost_summary.json").read_text(encoding="utf-8"))
            self.assertEqual(weights["data_source"], "synthetic_fixture")
            self.assertTrue(weights["is_synthetic"])
            self.assertIsNotNone(weights["banner_message"])
            self.assertIn("architectures", cost)
            self.assertTrue((out_dir / "fallback_bundle.js").exists())

    def test_export_real_csv_clears_synthetic_banner(self) -> None:
        rows = mp.generate_synthetic_dataset(n_samples=80, seed=19)
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            csv_path = tmp / "train.csv"
            with csv_path.open("w", encoding="utf-8", newline="") as handle:
                writer = csv.DictWriter(handle, fieldnames=list(rows[0].keys()))
                writer.writeheader()
                writer.writerows(rows)

            out_dir = tmp / "web_data"
            summary = ew.export_all(web_data_dir=out_dir, data_path=csv_path, n_splits=4)
            self.assertEqual(summary["data_source"], "kaggle_historical_csv")
            self.assertFalse(summary["is_synthetic"])

            weights = json.loads((out_dir / "model_weights.json").read_text(encoding="utf-8"))
            self.assertEqual(weights["data_source"], "kaggle_historical_csv")
            self.assertFalse(weights["is_synthetic"])
            self.assertIsNone(weights["banner_message"])

            max_diff = ew.verify_python_export_parity(rows, weights, backend="auto", atol=1e-5)
            self.assertLessEqual(max_diff, 1e-5)

    def test_committed_web_data_bundles_valid_and_flagged_synthetic(self) -> None:
        weights_path = COMPETITION_DIR / "web" / "data" / "model_weights.json"
        cost_path = COMPETITION_DIR / "web" / "data" / "cost_summary.json"
        self.assertTrue(weights_path.exists())
        self.assertTrue(cost_path.exists())

        raw_bytes = weights_path.read_bytes()
        self.assertLess(len(raw_bytes), 50_000)

        weights = json.loads(raw_bytes.decode("utf-8"))
        self.assertEqual(weights["schema_version"], "1.0")
        self.assertEqual(weights["data_source"], "synthetic_fixture")
        self.assertTrue(weights["is_synthetic"])
        self.assertIn("SYNTHETIC_VERIFICATION_ONLY", weights["verification_tag"])
        self.assertIsNotNone(weights["banner_message"])
        self.assertEqual(len(weights["weights"]), len(mp.FEATURE_NAMES))

        cost = json.loads(cost_path.read_text(encoding="utf-8"))
        self.assertEqual(cost["assumptions"]["mau"], 1000)
        self.assertEqual(len(cost["architectures"]), 3)


class TestJavaScriptParityAndAntiAbuse(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "Node.js not installed")
    def test_node_syntax_python_js_parity_and_anti_abuse_guard(self) -> None:
        app_js = COMPETITION_DIR / "web" / "app.js"
        fallback_js = COMPETITION_DIR / "web" / "data" / "fallback_bundle.js"
        subprocess.run(["node", "--check", str(app_js)], check=True)
        subprocess.run(["node", "--check", str(fallback_js)], check=True)

        artifact = json.loads(
            (COMPETITION_DIR / "web" / "data" / "model_weights.json").read_text(encoding="utf-8")
        )
        samples = mp.generate_synthetic_dataset(n_samples=30, seed=77)[:10]
        no_img_case = dict(samples[0])
        for k in ("ImageBrightness", "ImageSharpness", "ImageAspectRatio"):
            no_img_case.pop(k, None)
        no_img_case["Description"] = ""
        no_img_case["PhotoAmt"] = 0
        samples.append(no_img_case)

        py_scores = [mp.score_single_record(row, artifact) for row in samples]

        node_script = r"""
const fs = require("fs");
const app = require(process.argv[1]);
const payload = JSON.parse(fs.readFileSync(0, "utf8"));
const scores = payload.samples.map((r) => app.scoreListing(r, payload.artifact));

const guard = new app.AntiAbuseGuard({ maxRequestsPerWindow: 2, windowMs: 30000 });
const vHoney = guard.evaluatePledge({ honeypot: "bot", amountUsd: 10, careTier: "vaccination", note: "hi" }, 1000);
const vOk = guard.evaluatePledge({ honeypot: "", amountUsd: 12, careTier: "vaccination", note: "good luck" }, 1001);
const vDup = guard.evaluatePledge({ honeypot: "", amountUsd: 12, careTier: "vaccination", note: "good luck" }, 1002);
const vXss = guard.evaluatePledge({ honeypot: "", amountUsd: 15, careTier: "vaccination", note: "<script>x</script>safe" }, 1003);
const vRate = guard.evaluatePledge({ honeypot: "", amountUsd: 20, careTier: "vaccination", note: "third" }, 1004);

console.log(JSON.stringify({
  scores,
  guardResults: { vHoney, vOk, vDup, vXss, vRate }
}));
"""
        proc = subprocess.run(
            ["node", "-e", node_script, str(app_js)],
            input=json.dumps({"samples": samples, "artifact": artifact}),
            text=True,
            capture_output=True,
            check=True,
        )
        out = json.loads(proc.stdout)
        js_scores = out["scores"]
        for py_res, js_res in zip(py_scores, js_scores):
            self.assertEqual(py_res["urgency_tier"], js_res["urgency_tier"])
            self.assertAlmostEqual(
                py_res["urgency_probability"], js_res["urgency_probability"], delta=1e-6
            )

        g = out["guardResults"]
        self.assertEqual(g["vHoney"]["status"], "blocked")
        self.assertEqual(g["vOk"]["status"], "allowed")
        self.assertEqual(g["vDup"]["status"], "blocked")
        self.assertEqual(g["vXss"]["status"], "flagged")
        self.assertEqual(g["vXss"]["sanitizedNote"], "safe")
        self.assertEqual(g["vRate"]["status"], "blocked")


class TestNotebookAndDocs(unittest.TestCase):
    def test_notebook_valid_nbformat_v4(self) -> None:
        nb_path = COMPETITION_DIR / "notebooks" / "petfinder_ai_fur_good_pipeline.ipynb"
        self.assertTrue(nb_path.exists())
        nb = json.loads(nb_path.read_text(encoding="utf-8"))
        self.assertEqual(nb.get("nbformat"), 4)
        self.assertGreaterEqual(nb.get("nbformat_minor", 0), 0)
        cells = nb.get("cells", [])
        self.assertGreaterEqual(len(cells), 8)

        md_cells = [c for c in cells if c.get("cell_type") == "markdown"]
        code_cells = [c for c in cells if c.get("cell_type") == "code"]
        self.assertGreaterEqual(len(md_cells), 4)
        self.assertGreaterEqual(len(code_cells), 5)

        joined_source = "\n".join("".join(c.get("source", [])) for c in cells)
        self.assertIn("/kaggle/input", joined_source)
        self.assertIn("data/raw/train.csv", joined_source)
        self.assertIn("SYNTHETIC", joined_source)
        self.assertIn("verify_python_export_parity", joined_source)
        self.assertIn("compare_architectures", joined_source)

    def test_writeup_word_count_and_compliance_markers(self) -> None:
        writeup_path = COMPETITION_DIR / "docs" / "writeup_draft.md"
        self.assertTrue(writeup_path.exists())
        text = writeup_path.read_text(encoding="utf-8")
        word_count = len(text.split())
        self.assertLessEqual(
            word_count, 1500, f"Writeup exceeds 1,500-word limit: {word_count} words"
        )
        self.assertGreaterEqual(word_count, 500)
        self.assertIn("[FILL_AFTER_REAL_CV]", text)
        self.assertIn("CC BY 4.0", text)
        self.assertIn("MIT", text)
        self.assertIn("SIMULATED PAYMENT HOOK", text)

    def test_demo_video_script_exists_and_under_3_minutes(self) -> None:
        script_path = COMPETITION_DIR / "docs" / "demo_video_script.md"
        self.assertTrue(script_path.exists())
        text = script_path.read_text(encoding="utf-8")
        self.assertIn("<= 3:00", text)
        self.assertIn("1,000-MAU", text)
        self.assertIn("Anti-Abuse", text)


if __name__ == "__main__":
    unittest.main()
