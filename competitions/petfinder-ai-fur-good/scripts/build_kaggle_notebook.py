#!/usr/bin/env python3
"""Builds the 100% offline standalone nbformat v4 Kaggle Notebook.

Embeds compressed (zlib + base64) exact copies of every `src/` module the
pipeline needs (v1 pipeline, cost model, exporters, and the v2 feature engine,
image-quality extractor and trainer) inside Cell 1 so the notebook runs:
  1. Locally or with the repo attached (imports `src/` directly when found), AND
  2. 100% standalone offline on Kaggle with ZERO internet and ONLY the official
     `petfinder-adoption-prediction` dataset attached (materializing `src/`
     into `/kaggle/working/petfinder_src/src/` automatically).
"""

from __future__ import annotations

import base64
import json
import textwrap
import zlib
from pathlib import Path
from typing import Dict, List

COMPETITION_DIR = Path(__file__).resolve().parent.parent
SRC_DIR = COMPETITION_DIR / "src"
DEFAULT_NOTEBOOK_PATH = (
    COMPETITION_DIR / "notebooks" / "petfinder_ai_fur_good_pipeline.ipynb"
)

EMBEDDED_FILES = (
    "__init__.py",
    "model_pipeline.py",
    "cost_model.py",
    "export_weights.py",
    "v2_features.py",
    "image_quality.py",
    "v2_train.py",
)


def encode_src_payloads(src_dir: Path = SRC_DIR) -> Dict[str, str]:
    """Compresses each src/*.py module into deterministic zlib+base64 strings."""
    payloads: Dict[str, str] = {}
    for filename in EMBEDDED_FILES:
        file_path = src_dir / filename
        raw_bytes = file_path.read_text(encoding="utf-8").encode("utf-8")
        compressed = zlib.compress(raw_bytes, level=9)
        payloads[filename] = base64.b64encode(compressed).decode("ascii")
    return payloads


def _format_payload_dict_literal(payloads: Dict[str, str]) -> str:
    lines: List[str] = ["EMBEDDED_SRC_B64 = {"]
    for name, b64_str in payloads.items():
        chunks = textwrap.wrap(b64_str, width=96)
        lines.append(f'    "{name}": (')
        for chunk in chunks:
            lines.append(f'        "{chunk}"')
        lines.append("    ),")
    lines.append("}")
    return "\n".join(lines)


def _md_cell(cell_id: str, text: str) -> Dict[str, object]:
    lines = [line + "\n" for line in text.strip("\n").splitlines()]
    if lines:
        lines[-1] = lines[-1].rstrip("\n")
    return {
        "cell_type": "markdown",
        "id": cell_id,
        "metadata": {},
        "source": lines,
    }


def _code_cell(cell_id: str, code: str) -> Dict[str, object]:
    lines = [line + "\n" for line in code.strip("\n").splitlines()]
    if lines:
        lines[-1] = lines[-1].rstrip("\n")
    return {
        "cell_type": "code",
        "id": cell_id,
        "execution_count": None,
        "metadata": {},
        "outputs": [],
        "source": lines,
    }


def build_notebook(
    output_path: Path = DEFAULT_NOTEBOOK_PATH,
    src_dir: Path = SRC_DIR,
) -> Path:
    """Generates the standalone nbformat v4 Kaggle Notebook with cleared outputs."""
    payloads = encode_src_payloads(src_dir)
    payload_literal = _format_payload_dict_literal(payloads)

    setup_code = f"""import base64
import csv
import json
import os
import sys
import zlib
from pathlib import Path

KAGGLE_INPUT_ROOT = Path(os.environ.get("KAGGLE_INPUT_ROOT", "/kaggle/input"))
KAGGLE_WORKING_ROOT = Path(os.environ.get("KAGGLE_WORKING_ROOT", "/kaggle/working"))

{payload_literal}

def locate_or_materialize_competition_dir() -> tuple:
    candidates = [
        Path.cwd().resolve(),
        Path.cwd().resolve().parent,
        Path.cwd().resolve() / "competitions" / "petfinder-ai-fur-good",
    ]
    for cand in candidates:
        if (cand / "src" / "model_pipeline.py").exists():
            return cand, "local_repo"
    if KAGGLE_INPUT_ROOT.exists():
        for found in sorted(KAGGLE_INPUT_ROOT.rglob("src/model_pipeline.py")):
            return found.parent.parent, "attached_input_repo"

    # 100% offline standalone mode: materialize embedded src/ modules into writable dir
    if KAGGLE_WORKING_ROOT.exists() and os.access(KAGGLE_WORKING_ROOT, os.W_OK):
        mat_root = KAGGLE_WORKING_ROOT / "petfinder_src"
    else:
        mat_root = Path.cwd().resolve() / "petfinder_src"
    src_out = mat_root / "src"
    src_out.mkdir(parents=True, exist_ok=True)
    for fname, b64_blob in EMBEDDED_SRC_B64.items():
        source_bytes = zlib.decompress(base64.b64decode(b64_blob))
        (src_out / fname).write_bytes(source_bytes)
    return mat_root, "standalone_materialized"

COMPETITION_DIR, SOURCE_MODE = locate_or_materialize_competition_dir()
if str(COMPETITION_DIR) not in sys.path:
    sys.path.insert(0, str(COMPETITION_DIR))

from src import model_pipeline as mp
from src import cost_model as cm
from src import export_weights as ew

print(f"Pipeline modules loaded cleanly (mode={{SOURCE_MODE}}; absolute paths omitted).")
print("NumPy available:", mp.NUMPY_AVAILABLE, "| scikit-learn available:", mp.SKLEARN_AVAILABLE)"""

    cells = [
        _md_cell(
            "cell-01-header",
            """# PetFinder.my - AI Fur Good: End-to-End Classical ML Pipeline & 1,000-MAU Cost Analysis

- **Licenses**: Code under **MIT**; Writeup & documentation under **CC BY 4.0**.
- **Compliance**: Official historical Kaggle PetFinder.my datasets only. Zero live scraping or requests to `petfinder.my`. Pure digital fundraising scope (no physical merch/shipping).
- **100% Offline Standalone Kaggle Portability**:
  1. Uses local `src/` directly when run inside the repo, OR automatically materializes embedded `src/` modules into `/kaggle/working/petfinder_src/src/` when run standalone offline on Kaggle with ONLY `petfinder-adoption-prediction` attached (zero internet required).
  2. Verifies `CORE_REQUIRED_COLUMNS` + `AdoptionSpeed` before picking any `train.csv` (preventing Pawpularity CSV collisions).
  3. Writes all exported artifacts strictly to writable `/kaggle/working/web_data`, never into read-only `/kaggle/input`.
  4. Falls back gracefully to a clearly tagged `SYNTHETIC_VERIFICATION_ONLY` fixture when run offline without Kaggle data.
  5. **v2 upgrade (Section 7)**: multilingual description NLP + domain interactions + compact GBDT + calibrated blend, with nested fold-safe CV. When `/kaggle/input/petfinder-adoption-prediction/train_images/` is attached, it trains real photo-quality features automatically and writes `image_features_trained=True`; otherwise it writes `image_features_trained=False`.""",
        ),
        _code_cell("cell-02-setup", setup_code),
        _md_cell(
            "cell-03-data-header",
            """## 1. Schema-Verified Dataset Discovery (Kaggle Input / Local `data/raw/` / Synthetic Fallback)

Every candidate `train.csv` is inspected with `utf-8-sig` to verify all `CORE_REQUIRED_COLUMNS` and `AdoptionSpeed` are present before loading, ensuring other PetFinder datasets (e.g., Pawpularity) are never mis-selected.""",
        ),
        _code_cell(
            "cell-04-data-load",
            """def _csv_has_required_schema(csv_path: Path) -> bool:
    required = set(mp.CORE_REQUIRED_COLUMNS) | {mp.TARGET_COLUMN}
    try:
        with csv_path.open("r", encoding="utf-8-sig", newline="") as handle:
            reader = csv.reader(handle)
            header = next(reader, None)
            if not header:
                return False
            return required.issubset(set(header))
    except OSError:
        return False

def locate_historical_train_csv(competition_dir: Path):
    candidates = []
    if KAGGLE_INPUT_ROOT.exists():
        candidates.extend(sorted(KAGGLE_INPUT_ROOT.rglob("train.csv")))
    local_raw = competition_dir / "data" / "raw" / "train.csv"
    if local_raw.exists():
        candidates.append(local_raw)
    for cand in candidates:
        if _csv_has_required_schema(cand):
            return cand
    return None

TRAIN_CSV = locate_historical_train_csv(COMPETITION_DIR)
if TRAIN_CSV is not None:
    records = mp.load_csv_dataset(TRAIN_CSV)
    IS_SYNTHETIC = False
    DATA_SOURCE = "kaggle_historical_csv"
    print(f"[REAL DATA MODE] Loaded {len(records)} schema-verified rows (source=kaggle_historical_csv).")
else:
    records = mp.generate_synthetic_dataset(n_samples=300, seed=42)
    IS_SYNTHETIC = True
    DATA_SOURCE = "synthetic_fixture"
    print(f"[WARNING] {mp.SYNTHETIC_DISCLAIMER}")
    print(f"[SYNTHETIC SELF-TEST MODE] Generated {len(records)} schema-compatible rows.")

mp.validate_schema(records, require_target=True)
active_features, image_features_trained = mp.select_active_features(records)
mp.AntiLeakageGuard.assert_no_leakage(active_features)
print(f"Schema validated. Active features: {len(active_features)} | image_features_trained={image_features_trained}")""",
        ),
        _md_cell(
            "cell-05-eda-header",
            """## 2. Exploratory Data Analysis (Target Distribution & Actionable Listing Gaps)""",
        ),
        _code_cell(
            "cell-06-eda",
            """from collections import Counter

speeds = Counter(int(float(r[mp.TARGET_COLUMN])) for r in records)
urgency = [mp.adoption_speed_to_urgency(r[mp.TARGET_COLUMN]) for r in records]
n_total = len(records)
no_photo = [u for r, u in zip(records, urgency) if float(r.get("PhotoAmt") or 0) == 0]
has_photo = [u for r, u in zip(records, urgency) if float(r.get("PhotoAmt") or 0) > 0]
short_desc = [u for r, u in zip(records, urgency) if len(mp._trim_text(r.get("Description"))) < 30]
long_desc = [u for r, u in zip(records, urgency) if len(mp._trim_text(r.get("Description"))) >= 30]

print("AdoptionSpeed counts:", dict(sorted(speeds.items())))
print(f"High-urgency rate (AdoptionSpeed >= 3): {sum(urgency) / n_total:.4f} ({sum(urgency)}/{n_total})")
if no_photo:
    print(f"Urgency rate when PhotoAmt == 0: {sum(no_photo) / len(no_photo):.4f} (n={len(no_photo)})")
if has_photo:
    print(f"Urgency rate when PhotoAmt > 0 : {sum(has_photo) / len(has_photo):.4f} (n={len(has_photo)})")
if short_desc:
    print(f"Urgency rate when Description < 30 chars : {sum(short_desc) / len(short_desc):.4f} (n={len(short_desc)})")
if long_desc:
    print(f"Urgency rate when Description >= 30 chars: {sum(long_desc) / len(long_desc):.4f} (n={len(long_desc)})")""",
        ),
        _md_cell(
            "cell-07-cv-header",
            """## 3. Dual Leak-Free CV: Plain Stratified K-Fold & `RescuerID`-Grouped Stratified K-Fold

Every fold fits its own `FeaturePreprocessor` and baseline prior strictly on training indices. `RescuerID` is stripped from all features by `AntiLeakageGuard` and used solely as the group split key to test generalization to unseen shelters.

> **Selection-bias disclosure**: Comparing `l2` across `[0.25, 1.0, 4.0]` on the same OOF Brier score introduces mild optimistic selection bias; all three rows are printed for stability, and `l2=1.0` matches the default exported static model.""",
        ),
        _code_cell(
            "cell-08-cv-tuning",
            """l2_grid = [0.25, 1.0, 4.0]
tuning_runs = []
for l2_val in l2_grid:
    rep = mp.run_pipeline(
        records,
        is_synthetic=IS_SYNTHETIC,
        data_source=DATA_SOURCE,
        n_splits=5,
        seed=42,
        l2=l2_val,
        backend="auto",
    )
    tuning_runs.append((l2_val, rep))
    m = rep["model_oof_metrics"]
    gm = rep["group_cv"]["model_oof_metrics"] if rep.get("group_cv") else None
    g_str = (
        f" | GroupCV ROC-AUC={gm['roc_auc']:.4f}, Brier={gm['brier_score']:.4f}"
        if gm
        else ""
    )
    print(
        f"l2={l2_val:>4.2f} | PlainCV ROC-AUC={m['roc_auc']:.4f}, "
        f"Macro-F1={m['macro_f1']:.4f}, Brier={m['brier_score']:.4f}, ECE={m['calibration_ece']:.4f}{g_str}"
    )

best_l2, best_report = min(
    tuning_runs, key=lambda item: item[1]["model_oof_metrics"]["brier_score"]
)
print(f"\\nSelected best L2 by lowest PlainCV OOF Brier score: l2={best_l2}")
print(mp.format_report_markdown(best_report))""",
        ),
        _md_cell(
            "cell-09-error-header",
            """## 4. Honest Out-of-Fold Error Analysis & Calibration Bins""",
        ),
        _code_cell(
            "cell-10-error-analysis",
            """print("=== Calibration Bins (OOF) ===")
for b in best_report["model_oof_metrics"]["calibration_bins"]:
    print(b)

print("\\n=== Top Confident False Positives (OOF) ===")
for item in best_report["error_analysis"]["top_confident_false_positives"]:
    print(item)

print("\\n=== Top Confident False Negatives (OOF) ===")
for item in best_report["error_analysis"]["top_confident_false_negatives"]:
    print(item)""",
        ),
        _md_cell(
            "cell-11-export-header",
            """## 5. Export Compact `model_weights.json` to Writable Working Directory & Verify Parity

Writes strictly to a writable output directory (`/kaggle/working/web_data` on Kaggle, never read-only `/kaggle/input`), stores fixed canonical dataset labels only (zero absolute paths), and verifies Python-vs-exported-JSON probability parity.""",
        ),
        _code_cell(
            "cell-12-export",
            """def resolve_writable_output_dir() -> Path:
    if KAGGLE_WORKING_ROOT.exists() and os.access(KAGGLE_WORKING_ROOT, os.W_OK):
        return KAGGLE_WORKING_ROOT / "web_data"
    local_web_data = COMPETITION_DIR / "web" / "data"
    if local_web_data.exists() and os.access(local_web_data, os.W_OK):
        return local_web_data
    fallback_out = Path.cwd().resolve() / "exported_web_data"
    fallback_out.mkdir(parents=True, exist_ok=True)
    return fallback_out

artifact = best_report["exportable_artifact"]
max_diff = ew.verify_python_export_parity(
    records,
    artifact,
    l2=best_l2,
    backend="auto",
)
print(f"Exported artifact size: {len(json.dumps(artifact).encode('utf-8')):,} bytes")
print(
    f"data_source={artifact['data_source']} | image_features_trained={artifact['image_features_trained']} | "
    f"verification_tag={artifact['verification_tag']}"
)
print(f"Python vs exported JSON max abs probability diff: {max_diff:.10f}")

OUT_DIR = resolve_writable_output_dir()
if not IS_SYNTHETIC:
    export_summary = ew.export_all(
        web_data_dir=OUT_DIR,
        data_path=TRAIN_CSV,
        l2=best_l2,
    )
    print("Exported real historical bundles to writable output dir:", json.dumps(export_summary))
else:
    if KAGGLE_WORKING_ROOT.exists() and os.access(KAGGLE_WORKING_ROOT, os.W_OK):
        export_summary = ew.export_all(
            web_data_dir=OUT_DIR,
            force_synthetic=True,
            n_samples=len(records),
            l2=best_l2,
        )
        print("Wrote synthetic self-test bundle to writable working dir:", json.dumps(export_summary))
    else:
        print("Synthetic self-test complete; run on official historical train.csv to publish final weights.")""",
        ),
        _md_cell(
            "cell-13-cost-header",
            """## 6. Per-1,000-MAU Like-for-Like Operating Cost & Fundraising Margin Model

Compares Static-Cached Classical ML, Serverless Classical API, Low-Cost Multimodal LLM API, and Premium Multimodal LLM Chain (including explicit Edge Guard + Payment Webhook costs and donor-only vs with-match margins).""",
        ),
        _code_cell(
            "cell-14-cost",
            """cost_report = cm.compare_architectures(cm.UnitEconomicsConfig(mau=1000))
print(cm.format_cost_report_markdown(cost_report))""",
        ),
        _md_cell(
            "cell-15-v2-header",
            """## 7. v2: Multilingual NLP + Domain Interactions + Compact GBDT + Calibrated Blend (+ Photo Quality When Available)

Nested, fold-safe CV: TF-IDF vocabulary/IDF/top-K pruning and the text model, scalers, logistic weights, GBDT trees and tree count, the blend weight and Platt calibration are all fit inside each outer training fold (inner OOF text logits; inner holdout for early stopping + calibration). GroupCV asserts zero shared `RescuerID` values between train and validation. Photo-quality features (Pillow, identical math to the browser Canvas extractor) are trained only if real `train_images/` are attached.""",
        ),
        _code_cell(
            "cell-16-v2",
            """from src import image_quality as iq
try:
    from src import v2_train as vt
    V2_READY = bool(vt.ML_STACK_AVAILABLE)
except ImportError:
    V2_READY = False

def locate_train_images(train_csv):
    cands = []
    if KAGGLE_INPUT_ROOT.exists():
        cands.append(KAGGLE_INPUT_ROOT / "petfinder-adoption-prediction" / "train_images")
    if train_csv is not None:
        cands.extend([train_csv.parent / "train_images", train_csv.parent.parent / "train_images"])
    return iq.find_train_images_dir(cands)

TRAIN_IMAGES_DIR = None if IS_SYNTHETIC else locate_train_images(TRAIN_CSV)
print(f"train_images_present={TRAIN_IMAGES_DIR is not None}")

if V2_READY:
    v2_out = vt.run_v2(records, is_synthetic=IS_SYNTHETIC, images_dir=TRAIN_IMAGES_DIR)
    v2_artifact = v2_out["artifact"]
    print(vt.format_ablation_markdown(v2_out["ablation"]))
    print(
        f"[V2] image_features_trained={v2_artifact['image_features_trained']} | "
        f"images_loaded={v2_out['n_images_loaded']} | json_bytes={v2_out['size_bytes']:,} | "
        f"native_vs_export_max_abs_prob_diff={v2_artifact['metadata']['native_vs_export_max_abs_prob_diff']}"
    )
    if not IS_SYNTHETIC or (KAGGLE_WORKING_ROOT.exists() and os.access(KAGGLE_WORKING_ROOT, os.W_OK)):
        v2_summary = ew.write_v2_web_bundle(v2_artifact, OUT_DIR)
        print("[V2] Wrote compact v2 model_weights.json:", json.dumps(v2_summary))
else:
    print("[V2 SKIPPED] numpy/scipy/scikit-learn unavailable; keeping the v1 bundle.")""",
        ),
    ]

    notebook = {
        "cells": cells,
        "metadata": {
            "kernelspec": {
                "display_name": "Python 3",
                "language": "python",
                "name": "python3",
            },
            "language_info": {
                "name": "python",
                "version": "3.9",
            },
        },
        "nbformat": 4,
        "nbformat_minor": 5,
    }

    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(notebook, indent=2) + "\n", encoding="utf-8")
    return output_path


def main() -> int:
    out = build_notebook()
    size_bytes = out.stat().st_size
    print(f"Built standalone Kaggle notebook: {out.name} ({size_bytes:,} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
