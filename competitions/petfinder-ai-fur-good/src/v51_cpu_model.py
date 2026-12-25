#!/usr/bin/env python3
"""v5.1 zero-GPU CPU modeling: nested outer-safe calibration (Track A) and an
honest `AdoptionSpeed == 4` dual-target head (Track B).

Additive on top of `src/v5_cpu_model.py` (imported, never modified):

Track A (closes `D1-N1`). v5 fits the student Platt on inner-OOF student
logits produced under the SAME `_inner` split that `te_block` / `fit_teacher`
already used, which compresses those logits and stretches Platt (b ~ 1.2).
v5.1 instead draws an INDEPENDENT calibration split inside every outer
training fold, `StratifiedGroupKFold(5, seed=4242)` on RescuerID. For each
calibration fold c it refits the TE tables, v2 text logits, TF-IDF SVD,
teacher and student on (outer-train minus c) and predicts c, giving
cross-fitted calibration-OOF raw student logits. Three candidates are then
compared on those logits only (outer validation is never touched):

  * identity        (a = 0, b = 1)
  * temperature     (a = 0, b free)
  * platt           (a, b free)

Pre-registered selection rule: each candidate's per-row log-loss is
cross-fitted over the 5 calibration folds (fit on 4, score the 5th). Let
`best` be the lowest mean. Walk the candidates from simplest to most complex
and take the first whose paired per-row loss difference to `best` has a mean
<= 1 standard error (sd / sqrt(n)). The chosen form is refit on the pooled
calibration-OOF logits. Student trees are unchanged from v5, so AUC within a
fold is invariant (monotone map, b > 0).

Track B. A second distilled head per mode predicts
`P(AdoptionSpeed == 4)` (100+ days or never adopted). It shares every
feature table with the `>= 3` head (TE priors, vocab / text logit, mtext,
shelter aggregates — all fit on the `>= 3` target exactly as in v5), the
same RescuerID outer / inner folds, seed 42 and the same teacher-logit
distillation; only the teacher / student label changes. Two variants:
`with shelter-volume aggregates` (batch, includes `sh_count_log`, the
counterpart of PawBridge's `rescuer_count`) and `without` (listing-only).
The `== 4` students use `S4_STUDENT_PARAMS` (72 trees, depth 3) so the
four-head bundle stays under 250 KB.

Usage:
  python -B -W error src/v51_cpu_model.py --data <train.csv> --out-json <path> [--workers 8]
  python -B -W error src/v51_cpu_model.py --synthetic --n-samples 400 --out-json <path>
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

_COMP_DIR = Path(__file__).resolve().parent.parent
if str(_COMP_DIR) not in sys.path:
    sys.path.insert(0, str(_COMP_DIR))

from src import v5_cpu_model as v5  # noqa: E402  (pins OpenMP/BLAS threads before numpy)
from src import model_pipeline as mp  # noqa: E402
from src import v2_train as v2  # noqa: E402

import argparse  # noqa: E402
import hashlib  # noqa: E402
import json  # noqa: E402
import math  # noqa: E402
import time  # noqa: E402
from types import SimpleNamespace  # noqa: E402
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple  # noqa: E402

import numpy as np  # noqa: E402
from sklearn.ensemble import GradientBoostingRegressor  # noqa: E402
from sklearn.linear_model import LogisticRegression  # noqa: E402

SEED = v5.SEED
CAL_SEED = 4242
CAL_FOLDS = 5
SELANGOR_STATE = "41326"
S4_STUDENT_PARAMS = dict(v5.STUDENT_PARAMS, n_estimators=72, learning_rate=0.18)
BUNDLE_SCHEMA = "fur_good_v51_edge_dual_target_student"
BUNDLE_BUDGET_BYTES = 320_000
BUNDLE_TARGET_BYTES = 250_000
CANDIDATES = ("identity", "temperature", "platt")  # simplest first
# Calibration shipped on the `>= 3` heads. Track A is ADOPTED only if all its
# pre-registered gates pass. In the sealed real-data run (dev report, Item 363)
# the nested rule chose `identity` on every fold but FAILED the slope and ECE
# gates (fold-level slope heterogeneity 0.84-1.57), so the `>= 3` heads keep
# v5's inner-OOF Platt verbatim (byte-identical to the sealed v5 models).
# `nested` reproduces the gate-failed variant for audit.
GE3_CALIBRATION_MODES = ("v5_inner_platt", "nested")
GE3_CALIBRATION = "v5_inner_platt"

# Pre-registered Track A gates (spec §3 Track A).
GATE_SLOPE_MEDIAN = (0.92, 1.08)
GATE_SLOPE_MIN = 0.85
GATE_ECE_MAX = 0.010
GATE_BRIER_V5 = 0.2186
GATE_BRIER_SLACK = 0.0005
GATE_AUC_TOL = 1e-12
GATE_PARITY_MAX_DZ = 1e-4
PAWBRIDGE_EQ4_AUC = 0.773

TARGETS = {"ge3": "AdoptionSpeed >= 3 (waits more than a month)",
           "eq4": "AdoptionSpeed == 4 (100+ days or never adopted)"}
TEACHERS = {"batch": "v5_teacher", "listing": "v5_t_listing_only"}
# head name -> (target, teacher kind, student blocks, student params, mode)
HEADS: Tuple[Tuple[str, str, str, Tuple[str, ...], Dict[str, Any], str], ...] = (
    ("v51_student", "ge3", "batch", v5.STUDENT_BATCH_BLOCKS, v5.STUDENT_PARAMS, "batch_csv_triage"),
    ("v51_student_listing_only", "ge3", "listing", v5.STUDENT_LISTING_BLOCKS, v5.STUDENT_PARAMS, "single_listing"),
    ("v51_s4_student", "eq4", "batch", v5.STUDENT_BATCH_BLOCKS, S4_STUDENT_PARAMS, "batch_csv_triage"),
    ("v51_s4_student_listing_only", "eq4", "listing", v5.STUDENT_LISTING_BLOCKS, S4_STUDENT_PARAMS, "single_listing"),
)
HEAD_NAMES = tuple(h[0] for h in HEADS)
V5_EQUIV = {"v51_student": "v5_student", "v51_student_listing_only": "v5_student_listing_only"}


# ---------------------------------------------------------------- data
def eq4_labels(records: Sequence[Mapping[str, Any]]) -> np.ndarray:
    out = []
    for r in records:
        s = float(r[mp.TARGET_COLUMN])
        if s not in mp.VALID_ADOPTION_SPEEDS:
            raise mp.SchemaValidationError(f"invalid AdoptionSpeed {s!r}")
        out.append(int(s == 4))
    return np.asarray(out, dtype=np.int64)


def target_view(data: v5.V5Data, y_all: np.ndarray) -> SimpleNamespace:
    """A `V5Data` look-alike whose `y` is swapped; `labels`/`groups` (hence every
    outer / inner split) stay the v5 `>= 3` ones, so folds are shared exactly."""
    return SimpleNamespace(y=y_all, labels=data.labels, groups=data.groups)


def cal_splits(data: v5.V5Data, tr: Sequence[int]) -> List[Tuple[List[int], List[int]]]:
    """Independent RescuerID-grouped calibration split of an outer training fold."""
    tr = list(tr)
    sub_l = [data.labels[i] for i in tr]
    sub_g = [data.groups[i] for i in tr]
    local = mp.stratified_group_kfold_indices(sub_l, sub_g, n_splits=CAL_FOLDS, seed=CAL_SEED)
    out = [([tr[i] for i in a], [tr[i] for i in b]) for a, b in local]
    for a, b in out:
        v2.assert_zero_group_overlap(a, b, data.groups)
    return out


# ---------------------------------------------------------------- fitting
def fit_gbr(X: np.ndarray, soft_z: np.ndarray, params: Mapping[str, Any]) -> GradientBoostingRegressor:
    with v5._single_thread():
        return GradientBoostingRegressor(**params).fit(np.asarray(X, dtype=np.float64), np.asarray(soft_z, dtype=np.float64))


def fit_heads(data: v5.V5Data, y4: np.ndarray, tr: Sequence[int], va: Sequence[int],
              with_v5_platt: bool = False) -> Dict[str, Any]:
    """Fit the 4 teachers + 4 students on `tr` and return RAW student logits on `va`."""
    tr, va = list(tr), list(va)
    v2.assert_zero_group_overlap(tr, va, data.groups)
    with v5._single_thread():
        text_tr, text_va, _ = v2.text_logits_for_fold(data.base, tr, va, "group")
    blocks, _ = v5.build_blocks(data, tr, va, text_tr, text_va, log=lambda m: None)
    views = {"ge3": data, "eq4": target_view(data, y4)}
    fams = dict(v5.VARIANTS)
    teachers: Dict[Tuple[str, str], Dict[str, Any]] = {}
    teacher_z_va: Dict[str, np.ndarray] = {}
    for tgt, view in views.items():
        for kind, tname in TEACHERS.items():
            parts = v5.fit_teacher(view, tr, v5._stack(blocks, fams[tname], 0))
            teachers[(tgt, kind)] = parts
            teacher_z_va[f"{tgt}_{kind}"] = v5.teacher_z(parts, v5._stack(blocks, fams[tname], 1))
    raw: Dict[str, np.ndarray] = {}
    v5_platt: Dict[str, Tuple[float, float]] = {}
    pos = {g: k for k, g in enumerate(tr)}
    for name, tgt, kind, sfams, params, _mode in HEADS:
        Xtr, Xva = v5._stack(blocks, sfams, 0), v5._stack(blocks, sfams, 1)
        soft = teachers[(tgt, kind)]["oof_z"]
        if with_v5_platt and tgt == "ge3":
            local_inner = [([pos[i] for i in a], [pos[i] for i in b]) for a, b in v5._inner(data, tr)]
            sp = v5.fit_student(Xtr, soft, data.y[np.asarray(tr)], inner_folds=local_inner)
            gbr = sp["gbr"]
            v5_platt[name] = (sp["a"], sp["b"])
        else:
            gbr = fit_gbr(Xtr, soft, params)
        raw[name] = gbr.predict(Xva)
    return {"raw": raw, "teacher_z": teacher_z_va, "v5_platt": v5_platt}


# ---------------------------------------------------------------- calibration selection
def _row_loss(y: np.ndarray, z: np.ndarray) -> np.ndarray:
    p = np.clip(1.0 / (1.0 + np.exp(-np.clip(z, -40, 40))), 1e-7, 1 - 1e-7)
    return -(y * np.log(p) + (1 - y) * np.log(1 - p))


def fit_candidate(kind: str, z: np.ndarray, y: np.ndarray) -> Tuple[float, float]:
    z = np.asarray(z, dtype=np.float64)
    y = np.asarray(y, dtype=np.int64)
    if kind == "identity" or len(set(y.tolist())) < 2:
        return 0.0, 1.0
    if kind == "temperature":
        clf = LogisticRegression(C=1e6, solver="lbfgs", max_iter=1000, fit_intercept=False)
        clf.fit(z.reshape(-1, 1), y)
        return 0.0, float(clf.coef_[0][0])
    if kind == "platt":
        return v2._fit_platt(z, y)
    raise ValueError(kind)


def select_calibration(z: np.ndarray, y: np.ndarray, fold_id: np.ndarray) -> Dict[str, Any]:
    """Cross-fitted candidate losses + paired 1-SE rule (simplest first). Uses calibration-OOF only."""
    z = np.asarray(z, dtype=np.float64)
    y = np.asarray(y, dtype=np.int64)
    fold_id = np.asarray(fold_id)
    assert np.all(fold_id >= 0)
    losses: Dict[str, np.ndarray] = {}
    for kind in CANDIDATES:
        zc = np.zeros_like(z)
        for k in np.unique(fold_id):
            m = fold_id == k
            a, b = fit_candidate(kind, z[~m], y[~m])
            zc[m] = a + b * z[m]
        losses[kind] = _row_loss(y, zc)
    means = {k: float(np.mean(v)) for k, v in losses.items()}
    best = min(CANDIDATES, key=lambda k: (means[k], CANDIDATES.index(k)))
    n = len(y)
    table = {}
    chosen = None
    for kind in CANDIDATES:
        d = losses[kind] - losses[best]
        se = float(np.std(d, ddof=1) / math.sqrt(n)) if n > 1 else 0.0
        ok = bool(float(np.mean(d)) <= se)
        table[kind] = {"cv_logloss": round(means[kind], 8), "delta_vs_best": round(float(np.mean(d)), 8),
                       "se_delta": round(se, 8), "within_1se": ok}
        if chosen is None and ok:
            chosen = kind
    a, b = fit_candidate(chosen, z, y)
    return {"chosen": chosen, "best_raw": best, "a": float(a), "b": float(b), "candidates": table,
            "n_cal_rows": int(n)}


# ---------------------------------------------------------------- metrics
def ece10(y, p) -> float:
    """Unrounded 10-bin ECE with the exact binning of `mp.compute_binary_metrics`."""
    y = np.asarray(y, dtype=np.float64)
    p = np.asarray(p, dtype=np.float64)
    idx = np.minimum((p * 10).astype(np.int64), 9)
    idx = np.where(p >= 1.0, 9, idx)
    tot = 0.0
    for b in range(10):
        m = idx == b
        if np.any(m):
            tot += m.sum() / len(p) * abs(float(p[m].mean()) - float(y[m].mean()))
    return float(tot)


def reliability_bins(y, p) -> List[Dict[str, Any]]:
    y = np.asarray(y, dtype=np.float64)
    p = np.asarray(p, dtype=np.float64)
    idx = np.minimum((p * 10).astype(np.int64), 9)
    out = []
    for b in range(10):
        m = idx == b
        if np.any(m):
            out.append({"bin": f"[{b / 10:.1f},{(b + 1) / 10:.1f})", "n": int(m.sum()),
                        "mean_p": round(float(p[m].mean()), 4), "rate": round(float(y[m].mean()), 4)})
    return out


def top_lift(y, p, frac: float = 0.2) -> float:
    y = np.asarray(y, dtype=np.float64)
    order = np.argsort(-np.asarray(p, dtype=np.float64), kind="mergesort")
    k = int(math.ceil(frac * len(y)))
    return float(y[order[:k]].mean() / y.mean())


def auc(y, p) -> float:
    from sklearn.metrics import roc_auc_score
    return float(roc_auc_score(np.asarray(y), np.asarray(p)))


def brier(y, p) -> float:
    return float(np.mean((np.asarray(p, dtype=np.float64) - np.asarray(y, dtype=np.float64)) ** 2))


def rescuer_bootstrap_auc(y, p, groups: Sequence[str], n_boot: int = 1000, seed: int = SEED) -> List[float]:
    rng = np.random.default_rng(seed)
    ug = sorted(set(groups))
    gidx: Dict[str, List[int]] = {}
    for i, g in enumerate(groups):
        gidx.setdefault(g, []).append(i)
    y = np.asarray(y)
    p = np.asarray(p)
    vals = []
    for _ in range(n_boot):
        b = np.concatenate([gidx[ug[j]] for j in rng.integers(0, len(ug), len(ug))])
        vals.append(auc(y[b], p[b]))
    return [round(float(np.percentile(vals, 2.5)), 4), round(float(np.percentile(vals, 97.5)), 4)]


def metric_block(y, p, groups=None, n_boot: int = 0) -> Dict[str, Any]:
    out = {"n": int(len(y)), "pos_rate": round(float(np.mean(y)), 4), "roc_auc": round(auc(y, p), 4),
           "roc_auc_raw": auc(y, p), "brier": round(brier(y, p), 4), "brier_raw": brier(y, p),
           "ece10": round(ece10(y, p), 4), "ece10_raw": ece10(y, p),
           "top20_lift": round(top_lift(y, p), 3), "calibration_slope": round(v2.calibration_slope(y, p), 4)}
    if n_boot and groups is not None:
        out["rescuer_bootstrap_ci95"] = rescuer_bootstrap_auc(y, p, groups, n_boot=n_boot)
    return out


# ---------------------------------------------------------------- jobs (process pool)
_W: Dict[str, Any] = {}


def _init(records, strict_privacy):
    for var in v5.THREAD_ENV_VARS:
        os.environ[var] = "1"
    if v5._threadpoolctl is not None:
        v5._threadpoolctl.threadpool_limits(limits=1)
    _W["data"] = v5.V5Data(records, strict_privacy=strict_privacy)
    _W["y4"] = eq4_labels(_W["data"].records)


def _job(args):
    key, tr, va, with_v5 = args
    t0 = time.time()
    if key == ("FINAL",):
        res = final_heads(_W["data"], _W["y4"])
    else:
        res = fit_heads(_W["data"], _W["y4"], tr, va, with_v5_platt=with_v5)
    print(f"  job {key} done in {time.time() - t0:.0f}s", flush=True)
    return key, res


def _run_jobs(jobs, data, y4, workers, records, strict_privacy):
    if workers > 1:
        import multiprocessing as mpc
        ctx = mpc.get_context("spawn")
        with ctx.Pool(min(workers, len(jobs)), initializer=_init, initargs=(records, strict_privacy)) as pool:
            return dict(pool.map(_job, jobs, chunksize=1))
    _W["data"], _W["y4"] = data, y4
    return dict(_job(j) for j in jobs)


def plan_splits(data: v5.V5Data, include_loso: bool = True) -> Dict[str, Tuple[List[int], List[int]]]:
    splits: Dict[str, Tuple[List[int], List[int]]] = {}
    for f, (tr, va) in enumerate(v2.outer_splits(data.labels, data.groups, "group")):
        splits[f"outer{f + 1}"] = (list(tr), list(va))
    if include_loso:
        va = [i for i, r in enumerate(data.records) if mp._trim_text(r.get("State")) == SELANGOR_STATE]
        sel_g = {data.groups[i] for i in va}
        tr = [i for i, r in enumerate(data.records)
              if mp._trim_text(r.get("State")) != SELANGOR_STATE and data.groups[i] not in sel_g]
        if va and tr:
            splits["loso_selangor"] = (tr, va)
    return splits


def run_all(data: v5.V5Data, records, strict_privacy: bool, workers: int = 1, include_final: bool = True,
            include_loso: bool = True, include_cv: bool = True, log=print) -> Dict[str, Any]:
    y4 = eq4_labels(data.records)
    splits = plan_splits(data, include_loso) if include_cv else {}
    cal_plan: Dict[str, List[Tuple[List[int], List[int]]]] = {s: cal_splits(data, tr) for s, (tr, _) in splits.items()}
    all_idx = list(range(len(data.records)))
    if include_final:
        cal_plan["final"] = cal_splits(data, all_idx)
    jobs = []
    if include_final:
        jobs.append((("FINAL",), None, None, False))
    for s, (tr, va) in splits.items():
        jobs.append(((s, "fit"), tr, va, s.startswith("outer")))
    for s, cs in cal_plan.items():
        for c, (a, b) in enumerate(cs):
            jobs.append(((s, f"cal{c + 1}"), a, b, False))
    log(f"{len(jobs)} jobs on {workers} workers")
    res = _run_jobs(jobs, data, y4, workers, records, strict_privacy)
    ys = {"ge3": data.y, "eq4": y4}
    calib: Dict[str, Dict[str, Any]] = {}
    for s, cs in cal_plan.items():
        tr = splits[s][0] if s != "final" else all_idx
        pos = {g: k for k, g in enumerate(tr)}
        calib[s] = {}
        for name, tgt, *_ in HEADS:
            z = np.full(len(tr), np.nan)
            fid = np.full(len(tr), -1)
            for c, (_a, b) in enumerate(cs):
                rows = [pos[i] for i in b]
                z[rows] = res[(s, f"cal{c + 1}")]["raw"][name]
                fid[rows] = c
            assert np.all(np.isfinite(z)) and np.all(fid >= 0)
            calib[s][name] = select_calibration(z, ys[tgt][np.asarray(tr)], fid)
    return {"splits": splits, "cal_plan": cal_plan, "jobs": res, "calibration": calib, "y4": y4}


# ---------------------------------------------------------------- final (all rows) heads + bundle
def final_heads(data: v5.V5Data, y4: np.ndarray) -> Dict[str, Any]:
    """All-row teachers + students (raw trees) mirroring `v5.final_student_artifact`."""
    idx = list(range(len(data.records)))
    inner = v5._inner(data, idx)
    with v5._single_thread():
        oof_text = np.zeros(len(idx))
        for tr, va in inner:
            m = data.base.text_model().fit([data.base.docs[i] for i in tr], [data.labels[i] for i in tr],
                                           [data.groups[i] for i in tr])
            oof_text[va] = m.decision_function([data.base.docs[i] for i in va])
        text_model = data.base.text_model().fit(data.base.docs, data.labels, data.groups)
        full_text_logits = text_model.decision_function(data.base.docs)
    Xv2 = data.base.matrix(data.v2_names, idx, oof_text)
    Xv2_eval = data.base.matrix(data.v2_names, idx, full_text_logits)
    te_x, te_eval, tables = v5.te_block(data, idx, idx)
    sv, _ = v5.svd_block(data, idx, idx[:1])
    sh = v5.shelter_features(data.records, data.groups, idx)
    blocks = {"v2": (Xv2, Xv2_eval), "te": (te_x, te_eval), "mtext": (data.mtext, data.mtext),
              "svd": (sv, None), "shelter": (sh, sh)}
    fams = dict(v5.VARIANTS)
    views = {"ge3": data, "eq4": target_view(data, y4)}
    teachers = {}
    for tgt, view in views.items():
        for kind, tname in TEACHERS.items():
            teachers[(tgt, kind)] = v5.fit_teacher(view, idx, v5._stack(blocks, fams[tname], 0))
    eval_n = min(3000, len(idx))
    heads = {}
    for name, tgt, kind, sfams, params, mode in HEADS:
        Xs = v5._stack(blocks, sfams, 0)
        v5_platt = None
        if tgt == "ge3":
            sp = v5.fit_student(Xs, teachers[(tgt, kind)]["oof_z"], data.y, inner_folds=inner)
            gbr, v5_platt = sp["gbr"], (sp["a"], sp["b"])
        else:
            gbr = fit_gbr(Xs, teachers[(tgt, kind)]["oof_z"], params)
        heads[name] = {
            "v5_platt": v5_platt,
            "gbr": gbr, "names": v5.block_feature_names(data, sfams), "mode": mode, "target": tgt,
            "native_tree_raw": gbr.predict(Xs[:500]), "X500": Xs[:500],
            "native_eval_raw": gbr.predict(v5._stack(blocks, sfams, 1)[:eval_n]),
            "teacher_n_iter": teachers[(tgt, kind)]["n_iter"], "teacher_w_lr": teachers[(tgt, kind)]["w"],
        }
    return {"heads": heads, "te_tables": tables, "text_art": text_model.to_artifact(), "eval_n": eval_n,
            "eval_shelter": sh[:eval_n]}


def build_bundle(final: Mapping[str, Any], calib: Mapping[str, Mapping[str, Any]],
                 ge3_calibration: str = GE3_CALIBRATION) -> Dict[str, Any]:
    if ge3_calibration not in GE3_CALIBRATION_MODES:
        raise ValueError(ge3_calibration)
    models, labels = {}, {}
    for name, tgt, *_ in HEADS:
        h = final["heads"][name]
        if tgt == "ge3" and ge3_calibration == "v5_inner_platt":
            a, b = h["v5_platt"]
            labels[name] = "v5_inner_oof_platt"
        else:
            a, b = calib[name]["a"], calib[name]["b"]
            labels[name] = "nested_" + calib[name]["chosen"]
        models[name] = v5.export_student({"gbr": h["gbr"], "a": a, "b": b}, h["names"])
    return {
        "schema": BUNDLE_SCHEMA,
        "models": models,
        "targets": {name: TARGETS[tgt] for name, tgt, *_ in HEADS},
        "calibration": labels,
        "te_tables": final["te_tables"],
        "text_model": final["text_art"],
    }


def bundle_checks(bundle_js: str, final: Mapping[str, Any], data: v5.V5Data) -> Dict[str, Any]:
    bundle = json.loads(bundle_js)
    out = {}
    eval_n = final["eval_n"]
    for name, _tgt, _k, _f, _p, mode in HEADS:
        h = final["heads"][name]
        m = bundle["models"][name]
        a, b = m["platt"]
        native_tree = a + b * h["native_tree_raw"]
        exp_tree = np.asarray([v5.exported_student_z(m, x) for x in h["X500"]])
        art = {"model": m, "te_tables": bundle["te_tables"], "text_model": bundle["text_model"]}
        z_e2e = v5.score_exported_artifact(art, data.records[:eval_n],
                                           shelter_matrix=final["eval_shelter"] if mode == "batch_csv_triage" else None)
        out[name] = {
            "n_trees": len(m["trees"]), "max_depth": 3, "n_features": len(m["features"]),
            "trees_bytes": len(json.dumps(m, separators=(",", ":"), sort_keys=True).encode()),
            "platt": m["platt"], "calibration": bundle["calibration"][name],
            "native_vs_export_max_abs_dz": float(np.max(np.abs(native_tree - exp_tree))),
            "e2e_parity": v5._e2e_parity_summary(a + b * h["native_eval_raw"], z_e2e),
            "teacher_n_iter": h["teacher_n_iter"], "teacher_w_lr": h["teacher_w_lr"],
        }
    return out


def bundle_json(bundle: Mapping[str, Any]) -> str:
    return json.dumps(bundle, separators=(",", ":"), sort_keys=True)


def final_bundle(data: v5.V5Data, records, strict_privacy: bool, workers: int = 1, log=print,
                 ge3_calibration: str = GE3_CALIBRATION) -> Dict[str, Any]:
    """Deployable bundle only: all-row heads + all-row nested calibration (6 jobs, no CV)."""
    run = run_all(data, records, strict_privacy, workers=workers, include_cv=False, log=log)
    final = run["jobs"][("FINAL",)]
    calib = run["calibration"]["final"]
    js = bundle_json(build_bundle(final, calib, ge3_calibration))
    return {"bundle_json": js, "final": final, "calibration": calib}


# ---------------------------------------------------------------- report
def summarize(data: v5.V5Data, run: Mapping[str, Any], n_boot: int = 1000) -> Dict[str, Any]:
    y4 = run["y4"]
    ys = {"ge3": data.y, "eq4": y4}
    n = len(data.records)
    outer = [s for s in run["splits"] if s.startswith("outer")]
    oof = {name: {k: np.full(n, np.nan) for k in ("raw", "cal", "v5", "teacher")} for name in HEAD_NAMES}
    per_fold: Dict[str, List[Dict[str, Any]]] = {name: [] for name in HEAD_NAMES}
    for s in outer:
        tr, va = run["splits"][s]
        va_a = np.asarray(va)
        job = run["jobs"][(s, "fit")]
        for name, tgt, kind, *_ in HEADS:
            y_va = ys[tgt][va_a]
            raw = job["raw"][name]
            c = run["calibration"][s][name]
            zc = c["a"] + c["b"] * raw
            oof[name]["raw"][va_a] = v5._sig(raw)
            oof[name]["cal"][va_a] = v5._sig(zc)
            oof[name]["teacher"][va_a] = v5._sig(job["teacher_z"][f"{tgt}_{kind}"])
            row = {"fold": s, "chosen": c["chosen"], "a": round(c["a"], 6), "b": round(c["b"], 6),
                   "candidates": c["candidates"],
                   "auc_raw": auc(y_va, raw), "auc_cal": auc(y_va, zc),
                   "slope_raw": round(v2.calibration_slope(y_va, v5._sig(raw)), 4),
                   "slope_cal": round(v2.calibration_slope(y_va, v5._sig(zc)), 4)}
            if name in job["v5_platt"]:
                a5, b5 = job["v5_platt"][name]
                z5 = a5 + b5 * raw
                oof[name]["v5"][va_a] = v5._sig(z5)
                row.update({"v5_platt": [round(a5, 6), round(b5, 6)], "auc_v5": auc(y_va, z5),
                            "slope_v5": round(v2.calibration_slope(y_va, v5._sig(z5)), 4)})
            row["auc_monotone_abs_diff"] = abs(row["auc_cal"] - row["auc_raw"])
            per_fold[name].append(row)
    heads_out: Dict[str, Any] = {}
    for name, tgt, kind, *_ in HEADS:
        y = ys[tgt]
        h: Dict[str, Any] = {"target": TARGETS[tgt], "teacher": TEACHERS[kind], "per_fold": per_fold[name]}
        for k in ("raw", "cal", "v5", "teacher"):
            if np.all(np.isfinite(oof[name][k])):
                h[f"oof_{k}"] = metric_block(y, oof[name][k], data.groups,
                                             n_boot=n_boot if (tgt == "eq4" and k == "cal") else 0)
        h["reliability_cal"] = reliability_bins(y, oof[name]["cal"])
        h["per_fold_auc_cal"] = [round(r["auc_cal"], 4) for r in per_fold[name]]
        h["slopes_cal"] = [r["slope_cal"] for r in per_fold[name]]
        heads_out[name] = h
    loso = None
    if "loso_selangor" in run["splits"]:
        tr, va = run["splits"]["loso_selangor"]
        va_a = np.asarray(va)
        job = run["jobs"][("loso_selangor", "fit")]
        loso = {"train_rows": len(tr), "test_rows": len(va),
                "train_rescuers": len({data.groups[i] for i in tr}), "test_rescuers": len({data.groups[i] for i in va}),
                "shared_rescuers": len({data.groups[i] for i in tr} & {data.groups[i] for i in va}),
                "note": "train = non-Selangor rows whose rescuer never lists in Selangor; test = all Selangor rows",
                "heads": {}}
        for name, tgt, *_ in HEADS:
            c = run["calibration"]["loso_selangor"][name]
            p = v5._sig(c["a"] + c["b"] * job["raw"][name])
            loso["heads"][name] = dict(metric_block(ys[tgt][va_a], p), chosen=c["chosen"])
    return {"heads": heads_out, "loso_selangor": loso}


def gates(summary: Mapping[str, Any], parity: Optional[Mapping[str, Any]] = None) -> Dict[str, Any]:
    out = {}
    for name in ("v51_student", "v51_student_listing_only"):
        h = summary["heads"][name]
        slopes = h["slopes_cal"]
        med = float(np.median(slopes))
        brier_ref = GATE_BRIER_V5 if name == "v51_student" else h["oof_v5"]["brier_raw"]
        g = {
            "slope_median": round(med, 4), "slope_min": round(min(slopes), 4),
            "slope_pass": bool(GATE_SLOPE_MEDIAN[0] <= med <= GATE_SLOPE_MEDIAN[1] and min(slopes) >= GATE_SLOPE_MIN),
            "ece10": h["oof_cal"]["ece10_raw"], "ece_pass": bool(h["oof_cal"]["ece10_raw"] <= GATE_ECE_MAX),
            "ece10_v5_same_run": h["oof_v5"]["ece10_raw"],
            "brier": h["oof_cal"]["brier_raw"], "brier_ref": brier_ref,
            "brier_pass": bool(h["oof_cal"]["brier_raw"] <= brier_ref + GATE_BRIER_SLACK),
            "per_fold_auc_max_abs_diff_vs_raw": max(r["auc_monotone_abs_diff"] for r in h["per_fold"]),
            "per_fold_auc_max_abs_diff_vs_v5": max(abs(r["auc_cal"] - r["auc_v5"]) for r in h["per_fold"]),
            "pooled_auc": h["oof_cal"]["roc_auc_raw"], "pooled_auc_v5_same_run": h["oof_v5"]["roc_auc_raw"],
            "pooled_auc_delta_vs_v5": h["oof_cal"]["roc_auc_raw"] - h["oof_v5"]["roc_auc_raw"],
        }
        g["auc_pass"] = bool(g["per_fold_auc_max_abs_diff_vs_raw"] <= GATE_AUC_TOL
                             and g["per_fold_auc_max_abs_diff_vs_v5"] <= GATE_AUC_TOL
                             and round(g["pooled_auc"], 4) == round(g["pooled_auc_v5_same_run"], 4))
        if parity is not None and name in parity:
            g["js_parity_max_dz"] = parity[name]
            g["parity_pass"] = bool(parity[name] <= GATE_PARITY_MAX_DZ)
        out[name] = g
    return out


def main(argv: Optional[Sequence[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="v5.1 nested calibration + AdoptionSpeed==4 dual head (0 GPU).")
    ap.add_argument("--data", type=Path, default=None)
    ap.add_argument("--synthetic", action="store_true")
    ap.add_argument("--n-samples", type=int, default=400)
    ap.add_argument("--out-json", type=Path, required=True)
    ap.add_argument("--out-bundle", type=Path, default=None)
    ap.add_argument("--workers", type=int, default=1)
    ap.add_argument("--n-boot", type=int, default=1000)
    args = ap.parse_args(argv)
    if args.synthetic:
        records, synth = mp.generate_synthetic_dataset(n_samples=args.n_samples, seed=SEED), True
    else:
        records, synth = mp.load_csv_dataset(args.data or mp.DEFAULT_RAW_TRAIN_PATH), False
    mp.validate_schema(records, require_target=True)
    t0 = time.time()
    data = v5.V5Data(records, strict_privacy=not synth)
    run = run_all(data, records, strict_privacy=not synth, workers=args.workers, include_loso=not synth)
    summ = summarize(data, run, n_boot=args.n_boot)
    final = run["jobs"][("FINAL",)]
    bundle = build_bundle(final, run["calibration"]["final"])
    js = bundle_json(bundle)
    blob = js.encode("utf-8")
    checks = bundle_checks(js, final, data)
    nested_blob = bundle_json(build_bundle(final, run["calibration"]["final"], "nested")).encode("utf-8")
    res = {
        "synthetic": synth, "n_rows": len(records), "n_rescuers": len(set(data.groups)),
        "thread_config": v5.thread_config(), "cal_seed": CAL_SEED, "cal_folds": CAL_FOLDS,
        "s4_student_params": S4_STUDENT_PARAMS, "summary": summ, "gates": gates(summ),
        "final_calibration": run["calibration"]["final"],
        "bundle": {"schema": BUNDLE_SCHEMA, "bytes": len(blob), "sha256": hashlib.sha256(blob).hexdigest(),
                   "under_320kb": len(blob) <= BUNDLE_BUDGET_BYTES, "under_250kb": len(blob) < BUNDLE_TARGET_BYTES,
                   "ge3_calibration": GE3_CALIBRATION, "heads": checks, "serving_cost": v5.serving_cost(len(blob)),
                   "nested_variant_not_shipped": {"bytes": len(nested_blob),
                                                  "sha256": hashlib.sha256(nested_blob).hexdigest()}},
        "elapsed_s": round(time.time() - t0, 1),
    }
    args.out_json.write_text(json.dumps(res, indent=2, sort_keys=True), encoding="utf-8")
    if args.out_bundle is not None:
        args.out_bundle.write_bytes(blob)
    for name in HEAD_NAMES:
        st = summ["heads"][name]["oof_cal"]
        print(f"{name:30s} AUC={st['roc_auc']:.4f} Brier={st['brier']:.4f} ECE={st['ece10']:.4f} "
              f"lift20={st['top20_lift']:.3f}")
    print(f"bundle {len(blob)} B sha256={res['bundle']['sha256']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
