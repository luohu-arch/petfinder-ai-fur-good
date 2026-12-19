#!/usr/bin/env python3
"""Offline classical ML pipeline for PetFinder.my - AI Fur Good.

Stdlib-first implementation (Python 3.9+) with optional numpy and scikit-learn
acceleration when installed. Designed for strict anti-leakage validation,
deterministic Stratified K-Fold and RescuerID-grouped Stratified K-Fold CV,
honest error analysis, and compact JSON weight export for static-hosted
low-cost deployment.

Performance note: The pure-stdlib training fallback is intended for small
datasets or environments without numpy/scikit-learn; on the ~15k-row real
historical PetFinder.my dataset, install numpy or scikit-learn (both pre-
installed on Kaggle Notebooks) for sub-second fitting.

When `data/raw/train.csv` is not yet present locally, the CLI falls back to a
clearly tagged synthetic verification fixture strictly for offline pipeline
testing (never to be reported as real competition results).
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import random
import re
from collections import defaultdict
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

try:
    import numpy as _np  # type: ignore

    NUMPY_AVAILABLE = True
except ImportError:  # pragma: no cover - optional dependency
    _np = None
    NUMPY_AVAILABLE = False

try:
    from sklearn.linear_model import LogisticRegression as _SklearnLR  # type: ignore

    SKLEARN_AVAILABLE = True
except ImportError:  # pragma: no cover - optional dependency
    _SklearnLR = None
    SKLEARN_AVAILABLE = False


SYNTHETIC_DISCLAIMER = (
    "SYNTHETIC_VERIFICATION_ONLY -- replace after downloading official Kaggle "
    "historical train.csv. FOR OFFLINE PIPELINE VERIFICATION ONLY; DO NOT "
    "REPORT AS REAL COMPETITION RESULTS."
)

SYNTHETIC_WEB_BANNER = (
    "Demo weights trained on synthetic verification fixture "
    "(SYNTHETIC_VERIFICATION_ONLY); run local pipeline on official Kaggle "
    "historical train.csv to export final competition weights."
)

TARGET_COLUMN = "AdoptionSpeed"
GROUP_COLUMN = "RescuerID"
VALID_ADOPTION_SPEEDS = frozenset({0, 1, 2, 3, 4})

CORE_REQUIRED_COLUMNS: Tuple[str, ...] = (
    "Type",
    "Age",
    "Breed1",
    "Breed2",
    "Gender",
    "MaturitySize",
    "FurLength",
    "Vaccinated",
    "Dewormed",
    "Sterilized",
    "Health",
    "Quantity",
    "Fee",
    "VideoAmt",
    "PhotoAmt",
    "Description",
)

REQUIRED_NUMERIC_COLUMNS: Tuple[str, ...] = (
    "Type",
    "Age",
    "Breed1",
    "Breed2",
    "Gender",
    "MaturitySize",
    "FurLength",
    "Vaccinated",
    "Dewormed",
    "Sterilized",
    "Health",
    "Quantity",
    "Fee",
    "VideoAmt",
    "PhotoAmt",
)

TABULAR_AND_TEXT_FEATURE_NAMES: Tuple[str, ...] = (
    # Tabular pet signals (15)
    "is_dog",
    "age_months_log",
    "is_puppy_kitten",
    "is_senior",
    "is_mixed_breed",
    "is_male",
    "size_large",
    "medical_ready_score",
    "health_needs_care",
    "fee_log",
    "is_free",
    "quantity_log",
    "has_video",
    "photo_count_log",
    "has_no_photo",
    # Text readability & listing quality signals (10)
    "desc_char_len_log",
    "desc_word_count_log",
    "desc_sentence_count",
    "desc_avg_word_len",
    "desc_avg_sentence_len",
    "desc_readability_score",
    "desc_has_cta",
    "desc_has_medical_detail",
    "desc_upper_ratio",
    "desc_is_missing",
)

IMAGE_FEATURE_NAMES: Tuple[str, ...] = (
    "img_brightness_dev",
    "img_sharpness_norm",
    "img_aspect_penalty",
    "has_image_metrics",
)

FEATURE_NAMES: Tuple[str, ...] = TABULAR_AND_TEXT_FEATURE_NAMES + IMAGE_FEATURE_NAMES

# Explicitly ASCII-mode regexes and explicit whitespace trim for exact Python-vs-JS parity
TRIM_PATTERN = re.compile(r"^[ \t\n\r\f\v\u00A0\uFEFF]+|[ \t\n\r\f\v\u00A0\uFEFF]+$")
CTA_PATTERN = re.compile(
    r"\b(adopt|foster|sponsor|help|home|rescue|care|forever|shelter|donate|family)\b",
    re.IGNORECASE | re.ASCII,
)
MEDICAL_PATTERN = re.compile(
    r"\b(vaccin\w*|deworm\w*|steriliz\w*|spay\w*|neuter\w*|vet\w*|healthy|microchip\w*)\b",
    re.IGNORECASE | re.ASCII,
)
WORD_PATTERN = re.compile(r"[A-Za-z0-9']+", re.ASCII)
SENTENCE_SPLIT_PATTERN = re.compile(r"[.!?]+", re.ASCII)

DEFAULT_RAW_TRAIN_PATH = (
    Path(__file__).resolve().parent.parent / "data" / "raw" / "train.csv"
)


class SchemaValidationError(ValueError):
    """Raised when input dataset rows violate expected PetFinder schema rules."""


class LeakageError(ValueError):
    """Raised when identifier, target, or post-outcome columns enter features."""


class AntiLeakageGuard:
    """Blocks IDs, target columns, and post-outcome fields from entering modeling."""

    FORBIDDEN_EXACT = frozenset(
        {
            "petid",
            "name",
            "rescuerid",
            "adoptionspeed",
            "urgencytarget",
            "high_urgency",
            "donationoutcome",
            "postadoptionstatus",
            "actualfundsraised",
            "matcheddonorid",
        }
    )

    FORBIDDEN_PREFIXES: Tuple[str, ...] = (
        "target_",
        "label_",
        "leak_",
        "post_",
        "future_",
        "actual_",
        "outcome_",
    )

    FORBIDDEN_SUBSTRINGS: Tuple[str, ...] = (
        "leakage",
        "ground_truth",
        "payout",
    )

    @classmethod
    def is_forbidden(cls, column_name: str) -> bool:
        normalized = column_name.strip().lower()
        if normalized in cls.FORBIDDEN_EXACT:
            return True
        if any(normalized.startswith(prefix) for prefix in cls.FORBIDDEN_PREFIXES):
            return True
        if any(sub in normalized for sub in cls.FORBIDDEN_SUBSTRINGS):
            return True
        return False

    @classmethod
    def assert_no_leakage(cls, feature_names: Sequence[str]) -> None:
        offending = [col for col in feature_names if cls.is_forbidden(col)]
        if offending:
            raise LeakageError(
                f"Blocked forbidden/leaky feature columns: {', '.join(offending)}"
            )

    @classmethod
    def strip_leaky_columns(cls, row: Mapping[str, Any]) -> Dict[str, Any]:
        return {
            key: value for key, value in row.items() if not cls.is_forbidden(str(key))
        }


def _trim_text(value: Any) -> str:
    return TRIM_PATTERN.sub("", str(value or ""))


def _parse_float(value: Any, default: float = 0.0, strict: bool = False) -> float:
    if value is None or value == "":
        if strict:
            raise SchemaValidationError("Missing required numeric value")
        return default
    try:
        parsed = float(value)
    except (TypeError, ValueError) as exc:
        if strict:
            raise SchemaValidationError(f"Non-numeric value: {value!r}") from exc
        return default
    if not math.isfinite(parsed):
        if strict:
            raise SchemaValidationError(f"Non-finite numeric value: {value!r}")
        return default
    return parsed


def _parse_optional_float(value: Any) -> Optional[float]:
    if value is None or value == "":
        return None
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return None
    return parsed if math.isfinite(parsed) else None


def adoption_speed_to_urgency(adoption_speed: Any) -> int:
    """Maps PetFinder AdoptionSpeed (0..4) to binary high-urgency target."""
    try:
        speed_float = float(adoption_speed)
    except (TypeError, ValueError) as exc:
        raise SchemaValidationError(
            f"Invalid AdoptionSpeed value: {adoption_speed!r}"
        ) from exc
    if not math.isfinite(speed_float) or int(speed_float) != speed_float:
        raise SchemaValidationError(
            f"AdoptionSpeed must be an integer in 0..4, got {adoption_speed!r}"
        )
    speed = int(speed_float)
    if speed not in VALID_ADOPTION_SPEEDS:
        raise SchemaValidationError(
            f"AdoptionSpeed must be in 0..4, got {speed!r}"
        )
    return 1 if speed >= 3 else 0


def validate_schema(
    records: Sequence[Mapping[str, Any]], require_target: bool = True
) -> None:
    """Validates core PetFinder schema integrity before feature extraction."""
    if not records:
        raise SchemaValidationError("Dataset must contain at least one record.")

    required = list(CORE_REQUIRED_COLUMNS)
    if require_target:
        required.append(TARGET_COLUMN)

    for idx, row in enumerate(records):
        missing = [col for col in required if col not in row]
        if missing:
            raise SchemaValidationError(
                f"Row {idx} missing required columns: {', '.join(missing)}"
            )
        for num_col in REQUIRED_NUMERIC_COLUMNS:
            try:
                _parse_float(row.get(num_col), strict=True)
            except SchemaValidationError as exc:
                raise SchemaValidationError(
                    f"Row {idx} invalid numeric column '{num_col}': {exc}"
                ) from exc
        if require_target:
            try:
                adoption_speed_to_urgency(row.get(TARGET_COLUMN))
            except SchemaValidationError as exc:
                raise SchemaValidationError(f"Row {idx}: {exc}") from exc


def stratified_kfold_indices(
    labels: Sequence[int], n_splits: int = 5, seed: int = 42
) -> List[Tuple[List[int], List[int]]]:
    """Deterministic Stratified K-Fold splitter with zero train/val overlap."""
    if n_splits < 2:
        raise ValueError(f"n_splits must be >= 2, got {n_splits}")
    if len(labels) < n_splits:
        raise ValueError(
            f"Number of samples ({len(labels)}) must be >= n_splits ({n_splits})"
        )

    by_class: Dict[int, List[int]] = defaultdict(list)
    for idx, label in enumerate(labels):
        by_class[int(label)].append(idx)

    for cls_label, indices in sorted(by_class.items()):
        if len(indices) < n_splits:
            raise ValueError(
                f"Class {cls_label} has {len(indices)} samples, fewer than n_splits={n_splits}"
            )

    rng = random.Random(seed)
    folds: List[List[int]] = [[] for _ in range(n_splits)]
    for cls_label in sorted(by_class.keys()):
        cls_indices = list(by_class[cls_label])
        rng.shuffle(cls_indices)
        for pos, sample_idx in enumerate(cls_indices):
            folds[pos % n_splits].append(sample_idx)

    splits: List[Tuple[List[int], List[int]]] = []
    for val_fold_idx in range(n_splits):
        val_indices = sorted(folds[val_fold_idx])
        val_set = set(val_indices)
        train_indices = [i for i in range(len(labels)) if i not in val_set]
        splits.append((train_indices, val_indices))
    return splits


def stratified_group_kfold_indices(
    labels: Sequence[int],
    groups: Sequence[Any],
    n_splits: int = 5,
    seed: int = 42,
) -> List[Tuple[List[int], List[int]]]:
    """Deterministic Stratified Group K-Fold splitter (e.g., keyed by RescuerID).

    Ensures zero group overlap between training and validation folds while
    balancing class counts across folds. The group key (RescuerID) is never
    included in model features.
    """
    if n_splits < 2:
        raise ValueError(f"n_splits must be >= 2, got {n_splits}")
    if len(labels) != len(groups):
        raise ValueError("labels and groups must have the same length.")
    if len(labels) < n_splits:
        raise ValueError(
            f"Number of samples ({len(labels)}) must be >= n_splits ({n_splits})"
        )

    grouped_indices: Dict[str, List[int]] = defaultdict(list)
    for idx, grp in enumerate(groups):
        key = _trim_text(grp)
        if not key:
            key = f"__missing_group_{idx}"
        grouped_indices[key].append(idx)

    if len(grouped_indices) < n_splits:
        raise ValueError(
            f"Number of distinct groups ({len(grouped_indices)}) must be >= n_splits ({n_splits})"
        )

    group_keys = sorted(grouped_indices.keys())
    rng = random.Random(seed)
    rng.shuffle(group_keys)
    # Assign largest groups first (greedy stratified bin-packing)
    group_keys.sort(key=lambda k: len(grouped_indices[k]), reverse=True)

    total_pos = sum(1 for y in labels if int(y) == 1)
    total_neg = len(labels) - total_pos
    target_pos = total_pos / n_splits
    target_neg = total_neg / n_splits

    folds: List[List[int]] = [[] for _ in range(n_splits)]
    fold_pos = [0] * n_splits
    fold_neg = [0] * n_splits

    for gkey in group_keys:
        idxs = grouped_indices[gkey]
        g_pos = sum(1 for i in idxs if int(labels[i]) == 1)
        g_neg = len(idxs) - g_pos

        best_fold = 0
        best_cost: Optional[Tuple[float, int, int]] = None
        for f_idx in range(n_splits):
            before_err = (
                ((fold_pos[f_idx] - target_pos) ** 2) / max(1.0, target_pos)
                + ((fold_neg[f_idx] - target_neg) ** 2) / max(1.0, target_neg)
            )
            new_pos = fold_pos[f_idx] + g_pos
            new_neg = fold_neg[f_idx] + g_neg
            after_err = (
                ((new_pos - target_pos) ** 2) / max(1.0, target_pos)
                + ((new_neg - target_neg) ** 2) / max(1.0, target_neg)
            )
            delta_err = after_err - before_err
            cost = (delta_err, len(folds[f_idx]), f_idx)
            if best_cost is None or cost < best_cost:
                best_cost = cost
                best_fold = f_idx

        folds[best_fold].extend(idxs)
        fold_pos[best_fold] += g_pos
        fold_neg[best_fold] += g_neg

    splits: List[Tuple[List[int], List[int]]] = []
    for val_fold_idx in range(n_splits):
        val_indices = sorted(folds[val_fold_idx])
        val_set = set(val_indices)
        train_indices = [i for i in range(len(labels)) if i not in val_set]
        splits.append((train_indices, val_indices))
    return splits


def extract_raw_features(row: Mapping[str, Any]) -> Dict[str, float]:
    """Extracts tabular, ASCII-normalized text, and optional image-quality features.

    Strictly strips all forbidden/leaky columns before touching any values.
    """
    safe_row = AntiLeakageGuard.strip_leaky_columns(row)

    pet_type = _parse_float(safe_row.get("Type"), default=1.0)
    age = max(0.0, _parse_float(safe_row.get("Age"), default=12.0))
    breed1 = _parse_float(safe_row.get("Breed1"), default=0.0)
    breed2 = _parse_float(safe_row.get("Breed2"), default=0.0)
    gender = _parse_float(safe_row.get("Gender"), default=1.0)
    maturity_size = _parse_float(safe_row.get("MaturitySize"), default=2.0)
    vaccinated = _parse_float(safe_row.get("Vaccinated"), default=3.0)
    dewormed = _parse_float(safe_row.get("Dewormed"), default=3.0)
    sterilized = _parse_float(safe_row.get("Sterilized"), default=3.0)
    health = _parse_float(safe_row.get("Health"), default=1.0)
    quantity = max(1.0, _parse_float(safe_row.get("Quantity"), default=1.0))
    fee = max(0.0, _parse_float(safe_row.get("Fee"), default=0.0))
    video_amt = max(0.0, _parse_float(safe_row.get("VideoAmt"), default=0.0))
    photo_amt = max(0.0, _parse_float(safe_row.get("PhotoAmt"), default=0.0))

    medical_ready = (
        (1.0 if int(vaccinated) == 1 else 0.0)
        + (1.0 if int(dewormed) == 1 else 0.0)
        + (1.0 if int(sterilized) == 1 else 0.0)
    ) / 3.0

    # Text readability & listing quality (strict ASCII rules for Python-vs-JS parity)
    description = _trim_text(safe_row.get("Description"))
    char_len = len(description)  # Unicode code points (matches JS Array.from(s).length)
    words = WORD_PATTERN.findall(description)
    word_count = len(words)
    sentences = [
        _trim_text(s) for s in SENTENCE_SPLIT_PATTERN.split(description) if _trim_text(s)
    ]
    sentence_count = max(1, len(sentences)) if word_count > 0 else 0
    avg_word_len = (
        sum(len(w) for w in words) / word_count if word_count > 0 else 0.0
    )
    avg_sentence_len = (
        word_count / sentence_count if sentence_count > 0 else 0.0
    )
    if word_count == 0:
        readability = 0.0
    else:
        raw_readability = (
            1.0
            - 0.02 * max(0.0, avg_sentence_len - 12.0)
            - 0.08 * max(0.0, avg_word_len - 4.5)
        )
        readability = max(0.0, min(1.0, raw_readability))

    # Count only ASCII letters [A-Za-z] so upper_ratio is identical in Python and JS
    ascii_alpha_count = 0
    ascii_upper_count = 0
    for ch in description:
        if ("A" <= ch <= "Z") or ("a" <= ch <= "z"):
            ascii_alpha_count += 1
            if "A" <= ch <= "Z":
                ascii_upper_count += 1
    upper_ratio = (
        ascii_upper_count / ascii_alpha_count if ascii_alpha_count > 0 else 0.0
    )

    # Cheap image-quality signals (optional sidecar columns)
    brightness = _parse_optional_float(safe_row.get("ImageBrightness"))
    sharpness = _parse_optional_float(safe_row.get("ImageSharpness"))
    aspect_ratio = _parse_optional_float(safe_row.get("ImageAspectRatio"))
    has_img_metrics = (
        brightness is not None and sharpness is not None and aspect_ratio is not None
    )
    if has_img_metrics:
        img_brightness_dev = abs(max(0.0, min(1.0, brightness)) - 0.55)
        img_sharpness_norm = max(0.0, min(1.0, sharpness))
        img_aspect_penalty = min(2.0, abs(max(0.2, aspect_ratio) - 1.0))
    else:
        img_brightness_dev = 0.25 if photo_amt == 0 else 0.15
        img_sharpness_norm = 0.0 if photo_amt == 0 else 0.5
        img_aspect_penalty = 0.5 if photo_amt == 0 else 0.2

    return {
        "is_dog": 1.0 if int(pet_type) == 1 else 0.0,
        "age_months_log": math.log1p(age),
        "is_puppy_kitten": 1.0 if age <= 6.0 else 0.0,
        "is_senior": 1.0 if age >= 60.0 else 0.0,
        "is_mixed_breed": 1.0 if (int(breed2) > 0 or int(breed1) == 307) else 0.0,
        "is_male": 1.0 if int(gender) == 1 else 0.0,
        "size_large": 1.0 if int(maturity_size) >= 3 else 0.0,
        "medical_ready_score": medical_ready,
        "health_needs_care": 1.0 if int(health) >= 2 else 0.0,
        "fee_log": math.log1p(fee),
        "is_free": 1.0 if fee == 0.0 else 0.0,
        "quantity_log": math.log1p(quantity),
        "has_video": 1.0 if video_amt > 0 else 0.0,
        "photo_count_log": math.log1p(photo_amt),
        "has_no_photo": 1.0 if photo_amt == 0 else 0.0,
        "desc_char_len_log": math.log1p(char_len),
        "desc_word_count_log": math.log1p(word_count),
        "desc_sentence_count": float(min(sentence_count, 20)),
        "desc_avg_word_len": min(avg_word_len, 15.0),
        "desc_avg_sentence_len": min(avg_sentence_len, 60.0),
        "desc_readability_score": readability,
        "desc_has_cta": 1.0 if CTA_PATTERN.search(description) else 0.0,
        "desc_has_medical_detail": 1.0 if MEDICAL_PATTERN.search(description) else 0.0,
        "desc_upper_ratio": upper_ratio,
        "desc_is_missing": 1.0 if char_len < 15 else 0.0,
        "img_brightness_dev": img_brightness_dev,
        "img_sharpness_norm": img_sharpness_norm,
        "img_aspect_penalty": img_aspect_penalty,
        "has_image_metrics": 1.0 if has_img_metrics else 0.0,
    }


def detect_trained_image_features(rows: Sequence[Mapping[str, Any]]) -> bool:
    """Returns True only when training rows contain real, varying image metrics.

    On tabular-only historical train.csv (where ImageBrightness/ImageSharpness/
    ImageAspectRatio are absent), `has_image_metrics` is identically 0 across
    all rows, so img_* fallback values would collapse into a proxy for
    `has_no_photo`. Returning False excludes image features from training and
    export so UI sliders/canvas never swing the logit out-of-distribution.
    """
    has_flags = set()
    img_brightness_vals = set()
    for row in rows:
        b = _parse_optional_float(row.get("ImageBrightness"))
        s = _parse_optional_float(row.get("ImageSharpness"))
        a = _parse_optional_float(row.get("ImageAspectRatio"))
        present = b is not None and s is not None and a is not None
        has_flags.add(1 if present else 0)
        if present:
            img_brightness_vals.add(round(b, 4))
    # Require real image metrics present AND non-trivial variation across rows
    if 1 not in has_flags:
        return False
    return len(img_brightness_vals) >= 2


def select_active_features(rows: Sequence[Mapping[str, Any]]) -> Tuple[Tuple[str, ...], bool]:
    """Selects active feature columns and reports whether image features are trained."""
    image_trained = detect_trained_image_features(rows)
    if image_trained:
        return FEATURE_NAMES, True
    return TABULAR_AND_TEXT_FEATURE_NAMES, False


class FeaturePreprocessor:
    """Fits standardization statistics strictly inside each CV training fold."""

    def __init__(self, feature_names: Sequence[str] = FEATURE_NAMES) -> None:
        AntiLeakageGuard.assert_no_leakage(feature_names)
        self.feature_names: Tuple[str, ...] = tuple(feature_names)
        self.means: List[float] = [0.0] * len(self.feature_names)
        self.stds: List[float] = [1.0] * len(self.feature_names)
        self._fitted = False

    def fit(self, rows: Sequence[Mapping[str, Any]]) -> "FeaturePreprocessor":
        if not rows:
            raise ValueError("Cannot fit FeaturePreprocessor on empty rows.")
        extracted = [extract_raw_features(r) for r in rows]
        n = len(extracted)
        means: List[float] = []
        stds: List[float] = []
        for name in self.feature_names:
            vals = [item[name] for item in extracted]
            mean = sum(vals) / n
            var = sum((v - mean) ** 2 for v in vals) / n
            std = math.sqrt(var) if var > 1e-12 else 1.0
            means.append(mean)
            stds.append(std)
        self.means = means
        self.stds = stds
        self._fitted = True
        return self

    def transform(self, rows: Sequence[Mapping[str, Any]]) -> List[List[float]]:
        if not self._fitted:
            raise RuntimeError("FeaturePreprocessor must be fit before transform.")
        matrix: List[List[float]] = []
        for row in rows:
            raw = extract_raw_features(row)
            vec = [
                max(-8.0, min(8.0, (raw[name] - mean) / std))
                for name, mean, std in zip(self.feature_names, self.means, self.stds)
            ]
            matrix.append(vec)
        return matrix

    def fit_transform(self, rows: Sequence[Mapping[str, Any]]) -> List[List[float]]:
        return self.fit(rows).transform(rows)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "feature_names": list(self.feature_names),
            "means": list(self.means),
            "stds": list(self.stds),
        }

    @classmethod
    def from_dict(cls, payload: Mapping[str, Any]) -> "FeaturePreprocessor":
        proc = cls(feature_names=payload["feature_names"])
        proc.means = [float(x) for x in payload["means"]]
        proc.stds = [float(x) for x in payload["stds"]]
        proc._fitted = True
        return proc


def _sigmoid(z: float) -> float:
    if z >= 0.0:
        exp_neg = math.exp(-min(z, 60.0))
        return 1.0 / (1.0 + exp_neg)
    exp_pos = math.exp(max(z, -60.0))
    return exp_pos / (1.0 + exp_pos)


class MajorityPriorBaseline:
    """Transparent naive baseline predicting training-fold positive class prior."""

    def __init__(self) -> None:
        self.prior: float = 0.5

    def fit(self, X: Sequence[Sequence[float]], y: Sequence[int]) -> "MajorityPriorBaseline":
        if not y:
            raise ValueError("Cannot fit MajorityPriorBaseline on empty labels.")
        raw_prior = sum(int(v) for v in y) / len(y)
        self.prior = max(1e-6, min(1.0 - 1e-6, raw_prior))
        return self

    def predict_proba(self, X: Sequence[Sequence[float]]) -> List[float]:
        return [self.prior for _ in X]


class RegularizedLogisticModel:
    """L2-regularized binary logistic regression (stdlib-first, optional numpy/sklearn)."""

    def __init__(
        self,
        l2: float = 1.0,
        learning_rate: float = 0.25,
        max_iter: int = 350,
        tol: float = 1e-6,
        backend: str = "auto",
    ) -> None:
        if backend not in ("auto", "stdlib", "sklearn"):
            raise ValueError(f"Unsupported backend: {backend!r}")
        if backend == "sklearn" and not SKLEARN_AVAILABLE:
            raise ImportError("scikit-learn requested but not installed.")
        self.l2 = l2
        self.learning_rate = learning_rate
        self.max_iter = max_iter
        self.tol = tol
        self.backend = backend
        self.resolved_backend: str = "stdlib"
        self.weights: List[float] = []
        self.bias: float = 0.0

    def fit(self, X: Sequence[Sequence[float]], y: Sequence[int]) -> "RegularizedLogisticModel":
        if not X or not y or len(X) != len(y):
            raise ValueError("X and y must be non-empty and have equal length.")
        n_samples = len(X)
        n_features = len(X[0])

        use_sklearn = (
            self.backend == "sklearn" or (self.backend == "auto" and SKLEARN_AVAILABLE)
        )
        if use_sklearn and _SklearnLR is not None:
            clf = _SklearnLR(
                C=1.0 / max(self.l2, 1e-6),
                max_iter=max(self.max_iter, 500),
                solver="lbfgs",
                random_state=42,
            )
            clf.fit(X, y)
            self.weights = [float(w) for w in clf.coef_[0]]
            self.bias = float(clf.intercept_[0])
            self.resolved_backend = "sklearn"
            return self

        if self.backend == "auto" and NUMPY_AVAILABLE and _np is not None:
            self._fit_numpy(X, y)
            self.resolved_backend = "numpy"
            return self

        self._fit_stdlib(X, y, n_samples, n_features)
        self.resolved_backend = "stdlib"
        return self

    def _fit_numpy(self, X: Sequence[Sequence[float]], y: Sequence[int]) -> None:
        X_arr = _np.asarray(X, dtype=_np.float64)
        y_arr = _np.asarray(y, dtype=_np.float64)
        n_samples, n_features = X_arr.shape
        w = _np.zeros(n_features, dtype=_np.float64)
        pos_rate = float(_np.clip(y_arr.mean(), 1e-4, 1.0 - 1e-4))
        b = math.log(pos_rate / (1.0 - pos_rate))
        reg_scale = self.l2 / n_samples

        for _ in range(self.max_iter):
            logits = _np.clip(_np.sum(X_arr * w, axis=1) + b, -40.0, 40.0)
            preds = 1.0 / (1.0 + _np.exp(-logits))
            diff = preds - y_arr
            grad_w = _np.sum(X_arr * diff[:, None], axis=0) / n_samples + reg_scale * w
            grad_b = float(diff.mean())
            step_w = self.learning_rate * grad_w
            step_b = self.learning_rate * grad_b
            w -= step_w
            b -= step_b
            if float(_np.max(_np.abs(step_w))) < self.tol and abs(step_b) < self.tol:
                break

        self.weights = [float(v) for v in w.tolist()]
        self.bias = float(b)

    def _fit_stdlib(
        self,
        X: Sequence[Sequence[float]],
        y: Sequence[int],
        n_samples: int,
        n_features: int,
    ) -> None:
        w = [0.0] * n_features
        pos_rate = max(1e-4, min(1.0 - 1e-4, sum(y) / n_samples))
        b = math.log(pos_rate / (1.0 - pos_rate))
        inv_n = 1.0 / n_samples
        reg_scale = self.l2 * inv_n

        for _ in range(self.max_iter):
            grad_w = [0.0] * n_features
            grad_b = 0.0
            for row, target in zip(X, y):
                z = b
                for wj, xj in zip(w, row):
                    z += wj * xj
                err = _sigmoid(z) - target
                grad_b += err
                for j in range(n_features):
                    grad_w[j] += err * row[j]

            max_step = abs(self.learning_rate * grad_b * inv_n)
            b -= self.learning_rate * grad_b * inv_n
            for j in range(n_features):
                step = self.learning_rate * (grad_w[j] * inv_n + reg_scale * w[j])
                w[j] -= step
                if abs(step) > max_step:
                    max_step = abs(step)
            if max_step < self.tol:
                break

        self.weights = w
        self.bias = b

    def predict_proba(self, X: Sequence[Sequence[float]]) -> List[float]:
        probs: List[float] = []
        for row in X:
            z = self.bias
            for wj, xj in zip(self.weights, row):
                z += wj * xj
            probs.append(_sigmoid(z))
        return probs

    def export_artifact(
        self,
        preprocessor: FeaturePreprocessor,
        metadata: Optional[Mapping[str, Any]] = None,
        threshold: float = 0.5,
        image_features_trained: Optional[bool] = None,
    ) -> Dict[str, Any]:
        """Exports compact JSON weights for static client-side inference.

        Never embeds local filesystem paths. Stores fixed canonical source
        labels (`synthetic_fixture` or `kaggle_historical_csv`) only.
        """
        meta = dict(metadata or {})
        is_synthetic = bool(meta.get("is_synthetic", True))
        canonical_source = (
            "synthetic_fixture" if is_synthetic else "kaggle_historical_csv"
        )
        verification_tag = (
            "SYNTHETIC_VERIFICATION_ONLY — replace after downloading official Kaggle historical train.csv"
            if is_synthetic
            else "KAGGLE_HISTORICAL_CSV_TRAINED"
        )
        if image_features_trained is None:
            image_features_trained = any(
                f in IMAGE_FEATURE_NAMES for f in preprocessor.feature_names
            )

        feature_groups: List[Dict[str, str]] = []
        for fname in preprocessor.feature_names:
            if fname.startswith("desc_"):
                group = "text_readability"
            elif fname in IMAGE_FEATURE_NAMES:
                group = "image_quality"
            else:
                group = "tabular"
            feature_groups.append({"name": fname, "group": group})

        # Strip any path-like keys from metadata to guarantee zero path leakage
        safe_meta = {
            k: v
            for k, v in meta.items()
            if k not in ("raw_data_source", "data_path", "file_path")
        }
        safe_meta["dataset_label"] = canonical_source

        return {
            "schema_version": "1.1",
            "model_type": "l2_regularized_logistic",
            "resolved_backend": self.resolved_backend,
            "data_source": canonical_source,
            "is_synthetic": is_synthetic,
            "image_features_trained": bool(image_features_trained),
            "verification_tag": verification_tag,
            "banner_message": SYNTHETIC_WEB_BANNER if is_synthetic else None,
            "threshold": threshold,
            "thresholds": {
                "high": 0.65,
                "medium": 0.40,
                "binary": threshold,
            },
            "feature_schema": feature_groups,
            "bias": round(self.bias, 10),
            "weights": [round(w, 10) for w in self.weights],
            "preprocessor": {
                "feature_names": list(preprocessor.feature_names),
                "means": [round(m, 10) for m in preprocessor.means],
                "stds": [round(s, 10) for s in preprocessor.stds],
            },
            "metadata": safe_meta,
        }


def score_single_record(
    record: Mapping[str, Any], artifact: Mapping[str, Any]
) -> Dict[str, Any]:
    """Scores one unseen pet listing using an exported static model artifact."""
    image_trained = bool(artifact.get("image_features_trained", False))
    effective_record = dict(record)
    if not image_trained:
        for img_col in ("ImageBrightness", "ImageSharpness", "ImageAspectRatio"):
            effective_record.pop(img_col, None)

    proc = FeaturePreprocessor.from_dict(artifact["preprocessor"])
    vec = proc.transform([effective_record])[0]
    weights = [float(w) for w in artifact["weights"]]
    bias = float(artifact["bias"])
    contributions: List[Dict[str, Any]] = []
    z = bias
    for name, w, x in zip(proc.feature_names, weights, vec):
        if not image_trained and name in IMAGE_FEATURE_NAMES:
            continue
        contrib = w * x
        z += contrib
        contributions.append(
            {
                "feature": name,
                "standardized_value": round(x, 6),
                "weight": round(w, 6),
                "contribution": round(contrib, 6),
            }
        )
    prob = _sigmoid(z)

    thresholds = artifact.get("thresholds") or {}
    high_thr = float(thresholds.get("high", 0.65))
    med_thr = float(thresholds.get("medium", 0.40))
    if prob >= high_thr:
        tier = "high"
    elif prob >= med_thr:
        tier = "medium"
    else:
        tier = "low"

    contributions.sort(key=lambda item: abs(item["contribution"]), reverse=True)
    top_risk = [c for c in contributions if c["contribution"] > 0][:4]
    top_protective = [c for c in contributions if c["contribution"] < 0][:4]

    raw = extract_raw_features(record)
    tips: List[str] = []
    if raw["has_no_photo"] >= 1.0 or raw["photo_count_log"] < math.log1p(2):
        tips.append("Add at least 3 bright, sharp photos showing the pet clearly.")
    if raw["desc_is_missing"] >= 1.0 or raw["desc_word_count_log"] < math.log1p(25):
        tips.append("Write a 40-100 word bio covering temperament and daily routine.")
    if raw["desc_has_medical_detail"] < 1.0:
        tips.append("State vaccination, deworming, and sterilization status explicitly.")
    if raw["desc_has_cta"] < 1.0:
        tips.append("Close with a clear digital sponsorship or adoption call to action.")
    if raw["has_image_metrics"] >= 1.0 and (
        raw["img_brightness_dev"] > 0.22 or raw["img_sharpness_norm"] < 0.45
    ):
        prefix = "" if image_trained else "[Photo advisory] "
        tips.append(
            f"{prefix}Replace dark or blurry photos with a well-lit natural-light shot."
        )
    if not tips:
        tips.append("Listing fundamentals look strong; highlight a specific digital care goal.")

    return {
        "raw_logit": round(z, 8),
        "urgency_probability": round(prob, 6),
        "urgency_tier": tier,
        "data_source": artifact.get("data_source", "unknown"),
        "is_synthetic": bool(artifact.get("is_synthetic", True)),
        "image_features_trained": image_trained,
        "feature_contributions": contributions[:8],
        "top_risk_drivers": top_risk,
        "top_protective_drivers": top_protective,
        "actionable_tips": tips[:4],
    }


def _compute_roc_auc(y_true: Sequence[int], y_prob: Sequence[float]) -> float:
    """Exact tie-aware Wilcoxon-Mann-Whitney ROC-AUC in pure Python."""
    n_pos = sum(1 for y in y_true if y == 1)
    n_neg = len(y_true) - n_pos
    if n_pos == 0 or n_neg == 0:
        return 0.5

    paired = sorted(zip(y_prob, y_true), key=lambda item: item[0])
    rank_sum_pos = 0.0
    idx = 0
    n = len(paired)
    while idx < n:
        end = idx
        while end + 1 < n and paired[end + 1][0] == paired[idx][0]:
            end += 1
        avg_rank = 0.5 * (idx + 1 + end + 1)
        pos_in_tie = sum(1 for k in range(idx, end + 1) if paired[k][1] == 1)
        rank_sum_pos += pos_in_tie * avg_rank
        idx = end + 1

    u_stat = rank_sum_pos - (n_pos * (n_pos + 1)) / 2.0
    return u_stat / (n_pos * n_neg)


def compute_binary_metrics(
    y_true: Sequence[int],
    y_prob: Sequence[float],
    threshold: float = 0.5,
    n_bins: int = 5,
) -> Dict[str, Any]:
    """Computes accuracy, macro-F1, ROC-AUC, Brier, log-loss, and calibration."""
    if not y_true or len(y_true) != len(y_prob):
        raise ValueError("y_true and y_prob must be non-empty and equal length.")

    n = len(y_true)
    tp = fp = tn = fn = 0
    brier_sum = 0.0
    logloss_sum = 0.0

    for truth, prob in zip(y_true, y_prob):
        p = max(1e-7, min(1.0 - 1e-7, float(prob)))
        pred = 1 if p >= threshold else 0
        if truth == 1 and pred == 1:
            tp += 1
        elif truth == 0 and pred == 1:
            fp += 1
        elif truth == 0 and pred == 0:
            tn += 1
        else:
            fn += 1
        brier_sum += (p - truth) ** 2
        logloss_sum += -(truth * math.log(p) + (1 - truth) * math.log(1.0 - p))

    accuracy = (tp + tn) / n
    pos_prec = tp / (tp + fp) if (tp + fp) > 0 else 0.0
    pos_rec = tp / (tp + fn) if (tp + fn) > 0 else 0.0
    pos_f1 = (
        2.0 * pos_prec * pos_rec / (pos_prec + pos_rec)
        if (pos_prec + pos_rec) > 0
        else 0.0
    )

    neg_prec = tn / (tn + fn) if (tn + fn) > 0 else 0.0
    neg_rec = tn / (tn + fp) if (tn + fp) > 0 else 0.0
    neg_f1 = (
        2.0 * neg_prec * neg_rec / (neg_prec + neg_rec)
        if (neg_prec + neg_rec) > 0
        else 0.0
    )
    macro_f1 = 0.5 * (pos_f1 + neg_f1)
    roc_auc = _compute_roc_auc(y_true, y_prob)
    brier = brier_sum / n
    log_loss = logloss_sum / n

    bins: List[Dict[str, Any]] = []
    ece = 0.0
    for b_idx in range(n_bins):
        low = b_idx / n_bins
        high = (b_idx + 1) / n_bins
        members = [
            (truth, prob)
            for truth, prob in zip(y_true, y_prob)
            if (low <= prob < high) or (b_idx == n_bins - 1 and prob == high)
        ]
        if members:
            mean_prob = sum(p for _, p in members) / len(members)
            emp_rate = sum(t for t, _ in members) / len(members)
            ece += (len(members) / n) * abs(mean_prob - emp_rate)
            bins.append(
                {
                    "bin": f"[{low:.2f}, {high:.2f}]",
                    "count": len(members),
                    "mean_pred_prob": round(mean_prob, 4),
                    "empirical_positive_rate": round(emp_rate, 4),
                }
            )
        else:
            bins.append(
                {
                    "bin": f"[{low:.2f}, {high:.2f}]",
                    "count": 0,
                    "mean_pred_prob": None,
                    "empirical_positive_rate": None,
                }
            )

    return {
        "n_samples": n,
        "positive_rate": round(sum(y_true) / n, 4),
        "threshold": threshold,
        "accuracy": round(accuracy, 4),
        "macro_f1": round(macro_f1, 4),
        "positive_f1": round(pos_f1, 4),
        "precision": round(pos_prec, 4),
        "recall": round(pos_rec, 4),
        "roc_auc": round(roc_auc, 4),
        "brier_score": round(brier, 4),
        "log_loss": round(log_loss, 4),
        "calibration_ece": round(ece, 4),
        "calibration_bins": bins,
        "confusion_matrix": {"tp": tp, "fp": fp, "tn": tn, "fn": fn},
    }


def _summarize_subgroups(
    group_keys: Sequence[str],
    y_true: Sequence[int],
    y_prob: Sequence[float],
    threshold: float,
) -> Dict[str, Dict[str, Any]]:
    grouped: Dict[str, List[Tuple[int, float]]] = defaultdict(list)
    for key, truth, prob in zip(group_keys, y_true, y_prob):
        grouped[key].append((truth, prob))

    summary: Dict[str, Dict[str, Any]] = {}
    for key in sorted(grouped.keys()):
        items = grouped[key]
        count = len(items)
        errors = sum(1 for t, p in items if (1 if p >= threshold else 0) != t)
        pos = sum(t for t, _ in items)
        mean_p = sum(p for _, p in items) / count
        summary[key] = {
            "count": count,
            "error_rate": round(errors / count, 4),
            "positive_rate": round(pos / count, 4),
            "mean_pred_prob": round(mean_p, 4),
        }
    return summary


def build_error_analysis(
    rows: Sequence[Mapping[str, Any]],
    y_true: Sequence[int],
    y_prob: Sequence[float],
    threshold: float = 0.5,
    top_k: int = 5,
) -> Dict[str, Any]:
    """Generates honest subgroup error breakdowns and worst misclassifications."""
    photo_groups: List[str] = []
    desc_groups: List[str] = []
    age_groups: List[str] = []
    species_groups: List[str] = []
    speed_groups: List[str] = []

    false_positives: List[Dict[str, Any]] = []
    false_negatives: List[Dict[str, Any]] = []

    for idx, (row, truth, prob) in enumerate(zip(rows, y_true, y_prob)):
        photo_amt = _parse_float(row.get("PhotoAmt"), default=0.0)
        desc = _trim_text(row.get("Description"))
        age = _parse_float(row.get("Age"), default=12.0)
        pet_type = int(_parse_float(row.get("Type"), default=1.0))
        speed = str(row.get(TARGET_COLUMN, "unknown"))

        photo_groups.append("no_photo" if photo_amt == 0 else "has_photo")
        desc_groups.append("short_or_missing_desc" if len(desc) < 30 else "detailed_desc")
        if age <= 6:
            age_groups.append("puppy_or_kitten")
        elif age >= 60:
            age_groups.append("senior")
        else:
            age_groups.append("adult")
        species_groups.append("dog" if pet_type == 1 else "cat")
        speed_groups.append(f"speed_{speed}")

        pred = 1 if prob >= threshold else 0
        if pred != truth:
            flags: List[str] = []
            if photo_amt == 0:
                flags.append("no_photo")
            if len(desc) < 30:
                flags.append("short_description")
            if age >= 60:
                flags.append("senior_pet")
            if _parse_float(row.get("Health"), default=1.0) >= 2:
                flags.append("health_needs_care")

            item = {
                "row_index": idx,
                "pet_id": str(row.get("PetID", f"row_{idx}")),
                "adoption_speed": int(_parse_float(row.get(TARGET_COLUMN), default=-1)),
                "true_label": int(truth),
                "pred_prob": round(float(prob), 4),
                "diagnostic_flags": flags or ["residual_unobserved_factors"],
            }
            if pred == 1 and truth == 0:
                false_positives.append(item)
            else:
                false_negatives.append(item)

    false_positives.sort(key=lambda item: item["pred_prob"], reverse=True)
    false_negatives.sort(key=lambda item: item["pred_prob"])

    return {
        "subgroups": {
            "photo_presence": _summarize_subgroups(photo_groups, y_true, y_prob, threshold),
            "description_quality": _summarize_subgroups(desc_groups, y_true, y_prob, threshold),
            "age_group": _summarize_subgroups(age_groups, y_true, y_prob, threshold),
            "species": _summarize_subgroups(species_groups, y_true, y_prob, threshold),
            "adoption_speed_bucket": _summarize_subgroups(speed_groups, y_true, y_prob, threshold),
        },
        "top_confident_false_positives": false_positives[:top_k],
        "top_confident_false_negatives": false_negatives[:top_k],
    }


def generate_synthetic_dataset(
    n_samples: int = 240, seed: int = 42
) -> List[Dict[str, Any]]:
    """Generates schema-compatible synthetic PetFinder rows for offline testing ONLY."""
    if n_samples < 20:
        raise ValueError("n_samples must be >= 20 for stratified CV verification.")

    rng = random.Random(seed)
    good_bios = [
        "Friendly vaccinated and dewormed companion looking for a loving forever home. Please adopt or sponsor daily care today.",
        "Gentle sterilized shelter pet who enjoys calm walks and family time. Healthy, microchipped, and ready to adopt.",
        "Playful rescued youngster, fully vaccinated and healthy. Help support shelter care or foster this sweet companion.",
    ]
    mediocre_bios = [
        "Found near a park last week. Eats well and sleeps indoors.",
        "Calm pet staying at local shelter. Likes quiet spaces and treats.",
        "Needs patient owner who can spend time each evening.",
    ]
    poor_bios = [
        "",
        "CALL NOW!!",
        "FREE PET URGENT",
        "Nice.",
    ]

    rows: List[Dict[str, Any]] = []
    for idx in range(n_samples):
        pet_type = 1 if rng.random() < 0.55 else 2
        age_bucket = rng.random()
        if age_bucket < 0.30:
            age = rng.randint(1, 6)
        elif age_bucket < 0.80:
            age = rng.randint(7, 48)
        else:
            age = rng.randint(60, 120)

        is_mixed = rng.random() < 0.60
        breed1 = 307 if is_mixed else rng.choice([103, 109, 265, 266, 299])
        breed2 = rng.choice([0, 307]) if is_mixed else 0
        gender = rng.choice([1, 2, 3])
        maturity_size = rng.choice([1, 2, 2, 3, 4])
        fur_length = rng.choice([1, 2, 3])
        vaccinated = rng.choice([1, 1, 2, 3])
        dewormed = rng.choice([1, 1, 2, 3])
        sterilized = rng.choice([1, 2, 2, 3])
        health = 1 if rng.random() < 0.82 else rng.choice([2, 3])
        quantity = 1 if rng.random() < 0.80 else rng.randint(2, 5)
        fee = 0 if rng.random() < 0.72 else rng.choice([20, 50, 100, 200, 300])
        video_amt = 1 if rng.random() < 0.12 else 0
        photo_amt = 0 if rng.random() < 0.14 else rng.randint(1, 7)

        bio_roll = rng.random()
        if bio_roll < 0.42:
            description = rng.choice(good_bios)
        elif bio_roll < 0.78:
            description = rng.choice(mediocre_bios)
        else:
            description = rng.choice(poor_bios)

        brightness = round(rng.uniform(0.18, 0.88), 3) if photo_amt > 0 else 0.15
        sharpness = round(rng.uniform(0.25, 0.95), 3) if photo_amt > 0 else 0.10
        aspect_ratio = round(rng.uniform(0.65, 1.65), 3) if photo_amt > 0 else 1.50

        med_count = sum(1 for x in (vaccinated, dewormed, sterilized) if x == 1)
        logit = (
            -0.35
            + 0.022 * min(age, 96)
            - 0.75 * (1.0 if age <= 6 else 0.0)
            + 1.15 * (1.0 if photo_amt == 0 else 0.0)
            - 0.22 * math.log1p(photo_amt)
            - 0.40 * med_count
            + 0.85 * (1.0 if health >= 2 else 0.0)
            + 0.28 * math.log1p(fee)
            + 0.80 * (1.0 if len(description) < 15 else 0.0)
            - 0.65 * (1.0 if CTA_PATTERN.search(description) else 0.0)
            - 0.55 * (sharpness - 0.5)
            + 1.20 * abs(brightness - 0.55)
            + rng.gauss(0.0, 1.05)
        )
        prob_urgent = _sigmoid(logit)
        is_urgent = rng.random() < prob_urgent
        if is_urgent:
            adoption_speed = 4 if rng.random() < 0.55 else 3
        else:
            adoption_speed = rng.choices([0, 1, 2], weights=[0.12, 0.42, 0.46])[0]

        rows.append(
            {
                "PetID": f"SYN_{idx + 1:05d}",
                "Name": f"SyntheticPet_{idx + 1:04d}",
                "Type": pet_type,
                "Age": age,
                "Breed1": breed1,
                "Breed2": breed2,
                "Gender": gender,
                "Color1": rng.randint(1, 7),
                "Color2": rng.randint(0, 7),
                "Color3": rng.randint(0, 7),
                "MaturitySize": maturity_size,
                "FurLength": fur_length,
                "Vaccinated": vaccinated,
                "Dewormed": dewormed,
                "Sterilized": sterilized,
                "Health": health,
                "Quantity": quantity,
                "Fee": fee,
                "State": rng.choice([41326, 41327, 41330, 41401]),
                "RescuerID": f"SYN_RESC_{(idx % 35) + 1:03d}",
                "VideoAmt": video_amt,
                "PhotoAmt": photo_amt,
                "Description": description,
                "ImageBrightness": brightness,
                "ImageSharpness": sharpness,
                "ImageAspectRatio": aspect_ratio,
                "AdoptionSpeed": adoption_speed,
            }
        )
    return rows


def load_csv_dataset(csv_path: Path) -> List[Dict[str, Any]]:
    """Loads a PetFinder.my CSV file using utf-8-sig (handles BOM-prefixed CSVs)."""
    if not csv_path.exists():
        raise FileNotFoundError(f"Dataset CSV not found: {csv_path.name}")
    with csv_path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        rows = [dict(row) for row in reader]
    return rows


def _evaluate_splits(
    records: Sequence[Mapping[str, Any]],
    labels: Sequence[int],
    splits: Sequence[Tuple[List[int], List[int]]],
    active_features: Sequence[str],
    *,
    l2: float,
    backend: str,
    threshold: float,
) -> Dict[str, Any]:
    oof_baseline: List[float] = [0.0] * len(records)
    oof_model: List[float] = [0.0] * len(records)
    fold_summaries: List[Dict[str, Any]] = []
    resolved_backend = backend

    for fold_idx, (train_idx, val_idx) in enumerate(splits):
        train_rows = [records[i] for i in train_idx]
        val_rows = [records[i] for i in val_idx]
        y_train = [labels[i] for i in train_idx]
        y_val = [labels[i] for i in val_idx]

        preprocessor = FeaturePreprocessor(active_features)
        X_train = preprocessor.fit_transform(train_rows)
        X_val = preprocessor.transform(val_rows)

        baseline = MajorityPriorBaseline().fit(X_train, y_train)
        base_probs = baseline.predict_proba(X_val)

        model = RegularizedLogisticModel(l2=l2, backend=backend).fit(X_train, y_train)
        resolved_backend = model.resolved_backend
        model_probs = model.predict_proba(X_val)

        for local_i, global_i in enumerate(val_idx):
            oof_baseline[global_i] = base_probs[local_i]
            oof_model[global_i] = model_probs[local_i]

        fold_metrics = compute_binary_metrics(y_val, model_probs, threshold=threshold)
        fold_summaries.append(
            {
                "fold": fold_idx + 1,
                "n_val": len(val_idx),
                "accuracy": fold_metrics["accuracy"],
                "macro_f1": fold_metrics["macro_f1"],
                "roc_auc": fold_metrics["roc_auc"],
                "brier_score": fold_metrics["brier_score"],
            }
        )

    baseline_metrics = compute_binary_metrics(labels, oof_baseline, threshold=threshold)
    model_metrics = compute_binary_metrics(labels, oof_model, threshold=threshold)
    lift = {
        "accuracy_lift": round(
            model_metrics["accuracy"] - baseline_metrics["accuracy"], 4
        ),
        "macro_f1_lift": round(
            model_metrics["macro_f1"] - baseline_metrics["macro_f1"], 4
        ),
        "roc_auc_lift": round(
            model_metrics["roc_auc"] - baseline_metrics["roc_auc"], 4
        ),
        "brier_reduction": round(
            baseline_metrics["brier_score"] - model_metrics["brier_score"], 4
        ),
    }
    return {
        "resolved_backend": resolved_backend,
        "oof_baseline": oof_baseline,
        "oof_model": oof_model,
        "baseline_metrics": baseline_metrics,
        "model_metrics": model_metrics,
        "lift_vs_baseline": lift,
        "fold_metrics": fold_summaries,
    }


def run_pipeline(
    records: Sequence[Mapping[str, Any]],
    *,
    is_synthetic: bool,
    data_source: str,
    n_splits: int = 5,
    seed: int = 42,
    l2: float = 1.0,
    backend: str = "auto",
    threshold: float = 0.5,
) -> Dict[str, Any]:
    """Runs schema validation, Stratified & RescuerID-Group CV, and error analysis."""
    validate_schema(records, require_target=True)
    active_features, image_features_trained = select_active_features(records)
    AntiLeakageGuard.assert_no_leakage(active_features)

    canonical_source = "synthetic_fixture" if is_synthetic else "kaggle_historical_csv"
    labels = [adoption_speed_to_urgency(row[TARGET_COLUMN]) for row in records]

    # 1. Plain Stratified K-Fold CV
    strat_splits = stratified_kfold_indices(labels, n_splits=n_splits, seed=seed)
    strat_eval = _evaluate_splits(
        records,
        labels,
        strat_splits,
        active_features,
        l2=l2,
        backend=backend,
        threshold=threshold,
    )

    # 2. RescuerID-Grouped Stratified K-Fold CV (leakage sensitivity check)
    group_cv: Optional[Dict[str, Any]] = None
    if all(GROUP_COLUMN in row for row in records):
        raw_groups = [row.get(GROUP_COLUMN) for row in records]
        distinct_groups = {
            _trim_text(g) or f"__missing_{i}" for i, g in enumerate(raw_groups)
        }
        if len(distinct_groups) >= n_splits:
            group_splits = stratified_group_kfold_indices(
                labels, raw_groups, n_splits=n_splits, seed=seed
            )
            group_eval = _evaluate_splits(
                records,
                labels,
                group_splits,
                active_features,
                l2=l2,
                backend=backend,
                threshold=threshold,
            )
            group_cv = {
                "group_column": GROUP_COLUMN,
                "n_distinct_groups": len(distinct_groups),
                "baseline_oof_metrics": group_eval["baseline_metrics"],
                "model_oof_metrics": group_eval["model_metrics"],
                "lift_vs_baseline": group_eval["lift_vs_baseline"],
                "fold_metrics": group_eval["fold_metrics"],
            }

    error_analysis = build_error_analysis(
        records, labels, strat_eval["oof_model"], threshold=threshold, top_k=5
    )

    # Fit final exportable artifact on full dataset
    full_preprocessor = FeaturePreprocessor(active_features)
    X_full = full_preprocessor.fit_transform(records)
    full_model = RegularizedLogisticModel(l2=l2, backend=backend).fit(X_full, labels)

    top_weights = sorted(
        zip(active_features, full_model.weights),
        key=lambda item: abs(item[1]),
        reverse=True,
    )[:8]

    artifact_meta: Dict[str, Any] = {
        "is_synthetic": is_synthetic,
        "dataset_label": canonical_source,
        "n_samples": len(records),
        "n_splits": n_splits,
        "seed": seed,
        "oof_roc_auc": strat_eval["model_metrics"]["roc_auc"],
        "oof_macro_f1": strat_eval["model_metrics"]["macro_f1"],
        "oof_accuracy": strat_eval["model_metrics"]["accuracy"],
        "oof_brier_score": strat_eval["model_metrics"]["brier_score"],
        "baseline_roc_auc": strat_eval["baseline_metrics"]["roc_auc"],
        "baseline_brier_score": strat_eval["baseline_metrics"]["brier_score"],
    }
    if group_cv is not None:
        artifact_meta["group_cv_roc_auc"] = group_cv["model_oof_metrics"]["roc_auc"]
        artifact_meta["group_cv_macro_f1"] = group_cv["model_oof_metrics"]["macro_f1"]
        artifact_meta["group_cv_brier_score"] = group_cv["model_oof_metrics"]["brier_score"]

    artifact = full_model.export_artifact(
        full_preprocessor,
        metadata=artifact_meta,
        threshold=threshold,
        image_features_trained=image_features_trained,
    )

    return {
        "is_synthetic": is_synthetic,
        "disclaimer": SYNTHETIC_DISCLAIMER if is_synthetic else None,
        "data_source": canonical_source,
        "image_features_trained": image_features_trained,
        "n_samples": len(records),
        "n_features": len(active_features),
        "n_splits": n_splits,
        "seed": seed,
        "resolved_backend": strat_eval["resolved_backend"],
        "baseline_oof_metrics": strat_eval["baseline_metrics"],
        "model_oof_metrics": strat_eval["model_metrics"],
        "lift_vs_baseline": strat_eval["lift_vs_baseline"],
        "fold_metrics": strat_eval["fold_metrics"],
        "group_cv": group_cv,
        "top_feature_weights": [
            {"feature": name, "weight": round(weight, 4)}
            for name, weight in top_weights
        ],
        "error_analysis": error_analysis,
        "exportable_artifact": artifact,
    }


def format_report_markdown(report: Mapping[str, Any]) -> str:
    """Renders pipeline CV results & error analysis into Writeup-ready Markdown."""
    lines: List[str] = []
    lines.append("# PetFinder.my - AI Fur Good: Offline ML Pipeline Report")
    lines.append("")
    if report["is_synthetic"]:
        lines.append(f"> **WARNING**: {report['disclaimer']}")
        lines.append("")

    lines.append(
        f"- **Data Source**: `{report['data_source']}` "
        f"(`is_synthetic={report['is_synthetic']}`, "
        f"`image_features_trained={report['image_features_trained']}`)"
    )
    lines.append(
        f"- **Samples / Features / CV**: {report['n_samples']} rows, "
        f"{report['n_features']} leak-guarded features, "
        f"{report['n_splits']}-fold Stratified CV (seed={report['seed']}, backend=`{report['resolved_backend']}`)"
    )
    lines.append("")
    lines.append("## Out-of-Fold Evaluation vs Majority Prior Baseline (Plain Stratified K-Fold)")
    lines.append("")
    lines.append("| Metric | Majority Prior Baseline | L2 Classical Logistic | Delta |")
    lines.append("|---|---:|---:|---:|")

    base = report["baseline_oof_metrics"]
    mod = report["model_oof_metrics"]
    lift = report["lift_vs_baseline"]
    lines.append(
        f"| Accuracy | {base['accuracy']:.4f} | {mod['accuracy']:.4f} | {lift['accuracy_lift']:+.4f} |"
    )
    lines.append(
        f"| Macro-F1 | {base['macro_f1']:.4f} | {mod['macro_f1']:.4f} | {lift['macro_f1_lift']:+.4f} |"
    )
    lines.append(
        f"| ROC-AUC | {base['roc_auc']:.4f} | {mod['roc_auc']:.4f} | {lift['roc_auc_lift']:+.4f} |"
    )
    lines.append(
        f"| Brier Score (lower is better) | {base['brier_score']:.4f} | {mod['brier_score']:.4f} | {-lift['brier_reduction']:+.4f} |"
    )
    lines.append(
        f"| Calibration ECE (lower is better) | {base['calibration_ece']:.4f} | {mod['calibration_ece']:.4f} | {mod['calibration_ece'] - base['calibration_ece']:+.4f} |"
    )

    if report.get("group_cv"):
        gcv = report["group_cv"]
        gbase = gcv["baseline_oof_metrics"]
        gmod = gcv["model_oof_metrics"]
        glift = gcv["lift_vs_baseline"]
        lines.append("")
        lines.append(
            f"## RescuerID-Grouped Stratified K-Fold Sensitivity ({gcv['n_distinct_groups']} distinct rescuers, zero group overlap)"
        )
        lines.append("")
        lines.append("| Metric | Majority Prior Baseline | L2 Classical Logistic | Delta |")
        lines.append("|---|---:|---:|---:|")
        lines.append(
            f"| Accuracy | {gbase['accuracy']:.4f} | {gmod['accuracy']:.4f} | {glift['accuracy_lift']:+.4f} |"
        )
        lines.append(
            f"| Macro-F1 | {gbase['macro_f1']:.4f} | {gmod['macro_f1']:.4f} | {glift['macro_f1_lift']:+.4f} |"
        )
        lines.append(
            f"| ROC-AUC | {gbase['roc_auc']:.4f} | {gmod['roc_auc']:.4f} | {glift['roc_auc_lift']:+.4f} |"
        )
        lines.append(
            f"| Brier Score (lower is better) | {gbase['brier_score']:.4f} | {gmod['brier_score']:.4f} | {-glift['brier_reduction']:+.4f} |"
        )
        lines.append(
            f"| Calibration ECE (lower is better) | {gbase['calibration_ece']:.4f} | {gmod['calibration_ece']:.4f} | {gmod['calibration_ece'] - gbase['calibration_ece']:+.4f} |"
        )

    lines.append("")
    lines.append("## Top Interpretable Feature Weights (Standardized)")
    lines.append("")
    lines.append("| Feature | Weight (+ increases urgency risk) |")
    lines.append("|---|---:|")
    for item in report["top_feature_weights"]:
        lines.append(f"| `{item['feature']}` | {item['weight']:+.4f} |")

    lines.append("")
    lines.append("## Subgroup Error Analysis (OOF)")
    lines.append("")
    lines.append("| Dimension | Subgroup | Count | Error Rate | Positive Rate | Mean Pred Prob |")
    lines.append("|---|---|---:|---:|---:|---:|")
    for dim, groups in report["error_analysis"]["subgroups"].items():
        for name, stats in groups.items():
            lines.append(
                f"| `{dim}` | `{name}` | {stats['count']} | "
                f"{stats['error_rate']:.4f} | {stats['positive_rate']:.4f} | "
                f"{stats['mean_pred_prob']:.4f} |"
            )

    return "\n".join(lines)


def format_report_json(report: Mapping[str, Any], include_artifact: bool = False) -> str:
    payload = dict(report)
    if not include_artifact:
        payload.pop("exportable_artifact", None)
    return json.dumps(payload, indent=2, sort_keys=False)


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="Run PetFinder.my - AI Fur Good offline classical ML pipeline."
    )
    parser.add_argument(
        "--data",
        type=Path,
        default=None,
        help="Path to historical train.csv (auto-checks data/raw/train.csv if omitted).",
    )
    parser.add_argument(
        "--synthetic",
        action="store_true",
        help="Force synthetic verification fixture even if real data/raw/train.csv exists.",
    )
    parser.add_argument("--n-samples", type=int, default=240, help="Synthetic fixture row count.")
    parser.add_argument("--folds", type=int, default=5, help="Number of CV splits.")
    parser.add_argument("--seed", type=int, default=42, help="Deterministic random seed.")
    parser.add_argument("--l2", type=float, default=1.0, help="L2 regularization strength.")
    parser.add_argument(
        "--backend",
        choices=("auto", "stdlib", "sklearn"),
        default="auto",
        help="Training backend (default: auto).",
    )
    parser.add_argument(
        "--format",
        choices=("markdown", "json"),
        default="markdown",
        help="Output report format.",
    )
    parser.add_argument(
        "--export-weights",
        type=Path,
        default=None,
        help="Optional path to save compact JSON model weights.",
    )
    parser.add_argument(
        "--export-web-bundle",
        action="store_true",
        help="Export synchronized model_weights.json, cost_summary.json, and fallback_bundle.js to web/data/.",
    )
    args = parser.parse_args(argv)

    resolved_data_path: Optional[Path] = None
    if args.synthetic:
        records = generate_synthetic_dataset(n_samples=args.n_samples, seed=args.seed)
        is_synthetic = True
        data_source = "synthetic_fixture"
    elif args.data is not None:
        resolved_data_path = args.data
        records = load_csv_dataset(args.data)
        is_synthetic = False
        data_source = "kaggle_historical_csv"
    elif DEFAULT_RAW_TRAIN_PATH.exists():
        resolved_data_path = DEFAULT_RAW_TRAIN_PATH
        records = load_csv_dataset(DEFAULT_RAW_TRAIN_PATH)
        is_synthetic = False
        data_source = "kaggle_historical_csv"
    else:
        records = generate_synthetic_dataset(n_samples=args.n_samples, seed=args.seed)
        is_synthetic = True
        data_source = "synthetic_fixture"

    report = run_pipeline(
        records,
        is_synthetic=is_synthetic,
        data_source=data_source,
        n_splits=args.folds,
        seed=args.seed,
        l2=args.l2,
        backend=args.backend,
    )

    if args.export_weights is not None:
        args.export_weights.parent.mkdir(parents=True, exist_ok=True)
        args.export_weights.write_text(
            json.dumps(report["exportable_artifact"], indent=2) + "\n",
            encoding="utf-8",
        )

    if args.export_web_bundle:
        # Route through export_weights.export_all so JSON & fallback_bundle.js never drift
        try:
            from . import export_weights as ew  # type: ignore
        except ImportError:
            import sys as _sys

            _comp_dir = str(Path(__file__).resolve().parent.parent)
            if _comp_dir not in _sys.path:
                _sys.path.insert(0, _comp_dir)
            from src import export_weights as ew  # type: ignore

        ew.export_all(
            data_path=resolved_data_path,
            force_synthetic=is_synthetic,
            n_samples=args.n_samples,
            n_splits=args.folds,
            seed=args.seed,
            l2=args.l2,
            backend=args.backend,
        )

    if args.format == "json":
        print(format_report_json(report))
    else:
        print(format_report_markdown(report))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
