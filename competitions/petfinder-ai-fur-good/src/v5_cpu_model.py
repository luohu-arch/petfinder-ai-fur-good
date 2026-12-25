#!/usr/bin/env python3
"""v5 zero-GPU CPU modeling: in-fold priors, multilingual text, shelter volume,
HistGradientBoosting + logistic teacher, and a distilled edge student.

Every number comes from the SAME RescuerID-disjoint StratifiedGroupKFold outer
folds (seed 42) used by v2/v3/v4, so the v2 `full` CSV-only stage re-run here
is a strictly paired baseline. Every fitted object (target encodings, TF-IDF
vocabularies, SVD, text logits, models, blend weights, Platt calibration) is
fit on the outer training fold only; training rows of a stacked/encoded
column are produced by inner RescuerID-grouped out-of-fold passes. The zero
RescuerID overlap is asserted on every outer and every inner split.

Feature families (all label-free unless marked TE = in-fold target encoding):
  * v2 dense: v1 tabular + v2 interactions + EN/MS/ZH care cues + v2 text logit
  * te:       smoothed in-fold priors (breed, breed pair, mixed-breed, state,
              color, age x size, type x breed, state x type, fee tier)
  * mtext:    multilingual script / lexicon / quality / urgency / contact cues
  * svd:      fold-local word + char_wb TF-IDF -> TruncatedSVD (teacher only)
  * shelter:  label-free shelter (RescuerID) volume & portfolio aggregates,
              computed separately inside the training and the validation fold
              (identical by construction because rescuers never straddle folds);
              in the browser this is a "how many pets does your shelter list?"
              form field, no identifier is ever exported.
  * images:   no local `train_images/` -> PhotoAmt/VideoAmt only (documented
              graceful fallback; image proxies need the owner's local images).

The RescuerID target encoding the plan asked about is a provable no-op under
GroupCV: every validation rescuer is unseen, so it always falls back to the
state x type prior, which `te` already contains. It is therefore not added.

Usage:
  python -B src/v5_cpu_model.py --data <train.csv> --out-json <path> [--report-md <path>]
  python -B src/v5_cpu_model.py --synthetic --n-samples 600 --out-json <path>
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
import sys
import time
import warnings
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

_COMP_DIR = Path(__file__).resolve().parent.parent
if str(_COMP_DIR) not in sys.path:
    sys.path.insert(0, str(_COMP_DIR))

from src import model_pipeline as mp  # noqa: E402
from src import v2_features as vf  # noqa: E402
from src import v2_train as v2  # noqa: E402

import numpy as np  # noqa: E402
from sklearn.decomposition import TruncatedSVD  # noqa: E402
from sklearn.ensemble import GradientBoostingRegressor, HistGradientBoostingClassifier  # noqa: E402
from sklearn.feature_extraction.text import TfidfVectorizer  # noqa: E402
from sklearn.linear_model import LogisticRegression  # noqa: E402

warnings.filterwarnings("ignore", message=r".*encountered in matmul", category=RuntimeWarning)

SEED = 42
TE_SMOOTH = 20.0
SVD_DIM = 24
TFIDF_MIN_RESCUERS = 25  # same privacy floor as the v2 text model
HGB_PARAMS = dict(learning_rate=0.04, max_leaf_nodes=15, min_samples_leaf=40, l2_regularization=1.0,
                  max_features=0.5, random_state=SEED)
HGB_MAX_ITER = 600
LR_C = 0.05
BLEND_GRID = tuple(round(x, 2) for x in np.linspace(0.0, 1.0, 11))
STUDENT_PARAMS = dict(n_estimators=160, max_depth=3, learning_rate=0.08, subsample=0.8,
                      min_samples_leaf=40, max_features=0.6, random_state=SEED)
STUDENT_BUDGET_BYTES = 1_000_000

# ---------------------------------------------------------------- categorical priors
TE_KEYS: Tuple[Tuple[str, Tuple[str, ...]], ...] = (
    ("te_breed1", ("Breed1",)),
    ("te_breed2", ("Breed2",)),
    ("te_breed_pair", ("Breed1", "Breed2")),
    ("te_mixed", ("Type", "_mixed")),
    ("te_state", ("State",)),
    ("te_color1", ("Color1",)),
    ("te_color_pair", ("Color1", "Color2")),
    ("te_age_size", ("Type", "_age_bucket", "MaturitySize")),
    ("te_type_breed1", ("Type", "Breed1")),
    ("te_state_type", ("State", "Type")),
    ("te_fee_tier", ("Type", "_fee_tier")),
    ("te_care", ("Vaccinated", "Dewormed", "Sterilized")),
)
TE_NAMES = tuple(k for k, _ in TE_KEYS)
# Label-free log-frequencies of the same keys (counts on the training fold only).
FREQ_KEYS = ("te_breed1", "te_breed_pair", "te_state", "te_color_pair", "te_type_breed1")
FREQ_NAMES = tuple("lf_" + k[3:] for k in FREQ_KEYS)


def _num(r: Mapping[str, Any], key: str) -> float:
    v = vf.strict_number(r.get(key))
    return 0.0 if v is None else float(v)


def _cat_value(r: Mapping[str, Any], col: str) -> str:
    if col == "_mixed":
        b1, b2 = _num(r, "Breed1"), _num(r, "Breed2")
        return str(int(b1 == 307 or (b2 not in (0.0, b1))))
    if col == "_age_bucket":
        a = _num(r, "Age")
        return str(next(i for i, t in enumerate((3, 6, 12, 36, 1e9)) if a <= t))
    if col == "_fee_tier":
        f = _num(r, "Fee")
        return str(next(i for i, t in enumerate((0, 50, 150, 1e9)) if f <= t))
    return str(mp._trim_text(r.get(col)))


def category_keys(records: Sequence[Mapping[str, Any]]) -> Dict[str, List[str]]:
    return {name: ["|".join(_cat_value(r, c) for c in cols) for r in records] for name, cols in TE_KEYS}


def fit_te(keys: Sequence[str], y: np.ndarray, m: float = TE_SMOOTH) -> Tuple[Dict[str, float], float]:
    prior = float(np.mean(y)) if len(y) else 0.5
    sums: Dict[str, float] = {}
    cnts: Dict[str, int] = {}
    for k, t in zip(keys, y):
        sums[k] = sums.get(k, 0.0) + float(t)
        cnts[k] = cnts.get(k, 0) + 1
    table = {k: (sums[k] + m * prior) / (cnts[k] + m) for k in cnts}
    return table, prior


def _logit(p: float) -> float:
    p = min(max(p, 1e-4), 1 - 1e-4)
    return math.log(p / (1 - p))


def apply_te(keys: Sequence[str], table: Mapping[str, float], prior: float) -> np.ndarray:
    return np.asarray([_logit(table.get(k, prior)) for k in keys], dtype=np.float64)


# ---------------------------------------------------------------- multilingual text cues
MS_WORDS = frozenset(
    "dan yang untuk ini itu dia sangat comel anak kucing anjing manja sihat suntikan vaksin mandul "
    "percuma adopsi pengambilan cari rumah baru sayang dengan tidak boleh ada saya kami sila hubungi "
    "lelaki betina umur bulan tahun makan main jinak aktif tolong segera".split()
)
EN_STOP = frozenset("the and is a to of for with he she it very her his this that are be".split())
MEDICAL = ("vaccin", "deworm", "neuter", "spay", "steril", "vet", "suntik", "mandul", "vaksin", "health",
           "疫苗", "绝育", "驱虫")
URGENCY = ("urgent", "asap", "please", "help", "need home", "segera", "tolong", "moving", "abandon",
           "dumped", "rescue", "street", "found", "紧急")
TEMPER = ("playful", "friendly", "manja", "cute", "comel", "gentle", "loving", "active", "jinak",
          "affectionate", "calm", "litter", "trained", "toilet")
CONTACT = ("call", "whatsapp", "sms", "contact", "hubungi", "pm ", "email", "text me", "wechat")
_PHONE = re.compile(r"\d[\d\s\-]{7,}\d")
_SENT = re.compile(r"[.!?。！？]+")

MTEXT_NAMES = (
    "mt_len_log", "mt_words_log", "mt_unique_ratio", "mt_sent_log", "mt_avg_word_len", "mt_latin_frac",
    "mt_cjk_frac", "mt_digit_frac", "mt_upper_frac", "mt_excl", "mt_ms_frac", "mt_en_frac", "mt_medical",
    "mt_urgency", "mt_temper", "mt_contact", "mt_phone", "mt_empty", "mt_name_present", "mt_name_len",
    "mt_name_generic", "mt_qty_gt1",
)


def mtext_features(r: Mapping[str, Any]) -> List[float]:
    raw = str(mp.AntiLeakageGuard.strip_leaky_columns(r).get("Description") or "")
    low = raw.lower()
    words = re.findall(r"[a-z]+", low)
    n_chars = max(1, len(raw))
    latin = sum(1 for c in raw if c.isascii() and c.isalpha())
    cjk = sum(1 for c in raw if 0x4E00 <= ord(c) <= 0x9FFF)
    digits = sum(1 for c in raw if c.isdigit())
    upper = sum(1 for c in raw if c.isupper())
    nw = max(1, len(words))
    name = str(r.get("Name") or "").strip()
    generic = int(bool(re.search(r"no name|unknown|not yet|kitten|puppy|^\W*$|\d", name.lower())))
    return [
        math.log1p(len(raw)), math.log1p(len(words)), len(set(words)) / nw,
        math.log1p(len(_SENT.findall(raw))), (sum(len(w) for w in words) / nw) if words else 0.0,
        latin / n_chars, cjk / n_chars, digits / n_chars, upper / max(1, latin), float(raw.count("!") > 0),
        sum(w in MS_WORDS for w in words) / nw, sum(w in EN_STOP for w in words) / nw,
        float(sum(k in low for k in MEDICAL)), float(sum(k in low for k in URGENCY)),
        float(sum(k in low for k in TEMPER)), float(any(k in low for k in CONTACT)),
        float(bool(_PHONE.search(raw))), float(len(raw.strip()) == 0),
        # Name is used only as presence/length/genericity, never its string value.
        float(bool(name)), math.log1p(len(name)), float(generic), float(_num(r, "Quantity") > 1),
    ]


# ---------------------------------------------------------------- shelter volume (label-free)
SHELTER_NAMES = ("sh_count_log", "sh_photo_mean", "sh_fee_pos_frac", "sh_dog_frac", "sh_desc_len_mean",
                 "sh_breed_div", "sh_age_mean_log", "sh_qty_mean")


def shelter_features(records: Sequence[Mapping[str, Any]], groups: Sequence[str], idx: Sequence[int]) -> np.ndarray:
    """Label-free per-rescuer aggregates computed ONLY from rows in `idx`."""
    by: Dict[str, List[int]] = {}
    for i in idx:
        by.setdefault(groups[i], []).append(i)
    out = np.zeros((len(idx), len(SHELTER_NAMES)))
    for k, i in enumerate(idx):
        rows = by[groups[i]]
        n = len(rows)
        out[k] = [
            math.log1p(n),
            float(np.mean([_num(records[j], "PhotoAmt") for j in rows])),
            float(np.mean([_num(records[j], "Fee") > 0 for j in rows])),
            float(np.mean([_num(records[j], "Type") == 1 for j in rows])),
            float(np.mean([math.log1p(len(str(records[j].get("Description") or ""))) for j in rows])),
            len({records[j].get("Breed1") for j in rows}) / n,
            float(np.mean([math.log1p(_num(records[j], "Age")) for j in rows])),
            float(np.mean([_num(records[j], "Quantity") for j in rows])),
        ]
    return out


# ---------------------------------------------------------------- fold-local TF-IDF SVD
def _rescuer_df_filter(X, groups_tr: Sequence[str], min_rescuers: int) -> np.ndarray:
    Xc = X.tocsc()
    g = np.asarray(groups_tr)
    keep = []
    for j in range(Xc.shape[1]):
        rows = Xc.indices[Xc.indptr[j]:Xc.indptr[j + 1]]
        keep.append(len(set(g[rows])) >= min_rescuers)
    return np.asarray(keep, dtype=bool)


class FoldText:
    """Word + char_wb TF-IDF with a >= min-rescuer privacy floor, then SVD (fit on train only)."""

    def __init__(self, min_rescuers: int = TFIDF_MIN_RESCUERS, dim: int = SVD_DIM) -> None:
        self.min_rescuers, self.dim = min_rescuers, dim

    def fit(self, docs: Sequence[str], groups_tr: Sequence[str]) -> "FoldText":
        mr = self.min_rescuers if len(set(groups_tr)) >= 4 * self.min_rescuers else max(1, len(set(groups_tr)) // 4)
        self.word = TfidfVectorizer(analyzer="word", ngram_range=(1, 2), min_df=3, max_features=20000,
                                    sublinear_tf=True, dtype=np.float64)
        self.char = TfidfVectorizer(analyzer="char_wb", ngram_range=(2, 4), min_df=5, max_features=20000,
                                    sublinear_tf=True, dtype=np.float64)
        Xw = self.word.fit_transform(docs)
        Xc = self.char.fit_transform(docs)
        self.kw = _rescuer_df_filter(Xw, groups_tr, mr)
        self.kc = _rescuer_df_filter(Xc, groups_tr, mr)
        X = self._stack(Xw, Xc)
        dim = max(1, min(self.dim, X.shape[1] - 1))
        self.svd = TruncatedSVD(n_components=dim, random_state=SEED).fit(X)
        self.out_dim = dim
        return self

    def _stack(self, Xw, Xc):
        from scipy import sparse
        return sparse.hstack([Xw[:, self.kw], Xc[:, self.kc]]).tocsr()

    def transform(self, docs: Sequence[str]) -> np.ndarray:
        Z = self.svd.transform(self._stack(self.word.transform(docs), self.char.transform(docs)))
        if Z.shape[1] < self.dim:
            Z = np.hstack([Z, np.zeros((Z.shape[0], self.dim - Z.shape[1]))])
        return Z


# ---------------------------------------------------------------- data container
class V5Data:
    def __init__(self, records: Sequence[Mapping[str, Any]], strict_privacy: bool) -> None:
        self.base = v2.PreparedData(records, None, strict_privacy=strict_privacy)
        self.records = self.base.records
        self.y = self.base.y
        self.labels = self.base.labels
        self.groups = self.base.groups
        self.v2_names = vf.feature_names_for("full", image_trained=False)
        self.cat = category_keys(self.records)
        self.mtext = np.asarray([mtext_features(r) for r in self.records], dtype=np.float64)
        self.docs = [str(mp.AntiLeakageGuard.strip_leaky_columns(r).get("Description") or "") for r in self.records]
        mp.AntiLeakageGuard.assert_no_leakage(self.v2_names)


def _inner(data: V5Data, idx: Sequence[int]):
    folds = v2.inner_splits(list(idx), data.labels, data.groups, "group")
    for tr, va in folds:
        v2.assert_zero_group_overlap(tr, va, data.groups)
    return folds


def te_block(data: V5Data, tr: Sequence[int], va: Sequence[int]) -> Tuple[np.ndarray, np.ndarray, Dict[str, Any]]:
    """Training rows: inner-group OOF encodings; validation rows: full-train-fold tables."""
    pos = {g: k for k, g in enumerate(tr)}
    Xtr = np.zeros((len(tr), len(TE_NAMES) + len(FREQ_NAMES)))
    Xva = np.zeros((len(va), len(TE_NAMES) + len(FREQ_NAMES)))
    tables: Dict[str, Any] = {}
    inner = _inner(data, tr)
    for j, name in enumerate(TE_NAMES):
        keys = data.cat[name]
        for itr, iva in inner:
            tab, pr = fit_te([keys[i] for i in itr], data.y[itr])
            Xtr[[pos[i] for i in iva], j] = apply_te([keys[i] for i in iva], tab, pr)
        tab, pr = fit_te([keys[i] for i in tr], data.y[np.asarray(tr)])
        Xva[:, j] = apply_te([keys[i] for i in va], tab, pr)
        tables[name] = {"prior": round(pr, 6), "table": {k: round(v, 5) for k, v in tab.items()}}
    for j, name in enumerate(FREQ_KEYS, start=len(TE_NAMES)):
        keys = data.cat[name]
        cnt: Dict[str, int] = {}
        for i in tr:
            cnt[keys[i]] = cnt.get(keys[i], 0) + 1
        Xtr[:, j] = [math.log1p(cnt.get(keys[i], 0)) for i in tr]
        Xva[:, j] = [math.log1p(cnt.get(keys[i], 0)) for i in va]
        tables["lf_" + name[3:]] = {k: c for k, c in cnt.items() if c >= 2}
    return Xtr, Xva, tables


def svd_block(data: V5Data, tr: Sequence[int], va: Sequence[int]) -> Tuple[np.ndarray, np.ndarray]:
    ft = FoldText().fit([data.docs[i] for i in tr], [data.groups[i] for i in tr])
    return ft.transform([data.docs[i] for i in tr]), ft.transform([data.docs[i] for i in va])


def build_blocks(data: V5Data, tr: Sequence[int], va: Sequence[int], text_tr, text_va,
                 log=print) -> Dict[str, Tuple[np.ndarray, np.ndarray]]:
    """text_tr / text_va: the v2 fold text logits (inner-OOF for train rows), shared with the baseline."""
    t0 = time.time()
    Xv2_tr = data.base.matrix(data.v2_names, tr, text_tr)
    Xv2_va = data.base.matrix(data.v2_names, va, text_va)
    te_tr, te_va, _ = te_block(data, tr, va)
    sv_tr, sv_va = svd_block(data, tr, va)
    sh_tr = shelter_features(data.records, data.groups, tr)
    sh_va = shelter_features(data.records, data.groups, va)
    tr_a, va_a = np.asarray(tr), np.asarray(va)
    log(f"    blocks built in {time.time() - t0:.1f}s")
    return {
        "v2": (Xv2_tr, Xv2_va),
        "te": (te_tr, te_va),
        "mtext": (data.mtext[tr_a], data.mtext[va_a]),
        "svd": (sv_tr, sv_va),
        "shelter": (sh_tr, sh_va),
    }


# ---------------------------------------------------------------- teacher
def _ll(y, z) -> float:
    return v2._logloss(np.asarray(y), np.asarray(z))


def _std(X):
    mu, sd = X.mean(0), X.std(0)
    return mu, np.where(sd > 1e-9, sd, 1.0)


def _fit_lr(X, y):
    mu, sd = _std(X)
    clf = LogisticRegression(C=LR_C, max_iter=3000, random_state=SEED).fit((X - mu) / sd, y)
    return clf, mu, sd


def _lr_z(m, X):
    clf, mu, sd = m
    return clf.decision_function((X - mu) / sd)


def fit_teacher(data: V5Data, tr: Sequence[int], Xtr: np.ndarray) -> Dict[str, Any]:
    """HGB + LR blend; iterations, blend weight and Platt chosen on inner group OOF of the train fold.

    Returns the fitted parts and the inner-OOF calibrated teacher logits for the training rows
    (soft targets for distillation)."""
    pos = {g: k for k, g in enumerate(tr)}
    y = data.y[np.asarray(tr)]
    curve = np.zeros(HGB_MAX_ITER)
    staged_all, zlr_all, rows_all = [], [], []
    for itr, iva in _inner(data, tr):
        a, b = [pos[i] for i in itr], [pos[i] for i in iva]
        hgb = HistGradientBoostingClassifier(max_iter=HGB_MAX_ITER, early_stopping=False, **HGB_PARAMS).fit(Xtr[a], y[a])
        st = np.vstack([np.ravel(z) for z in hgb.staged_decision_function(Xtr[b])])
        curve += v2._staged_losses(st, y[b]) * len(b)
        staged_all.append(st)
        zlr_all.append(_lr_z(_fit_lr(Xtr[a], y[a]), Xtr[b]))
        rows_all.append(np.asarray(b))
    n_best = int(np.argmin(curve)) + 1
    rows = np.concatenate(rows_all)
    z_gb = np.concatenate([s[n_best - 1] for s in staged_all])
    z_lr = np.concatenate(zlr_all)
    yo = y[rows]
    w = min(BLEND_GRID, key=lambda wv: (_ll(yo, wv * z_lr + (1 - wv) * z_gb), wv))
    zb = w * z_lr + (1 - w) * z_gb
    pa, pb = v2._fit_platt(zb, yo)
    oof = np.zeros(len(tr))
    oof[rows] = pa + pb * zb
    hgb = HistGradientBoostingClassifier(max_iter=n_best, early_stopping=False, **HGB_PARAMS).fit(Xtr, y)
    lr = _fit_lr(Xtr, y)
    return {"hgb": hgb, "lr": lr, "w": w, "a": pa, "b": pb, "n_iter": n_best, "oof_z": oof}


def teacher_z(parts: Mapping[str, Any], X: np.ndarray) -> np.ndarray:
    zb = parts["w"] * _lr_z(parts["lr"], X) + (1 - parts["w"]) * parts["hgb"].decision_function(X)
    return parts["a"] + parts["b"] * zb


def _sig(z):
    return 1.0 / (1.0 + np.exp(-np.clip(z, -40, 40)))


# ---------------------------------------------------------------- student (edge)
STUDENT_BLOCKS = ("v2", "te", "mtext", "shelter")  # no SVD/TF-IDF vocab: browser-cheap


def fit_student(X: np.ndarray, soft_z: np.ndarray, y: np.ndarray) -> Dict[str, Any]:
    gbr = GradientBoostingRegressor(**STUDENT_PARAMS).fit(X, soft_z)
    z = gbr.predict(X)
    a, b = v2._fit_platt(z, y)
    return {"gbr": gbr, "a": a, "b": b}


def student_z(parts: Mapping[str, Any], X: np.ndarray) -> np.ndarray:
    return parts["a"] + parts["b"] * parts["gbr"].predict(X)


def export_student(parts: Mapping[str, Any], names: Sequence[str]) -> Dict[str, Any]:
    gbr = parts["gbr"]
    trees = []
    for est in gbr.estimators_[:, 0]:
        t = est.tree_
        nodes = []
        for n in range(t.node_count):
            if t.children_left[n] == -1:
                nodes.append([round(float(t.value[n][0][0]) * gbr.learning_rate, 6)])
            else:
                nodes.append([int(t.feature[n]), round(float(t.threshold[n]), 6),
                              int(t.children_left[n]), int(t.children_right[n])])
        trees.append(nodes)
    init = float(np.ravel(gbr.init_.predict(np.zeros((1, len(names)))))[0])
    return {"features": list(names), "init": round(init, 6), "trees": trees,
            "platt": [round(parts["a"], 6), round(parts["b"], 6)]}


def exported_student_z(art: Mapping[str, Any], x: Sequence[float]) -> float:
    z = art["init"]
    for nodes in art["trees"]:
        n = 0
        while len(nodes[n]) == 4:
            f, thr, l, r = nodes[n]
            n = l if x[f] <= thr else r
        z += nodes[n][0]
    return art["platt"][0] + art["platt"][1] * z


# ---------------------------------------------------------------- CV driver
VARIANTS: Tuple[Tuple[str, Tuple[str, ...]], ...] = (
    ("v5_t_v2feats_hgb", ("v2",)),
    ("v5_t_plus_te", ("v2", "te")),
    ("v5_t_plus_te_mtext", ("v2", "te", "mtext")),
    ("v5_t_listing_only", ("v2", "te", "mtext", "svd")),
    ("v5_teacher", ("v2", "te", "mtext", "svd", "shelter")),
)
LABELS = {
    "v2_full_rerun": "v2 `full` CSV-only stage re-run (paired baseline; same folds, same code)",
    "v5_t_v2feats_hgb": "v5 HGB+LR teacher on the v2 feature set only",
    "v5_t_plus_te": "+ in-fold smoothed categorical priors (te)",
    "v5_t_plus_te_mtext": "+ multilingual EN/BM/ZH text cues (mtext)",
    "v5_t_listing_only": "+ fold-local word+char_wb TF-IDF SVD (listing-only teacher)",
    "v5_teacher": "+ label-free shelter volume aggregates = v5 teacher",
    "v5_student_listing_only": "v5 edge student, listing-only (GBDT distilled, no SVD, no shelter)",
    "v5_student": "v5 edge student (GBDT distilled from v5 teacher; v2+te+mtext+shelter)",
}


def _stack(blocks, names, side: int) -> np.ndarray:
    return np.hstack([blocks[n][side] for n in names])


def run_fold(data: V5Data, f: int, tr: Sequence[int], va: Sequence[int], skip_baseline: bool = False,
             log=print) -> Dict[str, Any]:
    t0 = time.time()
    g = data.groups
    shared = len({g[i] for i in tr} & {g[i] for i in va})
    if shared:
        raise mp.LeakageError(f"RescuerID overlap in fold {f + 1}: {shared}")
    proof = {"fold": f + 1, "n_train": len(tr), "n_val": len(va), "train_rescuers": len({g[i] for i in tr}),
             "val_rescuers": len({g[i] for i in va}), "shared_rescuers": shared,
             "inner_shared_rescuers_max": max(len({g[i] for i in a} & {g[i] for i in b}) for a, b in _inner(data, tr))}
    log(f"[fold {f + 1}] train={len(tr)} val={len(va)} shared_rescuers={shared}")
    preds: Dict[str, np.ndarray] = {}
    text_tr, text_va, _ = v2.text_logits_for_fold(data.base, list(tr), list(va), "group")
    if not skip_baseline:
        parts = v2.fit_full_stack(data.base, data.v2_names, list(tr), text_tr, "group")
        preds["v2_full_rerun"] = v2.predict_full_stack(parts, data.base.matrix(data.v2_names, va, text_va))
        log(f"[fold {f + 1}] v2_full_rerun done {time.time() - t0:.0f}s")
    blocks = build_blocks(data, tr, va, text_tr, text_va, log=log)
    info: Dict[str, Any] = {"fold": f + 1}
    teachers = {}
    for name, fams in VARIANTS:
        parts = fit_teacher(data, tr, _stack(blocks, fams, 0))
        teachers[name] = parts
        preds[name] = _sig(teacher_z(parts, _stack(blocks, fams, 1)))
        info[name] = {"n_iter": parts["n_iter"], "w_lr": parts["w"]}
    for sname, tname, fams in (("v5_student_listing_only", "v5_t_listing_only", ("v2", "te", "mtext")),
                               ("v5_student", "v5_teacher", STUDENT_BLOCKS)):
        sp = fit_student(_stack(blocks, fams, 0), teachers[tname]["oof_z"], data.y[np.asarray(tr)])
        preds[sname] = _sig(student_z(sp, _stack(blocks, fams, 1)))
    log(f"[fold {f + 1}] done in {time.time() - t0:.0f}s")
    return {"preds": preds, "info": info, "proof": proof}


_WORKER: Dict[str, Any] = {}


def _worker_init(records, strict_privacy):
    _WORKER["data"] = V5Data(records, strict_privacy=strict_privacy)


def _worker_run(args):
    f, tr, va, skip = args
    return f, run_fold(_WORKER["data"], f, tr, va, skip, log=lambda m: print(m, flush=True))


def run_cv(data: V5Data, log=print, skip_baseline: bool = False, workers: int = 1,
           records=None, strict_privacy: bool = True) -> Dict[str, Any]:
    splits = v2.outer_splits(data.labels, data.groups, "group")
    jobs = [(f, list(tr), list(va), skip_baseline) for f, (tr, va) in enumerate(splits)]
    if workers > 1:
        import multiprocessing as mpc
        ctx = mpc.get_context("spawn")
        with ctx.Pool(min(workers, len(jobs)), initializer=_worker_init, initargs=(records, strict_privacy)) as pool:
            results = dict(pool.map(_worker_run, jobs))
    else:
        results = {f: run_fold(data, f, tr, va, sk, log=log) for f, tr, va, sk in jobs}
    n = len(data.records)
    oof: Dict[str, np.ndarray] = {}
    for f, (tr, va) in enumerate(splits):
        for k, p in results[f]["preds"].items():
            oof.setdefault(k, np.full(n, np.nan))[np.asarray(va)] = p
    return {"splits": splits, "oof": oof, "fold_info": [results[f]["info"] for f in sorted(results)],
            "overlap_proof": [results[f]["proof"] for f in sorted(results)]}


def summarize(data: V5Data, cv: Mapping[str, Any], n_boot: int = 1000) -> Dict[str, Any]:
    y = data.y
    out: Dict[str, Any] = {"stages": {}, "per_fold_auc": {}, "paired_delta_vs_baseline": {}}
    for k, p in cv["oof"].items():
        assert np.all(np.isfinite(p)), k
        out["stages"][k] = {kk: (round(float(vv), 4) if isinstance(vv, float) else vv)
                            for kk, vv in v2._metric_row(y.tolist(), p.tolist()).items()}
        out["per_fold_auc"][k] = [round(mp._compute_roc_auc(y[np.asarray(va)].tolist(), p[np.asarray(va)].tolist()), 4)
                                  for _, va in cv["splits"]]
    base = "v2_full_rerun" if "v2_full_rerun" in cv["oof"] else None
    if base:
        rng = np.random.default_rng(SEED)
        ug = sorted(set(data.groups))
        gidx: Dict[str, List[int]] = {}
        for i, g in enumerate(data.groups):
            gidx.setdefault(g, []).append(i)
        boots = [np.concatenate([gidx[ug[j]] for j in rng.integers(0, len(ug), len(ug))]) for _ in range(n_boot)]
        from sklearn.metrics import roc_auc_score
        for k, p in cv["oof"].items():
            if k == base:
                continue
            d = [roc_auc_score(y[b], p[b]) - roc_auc_score(y[b], cv["oof"][base][b]) for b in boots]
            fold_d = [round(a - b, 4) for a, b in zip(out["per_fold_auc"][k], out["per_fold_auc"][base])]
            out["paired_delta_vs_baseline"][k] = {
                "delta_auc": round(out["stages"][k]["roc_auc"] - out["stages"][base]["roc_auc"], 4),
                "rescuer_bootstrap_ci95": [round(float(np.percentile(d, 2.5)), 4), round(float(np.percentile(d, 97.5)), 4)],
                "p_delta_le_0": round(float(np.mean(np.asarray(d) <= 0)), 4),
                "per_fold_delta": fold_d, "folds_improved": int(sum(x > 0 for x in fold_d)),
            }
    return out


def final_student_artifact(data: V5Data, log=print) -> Dict[str, Any]:
    """Fit the deployable student on ALL rows (teacher soft targets = inner group OOF) and size it."""
    idx = list(range(len(data.records)))
    t0 = time.time()
    # text logits for all rows: inner group OOF (training rows of the student)
    oof_text = np.zeros(len(idx))
    for tr, va in _inner(data, idx):
        m = data.base.text_model().fit([data.base.docs[i] for i in tr], [data.labels[i] for i in tr], [data.groups[i] for i in tr])
        oof_text[va] = m.decision_function([data.base.docs[i] for i in va])
    text_model = data.base.text_model().fit(data.base.docs, data.labels, data.groups)
    Xv2 = data.base.matrix(data.v2_names, idx, oof_text)
    te_x, _, tables = te_block(data, idx, idx[:1])
    sv, _ = svd_block(data, idx, idx[:1])
    sh = shelter_features(data.records, data.groups, idx)
    blocks = {"v2": (Xv2, None), "te": (te_x, None), "mtext": (data.mtext, None), "svd": (sv, None), "shelter": (sh, None)}
    teacher = fit_teacher(data, idx, _stack(blocks, dict(VARIANTS)["v5_teacher"], 0))
    Xs = _stack(blocks, STUDENT_BLOCKS, 0)
    names = list(data.v2_names) + list(TE_NAMES) + list(FREQ_NAMES) + list(MTEXT_NAMES) + list(SHELTER_NAMES)
    sp = fit_student(Xs, teacher["oof_z"], data.y)
    art = {"schema": "fur_good_v5_edge_student", "model": export_student(sp, names),
           "te_tables": tables, "text_model": text_model.to_artifact()}
    js = json.dumps(art, separators=(",", ":"), sort_keys=True)
    native = student_z(sp, Xs[:500])
    exported = np.asarray([exported_student_z(art["model"], x) for x in Xs[:500]])
    sizes = {
        "student_trees_bytes": len(json.dumps(art["model"], separators=(",", ":")).encode()),
        "te_tables_bytes": len(json.dumps(tables, separators=(",", ":")).encode()),
        "text_model_bytes": len(json.dumps(art["text_model"], separators=(",", ":")).encode()),
        "total_bytes": len(js.encode()),
    }
    log(f"final student fit in {time.time() - t0:.1f}s; sizes={sizes}")
    return {"artifact_json": js, "sizes": sizes, "sha256": hashlib.sha256(js.encode()).hexdigest(),
            "native_vs_export_max_abs_dz": float(np.max(np.abs(native - exported))),
            "n_trees": len(art["model"]["trees"]), "teacher_n_iter": teacher["n_iter"], "teacher_w_lr": teacher["w"]}


def serving_cost(total_bytes: int, mau: int = 1000, sessions_per_user: float = 4.0,
                 cdn_usd_per_gb: float = 0.085) -> Dict[str, Any]:
    """Static CDN egress only (inference runs in the browser). Worst case: no browser cache hits."""
    gb = total_bytes * mau * sessions_per_user / 1e9
    return {"assumptions": {"mau": mau, "loads_per_user_month": sessions_per_user, "cdn_usd_per_gb": cdn_usd_per_gb,
                            "cache_hit_rate": 0.0, "server_compute": "none (client-side inference)"},
            "egress_gb_per_month": round(gb, 4), "usd_per_1000_mau_month": round(gb * cdn_usd_per_gb, 4),
            "github_pages_usd": 0.0}


def main(argv: Optional[Sequence[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="v5 zero-GPU CPU modeling (GroupCV ablation + edge student).")
    ap.add_argument("--data", type=Path, default=None)
    ap.add_argument("--synthetic", action="store_true")
    ap.add_argument("--n-samples", type=int, default=600)
    ap.add_argument("--out-json", type=Path, required=True)
    ap.add_argument("--skip-final", action="store_true")
    ap.add_argument("--workers", type=int, default=1, help="parallel outer folds (spawned processes)")
    args = ap.parse_args(argv)
    images = None
    if args.synthetic:
        records, synth = mp.generate_synthetic_dataset(n_samples=args.n_samples, seed=SEED), True
    else:
        path = args.data or mp.DEFAULT_RAW_TRAIN_PATH
        records, synth = mp.load_csv_dataset(path), False
        images = (path.parent / "train_images").is_dir()
    mp.validate_schema(records, require_target=True)
    t0 = time.time()
    data = V5Data(records, strict_privacy=not synth)
    cv = run_cv(data, workers=args.workers, records=records, strict_privacy=not synth)
    summ = summarize(data, cv, n_boot=200 if synth else 1000)
    res: Dict[str, Any] = {
        "synthetic": synth, "n_rows": len(records), "n_rescuers": len(set(data.groups)),
        "local_train_images_present": bool(images), "image_features": "fallback: PhotoAmt/VideoAmt only (no local train_images/)" if not images else "present but not used in v5",
        "labels": LABELS, "overlap_proof": cv["overlap_proof"], "fold_info": cv["fold_info"], **summ,
    }
    if not args.skip_final:
        fin = final_student_artifact(data)
        res["final_student"] = {k: v for k, v in fin.items() if k != "artifact_json"}
        res["serving_cost"] = serving_cost(fin["sizes"]["total_bytes"])
        res["student_under_1mb"] = fin["sizes"]["total_bytes"] < STUDENT_BUDGET_BYTES
    res["elapsed_s"] = round(time.time() - t0, 1)
    args.out_json.write_text(json.dumps(res, indent=2, sort_keys=True), encoding="utf-8")
    for k, st in res["stages"].items():
        print(f"{k:28s} AUC={st['roc_auc']:.4f} Brier={st['brier_score']:.4f} ECE={st['calibration_ece']:.4f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
