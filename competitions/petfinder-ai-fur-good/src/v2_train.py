#!/usr/bin/env python3
"""v2 training, leak-free nested CV ablation, and compact client-side export.

Requires numpy, scipy and scikit-learn (pre-installed on Kaggle; locally use
the repo `.venv`). Inference on the exported artifact is stdlib-only
(`src/v2_features.py`) and mirrored by `web/fur_good_v2.js`.

Leakage controls (every one is fit strictly inside the outer training fold):
  * Model selection uses K-fold cross-fitting inside the training fold: the
    GBDT tree count minimizes the MEAN inner-CV staged log-loss curve, the
    blend weight (floored at 0.25 so the calibrated logistic/NLP companion
    always contributes) and Platt (a, b) are fit on pooled cross-fitted inner
    OOF logits, and Platt is kept only if its own cross-fitted inner log-loss
    beats the raw blend (else identity a=0, b=1).
  * TF-IDF vocabulary, IDF weights, top-K pruning and the text logistic model.
    Training-fold text logits are produced out-of-fold by an inner K-fold that
    reuses the outer scheme (RescuerID-grouped inside GroupCV), so downstream
    models never see in-sample text scores.
  * Standardization means/stds, logistic weights, GBDT trees, the tree count
    (early-stopped on an inner holdout), the blend weight and Platt calibration
    (both fit on the inner holdout only).
  * GroupCV folds are asserted to share zero RescuerID values; RescuerID, PetID
    and Name never enter features (AntiLeakageGuard).
"""

from __future__ import annotations

import argparse
import json
import math
import statistics
import sys
import time
import warnings
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Dict, Iterator, List, Mapping, Optional, Sequence, Tuple

_COMP_DIR = Path(__file__).resolve().parent.parent
if str(_COMP_DIR) not in sys.path:
    sys.path.insert(0, str(_COMP_DIR))

from src import image_quality as iq  # noqa: E402
from src import model_pipeline as mp  # noqa: E402
from src import v2_features as vf  # noqa: E402

try:
    import numpy as np  # type: ignore
    import sklearn  # type: ignore
    from scipy import sparse  # type: ignore
    from sklearn.ensemble import GradientBoostingClassifier  # type: ignore
    from sklearn.linear_model import LogisticRegression  # type: ignore
    from sklearn.preprocessing import normalize as _sk_normalize  # type: ignore

    ML_STACK_AVAILABLE = True
    # numpy 2.0 + macOS Accelerate emits spurious FP-flag warnings from matmul;
    # outputs are asserted finite below instead.
    warnings.filterwarnings("ignore", message=r".*encountered in matmul", category=RuntimeWarning)
except ImportError:  # pragma: no cover - exercised only without the ML stack
    ML_STACK_AVAILABLE = False

SEED = 42
N_SPLITS = 5
N_INNER = 5
TEXT_C = 0.5
TEXT_CANDIDATES = 8000
TEXT_TOP_K = 2500
TEXT_MIN_DF = 3
# Privacy + anti-template: a term is eligible only if it appears in listings
# from >= TEXT_MIN_RESCUERS distinct rescuers inside the training fold, which
# drops rescuer-specific sign-offs (personal names, contact fragments).
TEXT_MIN_RESCUERS = 25
LINEAR_C = 0.5
GB_PARAMS = {
    "learning_rate": 0.05,
    "max_depth": 3,
    "subsample": 0.8,
    "min_samples_leaf": 30,
    "max_features": 0.5,
}
GB_MAX_TREES = 500
BLEND_GRID = (0.25, 0.5, 0.75, 1.0)  # floor 0.25: logistic/NLP companion always active
MAX_WEIGHTS_BYTES = 350_000

COUNTERFACTUAL_TEMPLATES = {
    # care_status text is assembled ONLY from structured fields marked "Yes"
    # (see v2_features.care_status_sentence); "healthy" only when Health == 1.
    "care_clauses": {
        "prefix": "Status: ",
        "vaccinated": "vaccinated",
        "dewormed": "dewormed",
        "sterilized": "spayed/neutered",
        "healthy": "healthy",
    },
    # Neutral filler: measures the typical effect of a longer, specific
    # description without asserting any trait the pet may not have.
    "rich_description": (
        "More about this pet: personality, daily routine, how they get along with "
        "people and other animals, and how to arrange a visit."
    ),
}
COUNTERFACTUAL_LABELS = {
    "care_status": "Mention the vaccination / deworming / spay-neuter status already marked Yes in the form",
    "rich_description": "Typical effect of a longer, specific description (personality, routine, how to visit); write only what is true",
    "more_photos": "Add more photos (aim for 5+ clear, well-lit shots)",
    "add_video": "Add a short video of the pet",
    "waive_fee": "Lower or waive the adoption fee (pricing tier)",
}

STAGE_LABELS = {
    "v1_baseline": "v1 baseline (25-feature tabular+readability logistic)",
    "interactions": "+ tabular domain interactions (logistic)",
    "text": "+ description NLP (word/char TF-IDF logit + EN/MS/ZH care cues)",
    "full": "+ compact GBDT + calibrated blend (v2 export)",
    "full_image": "+ real historical image-quality features",
}


def require_ml_stack() -> None:
    if not ML_STACK_AVAILABLE:
        raise ImportError("v2 training requires numpy, scipy and scikit-learn.")


# --------------------------------------------------------------------------
# Text model (fold-local TF-IDF + logistic, top-K pruned vocabulary)
# --------------------------------------------------------------------------


class TfidfTextModel:
    def __init__(
        self,
        C: float = TEXT_C,
        n_candidates: int = TEXT_CANDIDATES,
        top_k: int = TEXT_TOP_K,
        min_df: int = TEXT_MIN_DF,
        min_rescuers: int = TEXT_MIN_RESCUERS,
        strict_privacy: bool = False,
    ) -> None:
        self.min_rescuers = min_rescuers
        self.strict_privacy = strict_privacy
        self.C = C
        self.n_candidates = n_candidates
        self.top_k = top_k
        self.min_df = min_df
        self.vocab: List[str] = []
        self.idf = None
        self.coef = None
        self.intercept = 0.0

    def _matrix(self, docs: Sequence[Mapping[str, int]], vocab: Sequence[str], idf):
        index = {t: j for j, t in enumerate(vocab)}
        indptr = [0]
        cols: List[int] = []
        vals: List[float] = []
        for counts in docs:
            for term, tf in counts.items():
                j = index.get(term)
                if j is None:
                    continue
                cols.append(j)
                vals.append((1.0 + math.log(tf)) * float(idf[j]))
            indptr.append(len(cols))
        mat = sparse.csr_matrix(
            (np.asarray(vals, dtype=np.float64), np.asarray(cols, dtype=np.int64), np.asarray(indptr, dtype=np.int64)),
            shape=(len(docs), len(vocab)),
        )
        return _sk_normalize(mat, norm="l2", copy=False)

    def _fit_lr(self, X, y):
        clf = LogisticRegression(C=self.C, solver="liblinear", max_iter=2000, random_state=SEED)
        clf.fit(X, y)
        return clf.coef_[0].astype(np.float64), float(clf.intercept_[0])

    def fit(
        self, docs: Sequence[Mapping[str, int]], y: Sequence[int], groups: Optional[Sequence[str]] = None
    ) -> "TfidfTextModel":
        y_arr = np.asarray(y, dtype=np.int64)
        n = len(docs)
        if groups is None:
            groups = [str(i) for i in range(n)]
        df: Dict[str, int] = {}
        term_groups: Dict[str, set] = {}
        for counts, grp in zip(docs, groups):
            for term in counts:
                df[term] = df.get(term, 0) + 1
                term_groups.setdefault(term, set()).add(grp)
        n_groups = len(set(groups))
        # Real data: hard floor (never degraded). Synthetic fixtures: scaled down
        # so tiny offline test sets still exercise the text path.
        min_groups = self.min_rescuers if self.strict_privacy else min(self.min_rescuers, max(1, n_groups // 4))
        cands = [t for t, c in df.items() if c >= self.min_df and len(term_groups[t]) >= min_groups]
        cands.sort(key=lambda t: (-df[t], t))
        cands = cands[: self.n_candidates]
        pos = float(y_arr.mean()) if n else 0.5
        pos = min(max(pos, 1e-4), 1 - 1e-4)
        if not cands or len(set(y_arr.tolist())) < 2:
            self.vocab, self.idf, self.coef = [], np.zeros(0), np.zeros(0)
            self.intercept = math.log(pos / (1 - pos))
            return self
        idf = np.asarray([math.log((1.0 + n) / (1.0 + df[t])) + 1.0 for t in cands])
        coef, _ = self._fit_lr(self._matrix(docs, cands, idf), y_arr)
        order = sorted(range(len(cands)), key=lambda j: (-abs(coef[j]), cands[j]))[: self.top_k]
        order.sort()
        vocab = [cands[j] for j in order]
        idf_k = idf[order]
        coef_k, intercept = self._fit_lr(self._matrix(docs, vocab, idf_k), y_arr)
        self.vocab, self.idf, self.coef, self.intercept = vocab, idf_k, coef_k, intercept
        return self

    def decision_function(self, docs: Sequence[Mapping[str, int]]):
        if not self.vocab:
            return np.full(len(docs), self.intercept, dtype=np.float64)
        X = self._matrix(docs, self.vocab, self.idf)
        return np.asarray(X @ self.coef).ravel() + self.intercept

    def to_artifact(self) -> Dict[str, Any]:
        vocab = {
            t: [round(float(i), 6), round(float(c), 6)]
            for t, i, c in zip(self.vocab, self.idf, self.coef)
            if round(float(c), 6) != 0.0
        }
        # Terms with a rounded-zero coefficient still contribute to the L2 norm.
        for t, i, c in zip(self.vocab, self.idf, self.coef):
            if t not in vocab:
                vocab[t] = [round(float(i), 6), 0.0]
        return {
            "tokenizer": "fur_good_v2_multilingual",
            "tf": "sublinear_1_plus_ln",
            "idf": "smooth_ln_1pN_over_1pdf_plus_1",
            "norm": "l2",
            "top_k": len(vocab),
            "intercept": round(self.intercept, 6),
            "vocab": vocab,
        }


# --------------------------------------------------------------------------
# Linear + GBDT helpers
# --------------------------------------------------------------------------


def _standardize_fit(X):
    means = X.mean(axis=0)
    stds = X.std(axis=0)
    stds = np.where(stds > 1e-6, stds, 1.0)
    return means, stds


def _standardize_apply(X, means, stds):
    return np.clip((X - means) / stds, -8.0, 8.0)


class LinearModel:
    def __init__(self, C: float = LINEAR_C) -> None:
        self.C = C

    def fit(self, X, y, sample_weight=None, stats_X=None) -> "LinearModel":
        # stats_X: rows used for the scaler (the un-duplicated design when
        # fitting soft labels through `soft_label_design`).
        self.means, self.stds = _standardize_fit(X if stats_X is None else stats_X)
        clf = LogisticRegression(C=self.C, solver="lbfgs", max_iter=5000, random_state=SEED)
        clf.fit(_standardize_apply(X, self.means, self.stds), y, sample_weight=sample_weight)
        self.coef = clf.coef_[0].astype(np.float64)
        self.intercept = float(clf.intercept_[0])
        return self

    def decision_function(self, X):
        z = _standardize_apply(X, self.means, self.stds) @ self.coef + self.intercept
        if not np.all(np.isfinite(z)):
            raise FloatingPointError("Non-finite linear logits")
        return z

    def to_artifact(self) -> Dict[str, Any]:
        return {
            "intercept": round(self.intercept, 8),
            "means": [round(float(v), 8) for v in self.means],
            "stds": [round(float(v), 8) for v in self.stds],
            "coef": [round(float(v), 8) for v in self.coef],
        }


def _new_gb(n_estimators: int) -> "GradientBoostingClassifier":
    return GradientBoostingClassifier(n_estimators=max(1, n_estimators), random_state=SEED, **GB_PARAMS)


def soft_label_design(X, soft):
    """Soft-label (distillation) fit via weighted duplication.

    Each row appears once with label 1 (weight t) and once with label 0
    (weight 1 - t), so log-loss estimators minimize cross-entropy against the
    soft target t. Zero-weight copies are dropped.
    """
    t = np.clip(np.asarray(soft, dtype=np.float64), 0.0, 1.0)
    n = X.shape[0]
    X2 = np.vstack([X, X])
    y2 = np.concatenate([np.ones(n, dtype=np.int64), np.zeros(n, dtype=np.int64)])
    w2 = np.concatenate([t, 1.0 - t])
    keep = w2 > 0.0
    return X2[keep], y2[keep], w2[keep]


def _fit_models(X, y, soft, n_trees: int):
    """(LinearModel, GBDT) fit on hard labels, or on soft targets when given."""
    if soft is None:
        return LinearModel().fit(X, y), _new_gb(n_trees).fit(X, y)
    X2, y2, w2 = soft_label_design(X, soft)
    return LinearModel().fit(X2, y2, sample_weight=w2, stats_X=X), _new_gb(n_trees).fit(X2, y2, sample_weight=w2)


def _logloss(y, z) -> float:
    p = 1.0 / (1.0 + np.exp(-np.clip(z, -40, 40)))
    p = np.clip(p, 1e-7, 1 - 1e-7)
    return float(-np.mean(y * np.log(p) + (1 - y) * np.log(1 - p)))


def _best_tree_count(gb, X_hold, y_hold) -> int:
    best_n, best_loss = 1, float("inf")
    for i, z in enumerate(gb.staged_decision_function(X_hold)):
        loss = _logloss(y_hold, np.ravel(z))
        if loss < best_loss - 1e-9:
            best_loss, best_n = loss, i + 1
    return best_n


def _fit_platt(z, y) -> Tuple[float, float]:
    if len(set(np.asarray(y).tolist())) < 2:
        return 0.0, 1.0
    clf = LogisticRegression(C=1e6, solver="lbfgs", max_iter=1000)
    clf.fit(np.asarray(z).reshape(-1, 1), y)
    return float(clf.intercept_[0]), float(clf.coef_[0][0])


def export_gbdt(gb, X_ref) -> Dict[str, Any]:
    lr = float(gb.learning_rate)
    trees: List[List[Any]] = []
    for est in gb.estimators_[:, 0]:
        t = est.tree_
        nodes: List[Any] = []
        for i in range(t.node_count):
            left = int(t.children_left[i])
            if left == -1:
                nodes.append(round(lr * float(t.value[i][0][0]), 9))
            else:
                nodes.append([int(t.feature[i]), float(t.threshold[i]), left, int(t.children_right[i])])
        trees.append(nodes)
    # Base score = native decision minus summed (exported) tree contributions.
    native = gb.decision_function(X_ref[:1])[0]
    x0 = [float(v) for v in X_ref[0]]
    summed = sum(vf.tree_predict(tr, x0) for tr in trees)
    return {
        "base": round(float(native - summed), 10),
        "n_trees": len(trees),
        "max_depth": int(GB_PARAMS["max_depth"]),
        "learning_rate": lr,
        "compare": "float32(x) <= threshold",
        "trees": trees,
    }


# --------------------------------------------------------------------------
# Splits
# --------------------------------------------------------------------------


def _group_keys(records: Sequence[Mapping[str, Any]]) -> List[str]:
    return [mp._trim_text(r.get(mp.GROUP_COLUMN)) or f"__missing_{i}" for i, r in enumerate(records)]


def outer_splits(labels, groups, scheme: str, n_splits: int = N_SPLITS, seed: int = SEED):
    if scheme == "plain":
        return mp.stratified_kfold_indices(labels, n_splits=n_splits, seed=seed)
    splits = mp.stratified_group_kfold_indices(labels, groups, n_splits=n_splits, seed=seed)
    for tr, va in splits:
        assert_zero_group_overlap(tr, va, groups)
    return splits


def assert_zero_group_overlap(train_idx, val_idx, groups) -> int:
    overlap = {groups[i] for i in train_idx} & {groups[i] for i in val_idx}
    if overlap:
        raise mp.LeakageError(f"RescuerID overlap across folds: {len(overlap)} groups")
    return 0


def inner_splits(train_idx: Sequence[int], labels, groups, scheme: str, seed: int = SEED):
    sub_labels = [labels[i] for i in train_idx]
    sub_groups = [groups[i] for i in train_idx]
    for k in (N_INNER, 3, 2):
        try:
            local = outer_splits(sub_labels, sub_groups, scheme, n_splits=k, seed=seed + 1)
            return [([train_idx[i] for i in tr], [train_idx[i] for i in va]) for tr, va in local]
        except mp.LeakageError:
            raise  # never mask a leakage failure as "fold too small"
        except ValueError:
            continue
    raise ValueError("Training fold too small for inner CV.")


# --------------------------------------------------------------------------
# Data preparation
# --------------------------------------------------------------------------


class PreparedData:
    def __init__(
        self,
        records: Sequence[Mapping[str, Any]],
        image_metrics: Optional[Sequence[Optional[Dict[str, float]]]] = None,
        strict_privacy: bool = False,
    ) -> None:
        require_ml_stack()
        self.strict_privacy = strict_privacy
        if strict_privacy:
            missing = sum(1 for r in records if not mp._trim_text(r.get(mp.GROUP_COLUMN)))
            if missing:
                raise mp.SchemaValidationError(
                    f"Real-data mode requires RescuerID on every row ({missing} missing)."
                )
        self.records = [dict(r) for r in records]
        self.image_trained = False
        if image_metrics is not None:
            for row, m in zip(self.records, image_metrics):
                if m is not None:
                    row["image_quality"] = dict(m)
            self.image_trained = any(m is not None for m in image_metrics)
        self.labels = [mp.adoption_speed_to_urgency(r[mp.TARGET_COLUMN]) for r in self.records]
        self.y = np.asarray(self.labels, dtype=np.int64)
        self.groups = _group_keys(self.records)
        self.docs = [
            vf.count_tokens(vf.tokenize(vf.normalize_text(mp.AntiLeakageGuard.strip_leaky_columns(r).get("Description"))))
            for r in self.records
        ]
        names_all = vf.feature_names_for("full", image_trained=self.image_trained)
        rows = [vf.dense_features(r, 0.0, include_image=self.image_trained) for r in self.records]
        self.full_names = names_all
        self.X_all = np.asarray([[f[n] for n in names_all] for f in rows], dtype=np.float64)
        self.col = {n: j for j, n in enumerate(names_all)}
        # Rows with photos listed but no decodable first photo get the fold's
        # training-median metrics (same rule as browser inference without upload).
        self.impute_mask = np.zeros(len(self.records), dtype=bool)
        if self.image_trained:
            photo = np.asarray(
                [(vf.strict_number(r.get("PhotoAmt")) or 0.0) > 0.0 for r in self.records], dtype=bool
            )
            self.impute_mask = photo & (self.X_all[:, self.col["img_present"]] == 0.0)

    def text_model(self) -> "TfidfTextModel":
        return TfidfTextModel(strict_privacy=self.strict_privacy)

    def image_medians(self, idx: Sequence[int]) -> Optional[Dict[str, float]]:
        """Training-fold medians of real photo metrics (label-free, fold-local)."""
        if not self.image_trained:
            return None
        rows = np.asarray(idx)
        real = rows[self.X_all[rows, self.col["img_present"]] == 1.0]
        if real.size == 0:
            return {k: 0.0 for k in vf.IMAGE_METRIC_KEYS}
        return {k: round(float(np.median(self.X_all[real, self.col[k]])), 8) for k in vf.IMAGE_METRIC_KEYS}

    def matrix(self, names: Sequence[str], idx: Sequence[int], text_logits=None, img_medians=None):
        cols = [self.col[n] for n in names]
        idx_arr = np.asarray(idx)
        X = self.X_all[idx_arr][:, cols].copy()
        if vf.TEXT_LOGIT_FEATURE in names and text_logits is not None:
            X[:, list(names).index(vf.TEXT_LOGIT_FEATURE)] = text_logits
        if img_medians is not None and "img_present" in names:
            rows = np.nonzero(self.impute_mask[idx_arr])[0]
            if rows.size:
                X[rows, list(names).index("img_present")] = 1.0
                for k in vf.IMAGE_METRIC_KEYS:
                    X[rows, list(names).index(k)] = img_medians[k]
        return X


def text_logits_for_fold(data: PreparedData, train_idx, val_idx, scheme: str):
    """OOF text logits for training rows (inner CV) + fold-model logits for val rows."""
    oof = np.zeros(len(data.records))
    for tr, va in inner_splits(train_idx, data.labels, data.groups, scheme):
        if scheme == "group":
            assert_zero_group_overlap(tr, va, data.groups)
        model = data.text_model().fit([data.docs[i] for i in tr], [data.labels[i] for i in tr], [data.groups[i] for i in tr])
        oof[va] = model.decision_function([data.docs[i] for i in va])
    model = data.text_model().fit(
        [data.docs[i] for i in train_idx], [data.labels[i] for i in train_idx], [data.groups[i] for i in train_idx]
    )
    val_logits = model.decision_function([data.docs[i] for i in val_idx])
    return oof[np.asarray(train_idx)], val_logits, model


def _staged_losses(staged, y) -> "np.ndarray":
    p = 1.0 / (1.0 + np.exp(-np.clip(staged, -40, 40)))
    p = np.clip(p, 1e-7, 1 - 1e-7)
    return -np.mean(y * np.log(p) + (1 - y) * np.log(1 - p), axis=1)


def fit_full_stack(
    data: PreparedData,
    names,
    train_idx,
    text_train,
    scheme: str,
    n_trees: Optional[int] = None,
    soft_train=None,
    extra_train: Optional[Mapping[str, Any]] = None,
):
    """Fits linear + GBDT + blend + Platt on train_idx only (K-fold cross-fitted selection).

    soft_train (aligned with train_idx): optional distillation targets in [0, 1];
    models are then fit on soft targets while tree count, blend and Platt are
    still selected against the HARD labels of the inner holdouts.
    extra_train: optional {feature_name: values aligned with train_idx} for
    out-of-fold stacked columns (e.g. `vision_teacher_logit`).
    """
    pos = {g: k for k, g in enumerate(train_idx)}

    def tt(idx):
        return np.asarray([text_train[pos[i]] for i in idx])

    def st(idx):
        return None if soft_train is None else np.asarray([soft_train[pos[i]] for i in idx])

    def mat(idx, med):
        X = data.matrix(names, idx, tt(idx), med)
        for fname, vals in (extra_train or {}).items():
            X[:, list(names).index(fname)] = np.asarray([vals[pos[i]] for i in idx])
        return X

    has_img = "img_present" in names
    folds = inner_splits(train_idx, data.labels, data.groups, scheme)
    n_max = n_trees if n_trees else GB_MAX_TREES
    curve = np.zeros(n_max)
    n_seen = 0
    fold_data = []
    for tr, va in folds:
        if scheme == "group":
            assert_zero_group_overlap(tr, va, data.groups)
        med = data.image_medians(tr) if has_img else None
        X_r, X_h = mat(tr, med), mat(va, med)
        y_r, y_h = data.y[tr], data.y[va]
        lin_r, gb = _fit_models(X_r, y_r, st(tr), n_max)
        staged = np.vstack([np.ravel(z) for z in gb.staged_decision_function(X_h)])
        curve += _staged_losses(staged, y_h) * len(va)
        n_seen += len(va)
        z_lr = lin_r.decision_function(X_h)
        fold_data.append((staged, z_lr, y_h))
    mean_curve = curve / max(1, n_seen)
    best_n = n_trees if n_trees else int(np.argmin(mean_curve)) + 1

    z_gb = np.concatenate([fd[0][best_n - 1] for fd in fold_data])
    z_lr = np.concatenate([fd[1] for fd in fold_data])
    y_o = np.concatenate([fd[2] for fd in fold_data])
    fold_id = np.concatenate([np.full(len(fd[2]), k) for k, fd in enumerate(fold_data)])

    w = min(BLEND_GRID, key=lambda wv: (_logloss(y_o, wv * z_lr + (1.0 - wv) * z_gb), wv))
    zb = w * z_lr + (1.0 - w) * z_gb
    raw_loss = _logloss(y_o, zb)
    cal = np.zeros_like(zb)
    for k in range(len(fold_data)):
        a_k, b_k = _fit_platt(zb[fold_id != k], y_o[fold_id != k])
        cal[fold_id == k] = a_k + b_k * zb[fold_id == k]
    cal_loss = _logloss(y_o, cal)
    platt_used = cal_loss < raw_loss - 1e-6
    a, b = _fit_platt(zb, y_o) if platt_used else (0.0, 1.0)

    med_full = data.image_medians(train_idx) if has_img else None
    X_t = mat(train_idx, med_full)
    y_t = data.y[np.asarray(train_idx)]
    lin, gb = _fit_models(X_t, y_t, st(train_idx), best_n)
    return {
        "linear": lin, "gbdt": gb, "w": w, "a": a, "b": b, "n_trees": best_n,
        "platt_used": bool(platt_used), "inner_raw_logloss": raw_loss, "inner_platt_logloss": cal_loss,
        "img_medians": med_full,
    }


def predict_full_stack(parts, X) -> "np.ndarray":
    zb = parts["w"] * parts["linear"].decision_function(X) + (1 - parts["w"]) * parts["gbdt"].decision_function(X)
    z = parts["a"] + parts["b"] * zb
    return 1.0 / (1.0 + np.exp(-np.clip(z, -40, 40)))


# --------------------------------------------------------------------------
# Cross-validated ablation
# --------------------------------------------------------------------------


@contextmanager
def _v1_numpy_backend() -> Iterator[None]:
    """Reproduces the published v1 numbers (numpy gradient-descent backend)."""
    saved = mp.SKLEARN_AVAILABLE
    mp.SKLEARN_AVAILABLE = False
    try:
        yield
    finally:
        mp.SKLEARN_AVAILABLE = saved


def calibration_slope(y, p) -> float:
    """Slope of logit(p) in a logistic recalibration fit (1 = ideal, >1 = under-confident)."""
    p = np.clip(np.asarray(p, dtype=np.float64), 1e-7, 1 - 1e-7)
    z = np.log(p / (1 - p)).reshape(-1, 1)
    clf = LogisticRegression(C=1e6, solver="lbfgs", max_iter=1000).fit(z, np.asarray(y))
    return float(clf.coef_[0][0])


def _metric_row(labels, probs) -> Dict[str, Any]:
    m = mp.compute_binary_metrics(list(labels), [float(p) for p in probs], threshold=0.5)
    return {k: m[k] for k in ("roc_auc", "macro_f1", "accuracy", "brier_score", "calibration_ece")}


SUBGROUP_KEYS = (
    ("adoption_speed_bucket", "speed_3"),
    ("adoption_speed_bucket", "speed_4"),
    ("photo_presence", "no_photo"),
    ("species", "dog"),
    ("species", "cat"),
)


def _subgroups(records, labels, probs) -> Dict[str, Any]:
    ea = mp.build_error_analysis(records, list(labels), [float(p) for p in probs], threshold=0.5)
    out: Dict[str, Any] = {}
    for dim, key in SUBGROUP_KEYS:
        stats = ea["subgroups"].get(dim, {}).get(key)
        if stats:
            out[key] = stats
    for sp in ("dog", "cat"):
        idx = [i for i, r in enumerate(records) if (int(mp._parse_float(r.get("Type"), 1.0)) == 1) == (sp == "dog")]
        if idx and sp in out:
            out[sp]["roc_auc"] = round(mp._compute_roc_auc([labels[i] for i in idx], [float(probs[i]) for i in idx]), 4)
    return out


def _fold_calibration_row(fold: int, parts: Mapping[str, Any], y_va, p_va) -> Dict[str, Any]:
    return {
        "fold": fold + 1,
        "n_trees": parts["n_trees"],
        "w_linear": parts["w"],
        "platt_used": parts["platt_used"],
        "platt_a": round(parts["a"], 4),
        "platt_b": round(parts["b"], 4),
        "ece": _metric_row(y_va.tolist(), p_va)["calibration_ece"],
        "calibration_slope": round(calibration_slope(y_va, p_va), 4),
        "mean_pred": round(float(np.mean(p_va)), 4),
        "observed_rate": round(float(np.mean(y_va)), 4),
    }


def run_ablation(data: PreparedData, schemes: Sequence[str] = ("plain", "group"), log=print) -> Dict[str, Any]:
    results: Dict[str, Any] = {
        "stages": {}, "subgroups": {}, "tree_counts": {}, "tree_counts_image": {}, "blend_weights": {},
        "group_overlap": {}, "fold_calibration": {},
    }
    n = len(data.records)
    stage_names = ["v1_baseline", "interactions", "text", "full"] + (["full_image"] if data.image_trained else [])
    oof: Dict[str, Dict[str, Any]] = {s: {} for s in stage_names}

    for scheme in schemes:
        t0 = time.time()
        splits = outer_splits(data.labels, data.groups, scheme)
        if scheme == "group":
            results["group_overlap"] = {
                "max_shared_rescuers_between_train_and_val": max(
                    len({data.groups[i] for i in tr} & {data.groups[i] for i in va}) for tr, va in splits
                ),
                "n_distinct_rescuers": len(set(data.groups)),
            }
        with _v1_numpy_backend():
            v1 = mp._evaluate_splits(
                data.records, data.labels, splits, mp.TABULAR_AND_TEXT_FEATURE_NAMES,
                l2=1.0, backend="auto", threshold=0.5,
            )
        oof["v1_baseline"][scheme] = np.asarray(v1["oof_model"])
        for s in stage_names[1:]:
            oof[s][scheme] = np.zeros(n)
        trees: List[int] = []
        trees_img: List[int] = []
        weights: List[float] = []
        fold_cal: List[Dict[str, Any]] = []
        fold_cal_img: List[Dict[str, Any]] = []
        for fold, (tr, va) in enumerate(splits):
            names_i = vf.feature_names_for("interactions")
            lin = LinearModel().fit(data.matrix(names_i, tr), data.y[tr])
            oof["interactions"][scheme][va] = 1 / (1 + np.exp(-lin.decision_function(data.matrix(names_i, va))))

            t_tr, t_va, _ = text_logits_for_fold(data, tr, va, scheme)
            names_t = vf.feature_names_for("text")
            lin_t = LinearModel().fit(data.matrix(names_t, tr, t_tr), data.y[tr])
            oof["text"][scheme][va] = 1 / (1 + np.exp(-lin_t.decision_function(data.matrix(names_t, va, t_va))))

            names_f = vf.feature_names_for("full", image_trained=False)
            parts = fit_full_stack(data, names_f, tr, t_tr, scheme)
            p_va = predict_full_stack(parts, data.matrix(names_f, va, t_va))
            oof["full"][scheme][va] = p_va
            trees.append(parts["n_trees"])
            weights.append(parts["w"])
            y_va = data.y[np.asarray(va)]
            fold_cal.append(_fold_calibration_row(fold, parts, y_va, p_va))
            if data.image_trained:
                names_im = vf.feature_names_for("full", image_trained=True)
                parts_im = fit_full_stack(data, names_im, tr, t_tr, scheme)
                p_va_im = predict_full_stack(parts_im, data.matrix(names_im, va, t_va, parts_im["img_medians"]))
                oof["full_image"][scheme][va] = p_va_im
                trees_img.append(parts_im["n_trees"])
                fold_cal_img.append(_fold_calibration_row(fold, parts_im, y_va, p_va_im))
            log(f"  [{scheme}] fold {fold + 1}/{len(splits)} done (trees={parts['n_trees']}, w_linear={parts['w']})")
        results["tree_counts"][scheme] = trees
        results["tree_counts_image"][scheme] = trees_img
        results["blend_weights"][scheme] = weights
        results["fold_calibration"][scheme] = fold_cal
        if data.image_trained:
            results.setdefault("fold_calibration_image", {})[scheme] = fold_cal_img
        log(f"[{scheme}CV] finished in {time.time() - t0:.1f}s")

    for s in stage_names:
        results["stages"][s] = {"label": STAGE_LABELS[s]}
        for scheme in schemes:
            results["stages"][s][scheme] = _metric_row(data.labels, oof[s][scheme])
    for s in ("v1_baseline", "full", stage_names[-1]):
        results["subgroups"][s] = {scheme: _subgroups(data.records, data.labels, oof[s][scheme]) for scheme in schemes}
    results["pooled_calibration_slope"] = {
        s: {scheme: round(calibration_slope(data.y, oof[s][scheme]), 4) for scheme in schemes}
        for s in ("v1_baseline", stage_names[-1])
    }
    if not data.image_trained:
        results["stages"]["full_image"] = {
            "label": STAGE_LABELS["full_image"],
            "status": "not_run_train_images_absent",
        }
    results["oof"] = {s: {k: v.tolist() for k, v in d.items()} for s, d in oof.items()}
    return results


# --------------------------------------------------------------------------
# Final model + export
# --------------------------------------------------------------------------


def train_final_artifact(
    data: PreparedData,
    *,
    is_synthetic: bool,
    n_trees: Optional[int],
    ablation: Optional[Mapping[str, Any]] = None,
    local_train_images_present: bool = False,
) -> Dict[str, Any]:
    all_idx = list(range(len(data.records)))
    scheme = "group"
    oof_text = np.zeros(len(all_idx))
    for tr, va in inner_splits(all_idx, data.labels, data.groups, scheme):
        assert_zero_group_overlap(tr, va, data.groups)
        m = data.text_model().fit([data.docs[i] for i in tr], [data.labels[i] for i in tr], [data.groups[i] for i in tr])
        oof_text[va] = m.decision_function([data.docs[i] for i in va])
    text_model = data.text_model().fit(data.docs, data.labels, data.groups)
    names = vf.feature_names_for("full", image_trained=data.image_trained)
    parts = fit_full_stack(data, names, all_idx, oof_text, scheme, n_trees=n_trees)
    X_ref = data.matrix(names, all_idx[:1], oof_text[:1], parts["img_medians"])

    canonical = "synthetic_fixture" if is_synthetic else "kaggle_historical_csv"
    meta: Dict[str, Any] = {
        "dataset_label": canonical,
        "n_samples": len(data.records),
        "n_distinct_rescuers": len(set(data.groups)),
        "n_splits": N_SPLITS,
        "seed": SEED,
        "gbdt_backend": "sklearn_gradient_boosting",
        "text_C": TEXT_C,
        "linear_C": LINEAR_C,
        "text_min_rescuers_per_term": TEXT_MIN_RESCUERS,
        "text_privacy_floor_strict": bool(data.strict_privacy),
        "sklearn_version": sklearn.__version__,
        "numpy_version": np.__version__,
        "blend_grid": list(BLEND_GRID),
        "final_platt_used": parts["platt_used"],
        "final_inner_raw_logloss": round(parts["inner_raw_logloss"], 6),
        "final_inner_platt_logloss": round(parts["inner_platt_logloss"], 6),
    }
    if ablation is not None:
        meta["ablation"] = {k: v for k, v in ablation["stages"].items()}
        meta["subgroups"] = ablation["subgroups"]
        meta["group_overlap"] = ablation["group_overlap"]
        meta["cv_tree_counts"] = ablation["tree_counts"]
        meta["cv_blend_weights"] = ablation["blend_weights"]
        meta["cv_tree_counts_image"] = ablation.get("tree_counts_image", {})
        meta["fold_calibration"] = ablation.get("fold_calibration", {})
        if ablation.get("fold_calibration_image"):
            meta["fold_calibration_image"] = ablation["fold_calibration_image"]
        meta["pooled_calibration_slope"] = ablation.get("pooled_calibration_slope", {})

    artifact: Dict[str, Any] = {
        "schema_version": vf.SCHEMA_VERSION,
        "model_type": vf.MODEL_TYPE,
        "data_source": canonical,
        "is_synthetic": bool(is_synthetic),
        "image_features_trained": bool(data.image_trained),
        "local_train_images_present": bool(local_train_images_present),
        "verification_tag": (
            "SYNTHETIC_VERIFICATION_ONLY — replace after downloading official Kaggle historical train.csv"
            if is_synthetic
            else "KAGGLE_HISTORICAL_CSV_TRAINED"
        ),
        "banner_message": mp.SYNTHETIC_WEB_BANNER if is_synthetic else None,
        "threshold": 0.5,
        "thresholds": {"high": 0.65, "medium": 0.40, "binary": 0.5},
        "feature_names": list(names),
        "text_model": text_model.to_artifact(),
        "linear": parts["linear"].to_artifact(),
        "gbdt": export_gbdt(parts["gbdt"], X_ref),
        "blend": {
            "w_linear": parts["w"],
            "platt_a": round(parts["a"], 10),
            "platt_b": round(parts["b"], 10),
        },
        "image_medians": parts["img_medians"],
        "counterfactual_templates": json.loads(json.dumps(COUNTERFACTUAL_TEMPLATES)),
        "counterfactual_labels": dict(COUNTERFACTUAL_LABELS),
        "image_quality_tips": {
            "thresholds": dict(iq.QUALITY_TIP_THRESHOLDS),
            "tips": {k: t for k, t in iq.QUALITY_TIPS},
            "label": "Heuristic photo-quality checks"
            + ("" if data.image_trained else " (not used by the adoption model)"),
        },
        "metadata": meta,
    }
    meta["native_vs_export_max_abs_prob_diff"] = float(
        f"{native_vs_export_max_diff(data.records, artifact, parts):.3e}"
    )
    return artifact


def native_vs_export_max_diff(
    records: Sequence[Mapping[str, Any]], artifact: Mapping[str, Any], parts: Mapping[str, Any], n_rows: int = 500
) -> float:
    """Max |p_native - p_exported| where p_exported comes from stdlib JSON scoring.

    Both sides receive the identical feature vector (text logit from the exported
    text model), so the gap isolates JSON rounding of weights/leaves/thresholds.
    """
    max_diff = 0.0
    for row in list(records)[:n_rows]:
        comp = vf.score_components(row, artifact)
        native = float(predict_full_stack(parts, np.asarray([comp["x"]], dtype=np.float64))[0])
        max_diff = max(max_diff, abs(native - comp["probability"]))
    return max_diff


def artifact_size_bytes(artifact: Mapping[str, Any]) -> int:
    return len(json.dumps(artifact, separators=(",", ":"), ensure_ascii=False).encode("utf-8"))


def dump_artifact(artifact: Mapping[str, Any]) -> str:
    return json.dumps(artifact, separators=(",", ":"), ensure_ascii=False) + "\n"


def format_ablation_markdown(ablation: Mapping[str, Any]) -> str:
    lines = [
        "| Stage | PlainCV ROC-AUC | PlainCV Macro-F1 | PlainCV Acc | PlainCV Brier | PlainCV ECE | GroupCV ROC-AUC | GroupCV Macro-F1 | GroupCV Acc | GroupCV Brier | GroupCV ECE |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for key in ("v1_baseline", "interactions", "text", "full", "full_image"):
        st = ablation["stages"].get(key)
        if not st:
            continue
        if "plain" not in st:
            lines.append(f"| {st['label']} | " + " | ".join(["n/a (no local `train_images/`)"] + ["--"] * 9) + " |")
            continue
        cells = []
        for scheme in ("plain", "group"):
            m = st[scheme]
            cells += [f"{m['roc_auc']:.4f}", f"{m['macro_f1']:.4f}", f"{m['accuracy']:.4f}", f"{m['brier_score']:.4f}", f"{m['calibration_ece']:.4f}"]
        lines.append(f"| {st['label']} | " + " | ".join(cells) + " |")
    return "\n".join(lines)


def _fold_table(rows_by_scheme: Mapping[str, Sequence[Mapping[str, Any]]]) -> List[str]:
    lines = [
        "| CV | Fold | n_trees | w_linear | Platt used | Platt a | Platt b | ECE | Calibration slope | Mean pred | Observed rate |",
        "|---|---:|---:|---:|---|---:|---:|---:|---:|---:|---:|",
    ]
    for scheme in ("plain", "group"):
        for f in rows_by_scheme.get(scheme, []):
            lines.append(
                f"| {scheme} | {f['fold']} | {f['n_trees']} | {f['w_linear']} | {str(f['platt_used']).lower()} | "
                f"{f['platt_a']} | {f['platt_b']} | {f['ece']:.4f} | {f['calibration_slope']:.4f} | "
                f"{f['mean_pred']:.4f} | {f['observed_rate']:.4f} |"
            )
    return lines


def format_cv_report(
    artifact: Mapping[str, Any], size_bytes: int, provenance: Optional[Sequence[str]] = None
) -> str:
    """Full markdown CV report (docs/v2_cv_report.md) built only from artifact metadata.

    Works for both no-photo and photo-trained artifacts. `provenance` adds
    caller-supplied bullet lines (e.g. which run produced the artifact).
    """
    m = artifact["metadata"]
    blend = artifact["blend"]
    stages = m["ablation"]
    abl = {"stages": stages}
    img = bool(artifact["image_features_trained"])
    last = "full_image" if img else "full"
    head = "Official historical Kaggle `train.csv`" if not artifact["is_synthetic"] else "SYNTHETIC fixture data"
    tree_key = "cv_tree_counts_image" if img else "cv_tree_counts"
    lines = [
        "# v2 Cross-Validation Report (auto-generated from the v2 training run)",
        "",
        f"{head} ({m['n_samples']:,} listings, {m['n_distinct_rescuers']:,} rescuers). Target: `AdoptionSpeed >= 3`. "
        f"5-fold OOF, seed {m['seed']}; identical outer folds for every row. GroupCV: zero shared `RescuerID` between "
        "train and validation (asserted for outer and inner folds).",
        "",
    ]
    lines += [f"- {line}" for line in (provenance or [])]
    lines += [
        f"- `local_train_images_present: {str(artifact['local_train_images_present']).lower()}` / "
        f"`image_features_trained: {str(img).lower()}`",
        f"- Exported `web/data/model_weights.json`: {size_bytes:,} bytes; GBDT trees: {artifact['gbdt']['n_trees']} "
        f"(median of the GroupCV inner-CV choices for the {'photo' if img else 'no-photo'} model), depth 3; "
        f"scikit-learn {m['sklearn_version']}, numpy {m['numpy_version']}",
        "- Selection (per outer fold and for the final model): `n_trees` = argmin of the MEAN inner-CV staged log-loss "
        f"curve; blend weight on the logistic model chosen from {list(m['blend_grid'])} (floor 0.25) on pooled "
        "cross-fitted inner OOF logits; Platt fit on the same pooled OOF logits and kept only if its cross-fitted "
        "inner log-loss beats the uncalibrated blend, otherwise identity (a=0, b=1).",
        f"- Final model: w_linear={blend['w_linear']}, Platt a={blend['platt_a']}, b={blend['platt_b']} "
        f"(platt_used={str(m['final_platt_used']).lower()}; inner log-loss raw {m['final_inner_raw_logloss']} vs "
        f"Platt {m['final_inner_platt_logloss']})",
    ]
    if img:
        meds = ", ".join(f"{k[4:]} {v:.4f}" for k, v in artifact["image_medians"].items())
        lines.append(
            "- Photo features: each listing's first photo (`<PetID>-1.jpg`), EXIF-transposed and area-averaged to <= 64 px; "
            "listings with Photo Count > 0 but no loaded photo (and browser listings without an upload) use these "
            f"training-median metrics: {meds}. With Photo Count 0 all photo features are 0 and uploads are ignored "
            "(every Photo Count 0 training listing had no photo)"
        )
    lines += [
        f"- Text vocabulary: top 2500 terms; a term is eligible only if listings from >= {m['text_min_rescuers_per_term']} "
        "distinct rescuers inside the training fold use it (hard floor on real data; drops personal sign-offs, names "
        "and contact fragments). Set for privacy, not tuned on CV.",
        f"- Native sklearn vs exported-JSON max |dp| (500 rows): {m['native_vs_export_max_abs_prob_diff']:.3e}",
        f"- CV tree counts (no-photo stage): plain {m['cv_tree_counts']['plain']}, group {m['cv_tree_counts']['group']}",
    ]
    if img:
        lines.append(
            f"- CV tree counts (photo stage): plain {m[tree_key]['plain']}, group {m[tree_key]['group']}"
        )
    lines += [
        f"- Blend weights (no-photo stage): plain {m['cv_blend_weights']['plain']}, group {m['cv_blend_weights']['group']}",
        "",
        "## Ablation",
        "",
        format_ablation_markdown(abl),
        "",
        "## Per-fold calibration (outer validation folds)",
        "",
        "Calibration slope = logistic-regression slope of the outcome on logit(p); 1 is ideal, > 1 means the "
        "predictions are under-confident (too close to 0.5).",
        "",
    ]
    if img and m.get("fold_calibration_image"):
        lines += ["Photo stage (the exported model):", ""] + _fold_table(m["fold_calibration_image"]) + [""]
    elif img:
        lines += [
            "Per-fold rows for the photo stage were not recorded by this run (only its pooled metrics below and the "
            "ablation row above); the table shows the no-photo `full` stage from the same folds.",
            "",
        ]
    lines += [f"{'No-photo `full` stage' if img else 'v2 export stage'}:", ""] + _fold_table(m["fold_calibration"])
    ps = m["pooled_calibration_slope"]
    lines += [
        "",
        f"Pooled OOF calibration slope: v1 plain {ps['v1_baseline']['plain']}, group {ps['v1_baseline']['group']}; "
        f"v2 ({'photo stage' if img else 'export stage'}) plain {ps[last]['plain']}, group {ps[last]['group']}.",
        "",
        "## Subgroup error analysis (threshold 0.5)",
        "",
        f"v2 columns use the {'photo (`full_image`)' if img else '`full`'} stage.",
        "",
        "| CV | Subgroup | Count | Observed slow rate | v1 error | v2 error | v1 mean pred | v2 mean pred | v1 AUC | v2 AUC |",
        "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    sg = m["subgroups"]
    for scheme in ("plain", "group"):
        for name, a in sg["v1_baseline"][scheme].items():
            b = sg[last][scheme][name]
            auc1 = f"{a['roc_auc']:.4f}" if "roc_auc" in a else "--"
            auc2 = f"{b['roc_auc']:.4f}" if "roc_auc" in b else "--"
            lines.append(
                f"| {scheme} | `{name}` | {a['count']} | {a['positive_rate']:.4f} | {a['error_rate']:.4f} | "
                f"{b['error_rate']:.4f} | {a['mean_pred_prob']:.4f} | {b['mean_pred_prob']:.4f} | {auc1} | {auc2} |"
            )
    lines += [
        "",
        "## Reproduce",
        "",
        "```sh",
        "uv venv .venv && uv pip install --python .venv/bin/python numpy scipy scikit-learn pillow",
        ".venv/bin/python competitions/petfinder-ai-fur-good/src/v2_train.py --export-web-bundle \\",
        "  --report-md competitions/petfinder-ai-fur-good/docs/v2_cv_report.md",
        "```",
        "",
        "Photo features are trained automatically when `train_images/` sits next to `train.csv` (or is attached on "
        "Kaggle). The shipped trees come from scikit-learn `GradientBoostingClassifier`, so local and Kaggle runs "
        "share one backend.",
    ]
    return "\n".join(lines) + "\n"


def run_v2(
    records: Sequence[Mapping[str, Any]],
    *,
    is_synthetic: bool,
    images_dir: Optional[Path] = None,
    log=print,
) -> Dict[str, Any]:
    """End-to-end v2: optional image extraction, ablation CV, final export."""
    require_ml_stack()
    mp.validate_schema(records, require_target=True)
    image_metrics = None
    n_loaded = 0
    if images_dir is not None:
        t0 = time.time()
        image_metrics, n_loaded = iq.extract_dataset_image_quality(records, images_dir)
        log(f"Image-quality features extracted for {n_loaded}/{len(records)} listings in {time.time() - t0:.1f}s")
        if n_loaded == 0:
            image_metrics = None
    data = PreparedData(records, image_metrics, strict_privacy=not is_synthetic)
    ablation = run_ablation(data, log=log)
    # The exported model's tree count comes from ITS OWN GroupCV inner selection
    # (the image model never reuses the no-image count).
    key = "tree_counts_image" if data.image_trained else "tree_counts"
    n_trees = int(statistics.median(ablation[key]["group"]))
    artifact = train_final_artifact(
        data,
        is_synthetic=is_synthetic,
        n_trees=n_trees,
        ablation=ablation,
        local_train_images_present=images_dir is not None and n_loaded > 0,
    )
    size = artifact_size_bytes(artifact)
    log(f"Exported v2 artifact: {size:,} bytes; trees={n_trees}; image_features_trained={artifact['image_features_trained']}")
    return {"artifact": artifact, "ablation": ablation, "size_bytes": size, "n_images_loaded": n_loaded, "data": data}


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Train + export the v2 AI Fur Good ensemble.")
    parser.add_argument("--data", type=Path, default=None)
    parser.add_argument("--images-dir", type=Path, default=None)
    parser.add_argument("--synthetic", action="store_true")
    parser.add_argument("--n-samples", type=int, default=400)
    parser.add_argument("--export-web-bundle", action="store_true")
    parser.add_argument("--report-md", type=Path, default=None)
    args = parser.parse_args(argv)

    if args.synthetic:
        records, is_synth = mp.generate_synthetic_dataset(n_samples=args.n_samples, seed=SEED), True
    else:
        path = args.data or mp.DEFAULT_RAW_TRAIN_PATH
        if not path.exists():
            records, is_synth = mp.generate_synthetic_dataset(n_samples=args.n_samples, seed=SEED), True
        else:
            records, is_synth = mp.load_csv_dataset(path), False
    images_dir = args.images_dir
    if images_dir is None and not is_synth:
        images_dir = iq.find_train_images_dir([
            (args.data or mp.DEFAULT_RAW_TRAIN_PATH).parent / "train_images",
        ])
    print(f"local_train_images_present={images_dir is not None}")
    out = run_v2(records, is_synthetic=is_synth, images_dir=images_dir)
    print(format_ablation_markdown(out["ablation"]))
    if args.export_web_bundle:
        from src import export_weights as ew

        summary = ew.write_v2_web_bundle(out["artifact"])
        print(json.dumps(summary, indent=2))
    if args.report_md is not None:
        args.report_md.write_text(format_cv_report(out["artifact"], len(dump_artifact(out["artifact"]).encode("utf-8"))), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
