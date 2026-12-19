#!/usr/bin/env python3
"""v2 training, leak-free nested CV ablation, and compact client-side export.

Requires numpy, scipy and scikit-learn (pre-installed on Kaggle; locally use
the repo `.venv`). Inference on the exported artifact is stdlib-only
(`src/v2_features.py`) and mirrored by `web/fur_good_v2.js`.

Leakage controls (every one is fit strictly inside the outer training fold):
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
BLEND_GRID = (0.0, 0.25, 0.5, 0.75, 1.0)
MAX_WEIGHTS_BYTES = 350_000

COUNTERFACTUAL_TEMPLATES = {
    "care_status": "Vaccinated, dewormed and spayed/neutered; vet-checked and healthy.",
    "rich_description": (
        "Friendly, playful and gentle with people.\n"
        "Litter/toilet trained and used to a daily routine.\n"
        "Contact us to arrange a meet-and-greet and adopt into a loving forever home."
    ),
}
COUNTERFACTUAL_LABELS = {
    "care_status": "State vaccination, deworming and spay/neuter status in the description (only if true)",
    "rich_description": "Expand to a multi-line care description: personality, routine, house-training, how to contact you",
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
    ) -> None:
        self.min_rescuers = min_rescuers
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
        min_groups = min(self.min_rescuers, max(1, n_groups // 4))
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

    def fit(self, X, y) -> "LinearModel":
        self.means, self.stds = _standardize_fit(X)
        clf = LogisticRegression(C=self.C, solver="lbfgs", max_iter=5000, random_state=SEED)
        clf.fit(_standardize_apply(X, self.means, self.stds), y)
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
        except ValueError:
            continue
    raise ValueError("Training fold too small for inner CV.")


# --------------------------------------------------------------------------
# Data preparation
# --------------------------------------------------------------------------


class PreparedData:
    def __init__(self, records: Sequence[Mapping[str, Any]], image_metrics: Optional[Sequence[Optional[Dict[str, float]]]] = None) -> None:
        require_ml_stack()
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

    def matrix(self, names: Sequence[str], idx: Sequence[int], text_logits=None):
        cols = [self.col[n] for n in names]
        X = self.X_all[np.asarray(idx)][:, cols].copy()
        if vf.TEXT_LOGIT_FEATURE in names and text_logits is not None:
            X[:, list(names).index(vf.TEXT_LOGIT_FEATURE)] = text_logits
        return X


def text_logits_for_fold(data: PreparedData, train_idx, val_idx, scheme: str):
    """OOF text logits for training rows (inner CV) + fold-model logits for val rows."""
    oof = np.zeros(len(data.records))
    for tr, va in inner_splits(train_idx, data.labels, data.groups, scheme):
        if scheme == "group":
            assert_zero_group_overlap(tr, va, data.groups)
        model = TfidfTextModel().fit([data.docs[i] for i in tr], [data.labels[i] for i in tr], [data.groups[i] for i in tr])
        oof[va] = model.decision_function([data.docs[i] for i in va])
    model = TfidfTextModel().fit(
        [data.docs[i] for i in train_idx], [data.labels[i] for i in train_idx], [data.groups[i] for i in train_idx]
    )
    val_logits = model.decision_function([data.docs[i] for i in val_idx])
    return oof[np.asarray(train_idx)], val_logits, model


def fit_full_stack(data: PreparedData, names, train_idx, text_train, scheme: str, n_trees: Optional[int] = None):
    """Fits linear + GBDT + blend + Platt on train_idx only. Returns dict of fitted parts."""
    hold_tr, hold_va = inner_splits(train_idx, data.labels, data.groups, scheme)[0]
    pos = {g: k for k, g in enumerate(train_idx)}
    t_tr = np.asarray([text_train[pos[i]] for i in hold_tr])
    t_va = np.asarray([text_train[pos[i]] for i in hold_va])
    X_r = data.matrix(names, hold_tr, t_tr)
    X_h = data.matrix(names, hold_va, t_va)
    y_r, y_h = data.y[hold_tr], data.y[hold_va]

    gb_probe = _new_gb(n_trees if n_trees else GB_MAX_TREES).fit(X_r, y_r)
    best_n = n_trees if n_trees else _best_tree_count(gb_probe, X_h, y_h)
    z_gb_h = None
    for i, z in enumerate(gb_probe.staged_decision_function(X_h)):
        if i + 1 == best_n:
            z_gb_h = np.ravel(z)
            break
    lin_probe = LinearModel().fit(X_r, y_r)
    z_lr_h = lin_probe.decision_function(X_h)

    best = None
    for w in BLEND_GRID:
        zb = w * z_lr_h + (1.0 - w) * z_gb_h
        a, b = _fit_platt(zb, y_h)
        loss = _logloss(y_h, a + b * zb)
        if best is None or loss < best[0] - 1e-12:
            best = (loss, w, a, b)
    _, w, a, b = best

    X_t = data.matrix(names, train_idx, text_train)
    y_t = data.y[np.asarray(train_idx)]
    lin = LinearModel().fit(X_t, y_t)
    gb = _new_gb(best_n).fit(X_t, y_t)
    return {"linear": lin, "gbdt": gb, "w": w, "a": a, "b": b, "n_trees": best_n}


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


def run_ablation(data: PreparedData, schemes: Sequence[str] = ("plain", "group"), log=print) -> Dict[str, Any]:
    results: Dict[str, Any] = {"stages": {}, "subgroups": {}, "tree_counts": {}, "blend_weights": {}, "group_overlap": {}}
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
        weights: List[float] = []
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
            oof["full"][scheme][va] = predict_full_stack(parts, data.matrix(names_f, va, t_va))
            trees.append(parts["n_trees"])
            weights.append(parts["w"])
            if data.image_trained:
                names_im = vf.feature_names_for("full", image_trained=True)
                parts_im = fit_full_stack(data, names_im, tr, t_tr, scheme)
                oof["full_image"][scheme][va] = predict_full_stack(parts_im, data.matrix(names_im, va, t_va))
            log(f"  [{scheme}] fold {fold + 1}/{len(splits)} done (trees={parts['n_trees']}, w_linear={parts['w']})")
        results["tree_counts"][scheme] = trees
        results["blend_weights"][scheme] = weights
        log(f"[{scheme}CV] finished in {time.time() - t0:.1f}s")

    for s in stage_names:
        results["stages"][s] = {"label": STAGE_LABELS[s]}
        for scheme in schemes:
            results["stages"][s][scheme] = _metric_row(data.labels, oof[s][scheme])
    for s in ("v1_baseline", stage_names[-1]):
        results["subgroups"][s] = {scheme: _subgroups(data.records, data.labels, oof[s][scheme]) for scheme in schemes}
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
        m = TfidfTextModel().fit([data.docs[i] for i in tr], [data.labels[i] for i in tr], [data.groups[i] for i in tr])
        oof_text[va] = m.decision_function([data.docs[i] for i in va])
    text_model = TfidfTextModel().fit(data.docs, data.labels, data.groups)
    names = vf.feature_names_for("full", image_trained=data.image_trained)
    parts = fit_full_stack(data, names, all_idx, oof_text, scheme, n_trees=n_trees)
    X_ref = data.matrix(names, all_idx[:1], oof_text[:1])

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
    }
    if ablation is not None:
        meta["ablation"] = {k: v for k, v in ablation["stages"].items()}
        meta["subgroups"] = ablation["subgroups"]
        meta["group_overlap"] = ablation["group_overlap"]
        meta["cv_tree_counts"] = ablation["tree_counts"]
        meta["cv_blend_weights"] = ablation["blend_weights"]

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
        "counterfactual_templates": dict(COUNTERFACTUAL_TEMPLATES),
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
    data = PreparedData(records, image_metrics)
    ablation = run_ablation(data, log=log)
    n_trees = int(statistics.median(ablation["tree_counts"]["group"]))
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
        args.report_md.write_text(format_ablation_markdown(out["ablation"]) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
