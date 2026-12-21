#!/usr/bin/env python3
"""v4.1 GroupCV subgroup fairness & calibration audit (offline, stdlib only).

Audits out-of-fold (OOF) slow-adoption probabilities per subgroup:

* ``species``          Type (Dog / Cat)
* ``breed_group``      single listed breed vs mixed / cross breed vs unknown
* ``breed1``           the most frequent Breed1 values (rest pooled as "other")
* ``age_band``         0-3, 4-12, 13-72 and 73+ months
* ``state``            Malaysian state (names from ``state_labels.csv`` if present)
* ``rescuer_volume``   how many listings the rescuer posted (1, 2-5, 6-20, 21-100,
                       101+). RescuerID values themselves are never printed.

Per subgroup it reports n, observed slow rate, mean prediction, ROC-AUC,
Macro-F1 (threshold 0.5), Brier and 10-bin ECE. A minimum-sample guard
suppresses every metric for groups with fewer than ``--min-samples`` rows and
suppresses ROC-AUC unless both classes have at least ``--min-class`` rows.

Two prediction sources:

1. default: deterministic RescuerID-grouped stratified 5-fold OOF of the v1
   regularized logistic baseline (``src/model_pipeline.py``), fit inside each
   training fold. This is a transparent baseline audit, NOT the deployed
   ``v3_cover`` ensemble.
2. ``--oof-csv``: ``v4_candidate/oof_predictions.csv`` from the Kaggle T4 run
   (``PetID,y_true,y_prob``; legacy ``PetID,prob`` also accepted), joined by PetID.

``--synthetic`` audits a generated fixture; its output is tagged
``SYNTHETIC_VERIFICATION_ONLY`` and is never a competition result.

Usage::

    python3 -m src.fairness_audit --synthetic --json-out /tmp/audit.json
    python3 -m src.fairness_audit --csv data/raw/train.csv --md-out /tmp/audit.md
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import sys
from collections import Counter
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Sequence

try:  # package import (python -m src.fairness_audit, tests)
    from . import model_pipeline as mp
except ImportError:  # pragma: no cover - direct script execution
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    from src import model_pipeline as mp  # type: ignore

SCHEMA = "fairness_audit/1.0"
SYNTHETIC_TAG = "SYNTHETIC_VERIFICATION_ONLY"
DIMENSIONS = ("species", "breed_group", "breed1", "age_band", "state", "rescuer_volume")
MIXED_BREED_ID = 307  # "Mixed Breed" in the official breed_labels.csv
AUC_GAP_FLAG = 0.05
ECE_FLAG = 0.10
ECE_BINS = 10


def _int(value: Any, default: int = 0) -> int:
    try:
        f = float(str(value).strip())
    except (TypeError, ValueError):
        return default
    return int(f) if math.isfinite(f) else default


def load_label_map(path: Optional[Path], id_col: str, name_col: str) -> Dict[int, str]:
    if not path or not path.exists():
        return {}
    with path.open("r", encoding="utf-8-sig", newline="") as fh:
        return {_int(r.get(id_col), -1): str(r.get(name_col, "")).strip() for r in csv.DictReader(fh)}


def species_of(row: Mapping[str, Any]) -> str:
    return {1: "Dog", 2: "Cat"}.get(_int(row.get("Type")), "unknown")


def breed_group_of(row: Mapping[str, Any]) -> str:
    b1, b2 = _int(row.get("Breed1")), _int(row.get("Breed2"))
    if b1 <= 0 and b2 <= 0:
        return "unknown"
    if MIXED_BREED_ID in (b1, b2) or (b2 > 0 and b1 > 0 and b2 != b1):
        return "mixed_or_cross"
    return "single_breed"


def age_band_of(row: Mapping[str, Any]) -> str:
    age = _int(row.get("Age"), -1)
    if age < 0:
        return "unknown"
    if age <= 3:
        return "00-03m"
    if age <= 12:
        return "04-12m"
    if age <= 72:
        return "13-72m"
    return "73m+"


def rescuer_volume_bucket(count: int) -> str:
    if count <= 1:
        return "1 listing"
    if count <= 5:
        return "2-5 listings"
    if count <= 20:
        return "6-20 listings"
    if count <= 100:
        return "21-100 listings"
    return "101+ listings"


def subgroup_keys(
    records: Sequence[Mapping[str, Any]],
    *,
    breed_names: Optional[Mapping[int, str]] = None,
    state_names: Optional[Mapping[int, str]] = None,
    top_breeds: int = 8,
) -> Dict[str, List[str]]:
    """Maps every record to one key per audited dimension. Never emits RescuerID values."""
    breed_names = breed_names or {}
    state_names = state_names or {}
    rescuer_counts = Counter(str(r.get("RescuerID", "")).strip() or f"__missing_{i}" for i, r in enumerate(records))
    breed_counts = Counter(_int(r.get("Breed1")) for r in records)
    top = {b for b, _ in breed_counts.most_common(max(0, top_breeds))}
    keys: Dict[str, List[str]] = {d: [] for d in DIMENSIONS}
    for i, r in enumerate(records):
        b1 = _int(r.get("Breed1"))
        st = _int(r.get("State"), -1)
        rid = str(r.get("RescuerID", "")).strip() or f"__missing_{i}"
        keys["species"].append(species_of(r))
        keys["breed_group"].append(breed_group_of(r))
        keys["breed1"].append((breed_names.get(b1) or f"Breed1={b1}") if b1 in top else "other")
        keys["age_band"].append(age_band_of(r))
        keys["state"].append(state_names.get(st) or f"State={st}")
        keys["rescuer_volume"].append(rescuer_volume_bucket(rescuer_counts[rid]))
    return keys


def expected_calibration_error(y: Sequence[int], p: Sequence[float], n_bins: int = ECE_BINS) -> float:
    n = len(y)
    if n == 0:
        raise ValueError("empty input")
    sums = [[0, 0.0, 0.0] for _ in range(n_bins)]
    for t, q in zip(y, p):
        b = min(n_bins - 1, max(0, int(q * n_bins)))
        sums[b][0] += 1
        sums[b][1] += q
        sums[b][2] += t
    return sum(abs(s[1] - s[2]) for s in sums if s[0]) / n


def group_metrics(y: Sequence[int], p: Sequence[float], *, min_samples: int, min_class: int, threshold: float = 0.5) -> Dict[str, Any]:
    n = len(y)
    n_pos = sum(y)
    out: Dict[str, Any] = {"n": n, "n_slow": n_pos, "status": "ok"}
    if n < min_samples:
        out.update(status="insufficient_sample", roc_auc=None, macro_f1=None, brier=None, ece=None,
                   observed_slow_rate=None, mean_pred=None)
        return out
    m = mp.compute_binary_metrics(list(y), list(p), threshold=threshold)
    auc_ok = n_pos >= min_class and (n - n_pos) >= min_class
    out.update(
        observed_slow_rate=round(n_pos / n, 4),
        mean_pred=round(sum(p) / n, 4),
        roc_auc=m["roc_auc"] if auc_ok else None,
        macro_f1=m["macro_f1"],
        brier=m["brier_score"],
        ece=round(expected_calibration_error(y, p), 4),
    )
    if not auc_ok:
        out["status"] = "auc_suppressed_single_class"
    return out


def audit_predictions(
    records: Sequence[Mapping[str, Any]],
    labels: Sequence[int],
    probs: Sequence[float],
    *,
    min_samples: int = 50,
    min_class: int = 5,
    breed_names: Optional[Mapping[int, str]] = None,
    state_names: Optional[Mapping[int, str]] = None,
    top_breeds: int = 8,
) -> Dict[str, Any]:
    if not (len(records) == len(labels) == len(probs)) or not records:
        raise ValueError("records, labels and probs must be non-empty and equal length")
    clean: List[float] = []
    for q in probs:
        q = float(q)
        if not math.isfinite(q) or q < 0.0 or q > 1.0:
            raise ValueError("every probability must be finite and in [0, 1]")
        clean.append(q)
    if any(isinstance(t, bool) or t not in (0, 1) for t in labels):
        raise ValueError("labels must be 0 / 1")
    if min_samples < 1 or min_class < 1:
        raise ValueError("min_samples and min_class must be >= 1")
    overall = group_metrics(labels, clean, min_samples=1, min_class=1)
    keys = subgroup_keys(records, breed_names=breed_names, state_names=state_names, top_breeds=top_breeds)
    dims: Dict[str, Any] = {}
    for dim in DIMENSIONS:
        idx_by_key: Dict[str, List[int]] = {}
        for i, k in enumerate(keys[dim]):
            idx_by_key.setdefault(k, []).append(i)
        groups = []
        for k in sorted(idx_by_key, key=lambda g: (-len(idx_by_key[g]), g)):
            ii = idx_by_key[k]
            gm = group_metrics([labels[i] for i in ii], [clean[i] for i in ii], min_samples=min_samples, min_class=min_class)
            flags = []
            if gm.get("roc_auc") is not None and overall["roc_auc"] is not None and gm["roc_auc"] < overall["roc_auc"] - AUC_GAP_FLAG:
                flags.append("auc_below_overall_by_>%.2f" % AUC_GAP_FLAG)
            if gm.get("ece") is not None and gm["ece"] > ECE_FLAG:
                flags.append("ece_>%.2f" % ECE_FLAG)
            gm["flags"] = flags
            groups.append({"group": k, **gm})
        aucs = [g["roc_auc"] for g in groups if g.get("roc_auc") is not None]
        eces = [g["ece"] for g in groups if g.get("ece") is not None]
        dims[dim] = {
            "groups": groups,
            "n_groups": len(groups),
            "n_reported": sum(1 for g in groups if g["status"] != "insufficient_sample"),
            "n_suppressed": sum(1 for g in groups if g["status"] == "insufficient_sample"),
            "auc_gap": round(max(aucs) - min(aucs), 4) if len(aucs) >= 2 else None,
            "max_ece": round(max(eces), 4) if eces else None,
            "flagged_groups": [g["group"] for g in groups if g["flags"]],
        }
    return {
        "overall": overall,
        "dimensions": dims,
        "guards": {"min_samples": min_samples, "min_class_for_auc": min_class, "ece_bins": ECE_BINS,
                   "threshold": 0.5, "auc_gap_flag": AUC_GAP_FLAG, "ece_flag": ECE_FLAG},
    }


def groupcv_baseline_oof(records: Sequence[Mapping[str, Any]], *, n_splits: int = 5, seed: int = 42, l2: float = 1.0,
                         backend: str = "stdlib") -> List[float]:
    """Deterministic RescuerID GroupCV OOF of the v1 logistic baseline (fit inside each fold)."""
    mp.validate_schema(records, require_target=True)
    active, _ = mp.select_active_features(records)
    mp.AntiLeakageGuard.assert_no_leakage(active)
    labels = [mp.adoption_speed_to_urgency(r[mp.TARGET_COLUMN]) for r in records]
    groups = [r.get(mp.GROUP_COLUMN) for r in records]
    splits = mp.stratified_group_kfold_indices(labels, groups, n_splits=n_splits, seed=seed)
    for tr, va in splits:
        tr_g = {str(groups[i]) for i in tr}
        if any(str(groups[i]) in tr_g for i in va):  # pragma: no cover - splitter guarantees this
            raise mp.LeakageError("RescuerID overlap between train and validation folds")
    ev = mp._evaluate_splits(records, labels, splits, active, l2=l2, backend=backend, threshold=0.5)
    return [float(q) for q in ev["oof_model"]]


def load_oof_csv(path: Path, records: Sequence[Mapping[str, Any]]) -> List[float]:
    """Reads `PetID,y_true,y_prob` (the v4 T4 export) or legacy `PetID,prob`, joined by PetID.

    When `y_true` is present it must match the dataset label of every row (catches a CSV
    from a different dataset or label definition).
    """
    with path.open("r", encoding="utf-8-sig", newline="") as fh:
        rows = list(csv.DictReader(fh))
    cols = set(rows[0]) if rows else set()
    prob_col = "y_prob" if "y_prob" in cols else ("prob" if "prob" in cols else None)
    if not rows or "PetID" not in cols or prob_col is None:
        raise ValueError("OOF CSV needs PetID and y_prob (or prob) columns")
    by_id: Dict[str, float] = {}
    truth: Dict[str, int] = {}
    for r in rows:
        pid = str(r["PetID"]).strip()
        if pid in by_id:
            raise ValueError("duplicate PetID in OOF CSV")
        try:
            by_id[pid] = float(r[prob_col])
        except (TypeError, ValueError):
            raise ValueError("non-numeric probability in OOF CSV") from None
        if "y_true" in cols:
            if str(r["y_true"]).strip() not in ("0", "1"):
                raise ValueError("y_true must be 0 / 1 in OOF CSV")
            truth[pid] = int(str(r["y_true"]).strip())
    missing = [i for i, r in enumerate(records) if str(r.get("PetID", "")).strip() not in by_id]
    if missing:
        raise ValueError(f"{len(missing)} dataset rows have no OOF prediction")
    if truth:
        for r in records:
            pid = str(r.get("PetID", "")).strip()
            if truth[pid] != mp.adoption_speed_to_urgency(r[mp.TARGET_COLUMN]):
                raise ValueError("y_true in OOF CSV does not match the dataset label")
    return [by_id[str(r.get("PetID", "")).strip()] for r in records]


def run_audit(
    records: Sequence[Mapping[str, Any]],
    *,
    is_synthetic: bool,
    oof: Optional[Sequence[float]] = None,
    prediction_source: str = "",
    min_samples: int = 50,
    min_class: int = 5,
    breed_names: Optional[Mapping[int, str]] = None,
    state_names: Optional[Mapping[int, str]] = None,
    n_splits: int = 5,
    seed: int = 42,
    backend: str = "stdlib",
) -> Dict[str, Any]:
    labels = [mp.adoption_speed_to_urgency(r[mp.TARGET_COLUMN]) for r in records]
    if oof is None:
        oof = groupcv_baseline_oof(records, n_splits=n_splits, seed=seed, backend=backend)
        prediction_source = f"v1 logistic baseline ({backend}), RescuerID StratifiedGroupKFold OOF (k={n_splits}, seed={seed})"
    report = audit_predictions(records, labels, oof, min_samples=min_samples, min_class=min_class,
                               breed_names=breed_names, state_names=state_names)
    report = {
        "schema": SCHEMA,
        "data_source": "synthetic_fixture" if is_synthetic else "kaggle_historical_csv",
        "tag": SYNTHETIC_TAG if is_synthetic else "offline_audit",
        "prediction_source": prediction_source,
        "n_records": len(records),
        **report,
    }
    return report


def _f(v: Any) -> str:
    return "n/a" if v is None else (f"{v:.4f}" if isinstance(v, float) else str(v))


def format_markdown(report: Mapping[str, Any]) -> str:
    lines = [f"# Subgroup Fairness & Calibration Audit ({report['tag']})", ""]
    if report["tag"] == SYNTHETIC_TAG:
        lines += ["> SYNTHETIC VERIFICATION ONLY: not a competition result.", ""]
    o = report["overall"]
    g = report["guards"]
    lines += [
        f"- Data source: `{report['data_source']}` ({report['n_records']} rows)",
        f"- Predictions: {report['prediction_source']}",
        f"- Overall: ROC-AUC {_f(o['roc_auc'])}, Macro-F1 {_f(o['macro_f1'])}, Brier {_f(o['brier'])}, ECE {_f(o['ece'])}",
        f"- Guards: n >= {g['min_samples']} per group, >= {g['min_class_for_auc']} per class for ROC-AUC, "
        f"{g['ece_bins']}-bin ECE, flags at AUC gap > {g['auc_gap_flag']} or ECE > {g['ece_flag']}",
        "",
    ]
    for dim, d in report["dimensions"].items():
        lines += [f"## {dim}", "", f"AUC gap: {_f(d['auc_gap'])} | max ECE: {_f(d['max_ece'])} | "
                  f"suppressed groups: {d['n_suppressed']} of {d['n_groups']}", "",
                  "| Group | n | Slow rate | Mean pred | ROC-AUC | Macro-F1 | Brier | ECE | Flags |",
                  "|---|---:|---:|---:|---:|---:|---:|---:|---|"]
        for r in d["groups"]:
            lines.append(
                f"| {r['group']} | {r['n']} | {_f(r['observed_slow_rate'])} | {_f(r['mean_pred'])} | {_f(r['roc_auc'])} "
                f"| {_f(r['macro_f1'])} | {_f(r['brier'])} | {_f(r['ece'])} | {', '.join(r['flags']) or r['status']} |"
            )
        lines.append("")
    return "\n".join(lines)


def main(argv: Optional[Sequence[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    src = ap.add_mutually_exclusive_group(required=True)
    src.add_argument("--csv", type=Path, help="official historical train.csv")
    src.add_argument("--synthetic", action="store_true", help="audit a generated fixture (tagged synthetic)")
    ap.add_argument("--n", type=int, default=600, help="synthetic rows (default 600)")
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--oof-csv", type=Path, help="optional OOF predictions (PetID,y_true,y_prob)")
    ap.add_argument("--min-samples", type=int, default=50)
    ap.add_argument("--min-class", type=int, default=5)
    ap.add_argument("--backend", choices=("stdlib", "auto"), default="stdlib",
                    help="logistic backend: stdlib (default, reproducible everywhere) or auto (numpy / sklearn if installed)")
    ap.add_argument("--json-out", type=Path)
    ap.add_argument("--md-out", type=Path)
    args = ap.parse_args(argv)
    if args.min_samples < 1 or args.min_class < 1:
        ap.error("--min-samples and --min-class must be >= 1")
    try:
        if args.synthetic:
            records = mp.generate_synthetic_dataset(n_samples=args.n, seed=args.seed)
            breed_names: Dict[int, str] = {}
            state_names: Dict[int, str] = {}
        else:
            records = mp.load_csv_dataset(args.csv)
            breed_names = load_label_map(args.csv.parent / "breed_labels.csv", "BreedID", "BreedName")
            state_names = load_label_map(args.csv.parent / "state_labels.csv", "StateID", "StateName")
        oof = load_oof_csv(args.oof_csv, records) if args.oof_csv else None
        report = run_audit(records, is_synthetic=args.synthetic, oof=oof,
                           prediction_source=f"external OOF file {args.oof_csv.name}" if args.oof_csv else "",
                           min_samples=args.min_samples, min_class=args.min_class,
                           breed_names=breed_names, state_names=state_names, seed=args.seed,
                           backend=args.backend)
    except (ValueError, FileNotFoundError, mp.SchemaValidationError) as exc:
        print(f"fairness_audit: error: {exc}", file=sys.stderr)
        return 2
    if args.json_out:
        args.json_out.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    if args.md_out:
        args.md_out.write_text(format_markdown(report) + "\n", encoding="utf-8")
    o = report["overall"]
    print(json.dumps({"tag": report["tag"], "n_records": report["n_records"], "overall_roc_auc": o["roc_auc"],
                      "overall_ece": o["ece"],
                      "flagged": {d: v["flagged_groups"] for d, v in report["dimensions"].items()}}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
