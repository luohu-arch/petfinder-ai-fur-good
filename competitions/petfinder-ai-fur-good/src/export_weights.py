#!/usr/bin/env python3
"""Exports classical model weights and 1,000-MAU cost summary for the static web app.

Writes:
  - web/data/model_weights.json
  - web/data/cost_summary.json
  - web/data/fallback_bundle.js (local file:// graceful fallback mirror)

Stores only fixed canonical dataset labels (`synthetic_fixture` or
`kaggle_historical_csv`) -- never local filesystem paths -- and verifies strict
numerical parity between the trained Python model and exported JSON artifact.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Dict, Mapping, Optional, Sequence

COMPETITION_DIR = Path(__file__).resolve().parent.parent
if str(COMPETITION_DIR) not in sys.path:
    sys.path.insert(0, str(COMPETITION_DIR))

from src import cost_model as cm  # noqa: E402
from src import model_pipeline as mp  # noqa: E402

DEFAULT_WEB_DATA_DIR = COMPETITION_DIR / "web" / "data"
DEFAULT_WEB_WEIGHTS_PATH = DEFAULT_WEB_DATA_DIR / "model_weights.json"
DEFAULT_WEB_COST_PATH = DEFAULT_WEB_DATA_DIR / "cost_summary.json"
DEFAULT_WEB_FALLBACK_JS_PATH = DEFAULT_WEB_DATA_DIR / "fallback_bundle.js"


def verify_python_export_parity(
    records: Sequence[Mapping[str, Any]],
    artifact: Mapping[str, Any],
    *,
    l2: float = 1.0,
    backend: str = "auto",
    atol: float = 1e-5,
) -> float:
    """Verifies max abs probability difference between direct model and exported JSON."""
    labels = [mp.adoption_speed_to_urgency(r[mp.TARGET_COLUMN]) for r in records]
    active_features, _ = mp.select_active_features(records)
    proc = mp.FeaturePreprocessor(active_features)
    X_full = proc.fit_transform(records)
    model = mp.RegularizedLogisticModel(l2=l2, backend=backend).fit(X_full, labels)
    direct_probs = model.predict_proba(X_full)

    max_diff = 0.0
    for row, direct_p in zip(records, direct_probs):
        exported_p = mp.score_single_record(row, artifact)["urgency_probability"]
        diff = abs(direct_p - exported_p)
        if diff > max_diff:
            max_diff = diff
    if max_diff > atol:
        raise AssertionError(
            f"Exported JSON parity check failed: max_diff={max_diff:.8f} > atol={atol}"
        )
    return max_diff


def export_model_weights(
    output_path: Path = DEFAULT_WEB_WEIGHTS_PATH,
    *,
    data_path: Optional[Path] = None,
    force_synthetic: bool = False,
    n_samples: int = 240,
    n_splits: int = 5,
    seed: int = 42,
    l2: float = 1.0,
    backend: str = "auto",
) -> Dict[str, Any]:
    """Trains pipeline (real CSV if present, else synthetic) and writes model_weights.json."""
    if force_synthetic:
        records = mp.generate_synthetic_dataset(n_samples=n_samples, seed=seed)
        is_synthetic = True
        canonical_source = "synthetic_fixture"
    elif data_path is not None:
        records = mp.load_csv_dataset(data_path)
        is_synthetic = False
        canonical_source = "kaggle_historical_csv"
    elif mp.DEFAULT_RAW_TRAIN_PATH.exists():
        records = mp.load_csv_dataset(mp.DEFAULT_RAW_TRAIN_PATH)
        is_synthetic = False
        canonical_source = "kaggle_historical_csv"
    else:
        records = mp.generate_synthetic_dataset(n_samples=n_samples, seed=seed)
        is_synthetic = True
        canonical_source = "synthetic_fixture"

    report = mp.run_pipeline(
        records,
        is_synthetic=is_synthetic,
        data_source=canonical_source,
        n_splits=n_splits,
        seed=seed,
        l2=l2,
        backend=backend,
    )
    artifact = report["exportable_artifact"]

    sample_slice = records[: min(40, len(records))]
    max_diff = 0.0
    proc = mp.FeaturePreprocessor.from_dict(artifact["preprocessor"])
    X_slice = proc.transform(sample_slice)
    for row, vec in zip(sample_slice, X_slice):
        z = float(artifact["bias"]) + sum(
            float(w) * x for w, x in zip(artifact["weights"], vec)
        )
        direct_p = mp._sigmoid(z)
        scored_p = mp.score_single_record(row, artifact)["urgency_probability"]
        max_diff = max(max_diff, abs(direct_p - scored_p))
    if max_diff > 1e-5:
        raise AssertionError(f"Artifact scoring mismatch: {max_diff}")

    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(artifact, indent=2) + "\n", encoding="utf-8")
    return artifact


def export_cost_summary(
    output_path: Path = DEFAULT_WEB_COST_PATH,
    config: Optional[cm.UnitEconomicsConfig] = None,
) -> Dict[str, Any]:
    """Exports 1,000-MAU unit-economics breakdown to JSON for the static web app."""
    report = cm.compare_architectures(config or cm.UnitEconomicsConfig())
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report


def write_fallback_bundle(
    weights_artifact: Mapping[str, Any],
    cost_summary: Mapping[str, Any],
    output_path: Path = DEFAULT_WEB_FALLBACK_JS_PATH,
) -> None:
    """Writes a static JS mirror so web/index.html degrades gracefully under file://."""
    payload = {
        "model_weights": weights_artifact,
        "cost_summary": cost_summary,
    }
    js_source = (
        "// Auto-generated by src/export_weights.py from web/data/*.json.\n"
        "// Enables graceful offline fallback when web/index.html is opened via file://.\n"
        "window.__FUR_GOOD_FALLBACK__ = "
        + json.dumps(payload, separators=(",", ":"))
        + ";\n"
    )
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(js_source, encoding="utf-8")


def export_all(
    web_data_dir: Path = DEFAULT_WEB_DATA_DIR,
    *,
    data_path: Optional[Path] = None,
    force_synthetic: bool = False,
    n_samples: int = 240,
    n_splits: int = 5,
    seed: int = 42,
    l2: float = 1.0,
    backend: str = "auto",
) -> Dict[str, Any]:
    """Exports model_weights.json, cost_summary.json, and fallback_bundle.js."""
    weights_path = web_data_dir / "model_weights.json"
    cost_path = web_data_dir / "cost_summary.json"
    fallback_path = web_data_dir / "fallback_bundle.js"

    artifact = export_model_weights(
        weights_path,
        data_path=data_path,
        force_synthetic=force_synthetic,
        n_samples=n_samples,
        n_splits=n_splits,
        seed=seed,
        l2=l2,
        backend=backend,
    )
    cost_summary = export_cost_summary(cost_path)
    write_fallback_bundle(artifact, cost_summary, fallback_path)
    return {
        "weights_file": weights_path.name,
        "cost_file": cost_path.name,
        "fallback_file": fallback_path.name,
        "data_source": artifact["data_source"],
        "is_synthetic": artifact["is_synthetic"],
        "image_features_trained": artifact["image_features_trained"],
        "verification_tag": artifact["verification_tag"],
    }


V2_MAX_WEIGHTS_BYTES = 350_000

# Single source of truth for path-leak checks (exporters AND tests import this).
FORBIDDEN_PATH_MARKERS = ("/Users/", "/home/", "/private/", "/var/", "/tmp/", "/kaggle/", "C:\\")


def find_path_marker(text: str):
    """Returns the first forbidden absolute-path marker found in text, else None."""
    for marker in FORBIDDEN_PATH_MARKERS:
        if marker in text:
            return marker
    return None


def write_v2_web_bundle(
    v2_artifact: Mapping[str, Any],
    web_data_dir: Path = DEFAULT_WEB_DATA_DIR,
) -> Dict[str, Any]:
    """Writes the compact v2 ensemble as model_weights.json (+ cost + file:// mirror).

    Refuses to write if the compact JSON exceeds 350 KB or contains a path-like
    string, so the static bundle stays lean and leak-free.
    """
    text = json.dumps(v2_artifact, separators=(",", ":"), ensure_ascii=False) + "\n"
    size = len(text.encode("utf-8"))
    if size > V2_MAX_WEIGHTS_BYTES:
        raise ValueError(f"v2 model_weights.json too large: {size} bytes > {V2_MAX_WEIGHTS_BYTES}")
    if find_path_marker(text) is not None:
        raise ValueError("Path-like string found in v2 artifact; refusing to export.")
    web_data_dir.mkdir(parents=True, exist_ok=True)
    weights_path = web_data_dir / "model_weights.json"
    weights_path.write_text(text, encoding="utf-8")
    cost_summary = export_cost_summary(web_data_dir / "cost_summary.json")
    write_fallback_bundle(v2_artifact, cost_summary, web_data_dir / "fallback_bundle.js")
    return {
        "weights_file": weights_path.name,
        "weights_bytes": size,
        "schema_version": v2_artifact["schema_version"],
        "data_source": v2_artifact["data_source"],
        "is_synthetic": v2_artifact["is_synthetic"],
        "image_features_trained": v2_artifact["image_features_trained"],
        "local_train_images_present": v2_artifact.get("local_train_images_present", False),
    }


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="Export PetFinder.my classical model weights and cost summary for static web app."
    )
    parser.add_argument(
        "--web-data-dir",
        type=Path,
        default=DEFAULT_WEB_DATA_DIR,
        help="Destination directory for exported JSON bundles.",
    )
    parser.add_argument(
        "--data",
        type=Path,
        default=None,
        help="Optional path to official Kaggle historical train.csv.",
    )
    parser.add_argument(
        "--synthetic",
        action="store_true",
        help="Force synthetic verification fixture export.",
    )
    parser.add_argument("--n-samples", type=int, default=240)
    parser.add_argument("--folds", type=int, default=5)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--l2", type=float, default=1.0)
    parser.add_argument(
        "--backend", choices=("auto", "stdlib", "sklearn"), default="auto"
    )
    args = parser.parse_args(argv)

    summary = export_all(
        web_data_dir=args.web_data_dir,
        data_path=args.data,
        force_synthetic=args.synthetic,
        n_samples=args.n_samples,
        n_splits=args.folds,
        seed=args.seed,
        l2=args.l2,
        backend=args.backend,
    )
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
