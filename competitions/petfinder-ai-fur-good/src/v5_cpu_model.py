#!/usr/bin/env python3
"""v5 zero-GPU CPU modeling: in-fold priors, multilingual text, shelter volume,
HistGradientBoosting + logistic teacher, and distilled edge students.

Every number comes from the SAME RescuerID-disjoint StratifiedGroupKFold outer
folds (seed 42) used by v2/v3/v4, so the v2 `full` CSV-only stage re-run here
is a strictly paired baseline. Every fitted object (target encodings, TF-IDF
vocabularies, SVD, text logits, models, blend weights, Platt calibration) is
fit on the outer training fold only; training rows of a stacked/encoded
column are produced by inner RescuerID-grouped out-of-fold passes. The zero
RescuerID overlap is asserted on every outer and every inner split.

Note on inner-split reuse (matching `v2_train.py`'s pragmatic 2-level design):
within each outer training fold, `te_block`, `v2.text_logits_for_fold`,
`fit_teacher`, and `fit_student` share the same deterministic RescuerID-grouped
`_inner` split. Outer validation folds remain 100% leak-free because every
fitted object is evaluated strictly on held-out outer-validation rescuers.

Feature families (all label-free unless marked TE = in-fold target encoding):
  * v2 dense: v1 tabular + v2 interactions + EN/MS/ZH care cues + v2 text logit
  * te:       smoothed in-fold priors (breed, breed pair, mixed-breed, state,
              color, age x size, type x breed, state x type, fee tier, care)
              plus training-fold log-frequencies (count >= 2 threshold shared
              identically between training/validation and export)
  * mtext:    multilingual script / lexicon / quality / urgency / contact cues
              (reads strictly from `AntiLeakageGuard.strip_leaky_columns(r)`)
  * svd:      fold-local word + char_wb TF-IDF -> TruncatedSVD (teacher only)
  * shelter:  8 label-free shelter (RescuerID) portfolio aggregates computed
              separately inside the training and validation fold (identical by
              construction because rescuers never straddle folds); used in
              Batch CSV Triage mode only — Single-Listing browser mode uses
              the shelter-free `v5_student_listing_only` export, and no
              RescuerID is ever exported.
  * images:   no local `train_images/` -> PhotoAmt/VideoAmt only (documented
              graceful fallback; image proxies need the owner's local images).

The RescuerID target encoding the plan asked about is a provable no-op under
GroupCV: every validation rescuer is unseen, so it always falls back to the
state x type prior, which `te` already contains. It is therefore not added.

Usage:
  python -B src/v5_cpu_model.py --data <train.csv> --out-json <path> [--workers 5] [--skip-final]
  python -B src/v5_cpu_model.py --synthetic --n-samples 600 --out-json <path>
"""

from __future__ import annotations

import os

# Pin OpenMP / BLAS thread counts BEFORE importing numpy / scikit-learn so
# HistGradientBoosting histogram reductions and downstream GBDT student fits
# are bit-identical regardless of caller environment (e.g. OMP_NUM_THREADS=4).
THREAD_ENV_VARS = (
    "OMP_NUM_THREADS",
    "OPENBLAS_NUM_THREADS",
    "MKL_NUM_THREADS",
    "VECLIB_MAXIMUM_THREADS",
    "NUMEXPR_NUM_THREADS",
)
for _env_var in THREAD_ENV_VARS:
    os.environ[_env_var] = "1"

import argparse  # noqa: E402
from contextlib import nullcontext  # noqa: E402
import hashlib  # noqa: E402
import json  # noqa: E402
import math  # noqa: E402
import re  # noqa: E402
import sys  # noqa: E402
import time  # noqa: E402
import warnings  # noqa: E402
from pathlib import Path  # noqa: E402
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple  # noqa: E402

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

try:
    import threadpoolctl as _threadpoolctl  # type: ignore

    _threadpoolctl.threadpool_limits(limits=1)
    THREADPOOLCTL_AVAILABLE = True
except ImportError:  # pragma: no cover
    _threadpoolctl = None
    THREADPOOLCTL_AVAILABLE = False

warnings.filterwarnings("ignore", message=r".*encountered in matmul", category=RuntimeWarning)

SEED = 42
TE_SMOOTH = 20.0
FREQ_MIN_COUNT = 2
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
E2E_PARITY_MAX_DZ = 1e-4


def _single_thread():
    if _threadpoolctl is not None:
        return _threadpoolctl.threadpool_limits(limits=1)
    return nullcontext()


def thread_config() -> Dict[str, Any]:
    pools = []
    if _threadpoolctl is not None:
        for info in _threadpoolctl.threadpool_info():
            pools.append({
                "user_api": info.get("user_api"),
                "internal_api": info.get("internal_api"),
                "num_threads": info.get("num_threads"),
            })
        pools.sort(key=lambda item: (str(item["user_api"]), str(item["internal_api"])))
    return {
        "pinned_threads": 1,
        "env": {v: os.environ.get(v) for v in THREAD_ENV_VARS},
        "threadpoolctl_available": THREADPOOLCTL_AVAILABLE,
        "active_pools": pools,
    }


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
_TE_KEY_MAP: Dict[str, Tuple[str, ...]] = dict(TE_KEYS)
TE_NAMES = tuple(k for k, _ in TE_KEYS)
# Label-free log-frequencies of the same keys (counts >= FREQ_MIN_COUNT on the training fold only).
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
    stripped = [mp.AntiLeakageGuard.strip_leaky_columns(r) for r in records]
    return {name: ["|".join(_cat_value(r, c) for c in cols) for r in stripped] for name, cols in TE_KEYS}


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
    "mt_urgency", "mt_temper", "mt_contact", "mt_phone", "mt_empty", "mt_qty_gt1",
)


def mtext_features(r: Mapping[str, Any]) -> List[float]:
    """Multilingual text & listing-quality cues; reads strictly from stripped columns."""
    stripped = mp.AntiLeakageGuard.strip_leaky_columns(r)
    raw = str(stripped.get("Description") or "")
    low = raw.lower()
    words = re.findall(r"[a-z]+", low)
    n_chars = max(1, len(raw))
    latin = sum(1 for c in raw if c.isascii() and c.isalpha())
    cjk = sum(1 for c in raw if 0x4E00 <= ord(c) <= 0x9FFF)
    digits = sum(1 for c in raw if c.isdigit())
    upper = sum(1 for c in raw if c.isupper())
    nw = max(1, len(words))
    return [
        math.log1p(len(raw)), math.log1p(len(words)), len(set(words)) / nw,
        math.log1p(len(_SENT.findall(raw))), (sum(len(w) for w in words) / nw) if words else 0.0,
        latin / n_chars, cjk / n_chars, digits / n_chars, upper / max(1, latin), float(raw.count("!") > 0),
        sum(w in MS_WORDS for w in words) / nw, sum(w in EN_STOP for w in words) / nw,
        float(sum(k in low for k in MEDICAL)), float(sum(k in low for k in URGENCY)),
        float(sum(k in low for k in TEMPER)), float(any(k in low for k in CONTACT)),
        float(bool(_PHONE.search(raw))), float(len(raw.strip()) == 0),
        float(_num(stripped, "Quantity") > 1),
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
            float(np.mean([math.log1p(len(str(mp.AntiLeakageGuard.strip_leaky_columns(records[j]).get("Description") or ""))) for j in rows])),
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
        self._has_word = False
        self._has_char = False
        self.svd: Optional[TruncatedSVD] = None
        self.out_dim = 0

    def fit(self, docs: Sequence[str], groups_tr: Sequence[str]) -> "FoldText":
        from scipy import sparse

        mr = self.min_rescuers if len(set(groups_tr)) >= 4 * self.min_rescuers else max(1, len(set(groups_tr)) // 4)
        self.word = TfidfVectorizer(analyzer="word", ngram_range=(1, 2), min_df=3, max_features=20000,
                                    sublinear_tf=True, dtype=np.float64)
        self.char = TfidfVectorizer(analyzer="char_wb", ngram_range=(2, 4), min_df=5, max_features=20000,
                                    sublinear_tf=True, dtype=np.float64)
        self._has_word = False
        self._has_char = False
        mats = []
        try:
            Xw = self.word.fit_transform(docs)
            self.kw = _rescuer_df_filter(Xw, groups_tr, mr)
            if int(np.sum(self.kw)) > 0:
                self._has_word = True
                mats.append(Xw[:, self.kw])
        except ValueError:
            self.kw = np.zeros(0, dtype=bool)
        try:
            Xc = self.char.fit_transform(docs)
            self.kc = _rescuer_df_filter(Xc, groups_tr, mr)
            if int(np.sum(self.kc)) > 0:
                self._has_char = True
                mats.append(Xc[:, self.kc])
        except ValueError:
            self.kc = np.zeros(0, dtype=bool)
        if not mats:
            self.svd = None
            self.out_dim = 0
            return self
        X = sparse.hstack(mats).tocsr()
        if X.shape[1] < 2 or X.shape[0] < 2 or X.nnz == 0:
            self.svd = None
            self.out_dim = 0
            return self
        # Guard against constant/zero-variance matrices (e.g. identical stopword-only docs),
        # where sklearn's TruncatedSVD divides explained variance by full_var == 0.
        col_mean = np.asarray(X.mean(axis=0)).ravel()
        col_sq = np.asarray(X.multiply(X).mean(axis=0)).ravel()
        if float(np.sum(np.maximum(0.0, col_sq - col_mean * col_mean))) <= 1e-12:
            self.svd = None
            self.out_dim = 0
            return self
        dim = max(1, min(self.dim, X.shape[1] - 1, X.shape[0] - 1))
        with _single_thread():
            self.svd = TruncatedSVD(n_components=dim, random_state=SEED).fit(X)
        self.out_dim = dim
        return self

    def _transform_stack(self, docs: Sequence[str]):
        from scipy import sparse

        mats = []
        if self._has_word:
            mats.append(self.word.transform(docs)[:, self.kw])
        if self._has_char:
            mats.append(self.char.transform(docs)[:, self.kc])
        return sparse.hstack(mats).tocsr()

    def transform(self, docs: Sequence[str]) -> np.ndarray:
        if self.svd is None:
            return np.zeros((len(docs), self.dim), dtype=np.float64)
        with _single_thread():
            Z = self.svd.transform(self._transform_stack(docs))
        if Z.shape[1] < self.dim:
            Z = np.hstack([Z, np.zeros((Z.shape[0], self.dim - Z.shape[1]), dtype=np.float64)])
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
        mp.AntiLeakageGuard.assert_no_leakage(
            tuple(self.v2_names) + TE_NAMES + FREQ_NAMES + MTEXT_NAMES + SHELTER_NAMES
        )


def _inner(data: V5Data, idx: Sequence[int]):
    folds = v2.inner_splits(list(idx), data.labels, data.groups, "group")
    for tr, va in folds:
        v2.assert_zero_group_overlap(tr, va, data.groups)
    return folds


def te_block(data: V5Data, tr: Sequence[int], va: Sequence[int]) -> Tuple[np.ndarray, np.ndarray, Dict[str, Any]]:
    """Training rows: inner-group OOF encodings; validation rows: full-train-fold tables.

    Reuses `_inner(data, tr)` (matching `v2_train.py`'s 2-level design); outer
    validation rows never touch outer validation labels. Both training/val and
    exported `lf_*` tables enforce the identical `FREQ_MIN_COUNT` (`c >= 2`)
    threshold, and `Xva` uses the exact rounded `te_*` table exported to JSON.
    """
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
        tab_out = {k: round(v, 6) for k, v in tab.items()}
        pr_out = round(pr, 6)
        Xva[:, j] = apply_te([keys[i] for i in va], tab_out, pr_out)
        tables[name] = {"prior": pr_out, "table": tab_out}
    for j, name in enumerate(FREQ_KEYS, start=len(TE_NAMES)):
        keys = data.cat[name]
        cnt: Dict[str, int] = {}
        for i in tr:
            cnt[keys[i]] = cnt.get(keys[i], 0) + 1
        kept = {k: c for k, c in cnt.items() if c >= FREQ_MIN_COUNT}
        Xtr[:, j] = [math.log1p(kept.get(keys[i], 0)) for i in tr]
        Xva[:, j] = [math.log1p(kept.get(keys[i], 0)) for i in va]
        tables["lf_" + name[3:]] = kept
    return Xtr, Xva, tables


def svd_block(data: V5Data, tr: Sequence[int], va: Sequence[int]) -> Tuple[np.ndarray, np.ndarray]:
    ft = FoldText().fit([data.docs[i] for i in tr], [data.groups[i] for i in tr])
    return ft.transform([data.docs[i] for i in tr]), ft.transform([data.docs[i] for i in va])


def build_blocks(data: V5Data, tr: Sequence[int], va: Sequence[int], text_tr, text_va,
                 log=print) -> Tuple[Dict[str, Tuple[np.ndarray, np.ndarray]], Dict[str, Any]]:
    """text_tr / text_va: the v2 fold text logits (inner-OOF for train rows), shared with the baseline."""
    t0 = time.time()
    Xv2_tr = data.base.matrix(data.v2_names, tr, text_tr)
    Xv2_va = data.base.matrix(data.v2_names, va, text_va)
    te_tr, te_va, te_tables = te_block(data, tr, va)
    sv_tr, sv_va = svd_block(data, tr, va)
    sh_tr = shelter_features(data.records, data.groups, tr)
    sh_va = shelter_features(data.records, data.groups, va)
    tr_a, va_a = np.asarray(tr), np.asarray(va)
    log(f"    blocks built in {time.time() - t0:.1f}s")
    blocks = {
        "v2": (Xv2_tr, Xv2_va),
        "te": (te_tr, te_va),
        "mtext": (data.mtext[tr_a], data.mtext[va_a]),
        "svd": (sv_tr, sv_va),
        "shelter": (sh_tr, sh_va),
    }
    return blocks, te_tables


# ---------------------------------------------------------------- teacher
def _ll(y, z) -> float:
    return v2._logloss(np.asarray(y), np.asarray(z))


def _std(X):
    mu, sd = X.mean(0), X.std(0)
    return mu, np.where(sd > 1e-9, sd, 1.0)


def _fit_lr(X, y):
    mu, sd = _std(X)
    with _single_thread():
        clf = LogisticRegression(C=LR_C, max_iter=3000, random_state=SEED).fit((X - mu) / sd, y)
    return clf, mu, sd


def _lr_z(m, X):
    clf, mu, sd = m
    return clf.decision_function((X - mu) / sd)


def fit_teacher(data: V5Data, tr: Sequence[int], Xtr: np.ndarray) -> Dict[str, Any]:
    """HGB + LR blend; iterations, blend weight and Platt chosen on inner group OOF of the train fold.

    Reuses `_inner(data, tr)` (shared with `te_block` and `text_logits_for_fold`,
    matching `v2_train.py`); outer validation remains 100% leak-free. Returns
    the fitted parts and inner-OOF calibrated teacher logits for distillation.
    """
    pos = {g: k for k, g in enumerate(tr)}
    y = data.y[np.asarray(tr)]
    curve = np.zeros(HGB_MAX_ITER)
    staged_all, zlr_all, rows_all = [], [], []
    with _single_thread():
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
STUDENT_BATCH_BLOCKS = ("v2", "te", "mtext", "shelter")  # Batch CSV Triage (no SVD/TF-IDF vocab)
STUDENT_LISTING_BLOCKS = ("v2", "te", "mtext")  # Single-Listing browser mode (shelter-free)
STUDENT_BLOCKS = STUDENT_BATCH_BLOCKS


def block_feature_names(data: V5Data, fams: Sequence[str]) -> List[str]:
    mapping = {
        "v2": list(data.v2_names),
        "te": list(TE_NAMES) + list(FREQ_NAMES),
        "mtext": list(MTEXT_NAMES),
        "shelter": list(SHELTER_NAMES),
    }
    out: List[str] = []
    for fam in fams:
        out.extend(mapping[fam])
    return out


def fit_student(
    X: np.ndarray,
    soft_z: np.ndarray,
    y: np.ndarray,
    inner_folds: Optional[Sequence[Tuple[Sequence[int], Sequence[int]]]] = None,
) -> Dict[str, Any]:
    """Distilled GBDT student with inner-OOF Platt calibration (identity fallback).

    Matches `v2_train.py`: Platt (a, b) is fit on inner-OOF student predictions
    and kept only if its cross-fitted inner-OOF log-loss beats the raw inner-OOF
    predictions by > 1e-6; otherwise falls back to identity (a=0.0, b=1.0).
    """
    X = np.asarray(X, dtype=np.float64)
    soft_z = np.asarray(soft_z, dtype=np.float64)
    y = np.asarray(y, dtype=np.int64)
    with _single_thread():
        folds = list(inner_folds) if inner_folds is not None else []
        if not folds and len(y) >= 10 and len(set(y.tolist())) >= 2:
            for k in (5, 3, 2):
                try:
                    folds = mp.stratified_kfold_indices(y.tolist(), n_splits=k, seed=SEED + 1)
                    break
                except ValueError:
                    continue
        a, b = 0.0, 1.0
        platt_used = False
        raw_loss = float("nan")
        cal_loss = float("nan")
        if folds:
            oof_z = np.zeros(len(y), dtype=np.float64)
            fold_id = np.full(len(y), -1, dtype=np.int64)
            for k, (itr, iva) in enumerate(folds):
                m_k = GradientBoostingRegressor(**STUDENT_PARAMS).fit(X[itr], soft_z[itr])
                oof_z[iva] = m_k.predict(X[iva])
                fold_id[iva] = k
            mask = fold_id >= 0
            z_o, y_o, fid_o = oof_z[mask], y[mask], fold_id[mask]
            raw_loss = _ll(y_o, z_o)
            cal = np.zeros_like(z_o)
            for k in range(len(folds)):
                tr_m = fid_o != k
                va_m = fid_o == k
                if np.any(va_m) and np.any(tr_m):
                    ak, bk = v2._fit_platt(z_o[tr_m], y_o[tr_m])
                    cal[va_m] = ak + bk * z_o[va_m]
            cal_loss = _ll(y_o, cal)
            platt_used = bool(cal_loss < raw_loss - 1e-6)
            if platt_used:
                a, b = v2._fit_platt(z_o, y_o)
        gbr = GradientBoostingRegressor(**STUDENT_PARAMS).fit(X, soft_z)
    return {
        "gbr": gbr,
        "a": float(a),
        "b": float(b),
        "platt_used": platt_used,
        "inner_raw_logloss": raw_loss,
        "inner_platt_logloss": cal_loss,
    }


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
                nodes.append([round(float(t.value[n][0][0]) * gbr.learning_rate, 9)])
            else:
                nodes.append([int(t.feature[n]), float(t.threshold[n]),
                              int(t.children_left[n]), int(t.children_right[n])])
        trees.append(nodes)
    init = float(np.ravel(gbr.init_.predict(np.zeros((1, len(names)))))[0])
    return {
        "features": list(names),
        "compare": "float32(x) <= threshold",
        "init": round(init, 10),
        "trees": trees,
        "platt": [round(float(parts["a"]), 9), round(float(parts["b"]), 9)],
    }


def exported_student_z(art: Mapping[str, Any], x: Sequence[float]) -> float:
    z = float(art["init"])
    for nodes in art["trees"]:
        n = 0
        while len(nodes[n]) == 4:
            f, thr, l, r = nodes[n]
            n = l if vf.fround(float(x[f])) <= thr else r
        z += nodes[n][0]
    return float(art["platt"][0]) + float(art["platt"][1]) * z


def score_exported_artifact(
    art: Mapping[str, Any],
    records: Sequence[Mapping[str, Any]],
    groups: Optional[Sequence[str]] = None,
    shelter_matrix: Optional[np.ndarray] = None,
) -> np.ndarray:
    """End-to-end exported inference: raw records -> exported tables + text_model + trees -> logits."""
    model = art["model"]
    feat_names = model["features"]
    te_tables = art["te_tables"]
    text_art = art["text_model"]
    needs_shelter = any(name in SHELTER_NAMES for name in feat_names)
    sh_mat: Optional[np.ndarray] = None
    if needs_shelter:
        if shelter_matrix is not None:
            sh_mat = np.asarray(shelter_matrix, dtype=np.float64)
        elif groups is not None:
            sh_mat = shelter_features(records, groups, list(range(len(records))))
        else:
            raise ValueError("Shelter-enabled student artifact requires `groups` or `shelter_matrix`.")
    out = np.zeros(len(records), dtype=np.float64)
    for k, rec in enumerate(records):
        stripped = mp.AntiLeakageGuard.strip_leaky_columns(rec)
        norm = vf.normalize_text(stripped.get("Description"))
        t_logit = vf.text_logit_from_artifact(norm, text_art)
        feats = vf.dense_features(stripped, text_logit=t_logit, include_image=False)
        for name, cols in TE_KEYS:
            key = "|".join(_cat_value(stripped, c) for c in cols)
            tinfo = te_tables[name]
            feats[name] = _logit(tinfo["table"].get(key, tinfo["prior"]))
        for name in FREQ_KEYS:
            cols = _TE_KEY_MAP[name]
            key = "|".join(_cat_value(stripped, c) for c in cols)
            lf_name = "lf_" + name[3:]
            feats[lf_name] = math.log1p(te_tables[lf_name].get(key, 0))
        for fname, val in zip(MTEXT_NAMES, mtext_features(stripped)):
            feats[fname] = val
        if sh_mat is not None:
            for fname, val in zip(SHELTER_NAMES, sh_mat[k]):
                feats[fname] = float(val)
        x = [feats[fname] for fname in feat_names]
        out[k] = exported_student_z(model, x)
    return out


def _build_student_artifact(
    sp: Mapping[str, Any],
    names: Sequence[str],
    te_tables: Mapping[str, Any],
    text_art: Mapping[str, Any],
    mode: str,
) -> Dict[str, Any]:
    return {
        "schema": "fur_good_v5_edge_student",
        "mode": mode,
        "uses_shelter_features": any(n in SHELTER_NAMES for n in names),
        "model": export_student(sp, names),
        "te_tables": dict(te_tables),
        "text_model": dict(text_art),
    }


def _e2e_parity_summary(native_z: np.ndarray, exported_z: np.ndarray) -> Dict[str, Any]:
    dz = np.abs(np.asarray(native_z, dtype=np.float64) - np.asarray(exported_z, dtype=np.float64))
    max_dz = float(np.max(dz)) if dz.size else 0.0
    p99_dz = float(np.percentile(dz, 99)) if dz.size else 0.0
    n_gt = int(np.sum(dz > E2E_PARITY_MAX_DZ))
    return {
        "n_rows": int(dz.size),
        "max_abs_dz": max_dz,
        "p99_abs_dz": p99_dz,
        "n_gt_1e4": n_gt,
        "pass_le_1e4": bool(max_dz <= E2E_PARITY_MAX_DZ),
    }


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
    inner_raw = _inner(data, tr)
    pos = {gi: k for k, gi in enumerate(tr)}
    local_inner = [([pos[i] for i in itr], [pos[i] for i in iva]) for itr, iva in inner_raw]
    proof = {"fold": f + 1, "n_train": len(tr), "n_val": len(va), "train_rescuers": len({g[i] for i in tr}),
             "val_rescuers": len({g[i] for i in va}), "shared_rescuers": shared,
             "inner_shared_rescuers_max": max(len({g[i] for i in a} & {g[i] for i in b}) for a, b in inner_raw)}
    log(f"[fold {f + 1}] train={len(tr)} val={len(va)} shared_rescuers={shared}")
    preds: Dict[str, np.ndarray] = {}
    with _single_thread():
        text_tr, text_va, fold_text_model = v2.text_logits_for_fold(data.base, list(tr), list(va), "group")
        if not skip_baseline:
            parts = v2.fit_full_stack(data.base, data.v2_names, list(tr), text_tr, "group")
            preds["v2_full_rerun"] = v2.predict_full_stack(parts, data.base.matrix(data.v2_names, va, text_va))
            log(f"[fold {f + 1}] v2_full_rerun done {time.time() - t0:.0f}s")
    blocks, te_tables = build_blocks(data, tr, va, text_tr, text_va, log=log)
    info: Dict[str, Any] = {"fold": f + 1}
    teachers = {}
    for name, fams in VARIANTS:
        parts = fit_teacher(data, tr, _stack(blocks, fams, 0))
        teachers[name] = parts
        preds[name] = _sig(teacher_z(parts, _stack(blocks, fams, 1)))
        info[name] = {"n_iter": parts["n_iter"], "w_lr": parts["w"]}
    e2e_parity: Optional[Dict[str, Any]] = None
    if f == 0:
        e2e_parity = {"fold": 1, "n_val_rows": len(va)}
        val_records = [data.records[i] for i in va]
        val_groups = [data.groups[i] for i in va]
        text_art = fold_text_model.to_artifact()
    for sname, tname, fams, mode in (
        ("v5_student_listing_only", "v5_t_listing_only", STUDENT_LISTING_BLOCKS, "single_listing"),
        ("v5_student", "v5_teacher", STUDENT_BATCH_BLOCKS, "batch_csv_triage"),
    ):
        sp = fit_student(_stack(blocks, fams, 0), teachers[tname]["oof_z"], data.y[np.asarray(tr)],
                         inner_folds=local_inner)
        Xva_s = _stack(blocks, fams, 1)
        z_va = student_z(sp, Xva_s)
        preds[sname] = _sig(z_va)
        info[sname] = {
            "platt_used": sp["platt_used"],
            "platt_a": round(sp["a"], 6),
            "platt_b": round(sp["b"], 6),
        }
        if f == 0 and e2e_parity is not None:
            art = _build_student_artifact(sp, block_feature_names(data, fams), te_tables, text_art, mode)
            z_exp = score_exported_artifact(
                art,
                val_records,
                groups=val_groups if mode == "batch_csv_triage" else None,
            )
            e2e_parity[sname] = _e2e_parity_summary(z_va, z_exp)
    log(f"[fold {f + 1}] done in {time.time() - t0:.0f}s")
    return {"preds": preds, "info": info, "proof": proof, "e2e_parity": e2e_parity}


_WORKER: Dict[str, Any] = {}


def _worker_init(records, strict_privacy):
    for var in THREAD_ENV_VARS:
        os.environ[var] = "1"
    if _threadpoolctl is not None:
        _threadpoolctl.threadpool_limits(limits=1)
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
    return {
        "splits": splits,
        "oof": oof,
        "fold_info": [results[f]["info"] for f in sorted(results)],
        "overlap_proof": [results[f]["proof"] for f in sorted(results)],
        "e2e_val_parity": results[0]["e2e_parity"],
    }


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
    """Fit both deployable edge students (batch + listing-only) on ALL rows and verify parity."""
    idx = list(range(len(data.records)))
    t0 = time.time()
    inner = _inner(data, idx)
    with _single_thread():
        # text logits for all rows: inner group OOF (training rows of the students)
        oof_text = np.zeros(len(idx))
        for tr, va in inner:
            m = data.base.text_model().fit([data.base.docs[i] for i in tr], [data.labels[i] for i in tr], [data.groups[i] for i in tr])
            oof_text[va] = m.decision_function([data.base.docs[i] for i in va])
        text_model = data.base.text_model().fit(data.base.docs, data.labels, data.groups)
        full_text_logits = text_model.decision_function(data.base.docs)
    Xv2 = data.base.matrix(data.v2_names, idx, oof_text)
    Xv2_eval = data.base.matrix(data.v2_names, idx, full_text_logits)
    te_x, te_eval, tables = te_block(data, idx, idx)
    sv, _ = svd_block(data, idx, idx[:1])
    sh = shelter_features(data.records, data.groups, idx)
    blocks = {"v2": (Xv2, Xv2_eval), "te": (te_x, te_eval), "mtext": (data.mtext, data.mtext),
              "svd": (sv, None), "shelter": (sh, sh)}
    text_art = text_model.to_artifact()
    te_bytes = len(json.dumps(tables, separators=(",", ":"), sort_keys=True).encode())
    text_bytes = len(json.dumps(text_art, separators=(",", ":"), sort_keys=True).encode())

    # End-to-end sample slice (up to 3,000 rows, deterministic head slice)
    eval_n = min(3000, len(data.records))
    eval_records = data.records[:eval_n]
    eval_sh = sh[:eval_n]

    students: Dict[str, Dict[str, Any]] = {}
    artifacts: Dict[str, Dict[str, Any]] = {}
    specs = (
        ("v5_student", "v5_teacher", STUDENT_BATCH_BLOCKS, "batch_csv_triage"),
        ("v5_student_listing_only", "v5_t_listing_only", STUDENT_LISTING_BLOCKS, "single_listing"),
    )
    for sname, tname, fams, mode in specs:
        teacher = fit_teacher(data, idx, _stack(blocks, dict(VARIANTS)[tname], 0))
        Xs = _stack(blocks, fams, 0)
        Xeval = _stack(blocks, fams, 1)[:eval_n]
        names = block_feature_names(data, fams)
        sp = fit_student(Xs, teacher["oof_z"], data.y, inner_folds=inner)
        art = _build_student_artifact(sp, names, tables, text_art, mode)
        js = json.dumps(art, separators=(",", ":"), sort_keys=True)
        native_tree = student_z(sp, Xs[:500])
        exported_tree = np.asarray([exported_student_z(art["model"], x) for x in Xs[:500]])
        native_e2e = student_z(sp, Xeval)
        exported_e2e = score_exported_artifact(
            art,
            eval_records,
            shelter_matrix=eval_sh if mode == "batch_csv_triage" else None,
        )
        sizes = {
            "student_trees_bytes": len(json.dumps(art["model"], separators=(",", ":"), sort_keys=True).encode()),
            "te_tables_bytes": te_bytes,
            "text_model_bytes": text_bytes,
            "total_bytes": len(js.encode()),
        }
        artifacts[sname] = art
        students[sname] = {
            "artifact_json": js,
            "mode": mode,
            "uses_shelter_features": art["uses_shelter_features"],
            "n_features": len(names),
            "sizes": sizes,
            "sha256": hashlib.sha256(js.encode()).hexdigest(),
            "native_vs_export_max_abs_dz": float(np.max(np.abs(native_tree - exported_tree))),
            "e2e_parity": _e2e_parity_summary(native_e2e, exported_e2e),
            "n_trees": len(art["model"]["trees"]),
            "platt_used": sp["platt_used"],
            "platt": art["model"]["platt"],
            "teacher_n_iter": teacher["n_iter"],
            "teacher_w_lr": teacher["w"],
            "under_1mb": sizes["total_bytes"] < STUDENT_BUDGET_BYTES,
        }

    combined = {
        "schema": "fur_good_v5_edge_dual_student",
        "models": {
            "v5_student": artifacts["v5_student"]["model"],
            "v5_student_listing_only": artifacts["v5_student_listing_only"]["model"],
        },
        "te_tables": tables,
        "text_model": text_art,
    }
    combined_js = json.dumps(combined, separators=(",", ":"), sort_keys=True)
    combined_bytes = len(combined_js.encode())
    combined_meta = {
        "schema": combined["schema"],
        "total_bytes": combined_bytes,
        "sha256": hashlib.sha256(combined_js.encode()).hexdigest(),
        "under_1mb": combined_bytes < STUDENT_BUDGET_BYTES,
        "serving_cost": serving_cost(combined_bytes),
    }

    batch = students["v5_student"]
    log(
        f"final students fit in {time.time() - t0:.1f}s; "
        f"batch={batch['sizes']['total_bytes']}B "
        f"listing_only={students['v5_student_listing_only']['sizes']['total_bytes']}B "
        f"combined={combined_bytes}B"
    )
    return {
        # Top-level fields retained for backwards compatibility with callers reading batch student
        "artifact_json": batch["artifact_json"],
        "sizes": batch["sizes"],
        "sha256": batch["sha256"],
        "native_vs_export_max_abs_dz": batch["native_vs_export_max_abs_dz"],
        "e2e_parity": batch["e2e_parity"],
        "n_trees": batch["n_trees"],
        "teacher_n_iter": batch["teacher_n_iter"],
        "teacher_w_lr": batch["teacher_w_lr"],
        "students": students,
        "combined_bundle": combined_meta,
        "combined_artifact_json": combined_js,
    }


def serving_cost(total_bytes: int, mau: int = 1000, sessions_per_user: float = 4.0,
                 cdn_usd_per_gb: float = 0.085) -> Dict[str, Any]:
    """Static CDN egress only (inference runs in the browser). Worst case: no browser cache hits."""
    gb = total_bytes * mau * sessions_per_user / 1e9
    return {"assumptions": {"mau": mau, "loads_per_user_month": sessions_per_user, "cdn_usd_per_gb": cdn_usd_per_gb,
                            "cache_hit_rate": 0.0, "server_compute": "none (client-side inference)"},
            "egress_gb_per_month": round(gb, 4), "usd_per_1000_mau_month": round(gb * cdn_usd_per_gb, 4),
            "github_pages_usd": 0.0}


def main(argv: Optional[Sequence[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="v5 zero-GPU CPU modeling (GroupCV ablation + edge students).")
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
        "local_train_images_present": bool(images),
        "image_features": "fallback: PhotoAmt/VideoAmt only (no local train_images/)" if not images else "present but not used in v5",
        "thread_config": thread_config(),
        "labels": LABELS, "overlap_proof": cv["overlap_proof"], "fold_info": cv["fold_info"],
        "e2e_val_parity": cv["e2e_val_parity"], **summ,
    }
    if not args.skip_final:
        fin = final_student_artifact(data)
        strip_json = lambda d: {k: v for k, v in d.items() if k != "artifact_json"}
        res["final_student"] = {
            k: v for k, v in fin.items() if k not in ("artifact_json", "students", "combined_artifact_json")
        }
        res["final_students"] = {name: strip_json(meta) for name, meta in fin["students"].items()}
        res["serving_cost"] = serving_cost(fin["sizes"]["total_bytes"])
        res["serving_cost_listing_only"] = serving_cost(fin["students"]["v5_student_listing_only"]["sizes"]["total_bytes"])
        res["student_under_1mb"] = bool(
            fin["students"]["v5_student"]["under_1mb"]
            and fin["students"]["v5_student_listing_only"]["under_1mb"]
            and fin["combined_bundle"]["under_1mb"]
        )
    res["elapsed_s"] = round(time.time() - t0, 1)
    args.out_json.write_text(json.dumps(res, indent=2, sort_keys=True), encoding="utf-8")
    for k, st in res["stages"].items():
        print(f"{k:28s} AUC={st['roc_auc']:.4f} Brier={st['brier_score']:.4f} ECE={st['calibration_ece']:.4f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
