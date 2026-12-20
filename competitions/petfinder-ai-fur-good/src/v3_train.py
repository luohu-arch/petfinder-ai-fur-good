#!/usr/bin/env python3
"""v3 training: multi-photo album features, nested text-family gate, optional
frozen-vision teacher distillation, paired 5-fold ablation and compact export.

Requires numpy, scipy and scikit-learn (Pillow for photos; torch/torchvision
or timm + a LOCAL weights file for the optional vision teacher). Inference on
the exported artifact is stdlib-only (`src/v3_features.py`) and mirrored by
`web/fur_good_v3.js`; the browser bundle never contains neural weights.

Leakage controls (in addition to every v2 control in `src/v2_train.py`):
  * Text-family gate (nested): inside EACH outer training fold, every new text
    family (readiness / style / language) is screened by an inner
    RescuerID-grouped 5-fold CV of the logistic text-stage model against the
    same model without the family. A family is promoted for that fold only if
    inner GroupCV ROC-AUC does not drop, Brier does not rise and ECE does not
    rise by more than ECE_TOL. Outer validation rows never influence the gate.
  * Album medians (imputation for listings with photos but no decodable file)
    are fit on training-fold rows only, exactly like the v2 cover medians.
  * Vision teacher: StandardScaler -> PCA -> LogisticRegression fit per fold;
    training-fold `vision_teacher_logit` values are inner-CV out-of-fold
    (RescuerID-grouped inside GroupCV, zero overlap asserted).
  * Distillation: the student's soft targets come from an inner-CV
    out-of-fold linear teacher (student features + OOF vision logit); tree
    count, blend and Platt are still selected against HARD inner labels.
  * Deployable stage: among the browser-deployable stages (text -> cover photo
    -> multi-photo -> distilled), a more complex stage replaces the simpler one
    only if its outer GroupCV ROC-AUC holds, Brier holds and ECE does not rise
    by more than ECE_TOL. Disclosed as model selection on outer GroupCV.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import statistics
import sys
import time
from pathlib import Path
from typing import Any, Callable, Dict, List, Mapping, Optional, Sequence, Tuple

_COMP_DIR = Path(__file__).resolve().parent.parent
if str(_COMP_DIR) not in sys.path:
    sys.path.insert(0, str(_COMP_DIR))

from src import image_quality as iq  # noqa: E402
from src import model_pipeline as mp  # noqa: E402
from src import v2_features as vf  # noqa: E402
from src import v2_train as vt  # noqa: E402
from src import v3_features as v3f  # noqa: E402
from src import vision_distill as vd  # noqa: E402

ML_STACK_AVAILABLE = vt.ML_STACK_AVAILABLE
if ML_STACK_AVAILABLE:
    import numpy as np  # type: ignore
    import sklearn  # type: ignore

SEED = vt.SEED
N_SPLITS = vt.N_SPLITS
ECE_TOL = 0.002
MAX_V3_WEIGHTS_BYTES = 250_000
VISION_COL = "vision_teacher_logit"
DEPLOY_ORDER: Tuple[str, ...] = ("v3_text", "v3_cover", "v3_multiphoto", "v3_distilled")

STAGE_LABELS_V3 = {
    "v1_baseline": "v1 baseline (25-feature tabular+readability logistic)",
    "v2_full": "v2 tabular + text NLP + GBDT blend, CSV only (v2 `full` stage, re-run here)",
    "v3_text": "+ gated v3 text families (nested GroupCV gate per fold)",
    "v3_cover": "+ cover photo quality (`-1.jpg`, v2.1 photo features)",
    "v3_multiphoto": "+ multi-photo album aggregates (`-1..-5.jpg`) [Tabular+MultiPhoto-Edge]",
    "v3_vision_teacher": "+ OOF frozen-vision teacher logit as a feature (reference only, not browser-deployable)",
    "v3_distilled": "multi-photo student distilled from the vision teacher (browser-deployable)",
}
STAGE_ORDER: Tuple[str, ...] = tuple(STAGE_LABELS_V3)

# Published v2.1 numbers (public Kaggle Notebook Version 2, commit bd8dffd),
# quoted verbatim for comparison; they are NOT re-computed by this module.
V21_REFERENCE = {
    "label": "v2.1 shipped bundle (Kaggle Notebook V2, real `-1.jpg` photos, bd8dffd)",
    "plain": {"roc_auc": 0.7074, "macro_f1": 0.6490, "accuracy": 0.6490, "brier_score": 0.2175, "calibration_ece": 0.0034},
    "group": {"roc_auc": 0.6894, "macro_f1": 0.6382, "accuracy": 0.6384, "brier_score": 0.2231, "calibration_ece": 0.0088},
}


def require_ml_stack() -> None:
    vt.require_ml_stack()


# --------------------------------------------------------------------------
# Data
# --------------------------------------------------------------------------


class PreparedDataV3(vt.PreparedData):
    """v2 PreparedData + all text-family columns (+ album columns, + vision embeddings)."""

    def __init__(
        self,
        records: Sequence[Mapping[str, Any]],
        album_metrics: Optional[Sequence[Sequence[Optional[Dict[str, float]]]]] = None,
        strict_privacy: bool = False,
        embeddings=None,
        embedding_mask=None,
    ) -> None:
        cover = None
        valid_albums: List[List[Dict[str, float]]] = []
        if album_metrics is not None:
            # Cover = first VALID photo (same rule as v3f.valid_album at inference
            # and the browser album), not blindly the `-1.jpg` slot.
            valid_albums = [v3f.valid_photo_list(photos) for photos in album_metrics]
            cover = [(valid[0] if valid else None) for valid in valid_albums]
        super().__init__(records, cover, strict_privacy=strict_privacy)
        n = len(self.records)
        self.album_trained = album_metrics is not None and any(bool(v) for v in valid_albums)
        photo_pos = [(vf.strict_number(r.get("PhotoAmt")) or 0.0) > 0.0 for r in self.records]
        self.photo_pos = np.asarray(photo_pos, dtype=bool)
        extra_names: List[str] = list(v3f.ALL_TEXT_FAMILY_NAMES)
        fam_rows = [
            v3f.text_family_features(mp.AntiLeakageGuard.strip_leaky_columns(r).get("Description")) for r in self.records
        ]
        extra = [[f[k] for k in v3f.ALL_TEXT_FAMILY_NAMES] for f in fam_rows]
        self.album_impute_mask = np.zeros(n, dtype=bool)
        if self.album_trained:
            extra_names += list(v3f.ALBUM_FEATURE_NAMES)
            for i in range(n):
                valid = valid_albums[i]
                agg = iq.album_aggregate(valid) if photo_pos[i] else None
                if not photo_pos[i]:
                    vals = [0.0] * len(v3f.ALBUM_FEATURE_NAMES)
                elif agg is None:
                    vals = [0.0] * len(v3f.ALBUM_FEATURE_NAMES)
                    self.album_impute_mask[i] = True
                else:
                    vals = [agg[k] for k in v3f.ALBUM_FEATURE_NAMES]
                extra[i].extend(vals)
        extra_names.append(VISION_COL)  # filled per fold from OOF teacher logits only
        for row in extra:
            row.append(0.0)
        self.X_all = np.hstack([self.X_all, np.asarray(extra, dtype=np.float64)])
        self.full_names = tuple(self.full_names) + tuple(extra_names)
        self.col = {name: j for j, name in enumerate(self.full_names)}
        self.vision_E = embeddings
        self.vision_mask = None if embedding_mask is None else np.asarray(embedding_mask, dtype=bool)
        self.vision_enabled = embeddings is not None and self.vision_mask is not None and bool(self.vision_mask.any())

    def image_medians(self, idx: Sequence[int]) -> Optional[Dict[str, float]]:
        """Training-fold medians of real cover metrics (+ real album aggregates)."""
        base = super().image_medians(idx)
        if not self.album_trained:
            return base
        out = dict(base or {k: 0.0 for k in vf.IMAGE_METRIC_KEYS})
        rows = np.asarray(idx)
        real = rows[self.photo_pos[rows] & ~self.album_impute_mask[rows]]
        for k in v3f.ALBUM_FEATURE_NAMES:
            out[k] = round(float(np.median(self.X_all[real, self.col[k]])), 8) if real.size else 0.0
        return out

    def matrix(self, names: Sequence[str], idx: Sequence[int], text_logits=None, img_medians=None):
        X = super().matrix(names, idx, text_logits, img_medians)
        names = list(names)
        if img_medians is not None and self.album_trained and v3f.ALBUM_FEATURE_NAMES[0] in names:
            rows = np.nonzero(self.album_impute_mask[np.asarray(idx)])[0]
            if rows.size:
                for k in v3f.ALBUM_FEATURE_NAMES:
                    X[rows, names.index(k)] = img_medians[k]
        return X


# --------------------------------------------------------------------------
# Metrics helpers
# --------------------------------------------------------------------------


def _metrics(labels, probs) -> Dict[str, float]:
    return vt._metric_row(list(labels), [float(p) for p in probs])


def passes_gate(cand: Mapping[str, float], ref: Mapping[str, float], ece_tol: float = ECE_TOL) -> bool:
    """Hold-or-improve on GroupCV: AUC >= ref, Brier <= ref, ECE <= ref + tol."""
    return (
        cand["roc_auc"] >= ref["roc_auc"]
        and cand["brier_score"] <= ref["brier_score"]
        and cand["calibration_ece"] <= ref["calibration_ece"] + ece_tol
    )


# --------------------------------------------------------------------------
# Nested text-family gate
# --------------------------------------------------------------------------


def gate_text_families(
    data: PreparedDataV3,
    train_idx: Sequence[int],
    text_train,
    families: Sequence[str] = v3f.TEXT_FAMILY_ORDER,
) -> Tuple[List[str], Dict[str, Any]]:
    """Screens each text family on an inner RescuerID-grouped K-fold of train_idx only."""
    pos = {g: k for k, g in enumerate(train_idx)}
    folds = vt.inner_splits(list(train_idx), data.labels, data.groups, "group")
    for tr, va in folds:
        vt.assert_zero_group_overlap(tr, va, data.groups)
    base_names = list(vf.feature_names_for("text"))

    def tt(idx):
        return np.asarray([text_train[pos[i]] for i in idx])

    def evaluate(names: Sequence[str]) -> Dict[str, float]:
        oof = np.zeros(len(train_idx))
        for tr, va in folds:
            lin = vt.LinearModel().fit(data.matrix(names, tr, tt(tr)), data.y[tr])
            z = lin.decision_function(data.matrix(names, va, tt(va)))
            oof[[pos[i] for i in va]] = 1.0 / (1.0 + np.exp(-z))
        return _metrics([data.labels[i] for i in train_idx], oof)

    base = evaluate(base_names)
    single = {f: evaluate(base_names + list(v3f.TEXT_FAMILIES[f])) for f in families}
    passed = [f for f in families if passes_gate(single[f], base)]
    report: Dict[str, Any] = {"base": base, "single": single, "passed": list(passed)}
    chosen = list(passed)
    if len(passed) > 1:
        union_names = base_names + [n for f in v3f.TEXT_FAMILY_ORDER if f in passed for n in v3f.TEXT_FAMILIES[f]]
        union = evaluate(union_names)
        report["union"] = union
        best_single = min(passed, key=lambda f: (single[f]["brier_score"], f))
        if not (passes_gate(union, base) and union["brier_score"] <= single[best_single]["brier_score"]):
            chosen = [best_single]
    report["promoted"] = chosen
    return chosen, report


# --------------------------------------------------------------------------
# Vision teacher + distillation targets
# --------------------------------------------------------------------------


def _disjoint_checker(data: PreparedDataV3, scheme: str):
    if scheme != "group":
        return None
    return lambda tr, va: vt.assert_zero_group_overlap(tr, va, data.groups)


def vision_logits_for_fold(data: PreparedDataV3, train_idx, val_idx, scheme: str):
    inner = vt.inner_splits(list(train_idx), data.labels, data.groups, scheme)
    return vd.teacher_logits_for_fold(
        data.vision_E, data.vision_mask, data.labels, train_idx, val_idx, inner, _disjoint_checker(data, scheme)
    )


def teacher_soft_targets(
    data: PreparedDataV3, student_names: Sequence[str], train_idx, text_train, vision_train, scheme: str,
    alpha: float = vd.DISTILL_ALPHA,
):
    """Soft targets (aligned with train_idx): (1-alpha)*y + alpha*p_teacher, p_teacher inner-OOF."""
    pos = {g: k for k, g in enumerate(train_idx)}
    names = list(student_names) + [VISION_COL]
    j_vis = names.index(VISION_COL)
    p_teacher = np.zeros(len(train_idx))
    for tr, va in vt.inner_splits(list(train_idx), data.labels, data.groups, scheme):
        if scheme == "group":
            vt.assert_zero_group_overlap(tr, va, data.groups)
        med = data.image_medians(tr) if "img_present" in names else None
        X_r = data.matrix(names, tr, np.asarray([text_train[pos[i]] for i in tr]), med)
        X_h = data.matrix(names, va, np.asarray([text_train[pos[i]] for i in va]), med)
        X_r[:, j_vis] = [vision_train[pos[i]] for i in tr]
        X_h[:, j_vis] = [vision_train[pos[i]] for i in va]
        lin = vt.LinearModel().fit(X_r, data.y[tr])
        p_teacher[[pos[i] for i in va]] = 1.0 / (1.0 + np.exp(-lin.decision_function(X_h)))
    y = data.y[np.asarray(train_idx)].astype(np.float64)
    return (1.0 - alpha) * y + alpha * p_teacher


# --------------------------------------------------------------------------
# Paired ablation
# --------------------------------------------------------------------------


def stage_names_for(data: PreparedDataV3) -> List[str]:
    stages = ["v1_baseline", "v2_full", "v3_text"]
    if data.image_trained:
        stages.append("v3_cover")
    if data.image_trained and data.album_trained:
        stages.append("v3_multiphoto")
        if data.vision_enabled:
            stages += ["v3_vision_teacher", "v3_distilled"]
    return stages


def stage_feature_names(stage: str, families: Sequence[str], data: PreparedDataV3) -> Tuple[str, ...]:
    if stage == "v2_full":
        return vf.feature_names_for("full", image_trained=False)
    if stage == "v3_text":
        return v3f.feature_names_v3(families)
    if stage == "v3_cover":
        return v3f.feature_names_v3(families, image_trained=True)
    if stage in ("v3_multiphoto", "v3_distilled"):
        return v3f.feature_names_v3(families, image_trained=True, album_trained=True)
    if stage == "v3_vision_teacher":
        return v3f.feature_names_v3(families, image_trained=True, album_trained=True, vision_teacher=True)
    raise ValueError(stage)


def run_ablation_v3(
    data: PreparedDataV3,
    schemes: Sequence[str] = ("plain", "group"),
    families: Optional[Sequence[str]] = None,
    log: Callable[..., None] = print,
) -> Dict[str, Any]:
    """Paired 5-fold ablation: identical outer folds and text logits for every stage.

    families=None runs the nested gate per outer fold; a list fixes them (tests).
    """
    stages = stage_names_for(data)
    n = len(data.records)
    oof = {s: {} for s in stages}
    diag_cfgs = ["base"] + list(v3f.TEXT_FAMILY_ORDER)
    diag_oof: Dict[str, Dict[str, Any]] = {c: {} for c in diag_cfgs}
    res: Dict[str, Any] = {
        "stages": {}, "tree_counts": {}, "blend_weights": {}, "gate": {}, "group_overlap": {},
        "fold_calibration": {}, "fold_metrics": {},
    }
    for scheme in schemes:
        t0 = time.time()
        splits = vt.outer_splits(data.labels, data.groups, scheme)
        if scheme == "group":
            res["group_overlap"] = {
                "max_shared_rescuers_between_train_and_val": max(
                    len({data.groups[i] for i in tr} & {data.groups[i] for i in va}) for tr, va in splits
                ),
                "n_distinct_rescuers": len(set(data.groups)),
            }
        with vt._v1_numpy_backend():
            v1 = mp._evaluate_splits(
                data.records, data.labels, splits, mp.TABULAR_AND_TEXT_FEATURE_NAMES, l2=1.0, backend="auto", threshold=0.5
            )
        oof["v1_baseline"][scheme] = np.asarray(v1["oof_model"])
        for s in stages[1:]:
            oof[s][scheme] = np.zeros(n)
        for c in diag_cfgs:
            diag_oof[c][scheme] = np.zeros(n)
        trees: Dict[str, List[int]] = {s: [] for s in stages[1:]}
        weights: Dict[str, List[float]] = {s: [] for s in stages[1:]}
        fold_cal: Dict[str, List[Dict[str, Any]]] = {s: [] for s in stages[1:]}
        gates: List[Dict[str, Any]] = []
        for fold, (tr, va) in enumerate(splits):
            va_a = np.asarray(va)
            y_va = data.y[va_a]
            t_tr, t_va, _ = vt.text_logits_for_fold(data, tr, va, scheme)

            # Diagnostic only (never used for selection): outer linear text stage +/- each family.
            base_t = list(vf.feature_names_for("text"))
            for c in diag_cfgs:
                names_c = base_t if c == "base" else base_t + list(v3f.TEXT_FAMILIES[c])
                lin = vt.LinearModel().fit(data.matrix(names_c, tr, t_tr), data.y[tr])
                diag_oof[c][scheme][va_a] = 1.0 / (1.0 + np.exp(-lin.decision_function(data.matrix(names_c, va, t_va))))

            if families is None:
                fams, gate_rep = gate_text_families(data, tr, t_tr)
            else:
                fams, gate_rep = list(families), {"promoted": list(families), "fixed": True}
            gates.append({"fold": fold + 1, "promoted": fams, "report": gate_rep})

            parts_by_stage: Dict[str, Any] = {}
            v_tr = v_va = None
            for s in stages[1:]:
                names = stage_feature_names(s, fams, data)
                if s == "v3_text" and not fams:
                    parts = parts_by_stage["v2_full"]  # identical model: nothing promoted
                    p_va = oof["v2_full"][scheme][va_a]
                elif s in ("v3_vision_teacher", "v3_distilled"):
                    if v_tr is None:
                        v_tr, v_va, _ = vision_logits_for_fold(data, tr, va, scheme)
                    if s == "v3_vision_teacher":
                        parts = vt.fit_full_stack(data, names, tr, t_tr, scheme, extra_train={VISION_COL: v_tr})
                        X_va = data.matrix(names, va, t_va, parts["img_medians"])
                        X_va[:, list(names).index(VISION_COL)] = v_va
                    else:
                        soft = teacher_soft_targets(data, names, tr, t_tr, v_tr, scheme)
                        parts = vt.fit_full_stack(data, names, tr, t_tr, scheme, soft_train=soft)
                        X_va = data.matrix(names, va, t_va, parts["img_medians"])
                    p_va = vt.predict_full_stack(parts, X_va)
                else:
                    parts = vt.fit_full_stack(data, names, tr, t_tr, scheme)
                    p_va = vt.predict_full_stack(parts, data.matrix(names, va, t_va, parts["img_medians"]))
                parts_by_stage[s] = parts
                oof[s][scheme][va_a] = p_va
                trees[s].append(parts["n_trees"])
                weights[s].append(parts["w"])
                fold_cal[s].append(vt._fold_calibration_row(fold, parts, y_va, p_va))
            log(
                f"  [{scheme}] fold {fold + 1}/{len(splits)} done; promoted text families: {fams or 'none'}; "
                + ", ".join(f"{s}: trees={trees[s][-1]}" for s in stages[1:])
            )
        res["tree_counts"][scheme] = trees
        res["blend_weights"][scheme] = weights
        res["fold_calibration"][scheme] = fold_cal
        res["gate"][scheme] = gates
        res["fold_metrics"][scheme] = {
            s: [_metrics(data.y[np.asarray(va)].tolist(), oof[s][scheme][np.asarray(va)])["roc_auc"] for _, va in splits]
            for s in stages
        }
        log(f"[{scheme}CV] v3 finished in {time.time() - t0:.1f}s")

    for s in stages:
        res["stages"][s] = {"label": STAGE_LABELS_V3[s]}
        for scheme in schemes:
            res["stages"][s][scheme] = _metrics(data.labels, oof[s][scheme])
    for s in STAGE_ORDER:
        if s not in stages:
            res["stages"][s] = {"label": STAGE_LABELS_V3[s], "status": _not_run_reason(s, data)}
    res["text_family_diagnostic"] = {
        c: {scheme: _metrics(data.labels, diag_oof[c][scheme]) for scheme in schemes} for c in diag_cfgs
    }
    res["pooled_calibration_slope"] = {
        s: {scheme: round(vt.calibration_slope(data.y, oof[s][scheme]), 4) for scheme in schemes} for s in stages
    }
    res["subgroups"] = {
        s: {scheme: vt._subgroups(data.records, data.labels, oof[s][scheme]) for scheme in schemes}
        for s in ("v1_baseline", stages[-1])
    }
    res["stages_run"] = stages
    res["oof"] = {s: {k: v.tolist() for k, v in d.items()} for s, d in oof.items()}
    return res


def merge_ablations(parts: Sequence[Mapping[str, Any]]) -> Dict[str, Any]:
    """Merges single-scheme ablation dicts (e.g. plain and group run in parallel)."""
    out: Dict[str, Any] = {}
    for part in parts:
        for key, val in part.items():
            if key in ("stages", "text_family_diagnostic", "pooled_calibration_slope", "subgroups", "oof"):
                tgt = out.setdefault(key, {})
                for sub, d in val.items():
                    tgt.setdefault(sub, {}).update(d)
            elif key == "group_overlap":
                if val:
                    out[key] = val
                else:
                    out.setdefault(key, {})
            elif key == "stages_run":
                out[key] = val
            else:
                out.setdefault(key, {}).update(val)
    return out


def _ablation_worker(args):
    data, scheme, families = args
    return run_ablation_v3(data, schemes=(scheme,), families=families, log=print)


def run_ablation_v3_parallel(data, schemes=("plain", "group"), families=None, log=print) -> Dict[str, Any]:
    """Runs each CV scheme in its own process (spawn); falls back to sequential on any failure."""
    if len(schemes) < 2:
        return run_ablation_v3(data, schemes=schemes, families=families, log=log)
    try:
        import multiprocessing
        from concurrent.futures import ProcessPoolExecutor

        ctx = multiprocessing.get_context("spawn")
        with ProcessPoolExecutor(max_workers=len(schemes), mp_context=ctx) as pool:
            parts = list(pool.map(_ablation_worker, [(data, s, families) for s in schemes]))
        return merge_ablations(parts)
    except Exception as exc:  # pragma: no cover - environment-dependent
        log(f"parallel schemes unavailable ({type(exc).__name__}); running sequentially")
        return run_ablation_v3(data, schemes=schemes, families=families, log=log)


def _not_run_reason(stage: str, data: PreparedDataV3) -> str:
    if stage in ("v3_cover", "v3_multiphoto") or not (data.image_trained and data.album_trained):
        return "not_run_train_images_absent"
    return "not_run_vision_distill_disabled"


def choose_deployable_stage(ablation: Mapping[str, Any], scheme: str = "group") -> Tuple[str, List[Dict[str, Any]]]:
    """Simplest deployable stage unless a more complex one holds GroupCV AUC/Brier/ECE."""
    current = "v3_text"
    decisions: List[Dict[str, Any]] = []
    for cand in DEPLOY_ORDER[1:]:
        st = ablation["stages"].get(cand) or {}
        if scheme not in st:
            continue
        ok = passes_gate(st[scheme], ablation["stages"][current][scheme])
        decisions.append({"candidate": cand, "vs": current, "promoted": ok})
        if ok:
            current = cand
    return current, decisions


# --------------------------------------------------------------------------
# Final model + export
# --------------------------------------------------------------------------


def native_vs_export_max_diff_v3(data: PreparedDataV3, artifact, parts, text_logits, n_rows: int = 500) -> float:
    """Max |p_native - p_exported| on identical inputs (isolates JSON rounding)."""
    max_diff = 0.0
    for i, row in enumerate(data.records[:n_rows]):
        rec = dict(row)
        comp = v3f.score_components(rec, artifact)
        native = float(vt.predict_full_stack(parts, np.asarray([comp["x"]], dtype=np.float64))[0])
        max_diff = max(max_diff, abs(native - comp["probability"]))
    return max_diff


def _split_medians(meds: Optional[Mapping[str, float]], keys: Sequence[str]) -> Optional[Dict[str, float]]:
    if not meds:
        return None
    return {k: float(meds[k]) for k in keys if k in meds} or None


def train_final_artifact_v3(
    data: PreparedDataV3,
    *,
    is_synthetic: bool,
    ablation: Mapping[str, Any],
    local_train_images_present: bool,
    vision_status: Mapping[str, Any],
    families: Optional[Sequence[str]] = None,
    deploy_stage: Optional[str] = None,
) -> Dict[str, Any]:
    """Final fit on all rows. `deploy_stage` overrides the GroupCV gate (offline tests only)."""
    all_idx = list(range(len(data.records)))
    scheme = "group"
    oof_text = np.zeros(len(all_idx))
    for tr, va in vt.inner_splits(all_idx, data.labels, data.groups, scheme):
        vt.assert_zero_group_overlap(tr, va, data.groups)
        m = data.text_model().fit([data.docs[i] for i in tr], [data.labels[i] for i in tr], [data.groups[i] for i in tr])
        oof_text[va] = m.decision_function([data.docs[i] for i in va])
    text_model = data.text_model().fit(data.docs, data.labels, data.groups)
    if families is None:
        fams, gate_rep = gate_text_families(data, all_idx, oof_text)
    else:
        fams, gate_rep = list(families), {"promoted": list(families), "fixed": True}
    stage, deploy_decisions = choose_deployable_stage(ablation)
    if deploy_stage is not None:
        if deploy_stage not in DEPLOY_ORDER or deploy_stage not in ablation["stages_run"]:
            raise ValueError(f"cannot deploy stage {deploy_stage!r}")
        stage = deploy_stage
        deploy_decisions = deploy_decisions + [{"candidate": stage, "vs": "override", "promoted": True, "forced": True}]
    names = stage_feature_names(stage, fams, data)
    tree_counts = ablation["tree_counts"]["group"][stage]
    n_trees = int(statistics.median(tree_counts))
    soft = None
    if stage == "v3_distilled":
        v_all, _, _ = vision_logits_for_fold(data, all_idx, [], scheme)
        soft = teacher_soft_targets(data, names, all_idx, oof_text, v_all, scheme)
    parts = vt.fit_full_stack(data, names, all_idx, oof_text, scheme, n_trees=n_trees, soft_train=soft)
    X_ref = data.matrix(names, all_idx[:1], oof_text[:1], parts["img_medians"])
    meds = parts["img_medians"]
    image_trained = "img_present" in names
    album_trained = v3f.ALBUM_FEATURE_NAMES[0] in names
    canonical = "synthetic_fixture" if is_synthetic else "kaggle_historical_csv"
    meta: Dict[str, Any] = {
        "dataset_label": canonical,
        "n_samples": len(data.records),
        "n_distinct_rescuers": len(set(data.groups)),
        "n_splits": N_SPLITS,
        "seed": SEED,
        "gbdt_backend": "sklearn_gradient_boosting",
        "text_C": vt.TEXT_C,
        "linear_C": vt.LINEAR_C,
        "text_min_rescuers_per_term": vt.TEXT_MIN_RESCUERS,
        "text_privacy_floor_strict": bool(data.strict_privacy),
        "sklearn_version": sklearn.__version__,
        "numpy_version": np.__version__,
        "blend_grid": list(vt.BLEND_GRID),
        "ece_tolerance": ECE_TOL,
        "final_platt_used": parts["platt_used"],
        "final_inner_raw_logloss": round(parts["inner_raw_logloss"], 6),
        "final_inner_platt_logloss": round(parts["inner_platt_logloss"], 6),
        "final_text_family_gate": _round_tree(gate_rep),
        "deployable_stage_decisions": deploy_decisions,
        "ablation": {k: v for k, v in ablation["stages"].items()},
        "v21_reference": V21_REFERENCE,
        "text_family_diagnostic": ablation["text_family_diagnostic"],
        "fold_text_families": {
            sch: [g["promoted"] for g in ablation["gate"][sch]] for sch in ablation["gate"]
        },
        "fold_auc": ablation["fold_metrics"],
        "group_overlap": ablation["group_overlap"],
        "cv_tree_counts": ablation["tree_counts"],
        "cv_blend_weights": ablation["blend_weights"],
        "pooled_calibration_slope": ablation["pooled_calibration_slope"],
        "subgroups": ablation["subgroups"],
    }
    artifact: Dict[str, Any] = {
        "schema_version": v3f.SCHEMA_VERSION,
        "model_type": v3f.MODEL_TYPE,
        "data_source": canonical,
        "is_synthetic": bool(is_synthetic),
        "image_features_trained": bool(image_trained),
        "album_features_trained": bool(album_trained),
        "local_train_images_present": bool(local_train_images_present),
        "vision_distill_enabled": bool(vision_status.get("vision_distill_enabled", False)),
        "deployable_stage": stage,
        "text_families": list(fams),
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
        "gbdt": vt.export_gbdt(parts["gbdt"], X_ref),
        "blend": {"w_linear": parts["w"], "platt_a": round(parts["a"], 10), "platt_b": round(parts["b"], 10)},
        "image_medians": _split_medians(meds, vf.IMAGE_METRIC_KEYS) if image_trained else None,
        "album_medians": _split_medians(meds, v3f.ALBUM_FEATURE_NAMES) if album_trained else None,
        "vision_distill": {
            "status": vd.public_status(dict(vision_status)),
            "student_distilled": stage == "v3_distilled",
            "alpha": vd.DISTILL_ALPHA if stage == "v3_distilled" else None,
            "browser_neural_weights": False,
        },
        "counterfactual_templates": dict(json.loads(json.dumps(vt.COUNTERFACTUAL_TEMPLATES)), rewrites=v3f.REWRITE_TEMPLATES),
        "counterfactual_labels": dict(vt.COUNTERFACTUAL_LABELS, **v3f.REWRITE_LABELS),
        "image_quality_tips": {
            "thresholds": dict(iq.QUALITY_TIP_THRESHOLDS),
            "tips": {k: t for k, t in iq.QUALITY_TIPS},
            "label": "Heuristic photo-quality checks" + ("" if image_trained else " (not used by the adoption model)"),
        },
        "metadata": meta,
    }
    if VISION_COL in artifact["feature_names"]:
        raise mp.LeakageError("The browser artifact must never depend on the vision teacher logit.")
    meta["native_vs_export_max_abs_prob_diff"] = float(
        f"{native_vs_export_max_diff_v3(data, artifact, parts, oof_text):.3e}"
    )
    return artifact


def _round_tree(obj: Any) -> Any:
    if isinstance(obj, float):
        return round(obj, 6)
    if isinstance(obj, dict):
        return {k: _round_tree(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_round_tree(v) for v in obj]
    return obj


def artifact_size_bytes(artifact: Mapping[str, Any]) -> int:
    return len(vt.dump_artifact(artifact).encode("utf-8"))


def write_v3_bundle(artifact: Mapping[str, Any], out_dir: Path) -> Dict[str, Any]:
    """Writes model_weights.json (+ cost summary + file:// mirror) to out_dir; refuses > 250 KB."""
    from src import export_weights as ew

    text = vt.dump_artifact(artifact)
    size = len(text.encode("utf-8"))
    if size > MAX_V3_WEIGHTS_BYTES:
        raise ValueError(f"v3 model_weights.json too large: {size} bytes > {MAX_V3_WEIGHTS_BYTES}")
    if ew.find_path_marker(text) is not None:
        raise ValueError("Path-like string found in v3 artifact; refusing to export.")
    summary = ew.write_v2_web_bundle(artifact, Path(out_dir))
    summary.update(
        {
            "album_features_trained": artifact["album_features_trained"],
            "vision_distill_enabled": artifact["vision_distill_enabled"],
            "deployable_stage": artifact["deployable_stage"],
            "text_families": artifact["text_families"],
        }
    )
    return summary


# --------------------------------------------------------------------------
# Report
# --------------------------------------------------------------------------


def _row(label: str, st: Mapping[str, Any]) -> str:
    cells = []
    for scheme in ("plain", "group"):
        m = st.get(scheme)
        if m is None:
            cells += ["--"] * 4
        else:
            cells += [f"{m['roc_auc']:.4f}", f"{m['macro_f1']:.4f}", f"{m['brier_score']:.4f}", f"{m['calibration_ece']:.4f}"]
    return f"| {label} | " + " | ".join(cells) + " |"


def format_ablation_markdown_v3(ablation: Mapping[str, Any]) -> str:
    lines = [
        "| Stage | PlainCV ROC-AUC | PlainCV Macro-F1 | PlainCV Brier | PlainCV ECE | GroupCV ROC-AUC | GroupCV Macro-F1 | GroupCV Brier | GroupCV ECE |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|",
        _row(V21_REFERENCE["label"] + " — reference, not re-run", V21_REFERENCE),
    ]
    for key in STAGE_ORDER:
        st = ablation["stages"].get(key)
        if not st:
            continue
        if "plain" not in st and "group" not in st:
            why = "no `train_images/` on this machine" if st.get("status") == "not_run_train_images_absent" else "vision distillation disabled"
            lines.append(f"| {st['label']} | not run: {why} | | | | | | | |")
            continue
        lines.append(_row(st["label"], st))
    return "\n".join(lines)


def format_v3_report(artifact: Mapping[str, Any], size_bytes: int, provenance: Sequence[str] = ()) -> str:
    m = artifact["metadata"]
    abl = {"stages": m["ablation"]}
    head = "Official historical Kaggle `train.csv`" if not artifact["is_synthetic"] else "SYNTHETIC fixture data"
    vs = artifact["vision_distill"]["status"]
    lines = [
        "# v3 Cross-Validation Report (auto-generated by `src/v3_train.py`)",
        "",
        f"{head} ({m['n_samples']:,} listings, {m['n_distinct_rescuers']:,} rescuers). Target: `AdoptionSpeed >= 3`. "
        f"Paired 5-fold OOF, seed {m['seed']}: every stage uses the identical outer folds and the identical "
        "fold-local text logits. GroupCV keeps rescuers disjoint (max shared rescuers between train and validation: "
        f"{m['group_overlap'].get('max_shared_rescuers_between_train_and_val')}; also asserted on every inner split).",
        "",
    ]
    lines += [f"- {p}" for p in provenance]
    lines += [
        f"- `local_train_images_present: {str(artifact['local_train_images_present']).lower()}` / "
        f"`image_features_trained: {str(artifact['image_features_trained']).lower()}` / "
        f"`album_features_trained: {str(artifact['album_features_trained']).lower()}` / "
        f"`vision_distill_enabled: {str(artifact['vision_distill_enabled']).lower()}`",
        f"- Vision probe: backbone `{vs.get('backbone')}`, torch {vs.get('torch_available')}, CUDA "
        f"{vs.get('cuda_available')}, local weights {vs.get('weights_found')}; reasons: "
        f"{'; '.join(vs.get('reasons') or ['none'])}",
        f"- Deployable stage chosen by the GroupCV gate: `{artifact['deployable_stage']}`; promoted text families "
        f"(final gate on all rows): {artifact['text_families'] or 'none'}",
        f"- Exported candidate `model_weights.json`: {size_bytes:,} bytes (budget 250,000); GBDT trees "
        f"{artifact['gbdt']['n_trees']} (median of the GroupCV inner choices), depth 3; w_linear "
        f"{artifact['blend']['w_linear']}; Platt used {str(m['final_platt_used']).lower()}; scikit-learn "
        f"{m['sklearn_version']}, numpy {m['numpy_version']}",
        f"- Native sklearn vs exported-JSON max |dp| (500 rows): {m['native_vs_export_max_abs_prob_diff']:.3e}",
        "",
        "## Paired ablation",
        "",
        format_ablation_markdown_v3(abl),
        "",
        "## Nested text-family gate",
        "",
        f"Rule (pre-registered): a family is promoted inside an outer training fold only if, on an inner "
        f"RescuerID-grouped 5-fold CV of the logistic text-stage model, ROC-AUC does not drop, Brier does not rise "
        f"and ECE rises by at most {m['ece_tolerance']}. Several passing families are kept together only if their "
        "union also passes and beats the best single family on Brier.",
        "",
        "| CV | Fold 1 | Fold 2 | Fold 3 | Fold 4 | Fold 5 |",
        "|---|---|---|---|---|---|",
    ]
    for scheme, folds in m["fold_text_families"].items():
        lines.append(f"| {scheme} | " + " | ".join(", ".join(f) or "none" for f in folds) + " |")
    g = m["final_text_family_gate"]
    if "base" in g:
        lines += [
            "",
            "Final gate on all rows (inner GroupCV, logistic text stage):",
            "",
            "| Config | ROC-AUC | Brier | ECE | Passes |",
            "|---|---:|---:|---:|---|",
            f"| base (v2 text stage) | {g['base']['roc_auc']:.4f} | {g['base']['brier_score']:.4f} | {g['base']['calibration_ece']:.4f} | -- |",
        ]
        for fam, met in g["single"].items():
            lines.append(
                f"| + {fam} | {met['roc_auc']:.4f} | {met['brier_score']:.4f} | {met['calibration_ece']:.4f} | "
                f"{'yes' if fam in g['passed'] else 'no'} |"
            )
    diag = m["text_family_diagnostic"]
    lines += [
        "",
        "Diagnostic only (outer folds, logistic text stage; NOT used for any selection). A family whose PlainCV gain "
        "exceeds its GroupCV gain is picking up rescuer-specific template text:",
        "",
        "| Config | PlainCV ROC-AUC | GroupCV ROC-AUC | Plain gain | Group gain | Plain-Group gap of gains |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    b = diag["base"]
    for cfg, met in diag.items():
        if "plain" not in met or "group" not in met:
            continue
        gp = met["plain"]["roc_auc"] - b["plain"]["roc_auc"]
        gg = met["group"]["roc_auc"] - b["group"]["roc_auc"]
        lines.append(
            f"| {cfg} | {met['plain']['roc_auc']:.4f} | {met['group']['roc_auc']:.4f} | {gp:+.4f} | {gg:+.4f} | {gp - gg:+.4f} |"
        )
    lines += ["", "## Per-fold GroupCV ROC-AUC (paired)", "", "| Stage | " + " | ".join(f"Fold {i}" for i in range(1, 6)) + " |", "|---|" + "---:|" * 5]
    for s, aucs in m["fold_auc"].get("group", {}).items():
        lines.append(f"| `{s}` | " + " | ".join(f"{a:.4f}" for a in aucs) + " |")
    lines += ["", "## Deployable-stage gate (outer GroupCV)", ""]
    if m["deployable_stage_decisions"]:
        for d in m["deployable_stage_decisions"]:
            lines.append(f"- `{d['candidate']}` vs `{d['vs']}`: {'promoted' if d['promoted'] else 'rejected'}")
    else:
        lines.append("- Only `v3_text` ran (no photos on this machine), so it is the deployable candidate by default.")
    ps = m["pooled_calibration_slope"]
    lines += [
        "",
        "Pooled OOF calibration slope (1 = ideal): "
        + "; ".join(f"`{s}` plain {v.get('plain')}, group {v.get('group')}" for s, v in ps.items()),
        "",
        "## Running the multi-photo + T4 GPU vision-distillation pass on Kaggle",
        "",
        "1. Open the public notebook, Settings -> Accelerator -> **GPU T4 x1**; keep **Internet off** (nothing is downloaded).",
        "2. Add Input -> the competition data `petfinder-adoption-prediction` (this attaches `train_images/`, which turns on "
        "the cover-photo and `-1..-5.jpg` album stages automatically).",
        "3. Add Input -> a dataset or model that contains a LOCAL torchvision `state_dict` named like "
        "`mobilenet_v3_small*.pth` (default) or `efficientnet_b0*.pth`, together with its license. The notebook searches "
        "every attached input except the competition data. To pick a file explicitly, set `FUR_GOOD_VISION_WEIGHTS` to it; "
        "`FUR_GOOD_VISION_BACKBONE=efficientnet_b0` switches backbones.",
        "4. Save & Run All. The log prints `[V3] ... vision_distill_enabled=True` only when GPU + torch + weights + photos "
        "are all present; otherwise it prints the reasons and finishes the CSV/photo stages "
        "(`FUR_GOOD_VISION_REQUIRE_GPU=0` allows a slow CPU pass).",
        "5. Download `/kaggle/working/web_data/model_weights.json` and `v3_cv_report.md`. Ship the bundle only if its "
        "`deployable_stage` beats the v2.1 bundle on GroupCV ROC-AUC and Brier without raising ECE by more than "
        f"{ECE_TOL}; the browser engine (`web/fur_good_v3.js`) already scores v2 and v3 bundles.",
    ]
    return "\n".join(lines) + "\n"


# --------------------------------------------------------------------------
# End to end
# --------------------------------------------------------------------------


def run_v3(
    records: Sequence[Mapping[str, Any]],
    *,
    is_synthetic: bool,
    images_dir: Optional[Path] = None,
    vision_backbone: str = vd.DEFAULT_BACKBONE,
    vision_weights: Optional[Path] = None,
    vision_search_roots: Sequence[Path] = (),
    vision_require_gpu: bool = False,
    embeddings=None,
    embedding_mask=None,
    families: Optional[Sequence[str]] = None,
    schemes: Sequence[str] = ("plain", "group"),
    max_photos: int = iq.MAX_PHOTOS_PER_PET,
    parallel_schemes: bool = False,
    deploy_stage: Optional[str] = None,
    log: Callable[..., None] = print,
) -> Dict[str, Any]:
    """Multi-photo extraction, optional vision embeddings, paired ablation, final export.

    `embeddings`/`embedding_mask` inject precomputed (or mock) pooled embeddings
    and bypass the torch path (used by offline tests).
    """
    require_ml_stack()
    mp.validate_schema(records, require_target=True)
    album = None
    photo_stats: Dict[str, int] = {}
    if images_dir is not None:
        t0 = time.time()
        album, photo_stats = iq.extract_dataset_album_quality(records, images_dir, max_photos=max_photos)
        log(f"Album photo metrics: {photo_stats} in {time.time() - t0:.1f}s")
        if photo_stats.get("photos_loaded", 0) == 0:
            album = None
    status = vd.probe_vision_stack(
        vision_backbone, vision_weights, images_dir if album is not None else None, vision_search_roots,
        require_gpu=vision_require_gpu,
    )
    if embeddings is not None:
        status = dict(status, vision_distill_enabled=True, reasons=[], embedding_source="injected_mock_or_cached")
    elif status["vision_distill_enabled"]:
        try:
            import torch  # type: ignore

            device = "cuda" if torch.cuda.is_available() else "cpu"
            embed = vd.build_frozen_backbone(status["backbone"], status["_weights_path"], device=device)
            t0 = time.time()
            embeddings, embedding_mask, emb_stats = vd.extract_pet_embeddings(records, images_dir, embed, max_photos=max_photos, log=log)
            status["embedding_stats"] = emb_stats
            status["device"] = device
            log(f"Vision embeddings: {emb_stats} on {device} in {time.time() - t0:.1f}s")
            if embeddings is None:
                status["vision_distill_enabled"] = False
                status["reasons"].append("no photo could be embedded")
        except Exception as exc:  # fail-safe: never crash the CSV/photo pipeline
            status["vision_distill_enabled"] = False
            status["reasons"].append(f"vision backbone failed: {type(exc).__name__}")
            embeddings = embedding_mask = None
    log(f"vision_distill_enabled={status['vision_distill_enabled']} ({'; '.join(status['reasons']) or 'ok'})")
    data = PreparedDataV3(
        records, album, strict_privacy=not is_synthetic,
        embeddings=embeddings if status["vision_distill_enabled"] else None,
        embedding_mask=embedding_mask if status["vision_distill_enabled"] else None,
    )
    if album is not None and not data.album_trained:
        album = None
    if not (data.image_trained and data.album_trained) and status["vision_distill_enabled"]:
        status["vision_distill_enabled"] = False
        status["reasons"].append("multi-photo features unavailable, so no deployable distilled student")
        data.vision_enabled = False
    if parallel_schemes:
        ablation = run_ablation_v3_parallel(data, schemes=schemes, families=families, log=log)
    else:
        ablation = run_ablation_v3(data, schemes=schemes, families=families, log=log)
    artifact = train_final_artifact_v3(
        data,
        is_synthetic=is_synthetic,
        ablation=ablation,
        local_train_images_present=album is not None,
        vision_status=status,
        families=families,
        deploy_stage=deploy_stage,
    )
    size = artifact_size_bytes(artifact)
    log(
        f"Exported v3 artifact: {size:,} bytes; stage={artifact['deployable_stage']}; "
        f"text_families={artifact['text_families']}; image_features_trained={artifact['image_features_trained']}; "
        f"album_features_trained={artifact['album_features_trained']}"
    )
    return {
        "artifact": artifact, "ablation": ablation, "size_bytes": size, "photo_stats": photo_stats,
        "vision_status": vd.public_status(status), "data": data,
    }


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Train + export the v3 AI Fur Good ensemble (offline).")
    parser.add_argument("--data", type=Path, default=None)
    parser.add_argument("--images-dir", type=Path, default=None)
    parser.add_argument("--synthetic", action="store_true")
    parser.add_argument("--n-samples", type=int, default=400)
    parser.add_argument("--vision-backbone", default=vd.DEFAULT_BACKBONE, choices=vd.SUPPORTED_BACKBONES + ("none",))
    parser.add_argument("--vision-weights", type=Path, default=None, help="LOCAL backbone weights file (never downloaded)")
    parser.add_argument("--schemes", default="plain,group")
    parser.add_argument("--parallel-schemes", action="store_true", help="run PlainCV and GroupCV in two processes")
    parser.add_argument("--export-dir", type=Path, default=None, help="write model_weights.json here (never defaults to web/data)")
    parser.add_argument("--report-md", type=Path, default=None)
    parser.add_argument("--ablation-json", type=Path, default=None)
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
        images_dir = iq.find_train_images_dir([(args.data or mp.DEFAULT_RAW_TRAIN_PATH).parent / "train_images"])
    print(f"local_train_images_present={images_dir is not None}")
    out = run_v3(
        records, is_synthetic=is_synth, images_dir=images_dir, vision_backbone=args.vision_backbone,
        vision_weights=args.vision_weights, schemes=tuple(s for s in args.schemes.split(",") if s),
        parallel_schemes=args.parallel_schemes,
    )
    print(format_ablation_markdown_v3(out["ablation"]))
    if args.export_dir is not None:
        print(json.dumps(write_v3_bundle(out["artifact"], args.export_dir), indent=2))
    if args.report_md is not None:
        args.report_md.write_text(format_v3_report(out["artifact"], out["size_bytes"]), encoding="utf-8")
    if args.ablation_json is not None:
        slim = {k: v for k, v in out["ablation"].items() if k != "oof"}
        args.ablation_json.write_text(json.dumps(slim, indent=1, default=str), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
