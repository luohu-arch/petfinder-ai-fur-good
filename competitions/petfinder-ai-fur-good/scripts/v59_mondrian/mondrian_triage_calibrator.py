"""Item 873 W-PF59-MONDRIAN-CV: Mondrian / Shelter-Size-Stratified Conformal Triage Calibrator.

Pure Python 3.9+ standard library. Offline CPU only, zero network, zero subprocess, zero ID leakage.

Evaluates split-conformal and Mondrian (shelter-size and cohort stratified) conformal predictors under
strict 5-fold GroupKFold by RescuerID on PetFinder train.csv (read-only). Raw PetID and RescuerID values
are never stored in outputs, printed, or logged; RescuerID is hashed with SHA-256 in memory solely to
form deterministic, leak-free GroupKFold partitions and observable intake-volume shelter tiers.

Arms evaluated on identical 5-fold GroupKFold splits and base tabular Ridge predictor:
  * baseline_abs               : PACK847 global absolute split-conformal (|y - yhat|)
  * baseline_norm              : PACK847 global normalized split-conformal (|y - yhat| / sigma(x))
  * mondrian_tier              : Mondrian stratified by shelter intake-volume tier
                                 (singleton / small / medium / large) with shrinkage to global
  * mondrian_tier_type_age     : Mondrian stratified by (shelter_tier, type_age) with hierarchical
                                 shrinkage toward parent shelter_tier -> global
  * mondrian_tier_photo_health : Mondrian stratified by (shelter_tier, photo_health) with hierarchical
                                 shrinkage toward parent shelter_tier -> global
  * mondrian_adaptive          : Mondrian shelter-tier + heteroscedastic normalized residual ablation

CLI:
  --eval --train-csv PATH --alpha 0.10 [--seed 873] [--min-group-n 30]
  --selftest [--seed 873] [--alpha 0.10] [--min-group-n 30]

Exit codes:
  0 : OK (sorted-key pure-ASCII JSON on stdout)
  2 : Refused input (one "REFUSED: <reason>" line on stderr, empty stdout)
"""

import argparse
import array
import collections
import csv
import hashlib
import json
import math
import os
import sys

SCHEMA_EVAL = "pf59-mondrian-triage-eval-v1"
SCHEMA_SELFTEST = "pf59-mondrian-triage-selftest-v1"
N_FOLDS = 5
RIDGE_LAMBDA = 10.0
DIFF_LAMBDA = 20.0
LS_LAMBDA = 10.0
SIGMA_FLOOR = 0.25
DEFAULT_SEED = 873
DEFAULT_MIN_GROUP_N = 30
SHELTER_TIERS = ("singleton", "small", "medium", "large")
TYPE_AGE_COHORTS = ("cat_adult", "cat_young", "dog_adult", "dog_young")
PHOTO_HEALTH_COHORTS = ("health_issue", "healthy_photo", "no_photo")
URGENCY_TIERS = (("CRITICAL", 0.10), ("HIGH", 0.20), ("STANDARD", 0.70))
REQUIRED_CSV_COLUMNS = (
    "Type", "Name", "Age", "Breed1", "Breed2", "Gender", "MaturitySize", "FurLength",
    "Vaccinated", "Dewormed", "Sterilized", "Health", "Quantity", "Fee", "RescuerID",
    "VideoAmt", "Description", "PetID", "PhotoAmt", "AdoptionSpeed",
)
FEATURE_NAMES = (
    "log1p_age", "is_baby_le3m", "is_senior_ge24m", "is_dog", "is_mixed_breed",
    "is_male", "is_group_gender", "maturity_size", "fur_length", "vaccinated_yes",
    "vaccinated_unknown", "dewormed_yes", "sterilized_yes", "sterilized_unknown",
    "health_issue", "log1p_quantity", "log1p_fee", "has_fee", "log1p_photo_amt",
    "no_photo", "has_video", "log1p_desc_words", "log1p_desc_chars", "has_name",
    "log1p_shelter_volume", "tier_singleton", "tier_large",
)
ARM_NAMES = (
    "baseline_abs",
    "baseline_norm",
    "mondrian_tier",
    "mondrian_tier_type_age",
    "mondrian_tier_photo_health",
    "mondrian_adaptive",
)


class Refused(Exception):
    """Raised on invalid CLI arguments or unreadable input; mapped to exit code 2."""


class _StrictParser(argparse.ArgumentParser):
    """ArgumentParser that refuses unknown flags and parse errors with empty stdout and rc=2."""

    def error(self, message):
        raise Refused(message)


def _r4(val):
    return round(float(val), 4)


def _mean(vals):
    n = len(vals)
    if n == 0:
        return 0.0
    return math.fsum(vals) / float(n)


def shelter_tier_for_count(count):
    """Map observable shelter listing volume (zero target info) to discrete tier."""
    if count <= 1:
        return "singleton"
    if count <= 5:
        return "small"
    if count <= 20:
        return "medium"
    return "large"


def _hash_group(seed, raw_rescuer_id):
    """One-way in-memory SHA-256 hash of RescuerID for GroupKFold assignment (never emitted)."""
    payload = ("%d|%s" % (seed, raw_rescuer_id)).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def _parse_float(raw, field):
    try:
        v = float(raw)
    except (TypeError, ValueError):
        raise Refused("non-numeric value in column %s" % field)
    if not math.isfinite(v):
        raise Refused("non-finite value in column %s" % field)
    return v


def _parse_int(raw, field):
    v = _parse_float(raw, field)
    iv = int(round(v))
    if abs(v - float(iv)) > 1e-6:
        raise Refused("non-integer value in column %s" % field)
    return iv


def load_train_csv(csv_path, seed):
    """Two-pass read-only stream of train.csv into compact array-backed numeric records.

    Raw PetID and RescuerID strings are discarded immediately and never stored.
    Each record is a tuple: (group_idx, shelter_tier_idx, type_age_idx, photo_health_idx, x_arr, y_int).
    """
    if not os.path.isfile(csv_path):
        raise Refused("train-csv path does not exist or is not a regular file")
    tier_to_idx = {t: i for i, t in enumerate(SHELTER_TIERS)}
    ta_to_idx = {c: i for i, c in enumerate(TYPE_AGE_COHORTS)}
    ph_to_idx = {c: i for i, c in enumerate(PHOTO_HEALTH_COHORTS)}

    # Pass 1: validate header and count hashed RescuerIDs without retaining text rows.
    group_counts = collections.Counter()
    try:
        with open(csv_path, "r", encoding="utf-8", newline="") as fh:
            reader = csv.DictReader(fh)
            if reader.fieldnames is None:
                raise Refused("train-csv is empty or missing header")
            missing = [c for c in REQUIRED_CSV_COLUMNS if c not in reader.fieldnames]
            if missing:
                raise Refused("train-csv missing required columns: %s" % ",".join(missing))
            for row in reader:
                rid = row["RescuerID"]
                if not rid:
                    raise Refused("train-csv contains empty RescuerID")
                group_counts[_hash_group(seed, rid)] += 1
    except OSError as exc:
        raise Refused("cannot read train-csv: %s" % exc.strerror)
    except UnicodeDecodeError:
        raise Refused("train-csv is not valid UTF-8")

    n_groups = len(group_counts)
    if n_groups < N_FOLDS:
        raise Refused("train-csv has fewer than %d unique RescuerIDs" % N_FOLDS)

    sorted_hashes = sorted(group_counts.keys())
    hash_to_idx = {h: idx for idx, h in enumerate(sorted_hashes)}
    idx_counts = [group_counts[h] for h in sorted_hashes]
    del sorted_hashes
    del group_counts

    # Pass 2: stream numeric features directly into compact double arrays.
    records = []
    tier_row_counts = [0] * len(SHELTER_TIERS)
    try:
        with open(csv_path, "r", encoding="utf-8", newline="") as fh:
            reader = csv.DictReader(fh)
            for row in reader:
                gidx = hash_to_idx[_hash_group(seed, row["RescuerID"])]
                cnt = idx_counts[gidx]
                tier = shelter_tier_for_count(cnt)
                t_idx = tier_to_idx[tier]
                tier_row_counts[t_idx] += 1

                age = max(0.0, _parse_float(row["Age"], "Age"))
                ptype = _parse_int(row["Type"], "Type")
                is_dog = 1.0 if ptype == 1 else 0.0
                breed1 = _parse_int(row["Breed1"], "Breed1")
                breed2 = _parse_int(row["Breed2"], "Breed2")
                is_mixed = 1.0 if (breed1 == 307 or breed2 > 0) else 0.0
                gender = _parse_int(row["Gender"], "Gender")
                is_male = 1.0 if gender == 1 else 0.0
                is_group_gender = 1.0 if gender == 3 else 0.0
                mat = _parse_float(row["MaturitySize"], "MaturitySize")
                fur = _parse_float(row["FurLength"], "FurLength")
                vacc_code = _parse_int(row["Vaccinated"], "Vaccinated")
                vacc = 1.0 if vacc_code == 1 else 0.0
                vacc_unk = 1.0 if vacc_code == 3 else 0.0
                deworm = 1.0 if _parse_int(row["Dewormed"], "Dewormed") == 1 else 0.0
                ster_code = _parse_int(row["Sterilized"], "Sterilized")
                ster = 1.0 if ster_code == 1 else 0.0
                ster_unk = 1.0 if ster_code == 3 else 0.0
                health_code = _parse_int(row["Health"], "Health")
                health_issue = 1.0 if health_code > 1 else 0.0
                qty = max(0.0, _parse_float(row["Quantity"], "Quantity"))
                fee = max(0.0, _parse_float(row["Fee"], "Fee"))
                photo = max(0.0, _parse_float(row["PhotoAmt"], "PhotoAmt"))
                video = max(0.0, _parse_float(row["VideoAmt"], "VideoAmt"))
                desc = row["Description"] or ""
                desc_words = float(len(desc.split())) if desc else 0.0
                desc_chars = float(len(desc))
                name_clean = (row["Name"] or "").strip()
                has_name = 1.0 if (name_clean and not name_clean.lower().startswith("no name")) else 0.0
                y = _parse_int(row["AdoptionSpeed"], "AdoptionSpeed")
                if y < 0 or y > 4:
                    raise Refused("AdoptionSpeed outside {0,1,2,3,4}")
                age_bucket = "young" if age <= 6.0 else "adult"
                ta_idx = ta_to_idx[("dog_" if is_dog > 0.5 else "cat_") + age_bucket]
                if health_code > 1:
                    ph_idx = ph_to_idx["health_issue"]
                elif photo <= 0.0:
                    ph_idx = ph_to_idx["no_photo"]
                else:
                    ph_idx = ph_to_idx["healthy_photo"]

                x = array.array("d", (
                    math.log1p(age),
                    1.0 if age <= 3.0 else 0.0,
                    1.0 if age >= 24.0 else 0.0,
                    is_dog, is_mixed, is_male, is_group_gender, mat, fur,
                    vacc, vacc_unk, deworm, ster, ster_unk, health_issue,
                    math.log1p(qty),
                    math.log1p(fee),
                    1.0 if fee > 0.0 else 0.0,
                    math.log1p(photo),
                    1.0 if photo <= 0.0 else 0.0,
                    1.0 if video > 0.0 else 0.0,
                    math.log1p(desc_words),
                    math.log1p(desc_chars),
                    has_name,
                    math.log1p(float(cnt)),
                    1.0 if t_idx == 0 else 0.0,
                    1.0 if t_idx == 3 else 0.0,
                ))
                records.append((gidx, t_idx, ta_idx, ph_idx, x, y))
    except OSError as exc:
        raise Refused("cannot read train-csv: %s" % exc.strerror)
    except UnicodeDecodeError:
        raise Refused("train-csv is not valid UTF-8")

    meta = {
        "n_rows": len(records),
        "n_unique_rescuers": n_groups,
        "tier_row_counts": {t: tier_row_counts[i] for i, t in enumerate(SHELTER_TIERS)},
    }
    return records, idx_counts, meta


def assign_group_kfold(group_counts, n_folds=N_FOLDS, seed=DEFAULT_SEED):
    """Assign each group index to exactly one fold in 0..n_folds-1 (tier-stratified, size-balanced).

    Deterministic across Python versions using SHA-256 tie keys and greedy min-load assignment.
    """
    if len(group_counts) < n_folds:
        raise Refused("fewer groups than folds")
    by_tier = collections.defaultdict(list)
    for gidx, cnt in enumerate(group_counts):
        tier = shelter_tier_for_count(cnt)
        tie = hashlib.sha256(("%d|%d" % (seed, gidx)).encode("ascii")).hexdigest()
        by_tier[tier].append((cnt, tie, gidx))

    fold_of = [0] * len(group_counts)
    fold_rows = [0] * n_folds
    fold_perm = sorted(
        range(n_folds),
        key=lambda f: hashlib.sha256(("%d|fold|%d" % (seed, f)).encode("ascii")).hexdigest(),
    )
    fold_rank = {f: rank for rank, f in enumerate(fold_perm)}

    for tier in ("large", "medium", "small", "singleton"):
        items = sorted(by_tier[tier], key=lambda kv: (-kv[0], kv[1]))
        tier_rows = [0] * n_folds
        for cnt, _, gidx in items:
            best = min(range(n_folds), key=lambda f: (tier_rows[f], fold_rows[f], fold_rank[f]))
            fold_of[gidx] = best
            tier_rows[best] += cnt
            fold_rows[best] += cnt
    return fold_of


def solve_linear(a_mat, b_vec):
    """Gaussian elimination with partial pivoting for a small dense linear system."""
    n = len(b_vec)
    m = [list(a_mat[i]) + [b_vec[i]] for i in range(n)]
    for col in range(n):
        piv = max(range(col, n), key=lambda r: abs(m[r][col]))
        m[col], m[piv] = m[piv], m[col]
        pv = m[col][col]
        if abs(pv) < 1e-12:
            raise ValueError("singular linear system")
        for r in range(n):
            if r != col:
                fac = m[r][col] / pv
                if fac:
                    for c in range(col, n + 1):
                        m[r][c] -= fac * m[col][c]
    return [m[i][n] / m[i][i] for i in range(n)]


def _standardize_columns(xs):
    """Compute column means, sds, and array-backed standardized columns (low peak RSS)."""
    n = len(xs)
    d = len(xs[0])
    mu = [math.fsum(x[j] for x in xs) / float(n) for j in range(d)]
    sd = []
    zcols = []
    for j in range(d):
        mj = mu[j]
        var = math.fsum((x[j] - mj) ** 2 for x in xs) / float(n)
        sj = math.sqrt(var) if var > 1e-12 else 1.0
        sd.append(sj)
        inv_s = 1.0 / sj
        zcols.append(array.array("d", ((x[j] - mj) * inv_s for x in xs)))
    return mu, sd, zcols


class RidgeModel(object):
    """Standardized ridge regression with unpenalized intercept using math.fsum for float parity."""

    def __init__(self):
        self.mu = []
        self.sd = []
        self.b0 = 0.0
        self.w = []

    def fit(self, xs, ys, lam=RIDGE_LAMBDA, precomputed=None):
        n = len(xs)
        d = len(xs[0])
        if precomputed is None:
            self.mu, self.sd, zcols = _standardize_columns(xs)
        else:
            self.mu, self.sd, zcols = precomputed
        self.b0 = math.fsum(ys) / float(n)
        ycent = array.array("d", (y - self.b0 for y in ys))
        a_mat = [[0.0] * d for _ in range(d)]
        b_vec = [0.0] * d
        for p in range(d):
            zp = zcols[p]
            b_vec[p] = math.fsum(zp[i] * ycent[i] for i in range(n))
            for q in range(p, d):
                zq = zcols[q]
                val = math.fsum(zp[i] * zq[i] for i in range(n))
                if p == q:
                    val += lam
                a_mat[p][q] = val
                a_mat[q][p] = val
        self.w = solve_linear(a_mat, b_vec)
        return self

    def predict(self, x):
        return self.b0 + math.fsum(
            self.w[j] * (x[j] - self.mu[j]) / self.sd[j] for j in range(len(self.w))
        )


def _sigmoid(z):
    if z >= 0.0:
        return 1.0 / (1.0 + math.exp(-z))
    ez = math.exp(z)
    return ez / (1.0 + ez)


class LogisticModel(object):
    """L2-regularized binary logistic regression fit via Newton-IRLS with math.fsum."""

    def __init__(self):
        self.mu = []
        self.sd = []
        self.w = []

    def fit(self, xs, ys, lam=LS_LAMBDA, max_iter=8, precomputed=None):
        n = len(xs)
        d = len(xs[0])
        if precomputed is None:
            self.mu, self.sd, zcols = _standardize_columns(xs)
        else:
            self.mu, self.sd, zcols = precomputed
        w = [0.0] * (d + 1)
        p0 = min(0.999, max(0.001, math.fsum(ys) / float(n)))
        w[d] = math.log(p0 / (1.0 - p0))
        ps = array.array("d", [0.0]) * n
        ws = array.array("d", [0.0]) * n
        for _ in range(max_iter):
            wd = w[d]
            for i in range(n):
                eta = wd + math.fsum(w[j] * zcols[j][i] for j in range(d))
                p = _sigmoid(eta)
                ps[i] = p
                ws[i] = max(1e-6, p * (1.0 - p))
            grad = [0.0] * (d + 1)
            hess = [[0.0] * (d + 1) for _ in range(d + 1)]
            for p in range(d):
                zp = zcols[p]
                grad[p] = math.fsum((ps[i] - ys[i]) * zp[i] for i in range(n)) + lam * w[p]
                for q in range(p, d):
                    zq = zcols[q]
                    val = math.fsum(ws[i] * zp[i] * zq[i] for i in range(n))
                    if p == q:
                        val += lam
                    hess[p][q] = val
                    hess[q][p] = val
                hpd = math.fsum(ws[i] * zp[i] for i in range(n))
                hess[p][d] = hpd
                hess[d][p] = hpd
            grad[d] = math.fsum(ps[i] - ys[i] for i in range(n))
            hess[d][d] = math.fsum(ws) + 1e-6
            delta = solve_linear(hess, grad)
            for j in range(d + 1):
                w[j] -= delta[j]
            if math.fsum(abs(v) for v in delta) < 1e-5:
                break
        self.w = w
        return self

    def predict_proba(self, x):
        d = len(self.mu)
        eta = self.w[d] + math.fsum(self.w[j] * (x[j] - self.mu[j]) / self.sd[j] for j in range(d))
        return _sigmoid(eta)


def conformal_quantile(scores, alpha):
    """Exact finite-sample split-conformal quantile: ceil((n + 1)(1 - alpha))-th smallest score.

    Returns float('inf') when n == 0 or the required rank exceeds n.
    """
    n = len(scores)
    if n == 0:
        return float("inf")
    rank = int(math.ceil((n + 1) * (1.0 - alpha) - 1e-12))
    if rank < 1:
        rank = 1
    if rank > n:
        return float("inf")
    return sorted(scores)[rank - 1]


def hierarchical_conformal_quantile(scores, alpha, parent_q, min_group_n):
    """Compute subgroup conformal quantile with hierarchical shrinkage toward parent_q.

    Returns (quantile, shrunk_bool, fallback_only_bool):
      - If n == 0 or finite-sample rank exceeds n: falls back to parent_q (shrunk=True, fallback_only=True).
      - If 0 < n < min_group_n and finite rank exists: linear shrinkage w * q_sub + (1 - w) * parent_q
        with w = n / min_group_n (shrunk=True, fallback_only=False).
      - If n >= min_group_n: exact subgroup conformal quantile (shrunk=False, fallback_only=False).
    """
    n = len(scores)
    q_sub = conformal_quantile(scores, alpha)
    if n == 0 or not math.isfinite(q_sub):
        return parent_q, True, True
    if n < min_group_n:
        w = float(n) / float(min_group_n)
        return w * q_sub + (1.0 - w) * parent_q, True, False
    return q_sub, False, False


def quadratic_weighted_kappa(y_true, y_pred, n_classes=5):
    """Compute ordinal Quadratic Weighted Kappa (QWK) on integer classes 0..n_classes-1."""
    n = len(y_true)
    if n == 0:
        return 0.0
    conf = [[0] * n_classes for _ in range(n_classes)]
    hist_t = [0] * n_classes
    hist_p = [0] * n_classes
    for yt, yp in zip(y_true, y_pred):
        conf[yt][yp] += 1
        hist_t[yt] += 1
        hist_p[yp] += 1
    denom_scale = float((n_classes - 1) ** 2)
    num_terms = []
    den_terms = []
    for i in range(n_classes):
        for j in range(n_classes):
            w = float((i - j) ** 2) / denom_scale
            num_terms.append(w * float(conf[i][j]))
            den_terms.append(w * float(hist_t[i] * hist_p[j]) / float(n))
    den = math.fsum(den_terms)
    if den <= 1e-12:
        return 0.0
    return 1.0 - (math.fsum(num_terms) / den)


def brier_score(probs, y_bin):
    """Binary Brier score using math.fsum."""
    if not probs:
        return 0.0
    return math.fsum((p - y) ** 2 for p, y in zip(probs, y_bin)) / float(len(probs))


def expected_calibration_error(probs, y_bin, n_bins=10):
    """Equal-width 10-bin Expected Calibration Error (ECE) using math.fsum."""
    n = len(probs)
    if n == 0:
        return 0.0
    bin_acc = [[] for _ in range(n_bins)]
    bin_conf = [[] for _ in range(n_bins)]
    for p, y in zip(probs, y_bin):
        idx = int(p * n_bins)
        if idx >= n_bins:
            idx = n_bins - 1
        if idx < 0:
            idx = 0
        bin_acc[idx].append(y)
        bin_conf[idx].append(p)
    parts = []
    for b in range(n_bins):
        nb = len(bin_acc[b])
        if nb > 0:
            parts.append((float(nb) / float(n)) * abs(_mean(bin_acc[b]) - _mean(bin_conf[b])))
    return math.fsum(parts)


def _fit_prior_cutpoints(tr_preds, tr_ys, n_classes=5):
    """Fit 4 ordinal thresholds on proper-train predictions matching proper-train class priors."""
    ordered = sorted(tr_preds)
    n = len(ordered)
    counts = [0] * n_classes
    for y in tr_ys:
        counts[y] += 1
    cuts = []
    cum = 0
    for c in range(n_classes - 1):
        cum += counts[c]
        idx = min(n - 1, max(0, cum - 1))
        cuts.append(ordered[idx])
    return cuts


def _apply_cutpoints(yhat, cuts):
    cls = 0
    for ct in cuts:
        if yhat > ct:
            cls += 1
    return cls


def _discrete_set_size(lo, hi):
    """Count integer AdoptionSpeed classes c in {0,1,2,3,4} covered by [lo, hi]."""
    c_lo = max(0, int(math.ceil(lo - 1e-12)))
    c_hi = min(4, int(math.floor(hi + 1e-12)))
    return max(0, c_hi - c_lo + 1)


def _queue_metrics_from_array(scores_arr, long_flags):
    """Assign CRITICAL (top 10%), HIGH (next 20%), STANDARD (70%) and compute precision/recall."""
    n = len(scores_arr)
    order = sorted(range(n), key=lambda idx: (-scores_arr[idx], idx))
    cut_c = int(round(n * URGENCY_TIERS[0][1]))
    cut_h = cut_c + int(round(n * URGENCY_TIERS[1][1]))
    n_long = sum(1 for v in long_flags if v)
    crit_hits = 0
    flag_hits = 0
    for pos, idx in enumerate(order):
        if pos < cut_c:
            if long_flags[idx]:
                crit_hits += 1
                flag_hits += 1
        elif pos < cut_h:
            if long_flags[idx]:
                flag_hits += 1
    return {
        "critical_precision_long_stay": _r4(float(crit_hits) / float(max(1, cut_c))),
        "recall_long_stay_in_critical_high": _r4(float(flag_hits) / float(max(1, n_long))),
        "tier_counts": {
            "CRITICAL": cut_c,
            "HIGH": max(0, cut_h - cut_c),
            "STANDARD": max(0, n - cut_h),
        },
    }


def evaluate_records(records, group_counts, alpha=0.10, seed=DEFAULT_SEED,
                     min_group_n=DEFAULT_MIN_GROUP_N, source_label="train_csv"):
    """Run strict 5-fold GroupKFold evaluation of baseline vs Mondrian vs adaptive arms."""
    fold_of = assign_group_kfold(group_counts, n_folds=N_FOLDS, seed=seed)
    by_fold = [[] for _ in range(N_FOLDS)]
    fold_group_sets = [set() for _ in range(N_FOLDS)]
    tier_row_counts = [0] * len(SHELTER_TIERS)
    ta_row_counts = [0] * len(TYPE_AGE_COHORTS)
    ph_row_counts = [0] * len(PHOTO_HEALTH_COHORTS)
    for rec in records:
        f = fold_of[rec[0]]
        by_fold[f].append(rec)
        fold_group_sets[f].add(rec[0])
        tier_row_counts[rec[1]] += 1
        ta_row_counts[rec[2]] += 1
        ph_row_counts[rec[3]] += 1

    # Verify strict zero-overlap GroupKFold invariant before fitting.
    overlap_pairs = 0
    for i in range(N_FOLDS):
        for j in range(i + 1, N_FOLDS):
            if fold_group_sets[i] & fold_group_sets[j]:
                overlap_pairs += 1
    if overlap_pairs != 0:
        raise RuntimeError("GroupKFold leakage detected")

    n_total = len(records)
    n_tiers = len(SHELTER_TIERS)
    n_ta = len(TYPE_AGE_COHORTS)
    n_ph = len(PHOTO_HEALTH_COHORTS)

    shrink_stats = {
        a: {"total_cells": 0, "shrinkage_activations": 0, "fallback_only_activations": 0}
        for a in ARM_NAMES
    }
    # Compact fold-level exact fsum accumulators (avoids storing 6 x 15k boxed float lists).
    arm_cov_fsums = {a: [] for a in ARM_NAMES}
    arm_wid_fsums = {a: [] for a in ARM_NAMES}
    arm_set_fsums = {a: [] for a in ARM_NAMES}
    arm_tier_hits = {a: [0] * n_tiers for a in ARM_NAMES}
    arm_ta_hits = {a: [0] * n_ta for a in ARM_NAMES}
    arm_ph_hits = {a: [0] * n_ph for a in ARM_NAMES}

    oof_y = array.array("b")
    oof_cls_prior = array.array("b")
    oof_cls_round = array.array("b")
    oof_yhat = array.array("d")
    oof_p_ridge = array.array("d")
    oof_p_logreg = array.array("d")
    oof_y4 = array.array("d")
    oof_upper_bnorm = array.array("d")
    oof_upper_mtier = array.array("d")
    oof_upper_madapt = array.array("d")
    mae_fsums = []
    fold_summaries = []

    for k in range(N_FOLDS):
        te = by_fold[k]
        ca_idx = (k + 1) % N_FOLDS
        ca = by_fold[ca_idx]
        tr = [r for j in range(N_FOLDS) if j not in (k, ca_idx) for r in by_fold[j]]

        tr_x = [r[4] for r in tr]
        tr_y_float = [float(r[5]) for r in tr]
        tr_y_int = [r[5] for r in tr]
        tr_y4 = [1.0 if r[5] == 4 else 0.0 for r in tr]

        # Standardize proper-train features once and reuse across Ridge, Diff, LS-Ridge, and LogReg.
        pre = _standardize_columns(tr_x)
        base_model = RidgeModel().fit(tr_x, tr_y_float, lam=RIDGE_LAMBDA, precomputed=pre)
        tr_preds = [min(4.0, max(0.0, base_model.predict(x))) for x in tr_x]
        tr_res = [abs(yf - yh) for yf, yh in zip(tr_y_float, tr_preds)]
        diff_model = RidgeModel().fit(tr_x, tr_res, lam=DIFF_LAMBDA, precomputed=pre)
        ls_ridge = RidgeModel().fit(tr_x, tr_y4, lam=DIFF_LAMBDA, precomputed=pre)
        ls_logreg = LogisticModel().fit(tr_x, tr_y4, lam=LS_LAMBDA, precomputed=pre)
        cuts = _fit_prior_cutpoints(tr_preds, tr_y_int)
        del pre, tr_x, tr_y_float, tr_y_int, tr_y4, tr_preds, tr_res

        def sigma_fn(x, dm=diff_model):
            return max(SIGMA_FLOOR, dm.predict(x))

        ca_abs = []
        ca_norm = []
        ca_abs_tier = [[] for _ in range(n_tiers)]
        ca_norm_tier = [[] for _ in range(n_tiers)]
        ca_abs_ta = [[[] for _ in range(n_ta)] for _ in range(n_tiers)]
        ca_abs_ph = [[[] for _ in range(n_ph)] for _ in range(n_tiers)]

        for r in ca:
            yh = min(4.0, max(0.0, base_model.predict(r[4])))
            err = abs(float(r[5]) - yh)
            sg = sigma_fn(r[4])
            nerr = err / sg
            ca_abs.append(err)
            ca_norm.append(nerr)
            ca_abs_tier[r[1]].append(err)
            ca_norm_tier[r[1]].append(nerr)
            ca_abs_ta[r[1]][r[2]].append(err)
            ca_abs_ph[r[1]][r[3]].append(err)

        qg_abs = conformal_quantile(ca_abs, alpha)
        qg_norm = conformal_quantile(ca_norm, alpha)
        if not math.isfinite(qg_abs) or not math.isfinite(qg_norm):
            raise Refused("alpha too small for calibration fold size (infinite global quantile)")

        qt_abs = [0.0] * n_tiers
        qt_norm = [0.0] * n_tiers
        for ti in range(n_tiers):
            q_val, shrunk, fb = hierarchical_conformal_quantile(
                ca_abs_tier[ti], alpha, qg_abs, min_group_n
            )
            qt_abs[ti] = q_val
            shrink_stats["mondrian_tier"]["total_cells"] += 1
            if shrunk:
                shrink_stats["mondrian_tier"]["shrinkage_activations"] += 1
            if fb:
                shrink_stats["mondrian_tier"]["fallback_only_activations"] += 1

            qn_val, n_shrunk, n_fb = hierarchical_conformal_quantile(
                ca_norm_tier[ti], alpha, qg_norm, min_group_n
            )
            qt_norm[ti] = qn_val
            shrink_stats["mondrian_adaptive"]["total_cells"] += 1
            if n_shrunk:
                shrink_stats["mondrian_adaptive"]["shrinkage_activations"] += 1
            if n_fb:
                shrink_stats["mondrian_adaptive"]["fallback_only_activations"] += 1

        qta_abs = [[0.0] * n_ta for _ in range(n_tiers)]
        for ti in range(n_tiers):
            for ci in range(n_ta):
                q_val, shrunk, fb = hierarchical_conformal_quantile(
                    ca_abs_ta[ti][ci], alpha, qt_abs[ti], min_group_n
                )
                qta_abs[ti][ci] = q_val
                shrink_stats["mondrian_tier_type_age"]["total_cells"] += 1
                if shrunk:
                    shrink_stats["mondrian_tier_type_age"]["shrinkage_activations"] += 1
                if fb:
                    shrink_stats["mondrian_tier_type_age"]["fallback_only_activations"] += 1

        qph_abs = [[0.0] * n_ph for _ in range(n_tiers)]
        for ti in range(n_tiers):
            for ci in range(n_ph):
                q_val, shrunk, fb = hierarchical_conformal_quantile(
                    ca_abs_ph[ti][ci], alpha, qt_abs[ti], min_group_n
                )
                qph_abs[ti][ci] = q_val
                shrink_stats["mondrian_tier_photo_health"]["total_cells"] += 1
                if shrunk:
                    shrink_stats["mondrian_tier_photo_health"]["shrinkage_activations"] += 1
                if fb:
                    shrink_stats["mondrian_tier_photo_health"]["fallback_only_activations"] += 1

        fold_summaries.append({
            "fold": k,
            "n_train": len(tr),
            "n_cal": len(ca),
            "n_test": len(te),
            "n_rescuers_test": len(fold_group_sets[k]),
            "q_global_abs": _r4(qg_abs),
            "q_global_norm": _r4(qg_norm),
            "q_tier_abs": {SHELTER_TIERS[i]: _r4(qt_abs[i]) for i in range(n_tiers)},
            "q_tier_norm": {SHELTER_TIERS[i]: _r4(qt_norm[i]) for i in range(n_tiers)},
        })

        fold_cov_hits = {a: 0 for a in ARM_NAMES}
        fold_wids = {a: [] for a in ARM_NAMES}
        fold_sets = {a: 0 for a in ARM_NAMES}
        fold_maes = []

        for r in te:
            ti, tai, phi, x, y = r[1], r[2], r[3], r[4], r[5]
            yh = min(4.0, max(0.0, base_model.predict(x)))
            sg = sigma_fn(x)
            oof_y.append(y)
            oof_yhat.append(yh)
            oof_cls_prior.append(_apply_cutpoints(yh, cuts))
            oof_cls_round.append(min(4, max(0, int(round(yh)))))
            oof_p_ridge.append(min(1.0, max(0.0, ls_ridge.predict(x))))
            oof_p_logreg.append(ls_logreg.predict_proba(x))
            oof_y4.append(1.0 if y == 4 else 0.0)
            fold_maes.append(abs(float(y) - yh))

            radii = (
                qg_abs,
                qg_norm * sg,
                qt_abs[ti],
                qta_abs[ti][tai],
                qph_abs[ti][phi],
                qt_norm[ti] * sg,
            )
            oof_upper_bnorm.append(yh + radii[1])
            oof_upper_mtier.append(yh + radii[2])
            oof_upper_madapt.append(yh + radii[5])

            yf = float(y)
            for arm, rad in zip(ARM_NAMES, radii):
                lo = max(0.0, yh - rad)
                hi = min(4.0, yh + rad)
                if lo <= yf <= hi:
                    fold_cov_hits[arm] += 1
                    arm_tier_hits[arm][ti] += 1
                    arm_ta_hits[arm][tai] += 1
                    arm_ph_hits[arm][phi] += 1
                fold_wids[arm].append(hi - lo)
                fold_sets[arm] += _discrete_set_size(lo, hi)

        mae_fsums.append(math.fsum(fold_maes))
        for arm in ARM_NAMES:
            arm_cov_fsums[arm].append(float(fold_cov_hits[arm]))
            arm_wid_fsums[arm].append(math.fsum(fold_wids[arm]))
            arm_set_fsums[arm].append(float(fold_sets[arm]))

    target = round(1.0 - alpha, 6)
    arms_out = {}
    for arm in ARM_NAMES:
        per_tier = {
            SHELTER_TIERS[i]: _r4(float(arm_tier_hits[arm][i]) / float(tier_row_counts[i]))
            for i in range(n_tiers) if tier_row_counts[i] > 0
        }
        per_ta = {
            TYPE_AGE_COHORTS[i]: _r4(float(arm_ta_hits[arm][i]) / float(ta_row_counts[i]))
            for i in range(n_ta) if ta_row_counts[i] > 0
        }
        per_ph = {
            PHOTO_HEALTH_COHORTS[i]: _r4(float(arm_ph_hits[arm][i]) / float(ph_row_counts[i]))
            for i in range(n_ph) if ph_row_counts[i] > 0
        }
        worst_tier_k, worst_tier_v = min(per_tier.items(), key=lambda kv: (kv[1], kv[0]))
        all_cohorts = {}
        for k_ta, v_ta in per_ta.items():
            all_cohorts["type_age:" + k_ta] = v_ta
        for k_ph, v_ph in per_ph.items():
            all_cohorts["photo_health:" + k_ph] = v_ph
        worst_cohort_k, worst_cohort_v = min(all_cohorts.items(), key=lambda kv: (kv[1], kv[0]))
        worst_ta_k, worst_ta_v = min(per_ta.items(), key=lambda kv: (kv[1], kv[0]))
        worst_ph_k, worst_ph_v = min(per_ph.items(), key=lambda kv: (kv[1], kv[0]))

        below_target = {}
        for t_name, t_cov in sorted(per_tier.items()):
            if t_cov < target:
                below_target["shelter_tier:" + t_name] = t_cov
        for c_name, c_cov in sorted(all_cohorts.items()):
            if c_cov < target:
                below_target[c_name] = c_cov

        arms_out[arm] = {
            "overall_coverage": _r4(math.fsum(arm_cov_fsums[arm]) / float(n_total)),
            "mean_interval_width_classes": _r4(math.fsum(arm_wid_fsums[arm]) / float(n_total)),
            "mean_discrete_set_size": _r4(math.fsum(arm_set_fsums[arm]) / float(n_total)),
            "per_shelter_tier_coverage": per_tier,
            "worst_shelter_tier": worst_tier_k,
            "worst_shelter_tier_coverage": worst_tier_v,
            "per_type_age_coverage": per_ta,
            "worst_type_age_cohort": worst_ta_k,
            "worst_type_age_coverage": worst_ta_v,
            "per_photo_health_coverage": per_ph,
            "worst_photo_health_cohort": worst_ph_k,
            "worst_photo_health_coverage": worst_ph_v,
            "worst_cohort": worst_cohort_k,
            "worst_cohort_coverage": worst_cohort_v,
            "subgroups_below_target": below_target,
            "shrinkage": shrink_stats[arm],
        }

    long_flags = [y == 4 for y in oof_y]
    urgency = {
        "long_stay_definition": "AdoptionSpeed == 4 (not adopted after 100 days)",
        "long_stay_n": sum(1 for v in long_flags if v),
        "long_stay_rate": _r4(math.fsum(oof_y4) / float(n_total)),
        "point_ranking": _queue_metrics_from_array(oof_yhat, long_flags),
        "baseline_norm_upper_ranking": _queue_metrics_from_array(oof_upper_bnorm, long_flags),
        "mondrian_tier_upper_ranking": _queue_metrics_from_array(oof_upper_mtier, long_flags),
        "mondrian_adaptive_upper_ranking": _queue_metrics_from_array(oof_upper_madapt, long_flags),
    }

    base_metrics = {
        "ordinal_qwk_prior_matched": _r4(quadratic_weighted_kappa(oof_y, oof_cls_prior)),
        "ordinal_qwk_rounded": _r4(quadratic_weighted_kappa(oof_y, oof_cls_round)),
        "mae_ordinal_classes": _r4(math.fsum(mae_fsums) / float(n_total)),
        "brier_long_stay_ridge": _r4(brier_score(oof_p_ridge, oof_y4)),
        "ece_long_stay_ridge": _r4(expected_calibration_error(oof_p_ridge, oof_y4)),
        "brier_long_stay_logreg": _r4(brier_score(oof_p_logreg, oof_y4)),
        "ece_long_stay_logreg": _r4(expected_calibration_error(oof_p_logreg, oof_y4)),
    }

    deltas_vs_baseline_abs = {}
    base_wt = arms_out["baseline_abs"]["worst_shelter_tier_coverage"]
    base_wid = arms_out["baseline_abs"]["mean_interval_width_classes"]
    for arm in ARM_NAMES:
        deltas_vs_baseline_abs[arm] = {
            "worst_shelter_tier_gain": _r4(arms_out[arm]["worst_shelter_tier_coverage"] - base_wt),
            "mean_width_delta": _r4(arms_out[arm]["mean_interval_width_classes"] - base_wid),
        }

    return {
        "schema": SCHEMA_EVAL,
        "source": source_label,
        "id_leak_policy": "zero_raw_or_partial_ids_emitted",
        "protocol": {
            "folds": N_FOLDS,
            "grouping": "strict_5fold_GroupKFold_by_hashed_RescuerID",
            "group_overlap_pairs": overlap_pairs,
            "alpha": _r4(alpha),
            "target_coverage": _r4(1.0 - alpha),
            "seed": seed,
            "min_group_n": min_group_n,
            "ridge_lambda": RIDGE_LAMBDA,
            "diff_lambda": DIFF_LAMBDA,
            "sigma_floor": SIGMA_FLOOR,
            "quantile_rule": "ceil((n+1)(1-alpha))-th smallest calibration score",
            "shrinkage_rule": "n<min_group_n: (n/min_group_n)*q_sub + (1-n/min_group_n)*q_parent; inf->q_parent",
            "n_features": len(FEATURE_NAMES),
        },
        "dataset": {
            "n_rows": n_total,
            "n_unique_rescuers": len(group_counts),
            "tier_row_counts": {SHELTER_TIERS[i]: tier_row_counts[i] for i in range(n_tiers)},
            "type_age_row_counts": {TYPE_AGE_COHORTS[i]: ta_row_counts[i] for i in range(n_ta)},
            "photo_health_row_counts": {PHOTO_HEALTH_COHORTS[i]: ph_row_counts[i] for i in range(n_ph)},
        },
        "base_predictor_oof": base_metrics,
        "arms": arms_out,
        "deltas_vs_baseline_abs": deltas_vs_baseline_abs,
        "urgency_queue": urgency,
        "folds": fold_summaries,
    }


def _det_uniform(seed, key):
    """Deterministic U(0, 1) from SHA-256 (bit-identical across all Python versions)."""
    digest = hashlib.sha256(("%d|%s" % (seed, key)).encode("ascii")).digest()
    val = int.from_bytes(digest[:8], "big")
    return (float(val) + 0.5) / float(2 ** 64)


def _det_normal(seed, key):
    u1 = _det_uniform(seed, key + "|u1")
    u2 = _det_uniform(seed, key + "|u2")
    return math.sqrt(-2.0 * math.log(u1)) * math.cos(2.0 * math.pi * u2)


def make_synthetic_records(seed=DEFAULT_SEED):
    """Build a deterministic heteroscedastic multi-tier synthetic cohort (zero CSV needed)."""
    tier_specs = (
        (0, 1, 200, 1.45, 0.35),
        (1, 3, 70, 1.05, 0.10),
        (2, 10, 20, 0.70, -0.15),
        (3, 30, 8, 0.45, -0.25),
    )
    ta_to_idx = {c: i for i, c in enumerate(TYPE_AGE_COHORTS)}
    ph_to_idx = {c: i for i, c in enumerate(PHOTO_HEALTH_COHORTS)}
    records = []
    group_counts = []
    gidx = 0
    for t_idx, per_g, n_g, noise_sd, bias in tier_specs:
        for _ in range(n_g):
            group_counts.append(per_g)
            g_off = 0.25 * _det_normal(seed, "goff|%d" % gidx)
            for i in range(per_g):
                tag = "r|%d|%d" % (gidx, i)
                is_dog = 1.0 if _det_uniform(seed, tag + "|dog") < 0.55 else 0.0
                age = max(0.0, math.exp(1.6 + 0.9 * _det_normal(seed, tag + "|age")))
                photo = 0.0 if _det_uniform(seed, tag + "|np") < 0.06 else (
                    1.0 + math.floor(6.0 * _det_uniform(seed, tag + "|ph"))
                )
                health_issue = 1.0 if _det_uniform(seed, tag + "|hi") < 0.05 else 0.0
                vacc = 1.0 if _det_uniform(seed, tag + "|va") < 0.55 else 0.0
                ster = 1.0 if _det_uniform(seed, tag + "|st") < 0.35 else 0.0
                desc_w = max(1.0, math.exp(3.2 + 0.7 * _det_normal(seed, tag + "|dw")))
                fee = 50.0 if _det_uniform(seed, tag + "|fe") < 0.25 else 0.0
                ta_idx = ta_to_idx[("dog_" if is_dog > 0.5 else "cat_") + ("young" if age <= 6.0 else "adult")]
                if health_issue > 0.5:
                    ph_idx = ph_to_idx["health_issue"]
                elif photo <= 0.0:
                    ph_idx = ph_to_idx["no_photo"]
                else:
                    ph_idx = ph_to_idx["healthy_photo"]
                mean_y = (
                    2.2 + 0.18 * math.log1p(age) + 0.22 * is_dog - 0.15 * vacc - 0.12 * ster
                    - 0.18 * math.log1p(photo) + 0.45 * health_issue + bias + g_off
                )
                y_cont = mean_y + noise_sd * _det_normal(seed, tag + "|eps")
                y_int = min(4, max(0, int(round(y_cont))))
                x = array.array("d", (
                    math.log1p(age),
                    1.0 if age <= 3.0 else 0.0,
                    1.0 if age >= 24.0 else 0.0,
                    is_dog,
                    0.5,
                    0.5,
                    0.0,
                    2.0,
                    1.5,
                    vacc,
                    0.0,
                    vacc,
                    ster,
                    0.0,
                    health_issue,
                    math.log1p(1.0),
                    math.log1p(fee),
                    1.0 if fee > 0.0 else 0.0,
                    math.log1p(photo),
                    1.0 if photo <= 0.0 else 0.0,
                    0.0,
                    math.log1p(desc_w),
                    math.log1p(desc_w * 5.0),
                    1.0,
                    math.log1p(float(per_g)),
                    1.0 if t_idx == 0 else 0.0,
                    1.0 if t_idx == 3 else 0.0,
                ))
                records.append((gidx, t_idx, ta_idx, ph_idx, x, y_int))
            gidx += 1
    return records, group_counts


def run_selftest(alpha=0.10, seed=DEFAULT_SEED, min_group_n=DEFAULT_MIN_GROUP_N):
    """Run deterministic synthetic invariant checks (zero CSV required)."""
    q_19_10 = conformal_quantile([float(i) for i in range(19, 0, -1)], 0.10)
    q_19_20 = conformal_quantile([float(i) for i in range(19, 0, -1)], 0.20)
    q_empty = conformal_quantile([], 0.10)
    q_tiny = conformal_quantile([1.0, 2.0], 0.10)
    q_fb, shrunk_fb, fb_only = hierarchical_conformal_quantile([1.0, 2.0], 0.10, 5.0, 30)
    q_sh, shrunk_sh, fb_sh = hierarchical_conformal_quantile(
        [float(i) for i in range(1, 16)], 0.10, 20.0, 30
    )

    records, group_counts = make_synthetic_records(seed=seed)
    res = evaluate_records(
        records, group_counts, alpha=alpha, seed=seed, min_group_n=min_group_n, source_label="synthetic_selftest"
    )
    base_wt = res["arms"]["baseline_abs"]["worst_shelter_tier_coverage"]
    mond_wt = res["arms"]["mondrian_tier"]["worst_shelter_tier_coverage"]
    ph_shrink = res["arms"]["mondrian_tier_photo_health"]["shrinkage"]["shrinkage_activations"]

    checks = {
        "quantile_19_alpha10_eq_18": q_19_10 == 18.0,
        "quantile_19_alpha20_eq_16": q_19_20 == 16.0,
        "quantile_empty_is_inf": math.isinf(q_empty),
        "quantile_tiny_is_inf": math.isinf(q_tiny),
        "shrinkage_inf_fallback_to_parent": (q_fb == 5.0 and shrunk_fb and fb_only),
        "shrinkage_partial_blend": (abs(q_sh - (0.5 * 15.0 + 0.5 * 20.0)) < 1e-9 and shrunk_sh and (not fb_sh)),
        "group_kfold_zero_overlap": res["protocol"]["group_overlap_pairs"] == 0,
        "mondrian_improves_worst_tier_on_heteroscedastic_synthetic": mond_wt > base_wt,
        "shrinkage_activates_on_small_synthetic_cells": ph_shrink > 0,
    }
    return {
        "schema": SCHEMA_SELFTEST,
        "selftest_ok": all(checks.values()),
        "checks": checks,
        "synthetic_summary": {
            "n_rows": res["dataset"]["n_rows"],
            "n_unique_rescuers": res["dataset"]["n_unique_rescuers"],
            "baseline_abs_worst_tier": base_wt,
            "mondrian_tier_worst_tier": mond_wt,
            "worst_tier_gain": _r4(mond_wt - base_wt),
            "baseline_abs_width": res["arms"]["baseline_abs"]["mean_interval_width_classes"],
            "mondrian_tier_width": res["arms"]["mondrian_tier"]["mean_interval_width_classes"],
            "photo_health_shrinkage_activations": ph_shrink,
        },
    }


def _parse_alpha(raw):
    try:
        v = float(raw)
    except (TypeError, ValueError):
        raise Refused("alpha must be a finite number in (0, 0.5)")
    if not math.isfinite(v) or not (0.0 < v < 0.5):
        raise Refused("alpha must be strictly inside (0, 0.5)")
    return v


def main(argv=None):
    parser = _StrictParser(
        prog="mondrian_triage_calibrator.py",
        description="Mondrian / Shelter-Size-Stratified Conformal Triage Calibrator (pure stdlib).",
        add_help=True,
    )
    parser.add_argument("--eval", dest="do_eval", action="store_true")
    parser.add_argument("--selftest", dest="do_selftest", action="store_true")
    parser.add_argument("--train-csv", dest="train_csv", default=None)
    parser.add_argument("--alpha", default="0.10")
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED)
    parser.add_argument("--min-group-n", dest="min_group_n", type=int, default=DEFAULT_MIN_GROUP_N)

    try:
        args = parser.parse_args(argv)
        if args.do_eval == args.do_selftest:
            raise Refused("specify exactly one of --eval or --selftest")
        alpha = _parse_alpha(args.alpha)
        if not (0 <= args.seed <= (2 ** 31 - 1)):
            raise Refused("seed must be in [0, 2^31 - 1]")
        if not (1 <= args.min_group_n <= 10000):
            raise Refused("min-group-n must be in [1, 10000]")
        if args.do_selftest:
            if args.train_csv is not None:
                raise Refused("--train-csv cannot be combined with --selftest")
            out = run_selftest(alpha=alpha, seed=args.seed, min_group_n=args.min_group_n)
            if not out["selftest_ok"]:
                raise Refused("selftest invariant failed")
        else:
            if not args.train_csv:
                raise Refused("--eval requires --train-csv PATH")
            records, group_counts, _ = load_train_csv(args.train_csv, seed=args.seed)
            out = evaluate_records(
                records, group_counts, alpha=alpha, seed=args.seed,
                min_group_n=args.min_group_n, source_label="train_csv",
            )
    except Refused as exc:
        sys.stderr.write("REFUSED: %s\n" % exc)
        return 2

    sys.stdout.write(json.dumps(out, indent=2, sort_keys=True, ensure_ascii=True) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
